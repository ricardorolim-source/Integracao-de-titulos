"""Regras do batimento de cada cliente no banco: rascunho, versões publicadas e conferência."""

import json
import secrets
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from functools import partial
from itertools import islice
from typing import Any

from pydantic import ValidationError
from sqlalchemy import Engine, delete, insert, inspect, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateIndex, CreateTable

from ..ambiente import Ambiente
from ..cadastro import registrar_historico
from ..erros import ErroOperacao
from ..manutencao import normalizar
from ..modelos import IntegracaoBatimento, IntegracaoRegrasBatimento, agora
from .colunas import COLUNAS_BASE, COLUNAS_MAX, M, V
from .entradas import Entrada, ler_documentos, ler_linhas, localizar
from .parametros import ArquivoCsv, RegrasBatimento, regras_da_vic, valores_iniciais
from .parametros_base import COMPLEMENTO
from .preparo import Completar, Preparo
from .rotina import dias_com_entrada, ler_complemento, na_pasta_do_cliente
from .valores import ler_data, ler_valor, maiusculas, tipo_parcela

RASCUNHO = 0
REVISAO_INICIAL_MAXIMA = 2_000_000_000  # cabe no INT, com folga para as gravações
LINHAS_CONFERIDAS = 1000
# A ordem das linhas destas correspondências é a das colunas no arquivo gerado.
EM_ORDEM = ("colunas_inclusao", "colunas_baixa", "colunas_devolucao", "colunas_contatos")


@dataclass(frozen=True)
class RegrasPublicadas:
    versao: int
    regras: RegrasBatimento


@dataclass(frozen=True)
class Mudanca:
    secao: str
    campo: str
    antes: Any = None
    depois: Any = None
    entrou: tuple[str, ...] = ()
    saiu: tuple[str, ...] = ()


# --- Leitura -----------------------------------------------------------------------------------


def buscar_versao(sessao: Session, cliente_id: int, versao: int) -> IntegracaoRegrasBatimento | None:
    return sessao.scalar(
        select(IntegracaoRegrasBatimento).where(
            IntegracaoRegrasBatimento.integracao_id == cliente_id, IntegracaoRegrasBatimento.versao == versao
        )
    )


def listar_versoes(sessao: Session, cliente_id: int) -> list[IntegracaoRegrasBatimento]:
    """As publicadas, da mais nova para a mais antiga."""
    return list(
        sessao.scalars(
            select(IntegracaoRegrasBatimento)
            .where(
                IntegracaoRegrasBatimento.integracao_id == cliente_id,
                IntegracaoRegrasBatimento.versao > RASCUNHO,
            )
            .order_by(IntegracaoRegrasBatimento.versao.desc())
        )
    )


def clientes_com_regras(sessao: Session) -> set[int]:
    return set(
        sessao.scalars(
            select(IntegracaoRegrasBatimento.integracao_id)
            .where(IntegracaoRegrasBatimento.versao > RASCUNHO)
            .distinct()
        )
    )


def regras_publicadas(sessao: Session, cliente_id: int) -> RegrasPublicadas:
    registro = sessao.scalar(
        select(IntegracaoRegrasBatimento)
        .where(
            IntegracaoRegrasBatimento.integracao_id == cliente_id, IntegracaoRegrasBatimento.versao > RASCUNHO
        )
        .order_by(IntegracaoRegrasBatimento.versao.desc())
        .limit(1)
    )
    if registro is None:
        raise ErroOperacao(
            "REGRAS_AUSENTES",
            "Este cliente ainda não tem regras do batimento publicadas. Um administrador precisa "
            "cadastrá-las em Cadastros, no cliente, em Regras do batimento.",
        )
    try:
        return RegrasPublicadas(registro.versao, RegrasBatimento.model_validate_json(registro.conteudo_json))
    except ValidationError:
        raise ErroOperacao(
            "REGRAS_INVALIDAS",
            f"A versão {registro.versao} das regras do batimento não vale mais nesta versão do sistema. "
            "Abra as regras no cadastro do cliente, corrija e publique de novo.",
        ) from None


def exigir_pasta_so_deste(sessao: Session, cliente_id: int, pasta: str) -> None:
    """Dois clientes na mesma pasta fariam o batimento de um com os arquivos do outro."""
    if not pasta:
        return
    minha = normalizar(pasta)
    for outro in clientes_com_regras(sessao) - {cliente_id}:
        dele = ler_conteudo(listar_versoes(sessao, outro)[0])["arquivos"]["pasta_cliente"]
        if dele and (minha.is_relative_to(normalizar(dele)) or normalizar(dele).is_relative_to(minha)):
            raise ErroOperacao(
                "PASTA_DE_OUTRO_CLIENTE", "Esta pasta já é usada nas regras de outro cliente. Escolha outra."
            )


