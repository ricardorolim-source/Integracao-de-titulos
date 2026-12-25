"""Executa o batimento de um dia: lê a pasta de entrada, aplica as regras e grava a pasta de saída."""

import json
import logging
import os
import shutil
import uuid
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path

from ..ambiente import Ambiente
from ..configuracao import ListaExclusao
from ..erros import ErroOperacao
from ..listas import RegrasLidas, ler_regras
from .entradas import Entrada, exigir, ler_documentos, ler_linhas, localizar, resumo_sha256
from .regras import PADRAO, SEM_BAIXA, Decisao, Listas, decidir
from .saidas import (
    COLUNAS_BAIXA,
    COLUNAS_CONTATOS,
    COLUNAS_DEVOLUCAO,
    COLUNAS_INCLUSAO,
    COLUNAS_MAX_INCONSISTENCIAS,
    COLUNAS_VIC_INCONSISTENCIAS,
    Arquivo,
    Gravador,
    linha_baixa,
    linha_devolucao,
    linha_inclusao,
    linhas_contatos,
    linhas_max_inconsistentes,
    linhas_vic_inconsistentes,
)
from .tratamento import (
    COLUNAS_MAX,
    COLUNAS_VIC,
    COLUNAS_VIC_TRATADA,
    BaseMax,
    BaseVic,
    Titulo,
    V,
    reler,
    tratar_max,
    tratar_vic,
)
from .valores import ler_data

log = logging.getLogger(__name__)
PASTAS_ENTRADA = ("vic", "max", "judicial", "acordos", "blacklist")
NOME_RESUMO = "resumo.json"
PREFIXO_PARCIAL = ".parcial_"
HORAS_ATE_LIMPAR = 24
LIMITE_SEM_AUTORIZACAO = 0.05
VARIACAO_NORMAL_DA_BASE = 0.01
EXTRA, JUDICIAL = "1_extra", "2_jud"


@dataclass(frozen=True)
class Opcoes:
    confirmar_data: bool = False  # aceita a base da VIC sem data no nome e gravada em outro dia
    autorizar_inclusao: bool = False  # grava a inclusão mesmo com uma quantidade fora do normal
    autorizar_devolucao: bool = False  # o mesmo para a devolução
    refazer: bool = False  # guarda a pasta do dia com outro nome e gera de novo


@dataclass(frozen=True)
class Resumo:
    """Só quantidades, nomes de arquivo e avisos: não tem dado pessoal."""

    dia: str
    entradas: dict[str, dict[str, str]]
    numeros: dict[str, int]
    avisos: list[str]
    arquivos: list[Arquivo] = field(default_factory=list)

    def em_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)


def criar_pastas_entrada(ambiente: Ambiente) -> None:
    for nome in PASTAS_ENTRADA:
        (ambiente.batimento_entrada / nome).mkdir(parents=True, exist_ok=True)


def executar_batimento(
    ambiente: Ambiente, dia: date, opcoes: Opcoes = Opcoes(), avisar: Callable[[str], None] = log.info
) -> Resumo:
    """`ambiente` precisa ser o do cliente (`Ambiente.do_cliente`)."""
    if dia > date.today():
        raise ErroOperacao("DIA_FUTURO", "O dia do batimento não pode ser futuro.")
    saida = ambiente.batimento_saida
    destino = saida / dia.isoformat()
    if destino.exists() and not opcoes.refazer:
        raise ErroOperacao(
            "BATIMENTO_JA_FEITO",
            f"O batimento de {dia:%d/%m/%Y} já existe. Para gerar de novo, marque a opção de refazer.",
        )
    parcial = saida / f"{PREFIXO_PARCIAL}{uuid.uuid4().hex}"
    try:
        criar_pastas_entrada(ambiente)
        parcial.mkdir(parents=True)
        _limpar_interrompidos(saida, parcial)
        resumo = _gerar(ambiente, dia, opcoes, parcial, avisar)
        (parcial / NOME_RESUMO).write_text(resumo.em_json(), encoding="utf-8")
        _publicar(parcial, destino, opcoes.refazer)
    except OSError as erro:
        raise ErroOperacao(
            "PASTA_INACESSIVEL", f"Falha ao ler ou gravar as pastas do batimento ({type(erro).__name__})."
        ) from None
    finally:
        shutil.rmtree(parcial, ignore_errors=True)
    return resumo


