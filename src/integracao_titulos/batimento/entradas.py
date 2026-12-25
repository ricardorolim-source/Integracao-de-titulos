"""Localiza, confere e lê os arquivos da pasta de entrada.

Na dúvida, para: um arquivo de outro dia ou pela metade faria baixar ou devolver parcelas por engano.
"""

import csv
import hashlib
import io
import re
import zipfile
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from ..erros import ErroOperacao
from ..parsers.texto import TAMANHO_MAXIMO_CELULA, LinhasJuntadas
from .valores import digitos

DATA_NO_NOME = re.compile(r"_([0-9]{2})_([0-9]{2})_([0-9]{2})(?![0-9])")
BLOCO = 1024 * 1024
COLUNAS_DOCUMENTO = ("CPF_CNPJ", "CPFCNPJ_CLIENTE", "CPF/CNPJ", "CPF")


@dataclass(frozen=True)
class Entrada:
    """Um CSV, solto ou dentro de um ZIP."""

    caminho: Path
    interno: str | None = None

    @property
    def nome(self) -> str:
        return self.caminho.name

    @property
    def data_no_nome(self) -> date | None:
        for nome in (self.interno, self.nome):
            if nome and (achada := DATA_NO_NOME.search(nome)):
                dia, mes, ano = map(int, achada.groups())
                try:
                    return date(2000 + ano, mes, dia)
                except ValueError:
                    return None
        return None

    @property
    def data_do_arquivo(self) -> date:
        return datetime.fromtimestamp(self.caminho.stat().st_mtime).date()


def _listar(pasta: Path, limite: int) -> list[Entrada]:
    if not pasta.is_dir():
        return []
    achadas = []
    for caminho in sorted(pasta.iterdir()):
        if caminho.suffix.lower() == ".csv" and caminho.is_file():
            if caminho.stat().st_size > limite:
                raise _invalida(caminho.name, "passa do limite de tamanho (INTEG_MAX_ARQUIVO_MB).")
            achadas.append(Entrada(caminho))
        elif caminho.suffix.lower() == ".zip" and caminho.is_file():
            achadas.append(Entrada(caminho, _csv_do_zip(caminho, limite)))
    return achadas


def _csv_do_zip(caminho: Path, limite: int) -> str:
    try:
        with zipfile.ZipFile(caminho) as pacote:
            internos = [i for i in pacote.infolist() if i.filename.lower().endswith(".csv")]
    except (zipfile.BadZipFile, OSError):
        raise _invalida(caminho.name, "não abre. Peça o reenvio.") from None
    if len(internos) != 1:
        raise _invalida(caminho.name, "precisa ter um único CSV dentro.")
    if internos[0].file_size > limite:
        raise _invalida(caminho.name, "passa do limite de tamanho (INTEG_MAX_ARQUIVO_MB).")
    return internos[0].filename


def localizar(pasta: Path, dia: date, limite: int, confirmar_data: bool = False) -> Entrada | None:
    """O arquivo do dia. None se a pasta não tem nenhum; erro se só há de outro dia.

    Vale a data do nome (_dd_mm_aa). Sem data no nome, vale a do arquivo, que `confirmar_data` dispensa.
    """
    entradas = _listar(pasta, limite)
    if not entradas:
        return None
    com_data = [e for e in entradas if e.data_no_nome is not None]
    if com_data:
        do_dia = [e for e in com_data if e.data_no_nome == dia]
    else:
        do_dia = [e for e in entradas if e.data_do_arquivo == dia or confirmar_data]
    if not do_dia:
        raise ErroOperacao(
            "ENTRADA_DE_OUTRO_DIA", f"A pasta '{pasta.name}' não tem arquivo de {dia:%d/%m/%Y}."
        )
    soltos = [e for e in do_dia if e.interno is None]
    pacotes = [e for e in do_dia if e.interno is not None]
    # O CSV ao lado do ZIP de onde saiu é normal. Se forem diferentes, um deles é velho.
    if len(soltos) > 1 or len(pacotes) > 1 or (soltos and pacotes and not _iguais(soltos[0], pacotes[0])):
        raise ErroOperacao(
            "ENTRADA_AMBIGUA",
            f"A pasta '{pasta.name}' tem arquivos diferentes para {dia:%d/%m/%Y}. Deixe só o certo.",
        )
    return (soltos or pacotes)[0]


