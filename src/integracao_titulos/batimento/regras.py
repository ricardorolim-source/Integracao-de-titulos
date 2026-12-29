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
    """Nenhum cliente está em `padrao` e em `sem_baixa`: `separar` tira de uma quem segue a outra."""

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
    pode_cobrar = _pode_cobrar(abertas, com_acordo, listas, dia, regras)
    # Sem o CPF inteiro não dá para conferir a blacklist: não inclui, mas também não devolve.
    sem_documento = {a.chave for a in abertas if len(a.cpf) not in TAMANHOS_DOCUMENTO}
    # Só não entram: as que já estão no MAX continuam lá.
    a_vencer = {a.chave for a in abertas if regras.cobranca.so_vencidas and a.vencimento >= dia}
    # Com o contrato ou a parcela em branco, a chave não é a de nenhum título.
    chave_incompleta = {a.chave for a in abertas if not a.chave_completa}
    zeros = regras.blacklist.completar_zeros
    baixa = frozenset(
        c for c, cpf in pagas.items() if c in chaves_em_aberto and not na_lista(cpf, listas.sem_baixa, zeros)
    )

    recentes = _recentes(base.titulos, dia, regras)
    ficam = _nao_devolver(listas, regras)
    candidatas = [
        t
        for t in em_aberto
        if t.cpf not in listas.blacklist and (t.chave not in pode_cobrar or t.chave in recentes)
    ]
    # Sem gerar a baixa, a parcela paga de quem está na blacklist ficaria em cobrança: ela volta.
    com_baixa = baixa if regras.etapas.baixa else frozenset()
    erros_em_aberto = [t for t in base.com_erro if t.aberto]
    da_blacklist = [*em_aberto, *erros_em_aberto] if regras.etapas.devolver_blacklist else []
    pagas_ficam = regras.etapas.baixa or regras.etapas.paga_impede_devolucao
    protegidas = baixa if pagas_ficam else frozenset()
    devolucao = _devolver(candidatas, protegidas, ficam)
    voltam_com_erro = erros_em_aberto if regras.titulos.devolver_com_erro else []
    com_erro = _devolver([t for t in voltam_com_erro if t.cpf not in listas.blacklist], protegidas, ficam)
    segurados = ligar(linhas_com_erro, [*base.titulos, *base.com_erro], regras)
    devolver, devolver_com_erro = (
        [t for t in titulos if not segurados.segura(t)] for titulos in (devolucao, com_erro)
    )
    return Decisao(
        pode_cobrar=pode_cobrar,
        inclusao=pode_cobrar - chaves_em_aberto - sem_documento - chave_incompleta - a_vencer,
        baixa=baixa,
        candidatas_a_devolver=len(candidatas),
        devolucao=devolver,
        devolucao_com_erro=devolver_com_erro,
        seguradas=len(devolucao) + len(com_erro) - len(devolver) - len(devolver_com_erro),
        linhas_sem_titulo=segurados.linhas_sem_titulo,
        blacklist_padrao=[t for t in da_blacklist if t.cpf in listas.padrao and t.chave not in com_baixa],
        blacklist_sem_baixa=[t for t in da_blacklist if t.cpf in listas.sem_baixa],
    )


def separar(padrao: Set[str], sem_baixa: Set[str], prioridade: str) -> tuple[Set[str], Set[str]]:
    """As duas listas da blacklist, com quem está nas duas só na que tem prioridade."""
    if prioridade == "padrao":
        return padrao, sem_baixa - padrao
    return padrao - sem_baixa, sem_baixa


def _pode_cobrar(
    abertas: Iterable[Aberta], com_acordo: Set[str], listas: Listas, dia: date, regras: RegrasBatimento
) -> frozenset[str]:
    """Passos 7 a 10. O que já virou acordo não entra e, a menos que as regras digam, não conta no atraso."""
    cobranca, limite = regras.cobranca, dia - timedelta(days=regras.cobranca.dias_incluir)
    abertas = list(abertas)
    restantes = [a for a in abertas if a.chave not in com_acordo]
    contadas = abertas if cobranca.acordo_conta_atraso else restantes
    mais_antiga: dict[str, date] = {}
    for parcela in contadas:
        atual = mais_antiga.get(parcela.cpf)
        if atual is None or parcela.vencimento < atual:
            mais_antiga[parcela.cpf] = parcela.vencimento
    bloqueados, zeros = listas.blacklist, regras.blacklist.completar_zeros
    clientes = {
        cpf
        for cpf, vencimento in mais_antiga.items()
        if vencimento <= limite and not na_lista(cpf, bloqueados, zeros)
    }
    por_parcela = cobranca.conta_atraso == "por_parcela"
    return frozenset(
        a.chave for a in restantes if a.cpf in clientes and (a.vencimento <= limite or not por_parcela)
    )


def _recentes(titulos: Iterable[Titulo], dia: date, regras: RegrasBatimento) -> set[str]:
    """Chaves sem atraso bastante para ficar no MAX: do cliente, pela mais antiga, ou de cada parcela."""
    limite = dia - timedelta(days=regras.cobranca.dias_devolver)
    titulos = list(titulos)
    em_aberto = [t for t in titulos if t.aberto]
    if regras.cobranca.conta_atraso == "por_parcela":
        return {t.chave for t in em_aberto if t.vencimento >= limite}
    # Conta o mesmo que a inclusão: senão a parcela entraria num dia e voltaria no outro.
    contados = titulos if regras.cobranca.acordo_conta_atraso else em_aberto
    antigos = {t.cpf for t in contados if t.vencimento < limite}
    return {t.chave for t in em_aberto if t.cpf not in antigos}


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
