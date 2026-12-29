"""Telas das regras do batimento de cada cliente: rascunho, conferência, publicação e versões."""

from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ambiente import Ambiente
from ..batimento.cadastro import (
    RASCUNHO,
    Mudanca,
    buscar_versao,
    clientes_com_regras,
    comparar,
    conferir_com_arquivos,
    criar_rascunho,
    descartar_rascunho,
    exigir_pasta_so_deste,
    gravar_secao,
    ler_conteudo,
    listar_versoes,
    publicar_rascunho,
)
from ..batimento.colunas import COLUNAS_BASE, COLUNAS_MAX
from ..batimento.parametros import RegrasBatimento, regras_da_vic
from ..batimento.parametros_saida import FONTES_BAIXA, FONTES_CONTATOS, FONTES_DEVOLUCAO
from ..batimento.rotina import na_pasta_do_cliente
from ..captura import Recursos
from ..erros import ErroOperacao
from ..modelos import IntegracaoCliente, IntegracaoRegrasBatimento, IntegracaoUsuario
from .cadastros import Administrador, Formulario, obter, redirecionar, tentar
from .formularios import OPCOES, ROTULOS, ler, montar, traduzir_erros
from .seguranca import exigir_administrador

MODELO_VIC, ATUAL = "vic", "atual"
PROPRIOS = ("nome_nos_arquivos", "cnpj_credor", "observacao_contatos")  # não se copiam de outro cliente
SECOES = {
    "arquivos": "Arquivos de entrada",
    "base": "Arquivo da base do cliente",
    "complemento": "Planilha que completa a base",
    "max": "Relatório do MAX",
    "listas": "Listas de clientes",
    "cobranca": "Situações, tipos e aging",
    "chave": "Chave da parcela",
    "etapas": "O que o batimento faz",
    "saida": "Identificação nos arquivos gerados",
    "empreendimentos": "Empreendimentos",
    "limites": "Limites de segurança",
    "problemas": "Linhas da base com problema",
    "titulos": "Títulos do MAX",
    "blacklist": "Uso da blacklist",
    "gerados": "Nomes e formato dos arquivos gerados",
    "conteudo": "Colunas e textos dos arquivos gerados",
}
NOTA_ARQUIVOS = (
    "Pasta deste cliente, se o campo ficar vazio: {pasta}. Dentro dela, cada dia tem a sua pasta "
    "(AAAA-MM-DD), com uma para cada tipo de arquivo. Nos nomes, o asterisco vale por qualquer texto e "
    "maiúsculas não importam. O nome da planilha da blacklist fica em Listas de clientes."
)
NOTAS = {
    "complemento": (
        "Para quando faltam dados na base, como o CPF ou o telefone, e eles vêm em outra planilha ou "
        f"aba. Só completa o que está vazio. Colunas que o sistema conhece: {', '.join(COLUNAS_BASE)}."
    ),
    "base": f"Colunas que o sistema conhece: {', '.join(COLUNAS_BASE)}.",
    "max": f"Colunas que o sistema conhece: {', '.join(COLUNAS_MAX)}.",
    "cobranca": (
        "Aging é o atraso, em dias, até o dia do batimento. O MAX só tem o vencimento: se o aging conta de "
        "outra data, a devolução usa a da base e, para o título que não está nela, o vencimento."
    ),
    "problemas": f"Colunas que o sistema conhece: {', '.join(COLUNAS_BASE)}.",
    "gerados": (
        "Nos nomes, {cliente} é o nome do cliente nos arquivos; {campanha}, o texto de judicial ou não; "
        "{data}, o dia do batimento; e {base}, a pasta da base do cliente."
    ),
    "conteudo": (
        'De onde vem cada coluna: um nome destas listas ou um texto fixo entre aspas, como "1". '
        f"Inclusão e baixa: {', '.join(FONTES_BAIXA)} (o status, só na baixa). "
        f"Devolução e blacklist: {', '.join(FONTES_DEVOLUCAO)}. Contatos: {', '.join(FONTES_CONTATOS)}."
    ),
    "chave": f"Campos possíveis: {', '.join(COLUNAS_BASE)}.",
}


