"""Esquema validado da configuração de uma integração (um arquivo YAML por integração)."""

import hashlib
import json
import re
from collections.abc import Iterator
from datetime import date, datetime
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from croniter import CroniterError, croniter
from pydantic import Field, ValidationError, field_validator, model_validator

from .contrato import CAMPOS_DESTINO, TAMANHO_MAXIMO_CAMPO
from .erros import ErroConfiguracao
from .motor.regras import Condicao, Condicional, ItemLista, Modelo, RegraConfigurada, converte_depois_de_texto

INTEIRO_MAXIMO = 2**31 - 1  # INT do SQL Server
MINUTOS_POR_ANO = 366 * 24 * 60
IDENTIFICADOR = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,59}$"
REGRA_EXIGIDA = {"TIT_VALOR": "valor", "TIT_VENCIMENTO": "data"}

Codificacao = Literal["utf-8", "cp1252", "latin-1", "utf-16"]


# --- Origens ---------------------------------------------------------------------------------


class OrigemBase(Modelo):
    nome: str = Field(pattern=IDENTIFICADOR)
    mascaras: tuple[ItemLista, ...] = Field(min_length=1)
    estabilidade_segundos: int = Field(default=5, ge=0, le=300)
    apos_captura: Literal["manter", "mover"] = "manter"
    pasta_processados: str | None = None

    @model_validator(mode="after")
    def _pasta_quando_move(self) -> "OrigemBase":
        if (self.apos_captura == "mover") != bool(self.pasta_processados):
            raise ValueError("'pasta_processados' deve ser informada somente com apos_captura: mover")
        return self

    def aceita_nome(self, nome: str) -> bool:
        return any(fnmatchcase(nome.casefold(), m.casefold()) for m in self.mascaras)


class OrigemDiretorio(OrigemBase):
    tipo: Literal["diretorio"]
    caminho: str = Field(min_length=1)
    subpastas: bool = False


class OrigemSftp(OrigemBase):
    tipo: Literal["sftp"]
    host: str = Field(min_length=1)
    porta: int = Field(default=22, ge=1, le=65535)
    usuario: str = Field(min_length=1)
    credencial_ref: str = Field(pattern=IDENTIFICADOR)
    chave_host_sha256: str = Field(pattern=r"^SHA256:[A-Za-z0-9+/]{43}$")
    pasta: str = Field(min_length=1)
    timeout_segundos: int = Field(default=30, ge=1, le=300)
    tentativas: int = Field(default=3, ge=1, le=10)


Origem = Annotated[OrigemDiretorio | OrigemSftp, Field(discriminator="tipo")]


# --- Agendamento -----------------------------------------------------------------------------


def _cron_executavel(expressao: str) -> bool:
    """Recusa também datas que nunca chegam, como 30 de fevereiro."""
    if len(expressao.split()) != 5 or not croniter.is_valid(expressao):
        return False
    try:
        croniter(expressao, datetime(2026, 1, 1)).get_next(datetime)
    except CroniterError:
        return False
    return True


class Agendamento(Modelo):
    intervalo_minutos: int | None = Field(default=None, ge=1, le=MINUTOS_POR_ANO)
    cron: str | None = Field(default=None, max_length=100)
    fuso: str = "America/Sao_Paulo"
    politica_atraso: Literal["executar_uma_vez", "ignorar"] = "executar_uma_vez"
    tolerancia_minutos: int = Field(default=10, ge=1, le=MINUTOS_POR_ANO)

    @model_validator(mode="after")
    def _uma_periodicidade(self) -> "Agendamento":
        if (self.intervalo_minutos is None) == (self.cron is None):
            raise ValueError("informe 'intervalo_minutos' ou 'cron', e somente um deles")
        if self.cron is not None and not _cron_executavel(self.cron):
            raise ValueError("expressão cron inválida (use 5 campos)")
        try:
            ZoneInfo(self.fuso)
        except (ZoneInfoNotFoundError, ValueError, OSError) as erro:
            raise ValueError("fuso horário desconhecido") from erro
        return self


# --- Leitura (parsers) -----------------------------------------------------------------------


def _exigir_nomes_unicos(nomes: tuple[str, ...]) -> None:
    normalizados = [n.strip().casefold() for n in nomes]
    if any(not n for n in normalizados) or len(set(normalizados)) != len(normalizados):
        raise ValueError("nomes de colunas devem ser preenchidos e únicos (repetidas: NOME, NOME#2, ...)")


