"""Telas de cadastro: clientes, origens, agenda, destino e usuários. Só para administradores."""

from collections.abc import Callable
from contextlib import suppress
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy import ColumnElement, Select, case, distinct, false, func, select, true
from sqlalchemy.orm import InstrumentedAttribute, Session, selectinload
from starlette.datastructures import FormData

from ..batimento.rotina import criar_pastas_entrada
from ..cadastro import ler_agendamento, ler_contrato, ler_origem
from ..captura import Recursos
from ..configuracao import Agendamento, ContratoCsv, OrigemDiretorio, OrigemSftp
from ..erros import ErroIntegracao
from ..exclusao import excluir_cliente, resumir_cliente
from ..manutencao import (
    DadosCliente,
    NovoCliente,
    alterar_cliente,
    ativar_cliente,
    ativar_origem,
    criar_cliente,
    pendencias_do_cliente,
    salvar_agenda,
    salvar_destino,
    salvar_origem,
)
from ..modelos import (
    IntegracaoCliente,
    IntegracaoHistorico,
    IntegracaoLayout,
    IntegracaoOrigem,
    IntegracaoRascunho,
    IntegracaoUsuario,
    Perfil,
)
from ..usuarios import alterar_acesso, criar_usuario, redefinir_senha
from .formularios import ler, montar, traduzir_erros
from .listagem import Coluna, Condicao, Filtro, FiltroAtual, Tabela, contem, escolha, igual, montar_secao
from .seguranca import Administrador, exigir_administrador

EVENTOS_POR_PAGINA = 20
ORIGENS = {"diretorio": OrigemDiretorio, "sftp": OrigemSftp}
SITUACOES = {"ativo": "Ativo", "inativo": "Inativo"}
NOMES_ORIGENS = {"diretorio": "pasta", "sftp": "servidor SFTP"}


def _ativo(coluna: InstrumentedAttribute) -> Condicao:
    return lambda valor: coluna == (true() if valor == "ativo" else false())


def _ordem_ativo(coluna: InstrumentedAttribute) -> ColumnElement:
    return case((coluna == true(), 0), else_=1)


def _quantidade(contagem, coluna_cliente, *condicoes):  # noqa: ANN001, ANN202
    return (
        select(func.count(contagem))
        .where(coluna_cliente == IntegracaoCliente.id, *condicoes)
        .correlate(IntegracaoCliente)
        .scalar_subquery()
    )


def tabela_clientes() -> Tabela:
    cliente = IntegracaoCliente
    origens = _quantidade(
        IntegracaoOrigem.id, IntegracaoOrigem.integracao_id, IntegracaoOrigem.ativo == true()
    )
    layouts = _quantidade(distinct(IntegracaoLayout.nome), IntegracaoLayout.integracao_id)
    rascunhos = _quantidade(IntegracaoRascunho.id, IntegracaoRascunho.integracao_id)
    return Tabela(
        prefixo="",
        filtros=(
            escolha("nome", "Cliente", cliente.nome),
            escolha("codigo", "Código", cliente.codigo),
            escolha("pessoas", "Pessoas_ID", cliente.pessoas_id),
            Filtro("situacao", "Situação", "opcao", _ativo(cliente.ativo), SITUACOES),
            Filtro("origens", "Origens ativas", "numero", igual(origens)),
            Filtro("layouts", "Layouts", "numero", igual(layouts)),
            Filtro("rascunhos", "Rascunhos", "numero", igual(rascunhos)),
        ),
        colunas=(
            Coluna("nome", "Cliente", cliente.nome),
            Coluna("codigo", "Código", cliente.codigo),
            Coluna("pessoas", "Pessoas_ID", cliente.pessoas_id, numerica=True),
            Coluna("situacao", "Situação", _ordem_ativo(cliente.ativo)),
            Coluna("origens", "Origens ativas", origens, numerica=True),
            Coluna("layouts", "Layouts", layouts, numerica=True),
            Coluna("rascunhos", "Rascunhos", rascunhos, numerica=True),
        ),
        ordem_padrao="nome",
        chave=cliente.id,
    )


def consultar_clientes() -> Select:
    return select(IntegracaoCliente).options(
        selectinload(IntegracaoCliente.origens),
        selectinload(IntegracaoCliente.layouts).load_only(IntegracaoLayout.nome),
        selectinload(IntegracaoCliente.rascunhos).load_only(IntegracaoRascunho.nome),
    )


