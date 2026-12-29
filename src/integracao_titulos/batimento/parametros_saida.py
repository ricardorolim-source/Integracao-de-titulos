"""Regras dos arquivos gerados: nomes, formato, colunas e textos.

Os valores iniciais são o comportamento das versões publicadas antes destes parâmetros.
"""

import re
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Literal

from pydantic import Field, field_validator, model_validator

from ..motor.regras import Modelo
from .campos import DATAS_NO_NOME, DataNoNome, DelimitadorComum, NomeCurto, Texto, da_base, sem_repetir
from .colunas import COLUNAS_MAX, COLUNAS_VIC_TRATADA
from .valores import FormatoValor, maiusculas, tipo_parcela

EXTRA, JUDICIAL = "extra", "judicial"
FAIXA = "faixa:"  # antes do nome da campanha que vem do aging, para não se confundir com as duas acima
POR_CAMPANHA = (
    "inclusao",
    "baixa",
    "devolucao",
    "devolucao_com_erro",
    "blacklist_padrao",
    "blacklist_sem_baixa",
)
NOMES_GERADOS = {
    "inclusao": "inclusao/Batimento_{cliente}_{campanha}_{data}",
    "baixa": "baixa/Baixa_{cliente}_{campanha}_{data}",
    "devolucao": "devolucao/Devolucao_{cliente}_{campanha}_{data}",
    "devolucao_com_erro": "devolucao/Devolucao_{cliente}_{campanha}_inconsistencia_em_aberto_{data}",
    "blacklist_padrao": "blacklist/Devolucao_Blacklist_{cliente}_{campanha}_{data}",
    "blacklist_sem_baixa": "blacklist/Devolucao_Blacklist_Sem_Baixa_{cliente}_{campanha}_{data}",
    "contatos": "contatos/Enriquecimento_{cliente}_{data}",
    "base_tratada": "{base}_tratada/{base}_tratada_{data}",
    "max_tratada": "max_tratada/max_tratada_{data}",
    "base_inconsistencias": "inconsistencias/{base}_inconsistencias_{data}",
    "max_inconsistencias": "inconsistencias/max_inconsistencias_{data}",
}
DATAS_NA_SAIDA = {
    "dd/mm/aaaa": "%d/%m/%Y",
    "mm/dd/aaaa": "%m/%d/%Y",
    "aaaa-mm-dd": "%Y-%m-%d",
    "aaaammdd": "%Y%m%d",
}
SEM_ACENTO, CNPJ_REGRAS, STATUS_REGRAS, DIA_BATIMENTO = (
    "NOME SEM ACENTO",
    "CNPJ DAS REGRAS",
    "STATUS DAS REGRAS",
    "DIA DO BATIMENTO",
)
FONTES_INCLUSAO = (*COLUNAS_VIC_TRATADA, SEM_ACENTO, CNPJ_REGRAS, DIA_BATIMENTO)
FONTES_BAIXA = (*FONTES_INCLUSAO, STATUS_REGRAS)
FONTES_DEVOLUCAO = (*COLUNAS_MAX, SEM_ACENTO, CNPJ_REGRAS, STATUS_REGRAS, DIA_BATIMENTO)
FONTES_CONTATOS = (
    "CPFCNPJ_CLIENTE",
    "NOME_RAZAO_SOCIAL",
    "TELEFONE",
    "EMAIL",
    "OBSERVACAO",
    "TELEFONE PRINCIPAL",
    CNPJ_REGRAS,
    DIA_BATIMENTO,
)
COLUNAS_INCLUSAO = {
    "CPFCNPJ CLIENTE": "CPFCNPJ_CLIENTE",
    "NOME / RAZAO SOCIAL": SEM_ACENTO,
    "NUMERO CONTRATO": "NUMERO_CONTRATO",
    "PARCELA": "CHAVE",
    "OBSERVACAO PARCELA": "PARCELA",
    "VENCIMENTO": "VENCIMENTO",
    "VALOR": "VALOR",
    "EMPREENDIMENTO": "EMPREENDIMENTO",
    "EMPREENDIMENTO2": "EMPREENDIMENTO",
    "EMPREENDIMENTO PESSOAS": "EMPREENDIMENTO",
    "TIPO PARCELA": "TIPO_PARCELA",
    "CNPJ CREDOR": CNPJ_REGRAS,
}
COLUNAS_BAIXA = {
    "NOME CLIENTE": "NOME_RAZAO_SOCIAL",
    "CPF/CNPJ CLIENTE": "CPFCNPJ_CLIENTE",
    "CNPJ CREDOR": CNPJ_REGRAS,
    "NUMERO DOC": "CHAVE",
    "VALOR DA PARCELA": "VALOR ORIGINAL",  # o VALOR da VIC fica zerado depois do pagamento
    "DT. VENCIMENTO": "VENCIMENTO",
    "STATUS ACORDO": STATUS_REGRAS,
    "DT. PAGAMENTO": "DT_BAIXA",
    "VALOR RECEBIDO": "RECEBIDO",
}
COLUNAS_DEVOLUCAO = {
    "CNPJ CREDOR": CNPJ_REGRAS,
    "CPFCNPJ CLIENTE": "CPFCNPJ_CLIENTE",
    "NOME / RAZAO SOCIAL": "NOME_RAZAO_SOCIAL",
    "PARCELA": "PARCELA",
    "VENCIMENTO": "VENCIMENTO",
    "VALOR": "VALOR",
    "TIPO PARCELA": "TIPO_PARCELA",
    "DATA DEVOLUCAO": DIA_BATIMENTO,
    "STATUS": STATUS_REGRAS,
}
COLUNAS_CONTATOS = {
    "CPFCNPJ CLIENTE": "CPFCNPJ_CLIENTE",
    "TELEFONE": "TELEFONE",
    "EMAIL": "EMAIL",
    "OBSERVACAO": "OBSERVACAO",
    "NOME": "NOME_RAZAO_SOCIAL",
    "TELEFONE PRINCIPAL": "TELEFONE PRINCIPAL",
}
FONTES = {
    "colunas_inclusao": FONTES_INCLUSAO,
    "colunas_baixa": FONTES_BAIXA,
    "colunas_devolucao": FONTES_DEVOLUCAO,
    "colunas_contatos": FONTES_CONTATOS,
}
TEXTOS = {
    "chave_incompleta": "CHAVE incompleta;",
    "chave_repetida": "CHAVE repetida em outra linha (o fluxo usa a primeira);",
    "CPFCNPJ_CLIENTE_vazia": "CPF/CNPJ nulo ou vazio;",
    "VENCIMENTO_vazia": "VENCIMENTO nulo ou vazio;",
    "STATUS_TITULO_vazia": "STATUS vazio;",
    "COLIGADA_vazia": "COLIGADA vazia;",
    "outra_vazia": "{coluna} sem valor;",
    "vencimento_invalido": "VENCIMENTO inválido;",
    "documento_incompleto": "CPF/CNPJ sem 11 nem 14 números;",
    "valor_invalido": "VALOR inválido;",
    "linha_removida": "removida da base",
    "linha_mantida": "mantida na base",
    "max_chave_errada": "CHAVE_FORMATO_INVALIDO;",
    "max_repetida": "PARCELA_DUPLICADA",
    "max_situacao": "PENDENTE",
    "max_legenda": "PENDENTE ENQUANTO O TITULO CONTINUAR EM ABERTO NO MAX",
}


