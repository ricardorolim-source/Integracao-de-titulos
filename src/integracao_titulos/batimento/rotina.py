"""Executa o batimento de um dia: lê a pasta de entrada, aplica as regras e grava a pasta de saída."""

import json
import logging
import os
import shutil
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager, nullcontext, suppress
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime
from pathlib import Path

from ..ambiente import Ambiente
from ..configuracao import ListaExclusao
from ..erros import ErroOperacao
from ..listas import RegrasLidas, ler_regras
from ..manutencao import exigir_pasta_permitida, normalizar
from .campos import data_do_nome
from .colunas import COLUNAS_BASE, COLUNAS_MAX, COLUNAS_VIC_TRATADA, M, V
from .entradas import (
    Entrada,
    com_outro_nome,
    exigir,
    ler_linhas,
    ler_listas,
    ler_partes,
    listar_nomes,
    localizar,
    resumo_sha256,
)
from .parametros import TODOS_OS_CSV, RegrasBatimento, textos_que_servem
from .parametros_base import COMPLEMENTO
from .parametros_saida import EXTRA, FAIXA, JUDICIAL
from .preparo import Completar, Preparo, filtro_da_base
from .regras import Decisao, Listas, decidir, separar
from .saidas import (
    COLUNAS_MAX_INCONSISTENCIAS,
    COLUNAS_VIC_INCONSISTENCIAS,
    Arquivo,
    Gravador,
    linhas_contatos,
    linhas_max_inconsistentes,
    linhas_vic_inconsistentes,
    montador_da_base,
    montador_da_devolucao,
)
from .tratamento import (
    BaseMax,
    BaseVic,
    tratar_max,
    tratar_vic,
)
from .valores import ler_data, maiusculas

log = logging.getLogger(__name__)
NOME_RESUMO = "resumo.json"
PREFIXO_PARCIAL = ".parcial_"
HORAS_ATE_LIMPAR = 24
ETAPAS = {
    "inclusao": "inclusão",
    "contatos": "contatos",
    "baixa": "baixa",
    "devolucao": "devolução",
    "usar_blacklist": "blacklist",
    "devolver_blacklist": "devolução da blacklist",
}


@dataclass(frozen=True)
class Opcoes:
    confirmar_data: bool = False  # aceita a base do cliente sem data no nome e gravada em outro dia
    autorizar_inclusao: bool = False  # grava a inclusão mesmo com uma quantidade fora do normal
    autorizar_devolucao: bool = False  # o mesmo para a devolução
    refazer: bool = False  # guarda a pasta do dia com outro nome e gera de novo
    permitir_reimportacao: bool = False  # refaz mesmo o que já foi baixado ou importado


@dataclass(frozen=True)
class Resumo:
    """Só quantidades, nomes de arquivo e avisos: não tem dado pessoal."""

    dia: str
    entradas: dict[str, dict[str, str]]
    numeros: dict[str, int]
    avisos: list[str]
    arquivos: list[Arquivo] = field(default_factory=list)
    versao_regras: int | None = None
    desligadas: list[str] = field(default_factory=list)  # etapas que o cliente não usa

    def em_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)


def pasta_do_dia(ambiente: Ambiente, dia: date) -> Path:
    return ambiente.batimento_entrada / dia.isoformat()


def na_pasta_do_cliente(ambiente: Ambiente, pasta: str) -> Ambiente:
    """O ambiente do cliente com a pasta de entrada das regras; vazia, continua a do código dele.

    Só vale uma pasta do próprio cliente ou liberada no servidor.
    """
    if not pasta:
        return ambiente
    escolhida, propria = normalizar(pasta), normalizar(str(ambiente.batimento_entrada))
    if not escolhida.is_relative_to(propria):
        if escolhida.is_relative_to(propria.parent):
            raise ErroOperacao(
                "PASTA_DE_OUTRO_CLIENTE",
                f"Dentro de {propria.parent}, este cliente só pode usar a pasta {propria.name}.",
            )
        exigir_pasta_permitida([pasta], ambiente)
        try:
            existe = escolhida.is_dir()
        except OSError:  # rede fora do ar ou acesso negado
            existe = False
        if not existe:  # criá-la esconderia um erro de digitação
            raise ErroOperacao("PASTA_INACESSIVEL", "A pasta do cliente não existe ou não está acessível.")
    return ambiente.model_copy(update={"batimento_entrada": Path(pasta)})


