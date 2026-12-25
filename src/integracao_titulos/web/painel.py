"""Tela inicial: totais, integrações e últimas execuções, com filtro e ordenação."""

from collections.abc import Callable

from fastapi import APIRouter, Request
from fastapi.responses import Response
from sqlalchemy import Select, and_, case, func, select, true
from sqlalchemy.orm import Session, contains_eager

from ..andamento import diagnosticar
from ..captura import Recursos
from ..modelos import (
    IntegracaoAgendamento,
    IntegracaoArquivo,
    IntegracaoCliente,
    IntegracaoDestino,
    IntegracaoExecucao,
    IntegracaoSaida,
    StatusArquivo,
    StatusExecucao,
    StatusSaida,
    TipoExecucao,
)
from .listagem import Coluna, Filtro, Tabela, ate, desde, escolha, igual, montar_secao
from .seguranca import Leitor

EXECUCOES_POR_PAGINA = 30

_AGENDADA = and_(IntegracaoCliente.ativo == true(), IntegracaoAgendamento.ativo == true())
_COM_AGENDA = func.coalesce(case((_AGENDADA, 1)), 0)
_HOMOLOGADO = func.coalesce(case((IntegracaoDestino.homologado == true(), 1)), 0)


def _tabela_integracoes() -> Tabela:
    return Tabela(
        prefixo="i",
        filtros=(
            escolha("nome", "Integração", IntegracaoCliente.nome),
            Filtro("pessoas", "Pessoas_ID", "numero", igual(IntegracaoCliente.pessoas_id)),
            Filtro(
                "proxima",
                "Próxima execução",
                "opcao",
                lambda valor: (valor == "agendada") == _COM_AGENDA,
                {"agendada": "Com horário marcado", "manual": "Somente manual"},
            ),
            Filtro(
                "contrato",
                "Contrato CSV",
                "opcao",
                lambda valor: (valor == "sim") == _HOMOLOGADO,
                {"sim": "Homologado", "nao": "Não homologado"},
            ),
        ),
        colunas=(
            Coluna("nome", "Integração", IntegracaoCliente.nome),
            Coluna("pessoas", "Pessoas_ID", IntegracaoCliente.pessoas_id, numerica=True),
            Coluna("proxima", "Próxima execução", case((_AGENDADA, IntegracaoAgendamento.proxima_execucao))),
            Coluna("contrato", "Contrato CSV", -_HOMOLOGADO),
        ),
        ordem_padrao="nome",
        chave=IntegracaoCliente.id,
    )


def _tabela_execucoes(rotulo: Callable[[str], str]) -> Tabela:
    execucao = IntegracaoExecucao
    return Tabela(
        prefixo="e",
        filtros=(
            escolha("numero", "Nº", execucao.id),
            escolha("nome", "Integração", IntegracaoCliente.nome),
            Filtro("tipo", "Tipo", "opcao", igual(execucao.tipo), {t: rotulo(t) for t in TipoExecucao}),
            Filtro(
                "situacao",
                "Situação",
                "opcao",
                igual(execucao.status),
                {s: rotulo(s) for s in StatusExecucao},
            ),
            Filtro("criada_de", "Criada a partir de", "data", desde(execucao.criado_em)),
            Filtro("criada_ate", "Criada até", "data", ate(execucao.criado_em)),
            Filtro("fim_de", "Fim a partir de", "data", desde(execucao.fim_em)),
            Filtro("fim_ate", "Fim até", "data", ate(execucao.fim_em)),
            escolha("solicitante", "Solicitante", execucao.solicitado_por),
        ),
        colunas=(
            Coluna("numero", "Nº", execucao.id, numerica=True),
            Coluna("nome", "Integração", IntegracaoCliente.nome),
            Coluna("tipo", "Tipo", execucao.tipo),
            Coluna("situacao", "Situação", execucao.status),
            Coluna("criada", "Criada", execucao.criado_em),
            Coluna("fim", "Fim", execucao.fim_em),
            Coluna("solicitante", "Solicitante", execucao.solicitado_por),
        ),
        ordem_padrao="-numero",
        chave=execucao.id,
    )


def _consultar_integracoes() -> Select:
    return (
        select(IntegracaoCliente)
        .outerjoin(IntegracaoCliente.agendamento)
        .outerjoin(IntegracaoCliente.destino)
        .options(contains_eager(IntegracaoCliente.agendamento), contains_eager(IntegracaoCliente.destino))
    )


def _consultar_execucoes() -> Select:
    return (
        select(IntegracaoExecucao)
        .join(IntegracaoExecucao.integracao)
        .options(contains_eager(IntegracaoExecucao.integracao))
    )


def _somar_totais(sessao: Session) -> dict[str, int]:
    def contar(coluna, *situacoes: str) -> int:  # noqa: ANN001
        consulta = select(func.count()).select_from(coluna.class_).where(coluna.in_(situacoes))
        return sessao.scalar(consulta) or 0

    return {
        "Na fila": contar(IntegracaoExecucao.status, StatusExecucao.AGUARDANDO),
        "Em execução": contar(IntegracaoExecucao.status, StatusExecucao.EXECUTANDO),
        "Arquivos para analisar": contar(
            IntegracaoArquivo.status, StatusArquivo.EM_ANALISE, StatusArquivo.REJEITADO, StatusArquivo.ERRO
        ),
        "CSV a importar": contar(IntegracaoSaida.status, StatusSaida.AGUARDANDO_IMPORTACAO),
    }


def rotas_painel(recursos: Recursos, pagina, rotulo: Callable[[str], str]) -> APIRouter:  # noqa: ANN001
    rotas = APIRouter()
    tabela_integracoes, tabela_execucoes = _tabela_integracoes(), _tabela_execucoes(rotulo)

    @rotas.get("/")
    def painel(request: Request, usuario: Leitor) -> Response:
        filtro_i = tabela_integracoes.ler(request.query_params)
        filtro_e = tabela_execucoes.ler(request.query_params)
        with recursos.sessoes() as sessao:
            execucoes, total = filtro_e.buscar(sessao, _consultar_execucoes(), EXECUCOES_POR_PAGINA)
            integracoes, _ = filtro_i.buscar(sessao, _consultar_integracoes())
            totais = _somar_totais(sessao)
            return pagina(
                request,
                "painel.html",
                usuario=usuario,
                integracoes=integracoes,
                execucoes=execucoes,
                total_execucoes=total,
                totais=totais,
                diagnosticos={
                    e.id: d for e in execucoes if (d := diagnosticar(sessao, e, recursos.ambiente))
                },
                ha_ativas=totais["Na fila"] + totais["Em execução"] > 0,
                secao_integracoes=montar_secao(
                    request, sessao, "integracoes", filtro_i, _consultar_integracoes(), filtro_e
                ),
                secao_execucoes=montar_secao(
                    request, sessao, "execucoes", filtro_e, _consultar_execucoes(), filtro_i
                ),
            )

    return rotas
