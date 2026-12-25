"""Geração do CSV no contrato configurado e do relatório de rejeições."""

import csv
import io
from collections.abc import Iterable, Mapping, Sequence

from .configuracao import ContratoCsv
from .contrato import CAMPOS_DESTINO
from .erros import ErroOperacao
from .motor.regras import CONTROLE, FORMULA
from .motor.transformacao import Ocorrencia, Saida, VerificadorSaida

COLUNAS_REJEICAO = ("LINHA", "CAMPO", "CODIGO", "DESCRICAO", "SEVERIDADE", "VALOR_MASCARADO")
_ASPAS = {"minimas": csv.QUOTE_MINIMAL, "todas": csv.QUOTE_ALL, "nenhuma": csv.QUOTE_NONE}


def _opcoes(contrato: ContratoCsv) -> dict:
    return {
        "delimiter": contrato.delimitador,
        "quoting": _ASPAS[contrato.aspas],
        "quotechar": None if contrato.aspas == "nenhuma" else '"',
    }


def criar_verificador(contrato: ContratoCsv) -> VerificadorSaida:
    """Verifica se um registro pode ser escrito sem perda. Nada é corrigido em silêncio."""

    def verificar(saida: Mapping[str, str | None]) -> str | None:
        for campo, valor in saida.items():
            if valor is None:
                continue
            if CONTROLE.search(valor):
                return f"{campo} contém quebra de linha ou caractere de controle."
            if FORMULA.match(valor):
                return f"{campo} começa como uma fórmula de planilha."
            if contrato.aspas == "nenhuma" and contrato.delimitador in valor:
                return f"{campo} contém o delimitador, e o contrato não usa aspas."
            if contrato.nulo and valor == contrato.nulo:
                return f"{campo} contém o texto reservado para nulo."
            try:
                valor.encode(contrato.codificacao)
            except UnicodeEncodeError:
                return f"{campo} contém caractere inexistente em {contrato.codificacao}."
        return None

    return verificar


def serializar(registros: Sequence[Saida], contrato: ContratoCsv) -> bytes:
    fluxo = io.StringIO(newline="")
    escritor = csv.writer(
        fluxo, lineterminator="\r\n" if contrato.quebra_linha == "crlf" else "\n", **_opcoes(contrato)
    )
    if contrato.cabecalho:
        escritor.writerow(CAMPOS_DESTINO)
    for registro in registros:
        escritor.writerow(contrato.nulo if registro[c] is None else registro[c] for c in CAMPOS_DESTINO)
    conteudo = fluxo.getvalue().encode("utf-8-sig" if contrato.bom else contrato.codificacao)
    _conferir(conteudo, registros, contrato)
    return conteudo


def _conferir(conteudo: bytes, registros: Sequence[Saida], contrato: ContratoCsv) -> None:
    """Relê o CSV gerado e compara com os registros, campo a campo."""
    texto = conteudo.decode("utf-8-sig" if contrato.bom else contrato.codificacao)
    linhas = list(csv.reader(io.StringIO(texto, newline=""), strict=True, **_opcoes(contrato)))
    esperado = [list(CAMPOS_DESTINO)] if contrato.cabecalho else []
    esperado += [[r[c] if r[c] is not None else contrato.nulo for c in CAMPOS_DESTINO] for r in registros]
    if linhas != esperado:
        raise ErroOperacao("CSV_DIVERGENTE", "O CSV gerado não corresponde aos registros aceitos.")


def serializar_rejeicoes(ocorrencias: Iterable[Ocorrencia]) -> bytes:
    fluxo = io.StringIO(newline="")
    escritor = csv.writer(fluxo, delimiter=";")
    escritor.writerow(COLUNAS_REJEICAO)
    for o in ocorrencias:
        celulas = (str(o.linha), o.campo or "", o.codigo, o.descricao, o.severidade, o.valor_mascarado or "")
        escritor.writerow(_neutralizar_formula(c) for c in celulas)
    return fluxo.getvalue().encode("utf-8-sig")


def _neutralizar_formula(texto: str) -> str:
    """O relatório é aberto no Excel: impede que um valor recebido seja executado como fórmula."""
    return "'" + texto if texto.startswith(("=", "+", "-", "@", "\t", "\r")) else texto