def criar_pastas_entrada(ambiente: Ambiente, dia: date, regras: RegrasBatimento) -> Path:
    ambiente = na_pasta_do_cliente(ambiente, regras.arquivos.pasta_cliente)
    raiz = pasta_do_dia(ambiente, dia)
    for nome in regras.pastas_entrada:
        (raiz / nome).mkdir(parents=True, exist_ok=True)
    return raiz


def executar_batimento(
    ambiente: Ambiente,
    dia: date,
    regras: RegrasBatimento,
    opcoes: Opcoes = Opcoes(),
    avisar: Callable[[str], None] = log.info,
    versao_regras: int | None = None,
    trocando: Callable[[Resumo], AbstractContextManager[object]] = nullcontext,
) -> Resumo:
    """`ambiente` precisa ser o do cliente (`Ambiente.do_cliente`).

    `trocando` envolve a troca da pasta do dia e falha se o resultado anterior já foi entregue: alguém pode
    ter baixado os arquivos enquanto o dia era refeito.
    """
    if dia > date.today():
        raise ErroOperacao("DIA_FUTURO", "O dia do batimento não pode ser futuro.")
    ambiente = na_pasta_do_cliente(ambiente, regras.arquivos.pasta_cliente)
    saida = ambiente.batimento_saida
    destino = saida / dia.isoformat()
    if destino.exists() and not opcoes.refazer:
        raise ErroOperacao(
            "BATIMENTO_JA_FEITO",
            f"O batimento de {dia:%d/%m/%Y} já existe. Para gerar de novo, marque a opção de refazer.",
        )
    parcial = saida / f"{PREFIXO_PARCIAL}{uuid.uuid4().hex}"
    try:
        criar_pastas_entrada(ambiente, dia, regras)
        parcial.mkdir(parents=True)
        _limpar_interrompidos(saida, parcial)
        resumo = replace(_gerar(ambiente, dia, regras, opcoes, parcial, avisar), versao_regras=versao_regras)
        (parcial / NOME_RESUMO).write_text(resumo.em_json(), encoding="utf-8")
        with trocando(resumo):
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
    ambiente: Ambiente,
    dia: date,
    regras: RegrasBatimento,
    opcoes: Opcoes,
    pasta: Path,
    avisar: Callable[[str], None],
) -> Resumo:
    nome_base, das_listas = regras.base.pasta_base, regras.listas
    avisar("Conferindo os arquivos de entrada.")
    achadas = _localizar_entradas(ambiente, dia, opcoes, regras)
    blacklist, dias_da_blacklist = (
        _ler_blacklist(ambiente, dia, regras) if regras.etapas.usar_blacklist else (None, 0)
    )
    acordos = (
        ler_listas(achadas["acordos"], das_listas, das_listas.acordos_vazia == "aceitar")
        if "acordos" in achadas
        else None
    )
    if das_listas.acordos_vazia == "nao_devolver":
        acordos = acordos or None  # pode ser relatório que falhou: liberaria a devolução de quem está pagando
    padrao, sem_baixa = separar(
        blacklist.documentos[das_listas.regra_padrao] if blacklist else frozenset(),
        blacklist.documentos[das_listas.regra_sem_baixa] if blacklist else frozenset(),
        regras.blacklist.prioridade_blacklist,
    )
    aceita_vazia = das_listas.judicial_vazia == "aceitar"
    listas = Listas(
        padrao=padrao,
        sem_baixa=sem_baixa,
        judiciais=ler_listas(achadas["judicial"], das_listas, aceita_vazia)
        if "judicial" in achadas
        else frozenset(),
        acordos=acordos,
    )
    if "judicial" in achadas and not listas.judiciais and not aceita_vazia:
        raise ErroOperacao(
            "JUDICIAL_VAZIA", "A lista de clientes judiciais está vazia: todos virariam extra."
        )

    gravador = Gravador(pasta, dia, regras)
    avisar("Tratando os títulos do MAX.")
    repetidas: list[str] = []
    linhas_max = ler_partes(
        achadas["max"],
        regras.max,
        {c: regras.max.colunas_max.get(c, "") for c in COLUNAS_MAX},
        lambda linha: (linha[M["PARCELA"]].strip(), maiusculas(linha[M["STATUS_TITULO"]])),
        repetidas,
        regras.arquivos.repeticao_entre_partes,
    )
    with _dizer_a_ordem(achadas["max"]):
        base_max = tratar_max(linhas_max, regras)
    gravador.gravar("max_tratada", COLUNAS_MAX, (t.linha for t in base_max.titulos), True)
    gravador.gravar(
        "max_inconsistencias",
        COLUNAS_MAX_INCONSISTENCIAS,
        linhas_max_inconsistentes(base_max, dia, regras),
    )

    avisar("Tratando a base do cliente. É a etapa mais demorada.")
    base_vic = BaseVic()
    preparo = Preparo(regras, ler_complemento(achadas, regras))

    fica = filtro_da_base(regras)

    def chave_da_base(linha: list[str]) -> tuple[str, str]:
        if not fica(linha):
            return "", ""  # o tratamento vai tirá-la: não é repetição
        convertidas = regras.chave.convertidas(linha, regras.base.formato_data, regras.base.formato_valor)
        chave, completa = regras.chave.montar(linha, convertidas)
        return chave if completa else "", maiusculas(linha[V["STATUS_TITULO"]])

    linhas_vic = ler_partes(
        achadas[nome_base],
        regras.base,
        {c: regras.base.colunas_base.get(c, "") for c in COLUNAS_BASE},
        chave_da_base,
        repetidas,
        regras.arquivos.repeticao_entre_partes,
        preparo,
    )
    with _dizer_a_ordem(achadas[nome_base]):
        gravador.gravar(
            "base_tratada",
            COLUNAS_VIC_TRATADA,
            tratar_vic(linhas_vic, listas.sem_baixa, dia, base_vic, regras),
        )

    if da_base_e_do_max := preparo.judiciais | _judiciais_do_max(base_max, regras):
        listas = replace(listas, judiciais=listas.judiciais | da_base_e_do_max)
    sem_judicial = regras.etapas.usar_judicial and not listas.judiciais
    avisar("Comparando a base do cliente com o MAX.")
    decisao = decidir(base_vic.abertas, base_vic.pagas, base_max, listas, dia, regras, base_vic.com_erro)
    variacao = _comparar_com_o_anterior(
        ambiente.batimento_saida, dia, base_vic.lidas, regras.limites.variacao_da_base
    )
    avisos, retidos = _conferir(decisao, base_max, listas, opcoes, variacao, regras)
    avisar("Gravando os arquivos de importação.")
    contatos, sem_data = _gravar_da_base(
        gravador, base_vic, decisao, listas, dia, regras, incluir="inclusao" not in retidos
    )
    _gravar_devolucoes(gravador, decisao, listas, dia, regras, devolver="devolucao" not in retidos)

    numeros = _numeros(base_vic, base_max, decisao, listas) | {"contatos": contatos}
    desligados = [n for n in ("inclusao", "baixa", "devolucao") if not getattr(regras.etapas, n)]
    numeros |= dict.fromkeys(desligados, 0)
    if "devolucao" in desligados:
        numeros["devolucao_com_erro"] = 0
    if dias_da_blacklist > regras.blacklist.dias_blacklist:
        avisos.append(
            f"A blacklist usada foi recebida há {dias_da_blacklist} dias. Confira se não falta uma mais nova."
        )
    if blacklist and blacklist.duvidosas:
        avisos.append(
            "Blacklist: CPF/CNPJ com dígito verificador errado nas linhas "
            f"{', '.join(map(str, blacklist.duvidosas))}. Corrija, ou o cliente certo pode ser cobrado."
        )
    if blacklist and not any(blacklist.documentos.values()):
        avisos.append(
            "A planilha da blacklist não tem nenhum cliente, e as regras aceitam. Confira se é isso."
        )
    if sem_judicial and not regras.listas.judicial_em_arquivo:
        avisos.append(
            "Nenhum cliente judicial foi achado na base nem no MAX. Confira as regras dos judiciais."
        )
    avisos += _avisos_do_preparo(preparo) + _avisos_das_bases(base_vic, base_max)
    if base_vic.sem_aging:
        avisos.append(
            f"{base_vic.sem_aging} parcela(s) em aberto sem data válida em {regras.cobranca.aging_desde}, de "
            "onde conta o aging. Elas não entram na inclusão nem na devolução comum: veja as inconsistências."
        )
    if base_vic.aging_pelo_vencimento:
        avisos.append(
            f"{base_vic.aging_pelo_vencimento} parcela(s) em aberto sem data válida em "
            f"{regras.cobranca.aging_desde} tiveram o aging contado do vencimento, como mandam as regras."
        )
    if regras.etapas.devolucao:
        avisos += _avisos_dos_segurados(decisao.seguradas, decisao.linhas_sem_titulo)
    if sem_data:
        avisos.append(
            f"{sem_data} baixa(s) sem data de pagamento válida ficaram fora do arquivo. Pergunte ao cliente."
        )
    de_outro_dia = [e for e in achadas[nome_base] if e.data_no_nome is None and e.data_do_arquivo != dia]
    if de_outro_dia and not opcoes.confirmar_data:
        gravada = min(e.data_do_arquivo for e in de_outro_dia)
        avisos.append(
            f"A base do cliente foi gravada em {gravada:%d/%m/%Y}, e não no dia do batimento. As regras a "
            "aceitam: confira se é a certa antes de importar."
        )
    if opcoes.confirmar_data:
        gravada = min(e.data_do_arquivo for e in achadas[nome_base])
        avisos.append(
            f"A data da base do cliente foi confirmada por quem pediu (gravada em {gravada:%d/%m/%Y})."
        )
    avisos += repetidas
    raiz = pasta_do_dia(ambiente, dia)
    for nome, partes in achadas.items():
        da_pasta = regras.pasta_de(nome)
        if len(partes) > 1 and regras.nomes_aceitos(nome) == TODOS_OS_CSV:
            avisos.append(
                f"Pasta {da_pasta}: foram juntados {listar_nomes([p.nome for p in partes])}. Se é isso, diga "
                "os nomes dos arquivos nas regras."
            )
        if outros := com_outro_nome(raiz / da_pasta, regras.nomes_aceitos(nome), regras.formato_de(nome)):
            avisos.append(
                f"Pasta {da_pasta}: {listar_nomes(outros)} não foi usado, porque o nome não está nas regras."
            )
    entradas = {
        nome if posicao == 1 else f"{nome} ({posicao})": {
            "arquivo": e.nome,
            "sha256": resumo_sha256(e.caminho),
        }
        for nome, partes in achadas.items()
        for posicao, e in enumerate(partes, start=1)
    }
    if blacklist:
        entradas |= {"blacklist": {"arquivo": blacklist.arquivo, "sha256": blacklist.sha256}}
    desligadas = [rotulo for etapa, rotulo in ETAPAS.items() if not getattr(regras.etapas, etapa)]
    return Resumo(dia.isoformat(), entradas, numeros, avisos, gravador.arquivos, desligadas=desligadas)


