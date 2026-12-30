"""Fila do batimento: o painel registra o pedido e o agendador executa, um de cada vez."""

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta

from sqlalchemy import exists, select, update
from sqlalchemy.orm import Session, aliased, joinedload

from ..andamento import INTERVALO_BATIMENTO_SEGUNDOS
from ..banco import Sessoes
from ..cadastro import registrar_historico
from ..captura import Recursos
from ..erros import ErroOperacao, ExecucaoEncerrada
from ..fila import travar_cliente
from ..modelos import IntegracaoBatimento, IntegracaoCliente, StatusExecucao, agora
from .cadastro import regras_publicadas
from .entrega import exigir_que_possa_refazer, troca_travada
from .rotina import Opcoes, Resumo, executar_batimento

log = logging.getLogger(__name__)
ATIVOS = (StatusExecucao.AGUARDANDO, StatusExecucao.EXECUTANDO)


def enfileirar_batimento(
    sessao: Session, codigo: str, dia: date, opcoes: Opcoes, usuario: str
) -> IntegracaoBatimento:
    if dia > date.today():
        raise ErroOperacao("DIA_FUTURO", "O dia do batimento não pode ser futuro.")
    # Vale também para cliente inativo: ativar exige origem e layout, que o batimento não usa.
    cliente_id = sessao.scalar(select(IntegracaoCliente.id).where(IntegracaoCliente.codigo == codigo))
    if cliente_id is None:
        raise ErroOperacao("INTEGRACAO_AUSENTE", "Escolha um cliente da lista.")
    travar_cliente(sessao, cliente_id)  # dois pedidos ao mesmo tempo passariam os dois pela conferência
    regras = regras_publicadas(sessao, cliente_id).regras
    ativos = select(IntegracaoBatimento.id).where(
        IntegracaoBatimento.integracao_id == cliente_id, IntegracaoBatimento.status.in_(ATIVOS)
    )
    if sessao.scalar(ativos.limit(1)):
        raise ErroOperacao(
            "BATIMENTO_EM_ANDAMENTO", "Este cliente já tem um batimento na fila ou em execução."
        )
    exigir_que_possa_refazer(
        sessao, cliente_id, dia, regras.limites.refazer_entregue, opcoes.permitir_reimportacao
    )
    return _registrar(sessao, cliente_id, dia, opcoes, usuario)


def registrar_feito(
    sessao: Session,
    cliente_id: int,
    dia: date,
    opcoes: Opcoes,
    usuario: str,
    inicio: datetime,
    resumo: Resumo,
) -> None:
    """O da linha de comando não passa pela fila, mas precisa contar para a trava e aparecer no painel."""
    feito = {
        "status": _situacao(resumo),
        "inicio_em": inicio,
        "fim_em": agora(),
        "resumo_json": resumo.em_json(),
    }
    _registrar(sessao, cliente_id, dia, opcoes, usuario, **feito)


def _situacao(resumo: Resumo) -> StatusExecucao:
    return StatusExecucao.SUCESSO_COM_REJEICOES if resumo.avisos else StatusExecucao.SUCESSO


def _registrar(
    sessao: Session, cliente_id: int, dia: date, opcoes: Opcoes, usuario: str, **feito: object
) -> IntegracaoBatimento:
    pedido = IntegracaoBatimento(
        integracao_id=cliente_id,
        dia=dia,
        confirmar_data=opcoes.confirmar_data,
        autorizar_inclusao=opcoes.autorizar_inclusao,
        autorizar_devolucao=opcoes.autorizar_devolucao,
        refazer=opcoes.refazer,
        permitir_reimportacao=opcoes.permitir_reimportacao,
        solicitado_por=usuario,
        **feito,
    )
    sessao.add(pedido)
    sessao.flush()
    registrar_historico(
        sessao,
        cliente_id,
        usuario,
        "BATIMENTO_SOLICITADO",
        batimento_id=pedido.id,
        dia=str(dia),
        refazer=opcoes.refazer,
        permitir_reimportacao=opcoes.permitir_reimportacao,
    )
    return pedido


def executar_batimentos(recursos: Recursos) -> int:
    _encerrar_abandonados(recursos)
    executados = 0
    while (pedido := _reivindicar(recursos.sessoes)) is not None:
        _executar(recursos, pedido)
        executados += 1
    return executados


def _encerrar_abandonados(recursos: Recursos) -> None:
    limite = agora() - timedelta(minutes=recursos.ambiente.execucao_abandonada_minutos)
    with recursos.sessoes.begin() as sessao:
        sessao.execute(
            update(IntegracaoBatimento)
            .where(
                IntegracaoBatimento.status == StatusExecucao.EXECUTANDO, IntegracaoBatimento.sinal_em < limite
            )
            .values(
                status=StatusExecucao.ERRO,
                fim_em=agora(),
                mensagem="[INTERROMPIDO] O agendador parou no meio do batimento. Peça de novo.",
            )
        )


