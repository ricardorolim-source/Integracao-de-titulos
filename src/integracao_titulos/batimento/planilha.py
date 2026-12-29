"""Lê uma aba de Excel como se fosse um CSV: o cabeçalho e, depois, cada linha em texto."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from decimal import Decimal
from fnmatch import fnmatchcase
from io import BytesIO
from itertools import islice
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import load_workbook

from ..erros import ErroArquivo
from ..motor.regras import Valor, como_texto
from ..parsers.planilha import MAXIMO_COLUNAS, MAXIMO_LINHAS_EXCEL, conferir_pacote, ler_celula
from .valores import FormatoValor

PRECISAO_DO_EXCEL = Decimal(10) ** 15  # acima disso, o número já perdeu os últimos algarismos
type Posicoes = list[int]


class PlanilhaInvalida(Exception):
    """A mensagem pode ser mostrada: não traz valor de célula."""


@dataclass(frozen=True)
class Aba:
    nome: str  # vazio: a única que tem as colunas; com asterisco: todas as que têm
    linha_cabecalho: int
    formato_valor: FormatoValor
    colunas_valor: tuple[int, ...]  # posições, na linha entregue, que são dinheiro
    confere_as_outras: bool = True  # uma aba parecida com a escolhida, mas sem as colunas, para tudo


def ler_abas(
    origem: Path | bytes,
    limite: int,
    pedida: Aba,
    achar_colunas: Callable[[list[str]], Posicoes],
) -> Iterator[list[str]]:
    """As linhas na ordem das colunas do sistema. `achar_colunas` falha se o cabeçalho não serve."""
    try:
        conferir_pacote(BytesIO(origem) if isinstance(origem, bytes) else origem, limite)
        livro = load_workbook(
            BytesIO(origem) if isinstance(origem, bytes) else origem, read_only=True, data_only=True
        )
    except ErroArquivo as erro:
        raise PlanilhaInvalida(erro.mensagem) from None
    except Exception:  # noqa: BLE001 - o openpyxl falha de muitas formas, e a mensagem pode trazer o valor
        raise PlanilhaInvalida("está corrompida ou protegida.") from None
    try:
        for aba, posicoes, largura in _escolher(livro, pedida, achar_colunas):
            yield from _linhas(aba, posicoes, largura, pedida)
    except (BadZipFile, KeyError, ValueError, OSError):
        raise PlanilhaInvalida("não foi possível ler a planilha inteira.") from None
    finally:
        livro.close()


def _escolher(livro, pedida: Aba, achar_colunas: Callable[[list[str]], Posicoes]) -> list[tuple]:  # noqa: ANN001
    exata = bool(pedida.nome) and "*" not in pedida.nome
    procurada = (pedida.nome or "*").strip().casefold().replace("[", "[[]")
    candidatas = [a for a in livro.worksheets if fnmatchcase(a.title.strip().casefold(), procurada)]
    if not candidatas:
        raise PlanilhaInvalida(f"não tem a aba '{pedida.nome}' que está nas regras.")
    escolhidas, recusadas = [], []
    for aba in candidatas:
        aba.reset_dimensions()  # a dimensão gravada pode estar errada e cortar a leitura
        cabecalho = _cabecalho(aba, pedida.linha_cabecalho)
        try:
            escolhidas.append((aba, achar_colunas(cabecalho), len(cabecalho)))
        except Exception as erro:  # noqa: BLE001 - sem ser a aba certa, segue para a próxima
            if exata or len(candidatas) == 1:
                raise
            recusadas.append((cabecalho, erro))
    if not escolhidas:
        raise recusadas[0][1]
    # Uma aba de dados com um título trocado não pode sumir calada: levaria os títulos dela à devolução.
    certos = set(_cabecalho(escolhidas[0][0], pedida.linha_cabecalho)) - {""}
    com_nome, parecidas = procurada != "*", pedida.confere_as_outras
    for cabecalho, erro in recusadas:
        if any(cabecalho) and (com_nome or (parecidas and 2 * len(certos & {*cabecalho}) >= len(certos))):
            raise erro
    if len(escolhidas) > 1 and not pedida.nome:
        raise PlanilhaInvalida("mais de uma aba tem as colunas das regras: diga nelas qual é a certa.")
    return escolhidas


def _cabecalho(aba, linha: int) -> list[str]:  # noqa: ANN001
    celulas = next(islice(aba.iter_rows(min_row=linha, max_row=linha), 1), ())
    titulos = [" ".join(_texto(c).split()) for c in celulas]
    while titulos and not titulos[-1]:
        titulos.pop()
    return titulos


def _linhas(aba, posicoes: Posicoes, largura: int, pedida: Aba) -> Iterator[list[str]]:  # noqa: ANN001
    dinheiro = frozenset(pedida.colunas_valor)
    for numero, linha in enumerate(
        aba.iter_rows(min_row=pedida.linha_cabecalho + 1), start=pedida.linha_cabecalho + 1
    ):
        if numero > MAXIMO_LINHAS_EXCEL or len(linha) > MAXIMO_COLUNAS:
            raise PlanilhaInvalida(
                "tem linhas ou colunas demais. Apague as que estão vazias e salve de novo."
            )
        if all(c.value is None or c.value == "" for c in linha[:largura]):
            continue
        pronta = []
        for destino, posicao in enumerate(posicoes):
            if not 0 <= posicao < len(linha):
                pronta.append("")
                continue
            valor = "" if linha[posicao].data_type == "e" else ler_celula(linha[posicao])
            if isinstance(valor, Decimal) and abs(valor) >= PRECISAO_DO_EXCEL:
                raise PlanilhaInvalida(
                    f"a linha {numero} tem número com mais de 15 algarismos, e o Excel troca os últimos por "
                    "zero. Peça a coluna como texto."
                )
            pronta.append(_em_texto(valor, destino in dinheiro, pedida.formato_valor))
        yield pronta


def _em_texto(valor: Valor, dinheiro: bool, formato: FormatoValor) -> str:
    texto = como_texto(valor) or ""
    # O número da célula não tem separador: sai com o que as regras dizem que a base usa.
    return (
        texto.replace(".", ",") if dinheiro and isinstance(valor, Decimal) and formato == "virgula" else texto
    )


def _texto(celula) -> str:  # noqa: ANN001
    return "" if celula.data_type == "e" else como_texto(ler_celula(celula)) or ""