def tabela_usuarios() -> Tabela:
    usuario = IntegracaoUsuario
    return Tabela(
        prefixo="",
        filtros=(
            Filtro("login", "Login", "texto", contem(usuario.login)),
            Filtro("perfil", "Perfil", "opcao", igual(usuario.perfil), {p: p.capitalize() for p in Perfil}),
            Filtro("situacao", "Situação", "opcao", _ativo(usuario.ativo), SITUACOES),
        ),
        colunas=(
            Coluna("login", "Login", usuario.login),
            Coluna("perfil", "Perfil", usuario.perfil),
            Coluna("situacao", "Situação", _ordem_ativo(usuario.ativo)),
        ),
        ordem_padrao="login",
        chave=usuario.id,
    )


async def _formulario(request: Request) -> FormData:
    return await request.form()


Formulario = Annotated[FormData, Depends(_formulario)]


def redirecionar(destino: str) -> Response:
    return RedirectResponse(destino, status_code=303)


def tentar(acao: Callable[[], object]) -> list[str]:
    """Executa a gravação e devolve os problemas, para reexibir o formulário preenchido."""
    try:
        acao()
    except ValidationError as erro:
        return traduzir_erros(erro)
    except ErroIntegracao as erro:
        return [erro.mensagem]
    return []


def obter[T](sessao: Session, tabela: type[T], registro_id: int) -> T:
    registro = sessao.get(tabela, registro_id)
    if registro is None:
        raise HTTPException(404, "Cadastro não encontrado.")
    return registro


def rotas_cadastros(recursos: Recursos, pagina) -> APIRouter:  # noqa: ANN001
    # A dependência no roteador protege também as rotas que forem acrescentadas depois.
    rotas = APIRouter(prefix="/cadastros", dependencies=[Depends(exigir_administrador)])
    _rotas_clientes(rotas, recursos, pagina)
    _rotas_exclusao(rotas, recursos, pagina)
    _rotas_origens(rotas, recursos, pagina)
    _rotas_agenda_e_destino(rotas, recursos, pagina)
    _rotas_usuarios(rotas, recursos, pagina)
    return rotas


def _rotas_clientes(rotas: APIRouter, recursos: Recursos, pagina) -> None:  # noqa: ANN001
    clientes_filtraveis = tabela_clientes()

    @rotas.get("")
    def listar(request: Request, usuario: Administrador) -> Response:
        listagem = clientes_filtraveis.ler(request.query_params)
        with recursos.sessoes() as sessao:
            clientes, _ = listagem.buscar(sessao, consultar_clientes())
            secao = montar_secao(request, sessao, "lista", listagem, consultar_clientes())
            return pagina(request, "cad_clientes.html", usuario=usuario, clientes=clientes, secao=secao)

    def tela_novo(request: Request, usuario: IntegracaoUsuario, dados: dict, erros: list[str]) -> Response:
        return pagina(
            request,
            "cad_formulario.html",
            422 if erros else 200,
            usuario=usuario,
            titulo="Novo cliente",
            voltar="/cadastros",
            entradas=montar(NovoCliente, dados),
            erros=erros,
            nota="O cliente nasce inativo. Depois, cadastre a origem e o layout e ative-o.",
        )

    @rotas.get("/clientes/novo")
    def novo(request: Request, usuario: Administrador) -> Response:
        return tela_novo(request, usuario, {}, [])

    @rotas.post("/clientes/novo")
    def criar(request: Request, usuario: Administrador, formulario: Formulario) -> Response:
        dados = ler(NovoCliente, formulario)
        criados: list[int] = []

        def gravar() -> None:
            with recursos.sessoes.begin() as sessao:
                criados.append(criar_cliente(sessao, NovoCliente.model_validate(dados), usuario.login).id)

        if erros := tentar(gravar):
            return tela_novo(request, usuario, dados, erros)
        # Só uma facilidade: se falhar, o primeiro batimento cria as pastas ou mostra o motivo.
        with suppress(OSError):
            criar_pastas_entrada(recursos.ambiente.do_cliente(dados["codigo"].strip()))
        return redirecionar(f"/cadastros/clientes/{criados[0]}")

    def tela_cliente(
        request: Request,
        usuario: IntegracaoUsuario,
        cliente_id: int,
        dados: dict | None = None,
        erros: list[str] | None = None,
    ) -> Response:
        with recursos.sessoes() as sessao:
            cliente = obter(sessao, IntegracaoCliente, cliente_id)
            atuais = {"nome": cliente.nome, "pessoas_id": cliente.pessoas_id, "descricao": cliente.descricao}
            historico = sessao.scalars(
                select(IntegracaoHistorico)
                .where(IntegracaoHistorico.integracao_id == cliente_id)
                .order_by(IntegracaoHistorico.id.desc())
                .limit(EVENTOS_POR_PAGINA)
            ).all()
            agenda = cliente.agendamento
            return pagina(
                request,
                "cad_cliente.html",
                422 if erros else 200,
                usuario=usuario,
                cliente=cliente,
                entradas=montar(DadosCliente, dados or atuais),
                erros=erros or [],
                pendencias=pendencias_do_cliente(cliente),
                origens=[(o, ler_origem(o)) for o in cliente.origens],
                agenda=ler_agendamento(agenda) if agenda is not None and agenda.ativo else None,
                contrato=ler_contrato(cliente),
                layouts=sorted(cliente.layouts, key=lambda x: (x.nome, -x.versao)),
                historico=historico,
            )

    @rotas.get("/clientes/{cliente_id}")
    def cliente(request: Request, cliente_id: int, usuario: Administrador) -> Response:
        return tela_cliente(request, usuario, cliente_id)

    @rotas.post("/clientes/{cliente_id}")
    def alterar(
        request: Request, cliente_id: int, usuario: Administrador, formulario: Formulario
    ) -> Response:
        dados = ler(DadosCliente, formulario)

        def gravar() -> None:
            with recursos.sessoes.begin() as sessao:
                registro = obter(sessao, IntegracaoCliente, cliente_id)
                alterar_cliente(sessao, registro, DadosCliente.model_validate(dados), usuario.login)

        if erros := tentar(gravar):
            return tela_cliente(request, usuario, cliente_id, dados, erros)
        return redirecionar(f"/cadastros/clientes/{cliente_id}")

    @rotas.post("/clientes/{cliente_id}/situacao")
    def situacao(cliente_id: int, usuario: Administrador, ativo: Annotated[bool, Form()]) -> Response:
        with recursos.sessoes.begin() as sessao:
            ativar_cliente(sessao, obter(sessao, IntegracaoCliente, cliente_id), ativo, usuario.login)
        return redirecionar(f"/cadastros/clientes/{cliente_id}")


