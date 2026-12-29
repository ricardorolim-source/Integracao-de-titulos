"""Trata a base do cliente e os títulos do MAX (passos 2 a 6 do guia)."""

import csv
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from ..erros import ErroOperacao
from .colunas import CONTRATO, M, V
from .parametros import VENCIMENTO, RegrasBatimento
from .parametros_chave import letra_da_repetida
from .preparo import filtro_da_base
from .valores import (
    data_br,
    digitos,
    documento_valido,
    ler_data,
    ler_valor,
    maiusculas,
    tipo_parcela,
    valor_vic,
)

LINHAS_DO_EXCEL = 1_048_576


class Aberta(NamedTuple):
    chave: str
    cpf: str
    vencimento: date
    aging: date | None  # desde quando conta o atraso; None: não dá para saber, e ela não entra nem volta
    chave_completa: bool = True
    repetida: bool = False  # as regras não dizem qual das iguais é a certa: não é cobrada


class Inconsistencia(NamedTuple):
    motivo: str
    situacao: str
    linha: list[str]  # as colunas da base tratada
    repetida: bool = False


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
    parecem_sem_baixa: int = 0  # não tratados assim, porque as regras mandam não completar o CPF/CNPJ
    repetidas: set[str] = field(default_factory=set)
    abertas: list[Aberta] = field(default_factory=list)  # em aberto, de tipo cobrado
    pagas: dict[str, str] = field(default_factory=dict)  # chave: cpf; baixadas, de tipo cobrado
    inconsistencias: list[Inconsistencia] = field(default_factory=list)
    com_erro: LinhasComErro = field(default_factory=LinhasComErro)
    datas_invalidas: list[int] = field(default_factory=list)
    sem_aging: int = 0  # em aberto, sem a data de que as regras contam o atraso
    aging_pelo_vencimento: int = 0  # sem essa data, as que as regras mandam contar do vencimento
    fora_do_filtro: int = 0
    linhas_recusadas: int = 0  # com documento ou valor que as regras não aceitam
    datas_retiradas: int = 0  # as inválidas, se as regras mandam só tirar a linha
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
    ignorados: int = 0  # de acordo ou em outra situação, se as regras mandam ignorar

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
    data_base, cobranca, problemas = data_br(dia), regras.cobranca, regras.problemas
    textos, zeros = regras.conteudo, regras.blacklist.completar_zeros
    removida, mantida = textos.texto("linha_removida"), textos.texto("linha_mantida")
    exigidas = [(V[c], textos.texto_vazia(c)) for c in problemas.colunas_exigidas]
    revisar_linha, fica = _revisor(regras), filtro_da_base(regras)
    vistas: set[str] = set()
    vezes: Counter[str] = Counter()
    for bruta in linhas:
        base.lidas += 1
        linha, vencimento, completa = _tratar_linha(bruta, regras, data_base)
        if completa and problemas.parcela_repetida == "letras":
            # Antes de tirar qualquer linha: a letra vem da ordem no arquivo.
            vezes[linha[V["CHAVE"]]] += 1
            if (vez := vezes[linha[V["CHAVE"]]]) > 1:
                linha[V["CHAVE"]] += letra_da_repetida(vez)
        if not fica(bruta):
            base.fora_do_filtro += 1
            continue
        chave, cpf = linha[V["CHAVE"]], linha[V["CPFCNPJ_LIMPO"]]
        ausentes = " ".join(texto for p, texto in exigidas if not linha[p].strip())
        if vencimento is None and not ausentes and problemas.vencimento_invalido == "retirar":
            ausentes = textos.texto("vencimento_invalido")
            base.datas_retiradas += 1
        if not ausentes and (ausentes := _motivo_para_sair(linha, regras)):
            base.linhas_recusadas += 1
        if problemas.segurar_titulo and (ausentes or not completa):
            base.com_erro.anotar(linha, completa)
        if ausentes:
            base.inconsistencias.append(Inconsistencia(ausentes, removida, linha))
            continue
        if vencimento is None:
            base.datas_invalidas.append(base.lidas)
            continue
        if not zeros and cpf not in sem_baixa and na_lista(cpf, sem_baixa):
            base.parecem_sem_baixa += 1
        if regras.blacklist.sem_baixa_sai_da_base and na_lista(cpf, sem_baixa, zeros):
            base.sem_baixa += 1
            base.sem_baixa_sem_zeros += cpf not in sem_baixa
            continue
        if completa and chave in vistas:
            if problemas.parcela_repetida == "parar":
                raise ErroOperacao(
                    "PARCELA_REPETIDA",
                    f"A base do cliente tem parcela repetida (registro {base.lidas}). Peça a correção.",
                )
            base.repetidas.add(chave)
            if problemas.parcela_repetida == "nenhuma_delas":
                _contar_atraso_da_repetida(linha, vencimento, regras, base)
            base.inconsistencias.append(
                Inconsistencia(
                    textos.texto("chave_repetida"),
                    removida if problemas.parcela_repetida == "nenhuma_delas" else mantida,
                    linha,
                    repetida=True,
                )
            )
            continue
        vistas.add(chave)
        revisar = revisar_linha(linha, completa)
        if cobranca.cobra(tipo_parcela(linha[V["TIPO_PARCELA"]])):
            situacao = maiusculas(linha[V["STATUS_TITULO"]])
            if cobranca.em_aberto(situacao):
                aging = _inicio_do_aging(linha, vencimento, regras, base)
                if aging is None:
                    revisar = f"{revisar} {cobranca.texto_sem_aging}".strip()
                base.abertas.append(Aberta(chave, cpf, vencimento, aging, completa))
                _anotar_sem_empreendimento(linha[V["COLIGADA"]], regras, base)
            elif completa and cobranca.paga(situacao):
                base.pagas[chave] = cpf
        if revisar:
            base.inconsistencias.append(Inconsistencia(revisar, mantida, linha))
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
    if problemas.parcela_repetida == "nenhuma_delas":
        _tirar_repetidas(base, regras)
    if not base.tratadas:
        raise ErroOperacao("BASE_VAZIA", "A base do cliente não tem nenhuma parcela aproveitável.")