def _limpar_interrompidos(saida: Path, atual: Path) -> None:
    """Restos de um batimento que caiu no meio. Só os antigos, porque outro pode estar em andamento."""
    limite = datetime.now().timestamp() - HORAS_ATE_LIMPAR * 3600
    for pasta in saida.glob(f"{PREFIXO_PARCIAL}*"):
        if pasta != atual and pasta.stat().st_mtime < limite:
            shutil.rmtree(pasta, ignore_errors=True)


class _TrocaIncompleta(Exception):
    """A troca falhou no meio e não deu para desfazer."""


def _publicar(parcial: Path, destino: Path, refazer: bool) -> None:
    """Troca a pasta do dia. A anterior é guardada, nunca apagada; se a troca falhar, ela volta."""
    anterior = destino.with_name(f"{destino.name}_substituida_{datetime.now():%Y%m%d_%H%M%S_%f}")
    try:
        if destino.exists():
            if not refazer:
                raise ErroOperacao("BATIMENTO_JA_FEITO", "Outro batimento desse dia terminou antes deste.")
            _mover(destino, anterior, resumo_primeiro=True)
        try:
            _mover(parcial, destino)
        except OSError:
            _devolver(anterior, destino)
            raise
    except PermissionError:
        raise ErroOperacao(
            "PASTA_INACESSIVEL",
            f"Não foi possível trocar os arquivos de {destino.resolve()}. Feche os que estiverem abertos, "
            "como no Excel, e peça de novo.",
        ) from None
    except _TrocaIncompleta:
        guardado = f" O resultado anterior está em {anterior.resolve()}." if anterior.exists() else ""
        raise ErroOperacao(
            "TROCA_INCOMPLETA",
            f"A troca parou no meio: não importe os arquivos de {destino.resolve()}, que está incompleta."
            f"{guardado} Feche os arquivos abertos e peça de novo, marcando Refazer.",
        ) from None


def _devolver(anterior: Path, destino: Path) -> None:
    if not anterior.exists():
        return
    try:
        _mover(anterior, destino)
    except OSError as erro:
        raise _TrocaIncompleta from erro


def _mover(origem: Path, destino: Path, resumo_primeiro: bool = False) -> None:
    """Move a pasta inteira. No Windows, basta outro programa mostrá-la para isso falhar: vai o conteúdo.

    O resumo é o último a chegar à pasta do dia e o primeiro a sair: sem ele, o dia está incompleto.
    """
    if not destino.exists():
        try:
            os.rename(origem, destino)
            return
        except PermissionError:
            log.info("Pasta %s em uso: movendo o conteúdo.", origem.name)
    destino.mkdir(exist_ok=True)
    movidos: list[Path] = []
    itens = sorted(origem.iterdir(), key=lambda item: (item.name == NOME_RESUMO) != resumo_primeiro)
    try:
        for item in itens:
            os.rename(item, destino / item.name)
            movidos.append(item)
        if any(origem.iterdir()):  # chegou algo durante a troca: não pode ficar junto do resultado novo
            raise PermissionError
    except OSError:
        _desfazer(movidos, destino)
        raise
    # Se continuar em uso, sobra vazia e recebe o resultado novo.
    with suppress(OSError):
        origem.rmdir()


def _desfazer(movidos: list[Path], destino: Path) -> None:
    presos = []
    for item in reversed(movidos):
        try:
            os.rename(destino / item.name, item)
        except OSError:
            presos.append(item.name)
    if presos:
        log.error("Troca da pasta %s incompleta; não voltaram: %s", destino.name, ", ".join(presos))
        raise _TrocaIncompleta
    with suppress(OSError):
        destino.rmdir()


