"""Mapeia registros para os 19 campos, aplica regras e separa aceitos, rejeitados e descartados."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from ..configuracao import CampoMapeado, Composicao, Layout
from ..contrato import CAMPOS_DESTINO, TAMANHO_MAXIMO_CAMPO
from ..mascaramento import mascarar
from ..parsers.base import Registro
from .regras import FalhaRegra, Linha, Valor, como_texto, vazio_para_nulo

type Saida = dict[str, str | None]
type VerificadorSaida = Callable[[Mapping[str, str | None]], str | None]


class Lista(Protocol):
    def contem(self, documento: str | None) -> bool | None: ...


@dataclass(frozen=True)
class Ocorrencia:
    linha: int
    campo: str | None
    codigo: str
    descricao: str
    severidade: str
    valor_mascarado: str | None = None


@dataclass(frozen=True)
class Resultado:
    lidos: int
    aceitos: tuple[Saida, ...]
    linhas_rejeitadas: tuple[int, ...]
    descartados: int
    ocorrencias: tuple[Ocorrencia, ...]
    # Parte dos descartados: os que saíram por causa da lista de clientes a retirar.
    excluidos: int = 0

    def __post_init__(self) -> None:
        if self.lidos != len(self.aceitos) + len(self.linhas_rejeitadas) + self.descartados:
            raise AssertionError("contagem de registros não reconcilia")


def transformar(
    registros: Sequence[Registro], layout: Layout, verificar: VerificadorSaida, lista: Lista | None = None
) -> Resultado:
    """`verificar` devolve o motivo de um registro não caber no contrato CSV, ou None."""
    if (layout.exclusao is None) != (lista is None):
        raise AssertionError("o layout pede uma lista de clientes a retirar, e ela não foi lida")
    aceitos: list[Saida] = []
    rejeitadas: list[int] = []
    ocorrencias: list[Ocorrencia] = []
    descartados = excluidos = 0
    unicidade = _Unicidade(layout)
    usadas = layout.colunas_usadas()
    for registro in registros:
        if registro.cabecalho_repetido or _deve_descartar(registro, layout):
            descartados += 1
            continue
        saida, achados = _transformar_registro(registro, layout, usadas)
        if lista is not None:
            na_lista = _na_lista(registro, layout, lista, saida)
            if na_lista:
                descartados += 1
                excluidos += 1
                continue
            if na_lista is None and not _tem_critica(achados):
                mensagem = "Sem um CPF/CNPJ legível, não dá para conferir a lista de clientes a retirar."
                coluna = layout.exclusao.coluna_documento if layout.exclusao else None
                achados = achados + [
                    Ocorrencia(registro.linha, coluna, "DOCUMENTO_NAO_CONFERIDO", mensagem, "CRITICA")
                ]
        if not _tem_critica(achados):
            achados = achados + unicidade.conferir(registro, saida)
        if not _tem_critica(achados) and (motivo := verificar(saida)):
            achados = achados + [Ocorrencia(registro.linha, None, "INCOMPATIVEL_COM_CSV", motivo, "CRITICA")]
        ocorrencias += achados
        if _tem_critica(achados):
            rejeitadas.append(registro.linha)
        else:
            aceitos.append(saida)
    return Resultado(
        len(registros), tuple(aceitos), tuple(rejeitadas), descartados, tuple(ocorrencias), excluidos
    )


def _deve_descartar(registro: Registro, layout: Layout) -> bool:
    """Descarta só com base em dado confiável: linha quebrada deve ser rejeitada, e não sumir.

    Exceção: linha curta com um valor explícito, como um totalizador ("TOTAL;150").
    """
    estrutura_invalida = any(p.coluna is None and p.severidade == "CRITICA" for p in registro.problemas)
    suspeitas = {p.coluna for p in registro.problemas}
    for condicao in layout.descartes:
        explicita = registro.truncado and condicao.operador in ("igual", "em")
        if condicao.coluna in suspeitas or (estrutura_invalida and not explicita):
            continue
        if condicao.atende(registro.valores):
            return True
    return False


def _na_lista(registro: Registro, layout: Layout, lista: Lista, saida: Saida) -> bool | None:
    """Confere o documento do arquivo e o que sairia no CSV; None se o do arquivo não é legível.

    Como em `_deve_descartar`, a linha quebrada segue adiante para ser rejeitada.
    """
    coluna = layout.exclusao.coluna_documento if layout.exclusao else None
    if any(p.severidade == "CRITICA" and p.coluna in (None, coluna) for p in registro.problemas):
        return False
    return bool(lista.contem(saida["ENT_CNPJ_CPF"])) or lista.contem(como_texto(registro.valores.get(coluna)))


def _tem_critica(ocorrencias: Sequence[Ocorrencia]) -> bool:
    return any(o.severidade == "CRITICA" for o in ocorrencias)


def _transformar_registro(
    registro: Registro, layout: Layout, usadas: frozenset[str]
) -> tuple[Saida, list[Ocorrencia]]:
    # Defeito em coluna que o layout não usa não afeta a saída: fica só o aviso.
    ocorrencias = [
        Ocorrencia(
            registro.linha,
            p.coluna,
            p.codigo,
            p.mensagem,
            p.severidade if p.coluna is None or p.coluna in usadas else "AVISO",
        )
        for p in registro.problemas
    ]
    saida: Saida = dict.fromkeys(CAMPOS_DESTINO)
    if _tem_critica(ocorrencias):
        return saida, ocorrencias

    # Composições por último: podem usar campos de destino já tratados.
    simples = [d for d in CAMPOS_DESTINO if layout.campos[d].fonte.composicao is None]
    compostos = [d for d in CAMPOS_DESTINO if layout.campos[d].fonte.composicao is not None]
    for destino in (*simples, *compostos):
        campo = layout.campos[destino]
        try:
            bruto = _obter_valor(campo, registro.valores, layout.leitura.nomes, saida)
        except FalhaRegra as falha:
            ocorrencias.append(Ocorrencia(registro.linha, destino, falha.codigo, falha.mensagem, "CRITICA"))
            continue
        saida[destino], achados = _tratar(registro, destino, campo, bruto)
        ocorrencias += achados
    return saida, ocorrencias


def _obter_valor(campo: CampoMapeado, linha: Linha, colunas: tuple[str, ...], saida: Saida) -> Valor:
    fonte = campo.fonte
    if fonte.coluna is not None:
        valor = linha.get(fonte.coluna)
    elif fonte.posicao is not None:
        valor = linha.get(colunas[fonte.posicao - 1])
    elif fonte.composicao is not None:
        valor = _compor(fonte.composicao, linha, saida)
    else:
        valor = fonte.constante
    valor = vazio_para_nulo(valor)
    return campo.padrao if valor is None else valor


def _partes(composicao: Composicao, linha: Linha, saida: Mapping[str, str | None]) -> tuple[str | None, ...]:
    return tuple(
        como_texto(vazio_para_nulo(linha.get(p.coluna) if p.coluna is not None else saida[p.destino or ""]))
        for p in composicao.partes
    )


def _compor(composicao: Composicao, linha: Linha, saida: Saida) -> str | None:
    partes = _partes(composicao, linha, saida)
    if None in partes and composicao.nulos == "rejeitar":
        raise FalhaRegra("COMPOSICAO_COM_NULO", "Componente da composição está vazio.")
    if all(p is None for p in partes):
        return None
    return composicao.separador.join(p.strip() if p else "" for p in partes)


def _tratar(
    registro: Registro, destino: str, campo: CampoMapeado, valor: Valor
) -> tuple[str | None, list[Ocorrencia]]:
    ocorrencias = []
    for regra in campo.regras:
        try:
            valor = regra.aplicar(valor, registro.valores)
        except FalhaRegra as falha:
            limpar = regra.severidade == "LIMPAR"
            mensagem = f"{falha.mensagem} O campo ficou vazio." if limpar else falha.mensagem
            severidade = "AVISO" if limpar else regra.severidade
            ocorrencias.append(
                Ocorrencia(registro.linha, destino, falha.codigo, mensagem, severidade, mascarar(valor))
            )
            if severidade == "CRITICA":
                return None, ocorrencias
            if limpar:
                valor = None
    texto = como_texto(valor)
    if texto is None and campo.obrigatorio:
        mensagem = "Campo obrigatório sem valor."
        ocorrencias.append(Ocorrencia(registro.linha, destino, "CAMPO_OBRIGATORIO", mensagem, "CRITICA"))
    if texto is not None and len(texto) > TAMANHO_MAXIMO_CAMPO:
        mensagem = f"Texto com mais de {TAMANHO_MAXIMO_CAMPO} caracteres."
        ocorrencias.append(
            Ocorrencia(registro.linha, destino, "TAMANHO_EXCEDIDO", mensagem, "CRITICA", mascarar(texto))
        )
    return texto, ocorrencias


class _Unicidade:
    """Detecta, dentro do arquivo, chave de negócio repetida e colisão da CONCATENATION."""

    def __init__(self, layout: Layout) -> None:
        self._campos_chave = layout.chave_negocio
        self._composicao = layout.campos["CONCATENATION"].fonte.composicao
        self._chaves: dict[tuple[str | None, ...], int] = {}
        self._concatenadas: dict[str, tuple[tuple[str | None, ...], int]] = {}

    def conferir(self, registro: Registro, saida: Saida) -> list[Ocorrencia]:
        ocorrencias = []
        if self._campos_chave:
            chave = tuple(saida[c] for c in self._campos_chave)
            if (anterior := self._chaves.setdefault(chave, registro.linha)) != registro.linha:
                campos = " + ".join(self._campos_chave)
                mensagem = f"Chave de negócio repetida; já apareceu na linha {anterior}."
                ocorrencias.append(
                    Ocorrencia(registro.linha, campos, "REGISTRO_DUPLICADO", mensagem, "CRITICA")
                )
        texto = saida["CONCATENATION"]
        if self._composicao is not None and texto is not None:
            partes = _partes(self._composicao, registro.valores, saida)
            primeira, linha = self._concatenadas.setdefault(texto, (partes, registro.linha))
            if primeira != partes:
                mensagem = f"Componentes diferentes geram a mesma chave da linha {linha}; revise o separador."
                ocorrencias.append(
                    Ocorrencia(registro.linha, "CONCATENATION", "COLISAO_CONCATENATION", mensagem, "CRITICA")
                )
        return ocorrencias
