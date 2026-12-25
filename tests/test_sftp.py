"""Conector SFTP contra um servidor SFTP real, em processo, na interface local."""

import os
import socket
import threading

import paramiko
import pytest

from integracao_titulos.conectores import criar_conector
from integracao_titulos.conectores.base import tentar_novamente
from integracao_titulos.conectores.sftp import impressao_digital
from integracao_titulos.configuracao import OrigemSftp
from integracao_titulos.erros import ErroArquivo, ErroConexao

SENHA = "senha-de-teste"


class Autenticacao(paramiko.ServerInterface):
    def __init__(self):
        self.senhas_recebidas = 0

    def check_auth_password(self, username, password):
        self.senhas_recebidas += 1
        aceita = (username, password) == ("integra", SENHA)
        return paramiko.AUTH_SUCCESSFUL if aceita else paramiko.AUTH_FAILED

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED


class ArquivosLocais(paramiko.SFTPServerInterface):
    raiz = ""

    def _local(self, caminho):
        return os.path.join(self.raiz, caminho.lstrip("/"))

    def list_folder(self, path):
        pasta = self._local(path)
        itens = []
        for nome in os.listdir(pasta):
            atributos = paramiko.SFTPAttributes.from_stat(os.stat(os.path.join(pasta, nome)))
            atributos.filename = nome
            itens.append(atributos)
        return itens

    def stat(self, path):
        try:
            return paramiko.SFTPAttributes.from_stat(os.stat(self._local(path)))
        except OSError as erro:
            return paramiko.SFTPServer.convert_errno(erro.errno)

    def open(self, path, flags, attr):
        alca = paramiko.SFTPHandle(flags)
        alca.readfile = open(self._local(path), "rb")  # noqa: SIM115 - fechado pela alça
        return alca

    def mkdir(self, path, attr):
        os.mkdir(self._local(path))
        return paramiko.SFTP_OK

    def rename(self, oldpath, newpath):
        os.rename(self._local(oldpath), self._local(newpath))
        return paramiko.SFTP_OK


@pytest.fixture
def servidor(tmp_path):
    (tmp_path / "saida").mkdir()
    chave = paramiko.ECDSAKey.generate()
    autenticacao = Autenticacao()
    arquivos = type("Arquivos", (ArquivosLocais,), {"raiz": str(tmp_path)})
    escuta = socket.create_server(("127.0.0.1", 0))
    transportes = []

    def atender():
        while True:
            try:
                conexao, _ = escuta.accept()
            except OSError:
                return
            transporte = paramiko.Transport(conexao)
            transportes.append(transporte)
            transporte.add_server_key(chave)
            transporte.set_subsystem_handler("sftp", paramiko.SFTPServer, arquivos)
            try:
                transporte.start_server(server=autenticacao)
            except (paramiko.SSHException, EOFError):
                continue

    fio = threading.Thread(target=atender, daemon=True)
    fio.start()
    yield tmp_path / "saida", escuta.getsockname()[1], impressao_digital(chave), autenticacao
    for transporte in transportes:
        transporte.close()
    escuta.close()


def criar_origem(porta, digital, **mudancas):
    dados = {
        "nome": "sftp",
        "tipo": "sftp",
        "host": "127.0.0.1",
        "porta": porta,
        "usuario": "integra",
        "credencial_ref": "teste-sftp",
        "chave_host_sha256": digital,
        "pasta": "/saida",
        "mascaras": ["*.csv"],
        "tentativas": 1,
        "timeout_segundos": 5,
    }
    return OrigemSftp.model_validate(dados | mudancas)


def test_lista_baixa_e_move(servidor, tmp_path, monkeypatch):
    pasta, porta, digital, _ = servidor
    monkeypatch.setenv("INTEG_SEGREDO_TESTE_SFTP", SENHA)
    (pasta / "a.csv").write_bytes(b"x" * 100_000)
    (pasta / "ignorar.txt").write_text("x")
    origem = criar_origem(porta, digital, apos_captura="mover", pasta_processados="lidos")
    with criar_conector(origem) as conector:
        itens = conector.listar()
        assert [i.nome for i in itens] == ["a.csv"]
        assert len(conector.baixar(itens[0], tmp_path / "copia", 200_000)) == 64
        with pytest.raises(ErroArquivo):
            conector.baixar(itens[0], tmp_path / "copia2", 1_000)
        conector.mover_para_processados(itens[0])
        assert conector.listar() == []
    assert (tmp_path / "copia").read_bytes() == b"x" * 100_000
    assert len(list((pasta / "lidos").iterdir())) == 1


def test_senha_recusada(servidor, monkeypatch):
    _, porta, digital, _ = servidor
    monkeypatch.setenv("INTEG_SEGREDO_TESTE_SFTP", "errada")
    with pytest.raises(ErroConexao) as erro, criar_conector(criar_origem(porta, digital)):
        pass
    assert erro.value.codigo == "AUTENTICACAO_RECUSADA" and not erro.value.transitorio


def test_servidor_desconhecido_nao_recebe_a_senha(servidor, monkeypatch):
    _, porta, _, autenticacao = servidor
    monkeypatch.setenv("INTEG_SEGREDO_TESTE_SFTP", SENHA)
    with pytest.raises(ErroConexao) as erro, criar_conector(criar_origem(porta, "SHA256:" + "A" * 43)):
        pass
    assert erro.value.codigo == "SERVIDOR_NAO_RECONHECIDO"
    assert autenticacao.senhas_recebidas == 0


def test_repete_so_falha_transitoria_com_espera_crescente():
    esperas, chamadas = [], []

    def falhar(transitorio):
        chamadas.append(1)
        raise ErroConexao("X", "x", transitorio)

    with pytest.raises(ErroConexao):
        tentar_novamente(lambda: falhar(True), 3, esperas.append)
    assert (len(chamadas), esperas) == (3, [1.0, 2.0])
    with pytest.raises(ErroConexao):
        tentar_novamente(lambda: falhar(False), 3, esperas.append)
    assert len(chamadas) == 4


def test_nome_fora_de_utf8_gera_erro_claro(servidor, monkeypatch):
    _, porta, digital, _ = servidor
    monkeypatch.setenv("INTEG_SEGREDO_TESTE_SFTP", SENHA)
    with criar_conector(criar_origem(porta, digital)) as conector:
        monkeypatch.setattr(paramiko.SFTPClient, "listdir_attr", lambda *_: b"\xed".decode())
        with pytest.raises(ErroConexao) as erro:
            conector.listar()
    assert erro.value.codigo == "NOME_INVALIDO"
