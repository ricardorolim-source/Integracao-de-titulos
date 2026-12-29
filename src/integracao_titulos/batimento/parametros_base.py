"""Como ler a base do cliente, a planilha que a completa e o relatório do MAX.

Os valores iniciais são o comportamento das versões publicadas antes destes parâmetros.
"""

import re
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from ..motor.regras import Modelo
from .campos import NomeCurto, Texto, da_base, exigir_conhecidas, sem_repetir
from .colunas import COLUNAS_BASE, COLUNAS_MAX
from .valores import FormatoData, FormatoValor, maiusculas

Colunas = dict[str, Texto]
Nomes = Annotated[tuple[Texto, ...], Field(min_length=1, max_length=20)]
Codificacao = Literal["utf-8", "cp1252", "latin-1"]
FormatoArquivo = Literal["csv", "excel"]
PASTAS_FIXAS = ("max", "judicial", "acordos", "blacklist")
PASTAS_DE_SAIDA = ("inclusao", "baixa", "devolucao", "contatos", "inconsistencias")
COMPLEMENTO = "complemento"
TODOS_OS_CSV = ("*.csv", "*.zip")
TODAS_AS_PLANILHAS = ("*.xlsx", "*.zip")
EXTENSAO = {"csv": ".csv", "excel": ".xlsx"}
OBRIGATORIAS_MAX = (
    "CPFCNPJ_CLIENTE",
    "NOME_RAZAO_SOCIAL",
    "PARCELA",
    "VENCIMENTO",
    "VALOR",
    "STATUS_TITULO",
    "TIPO_PARCELA",
)


def nomes_de_arquivo(nomes: tuple[str, ...], com_excel: bool = False) -> tuple[str, ...]:
    extensoes = (".csv", ".zip", ".xlsx") if com_excel else (".csv", ".zip")
    for nome in nomes:
        if re.search(r'[\\/:"<>|]', nome) or not nome.casefold().endswith((*extensoes, "*")):
            raise ValueError(f"use só o nome do arquivo, terminado em {', '.join(extensoes)} ou *")
    return sem_repetir(nomes)


def pode_achar(nomes: tuple[str, ...], formato: str) -> bool:
    return any(n.casefold().endswith((EXTENSAO[formato], ".zip", "*")) for n in nomes)


def _condicoes(condicoes: dict[str, str]) -> dict[str, str]:
    da_base(tuple(condicoes))
    return {coluna: maiusculas(valor) for coluna, valor in condicoes.items()}


class ArquivoCsv(Modelo):
    delimitador: str = Field(min_length=1, max_length=1, pattern=r'^[^"\r\n]$')
    codificacao: Codificacao
    formato_data: FormatoData
    formato_valor: FormatoValor
    aceitar_outras_colunas: bool = False


class ArquivoLido(ArquivoCsv):
    """Um arquivo do cliente, em CSV ou Excel."""

    delimitador: str = Field(default=";", min_length=1, max_length=1, pattern=r'^[^"\r\n]$')
    codificacao: Codificacao = "utf-8"
    formato_base: FormatoArquivo = "csv"
    aba_base: str = Field(default="", max_length=100)  # vazia: a única que tem as colunas
    linha_cabecalho: int = Field(default=1, ge=1, le=100)
    cabecalho_repetido: Literal["parar", "numerar"] = "parar"

    @model_validator(mode="after")
    def _so_no_excel(self) -> "ArquivoLido":
        if self.formato_base == "csv" and (self.linha_cabecalho != 1 or self.aba_base):
            raise ValueError("a aba e a linha do cabeçalho são só para Excel; no CSV, é sempre a primeira")
        return self