def _motivo_para_sair(linha: list[str], regras: RegrasBatimento) -> str:
    """Por que a linha sai da base, se as regras não aceitam documento errado ou valor sem dívida."""
    problemas, textos, motivos = regras.problemas, regras.conteudo, []
    if regras.cobranca.paga(maiusculas(linha[V["STATUS_TITULO"]])):
        return ""  # a paga vem com valor zero, e sem ela a baixa não sairia
    if problemas.documento_invalido == "retirar" and not documento_valido(linha[V["CPFCNPJ_LIMPO"]]):
        motivos.append(textos.texto("documento_incompleto"))
    if problemas.valor_invalido == "retirar":
        valor = valor_vic(linha[V["VALOR"]])
        if valor is None or valor.startswith("-") or not valor.strip("0,"):
            motivos.append(textos.texto("valor_invalido"))
    return " ".join(motivos)


def _contar_atraso_da_repetida(
    linha: list[str], vencimento: date, regras: RegrasBatimento, base: BaseVic
) -> None:
    """Se está em aberto, conta no atraso do cliente, venha antes ou depois da outra igual."""
    if not regras.cobranca.cobra(tipo_parcela(linha[V["TIPO_PARCELA"]])):
        return
    if regras.cobranca.em_aberto(maiusculas(linha[V["STATUS_TITULO"]])):
        aging = _inicio_do_aging(linha, vencimento, regras, base)
        base.abertas.append(Aberta(linha[V["CHAVE"]], linha[V["CPFCNPJ_LIMPO"]], vencimento, aging))