def ler_conteudo(registro: IntegracaoRegrasBatimento) -> dict[str, Any]:
    """O que foi gravado. Um parâmetro criado depois dessa versão mostra o valor que já valia."""
    gravado = json.loads(registro.conteudo_json)
    return gravado | {
        secao: iniciais | gravado.get(secao, {})
        for secao, iniciais in valores_iniciais().items()
        if iniciais or secao in gravado
    }


# --- Rascunho e publicação ---------------------------------------------------------------------


def criar_rascunho(
    sessao: Session, cliente_id: int, conteudo: dict[str, Any], usuario: str, origem: str
) -> None:
    rascunho = IntegracaoRegrasBatimento(
        integracao_id=cliente_id,
        versao=RASCUNHO,
        conteudo_json=json.dumps(conteudo, ensure_ascii=False),
        # Sorteada: uma página aberta em um rascunho descartado não pode valer para o seguinte.
        revisao=secrets.randbelow(REVISAO_INICIAL_MAXIMA) + 1,
        atualizado_por=usuario,
    )
    sessao.add(rascunho)
    try:
        sessao.flush()
    except IntegrityError:
        raise ErroOperacao("RASCUNHO_EXISTE", "Já existe um rascunho destas regras. Continue nele.") from None
    registrar_historico(sessao, cliente_id, usuario, "REGRAS_BATIMENTO_RASCUNHO", origem=origem)


def gravar_secao(
    sessao: Session,
    rascunho: IntegracaoRegrasBatimento,
    revisao: int,
    secao: str,
    dados: dict[str, Any],
    usuario: str,
) -> None:
    """Valida só a seção. O que depende de duas seções é conferido na publicação."""
    modelo = RegrasBatimento.model_fields[secao].annotation
    conteudo = ler_conteudo(rascunho) | {secao: modelo.model_validate(dados).model_dump(mode="json")}
    alteradas = sessao.execute(
        update(IntegracaoRegrasBatimento)
        .where(
            IntegracaoRegrasBatimento.id == rascunho.id,
            IntegracaoRegrasBatimento.versao == RASCUNHO,
            IntegracaoRegrasBatimento.revisao == revisao,
        )
        .values(
            conteudo_json=json.dumps(conteudo, ensure_ascii=False),
            revisao=revisao + 1,
            atualizado_em=agora(),
            atualizado_por=usuario,
        )
        .execution_options(synchronize_session=False)
    ).rowcount
    _exigir_revisao(alteradas)


def publicar_rascunho(
    sessao: Session, rascunho: IntegracaoRegrasBatimento, revisao: int, usuario: str
) -> int:
    regras = RegrasBatimento.model_validate(ler_conteudo(rascunho))
    versoes = listar_versoes(sessao, rascunho.integracao_id)
    mudancas = comparar(ler_conteudo(versoes[0]), regras.model_dump(mode="json")) if versoes else []
    if versoes and not mudancas:
        raise ErroOperacao("SEM_MUDANCA", "O rascunho está igual à versão publicada.")
    versao = versoes[0].versao + 1 if versoes else 1
    try:
        alteradas = sessao.execute(
            update(IntegracaoRegrasBatimento)
            .where(
                IntegracaoRegrasBatimento.id == rascunho.id,
                IntegracaoRegrasBatimento.versao == RASCUNHO,
                IntegracaoRegrasBatimento.revisao == revisao,
            )
            .values(
                versao=versao,
                conteudo_json=regras.model_dump_json(),
                atualizado_em=agora(),
                atualizado_por=usuario,
            )
            .execution_options(synchronize_session=False)
        ).rowcount
    except IntegrityError:
        alteradas = 0
    _exigir_revisao(alteradas)
    registrar_historico(
        sessao,
        rascunho.integracao_id,
        usuario,
        "REGRAS_BATIMENTO_PUBLICADAS",
        versao=versao,
        campos=[f"{m.secao}.{m.campo}" for m in mudancas],
    )
    return versao


def descartar_rascunho(
    sessao: Session, rascunho: IntegracaoRegrasBatimento, revisao: int, usuario: str
) -> None:
    removidas = sessao.execute(
        delete(IntegracaoRegrasBatimento)
        .where(
            IntegracaoRegrasBatimento.id == rascunho.id,
            IntegracaoRegrasBatimento.versao == RASCUNHO,
            IntegracaoRegrasBatimento.revisao == revisao,
        )
        .execution_options(synchronize_session=False)
    ).rowcount
    _exigir_revisao(removidas)
    registrar_historico(sessao, rascunho.integracao_id, usuario, "REGRAS_BATIMENTO_DESCARTADAS")


