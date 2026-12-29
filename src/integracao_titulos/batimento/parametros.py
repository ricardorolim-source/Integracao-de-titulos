"""Regras do batimento de um cliente: layout da entrada, listas, prazos, etapas e saída.

Tudo aqui é valor. Uma regra com lógica diferente precisa ser programada antes de virar opção.
"""

import csv
import re
from datetime import date
from fnmatch import fnmatchcase
from functools import cached_property
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator, model_validator

from ..motor.regras import Modelo
from .campos import DataNoNome, DelimitadorComum, NomeCurto, Texto, da_base, exigir_conhecidas, sem_repetir
from .colunas import COLUNAS_BASE, COLUNAS_MAX, COLUNAS_VIC
from .parametros_dados import LinhasComProblema, TitulosMax, UsoDaBlacklist
from .parametros_saida import ArquivosGerados, ConteudoGerado
from .valores import FormatoData, FormatoValor, maiusculas, sem_acento, tipo_parcela

Colunas = dict[str, Texto]
PASTAS_FIXAS = ("max", "judicial", "acordos", "blacklist")
PASTAS_DE_SAIDA = ("inclusao", "baixa", "devolucao", "contatos", "inconsistencias")
VENCIMENTO = "VENCIMENTO"
TODOS_OS_CSV = ("*.csv", "*.zip")
OBRIGATORIAS_BASE = (
    "CPFCNPJ_CLIENTE",
    "NOME_RAZAO_SOCIAL",
    "PARCELA",
    "VENCIMENTO",
    "VALOR",
    "STATUS_TITULO",
)
# Sem elas na base, o arquivo que as usa sairia com um valor ou uma data em branco.
SEM_ELAS_FALTA_VALOR = ("VALOR ORIGINAL", "RECEBIDO", "DT_BAIXA")
OBRIGATORIAS_MAX = (
    "CPFCNPJ_CLIENTE",
    "NOME_RAZAO_SOCIAL",
    "PARCELA",
    "VENCIMENTO",
    "VALOR",
    "STATUS_TITULO",
    "TIPO_PARCELA",
)


def _exigir_colunas(colunas: Colunas, possiveis: tuple[str, ...], obrigatorias: tuple[str, ...]) -> Colunas:
    exigir_conhecidas(colunas, possiveis)
    if faltando := [c for c in obrigatorias if c not in colunas]:
        raise ValueError(f"falta dizer qual coluna do arquivo é {', '.join(faltando)}")
    return colunas


def aceita_nome(nome: str, mascaras: tuple[str, ...]) -> bool:
    """Só * e ? são coringas: colchetes valem como texto. Maiúsculas não importam."""
    return any(fnmatchcase(nome.casefold(), m.casefold().replace("[", "[[]")) for m in mascaras)


Nomes = Annotated[tuple[Texto, ...], Field(min_length=1, max_length=20)]


class ArquivosEntrada(Modelo):
    """Onde ficam e como se chamam os arquivos recebidos.

    Os valores iniciais são o comportamento das versões publicadas antes destes parâmetros.
    """

    pasta_cliente: str = Field(default="", max_length=400)  # vazia: a do código do cliente, em input
    arquivos_base: Nomes = TODOS_OS_CSV
    arquivos_max: Nomes = TODOS_OS_CSV
    arquivos_judicial: Nomes = TODOS_OS_CSV
    arquivos_acordos: Nomes = TODOS_OS_CSV
    pastas: dict[str, NomeCurto] = {p: p for p in PASTAS_FIXAS}
    data_nos_arquivos: Literal[DataNoNome, "nenhuma_data"] = "dd_mm_aa"
    exigir_dia_da_base: bool = True
    repeticao_entre_partes: float = Field(default=1, ge=0, le=100)

    @field_validator("pastas")
    @classmethod
    def _pastas(cls, pastas: dict[str, str]) -> dict[str, str]:
        if set(pastas) != set(PASTAS_FIXAS):
            raise ValueError(f"precisa ter uma linha para cada uma: {', '.join(PASTAS_FIXAS)}")
        sem_repetir(tuple(p.casefold() for p in pastas.values()))
        return {p: pastas[p] for p in PASTAS_FIXAS}

    @field_validator("pasta_cliente")
    @classmethod
    def _pasta(cls, pasta: str) -> str:
        pasta = pasta.strip().strip('"').strip()
        if not pasta:
            return ""
        # Uma pasta relativa seria outra no agendador, que pode rodar em outro lugar.
        if not Path(pasta).is_absolute():
            raise ValueError("informe o caminho completo da pasta, com a unidade")
        try:
            date.fromisoformat(Path(pasta).name)
        except ValueError:
            return pasta
        raise ValueError("informe a pasta do cliente, sem a do dia: o sistema acrescenta a data")

    @field_validator("arquivos_base", "arquivos_max", "arquivos_judicial", "arquivos_acordos")
    @classmethod
    def _nomes(cls, nomes: tuple[str, ...]) -> tuple[str, ...]:
        for nome in nomes:
            if re.search(r'[\\/:"<>|]', nome) or not nome.casefold().endswith((".csv", ".zip", "*")):
                raise ValueError("use só o nome do arquivo, terminado em .csv, .zip ou *")
        return sem_repetir(nomes)