def _gerar(
    ambiente: Ambiente, dia: date, opcoes: Opcoes, pasta: Path, avisar: Callable[[str], None]
) -> Resumo:
    avisar("Conferindo os arquivos de entrada.")
    achadas = _localizar_entradas(ambiente, dia, opcoes)
    blacklist = _ler_blacklist(ambiente)
    acordos = ler_documentos(achadas["acordos"]) if "acordos" in achadas else None
    listas = Listas(
        padrao=blacklist.documentos[PADRAO],
        sem_baixa=blacklist.documentos[SEM_BAIXA],
        judiciais=ler_documentos(achadas["judicial"]),
        acordos=acordos or None,  # vazia é relatório que falhou: liberaria a devolução de quem está pagando
    )
    if not listas.judiciais:
        raise ErroOperacao(
            "JUDICIAL_VAZIA", "A lista de clientes judiciais está vazia: todos virariam extra."
        )

    gravador = Gravador(pasta, dia)
    avisar("Tratando os títulos do MAX.")
    linhas_max = ler_linhas(achadas["max"], COLUNAS_MAX)
    next(linhas_max)
    base_max = tratar_max(linhas_max)
    gravador.gravar("max_tratada", "max_tratada", COLUNAS_MAX, (t.linha for t in base_max.titulos), True)
    gravador.gravar(
        "inconsistencias",
        "max_inconsistencias",
        COLUNAS_MAX_INCONSISTENCIAS,
        linhas_max_inconsistentes(base_max, dia),
    )

    avisar("Tratando a base da VIC. É a etapa mais demorada.")
    base_vic = BaseVic()
    linhas_vic = ler_linhas(achadas["vic"], COLUNAS_VIC)
    next(linhas_vic)
    gravador.gravar(
        "vic_tratada",
        "vic_tratada",
        COLUNAS_VIC_TRATADA,
        tratar_vic(linhas_vic, listas.sem_baixa, dia, base_vic),
    )

    avisar("Comparando a base da VIC com o MAX.")
    decisao = decidir(base_vic.abertas, base_vic.pagas, base_max, listas, dia)
    variacao = _comparar_com_o_anterior(ambiente.batimento_saida, dia, base_vic.lidas)
    avisos, retidos = _conferir(decisao, base_max, listas, opcoes, variacao)
    avisar("Gravando os arquivos de importação.")
    contatos, sem_data = _gravar_da_base(
        gravador, base_vic, decisao, listas, dia, incluir="inclusao" not in retidos
    )
    _gravar_devolucoes(gravador, decisao, listas, dia, devolver="devolucao" not in retidos)

    numeros = _numeros(base_vic, base_max, decisao, listas) | {"contatos": contatos}
    if blacklist.duvidosas:
        avisos.append(
            "Blacklist: CPF/CNPJ com dígito verificador errado nas linhas "
            f"{', '.join(map(str, blacklist.duvidosas))}. Corrija, ou o cliente certo pode ser cobrado."
        )
    if sem_data:
        avisos.append(
            f"{sem_data} baixa(s) sem data de pagamento válida ficaram fora do arquivo. Pergunte à VIC."
        )
    if opcoes.confirmar_data:
        gravada = achadas["vic"].data_do_arquivo
        avisos.append(f"A data da base da VIC foi confirmada por quem pediu (gravada em {gravada:%d/%m/%Y}).")
    entradas = {
        nome: {"arquivo": e.nome, "sha256": resumo_sha256(e.caminho)} for nome, e in achadas.items()
    } | {"blacklist": {"arquivo": blacklist.arquivo, "sha256": blacklist.sha256}}
    return Resumo(dia.isoformat(), entradas, numeros, avisos, gravador.arquivos)


def _localizar_entradas(ambiente: Ambiente, dia: date, opcoes: Opcoes) -> dict[str, Entrada]:
    raiz, limite = ambiente.batimento_entrada, ambiente.max_arquivo_bytes
    achadas = {
        # A confirmação vale só para a base da VIC, a única que chega sem data no nome.
        nome: exigir(
            localizar(raiz / nome, dia, limite, opcoes.confirmar_data and nome == "vic"), raiz / nome
        )
        for nome in ("vic", "max", "judicial")
    }
    acordos = localizar(raiz / "acordos", dia, limite)
    return achadas | ({"acordos": acordos} if acordos else {})