def ler_complemento(achadas: Mapping[str, list[Entrada]], regras: RegrasBatimento) -> Completar | None:
    partes = regras.complemento
    if not partes.usar_complemento:
        return None
    layout = partes.layout(regras.base)
    colunas = {**partes.ligacao_complemento, **partes.colunas_complemento}

    def linhas() -> Iterator[list[str]]:
        for entrada in achadas[COMPLEMENTO if regras.complemento_na_pasta else regras.base.pasta_base]:
            lidas = ler_linhas(entrada, layout, colunas)
            next(lidas)
            yield from lidas

    return Completar.ler(linhas(), regras)


def _judiciais_do_max(base: BaseMax, regras: RegrasBatimento) -> set[str]:
    """Quem já tem título numa campanha judicial."""
    e_judicial = textos_que_servem(regras.listas.campanhas_judiciais if regras.etapas.usar_judicial else ())
    return {t.cpf for t in (*base.titulos, *base.com_erro) if e_judicial(maiusculas(t.linha[M["CAMPANHA"]]))}


def _avisos_do_preparo(preparo: Preparo) -> list[str]:
    textos = {
        "sem_complemento": "{} linha(s) da base não foram achadas na planilha que a completa.",
        "documentos_completados": "{} CPF/CNPJ da base vieram sem os zeros da frente e foram completados.",
    }
    return [texto.format(preparo.numeros[nome]) for nome, texto in textos.items() if preparo.numeros[nome]]