def _iguais(solto: Entrada, pacote: Entrada) -> bool:
    with zipfile.ZipFile(pacote.caminho) as aberto:
        interno = aberto.getinfo(pacote.interno or "")
    if solto.caminho.stat().st_size != interno.file_size:
        return False
    conta = 0
    with solto.caminho.open("rb") as arquivo:
        while bloco := arquivo.read(BLOCO):
            conta = zlib.crc32(bloco, conta)
    return conta == interno.CRC


def exigir(entrada: Entrada | None, pasta: Path) -> Entrada:
    if entrada is None:
        raise ErroOperacao(
            "ENTRADA_AUSENTE", f"Falta o arquivo da pasta '{pasta.name}'. Coloque-o em {pasta.resolve()}."
        )
    return entrada


def resumo_sha256(caminho: Path) -> str:
    conta = hashlib.sha256()
    with caminho.open("rb") as arquivo:
        while bloco := arquivo.read(BLOCO):
            conta.update(bloco)
    return conta.hexdigest()


@contextmanager
def _abrir(entrada: Entrada) -> Iterator[io.TextIOWrapper]:
    if entrada.interno is None:
        with entrada.caminho.open(encoding="utf-8-sig", newline="") as texto:
            yield texto
        return
    with zipfile.ZipFile(entrada.caminho) as pacote, pacote.open(entrada.interno) as bruto:
        yield io.TextIOWrapper(bruto, encoding="utf-8-sig", newline="")


def ler_linhas(entrada: Entrada, colunas: tuple[str, ...] | None = None) -> Iterator[list[str]]:
    """Entrega o cabeçalho e depois cada linha. Linhas partidas no meio de um campo são juntadas (passo 2)."""
    csv.field_size_limit(TAMANHO_MAXIMO_CELULA)
    contador = None
    try:
        with _abrir(entrada) as texto:
            contador = LinhasJuntadas(texto, ";", len(colunas) - 1 if colunas else 0)
            leitor = csv.reader(contador, delimiter=";", strict=True)
            cabecalho = [c.strip() for c in next(leitor, [])]
            if colunas and tuple(cabecalho) != colunas:
                raise _invalida(entrada.nome, f"o cabeçalho mudou; são esperadas {len(colunas)} colunas.")
            yield cabecalho
            for linha in leitor:
                if len(linha) != len(cabecalho):
                    if not any(c.strip() for c in linha):
                        continue
                    raise _invalida(
                        entrada.nome, f"a linha {contador.lidas} não tem {len(cabecalho)} colunas."
                    )
                yield linha
    except (UnicodeDecodeError, csv.Error):
        perto = f" perto da linha {contador.lidas}" if contador else ""
        raise _invalida(entrada.nome, f"texto ou aspas inválidos{perto}.") from None
    except (zipfile.BadZipFile, OSError, RuntimeError):
        raise _invalida(entrada.nome, "não foi possível ler o arquivo inteiro.") from None


def ler_documentos(entrada: Entrada) -> frozenset[str]:
    """CPF/CNPJ, só com números, de uma lista de clientes (judiciais ou com acordo)."""
    linhas = ler_linhas(entrada)
    cabecalho = next(linhas)
    posicoes = [cabecalho.index(c) for c in COLUNAS_DOCUMENTO if c in cabecalho]
    if len(posicoes) != 1:
        raise _invalida(entrada.nome, f"precisa ter uma destas colunas: {', '.join(COLUNAS_DOCUMENTO)}.")
    documentos = set()
    for numero, linha in enumerate(linhas, start=2):
        documento = digitos(linha[posicoes[0]])
        if len(documento) not in (11, 14):
            raise _invalida(entrada.nome, f"o CPF/CNPJ do registro {numero} não tem 11 nem 14 números.")
        documentos.add(documento)
    return frozenset(documentos)


def _invalida(nome: str, motivo: str) -> ErroOperacao:
    return ErroOperacao("ENTRADA_INVALIDA", f"{nome}: {motivo}")
