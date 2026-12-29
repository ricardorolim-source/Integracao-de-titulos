"""Regras do batimento de um cliente: layout da entrada, listas, prazos, etapas e saída.

Tudo aqui é valor. Uma regra com lógica diferente precisa ser programada antes de virar opção.
"""

import csv
import re
from datetime import date
from fnmatch import fnmatchcase
from functools import cached_property
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator, model_validator

from ..motor.regras import Modelo
from .colunas import COLUNAS_BASE, COLUNAS_MAX, COLUNAS_VIC
from .valores import FormatoData, FormatoValor, maiusculas, sem_acento, tipo_parcela

Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Colunas = dict[str, Texto]
PASTAS_FIXAS = ("max", "judicial", "acordos", "blacklist")
PASTAS_DE_SAIDA = ("inclusao", "baixa", "devolucao", "contatos", "inconsistencias")
TODOS_OS_CSV = ("*.csv", "*.zip")
OBRIGATORIAS_BASE = (
    "CPFCNPJ_CLIENTE",
    "NOME_RAZAO_SOCIAL",
    "PARCELA",
    "VENCIMENTO",
    "VALOR",
    "STATUS_TITULO",
)
SO_PARA_BAIXA = ("VALOR ORIGINAL", "RECEBIDO", "DT_BAIXA")
OBRIGATORIAS_MAX = (
    "CPFCNPJ_CLIENTE",
    "NOME_RAZAO_SOCIAL",
    "PARCELA",
    "VENCIMENTO",
    "VALOR",
    "STATUS_TITULO",
    "TIPO_PARCELA",
)


def _exigir_colunas(colunas: Colunas, possiveis: tuple[str, ...], obrigatorias: tuple[str, ...]) -> Colunas:
    if sobrando := [c for c in colunas if c not in possiveis]:
        raise ValueError(f"o sistema não tem a coluna {', '.join(sobrando)}")
    if faltando := [c for c in obrigatorias if c not in colunas]:
        raise ValueError(f"falta dizer qual coluna do arquivo é {', '.join(faltando)}")
    return colunas


def _sem_repetir(itens: tuple[str, ...]) -> tuple[str, ...]:
    if len(set(itens)) != len(itens):
        raise ValueError("há um valor repetido")
    return itens


def aceita_nome(nome: str, mascaras: tuple[str, ...]) -> bool:
    """Só * e ? são coringas: colchetes valem como texto. Maiúsculas não importam."""
    return any(fnmatchcase(nome.casefold(), m.casefold().replace("[", "[[]")) for m in mascaras)


Nomes = Annotated[tuple[Texto, ...], Field(min_length=1, max_length=20)]


class ArquivosEntrada(Modelo):
    """Onde ficam e como se chamam os arquivos recebidos.

    Os valores iniciais são o comportamento das versões publicadas antes destes parâmetros.
    """

    pasta_cliente: str = Field(default="", max_length=400)  # vazia: a do código do cliente, em input
    arquivos_base: Nomes = TODOS_OS_CSV
    arquivos_max: Nomes = TODOS_OS_CSV
    arquivos_judicial: Nomes = TODOS_OS_CSV
    arquivos_acordos: Nomes = TODOS_OS_CSV

    @field_validator("pasta_cliente")
    @classmethod
    def _pasta(cls, pasta: str) -> str:
        pasta = pasta.strip().strip('"').strip()
        if not pasta:
            return ""
        # Uma pasta relativa seria outra no agendador, que pode rodar em outro lugar.
        if not Path(pasta).is_absolute():
            raise ValueError("informe o caminho completo da pasta, com a unidade")
        try:
            date.fromisoformat(Path(pasta).name)
        except ValueError:
            return pasta
        raise ValueError("informe a pasta do cliente, sem a do dia: o sistema acrescenta a data")

    @field_validator("arquivos_base", "arquivos_max", "arquivos_judicial", "arquivos_acordos")
    @classmethod
    def _nomes(cls, nomes: tuple[str, ...]) -> tuple[str, ...]:
        for nome in nomes:
            if re.search(r'[\\/:"<>|]', nome) or not nome.casefold().endswith((".csv", ".zip", "*")):
                raise ValueError("use só o nome do arquivo, terminado em .csv, .zip ou *")
        return _sem_repetir(nomes)


