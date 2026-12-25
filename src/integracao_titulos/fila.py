"""Fila de execuções no banco: enfileirar, agendar, reivindicar e encerrar abandonadas."""

import logging
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, and_, exists, func, or_, select, text, true, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from .banco import Sessoes
from .cadastro import ler_agendamento, registrar_historico
from .calendario import deve_executar, proxima_execucao
from .erros import ErroOperacao, ExecucaoEncerrada
from .modelos import (
    IntegracaoAgendamento,
    IntegracaoArquivo,
    IntegracaoCliente,
    IntegracaoExecucao,
    IntegracaoLayout,
    IntegracaoProcessamento,
    IntegracaoSaida,
    StatusExecucao,
    StatusSaida,
    TipoExecucao,
    agora,
)

log = logging.getLogger(__name__)

USUARIO_AGENDADOR = "agendador"
ABANDONO_PADRAO_MINUTOS = 5
TRAVA_VAGAS_SQLSERVER = text(
    "SET NOCOUNT ON; DECLARE @resultado int; "
    "EXEC @resultado = sp_getapplock @Resource = 'integracao_titulos_vagas', @LockMode = 'Exclusive', "
    "@LockOwner = 'Transaction', @LockTimeout = 30000; "
    "SELECT @resultado;"
)


# O CSV pode ter chegado ao SQL Server, mesmo que um reprocessamento o tenha cancelado depois.
CSV_ENTREGUE = or_(
    IntegracaoSaida.status == StatusSaida.IMPORTADA,
    and_(
        IntegracaoSaida.baixada_em.is_not(None),
        IntegracaoSaida.status != StatusSaida.IMPORTACAO_COM_ERRO,
    ),
)


def _tem_coleta_pendente(sessao: Session, integracao_id: int) -> bool:
    return bool(
        sessao.scalar(
            select(IntegracaoExecucao.id)
            .where(
                IntegracaoExecucao.integracao_id == integracao_id,
                IntegracaoExecucao.status == StatusExecucao.AGUARDANDO,
                IntegracaoExecucao.tipo != TipoExecucao.REPROCESSAMENTO,
            )
            .limit(1)
        )
    )


def enfileirar_coleta(sessao: Session, integracao_id: int, usuario: str) -> IntegracaoExecucao:
    integracao = sessao.get(IntegracaoCliente, integracao_id)
    if integracao is None or not integracao.ativo:
        raise ErroOperacao("INTEGRACAO_INATIVA", "Integração inexistente ou inativa.")
    if _tem_coleta_pendente(sessao, integracao_id):
        raise ErroOperacao("JA_NA_FILA", "Já existe uma execução aguardando para esta integração.")
    execucao = IntegracaoExecucao(
        integracao_id=integracao_id, tipo=TipoExecucao.MANUAL, solicitado_por=usuario
    )
    sessao.add(execucao)
    registrar_historico(sessao, integracao_id, usuario, "EXECUCAO_SOLICITADA")
    sessao.flush()
    return execucao


def pode_ter_sido_importado(sessao: Session, arquivo_id: int) -> bool:
    """Importado, ou com CSV baixado e ainda sem resultado informado."""
    consulta = (
        select(IntegracaoSaida.id)
        .join(IntegracaoProcessamento)
        .where(
            IntegracaoProcessamento.arquivo_id == arquivo_id,
            or_(
                IntegracaoSaida.status == StatusSaida.IMPORTADA,
                and_(
                    IntegracaoSaida.status == StatusSaida.AGUARDANDO_IMPORTACAO,
                    IntegracaoSaida.baixada_em.is_not(None),
                ),
            ),
        )
        .limit(1)
    )
    return sessao.scalar(consulta) is not None


