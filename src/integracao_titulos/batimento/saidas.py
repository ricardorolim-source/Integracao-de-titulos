"""Monta e grava os arquivos (seção 10 do guia)."""

import csv
import hashlib
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import suppress
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from ..erros import ErroOperacao
from .colunas import COLUNAS_MAX, COLUNAS_VIC_TRATADA, M, V
from .parametros import RegrasBatimento
from .parametros_saida import (
    CNPJ_REGRAS,
    DIA_BATIMENTO,
    EXTRA,
    SEM_ACENTO,
    STATUS_REGRAS,
    texto_fixo,
)
from .tratamento import BaseMax, Inconsistencia, reler
from .valores import (
    FormatoData,
    FormatoValor,
    digitos,
    documento_valido,
    ler_data,
    ler_valor,
    pontuar,
    sem_acento,
    telefone,
    tipo_parcela,
)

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


DE_CONFERENCIA = ("base_tratada", "max_tratada", "base_inconsistencias", "max_inconsistencias")


@dataclass(frozen=True)
class Arquivo:
    caminho: str  # relativo à pasta do dia
    linhas: int
    sha256: str
    importar: bool = True  # falso nos de conferência, que não vão para o MAX


class Gravador:
    """Grava os CSVs do dia, com os nomes e o formato das regras, e anota quantidade e SHA-256."""

    def __init__(self, pasta: Path, dia: date, regras: RegrasBatimento) -> None:
        self._pasta, self._dia, self._regras = pasta, dia, regras
        self._formato = regras.gerados
        self.arquivos: list[Arquivo] = []

    def _relativo(self, tipo: str, campanha: str) -> str:
        nome, base = self._regras.saida.nome_nos_arquivos, self._regras.base.pasta_base
        return self._formato.caminho(tipo, campanha, nome, base, self._dia)

    def reler(self, tipo: str) -> Iterator[list[str]]:
        """As linhas de um arquivo já gravado."""
        caminho = self._pasta / self._relativo(tipo, EXTRA)
        yield from reler(caminho, self._formato.delimitador_saida, self._formato.codificacao_saida)

    def gravar(
        self,
        tipo: str,
        colunas: Iterable[str],
        linhas: Iterable[Iterable[str]],
        sempre: bool = False,
        campanha: str = EXTRA,
    ) -> int:
        """Sem nenhuma linha, o arquivo não é feito, a menos que `sempre`."""
        relativo = self._relativo(tipo, campanha)
        destino = self._pasta / relativo
        destino.parent.mkdir(parents=True, exist_ok=True)
        try:
            quantidade = self._escrever(destino, colunas, linhas)
        except UnicodeEncodeError:
            raise ErroOperacao(
                "CARACTERE_INVALIDO",
                f"{destino.name}: há um caractere que não existe na codificação "
                f"{self._formato.codificacao_saida}. Escolha UTF-8 nas regras, em Arquivos gerados.",
            ) from None
        if not quantidade and not sempre:
            destino.unlink()
            with suppress(OSError):  # a pasta só sai se tiver ficado vazia
                destino.parent.rmdir()
            return 0
        with destino.open("rb") as gravado:
            sha256 = hashlib.file_digest(gravado, "sha256").hexdigest()
        self.arquivos.append(Arquivo(relativo, quantidade, sha256, tipo not in DE_CONFERENCIA))
        return quantidade

    def _escrever(self, destino: Path, colunas: Iterable[str], linhas: Iterable[Iterable[str]]) -> int:
        formato, quantidade = self._formato, 0
        with destino.open("w", encoding=formato.codificacao_saida, newline="") as arquivo:
            escritor = csv.writer(
                arquivo,
                delimiter=formato.delimitador_saida,
                lineterminator="\r\n" if formato.quebra_saida == "crlf" else "\n",
            )
            escritor.writerow(colunas)
            for linha in linhas:
                escritor.writerow(linha)
                quantidade += 1
        return quantidade


def _exigir_valor(valor: str | None, chave: str) -> str:
    if valor is None:
        raise ErroOperacao("VALOR_INVALIDO", f"Parcela {chave}: valor vazio ou inválido na base do cliente.")
    return valor