class LeituraTabular(Modelo):
    """`colunas` descreve todas as colunas do arquivo, na ordem: é o que detecta mudança de layout."""

    colunas: tuple[ItemLista, ...] = Field(min_length=1)
    cabecalho: bool
    linhas_ignoradas: int = Field(default=0, ge=0)
    ignorar_cabecalho_repetido: bool = False

    @field_validator("colunas")
    @classmethod
    def _colunas_unicas(cls, colunas: tuple[str, ...]) -> tuple[str, ...]:
        _exigir_nomes_unicos(colunas)
        return colunas

    @property
    def nomes(self) -> tuple[str, ...]:
        return self.colunas


class LeituraDelimitada(LeituraTabular):
    formato: Literal["delimitado"]
    delimitador: str = Field(min_length=1, max_length=1)
    aspas: Literal['"', "'"] | None = '"'
    codificacao: Codificacao
    # Fora do JSON quando desligada: assim o hash dos layouts já publicados não muda.
    juntar_linhas_partidas: bool = Field(default=False, exclude_if=lambda ligada: not ligada)


class LeituraXlsx(LeituraTabular):
    formato: Literal["xlsx"]
    aba: str | None = None


class ColunaPosicional(Modelo):
    """`inicio` é a primeira posição da coluna, contando a partir de 1."""

    nome: ItemLista
    inicio: int = Field(ge=1)
    tamanho: int = Field(ge=1)