def _avisos_dos_segurados(seguradas: int, linhas_sem_titulo: int) -> list[str]:
    avisos = []
    if seguradas:
        avisos.append(
            f"{seguradas} título(s) deixaram de ser devolvidos, porque a linha da base que pode ser deles "
            "veio com erro. Veja as inconsistências e peça a correção ao cliente."
        )
    if linhas_sem_titulo:
        avisos.append(
            f"{linhas_sem_titulo} linha(s) da base com a chave incompleta não foram ligadas a nenhum título "
            "do MAX. Se houver um título delas, ele pode ser devolvido: confira nas inconsistências."
        )
    return avisos


def _avisos_das_bases(vic: BaseVic, base_max: BaseMax) -> list[str]:
    avisos = []
    if base_max.copias:
        avisos.append(
            f"A lista do MAX tem {base_max.copias} linha(s) idênticas a outra. Elas foram descartadas."
        )
    if base_max.ignorados:
        avisos.append(
            f"{base_max.ignorados} título(s) do MAX, de acordo ou em outra situação, foram ignorados, como "
            "mandam as regras."
        )
    if vic.fora_do_filtro:
        avisos.append(f"{vic.fora_do_filtro} linha(s) da base ficaram de fora pelo filtro das regras.")
    if vic.linhas_recusadas:
        avisos.append(
            f"{vic.linhas_recusadas} linha(s) da base com documento ou valor inválido foram retiradas, como "
            "mandam as regras. Veja as inconsistências."
        )
    if vic.datas_retiradas:
        avisos.append(
            f"{vic.datas_retiradas} linha(s) da base com vencimento inválido foram retiradas, como mandam as "
            "regras. Veja as inconsistências e peça a correção ao cliente."
        )
    if vic.sem_baixa_sem_zeros:
        avisos.append(
            f"{vic.sem_baixa_sem_zeros} linha(s) da base têm CPF/CNPJ sem os zeros da frente, de cliente da "
            "blacklist sem baixa. Elas foram tratadas como dele."
        )
    if vic.parecem_sem_baixa:
        avisos.append(
            f"{vic.parecem_sem_baixa} linha(s) da base têm CPF/CNPJ que, com os zeros da frente, é de "
            "cliente da blacklist sem baixa. As regras mandam não completar: confira antes de importar."
        )
    if vic.sem_empreendimento:
        avisos.append(
            f"{vic.sem_empreendimento.total()} parcela(s) em aberto na base são de empresa sem "
            "empreendimento nas regras, e usam o nome da empresa: "
            f"{listar_nomes(sorted(vic.sem_empreendimento))}."
        )
    return avisos


