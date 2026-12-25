"""Telas de layout: consulta de versões publicadas e edição de rascunhos."""

from collections.abc import Callable
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import Response
from pydantic import Field, ValidationError
from sqlalchemy.orm import Session

from ..cadastro import ler_layout
from ..captura import Recursos
from ..configuracao import (
    IDENTIFICADOR,
    INTEIRO_MAXIMO,
    CampoMapeado,
    Identificacao,
    LeituraDelimitada,
    LeituraPosicional,
    LeituraXlsx,
    ListaExclusao,
)
from ..contrato import CAMPOS_DESTINO
from ..erros import ErroConfiguracao, ErroOperacao
from ..manutencao import (
    alterar_regras,
    avisos_de_vigencia,
    colocar,
    completar_com_vazios,
    criar_rascunho_de,
    criar_rascunho_novo,
    descartar_rascunho,
    exigir_pasta_permitida,
    exigir_revisao,
    gravar_rascunho,
    ler_conteudo,
    listar_ramo,
    publicar_rascunho,
    retirar,
    subir,
    validar_rascunho,
)
from ..modelos import IntegracaoCliente, IntegracaoLayout, IntegracaoRascunho, IntegracaoUsuario
from ..motor.regras import Condicao, Modelo
from .cadastros import Administrador, Formulario, obter, redirecionar, tentar
from .formularios import (
    NOMES_REGRAS,
    REGRAS,
    ler,
    montar,
    resumir_condicao,
    resumir_exclusao,
    resumir_fonte,
    resumir_regra,
    traduzir_erros,
)
from .seguranca import exigir_administrador

LEITURAS = {"delimitado": LeituraDelimitada, "xlsx": LeituraXlsx, "posicional": LeituraPosicional}
NOMES_FORMATOS = {
    "delimitado": "CSV ou TXT delimitado",
    "xlsx": "Excel (XLSX)",
    "posicional": "TXT posicional",
}


class NovoLayout(Modelo):
    nome: str = Field(pattern=IDENTIFICADOR)
    formato: Literal["delimitado", "xlsx", "posicional"]


class Geral(Identificacao):
    """Dados do layout que não dependem do formato."""

    vigencia_inicio: date
    vigencia_fim: date | None = None
    rejeicao: Literal["total", "parcial"]
    chave_negocio: tuple[str, ...] = ()


class FonteTela(Modelo):
    """A tela mostra todas as opções; só vale a que corresponde a `origem`."""

    origem: Literal["coluna", "posicao", "constante", "composicao", "vazio"]
    coluna: str | None = None
    posicao: int | None = None
    constante: str | None = None
    partes: tuple[str, ...] = ()
    separador: str = ""
    nulos: Literal["rejeitar", "vazio"] | None = None
    padrao: str | None = None
    obrigatorio: bool = False


def _fonte_da_tela(tela: FonteTela) -> dict:
    if tela.origem == "vazio":
        return {"vazio": True}
    if tela.origem != "composicao":
        valor = getattr(tela, tela.origem)
        if valor is None:
            raise ErroConfiguracao("Preencha o campo correspondente à origem escolhida.")
        return {tela.origem: valor}
    if tela.nulos is None:
        raise ErroConfiguracao("Escolha o que fazer se faltar uma parte da composição.")
    partes = []
    for linha in tela.partes:
        tipo, _, nome = linha.partition(":")
        if tipo.strip() not in ("coluna", "destino") or not nome.strip():
            raise ErroConfiguracao("Cada parte da composição começa com coluna: ou destino:.")
        partes.append({tipo.strip(): nome.strip()})
    return {"composicao": {"partes": partes, "separador": tela.separador, "nulos": tela.nulos}}


def _fonte_para_tela(campo: dict | None) -> dict:
    if campo is None:
        return {}
    fonte = {k: v for k, v in campo["fonte"].items() if v is not None}
    origem = next(iter(fonte))
    dados = {"origem": origem, "obrigatorio": campo.get("obrigatorio"), "padrao": campo.get("padrao")}
    if origem == "composicao":
        composicao = fonte["composicao"]
        partes = [f"{k}:{v}" for p in composicao["partes"] for k, v in p.items() if v is not None]
        return dados | {
            "partes": partes,
            "separador": composicao["separador"],
            "nulos": composicao["nulos"],
        }
    return dados if origem == "vazio" else dados | {origem: fonte[origem]}


