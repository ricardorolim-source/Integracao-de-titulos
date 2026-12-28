"""Exclusão definitiva de um cliente e de tudo o que depende dele, no banco e no disco."""

import logging
from dataclasses import dataclass

from sqlalchemy import Select, delete, func, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from .armazenamento import Armazenamento
from .cadastro import registrar_historico
from .captura import Recursos
from .erros import ErroOperacao
from .execucoes import apagar_do_disco
from .fila import CSV_ENTREGUE, ocupa_vaga, travar_cliente
from .modelos import (
    IntegracaoAgendamento,
    IntegracaoArquivo,
    IntegracaoBatimento,
    IntegracaoCliente,
    IntegracaoDestino,
    IntegracaoExecucao,
    IntegracaoExecucaoEtapa,
    IntegracaoHistorico,
    IntegracaoLayout,
    IntegracaoLayoutCampo,
    IntegracaoOrigem,
    IntegracaoProcessamento,
    IntegracaoRascunho,
    IntegracaoRegistroErro,
    IntegracaoRegra,
    IntegracaoRegrasBatimento,
    IntegracaoSaida,
    StatusExecucao,
    agora,
)

log = logging.getLogger(__name__)

MENSAGEM_ENTREGUES = (
    "Este cliente tem CSV já baixado ou importado que não foi confirmado. Abra a tela de novo, confira a "
    "quantidade e confirme que ele também deve ser apagado."
)


@dataclass(frozen=True)
class ResumoCliente:
    origens: int
    layouts: int
    rascunhos: int
    execucoes: int
    arquivos: int
    saidas: int
    entregues: int  # CSVs já baixados ou importados, incluídos em `saidas`
    batimentos: int
    impedimento: str | None


def _execucoes(cliente_id: int) -> Select:
    return select(IntegracaoExecucao.id).where(IntegracaoExecucao.integracao_id == cliente_id)


def _processamentos(cliente_id: int) -> Select:
    return select(IntegracaoProcessamento.id).where(
        IntegracaoProcessamento.execucao_id.in_(_execucoes(cliente_id))
    )


def resumir_cliente(sessao: Session, cliente_id: int, limite_minutos: int) -> ResumoCliente:
    def contar(tabela, *condicoes) -> int:  # noqa: ANN001
        condicoes = condicoes or (tabela.integracao_id == cliente_id,)
        return sessao.scalar(select(func.count(tabela.id)).where(*condicoes)) or 0

    do_cliente = IntegracaoSaida.processamento_id.in_(_processamentos(cliente_id))
    trabalhando = sessao.scalar(
        _execucoes(cliente_id).where(ocupa_vaga(agora(), limite_minutos)).order_by(IntegracaoExecucao.id)
    )
    batendo = sessao.scalar(
        select(IntegracaoBatimento.id).where(
            IntegracaoBatimento.integracao_id == cliente_id,
            IntegracaoBatimento.status == StatusExecucao.EXECUTANDO,
        )
    )
    impedimento = None
    if trabalhando is not None:
        impedimento = (
            f"A execução {trabalhando} está em andamento ou ainda está parando. "
            "Cancele-a, ou aguarde o fim dela, e abra esta tela de novo."
        )
    elif batendo is not None:
        impedimento = f"O batimento {batendo} está em andamento. Aguarde o fim dele e abra esta tela de novo."
    return ResumoCliente(
        origens=contar(IntegracaoOrigem),
        layouts=contar(IntegracaoLayout),
        rascunhos=contar(IntegracaoRascunho),
        execucoes=contar(IntegracaoExecucao),
        arquivos=contar(IntegracaoArquivo),
        saidas=contar(IntegracaoSaida, do_cliente),
        entregues=contar(IntegracaoSaida, do_cliente, CSV_ENTREGUE),
        batimentos=contar(IntegracaoBatimento),
        impedimento=impedimento,
    )


def excluir_cliente(recursos: Recursos, cliente_id: int, usuario: str, entregues_confirmados: int) -> None:
    """Apaga tudo de uma vez. Recusa se os CSVs que já saíram da aplicação não forem os confirmados."""
    try:
        with recursos.sessoes.begin() as sessao:
            caminhos, codigo, exclusivo = _excluir_registros(
                sessao, recursos, cliente_id, usuario, entregues_confirmados
            )
    except IntegrityError as erro:
        raise ErroOperacao(
            "CLIENTE_EM_USO", "Algo novo foi gravado para este cliente agora. Abra a tela de novo."
        ) from erro
    except DBAPIError as erro:
        # Conflito com outra gravação (deadlock ou espera longa): nada foi apagado.
        log.error("cliente=%s não foi excluído: %s", cliente_id, type(erro.orig).__name__)
        raise ErroOperacao(
            "BANCO_OCUPADO", "O banco estava ocupado e nada foi apagado. Tente de novo em instantes."
        ) from erro
    # Só depois da confirmação no banco: se ela falhasse, os registros apontariam para arquivos apagados.
    dono, pastas = f"cliente={cliente_id}", recursos.armazenamento.pastas_do_cliente(codigo)
    # A pasta inteira leva também o que ficou sem registro, como a captura interrompida. No Windows, ela
    # serve ainda a um código que só difere em maiúsculas; nesse caso, valem só os caminhos gravados.
    restantes = apagar_do_disco(recursos.armazenamento, (*caminhos, *(pastas if exclusivo else ())), dono)
    for pasta in pastas:
        recursos.armazenamento.apagar_pastas_vazias(pasta)
    if exclusivo:
        ambiente = recursos.ambiente
        restantes += apagar_do_disco(Armazenamento(ambiente.batimento_saida), (codigo,), dono)
        # Os arquivos recebidos para o batimento são de quem os colocou lá: só saem as pastas vazias.
        Armazenamento(ambiente.batimento_entrada).apagar_pastas_vazias(codigo)
    if restantes:
        raise ErroOperacao(
            "ARQUIVOS_RESTANTES",
            f"O cliente foi excluído, mas {restantes} item(ns) não puderam ser apagados do disco. "
            f"Feche os arquivos abertos e apague a pasta {codigo} de originais, de saidas e do batimento.",
        )


