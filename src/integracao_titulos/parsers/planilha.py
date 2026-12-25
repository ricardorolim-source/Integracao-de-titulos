"""Leitura de XLSX. Usa os valores calculados gravados no arquivo; fórmulas não são executadas."""

import re
import zipfile
from dataclasses import replace
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import BinaryIO

from openpyxl import load_workbook
from openpyxl.workbook import Workbook

from ..ambiente import MEGABYTE, Limites
from ..configuracao import LeituraXlsx
from ..erros import ErroArquivo, ErroEstrutura
from ..motor.regras import Valor, como_texto
from .base import Problema, Registro, exigir_cabecalho, exigir_estrutura, exigir_limite, montar_registro

DIGITOS_EXCEL = 15
# Formatos feitos só de zeros e literais, como 00000 ou 000\\.000\\.000\\-00; "0.00" não entra.
LITERAL_DO_FORMATO = re.compile(r'\\.|"[^"]*"')
FORMATO_COM_ZEROS = re.compile(r'(?:0|\\.|"[^"]*"|[-/() ])+')
MAXIMO_LINHAS_EXCEL = 1_048_576
MAXIMO_COLUNAS = 1_024
MAXIMO_CELULAS = 10_000_000
MAXIMO_TEXTOS_BYTES = 50 * MEGABYTE


def ler_xlsx(caminho: Path, leitura: LeituraXlsx, limites: Limites) -> list[Registro]:
    conferir_pacote(caminho, limites.xlsx_descompactado)
    try:
        # Objetos de arquivo, e não o caminho: o openpyxl recusa caminhos sem a extensão .xlsx.
        with caminho.open("rb") as a, caminho.open("rb") as b:
            # Uma leitura traz os valores e a outra as fórmulas, para achar fórmula sem resultado.
            valores = load_workbook(a, read_only=True, data_only=True)
            formulas = load_workbook(b, read_only=True, data_only=False)
            return _ler_aba(
                _escolher_aba(valores, leitura), _escolher_aba(formulas, leitura), leitura, limites
            )
    except ErroArquivo:
        raise
    except Exception:  # noqa: BLE001 - o openpyxl falha de muitas formas, e a mensagem pode trazer o valor
        raise ErroArquivo("XLSX_INVALIDO", "A planilha está corrompida ou protegida.") from None


def conferir_pacote(caminho: Path | BinaryIO, max_descompactado: int) -> None:
    if not zipfile.is_zipfile(caminho):
        raise ErroArquivo(
            "CONTEUDO_DIVERGENTE", "O conteúdo não é uma planilha XLSX (ou está protegida por senha)."
        )
    with zipfile.ZipFile(caminho) as pacote:
        membros = pacote.infolist()
    textos = sum(m.file_size for m in membros if m.filename == "xl/sharedStrings.xml")
    if sum(m.file_size for m in membros) > max_descompactado or textos > MAXIMO_TEXTOS_BYTES:
        raise ErroArquivo("EXPANSAO_EXCESSIVA", "A planilha descompactada excede o limite configurado.")
    if "xl/workbook.xml" not in {m.filename for m in membros}:
        raise ErroArquivo("CONTEUDO_DIVERGENTE", "O pacote ZIP não contém uma planilha XLSX.")


def _escolher_aba(livro: Workbook, leitura: LeituraXlsx):  # noqa: ANN202 - tipo interno do openpyxl
    nomes = [aba.title for aba in livro.worksheets]
    if leitura.aba is None and len(nomes) != 1:
        raise ErroEstrutura("ABA_AMBIGUA", f"A planilha tem {len(nomes)} abas; informe 'aba' no layout.")
    if leitura.aba is not None and leitura.aba not in nomes:
        raise ErroEstrutura("ABA_AUSENTE", f"A aba '{leitura.aba}' não existe na planilha.")
    aba = livro[leitura.aba or nomes[0]]
    aba.reset_dimensions()  # A dimensão gravada pode estar errada e truncar a leitura.
    return aba


