"""Acompanhamento: etapas registradas durante a execução e diagnóstico de execução parada."""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .ambiente import Ambiente
from .banco import Sessoes
from .fila import ocupa_vaga
from .modelos import (
    IntegracaoExecucao,
    IntegracaoExecucaoEtapa,
    NivelEtapa,
    StatusExecucao,
    agora,
)

log = logging.getLogger(__name__)

TAMANHO_MENSAGEM = 500
INTERVALO_BATIMENTO_SEGUNDOS = 30
SEM_SINAL_SEGUNDOS = 3 * INTERVALO_BATIMENTO_SEGUNDOS
ETAPA_LONGA_SEGUNDOS = 10 * 60
ESPERA_MINIMA_SEGUNDOS = 60


class Saude(StrEnum):
    NORMAL = "NORMAL"
    ATENCAO = "ATENCAO"
    PARADA = "PARADA"


@dataclass(frozen=True)
class Diagnostico:
    saude: Saude
    texto: str
    etapa: str | None = None


def anotar(
    sessoes: Sessoes, execucao_id: int, mensagem: str, nivel: NivelEtapa = NivelEtapa.INFORMACAO
) -> None:
    """Grava uma etapa. O acompanhamento é acessório: uma falha aqui não interrompe a execução."""
    try:
        with sessoes.begin() as sessao:
            sessao.add(
                IntegracaoExecucaoEtapa(
                    execucao_id=execucao_id, nivel=nivel, mensagem=mensagem[:TAMANHO_MENSAGEM]
                )
            )
    except SQLAlchemyError as erro:
        log.warning("execucao=%s etapa não registrada: %s", execucao_id, type(erro).__name__)


def listar_etapas(sessao: Session, execucao_id: int, limite: int) -> list[IntegracaoExecucaoEtapa]:
    """Da mais recente para a mais antiga."""
    return list(
        sessao.scalars(
            select(IntegracaoExecucaoEtapa)
            .where(IntegracaoExecucaoEtapa.execucao_id == execucao_id)
            .order_by(IntegracaoExecucaoEtapa.id.desc())
            .limit(limite)
        )
    )


def formatar_duracao(segundos: float) -> str:
    total = max(0, int(segundos))
    if total < 60:
        return f"{total} s"
    if total < 3600:
        return f"{total // 60} min"
    return f"{total // 3600} h {total % 3600 // 60} min"


def diagnosticar(
    sessao: Session, execucao: IntegracaoExecucao, ambiente: Ambiente, instante: datetime | None = None
) -> Diagnostico | None:
    """Diz se uma execução ativa está trabalhando, esperando ou parada. Nulo se já terminou."""
    momento = instante or agora()
    if execucao.status == StatusExecucao.AGUARDANDO:
        return _diagnosticar_espera(sessao, execucao, ambiente, momento)
    if execucao.status == StatusExecucao.EXECUTANDO:
        return _diagnosticar_trabalho(sessao, execucao, ambiente, momento)
    return None


def _diagnosticar_limite(
    sessao: Session, ambiente: Ambiente, momento: datetime, na_fila: str
) -> Diagnostico | None:
    """Explica a espera por vaga. Nulo se não há limite ou se ainda há vaga."""
    limite = ambiente.max_execucoes_simultaneas
    if not limite:
        return None
    sinais = sessao.scalars(
        select(IntegracaoExecucao.batimento_em).where(
            ocupa_vaga(momento, ambiente.execucao_abandonada_minutos)
        )
    ).all()
    if len(sinais) < limite:
        return None
    atingido = f"{na_fila} O limite de {limite} execução(ões) ao mesmo tempo foi atingido"
    recente = momento - timedelta(seconds=SEM_SINAL_SEGUNDOS)
    if sum(s is not None and s >= recente for s in sinais) >= limite:
        return Diagnostico(Saude.NORMAL, f"{atingido}. Começa quando uma delas terminar.")
    return Diagnostico(
        Saude.PARADA,
        f"{atingido}, mas há execução sem sinal: o agendador dela pode ter sido fechado. Com um agendador "
        f"ligado, a vaga é liberada após {ambiente.execucao_abandonada_minutos} min sem sinal.",
    )


def _diagnosticar_espera(
    sessao: Session, execucao: IntegracaoExecucao, ambiente: Ambiente, momento: datetime
) -> Diagnostico:
    espera = (momento - execucao.criado_em).total_seconds()
    na_fila = f"Na fila há {formatar_duracao(espera)}."
    if (por_limite := _diagnosticar_limite(sessao, ambiente, momento, na_fila)) is not None:
        return por_limite
    outra = sessao.execute(
        select(IntegracaoExecucao.id, IntegracaoExecucao.batimento_em)
        .where(IntegracaoExecucao.status == StatusExecucao.EXECUTANDO)
        .order_by(IntegracaoExecucao.batimento_em.desc())
        .limit(1)
    ).first()
    if (
        outra is not None
        and outra.batimento_em is not None
        and (momento - outra.batimento_em).total_seconds() <= SEM_SINAL_SEGUNDOS
    ):
        return Diagnostico(Saude.NORMAL, f"{na_fila} Começa depois da execução {outra.id}.")
    if espera > max(ESPERA_MINIMA_SEGUNDOS, 3 * ambiente.intervalo_agendador_segundos):
        return Diagnostico(
            Saude.PARADA,
            f"{na_fila} O agendador parece desligado. Inicie-o no servidor com: integracao agendador",
        )
    return Diagnostico(Saude.NORMAL, f"{na_fila} Começa em instantes.")


def _diagnosticar_trabalho(
    sessao: Session, execucao: IntegracaoExecucao, ambiente: Ambiente, momento: datetime
) -> Diagnostico:
    etapas = listar_etapas(sessao, execucao.id, 1)
    inicio = execucao.inicio_em or execucao.criado_em
    desde = etapas[0].ocorrido_em if etapas else inicio
    etapa = etapas[0].mensagem if etapas else None
    sem_sinal = (momento - max(execucao.batimento_em or inicio, desde)).total_seconds()
    na_etapa = (momento - desde).total_seconds()
    if sem_sinal > SEM_SINAL_SEGUNDOS:
        return Diagnostico(
            Saude.PARADA,
            f"Sem sinal do agendador há {formatar_duracao(sem_sinal)}: ele pode ter sido fechado. "
            f"Com o agendador ligado, a execução é encerrada após {ambiente.execucao_abandonada_minutos} "
            "min sem sinal, e os arquivos seguem na próxima.",
            etapa,
        )
    tempos = f"Trabalhando há {formatar_duracao((momento - inicio).total_seconds())}"
    if na_etapa > ETAPA_LONGA_SEGUNDOS:
        return Diagnostico(
            Saude.ATENCAO,
            f"{tempos}, mas na mesma etapa há {formatar_duracao(na_etapa)}. Pode ser um arquivo grande ou "
            "um servidor lento. Se não avançar, cancele e execute de novo.",
            etapa,
        )
    return Diagnostico(Saude.NORMAL, f"{tempos}. Nesta etapa há {formatar_duracao(na_etapa)}.", etapa)
