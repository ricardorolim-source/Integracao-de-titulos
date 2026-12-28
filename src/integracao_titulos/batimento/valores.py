"""Conversões usadas em todas as etapas do batimento."""

import re
import unicodedata
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from typing import Literal

from ..motor.regras import FalhaRegra, Telefone, cnpj_valido, cpf_valido

FormatoData = Literal["dma", "mda", "amd"]  # a ordem de dia, mês e ano
FormatoValor = Literal["virgula", "ponto"]  # o que separa os centavos
CENTAVO = Decimal("0.01")
_TELEFONE = Telefone(tipo="telefone")


def digitos(texto: str) -> str:
    return re.sub(r"[^0-9]", "", texto)


@lru_cache(maxsize=200_000)
def maiusculas(texto: str) -> str:
    """Maiúsculas, com um espaço só entre as palavras."""
    return " ".join(texto.upper().split())


def sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


@lru_cache(maxsize=1_000)
def tipo_parcela(texto: str) -> str:
    return sem_acento(maiusculas(texto))


@lru_cache(maxsize=50_000)
def ler_data(texto: str, formato: FormatoData = "dma") -> date | None:
    """Aceita aaaa-mm-dd e o formato pedido: dd/mm/aaaa, mm/dd/aaaa ou aaaammdd. None se não for uma data."""
    texto = texto.strip()
    if formato != "amd" and (achada := re.fullmatch(r"([0-9]{2})/([0-9]{2})/([0-9]{4})", texto)):
        dia, mes, ano = achada.groups()
        if formato == "mda":
            dia, mes = mes, dia
    elif achada := re.fullmatch(r"([0-9]{4})(-?)([0-9]{2})\2([0-9]{2})", texto):
        ano, hifen, mes, dia = achada.groups()
        if not hifen and formato != "amd":
            return None
    else:
        return None
    try:
        return date(int(ano), int(mes), int(dia))
    except ValueError:
        return None


def data_br(valor: date) -> str:
    return valor.strftime("%d/%m/%Y")


@lru_cache(maxsize=200_000)
def valor_vic(texto: str) -> str | None:
    """`R$ 1.234,5` vira `1234,50`. None se não for um valor."""
    limpo = re.sub(r"R\$|\s", "", texto)
    if not re.fullmatch(r"-?([0-9]{1,3}(\.[0-9]{3})+|[0-9]+)(,[0-9]+)?", limpo):
        return None
    return _duas_casas(limpo.replace(".", "").replace(",", "."))


@lru_cache(maxsize=200_000)
def valor_max(texto: str) -> str | None:
    """O MAX usa ponto nos centavos: `1005.18` vira `1005,18`."""
    limpo = re.sub(r"R\$|\s", "", texto)
    if not re.fullmatch(r"-?([0-9]{1,3}(,[0-9]{3})+|[0-9]+)(\.[0-9]+)?", limpo):
        return None
    return _duas_casas(limpo.replace(",", ""))


def ler_valor(texto: str, formato: FormatoValor) -> str | None:
    """O valor com vírgula e duas casas, seja qual for o formato do arquivo."""
    return valor_vic(texto) if formato == "virgula" else valor_max(texto)


def _duas_casas(numero: str) -> str:
    return str(Decimal(numero).quantize(CENTAVO, ROUND_HALF_UP)).replace(".", ",")


def documento_valido(numero: str) -> bool:
    return cpf_valido(numero) or cnpj_valido(numero)


def pontuar(documento: str) -> str:
    """CPF ou CNPJ com pontuação. O que não tem 11 nem 14 números fica como veio."""
    n = digitos(documento)
    if len(n) == 11:
        return f"{n[:3]}.{n[3:6]}.{n[6:9]}-{n[9:]}"
    if len(n) == 14:
        return f"{n[:2]}.{n[2:5]}.{n[5:8]}/{n[8:12]}-{n[12:]}"
    return documento.strip()


def telefone(texto: str) -> str | None:
    """Só os números, com DDD; None se não for um telefone que se possa discar."""
    try:
        numero = _TELEFONE.aplicar(texto, {})
    except FalhaRegra:
        return None
    return numero if isinstance(numero, str) else None
