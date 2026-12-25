"""Trata a base da VIC e os títulos do MAX (passos 2 a 6 do guia)."""

import csv
import re
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date
from importlib.resources import files
from pathlib import Path
from typing import NamedTuple

from ..erros import ErroOperacao
from .valores import data_br, digitos, ler_data, maiusculas, tipo_parcela, valor_max, valor_vic

COLUNAS_VIC = tuple(
    [
        "*CPF/CNPJ",
        "*NOME / RAZÃO SOCIAL",
        "*NÚMERO CONTRATO",
        "DATA CONTRATO",
        "PLANO",
        "*PRODUTO",
        "OBSERVAÇÃO  CONTRATO",
        "*PARCELA",
        "*VENCIMENTO",
        "*VALOR",
        "OBSERVAÇÃO PARCELA",
        "TEL. RESIDENCIAL",
        "TEL. COMERCIAL",
        "TEL. CELULAR",
        "EMAIL",
        "ENDEREÇO",
        "NUMERO",
        "BAIRRO",
        "CEP",
        "CIDADE",
        "UF",
        "RG/IE",
        "RECEBIDO",
        "STATUS",
        "DT_BAIXA",
        "TIPO",
        "ORIGEM",
        "VALOR ORIGINAL",
        "COLIGADA",
    ]
)
COLUNAS_VIC_TRATADA = tuple(
    [
        "CPFCNPJ_CLIENTE",
        "NOME_RAZAO_SOCIAL",
        "NUMERO_CONTRATO",
        "DATA CONTRATO",
        "PLANO",
        "PRODUTO",
        "OBSERVACAO CONTRATO",
        "PARCELA",
        "VENCIMENTO",
        "VALOR",
        "OBSERVACAO PARCELA",
        "TEL. RESIDENCIAL",
        "TEL. COMERCIAL",
        "TEL. CELULAR",
        "EMAIL",
        "ENDERECO",
        "NUMERO",
        "BAIRRO",
        "CEP",
        "CIDADE",
        "UF",
        "RG IE",
        "RECEBIDO",
        "STATUS_TITULO",
        "DT_BAIXA",
        "TIPO_PARCELA",
        "ORIGEM",
        "VALOR ORIGINAL",
        "COLIGADA",
        "EMPREENDIMENTO",
        "DATA_BASE",
        "CHAVE",
        "CPFCNPJ_LIMPO",
        "TEL_RESIDENCIAL_LIMPO",
        "TEL_COMERCIAL_LIMPO",
        "TEL_CELULAR_LIMPO",
        "TELEFONE_LIMPO",
    ]
)
COLUNAS_MAX = tuple(
    [
        "CAMPANHA",
        "CREDOR",
        "CNPJ_CREDOR",
        "CPFCNPJ_CLIENTE",
        "NOME_RAZAO_SOCIAL",
        "NUMERO_CONTRATO",
        "OBSERVACAO_CONTRATO",
        "PARCELA",
        "VENCIMENTO",
        "VALOR",
        "EMPREENDIMENTO",
        "STATUS_TITULO",
        "TIPO_PARCELA",
    ]
)
V = {nome: posicao for posicao, nome in enumerate(COLUNAS_VIC_TRATADA)}
M = {nome: posicao for posicao, nome in enumerate(COLUNAS_MAX)}
EM_MAIUSCULAS = tuple(
    V[c] for c in ("NOME_RAZAO_SOCIAL", "ENDERECO", "NUMERO", "BAIRRO", "CIDADE", "COLIGADA")
)
TIPOS_COBRADOS = frozenset({"PROSOLUTO", "ITBI", "EVOLUCAO DE OBRA"})
ABERTO, COM_ACORDO = "ABERTO", "LIQUIDADO COM ACORDO"
CHAVE_VALIDA = re.compile(r"[^\s,./]*-[^\s,./]*")
LINHAS_DO_EXCEL = 1_048_576
CHAVE_REPETIDA = "CHAVE repetida em outra linha (o fluxo usa a primeira);"


class Aberta(NamedTuple):
    chave: str
    cpf: str
    vencimento: date


class Inconsistencia(NamedTuple):
    motivo: str
    situacao: str
    linha: list[str]  # as colunas da base tratada


