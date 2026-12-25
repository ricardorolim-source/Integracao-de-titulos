"""Interface dos conectores e utilidades comuns de captura."""

import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol, Self

from ..erros import ErroArquivo, ErroConexao

BLOCO = 1024 * 1024
ESPERA_INICIAL_SEGUNDOS = 1.0


@dataclass(frozen=True)
class ItemRemoto:
    """`caminho` é relativo à pasta da origem, com barras normais."""

    caminho: str
    tamanho: int
    modificado: int

    @property
    def nome(self) -> str:
        return self.caminho.rsplit("/", 1)[-1]

    @property
    def chave(self) -> str:
        """Identifica esta versão do arquivo na origem, para não capturá-la de novo."""
        return hashlib.sha256(f"{self.caminho}|{self.tamanho}|{self.modificado}".encode()).hexdigest()


class Conector(Protocol):
    def __enter__(self) -> Self: ...

    def __exit__(self, *_: object) -> None: ...

    def listar(self) -> list[ItemRemoto]: ...

    def baixar(self, item: ItemRemoto, destino: Path, limite: int) -> str:
        """Copia o item para `destino` e devolve o SHA-256. Falha se o item mudar durante a cópia."""
        ...

    def mover_para_processados(self, item: ItemRemoto) -> None: ...


def copiar_com_hash(origem: BinaryIO, destino: Path, limite: int) -> tuple[str, int]:
    resumo, total = hashlib.sha256(), 0
    with destino.open("wb") as saida:
        while bloco := origem.read(BLOCO):
            total += len(bloco)
            if total > limite:
                raise ErroArquivo("ARQUIVO_GRANDE", "O arquivo excede o tamanho máximo configurado.")
            resumo.update(bloco)
            saida.write(bloco)
    return resumo.hexdigest(), total


def exigir_inalterado(item: ItemRemoto, tamanho: int, modificado: int, copiados: int) -> None:
    if (tamanho, modificado) != (item.tamanho, item.modificado) or copiados != item.tamanho:
        raise ErroArquivo(
            "ARQUIVO_EM_GRAVACAO", "O arquivo mudou durante a captura; será lido no próximo ciclo."
        )


def nome_unico(nome: str) -> str:
    """Nome para a pasta de processados que não colide com arquivos anteriores."""
    return f"{time.strftime('%Y%m%d%H%M%S')}_{time.time_ns() % 1_000_000:06d}_{nome}"


def tentar_novamente[T](
    acao: Callable[[], T], tentativas: int, dormir: Callable[[float], None] = time.sleep
) -> T:
    """Repete com espera exponencial apenas falhas transitórias."""
    for tentativa in range(1, tentativas + 1):
        try:
            return acao()
        except ErroConexao as erro:
            if not erro.transitorio or tentativa == tentativas:
                raise
            dormir(ESPERA_INICIAL_SEGUNDOS * 2 ** (tentativa - 1))
    raise AssertionError("inalcançável: tentativas >= 1")
