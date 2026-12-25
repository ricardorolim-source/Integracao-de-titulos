"""Leitura de CSV/TXT delimitado e de TXT posicional."""

import csv
import io
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

from ..ambiente import Limites
from ..configuracao import LeituraDelimitada, LeituraPosicional
from ..erros import ErroArquivo
from ..motor.regras import vazio_para_nulo
from .base import (
    Problema,
    Registro,
    exigir_cabecalho,
    exigir_estrutura,
    exigir_limite,
    ler_texto,
    montar_registro,
)

TAMANHO_MAXIMO_CELULA = 1_000_000
LINHA_JUNTADA = Problema(
    "LINHA_JUNTADA", "Linha partida no arquivo; as partes foram juntadas com um espaço.", severidade="AVISO"
)


def ler_delimitado(caminho: Path, leitura: LeituraDelimitada, limites: Limites) -> list[Registro]:
    texto = ler_texto(caminho, leitura.codificacao)
    juntar = leitura.juntar_linhas_partidas and "\r\n" in texto
    fluxo = io.StringIO(texto, newline="")
    del texto
    for _ in range(leitura.linhas_ignoradas):
        fluxo.readline()

    csv.field_size_limit(TAMANHO_MAXIMO_CELULA)
    separadores = len(leitura.colunas) - 1 if juntar else 0
    linhas = LinhasJuntadas(fluxo, leitura.delimitador, separadores)
    leitor = csv.reader(
        linhas,
        delimiter=leitura.delimitador,
        quotechar=leitura.aspas,
        quoting=csv.QUOTE_NONE if leitura.aspas is None else csv.QUOTE_MINIMAL,
        strict=True,
    )
    registros: list[Registro] = []
    aguarda_cabecalho = leitura.cabecalho
    try:
        while True:
            linha = leitura.linhas_ignoradas + linhas.lidas + 1
            juntadas = linhas.juntadas
            celulas = next(leitor, None)
            if celulas is None:
                break
            if not any(c.strip() for c in celulas):
                continue
            if aguarda_cabecalho:
                exigir_cabecalho(celulas, leitura)
                aguarda_cabecalho = False
                continue
            registro = montar_registro(linha, celulas, leitura)
            if linhas.juntadas > juntadas:
                registro = replace(registro, problemas=(*registro.problemas, LINHA_JUNTADA))
            registros.append(registro)
            exigir_limite(len(registros), limites.registros)
    except csv.Error as erro:
        linha = leitura.linhas_ignoradas + linhas.lidas
        raise ErroArquivo(
            "CSV_INVALIDO", f"Aspas ou delimitadores inconsistentes perto da linha {linha}."
        ) from erro
    if aguarda_cabecalho:
        exigir_cabecalho(None, leitura)
    exigir_estrutura(registros)
    return registros


class LinhasJuntadas:
    """Entrega as linhas ao leitor de CSV e conta as linhas físicas consumidas.

    Uma linha encerrada só por LF e com menos de `separadores` delimitadores está partida no meio de
    um campo: o LF vira espaço e a leitura continua. Zero desliga a junção.
    """

    def __init__(self, fluxo: io.StringIO, delimitador: str, separadores: int) -> None:
        self._fluxo = fluxo
        self._delimitador = delimitador
        self._separadores = separadores
        self.lidas = 0
        self.juntadas = 0

    def __iter__(self) -> Iterator[str]:
        pedacos: list[str] = []
        encontrados = 0
        for linha in self._fluxo:
            self.lidas += 1
            if self._separadores:
                encontrados += linha.count(self._delimitador)
                so_lf = linha.endswith("\n") and not linha.endswith("\r\n")
                em_branco = not pedacos and not linha.strip()
                if so_lf and encontrados < self._separadores and not em_branco:
                    pedacos.append(linha[:-1] + " ")
                    continue
                encontrados = 0
            if pedacos:
                self.juntadas += 1
                yield "".join((*pedacos, linha))
                pedacos.clear()
            else:
                yield linha
        if pedacos:
            yield "".join(pedacos)


def ler_posicional(caminho: Path, leitura: LeituraPosicional, limites: Limites) -> list[Registro]:
    linhas = ler_texto(caminho, leitura.codificacao).split("\n")
    registros: list[Registro] = []
    for numero, linha in enumerate(linhas, start=1):
        if numero > leitura.linhas_ignoradas and linha.strip():
            registros.append(_fatiar(numero, linha.rstrip("\r"), leitura))
            exigir_limite(len(registros), limites.registros)
    exigir_estrutura(registros)
    return registros


def _fatiar(numero: int, linha: str, leitura: LeituraPosicional) -> Registro:
    curta_aceita = leitura.aceitar_linha_curta and len(linha) < leitura.comprimento_linha
    problemas: tuple[Problema, ...] = ()
    if len(linha) != leitura.comprimento_linha and not curta_aceita:
        mensagem = f"Linha com {len(linha)} caracteres; o layout define {leitura.comprimento_linha}."
        problemas = (Problema("COMPRIMENTO_LINHA", mensagem),)
    valores = {
        c.nome: vazio_para_nulo(linha[c.inicio - 1 : c.inicio - 1 + c.tamanho]) for c in leitura.colunas
    }
    return Registro(numero, valores, problemas, truncado=len(linha) < leitura.comprimento_linha)