class ArquivoBase(ArquivoLido):
    pasta_base: str = Field(pattern=r"^[a-z0-9][a-z0-9_]{0,29}$")
    colunas_base: Colunas
    colunas_maiusculas: tuple[Texto, ...] = (
        "NOME_RAZAO_SOCIAL",
        "ENDERECO",
        "NUMERO",
        "BAIRRO",
        "CIDADE",
        "COLIGADA",
    )
    ignorar_hora: bool = False
    completar_documento: bool = False
    linhas_aceitas: dict[str, Texto] = {}
    linhas_recusadas: dict[str, Texto] = {}

    @field_validator("colunas_maiusculas")
    @classmethod
    def _maiusculas(cls, colunas: tuple[str, ...]) -> tuple[str, ...]:
        return da_base(colunas)

    @field_validator("linhas_aceitas", "linhas_recusadas")
    @classmethod
    def _filtros(cls, condicoes: dict[str, str]) -> dict[str, str]:
        return _condicoes(condicoes)

    @field_validator("pasta_base")
    @classmethod
    def _livre(cls, pasta: str) -> str:
        if pasta in (*PASTAS_FIXAS, *PASTAS_DE_SAIDA):
            raise ValueError("este nome já é de outra pasta do batimento")
        return pasta

    @field_validator("colunas_base")
    @classmethod
    def _conhecidas(cls, colunas: Colunas) -> Colunas:
        exigir_conhecidas(colunas, COLUNAS_BASE)
        return colunas


class ArquivoMax(ArquivoCsv):
    colunas_max: Colunas

    @field_validator("colunas_max")
    @classmethod
    def _conhecidas(cls, colunas: Colunas) -> Colunas:
        exigir_conhecidas(colunas, COLUNAS_MAX)
        if faltando := [c for c in OBRIGATORIAS_MAX if c not in colunas]:
            raise ValueError(f"falta dizer qual coluna do arquivo é {', '.join(faltando)}")
        return colunas


class Complemento(Modelo):
    """Outra planilha, ou outra aba, com o que falta na base: documento, telefone, carteira."""

    usar_complemento: bool = False
    onde_complemento: Literal["na_pasta", "no_arquivo_da_base"] = "na_pasta"
    pasta_complemento: NomeCurto = COMPLEMENTO
    arquivos_complemento: Nomes = TODAS_AS_PLANILHAS
    formato_complemento: FormatoArquivo = "excel"
    aba_complemento: str = Field(default="", max_length=100)
    cabecalho_complemento: int = Field(default=1, ge=1, le=100)
    ligacao_complemento: Colunas = {}
    colunas_complemento: Colunas = {}
    complemento_repetido: Literal["primeira", "parar"] = "parar"

    @field_validator("arquivos_complemento")
    @classmethod
    def _nomes(cls, nomes: tuple[str, ...]) -> tuple[str, ...]:
        return nomes_de_arquivo(nomes, com_excel=True)

    @field_validator("ligacao_complemento", "colunas_complemento")
    @classmethod
    def _colunas(cls, colunas: Colunas) -> Colunas:
        exigir_conhecidas(colunas, COLUNAS_BASE)
        return colunas

    @model_validator(mode="after")
    def _completo(self) -> "Complemento":
        if not self.usar_complemento:
            return self
        if not self.ligacao_complemento or not self.colunas_complemento:
            raise ValueError("diga por quais colunas ela se liga à base e quais colunas ela completa")
        if dos_dois := self.ligacao_complemento.keys() & self.colunas_complemento.keys():
            raise ValueError(f"{', '.join(sorted(dos_dois))} não pode ligar e ser completada ao mesmo tempo")
        if not pode_achar(self.arquivos_complemento, self.formato_complemento):
            raise ValueError("os nomes de arquivo não são do formato escolhido")
        if self.formato_complemento == "csv" and (self.aba_complemento or self.cabecalho_complemento != 1):
            raise ValueError("a aba e a linha dos títulos são só para Excel")
        return self

    def layout(self, base: ArquivoBase) -> ArquivoLido:
        """O que não tem parâmetro próprio segue o da base."""
        return ArquivoLido(
            delimitador=base.delimitador,
            codificacao=base.codificacao,
            formato_data=base.formato_data,
            formato_valor=base.formato_valor,
            aceitar_outras_colunas=True,
            formato_base=self.formato_complemento,
            aba_base=self.aba_complemento,
            linha_cabecalho=self.cabecalho_complemento,
            cabecalho_repetido=base.cabecalho_repetido,
        )