@contextmanager
def _dizer_a_ordem(partes: list[Entrada]) -> Iterator[None]:
    """Com vários arquivos, o número do registro de um erro conta todos: diz em que ordem."""
    try:
        yield
    except ErroOperacao as erro:
        if len(partes) == 1 or erro.codigo.startswith("ENTRADA_"):
            raise
        nomes = listar_nomes([p.nome for p in partes])
        raise ErroOperacao(
            erro.codigo, f"{erro.mensagem} Os registros são contados em sequência em: {nomes}."
        ) from None


def _localizar_entradas(
    ambiente: Ambiente, dia: date, opcoes: Opcoes, regras: RegrasBatimento
) -> dict[str, list[Entrada]]:
    raiz, limite = pasta_do_dia(ambiente, dia), ambiente.max_arquivo_bytes
    base = regras.base.pasta_base
    obrigatorias = [p for p in regras.entradas_usadas if p not in ("acordos", "blacklist")]
    formato = regras.arquivos.data_nos_arquivos

    def achar(nome: str, confirmar: bool = False) -> list[Entrada]:
        pasta = raiz / regras.pasta_de(nome)
        return localizar(
            pasta,
            dia,
            limite,
            confirmar,
            regras.nomes_aceitos(nome),
            formato,
            regras.formato_de(nome),
            ambiente.limites.xlsx_descompactado,
        )

    # A confirmação vale só para a base do cliente, a única que pode chegar sem data no nome.
    base_de_outro_dia = opcoes.confirmar_data or not regras.arquivos.exigir_dia_da_base
    achadas = {
        nome: exigir(
            achar(nome, base_de_outro_dia and nome in (base, COMPLEMENTO)),
            raiz / regras.pasta_de(nome),
            regras.nomes_aceitos(nome),
        )
        for nome in obrigatorias
    }
    acordos = achar("acordos") if regras.usa_acordos else []
    return achadas | ({"acordos": acordos} if acordos else {})


