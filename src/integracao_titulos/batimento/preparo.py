"""Prepara cada linha da base antes do tratamento: completa e corrige o formato, como nas regras."""

import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

from ..erros import ErroOperacao
from ..listas import documentos_possiveis
from .colunas import V
from .parametros import RegrasBatimento, textos_que_servem
from .valores import digitos, maiusculas

COM_DATA = ("VENCIMENTO", "DATA CONTRATO", "DT_BAIXA")
HORA = re.compile(r"[ T][0-9]{1,2}:[0-9]{2}(:[0-9]{2}([.,][0-9]+)?)?$")
DIA_CURTO = re.compile(r"(?<![0-9])([0-9])(?=/)")  # 5/8/2026
TAMANHOS_DOCUMENTO = (11, 14)
DE_QUEM_E = ("CPFCNPJ_CLIENTE", "NOME_RAZAO_SOCIAL")


@dataclass
class Completar:
    """A planilha que completa a base, por ligação. Fica na memória: tem uma linha por cliente ou contrato."""

    ligacao: tuple[str, ...]
    colunas: tuple[str, ...]
    linhas: dict[tuple[str, ...], list[str]] = field(default_factory=dict)

    @classmethod
    def ler(cls, linhas: Iterable[list[str]], regras: RegrasBatimento) -> "Completar":
        """`linhas` traz primeiro as colunas da ligação e depois as que completam."""
        partes = regras.complemento
        pronto = cls(tuple(partes.ligacao_complemento), tuple(partes.colunas_complemento))
        corte = len(pronto.ligacao)
        for numero, linha in enumerate(linhas, start=1):
            chave = pronto.ligar(linha)
            if not all(chave):
                continue
            valores = [v.strip() for v in linha[corte:]]
            antes = pronto.linhas.setdefault(chave, valores)
            if partes.complemento_repetido == "primeira":  # de cada coluna, o primeiro preenchido
                pronto.linhas[chave] = pronto._preencher(antes, valores)
            elif antes != valores:
                raise ErroOperacao(
                    "COMPLEMENTO_REPETIDO",
                    "A planilha que completa a base tem dois dados diferentes para a mesma ligação "
                    f"(registro {numero}). Peça a correção ou mude a regra para usar a primeira.",
                )
        if not pronto.linhas:
            raise ErroOperacao("COMPLEMENTO_VAZIO", "A planilha que completa a base não tem nenhuma linha.")
        return pronto

    def _preencher(self, antes: list[str], depois: list[str]) -> list[str]:
        """O nome e o documento vêm juntos: os de duas linhas poderiam ser de duas pessoas."""
        pessoa = [p for p, coluna in enumerate(self.colunas) if coluna in DE_QUEM_E]
        mesma = not any(antes[p] for p in pessoa) or any(antes[p] and antes[p] == depois[p] for p in pessoa)
        return [
            a or (d if mesma or p not in pessoa else "")
            for p, (a, d) in enumerate(zip(antes, depois, strict=True))
        ]

    def ligar(self, partes: Iterable[str]) -> tuple[str, ...]:
        """O CPF/CNPJ é comparado só pelos números, sem os zeros da frente."""
        return tuple(
            digitos(texto).lstrip("0") if coluna == "CPFCNPJ_CLIENTE" else maiusculas(texto)
            for coluna, texto in zip(self.ligacao, partes, strict=False)
        )


@dataclass
class Preparo:
    regras: RegrasBatimento
    completar: Completar | None = None
    numeros: Counter[str] = field(default_factory=Counter)
    judiciais: set[str] = field(default_factory=set)  # CPF/CNPJ dos que a base diz que são

    def __post_init__(self) -> None:
        listas = self.regras.listas
        usar = self.regras.etapas.usar_judicial and listas.judicial_na_base
        self._e_judicial = condicoes(listas.judicial_na_base if usar else {}, any)

    def __call__(self, bruta: list[str]) -> list[str]:
        base, linha = self.regras.base, list(bruta)
        if self.completar:
            self._completar(linha)
        if base.ignorar_hora:
            for coluna in {*COM_DATA, self.regras.cobranca.aging_desde}:
                sem_hora = HORA.sub("", linha[V[coluna]].strip())
                linha[V[coluna]] = DIA_CURTO.sub(r"0\1", sem_hora)
        if base.completar_documento:
            self._completar_documento(linha)
        if self.regras.cobranca.situacao_vazia and not linha[V["STATUS_TITULO"]].strip():
            linha[V["STATUS_TITULO"]] = self.regras.cobranca.situacao_vazia
        # O cliente é judicial mesmo se a linha que diz isso não for cobrada.
        if self._e_judicial(linha):
            documento = digitos(linha[V["CPFCNPJ_CLIENTE"]])
            # Sem os zeros da frente não seria o mesmo do MAX: valem o CPF e o CNPJ possíveis.
            self.judiciais.update((documento, *documentos_possiveis(documento)))
        return linha

    def _completar(self, linha: list[str]) -> None:
        achada = self.completar.linhas.get(self.completar.ligar(linha[V[c]] for c in self.completar.ligacao))
        if achada is None:
            self.numeros["sem_complemento"] += 1
            return
        for coluna, valor in zip(self.completar.colunas, achada, strict=True):
            if not linha[V[coluna]].strip():
                linha[V[coluna]] = valor

    def _completar_documento(self, linha: list[str]) -> None:
        """Só se os zeros da frente dão um único documento com os dígitos verificadores certos."""
        texto = linha[V["CPFCNPJ_CLIENTE"]]
        numero = digitos(texto)
        if not numero or len(numero) in TAMANHOS_DOCUMENTO:
            return
        possiveis = documentos_possiveis(numero)
        if len(possiveis) == 1:
            linha[V["CPFCNPJ_CLIENTE"]] = possiveis[0]
            self.numeros["documentos_completados"] += 1


def condicoes(
    pedidas: Mapping[str, str], quantas: Callable[[Iterable[bool]], bool]
) -> Callable[[list[str]], bool]:
    """Diz se a linha atende a todas (`all`) ou a alguma (`any`) das condições: coluna => textos."""
    prontas = [(V[coluna], textos_que_servem(textos.split("|"))) for coluna, textos in pedidas.items()]
    return lambda linha: quantas(serve(maiusculas(linha[p])) for p, serve in prontas)


def filtro_da_base(regras: RegrasBatimento) -> Callable[[list[str]], bool]:
    """Diz se as regras deixam a linha ficar na base."""
    aceita = condicoes(regras.base.linhas_aceitas, all)
    recusa = condicoes(regras.base.linhas_recusadas, any)
    return lambda linha: aceita(linha) and not recusa(linha)
