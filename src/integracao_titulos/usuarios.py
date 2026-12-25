"""Usuários do painel e verificação de senha (scrypt)."""

import hashlib
import hmac
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from .cadastro import registrar_historico
from .erros import ErroOperacao
from .modelos import IntegracaoUsuario, Perfil

TAMANHO_MINIMO_SENHA = 12
TAMANHO_MAXIMO_SENHA = 256
_CUSTO = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}


def _derivar(senha: str, sal: bytes) -> bytes:
    return hashlib.scrypt(senha.encode(), salt=sal, **_CUSTO)


def gerar_hash(senha: str) -> str:
    sal = secrets.token_bytes(16)
    return f"scrypt${sal.hex()}${_derivar(senha, sal).hex()}"


# Usado quando o login não existe, para que a resposta leve o mesmo tempo.
_HASH_FICTICIO = gerar_hash(secrets.token_hex(16))


def _confere(senha: str, registrado: str) -> bool:
    _, sal, esperado = registrado.split("$")
    return hmac.compare_digest(_derivar(senha, bytes.fromhex(sal)), bytes.fromhex(esperado))


def autenticar(sessao: Session, login: str, senha: str) -> IntegracaoUsuario | None:
    if len(senha) > TAMANHO_MAXIMO_SENHA:
        return None
    usuario = sessao.scalar(select(IntegracaoUsuario).where(IntegracaoUsuario.login == login.strip().lower()))
    valida = _confere(senha, usuario.senha_hash if usuario else _HASH_FICTICIO)
    return usuario if usuario is not None and usuario.ativo and valida else None


def _exigir_senha(senha: str) -> str:
    if not TAMANHO_MINIMO_SENHA <= len(senha) <= TAMANHO_MAXIMO_SENHA:
        raise ErroOperacao(
            "SENHA_FRACA",
            f"A senha deve ter de {TAMANHO_MINIMO_SENHA} a {TAMANHO_MAXIMO_SENHA} caracteres.",
        )
    return senha


def salvar_usuario(sessao: Session, login: str, senha: str, perfil: Perfil, autor: str = "cli") -> None:
    login = login.strip().lower()
    if not login or len(login) > 60:
        raise ErroOperacao("LOGIN_INVALIDO", "Login deve ter de 1 a 60 caracteres.")
    _exigir_senha(senha)
    usuario = sessao.scalar(select(IntegracaoUsuario).where(IntegracaoUsuario.login == login))
    if usuario is None:
        usuario = IntegracaoUsuario(login=login)
        sessao.add(usuario)
    usuario.senha_hash, usuario.perfil, usuario.ativo = gerar_hash(senha), perfil, True
    registrar_historico(sessao, None, autor, "USUARIO_SALVO", login=login, perfil=perfil)


def desativar_usuario(sessao: Session, login: str) -> None:
    usuario = sessao.scalar(select(IntegracaoUsuario).where(IntegracaoUsuario.login == login.strip().lower()))
    if usuario is None:
        raise ErroOperacao("USUARIO_AUSENTE", "Usuário não encontrado.")
    usuario.ativo = False
    registrar_historico(sessao, None, "cli", "USUARIO_DESATIVADO", login=usuario.login)


def criar_usuario(sessao: Session, login: str, senha: str, perfil: Perfil, autor: str) -> None:
    normalizado = login.strip().lower()
    if sessao.scalar(select(IntegracaoUsuario.id).where(IntegracaoUsuario.login == normalizado)) is not None:
        raise ErroOperacao("USUARIO_EXISTENTE", "Já existe um usuário com este login.")
    salvar_usuario(sessao, normalizado, senha, perfil, autor)


def _outro_usuario(sessao: Session, usuario_id: int, autor: IntegracaoUsuario) -> IntegracaoUsuario:
    """Ninguém altera o próprio acesso: assim sempre resta um administrador."""
    if usuario_id == autor.id:
        raise ErroOperacao("PROPRIO_USUARIO", "Você não pode alterar o próprio perfil ou situação.")
    usuario = sessao.get(IntegracaoUsuario, usuario_id)
    if usuario is None:
        raise ErroOperacao("USUARIO_AUSENTE", "Usuário não encontrado.")
    return usuario


def alterar_acesso(
    sessao: Session, usuario_id: int, perfil: Perfil, ativo: bool, autor: IntegracaoUsuario
) -> None:
    usuario = _outro_usuario(sessao, usuario_id, autor)
    usuario.perfil, usuario.ativo = perfil, ativo
    registrar_historico(
        sessao, None, autor.login, "USUARIO_ALTERADO", login=usuario.login, perfil=perfil, ativo=ativo
    )


def redefinir_senha(
    sessao: Session, usuario_id: int, senha: str, autor: IntegracaoUsuario, senha_atual: str = ""
) -> None:
    """Para trocar a própria senha, é preciso informar a atual: protege uma sessão deixada aberta."""
    if usuario_id == autor.id and autenticar(sessao, autor.login, senha_atual) is None:
        raise ErroOperacao("SENHA_ATUAL_INCORRETA", "A senha atual não confere.")
    usuario = sessao.get(IntegracaoUsuario, usuario_id)
    if usuario is None:
        raise ErroOperacao("USUARIO_AUSENTE", "Usuário não encontrado.")
    usuario.senha_hash = gerar_hash(_exigir_senha(senha))
    registrar_historico(sessao, None, autor.login, "SENHA_REDEFINIDA", login=usuario.login)
