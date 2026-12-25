"""Sessão, perfis, limite de tentativas de login e proteção contra requisições forjadas."""

import secrets
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from ..modelos import IntegracaoUsuario

MAXIMO_FALHAS = 5
JANELA_FALHAS_SEGUNDOS = 300
VERIFICACOES_SIMULTANEAS = 4
ESPERA_VERIFICACAO_SEGUNDOS = 5
SESSAO_SEGUNDOS = 8 * 3600
MAXIMO_FORMULARIO = 64 * 1024
MAXIMO_CADASTRO = 1024 * 1024  # tabelas de correspondência podem ser longas
CABECALHOS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; form-action 'self'; "
    "base-uri 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}


class LimiteLogin:
    """Limita tentativas por login e verificações simultâneas de senha. Em memória: vale por processo."""

    def __init__(self) -> None:
        self._tentativas: dict[str, list[float]] = {}
        self._trava = threading.Lock()
        self.verificacoes = threading.BoundedSemaphore(VERIFICACOES_SIMULTANEAS)

    def tentar(self, chave: str) -> bool:
        """Conta a tentativa antes de verificar a senha, para que pedidos paralelos não escapem."""
        agora = time.monotonic()
        with self._trava:
            ativas = {
                c: r
                for c, tempos in self._tentativas.items()
                if (r := [t for t in tempos if t > agora - JANELA_FALHAS_SEGUNDOS])
            }
            permitida = len(ativas.get(chave, [])) < MAXIMO_FALHAS
            novas = {chave: [*ativas.get(chave, []), agora]} if permitida else {}
            self._tentativas = ativas | novas
            return permitida

    def limpar(self, chave: str) -> None:
        with self._trava:
            self._tentativas = {c: t for c, t in self._tentativas.items() if c != chave}


@dataclass(frozen=True)
class _Sessao:
    usuario_id: int
    senha_hash: str
    expira: float


class SessoesAtivas:
    """Sessões no servidor: sair, trocar a senha ou reiniciar o painel invalida o cookie."""

    def __init__(self) -> None:
        self._sessoes: dict[str, _Sessao] = {}
        self._trava = threading.Lock()

    def criar(self, usuario: IntegracaoUsuario) -> str:
        token, agora = secrets.token_urlsafe(32), time.monotonic()
        nova = _Sessao(usuario.id, usuario.senha_hash, agora + SESSAO_SEGUNDOS)
        with self._trava:
            validas = {t: s for t, s in self._sessoes.items() if s.expira > agora}
            self._sessoes = validas | {token: nova}
        return token

    def obter(self, token: object) -> _Sessao | None:
        sessao = self._sessoes.get(token) if isinstance(token, str) else None
        return sessao if sessao is not None and sessao.expira > time.monotonic() else None

    def encerrar(self, token: object) -> None:
        with self._trava:
            self._sessoes = {t: s for t, s in self._sessoes.items() if t != token}


class LimiteCorpo:
    """Recusa corpos grandes antes de lê-los. Só quem entrou no painel pode enviar arquivos."""

    def __init__(self, app: ASGIApp, sessoes: SessoesAtivas, max_arquivo: int) -> None:
        self._app, self._sessoes, self._max_arquivo = app, sessoes, max_arquivo

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD"):
            await self._app(scope, receive, send)
            return
        cabecalhos = Headers(scope=scope)
        tamanho = cabecalhos.get("content-length", "")
        # Sem Content-Length o tamanho só seria conhecido depois de gravado; navegadores sempre o enviam.
        if "transfer-encoding" in cabecalhos or not tamanho.isdecimal():
            await PlainTextResponse("Informe Content-Length.", status_code=411)(scope, receive, send)
            return
        limite = MAXIMO_FORMULARIO
        extra = {"/testar": self._max_arquivo, "/cadastros": MAXIMO_CADASTRO}.get(
            "/" + scope["path"].split("/")[1]
        )
        if extra and self._sessoes.obter(scope["session"].get("token")):
            limite += extra
        if int(tamanho) > limite:
            await PlainTextResponse("Envio maior que o permitido.", status_code=413)(scope, receive, send)
            return
        await self._app(scope, receive, send)


async def proteger(request: Request, seguir: Callable[[Request], Awaitable[Response]]) -> Response:
    """Exige que alterações partam do próprio painel e acrescenta cabeçalhos de segurança."""
    if request.method not in ("GET", "HEAD") and not _mesma_origem(request):
        resposta: Response = PlainTextResponse("Origem da requisição não permitida.", status_code=403)
    else:
        resposta = await seguir(request)
    for nome, valor in CABECALHOS.items():
        resposta.headers[nome] = valor
    return resposta


def _mesma_origem(request: Request) -> bool:
    origem = request.headers.get("origin") or request.headers.get("referer")
    return bool(origem) and urlsplit(origem).netloc == request.headers.get("host")


def usuario_atual(request: Request) -> IntegracaoUsuario:
    """Relê o usuário a cada requisição: desativação e troca de perfil ou senha valem de imediato."""
    ativa = request.app.state.sessoes_ativas.obter(request.session.get("token"))
    if ativa is not None:
        with request.app.state.recursos.sessoes() as sessao:
            usuario = sessao.get(IntegracaoUsuario, ativa.usuario_id)
        if usuario is not None and usuario.ativo and usuario.senha_hash == ativa.senha_hash:
            return usuario
    raise HTTPException(status_code=303, headers={"Location": "/login"})


def exigir_operador(request: Request) -> IntegracaoUsuario:
    usuario = usuario_atual(request)
    if not usuario.pode_operar:
        raise HTTPException(status_code=403, detail="Seu perfil permite apenas consulta.")
    return usuario


def exigir_administrador(request: Request) -> IntegracaoUsuario:
    usuario = usuario_atual(request)
    if not usuario.administra:
        raise HTTPException(status_code=403, detail="Só administradores podem fazer isso.")
    return usuario


Leitor = Annotated[IntegracaoUsuario, Depends(usuario_atual)]
Operador = Annotated[IntegracaoUsuario, Depends(exigir_operador)]
Administrador = Annotated[IntegracaoUsuario, Depends(exigir_administrador)]