def _rotas_exclusao(rotas: APIRouter, recursos: Recursos, pagina) -> None:  # noqa: ANN001
    def tela(request: Request, usuario: IntegracaoUsuario, cliente_id: int, erros: list[str]) -> Response:
        with recursos.sessoes() as sessao:
            cliente = obter(sessao, IntegracaoCliente, cliente_id)
            resumo = resumir_cliente(sessao, cliente_id, recursos.ambiente.execucao_abandonada_minutos)
            return pagina(
                request,
                "cad_excluir.html",
                422 if erros else 200,
                usuario=usuario,
                cliente=cliente,
                resumo=resumo,
                erros=erros,
            )

    @rotas.get("/clientes/{cliente_id}/excluir")
    def confirmar(request: Request, cliente_id: int, usuario: Administrador) -> Response:
        return tela(request, usuario, cliente_id, [])

    @rotas.post("/clientes/{cliente_id}/excluir")
    def excluir(
        request: Request,
        cliente_id: int,
        usuario: Administrador,
        codigo: Annotated[str, Form()] = "",
        entregues_confirmados: Annotated[int, Form()] = 0,
    ) -> Response:
        with recursos.sessoes() as sessao:
            confere = obter(sessao, IntegracaoCliente, cliente_id).codigo == codigo.strip()
        if not confere:
            return tela(request, usuario, cliente_id, ["O código digitado não é o deste cliente."])
        excluir_cliente(recursos, cliente_id, usuario.login, entregues_confirmados)
        return redirecionar("/cadastros")