def _ler_blacklist(ambiente: Ambiente) -> RegrasLidas:
    lista = ListaExclusao(
        coluna_documento="CPFCNPJ_CLIENTE",
        pasta_lista=str((ambiente.batimento_entrada / "blacklist").resolve()),
        nome_lista="Blacklist_VIC*.xlsx",
        aba_lista="BLACKLIST",
        coluna_lista="CPF/CNPJ",
        coluna_regra="REGRA",
        valor_regra=SEM_BAIXA,
    )
    return ler_regras(lista, (PADRAO, SEM_BAIXA), ambiente)


def _conferir(
    decisao: Decisao, base: BaseMax, listas: Listas, opcoes: Opcoes, variacao: str
) -> tuple[list[str], frozenset[str]]:
    """Avisos e arquivos retidos (passos 21 e 23)."""
    avisos, retidos = [], set()
    if listas.acordos is None:
        avisos.append(
            "Falta a lista de clientes com acordo aberto, ou ela veio vazia (pasta acordos). A "
            "devolução não foi gerada; "
            f"há {decisao.candidatas_a_devolver} parcela(s) candidatas, antes de tirar baixas, acordos e "
            "judiciais."
        )
    if variacao:
        avisos.append(variacao)
    abertos = sum(t.aberto for t in (*base.titulos, *base.com_erro))
    devolver = len(decisao.devolucao) + len(decisao.devolucao_com_erro)
    for nome, rotulo, quantidade, autorizada in (
        ("inclusao", "inclusão", len(decisao.inclusao), opcoes.autorizar_inclusao),
        ("devolucao", "devolução", devolver, opcoes.autorizar_devolucao),
    ):
        if not quantidade or (quantidade <= abertos * LIMITE_SEM_AUTORIZACAO and not variacao):
            continue
        texto = f"A {rotulo} tem {quantidade} parcela(s), para {abertos} títulos abertos no MAX."
        if autorizada:
            avisos.append(f"{texto} Está fora do normal e foi gerada porque foi autorizada.")
        else:
            retidos.add(nome)
            motivo = "a base mudou demais de tamanho" if variacao else "passa de 5%"
            avisos.append(
                f"{texto} O arquivo não foi gerado porque {motivo}: confira as entradas antes de autorizar."
            )
    return avisos, frozenset(retidos)


def _gravar_da_base(
    gravador: Gravador, base: BaseVic, decisao: Decisao, listas: Listas, dia: date, incluir: bool
) -> tuple[int, int]:
    """Relê a base tratada uma vez e grava o que usa a linha inteira.

    Devolve a quantidade de contatos e a de baixas que não puderam sair por falta da data de pagamento.
    """
    chaves_incluir = decisao.inclusao if incluir else frozenset()
    clientes = {a.cpf for a in base.abertas if a.chave in chaves_incluir}
    primeiras: dict[str, list[str]] = {}
    incluidas: list[list[str]] = []
    pagas: list[list[str]] = []
    sem_data = 0
    dos_clientes: dict[str, list[list[str]]] = {}
    for linha in reler(gravador.caminho("vic_tratada", "vic_tratada")):
        chave, cpf = linha[V["CHAVE"]], linha[V["CPFCNPJ_LIMPO"]]
        if chave in base.repetidas:
            primeiras[chave] = linha
        if chave in chaves_incluir:
            incluidas.append(linha)
        if chave in decisao.baixa:
            if ler_data(linha[V["DT_BAIXA"]]) is None:
                sem_data += 1
            else:
                pagas.append(linha)
        if cpf in clientes:
            dos_clientes.setdefault(cpf, []).append(linha)

    gravador.gravar(
        "inconsistencias",
        "vic_inconsistencias",
        COLUNAS_VIC_INCONSISTENCIAS,
        linhas_vic_inconsistentes(base.inconsistencias, primeiras),
    )
    for subpasta, nome, colunas, linhas, montar in (
        ("inclusao", "Batimento_VIC", COLUNAS_INCLUSAO, incluidas, linha_inclusao),
        ("baixa", "Baixa_VIC", COLUNAS_BAIXA, pagas, linha_baixa),
    ):
        for sufixo, parte in _por_campanha(linhas, lambda v: v[V["CPFCNPJ_LIMPO"]], listas):
            gravador.gravar(subpasta, f"{nome}_{sufixo}", colunas, map(montar, parte))
    contatos = gravador.gravar(
        "contatos", "Enriquecimento_VIC", COLUNAS_CONTATOS, linhas_contatos(dos_clientes, dia)
    )
    return contatos, sem_data


