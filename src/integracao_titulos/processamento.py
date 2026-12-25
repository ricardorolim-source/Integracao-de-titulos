"""Etapa de processamento: identifica o layout, transforma, valida, gera o CSV e registra o resultado."""

import json
import logging
import traceback
from dataclasses import dataclass, replace
from datetime import UTC
from zoneinfo import ZoneInfo

from sqlalchemy import and_, case, or_, select, update
from sqlalchemy.orm import Session

from .andamento import anotar
from .armazenamento import gravar_atomico
from .cadastro import ler_contrato, ler_layout
from .captura import Recursos
from .configuracao import ContratoCsv, Layout
from .erros import ErroArquivo, ErroIntegracao, ErroOperacao, ExecucaoEncerrada
from .fila import exigir_ativa, pode_ter_sido_importado
from .identificacao import LayoutAmbiguo, identificar, selecionar_candidatos
from .listas import ListaLida, ler_exclusao
from .modelos import (
    IntegracaoArquivo,
    IntegracaoExecucao,
    IntegracaoLayout,
    IntegracaoProcessamento,
    IntegracaoRegistroErro,
    IntegracaoSaida,
    NivelEtapa,
    StatusArquivo,
    StatusSaida,
    agora,
)
from .motor.transformacao import Resultado, transformar
from .pacotes import conteudo, eh_zip, nome_do_conteudo
from .saida import criar_verificador, serializar, serializar_rejeicoes

log = logging.getLogger(__name__)

FUSO_VIGENCIA = ZoneInfo("America/Sao_Paulo")
# O relatório em arquivo é completo; no banco fica uma amostra suficiente para o painel.
MAXIMO_ERROS_NO_BANCO = 5_000


@dataclass(frozen=True)
class Tarefa:
    execucao_id: int
    arquivo_id: int
    codigo: str
    nome_arquivo: str
    hash_arquivo: str
    caminho: str
    contrato: ContratoCsv
    candidatos: tuple[Layout, ...]
    permitir_reimportacao: bool


@dataclass(frozen=True)
class Desfecho:
    status: StatusArquivo
    mensagem: str | None = None
    layout: Layout | None = None
    resultado: Resultado | None = None
    lista: ListaLida | None = None
    contrato: ContratoCsv | None = None
    lidos: int = 0
    aceitos: int = 0
    rejeitados: int = 0
    descartados: int = 0
    saida: tuple[str, str] | None = None
    caminho_rejeicoes: str | None = None
    caminho_manifesto: str | None = None


def avaliar(
    layout: Layout, registros: list, contrato: ContratoCsv, lista: ListaLida | None = None
) -> Resultado:
    if not registros:
        raise ErroArquivo("ARQUIVO_VAZIO", "O arquivo não contém registros.")
    return transformar(registros, layout, criar_verificador(contrato), lista)


def avisos_de_homologacao(layout: Layout, contrato: ContratoCsv) -> list[str]:
    """Pendências do levantamento que ainda afetam esta saída."""
    avisos = []
    if not contrato.homologado:
        avisos.append("Contrato CSV não homologado com o importador do SQL Server.")
    if layout.campos["CONCATENATION"].fonte.vazio:
        avisos.append("CONCATENATION está vazia: a composição da chave não foi definida no layout.")
    return avisos


def processar(recursos: Recursos, execucao_id: int, arquivo_id: int) -> Desfecho:
    try:
        tarefa = _preparar(recursos, execucao_id, arquivo_id)
        desfecho = _executar(recursos, tarefa)
    except LayoutAmbiguo as erro:
        desfecho = Desfecho(StatusArquivo.EM_ANALISE, f"[{erro.codigo}] {erro.mensagem}")
    except ErroArquivo as erro:
        desfecho = Desfecho(StatusArquivo.REJEITADO, f"[{erro.codigo}] {erro.mensagem}")
    except ErroIntegracao as erro:
        desfecho = Desfecho(StatusArquivo.ERRO, f"[{erro.codigo}] {erro.mensagem}")
    except Exception as erro:  # noqa: BLE001 - um arquivo com defeito não pode derrubar o serviço
        desfecho = Desfecho(StatusArquivo.ERRO, _registrar_inesperado(execucao_id, arquivo_id, erro))
    try:
        _persistir(recursos, execucao_id, arquivo_id, desfecho)
    except ExecucaoEncerrada:
        if desfecho.caminho_manifesto is not None:
            recursos.armazenamento.apagar(desfecho.caminho_manifesto.rsplit("/", 1)[0])
        raise
    except ErroOperacao as erro:
        desfecho = Desfecho(StatusArquivo.ERRO, f"[{erro.codigo}] {erro.mensagem}")
        _persistir(recursos, execucao_id, arquivo_id, desfecho)
    _anotar_desfecho(recursos, execucao_id, arquivo_id, desfecho)
    return desfecho