def _exigir_revisao(alteradas: int) -> None:
    if not alteradas:
        raise ErroOperacao(
            "RASCUNHO_MUDOU", "O rascunho mudou depois que você abriu a página. Abra-o de novo e repita."
        )


def comparar(antes: dict[str, Any], depois: dict[str, Any]) -> list[Mudanca]:
    """O que mudou, campo a campo. Em listas e correspondências, só o que entrou e o que saiu."""
    mudancas = []
    for secao in RegrasBatimento.model_fields:
        velha, nova = antes.get(secao, {}), depois.get(secao, {})
        for campo in dict.fromkeys((*nova, *velha)):
            a, b = velha.get(campo), nova.get(campo)
            mudou_a_ordem = campo in EM_ORDEM and a and b and list(a) != list(b)
            if a == b and not mudou_a_ordem:
                continue
            if isinstance(b, dict | list) and isinstance(a, dict | list):
                itens_a, itens_b = _itens(a), _itens(b)
                entrou = tuple(i for i in itens_b if i not in itens_a)
                saiu = tuple(i for i in itens_a if i not in itens_b)
                if entrou or saiu:
                    mudancas.append(Mudanca(secao, campo, entrou=entrou, saiu=saiu))
                    continue
                if isinstance(b, dict) and not mudou_a_ordem:  # nas outras, a ordem não muda nada
                    continue
                a, b = ", ".join(itens_a), ", ".join(itens_b)
            mudancas.append(Mudanca(secao, campo, a, b))
    return mudancas


def _itens(valor: dict | list) -> list[str]:
    return [f"{k} => {v}" for k, v in valor.items()] if isinstance(valor, dict) else [str(v) for v in valor]


# --- Conferência com os arquivos já recebidos --------------------------------------------------


def conferir_com_arquivos(ambiente: Ambiente, regras: RegrasBatimento) -> list[tuple[str, bool, str]]:
    """Lê o começo dos arquivos mais recentes: (pasta, está certo, texto). Só quantidades, sem dado pessoal.

    `ambiente` precisa ser o do cliente.
    """
    try:
        ambiente = na_pasta_do_cliente(ambiente, regras.arquivos.pasta_cliente)
    except ErroOperacao as erro:
        return [("Pasta do cliente", False, erro.mensagem)]
    colunas_base = {c: regras.base.colunas_base.get(c, "") for c in COLUNAS_BASE}
    colunas_max = {c: regras.max.colunas_max.get(c, "") for c in COLUNAS_MAX}

    def completar() -> Completar | None:
        """Sem ela, a base pareceria não ter as colunas que vêm da outra planilha."""
        if not regras.complemento.usar_complemento:
            return None
        onde = COMPLEMENTO if regras.complemento_na_pasta else regras.base.pasta_base
        if not (achadas := _mais_recentes(ambiente, onde, regras)):
            raise ErroOperacao("ENTRADA_AUSENTE", "Falta a planilha que completa a base.")
        return ler_complemento({onde: achadas}, regras)

    leituras = {
        regras.base.pasta_base: lambda e: _conferir_csv(
            e, regras, regras.base, colunas_base, partial(_contar_base, completar=completar())
        ),
        "max": lambda e: _conferir_csv(e, regras, regras.max, colunas_max, _contar_max),
        "judicial": lambda e: _conferir_lista(e, regras),
        "acordos": lambda e: _conferir_lista(e, regras),
    }
    return [
        _conferir_pasta(ambiente, regras, pasta, ler)
        for pasta, ler in leituras.items()
        if pasta in regras.entradas_usadas
    ]


def _conferir_pasta(
    ambiente: Ambiente, regras: RegrasBatimento, pasta: str, ler: Callable[[Entrada], tuple[bool, str]]
) -> tuple[str, bool, str]:
    nome = regras.pasta_de(pasta)
    try:
        entradas = _mais_recentes(ambiente, pasta, regras)
        if not entradas:
            return nome, True, "Ainda não há arquivo recebido para conferir."
        resultados = [ler(e) for e in entradas]
    except ErroOperacao as erro:
        return nome, False, erro.mensagem
    except OSError as erro:
        return nome, False, f"Não foi possível ler o arquivo ({type(erro).__name__})."
    return nome, all(certo for certo, _ in resultados), " ".join(texto for _, texto in resultados)


def _conferir_csv(
    entrada: Entrada,
    regras: RegrasBatimento,
    layout: ArquivoCsv,
    colunas: dict[str, str],
    contar,  # noqa: ANN001
) -> tuple[bool, str]:
    with closing(ler_linhas(entrada, layout, colunas)) as linhas:
        next(linhas)
        lidas, problemas = contar(islice(linhas, LINHAS_CONFERIDAS), regras)
    achados = "; ".join(f"{quantas} {texto}" for texto, quantas in problemas.items() if quantas)
    texto = f"{entrada.nome}: cabeçalho certo; {lidas} primeiras linhas lidas"
    # Poucas linhas ruins são do arquivo; muitas, das regras.
    certo = lidas > 0 and max(problemas.values()) <= lidas * regras.limites.tolerancia_conferencia / 100
    return certo, f"{texto}; {achados}." if achados else f"{texto} sem problema."


