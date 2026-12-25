"""Planilha de clientes que não podem sair no CSV, como os casos SEM BAIXA de uma blacklist.

Na dúvida, falha: gerar o CSV sem a lista deixaria passar justamente quem deveria ser retirado.
"""

import hashlib
import re
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from .ambiente import Ambiente
from .configuracao import Layout, ListaExclusao
from .erros import ErroArquivo, ErroOperacao
from .motor.regras import cnpj_valido, como_texto, cpf_valido
from .parsers.planilha import conferir_pacote, ler_celula

DATA_NO_NOME = re.compile(r"20\d\d-\d\d-\d\d")
TAMANHO_CPF, TAMANHO_CNPJ = 11, 14
MAXIMO_LINHAS = 200_000


@dataclass(frozen=True)
class ListaLida:
    arquivo: str
    sha256: str
    clientes: int
    documentos: frozenset[str]

    def contem(self, documento: str | None) -> bool | None:
        """None quando não dá para saber: o texto não é um CPF/CNPJ que se possa procurar."""
        possiveis = documentos_possiveis(documento or "")
        return not self.documentos.isdisjoint(possiveis) if possiveis else None


def documentos_possiveis(texto: str) -> tuple[str, ...]:
    """O CPF/CNPJ sem pontuação e com os zeros à esquerda, que o Excel tira de um número.

    Um número curto pode ser CPF ou CNPJ: valem os que tiverem os dígitos verificadores certos.
    """
    limpo = re.sub(r"[\s./-]", "", texto).upper()
    # Com letras, só vale se for mesmo um CNPJ alfanumérico: "CPF" seguido de 11 dígitos também tem 14.
    if re.fullmatch(r"[0-9]{11}|[0-9]{14}", limpo) or cnpj_valido(limpo):
        return (limpo,)
    if not re.fullmatch(r"[0-9]{1,13}", limpo):
        return ()
    cpf, cnpj = limpo.rjust(TAMANHO_CPF, "0"), limpo.rjust(TAMANHO_CNPJ, "0")
    return tuple(d for d, valido in ((cpf, cpf_valido(cpf)), (cnpj, cnpj_valido(cnpj))) if valido)


def ler_exclusao(layout: Layout, ambiente: Ambiente) -> ListaLida | None:
    """Lê a planilha mais nova da pasta indicada no layout; None se o layout não usa lista."""
    lista = layout.exclusao
    if lista is None:
        return None
    try:
        caminho = _mais_nova(lista)
        if caminho.stat().st_size > ambiente.max_arquivo_bytes:
            raise _invalida(caminho.name, "passa do limite de tamanho.")
        dados = caminho.read_bytes()
    except OSError:
        raise ErroOperacao(
            "LISTA_INACESSIVEL",
            "Não foi possível abrir a pasta ou a planilha da lista de clientes a retirar.",
        ) from None
    clientes = _ler_documentos(dados, caminho.name, lista, ambiente)
    if not clientes:
        raise ErroOperacao(
            "LISTA_SEM_CLIENTES",
            f"{caminho.name}: nenhuma linha tem '{lista.valor_regra}' na coluna '{lista.coluna_regra}'.",
        )
    documentos = frozenset(d for possiveis in clientes for d in possiveis)
    return ListaLida(caminho.name, hashlib.sha256(dados).hexdigest(), len(clientes), documentos)


def _mais_nova(lista: ListaExclusao) -> Path:
    pasta = Path(lista.pasta_lista)
    achadas = [
        p
        for p in pasta.iterdir()
        if lista.aceita_nome(p.name) and not p.name.startswith("~$") and p.is_file()
    ]
    if not achadas:
        raise ErroOperacao(
            "LISTA_AUSENTE", f"Nenhuma planilha '{lista.nome_lista}' na pasta da lista de clientes a retirar."
        )
    # A data do nome vem primeiro: salvar de novo uma planilha antiga não a torna a mais nova.
    datas = {p: _data_do_nome(p.name) for p in achadas}
    if len(achadas) > 1 and None in datas.values() and any(datas.values()):
        raise ErroOperacao(
            "LISTA_AMBIGUA",
            "Só parte das planilhas tem a data AAAA-MM-DD no nome; não dá para saber qual é a mais nova.",
        )
    if any(d is not None and d > date.today() for d in datas.values()):
        raise ErroOperacao("LISTA_AMBIGUA", "Há planilha com data futura no nome. Corrija o nome dela.")
    return max(achadas, key=lambda p: (datas[p] or date.min, p.stat().st_mtime, p.name))