def _colunas(conteudo: dict) -> list[str]:
    colunas = conteudo["leitura"].get("colunas", [])
    return [c["nome"] if isinstance(c, dict) else c for c in colunas]


def _linhas_de_campos(conteudo: dict) -> list[dict]:
    linhas = []
    for destino in CAMPOS_DESTINO:
        campo = conteudo["campos"].get(destino)
        regras = [NOMES_REGRAS[r["tipo"]] for r in campo.get("regras") or ()] if campo else []
        linhas.append(
            {
                "destino": destino,
                "fonte": resumir_fonte(campo["fonte"]) if campo else None,
                "obrigatorio": bool(campo and campo.get("obrigatorio")),
                "padrao": campo.get("padrao") if campo else None,
                "regras": regras,
            }
        )
    return linhas


def _detalhar_regras(regras: list[dict], prefixo: str = "") -> list[dict]:
    """Achata as regras para a tela, com os ramos das condicionais logo abaixo delas."""
    linhas = []
    for indice, regra in enumerate(regras):
        condicional = regra["tipo"] == "condicional"
        linhas.append(
            {
                "ramo": prefixo,
                "indice": indice,
                "nome": NOMES_REGRAS[regra["tipo"]],
                # Dentro de uma condicional, vale a severidade da própria condicional.
                "resumo": resumir_regra({k: v for k, v in regra.items() if not prefixo or k != "severidade"}),
                "ramos": [
                    {
                        "ramo": f"{indice}.{lado}",
                        "titulo": titulo,
                        "regras": _detalhar_regras(list(regra.get(lado) or []), f"{indice}.{lado}"),
                    }
                    for lado, titulo in (("entao", "Então"), ("senao", "Senão"))
                ]
                if condicional
                else [],
            }
        )
    return linhas


def rotas_layouts(recursos: Recursos, pagina) -> APIRouter:  # noqa: ANN001
    rotas = APIRouter(prefix="/cadastros", dependencies=[Depends(exigir_administrador)])
    _rotas_versoes(rotas, recursos, pagina)
    edicao = _Edicao(recursos)
    _rotas_rascunho(rotas, recursos, pagina, edicao)
    _rotas_campos(rotas, recursos, pagina, edicao)
    return rotas


class _Edicao:
    """Leitura e gravação do rascunho com conferência de revisão."""

    def __init__(self, recursos: Recursos) -> None:
        self._recursos = recursos

    def abrir(self, sessao: Session, rascunho_id: int) -> IntegracaoRascunho:
        return obter(sessao, IntegracaoRascunho, rascunho_id)

    def conteudo(self, rascunho_id: int) -> tuple[IntegracaoRascunho, dict]:
        with self._recursos.sessoes() as sessao:
            rascunho = self.abrir(sessao, rascunho_id)
            return rascunho, ler_conteudo(rascunho)

    def aplicar(
        self,
        rascunho_id: int,
        revisao: int,
        usuario: IntegracaoUsuario,
        alterar: Callable[[dict], dict],
    ) -> None:
        with self._recursos.sessoes.begin() as sessao:
            rascunho = self.abrir(sessao, rascunho_id)
            # Antes de alterar: posições de regras só fazem sentido na revisão que a pessoa viu.
            exigir_revisao(rascunho, revisao)
            gravar_rascunho(sessao, rascunho, revisao, alterar(ler_conteudo(rascunho)), usuario.login)


Revisao = Annotated[int, Form(ge=1, le=INTEIRO_MAXIMO)]


