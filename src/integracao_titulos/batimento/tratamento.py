"""Trata a base do cliente e os títulos do MAX (passos 2 a 6 do guia)."""

import csv
from collections import Counter
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import NamedTuple

from ..erros import ErroOperacao
from .colunas import CONTRATO, M, V
from .parametros import RegrasBatimento
from .valores import data_br, digitos, ler_data, ler_valor, maiusculas, tipo_parcela, valor_vic

EM_MAIUSCULAS = tuple(
    V[c] for c in ("NOME_RAZAO_SOCIAL", "ENDERECO", "NUMERO", "BAIRRO", "CIDADE", "COLIGADA")
)
ABERTO, COM_ACORDO = "ABERTO", "LIQUIDADO COM ACORDO"
LINHAS_DO_EXCEL = 1_048_576
CHAVE_INCOMPLETA = "CHAVE incompleta;"
CHAVE_REPETIDA = "CHAVE repetida em outra linha (o fluxo usa a primeira);"


class Aberta(NamedTuple):
    chave: str
    cpf: str
    vencimento: date
    chave_completa: bool = True


class Inconsistencia(NamedTuple):
    motivo: str
    situacao: str
    linha: list[str]  # as colunas da base tratada


@dataclass
class LinhasComErro:
    chaves: set[str] = field(default_factory=set)  # a chave inteira diz qual é o título
    incompletas: Counter[tuple[str, str]] = field(default_factory=Counter)  # (CPF/CNPJ, contrato): linhas

    def anotar(self, linha: list[str], chave_completa: bool) -> None:
        if chave_completa:
            self.chaves.add(linha[V["CHAVE"]])
        else:
            self.incompletas[linha[V["CPFCNPJ_LIMPO"]], linha[V[CONTRATO]].strip()] += 1


@dataclass
class BaseVic:
    """O que as regras precisam da base. As linhas inteiras ficam só no arquivo tratado."""

    lidas: int = 0
    tratadas: int = 0
    sem_baixa: int = 0
    sem_baixa_sem_zeros: int = 0  # dos anteriores, os achados só depois de completar o CPF/CNPJ
    repetidas: set[str] = field(default_factory=set)
    abertas: list[Aberta] = field(default_factory=list)  # em aberto, de tipo cobrado
    pagas: dict[str, str] = field(default_factory=dict)  # chave: cpf; baixadas, de tipo cobrado
    inconsistencias: list[Inconsistencia] = field(default_factory=list)
    com_erro: LinhasComErro = field(default_factory=LinhasComErro)
    datas_invalidas: list[int] = field(default_factory=list)
    sem_empreendimento: Counter[str] = field(default_factory=Counter)  # empresa: parcelas em aberto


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
    copias: int = 0  # linhas idênticas a outra, descartadas

    @property
    def com_erro(self) -> list[Titulo]:
        return [*self.fora_do_padrao, *self.repetidos]


def tratar_vic(
    linhas: Iterable[list[str]],
    sem_baixa: Collection[str],
    dia: date,
    base: BaseVic,
    regras: RegrasBatimento,
) -> Iterator[list[str]]:
    """Entrega as linhas tratadas e preenche `base` pelo caminho.

    Assim a base inteira não fica na memória.
    """
    data_base, cobranca = data_br(dia), regras.cobranca
    tipos = frozenset(cobranca.tipos_cobrados)
    tem_coligada = "COLIGADA" in regras.base.colunas_base
    campos_da_chave = [V[c] for c in regras.chave.chave_campos]
    vistas: set[str] = set()
    for bruta in linhas:
        base.lidas += 1
        linha, vencimento = _tratar_linha(bruta, regras, data_base)
        chave, cpf = linha[V["CHAVE"]], linha[V["CPFCNPJ_LIMPO"]]
        completa = all(linha[p].strip() for p in campos_da_chave)
        ausentes = _ausentes(linha)
        if ausentes or not completa:
            base.com_erro.anotar(linha, completa)
        if ausentes:
            base.inconsistencias.append(Inconsistencia(ausentes, "removida da base", linha))
            continue
        if vencimento is None:
            base.datas_invalidas.append(base.lidas)
            continue
        if na_lista(cpf, sem_baixa):
            base.sem_baixa += 1
            base.sem_baixa_sem_zeros += cpf not in sem_baixa
            continue
        if completa and chave in vistas:
            base.repetidas.add(chave)
            base.inconsistencias.append(Inconsistencia(CHAVE_REPETIDA, "mantida na base", linha))
            continue
        vistas.add(chave)
        if revisar := _a_revisar(linha, tem_coligada, completa):
            base.inconsistencias.append(Inconsistencia(revisar, "mantida na base", linha))
        if not tipos or tipo_parcela(linha[V["TIPO_PARCELA"]]) in tipos:
            situacao = maiusculas(linha[V["STATUS_TITULO"]])
            if situacao in cobranca.situacoes_aberto:
                base.abertas.append(Aberta(chave, cpf, vencimento, completa))
                _anotar_sem_empreendimento(linha[V["COLIGADA"]], regras, base)
            elif completa and situacao in cobranca.situacoes_pago:
                base.pagas[chave] = cpf
        base.tratadas += 1
        yield linha
    if base.datas_invalidas:
        exemplos = ", ".join(map(str, base.datas_invalidas[:5]))
        raise ErroOperacao(
            "VENCIMENTO_INVALIDO",
            f"{len(base.datas_invalidas)} parcela(s) da base do cliente com vencimento inválido "
            f"(registros {exemplos}). Pergunte ao cliente antes de continuar.",
        )
    if base.lidas in (LINHAS_DO_EXCEL, LINHAS_DO_EXCEL - 1):
        raise ErroOperacao(
            "BASE_CORTADA", "A base do cliente parece ter sido cortada pelo Excel. Use o original."
        )
    if not base.tratadas:
        raise ErroOperacao("BASE_VAZIA", "A base do cliente não tem nenhuma parcela aproveitável.")