@dataclass(frozen=True)
class Valor:
    rotulo: str
    texto: str
    linhas: tuple[str, ...] = ()  # listas longas, mostradas só se a pessoa abrir


def _texto(valor: Any) -> str:
    if isinstance(valor, bool):
        return "Sim" if valor else "Não"
    if isinstance(valor, float):
        return f"{valor:g}".replace(".", ",")
    if valor in (None, ""):
        return "(vazio)"
    return OPCOES.get(valor, valor) if isinstance(valor, str) else str(valor)


def _valores(secao: dict[str, Any]) -> list[Valor]:
    prontos = []
    for campo, valor in secao.items():
        rotulo = ROTULOS.get(campo, campo)
        if isinstance(valor, dict):
            linhas = tuple(f"{k} => {v}" for k, v in valor.items())
            prontos.append(Valor(rotulo, f"{len(linhas)} linha(s)", linhas))
        elif isinstance(valor, list):
            prontos.append(Valor(rotulo, ", ".join(map(str, valor)) or "(vazio)"))
        else:
            prontos.append(Valor(rotulo, _texto(valor)))
    return prontos


def _secoes(conteudo: dict[str, Any], pasta_padrao: str) -> list[tuple[str, str, list[Valor]]]:
    arquivos = conteudo.get("arquivos", {})
    if not arquivos.get("pasta_cliente"):
        conteudo = conteudo | {"arquivos": arquivos | {"pasta_cliente": f"{pasta_padrao} (padrão)"}}
    return [(nome, titulo, _valores(conteudo.get(nome, {}))) for nome, titulo in SECOES.items()]


def _frase(mudanca: Mudanca) -> str:
    onde = f"{SECOES[mudanca.secao]} › {ROTULOS.get(mudanca.campo, mudanca.campo)}"
    if not mudanca.entrou and not mudanca.saiu:
        return f"{onde}: {_texto(mudanca.antes)} → {_texto(mudanca.depois)}"
    partes = [
        f"{verbo} {'; '.join(itens)}"
        for verbo, itens in (("entrou", mudanca.entrou), ("saiu", mudanca.saiu))
        if itens
    ]
    return f"{onde}: {'. '.join(partes)}"


def _validar(conteudo: dict[str, Any]) -> tuple[RegrasBatimento | None, list[str]]:
    try:
        return RegrasBatimento.model_validate(conteudo), []
    except ValidationError as erro:
        return None, traduzir_erros(erro, SECOES)


def rotas_regras_batimento(recursos: Recursos, pagina) -> APIRouter:  # noqa: ANN001
    rotas = APIRouter(
        prefix="/cadastros/clientes/{cliente_id}/batimento", dependencies=[Depends(exigir_administrador)]
    )
    _rotas_versoes(rotas, recursos, pagina)
    _rotas_rascunho(rotas, recursos, pagina)
    return rotas


def _exigir_rascunho(sessao: Session, cliente_id: int) -> IntegracaoRegrasBatimento:
    rascunho = buscar_versao(sessao, cliente_id, RASCUNHO)
    if rascunho is None:
        raise ErroOperacao(
            "RASCUNHO_AUSENTE", "O rascunho foi publicado ou descartado. Abra as regras de novo."
        )
    return rascunho


