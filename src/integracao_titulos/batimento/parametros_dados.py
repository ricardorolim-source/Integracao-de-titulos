"""Regras para os dados que vêm com problema, os títulos do MAX e a blacklist.

Os valores iniciais são o comportamento das versões publicadas antes destes parâmetros.
"""

from typing import Literal

from pydantic import Field, field_validator, model_validator

from ..motor.regras import Modelo
from .campos import DataNoNome, Texto, da_base, sem_repetir
from .valores import maiusculas, tipo_parcela


class LinhasComProblema(Modelo):
    colunas_exigidas: tuple[Texto, ...] = ("CPFCNPJ_CLIENTE", "VENCIMENTO")
    vencimento_invalido: Literal["parar", "retirar"] = "parar"
    parcela_repetida: Literal["primeira", "nenhuma_delas", "letras", "parar"] = "primeira"
    colunas_avisadas: tuple[Texto, ...] = ("STATUS_TITULO", "COLIGADA")
    documento_invalido: Literal["avisar", "retirar"] = "avisar"
    valor_invalido: Literal["avisar", "retirar"] = "avisar"
    segurar_titulo: bool = True
    segurar_sem_chave: Literal["cliente_e_contrato", "cliente", "contrato", "ninguem"] = "cliente_e_contrato"

    @field_validator("colunas_exigidas", "colunas_avisadas")
    @classmethod
    def _colunas(cls, colunas: tuple[str, ...]) -> tuple[str, ...]:
        return da_base(colunas)

    @field_validator("colunas_exigidas")
    @classmethod
    def _com_documento(cls, colunas: tuple[str, ...]) -> tuple[str, ...]:
        if "CPFCNPJ_CLIENTE" not in colunas:
            raise ValueError("CPFCNPJ_CLIENTE precisa estar aqui: sem ele não dá para conferir a blacklist")
        return colunas


class TitulosMax(Modelo):
    situacoes_max_aberto: tuple[Texto, ...] = Field(default=("ABERTO",), min_length=1)
    situacoes_max_acordo: tuple[Texto, ...] = ("LIQUIDADO COM ACORDO",)
    outra_situacao_max: Literal["parar", "ignorar", "impedir_inclusao"] = "parar"
    prefixos_acordo: tuple[Texto, ...] = ("AC",)
    tipos_acordo: tuple[Texto, ...] = ("ACORDO",)
    parcela_de_acordo: Literal["parar", "ignorar"] = "parar"
    devolver_com_erro: bool = True

    @field_validator("situacoes_max_aberto", "situacoes_max_acordo", "prefixos_acordo")
    @classmethod
    def _maiusculas(cls, valores: tuple[str, ...]) -> tuple[str, ...]:
        return sem_repetir(tuple(map(maiusculas, valores)))

    @field_validator("tipos_acordo")
    @classmethod
    def _tipos(cls, valores: tuple[str, ...]) -> tuple[str, ...]:
        return sem_repetir(tuple(map(tipo_parcela, valores)))

    @model_validator(mode="after")
    def _coerente(self) -> "TitulosMax":
        if set(self.situacoes_max_aberto) & set(self.situacoes_max_acordo):
            raise ValueError("a mesma situação não pode ser em aberto e de acordo")
        return self


class UsoDaBlacklist(Modelo):
    sem_baixa_sai_da_base: bool = True
    prioridade_blacklist: Literal["sem_baixa", "padrao"] = "sem_baixa"
    regra_desconhecida: Literal["parar", "padrao", "sem_baixa"] = "parar"
    regra_vazia: Literal["parar", "padrao", "sem_baixa"] = "parar"
    blacklist_vazia: Literal["parar", "aceitar"] = "parar"
    completar_zeros: bool = True
    blacklist_anterior: bool = True
    dias_blacklist: int = Field(default=7, ge=0, le=3650)
    data_na_blacklist: DataNoNome = "aaaa-mm-dd"
