"""Tipos e conferências usados em mais de uma parte das regras do batimento."""

import re
from collections.abc import Iterable
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import StringConstraints

from .colunas import COLUNAS_BASE

Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
NomeCurto = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,29}$")
]
DelimitadorComum = Literal[";", ",", "|", "\t"]
# O nome de cada formato diz como a data aparece: d é dia, m é mês e a é ano.
DataNoNome = Literal["dd_mm_aa", "dd_mm_aaaa", "ddmmaaaa", "aaaa-mm-dd", "aaaa_mm_dd", "aaaammdd"]
DATAS_NO_NOME = {
    "dd_mm_aa": ("%d_%m_%y", r"(?<=_)\d\d_\d\d_\d\d"),
    "dd_mm_aaaa": ("%d_%m_%Y", r"(?<!\d)\d\d_\d\d_\d{4}"),
    "ddmmaaaa": ("%d%m%Y", r"(?<!\d)\d{8}"),
    "aaaa-mm-dd": ("%Y-%m-%d", r"(?<!\d)\d{4}-\d\d-\d\d"),
    "aaaa_mm_dd": ("%Y_%m_%d", r"(?<!\d)\d{4}_\d\d_\d\d"),
    "aaaammdd": ("%Y%m%d", r"(?<!\d)\d{8}"),
}


def sem_repetir(itens: tuple[str, ...]) -> tuple[str, ...]:
    if len(set(itens)) != len(itens):
        raise ValueError("há um valor repetido")
    return itens


def da_base(colunas: tuple[str, ...]) -> tuple[str, ...]:
    exigir_conhecidas(colunas, COLUNAS_BASE)
    return sem_repetir(colunas)


def exigir_conhecidas(colunas: Iterable[str], possiveis: Iterable[str]) -> None:
    if sobrando := [c for c in colunas if c not in possiveis]:
        raise ValueError(f"o sistema não tem a coluna {', '.join(sobrando)}")


def data_do_nome(nome: str, formato: str) -> date | None:
    """A data escrita no nome do arquivo, no formato pedido. None se não há, ou se não é uma data."""
    escrita, procurada = DATAS_NO_NOME[formato]
    achada = re.search(rf"{procurada}(?!\d)", nome, re.ASCII)
    try:
        return datetime.strptime(achada[0], escrita).date() if achada else None
    except ValueError:
        return None