def texto_fixo(fonte: str) -> str | None:
    """O texto entre aspas, que sai igual em todas as linhas. None se a fonte é uma coluna."""
    return fonte[1:-1] if len(fonte) > 1 and fonte[0] == fonte[-1] == '"' else None


def _exigir_chaves(valores: Mapping[str, str], esperadas: Iterable[str]) -> None:
    esperadas = tuple(esperadas)
    if sobrando := [c for c in valores if c not in esperadas]:
        raise ValueError(f"o sistema não conhece {', '.join(sobrando)}")
    if faltando := [c for c in esperadas if c not in valores]:
        raise ValueError(f"falta a linha de {', '.join(faltando)}")


class ArquivosGerados(Modelo):
    nomes_gerados: dict[str, Texto] = NOMES_GERADOS
    separar_judicial: bool = True
    nome_extra: NomeCurto = "1_extra"
    nome_judicial: str = Field(default="2_jud", pattern=r"^([A-Za-z0-9][A-Za-z0-9_-]{0,29})?$")
    data_nos_nomes: DataNoNome = "dd_mm_aa"
    delimitador_saida: DelimitadorComum = ";"
    codificacao_saida: Literal["utf-8-sig", "utf-8", "cp1252"] = "utf-8-sig"
    quebra_saida: Literal["crlf", "lf"] = "crlf"
    data_na_saida: Literal["dd/mm/aaaa", "mm/dd/aaaa", "aaaa-mm-dd", "aaaammdd"] = "dd/mm/aaaa"
    decimal_na_saida: FormatoValor = "virgula"
    documento_so_numeros: bool = False

    @field_validator("nomes_gerados")
    @classmethod
    def _nomes(cls, nomes: dict[str, str]) -> dict[str, str]:
        _exigir_chaves(nomes, NOMES_GERADOS)
        parte = r"(?:[A-Za-z0-9_-]|\{(?:cliente|campanha|data|base)\})+"
        for tipo, nome in nomes.items():
            if not re.fullmatch(f"{parte}/{parte}", nome):
                raise ValueError(
                    f"{tipo}: use pasta/nome, só com letras, números, hífen, sublinhado e "
                    "{cliente}, {campanha}, {data} ou {base}"
                )
        return nomes

    @model_validator(mode="after")
    def _com_nome(self) -> "ArquivosGerados":
        if self.separar_judicial and not self.nome_judicial:
            raise ValueError("para separar os judiciais, falta o texto de {campanha} deles")
        return self

    @property
    def campanhas(self) -> tuple[str, ...]:
        return (EXTRA, JUDICIAL) if self.separar_judicial else (EXTRA,)

    def _nome_da_campanha(self, campanha: str) -> str:
        nomes = {EXTRA: self.nome_extra, JUDICIAL: self.nome_judicial}
        return nomes.get(campanha) or campanha.removeprefix(FAIXA)

    def caminho(self, tipo: str, campanha: str, cliente: str, base: str, dia: date) -> str:
        """Relativo à pasta do dia."""
        trocas = {
            "{cliente}": cliente,
            "{campanha}": self._nome_da_campanha(campanha),
            "{data}": dia.strftime(DATAS_NO_NOME[self.data_nos_nomes][0]),
            "{base}": base,
        }
        return re.sub(r"\{\w+\}", lambda achada: trocas[achada[0]], self.nomes_gerados[tipo]) + ".csv"

    def todos_os_caminhos(self, cliente: str, base: str, faixas: tuple[str, ...] = ()) -> list[str]:
        def campanhas(tipo: str) -> tuple[str, ...]:
            if tipo not in POR_CAMPANHA:
                return (EXTRA,)
            if tipo != "inclusao" or not faixas:
                return self.campanhas
            return (*(FAIXA + nome for nome in faixas), *self.campanhas[1:])

        return [
            self.caminho(tipo, campanha, cliente, base, date(2026, 12, 31))
            for tipo in self.nomes_gerados
            for campanha in campanhas(tipo)
        ]

    def data(self, valor: date) -> str:
        return valor.strftime(DATAS_NA_SAIDA[self.data_na_saida])


