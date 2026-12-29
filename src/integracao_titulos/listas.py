"""Planilha de clientes que não podem sair no CSV, como os casos SEM BAIXA de uma blacklist.

Na dúvida, falha: gerar o CSV sem a lista deixaria passar justamente quem deveria ser retirado.
"""

import hashlib
import re
from collections.abc import Callable, Sequence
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
type DataDoNome = Callable[[str], date | None]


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
    nome, dados = _abrir_mais_nova(lista, ambiente, _data_do_nome)
    procurada = _comparavel(lista.valor_regra)
    clientes = {
        possiveis
        for _, possiveis, regra in _ler_clientes(dados, nome, lista, ambiente, frozenset({procurada}))
        if regra == procurada
    }
    if not clientes:
        raise ErroOperacao(
            "LISTA_SEM_CLIENTES",
            f"{nome}: nenhuma linha tem '{lista.valor_regra}' na coluna '{lista.coluna_regra}'.",
        )
    documentos = frozenset(d for possiveis in clientes for d in possiveis)
    return ListaLida(nome, hashlib.sha256(dados).hexdigest(), len(clientes), documentos)


@dataclass(frozen=True)
class RegrasLidas:
    arquivo: str
    sha256: str
    documentos: dict[str, frozenset[str]]  # regra: CPF/CNPJ dos clientes
    duvidosas: tuple[int, ...]  # linhas com dígito verificador errado, que podem ser erro de digitação


def ler_regras(
    lista: ListaExclusao,
    regras: Sequence[str],
    ambiente: Ambiente,
    desconhecida: str | None = None,
    data_do_nome: DataDoNome | None = None,
    vazia: str | None = None,
    aceitar_sem_clientes: bool = False,
) -> RegrasLidas:
    """Lê todas as linhas da planilha mais nova, separadas pela regra.

    Uma regra que não está em `regras` vale como `desconhecida` ou, sem ela, é recusada. O mesmo para a linha
    sem regra, que vale como `vazia`.

    Um documento completo com dígito verificador errado vale como está, e a linha é anotada.
    """
    nome, dados = _abrir_mais_nova(lista, ambiente, data_do_nome or _data_do_nome)
    nomes = {_comparavel(r): r for r in regras}
    documentos: dict[str, set[str]] = {r: set() for r in regras}
    duvidosas = []
    for numero, possiveis, regra in _ler_clientes(dados, nome, lista, ambiente, None, vazia is not None):
        if not _algum_valido(possiveis):
            duvidosas.append(numero)
        escolhida = nomes.get(regra, desconhecida) if regra else vazia
        if escolhida is None:
            raise _invalida(nome, f"há uma regra desconhecida; só valem {' e '.join(regras)}.")
        documentos[escolhida].update(possiveis)
    if not any(documentos.values()) and not aceitar_sem_clientes:
        raise ErroOperacao("LISTA_SEM_CLIENTES", f"{nome}: a planilha não tem nenhum cliente.")
    return RegrasLidas(
        nome,
        hashlib.sha256(dados).hexdigest(),
        {r: frozenset(d) for r, d in documentos.items()},
        tuple(duvidosas),
    )


def _abrir_mais_nova(lista: ListaExclusao, ambiente: Ambiente, data_do_nome: DataDoNome) -> tuple[str, bytes]:
    try:
        caminho = _mais_nova(lista, data_do_nome)
        if caminho.stat().st_size > ambiente.max_arquivo_bytes:
            raise _invalida(caminho.name, "passa do limite de tamanho.")
        return caminho.name, caminho.read_bytes()
    except OSError:
        raise ErroOperacao(
            "LISTA_INACESSIVEL",
            "Não foi possível abrir a pasta ou a planilha da lista de clientes a retirar.",
        ) from None


