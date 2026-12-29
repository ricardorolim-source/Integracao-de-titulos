"""Localiza, confere e lê os arquivos da pasta de entrada.

Na dúvida, para: um arquivo de outro dia ou pela metade faria baixar ou devolver parcelas por engano.
"""

import csv
import hashlib
import io
import sys
import zipfile
import zlib
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from ..erros import ErroOperacao
from ..parsers.texto import TAMANHO_MAXIMO_CELULA, LinhasJuntadas
from .campos import data_do_nome
from .parametros import TODOS_OS_CSV, ArquivoCsv, ListasClientes, aceita_nome
from .parametros_base import EXTENSAO, ArquivoBase, ArquivoLido
from .planilha import Aba, PlanilhaInvalida, ler_abas
from .tratamento import LINHAS_DO_EXCEL
from .valores import digitos

BLOCO = 1024 * 1024
EXPANSAO_MAXIMA = 200 * 1024 * 1024
DO_WINDOWS = ("thumbs.db", "desktop.ini")
NOMES_NA_MENSAGEM = 5


@dataclass(frozen=True)
class Entrada:
    """Um CSV ou um Excel, solto ou dentro de um ZIP."""

    caminho: Path
    interno: str | None = None
    formato_data: str = "dd_mm_aa"  # a data no nome; "nenhuma_data" se ele não diz o dia
    descompactado: int = EXPANSAO_MAXIMA  # o máximo de um Excel aberto, em bytes

    @property
    def nome(self) -> str:
        return self.caminho.name

    @property
    def data_no_nome(self) -> date | None:
        if self.formato_data == "nenhuma_data":
            return None
        return data_do_nome(self.interno or "", self.formato_data) or data_do_nome(
            self.nome, self.formato_data
        )

    @property
    def data_do_arquivo(self) -> date:
        return datetime.fromtimestamp(self.caminho.stat().st_mtime).date()


def _na_pasta(pasta: Path) -> list[Path]:
    if not pasta.is_dir():
        return []
    # "~$" é a marca do Excel para um arquivo aberto.
    return [p for p in sorted(pasta.iterdir()) if p.is_file() and not p.name.startswith(("~$", "."))]


def _listar(
    pasta: Path, limite: int, nomes: tuple[str, ...], formato_data: str, formato: str, descompactado: int
) -> list[Entrada]:
    achadas = []
    for caminho in _na_pasta(pasta):
        extensao = caminho.suffix.lower()
        if extensao not in (EXTENSAO[formato], ".zip") or not aceita_nome(caminho.name, nomes):
            continue
        if extensao == ".zip":
            interno = _interno_do_zip(caminho, limite, EXTENSAO[formato], nomes)
            achadas.append(Entrada(caminho, interno, formato_data, descompactado))
            continue
        if caminho.stat().st_size > limite:
            raise _invalida(caminho.name, "passa do limite de tamanho (INTEG_MAX_ARQUIVO_MB).")
        achadas.append(Entrada(caminho, None, formato_data, descompactado))
    return achadas


def com_outro_nome(pasta: Path, nomes: tuple[str, ...], formato: str = "csv") -> list[str]:
    """Os arquivos da pasta que não são usados porque o nome não está nas regras."""
    extensoes = (EXTENSAO[formato], ".zip")
    return [
        p.name for p in _na_pasta(pasta) if p.suffix.lower() in extensoes and not aceita_nome(p.name, nomes)
    ]


def _interno_do_zip(caminho: Path, limite: int, extensao: str, nomes: tuple[str, ...]) -> str:
    """O arquivo de dentro. Se há vários, o que tem um dos nomes das regras."""
    try:
        with zipfile.ZipFile(caminho) as pacote:
            internos = [i for i in pacote.infolist() if i.filename.lower().endswith(extensao)]
    except (zipfile.BadZipFile, OSError):
        raise _invalida(caminho.name, "não abre. Peça o reenvio.") from None
    if len(internos) > 1:
        internos = [i for i in internos if aceita_nome(Path(i.filename).name, nomes)]
    if len(internos) != 1:
        tipo = "CSV" if extensao == ".csv" else "Excel"
        raise _invalida(caminho.name, f"precisa ter um único {tipo} dentro, ou só um com o nome das regras.")
    if internos[0].file_size > limite:
        raise _invalida(caminho.name, "passa do limite de tamanho (INTEG_MAX_ARQUIVO_MB).")
    return internos[0].filename


