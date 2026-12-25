"""Decide o que entra em cada arquivo (seção 2 e passos 7 a 20 do guia). Não lê nem grava nada."""

from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass, field
from datetime import date, timedelta

from .tratamento import Aberta, BaseMax, Titulo

DIAS_PARA_COBRAR = 91
DIAS_PARA_DEVOLVER = 90
TAMANHOS_DOCUMENTO = (11, 14)
PADRAO, SEM_BAIXA = "PADRAO", "SEM BAIXA"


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


def decidir(
    abertas: Iterable[Aberta], pagas: Mapping[str, str], base: BaseMax, listas: Listas, dia: date
) -> Decisao:
    com_acordo = {t.chave for t in base.titulos if not t.aberto}
    em_aberto = [t for t in base.titulos if t.aberto]
    chaves_em_aberto = {t.chave for t in em_aberto}

    abertas = list(abertas)
    pode_cobrar = _pode_cobrar(abertas, com_acordo, listas, dia)
    # Sem o CPF inteiro não dá para conferir a blacklist: não inclui, mas também não devolve.
    sem_documento = {a.chave for a in abertas if len(a.cpf) not in TAMANHOS_DOCUMENTO}
    baixa = frozenset(c for c, cpf in pagas.items() if c in chaves_em_aberto and cpf not in listas.sem_baixa)

    recentes = _clientes_recentes(em_aberto, dia)
    candidatas = [
        t
        for t in em_aberto
        if t.cpf not in listas.blacklist and (t.chave not in pode_cobrar or t.cpf in recentes)
    ]
    erros_em_aberto = [t for t in base.com_erro if t.aberto]
    todos = [*em_aberto, *erros_em_aberto]
    return Decisao(
        pode_cobrar=pode_cobrar,
        inclusao=pode_cobrar - chaves_em_aberto - sem_documento,
        baixa=baixa,
        candidatas_a_devolver=len(candidatas),
        devolucao=_devolver(candidatas, baixa, listas),
        devolucao_com_erro=_devolver(
            [t for t in erros_em_aberto if t.cpf not in listas.blacklist], baixa, listas
        ),
        # Quem está nas duas regras segue a SEM BAIXA, a mais restrita.
        blacklist_padrao=[
            t for t in todos if t.cpf in listas.padrao - listas.sem_baixa and t.chave not in baixa
        ],
        blacklist_sem_baixa=[t for t in todos if t.cpf in listas.sem_baixa],
    )


def _pode_cobrar(
    abertas: Iterable[Aberta], com_acordo: Set[str], listas: Listas, dia: date
) -> frozenset[str]:
    """Passos 7 a 10. O que já virou acordo sai antes da conta do atraso."""
    restantes = [a for a in abertas if a.chave not in com_acordo]
    mais_antiga: dict[str, date] = {}
    for parcela in restantes:
        atual = mais_antiga.get(parcela.cpf)
        if atual is None or parcela.vencimento < atual:
            mais_antiga[parcela.cpf] = parcela.vencimento
    limite = dia - timedelta(days=DIAS_PARA_COBRAR)
    clientes = {cpf for cpf, vencimento in mais_antiga.items() if vencimento <= limite} - listas.blacklist
    return frozenset(a.chave for a in restantes if a.cpf in clientes)


def _clientes_recentes(em_aberto: Iterable[Titulo], dia: date) -> set[str]:
    """Clientes cuja parcela aberta mais antiga no MAX tem 90 dias ou menos de atraso."""
    limite = dia - timedelta(days=DIAS_PARA_DEVOLVER)
    antigos: set[str] = set()
    todos: set[str] = set()
    for titulo in em_aberto:
        todos.add(titulo.cpf)
        if titulo.vencimento < limite:
            antigos.add(titulo.cpf)
    return todos - antigos


def _devolver(candidatas: Iterable[Titulo], baixa: Set[str], listas: Listas) -> list[Titulo]:
    """Passo 19. Sem a lista de acordos não há devolução: ela atingiria quem está pagando."""
    if listas.acordos is None:
        return []
    ficam = listas.acordos | listas.judiciais
    return [t for t in candidatas if t.chave not in baixa and t.cpf not in ficam]