class ArquivoCsv(Modelo):
    delimitador: str = Field(min_length=1, max_length=1, pattern=r'^[^"\r\n]$')
    codificacao: Literal["utf-8", "cp1252", "latin-1"]
    formato_data: FormatoData
    formato_valor: FormatoValor
    aceitar_outras_colunas: bool = False


class ArquivoBase(ArquivoCsv):
    pasta_base: str = Field(pattern=r"^[a-z0-9][a-z0-9_]{0,29}$")
    colunas_base: Colunas
    colunas_maiusculas: tuple[Texto, ...] = (
        "NOME_RAZAO_SOCIAL",
        "ENDERECO",
        "NUMERO",
        "BAIRRO",
        "CIDADE",
        "COLIGADA",
    )

    @field_validator("colunas_maiusculas")
    @classmethod
    def _maiusculas(cls, colunas: tuple[str, ...]) -> tuple[str, ...]:
        return da_base(colunas)

    @field_validator("pasta_base")
    @classmethod
    def _livre(cls, pasta: str) -> str:
        if pasta in (*PASTAS_FIXAS, *PASTAS_DE_SAIDA):
            raise ValueError("este nome já é de outra pasta do batimento")
        return pasta

    @field_validator("colunas_base")
    @classmethod
    def _conhecidas(cls, colunas: Colunas) -> Colunas:
        return _exigir_colunas(colunas, COLUNAS_BASE, OBRIGATORIAS_BASE)


class ArquivoMax(ArquivoCsv):
    colunas_max: Colunas

    @field_validator("colunas_max")
    @classmethod
    def _conhecidas(cls, colunas: Colunas) -> Colunas:
        return _exigir_colunas(colunas, COLUNAS_MAX, OBRIGATORIAS_MAX)


class ListasClientes(Modelo):
    colunas_documento: tuple[Texto, ...] = Field(min_length=1)
    planilha_blacklist: Texto
    aba_blacklist: Texto
    coluna_blacklist: Texto
    coluna_regra_blacklist: Texto
    regra_padrao: Texto
    regra_sem_baixa: Texto
    delimitador_listas: DelimitadorComum = ";"
    codificacao_listas: Literal["utf-8", "cp1252", "latin-1"] = "utf-8"
    judicial_vazia: Literal["parar", "aceitar"] = "parar"
    acordos_vazia: Literal["nao_devolver", "aceitar"] = "nao_devolver"

    @property
    def layout(self) -> ArquivoCsv:
        """Como ler as listas de judiciais e de acordos, que só usam a coluna do CPF/CNPJ."""
        return ArquivoCsv(
            delimitador=self.delimitador_listas,
            codificacao=self.codificacao_listas,
            formato_data="dma",
            formato_valor="virgula",
        )

    @field_validator("planilha_blacklist")
    @classmethod
    def _planilha(cls, nome: str) -> str:
        if not nome.casefold().endswith(".xlsx") or re.search(r"[\\/]", nome):
            raise ValueError("use só o nome da planilha, terminado em .xlsx")
        return nome

    @model_validator(mode="after")
    def _regras_diferentes(self) -> "ListasClientes":
        if maiusculas(self.regra_padrao) == maiusculas(self.regra_sem_baixa):
            raise ValueError("as duas regras da blacklist precisam ter nomes diferentes")
        return self