def _rotas_origens(rotas: APIRouter, recursos: Recursos, pagina) -> None:  # noqa: ANN001
    def tela(
        request: Request,
        usuario: IntegracaoUsuario,
        cliente_id: int,
        tipo: str,
        dados: dict,
        erros: list[str],
        nova: bool,
    ) -> Response:
        return pagina(
            request,
            "cad_formulario.html",
            422 if erros else 200,
            usuario=usuario,
            titulo=f"Nova origem: {NOMES_ORIGENS[tipo]}" if nova else f"Origem {dados['nome']}",
            voltar=f"/cadastros/clientes/{cliente_id}",
            entradas=montar(ORIGENS[tipo], dados, omitir=() if nova else ("nome",)),
            erros=erros,
        )

    def salvar(
        request: Request,
        usuario: IntegracaoUsuario,
        cliente_id: int,
        tipo: str,
        dados: dict,
        origem_id: int | None,
    ) -> Response:
        def gravar() -> None:
            origem = ORIGENS[tipo].model_validate(dados)
            with recursos.sessoes.begin() as sessao:
                registro = obter(sessao, IntegracaoOrigem, origem_id) if origem_id is not None else None
                cliente = obter(sessao, IntegracaoCliente, cliente_id)
                salvar_origem(sessao, cliente, origem, registro, recursos.ambiente, usuario.login)

        if erros := tentar(gravar):
            return tela(request, usuario, cliente_id, tipo, dados, erros, origem_id is None)
        return redirecionar(f"/cadastros/clientes/{cliente_id}")

    def exigir_tipo(tipo: str) -> str:
        if tipo not in ORIGENS:
            raise HTTPException(404, "Tipo de origem não encontrado.")
        return tipo

    @rotas.get("/clientes/{cliente_id}/origens/{tipo}")
    def nova(request: Request, cliente_id: int, tipo: str, usuario: Administrador) -> Response:
        with recursos.sessoes() as sessao:
            obter(sessao, IntegracaoCliente, cliente_id)
        return tela(request, usuario, cliente_id, exigir_tipo(tipo), {}, [], nova=True)

    @rotas.post("/clientes/{cliente_id}/origens/{tipo}")
    def criar(
        request: Request, cliente_id: int, tipo: str, usuario: Administrador, formulario: Formulario
    ) -> Response:
        dados = ler(ORIGENS[exigir_tipo(tipo)], formulario)
        return salvar(request, usuario, cliente_id, tipo, dados, None)

    def carregar(origem_id: int) -> tuple[int, str, dict]:
        with recursos.sessoes() as sessao:
            registro = obter(sessao, IntegracaoOrigem, origem_id)
            return registro.integracao_id, registro.tipo, ler_origem(registro).model_dump(mode="json")

    @rotas.get("/origens/{origem_id}")
    def editar(request: Request, origem_id: int, usuario: Administrador) -> Response:
        cliente_id, tipo, dados = carregar(origem_id)
        return tela(request, usuario, cliente_id, tipo, dados, [], nova=False)

    @rotas.post("/origens/{origem_id}")
    def alterar(request: Request, origem_id: int, usuario: Administrador, formulario: Formulario) -> Response:
        cliente_id, tipo, atuais = carregar(origem_id)
        dados = ler(ORIGENS[tipo], formulario) | {"nome": atuais["nome"]}
        return salvar(request, usuario, cliente_id, tipo, dados, origem_id)

    @rotas.post("/origens/{origem_id}/situacao")
    def situacao(origem_id: int, usuario: Administrador, ativo: Annotated[bool, Form()]) -> Response:
        with recursos.sessoes.begin() as sessao:
            registro = obter(sessao, IntegracaoOrigem, origem_id)
            cliente_id = registro.integracao_id
            ativar_origem(sessao, registro, ativo, recursos.ambiente, usuario.login)
        return redirecionar(f"/cadastros/clientes/{cliente_id}")