def _mais_nova(lista: ListaExclusao, data_do_nome: DataDoNome) -> Path:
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
    datas = {p: data_do_nome(p.name) for p in achadas}
    if len(achadas) > 1 and None in datas.values() and any(datas.values()):
        raise ErroOperacao(
            "LISTA_AMBIGUA",
            "Só parte das planilhas tem a data no nome, no formato esperado. Não dá para saber qual é a "
            "mais nova.",
        )
    if any(d is not None and d > date.today() for d in datas.values()):
        raise ErroOperacao("LISTA_AMBIGUA", "Há planilha com data futura no nome. Corrija o nome dela.")
    return max(achadas, key=lambda p: (datas[p] or date.min, p.stat().st_mtime, p.name))


def _data_do_nome(nome: str) -> date | None:
    if achada := DATA_NO_NOME.search(nome):
        with suppress(ValueError):
            return date.fromisoformat(achada[0])
    return None


def _ler_clientes(
    dados: bytes,
    nome: str,
    lista: ListaExclusao,
    ambiente: Ambiente,
    regras: frozenset[str] | None,
    sem_regra: bool = False,
) -> list[tuple[int, tuple[str, ...], str]]:
    """Número, documentos possíveis e regra de cada linha.

    `regras` limita as linhas lidas e exige dígitos verificadores certos; None aceita o documento completo.
    """
    try:
        conferir_pacote(BytesIO(dados), ambiente.limites.xlsx_descompactado)
        livro = load_workbook(BytesIO(dados), read_only=True, data_only=True)
        nomes = [aba.title for aba in livro.worksheets]
        escolhida = lista.aba_lista or (nomes[0] if len(nomes) == 1 else None)
        if escolhida not in nomes:
            raise _invalida(nome, "não tem a aba indicada no layout, ou tem várias e o layout não diz qual.")
        aba = livro[escolhida]
        aba.reset_dimensions()
        return _clientes_da_aba(aba, nome, lista, regras, sem_regra)
    except ErroOperacao:
        raise
    except ErroArquivo as erro:
        raise _invalida(nome, erro.mensagem) from None
    except Exception:  # noqa: BLE001 - o openpyxl falha de muitas formas, e a mensagem pode trazer o valor
        raise _invalida(nome, "está corrompida ou protegida.") from None


def _clientes_da_aba(
    aba,  # noqa: ANN001
    nome: str,
    lista: ListaExclusao,
    regras: frozenset[str] | None,
    sem_regra: bool = False,
) -> list[tuple[int, tuple[str, ...], str]]:
    linhas = aba.iter_rows()
    titulos = [_comparavel(_texto(c)) for c in next(linhas, ())]
    posicoes = [_posicao(titulos, coluna, nome) for coluna in (lista.coluna_lista, lista.coluna_regra)]
    clientes = []
    for numero, linha in enumerate(linhas, start=2):
        if numero > MAXIMO_LINHAS:
            raise _invalida(nome, f"tem mais de {MAXIMO_LINHAS} linhas.")
        documento, regra = (_texto(linha[p]) if p < len(linha) else "" for p in posicoes)
        if not regra:
            if all(c.value is None for c in linha) or (sem_regra and not documento and _em_branco(linha)):
                continue
            if not sem_regra:
                raise _invalida(nome, f"linha {numero} está sem valor na coluna '{lista.coluna_regra}'.")
        if regras is not None and _comparavel(regra) not in regras:
            continue
        possiveis = documentos_possiveis(documento)
        if not possiveis or (regras is not None and not _algum_valido(possiveis)):
            raise _invalida(nome, f"o CPF/CNPJ da linha {numero} está vazio ou é inválido.")
        clientes.append((numero, possiveis, _comparavel(regra)))
    return clientes


def _em_branco(linha: Sequence) -> bool:
    return not any(_texto(c) for c in linha)


def _algum_valido(documentos: Sequence[str]) -> bool:
    return any(cpf_valido(d) or cnpj_valido(d) for d in documentos)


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
