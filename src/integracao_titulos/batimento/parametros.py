"""Regras do batimento de um cliente: layout da entrada, listas, prazos, etapas e saída.

Tudo aqui é valor. Uma regra com lógica diferente precisa ser programada antes de virar opção.
"""

import csv
import re
from collections.abc import Callable, Iterable
from datetime import date
from fnmatch import fnmatchcase
from functools import cached_property
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from ..motor.regras import Modelo
from .campos import DataNoNome, DelimitadorComum, NomeCurto, Texto, da_base, sem_repetir
from .colunas import COLUNAS_BASE, COLUNAS_MAX, COLUNAS_VIC
from .parametros_base import (
    COMPLEMENTO,
    PASTAS_FIXAS,
    TODOS_OS_CSV,
    ArquivoBase,
    ArquivoCsv,
    ArquivoMax,
    Complemento,
    Nomes,
    nomes_de_arquivo,
    pode_achar,
)
from .parametros_chave import Chave
from .parametros_dados import LinhasComProblema, TitulosMax, UsoDaBlacklist
from .parametros_saida import ArquivosGerados, ConteudoGerado
from .valores import maiusculas, sem_acento, tipo_parcela

VENCIMENTO = "VENCIMENTO"
OBRIGATORIAS_BASE = (
    "CPFCNPJ_CLIENTE",
    "NOME_RAZAO_SOCIAL",
    "VENCIMENTO",
    "VALOR",
)
# Sem elas na base, o arquivo que as usa sairia com um valor ou uma data em branco.
SEM_ELAS_FALTA_VALOR = ("VALOR ORIGINAL", "RECEBIDO", "DT_BAIXA")


def aceita_nome(nome: str, mascaras: tuple[str, ...]) -> bool:
    """Só * e ? são coringas: colchetes valem como texto. Maiúsculas não importam."""
    return any(fnmatchcase(nome.casefold(), m.casefold().replace("[", "[[]")) for m in mascaras)


def textos_que_servem(textos: Iterable[str]) -> Callable[[str], bool]:
    """Diz se um texto em maiúsculas é um destes. Só o asterisco é coringa, e nenhum vale para o vazio."""
    prontos = [maiusculas(t) for t in textos]
    exatos = frozenset(t for t in prontos if "*" not in t)
    mascaras = [t.replace("[", "[[]").replace("?", "[?]") for t in prontos if "*" in t]
    return lambda texto: texto in exatos or (bool(texto) and any(fnmatchcase(texto, m) for m in mascaras))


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
    def _nomes(cls, nomes: tuple[str, ...], info) -> tuple[str, ...]:  # noqa: ANN001
        return nomes_de_arquivo(nomes, com_excel=info.field_name == "arquivos_base")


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
    judicial_em_arquivo: bool = True
    judicial_na_base: dict[str, Texto] = {}
    campanhas_judiciais: tuple[Texto, ...] = ()

    @property
    def layout(self) -> ArquivoCsv:
        """Como ler as listas de judiciais e de acordos, que só usam a coluna do CPF/CNPJ."""
        return ArquivoCsv(
            delimitador=self.delimitador_listas,
            codificacao=self.codificacao_listas,
            formato_data="dma",
            formato_valor="virgula",
        )

    @field_validator("judicial_na_base")
    @classmethod
    def _na_base(cls, condicoes: dict[str, str]) -> dict[str, str]:
        da_base(tuple(condicoes))
        return {coluna: maiusculas(valor) for coluna, valor in condicoes.items()}

    @field_validator("campanhas_judiciais")
    @classmethod
    def _campanhas(cls, nomes: tuple[str, ...]) -> tuple[str, ...]:
        return sem_repetir(tuple(map(maiusculas, nomes)))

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
    situacoes_pago: tuple[Texto, ...] = ()
    situacao_vazia: str = Field(default="", max_length=200)
    outra_situacao: Literal["nao_cobrar", "em_aberto"] = "nao_cobrar"
    tipos_cobrados: tuple[Texto, ...] = ()
    quais_tipos: Literal["so_os_da_lista", "todos_menos_os_da_lista"] = "so_os_da_lista"
    dias_incluir: int | None = Field(default=None, ge=0, le=3650)
    dias_devolver: int | None = Field(default=None, ge=0, le=3650)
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

    @field_validator("situacao_vazia")
    @classmethod
    def _vazia(cls, situacao: str) -> str:
        return maiusculas(situacao)

    @field_validator("tipos_cobrados")
    @classmethod
    def _tipos(cls, valores: tuple[str, ...]) -> tuple[str, ...]:
        return sem_repetir(tuple(map(tipo_parcela, valores)))

    @model_validator(mode="after")
    def _coerente(self) -> "Cobranca":
        if set(self.situacoes_aberto) & set(self.situacoes_pago):
            raise ValueError("a mesma situação não pode ser em aberto e paga")
        if (
            self.situacao_vazia
            and not self.em_aberto(self.situacao_vazia)
            and not self.paga(self.situacao_vazia)
        ):
            raise ValueError("a situação de quando a base não diz precisa ser uma das em aberto ou das pagas")
        for usa, dias, rotulo in (
            (self.aging_inclusao, self.dias_incluir, "incluir"),
            (self.aging_devolucao, self.dias_devolver, "devolver"),
        ):
            if usa and dias is None:
                raise ValueError(f"falta o aging para {rotulo}, em dias")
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

    def em_aberto(self, situacao: str) -> bool:
        if situacao in self.situacoes_aberto:
            return True
        return self.outra_situacao == "em_aberto" and situacao not in self.situacoes_pago

    def paga(self, situacao: str) -> bool:
        return situacao in self.situacoes_pago

    def cobra(self, tipo: str) -> bool:
        """`tipo` já sem acento e em maiúsculas."""
        if self.quais_tipos == "todos_menos_os_da_lista":
            return tipo not in self.tipos_cobrados
        return not self.tipos_cobrados or tipo in self.tipos_cobrados

    @property
    def usa_aging(self) -> bool:
        return self.aging_inclusao or self.aging_devolucao or bool(self.faixas_aging)

    def faixa(self, dias: int) -> str:
        """O nome da campanha para esse atraso. A data ainda por vir conta como nenhum dia."""
        return [nome for inicio, nome in self.faixas_aging.items() if int(inicio) <= max(dias, 0)][-1]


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
    acordo_impede_inclusao: bool = False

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
    status_baixa: str = Field(default="", pattern=r"^[0-9A-Za-z]{0,10}$")
    status_devolucao: str = Field(pattern=r"^[0-9A-Za-z]{1,10}$")
    observacao_contatos: str = Field(default="", max_length=200)

    @field_validator("observacao_contatos")
    @classmethod
    def _aparada(cls, texto: str) -> str:
        return texto.strip()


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