class ArquivoCsv(Modelo):
    delimitador: str = Field(min_length=1, max_length=1, pattern=r'^[^"\r\n]$')
    codificacao: Literal["utf-8", "cp1252", "latin-1"]
    formato_data: FormatoData
    formato_valor: FormatoValor
    aceitar_outras_colunas: bool = False


class ArquivoBase(ArquivoCsv):
    pasta_base: str = Field(pattern=r"^[a-z0-9][a-z0-9_]{0,29}$")
    colunas_base: Colunas

    @field_validator("pasta_base")
    @classmethod
    def _livre(cls, pasta: str) -> str:
        if pasta in (*PASTAS_FIXAS, *PASTAS_DE_SAIDA):
            raise ValueError("este nome já é de outra pasta do batimento")
        return pasta

    @field_validator("colunas_base")
    @classmethod
    def _conhecidas(cls, colunas: Colunas) -> Colunas:
        return _exigir_colunas(colunas, COLUNAS_BASE, OBRIGATORIAS_BASE)


class ArquivoMax(ArquivoCsv):
    colunas_max: Colunas

    @field_validator("colunas_max")
    @classmethod
    def _conhecidas(cls, colunas: Colunas) -> Colunas:
        return _exigir_colunas(colunas, COLUNAS_MAX, OBRIGATORIAS_MAX)


class ListasClientes(Modelo):
    colunas_documento: tuple[Texto, ...] = Field(min_length=1)
    planilha_blacklist: Texto
    aba_blacklist: Texto
    coluna_blacklist: Texto
    coluna_regra_blacklist: Texto
    regra_padrao: Texto
    regra_sem_baixa: Texto

    @field_validator("planilha_blacklist")
    @classmethod
    def _planilha(cls, nome: str) -> str:
        if not nome.casefold().endswith(".xlsx") or re.search(r"[\\/]", nome):
            raise ValueError("use só o nome da planilha, terminado em .xlsx")
        return nome

    @model_validator(mode="after")
    def _regras_diferentes(self) -> "ListasClientes":
        if maiusculas(self.regra_padrao) == maiusculas(self.regra_sem_baixa):
            raise ValueError("as duas regras da blacklist precisam ter nomes diferentes")
        return self


class Cobranca(Modelo):
    situacoes_aberto: tuple[Texto, ...] = Field(min_length=1)
    situacoes_pago: tuple[Texto, ...] = Field(min_length=1)
    tipos_cobrados: tuple[Texto, ...] = ()
    dias_incluir: int = Field(ge=0, le=3650)
    dias_devolver: int = Field(ge=0, le=3650)

    @field_validator("situacoes_aberto", "situacoes_pago")
    @classmethod
    def _situacoes(cls, valores: tuple[str, ...]) -> tuple[str, ...]:
        return _sem_repetir(tuple(map(maiusculas, valores)))

    @field_validator("tipos_cobrados")
    @classmethod
    def _tipos(cls, valores: tuple[str, ...]) -> tuple[str, ...]:
        return _sem_repetir(tuple(map(tipo_parcela, valores)))

    @model_validator(mode="after")
    def _coerente(self) -> "Cobranca":
        if set(self.situacoes_aberto) & set(self.situacoes_pago):
            raise ValueError("a mesma situação não pode ser em aberto e paga")
        if self.dias_devolver >= self.dias_incluir:
            raise ValueError(
                "os dias para devolver precisam ser menos que os dias para incluir; "
                "senão a parcela entraria e seria devolvida em seguida"
            )
        return self