def _conferir_lista(entrada: Entrada, regras: RegrasBatimento) -> tuple[bool, str]:
    clientes = len(ler_documentos(entrada, regras.listas))
    return clientes > 0, f"{entrada.nome}: {clientes} cliente(s)."


def _mais_recentes(ambiente: Ambiente, entrada: str, regras: RegrasBatimento) -> list[Entrada]:
    for dia, raiz in dias_com_entrada(ambiente, date.today()):
        if achadas := localizar(
            raiz / regras.pasta_de(entrada),
            dia,
            ambiente.max_arquivo_bytes,
            True,
            regras.nomes_aceitos(entrada),
            regras.arquivos.data_nos_arquivos,
            regras.formato_de(entrada),
            ambiente.limites.xlsx_descompactado,
        ):
            return achadas
    return []


def _contar_base(
    linhas: Iterator[list[str]], regras: RegrasBatimento, completar: Completar | None = None
) -> tuple[int, dict[str, int]]:
    cobranca, preparar = regras.cobranca, Preparo(regras, completar)
    lidas = sem_data = sem_valor = outra_situacao = cobradas = sem_aging = 0
    aging = V[regras.cobranca.aging_desde] if regras.cobranca.usa_aging else V["VENCIMENTO"]
    for linha in map(preparar, linhas):
        lidas += 1
        sem_data += ler_data(linha[V["VENCIMENTO"]], regras.base.formato_data) is None
        sem_aging += ler_data(linha[aging], regras.base.formato_data) is None
        sem_valor += ler_valor(linha[V["VALOR"]], regras.base.formato_valor) is None
        situacao = maiusculas(linha[V["STATUS_TITULO"]])
        outra_situacao += not (cobranca.em_aberto(situacao) or cobranca.paga(situacao))
        cobradas += cobranca.cobra(tipo_parcela(linha[V["TIPO_PARCELA"]]))
    problemas = {
        "com vencimento que não segue o formato": sem_data,
        "com data do aging que não segue o formato": sem_aging if aging != V["VENCIMENTO"] else 0,
        "com valor que não segue o formato": sem_valor,
        "com situação que não é nem em aberto nem paga": outra_situacao,
    }
    # Só estranho se nenhuma servir: a base traz também os tipos que não são cobrados.
    return lidas, problemas | {"com tipo que não é cobrado, ou seja, todas": 0 if cobradas else lidas}


def _contar_max(linhas: Iterator[list[str]], regras: RegrasBatimento) -> tuple[int, dict[str, int]]:
    padrao = regras.chave.padrao_no_max
    lidas = sem_data = sem_valor = fora = 0
    for linha in linhas:
        lidas += 1
        sem_data += ler_data(linha[M["VENCIMENTO"]], regras.max.formato_data) is None
        sem_valor += ler_valor(linha[M["VALOR"]], regras.max.formato_valor) is None
        fora += not padrao.fullmatch(linha[M["PARCELA"]].strip())
    return lidas, {
        "com vencimento que não segue o formato": sem_data,
        "com valor que não segue o formato": sem_valor,
        "com parcela fora do formato da chave": fora,
    }


# --- Atualização de um SQLite antigo -----------------------------------------------------------


def criar_tabela_de_regras(motor: Engine) -> None:
    """Cria a tabela num SQLite anterior a ela. Quem já fazia batimento segue com as regras de antes."""
    tabela = IntegracaoRegrasBatimento.__table__
    with motor.connect() as conexao:
        # Trava antes de olhar: o painel e o agendador podem iniciar juntos. Vai tudo ou nada.
        conexao.exec_driver_sql("BEGIN IMMEDIATE")
        if not inspect(conexao).has_table(tabela.name):
            conexao.execute(CreateTable(tabela))
            for indice in tabela.indexes:
                conexao.execute(CreateIndex(indice))
            clientes = conexao.scalars(
                select(IntegracaoBatimento.integracao_id)
                .where(IntegracaoBatimento.integracao_id.is_not(None))
                .distinct()
            ).all()
            conteudo = regras_da_vic().model_dump_json()
            for cliente_id in clientes:
                conexao.execute(
                    insert(IntegracaoRegrasBatimento).values(
                        integracao_id=cliente_id,
                        versao=1,
                        conteudo_json=conteudo,
                        atualizado_por="atualização do sistema",
                    )
                )
        conexao.commit()
