"""Painel operacional: execuções, arquivos, reprocessamento, saídas e teste de arquivo.

O painel só enfileira pedidos; quem processa é o serviço `integracao agendador`.
"""

import re
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, update
from starlette.middleware.sessions import SessionMiddleware

from ..andamento import diagnosticar, listar_etapas
from ..cadastro import ler_contrato, ler_layout, registrar_historico
from ..captura import Recursos
from ..conectores.base import copiar_com_hash
from ..configuracao import ContratoCsv, Layout
from ..erros import ErroIntegracao, ErroOperacao
from ..fila import enfileirar_coleta, enfileirar_reprocessamento, pode_ter_sido_importado
from ..identificacao import identificar
from ..listas import ler_exclusao
from ..manutencao import exigir_layout
from ..modelos import (
    IntegracaoArquivo,
    IntegracaoCliente,
    IntegracaoExecucao,
    IntegracaoLayout,
    IntegracaoProcessamento,
    IntegracaoRascunho,
    IntegracaoRegistroErro,
    IntegracaoSaida,
    IntegracaoUsuario,
    StatusSaida,
    agora,
)
from ..pacotes import conteudo
from ..processamento import avaliar, avisos_de_homologacao
from ..usuarios import autenticar
from .batimento import rotas_batimento
from .cadastros import rotas_cadastros
from .consultas import LINHAS_POR_LISTA, rotas_consultas
from .execucoes import rotas_execucoes
from .layouts import rotas_layouts
from .listagem import FUSO_EXIBICAO, FiltroAtual
from .painel import rotas_painel
from .regras_batimento import rotas_regras_batimento
from .seguranca import (
    ESPERA_VERIFICACAO_SEGUNDOS,
    SESSAO_SEGUNDOS,
    Leitor,
    LimiteCorpo,
    LimiteLogin,
    Operador,
    SessoesAtivas,
    proteger,
)

PASTA = Path(__file__).parent
ROTULOS = {
    "SUCESSO_COM_REJEICOES": "Sucesso com rejeições",
    "EM_ANALISE": "Em análise",
    "AGUARDANDO_IMPORTACAO": "Aguardando importação",
    "IMPORTACAO_COM_ERRO": "Importação com erro",
    "CRITICA": "Crítica",
    "USUARIO_SALVO": "Usuário salvo",
    "CONFIGURACAO_PUBLICADA": "Configuração publicada",
    "EXECUCAO_SOLICITADA": "Execução solicitada",
    "EXECUCAO_CANCELADA": "Execução cancelada",
    "EXECUCAO_EXCLUIDA": "Execução excluída",
    "IMPORTACAO_INFORMADA": "Importação informada",
    "SITUACAO_ALTERADA": "Situação alterada",
    "CSV_BAIXADO": "CSV baixado",
    "BATIMENTO_SOLICITADO": "Batimento solicitado",
    "BATIMENTO_BAIXADO": "Arquivo do batimento baixado",
    "BATIMENTO_IMPORTACAO": "Importação do batimento informada",
    "REGRAS_BATIMENTO_RASCUNHO": "Rascunho das regras do batimento criado",
    "REGRAS_BATIMENTO_PUBLICADAS": "Regras do batimento publicadas",
    "REGRAS_BATIMENTO_DESCARTADAS": "Rascunho das regras do batimento descartado",
}
LINHAS_PREVIA = 20
ETAPAS_POR_PAGINA = 200


def _data_local(valor: datetime | None) -> str:
    if valor is None:
        return "–"
    return valor.replace(tzinfo=UTC).astimezone(FUSO_EXIBICAO).strftime("%d/%m/%Y %H:%M")


def _hora_local(valor: datetime) -> str:
    return valor.replace(tzinfo=UTC).astimezone(FUSO_EXIBICAO).strftime("%d/%m %H:%M:%S")


def _rotulo(codigo: str) -> str:
    return ROTULOS.get(codigo, codigo.replace("_", " ").capitalize())


