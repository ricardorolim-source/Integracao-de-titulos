"""Filtro e ordenação de tabelas, lidos do endereço da página (GET) e aplicados no banco."""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fastapi import Form, HTTPException, Request
from sqlalchemy import ColumnElement, Select, String, case, func
from sqlalchemy.orm import InstrumentedAttribute, Session

from ..banco import ORDEM_ALFABETICA_SQLITE

FUSO_EXIBICAO = ZoneInfo("America/Sao_Paulo")
MAIOR_INTEIRO = 2**31 - 1
MAIOR_TEXTO = 200
MAIOR_VALOR_DE_LISTA = 4000
VALORES_POR_LISTA = 1000
ANOS_ACEITOS = range(2000, 2101)

# A lista filtrada para onde voltar depois de uma ação (veja Secao.consulta).
FiltroAtual = Annotated[str, Form(max_length=8000)]

type Condicao = Callable[[object], ColumnElement[bool]]


@dataclass(frozen=True)
class Filtro:
    nome: str
    rotulo: str
    tipo: Literal["texto", "numero", "data", "opcao"]
    condicao: Condicao
    opcoes: Mapping[str, str] = field(default_factory=dict)
    # Quando informada, o campo vira uma lista com os valores que existem nesta coluna.
    lista: InstrumentedAttribute | None = None

    def interpretar(self, texto: str) -> object:
        """Converte o que veio no endereço. Lança ValueError se não servir para este campo."""
        if self.tipo == "numero":
            if not re.fullmatch(r"[0-9]{1,10}", texto) or int(texto) > MAIOR_INTEIRO:
                raise ValueError(texto)
            return int(texto)
        if self.tipo == "data":
            dia = date.fromisoformat(texto)
            if dia.year not in ANOS_ACEITOS:
                raise ValueError(texto)
            return dia
        if self.tipo == "opcao" and texto not in self.opcoes:
            raise ValueError(texto)
        if self.lista is not None:  # Vem do banco: aceita o que estiver gravado lá.
            if len(texto) > MAIOR_VALOR_DE_LISTA or "\0" in texto:
                raise ValueError(texto)
            return texto
        if len(texto) > MAIOR_TEXTO or not texto.isprintable():
            raise ValueError(texto)
        return texto

    def descrever(self, valor: object) -> str:
        if isinstance(valor, date):
            return f"{self.rotulo}: {valor:%d/%m/%Y}"
        return f"{self.rotulo}: {self.opcoes.get(str(valor), valor)}"


@dataclass(frozen=True)
class Coluna:
    nome: str
    rotulo: str
    ordem: ColumnElement
    numerica: bool = False


@dataclass(frozen=True)
class Tabela:
    """Uma tabela filtrável. O prefixo só é preciso quando a página tem mais de uma."""

    prefixo: str
    filtros: tuple[Filtro, ...]
    colunas: tuple[Coluna, ...]
    ordem_padrao: str
    chave: InstrumentedAttribute

    def parametro(self, nome: str) -> str:
        return f"{self.prefixo}_{nome}" if self.prefixo else nome

    def ler(self, parametros: Mapping[str, str]) -> "Listagem":
        valores = {}
        for filtro in self.filtros:
            texto = parametros.get(self.parametro(filtro.nome), "")
            if not texto.strip():
                continue
            try:
                valores[filtro.nome] = filtro.interpretar(
                    texto if filtro.lista is not None else texto.strip()
                )
            except ValueError as erro:
                raise HTTPException(422, f"Filtro inválido: {filtro.rotulo}.") from erro
        ordem = parametros.get(self.parametro("ordem")) or self.ordem_padrao
        if ordem.removeprefix("-") not in {c.nome for c in self.colunas}:
            raise HTTPException(422, "Ordenação inválida.")
        return Listagem(self, {n: str(v) for n, v in valores.items()}, valores, ordem)