class LeituraPosicional(Modelo):
    formato: Literal["posicional"]
    codificacao: Codificacao
    comprimento_linha: int = Field(ge=1)
    aceitar_linha_curta: bool = False
    linhas_ignoradas: int = Field(default=0, ge=0)
    colunas: tuple[ColunaPosicional, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _colunas_dentro_da_linha(self) -> "LeituraPosicional":
        _exigir_nomes_unicos(self.nomes)
        if any(c.inicio + c.tamanho - 1 > self.comprimento_linha for c in self.colunas):
            raise ValueError("há coluna que ultrapassa 'comprimento_linha'")
        return self

    @property
    def nomes(self) -> tuple[str, ...]:
        return tuple(c.nome for c in self.colunas)


Leitura = Annotated[LeituraDelimitada | LeituraXlsx | LeituraPosicional, Field(discriminator="formato")]


# --- Mapeamento ------------------------------------------------------------------------------


class ParteComposicao(Modelo):
    """Componente da composição: coluna de origem (crua) ou campo de destino (já tratado)."""

    coluna: str | None = None
    destino: str | None = None

    @model_validator(mode="after")
    def _um_tipo(self) -> "ParteComposicao":
        if (self.coluna is None) == (self.destino is None):
            raise ValueError("cada parte usa 'coluna' ou 'destino'")
        return self


class Composicao(Modelo):
    partes: tuple[ParteComposicao, ...] = Field(min_length=2)
    separador: str = Field(max_length=TAMANHO_MAXIMO_CAMPO)
    nulos: Literal["rejeitar", "vazio"]


class FonteCampo(Modelo):
    """De onde vem o campo. Exatamente uma opção; `vazio: true` declara a ausência de origem."""

    coluna: str | None = None
    posicao: int | None = Field(default=None, ge=1)
    constante: str | None = None
    composicao: Composicao | None = None
    vazio: Literal[True] | None = None

    @model_validator(mode="after")
    def _uma_fonte(self) -> "FonteCampo":
        opcoes = (self.coluna, self.posicao, self.constante, self.composicao, self.vazio)
        if sum(o is not None for o in opcoes) != 1:
            raise ValueError("informe uma única fonte: coluna, posicao, constante, composicao ou vazio")
        return self


class CampoMapeado(Modelo):
    fonte: FonteCampo
    obrigatorio: bool = False
    padrao: str | None = Field(default=None, max_length=TAMANHO_MAXIMO_CAMPO)
    regras: tuple[RegraConfigurada, ...] = Field(default=(), max_length=50)

    @model_validator(mode="after")
    def _coerente(self) -> "CampoMapeado":
        if self.fonte.vazio and (self.obrigatorio or self.padrao is not None or self.regras):
            raise ValueError("campo declarado vazio não aceita obrigatorio, padrao ou regras")
        return self

    def condicoes(self) -> Iterator[Condicao]:
        yield from (r.se for r in self.regras if isinstance(r, Condicional))


class Identificacao(Modelo):
    extensoes: tuple[ItemLista, ...] = Field(min_length=1)
    nomes: tuple[ItemLista, ...] = Field(default=("*",), min_length=1)

    def aceita(self, nome_arquivo: str) -> bool:
        extensao = PurePosixPath(nome_arquivo).suffix.lstrip(".").casefold()
        return extensao in {e.lstrip(".").casefold() for e in self.extensoes} and any(
            fnmatchcase(nome_arquivo.casefold(), n.casefold()) for n in self.nomes
        )


class ListaExclusao(Modelo):
    """Planilha com os clientes a retirar do CSV. Vale a mais nova da pasta que tiver o nome pedido."""

    coluna_documento: ItemLista
    pasta_lista: str
    nome_lista: str = Field(min_length=1)
    aba_lista: str | None = None
    coluna_lista: str = Field(min_length=1)
    coluna_regra: str = Field(min_length=1)
    valor_regra: str = Field(min_length=1)

    @field_validator("pasta_lista")
    @classmethod
    def _pasta_completa(cls, pasta: str) -> str:
        # Uma pasta relativa seria outra no agendador, que pode rodar em outro lugar.
        if not Path(pasta.strip()).is_absolute():
            raise ValueError("informe o caminho completo da pasta, com a unidade")
        return pasta.strip()

    @field_validator("nome_lista")
    @classmethod
    def _planilha(cls, nome: str) -> str:
        if not nome.casefold().endswith(".xlsx") or re.search(r"[\\/]", nome):
            raise ValueError("use só o nome da planilha, terminado em .xlsx")
        return nome

    def aceita_nome(self, nome: str) -> bool:
        # Só * e ? são curingas: colchetes valem como texto.
        return fnmatchcase(nome.casefold(), self.nome_lista.casefold().replace("[", "[[]"))


class Layout(Modelo):
    nome: str = Field(pattern=IDENTIFICADOR)
    versao: int = Field(ge=1)
    vigencia_inicio: date
    vigencia_fim: date | None = None
    identificacao: Identificacao
    leitura: Leitura
    rejeicao: Literal["total", "parcial"]
    descartes: tuple[Condicao, ...] = ()
    # Fora do JSON quando não há lista: assim o hash dos layouts já publicados não muda.
    exclusao: ListaExclusao | None = Field(default=None, exclude_if=lambda lista: lista is None)
    chave_negocio: tuple[str, ...] = ()
    campos: dict[str, CampoMapeado]

    @model_validator(mode="after")
    def _validar(self) -> "Layout":
        self._validar_destinos()
        self._validar_referencias()
        if self.vigencia_fim is not None and self.vigencia_fim < self.vigencia_inicio:
            raise ValueError("vigencia_fim anterior a vigencia_inicio")
        return self

    def _validar_destinos(self) -> None:
        if faltam := [c for c in CAMPOS_DESTINO if c not in self.campos]:
            raise ValueError(f"declare todos os 19 campos (use 'vazio: true' sem origem); faltam: {faltam}")
        if extras := sorted(set(self.campos) - set(CAMPOS_DESTINO)):
            raise ValueError(f"campos inexistentes em TITULORECEBER: {extras}")
        for destino, tipo in REGRA_EXIGIDA.items():
            campo = self.campos[destino]
            vem_do_arquivo = campo.fonte.constante is None and not campo.fonte.vazio
            if vem_do_arquivo and tipo not in {r.tipo for r in campo.regras if r.severidade == "CRITICA"}:
                raise ValueError(
                    f"{destino} exige a regra '{tipo}' com severidade CRITICA, que fixa o formato de saída"
                )
        if isinstance(self.leitura, LeituraXlsx):
            for destino, campo in self.campos.items():
                if converte_depois_de_texto(campo.regras):
                    raise ValueError(
                        f"{destino}: em planilha, 'valor' e 'data' devem vir antes das regras de texto"
                    )
        if invalidos := [c for c in self.chave_negocio if c not in self.campos or self.campos[c].fonte.vazio]:
            raise ValueError(f"chave_negocio usa campos inexistentes ou vazios: {invalidos}")
        self._validar_chaves_preenchidas()

    def _validar_chaves_preenchidas(self) -> None:
        """Um campo esvaziado por uma regra deixaria a chave incompleta, ou igual à de outro título."""
        em_chave = set(self.chave_negocio)
        for campo in self.campos.values():
            if campo.fonte.composicao is not None:
                em_chave |= {p.destino for p in campo.fonte.composicao.partes if p.destino is not None}
        for destino in sorted(em_chave & self.campos.keys()):
            if any(r.severidade == "LIMPAR" for r in self.campos[destino].regras):
                raise ValueError(f"{destino} faz parte de uma chave e não pode usar a opção de sair vazio")

    def _validar_referencias(self) -> None:
        colunas = [c.coluna for c in self.descartes]
        if self.exclusao is not None:
            colunas.append(self.exclusao.coluna_documento)
        for destino, campo in self.campos.items():
            colunas += [c.coluna for c in campo.condicoes()]
            fonte = campo.fonte
            if fonte.coluna is not None:
                colunas.append(fonte.coluna)
            if fonte.posicao is not None and fonte.posicao > len(self.leitura.nomes):
                raise ValueError(f"{destino}: posição {fonte.posicao} não existe no layout")
            for parte in fonte.composicao.partes if fonte.composicao else ():
                if parte.coluna is not None:
                    colunas.append(parte.coluna)
                elif parte.destino not in self.campos or self.campos[parte.destino].fonte.composicao:
                    raise ValueError(f"{destino}: composição usa destino inválido '{parte.destino}'")
        if desconhecidas := sorted(set(colunas) - set(self.leitura.nomes)):
            raise ValueError(f"colunas não declaradas em leitura.colunas: {desconhecidas}")

    def colunas_usadas(self) -> frozenset[str]:
        """Colunas de origem que influenciam a saída."""
        usadas = {c.coluna for c in self.descartes}
        if self.exclusao is not None:
            usadas.add(self.exclusao.coluna_documento)
        for campo in self.campos.values():
            usadas |= {c.coluna for c in campo.condicoes()}
            fonte = campo.fonte
            if fonte.coluna is not None:
                usadas.add(fonte.coluna)
            if fonte.posicao is not None:
                usadas.add(self.leitura.nomes[fonte.posicao - 1])
            if fonte.composicao is not None:
                usadas |= {p.coluna for p in fonte.composicao.partes if p.coluna is not None}
        return frozenset(usadas)

    def vigente_em(self, referencia: date) -> bool:
        return self.vigencia_inicio <= referencia and (
            self.vigencia_fim is None or referencia <= self.vigencia_fim
        )

    def hash_conteudo(self) -> str:
        canonico = json.dumps(self.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(canonico.encode()).hexdigest()


# --- Destino e integração --------------------------------------------------------------------


class ContratoCsv(Modelo):
    """Convenções do CSV. São provisórias até a homologação com o importador (`homologado`)."""

    delimitador: Literal[";", ",", "|", "\t"] = ";"
    codificacao: Literal["utf-8", "cp1252", "latin-1"] = "utf-8"
    bom: bool = False
    cabecalho: bool = True
    aspas: Literal["minimas", "todas", "nenhuma"] = "minimas"
    quebra_linha: Literal["crlf", "lf"] = "crlf"
    nulo: Literal["", "NULL"] = ""
    homologado: bool = False

    @model_validator(mode="after")
    def _bom_so_em_utf8(self) -> "ContratoCsv":
        if self.bom and self.codificacao != "utf-8":
            raise ValueError("BOM só se aplica a utf-8")
        return self


class Integracao(Modelo):
    codigo: str = Field(pattern=IDENTIFICADOR)
    nome: str = Field(min_length=1, max_length=200)
    pessoas_id: int = Field(ge=1, le=INTEIRO_MAXIMO)
    descricao: str | None = None
    ativo: bool = True
    origens: tuple[Origem, ...] = Field(min_length=1)
    agendamento: Agendamento | None = None
    destino: ContratoCsv
    layouts: tuple[Layout, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _sem_repeticoes(self) -> "Integracao":
        # O SQL Server costuma ignorar maiúsculas ao comparar nomes.
        nomes = [o.nome.lower() for o in self.origens]
        versoes = [(x.nome.lower(), x.versao) for x in self.layouts]
        if len({x.nome for x in self.layouts}) != len({x.nome.lower() for x in self.layouts}):
            raise ValueError("há layouts cujos nomes só diferem em maiúsculas")
        if len(set(nomes)) != len(nomes) or len(set(versoes)) != len(versoes):
            raise ValueError("há origens ou versões de layout repetidas")
        return self


def carregar_yaml(caminho: Path) -> Integracao:
    try:
        dados = yaml.safe_load(caminho.read_text(encoding="utf-8"))
        return Integracao.model_validate(dados)
    except (OSError, UnicodeDecodeError) as erro:
        raise ErroConfiguracao(f"Não foi possível ler {caminho.name}.") from erro
    except yaml.YAMLError as erro:
        raise ErroConfiguracao(f"YAML inválido em {caminho.name}: {erro}") from erro
    except ValidationError as erro:
        detalhes = "\n".join(
            f"  - {'.'.join(str(p) for p in e['loc']) or 'geral'}: {e['msg']}" for e in erro.errors()
        )
        raise ErroConfiguracao(f"Configuração inválida em {caminho.name}:\n{detalhes}") from erro