RefazerEntregue = Literal["confirmar", "impedir", "permitir"]


class Limites(Modelo):
    limite_sem_autorizacao: float = Field(gt=0, le=100)
    variacao_da_base: float = Field(gt=0, le=100)
    tolerancia_conferencia: float = Field(default=5, ge=0, le=100)
    refazer_entregue: RefazerEntregue = "confirmar"  # o dia que já teve arquivo baixado ou importado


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
    complemento: Complemento = Field(default_factory=Complemento)

    @model_validator(mode="after")
    def _entre_secoes(self) -> "RegrasBatimento":
        colunas, problemas = self.colunas_do_cliente, self._faltas_da_entrada()
        if faltando := [c for c in self.chave.colunas_usadas if c not in colunas]:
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
        pastas = [self.base.pasta_base, *self.arquivos.pastas.values()]
        if self.complemento_na_pasta:
            pastas.append(self.complemento.pasta_complemento)
        if len({p.casefold() for p in pastas}) != len(pastas):
            problemas.append("a pasta da base não pode ser a mesma de outro arquivo")
        gerados = self.gerados.todos_os_caminhos(
            self.saida.nome_nos_arquivos, self.base.pasta_base, tuple(cobranca.faixas_aging.values())
        )
        if len({c.casefold() for c in gerados}) != len(gerados):
            problemas.append(
                "dois arquivos gerados teriam o mesmo nome; se o judicial ou as faixas de aging saem "
                "separados, use {campanha}, com um texto para cada um"
            )
        so_da_lista = cobranca.quais_tipos == "so_os_da_lista"
        if "TIPO_PARCELA" in colunas and so_da_lista and not cobranca.tipos_cobrados:
            problemas.append("diga quais tipos de parcela são cobrados")
        if "TIPO_PARCELA" not in colunas and self.cobranca.tipos_cobrados:
            problemas.append("há tipos cobrados, mas a base não tem a coluna TIPO_PARCELA")
        if problemas:
            raise ValueError("; ".join(problemas))
        return self

    def _faltas_da_entrada(self) -> list[str]:
        """O que a base, a planilha que a completa e as listas precisam ter para as etapas ligadas."""
        colunas, etapas, problemas = self.colunas_do_cliente, self.etapas, []
        if faltando := [c for c in OBRIGATORIAS_BASE if c not in colunas]:
            problemas.append(
                f"nas colunas da base, falta dizer qual coluna do arquivo é {', '.join(faltando)}"
            )
        if "STATUS_TITULO" not in colunas and not self.cobranca.situacao_vazia:
            problemas.append(
                "a base não tem a coluna STATUS_TITULO: ligue-a a uma do arquivo ou diga qual é a situação "
                "quando a base não diz"
            )
        if not pode_achar(self.arquivos.arquivos_base, self.base.formato_base):
            problemas.append("os nomes do arquivo da base não são do formato escolhido para ela")
        ligacao = self.complemento.ligacao_complemento if self.complemento.usar_complemento else {}
        if faltando := [c for c in ligacao if c not in self.base.colunas_base]:
            problemas.append(
                f"a planilha que completa a base se liga por {', '.join(faltando)}, que ela não tem"
            )
        usadas = {**self.base.linhas_aceitas, **self.base.linhas_recusadas, **self.listas.judicial_na_base}
        if faltando := [c for c in usadas if c not in colunas]:
            problemas.append(f"as regras olham {', '.join(faltando)}, que não está nas colunas da base")
        if self.chave.chave_extra and "TIPO_PARCELA" not in colunas:
            problemas.append("a chave muda com o tipo da parcela, mas a base não tem a coluna TIPO_PARCELA")
        if etapas.baixa and not self.cobranca.situacoes_pago:
            problemas.append("para gerar a baixa, diga quais situações valem como paga")
        if etapas.baixa and not self.saida.status_baixa:
            problemas.append("para gerar a baixa, falta o status da baixa")
        if etapas.contatos and not self.saida.observacao_contatos:
            problemas.append("para gerar os contatos, falta a observação deles")
        listas = self.listas
        fontes = listas.judicial_em_arquivo or listas.judicial_na_base or listas.campanhas_judiciais
        if etapas.usar_judicial and not fontes:
            problemas.append("diga de onde vêm os clientes judiciais: do arquivo, da base ou da campanha")
        if listas.campanhas_judiciais and "CAMPANHA" not in self.max.colunas_max:
            problemas.append("o relatório do MAX precisa da coluna CAMPANHA para achar os judiciais por ela")
        return problemas

    @property
    def colunas_do_cliente(self) -> frozenset[str]:
        """As que a base tem, já com as da planilha que a completa."""
        complemento = self.complemento
        a_mais = complemento.colunas_complemento if complemento.usar_complemento else {}
        return frozenset({*self.base.colunas_base, *a_mais})

    @property
    def entradas_usadas(self) -> tuple[str, ...]:
        """A base, pelo nome da pasta dela, e as outras, pelo nome que têm no sistema."""
        usadas = {
            "max": True,
            "judicial": self.etapas.usar_judicial and self.listas.judicial_em_arquivo,
            "acordos": self.usa_acordos,
            "blacklist": self.etapas.usar_blacklist,
        }
        a_mais = (COMPLEMENTO,) if self.complemento_na_pasta else ()
        return (self.base.pasta_base, *a_mais, *(p for p in PASTAS_FIXAS if usadas[p]))

    @property
    def complemento_na_pasta(self) -> bool:
        return self.complemento.usar_complemento and self.complemento.onde_complemento == "na_pasta"

    def formato_de(self, entrada: str) -> str:
        """csv ou excel. As listas e o MAX são sempre CSV."""
        if entrada == self.base.pasta_base:
            return self.base.formato_base
        return self.complemento.formato_complemento if entrada == COMPLEMENTO else "csv"

    def pasta_de(self, entrada: str) -> str:
        if entrada == COMPLEMENTO:
            return self.complemento.pasta_complemento
        return self.arquivos.pastas.get(entrada, entrada)

    @property
    def pastas_entrada(self) -> tuple[str, ...]:
        return tuple(map(self.pasta_de, self.entradas_usadas))

    def nomes_aceitos(self, entrada: str) -> tuple[str, ...]:
        """Os nomes de arquivo de uma entrada em CSV. A blacklist tem o seu em `listas`."""
        if entrada == COMPLEMENTO:
            return self.complemento.arquivos_complemento
        campo = "base" if entrada == self.base.pasta_base else entrada
        return getattr(self.arquivos, f"arquivos_{campo}")

    @property
    def usa_acordos(self) -> bool:
        etapas = self.etapas
        return (etapas.devolucao and etapas.acordo_impede_devolucao) or (
            etapas.inclusao and etapas.acordo_impede_inclusao
        )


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
