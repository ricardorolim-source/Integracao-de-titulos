"""Seleção do conector conforme o tipo da origem."""

from ..configuracao import Origem, OrigemDiretorio
from .base import Conector, ItemRemoto
from .diretorio import ConectorDiretorio
from .sftp import ConectorSftp

__all__ = ["Conector", "ItemRemoto", "criar_conector"]


def criar_conector(origem: Origem) -> Conector:
    if isinstance(origem, OrigemDiretorio):
        return ConectorDiretorio(origem)
    return ConectorSftp(origem)
