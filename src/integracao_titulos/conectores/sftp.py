"""Captura por SFTP. A chave do servidor é sempre conferida com a impressão digital cadastrada."""

import base64
import hashlib
import hmac
import posixpath
import socket
import stat
from pathlib import Path
from typing import Self

import paramiko

from ..configuracao import OrigemSftp
from ..erros import ErroConexao
from ..segredos import obter_segredo
from .base import ItemRemoto, copiar_com_hash, exigir_inalterado, nome_unico, tentar_novamente

FALHAS_REDE = (OSError, EOFError, paramiko.SSHException)


def impressao_digital(chave: paramiko.PKey) -> str:
    """Mesmo formato exibido por `ssh-keygen -lf` (SHA256:...)."""
    resumo = hashlib.sha256(chave.asbytes()).digest()
    return "SHA256:" + base64.b64encode(resumo).decode().rstrip("=")


class ConectorSftp:
    def __init__(self, origem: OrigemSftp) -> None:
        self._origem = origem
        self._transporte: paramiko.Transport | None = None
        self._sftp: paramiko.SFTPClient | None = None

    def __enter__(self) -> Self:
        senha = obter_segredo(self._origem.credencial_ref)
        tentar_novamente(lambda: self._conectar(senha), self._origem.tentativas)
        return self

    def __exit__(self, *_: object) -> None:
        if self._transporte is not None:
            self._transporte.close()
        self._transporte = self._sftp = None

    def _conectar(self, senha: str) -> None:
        origem = self._origem
        try:
            conexao = socket.create_connection((origem.host, origem.porta), origem.timeout_segundos)
            self._transporte = paramiko.Transport(conexao)
            self._transporte.start_client(timeout=origem.timeout_segundos)
            self._conferir_servidor(self._transporte.get_remote_server_key())
            self._transporte.auth_password(origem.usuario, senha)
            self._sftp = paramiko.SFTPClient.from_transport(self._transporte)
            if self._sftp is None:
                raise ErroConexao("SFTP_INDISPONIVEL", "O servidor não oferece SFTP.")
            self._sftp.get_channel().settimeout(origem.timeout_segundos)
        except paramiko.AuthenticationException as erro:
            self.__exit__()
            raise ErroConexao("AUTENTICACAO_RECUSADA", "O servidor SFTP recusou usuário ou senha.") from erro
        except ErroConexao:
            self.__exit__()
            raise
        except FALHAS_REDE as erro:
            self.__exit__()
            raise ErroConexao(
                "SFTP_INDISPONIVEL", "Não foi possível conectar ao servidor SFTP.", True
            ) from erro

    def _conferir_servidor(self, chave: paramiko.PKey) -> None:
        if not hmac.compare_digest(impressao_digital(chave), self._origem.chave_host_sha256):
            raise ErroConexao(
                "SERVIDOR_NAO_RECONHECIDO",
                "A chave do servidor SFTP difere da cadastrada; a senha não foi enviada.",
            )

    @property
    def _cliente(self) -> paramiko.SFTPClient:
        if self._sftp is None:
            raise ErroConexao("SFTP_INDISPONIVEL", "Conexão SFTP não está aberta.")
        return self._sftp

    def listar(self) -> list[ItemRemoto]:
        try:
            atributos = self._cliente.listdir_attr(self._origem.pasta)
        except FALHAS_REDE as erro:
            raise ErroConexao("LISTAGEM_FALHOU", "Falha ao listar a pasta SFTP.") from erro
        except UnicodeDecodeError as erro:
            mensagem = "Há arquivo na pasta SFTP cujo nome não está em UTF-8; renomeie-o na origem."
            raise ErroConexao("NOME_INVALIDO", mensagem) from erro
        return sorted(
            (
                ItemRemoto(a.filename, a.st_size or 0, a.st_mtime or 0)
                for a in atributos
                if stat.S_ISREG(a.st_mode or 0)
                and "/" not in a.filename
                and self._origem.aceita_nome(a.filename)
            ),
            key=lambda i: i.caminho,
        )

    def _remoto(self, nome: str) -> str:
        return posixpath.join(self._origem.pasta, nome)

    def baixar(self, item: ItemRemoto, destino: Path, limite: int) -> str:
        try:
            with self._cliente.open(self._remoto(item.caminho), "rb") as origem:
                origem.prefetch(min(item.tamanho, limite))
                resumo, copiados = copiar_com_hash(origem, destino, limite)
            estado = self._cliente.stat(self._remoto(item.caminho))
        except FALHAS_REDE as erro:
            raise ErroConexao("LEITURA_FALHOU", f"Não foi possível baixar '{item.nome}'.") from erro
        exigir_inalterado(item, estado.st_size or 0, estado.st_mtime or 0, copiados)
        return resumo

    def mover_para_processados(self, item: ItemRemoto) -> None:
        if self._origem.pasta_processados is None:
            return
        pasta = self._remoto(self._origem.pasta_processados)
        try:
            try:
                self._cliente.stat(pasta)
            except FileNotFoundError:
                self._cliente.mkdir(pasta)
            self._cliente.rename(self._remoto(item.caminho), posixpath.join(pasta, nome_unico(item.nome)))
        except FALHAS_REDE as erro:
            raise ErroConexao(
                "MOVER_FALHOU", f"'{item.nome}' foi capturado, mas não pôde ser movido."
            ) from erro