def _rotas_versoes(rotas: APIRouter, recursos: Recursos, pagina) -> None:  # noqa: ANN001
    def pasta_padrao(cliente: IntegracaoCliente) -> str:
        return str(recursos.ambiente.do_cliente(cliente.codigo).batimento_entrada.resolve())

    @rotas.get("")
    def ver(request: Request, cliente_id: int, usuario: Administrador) -> Response:
        """O rascunho, se houver; senão, a versão publicada."""
        with recursos.sessoes() as sessao:
            cliente = obter(sessao, IntegracaoCliente, cliente_id)
            rascunho = buscar_versao(sessao, cliente_id, RASCUNHO)
            versoes = listar_versoes(sessao, cliente_id)
            outros = sessao.execute(
                select(IntegracaoCliente.id, IntegracaoCliente.codigo)
                .where(
                    IntegracaoCliente.id.in_(clientes_com_regras(sessao)), IntegracaoCliente.id != cliente_id
                )
                .order_by(IntegracaoCliente.codigo)
            ).all()
        conteudos = [ler_conteudo(v) for v in versoes]
        atual = ler_conteudo(rascunho) if rascunho else conteudos[0] if conteudos else None
        mudancas, problemas, conferidos = [], [], []
        if rascunho:
            regras, problemas = _validar(atual)
            mudancas = [_frase(m) for m in comparar(conteudos[0], atual)] if conteudos else []
            if regras:
                conferidos = conferir_com_arquivos(recursos.ambiente.do_cliente(cliente.codigo), regras)
        historico = [
            (versao, [_frase(m) for m in comparar(anterior, conteudo)] if anterior else None)
            for versao, conteudo, anterior in zip(versoes, conteudos, [*conteudos[1:], None], strict=False)
        ]
        return pagina(
            request,
            "cad_regras.html",
            usuario=usuario,
            cliente=cliente,
            rascunho=rascunho,
            secoes=_secoes(atual, pasta_padrao(cliente)) if atual else [],
            mudancas=mudancas,
            problemas_regras=problemas,
            conferidos=conferidos,
            historico=historico,
            outros=outros,
        )

    @rotas.get("/versoes/{versao}")
    def ver_versao(request: Request, cliente_id: int, versao: int, usuario: Administrador) -> Response:
        with recursos.sessoes() as sessao:
            cliente = obter(sessao, IntegracaoCliente, cliente_id)
            registro = buscar_versao(sessao, cliente_id, versao) if versao > RASCUNHO else None
        if registro is None:
            raise HTTPException(404, "Versão não encontrada.")
        conteudo = ler_conteudo(registro)
        return pagina(
            request,
            "cad_regras_versao.html",
            usuario=usuario,
            cliente=cliente,
            registro=registro,
            secoes=_secoes(conteudo, pasta_padrao(cliente)),
        )