def _tirar_repetidas(base: BaseVic, regras: RegrasBatimento) -> None:
    """Sem saber qual é a certa, nenhuma das iguais é cobrada nem baixada."""
    # Continua na lista, porque ainda conta no atraso do cliente.
    base.abertas = [a._replace(repetida=True) if a.chave in base.repetidas else a for a in base.abertas]
    base.pagas = {chave: cpf for chave, cpf in base.pagas.items() if chave not in base.repetidas}
    if regras.problemas.segurar_titulo:
        base.com_erro.chaves |= base.repetidas


def _inicio_do_aging(
    linha: list[str], vencimento: date, regras: RegrasBatimento, base: BaseVic
) -> date | None:
    cobranca = regras.cobranca
    if cobranca.aging_desde == VENCIMENTO or not cobranca.usa_aging:
        return vencimento
    desde = ler_data(linha[V[cobranca.aging_desde]], regras.base.formato_data)
    if desde is not None:
        return desde
    if cobranca.sem_data_aging == "parar":
        raise ErroOperacao(
            "AGING_SEM_DATA",
            f"A base do cliente tem parcela em aberto sem data válida em {cobranca.aging_desde}, de onde "
            f"conta o aging (registro {base.lidas}). Peça a correção.",
        )
    if cobranca.sem_data_aging == "vencimento":
        base.aging_pelo_vencimento += 1
        return vencimento
    base.sem_aging += 1
    return None


def na_lista(documento: str, lista: Collection[str], completar_zeros: bool = True) -> bool:
    """O Excel tira os zeros da frente: `documento` também vale se, com eles, estiver na lista."""
    if documento in lista:
        return True
    return bool(documento and completar_zeros) and any(
        documento.zfill(tamanho) in lista for tamanho in (11, 14) if len(documento) < tamanho
    )


def _anotar_sem_empreendimento(empresa: str, regras: RegrasBatimento, base: BaseVic) -> None:
    nomes = regras.empreendimentos
    if empresa and nomes.empreendimentos and nomes.procurar(maiusculas(empresa)) is None:
        base.sem_empreendimento[empresa] += 1


def _tratar_linha(
    bruta: list[str], regras: RegrasBatimento, data_base: str
) -> tuple[list[str], date | None, bool]:
    """A linha tratada, o vencimento e se a chave está completa."""
    linha = list(bruta)
    for posicao in _posicoes(regras.base.colunas_maiusculas):
        linha[posicao] = maiusculas(linha[posicao])
    # Do texto do arquivo, antes de a data e o valor mudarem de formato.
    convertidas = regras.chave.convertidas(linha, regras.base.formato_data, regras.base.formato_valor)
    vencimento = ler_data(linha[V["VENCIMENTO"]], regras.base.formato_data)
    if vencimento is not None:
        linha[V["VENCIMENTO"]] = vencimento.isoformat()
    linha[V["VALOR"]] = _tratar_valor(linha[V["VALOR"]], regras)
    residencial, comercial, celular = (digitos(linha[V[c]]) for c in TELEFONES)
    coligada = linha[V["COLIGADA"]]
    chave, completa = regras.chave.montar(linha, convertidas)
    linha += (
        regras.empreendimentos.procurar(maiusculas(coligada)) or coligada,
        data_base,
        chave,
        digitos(linha[V["CPFCNPJ_CLIENTE"]]),
        residencial,
        comercial,
        celular,
        residencial or comercial or celular,
    )
    return linha, vencimento, completa


def _tratar_valor(texto: str, regras: RegrasBatimento) -> str:
    """Com vírgula e duas casas. O inválido fica como veio, marcado se pudesse passar por válido."""
    valor = ler_valor(texto, regras.base.formato_valor)
    if valor is not None:
        return valor
    return texto if valor_vic(texto) is None else f"{texto} (inválido)"


TELEFONES = ("TEL. RESIDENCIAL", "TEL. COMERCIAL", "TEL. CELULAR")


@lru_cache(maxsize=16)
def _posicoes(colunas: tuple[str, ...]) -> tuple[int, ...]:
    return tuple(V[c] for c in colunas)


