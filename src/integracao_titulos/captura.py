"""Etapa de captura: busca arquivos novos nas origens e guarda os originais."""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import ColumnElement, Select, select, true

from .ambiente import Ambiente
from .andamento import anotar
from .armazenamento import Armazenamento
from .banco import Sessoes
from .cadastro import ler_origem
from .conectores import Conector, ItemRemoto, criar_conector
from .configuracao import Origem
from .erros import ErroArquivo, ErroIntegracao, ErroOperacao, ExecucaoEncerrada
from .fila import CSV_ENTREGUE, exigir_ativa
from .modelos import (
    IntegracaoArquivo,
    IntegracaoOrigem,
    IntegracaoProcessamento,
    IntegracaoSaida,
    NivelEtapa,
    StatusArquivo,
    StatusSaida,
    agora,
)
from .pacotes import eh_zip, extrair

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Recursos:
    ambiente: Ambiente
    sessoes: Sessoes
    armazenamento: Armazenamento
    dormir: Callable[[float], None] = time.sleep


@dataclass(frozen=True)
class _Alvo:
    execucao_id: int
    integracao_id: int
    codigo: str
    origem_id: int
    origem: Origem


def capturar(recursos: Recursos, execucao_id: int, integracao_id: int, codigo: str) -> list[str]:
    """Captura de todas as origens ativas. Devolve as falhas; uma origem com erro não impede as demais."""
    with recursos.sessoes() as sessao:
        registros = sessao.scalars(
            select(IntegracaoOrigem)
            .where(IntegracaoOrigem.integracao_id == integracao_id, IntegracaoOrigem.ativo == true())
            .order_by(IntegracaoOrigem.id)
        ).all()
        alvos = [_Alvo(execucao_id, integracao_id, codigo, r.id, ler_origem(r)) for r in registros]
    falhas: list[str] = []
    for alvo in alvos:
        ja_havia = len(falhas)
        anotar(recursos.sessoes, execucao_id, f"Origem {alvo.origem.nome}: procurando arquivos.")
        try:
            with criar_conector(alvo.origem) as conector:
                falhas += _capturar_origem(recursos, alvo, conector)
        except ExecucaoEncerrada:
            raise
        except ErroIntegracao as erro:
            log.warning("execucao=%s origem=%s codigo=%s", execucao_id, alvo.origem.nome, erro.codigo)
            falhas.append(f"Origem {alvo.origem.nome}: [{erro.codigo}] {erro.mensagem}")
        except Exception as erro:  # noqa: BLE001 - uma origem com defeito não impede as demais
            tipo = type(erro).__name__
            log.error("execucao=%s origem=%s inesperado=%s", execucao_id, alvo.origem.nome, tipo)
            falhas.append(f"Origem {alvo.origem.nome}: [ERRO_INTERNO] Falha inesperada ({tipo}).")
        for falha in falhas[ja_havia:]:
            anotar(recursos.sessoes, execucao_id, falha, NivelEtapa.ERRO)
    return falhas


def _capturar_origem(recursos: Recursos, alvo: _Alvo, conector: Conector) -> list[str]:
    with recursos.sessoes() as sessao:
        registrados = sessao.execute(
            select(
                IntegracaoArquivo.chave_origem_hash,
                IntegracaoArquivo.caminho,
                IntegracaoArquivo.duplicado_de_id,
            ).where(IntegracaoArquivo.origem_id == alvo.origem_id)
        ).all()
    # Sem a cópia guardada, o arquivo é lido de novo para recuperá-la. Duplicado não precisa da sua.
    conhecidas = {
        r.chave_origem_hash
        for r in registrados
        if r.duplicado_de_id is not None or recursos.armazenamento.existe(r.caminho)
    }
    itens = conector.listar()
    falhas: list[str] = []
    # Com 'mover', um item conhecido ainda na origem é movimento que falhou ou outro arquivo com o
    # mesmo nome, tamanho e data. Relê o conteúdo antes de tirá-lo de lá.
    rever = alvo.origem.apos_captura == "mover"
    novos = [i for i in itens if rever or i.chave not in conhecidas]
    nome = alvo.origem.nome

    def informar(mensagem: str, nivel: NivelEtapa = NivelEtapa.INFORMACAO) -> None:
        anotar(recursos.sessoes, alvo.execucao_id, mensagem, nivel)

    informar(f"Origem {nome}: {len(itens)} arquivo(s) encontrado(s), {len(novos)} para verificar.")
    if novos and (espera := alvo.origem.estabilidade_segundos):
        informar(f"Origem {nome}: aguardando {espera} s para confirmar que a gravação terminou.")
    estaveis = _somente_estaveis(recursos, alvo.origem, conector, novos)
    if em_gravacao := len(novos) - len(estaveis):
        informar(
            f"Origem {nome}: {em_gravacao} arquivo(s) ainda em gravação ficam para a próxima execução.",
            NivelEtapa.AVISO,
        )
    for item in estaveis:
        informar(f"Baixando {item.nome}.")
        try:
            informar(_capturar_item(recursos, alvo, conector, item))
        except ExecucaoEncerrada:
            raise
        except ErroIntegracao as erro:
            falhas.append(f"{item.nome}: [{erro.codigo}] {erro.mensagem}")
            continue
        _mover(conector, item, falhas)
    return falhas