def _rotas_rascunho(rotas: APIRouter, recursos: Recursos, pagina) -> None:  # noqa: ANN001
    def voltar(cliente_id: int) -> str:
        return f"/cadastros/clientes/{cliente_id}/batimento"

    def ambiente_do(sessao: Session, cliente_id: int) -> Ambiente:
        return recursos.ambiente.do_cliente(obter(sessao, IntegracaoCliente, cliente_id).codigo)

    def conferir_pasta(sessao: Session, cliente_id: int) -> None:
        arquivos = ler_conteudo(_exigir_rascunho(sessao, cliente_id))["arquivos"]
        na_pasta_do_cliente(ambiente_do(sessao, cliente_id), arquivos["pasta_cliente"])
        exigir_pasta_so_deste(sessao, cliente_id, arquivos["pasta_cliente"])

    @rotas.post("/rascunho")
    def iniciar(
        cliente_id: int,
        usuario: Administrador,
        origem: Annotated[str, Form()],
        secao: Annotated[str, Form()] = "",
    ) -> Response:
        """Com `secao`, abre direto a parte que a pessoa pediu para alterar."""
        if secao:
            _modelo(secao)
        with recursos.sessoes.begin() as sessao:
            obter(sessao, IntegracaoCliente, cliente_id)
            if origem == MODELO_VIC:
                conteudo, nome = regras_da_vic().model_dump(mode="json"), "modelo da VIC"
            else:
                if origem != ATUAL and not (origem.isascii() and origem.isdecimal() and len(origem) < 10):
                    raise HTTPException(422, "Escolha de onde copiar as regras.")
                dono = cliente_id if origem == ATUAL else int(origem)
                versoes = listar_versoes(sessao, dono)
                if not versoes:
                    raise ErroOperacao("REGRAS_AUSENTES", "Não há regras publicadas para copiar.")
                conteudo = ler_conteudo(versoes[0])
                nome = f"{obter(sessao, IntegracaoCliente, dono).codigo} v{versoes[0].versao}"
            if origem != ATUAL:
                conteudo |= {
                    "saida": conteudo["saida"] | dict.fromkeys(PROPRIOS, ""),
                    "arquivos": conteudo["arquivos"] | {"pasta_cliente": ""},
                }
            criar_rascunho(sessao, cliente_id, conteudo, usuario.login, nome)
        return redirecionar(f"{voltar(cliente_id)}/secoes/{secao}" if secao else voltar(cliente_id))

    def tela_secao(
        request: Request,
        usuario: IntegracaoUsuario,
        cliente_id: int,
        secao: str,
        dados: dict[str, Any],
        revisao: int,
        erros: list[str],
    ) -> Response:
        nota = NOTAS.get(secao, "")
        if secao == "arquivos":
            with recursos.sessoes() as sessao:
                pasta = ambiente_do(sessao, cliente_id).batimento_entrada.resolve()
            nota = NOTA_ARQUIVOS.format(pasta=pasta)
        return pagina(
            request,
            "cad_formulario.html",
            422 if erros else 200,
            usuario=usuario,
            titulo=SECOES[secao],
            voltar=voltar(cliente_id),
            entradas=montar(_modelo(secao), dados),
            erros=erros,
            ocultos={"revisao": revisao},
            nota=nota,
        )

    @rotas.get("/secoes/{secao}")
    def editar(request: Request, cliente_id: int, secao: str, usuario: Administrador) -> Response:
        _modelo(secao)
        with recursos.sessoes() as sessao:
            rascunho = _exigir_rascunho(sessao, cliente_id)
        return tela_secao(
            request, usuario, cliente_id, secao, ler_conteudo(rascunho).get(secao, {}), rascunho.revisao, []
        )

    @rotas.post("/secoes/{secao}")
    def gravar(
        request: Request,
        cliente_id: int,
        secao: str,
        usuario: Administrador,
        formulario: Formulario,
        revisao: Annotated[int, Form()],
    ) -> Response:
        dados = ler(_modelo(secao), formulario)

        def salvar() -> None:
            with recursos.sessoes.begin() as sessao:
                rascunho = _exigir_rascunho(sessao, cliente_id)
                gravar_secao(sessao, rascunho, revisao, secao, dados, usuario.login)
                if secao == "arquivos":
                    sessao.expire_all()
                    conferir_pasta(sessao, cliente_id)

        if erros := tentar(salvar):
            return tela_secao(request, usuario, cliente_id, secao, dados, revisao, erros)
        return redirecionar(voltar(cliente_id))

    @rotas.post("/publicar")
    def publicar(cliente_id: int, usuario: Administrador, revisao: Annotated[int, Form()]) -> Response:
        def gravar_versao() -> None:
            with recursos.sessoes.begin() as sessao:
                conferir_pasta(sessao, cliente_id)
                publicar_rascunho(sessao, _exigir_rascunho(sessao, cliente_id), revisao, usuario.login)

        if erros := tentar(gravar_versao):
            raise ErroOperacao("REGRAS_NAO_PUBLICADAS", " ".join(erros))
        return redirecionar(voltar(cliente_id))

    @rotas.post("/descartar")
    def descartar(cliente_id: int, usuario: Administrador, revisao: Annotated[int, Form()]) -> Response:
        with recursos.sessoes.begin() as sessao:
            descartar_rascunho(sessao, _exigir_rascunho(sessao, cliente_id), revisao, usuario.login)
        return redirecionar(voltar(cliente_id))


def _modelo(secao: str) -> Any:
    if secao not in SECOES:
        raise HTTPException(404, "Parte das regras não encontrada.")
    return RegrasBatimento.model_fields[secao].annotation
