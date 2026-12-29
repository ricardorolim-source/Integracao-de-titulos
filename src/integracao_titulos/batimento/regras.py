"""Decide o que entra em cada arquivo (seção 2 e passos 7 a 20 do guia). Não lê nem grava nada."""

from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass, field
from datetime import date, timedelta

from .parametros import RegrasBatimento
from .segurados import ligar
from .tratamento import Aberta, BaseMax, LinhasComErro, Titulo, na_lista

TAMANHOS_DOCUMENTO = (11, 14)


@dataclass(frozen=True)
class Listas:
    padrao: Set[str]
    sem_baixa: Set[str]
    judiciais: Set[str]
    acordos: Set[str] | None  # None: a lista não veio

    @property
    def blacklist(self) -> Set[str]:
        return self.padrao | self.sem_baixa


@dataclass(frozen=True)
class Decisao:
    pode_cobrar: frozenset[str]
    inclusao: frozenset[str]
    baixa: frozenset[str]
    candidatas_a_devolver: int  # antes de tirar baixa, acordo e judicial (passo 18)
    devolucao: list[Titulo] = field(default_factory=list)
    devolucao_com_erro: list[Titulo] = field(default_factory=list)
    blacklist_padrao: list[Titulo] = field(default_factory=list)
    blacklist_sem_baixa: list[Titulo] = field(default_factory=list)
    seguradas: int = 0  # voltariam, mas a linha delas na base veio com erro
    linhas_sem_titulo: int = 0  # linhas com erro que não se ligam a nenhum título do MAX


def decidir(
    abertas: Iterable[Aberta],
    pagas: Mapping[str, str],
    base: BaseMax,
    listas: Listas,
    dia: date,
    regras: RegrasBatimento,
    linhas_com_erro: LinhasComErro,
) -> Decisao:
    com_acordo = {t.chave for t in base.titulos if not t.aberto}
    em_aberto = [t for t in base.titulos if t.aberto]
    chaves_em_aberto = {t.chave for t in em_aberto}

    abertas = list(abertas)
    pode_cobrar = _pode_cobrar(
        abertas, com_acordo, listas, dia - timedelta(days=regras.cobranca.dias_incluir)
    )
    # Sem o CPF inteiro não dá para conferir a blacklist: não inclui, mas também não devolve.
    sem_documento = {a.chave for a in abertas if len(a.cpf) not in TAMANHOS_DOCUMENTO}
    # Com o contrato ou a parcela em branco, a chave não é a de nenhum título.
    chave_incompleta = {a.chave for a in abertas if not a.chave_completa}
    baixa = frozenset(c for c, cpf in pagas.items() if c in chaves_em_aberto and cpf not in listas.sem_baixa)

    recentes = _clientes_recentes(em_aberto, dia - timedelta(days=regras.cobranca.dias_devolver))
    ficam = _nao_devolver(listas, regras)
    candidatas = [
        t
        for t in em_aberto
        if t.cpf not in listas.blacklist and (t.chave not in pode_cobrar or t.cpf in recentes)
    ]
    # Sem gerar a baixa, a parcela paga de quem está na blacklist ficaria em cobrança: ela volta.
    com_baixa = baixa if regras.etapas.baixa else frozenset()
    erros_em_aberto = [t for t in base.com_erro if t.aberto]
    todos = [*em_aberto, *erros_em_aberto]
    devolucao = _devolver(candidatas, baixa, ficam)
    com_erro = _devolver([t for t in erros_em_aberto if t.cpf not in listas.blacklist], baixa, ficam)
    segurados = ligar(linhas_com_erro, [*base.titulos, *base.com_erro], regras)
    devolver, devolver_com_erro = (
        [t for t in titulos if not segurados.segura(t)] for titulos in (devolucao, com_erro)
    )
    return Decisao(
        pode_cobrar=pode_cobrar,
        inclusao=pode_cobrar - chaves_em_aberto - sem_documento - chave_incompleta,
        baixa=baixa,
        candidatas_a_devolver=len(candidatas),
        devolucao=devolver,
        devolucao_com_erro=devolver_com_erro,
        seguradas=len(devolucao) + len(com_erro) - len(devolver) - len(devolver_com_erro),
        linhas_sem_titulo=segurados.linhas_sem_titulo,
        # Quem está nas duas regras segue a SEM BAIXA, a mais restrita.
        blacklist_padrao=[
            t for t in todos if t.cpf in listas.padrao - listas.sem_baixa and t.chave not in com_baixa
        ],
        blacklist_sem_baixa=[t for t in todos if t.cpf in listas.sem_baixa],
    )


def _pode_cobrar(
    abertas: Iterable[Aberta], com_acordo: Set[str], listas: Listas, limite: date
) -> frozenset[str]:
    """Passos 7 a 10. O que já virou acordo sai antes da conta do atraso."""
    restantes = [a for a in abertas if a.chave not in com_acordo]
    mais_antiga: dict[str, date] = {}
    for parcela in restantes:
        atual = mais_antiga.get(parcela.cpf)
        if atual is None or parcela.vencimento < atual:
            mais_antiga[parcela.cpf] = parcela.vencimento
    bloqueados = listas.blacklist
    clientes = {
        cpf
        for cpf, vencimento in mais_antiga.items()
        if vencimento <= limite and not na_lista(cpf, bloqueados)
    }
    return frozenset(a.chave for a in restantes if a.cpf in clientes)


def _clientes_recentes(em_aberto: Iterable[Titulo], limite: date) -> set[str]:
    """Clientes cuja parcela aberta mais antiga no MAX ainda não venceu antes do limite."""
    antigos: set[str] = set()
    todos: set[str] = set()
    for titulo in em_aberto:
        todos.add(titulo.cpf)
        if titulo.vencimento < limite:
            antigos.add(titulo.cpf)
    return todos - antigos


def _nao_devolver(listas: Listas, regras: RegrasBatimento) -> Set[str] | None:
    """Clientes que não podem ser devolvidos. None se falta uma lista: ela atingiria quem está pagando."""
    acordos: Set[str] | None = listas.acordos if regras.etapas.acordo_impede_devolucao else frozenset()
    if acordos is None:
        return None
    return acordos | listas.judiciais if regras.etapas.judicial_impede_devolucao else acordos


def _devolver(candidatas: Iterable[Titulo], baixa: Set[str], ficam: Set[str] | None) -> list[Titulo]:
    """Passo 19."""
    if ficam is None:
        return []
    return [t for t in candidatas if t.chave not in baixa and t.cpf not in ficam]
