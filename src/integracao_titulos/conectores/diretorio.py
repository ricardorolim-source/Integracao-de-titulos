"""Captura de arquivos em diretório local ou compartilhamento de rede."""

import os
from pathlib import Path
from typing import Self

from ..configuracao import OrigemDiretorio
from ..erros import ErroConexao
from .base import ItemRemoto, copiar_com_hash, exigir_inalterado, nome_unico


class ConectorDiretorio:
    def __init__(self, origem: OrigemDiretorio) -> None:
        self._origem = origem
        self._raiz = Path(origem.caminho)
        self._processados = self._raiz / origem.pasta_processados if origem.pasta_processados else None

    def __enter__(self) -> Self:
        if not self._raiz.is_dir():
            raise ErroConexao(
                "DIRETORIO_INDISPONIVEL", "O diretório de origem não existe ou está inacessível."
            )
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def listar(self) -> list[ItemRemoto]:
        itens = []
        padrao = "**/*" if self._origem.subpastas else "*"
        try:
            for caminho in sorted(self._raiz.glob(padrao)):
                if (
                    caminho.is_symlink()
                    or not caminho.is_file()
                    or not self._origem.aceita_nome(caminho.name)
                ):
                    continue
                if self._processados is not None and caminho.is_relative_to(self._processados):
                    continue
                estado = caminho.stat()
                relativo = caminho.relative_to(self._raiz).as_posix()
                itens.append(ItemRemoto(relativo, estado.st_size, estado.st_mtime_ns))
        except OSError as erro:
            raise ErroConexao("DIRETORIO_INDISPONIVEL", "Falha ao listar o diretório de origem.") from erro
        return itens

    def baixar(self, item: ItemRemoto, destino: Path, limite: int) -> str:
        caminho = self._raiz / item.caminho
        try:
            with caminho.open("rb") as origem:
                resumo, copiados = copiar_com_hash(origem, destino, limite)
            estado = caminho.stat()
        except OSError as erro:
            raise ErroConexao("LEITURA_FALHOU", f"Não foi possível ler '{item.nome}'.") from erro
        exigir_inalterado(item, estado.st_size, estado.st_mtime_ns, copiados)
        return resumo

    def mover_para_processados(self, item: ItemRemoto) -> None:
        if self._processados is None:
            return
        try:
            self._processados.mkdir(parents=True, exist_ok=True)
            os.replace(self._raiz / item.caminho, self._processados / nome_unico(item.nome))
        except OSError as erro:
            raise ErroConexao(
                "MOVER_FALHOU", f"'{item.nome}' foi capturado, mas não pôde ser movido."
            ) from erro