def _data_do_nome(nome: str) -> date | None:
    if achada := DATA_NO_NOME.search(nome):
        with suppress(ValueError):
            return date.fromisoformat(achada[0])
    return None


def _ler_documentos(
    dados: bytes, nome: str, lista: ListaExclusao, ambiente: Ambiente
) -> set[tuple[str, ...]]:
    """Um item por cliente."""
    try:
        conferir_pacote(BytesIO(dados), ambiente.limites.xlsx_descompactado)
        livro = load_workbook(BytesIO(dados), read_only=True, data_only=True)
        nomes = [aba.title for aba in livro.worksheets]
        escolhida = lista.aba_lista or (nomes[0] if len(nomes) == 1 else None)
        if escolhida not in nomes:
            raise _invalida(nome, "não tem a aba indicada no layout, ou tem várias e o layout não diz qual.")
        aba = livro[escolhida]
        aba.reset_dimensions()
        return _documentos_da_aba(aba, nome, lista)
    except ErroOperacao:
        raise
    except ErroArquivo as erro:
        raise _invalida(nome, erro.mensagem) from None
    except Exception:  # noqa: BLE001 - o openpyxl falha de muitas formas, e a mensagem pode trazer o valor
        raise _invalida(nome, "está corrompida ou protegida.") from None


def _documentos_da_aba(aba, nome: str, lista: ListaExclusao) -> set[tuple[str, ...]]:  # noqa: ANN001
    linhas = aba.iter_rows()
    titulos = [_comparavel(_texto(c)) for c in next(linhas, ())]
    posicoes = [_posicao(titulos, coluna, nome) for coluna in (lista.coluna_lista, lista.coluna_regra)]
    procurada = _comparavel(lista.valor_regra)
    documentos = set()
    for numero, linha in enumerate(linhas, start=2):
        if numero > MAXIMO_LINHAS:
            raise _invalida(nome, f"tem mais de {MAXIMO_LINHAS} linhas.")
        documento, regra = (_texto(linha[p]) if p < len(linha) else "" for p in posicoes)
        if not regra:
            if any(c.value is not None for c in linha):
                raise _invalida(nome, f"linha {numero} está sem valor na coluna '{lista.coluna_regra}'.")
            continue
        if _comparavel(regra) != procurada:
            continue
        possiveis = documentos_possiveis(documento)
        if not any(cpf_valido(d) or cnpj_valido(d) for d in possiveis):
            raise _invalida(nome, f"o CPF/CNPJ da linha {numero} está vazio ou é inválido.")
        documentos.add(possiveis)
    return documentos


def _posicao(titulos: Sequence[str], coluna: str, nome: str) -> int:
    if titulos.count(_comparavel(coluna)) != 1:
        raise _invalida(nome, f"a primeira linha precisa ter a coluna '{coluna}' uma única vez.")
    return titulos.index(_comparavel(coluna))


def _texto(celula) -> str:  # noqa: ANN001
    # Um erro do Excel (#N/D) vale como vazio, para ser recusado, e não como um texto qualquer.
    return "" if celula.data_type == "e" else (como_texto(ler_celula(celula)) or "").strip()


def _comparavel(texto: str) -> str:
    return " ".join(texto.split()).casefold()


def _invalida(nome: str, motivo: str) -> ErroOperacao:
    return ErroOperacao("LISTA_INVALIDA", f"{nome}: {motivo}")
