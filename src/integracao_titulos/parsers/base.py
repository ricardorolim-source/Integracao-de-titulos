"""Modelo intermediário e verificações comuns a todos os formatos."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..configuracao import Codificacao, LeituraTabular
from ..erros import ErroArquivo, ErroEstrutura
from ..motor.regras import Valor, vazio_para_nulo

# Assinaturas de formatos que nunca são texto: ZIP/XLSX, PDF, executável, OLE (XLS/DOC), GZIP.
ASSINATURAS_BINARIAS = (b"PK\x03\x04", b"%PDF", b"MZ", b"\xd0\xcf\x11\xe0", b"\x1f\x8b")


@dataclass(frozen=True)
class Problema:
    codigo: str
    mensagem: str
    coluna: str | None = None
    severidade: str = "CRITICA"


@dataclass(frozen=True)
class Registro:
    """Linha da origem, independente do formato. `linha` é o número físico no arquivo."""

    linha: int
    valores: Mapping[str, Valor]
    problemas: tuple[Problema, ...] = ()
    cabecalho_repetido: bool = False
    truncado: bool = False


def ler_texto(caminho: Path, codificacao: Codificacao) -> str:
    conteudo = caminho.read_bytes()
    if conteudo.startswith(ASSINATURAS_BINARIAS):
        raise ErroArquivo("CONTEUDO_DIVERGENTE", "O conteúdo não é texto, apesar da extensão.")
    if codificacao != "utf-16" and b"\x00" in conteudo:
        raise ErroArquivo(
            "CONTEUDO_DIVERGENTE", "O arquivo contém bytes nulos; não é texto no encoding declarado."
        )
    if codificacao in ("cp1252", "latin-1") and _parece_utf8(conteudo):
        raise ErroArquivo(
            "ENCODING_DIVERGENTE", f"O arquivo está em UTF-8, mas o layout declara {codificacao}."
        )
    try:
        return conteudo.decode("utf-8-sig" if codificacao == "utf-8" else codificacao)
    except UnicodeError as erro:
        raise ErroArquivo("ENCODING_DIVERGENTE", f"O arquivo não está em {codificacao}.") from erro


def _parece_utf8(conteudo: bytes) -> bool:
    if conteudo.isascii():
        return False
    try:
        conteudo.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def numerar_repetidas(nomes: Sequence[str]) -> list[str]:
    """FONE, FONE -> FONE, FONE#2."""
    vistos: dict[str, int] = {}
    resultado = []
    for nome in nomes:
        chave = nome.casefold()
        vistos[chave] = vistos.get(chave, 0) + 1
        resultado.append(nome if vistos[chave] == 1 else f"{nome}#{vistos[chave]}")
    return resultado


def cabecalho_confere(encontrado: Sequence[str], esperado: Sequence[str]) -> bool:
    lidos = numerar_repetidas([n.strip() for n in encontrado])
    return [n.casefold() for n in lidos] == [n.strip().casefold() for n in esperado]


def exigir_cabecalho(encontrado: Sequence[str] | None, leitura: LeituraTabular) -> None:
    if encontrado is None:
        raise ErroEstrutura("ARQUIVO_VAZIO", "O arquivo não contém cabeçalho nem registros.")
    if not cabecalho_confere(encontrado, leitura.colunas):
        raise ErroEstrutura(
            "LAYOUT_INCOMPATIVEL",
            f"O cabeçalho não corresponde às {len(leitura.colunas)} colunas do layout "
            f"(encontradas {len(encontrado)}). Se o cliente mudou o arquivo, crie nova versão do layout.",
        )


def montar_registro(linha: int, celulas: Sequence[Valor], leitura: LeituraTabular) -> Registro:
    """Associa células às colunas. Quantidade diferente do layout torna o registro inválido."""
    valores = {n: vazio_para_nulo(v) for n, v in zip(leitura.colunas, celulas, strict=False)}
    problemas: tuple[Problema, ...] = ()
    if len(celulas) != len(leitura.colunas):
        mensagem = f"Linha com {len(celulas)} colunas; o layout define {len(leitura.colunas)}."
        problemas = (Problema("QUANTIDADE_COLUNAS", mensagem),)
    repetido = leitura.ignorar_cabecalho_repetido and cabecalho_confere(
        [v if isinstance(v, str) else "" for v in celulas], leitura.colunas
    )
    return Registro(linha, valores, problemas, repetido, truncado=len(celulas) < len(leitura.colunas))


def exigir_limite(quantidade: int, limite: int) -> None:
    if quantidade > limite:
        raise ErroArquivo("REGISTROS_EM_EXCESSO", f"O arquivo tem mais de {limite} registros.")


def exigir_estrutura(registros: Sequence[Registro]) -> None:
    """Se nenhuma linha tem a estrutura do layout, o arquivo inteiro é de outro layout."""
    codigos = {"QUANTIDADE_COLUNAS", "COMPRIMENTO_LINHA"}
    if registros and all(any(p.codigo in codigos for p in r.problemas) for r in registros):
        raise ErroEstrutura("LAYOUT_INCOMPATIVEL", "Nenhuma linha tem a estrutura definida no layout.")