def _rotas_versoes(rotas: APIRouter, recursos: Recursos, pagina) -> None:  # noqa: ANN001
    @rotas.get("/layouts/{layout_id}")
    def versao(request: Request, layout_id: int, usuario: Administrador) -> Response:
        with recursos.sessoes() as sessao:
            registro = obter(sessao, IntegracaoLayout, layout_id)
            conteudo = ler_layout(registro).model_dump(mode="json")
            versoes = [x.versao for x in registro.integracao.layouts if x.nome == registro.nome]
            return pagina(
                request,
                "cad_layout.html",
                usuario=usuario,
                layout=registro,
                ultima=max(versoes),
                conteudo=conteudo,
                formato=NOMES_FORMATOS[registro.formato],
                colunas=_colunas(conteudo),
                campos=_linhas_de_campos(conteudo),
                descartes=[resumir_condicao(c) for c in conteudo["descartes"]],
                exclusao=resumir_exclusao(lista) if (lista := conteudo.get("exclusao")) else None,
            )

    @rotas.post("/layouts/{layout_id}/nova-versao")
    def nova_versao(layout_id: int, usuario: Administrador) -> Response:
        with recursos.sessoes.begin() as sessao:
            registro = obter(sessao, IntegracaoLayout, layout_id)
            rascunho_id = criar_rascunho_de(sessao, registro, usuario.login).id
        return redirecionar(f"/cadastros/rascunhos/{rascunho_id}")

    def tela_novo(
        request: Request, usuario: IntegracaoUsuario, cliente_id: int, dados: dict, erros: list[str]
    ) -> Response:
        return pagina(
            request,
            "cad_formulario.html",
            422 if erros else 200,
            usuario=usuario,
            titulo="Novo layout",
            voltar=f"/cadastros/clientes/{cliente_id}",
            entradas=montar(NovoLayout, dados),
            erros=erros,
            nota="Nome e formato não mudam depois. O layout só passa a valer quando for publicado.",
        )

    @rotas.get("/clientes/{cliente_id}/layouts/novo")
    def novo(request: Request, cliente_id: int, usuario: Administrador) -> Response:
        with recursos.sessoes() as sessao:
            obter(sessao, IntegracaoCliente, cliente_id)
        return tela_novo(request, usuario, cliente_id, {}, [])

    @rotas.post("/clientes/{cliente_id}/layouts/novo")
    def criar(request: Request, cliente_id: int, usuario: Administrador, formulario: Formulario) -> Response:
        dados = ler(NovoLayout, formulario)
        criados: list[int] = []

        def gravar() -> None:
            layout = NovoLayout.model_validate(dados)
            with recursos.sessoes.begin() as sessao:
                cliente = obter(sessao, IntegracaoCliente, cliente_id)
                criados.append(
                    criar_rascunho_novo(sessao, cliente, layout.nome, layout.formato, usuario.login).id
                )

        if erros := tentar(gravar):
            return tela_novo(request, usuario, cliente_id, dados, erros)
        return redirecionar(f"/cadastros/rascunhos/{criados[0]}")