def na_lista(documento: str, lista: Collection[str]) -> bool:
    """O Excel tira os zeros da frente: `documento` também vale se, com eles, estiver na lista."""
    if documento in lista:
        return True
    return bool(documento) and any(
        documento.zfill(tamanho) in lista for tamanho in (11, 14) if len(documento) < tamanho
    )


def _anotar_sem_empreendimento(empresa: str, regras: RegrasBatimento, base: BaseVic) -> None:
    nomes = regras.empreendimentos
    if empresa and nomes.empreendimentos and nomes.procurar(empresa) is None:
        base.sem_empreendimento[empresa] += 1


def _tratar_linha(bruta: list[str], regras: RegrasBatimento, data_base: str) -> tuple[list[str], date | None]:
    linha = list(bruta)
    for posicao in EM_MAIUSCULAS:
        linha[posicao] = maiusculas(linha[posicao])
    vencimento = ler_data(linha[V["VENCIMENTO"]], regras.base.formato_data)
    if vencimento is not None:
        linha[V["VENCIMENTO"]] = vencimento.isoformat()
    linha[V["VALOR"]] = _tratar_valor(linha[V["VALOR"]], regras)
    residencial, comercial, celular = (digitos(linha[V[c]]) for c in TELEFONES)
    coligada = linha[V["COLIGADA"]]
    linha += (
        regras.empreendimentos.procurar(coligada) or coligada,
        data_base,
        regras.chave.chave_separador.join(linha[V[c]].strip() for c in regras.chave.chave_campos),
        digitos(linha[V["CPFCNPJ_CLIENTE"]]),
        residencial,
        comercial,
        celular,
        residencial or comercial or celular,
    )
    return linha, vencimento


def _tratar_valor(texto: str, regras: RegrasBatimento) -> str:
    """Com vírgula e duas casas. O inválido fica como veio, marcado se pudesse passar por válido."""
    valor = ler_valor(texto, regras.base.formato_valor)
    if valor is not None:
        return valor
    return texto if valor_vic(texto) is None else f"{texto} (inválido)"


TELEFONES = ("TEL. RESIDENCIAL", "TEL. COMERCIAL", "TEL. CELULAR")


def _ausentes(linha: list[str]) -> str:
    motivos = []
    if not linha[V["CPFCNPJ_CLIENTE"]].strip():
        motivos.append("CPF/CNPJ nulo ou vazio;")
    if not linha[V["VENCIMENTO"]].strip():
        motivos.append("VENCIMENTO nulo ou vazio;")
    return " ".join(motivos)


def _a_revisar(linha: list[str], tem_coligada: bool, chave_completa: bool) -> str:
    """Continuam no batimento, mas o cliente precisa ser avisado (seção 4 do guia)."""
    motivos = []
    if not chave_completa:
        motivos.append(CHAVE_INCOMPLETA)
    if not linha[V["STATUS_TITULO"]].strip():
        motivos.append("STATUS vazio;")
    if tem_coligada and not linha[V["COLIGADA"]]:
        motivos.append("COLIGADA vazia;")
    if len(linha[V["CPFCNPJ_LIMPO"]]) not in (11, 14):
        motivos.append("CPF/CNPJ sem 11 nem 14 números;")
    if valor_vic(linha[V["VALOR"]]) is None:
        motivos.append("VALOR inválido;")
    return " ".join(motivos)


def tratar_max(linhas: Iterable[list[str]], regras: RegrasBatimento) -> BaseMax:
    chave_valida = regras.chave.padrao_no_max
    titulos: list[Titulo] = []
    fora_do_padrao: list[Titulo] = []
    repetidos: list[Titulo] = []
    vistas: dict[str, list[str]] = {}
    com_erro: set[tuple[str, ...]] = set()
    copias = 0
    for numero, bruta in enumerate(linhas, start=2):
        titulo = _ler_titulo(bruta, numero, regras)
        # A mesma linha duas vezes é repetição do relatório, e não outro título.
        if vistas.get(titulo.chave) == titulo.linha or tuple(titulo.linha) in com_erro:
            copias += 1
        elif not chave_valida.fullmatch(titulo.chave):
            fora_do_padrao.append(titulo)
            com_erro.add(tuple(titulo.linha))
        elif titulo.chave in vistas:
            repetidos.append(titulo)
            com_erro.add(tuple(titulo.linha))
        else:
            vistas[titulo.chave] = titulo.linha
            titulos.append(titulo)
    if not any(t.aberto for t in titulos):
        raise ErroOperacao("MAX_VAZIO", "A lista do MAX não tem nenhum título aberto.")
    return BaseMax(titulos, fora_do_padrao, repetidos, copias)


def _ler_titulo(bruta: list[str], numero: int, regras: RegrasBatimento) -> Titulo:
    linha = list(bruta)
    chave = linha[M["PARCELA"]].strip()
    situacao = maiusculas(linha[M["STATUS_TITULO"]])
    if chave.upper().startswith("AC") or tipo_parcela(linha[M["TIPO_PARCELA"]]) == "ACORDO":
        raise _max_invalido("tem parcela de acordo; refaça o relatório só com origem C ou I", numero)
    if situacao not in (ABERTO, COM_ACORDO):
        raise _max_invalido("só pode ter títulos Aberto e Liquidado com Acordo", numero)
    vencimento = ler_data(linha[M["VENCIMENTO"]], regras.max.formato_data)
    valor = ler_valor(linha[M["VALOR"]], regras.max.formato_valor)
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