def localizar(
    pasta: Path,
    dia: date,
    limite: int,
    confirmar_data: bool = False,
    nomes: tuple[str, ...] = TODOS_OS_CSV,
    formato_data: str = "dd_mm_aa",
    formato: str = "csv",
    descompactado: int = EXPANSAO_MAXIMA,
) -> list[Entrada]:
    """Os arquivos do dia com um dos `nomes`, sem as cópias iguais. Vazio se a pasta não tem nenhum.

    Vale a data do nome, em `formato_data`. Sem ela, vale a do arquivo, que `confirmar_data` dispensa.
    Se são vários, são partes da mesma entrada: na dúvida sobre alguma, para.
    """
    achadas = _listar(pasta, limite, nomes, formato_data, formato, descompactado)
    como = "" if formato_data == "nenhuma_data" else f", ou acerte a data no nome ({formato_data})"
    if not achadas:
        if outros := [p.name for p in _na_pasta(pasta) if p.name.casefold() not in DO_WINDOWS]:
            raise ErroOperacao(
                "ENTRADA_COM_OUTRO_NOME",
                f"Em {pasta.resolve()} há {listar_nomes(outros)}, mas nenhum arquivo com o nome das regras: "
                f"{' ou '.join(nomes)}. Corrija o nome do arquivo ou as regras.",
            )
        return []

    def vale(entrada: Entrada) -> bool:
        if entrada.data_no_nome is not None:
            return entrada.data_no_nome == dia
        return entrada.data_do_arquivo == dia or confirmar_data

    # De duas cópias iguais, fica a que vale para o dia e, depois, a que não está em ZIP.
    entradas = _sem_copias(sorted(achadas, key=lambda e: (not vale(e), e.interno is not None, e.nome)))
    datadas = [e for e in entradas if e.data_no_nome is not None]
    do_dia = [e for e in datadas or entradas if vale(e)]
    if not do_dia:
        raise ErroOperacao(
            "ENTRADA_DE_OUTRO_DIA", f"A pasta '{pasta.name}' não tem arquivo de {dia:%d/%m/%Y}."
        )
    if sobrando := [e.nome for e in entradas if e not in do_dia]:
        raise ErroOperacao(
            "ENTRADA_DE_OUTRO_DIA",
            f"Na pasta '{pasta.name}', há arquivo que não é ou pode não ser de {dia:%d/%m/%Y}: "
            f"{listar_nomes(sobrando)}. Retire o que não for do dia{como}.",
        )
    if not datadas and len({e.data_do_arquivo for e in do_dia}) > 1:  # a confirmação aceitaria uma sobra
        raise ErroOperacao(
            "ENTRADA_DE_OUTRO_DIA",
            f"Os arquivos da pasta '{pasta.name}' foram gravados em dias diferentes: "
            f"{listar_nomes([e.nome for e in do_dia])}. Deixe só os do batimento{como}.",
        )
    # CSV e ZIP diferentes, ou o mesmo nome em dois ZIP, são um reenvio: um deles é velho.
    internos = [e.interno for e in do_dia if e.interno is not None]
    if (internos and len(internos) < len(do_dia)) or len(set(internos)) < len(internos):
        raise ErroOperacao(
            "ENTRADA_AMBIGUA",
            f"A pasta '{pasta.name}' tem arquivos diferentes para {dia:%d/%m/%Y}. Deixe só o certo.",
        )
    return sorted(do_dia, key=lambda e: e.nome)


def listar_nomes(nomes: list[str]) -> str:
    mostrados = ", ".join(nomes[:NOMES_NA_MENSAGEM])
    resto = len(nomes) - NOMES_NA_MENSAGEM
    return f"{mostrados} e mais {resto}" if resto > 0 else mostrados


def _sem_copias(entradas: list[Entrada]) -> list[Entrada]:
    unicas: list[Entrada] = []
    for entrada in entradas:
        if not any(_iguais(entrada, outra) for outra in unicas):
            unicas.append(entrada)
    return unicas


def _iguais(uma: Entrada, outra: Entrada) -> bool:
    return _tamanho_e_crc(uma)[0] == _tamanho_e_crc(outra)[0] and _crc(uma) == _crc(outra)