def _ler_aba(aba_valores, aba_formulas, leitura: LeituraXlsx, limites: Limites) -> list[Registro]:  # noqa: ANN001
    registros: list[Registro] = []
    aguarda_cabecalho = leitura.cabecalho
    total_celulas = 0
    inicio = leitura.linhas_ignoradas + 1
    pares = zip(aba_valores.iter_rows(min_row=inicio), aba_formulas.iter_rows(min_row=inicio), strict=True)
    for numero, (linha_valores, linha_formulas) in enumerate(pares, start=inicio):
        # O openpyxl cria as linhas e células que faltam: um arquivo minúsculo pode declarar bilhões.
        total_celulas += len(linha_valores)
        if (
            numero > MAXIMO_LINHAS_EXCEL
            or max(len(linha_valores), len(linha_formulas)) > MAXIMO_COLUNAS
            or total_celulas > MAXIMO_CELULAS
        ):
            raise ErroArquivo("PLANILHA_EXTENSA", "A planilha declara linhas ou colunas em excesso.")
        celulas = [ler_celula(c) for c in linha_valores]
        tem_formula = [c.data_type == "f" for c in linha_formulas]
        while celulas and celulas[-1] is None and not tem_formula[len(celulas) - 1]:
            celulas.pop()
        if not any(como_texto(c) for c in celulas) and not any(tem_formula):
            continue
        if aguarda_cabecalho:
            exigir_cabecalho([como_texto(c) or "" for c in celulas], leitura)
            aguarda_cabecalho = False
            continue
        # Células vazias no fim da linha não são gravadas; completa até a largura do layout.
        celulas += [None] * (len(leitura.colunas) - len(celulas))
        registro = montar_registro(numero, celulas, leitura)
        problemas = _problemas_de_celula(linha_valores, tem_formula, leitura.colunas)
        registros.append(replace(registro, problemas=registro.problemas + problemas))
        exigir_limite(len(registros), limites.registros)
    if aguarda_cabecalho:
        exigir_cabecalho(None, leitura)
    exigir_estrutura(registros)
    return registros


def _problemas_de_celula(celulas, tem_formula: list[bool], colunas: tuple[str, ...]) -> tuple[Problema, ...]:  # noqa: ANN001
    problemas = []
    for celula, formula, coluna in zip(celulas, tem_formula, colunas, strict=False):
        if celula.data_type == "e":
            problemas.append(Problema("CELULA_COM_ERRO", "A célula contém um erro do Excel.", coluna))
        # Tipo "str" sem valor é uma fórmula calculada cujo resultado é texto vazio: legítimo.
        elif formula and celula.value is None and celula.data_type != "str":
            mensagem = "Fórmula sem valor calculado; abra e salve a planilha no Excel."
            problemas.append(Problema("FORMULA_SEM_VALOR", mensagem, coluna))
    return tuple(problemas)


def ler_celula(celula) -> Valor:  # noqa: ANN001
    """Preserva os zeros que o formato da célula exibe (123 com formato 00000 é lido como 00123)."""
    valor = _converter(celula.value)
    if not isinstance(valor, Decimal) or valor < 0 or valor != valor.to_integral_value():
        return valor
    formato = celula.number_format.split(";")[0]
    if not FORMATO_COM_ZEROS.fullmatch(formato):
        return valor
    largura = LITERAL_DO_FORMATO.sub("", formato).count("0")
    digitos = format(valor, "f")
    return digitos.zfill(largura) if len(digitos) < largura else valor


def _converter(valor: object) -> Valor:
    if valor is None or isinstance(valor, str):
        return valor
    if isinstance(valor, bool):
        return "VERDADEIRO" if valor else "FALSO"
    if isinstance(valor, int):
        return Decimal(valor)
    if isinstance(valor, float):
        # O Excel guarda 15 dígitos significativos; o restante é ruído binário (0.1 + 0.2).
        return Decimal(f"{valor:.{DIGITOS_EXCEL}g}")
    if isinstance(valor, datetime):
        return valor.date() if valor.time() == time() else valor
    if isinstance(valor, date):
        return valor
    return str(valor)
