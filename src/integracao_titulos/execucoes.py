"""Cancelamento e exclusão de execuções."""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .armazenamento import Armazenamento
from .cadastro import registrar_historico
from .captura import Recursos
from .erros import ErroOperacao
from .fila import CSV_ENTREGUE, travar_cliente
from .modelos import (
    IntegracaoArquivo,
    IntegracaoExecucao,
    IntegracaoExecucaoEtapa,
    IntegracaoProcessamento,
    IntegracaoRegistroErro,
    IntegracaoSaida,
    NivelEtapa,
    StatusArquivo,
    StatusExecucao,
    agora,
)

log = logging.getLogger(__name__)

ATIVAS = (StatusExecucao.AGUARDANDO, StatusExecucao.EXECUTANDO)
MENSAGEM_ENTREGUE = (
    "O CSV desta execução já foi baixado ou importado, e o registro precisa ser mantido. "
    "Se a importação não aconteceu, registre a falha em Saídas e tente de novo."
)


@dataclass(frozen=True)
class ResumoExclusao:
    arquivos: tuple[str, ...]
    processamentos: int
    saidas: int
    impedimento: str | None


def _obter(sessao: Session, execucao_id: int) -> IntegracaoExecucao:
    execucao = sessao.get(IntegracaoExecucao, execucao_id)
    if execucao is None:
        raise ErroOperacao("EXECUCAO_AUSENTE", "Execução não encontrada.")
    return execucao


def cancelar(sessao: Session, execucao_id: int, usuario: str) -> None:
    """Encerra na hora. Quem estiver processando percebe no próximo passo e para sem gravar."""
    execucao = _obter(sessao, execucao_id)
    alteradas = sessao.execute(
        update(IntegracaoExecucao)
        .where(IntegracaoExecucao.id == execucao_id, IntegracaoExecucao.status.in_(ATIVAS))
        .values(status=StatusExecucao.CANCELADA, fim_em=agora(), mensagem=f"Cancelada por {usuario}.")
        .execution_options(synchronize_session=False)
    ).rowcount
    if not alteradas:
        raise ErroOperacao("JA_ENCERRADA", "A execução já terminou e não pode mais ser cancelada.")
    sessao.add(
        IntegracaoExecucaoEtapa(
            execucao_id=execucao_id, nivel=NivelEtapa.AVISO, mensagem=f"Cancelamento pedido por {usuario}."
        )
    )
    registrar_historico(
        sessao, execucao.integracao_id, usuario, "EXECUCAO_CANCELADA", execucao_id=execucao_id
    )


def _processados(execucao_id: int):  # noqa: ANN202
    return select(IntegracaoProcessamento.id).where(IntegracaoProcessamento.execucao_id == execucao_id)


def _recebidos(execucao_id: int):  # noqa: ANN202
    return select(IntegracaoArquivo.id).where(IntegracaoArquivo.execucao_id == execucao_id)


def _dependentes(sessao: Session, execucao_id: int) -> list[int]:
    """Outras execuções que processaram, vão processar ou duplicaram arquivos recebidos por esta."""
    recebidos = _recebidos(execucao_id)
    consultas = (
        select(IntegracaoProcessamento.execucao_id).where(IntegracaoProcessamento.arquivo_id.in_(recebidos)),
        select(IntegracaoExecucao.id).where(IntegracaoExecucao.arquivo_reprocessar_id.in_(recebidos)),
        select(IntegracaoArquivo.execucao_id).where(IntegracaoArquivo.duplicado_de_id.in_(recebidos)),
    )
    return sorted({i for consulta in consultas for i in sessao.scalars(consulta)} - {execucao_id})


def impedimento(sessao: Session, execucao: IntegracaoExecucao, limite_minutos: int) -> str | None:
    """Motivo pelo qual a execução não pode ser excluída agora."""
    if execucao.status in ATIVAS:
        return "Cancele a execução antes de excluir."
    # Cancelada, mas quem processava ainda não parou. Um sinal antigo indica que o processo morreu.
    parada = agora() - timedelta(minutes=limite_minutos)
    if (
        execucao.status == StatusExecucao.CANCELADA
        and execucao.batimento_em is not None
        and execucao.batimento_em > parada
    ):
        return "A execução ainda está sendo interrompida. Aguarde alguns segundos e abra esta tela de novo."
    entregue = select(IntegracaoSaida.id).where(
        IntegracaoSaida.processamento_id.in_(_processados(execucao.id)), CSV_ENTREGUE
    )
    if sessao.scalar(entregue.limit(1)) is not None:
        return MENSAGEM_ENTREGUE
    em_andamento = select(IntegracaoExecucao.id).where(
        IntegracaoExecucao.integracao_id == execucao.integracao_id,
        IntegracaoExecucao.status == StatusExecucao.EXECUTANDO,
    )
    if (outra := sessao.scalar(em_andamento.limit(1))) is not None:
        return f"A execução {outra} deste cliente está em andamento. Aguarde o fim dela."
    if dependentes := _dependentes(sessao, execucao.id):
        numeros = ", ".join(map(str, dependentes))
        return f"Outras execuções usam os arquivos recebidos por esta. Exclua antes: {numeros}."
    return None


