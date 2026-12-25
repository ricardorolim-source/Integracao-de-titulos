"""Monta e grava os arquivos (seção 10 do guia)."""

import csv
import hashlib
from collections.abc import Iterable, Iterator, Mapping
from contextlib import suppress
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from ..erros import ErroOperacao
from .tratamento import COLUNAS_MAX, COLUNAS_VIC_TRATADA, BaseMax, Inconsistencia, M, Titulo, V
from .valores import (
    data_br,
    documento_valido,
    ler_data,
    pontuar,
    sem_acento,
    telefone,
    tipo_parcela,
    valor_vic,
)

CNPJ_CREDOR = "12.086.678/0001-18"
LIQUIDADO_NO_CLIENTE, DEVOLVIDO = "2", "98"
TIPO_VAZIO = "NAN"
COLUNAS_INCLUSAO = (
    "CPFCNPJ CLIENTE",
    "NOME / RAZAO SOCIAL",
    "NUMERO CONTRATO",
    "PARCELA",
    "OBSERVACAO PARCELA",
    "VENCIMENTO",
    "VALOR",
    "EMPREENDIMENTO",
    "EMPREENDIMENTO2",
    "EMPREENDIMENTO PESSOAS",
    "TIPO PARCELA",
    "CNPJ CREDOR",
)
COLUNAS_BAIXA = (
    "NOME CLIENTE",
    "CPF/CNPJ CLIENTE",
    "CNPJ CREDOR",
    "NUMERO DOC",
    "VALOR DA PARCELA",
    "DT. VENCIMENTO",
    "STATUS ACORDO",
    "DT. PAGAMENTO",
    "VALOR RECEBIDO",
)
COLUNAS_DEVOLUCAO = (
    "CNPJ CREDOR",
    "CPFCNPJ CLIENTE",
    "NOME / RAZAO SOCIAL",
    "PARCELA",
    "VENCIMENTO",
    "VALOR",
    "TIPO PARCELA",
    "DATA DEVOLUCAO",
    "STATUS",
)
COLUNAS_CONTATOS = ("CPFCNPJ CLIENTE", "TELEFONE", "EMAIL", "OBSERVACAO", "NOME", "TELEFONE PRINCIPAL")
COLUNAS_VIC_INCONSISTENCIAS = (
    "motivo_inconsistencia",
    "situacao_no_fluxo",
    *(c for c in COLUNAS_VIC_TRATADA[: V["CHAVE"]]),
)
COLUNAS_MAX_INCONSISTENCIAS = (
    *COLUNAS_MAX,
    "motivo_inconsistencia",
    "STATUS_INCONSISTENCIA",
    "LEGENDA_INCONSISTENCIA",
    "DIAS_PENDENTE",
)
LEGENDA_MAX = "PENDENTE ENQUANTO O TITULO CONTINUAR EM ABERTO NO MAX"


@dataclass(frozen=True)
class Arquivo:
    caminho: str  # relativo à pasta do dia
    linhas: int
    sha256: str


class Gravador:
    """Grava os CSVs do dia, com BOM, ponto e vírgula e CRLF, e anota quantidade e SHA-256."""

    def __init__(self, pasta: Path, dia: date) -> None:
        self._pasta = pasta
        self._sufixo = f"{dia:%d_%m_%y}"
        self.arquivos: list[Arquivo] = []

    def caminho(self, subpasta: str, nome: str) -> Path:
        return self._pasta / subpasta / f"{nome}_{self._sufixo}.csv"

    def gravar(
        self,
        subpasta: str,
        nome: str,
        colunas: Iterable[str],
        linhas: Iterable[Iterable[str]],
        sempre: bool = False,
    ) -> int:
        """Sem nenhuma linha, o arquivo não é feito, a menos que `sempre`."""
        destino = self.caminho(subpasta, nome)
        destino.parent.mkdir(parents=True, exist_ok=True)
        quantidade = 0
        with destino.open("w", encoding="utf-8-sig", newline="") as arquivo:
            escritor = csv.writer(arquivo, delimiter=";", lineterminator="\r\n")
            escritor.writerow(colunas)
            for linha in linhas:
                escritor.writerow(linha)
                quantidade += 1
        if not quantidade and not sempre:
            destino.unlink()
            with suppress(OSError):  # a pasta só sai se tiver ficado vazia
                destino.parent.rmdir()
            return 0
        with destino.open("rb") as gravado:
            sha256 = hashlib.file_digest(gravado, "sha256").hexdigest()
        self.arquivos.append(Arquivo(f"{subpasta}/{destino.name}", quantidade, sha256))
        return quantidade


def _exigir_valor(texto: str, chave: str) -> str:
    valor = valor_vic(texto)
    if valor is None:
        raise ErroOperacao("VALOR_INVALIDO", f"Parcela {chave}: valor vazio ou inválido na base da VIC.")
    return valor