def _anotar_desfecho(recursos: Recursos, execucao_id: int, arquivo_id: int, desfecho: Desfecho) -> None:
    with recursos.sessoes() as sessao:
        nome = sessao.scalar(select(IntegracaoArquivo.nome).where(IntegracaoArquivo.id == arquivo_id))
    if desfecho.status == StatusArquivo.PROCESSADO:
        texto = (
            f"CSV gerado com {desfecho.aceitos} de {desfecho.lidos} linha(s); "
            f"{desfecho.rejeitados} rejeitada(s) e {desfecho.descartados} descartada(s)."
        )
        nivel = NivelEtapa.AVISO if desfecho.rejeitados else NivelEtapa.INFORMACAO
    else:
        texto = desfecho.mensagem or "Não foi processado."
        nivel = NivelEtapa.ERRO if desfecho.status == StatusArquivo.ERRO else NivelEtapa.AVISO
    anotar(recursos.sessoes, execucao_id, f"{nome}: {texto}", nivel)


def _registrar_inesperado(execucao_id: int, arquivo_id: int, erro: Exception) -> str:
    """A mensagem da exceção pode conter dados do arquivo; registra só o tipo e o local."""
    quadros = traceback.extract_tb(erro.__traceback__)
    local = " <- ".join(f"{q.name}:{q.lineno}" for q in reversed(quadros[-6:]))
    tipo = type(erro).__name__
    log.error("execucao=%s arquivo=%s inesperado=%s em %s", execucao_id, arquivo_id, tipo, local)
    return f"[ERRO_INTERNO] Falha inesperada ({tipo}); consulte o log."


def _preparar(recursos: Recursos, execucao_id: int, arquivo_id: int) -> Tarefa:
    with recursos.sessoes() as sessao:
        execucao = sessao.get_one(IntegracaoExecucao, execucao_id)
        arquivo = sessao.get_one(IntegracaoArquivo, arquivo_id)
        layouts = [ler_layout(r) for r in _layouts_da_execucao(sessao, execucao)]
        if execucao.layout_forcado_id is None:
            recebido = arquivo.recebido_em.replace(tzinfo=UTC).astimezone(FUSO_VIGENCIA).date()
            candidatos = selecionar_candidatos(layouts, _nome_para_layout(recursos, arquivo), recebido)
        else:
            candidatos = layouts
        return Tarefa(
            execucao_id=execucao_id,
            arquivo_id=arquivo_id,
            codigo=arquivo.integracao.codigo,
            nome_arquivo=arquivo.nome,
            hash_arquivo=arquivo.hash_sha256,
            caminho=arquivo.caminho,
            contrato=ler_contrato(arquivo.integracao),
            candidatos=tuple(candidatos),
            permitir_reimportacao=execucao.permitir_reimportacao,
        )


def _nome_para_layout(recursos: Recursos, arquivo: IntegracaoArquivo) -> str:
    if not eh_zip(arquivo.nome):
        return arquivo.nome
    return nome_do_conteudo(recursos.armazenamento.abrir(arquivo.caminho), arquivo.nome)


def _layouts_da_execucao(sessao: Session, execucao: IntegracaoExecucao) -> list[IntegracaoLayout]:
    consulta = select(IntegracaoLayout).where(IntegracaoLayout.integracao_id == execucao.integracao_id)
    if execucao.layout_forcado_id is not None:
        consulta = consulta.where(IntegracaoLayout.id == execucao.layout_forcado_id)
    return list(sessao.scalars(consulta))


