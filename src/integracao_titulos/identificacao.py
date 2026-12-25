"""Escolha do layout do arquivo. Na dúvida, o arquivo não é transformado."""

from collections.abc import Sequence
from datetime import date
from pathlib import Path

from .ambiente import Limites
from .configuracao import Layout
from .erros import ErroArquivo, ErroEstrutura
from .parsers import ler_arquivo
from .parsers.base import Registro


class LayoutAmbiguo(ErroEstrutura):
    """Mais de um layout serve: exige decisão de uma pessoa."""


def selecionar_candidatos(layouts: Sequence[Layout], nome: str, referencia: date) -> list[Layout]:
    """A versão mais recente já iniciada de cada layout, se não venceu e aceita o nome do arquivo.

    Quando a versão mais recente vence, a anterior não volta a valer.
    """
    atuais: dict[str, Layout] = {}
    for layout in sorted(layouts, key=lambda x: x.versao):
        if layout.vigencia_inicio <= referencia:
            atuais[layout.nome] = layout
    return [x for x in atuais.values() if x.vigente_em(referencia) and x.identificacao.aceita(nome)]


def identificar(
    candidatos: Sequence[Layout], caminho: Path, limites: Limites
) -> tuple[Layout, list[Registro]]:
    if not candidatos:
        raise ErroEstrutura("LAYOUT_NAO_IDENTIFICADO", "Nenhum layout vigente aceita o nome deste arquivo.")
    if len(candidatos) == 1:
        return candidatos[0], ler_arquivo(caminho, candidatos[0].leitura, limites)

    compativeis = []
    for layout in candidatos:
        try:
            compativeis.append((layout, ler_arquivo(caminho, layout.leitura, limites)))
        except ErroArquivo:
            continue
    nomes = ", ".join(f"{x.nome} v{x.versao}" for x in candidatos)
    if not compativeis:
        raise ErroEstrutura(
            "LAYOUT_NAO_IDENTIFICADO", f"A estrutura não corresponde a nenhum layout: {nomes}."
        )
    if len(compativeis) > 1:
        nomes = ", ".join(f"{x.nome} v{x.versao}" for x, _ in compativeis)
        raise LayoutAmbiguo(
            "LAYOUT_AMBIGUO", f"Mais de um layout é compatível: {nomes}. Reprocesse escolhendo um."
        )
    return compativeis[0]