def _tamanho_e_crc(entrada: Entrada) -> tuple[int, int | None]:
    if entrada.interno is None:
        return entrada.caminho.stat().st_size, None
    with zipfile.ZipFile(entrada.caminho) as aberto:
        interno = aberto.getinfo(entrada.interno)
    return interno.file_size, interno.CRC


def _crc(entrada: Entrada) -> int:
    guardado = _tamanho_e_crc(entrada)[1]
    if guardado is not None:
        return guardado
    conta = 0
    with entrada.caminho.open("rb") as arquivo:
        while bloco := arquivo.read(BLOCO):
            conta = zlib.crc32(bloco, conta)
    return conta


def exigir(entradas: list[Entrada], pasta: Path, nomes: tuple[str, ...]) -> list[Entrada]:
    if not entradas:
        raise ErroOperacao(
            "ENTRADA_AUSENTE",
            f"Falta o arquivo da pasta '{pasta.name}' ({' ou '.join(nomes)}). "
            f"Coloque-o em {pasta.resolve()}.",
        )
    return entradas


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
    if isinstance(layout, ArquivoLido) and layout.formato_base == "excel":
        yield from _ler_excel(entrada, layout, colunas or {})
        return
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
            if isinstance(layout, ArquivoLido) and layout.cabecalho_repetido == "numerar":
                cabecalho = _numerar(cabecalho)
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


SEM_TITULO = "\0"  # não pode ser o título de uma coluna
COM_VALOR = ("VALOR", "VALOR ORIGINAL", "RECEBIDO")


def _ler_excel(entrada: Entrada, layout: ArquivoLido, colunas: dict[str, str]) -> Iterator[list[str]]:
    # O Excel aceita quebra de linha no título, e a planilha já o entrega com um espaço só.
    colunas = {c: " ".join(titulo.split()) for c, titulo in colunas.items()}
    aba = Aba(
        layout.aba_base,
        layout.linha_cabecalho,
        layout.formato_valor,
        tuple(p for p, coluna in enumerate(colunas) if coluna in COM_VALOR),
        # A que completa divide com a da base a coluna da ligação: a semelhança não diz nada.
        confere_as_outras=isinstance(layout, ArquivoBase),
    )

    def achar(cabecalho: list[str]) -> list[int]:
        if layout.cabecalho_repetido == "numerar":
            cabecalho = _numerar(cabecalho)
        # Uma coluna sem título não é uma coluna nova.
        titulos = [c or SEM_TITULO for c in cabecalho]
        outras = layout.aceitar_outras_colunas
        achadas = _posicoes(entrada.nome, titulos, colunas, outras)
        return achadas if achadas is not None else list(range(len(titulos)))

    yield list(colunas)
    try:
        origem = entrada.caminho
        if entrada.interno is not None:
            with zipfile.ZipFile(entrada.caminho) as pacote:
                origem = pacote.read(entrada.interno)
        yield from ler_abas(origem, entrada.descompactado, aba, achar)
    except PlanilhaInvalida as erro:
        raise _invalida(entrada.nome, str(erro)) from None
    except (zipfile.BadZipFile, zlib.error, OSError, RuntimeError):
        raise _invalida(entrada.nome, "não foi possível ler o arquivo inteiro.") from None


def _numerar(cabecalho: list[str]) -> list[str]:
    """O segundo título igual vira `Nome (2)`; o terceiro, `Nome (3)`."""
    vezes: Counter[str] = Counter()
    numerado = []
    for titulo in cabecalho:
        vezes[titulo] += 1
        numerado.append(f"{titulo} ({vezes[titulo]})" if titulo and vezes[titulo] > 1 else titulo)
    return numerado


def _titulo_no_arquivo(pedido: str, cabecalho: list[str]) -> str | None:
    """O título do arquivo que atende: o texto igual ou, com asterisco no fim, o que começa por ele.

    Com vários, separados por barra vertical, vale o que existir. None se nenhum ou mais de um serve.
    """
    if cabecalho.count(pedido) == 1:
        return pedido
    achados = []
    for nome in map(str.strip, pedido.split("|")):
        if len(nome) > 1 and nome.endswith("*"):
            achados += [c for c in cabecalho if c.startswith(nome[:-1])]
        elif nome:
            achados += [c for c in cabecalho if c == nome]
    return achados[0] if len(achados) == 1 else None