def _executar(recursos: Recursos, tarefa: Tarefa) -> Desfecho:
    def informar(mensagem: str) -> None:
        anotar(recursos.sessoes, tarefa.execucao_id, f"{tarefa.nome_arquivo}: {mensagem}")

    informar("lendo o arquivo e identificando o layout.")
    caminho = recursos.armazenamento.abrir(tarefa.caminho)
    ambiente = recursos.ambiente
    with conteudo(
        caminho,
        tarefa.nome_arquivo,
        recursos.armazenamento.temporario,
        ambiente.max_arquivo_bytes,
        tarefa.hash_arquivo,
    ) as aberto:
        layout, registros = identificar(tarefa.candidatos, aberto, ambiente.limites)
    informar(f"conferindo {len(registros)} linha(s) com o layout {layout.nome} v{layout.versao}.")
    lista = ler_exclusao(layout, ambiente)
    resultado = avaliar(layout, registros, tarefa.contrato, lista)
    if lista is not None:
        informar(f"{resultado.excluidos} linha(s) retirada(s) pela lista {lista.arquivo[:150]}.")
    informar("gravando o resultado.")
    return _gerar_arquivos(recursos, tarefa, replace(_decidir(layout, resultado), lista=lista))


def _decidir(layout: Layout, resultado: Resultado) -> Desfecho:
    """Aplica o modo de rejeição do layout, que é sempre declarado."""
    invalidos = len(resultado.linhas_rejeitadas)
    base = Desfecho(
        StatusArquivo.PROCESSADO,
        layout=layout,
        resultado=resultado,
        lidos=resultado.lidos,
        aceitos=len(resultado.aceitos),
        rejeitados=invalidos,
        descartados=resultado.descartados,
    )
    if invalidos and layout.rejeicao == "total":
        mensagem = f"Rejeição total: {invalidos} registro(s) inválido(s); nenhum CSV foi gerado."
        return replace(
            base,
            status=StatusArquivo.REJEITADO,
            mensagem=mensagem,
            aceitos=0,
            rejeitados=resultado.lidos - resultado.descartados,
        )
    if not resultado.aceitos:
        mensagem = "Nenhum registro válido."
        if resultado.excluidos:
            mensagem += f" {resultado.excluidos} saiu(ram) pela lista de clientes a retirar."
        return replace(base, status=StatusArquivo.REJEITADO, mensagem=mensagem)
    return base


def _gerar_arquivos(recursos: Recursos, tarefa: Tarefa, desfecho: Desfecho) -> Desfecho:
    layout, resultado = desfecho.layout, desfecho.resultado
    if layout is None or resultado is None:
        raise AssertionError("desfecho sem resultado")
    armazenamento = recursos.armazenamento
    pasta = armazenamento.pasta_saida(tarefa.codigo, tarefa.execucao_id, tarefa.arquivo_id)
    base = f"{pasta}/TITULORECEBER_{tarefa.codigo}_{tarefa.execucao_id}_{tarefa.arquivo_id}"

    saida = None
    if desfecho.status == StatusArquivo.PROCESSADO:
        relativo = f"{base}.csv"
        resumo = gravar_atomico(
            armazenamento.destino(relativo), serializar(resultado.aceitos, tarefa.contrato)
        )
        saida = (relativo, resumo)

    rejeicoes = None
    if resultado.ocorrencias:
        rejeicoes = f"{base}_rejeicoes.csv"
        gravar_atomico(armazenamento.destino(rejeicoes), serializar_rejeicoes(resultado.ocorrencias))

    manifesto = f"{base}_manifesto.json"
    dados = {
        "execucao_id": tarefa.execucao_id,
        "arquivo": {"id": tarefa.arquivo_id, "nome": tarefa.nome_arquivo, "sha256": tarefa.hash_arquivo},
        "layout": {"nome": layout.nome, "versao": layout.versao, "hash": layout.hash_conteudo()},
        "contrato_csv": tarefa.contrato.model_dump(mode="json"),
        "status": desfecho.status,
        "contagens": {
            "lidos": desfecho.lidos,
            "aceitos": desfecho.aceitos,
            "rejeitados": desfecho.rejeitados,
            "descartados": desfecho.descartados,
        },
        "saida": {"arquivo": saida[0].rsplit("/", 1)[-1], "sha256": saida[1]} if saida else None,
        "avisos": avisos_de_homologacao(layout, tarefa.contrato),
        "gerado_em_utc": agora().isoformat(),
    }
    if (lista := desfecho.lista) is not None:
        dados["lista_exclusao"] = {
            "arquivo": lista.arquivo,
            "sha256": lista.sha256,
            "clientes": lista.clientes,
            "retirados": resultado.excluidos,
        }
    conteudo = json.dumps(dados, ensure_ascii=False, indent=2).encode()
    gravar_atomico(armazenamento.destino(manifesto), conteudo)
    return replace(
        desfecho,
        contrato=tarefa.contrato,
        saida=saida,
        caminho_rejeicoes=rejeicoes,
        caminho_manifesto=manifesto,
    )


