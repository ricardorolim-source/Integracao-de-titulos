"""Listas de arquivos recebidos e de saídas, com filtro e ordenação."""

from collections.abc import Callable

from fastapi import APIRouter, Request
from fastapi.responses import Response
from sqlalchemy import Select, select
from sqlalchemy.orm import contains_eager

from ..captura import Recursos
from ..modelos import (
    IntegracaoArquivo,
    IntegracaoCliente,
    IntegracaoProcessamento,
    IntegracaoSaida,
    StatusArquivo,
    StatusSaida,
)
from .listagem import Coluna, Filtro, Tabela, ate, desde, escolha, igual, montar_secao
from .seguranca import Leitor

LINHAS_POR_LISTA = 100


def tabela_arquivos(rotulo: Callable[[str], str]) -> Tabela:
    arquivo = IntegracaoArquivo
    return Tabela(
        prefixo="",
        filtros=(
            escolha("numero", "Nº", arquivo.id),
            escolha("arquivo", "Arquivo", arquivo.nome),
            escolha("cliente", "Integração", IntegracaoCliente.nome),
            Filtro("recebido_de", "Recebido a partir de", "data", desde(arquivo.recebido_em)),
            Filtro("recebido_ate", "Recebido até", "data", ate(arquivo.recebido_em)),
            Filtro(
                "status", "Situação", "opcao", igual(arquivo.status), {s: rotulo(s) for s in StatusArquivo}
            ),
            escolha("mensagem", "Mensagem", arquivo.mensagem),
        ),
        colunas=(
            Coluna("numero", "Nº", arquivo.id, numerica=True),
            Coluna("arquivo", "Arquivo", arquivo.nome),
            Coluna("cliente", "Integração", IntegracaoCliente.nome),
            Coluna("recebido", "Recebido", arquivo.recebido_em),
            Coluna("status", "Situação", arquivo.status),
            Coluna("mensagem", "Mensagem", arquivo.mensagem),
        ),
        ordem_padrao="-numero",
        chave=arquivo.id,
    )


def tabela_saidas(rotulo: Callable[[str], str]) -> Tabela:
    saida = IntegracaoSaida
    return Tabela(
        prefixo="",
        filtros=(
            escolha("numero", "Nº", saida.id),
            escolha("arquivo", "Arquivo de origem", IntegracaoArquivo.nome),
            escolha("registros", "Registros", saida.quantidade),
            Filtro("gerada_de", "Gerada a partir de", "data", desde(saida.gerada_em)),
            Filtro("gerada_ate", "Gerada até", "data", ate(saida.gerada_em)),
            Filtro("status", "Situação", "opcao", igual(saida.status), {s: rotulo(s) for s in StatusSaida}),
        ),
        colunas=(
            Coluna("numero", "Nº", saida.id, numerica=True),
            Coluna("arquivo", "Arquivo de origem", IntegracaoArquivo.nome),
            Coluna("registros", "Registros", saida.quantidade, numerica=True),
            Coluna("gerada", "Gerada", saida.gerada_em),
            Coluna("status", "Situação", saida.status),
        ),
        ordem_padrao="-numero",
        chave=saida.id,
    )


def consultar_arquivos() -> Select:
    return (
        select(IntegracaoArquivo)
        .join(IntegracaoArquivo.integracao)
        .options(contains_eager(IntegracaoArquivo.integracao))
    )


def consultar_saidas() -> Select:
    return (
        select(IntegracaoSaida)
        .join(IntegracaoSaida.processamento)
        .join(IntegracaoProcessamento.arquivo)
        .options(
            contains_eager(IntegracaoSaida.processamento).contains_eager(IntegracaoProcessamento.arquivo)
        )
    )


def rotas_consultas(recursos: Recursos, pagina, rotulo: Callable[[str], str]) -> APIRouter:  # noqa: ANN001
    rotas = APIRouter()
    arquivos_filtraveis, saidas_filtraveis = tabela_arquivos(rotulo), tabela_saidas(rotulo)

    @rotas.get("/arquivos")
    def arquivos(request: Request, usuario: Leitor) -> Response:
        listagem = arquivos_filtraveis.ler(request.query_params)
        with recursos.sessoes() as sessao:
            lista, total = listagem.buscar(sessao, consultar_arquivos(), LINHAS_POR_LISTA)
            secao = montar_secao(request, sessao, "lista", listagem, consultar_arquivos())
            return pagina(request, "arquivos.html", usuario=usuario, arquivos=lista, total=total, secao=secao)

    @rotas.get("/saidas")
    def saidas(request: Request, usuario: Leitor) -> Response:
        listagem = saidas_filtraveis.ler(request.query_params)
        with recursos.sessoes() as sessao:
            lista, total = listagem.buscar(sessao, consultar_saidas(), LINHAS_POR_LISTA)
            secao = montar_secao(request, sessao, "lista", listagem, consultar_saidas())
            return pagina(request, "saidas.html", usuario=usuario, saidas=lista, total=total, secao=secao)

    return rotas
