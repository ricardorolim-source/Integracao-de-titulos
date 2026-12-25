"""Resolução de credenciais. O banco e os YAML guardam só a referência, nunca o segredo."""

import os
import re

import keyring
from keyring.errors import KeyringError

from .erros import ErroConexao

SERVICO_COFRE = "integracao-titulos"


def _nome_variavel(referencia: str) -> str:
    return "INTEG_SEGREDO_" + re.sub(r"\W", "_", referencia).upper()


def obter_segredo(referencia: str) -> str:
    """Procura na variável de ambiente e depois no cofre do sistema operacional."""
    if valor := os.environ.get(_nome_variavel(referencia)):
        return valor
    try:
        valor = keyring.get_password(SERVICO_COFRE, referencia)
    except KeyringError as erro:
        raise ErroConexao("COFRE_INDISPONIVEL", "Não foi possível acessar o cofre de credenciais.") from erro
    if not valor:
        raise ErroConexao("CREDENCIAL_AUSENTE", f"Credencial '{referencia}' não encontrada no cofre.")
    return valor


def gravar_segredo(referencia: str, valor: str) -> None:
    keyring.set_password(SERVICO_COFRE, referencia, valor)
