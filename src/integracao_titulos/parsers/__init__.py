"""Seleção do parser conforme o formato do layout."""

from pathlib import Path

from ..ambiente import Limites
from ..configuracao import Leitura, LeituraDelimitada, LeituraPosicional
from .base import Registro
from .planilha import ler_xlsx
from .texto import ler_delimitado, ler_posicional


def ler_arquivo(caminho: Path, leitura: Leitura, limites: Limites) -> list[Registro]:
    if isinstance(leitura, LeituraDelimitada):
        return ler_delimitado(caminho, leitura, limites)
    if isinstance(leitura, LeituraPosicional):
        return ler_posicional(caminho, leitura, limites)
    return ler_xlsx(caminho, leitura, limites)
