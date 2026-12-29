"""Títulos que não voltam porque a linha deles na base do cliente veio com erro."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from .colunas import CONTRATO, M
from .parametros import RegrasBatimento
from .tratamento import LinhasComErro, Titulo


@dataclass(frozen=True)
class Segurados:
    """Sem a chave inteira, ficam os títulos do cliente, os do contrato ou os dois, conforme as regras."""

    chaves: frozenset[str]
    clientes: frozenset[str]
    contratos: frozenset[str]
    linhas_sem_titulo: int  # não se ligam a nenhum título do MAX
    regras: RegrasBatimento

    def segura(self, titulo: Titulo) -> bool:
        return (
            titulo.chave in self.chaves
            or titulo.cpf in self.clientes
            or (bool(self.contratos) and not self.contratos.isdisjoint(_contratos(titulo, self.regras)))
        )


def ligar(linhas: LinhasComErro, titulos: Iterable[Titulo], regras: RegrasBatimento) -> Segurados:
    como = regras.problemas.segurar_sem_chave
    por_cliente, por_contrato = (como in (modo, "cliente_e_contrato") for modo in ("cliente", "contrato"))
    clientes: set[str] = set()
    contratos: set[str] = set()
    if linhas.incompletas:
        for titulo in titulos:
            if por_cliente:
                clientes.add(titulo.cpf)
            if por_contrato:
                contratos.update(_contratos(titulo, regras))
    sem_titulo = sum(
        quantas
        for (documento, contrato), quantas in linhas.incompletas.items()
        if clientes.isdisjoint(_documentos(documento)) and contrato not in contratos
    )
    return Segurados(
        chaves=frozenset(linhas.chaves),
        clientes=frozenset(
            d for documento, _ in linhas.incompletas for d in _documentos(documento) if por_cliente
        ),
        contratos=frozenset(contrato for _, contrato in linhas.incompletas if contrato and por_contrato),
        linhas_sem_titulo=sem_titulo,
        regras=regras,
    )


def _documentos(documento: str) -> tuple[str, ...]:
    """O CPF/CNPJ como veio e com os zeros da frente, que o Excel tira."""
    return (documento, documento.zfill(11), documento.zfill(14)) if documento else ()


def _contratos(titulo: Titulo, regras: RegrasBatimento) -> Iterator[str]:
    """Os contratos de que o título pode ser: o da coluna do MAX e os que cabem na chave.

    Se o separador também aparece dentro do contrato ou da parcela, há mais de um: na dúvida, todos valem.
    """
    if informado := titulo.linha[M[CONTRATO]].strip():
        yield informado
    campos, separador = regras.chave.chave_campos, regras.chave.chave_separador
    if CONTRATO not in campos:
        return
    antes = campos.index(CONTRATO)
    depois = len(campos) - 1 - antes
    partes = titulo.chave.split(separador) if separador else list(titulo.chave)
    inicios = range(antes, len(partes) - depois) if antes else (0,)
    for inicio in inicios:
        fins = range(inicio + 1, len(partes) - depois + 1) if depois else (len(partes),)
        for fim in fins:
            if contrato := separador.join(partes[inicio:fim]):
                yield contrato