def _persistir(recursos: Recursos, execucao_id: int, arquivo_id: int, desfecho: Desfecho) -> None:
    with recursos.sessoes.begin() as sessao:
        exigir_ativa(sessao, execucao_id)
        execucao = sessao.get_one(IntegracaoExecucao, execucao_id)
        arquivo = sessao.get_one(IntegracaoArquivo, arquivo_id)
        if desfecho.saida is not None:
            _substituir_saidas_anteriores(sessao, arquivo_id, execucao.permitir_reimportacao)

        layout_id = None
        if desfecho.layout is not None:
            layout_id = sessao.scalar(
                select(IntegracaoLayout.id).where(
                    IntegracaoLayout.integracao_id == arquivo.integracao_id,
                    IntegracaoLayout.nome == desfecho.layout.nome,
                    IntegracaoLayout.versao == desfecho.layout.versao,
                )
            )
        contrato = desfecho.contrato or ler_contrato(arquivo.integracao)
        processamento = IntegracaoProcessamento(
            execucao_id=execucao_id,
            arquivo_id=arquivo_id,
            layout_id=layout_id,
            status=desfecho.status,
            lidos=desfecho.lidos,
            aceitos=desfecho.aceitos,
            rejeitados=desfecho.rejeitados,
            descartados=desfecho.descartados,
            mensagem=desfecho.mensagem,
            parametros_json=contrato.model_dump_json(),
            caminho_rejeicoes=desfecho.caminho_rejeicoes,
            caminho_manifesto=desfecho.caminho_manifesto,
        )
        sessao.add(processamento)
        arquivo.status, arquivo.mensagem = desfecho.status, desfecho.mensagem
        sessao.flush()
        if desfecho.resultado is not None:
            sessao.add_all(
                IntegracaoRegistroErro(
                    processamento_id=processamento.id,
                    linha=o.linha,
                    campo=o.campo[:200] if o.campo else None,
                    valor_mascarado=o.valor_mascarado,
                    codigo=o.codigo,
                    descricao=o.descricao[:500],
                    severidade=o.severidade,
                )
                for o in desfecho.resultado.ocorrencias[:MAXIMO_ERROS_NO_BANCO]
            )
        if desfecho.saida is not None:
            caminho, resumo = desfecho.saida
            sessao.add(
                IntegracaoSaida(
                    processamento_id=processamento.id,
                    caminho=caminho,
                    hash_sha256=resumo,
                    quantidade=desfecho.aceitos,
                )
            )


def _substituir_saidas_anteriores(sessao: Session, arquivo_id: int, permitir_reimportacao: bool) -> None:
    """Só uma saída do mesmo arquivo pode ficar disponível para importação."""
    anteriores = select(IntegracaoProcessamento.id).where(IntegracaoProcessamento.arquivo_id == arquivo_id)
    pendente = IntegracaoSaida.status == StatusSaida.AGUARDANDO_IMPORTACAO
    if not permitir_reimportacao:
        pendente = and_(pendente, IntegracaoSaida.baixada_em.is_(None))
    sessao.execute(
        update(IntegracaoSaida)
        .where(
            IntegracaoSaida.processamento_id.in_(anteriores),
            or_(pendente, IntegracaoSaida.status == StatusSaida.IMPORTACAO_COM_ERRO),
        )
        .values(
            status=StatusSaida.CANCELADA,
            atualizada_em=agora(),
            atualizada_por="reprocessamento",
            # Com a falha registrada, o CSV baixado não chegou ao destino: deixa de contar como entregue.
            baixada_em=case(
                (IntegracaoSaida.status == StatusSaida.IMPORTACAO_COM_ERRO, None),
                else_=IntegracaoSaida.baixada_em,
            ),
        )
        .execution_options(synchronize_session=False)
    )
    if not permitir_reimportacao and pode_ter_sido_importado(sessao, arquivo_id):
        raise ErroOperacao(
            "JA_IMPORTADO", "O CSV anterior foi baixado ou importado antes do fim do reprocessamento."
        )