def _somente_estaveis(
    recursos: Recursos, origem: Origem, conector: Conector, novos: list[ItemRemoto]
) -> list[ItemRemoto]:
    """Mantém só o que não mudou de tamanho nem de data entre duas listagens."""
    if not novos or origem.estabilidade_segundos == 0:
        return novos
    recursos.dormir(origem.estabilidade_segundos)
    depois = set(conector.listar())
    return [i for i in novos if i in depois]


def _mover(conector: Conector, item: ItemRemoto, falhas: list[str]) -> None:
    try:
        conector.mover_para_processados(item)
    except ErroIntegracao as erro:
        falhas.append(f"[{erro.codigo}] {erro.mensagem}")


def _ja_capturado(recursos: Recursos, alvo: _Alvo, item: ItemRemoto, resumo: str) -> bool:
    with recursos.sessoes() as sessao:
        existente = sessao.scalar(
            select(IntegracaoArquivo.id).where(
                IntegracaoArquivo.origem_id == alvo.origem_id,
                IntegracaoArquivo.chave_origem_hash == item.chave,
                IntegracaoArquivo.hash_sha256 == resumo,
            )
        )
    return existente is not None


def _resumo_do_conteudo(recursos: Recursos, caminho: Path, nome: str, resumo: str) -> str:
    """No ZIP, vale o hash do arquivo de dentro: a mesma base, compactada ou não, é um arquivo só."""
    if not eh_zip(nome):
        return resumo
    try:
        with recursos.armazenamento.temporario() as extraido:
            return extrair(caminho, extraido, recursos.ambiente.max_arquivo_bytes)
    except ErroArquivo:
        # Guarda assim mesmo: o processamento rejeita o arquivo e mostra o motivo no painel.
        return resumo


def _original_sem_copia(recursos: Recursos, alvo: _Alvo, nome: str, resumo: str) -> int | None:
    """Número do arquivo original deste conteúdo, se a cópia guardada dele sumiu do disco."""
    with recursos.sessoes() as sessao:
        original = sessao.execute(
            select(IntegracaoArquivo.id, IntegracaoArquivo.caminho, IntegracaoArquivo.nome)
            .where(*_mesmo_original(alvo, resumo))
            .order_by(IntegracaoArquivo.id)
            .limit(1)
        ).first()
    if original is None or recursos.armazenamento.existe(original.caminho):
        return None
    # Um ZIP não serve de cópia para um arquivo que veio solto, nem o contrário.
    if eh_zip(original.nome) != eh_zip(nome):
        return None
    return original.id


def _mesmo_original(alvo: _Alvo, resumo: str) -> tuple[ColumnElement[bool], ...]:
    return (
        IntegracaoArquivo.integracao_id == alvo.integracao_id,
        IntegracaoArquivo.hash_sha256 == resumo,
        IntegracaoArquivo.duplicado_de_id.is_(None),
    )