def _data(texto: str, regras: RegrasBatimento, formato: FormatoData = "dma") -> str:
    lida = ler_data(texto, formato)
    return regras.gerados.data(lida) if lida else texto.strip()


def _valor(com_virgula: str, regras: RegrasBatimento) -> str:
    return com_virgula if regras.gerados.decimal_na_saida == "virgula" else com_virgula.replace(",", ".")


type Fontes = dict[str, Callable[[list[str]], str]]
type Montador = Callable[[list[str]], list[str]]


def _montador(colunas: Mapping[str, str], especiais: Fontes, posicoes: Mapping[str, int]) -> Montador:
    """Monta a linha do arquivo a partir das colunas das regras. O que não é especial sai como está."""

    def ler(fonte: str) -> Callable[[list[str]], str]:
        fixo = texto_fixo(fonte)
        if fixo is not None:
            return lambda _: fixo
        return especiais.get(fonte) or (lambda linha: linha[posicoes[fonte]].strip())

    leitores = [ler(fonte) for fonte in colunas.values()]
    return lambda linha: [leitor(linha) for leitor in leitores]


def montador_da_base(arquivo: str, dia: date, regras: RegrasBatimento) -> Montador:
    """Para a inclusão e a baixa, que usam a linha da base tratada."""
    colunas = regras.conteudo.colunas_inclusao if arquivo == "inclusao" else regras.conteudo.colunas_baixa
    base = regras.base

    def documento(linha: list[str]) -> str:
        texto = linha[V["CPFCNPJ_CLIENTE"]]
        return digitos(texto) if regras.gerados.documento_so_numeros else pontuar(texto)

    def valor(coluna: str, formato: FormatoValor) -> Callable[[list[str]], str]:
        posicao = V[coluna]
        return lambda linha: _valor(
            _exigir_valor(ler_valor(linha[posicao], formato), linha[V["CHAVE"]]), regras
        )

    def data(coluna: str, formato: FormatoData = "dma") -> Callable[[list[str]], str]:
        posicao = V[coluna]
        return lambda linha: _data(linha[posicao], regras, formato)

    especiais: Fontes = {
        "CPFCNPJ_CLIENTE": documento,
        SEM_ACENTO: lambda linha: sem_acento(linha[V["NOME_RAZAO_SOCIAL"]]),
        "TIPO_PARCELA": lambda linha: tipo_parcela(linha[V["TIPO_PARCELA"]]),
        "VENCIMENTO": data("VENCIMENTO"),
        "DATA_BASE": data("DATA_BASE"),
        # Estas saem na base tratada como vieram: o formato é o do arquivo do cliente.
        "DATA CONTRATO": data("DATA CONTRATO", base.formato_data),
        "DT_BAIXA": data("DT_BAIXA", base.formato_data),
        "VALOR": valor("VALOR", "virgula"),
        "VALOR ORIGINAL": valor("VALOR ORIGINAL", base.formato_valor),
        "RECEBIDO": valor("RECEBIDO", base.formato_valor),
        CNPJ_REGRAS: lambda _: regras.saida.cnpj_credor,
        STATUS_REGRAS: lambda _: regras.saida.status_baixa,
        DIA_BATIMENTO: lambda _: regras.gerados.data(dia),
    }
    return _montador(colunas, especiais, V)


def montador_da_devolucao(dia: date, regras: RegrasBatimento) -> Montador:
    """Usa a linha do MAX, que já foi conferida."""

    def tipo(linha: list[str]) -> str:
        texto = tipo_parcela(linha[M["TIPO_PARCELA"]])
        return regras.conteudo.tipo_vazio if texto in ("", *regras.conteudo.tipos_sem_valor) else texto

    def documento(linha: list[str]) -> str:
        texto = linha[M["CPFCNPJ_CLIENTE"]]
        return digitos(texto) if regras.gerados.documento_so_numeros else texto

    especiais: Fontes = {
        "CPFCNPJ_CLIENTE": documento,
        "NOME_RAZAO_SOCIAL": lambda linha: linha[M["NOME_RAZAO_SOCIAL"]],
        SEM_ACENTO: lambda linha: sem_acento(linha[M["NOME_RAZAO_SOCIAL"]]),
        "PARCELA": lambda linha: linha[M["PARCELA"]],
        "TIPO_PARCELA": tipo,
        "VENCIMENTO": lambda linha: _data(linha[M["VENCIMENTO"]], regras, regras.max.formato_data),
        "VALOR": lambda linha: _valor(linha[M["VALOR"]], regras),
        CNPJ_REGRAS: lambda _: regras.saida.cnpj_credor,
        STATUS_REGRAS: lambda _: regras.saida.status_devolucao,
        DIA_BATIMENTO: lambda _: regras.gerados.data(dia),
    }
    return _montador(regras.conteudo.colunas_devolucao, especiais, M)