def _rotas_rascunho(rotas: APIRouter, recursos: Recursos, pagina, edicao: _Edicao) -> None:  # noqa: ANN001
    opcoes_geral = {"chave_negocio": CAMPOS_DESTINO}

    def tela(
        request: Request,
        usuario: IntegracaoUsuario,
        rascunho_id: int,
        erros: list[str] | None = None,
        digitado: dict[str, dict] | None = None,
        revisao: int | None = None,
    ) -> Response:
        """`digitado` devolve à tela o que foi enviado e não pôde ser gravado, por seção.

        `revisao` mantém a da pessoa: se outra gravou antes, repetir o envio continua recusado.
        """
        digitado = digitado or {}
        with recursos.sessoes() as sessao:
            rascunho = edicao.abrir(sessao, rascunho_id)
            conteudo = ler_conteudo(rascunho)
            try:
                validar_rascunho(sessao, rascunho)
                pendencias = []
            except ValidationError as erro:
                pendencias = traduzir_erros(erro)
            formato = conteudo["leitura"]["formato"]
            geral = conteudo | (conteudo.get("identificacao") or {})
            condicao = montar(Condicao, digitado.get("descarte"), opcoes={"coluna": _colunas(conteudo)})
            lista = montar(
                ListaExclusao,
                digitado.get("exclusao") or conteudo.get("exclusao"),
                opcoes={"coluna_documento": _colunas(conteudo)},
            )
            return pagina(
                request,
                "cad_rascunho.html",
                422 if erros else 200,
                usuario=usuario,
                rascunho=rascunho,
                revisao=revisao or rascunho.revisao,
                formato=NOMES_FORMATOS[formato],
                erros=erros or [],
                pendencias=pendencias,
                avisos=avisos_de_vigencia(conteudo),
                geral=montar(Geral, digitado.get("geral") or geral, opcoes=opcoes_geral),
                leitura=montar(LEITURAS[formato], digitado.get("leitura") or conteudo["leitura"]),
                colunas=_colunas(conteudo),
                descartes=[resumir_condicao(c) for c in conteudo.get("descartes") or ()],
                condicao=condicao,
                tem_lista=bool(conteudo.get("exclusao")),
                lista=lista,
                campos=_linhas_de_campos(conteudo),
            )

    @rotas.get("/rascunhos/{rascunho_id}")
    def rascunho(request: Request, rascunho_id: int, usuario: Administrador) -> Response:
        return tela(request, usuario, rascunho_id)

    @rotas.post("/rascunhos/{rascunho_id}/geral")
    def geral(
        request: Request, rascunho_id: int, usuario: Administrador, formulario: Formulario, revisao: Revisao
    ) -> Response:
        dados = ler(Geral, formulario, opcoes=opcoes_geral)

        def gravar() -> None:
            valido = Geral.model_validate(dados).model_dump(mode="json")
            identificacao = {k: valido.pop(k) for k in Identificacao.model_fields}
            novo = valido | {"identificacao": identificacao}
            edicao.aplicar(rascunho_id, revisao, usuario, lambda c: c | novo)

        if erros := tentar(gravar):
            return tela(request, usuario, rascunho_id, erros, {"geral": dados}, revisao)
        return redirecionar(f"/cadastros/rascunhos/{rascunho_id}#leitura")

    @rotas.post("/rascunhos/{rascunho_id}/leitura")
    def leitura(
        request: Request, rascunho_id: int, usuario: Administrador, formulario: Formulario, revisao: Revisao
    ) -> Response:
        _, conteudo = edicao.conteudo(rascunho_id)
        classe = LEITURAS[conteudo["leitura"]["formato"]]
        dados = ler(classe, formulario)

        def gravar() -> None:
            novo = {"leitura": classe.model_validate(dados).model_dump(mode="json")}
            edicao.aplicar(rascunho_id, revisao, usuario, lambda c: c | novo)

        if erros := tentar(gravar):
            return tela(request, usuario, rascunho_id, erros, {"leitura": dados}, revisao)
        return redirecionar(f"/cadastros/rascunhos/{rascunho_id}#campos")

    @rotas.post("/rascunhos/{rascunho_id}/descartes")
    def descarte(
        request: Request, rascunho_id: int, usuario: Administrador, formulario: Formulario, revisao: Revisao
    ) -> Response:
        dados = ler(Condicao, formulario)

        def gravar() -> None:
            nova = Condicao.model_validate(dados).model_dump(mode="json")
            edicao.aplicar(
                rascunho_id,
                revisao,
                usuario,
                lambda c: c | {"descartes": [*(c.get("descartes") or []), nova]},
            )

        if erros := tentar(gravar):
            return tela(request, usuario, rascunho_id, erros, {"descarte": dados}, revisao)
        return redirecionar(f"/cadastros/rascunhos/{rascunho_id}#descartes")

    @rotas.post("/rascunhos/{rascunho_id}/descartes/remover")
    def remover_descarte(
        rascunho_id: int, usuario: Administrador, revisao: Revisao, indice: Annotated[int, Form()]
    ) -> Response:
        edicao.aplicar(
            rascunho_id,
            revisao,
            usuario,
            lambda c: c | {"descartes": retirar(c.get("descartes") or [], indice)},
        )
        return redirecionar(f"/cadastros/rascunhos/{rascunho_id}#descartes")

    @rotas.post("/rascunhos/{rascunho_id}/exclusao")
    def exclusao(
        request: Request, rascunho_id: int, usuario: Administrador, formulario: Formulario, revisao: Revisao
    ) -> Response:
        dados = ler(ListaExclusao, formulario)

        def gravar() -> None:
            nova = ListaExclusao.model_validate(dados)
            exigir_pasta_permitida([nova.pasta_lista], recursos.ambiente)
            novo = {"exclusao": nova.model_dump(mode="json")}
            edicao.aplicar(rascunho_id, revisao, usuario, lambda c: c | novo)

        if erros := tentar(gravar):
            return tela(request, usuario, rascunho_id, erros, {"exclusao": dados}, revisao)
        return redirecionar(f"/cadastros/rascunhos/{rascunho_id}#exclusao")

    @rotas.post("/rascunhos/{rascunho_id}/exclusao/remover")
    def remover_exclusao(rascunho_id: int, usuario: Administrador, revisao: Revisao) -> Response:
        edicao.aplicar(
            rascunho_id, revisao, usuario, lambda c: {k: v for k, v in c.items() if k != "exclusao"}
        )
        return redirecionar(f"/cadastros/rascunhos/{rascunho_id}#exclusao")

    @rotas.post("/rascunhos/{rascunho_id}/vazios")
    def vazios(rascunho_id: int, usuario: Administrador, revisao: Revisao) -> Response:
        edicao.aplicar(rascunho_id, revisao, usuario, completar_com_vazios)
        return redirecionar(f"/cadastros/rascunhos/{rascunho_id}#campos")

    @rotas.post("/rascunhos/{rascunho_id}/publicar")
    def publicar(rascunho_id: int, usuario: Administrador, revisao: Revisao) -> Response:
        with recursos.sessoes.begin() as sessao:
            registro = edicao.abrir(sessao, rascunho_id)
            cliente_id = registro.integracao_id
            publicar_rascunho(sessao, registro, revisao, usuario.login)
        return redirecionar(f"/cadastros/clientes/{cliente_id}")

    @rotas.post("/rascunhos/{rascunho_id}/descartar")
    def descartar(rascunho_id: int, usuario: Administrador, revisao: Revisao) -> Response:
        with recursos.sessoes.begin() as sessao:
            registro = edicao.abrir(sessao, rascunho_id)
            cliente_id = registro.integracao_id
            descartar_rascunho(sessao, registro, revisao, usuario.login)
        return redirecionar(f"/cadastros/clientes/{cliente_id}")


