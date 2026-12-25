"""Operadores permitidos nas regras. A lista é fechada: não há SQL, script ou expressão livre.

Cada regra recebe o valor atual e os valores da linha de origem, e devolve um novo valor.
Falhas são sinalizadas por FalhaRegra, cuja mensagem não contém o valor.
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from ..contrato import TAMANHO_MAXIMO_CAMPO

SEPARADOR_MAPA = "=>"

Valor = str | Decimal | date | None
Linha = Mapping[str, Valor]


def _item_de_lista(texto: str) -> str:
    # Listas são editadas uma por linha no painel; estas formas se perderiam em silêncio.
    if not texto or texto != texto.strip() or "\n" in texto or "\r" in texto:
        raise ValueError("itens de lista não podem ser vazios, ter quebras de linha ou espaços nas pontas")
    return texto


ItemLista = Annotated[str, AfterValidator(_item_de_lista)]

TAMANHO_INTERMEDIARIO = 10_000
CONTROLE = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f]")
# O CSV vai para o SQL Server, mas pode ser aberto no Excel. Telefone com + e valor negativo são legítimos.
FORMULA = re.compile(r"[=@]|[+-][^(|!]*[A-Za-z][^(|!]*[(|!]")
_DDDS = """11 12 13 14 15 16 17 18 19 21 22 24 27 28 31 32 33 34 35 37 38 41 42 43 44 45 46 47 48 49
51 53 54 55 61 62 63 64 65 66 67 68 69 71 73 74 75 77 79 81 82 83 84 85 86 87 88 89
91 92 93 94 95 96 97 98 99"""
DDDS = frozenset(_DDDS.split())
DATA_DE_PROVA = date(2033, 11, 22)


def _formato_de_data(formato: str) -> str:
    """O formato precisa conter dia, mês e ano: senão a data sai errada, ou como texto literal."""
    diretivas = re.findall(r"%(.?)", formato, re.DOTALL)
    completo = set(diretivas) <= set("dmYybBHMS") and len(set(diretivas)) == len(diretivas)
    try:
        completo = completo and (
            datetime.strptime(DATA_DE_PROVA.strftime(formato), formato).date() == DATA_DE_PROVA
        )
    except ValueError:
        completo = False
    if not completo:
        raise ValueError("formato de data inválido: use %d, %m e %Y, como em %d/%m/%Y")
    return formato


FormatoData = Annotated[str, Field(max_length=40), AfterValidator(_formato_de_data)]


class FalhaRegra(Exception):
    def __init__(self, codigo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem


def como_texto(valor: Valor) -> str | None:
    if isinstance(valor, Decimal):
        return format(valor, "f")
    if isinstance(valor, date):
        return valor.isoformat()
    return valor


def vazio_para_nulo(valor: Valor) -> Valor:
    return None if isinstance(valor, str) and not valor.strip() else valor


class Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Condicao(Modelo):
    """Compara o texto da coluna de origem, ignorando maiúsculas e espaços nas pontas."""

    coluna: str
    operador: Literal["igual", "diferente", "em", "vazio", "preenchido"]
    valores: tuple[ItemLista, ...] = ()

    @model_validator(mode="after")
    def _conferir_valores(self) -> "Condicao":
        if self.operador in ("vazio", "preenchido") and self.valores:
            raise ValueError(f"operador '{self.operador}' não aceita valores")
        if self.operador in ("igual", "diferente") and len(self.valores) != 1:
            raise ValueError(f"operador '{self.operador}' exige exatamente um valor")
        if self.operador == "em" and not self.valores:
            raise ValueError("operador 'em' exige ao menos um valor")
        return self

    def atende(self, linha: Linha) -> bool:
        atual = (como_texto(linha.get(self.coluna)) or "").strip().casefold()
        if self.operador == "vazio":
            return not atual
        if self.operador == "preenchido":
            return bool(atual)
        encontrado = atual in {v.strip().casefold() for v in self.valores}
        return not encontrado if self.operador == "diferente" else encontrado


class Regra(Modelo):
    """Na falha, AVISO mantém o valor, LIMPAR deixa o campo vazio e CRITICA rejeita o registro."""

    severidade: Literal["CRITICA", "AVISO", "LIMPAR"] = "CRITICA"

    def aplicar(self, valor: Valor, linha: Linha) -> Valor:
        """Valores nulos passam direto; a obrigatoriedade é verificada no campo."""
        if valor is None:
            return None
        novo = self._transformar(valor, linha)
        # Substituições encadeadas multiplicariam o texto até esgotar a memória.
        if isinstance(novo, str) and len(novo) > max(TAMANHO_INTERMEDIARIO, len(como_texto(valor) or "")):
            raise FalhaRegra("TAMANHO_EXCEDIDO", "A regra gerou um texto longo demais.")
        return vazio_para_nulo(novo)

    def _transformar(self, valor: Valor, linha: Linha) -> Valor:
        raise NotImplementedError


class RegraTexto(Regra):
    def _transformar(self, valor: Valor, linha: Linha) -> Valor:
        return self._texto(como_texto(valor) or "")

    def _texto(self, texto: str) -> str:
        raise NotImplementedError


class RegraFormatacao(RegraTexto):
    """Só muda espaços ou caixa: números e datas nativos da planilha passam intactos."""

    def _transformar(self, valor: Valor, linha: Linha) -> Valor:
        return super()._transformar(valor, linha) if isinstance(valor, str) else valor


class Trim(RegraFormatacao):
    tipo: Literal["trim"]

    def _texto(self, texto: str) -> str:
        return texto.strip()


class NormalizarEspacos(RegraFormatacao):
    tipo: Literal["normalizar_espacos"]

    def _texto(self, texto: str) -> str:
        return " ".join(texto.split())


class Maiusculas(RegraFormatacao):
    tipo: Literal["maiusculas"]

    def _texto(self, texto: str) -> str:
        return texto.upper()


class Minusculas(RegraFormatacao):
    tipo: Literal["minusculas"]

    def _texto(self, texto: str) -> str:
        return texto.lower()


class SemAcentos(RegraFormatacao):
    tipo: Literal["sem_acentos"]

    def _texto(self, texto: str) -> str:
        separado = unicodedata.normalize("NFD", texto)
        return unicodedata.normalize("NFC", "".join(c for c in separado if not unicodedata.combining(c)))


class SomenteDigitos(RegraTexto):
    tipo: Literal["somente_digitos"]

    def _texto(self, texto: str) -> str:
        return re.sub(r"[^0-9]", "", texto)


class Documento(RegraTexto):
    """Remove pontuação do CPF/CNPJ preservando letras, pois o CNPJ pode ser alfanumérico."""

    tipo: Literal["documento"]

    def _texto(self, texto: str) -> str:
        return re.sub(r"[\s./-]", "", texto).upper()


class CompletarZeros(RegraTexto):
    tipo: Literal["completar_zeros"]
    tamanho: int = Field(ge=1, le=TAMANHO_MAXIMO_CAMPO)

    def _texto(self, texto: str) -> str:
        return texto.rjust(self.tamanho, "0")


class Substituir(RegraTexto):
    tipo: Literal["substituir"]
    de: str = Field(min_length=1, max_length=TAMANHO_MAXIMO_CAMPO)
    para: str = Field(default="", max_length=TAMANHO_MAXIMO_CAMPO)

    def _texto(self, texto: str) -> str:
        return texto.replace(self.de, self.para)


class Mapa(RegraTexto):
    """Tabela de correspondência aprovada (código externo para código interno)."""

    tipo: Literal["mapa"]
    valores: dict[str, str] = Field(min_length=1)
    ausente: Literal["rejeitar", "manter"] = "rejeitar"

    @model_validator(mode="after")
    def _editavel_em_linhas(self) -> "Mapa":
        if any(SEPARADOR_MAPA in texto for par in self.valores.items() for texto in par):
            raise ValueError(f"a tabela não pode conter '{SEPARADOR_MAPA}'")
        for texto in (*self.valores, *filter(None, self.valores.values())):
            _item_de_lista(texto)
        return self

    def _texto(self, texto: str) -> str:
        chave = texto.strip()
        if chave in self.valores:
            return self.valores[chave]
        if self.ausente == "manter":
            return texto
        raise FalhaRegra("SEM_CORRESPONDENCIA", "Valor sem correspondência na tabela configurada.")


def _interpretar_data(texto: str, formato: str) -> date | None:
    try:
        lida = datetime.strptime(texto, formato)
    except ValueError:
        return None
    # Sem separadores, "1122026" admitiria duas leituras; exige o preenchimento completo.
    if re.fullmatch(r"(%[a-zA-Z])+", formato) and lida.strftime(formato) != texto:
        return None
    return lida


class Data(Regra):
    tipo: Literal["data"]
    formatos: tuple[Annotated[FormatoData, AfterValidator(_item_de_lista)], ...] = Field(min_length=1)
    saida: FormatoData

    def _transformar(self, valor: Valor, linha: Linha) -> Valor:
        if isinstance(valor, date):
            return valor.strftime(self.saida)
        texto = (como_texto(valor) or "").strip()
        lidas = {d for f in self.formatos if (d := _interpretar_data(texto, f)) is not None}
        if not lidas:
            raise FalhaRegra("DATA_INVALIDA", "Data inválida ou fora dos formatos configurados.")
        if len(lidas) > 1:
            raise FalhaRegra("DATA_AMBIGUA", "Data admite mais de uma leitura nos formatos configurados.")
        return lidas.pop().strftime(self.saida)


class Moeda(Regra):
    """Converte valor monetário. Só arredonda quando o layout pede; o padrão é rejeitar."""

    tipo: Literal["valor"]
    decimal: Literal[",", "."]
    casas: int = Field(default=2, ge=0, le=6)
    saida_decimal: Literal[",", "."]
    minimo: Decimal | None = None
    # Fora do JSON quando rejeita: assim o hash dos layouts já publicados não muda.
    excesso_casas: Literal["rejeitar", "arredondar"] = Field(
        default="rejeitar", exclude_if=lambda opcao: opcao == "rejeitar"
    )

    def _transformar(self, valor: Valor, linha: Linha) -> Valor:
        numero = valor if isinstance(valor, Decimal) else self._ler(valor)
        arredondado = numero.quantize(Decimal(1).scaleb(-self.casas), ROUND_HALF_UP)
        if arredondado != numero and self.excesso_casas == "rejeitar":
            raise FalhaRegra("CASAS_DECIMAIS", f"Valor tem mais de {self.casas} casas decimais.")
        if self.minimo is not None and arredondado < self.minimo:
            raise FalhaRegra("VALOR_ABAIXO_MINIMO", "Valor abaixo do mínimo configurado.")
        # Somar zero tira o sinal de "-0.00".
        return format(arredondado + 0, "f").replace(".", self.saida_decimal)

    def _ler(self, valor: Valor) -> Decimal:
        texto = re.sub(r"^(-?)\s*R\$\s*", r"\1", (como_texto(valor) or "").strip())
        milhar = "." if self.decimal == "," else ","
        m, d = re.escape(milhar), re.escape(self.decimal)
        if not re.fullmatch(
            rf"-?([0-9]{{1,3}}({m}[0-9]{{3}}){{1,5}}|[0-9]{{1,18}})({d}[0-9]{{1,9}})?", texto
        ):
            raise FalhaRegra("VALOR_INVALIDO", "Valor monetário inválido para o separador configurado.")
        return Decimal(texto.replace(milhar, "").replace(self.decimal, "."))


def _digito(caracteres: str, pesos: list[int]) -> str:
    resto = sum((ord(c) - ord("0")) * p for c, p in zip(caracteres, pesos, strict=True)) % 11
    return "0" if resto < 2 else str(11 - resto)


def cpf_valido(texto: str) -> bool:
    if not re.fullmatch(r"[0-9]{11}", texto) or len(set(texto)) == 1:
        return False
    primeiro = _digito(texto[:9], list(range(10, 1, -1)))
    segundo = _digito(texto[:9] + primeiro, list(range(11, 1, -1)))
    return texto[9:] == primeiro + segundo


def cnpj_valido(texto: str) -> bool:
    """Aceita o CNPJ numérico e o alfanumérico (letras valem o código ASCII menos 48)."""
    if not re.fullmatch(r"[0-9A-Z]{12}[0-9]{2}", texto) or len(set(texto)) == 1:
        return False
    pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    primeiro = _digito(texto[:12], pesos[1:])
    segundo = _digito(texto[:12] + primeiro, pesos)
    return texto[12:] == primeiro + segundo


class CpfCnpj(RegraTexto):
    tipo: Literal["cpf_cnpj"]
    aceitar: Literal["ambos", "cpf", "cnpj"] = "ambos"

    def _texto(self, texto: str) -> str:
        como_cpf = self.aceitar != "cnpj" and cpf_valido(texto)
        como_cnpj = self.aceitar != "cpf" and cnpj_valido(texto)
        if not (como_cpf or como_cnpj):
            raise FalhaRegra("DOCUMENTO_INVALIDO", "CPF/CNPJ inválido (tamanho ou dígito verificador).")
        return texto


class Email(RegraTexto):
    tipo: Literal["email"]
    # Fora do JSON no valor padrão: assim o hash dos layouts já publicados não muda.
    varios: Literal["rejeitar", "primeiro"] = Field(default="rejeitar", exclude_if=lambda v: v == "rejeitar")

    def _texto(self, texto: str) -> str:
        if _email_valido(texto) and (self.varios == "rejeitar" or not re.search("[<>]", texto)):
            return texto
        achado = _primeiro_email(texto) if self.varios == "primeiro" else None
        if achado is None:
            raise FalhaRegra("EMAIL_INVALIDO", "E-mail inválido.")
        return achado


def _email_valido(texto: str) -> bool:
    formato = re.fullmatch(r"[^@\s;,]+@[^@\s;,.]+(\.[^@\s;,.]+)+", texto)
    return bool(formato) and not CONTROLE.search(texto) and not FORMULA.match(texto)


def _primeiro_email(texto: str) -> str | None:
    """Só escolhe se tudo no campo for endereço: de "ana,lima@x.com" sairia o e-mail de outra pessoa."""
    entre_sinais = re.findall(r"<([^<>]*)>", texto)  # Nome <endereço>
    pedacos = [p for p in re.split(r"[\s,;/|\x00-\x1f\x7f-\x9f]+", " ".join(entre_sinais) or texto) if p]
    if any("@" not in p or re.search("[<>]", p) for p in pedacos):
        return None
    return next((p for p in pedacos if _email_valido(p)), None)


class Telefone(RegraTexto):
    """Só os dígitos, com DDD e sem o 0 e o 55 da frente."""

    tipo: Literal["telefone"]

    def _texto(self, texto: str) -> str:
        numero = re.sub(r"[^0-9]", "", texto)
        if len(numero) in (11, 12):
            numero = numero.removeprefix("0")
        # Com 10 ou 11 dígitos, 55 é o DDD, e não o código do Brasil.
        if len(numero) in (12, 13):
            numero = numero.removeprefix("55")
        fixo = len(numero) == 10
        celular = len(numero) == 11 and numero[2] == "9"
        if not (fixo or celular) or numero[:2] not in DDDS or len(set(numero)) == 1:
            raise FalhaRegra(
                "TELEFONE_INVALIDO", "Telefone inválido (quantidade de dígitos, DDD ou nono dígito)."
            )
        return numero


class Dominio(RegraTexto):
    tipo: Literal["dominio"]
    valores: tuple[ItemLista, ...] = Field(min_length=1)

    def _texto(self, texto: str) -> str:
        if texto not in self.valores:
            raise FalhaRegra("FORA_DO_DOMINIO", "Valor fora da lista permitida.")
        return texto


class TamanhoMaximo(RegraTexto):
    tipo: Literal["tamanho_maximo"]
    maximo: int = Field(ge=1, le=TAMANHO_MAXIMO_CAMPO)

    def _texto(self, texto: str) -> str:
        if len(texto) > self.maximo:
            raise FalhaRegra("TAMANHO_EXCEDIDO", f"Texto com mais de {self.maximo} caracteres.")
        return texto


RegraSimples = Annotated[
    Trim
    | NormalizarEspacos
    | Maiusculas
    | Minusculas
    | SemAcentos
    | SomenteDigitos
    | Documento
    | CompletarZeros
    | Substituir
    | Mapa
    | Data
    | Moeda
    | CpfCnpj
    | Email
    | Telefone
    | Dominio
    | TamanhoMaximo,
    Field(discriminator="tipo"),
]


class Condicional(Regra):
    """Aplica uma sequência de regras conforme uma coluna da origem. Não admite aninhamento."""

    tipo: Literal["condicional"]
    se: Condicao
    entao: tuple[RegraSimples, ...] = ()
    senao: tuple[RegraSimples, ...] = ()

    @model_validator(mode="after")
    def _severidade_no_conjunto(self) -> "Condicional":
        if any(r.severidade != "CRITICA" for r in (*self.entao, *self.senao)):
            raise ValueError("em 'condicional', defina a severidade na própria regra condicional")
        return self

    def _transformar(self, valor: Valor, linha: Linha) -> Valor:
        for regra in self.entao if self.se.atende(linha) else self.senao:
            valor = regra.aplicar(valor, linha)
        return valor


RegraConfigurada = Annotated[RegraSimples | Condicional, Field(discriminator="tipo")]


def converte_depois_de_texto(regras: Iterable[Regra]) -> bool:
    """Verdadeiro se `valor` ou `data` vem após uma regra que transforma número e data em texto.

    Em planilha isso é perigoso: 1.234 (número) viraria "1.234" e seria lido como 1234.
    """
    virou_texto = False
    for regra in regras:
        ramos = (*regra.entao, *regra.senao) if isinstance(regra, Condicional) else (regra,)
        for interna in ramos:
            if isinstance(interna, (Moeda, Data)):
                if virou_texto:
                    return True
            elif not isinstance(interna, RegraFormatacao):
                virou_texto = True
    return False