def _data(texto: str) -> str:
    lida = ler_data(texto)
    return data_br(lida) if lida else texto.strip()


def linha_inclusao(vic: list[str]) -> tuple[str, ...]:
    empreendimento = vic[V["EMPREENDIMENTO"]]
    return (
        pontuar(vic[V["CPFCNPJ_CLIENTE"]]),
        sem_acento(vic[V["NOME_RAZAO_SOCIAL"]]),
        vic[V["NUMERO_CONTRATO"]].strip(),
        vic[V["CHAVE"]],
        vic[V["PARCELA"]].strip(),
        _data(vic[V["VENCIMENTO"]]),
        _exigir_valor(vic[V["VALOR"]], vic[V["CHAVE"]]),
        empreendimento,
        empreendimento,
        empreendimento,
        tipo_parcela(vic[V["TIPO_PARCELA"]]),
        CNPJ_CREDOR,
    )


def linha_baixa(vic: list[str]) -> tuple[str, ...]:
    # *VALOR fica zerado depois do pagamento: vale o VALOR ORIGINAL.
    return (
        vic[V["NOME_RAZAO_SOCIAL"]],
        pontuar(vic[V["CPFCNPJ_CLIENTE"]]),
        CNPJ_CREDOR,
        vic[V["CHAVE"]],
        _exigir_valor(vic[V["VALOR ORIGINAL"]], vic[V["CHAVE"]]),
        _data(vic[V["VENCIMENTO"]]),
        LIQUIDADO_NO_CLIENTE,
        _data(vic[V["DT_BAIXA"]]),
        _exigir_valor(vic[V["RECEBIDO"]], vic[V["CHAVE"]]),
    )


def linha_devolucao(titulo: Titulo, dia: date) -> tuple[str, ...]:
    tipo = tipo_parcela(titulo.linha[M["TIPO_PARCELA"]])
    return (
        CNPJ_CREDOR,
        titulo.linha[M["CPFCNPJ_CLIENTE"]],
        titulo.linha[M["NOME_RAZAO_SOCIAL"]],
        titulo.linha[M["PARCELA"]],
        data_br(titulo.vencimento),
        titulo.linha[M["VALOR"]],
        TIPO_VAZIO if tipo in ("", "NULL") else tipo,
        data_br(dia),
        DEVOLVIDO,
    )


def linhas_contatos(
    linhas_por_cliente: Mapping[str, list[list[str]]], dia: date
) -> Iterator[tuple[str, ...]]:
    """Uma linha para cada telefone e uma para cada e-mail diferente do cliente (passo 22)."""
    observacao = f"Base Vic - {data_br(dia)}"
    for cpf, linhas in linhas_por_cliente.items():
        if not documento_valido(cpf):
            continue
        documento, nome = pontuar(cpf), linhas[0][V["NOME_RAZAO_SOCIAL"]]
        telefones = (telefone(linha[V[c]]) for linha in linhas for c in COLUNAS_TELEFONE)
        for numero in dict.fromkeys(t for t in telefones if t):
            yield documento, numero, "", observacao, nome, "1"
        emails = (linha[V["EMAIL"]].strip() for linha in linhas)
        for email in dict.fromkeys(e for e in emails if "@" in e):
            yield documento, "", email, observacao, nome, ""


COLUNAS_TELEFONE = ("TEL. RESIDENCIAL", "TEL. COMERCIAL", "TEL. CELULAR")


def linhas_vic_inconsistentes(
    inconsistencias: Iterable[Inconsistencia], primeiras: Mapping[str, list[str]]
) -> Iterator[list[str]]:
    """A repetida sai junto da primeira, para a VIC comparar as duas."""
    mostradas: set[str] = set()
    for item in inconsistencias:
        chave = item.linha[V["CHAVE"]]
        if chave in primeiras and item.situacao == "mantida na base" and "repetida" in item.motivo:
            if chave not in mostradas:
                yield [item.motivo, item.situacao, *_visiveis(primeiras[chave])]
            mostradas.add(chave)
        yield [item.motivo, item.situacao, *_visiveis(item.linha)]


def _visiveis(linha: list[str]) -> list[str]:
    visiveis = linha[: V["CHAVE"]]
    visiveis[V["VENCIMENTO"]] = _data(visiveis[V["VENCIMENTO"]])
    return visiveis


def linhas_max_inconsistentes(base: BaseMax, dia: date) -> Iterator[list[str]]:
    for motivo, titulos in (
        ("CHAVE_FORMATO_INVALIDO;", base.fora_do_padrao),
        ("PARCELA_DUPLICADA", base.repetidos),
    ):
        for t in titulos:
            dias = str(max((dia - t.vencimento).days, 0))
            yield [*t.linha, motivo, "PENDENTE", LEGENDA_MAX, dias]