class Chave(Modelo):
    chave_campos: tuple[Texto, ...] = Field(min_length=1, max_length=5)
    chave_separador: str = Field(default="", max_length=3, pattern=r'^[^\s;"]*$')

    @field_validator("chave_campos")
    @classmethod
    def _campos(cls, campos: tuple[str, ...]) -> tuple[str, ...]:
        if sobrando := [c for c in campos if c not in COLUNAS_BASE]:
            raise ValueError(f"o sistema não tem a coluna {', '.join(sobrando)}")
        return _sem_repetir(campos)

    @property
    def padrao_no_max(self) -> re.Pattern[str]:
        """Sem espaço, vírgula, ponto nem barra, a não ser no separador, que precisa aparecer."""
        separador = self.chave_separador if len(self.chave_campos) > 1 else ""
        proibidos = "".join(c for c in ",./" if c not in separador)
        parte = rf"[^\s{re.escape(proibidos)}]"
        if not separador:
            return re.compile(f"{parte}+")
        return re.compile(f"{parte}*{re.escape(separador)}{parte}*")


class Etapas(Modelo):
    inclusao: bool = True
    contatos: bool = True
    baixa: bool = True
    devolucao: bool = True
    usar_blacklist: bool = True
    usar_judicial: bool = True
    judicial_impede_devolucao: bool = True
    acordo_impede_devolucao: bool = True

    @model_validator(mode="after")
    def _dependencias(self) -> "Etapas":
        if self.contatos and not self.inclusao:
            raise ValueError("os contatos são dos clientes da inclusão: ligue a inclusão ou desligue os dois")
        if self.judicial_impede_devolucao and not self.usar_judicial:
            raise ValueError("para o judicial impedir a devolução, a lista de judiciais precisa ser usada")
        return self


class Saida(Modelo):
    nome_nos_arquivos: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,29}$")
    cnpj_credor: str = Field(pattern=r"^\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}$")
    status_baixa: str = Field(pattern=r"^[0-9A-Za-z]{1,10}$")
    status_devolucao: str = Field(pattern=r"^[0-9A-Za-z]{1,10}$")
    observacao_contatos: Texto


class Empreendimentos(Modelo):
    empreendimentos: dict[str, Texto] = Field(default_factory=dict)

    @field_validator("empreendimentos")
    @classmethod
    def _comparaveis(cls, nomes: dict[str, str]) -> dict[str, str]:
        prontos = {maiusculas(empresa): nome for empresa, nome in nomes.items()}
        if "" in prontos or len(prontos) != len(nomes):
            raise ValueError("há uma empresa vazia ou repetida")
        return prontos

    @cached_property
    def _sem_acento(self) -> dict[str, str | None]:
        """None para as empresas que só o acento diferencia: não dá para saber qual é."""
        nomes: dict[str, str | None] = {}
        for empresa, nome in self.empreendimentos.items():
            simples = sem_acento(empresa)
            nomes[simples] = nome if nomes.get(simples, nome) == nome else None
        return nomes

    def procurar(self, empresa: str) -> str | None:
        """O empreendimento da empresa, já em maiúsculas. O acento só conta se separar duas empresas."""
        exato = self.empreendimentos.get(empresa)
        return exato if exato is not None else self._sem_acento.get(sem_acento(empresa))


class Limites(Modelo):
    limite_sem_autorizacao: float = Field(gt=0, le=100)
    variacao_da_base: float = Field(gt=0, le=100)