@dataclass
class BaseVic:
    """O que as regras precisam da base. As linhas inteiras ficam só no arquivo tratado."""

    lidas: int = 0
    tratadas: int = 0
    sem_baixa: int = 0
    repetidas: set[str] = field(default_factory=set)
    abertas: list[Aberta] = field(default_factory=list)  # em aberto, de tipo cobrado
    pagas: dict[str, str] = field(default_factory=dict)  # chave: cpf; baixadas, de tipo cobrado
    inconsistencias: list[Inconsistencia] = field(default_factory=list)
    datas_invalidas: list[int] = field(default_factory=list)


class Titulo(NamedTuple):
    linha: list[str]
    chave: str
    cpf: str
    vencimento: date
    aberto: bool


@dataclass(frozen=True)
class BaseMax:
    titulos: list[Titulo]
    fora_do_padrao: list[Titulo]
    repetidos: list[Titulo]

    @property
    def com_erro(self) -> list[Titulo]:
        return [*self.fora_do_padrao, *self.repetidos]


def ler_empreendimentos() -> dict[str, str]:
    texto = files(__package__).joinpath("empreendimentos.csv").read_text("utf-8")
    return {r["COLIGADA"]: r["EMPREENDIMENTO"] for r in csv.DictReader(texto.splitlines(), delimiter=";")}


def tratar_vic(
    linhas: Iterable[list[str]], sem_baixa: Collection[str], dia: date, base: BaseVic
) -> Iterator[list[str]]:
    """Entrega as linhas tratadas e preenche `base` pelo caminho.

    Assim a base inteira não fica na memória.
    """
    empreendimentos = ler_empreendimentos()
    data_base = data_br(dia)
    vistas: set[str] = set()
    for bruta in linhas:
        base.lidas += 1
        linha, vencimento = _tratar_linha(bruta, empreendimentos, data_base)
        chave, cpf = linha[V["CHAVE"]], linha[V["CPFCNPJ_LIMPO"]]
        if ausentes := _ausentes(linha):
            base.inconsistencias.append(Inconsistencia(ausentes, "removida da base", linha))
            continue
        if vencimento is None:
            base.datas_invalidas.append(base.lidas)
            continue
        if cpf in sem_baixa:
            base.sem_baixa += 1
            continue
        if chave in vistas:
            base.repetidas.add(chave)
            base.inconsistencias.append(Inconsistencia(CHAVE_REPETIDA, "mantida na base", linha))
            continue
        vistas.add(chave)
        if revisar := _a_revisar(linha):
            base.inconsistencias.append(Inconsistencia(revisar, "mantida na base", linha))
        if tipo_parcela(linha[V["TIPO_PARCELA"]]) in TIPOS_COBRADOS:
            situacao = maiusculas(linha[V["STATUS_TITULO"]])
            if situacao == "EM ABERTO":
                base.abertas.append(Aberta(chave, cpf, vencimento))
            elif situacao == "BAIXADO":
                base.pagas[chave] = cpf
        base.tratadas += 1
        yield linha
    if base.datas_invalidas:
        exemplos = ", ".join(map(str, base.datas_invalidas[:5]))
        raise ErroOperacao(
            "VENCIMENTO_INVALIDO",
            f"{len(base.datas_invalidas)} parcela(s) da base da VIC com vencimento inválido "
            f"(registros {exemplos}). Pergunte à VIC antes de continuar.",
        )
    if base.lidas in (LINHAS_DO_EXCEL, LINHAS_DO_EXCEL - 1):
        raise ErroOperacao(
            "BASE_CORTADA", "A base da VIC parece ter sido cortada pelo Excel. Use o original."
        )
    if not base.tratadas:
        raise ErroOperacao("BASE_VAZIA", "A base da VIC não tem nenhuma parcela aproveitável.")