def _recuperar(recursos: Recursos, alvo: _Alvo, arquivo_id: int, temporario: Path) -> str:
    """Repõe a cópia e, se o resultado também se perdeu, põe o arquivo de volta na espera."""
    recuperado = "a cópia guardada tinha sumido e foi recuperada"
    with recursos.sessoes.begin() as sessao:
        exigir_ativa(sessao, alvo.execucao_id)
        arquivo = sessao.get_one(IntegracaoArquivo, arquivo_id)
        saidas = _saidas_do_arquivo(arquivo_id)
        entregue = sessao.scalar(saidas.where(CSV_ENTREGUE).limit(1)) is not None
        validas = sessao.scalars(saidas.where(IntegracaoSaida.status != StatusSaida.CANCELADA))
        disponivel = any(recursos.armazenamento.existe(caminho) for caminho in validas)
        if not entregue and not disponivel:
            arquivo.status, arquivo.mensagem = StatusArquivo.BAIXADO, None
        destino = arquivo.caminho
    # Depois do banco: se parar aqui, a cópia continua faltando e a próxima execução tenta de novo.
    try:
        recursos.armazenamento.repor(temporario, destino)
    except OSError as erro:
        raise ErroOperacao(
            "COPIA_NAO_RECUPERADA", "Não foi possível gravar a cópia guardada deste arquivo."
        ) from erro
    if entregue:
        return (
            f"{recuperado}. Não será processado: o CSV já foi baixado ou importado. Para refazer, reprocesse."
        )
    if disponivel:
        return f"{recuperado}. Não será processado: o CSV gerado antes continua disponível."
    return f"{recuperado}; será processado de novo."


def _saidas_do_arquivo(arquivo_id: int) -> Select[tuple[str]]:
    return (
        select(IntegracaoSaida.caminho)
        .join(IntegracaoProcessamento)
        .where(IntegracaoProcessamento.arquivo_id == arquivo_id)
    )


def _capturar_item(recursos: Recursos, alvo: _Alvo, conector: Conector, item: ItemRemoto) -> str:
    """Guarda o arquivo e devolve o que aconteceu com ele."""
    instante = agora()
    with recursos.sessoes.begin() as sessao:
        exigir_ativa(sessao, alvo.execucao_id)
    with recursos.armazenamento.temporario() as temporario:
        resumo = conector.baixar(item, temporario, recursos.ambiente.max_arquivo_bytes)
        resumo = _resumo_do_conteudo(recursos, temporario, item.nome, resumo)
        if (original := _original_sem_copia(recursos, alvo, item.nome, resumo)) is not None:
            return f"{item.nome}: {_recuperar(recursos, alvo, original, temporario)}"
        if _ja_capturado(recursos, alvo, item, resumo):
            return f"{item.nome}: já tinha sido recebido antes."
        caminho = recursos.armazenamento.guardar_original(temporario, alvo.codigo, item.nome, instante)
    try:
        original_id = _registrar_item(recursos, alvo, item, resumo, caminho, instante)
    except Exception:
        recursos.armazenamento.apagar(caminho)
        raise
    if original_id is not None:
        return f"{item.nome}: mesmo conteúdo do arquivo nº {original_id}; não será processado."
    return f"{item.nome}: recebido."


def _registrar_item(
    recursos: Recursos, alvo: _Alvo, item: ItemRemoto, resumo: str, caminho: str, instante: datetime
) -> int | None:
    """Devolve o número do arquivo original, se este for uma cópia."""
    with recursos.sessoes.begin() as sessao:
        exigir_ativa(sessao, alvo.execucao_id)
        original_id = sessao.scalar(
            select(IntegracaoArquivo.id)
            .where(*_mesmo_original(alvo, resumo))
            .order_by(IntegracaoArquivo.id)
            .limit(1)
        )
        duplicado = original_id is not None
        sessao.add(
            IntegracaoArquivo(
                integracao_id=alvo.integracao_id,
                origem_id=alvo.origem_id,
                execucao_id=alvo.execucao_id,
                nome=item.nome[:400],
                chave_origem_hash=item.chave,
                caminho_origem=item.caminho,
                tamanho=item.tamanho,
                hash_sha256=resumo,
                caminho=caminho,
                recebido_em=instante,
                status=StatusArquivo.DUPLICADO if duplicado else StatusArquivo.BAIXADO,
                duplicado_de_id=original_id,
                mensagem=f"Conteúdo idêntico ao arquivo nº {original_id}." if duplicado else None,
            )
        )
        return original_id