def _gravar_devolucoes(
    gravador: Gravador, decisao: Decisao, listas: Listas, dia: date, devolver: bool
) -> None:
    def gravar(subpasta: str, nome: str, titulos: Iterable[Titulo]) -> None:
        gravador.gravar(subpasta, nome, COLUNAS_DEVOLUCAO, (linha_devolucao(t, dia) for t in titulos))

    if devolver:
        gravar("devolucao", f"Devolucao_VIC_{EXTRA}", decisao.devolucao)
        gravar("devolucao", f"Devolucao_VIC_{EXTRA}_inconsistencia_em_aberto", decisao.devolucao_com_erro)
    for nome, titulos in (
        ("Devolucao_Blacklist_VIC", decisao.blacklist_padrao),
        ("Devolucao_Blacklist_Sem_Baixa_VIC", decisao.blacklist_sem_baixa),
    ):
        for sufixo, parte in _por_campanha(titulos, lambda t: t.cpf, listas):
            gravar("blacklist", f"{nome}_{sufixo}", parte)


def _por_campanha(itens: list, cpf: Callable, listas: Listas) -> tuple[tuple[str, list], tuple[str, list]]:
    return (
        (EXTRA, [i for i in itens if cpf(i) not in listas.judiciais]),
        (JUDICIAL, [i for i in itens if cpf(i) in listas.judiciais]),
    )


def _numeros(vic: BaseVic, base: BaseMax, decisao: Decisao, listas: Listas) -> dict[str, int]:
    return {
        "vic_lidas": vic.lidas,
        "vic_tratadas": vic.tratadas,
        "vic_sem_baixa": vic.sem_baixa,
        "max_lidos": len(base.titulos) + len(base.com_erro),
        "max_tratados": len(base.titulos),
        "max_com_erro": len(base.com_erro),
        "clientes_judiciais": len(listas.judiciais),
        "clientes_com_acordo": len(listas.acordos or ()),
        "clientes_na_blacklist": len(listas.blacklist),
        "pode_cobrar": len(decisao.pode_cobrar),
        "inclusao": len(decisao.inclusao),
        "baixa": len(decisao.baixa),
        "candidatas_a_devolver": decisao.candidatas_a_devolver,
        "devolucao": len(decisao.devolucao),
        "devolucao_com_erro": len(decisao.devolucao_com_erro),
        "blacklist": len(decisao.blacklist_padrao) + len(decisao.blacklist_sem_baixa),
    }


def _comparar_com_o_anterior(saida: Path, dia: date, lidas: int) -> str:
    """De um dia para o outro a base muda menos de 1% (passo 3). Vazio se está normal."""
    anteriores = []
    for caminho in saida.glob(f"????-??-??/{NOME_RESUMO}"):
        with suppress(ValueError):
            if (outro := date.fromisoformat(caminho.parent.name)) < dia:
                anteriores.append((outro, caminho))
    if not anteriores:
        return ""
    outro, caminho = max(anteriores)
    try:
        antes = int(json.loads(caminho.read_text("utf-8"))["numeros"]["vic_lidas"])
    except (OSError, ValueError, KeyError, TypeError):
        return f"Não foi possível comparar o tamanho da base com o de {outro:%d/%m/%Y}."
    if abs(lidas - antes) <= antes * VARIACAO_NORMAL_DA_BASE:
        return ""
    return (
        f"A base da VIC tem {lidas} parcelas e a de {outro:%d/%m/%Y} tinha {antes}. O normal é mudar menos "
        "de 1%: confira antes de importar."
    )