def _tratar_linha(
    bruta: list[str], empreendimentos: dict[str, str], data_base: str
) -> tuple[list[str], date | None]:
    linha = list(bruta)
    for posicao in EM_MAIUSCULAS:
        linha[posicao] = maiusculas(linha[posicao])
    vencimento = ler_data(linha[V["VENCIMENTO"]])
    if vencimento is not None:
        linha[V["VENCIMENTO"]] = vencimento.isoformat()
    linha[V["VALOR"]] = valor_vic(linha[V["VALOR"]]) or linha[V["VALOR"]]
    residencial, comercial, celular = (digitos(linha[V[c]]) for c in TELEFONES)
    coligada = linha[V["COLIGADA"]]
    linha += (
        empreendimentos.get(coligada, coligada),
        data_base,
        f"{linha[V['NUMERO_CONTRATO']].strip()}-{linha[V['PARCELA']].strip()}",
        digitos(linha[V["CPFCNPJ_CLIENTE"]]),
        residencial,
        comercial,
        celular,
        residencial or comercial or celular,
    )
    return linha, vencimento


TELEFONES = ("TEL. RESIDENCIAL", "TEL. COMERCIAL", "TEL. CELULAR")


def _ausentes(linha: list[str]) -> str:
    motivos = []
    if not linha[V["CPFCNPJ_CLIENTE"]].strip():
        motivos.append("CPF/CNPJ nulo ou vazio;")
    if not linha[V["VENCIMENTO"]].strip():
        motivos.append("VENCIMENTO nulo ou vazio;")
    return " ".join(motivos)


def _a_revisar(linha: list[str]) -> str:
    """Continuam no batimento, mas a VIC precisa ser avisada (seção 4 do guia)."""
    motivos = []
    if not linha[V["STATUS_TITULO"]].strip():
        motivos.append("STATUS vazio;")
    if not linha[V["COLIGADA"]]:
        motivos.append("COLIGADA vazia;")
    if len(linha[V["CPFCNPJ_LIMPO"]]) not in (11, 14):
        motivos.append("CPF/CNPJ sem 11 nem 14 números;")
    if valor_vic(linha[V["VALOR"]]) is None:
        motivos.append("VALOR inválido;")
    return " ".join(motivos)


def tratar_max(linhas: Iterable[list[str]]) -> BaseMax:
    titulos: list[Titulo] = []
    fora_do_padrao: list[Titulo] = []
    repetidos: list[Titulo] = []
    vistas: set[str] = set()
    for numero, bruta in enumerate(linhas, start=2):
        titulo = _ler_titulo(bruta, numero)
        if not CHAVE_VALIDA.fullmatch(titulo.chave):
            fora_do_padrao.append(titulo)
        elif titulo.chave in vistas:
            repetidos.append(titulo)
        else:
            vistas.add(titulo.chave)
            titulos.append(titulo)
    if not any(t.aberto for t in titulos):
        raise ErroOperacao("MAX_VAZIO", "A lista do MAX não tem nenhum título aberto.")
    return BaseMax(titulos, fora_do_padrao, repetidos)


def _ler_titulo(bruta: list[str], numero: int) -> Titulo:
    linha = list(bruta)
    chave = linha[M["PARCELA"]].strip()
    situacao = maiusculas(linha[M["STATUS_TITULO"]])
    if chave.upper().startswith("AC") or tipo_parcela(linha[M["TIPO_PARCELA"]]) == "ACORDO":
        raise _max_invalido("tem parcela de acordo; refaça o relatório só com origem C ou I", numero)
    if situacao not in (ABERTO, COM_ACORDO):
        raise _max_invalido("só pode ter títulos Aberto e Liquidado com Acordo", numero)
    vencimento, valor = ler_data(linha[M["VENCIMENTO"]]), valor_max(linha[M["VALOR"]])
    cpf = digitos(linha[M["CPFCNPJ_CLIENTE"]])
    if vencimento is None or valor is None or len(cpf) not in (11, 14):
        raise _max_invalido("há título sem CPF/CNPJ completo, vencimento ou valor válido", numero)
    linha[M["VALOR"]] = valor
    return Titulo(linha, chave, cpf, vencimento, situacao == ABERTO)


def _max_invalido(motivo: str, numero: int) -> ErroOperacao:
    return ErroOperacao("MAX_INVALIDO", f"Lista do MAX: {motivo} (registro {numero}).")


def reler(caminho: Path) -> Iterator[list[str]]:
    """As linhas do arquivo tratado, já gravado."""
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        leitor = csv.reader(arquivo, delimiter=";")
        next(leitor, None)
        yield from leitor