def _revisor(regras: RegrasBatimento) -> Callable[[list[str], bool], str]:
    """Diz o que o cliente precisa corrigir numa linha que continua no batimento (seção 4 do guia)."""
    textos, da_base = regras.conteudo, regras.colunas_do_cliente
    avisadas = [
        (V[c], textos.texto_vazia(c))
        for c in regras.problemas.colunas_avisadas
        # Não ter a coluna não é um erro de cada parcela.
        if c in da_base
    ]

    def revisar(linha: list[str], chave_completa: bool) -> str:
        motivos = [] if chave_completa else [textos.texto("chave_incompleta")]
        motivos += [texto for p, texto in avisadas if not linha[p].strip()]
        if len(linha[V["CPFCNPJ_LIMPO"]]) not in (11, 14):
            motivos.append(textos.texto("documento_incompleto"))
        if valor_vic(linha[V["VALOR"]]) is None:
            motivos.append(textos.texto("valor_invalido"))
        return " ".join(motivos)

    return revisar


def tratar_max(linhas: Iterable[list[str]], regras: RegrasBatimento) -> BaseMax:
    chave_valida = regras.chave.padrao_no_max
    titulos: list[Titulo] = []
    fora_do_padrao: list[Titulo] = []
    repetidos: list[Titulo] = []
    vistas: dict[str, list[str]] = {}
    com_erro: set[tuple[str, ...]] = set()
    copias = ignorados = 0
    for numero, bruta in enumerate(linhas, start=2):
        titulo = _ler_titulo(bruta, numero, regras)
        if titulo is None:
            ignorados += 1
            continue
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
    return BaseMax(titulos, fora_do_padrao, repetidos, copias, ignorados)


def _ler_titulo(bruta: list[str], numero: int, regras: RegrasBatimento) -> Titulo | None:
    """None se as regras mandam ignorar o título."""
    linha = list(bruta)
    chave = linha[M["PARCELA"]].strip()
    situacao = maiusculas(linha[M["STATUS_TITULO"]])
    do_max = regras.titulos
    de_acordo = tipo_parcela(linha[M["TIPO_PARCELA"]]) in do_max.tipos_acordo
    if de_acordo or chave.upper().startswith(do_max.prefixos_acordo):
        if do_max.parcela_de_acordo == "ignorar":
            return None
        raise _max_invalido("tem parcela de acordo; refaça o relatório só com origem C ou I", numero)
    aceitas = (*do_max.situacoes_max_aberto, *do_max.situacoes_max_acordo)
    if situacao not in aceitas:
        if do_max.outra_situacao_max == "ignorar":
            return None
        if do_max.outra_situacao_max == "parar":
            raise _max_invalido(f"só pode ter títulos {' e '.join(aceitas)}", numero)
    vencimento = ler_data(linha[M["VENCIMENTO"]], regras.max.formato_data)
    valor = ler_valor(linha[M["VALOR"]], regras.max.formato_valor)
    cpf = digitos(linha[M["CPFCNPJ_CLIENTE"]])
    if vencimento is None or valor is None or len(cpf) not in (11, 14):
        raise _max_invalido("há título sem CPF/CNPJ completo, vencimento ou valor válido", numero)
    linha[M["VALOR"]] = valor
    return Titulo(linha, chave, cpf, vencimento, situacao in do_max.situacoes_max_aberto)


def _max_invalido(motivo: str, numero: int) -> ErroOperacao:
    return ErroOperacao("MAX_INVALIDO", f"Lista do MAX: {motivo} (registro {numero}).")


def reler(caminho: Path, delimitador: str, codificacao: str) -> Iterator[list[str]]:
    """As linhas do arquivo tratado, já gravado."""
    with caminho.open(encoding=codificacao, newline="") as arquivo:
        leitor = csv.reader(arquivo, delimiter=delimitador)
        next(leitor, None)
        yield from leitor
