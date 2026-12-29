"""Como montar a chave da parcela, que precisa dar o mesmo texto da coluna PARCELA do MAX."""

import re
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field, field_validator, model_validator

from ..motor.regras import Modelo
from .campos import Texto, da_base
from .colunas import V
from .valores import FormatoData, FormatoValor, digitos, ler_data, ler_valor, tipo_parcela

DIA_ZERO_DO_EXCEL = date(1899, 12, 30)
FormatoNaChave = Literal[
    "serial_excel", "valor_duas_casas", "valor_sem_zeros", "valor_inteiro", "so_digitos", "sem_zeros"
]
COM_VIRGULA = ("valor_duas_casas", "valor_sem_zeros")


class Chave(Modelo):
    chave_campos: tuple[Texto, ...] = Field(min_length=1, max_length=5)
    chave_separador: str = Field(default="", max_length=3, pattern=r'^[^\s;"]*$')
    chave_proibidos: str = Field(default=",./", max_length=30, pattern=r"^\S*$")
    chave_formatos: dict[str, FormatoNaChave] = {}
    chave_extra: dict[str, Texto] = {}  # texto no tipo da parcela: coluna que entra no fim
    chave_com_espaco: bool = False

    @field_validator("chave_campos")
    @classmethod
    def _campos(cls, campos: tuple[str, ...]) -> tuple[str, ...]:
        return da_base(campos)

    @field_validator("chave_extra")
    @classmethod
    def _extra(cls, extra: dict[str, str]) -> dict[str, str]:
        for coluna in extra.values():
            da_base((coluna,))
        prontas = {tipo_parcela(texto): coluna for texto, coluna in extra.items()}
        if "" in prontas or len(prontas) != len(extra):
            raise ValueError("há um tipo de parcela vazio ou repetido")
        return prontas

    @model_validator(mode="after")
    def _formatos(self) -> "Chave":
        if sobrando := [c for c in self.chave_formatos if c not in self.colunas_usadas]:
            raise ValueError(f"há formato para {', '.join(sobrando)}, que não está na chave")
        proibidos = self.chave_proibidos.replace(self.chave_separador or " ", "")
        if "," in proibidos and any(f in COM_VIRGULA for f in self.chave_formatos.values()):
            raise ValueError("a chave leva um valor com vírgula: tire a vírgula dos caracteres proibidos")
        return self

    @property
    def colunas_usadas(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys((*self.chave_campos, *self.chave_extra.values())))

    @property
    def padrao_no_max(self) -> re.Pattern[str]:
        """Sem caractere proibido, a não ser no separador, que precisa aparecer."""
        separador = self.chave_separador if len(self.chave_campos) > 1 else ""
        proibidos = "".join(c for c in self.chave_proibidos if c not in separador)
        espaco = r"\r\n\t" if self.chave_com_espaco else r"\s"
        parte = rf"[^{espaco}{re.escape(proibidos)}]"
        if not separador:
            return re.compile(f"{parte}+")
        return re.compile(f"{parte}*{re.escape(separador)}{parte}*")

    def convertidas(self, linha: Sequence[str], data: FormatoData, valor: FormatoValor) -> dict[str, str]:
        """As partes com formato próprio, a partir do texto do arquivo. Vazia a que não dá para converter."""
        return {c: _converter(linha[V[c]], f, data, valor) for c, f in self.chave_formatos.items()}

    def montar(self, linha: Sequence[str], convertidas: dict[str, str]) -> tuple[str, bool]:
        """A chave e se ela tem todas as partes."""
        campos = self.chave_campos
        if self.chave_extra:
            tipo = tipo_parcela(linha[V["TIPO_PARCELA"]])
            campos += tuple(coluna for texto, coluna in self.chave_extra.items() if texto in tipo)
        partes = [convertidas[c] if c in convertidas else linha[V[c]].strip() for c in campos]
        return self.chave_separador.join(partes), all(partes)


def _converter(texto: str, como: str, data: FormatoData, formato: FormatoValor) -> str:
    texto = texto.strip()
    if como == "serial_excel":
        lida = ler_data(texto, data)
        return str((lida - DIA_ZERO_DO_EXCEL).days) if lida else ""
    if como == "so_digitos":
        return digitos(texto)
    if como == "sem_zeros":
        return texto.lstrip("0") or ("0" if texto else "")
    valor = ler_valor(texto, formato)
    if valor is None or como == "valor_duas_casas":
        return valor or ""
    if como == "valor_inteiro":
        return str(int(Decimal(valor.replace(",", "."))))
    return valor.rstrip("0").rstrip(",")


def letra_da_repetida(vez: int) -> str:
    """A segunda parcela igual ganha B; a terceira, C; depois de Z vem AA. A primeira fica sem letra."""
    letras = ""
    while vez > 0:
        vez, resto = divmod(vez - 1, 26)
        letras = chr(ord("A") + resto) + letras
    return letras
