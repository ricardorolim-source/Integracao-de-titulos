"""O que já saiu de um batimento para o MAX: refazer o dia pode importar os mesmos títulos duas vezes."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

from sqlalchemy import and_, case, or_, select, update
from sqlalchemy.orm import Session

from ..banco import Sessoes
from ..erros import ErroOperacao
from ..fila import travar_cliente
from ..modelos import ImportacaoBatimento, IntegracaoBatimento, agora
from .parametros import RefazerEntregue

# Baixado e sem resposta conta como entregue: não há como saber se foi importado.
ENTREGUE = or_(
    IntegracaoBatimento.importacao == ImportacaoBatimento.IMPORTADA,
    and_(IntegracaoBatimento.baixado_em.is_not(None), IntegracaoBatimento.importacao.is_(None)),
)


def entregue_no_dia(
    sessao: Session, cliente_id: int, dia: date, exceto: int | None = None
) -> IntegracaoBatimento | None:
    """O batimento do dia que já pode ter sido importado, mesmo que refeito. O importado vem primeiro."""
    consulta = select(IntegracaoBatimento).where(
        IntegracaoBatimento.integracao_id == cliente_id, IntegracaoBatimento.dia == dia, ENTREGUE
    )
    if exceto is not None:
        consulta = consulta.where(IntegracaoBatimento.id != exceto)
    importado_antes = case((IntegracaoBatimento.importacao == ImportacaoBatimento.IMPORTADA, 0), else_=1)
    return sessao.scalar(consulta.order_by(importado_antes, IntegracaoBatimento.id.desc()).limit(1))


def exigir_que_possa_refazer(
    sessao: Session, cliente_id: int, dia: date, regra: RefazerEntregue, confirmado: bool
) -> None:
    if regra == "permitir" or (regra == "confirmar" and confirmado):
        return
    anterior = entregue_no_dia(sessao, cliente_id, dia)
    if anterior is None:
        return
    importado = anterior.importacao == ImportacaoBatimento.IMPORTADA
    feito = "já foi importado" if importado else "já teve arquivo baixado"
    nada = "" if importado else f" Se nada foi importado, informe isso no batimento nº {anterior.id}."
    saida = (
        "As regras deste cliente não permitem refazer."
        if regra == "impedir"
        else "Importar de novo pode repetir títulos no MAX. Se for isso mesmo, marque Refazer e confirme."
    )
    raise ErroOperacao(
        "BATIMENTO_ENTREGUE", f"O batimento nº {anterior.id}, de {dia:%d/%m/%Y}, {feito}. {saida}{nada}"
    )


@contextmanager
def troca_travada(
    sessoes: Sessoes, cliente_id: int, dia: date, regra: RefazerEntregue, confirmado: bool
) -> Iterator[Session]:
    """Da conferência até o fim da troca da pasta, ninguém baixa nem informa a importação do cliente."""
    with sessoes.begin() as sessao:
        travar_cliente(sessao, cliente_id)
        exigir_que_possa_refazer(sessao, cliente_id, dia, regra, confirmado)
        yield sessao


def registrar_download(sessao: Session, batimento_id: int) -> None:
    """Quem disse que não importou e baixou de novo precisa responder outra vez."""
    do_batimento = update(IntegracaoBatimento).where(IntegracaoBatimento.id == batimento_id)
    sessao.execute(do_batimento.values(baixado_em=agora()))
    sessao.execute(
        do_batimento.where(IntegracaoBatimento.importacao == ImportacaoBatimento.NAO_IMPORTADA).values(
            importacao=None
        )
    )


def informar_importacao(sessao: Session, batimento_id: int, resultado: ImportacaoBatimento) -> None:
    """Importado não volta atrás: a trava deixaria de proteger."""
    alteradas = sessao.execute(
        update(IntegracaoBatimento)
        .where(
            IntegracaoBatimento.id == batimento_id,
            IntegracaoBatimento.resumo_json.is_not(None),
            or_(
                IntegracaoBatimento.importacao.is_(None),
                IntegracaoBatimento.importacao != ImportacaoBatimento.IMPORTADA,
            ),
        )
        .values(importacao=resultado)
    ).rowcount
    if not alteradas:
        raise ErroOperacao(
            "SITUACAO_INVALIDA", "Este batimento não gerou arquivos ou já foi informado como importado."
        )