class Cobranca(Modelo):
    situacoes_aberto: tuple[Texto, ...] = Field(min_length=1)
    situacoes_pago: tuple[Texto, ...] = Field(min_length=1)
    tipos_cobrados: tuple[Texto, ...] = ()
    dias_incluir: int = Field(ge=0, le=3650)
    dias_devolver: int = Field(ge=0, le=3650)
    conta_atraso: Literal["por_cliente", "por_parcela"] = "por_cliente"
    so_vencidas: bool = False
    acordo_conta_atraso: bool = False
    aging_inclusao: bool = True
    aging_devolucao: bool = True
    aging_desde: Texto = VENCIMENTO
    sem_data_aging: Literal["reter", "vencimento", "parar"] = "reter"
    texto_sem_aging: Texto = "data do aging vazia ou inválida;"
    faixas_aging: dict[str, NomeCurto] = {}
    faixa_conta: Literal["maior_do_cliente", "da_parcela"] = "maior_do_cliente"

    @field_validator("aging_desde")
    @classmethod
    def _desde(cls, coluna: str) -> str:
        return da_base((maiusculas(coluna),))[0]

    @field_validator("faixas_aging")
    @classmethod
    def _faixas(cls, faixas: dict[str, str]) -> dict[str, str]:
        """Em ordem de dias, para a última que servir ser a certa."""
        if errado := [d for d in faixas if not re.fullmatch(r"[0-9]{1,5}", d)]:
            raise ValueError(f"o começo da faixa precisa ser um número de dias, e não {', '.join(errado)}")
        prontas = {str(int(dias)): nome for dias, nome in faixas.items()}
        if len(prontas) != len(faixas):
            raise ValueError("há duas faixas com o mesmo começo")
        return dict(sorted(prontas.items(), key=lambda faixa: int(faixa[0])))

    @field_validator("situacoes_aberto", "situacoes_pago")
    @classmethod
    def _situacoes(cls, valores: tuple[str, ...]) -> tuple[str, ...]:
        return sem_repetir(tuple(map(maiusculas, valores)))

    @field_validator("tipos_cobrados")
    @classmethod
    def _tipos(cls, valores: tuple[str, ...]) -> tuple[str, ...]:
        return sem_repetir(tuple(map(tipo_parcela, valores)))

    @model_validator(mode="after")
    def _coerente(self) -> "Cobranca":
        if set(self.situacoes_aberto) & set(self.situacoes_pago):
            raise ValueError("a mesma situação não pode ser em aberto e paga")
        if self.aging_inclusao and self.aging_devolucao and self.dias_devolver >= self.dias_incluir:
            raise ValueError(
                "os dias para devolver precisam ser menos que os dias para incluir; "
                "senão a parcela entraria e seria devolvida em seguida"
            )
        # As parcelas recentes do cliente entram junto da antiga: contada cada uma, há faixa desde o zero.
        recentes_entram = self.conta_atraso == "por_cliente" and self.faixa_conta == "da_parcela"
        menor = self.dias_incluir if self.aging_inclusao and not recentes_entram else 0
        if self.faixas_aging and int(next(iter(self.faixas_aging))) > menor:
            raise ValueError(f"a primeira faixa precisa começar em {menor} dia(s) ou menos")
        return self

    @property
    def usa_aging(self) -> bool:
        return self.aging_inclusao or self.aging_devolucao or bool(self.faixas_aging)

    def faixa(self, dias: int) -> str:
        """O nome da campanha para esse atraso. A data ainda por vir conta como nenhum dia."""
        return [nome for inicio, nome in self.faixas_aging.items() if int(inicio) <= max(dias, 0)][-1]


class Chave(Modelo):
    chave_campos: tuple[Texto, ...] = Field(min_length=1, max_length=5)
    chave_separador: str = Field(default="", max_length=3, pattern=r'^[^\s;"]*$')
    chave_proibidos: str = Field(default=",./", max_length=30, pattern=r"^\S*$")

    @field_validator("chave_campos")
    @classmethod
    def _campos(cls, campos: tuple[str, ...]) -> tuple[str, ...]:
        return da_base(campos)

    @property
    def padrao_no_max(self) -> re.Pattern[str]:
        """Sem espaço nem caractere proibido, a não ser no separador, que precisa aparecer."""
        separador = self.chave_separador if len(self.chave_campos) > 1 else ""
        proibidos = "".join(c for c in self.chave_proibidos if c not in separador)
        parte = rf"[^\s{re.escape(proibidos)}]"
        if not separador:
            return re.compile(f"{parte}+")
        return re.compile(f"{parte}*{re.escape(separador)}{parte}*")


class Etapas(Modelo):
    inclusao: bool = True
    contatos: bool = True
    baixa: bool = True
    devolucao: bool = True
    usar_blacklist: bool = True
    usar_judicial: bool = True
    judicial_impede_devolucao: bool = True
    acordo_impede_devolucao: bool = True
    devolver_blacklist: bool = True
    paga_impede_devolucao: bool = True

    @model_validator(mode="after")
    def _dependencias(self) -> "Etapas":
        if self.contatos and not self.inclusao:
            raise ValueError("os contatos são dos clientes da inclusão: ligue a inclusão ou desligue os dois")
        if self.judicial_impede_devolucao and not self.usar_judicial:
            raise ValueError("para o judicial impedir a devolução, a lista de judiciais precisa ser usada")
        return self


