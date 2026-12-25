"""Arquivos recebidos dentro de um ZIP: um por pacote, lido como se tivesse vindo solto."""

import errno
import struct
import zipfile
import zlib
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

from .conectores.base import copiar_com_hash
from .erros import ErroArquivo

COMPRESSOES = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
CRIPTOGRAFADO = 0x1
# ValueError inclui nome de arquivo com bytes inválidos.
_DEFEITOS = (
    zipfile.BadZipFile,
    zlib.error,
    struct.error,
    EOFError,
    NotImplementedError,
    OverflowError,
    RuntimeError,
    ValueError,
)


def eh_zip(nome: str) -> bool:
    """Decide pelo nome: um XLSX também é um pacote ZIP por dentro, mas é lido inteiro."""
    return nome.casefold().endswith(".zip")


def nome_do_conteudo(caminho: Path, nome: str) -> str:
    """Nome que identifica o layout: o do arquivo de dentro, quando é um ZIP."""
    if not eh_zip(nome):
        return nome
    with _membro(caminho) as (_, membro):
        return _nome_final(membro)


def extrair(caminho: Path, destino: Path, limite: int) -> str:
    """Grava em `destino` o arquivo de dentro do pacote e devolve o SHA-256 dele."""
    with _membro(caminho) as (pacote, membro):
        if membro.file_size > limite:
            raise ErroArquivo(
                "EXPANSAO_EXCESSIVA", "O arquivo dentro do ZIP excede o tamanho máximo configurado."
            )
        with pacote.open(membro) as origem:
            resumo, _ = copiar_com_hash(origem, destino, limite)
    return resumo


@contextmanager
def conteudo(
    caminho: Path,
    nome: str,
    temporario: Callable[[], AbstractContextManager[Path]],
    limite: int,
    resumo: str | None = None,
) -> Iterator[Path]:
    """Caminho do arquivo a ler; no caso de ZIP, uma cópia extraída que some no fim.

    `resumo` é o hash registrado na captura. Se ela não conseguiu abrir o ZIP, o hash é do pacote, e a
    mesma base enviada de outra forma não seria reconhecida como repetida.
    """
    if not eh_zip(nome):
        yield caminho
        return
    with temporario() as extraido:
        lido = extrair(caminho, extraido, limite)
        if resumo is not None and lido != resumo:
            raise ErroArquivo(
                "ZIP_NAO_CONFERIDO",
                "O conteúdo deste ZIP não foi conferido no recebimento. Envie-o de novo, com outro nome.",
            )
        yield extraido


@contextmanager
def _membro(caminho: Path) -> Iterator[tuple[zipfile.ZipFile, zipfile.ZipInfo]]:
    try:
        with zipfile.ZipFile(caminho) as pacote:
            yield pacote, _escolher(pacote)
    except _DEFEITOS:
        raise _zip_invalido() from None
    except OSError as erro:
        # Posição impossível dentro do pacote. Disco cheio e falta de permissão não são defeito do ZIP.
        if erro.errno != errno.EINVAL:
            raise
        raise _zip_invalido() from None


def _zip_invalido() -> ErroArquivo:
    return ErroArquivo("ZIP_INVALIDO", "O arquivo ZIP está corrompido ou não é um ZIP.")


def _escolher(pacote: zipfile.ZipFile) -> zipfile.ZipInfo:
    membros = [m for m in pacote.infolist() if not m.is_dir() and not _do_sistema(m)]
    if not membros:
        raise ErroArquivo("ZIP_VAZIO", "O ZIP não contém nenhum arquivo.")
    if len(membros) > 1:
        raise ErroArquivo("ZIP_AMBIGUO", f"O ZIP contém {len(membros)} arquivos; envie um arquivo por ZIP.")
    (membro,) = membros
    if membro.flag_bits & CRIPTOGRAFADO:
        raise ErroArquivo("ZIP_PROTEGIDO", "O ZIP está protegido por senha.")
    if membro.compress_type not in COMPRESSOES:
        raise ErroArquivo("ZIP_INVALIDO", "O ZIP usa um tipo de compressão não aceito.")
    return membro


def _do_sistema(membro: zipfile.ZipInfo) -> bool:
    """Arquivos ocultos que o macOS acrescenta aos pacotes."""
    return membro.filename.startswith("__MACOSX/") or _nome_final(membro).startswith(".")


def _nome_final(membro: zipfile.ZipInfo) -> str:
    # O nome só serve para escolher o layout e nunca vira caminho em disco.
    return membro.filename.replace("\\", "/").rsplit("/", 1)[-1]