class RegrasBatimento(Modelo):
    arquivos: ArquivosEntrada = Field(default_factory=ArquivosEntrada)
    base: ArquivoBase
    max: ArquivoMax
    listas: ListasClientes
    cobranca: Cobranca
    chave: Chave
    etapas: Etapas
    saida: Saida
    empreendimentos: Empreendimentos
    limites: Limites

    @model_validator(mode="after")
    def _entre_secoes(self) -> "RegrasBatimento":
        colunas, problemas = self.base.colunas_base, []
        if faltando := [c for c in self.chave.chave_campos if c not in colunas]:
            problemas.append(f"a chave usa {', '.join(faltando)}, que não está nas colunas da base")
        if self.etapas.baixa and (faltando := [c for c in SO_PARA_BAIXA if c not in colunas]):
            problemas.append(f"a baixa precisa de {', '.join(faltando)} nas colunas da base")
        if "TIPO_PARCELA" in colunas and not self.cobranca.tipos_cobrados:
            problemas.append("diga quais tipos de parcela são cobrados")
        if "TIPO_PARCELA" not in colunas and self.cobranca.tipos_cobrados:
            problemas.append("há tipos cobrados, mas a base não tem a coluna TIPO_PARCELA")
        if problemas:
            raise ValueError("; ".join(problemas))
        return self

    @property
    def pastas_entrada(self) -> tuple[str, ...]:
        usadas = {
            "max": True,
            "judicial": self.etapas.usar_judicial,
            "acordos": self.usa_acordos,
            "blacklist": self.etapas.usar_blacklist,
        }
        return (self.base.pasta_base, *(p for p in PASTAS_FIXAS if usadas[p]))

    def nomes_aceitos(self, pasta: str) -> tuple[str, ...]:
        """Os nomes de arquivo de uma pasta de CSV. A blacklist tem o seu em `listas`."""
        campo = "base" if pasta == self.base.pasta_base else pasta
        return getattr(self.arquivos, f"arquivos_{campo}")

    @property
    def usa_acordos(self) -> bool:
        return self.etapas.devolucao and self.etapas.acordo_impede_devolucao


def regras_da_vic() -> RegrasBatimento:
    """Os valores do guia `docs/VIC_como_fazer_o_batimento_a_mao.pdf`."""
    texto = files(__package__).joinpath("empreendimentos.csv").read_text("utf-8")
    nomes = {r["COLIGADA"]: r["EMPREENDIMENTO"] for r in csv.DictReader(texto.splitlines(), delimiter=";")}
    return RegrasBatimento(
        base=ArquivoBase(
            pasta_base="vic",
            delimitador=";",
            codificacao="utf-8",
            formato_data="dma",
            formato_valor="virgula",
            colunas_base=dict(zip(COLUNAS_BASE, COLUNAS_VIC, strict=True)),
        ),
        max=ArquivoMax(
            delimitador=";",
            codificacao="utf-8",
            formato_data="dma",
            formato_valor="ponto",
            colunas_max={c: c for c in COLUNAS_MAX},
        ),
        listas=ListasClientes(
            colunas_documento=("CPF_CNPJ", "CPFCNPJ_CLIENTE", "CPF/CNPJ", "CPF"),
            planilha_blacklist="Blacklist_VIC*.xlsx",
            aba_blacklist="BLACKLIST",
            coluna_blacklist="CPF/CNPJ",
            coluna_regra_blacklist="REGRA",
            regra_padrao="PADRAO",
            regra_sem_baixa="SEM BAIXA",
        ),
        cobranca=Cobranca(
            situacoes_aberto=("EM ABERTO",),
            situacoes_pago=("BAIXADO",),
            tipos_cobrados=("PROSOLUTO", "ITBI", "EVOLUCAO DE OBRA"),
            dias_incluir=91,
            dias_devolver=90,
        ),
        chave=Chave(chave_campos=("NUMERO_CONTRATO", "PARCELA"), chave_separador="-"),
        etapas=Etapas(),
        saida=Saida(
            nome_nos_arquivos="VIC",
            cnpj_credor="12.086.678/0001-18",
            status_baixa="2",
            status_devolucao="98",
            observacao_contatos="Base Vic",
        ),
        empreendimentos=Empreendimentos(empreendimentos=nomes),
        limites=Limites(limite_sem_autorizacao=5, variacao_da_base=1),
    )