def enfileirar_reprocessamento(
    sessao: Session,
    arquivo_id: int,
    usuario: str,
    motivo: str,
    layout_id: int | None = None,
    permitir_reimportacao: bool = False,
) -> IntegracaoExecucao:
    arquivo = sessao.get(IntegracaoArquivo, arquivo_id)
    if arquivo is None:
        raise ErroOperacao("ARQUIVO_AUSENTE", "Arquivo não encontrado.")
    if not motivo.strip():
        raise ErroOperacao("MOTIVO_OBRIGATORIO", "Informe o motivo do reprocessamento.")
    # Um duplicado tem o mesmo conteúdo do original; reprocessá-lo geraria duas saídas independentes.
    if arquivo.duplicado_de_id is not None:
        raise ErroOperacao(
            "ARQUIVO_DUPLICADO", f"Reprocesse o arquivo original (nº {arquivo.duplicado_de_id})."
        )
    if layout_id is not None:
        layout = sessao.get(IntegracaoLayout, layout_id)
        if layout is None or layout.integracao_id != arquivo.integracao_id:
            raise ErroOperacao("LAYOUT_INVALIDO", "O layout não pertence a esta integração.")
    if pode_ter_sido_importado(sessao, arquivo_id) and not permitir_reimportacao:
        raise ErroOperacao(
            "JA_IMPORTADO",
            "Este arquivo já foi importado ou teve o CSV baixado. Confirme a nova carga para continuar.",
        )
    execucao = IntegracaoExecucao(
        integracao_id=arquivo.integracao_id,
        tipo=TipoExecucao.REPROCESSAMENTO,
        solicitado_por=usuario,
        motivo=motivo.strip()[:500],
        arquivo_reprocessar_id=arquivo_id,
        layout_forcado_id=layout_id,
        permitir_reimportacao=permitir_reimportacao,
    )
    sessao.add(execucao)
    registrar_historico(
        sessao,
        arquivo.integracao_id,
        usuario,
        "REPROCESSAMENTO_SOLICITADO",
        arquivo_id=arquivo_id,
        layout_id=layout_id,
        permitir_reimportacao=permitir_reimportacao,
    )
    sessao.flush()
    return execucao


def enfileirar_vencidas(sessoes: Sessoes, instante: datetime) -> int:
    """Cria execuções para as agendas vencidas. Seguro com mais de um agendador ativo."""
    with sessoes() as sessao:
        vencidas = sessao.scalars(
            select(IntegracaoAgendamento)
            .join(IntegracaoCliente)
            .where(
                IntegracaoAgendamento.ativo == true(),
                IntegracaoCliente.ativo == true(),
                IntegracaoAgendamento.proxima_execucao <= instante,
            )
        ).all()
        criadas = 0
        for agenda_id in [v.id for v in vencidas]:
            try:
                criadas += _enfileirar_vencida(sessao, agenda_id, instante)
                sessao.commit()
            except Exception:  # noqa: BLE001 - uma agenda com defeito não pode parar os outros clientes
                sessao.rollback()
                log.exception("agenda=%s não pôde ser processada", agenda_id)
        return criadas


def _enfileirar_vencida(sessao: Session, agenda_id: int, instante: datetime) -> bool:
    registro = sessao.get_one(IntegracaoAgendamento, agenda_id)
    agenda, prevista = ler_agendamento(registro), registro.proxima_execucao
    # Só avança quem ainda encontra o horário original: impede disparo duplicado.
    avancou = sessao.execute(
        update(IntegracaoAgendamento)
        .where(IntegracaoAgendamento.id == agenda_id, IntegracaoAgendamento.proxima_execucao == prevista)
        .values(proxima_execucao=proxima_execucao(agenda, instante))
        .execution_options(synchronize_session=False)
    ).rowcount
    if (
        not avancou
        or not deve_executar(agenda, prevista, instante)
        or _tem_coleta_pendente(sessao, registro.integracao_id)
    ):
        return False
    sessao.add(
        IntegracaoExecucao(
            integracao_id=registro.integracao_id,
            tipo=TipoExecucao.AGENDADA,
            solicitado_por=USUARIO_AGENDADOR,
        )
    )
    return True


def encerrar_abandonadas(sessoes: Sessoes, instante: datetime, limite_minutos: int) -> int:
    """Libera execuções cujo processo morreu. Os arquivos já baixados seguem na próxima execução."""
    with sessoes.begin() as sessao:
        return sessao.execute(
            update(IntegracaoExecucao)
            .where(
                IntegracaoExecucao.status == StatusExecucao.EXECUTANDO,
                IntegracaoExecucao.batimento_em < instante - timedelta(minutes=limite_minutos),
            )
            .values(
                status=StatusExecucao.ERRO, fim_em=instante, mensagem="Execução interrompida sem conclusão."
            )
        ).rowcount


def travar_cliente(sessao: Session, integracao_id: int) -> None:
    """Até o commit, impede que iniciar e excluir execuções do mesmo cliente se cruzem."""
    sessao.execute(
        update(IntegracaoCliente)
        .where(IntegracaoCliente.id == integracao_id)
        .values(ativo=IntegracaoCliente.ativo)
        .execution_options(synchronize_session=False)
    )