class Saida(Modelo):
    nome_nos_arquivos: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,29}$")
    cnpj_credor: str = Field(pattern=r"^\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}$")
    status_baixa: str = Field(pattern=r"^[0-9A-Za-z]{1,10}$")
    status_devolucao: str = Field(pattern=r"^[0-9A-Za-z]{1,10}$")
    observacao_contatos: Texto


class Empreendimentos(Modelo):
    empreendimentos: dict[str, Texto] = Field(default_factory=dict)

    @field_validator("empreendimentos")
    @classmethod
    def _comparaveis(cls, nomes: dict[str, str]) -> dict[str, str]:
        prontos = {maiusculas(empresa): nome for empresa, nome in nomes.items()}
        if "" in prontos or len(prontos) != len(nomes):
            raise ValueError("há uma empresa vazia ou repetida")
        return prontos

    @cached_property
    def _sem_acento(self) -> dict[str, str | None]:
        """None para as empresas que só o acento diferencia: não dá para saber qual é."""
        nomes: dict[str, str | None] = {}
        for empresa, nome in self.empreendimentos.items():
            simples = sem_acento(empresa)
            nomes[simples] = nome if nomes.get(simples, nome) == nome else None
        return nomes

    def procurar(self, empresa: str) -> str | None:
        """O empreendimento da empresa, já em maiúsculas. O acento só conta se separar duas empresas."""
        exato = self.empreendimentos.get(empresa)
        return exato if exato is not None else self._sem_acento.get(sem_acento(empresa))


class Limites(Modelo):
    limite_sem_autorizacao: float = Field(gt=0, le=100)
    variacao_da_base: float = Field(gt=0, le=100)
    tolerancia_conferencia: float = Field(default=5, ge=0, le=100)


class RegrasBatimento(Modelo):
    arquivos: ArquivosEntrada = Field(default_factory=ArquivosEntrada)
    base: ArquivoBase
    max: ArquivoMax
    listas: ListasClientes
    cobranca: Cobranca
    chave: Chave
    etapas: Etapas
    saida: Saida
    empreendimentos: Empreendimentos
    limites: Limites
    problemas: LinhasComProblema = Field(default_factory=LinhasComProblema)
    titulos: TitulosMax = Field(default_factory=TitulosMax)
    blacklist: UsoDaBlacklist = Field(default_factory=UsoDaBlacklist)
    gerados: ArquivosGerados = Field(default_factory=ArquivosGerados)
    conteudo: ConteudoGerado = Field(default_factory=ConteudoGerado)

    @model_validator(mode="after")
    def _entre_secoes(self) -> "RegrasBatimento":
        colunas, problemas = self.base.colunas_base, []
        if faltando := [c for c in self.chave.chave_campos if c not in colunas]:
            problemas.append(f"a chave usa {', '.join(faltando)}, que não está nas colunas da base")
        if faltando := [c for c in self.problemas.colunas_exigidas if c not in colunas]:
            problemas.append(f"a base não tem {', '.join(faltando)}: sem ela, todas as linhas sairiam")
        cobranca = self.cobranca
        if cobranca.usa_aging and cobranca.aging_desde not in colunas:
            problemas.append(f"o aging conta desde {cobranca.aging_desde}, que não está nas colunas da base")
        inclui_e_devolve = self.etapas.inclusao and self.etapas.devolucao
        if inclui_e_devolve and cobranca.aging_devolucao and not cobranca.aging_inclusao:
            problemas.append(
                "com aging só na devolução, a parcela recente entraria e seria devolvida em seguida: use o "
                "aging também na inclusão ou não gere a inclusão"
            )
        for arquivo, rotulo in (("inclusao", "inclusão"), ("baixa", "baixa")):
            usadas = {*getattr(self.conteudo, f"colunas_{arquivo}").values()}
            if arquivo == "baixa" and self.conteudo.baixa_sem_data == "reter":
                usadas.add("DT_BAIXA")
            faltando = [c for c in SEM_ELAS_FALTA_VALOR if c in usadas and c not in colunas]
            if getattr(self.etapas, arquivo) and faltando:
                problemas.append(f"a {rotulo} precisa de {', '.join(faltando)} nas colunas da base")
        if self.base.pasta_base.casefold() in {p.casefold() for p in self.arquivos.pastas.values()}:
            problemas.append("a pasta da base não pode ser a mesma de outro arquivo")
        gerados = self.gerados.todos_os_caminhos(
            self.saida.nome_nos_arquivos, self.base.pasta_base, tuple(cobranca.faixas_aging.values())
        )
        if len({c.casefold() for c in gerados}) != len(gerados):
            problemas.append(
                "dois arquivos gerados teriam o mesmo nome; se o judicial ou as faixas de aging saem "
                "separados, use {campanha}, com um texto para cada um"
            )
        if "TIPO_PARCELA" in colunas and not self.cobranca.tipos_cobrados:
            problemas.append("diga quais tipos de parcela são cobrados")
        if "TIPO_PARCELA" not in colunas and self.cobranca.tipos_cobrados:
            problemas.append("há tipos cobrados, mas a base não tem a coluna TIPO_PARCELA")
        if problemas:
            raise ValueError("; ".join(problemas))
        return self

    @property
    def entradas_usadas(self) -> tuple[str, ...]:
        """A base, pelo nome da pasta dela, e as outras, pelo nome que têm no sistema."""
        usadas = {
            "max": True,
            "judicial": self.etapas.usar_judicial,
            "acordos": self.usa_acordos,
            "blacklist": self.etapas.usar_blacklist,
        }
        return (self.base.pasta_base, *(p for p in PASTAS_FIXAS if usadas[p]))

    def pasta_de(self, entrada: str) -> str:
        return self.arquivos.pastas.get(entrada, entrada)

    @property
    def pastas_entrada(self) -> tuple[str, ...]:
        return tuple(map(self.pasta_de, self.entradas_usadas))

    def nomes_aceitos(self, entrada: str) -> tuple[str, ...]:
        """Os nomes de arquivo de uma entrada em CSV. A blacklist tem o seu em `listas`."""
        campo = "base" if entrada == self.base.pasta_base else entrada
        return getattr(self.arquivos, f"arquivos_{campo}")

    @property
    def usa_acordos(self) -> bool:
        return self.etapas.devolucao and self.etapas.acordo_impede_devolucao