@dataclass(frozen=True)
class Listagem:
    """O filtro e a ordem escolhidos para uma tabela."""

    tabela: Tabela
    textos: Mapping[str, str]
    valores: Mapping[str, object]
    ordem: str

    @property
    def resumo(self) -> list[str]:
        return [f.descrever(self.valores[f.nome]) for f in self.tabela.filtros if f.nome in self.valores]

    def filtrar(self, consulta: Select) -> Select:
        condicoes = [f.condicao(self.valores[f.nome]) for f in self.tabela.filtros if f.nome in self.valores]
        return consulta.where(*condicoes)

    def ordenar(self, consulta: Select, dialeto: str = "") -> Select:
        """Vazios ficam sempre no fim; empates, do mais recente para o mais antigo."""
        coluna = next(c for c in self.tabela.colunas if c.nome == self.ordem.removeprefix("-"))
        valor = coluna.ordem
        if dialeto == "sqlite" and isinstance(valor.type, String):
            valor = valor.collate(ORDEM_ALFABETICA_SQLITE)
        sentido = valor.desc() if self.ordem.startswith("-") else valor.asc()
        if coluna.ordem is self.tabela.chave:  # O SQL Server recusa a mesma coluna duas vezes.
            return consulta.order_by(sentido)
        vazios = case((coluna.ordem.is_(None), 1), else_=0)
        return consulta.order_by(vazios, sentido, self.tabela.chave.desc())

    def buscar(self, sessao: Session, consulta: Select, limite: int | None = None) -> tuple[list, int]:
        """As linhas pedidas e quantas existem ao todo com este filtro."""
        filtrada = self.filtrar(consulta)
        linhas = list(sessao.scalars(self.ordenar(filtrada, sessao.get_bind().dialect.name).limit(limite)))
        if limite is None or len(linhas) < limite:
            return linhas, len(linhas)
        total = sessao.scalar(filtrada.with_only_columns(func.count(), maintain_column_froms=True))
        return linhas, total or 0

    def listar_valores(self, sessao: Session, consulta: Select) -> dict[str, list[str]]:
        """O que cada campo de lista oferece: os valores da tabela toda, sem aplicar o filtro."""
        return {
            f.nome: self._valores_de(sessao, consulta, f) for f in self.tabela.filtros if f.lista is not None
        }

    def consultar_lista(self, consulta: Select, filtro: Filtro, dialeto: str = "") -> Select:
        coluna = ordem = filtro.lista
        eh_texto = isinstance(coluna.type, String)
        if eh_texto and dialeto == "sqlite":
            ordem = coluna.collate(ORDEM_ALFABETICA_SQLITE)
        return (
            consulta.with_only_columns(coluna, maintain_column_froms=True)
            .where(coluna != "" if eh_texto else coluna.is_not(None))
            .distinct()
            .order_by(coluna.desc() if coluna is self.tabela.chave else ordem)
            .limit(VALORES_POR_LISTA)
        )

    def _valores_de(self, sessao: Session, consulta: Select, filtro: Filtro) -> list[str]:
        distintos = self.consultar_lista(consulta, filtro, sessao.get_bind().dialect.name)
        valores = [str(v) for v in sessao.scalars(distintos)]
        escolhido = self.textos.get(filtro.nome)
        return valores if escolhido is None or escolhido in valores else [escolhido, *valores]

    def sentido(self, coluna: Coluna) -> str | None:
        if self.ordem.removeprefix("-") != coluna.nome:
            return None
        return "descending" if self.ordem.startswith("-") else "ascending"

    def parametros(self) -> dict[str, str]:
        """O que precisa ir no endereço para repetir esta escolha."""
        atuais = {self.tabela.parametro(nome): texto for nome, texto in self.textos.items()}
        return atuais if self.ordem == self.tabela.ordem_padrao else atuais | self._ordem(self.ordem)

    def parametros_da_ordem(self) -> dict[str, str]:
        return {n: v for n, v in self.parametros().items() if n == self.tabela.parametro("ordem")}

    def parametros_ao_ordenar(self, coluna: Coluna) -> dict[str, str]:
        """Clicar na coluna já ordenada inverte o sentido."""
        inverter = self.sentido(coluna) == "ascending"
        return self.parametros() | self._ordem(f"-{coluna.nome}" if inverter else coluna.nome)

    def _ordem(self, ordem: str) -> dict[str, str]:
        return {self.tabela.parametro("ordem"): ordem}