def _reivindicar(sessoes: Sessoes) -> IntegracaoBatimento | None:
    outro = aliased(IntegracaoBatimento)
    with sessoes.begin() as sessao:
        pedido = sessao.scalar(
            select(IntegracaoBatimento)
            .options(joinedload(IntegracaoBatimento.integracao))
            .where(
                IntegracaoBatimento.status == StatusExecucao.AGUARDANDO,
                # Sem dono, só os de um banco antigo com vários clientes: não há pasta para eles.
                IntegracaoBatimento.integracao_id.is_not(None),
            )
            .order_by(IntegracaoBatimento.id)
            .limit(1)
        )
        if pedido is None:
            return None
        # A mesma instrução confere e assume, contra outro agendador ligado ao mesmo banco.
        assumido = sessao.execute(
            update(IntegracaoBatimento)
            .where(
                IntegracaoBatimento.id == pedido.id,
                IntegracaoBatimento.status == StatusExecucao.AGUARDANDO,
                ~exists().where(outro.status == StatusExecucao.EXECUTANDO),
            )
            .values(status=StatusExecucao.EXECUTANDO, inicio_em=agora(), sinal_em=agora())
            .execution_options(synchronize_session=False)
        ).rowcount
        return pedido if assumido else None


def _executar(recursos: Recursos, pedido: IntegracaoBatimento) -> None:
    log.info("batimento=%s iniciado", pedido.id)
    opcoes = Opcoes(
        pedido.confirmar_data,
        pedido.autorizar_inclusao,
        pedido.autorizar_devolucao,
        pedido.refazer,
        pedido.permitir_reimportacao,
    )

    ambiente = recursos.ambiente.do_cliente(pedido.integracao.codigo)

    def avisar(etapa: str) -> None:
        if not _atualizar(recursos.sessoes, pedido.id, etapa=etapa, sinal_em=agora()):
            raise ExecucaoEncerrada

    resumo: Resumo | None = None
    try:
        with _manter_vivo(recursos.sessoes, pedido.id):
            # Valem as publicadas no momento em que o batimento começa, até o fim dele.
            with recursos.sessoes() as sessao:
                publicadas = regras_publicadas(sessao, pedido.integracao_id)
            regra = publicadas.regras.limites.refazer_entregue

            @contextmanager
            def trocando(feito: Resumo) -> Iterator[None]:
                confirmado = pedido.permitir_reimportacao
                with troca_travada(
                    recursos.sessoes, pedido.integracao_id, pedido.dia, regra, confirmado
                ) as sessao:
                    # Junto com a troca: se o agendador cair depois, o que está na pasta tem registro.
                    if not _alterar(sessao, pedido.id, resumo_json=feito.em_json()):
                        raise ExecucaoEncerrada
                    yield

            resumo = executar_batimento(
                ambiente,
                pedido.dia,
                publicadas.regras,
                opcoes,
                avisar,
                publicadas.versao,
                trocando,
            )
        status, mensagem = _situacao(resumo), None
    except ErroOperacao as erro:
        status, mensagem = StatusExecucao.ERRO, f"[{erro.codigo}] {erro.mensagem}"
    except Exception as erro:  # noqa: BLE001 - o pedido precisa terminar em estado final
        log.error("batimento=%s falhou: %s", pedido.id, type(erro).__name__)
        status, mensagem = StatusExecucao.ERRO, f"[ERRO_INTERNO] Falha inesperada ({type(erro).__name__})."
    _atualizar(
        recursos.sessoes,
        pedido.id,
        status=status,
        mensagem=mensagem,
        fim_em=agora(),
        resumo_json=resumo.em_json() if resumo else None,
    )
    log.info("batimento=%s status=%s", pedido.id, status)


def _atualizar(sessoes: Sessoes, batimento_id: int, **valores: object) -> bool:
    """Falso se o pedido não está mais em execução."""
    with sessoes.begin() as sessao:
        return _alterar(sessao, batimento_id, **valores)


def _alterar(sessao: Session, batimento_id: int, **valores: object) -> bool:
    return bool(
        sessao.execute(
            update(IntegracaoBatimento)
            .where(
                IntegracaoBatimento.id == batimento_id,
                IntegracaoBatimento.status == StatusExecucao.EXECUTANDO,
            )
            .values(**valores)
        ).rowcount
    )


@contextmanager
def _manter_vivo(sessoes: Sessoes, batimento_id: int) -> Iterator[None]:
    fim = threading.Event()

    def _bater() -> None:
        while not fim.wait(INTERVALO_BATIMENTO_SEGUNDOS):
            try:
                _atualizar(sessoes, batimento_id, sinal_em=agora())
            except Exception as erro:  # noqa: BLE001 - tenta de novo no próximo intervalo
                log.warning("batimento=%s sinal falhou: %s", batimento_id, type(erro).__name__)

    fio = threading.Thread(target=_bater, daemon=True)
    fio.start()
    try:
        yield
    finally:
        fim.set()
        fio.join()
