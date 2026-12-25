"""Armazenamento em disco dos originais e das saídas. O banco guarda caminhos relativos a `raiz`."""

import hashlib
import os
import re
import shutil
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .erros import ErroOperacao

TAMANHO_NOME = 80


class Armazenamento:
    def __init__(self, raiz: Path) -> None:
        self._raiz = raiz.resolve()

    @contextmanager
    def temporario(self) -> Iterator[Path]:
        pasta = self._raiz / "temp"
        pasta.mkdir(parents=True, exist_ok=True)
        caminho = pasta / uuid.uuid4().hex
        try:
            yield caminho
        finally:
            caminho.unlink(missing_ok=True)

    def guardar_original(self, temporario: Path, codigo: str, nome: str, instante: datetime) -> str:
        """Move o arquivo capturado para o repositório de originais, com nome seguro e único."""
        seguro = re.sub(r"[^A-Za-z0-9._-]", "_", nome)[-TAMANHO_NOME:]
        relativo = f"originais/{codigo}/{instante:%Y/%m}/{uuid.uuid4().hex}_{seguro}"
        destino = self._raiz / relativo
        destino.parent.mkdir(parents=True, exist_ok=True)
        os.replace(temporario, destino)
        return relativo

    def repor(self, temporario: Path, relativo: str) -> None:
        """Devolve ao lugar um original que sumiu do disco."""
        destino = self._raiz / relativo
        destino.parent.mkdir(parents=True, exist_ok=True)
        os.replace(temporario, destino)

    @staticmethod
    def pasta_execucao(codigo: str, execucao_id: int) -> str:
        return f"saidas/{codigo}/execucao_{execucao_id}"

    def pasta_saida(self, codigo: str, execucao_id: int, arquivo_id: int) -> str:
        relativo = f"{self.pasta_execucao(codigo, execucao_id)}/arquivo_{arquivo_id}"
        (self._raiz / relativo).mkdir(parents=True, exist_ok=True)
        return relativo

    def abrir(self, relativo: str) -> Path:
        caminho = (self._raiz / relativo).resolve()
        if not caminho.is_relative_to(self._raiz) or not caminho.is_file():
            raise ErroOperacao("ARQUIVO_AUSENTE", "Arquivo não encontrado no armazenamento.")
        return caminho

    def existe(self, relativo: str) -> bool:
        return (self._raiz / relativo).is_file()

    def apagar(self, relativo: str) -> None:
        """Remove um arquivo ou uma pasta inteira. Não falha se já não existir."""
        caminho = (self._raiz / relativo).resolve()
        if caminho == self._raiz or not caminho.is_relative_to(self._raiz):
            raise ErroOperacao("CAMINHO_INVALIDO", "Caminho fora do armazenamento.")
        if caminho.is_dir():
            shutil.rmtree(caminho)
        else:
            caminho.unlink(missing_ok=True)

    def destino(self, relativo: str) -> Path:
        return self._raiz / relativo


def gravar_atomico(destino: Path, conteudo: bytes) -> str:
    """Grava sem expor arquivo parcial e devolve o SHA-256."""
    parcial = destino.with_name(destino.name + ".parcial")
    parcial.write_bytes(conteudo)
    os.replace(parcial, destino)
    return hashlib.sha256(conteudo).hexdigest()