def valores_iniciais() -> dict[str, dict[str, Any]]:
    """Os de cada parte das regras que não são obrigatórios, como ficam no JSON."""
    return {
        secao: {
            nome: list(valor) if isinstance(valor := campo.get_default(), tuple) else valor
            for nome, campo in parte.annotation.model_fields.items()
            if not campo.is_required() and campo.default_factory is None
        }
        for secao, parte in RegrasBatimento.model_fields.items()
    }


def regras_da_vic() -> RegrasBatimento:
    """Os valores do guia `docs/VIC_como_fazer_o_batimento_a_mao.pdf`."""
    texto = files(__package__).joinpath("empreendimentos.csv").read_text("utf-8")
    nomes = {r["COLIGADA"]: r["EMPREENDIMENTO"] for r in csv.DictReader(texto.splitlines(), delimiter=";")}
    return RegrasBatimento(
        base=ArquivoBase(
            pasta_base="vic",
            delimitador=";",
            codificacao="utf-8",
            formato_data="dma",
            formato_valor="virgula",
            colunas_base=dict(zip(COLUNAS_BASE, COLUNAS_VIC, strict=True)),
        ),
        max=ArquivoMax(
            delimitador=";",
            codificacao="utf-8",
            formato_data="dma",
            formato_valor="ponto",
            colunas_max={c: c for c in COLUNAS_MAX},
        ),
        listas=ListasClientes(
            colunas_documento=("CPF_CNPJ", "CPFCNPJ_CLIENTE", "CPF/CNPJ", "CPF"),
            planilha_blacklist="Blacklist_VIC*.xlsx",
            aba_blacklist="BLACKLIST",
            coluna_blacklist="CPF/CNPJ",
            coluna_regra_blacklist="REGRA",
            regra_padrao="PADRAO",
            regra_sem_baixa="SEM BAIXA",
        ),
        cobranca=Cobranca(
            situacoes_aberto=("EM ABERTO",),
            situacoes_pago=("BAIXADO",),
            tipos_cobrados=("PROSOLUTO", "ITBI", "EVOLUCAO DE OBRA"),
            dias_incluir=91,
            dias_devolver=90,
        ),
        chave=Chave(chave_campos=("NUMERO_CONTRATO", "PARCELA"), chave_separador="-"),
        etapas=Etapas(),
        saida=Saida(
            nome_nos_arquivos="VIC",
            cnpj_credor="12.086.678/0001-18",
            status_baixa="2",
            status_devolucao="98",
            observacao_contatos="Base Vic",
        ),
        empreendimentos=Empreendimentos(empreendimentos=nomes),
        limites=Limites(limite_sem_autorizacao=5, variacao_da_base=1),
    )