def _ler_blacklist(ambiente: Ambiente, dia: date, regras: RegrasBatimento) -> tuple[RegrasLidas, int]:
    """Sem planilha nova na pasta do dia, vale a do dia anterior mais próximo, se as regras deixarem.

    Devolve também há quantos dias ela foi recebida.
    """
    listas, uso, nome_da_pasta = regras.listas, regras.blacklist, regras.pasta_de("blacklist")
    do_dia = pasta_do_dia(ambiente, dia) / nome_da_pasta
    desconhecida = {"padrao": listas.regra_padrao, "sem_baixa": listas.regra_sem_baixa}
    lista = ListaExclusao(
        coluna_documento=listas.colunas_documento[0],
        pasta_lista=str(do_dia.resolve()),
        nome_lista=listas.planilha_blacklist,
        aba_lista=listas.aba_blacklist,
        coluna_lista=listas.coluna_blacklist,
        coluna_regra=listas.coluna_regra_blacklist,
        valor_regra=listas.regra_sem_baixa,
    )
    for anterior, raiz in dias_com_entrada(ambiente, dia):
        if anterior != dia and not uso.blacklist_anterior:
            break
        pasta = raiz / nome_da_pasta
        nomes = [p.name for p in pasta.iterdir() if not p.name.startswith("~$")] if pasta.is_dir() else []
        if not nomes:
            continue
        if not any(map(lista.aceita_nome, nomes)):
            # Seguir para uma mais antiga cobraria quem acabou de entrar na blacklist.
            raise ErroOperacao(
                "LISTA_AUSENTE",
                f"Há arquivo em {pasta.resolve()}, mas nenhum com o nome '{listas.planilha_blacklist}'. "
                "Corrija o nome ou retire o arquivo.",
            )
        lida = ler_regras(
            lista.model_copy(update={"pasta_lista": str(pasta.resolve())}),
            (listas.regra_padrao, listas.regra_sem_baixa),
            ambiente,
            desconhecida.get(uso.regra_desconhecida),
            lambda nome: data_do_nome(nome, uso.data_na_blacklist),
            desconhecida.get(uso.regra_vazia),
            uso.blacklist_vazia == "aceitar",
        )
        if anterior == dia:
            return lida, 0
        return replace(lida, arquivo=f"{lida.arquivo} (da pasta {anterior.isoformat()})"), (
            dia - anterior
        ).days
    raise ErroOperacao(
        "LISTA_AUSENTE",
        f"Falta a planilha '{listas.planilha_blacklist}'. Coloque-a em {do_dia.resolve()}.",
    )