class ConteudoGerado(Modelo):
    """Em cada tabela, o título da coluna no arquivo e de onde vem o valor, na ordem em que saem."""

    colunas_inclusao: dict[str, Texto] = Field(default=COLUNAS_INCLUSAO, min_length=1)
    colunas_baixa: dict[str, Texto] = Field(default=COLUNAS_BAIXA, min_length=1)
    colunas_devolucao: dict[str, Texto] = Field(default=COLUNAS_DEVOLUCAO, min_length=1)
    colunas_contatos: dict[str, Texto] = Field(default=COLUNAS_CONTATOS, min_length=1)
    baixa_sem_data: Literal["reter", "gerar"] = "reter"
    tipo_vazio: str = Field(default="NAN", max_length=30)
    tipos_sem_valor: tuple[Texto, ...] = ("NULL",)
    contatos_telefones: tuple[Texto, ...] = ("TEL. RESIDENCIAL", "TEL. COMERCIAL", "TEL. CELULAR")
    contatos_emails: tuple[Texto, ...] = ("EMAIL",)
    marca_telefone: str = Field(default="1", max_length=30)
    contatos_so_validos: bool = True
    observacao_com_data: bool = True
    textos_inconsistencias: dict[str, Texto] = TEXTOS

    @field_validator("contatos_telefones", "contatos_emails")
    @classmethod
    def _da_base(cls, colunas: tuple[str, ...]) -> tuple[str, ...]:
        return da_base(colunas)

    @field_validator("tipos_sem_valor")
    @classmethod
    def _tipos(cls, valores: tuple[str, ...]) -> tuple[str, ...]:
        return sem_repetir(tuple(map(tipo_parcela, valores)))

    @field_validator("textos_inconsistencias")
    @classmethod
    def _textos(cls, textos: dict[str, str]) -> dict[str, str]:
        _exigir_chaves(textos, TEXTOS)
        return textos

    @model_validator(mode="before")
    @classmethod
    def _fontes_em_maiusculas(cls, dados: object) -> object:
        """O que não está entre aspas é nome de coluna, e nele as maiúsculas não importam."""
        if not isinstance(dados, dict):
            return dados
        return dados | {
            campo: {
                titulo: maiusculas(fonte) if isinstance(fonte, str) and texto_fixo(fonte) is None else fonte
                for titulo, fonte in dados[campo].items()
            }
            for campo in FONTES
            if isinstance(dados.get(campo), dict)
        }

    @field_validator(*FONTES)
    @classmethod
    def _fontes(cls, colunas: dict[str, str], info) -> dict[str, str]:  # noqa: ANN001
        if "" in colunas:
            raise ValueError("há uma coluna sem título")
        possiveis = FONTES[info.field_name]
        if errada := [f for f in colunas.values() if texto_fixo(f) is None and f not in possiveis]:
            raise ValueError(f"não existe {', '.join(errada)}; um texto fixo precisa estar entre aspas")
        return colunas

    def texto(self, nome: str) -> str:
        return self.textos_inconsistencias[nome]

    def texto_vazia(self, coluna: str) -> str:
        textos = self.textos_inconsistencias
        return textos.get(f"{coluna}_vazia") or textos["outra_vazia"].replace("{coluna}", coluna)
