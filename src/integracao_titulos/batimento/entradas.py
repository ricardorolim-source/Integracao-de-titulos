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
from .parametros import ArquivoCsv
from .valores import digitos

DATA_NO_NOME = re.compile(r"_([0-9]{2})_([0-9]{2})_([0-9]{2})(?![0-9])")
BLOCO = 1024 * 1024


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
def _abrir(entrada: Entrada, codificacao: str) -> Iterator[io.TextIOWrapper]:
    if entrada.interno is None:
        with entrada.caminho.open(encoding=codificacao, newline="") as texto:
            yield texto
        return
    with zipfile.ZipFile(entrada.caminho) as pacote, pacote.open(entrada.interno) as bruto:
        yield io.TextIOWrapper(bruto, encoding=codificacao, newline="")


def ler_linhas(
    entrada: Entrada, layout: ArquivoCsv | None = None, colunas: dict[str, str] | None = None
) -> Iterator[list[str]]:
    """Entrega o cabeçalho e depois cada linha.

    `colunas` diz, para cada coluna do sistema, qual é a do arquivo: a linha sai na ordem dela, com vazio no
    que o arquivo não tem (""), e as linhas partidas no meio de um campo são juntadas (passo 2).
    """
    csv.field_size_limit(TAMANHO_MAXIMO_CELULA)
    delimitador = layout.delimitador if layout else ";"
    # O utf-8-sig lê com e sem a marca do início do arquivo.
    codificacao = layout.codificacao if layout and layout.codificacao != "utf-8" else "utf-8-sig"
    contador = None
    try:
        with _abrir(entrada, codificacao) as texto:
            contador = LinhasJuntadas(texto, delimitador, 0)
            leitor = csv.reader(contador, delimiter=delimitador, strict=True)
            cabecalho = [c.strip() for c in next(leitor, [])]
            posicoes = None
            if layout and colunas:
                posicoes = _posicoes(entrada.nome, cabecalho, colunas, layout.aceitar_outras_colunas)
                contador.separadores = len(cabecalho) - 1
            yield cabecalho
            for linha in leitor:
                if len(linha) != len(cabecalho):
                    if not any(c.strip() for c in linha):
                        continue
                    raise _invalida(
                        entrada.nome, f"a linha {contador.lidas} não tem {len(cabecalho)} colunas."
                    )
                yield linha if posicoes is None else [linha[p] if p >= 0 else "" for p in posicoes]
    except (UnicodeDecodeError, csv.Error):
        perto = f" perto da linha {contador.lidas}" if contador else ""
        raise _invalida(entrada.nome, f"texto ou aspas inválidos{perto}.") from None
    except (zipfile.BadZipFile, zlib.error, OSError, RuntimeError):
        raise _invalida(entrada.nome, "não foi possível ler o arquivo inteiro.") from None


def _posicoes(
    nome: str, cabecalho: list[str], colunas: dict[str, str], aceitar_outras: bool
) -> list[int] | None:
    """Onde está cada coluna no arquivo; -1 para a que ele não tem. None se já estão na ordem."""
    pedidas = [c for c in colunas.values() if c]
    if faltando := sorted({c for c in pedidas if cabecalho.count(c) != 1}):
        raise _invalida(nome, f"o cabeçalho mudou; precisa ter, uma vez cada: {', '.join(faltando)}.")
    if not aceitar_outras and (sobrando := len(set(cabecalho) - set(pedidas))):
        raise _invalida(nome, f"o cabeçalho mudou; tem {sobrando} coluna(s) que não estão nas regras.")
    posicoes = [cabecalho.index(c) if c else -1 for c in colunas.values()]
    return None if posicoes == list(range(len(cabecalho))) else posicoes


def ler_documentos(entrada: Entrada, colunas: tuple[str, ...]) -> frozenset[str]:
    """CPF/CNPJ, só com números, de uma lista de clientes (judiciais ou com acordo)."""
    linhas = ler_linhas(entrada)
    cabecalho = next(linhas)
    posicoes = [cabecalho.index(c) for c in colunas if c in cabecalho]
    if len(posicoes) != 1:
        raise _invalida(entrada.nome, f"precisa ter uma destas colunas: {', '.join(colunas)}.")
    documentos = set()
    for numero, linha in enumerate(linhas, start=2):
        documento = digitos(linha[posicoes[0]])
        if len(documento) not in (11, 14):
            raise _invalida(entrada.nome, f"o CPF/CNPJ do registro {numero} não tem 11 nem 14 números.")
        documentos.add(documento)
    return frozenset(documentos)


def _invalida(nome: str, motivo: str) -> ErroOperacao:
    return ErroOperacao("ENTRADA_INVALIDA", f"{nome}: {motivo}")