def contem(coluna: InstrumentedAttribute) -> Condicao:
    """Procura um trecho, sem diferenciar maiúsculas. Curingas digitados valem como texto comum."""

    def condicao(valor: object) -> ColumnElement[bool]:
        trecho = re.sub(r"([%_\[/])", r"/\1", str(valor))
        return coluna.ilike(f"%{trecho}%", escape="/")

    return condicao


def escolha(nome: str, rotulo: str, coluna: InstrumentedAttribute) -> Filtro:
    """Campo com a lista dos valores que existem na coluna."""
    tipo = "texto" if isinstance(coluna.type, String) else "numero"
    return Filtro(nome, rotulo, tipo, igual(coluna), lista=coluna)


def igual(coluna: InstrumentedAttribute) -> Condicao:
    return lambda valor: coluna == valor


def desde(coluna: InstrumentedAttribute) -> Condicao:
    return lambda dia: coluna >= _inicio_do_dia(dia)


def ate(coluna: InstrumentedAttribute) -> Condicao:
    """Inclui o dia informado inteiro."""
    return lambda dia: coluna < _inicio_do_dia(dia + timedelta(days=1))


def _inicio_do_dia(dia: date) -> datetime:
    """Meia-noite de São Paulo no UTC gravado no banco."""
    return datetime.combine(dia, time(), FUSO_EXIBICAO).astimezone(UTC).replace(tzinfo=None)


def endereco(caminho: str, *grupos: Mapping[str, str], ancora: str) -> str:
    parametros = {nome: valor for grupo in grupos for nome, valor in grupo.items()}
    return f"{caminho}{'?' if parametros else ''}{urlencode(parametros)}#{ancora}"


@dataclass(frozen=True)
class Secao:
    """Uma tabela na página e os endereços que mudam só ela, preservando a escolha feita na outra."""

    caminho: str
    ancora: str
    listagem: Listagem
    outra: Listagem | None = None
    aberta: bool = False
    listas: Mapping[str, list[str]] = field(default_factory=dict)

    @property
    def lista_cortada(self) -> bool:
        return any(len(valores) >= VALORES_POR_LISTA for valores in self.listas.values())

    def url_ordenar(self, coluna: Coluna) -> str:
        return self._url(self.listagem.parametros_ao_ordenar(coluna), self._abrir(self.aberta))

    @property
    def url_abrir(self) -> str:
        return self._url(self.listagem.parametros(), self._abrir(True))

    @property
    def url_fechar(self) -> str:
        return self._url(self.listagem.parametros())

    @property
    def url_limpar(self) -> str:
        return self._url(self.listagem.parametros_da_ordem())

    @property
    def ocultos(self) -> dict[str, str]:
        """Vão junto no envio do formulário de filtro."""
        return self._da_outra() | self.listagem.parametros_da_ordem()

    @property
    def url_atualizar(self) -> str:
        """Sem a âncora: com ela, o navegador só rolaria a página em vez de buscá-la de novo."""
        return self.url_fechar.partition("#")[0]

    @property
    def consulta(self) -> str:
        """Para voltar à mesma lista depois de uma ação."""
        return urlencode(self.listagem.parametros())

    def _da_outra(self) -> dict[str, str]:
        return self.outra.parametros() if self.outra else {}

    def _abrir(self, aberta: bool) -> dict[str, str]:
        return {"abrir": self.ancora} if aberta else {}

    def _url(self, *grupos: Mapping[str, str]) -> str:
        return endereco(self.caminho, self._da_outra(), *grupos, ancora=self.ancora)


def montar_secao(
    request: Request,
    sessao: Session,
    ancora: str,
    listagem: Listagem,
    consulta: Select,
    outra: Listagem | None = None,
) -> Secao:
    """O filtro começa oculto; só quando aberto é preciso buscar os valores das listas."""
    aberta = request.query_params.get("abrir") == ancora
    listas = listagem.listar_valores(sessao, consulta) if aberta else {}
    return Secao(request.url.path, ancora, listagem, outra, aberta, listas)