def criar_app(recursos: Recursos) -> FastAPI:
    app = FastAPI(title="Integração de títulos", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.recursos = recursos
    app.state.sessoes_ativas = SessoesAtivas()
    app.middleware("http")(proteger)
    app.add_middleware(
        LimiteCorpo,
        sessoes=app.state.sessoes_ativas,
        max_arquivo=recursos.ambiente.max_arquivo_bytes,
    )
    # Chave nova a cada início: reiniciar o painel encerra as sessões abertas.
    app.add_middleware(
        SessionMiddleware,
        secret_key=secrets.token_hex(32),
        max_age=SESSAO_SEGUNDOS,
        same_site="strict",
        https_only=recursos.ambiente.cookie_seguro,
    )
    app.mount("/estatico", StaticFiles(directory=PASTA / "estatico"), name="estatico")
    modelos = Jinja2Templates(directory=PASTA / "templates")
    modelos.env.filters["data"] = _data_local
    modelos.env.filters["hora"] = _hora_local
    modelos.env.filters["rotulo"] = _rotulo

    def pagina(request: Request, nome: str, status_code: int = 200, **contexto: object) -> HTMLResponse:
        return modelos.TemplateResponse(request, nome, contexto, status_code=status_code)

    @app.exception_handler(ErroIntegracao)
    async def _erro_previsto(request: Request, erro: ErroIntegracao) -> HTMLResponse:
        return pagina(request, "erro.html", 409, mensagem=erro.mensagem)

    @app.exception_handler(HTTPException)
    async def _erro_http(request: Request, erro: HTTPException) -> Response:
        if erro.status_code == 303 and erro.headers:
            return RedirectResponse(erro.headers["Location"], status_code=303)
        return pagina(request, "erro.html", erro.status_code, mensagem=erro.detail)

    _rotas_acesso(app, recursos, pagina)
    _rotas_consulta(app, recursos, pagina)
    _rotas_operacao(app, recursos)
    _rotas_teste(app, recursos, pagina)
    app.include_router(rotas_painel(recursos, pagina, _rotulo))
    app.include_router(rotas_consultas(recursos, pagina, _rotulo))
    app.include_router(rotas_execucoes(recursos, pagina))
    app.include_router(rotas_batimento(recursos, pagina))
    app.include_router(rotas_cadastros(recursos, pagina))
    app.include_router(rotas_layouts(recursos, pagina))
    app.include_router(rotas_regras_batimento(recursos, pagina))
    return app


def _rotas_acesso(app: FastAPI, recursos: Recursos, pagina) -> None:  # noqa: ANN001
    limite = LimiteLogin()
    ativas: SessoesAtivas = app.state.sessoes_ativas

    @app.get("/login")
    def formulario_login(request: Request) -> Response:
        return pagina(request, "login.html", falhou=False)

    def muitas_tentativas(request: Request) -> Response:
        mensagem = "Muitas tentativas. Aguarde alguns minutos."
        return pagina(request, "erro.html", 429, mensagem=mensagem)

    @app.post("/login")
    def entrar(request: Request, login: Annotated[str, Form()], senha: Annotated[str, Form()]) -> Response:
        chave = login.strip().lower()[:60]
        if not limite.tentar(chave) or not limite.verificacoes.acquire(timeout=ESPERA_VERIFICACAO_SEGUNDOS):
            return muitas_tentativas(request)
        try:
            with recursos.sessoes() as sessao:
                usuario = autenticar(sessao, login, senha)
        finally:
            limite.verificacoes.release()
        if usuario is None:
            return pagina(request, "login.html", 401, falhou=True)
        limite.limpar(chave)
        request.session.clear()
        request.session["token"] = ativas.criar(usuario)
        return RedirectResponse("/", status_code=303)

    @app.post("/sair")
    def sair(request: Request) -> Response:
        ativas.encerrar(request.session.get("token"))
        request.session.clear()
        return RedirectResponse("/login", status_code=303)


def _rotas_consulta(app: FastAPI, recursos: Recursos, pagina) -> None:  # noqa: ANN001
    @app.get("/execucoes/{execucao_id}")
    def execucao(request: Request, execucao_id: int, usuario: Leitor) -> Response:
        with recursos.sessoes() as sessao:
            registro = sessao.get(IntegracaoExecucao, execucao_id)
            if registro is None:
                raise HTTPException(404, "Execução não encontrada.")
            return pagina(
                request,
                "execucao.html",
                usuario=usuario,
                execucao=registro,
                diagnostico=diagnosticar(sessao, registro, recursos.ambiente),
                etapas=listar_etapas(sessao, execucao_id, ETAPAS_POR_PAGINA),
                limite=ETAPAS_POR_PAGINA,
            )

    @app.get("/arquivos/{arquivo_id}")
    def arquivo(request: Request, arquivo_id: int, usuario: Leitor) -> Response:
        with recursos.sessoes() as sessao:
            registro = sessao.get(IntegracaoArquivo, arquivo_id)
            if registro is None:
                raise HTTPException(404, "Arquivo não encontrado.")
            processamentos = sorted(registro.processamentos, key=lambda p: p.id, reverse=True)
            erros = []
            if processamentos:
                erros = sessao.scalars(
                    select(IntegracaoRegistroErro)
                    .where(IntegracaoRegistroErro.processamento_id == processamentos[0].id)
                    .order_by(IntegracaoRegistroErro.id)
                    .limit(LINHAS_POR_LISTA)
                ).all()
            layouts = sorted(registro.integracao.layouts, key=lambda x: (x.nome, -x.versao))
            return pagina(
                request,
                "arquivo.html",
                usuario=usuario,
                arquivo=registro,
                processamentos=processamentos,
                erros=erros,
                layouts=layouts,
                importado=pode_ter_sido_importado(sessao, arquivo_id),
                limite=LINHAS_POR_LISTA,
            )

    @app.get("/processamentos/{processamento_id}/{documento}")
    def documento(processamento_id: int, documento: str, usuario: Leitor) -> Response:
        with recursos.sessoes() as sessao:
            registro = sessao.get(IntegracaoProcessamento, processamento_id)
            caminhos = (
                {"rejeicoes": registro.caminho_rejeicoes, "manifesto": registro.caminho_manifesto}
                if registro
                else {}
            )
        relativo = caminhos.get(documento)
        if relativo is None:
            raise HTTPException(404, "Documento não encontrado.")
        caminho = recursos.armazenamento.abrir(relativo)
        return FileResponse(caminho, filename=caminho.name, media_type="application/octet-stream")


def _rotas_operacao(app: FastAPI, recursos: Recursos) -> None:
    @app.post("/integracoes/{integracao_id}/executar")
    def executar_agora(integracao_id: int, usuario: Operador) -> Response:
        with recursos.sessoes.begin() as sessao:
            execucao_id = enfileirar_coleta(sessao, integracao_id, usuario.login).id
        return RedirectResponse(f"/execucoes/{execucao_id}", status_code=303)

    @app.post("/arquivos/{arquivo_id}/reprocessar")
    def reprocessar(
        arquivo_id: int,
        usuario: Operador,
        motivo: Annotated[str, Form()],
        layout_id: Annotated[str, Form()] = "",
        confirmar_reimportacao: Annotated[bool, Form()] = False,
    ) -> Response:
        if layout_id and not layout_id.isdecimal():
            raise HTTPException(422, "Layout inválido.")
        with recursos.sessoes.begin() as sessao:
            execucao_id = enfileirar_reprocessamento(
                sessao,
                arquivo_id,
                usuario.login,
                motivo,
                int(layout_id) if layout_id else None,
                confirmar_reimportacao,
            ).id
        return RedirectResponse(f"/execucoes/{execucao_id}", status_code=303)

    @app.get("/saidas/{saida_id}/csv")
    def baixar_csv(saida_id: int, usuario: Operador) -> Response:
        with recursos.sessoes.begin() as sessao:
            saida = sessao.get(IntegracaoSaida, saida_id)
            if saida is None:
                raise HTTPException(404, "Saída não encontrada.")
            # Registra a entrega na mesma instrução que verifica a situação, contra um reprocessamento.
            entregue = sessao.execute(
                update(IntegracaoSaida)
                .where(IntegracaoSaida.id == saida_id, IntegracaoSaida.status != StatusSaida.CANCELADA)
                .values(baixada_em=agora())
            ).rowcount
            if not entregue:
                raise ErroOperacao("SAIDA_CANCELADA", "Esta saída foi substituída e não deve ser importada.")
            caminho = recursos.armazenamento.abrir(saida.caminho)
            integracao_id = saida.processamento.execucao.integracao_id
            registrar_historico(sessao, integracao_id, usuario.login, "CSV_BAIXADO", saida_id=saida_id)
        return FileResponse(caminho, filename=caminho.name, media_type="text/csv")

    @app.post("/saidas/{saida_id}/status")
    def informar_importacao(
        saida_id: int,
        usuario: Operador,
        resultado: Annotated[StatusSaida, Form()],
        filtro: FiltroAtual = "",
    ) -> Response:
        if resultado not in (StatusSaida.IMPORTADA, StatusSaida.IMPORTACAO_COM_ERRO):
            raise HTTPException(422, "Resultado inválido.")
        with recursos.sessoes.begin() as sessao:
            alteradas = sessao.execute(
                update(IntegracaoSaida)
                .where(
                    IntegracaoSaida.id == saida_id,
                    IntegracaoSaida.status.in_(
                        [StatusSaida.AGUARDANDO_IMPORTACAO, StatusSaida.IMPORTACAO_COM_ERRO]
                    ),
                )
                .values(status=resultado, atualizada_em=agora(), atualizada_por=usuario.login)
            ).rowcount
            if not alteradas:
                raise ErroOperacao(
                    "SITUACAO_INVALIDA", "A saída já foi importada, substituída ou não existe."
                )
            saida = sessao.get_one(IntegracaoSaida, saida_id)
            registrar_historico(
                sessao,
                saida.processamento.execucao.integracao_id,
                usuario.login,
                "IMPORTACAO_INFORMADA",
                saida_id=saida_id,
                resultado=resultado,
            )
        return RedirectResponse(f"/saidas?{filtro}" if filtro else "/saidas", status_code=303)


def _rotas_teste(app: FastAPI, recursos: Recursos, pagina) -> None:  # noqa: ANN001
    def layouts_disponiveis(usuario: IntegracaoUsuario) -> list[tuple[str, str]]:
        """Versões publicadas e, para quem administra, rascunhos (prefixo 'r')."""
        with recursos.sessoes() as sessao:
            registros = sessao.scalars(
                select(IntegracaoLayout)
                .join(IntegracaoCliente)
                .order_by(IntegracaoCliente.nome, IntegracaoLayout.nome, IntegracaoLayout.versao.desc())
            ).all()
            opcoes = [(str(r.id), f"{r.integracao.nome}: {r.nome} v{r.versao}") for r in registros]
            if usuario.administra:
                rascunhos = sessao.scalars(select(IntegracaoRascunho).order_by(IntegracaoRascunho.id)).all()
                opcoes += [(f"r{r.id}", f"{r.integracao.nome}: {r.nome} (rascunho)") for r in rascunhos]
            return opcoes

    def carregar(codigo: str, usuario: IntegracaoUsuario) -> tuple[Layout, ContratoCsv]:
        rascunho = codigo.startswith("r") and usuario.administra
        numero = codigo.removeprefix("r") if rascunho else codigo
        if not re.fullmatch(r"[0-9]{1,9}", numero):
            raise HTTPException(422, "Layout inválido.")
        with recursos.sessoes() as sessao:
            registro = sessao.get(IntegracaoRascunho if rascunho else IntegracaoLayout, int(numero))
            if registro is None:
                raise HTTPException(404, "Layout não encontrado.")
            layout = exigir_layout(sessao, registro) if rascunho else ler_layout(registro)
            return layout, ler_contrato(registro.integracao)

    @app.get("/testar")
    def formulario_teste(request: Request, usuario: Operador, layout_id: str = "") -> Response:
        opcoes = layouts_disponiveis(usuario)
        return pagina(
            request, "testar.html", usuario=usuario, layouts=opcoes, previa=None, layout_id=layout_id
        )

    @app.post("/testar")
    def testar(
        request: Request, usuario: Operador, layout_id: Annotated[str, Form()], arquivo: UploadFile
    ) -> Response:
        """Mostra o resultado sem gravar arquivo, execução ou saída."""
        layout, contrato = carregar(layout_id, usuario)
        with recursos.armazenamento.temporario() as temporario:
            copiar_com_hash(arquivo.file, temporario, recursos.ambiente.max_arquivo_bytes)
            limite = recursos.ambiente.max_arquivo_bytes
            nome = arquivo.filename or ""
            with conteudo(temporario, nome, recursos.armazenamento.temporario, limite) as aberto:
                _, registros = identificar([layout], aberto, recursos.ambiente.limites)
            resultado = avaliar(layout, registros, contrato, ler_exclusao(layout, recursos.ambiente))
        previa = {
            "resultado": resultado,
            "registros": resultado.aceitos[:LINHAS_PREVIA],
            "ocorrencias": resultado.ocorrencias[:LINHAS_POR_LISTA],
            "avisos": avisos_de_homologacao(layout, contrato),
            "usa_lista": layout.exclusao is not None,
            "bloqueado": bool(resultado.linhas_rejeitadas) and layout.rejeicao == "total",
        }
        return pagina(
            request,
            "testar.html",
            usuario=usuario,
            layouts=layouts_disponiveis(usuario),
            previa=previa,
            layout_id=layout_id,
        )