def _excluir_registros(
    sessao: Session, recursos: Recursos, cliente_id: int, usuario: str, entregues_confirmados: int
) -> tuple[list[str], str, bool]:
    # Travado até o fim: nenhuma execução começa, e nada novo é ligado ao cliente.
    travar_cliente(sessao, cliente_id)
    cliente = sessao.get(IntegracaoCliente, cliente_id)
    if cliente is None:
        raise ErroOperacao("CLIENTE_AUSENTE", "O cliente não existe mais.")
    resumo = resumir_cliente(sessao, cliente_id, recursos.ambiente.execucao_abandonada_minutos)
    if resumo.impedimento:
        raise ErroOperacao("EXCLUSAO_IMPEDIDA", resumo.impedimento)
    if resumo.entregues != entregues_confirmados:
        raise ErroOperacao("CSV_ENTREGUE", MENSAGEM_ENTREGUES)

    codigo, nome, pessoas_id = cliente.codigo, cliente.nome, cliente.pessoas_id
    armazenamento = recursos.armazenamento
    caminhos = [
        *sessao.scalars(
            select(IntegracaoArquivo.caminho).where(IntegracaoArquivo.integracao_id == cliente_id)
        ),
        *(armazenamento.pasta_execucao(codigo, i) for i in sessao.scalars(_execucoes(cliente_id))),
    ]
    homonimo = select(IntegracaoCliente.id).where(
        func.lower(IntegracaoCliente.codigo) == codigo.lower(), IntegracaoCliente.id != cliente_id
    )
    exclusivo = sessao.scalar(homonimo.limit(1)) is None
    _apagar_execucoes(sessao, cliente_id, resumo)
    _apagar_cadastro(sessao, cliente_id)
    registrar_historico(
        sessao,
        None,
        usuario,
        "CLIENTE_EXCLUIDO",
        cliente_id=cliente_id,
        codigo=codigo,
        nome=nome,
        pessoas_id=pessoas_id,
        execucoes=resumo.execucoes,
        arquivos=resumo.arquivos,
        csvs=resumo.saidas,
        csvs_entregues=resumo.entregues,
        batimentos=resumo.batimentos,
    )
    return caminhos, codigo, exclusivo


def _apagar(sessao: Session, tabela, *condicoes) -> int:  # noqa: ANN001
    comando = delete(tabela).where(*condicoes).execution_options(synchronize_session=False)
    return sessao.execute(comando).rowcount


def _apagar_execucoes(sessao: Session, cliente_id: int, resumo: ResumoCliente) -> None:
    processamentos, execucoes = _processamentos(cliente_id), _execucoes(cliente_id)
    do_cliente = IntegracaoSaida.processamento_id.in_(processamentos)
    # A condição vai no próprio comando: alguém pode ter baixado um CSV neste instante.
    if _apagar(sessao, IntegracaoSaida, do_cliente, ~CSV_ENTREGUE) != resumo.saidas - resumo.entregues:
        raise ErroOperacao("CSV_ENTREGUE", MENSAGEM_ENTREGUES)
    _apagar(sessao, IntegracaoSaida, do_cliente)
    _apagar(sessao, IntegracaoRegistroErro, IntegracaoRegistroErro.processamento_id.in_(processamentos))
    _apagar(sessao, IntegracaoProcessamento, IntegracaoProcessamento.execucao_id.in_(execucoes))
    # Execuções e arquivos apontam uns para os outros: solta um lado antes.
    sessao.execute(
        update(IntegracaoExecucao)
        .where(IntegracaoExecucao.integracao_id == cliente_id)
        .values(arquivo_reprocessar_id=None)
        .execution_options(synchronize_session=False)
    )
    _apagar(sessao, IntegracaoArquivo, IntegracaoArquivo.integracao_id == cliente_id)
    _apagar(sessao, IntegracaoExecucaoEtapa, IntegracaoExecucaoEtapa.execucao_id.in_(execucoes))
    _apagar(sessao, IntegracaoExecucao, IntegracaoExecucao.integracao_id == cliente_id)


def _apagar_cadastro(sessao: Session, cliente_id: int) -> None:
    layouts = select(IntegracaoLayout.id).where(IntegracaoLayout.integracao_id == cliente_id)
    for tabela in (IntegracaoLayoutCampo, IntegracaoRegra):
        _apagar(sessao, tabela, tabela.layout_id.in_(layouts))
    for tabela in (
        IntegracaoLayout,
        IntegracaoRascunho,
        IntegracaoAgendamento,
        IntegracaoDestino,
        IntegracaoOrigem,
        IntegracaoBatimento,
        IntegracaoRegrasBatimento,
        IntegracaoHistorico,
    ):
        _apagar(sessao, tabela, tabela.integracao_id == cliente_id)
    _apagar(sessao, IntegracaoCliente, IntegracaoCliente.id == cliente_id)
