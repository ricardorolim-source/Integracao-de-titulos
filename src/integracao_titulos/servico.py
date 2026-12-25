"""Executa a fila: captura, processamento e encerramento de cada execução."""

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import select, update

from .andamento import INTERVALO_BATIMENTO_SEGUNDOS, anotar
from .batimento.fila import executar_batimentos
from .captura import Recursos, capturar
from .erros import ErroOperacao, ExecucaoEncerrada
from .fila import (
    encerrar_abandonadas,
    enfileirar_vencidas,
    exigir_ativa,
    registrar_parada,
    reivindicar,
    sinalizar_vida,
)
from .modelos import (
    IntegracaoArquivo,
    IntegracaoExecucao,
    NivelEtapa,
    StatusArquivo,
    StatusExecucao,
    TipoExecucao,
    agora,
)
from .processamento import processar

log = logging.getLogger(__name__)


def ciclo(recursos: Recursos) -> int:
    """Um ciclo do agendador: enfileira o que venceu e esvazia a fila. Devolve quantas executou."""
    limite = recursos.ambiente.max_execucoes_simultaneas
    abandono = recursos.ambiente.execucao_abandonada_minutos
    encerrar_abandonadas(recursos.sessoes, agora(), abandono)
    enfileirar_vencidas(recursos.sessoes, agora())
    executadas = 0
    while (execucao_id := reivindicar(recursos.sessoes, agora(), limite, abandono)) is not None:
        executar(recursos, execucao_id)
        executadas += 1
    return executadas + executar_batimentos(recursos)


def executar_continuamente(recursos: Recursos, parar: threading.Event) -> None:
    while not parar.is_set():
        try:
            ciclo(recursos)
        except Exception as erro:  # noqa: BLE001 - o serviço sobrevive a falhas passageiras do banco
            log.error("ciclo do agendador falhou: %s", type(erro).__name__)
        parar.wait(recursos.ambiente.intervalo_agendador_segundos)


def executar(recursos: Recursos, execucao_id: int) -> None:
    log.info("execucao=%s iniciada", execucao_id)
    _concluir(recursos, execucao_id)
    with recursos.sessoes.begin() as sessao:
        registrar_parada(sessao, execucao_id)


def _concluir(recursos: Recursos, execucao_id: int) -> None:
    anotar(recursos.sessoes, execucao_id, "Execução iniciada.")
    try:
        with _manter_viva(recursos, execucao_id):
            status, mensagem = _etapas(recursos, execucao_id)
    except ExecucaoEncerrada:
        log.warning("execucao=%s cancelada ou encerrada por outro processo", execucao_id)
        anotar(recursos.sessoes, execucao_id, "Trabalho interrompido.", NivelEtapa.AVISO)
        return
    except ErroOperacao as erro:
        status, mensagem = StatusExecucao.ERRO, f"[{erro.codigo}] {erro.mensagem}"
    except Exception as erro:  # noqa: BLE001 - a execução precisa terminar em estado final
        log.error("execucao=%s falhou: %s", execucao_id, type(erro).__name__)
        status, mensagem = StatusExecucao.ERRO, f"[ERRO_INTERNO] Falha inesperada ({type(erro).__name__})."
    if status == StatusExecucao.ERRO:
        anotar(recursos.sessoes, execucao_id, "Execução encerrada com erro.", NivelEtapa.ERRO)
    else:
        anotar(recursos.sessoes, execucao_id, "Execução concluída.")
    with recursos.sessoes.begin() as sessao:
        sessao.execute(
            update(IntegracaoExecucao)
            .where(
                IntegracaoExecucao.id == execucao_id, IntegracaoExecucao.status == StatusExecucao.EXECUTANDO
            )
            .values(status=status, mensagem=mensagem, fim_em=agora())
        )
    log.info("execucao=%s status=%s", execucao_id, status)


def _etapas(recursos: Recursos, execucao_id: int) -> tuple[StatusExecucao, str | None]:
    with recursos.sessoes() as sessao:
        execucao = sessao.get_one(IntegracaoExecucao, execucao_id)
        integracao_id, codigo = execucao.integracao_id, execucao.integracao.codigo
        reprocessar_id = execucao.arquivo_reprocessar_id
        eh_reprocessamento = execucao.tipo == TipoExecucao.REPROCESSAMENTO

    falhas: list[str] = []
    if eh_reprocessamento and reprocessar_id is not None:
        pendentes = [reprocessar_id]
    else:
        falhas = capturar(recursos, execucao_id, integracao_id, codigo)
        pendentes = _arquivos_pendentes(recursos, integracao_id)

    texto = f"{len(pendentes)} arquivo(s) para processar." if pendentes else "Nenhum arquivo para processar."
    anotar(recursos.sessoes, execucao_id, texto)
    desfechos = []
    for arquivo_id in pendentes:
        with recursos.sessoes.begin() as sessao:
            exigir_ativa(sessao, execucao_id)
        desfechos.append(processar(recursos, execucao_id, arquivo_id))
    if falhas or any(d.status == StatusArquivo.ERRO for d in desfechos):
        status = StatusExecucao.ERRO
    elif any(d.status != StatusArquivo.PROCESSADO or d.rejeitados for d in desfechos):
        status = StatusExecucao.SUCESSO_COM_REJEICOES
    else:
        status = StatusExecucao.SUCESSO
    resumo = [f"{len(desfechos)} arquivo(s) processado(s)."] if desfechos else ["Nenhum arquivo novo."]
    return status, "\n".join(resumo + falhas)


def _arquivos_pendentes(recursos: Recursos, integracao_id: int) -> list[int]:
    """Inclui arquivos baixados por uma execução anterior que foi interrompida."""
    with recursos.sessoes() as sessao:
        return list(
            sessao.scalars(
                select(IntegracaoArquivo.id)
                .where(
                    IntegracaoArquivo.integracao_id == integracao_id,
                    IntegracaoArquivo.status == StatusArquivo.BAIXADO,
                )
                .order_by(IntegracaoArquivo.id)
            )
        )


@contextmanager
def _manter_viva(recursos: Recursos, execucao_id: int) -> Iterator[None]:
    """Renova o batimento em segundo plano enquanto a execução trabalha."""
    fim = threading.Event()

    def _bater() -> None:
        while not fim.wait(INTERVALO_BATIMENTO_SEGUNDOS):
            try:
                with recursos.sessoes.begin() as sessao:
                    sinalizar_vida(sessao, execucao_id, agora())
            except Exception as erro:  # noqa: BLE001 - tenta de novo no próximo intervalo
                log.warning("execucao=%s batimento falhou: %s", execucao_id, type(erro).__name__)

    fio = threading.Thread(target=_bater, daemon=True)
    fio.start()
    try:
        yield
    finally:
        fim.set()
        fio.join()