def dias_com_entrada(ambiente: Ambiente, ate: date) -> list[tuple[date, Path]]:
    """As pastas de dias, da mais nova para a mais antiga, sem passar de `ate`."""
    if not ambiente.batimento_entrada.is_dir():
        return []
    dias = []
    for pasta in ambiente.batimento_entrada.iterdir():
        with suppress(ValueError):
            dia = date.fromisoformat(pasta.name)
            if dia <= ate and dia.isoformat() == pasta.name:
                dias.append((dia, pasta))
    return sorted(dias, reverse=True)


def _porcento(numero: float) -> str:
    return f"{numero:g}%".replace(".", ",")


def _conferir(
    decisao: Decisao,
    base: BaseMax,
    listas: Listas,
    opcoes: Opcoes,
    variacao: str,
    regras: RegrasBatimento,
) -> tuple[list[str], frozenset[str]]:
    """Avisos e arquivos retidos (passos 21 e 23)."""
    avisos, etapas, limite = [], regras.etapas, regras.limites.limite_sem_autorizacao
    retidos = {nome for nome in ("inclusao", "devolucao") if not getattr(etapas, nome)}
    sem_acordos = regras.usa_acordos and listas.acordos is None
    if sem_acordos and etapas.inclusao and etapas.acordo_impede_inclusao:
        retidos.add("inclusao")
        avisos.append(
            "Falta a lista de clientes com acordo aberto, ou ela veio vazia (pasta acordos). A inclusão não "
            f"foi gerada, para não cobrar de novo quem está pagando; há {len(decisao.inclusao)} parcela(s)."
        )
    if sem_acordos and etapas.devolucao and etapas.acordo_impede_devolucao:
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
        if nome in retidos:
            continue
        if not quantidade or (quantidade <= abertos * limite / 100 and not variacao):
            continue
        texto = f"A {rotulo} tem {quantidade} parcela(s), para {abertos} títulos abertos no MAX."
        if autorizada:
            avisos.append(f"{texto} Está fora do normal e foi gerada porque foi autorizada.")
        else:
            retidos.add(nome)
            motivo = "a base mudou demais de tamanho" if variacao else f"passa de {_porcento(limite)}"
            avisos.append(
                f"{texto} O arquivo não foi gerado porque {motivo}: confira as entradas antes de autorizar."
            )
    return avisos, frozenset(retidos)


def _gravar_da_base(
    gravador: Gravador,
    base: BaseVic,
    decisao: Decisao,
    listas: Listas,
    dia: date,
    regras: RegrasBatimento,
    incluir: bool,
) -> tuple[int, int]:
    """Relê a base tratada uma vez e grava o que usa a linha inteira.

    Devolve a quantidade de contatos e a de baixas que não puderam sair por falta da data de pagamento.
    """
    exige_data = regras.conteudo.baixa_sem_data == "reter"
    chaves_incluir = decisao.inclusao if incluir else frozenset()
    chaves_baixar = decisao.baixa if regras.etapas.baixa else frozenset()
    clientes = {a.cpf for a in base.abertas if a.chave in chaves_incluir}
    primeiras: dict[str, list[str]] = {}
    incluidas: list[list[str]] = []
    pagas: list[list[str]] = []
    sem_data = 0
    dos_clientes: dict[str, list[list[str]]] = {}
    for linha in gravador.reler("base_tratada"):
        chave, cpf = linha[V["CHAVE"]], linha[V["CPFCNPJ_LIMPO"]]
        if chave in base.repetidas:
            primeiras[chave] = linha
        if chave in chaves_incluir:
            incluidas.append(linha)
        if chave in chaves_baixar:
            if exige_data and ler_data(linha[V["DT_BAIXA"]], regras.base.formato_data) is None:
                sem_data += 1
            else:
                pagas.append(linha)
        if cpf in clientes:
            dos_clientes.setdefault(cpf, []).append(linha)

    gravador.gravar(
        "base_inconsistencias",
        COLUNAS_VIC_INCONSISTENCIAS,
        linhas_vic_inconsistentes(base.inconsistencias, primeiras, regras),
    )
    for tipo, colunas, linhas in (
        ("inclusao", regras.conteudo.colunas_inclusao, incluidas),
        ("baixa", regras.conteudo.colunas_baixa, pagas),
    ):
        montar = montador_da_base(tipo, dia, regras)
        partes = _por_campanha(linhas, lambda v: v[V["CPFCNPJ_LIMPO"]], listas, regras)
        if tipo == "inclusao" and regras.cobranca.faixas_aging:
            partes = _por_faixa(partes, decisao.faixas, regras)
        for campanha, parte in partes:
            gravador.gravar(tipo, colunas, map(montar, parte), campanha=campanha)
    if not regras.etapas.contatos:
        return 0, sem_data
    contatos = gravador.gravar(
        "contatos",
        regras.conteudo.colunas_contatos,
        linhas_contatos(dos_clientes, dia, regras),
    )
    return contatos, sem_data