def resumir_exclusao(sessao: Session, execucao: IntegracaoExecucao, limite_minutos: int) -> ResumoExclusao:
    nomes = sessao.scalars(
        select(IntegracaoArquivo.nome)
        .where(IntegracaoArquivo.execucao_id == execucao.id)
        .order_by(IntegracaoArquivo.id)
    )
    processados = _processados(execucao.id)
    saidas = select(func.count(IntegracaoSaida.id)).where(IntegracaoSaida.processamento_id.in_(processados))
    return ResumoExclusao(
        arquivos=tuple(nomes),
        processamentos=len(sessao.scalars(processados).all()),
        saidas=sessao.scalar(saidas) or 0,
        impedimento=impedimento(sessao, execucao, limite_minutos),
    )


def excluir(recursos: Recursos, execucao_id: int, usuario: str) -> None:
    """Apaga a execução, os resultados e os arquivos que ela recebeu. O histórico guarda quem excluiu."""
    try:
        with recursos.sessoes.begin() as sessao:
            caminhos = _excluir_registros(sessao, recursos, execucao_id, usuario)
    except IntegrityError as erro:
        raise ErroOperacao(
            "EXECUCAO_EM_USO", "Outra execução passou a usar estes arquivos. Abra a tela de novo."
        ) from erro
    # Só depois da confirmação no banco: se ela falhasse, os registros apontariam para arquivos apagados.
    restantes = apagar_do_disco(recursos.armazenamento, caminhos, f"execucao={execucao_id}")
    if restantes:
        raise ErroOperacao(
            "ARQUIVOS_RESTANTES",
            f"A execução foi excluída, mas {restantes} item(ns) não puderam ser apagados do disco. "
            "O registro do painel mostra os caminhos.",
        )


def apagar_do_disco(armazenamento: Armazenamento, caminhos: Iterable[str], dono: str) -> int:
    """Apaga o que conseguir e devolve quantos itens restaram."""
    restantes = 0
    for caminho in caminhos:
        try:
            armazenamento.apagar(caminho)
        except OSError as erro:
            restantes += 1
            log.error("%s não apagou %s: %s", dono, caminho, type(erro).__name__)
    return restantes


def _excluir_registros(
    sessao: Session, recursos: Recursos, execucao_id: int, usuario: str
) -> tuple[str, ...]:
    execucao = _obter(sessao, execucao_id)
    travar_cliente(sessao, execucao.integracao_id)
    # Relê com o cliente travado: outra pessoa pode ter excluído enquanto esta esperava.
    sessao.expire_all()
    execucao = _obter(sessao, execucao_id)
    resumo = resumir_exclusao(sessao, execucao, recursos.ambiente.execucao_abandonada_minutos)
    if resumo.impedimento:
        raise ErroOperacao("EXCLUSAO_IMPEDIDA", resumo.impedimento)

    recebidos = sessao.scalars(
        select(IntegracaoArquivo.caminho).where(IntegracaoArquivo.execucao_id == execucao_id)
    ).all()
    # Arquivos recebidos por outra execução e processados nesta: continuam existindo.
    alheios = sessao.scalars(
        select(IntegracaoArquivo.id)
        .join(IntegracaoProcessamento, IntegracaoProcessamento.arquivo_id == IntegracaoArquivo.id)
        .where(
            IntegracaoProcessamento.execucao_id == execucao_id, IntegracaoArquivo.execucao_id != execucao_id
        )
    ).all()
    processados = _processados(execucao_id)

    def apagar(tabela, *condicoes) -> int:  # noqa: ANN001
        comando = delete(tabela).where(*condicoes).execution_options(synchronize_session=False)
        return sessao.execute(comando).rowcount

    # Confere de novo no próprio comando: alguém pode ter baixado o CSV neste instante.
    apagadas = apagar(IntegracaoSaida, IntegracaoSaida.processamento_id.in_(processados), ~CSV_ENTREGUE)
    if apagadas != resumo.saidas:
        raise ErroOperacao("EXCLUSAO_IMPEDIDA", MENSAGEM_ENTREGUE)
    apagar(IntegracaoRegistroErro, IntegracaoRegistroErro.processamento_id.in_(processados))
    apagar(IntegracaoProcessamento, IntegracaoProcessamento.execucao_id == execucao_id)
    apagar(IntegracaoArquivo, IntegracaoArquivo.execucao_id == execucao_id)
    for arquivo_id in alheios:
        _restaurar_situacao(sessao, arquivo_id)
    registrar_historico(
        sessao,
        execucao.integracao_id,
        usuario,
        "EXECUCAO_EXCLUIDA",
        execucao_id=execucao_id,
        tipo=execucao.tipo,
        status=execucao.status,
        solicitado_por=execucao.solicitado_por,
        arquivos=list(resumo.arquivos),
    )
    pasta = recursos.armazenamento.pasta_execucao(execucao.integracao.codigo, execucao_id)
    apagar(IntegracaoExecucaoEtapa, IntegracaoExecucaoEtapa.execucao_id == execucao_id)
    apagar(IntegracaoExecucao, IntegracaoExecucao.id == execucao_id)
    return (*recebidos, pasta)


def _restaurar_situacao(sessao: Session, arquivo_id: int) -> None:
    """Volta ao último resultado que restou ou, se não houver nenhum, à espera da próxima execução."""
    ultimo = sessao.execute(
        select(IntegracaoProcessamento.status, IntegracaoProcessamento.mensagem)
        .where(IntegracaoProcessamento.arquivo_id == arquivo_id)
        .order_by(IntegracaoProcessamento.id.desc())
        .limit(1)
    ).first()
    status, mensagem = ultimo or (StatusArquivo.BAIXADO, None)
    sessao.execute(
        update(IntegracaoArquivo)
        .where(IntegracaoArquivo.id == arquivo_id)
        .values(status=status, mensagem=mensagem)
        .execution_options(synchronize_session=False)
    )