def ocupa_vaga(instante: datetime, abandono_minutos: int) -> ColumnElement[bool]:
    """Executando, ou cancelada cujo processo ainda não parou e segue usando memória."""
    return or_(
        IntegracaoExecucao.status == StatusExecucao.EXECUTANDO,
        and_(
            IntegracaoExecucao.status == StatusExecucao.CANCELADA,
            IntegracaoExecucao.batimento_em >= instante - timedelta(minutes=abandono_minutos),
        ),
    )


def _travar_vagas(sessao: Session) -> bool:
    """Até o commit, só um agendador por vez conta e ocupa vagas. Falso se a trava não veio a tempo."""
    if sessao.get_bind().dialect.name == "mssql":
        # Trava própria: travar uma linha de tabela poderia cruzar com um cancelamento em andamento.
        return sessao.execute(TRAVA_VAGAS_SQLSERVER).scalar_one() >= 0
    # No SQLite, qualquer escrita trava o banco inteiro, mesmo sem alterar nenhuma linha.
    travar_cliente(sessao, 0)
    return True


def _ha_vaga(sessao: Session, instante: datetime, limite: int, abandono_minutos: int) -> bool:
    ocupadas = sessao.scalar(
        select(func.count()).select_from(IntegracaoExecucao).where(ocupa_vaga(instante, abandono_minutos))
    )
    return (ocupadas or 0) < limite


def reivindicar(
    sessoes: Sessoes, instante: datetime, limite: int = 0, abandono_minutos: int = ABANDONO_PADRAO_MINUTOS
) -> int | None:
    """Passa a próxima execução livre para EXECUTANDO e devolve o ID.

    `limite` é o máximo de execuções simultâneas somando todos os agendadores; zero não limita.
    """
    ativa = aliased(IntegracaoExecucao)
    with sessoes() as sessao:
        candidatas = sessao.execute(
            select(IntegracaoExecucao.id, IntegracaoExecucao.integracao_id)
            .where(
                IntegracaoExecucao.status == StatusExecucao.AGUARDANDO,
                ~exists().where(
                    ativa.integracao_id == IntegracaoExecucao.integracao_id,
                    ativa.status == StatusExecucao.EXECUTANDO,
                ),
            )
            .order_by(IntegracaoExecucao.id)
        ).all()
        sessao.rollback()
        for execucao_id, integracao_id in candidatas:
            try:
                if limite:
                    travada = _travar_vagas(sessao)
                    if not travada or not _ha_vaga(sessao, instante, limite, abandono_minutos):
                        sessao.rollback()
                        return None
                travar_cliente(sessao, integracao_id)
                obtida = sessao.execute(
                    update(IntegracaoExecucao)
                    .where(
                        IntegracaoExecucao.id == execucao_id,
                        IntegracaoExecucao.status == StatusExecucao.AGUARDANDO,
                    )
                    .values(status=StatusExecucao.EXECUTANDO, inicio_em=instante, batimento_em=instante)
                ).rowcount
                sessao.commit()
            except IntegrityError:  # Outro processo iniciou a mesma integração (índice único filtrado).
                sessao.rollback()
                continue
            if obtida:
                return execucao_id
    return None


def bater(sessao: Session, execucao_id: int, instante: datetime) -> bool:
    """Renova o sinal de vida. Falso se a execução já não pertence a este processo."""
    return bool(
        sessao.execute(
            update(IntegracaoExecucao)
            .where(
                IntegracaoExecucao.id == execucao_id, IntegracaoExecucao.status == StatusExecucao.EXECUTANDO
            )
            .values(batimento_em=instante)
            .execution_options(synchronize_session=False)
        ).rowcount
    )


def exigir_ativa(sessao: Session, execucao_id: int) -> None:
    if not bater(sessao, execucao_id, agora()):
        raise ExecucaoEncerrada


def sinalizar_vida(sessao: Session, execucao_id: int, instante: datetime) -> None:
    """Como `bater`, mas segue valendo depois de cancelada: ainda há trabalho sendo interrompido."""
    sessao.execute(
        update(IntegracaoExecucao)
        .where(
            IntegracaoExecucao.id == execucao_id,
            IntegracaoExecucao.status.in_([StatusExecucao.EXECUTANDO, StatusExecucao.CANCELADA]),
        )
        .values(batimento_em=instante)
        .execution_options(synchronize_session=False)
    )


def registrar_parada(sessao: Session, execucao_id: int) -> None:
    """Sem batimento, a execução encerrada não tem mais ninguém usando os arquivos dela."""
    sessao.execute(
        update(IntegracaoExecucao)
        .where(IntegracaoExecucao.id == execucao_id, IntegracaoExecucao.status != StatusExecucao.EXECUTANDO)
        .values(batimento_em=None)
        .execution_options(synchronize_session=False)
    )
