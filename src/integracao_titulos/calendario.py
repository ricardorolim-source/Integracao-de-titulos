"""Cálculo da próxima execução. Entradas e saídas em UTC sem fuso, como gravado no banco."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from croniter import croniter

from .configuracao import Agendamento


def proxima_execucao(agenda: Agendamento, depois_de: datetime) -> datetime:
    if agenda.intervalo_minutos is not None:
        return depois_de + timedelta(minutes=agenda.intervalo_minutos)
    local = depois_de.replace(tzinfo=UTC).astimezone(ZoneInfo(agenda.fuso))
    proxima: datetime = croniter(agenda.cron, local).get_next(datetime)
    return proxima.astimezone(UTC).replace(tzinfo=None)


def deve_executar(agenda: Agendamento, prevista: datetime, instante: datetime) -> bool:
    """Falso quando a execução está atrasada além da tolerância e a política é ignorá-la."""
    if agenda.politica_atraso == "executar_uma_vez":
        return True
    return instante - prevista <= timedelta(minutes=agenda.tolerancia_minutos)