def _posicoes(
    nome: str, cabecalho: list[str], colunas: dict[str, str], aceitar_outras: bool
) -> list[int] | None:
    """Onde está cada coluna no arquivo; -1 para a que ele não tem. None se já estão na ordem."""
    achados = {c: _titulo_no_arquivo(c, cabecalho) for c in colunas.values() if c}
    if faltando := sorted(c for c, titulo in achados.items() if titulo is None):
        raise _invalida(nome, f"o cabeçalho mudou; precisa ter, uma vez cada: {', '.join(faltando)}.")
    if not aceitar_outras and (sobrando := len({*cabecalho} - {*achados.values(), SEM_TITULO})):
        raise _invalida(nome, f"o cabeçalho mudou; tem {sobrando} coluna(s) que não estão nas regras.")
    posicoes = [cabecalho.index(achados[c]) if c else -1 for c in colunas.values()]
    return None if posicoes == list(range(len(cabecalho))) else posicoes


def ler_partes(
    entradas: list[Entrada],
    layout: ArquivoCsv,
    colunas: dict[str, str],
    chave_e_situacao: Callable[[list[str]], tuple[str, str]],
    avisos: list[str],
    repeticao: float,
    preparar: Callable[[list[str]], list[str]] | None = None,
) -> Iterator[list[str]]:
    """As linhas de todos os arquivos, em sequência e sem os cabeçalhos.

    Poucas chaves em dois arquivos são repetições comuns, que o tratamento registra: vai um aviso. Muitas, ou
    uma com outra situação, param tudo: seria uma versão velha junto da nova, e não outra parte.
    `repeticao` é o máximo em comum, em % do menor arquivo. `preparar` ajusta cada linha.
    """
    de_onde: dict[str, tuple[int, str]] = {}
    tamanhos: list[int] = []
    for posicao, entrada in enumerate(entradas):
        linhas = ler_linhas(entrada, layout, colunas)
        next(linhas)
        if preparar:
            linhas = map(preparar, linhas)
        if len(entradas) == 1:
            yield from linhas
            return
        lidas, em_comum = 0, Counter()
        for linha in linhas:
            lidas += 1
            chave, situacao = chave_e_situacao(linha)
            if chave:
                anterior, antes = de_onde.setdefault(chave, (posicao, sys.intern(situacao)))
                if anterior != posicao:
                    em_comum[anterior] += 1
                    if antes != situacao:
                        raise ErroOperacao(
                            "ENTRADA_REPETIDA",
                            f"{entradas[anterior].nome} e {entrada.nome} têm a mesma parcela com situações "
                            f"diferentes (registro {lidas} do segundo). Se um deles é uma versão antiga, "
                            "retire-o da pasta.",
                        )
            yield linha
        for anterior, quantas in em_comum.items():
            if quantas > min(lidas, tamanhos[anterior]) * repeticao / 100:
                raise ErroOperacao(
                    "ENTRADA_REPETIDA",
                    f"{entradas[anterior].nome} e {entrada.nome} têm {quantas} parcela(s) em comum. Se um "
                    "deles é uma versão antiga, retire-o da pasta.",
                )
            avisos.append(
                f"{entradas[anterior].nome} e {entrada.nome} têm {quantas} parcela(s) em comum. Confira se "
                "nenhum deles é uma versão antiga."
            )
        if lidas in (LINHAS_DO_EXCEL, LINHAS_DO_EXCEL - 1):
            raise _invalida(entrada.nome, "parece ter sido cortado pelo Excel. Use o original.")
        tamanhos.append(lidas)


def ler_listas(entradas: list[Entrada], regras: ListasClientes, aceitar_vazia: bool) -> frozenset[str]:
    """Os clientes de todas as listas. Uma vazia pode ser relatório que falhou: sem aceitar, nenhuma vale."""
    listas = [ler_documentos(e, regras) for e in entradas]
    return frozenset().union(*listas) if aceitar_vazia or all(listas) else frozenset()


def ler_documentos(entrada: Entrada, regras: ListasClientes) -> frozenset[str]:
    """CPF/CNPJ, só com números, de uma lista de clientes (judiciais ou com acordo)."""
    colunas = regras.colunas_documento
    linhas = ler_linhas(entrada, regras.layout)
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