def _exigir_destino(destino: str) -> str:
    if destino not in CAMPOS_DESTINO:
        raise HTTPException(404, "Campo não encontrado.")
    return destino


def _regras_do_campo(conteudo: dict, destino: str) -> list[dict]:
    campo = conteudo["campos"].get(destino)
    if campo is None or campo["fonte"].get("vazio"):
        raise ErroOperacao("CAMPO_SEM_ORIGEM", "Defina de onde vem o valor antes de cadastrar regras.")
    return list(campo.get("regras") or [])


def _com_regras(conteudo: dict, destino: str, regras: list[dict]) -> dict:
    campo = conteudo["campos"][destino] | {"regras": regras}
    return conteudo | {"campos": conteudo["campos"] | {destino: campo}}


def _rotas_campos(rotas: APIRouter, recursos: Recursos, pagina, edicao: _Edicao) -> None:  # noqa: ANN001
    base = "/rascunhos/{rascunho_id}/campos/{destino}"

    def endereco(rascunho_id: int, destino: str) -> str:
        return f"/cadastros/rascunhos/{rascunho_id}/campos/{destino}"

    def tela(
        request: Request,
        usuario: IntegracaoUsuario,
        rascunho_id: int,
        destino: str,
        erros: list[str] | None = None,
        dados: dict | None = None,
        revisao: int | None = None,
    ) -> Response:
        rascunho, conteudo = edicao.conteudo(rascunho_id)
        campo = conteudo["campos"].get(_exigir_destino(destino))
        colunas = _colunas(conteudo)
        aceita_regras = campo is not None and not campo["fonte"].get("vazio")
        return pagina(
            request,
            "cad_campo.html",
            422 if erros else 200,
            usuario=usuario,
            rascunho=rascunho,
            revisao=revisao or rascunho.revisao,
            destino=destino,
            colunas=colunas,
            entradas=montar(FonteTela, dados or _fonte_para_tela(campo), opcoes={"coluna": colunas}),
            erros=erros or [],
            aceita_regras=aceita_regras,
            regras=_detalhar_regras(campo.get("regras") or []) if aceita_regras else [],
            tipos=NOMES_REGRAS,
        )

    @rotas.get(base)
    def campo(request: Request, rascunho_id: int, destino: str, usuario: Administrador) -> Response:
        return tela(request, usuario, rascunho_id, destino)

    @rotas.post(base)
    def gravar_campo(
        request: Request,
        rascunho_id: int,
        destino: str,
        usuario: Administrador,
        formulario: Formulario,
        revisao: Revisao,
    ) -> Response:
        _exigir_destino(destino)
        dados = ler(FonteTela, formulario)

        def alterar(conteudo: dict) -> dict:
            lida = FonteTela.model_validate(dados)
            novo: dict = {"fonte": _fonte_da_tela(lida)}
            if lida.origem != "vazio":
                atual = conteudo["campos"].get(destino) or {}
                novo |= {
                    "obrigatorio": lida.obrigatorio,
                    "padrao": lida.padrao,
                    "regras": atual.get("regras") or [],
                }
            CampoMapeado.model_validate(novo)
            return conteudo | {"campos": conteudo["campos"] | {destino: novo}}

        if erros := tentar(lambda: edicao.aplicar(rascunho_id, revisao, usuario, alterar)):
            return tela(request, usuario, rascunho_id, destino, erros, dados, revisao)
        return redirecionar(endereco(rascunho_id, destino))

    def tela_regra(
        request: Request,
        usuario: IntegracaoUsuario,
        rascunho_id: int,
        destino: str,
        ramo: str,
        indice: int | None,
        tipo: str,
        dados: dict | None = None,
        erros: list[str] | None = None,
        revisao: int | None = None,
    ) -> Response:
        rascunho, conteudo = edicao.conteudo(rascunho_id)
        regras = listar_ramo(_regras_do_campo(conteudo, _exigir_destino(destino)), ramo)
        if indice is not None:
            if not 0 <= indice < len(regras):
                raise HTTPException(404, "Regra não encontrada.")
            tipo = regras[indice]["tipo"]
            dados = dados or regras[indice]
        return pagina(
            request,
            "cad_formulario.html",
            422 if erros else 200,
            usuario=usuario,
            titulo=f"{destino}: {NOMES_REGRAS[_exigir_regra(tipo, ramo)]}",
            voltar=endereco(rascunho_id, destino),
            acao=f"{endereco(rascunho_id, destino)}/regras",
            entradas=montar(
                REGRAS[tipo], dados, opcoes={"coluna": _colunas(conteudo)}, omitir=_omitidos(ramo)
            ),
            ocultos={
                "revisao": revisao or rascunho.revisao,
                "tipo": tipo,
                "ramo": ramo,
                "indice": "" if indice is None else indice,
            },
            erros=erros or [],
        )

    def _omitidos(ramo: str) -> tuple[str, ...]:
        # Dentro de uma condicional, a severidade é a da própria condicional.
        return ("entao", "senao", "severidade") if ramo else ("entao", "senao")

    def _exigir_regra(tipo: str, ramo: str) -> str:
        if tipo not in REGRAS or (ramo and tipo == "condicional"):
            raise HTTPException(404, "Tipo de regra não disponível aqui.")
        return tipo

    @rotas.get(base + "/regras")
    def regra(
        request: Request,
        rascunho_id: int,
        destino: str,
        usuario: Administrador,
        tipo: str = "",
        ramo: str = "",
        indice: int | None = None,
    ) -> Response:
        return tela_regra(request, usuario, rascunho_id, destino, ramo, indice, tipo)

    @rotas.post(base + "/regras")
    def gravar_regra(
        request: Request,
        rascunho_id: int,
        destino: str,
        usuario: Administrador,
        formulario: Formulario,
        revisao: Revisao,
        tipo: Annotated[str, Form()],
        ramo: Annotated[str, Form()] = "",
        indice: Annotated[int | None, Form()] = None,
    ) -> Response:
        classe = REGRAS[_exigir_regra(tipo, ramo)]
        dados = ler(classe, formulario, omitir=_omitidos(ramo))

        def alterar_lista(regras: list[dict]) -> list[dict]:
            anteriores = regras[indice] if indice is not None and 0 <= indice < len(regras) else {}
            ramos = {k: anteriores[k] for k in ("entao", "senao") if k in anteriores}
            nova = classe.model_validate(dados | ramos).model_dump(mode="json")
            return colocar(regras, indice, nova)

        def gravar() -> None:
            edicao.aplicar(rascunho_id, revisao, usuario, _alterando(destino, ramo, alterar_lista))

        if erros := tentar(gravar):
            return tela_regra(
                request, usuario, rascunho_id, destino, ramo, indice, tipo, dados, erros, revisao
            )
        return redirecionar(f"{endereco(rascunho_id, destino)}#regras")

    def _alterando(
        destino: str, ramo: str, alterar_lista: Callable[[list[dict]], list[dict]]
    ) -> Callable[[dict], dict]:
        _exigir_destino(destino)

        def alterar(conteudo: dict) -> dict:
            regras = alterar_regras(_regras_do_campo(conteudo, destino), ramo, alterar_lista)
            return _com_regras(conteudo, destino, regras)

        return alterar

    @rotas.post(base + "/regras/{acao}")
    def mover_regra(
        rascunho_id: int,
        destino: str,
        acao: Literal["subir", "remover"],
        usuario: Administrador,
        revisao: Revisao,
        indice: Annotated[int, Form()],
        ramo: Annotated[str, Form()] = "",
    ) -> Response:
        operacao = subir if acao == "subir" else retirar
        edicao.aplicar(
            rascunho_id, revisao, usuario, _alterando(destino, ramo, lambda r: operacao(r, indice))
        )
        return redirecionar(f"{endereco(rascunho_id, destino)}#regras")