def _gravar_devolucoes(
    gravador: Gravador,
    decisao: Decisao,
    listas: Listas,
    dia: date,
    regras: RegrasBatimento,
    devolver: bool,
) -> None:
    montar, colunas = montador_da_devolucao(dia, regras), regras.conteudo.colunas_devolucao
    grupos = [
        ("blacklist_padrao", decisao.blacklist_padrao),
        ("blacklist_sem_baixa", decisao.blacklist_sem_baixa),
    ]
    if devolver:
        grupos = [
            ("devolucao", decisao.devolucao),
            ("devolucao_com_erro", decisao.devolucao_com_erro),
            *grupos,
        ]
    for tipo, titulos in grupos:
        for campanha, parte in _por_campanha(titulos, lambda t: t.cpf, listas, regras):
            gravador.gravar(tipo, colunas, (montar(t.linha) for t in parte), campanha=campanha)


def _por_campanha(
    itens: list, cpf: Callable, listas: Listas, regras: RegrasBatimento
) -> tuple[tuple[str, list], ...]:
    if not regras.gerados.separar_judicial:
        return ((EXTRA, itens),)
    return (
        (EXTRA, [i for i in itens if cpf(i) not in listas.judiciais]),
        (JUDICIAL, [i for i in itens if cpf(i) in listas.judiciais]),
    )


def _por_faixa(
    partes: tuple[tuple[str, list], ...], faixas: Mapping[str, str], regras: RegrasBatimento
) -> tuple[tuple[str, list], ...]:
    """Divide pelas campanhas do aging a parte que não é a dos clientes judiciais."""
    return tuple(
        (FAIXA + nome, [linha for linha in linhas if faixas[linha[V["CHAVE"]]] == nome])
        for campanha, linhas in partes
        if campanha == EXTRA
        for nome in regras.cobranca.faixas_aging.values()
    ) + tuple(parte for parte in partes if parte[0] != EXTRA)


def _numeros(vic: BaseVic, base: BaseMax, decisao: Decisao, listas: Listas) -> dict[str, int]:
    return {
        "vic_lidas": vic.lidas,
        "vic_tratadas": vic.tratadas,
        "vic_sem_baixa": vic.sem_baixa,
        "max_lidos": len(base.titulos) + len(base.com_erro) + base.copias + base.ignorados,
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


def _comparar_com_o_anterior(saida: Path, dia: date, lidas: int, normal: float) -> str:
    """De um dia para o outro a base muda pouco (passo 3). Vazio se está normal."""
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
    if abs(lidas - antes) <= antes * normal / 100:
        return ""
    return (
        f"A base do cliente tem {lidas} parcelas e a de {outro:%d/%m/%Y} tinha {antes}. O normal é mudar "
        f"menos de {_porcento(normal)}: confira antes de importar."
    )