def linhas_contatos(
    linhas_por_cliente: Mapping[str, list[list[str]]], dia: date, regras: RegrasBatimento
) -> Iterator[list[str]]:
    """Uma linha para cada telefone e uma para cada e-mail diferente do cliente (passo 22)."""
    conteudo, hoje = regras.conteudo, regras.gerados.data(dia)
    observacao = regras.saida.observacao_contatos + (f" - {hoje}" if conteudo.observacao_com_data else "")
    vazios = {"TELEFONE": "", "EMAIL": "", "TELEFONE PRINCIPAL": ""}

    def montar(valores: Mapping[str, str]) -> list[str]:
        fontes = conteudo.colunas_contatos.values()
        return [fixo if (fixo := texto_fixo(f)) is not None else valores[f] for f in fontes]

    for cpf, linhas in linhas_por_cliente.items():
        if conteudo.contatos_so_validos and not documento_valido(cpf):
            continue
        do_cliente = vazios | {
            "CPFCNPJ_CLIENTE": cpf if regras.gerados.documento_so_numeros else pontuar(cpf),
            "NOME_RAZAO_SOCIAL": linhas[0][V["NOME_RAZAO_SOCIAL"]],
            "OBSERVACAO": observacao,
            CNPJ_REGRAS: regras.saida.cnpj_credor,
            DIA_BATIMENTO: hoje,
        }
        telefones = (telefone(linha[V[c]]) for linha in linhas for c in conteudo.contatos_telefones)
        for numero in dict.fromkeys(t for t in telefones if t):
            yield montar(do_cliente | {"TELEFONE": numero, "TELEFONE PRINCIPAL": conteudo.marca_telefone})
        emails = (linha[V[c]].strip() for linha in linhas for c in conteudo.contatos_emails)
        for email in dict.fromkeys(e for e in emails if "@" in e):
            yield montar(do_cliente | {"EMAIL": email})


def linhas_vic_inconsistentes(
    inconsistencias: Iterable[Inconsistencia], primeiras: Mapping[str, list[str]], regras: RegrasBatimento
) -> Iterator[list[str]]:
    """A repetida sai junto da primeira, para o cliente comparar as duas."""
    mostradas: set[str] = set()
    for item in inconsistencias:
        chave = item.linha[V["CHAVE"]]
        if item.repetida and chave in primeiras:
            if chave not in mostradas:
                yield [item.motivo, item.situacao, *_visiveis(primeiras[chave], regras)]
            mostradas.add(chave)
        yield [item.motivo, item.situacao, *_visiveis(item.linha, regras)]


def _visiveis(linha: list[str], regras: RegrasBatimento) -> list[str]:
    visiveis = linha[: V["CHAVE"]]
    visiveis[V["VENCIMENTO"]] = _data(visiveis[V["VENCIMENTO"]], regras)
    return visiveis


def linhas_max_inconsistentes(base: BaseMax, dia: date, regras: RegrasBatimento) -> Iterator[list[str]]:
    texto = regras.conteudo.texto
    for motivo, titulos in (
        (texto("max_chave_errada"), base.fora_do_padrao),
        (texto("max_repetida"), base.repetidos),
    ):
        for t in titulos:
            dias = str(max((dia - t.vencimento).days, 0))
            yield [*t.linha, motivo, texto("max_situacao"), texto("max_legenda"), dias]