def _rotas_agenda_e_destino(rotas: APIRouter, recursos: Recursos, pagina) -> None:  # noqa: ANN001
    def tela(
        request: Request,
        usuario: IntegracaoUsuario,
        cliente_id: int,
        titulo: str,
        entradas: list,
        erros: list[str],
        nota: str,
    ) -> Response:
        return pagina(
            request,
            "cad_formulario.html",
            422 if erros else 200,
            usuario=usuario,
            titulo=titulo,
            voltar=f"/cadastros/clientes/{cliente_id}",
            entradas=entradas,
            erros=erros,
            nota=nota,
        )

    def tela_agenda(
        request: Request, usuario: IntegracaoUsuario, cliente_id: int, dados: dict, erros: list[str]
    ) -> Response:
        nota = "Sem intervalo e sem expressão cron, o cliente é executado só manualmente."
        return tela(request, usuario, cliente_id, "Agenda", montar(Agendamento, dados), erros, nota)

    @rotas.get("/clientes/{cliente_id}/agenda")
    def agenda(request: Request, cliente_id: int, usuario: Administrador) -> Response:
        with recursos.sessoes() as sessao:
            registro = obter(sessao, IntegracaoCliente, cliente_id).agendamento
            ativa = registro is not None and registro.ativo
            dados = ler_agendamento(registro).model_dump(mode="json") if ativa else {}
        return tela_agenda(request, usuario, cliente_id, dados, [])

    @rotas.post("/clientes/{cliente_id}/agenda")
    def gravar_agenda(
        request: Request, cliente_id: int, usuario: Administrador, formulario: Formulario
    ) -> Response:
        dados = ler(Agendamento, formulario)

        def gravar() -> None:
            manual = dados["intervalo_minutos"] is None and dados["cron"] is None
            nova = None if manual else Agendamento.model_validate(dados)
            with recursos.sessoes.begin() as sessao:
                salvar_agenda(sessao, obter(sessao, IntegracaoCliente, cliente_id), nova, usuario.login)

        if erros := tentar(gravar):
            return tela_agenda(request, usuario, cliente_id, dados, erros)
        return redirecionar(f"/cadastros/clientes/{cliente_id}")

    def tela_destino(
        request: Request, usuario: IntegracaoUsuario, cliente_id: int, dados: dict, erros: list[str]
    ) -> Response:
        nota = "Estas convenções são provisórias até a confirmação de quem mantém o importador."
        entradas = montar(ContratoCsv, dados)
        return tela(request, usuario, cliente_id, "Contrato do CSV de saída", entradas, erros, nota)

    @rotas.get("/clientes/{cliente_id}/destino")
    def destino(request: Request, cliente_id: int, usuario: Administrador) -> Response:
        with recursos.sessoes() as sessao:
            contrato = ler_contrato(obter(sessao, IntegracaoCliente, cliente_id))
        return tela_destino(request, usuario, cliente_id, contrato.model_dump(mode="json"), [])

    @rotas.post("/clientes/{cliente_id}/destino")
    def gravar_destino(
        request: Request, cliente_id: int, usuario: Administrador, formulario: Formulario
    ) -> Response:
        dados = ler(ContratoCsv, formulario)

        def gravar() -> None:
            contrato = ContratoCsv.model_validate(dados)
            with recursos.sessoes.begin() as sessao:
                salvar_destino(sessao, obter(sessao, IntegracaoCliente, cliente_id), contrato, usuario.login)

        if erros := tentar(gravar):
            return tela_destino(request, usuario, cliente_id, dados, erros)
        return redirecionar(f"/cadastros/clientes/{cliente_id}")


def _rotas_usuarios(rotas: APIRouter, recursos: Recursos, pagina) -> None:  # noqa: ANN001
    usuarios_filtraveis = tabela_usuarios()

    @rotas.get("/usuarios")
    def listar(request: Request, usuario: Administrador) -> Response:
        listagem = usuarios_filtraveis.ler(request.query_params)
        with recursos.sessoes() as sessao:
            lista, _ = listagem.buscar(sessao, select(IntegracaoUsuario))
            secao = montar_secao(request, sessao, "lista", listagem, select(IntegracaoUsuario))
        return pagina(
            request,
            "cad_usuarios.html",
            usuario=usuario,
            usuarios=lista,
            perfis=list(Perfil),
            secao=secao,
        )

    @rotas.post("/usuarios")
    def criar(
        usuario: Administrador,
        login: Annotated[str, Form()],
        senha: Annotated[str, Form()],
        perfil: Annotated[Perfil, Form()],
        filtro: FiltroAtual = "",
    ) -> Response:
        with recursos.sessoes.begin() as sessao:
            criar_usuario(sessao, login, senha, perfil, usuario.login)
        return redirecionar(f"/cadastros/usuarios?{filtro}" if filtro else "/cadastros/usuarios")

    @rotas.post("/usuarios/{usuario_id}/acesso")
    def acesso(
        usuario_id: int,
        usuario: Administrador,
        perfil: Annotated[Perfil, Form()],
        ativo: Annotated[bool, Form()] = False,
        filtro: FiltroAtual = "",
    ) -> Response:
        with recursos.sessoes.begin() as sessao:
            alterar_acesso(sessao, usuario_id, perfil, ativo, usuario)
        return redirecionar(f"/cadastros/usuarios?{filtro}" if filtro else "/cadastros/usuarios")

    @rotas.post("/usuarios/{usuario_id}/senha")
    def senha(
        usuario_id: int,
        usuario: Administrador,
        senha: Annotated[str, Form()],
        senha_atual: Annotated[str, Form()] = "",
        filtro: FiltroAtual = "",
    ) -> Response:
        with recursos.sessoes.begin() as sessao:
            redefinir_senha(sessao, usuario_id, senha, usuario, senha_atual)
        return redirecionar(f"/cadastros/usuarios?{filtro}" if filtro else "/cadastros/usuarios")
