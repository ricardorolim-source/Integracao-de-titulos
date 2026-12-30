"""Tabelas de configuração e operação (seção 6 do levantamento). Datas são gravadas em UTC."""

from datetime import UTC, date, datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Unicode,
    UnicodeText,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects import mssql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

DataHora = DateTime().with_variant(mssql.DATETIME2(0), "mssql")


class StatusExecucao(StrEnum):
    AGUARDANDO = "AGUARDANDO"
    EXECUTANDO = "EXECUTANDO"
    SUCESSO = "SUCESSO"
    SUCESSO_COM_REJEICOES = "SUCESSO_COM_REJEICOES"
    ERRO = "ERRO"
    CANCELADA = "CANCELADA"


class TipoExecucao(StrEnum):
    AGENDADA = "AGENDADA"
    MANUAL = "MANUAL"
    REPROCESSAMENTO = "REPROCESSAMENTO"


class NivelEtapa(StrEnum):
    INFORMACAO = "INFORMACAO"
    AVISO = "AVISO"
    ERRO = "ERRO"


class StatusArquivo(StrEnum):
    BAIXADO = "BAIXADO"
    EM_ANALISE = "EM_ANALISE"
    PROCESSADO = "PROCESSADO"
    REJEITADO = "REJEITADO"
    DUPLICADO = "DUPLICADO"
    ERRO = "ERRO"


class StatusSaida(StrEnum):
    AGUARDANDO_IMPORTACAO = "AGUARDANDO_IMPORTACAO"
    IMPORTADA = "IMPORTADA"
    IMPORTACAO_COM_ERRO = "IMPORTACAO_COM_ERRO"
    CANCELADA = "CANCELADA"


class Perfil(StrEnum):
    CONSULTA = "CONSULTA"
    OPERADOR = "OPERADOR"
    ADMINISTRADOR = "ADMINISTRADOR"


def agora() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


def _dominio(coluna: str, enum: type[StrEnum], nome: str) -> CheckConstraint:
    valores = ", ".join(f"'{v.value}'" for v in enum)
    return CheckConstraint(f"{coluna} IN ({valores})", name=nome)


class Base(DeclarativeBase):
    pass


class IntegracaoCliente(Base):
    __tablename__ = "IntegracaoClientes"

    id: Mapped[int] = mapped_column("IntegracaoCliente_ID", Integer, primary_key=True)
    pessoas_id: Mapped[int] = mapped_column("Pessoas_ID", Integer, index=True)
    codigo: Mapped[str] = mapped_column("Codigo", String(60), unique=True)
    nome: Mapped[str] = mapped_column("Nome", Unicode(200))
    descricao: Mapped[str | None] = mapped_column("Descricao", UnicodeText)
    ativo: Mapped[bool] = mapped_column("Ativo", Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column("CriadoEm", DataHora, default=agora)

    origens: Mapped[list["IntegracaoOrigem"]] = relationship(back_populates="integracao")
    layouts: Mapped[list["IntegracaoLayout"]] = relationship(back_populates="integracao")
    rascunhos: Mapped[list["IntegracaoRascunho"]] = relationship(back_populates="integracao")
    agendamento: Mapped["IntegracaoAgendamento | None"] = relationship(back_populates="integracao")
    destino: Mapped["IntegracaoDestino | None"] = relationship(back_populates="integracao")


class IntegracaoOrigem(Base):
    __tablename__ = "IntegracaoOrigens"
    __table_args__ = (UniqueConstraint("IntegracaoCliente_ID", "Nome", name="UQ_IntegracaoOrigens_Nome"),)

    id: Mapped[int] = mapped_column("IntegracaoOrigem_ID", Integer, primary_key=True)
    integracao_id: Mapped[int] = mapped_column(
        "IntegracaoCliente_ID", ForeignKey("IntegracaoClientes.IntegracaoCliente_ID")
    )
    nome: Mapped[str] = mapped_column("Nome", String(60))
    tipo: Mapped[str] = mapped_column("Tipo", String(20))
    credencial_ref: Mapped[str | None] = mapped_column("CredencialRef", String(60))
    parametros_json: Mapped[str] = mapped_column("ParametrosJson", UnicodeText)
    ativo: Mapped[bool] = mapped_column("Ativo", Boolean, default=True)

    integracao: Mapped[IntegracaoCliente] = relationship(back_populates="origens")


class IntegracaoAgendamento(Base):
    __tablename__ = "IntegracaoAgendamentos"

    id: Mapped[int] = mapped_column("IntegracaoAgendamento_ID", Integer, primary_key=True)
    integracao_id: Mapped[int] = mapped_column(
        "IntegracaoCliente_ID", ForeignKey("IntegracaoClientes.IntegracaoCliente_ID"), unique=True
    )
    parametros_json: Mapped[str] = mapped_column("ParametrosJson", UnicodeText)
    proxima_execucao: Mapped[datetime] = mapped_column("ProximaExecucao", DataHora, index=True)
    ativo: Mapped[bool] = mapped_column("Ativo", Boolean, default=True)

    integracao: Mapped[IntegracaoCliente] = relationship(back_populates="agendamento")


class IntegracaoDestino(Base):
    __tablename__ = "IntegracaoDestinos"

    id: Mapped[int] = mapped_column("IntegracaoDestino_ID", Integer, primary_key=True)
    integracao_id: Mapped[int] = mapped_column(
        "IntegracaoCliente_ID", ForeignKey("IntegracaoClientes.IntegracaoCliente_ID"), unique=True
    )
    contrato_json: Mapped[str] = mapped_column("ContratoJson", UnicodeText)
    homologado: Mapped[bool] = mapped_column("Homologado", Boolean, default=False)

    integracao: Mapped[IntegracaoCliente] = relationship(back_populates="destino")


class IntegracaoLayout(Base):
    """Versão de layout. É imutável: qualquer mudança exige nova versão (HashConteudo confere)."""

    __tablename__ = "IntegracaoLayouts"
    __table_args__ = (
        UniqueConstraint("IntegracaoCliente_ID", "Nome", "Versao", name="UQ_IntegracaoLayouts_Versao"),
    )

    id: Mapped[int] = mapped_column("IntegracaoLayout_ID", Integer, primary_key=True)
    integracao_id: Mapped[int] = mapped_column(
        "IntegracaoCliente_ID", ForeignKey("IntegracaoClientes.IntegracaoCliente_ID")
    )
    nome: Mapped[str] = mapped_column("Nome", String(60))
    versao: Mapped[int] = mapped_column("Versao", Integer)
    formato: Mapped[str] = mapped_column("Formato", String(20))
    vigencia_inicio: Mapped[date] = mapped_column("VigenciaInicio", Date)
    vigencia_fim: Mapped[date | None] = mapped_column("VigenciaFim", Date)
    rejeicao: Mapped[str] = mapped_column("Rejeicao", String(10))
    parametros_json: Mapped[str] = mapped_column("ParametrosJson", UnicodeText)
    hash_conteudo: Mapped[str] = mapped_column("HashConteudo", String(64))
    criado_em: Mapped[datetime] = mapped_column("CriadoEm", DataHora, default=agora)

    integracao: Mapped[IntegracaoCliente] = relationship(back_populates="layouts")
    campos: Mapped[list["IntegracaoLayoutCampo"]] = relationship(order_by="IntegracaoLayoutCampo.ordem")
    regras: Mapped[list["IntegracaoRegra"]] = relationship(order_by="IntegracaoRegra.ordem")


class IntegracaoRascunho(Base):
    """Layout em edição no painel. Some ao ser publicado como nova versão."""

    __tablename__ = "IntegracaoRascunhos"
    __table_args__ = (UniqueConstraint("IntegracaoCliente_ID", "Nome", name="UQ_IntegracaoRascunhos_Nome"),)

    id: Mapped[int] = mapped_column("IntegracaoRascunho_ID", Integer, primary_key=True)
    integracao_id: Mapped[int] = mapped_column(
        "IntegracaoCliente_ID", ForeignKey("IntegracaoClientes.IntegracaoCliente_ID")
    )
    nome: Mapped[str] = mapped_column("Nome", String(60))
    conteudo_json: Mapped[str] = mapped_column("ConteudoJson", UnicodeText)
    # Aumenta a cada gravação: impede que duas pessoas sobrescrevam o trabalho uma da outra.
    revisao: Mapped[int] = mapped_column("Revisao", Integer, default=1)
    atualizado_em: Mapped[datetime] = mapped_column("AtualizadoEm", DataHora, default=agora)
    atualizado_por: Mapped[str] = mapped_column("AtualizadoPor", Unicode(100))

    integracao: Mapped[IntegracaoCliente] = relationship(back_populates="rascunhos")


class IntegracaoLayoutCampo(Base):
    __tablename__ = "IntegracaoLayoutCampos"
    __table_args__ = (
        UniqueConstraint("IntegracaoLayout_ID", "CampoDestino", name="UQ_LayoutCampos_Destino"),
    )

    id: Mapped[int] = mapped_column("IntegracaoLayoutCampo_ID", Integer, primary_key=True)
    layout_id: Mapped[int] = mapped_column(
        "IntegracaoLayout_ID", ForeignKey("IntegracaoLayouts.IntegracaoLayout_ID")
    )
    ordem: Mapped[int] = mapped_column("Ordem", Integer)
    campo_destino: Mapped[str] = mapped_column("CampoDestino", String(60))
    fonte_json: Mapped[str] = mapped_column("FonteJson", UnicodeText)
    obrigatorio: Mapped[bool] = mapped_column("Obrigatorio", Boolean)
    valor_padrao: Mapped[str | None] = mapped_column("ValorPadrao", Unicode(300))


class IntegracaoRegra(Base):
    __tablename__ = "IntegracaoRegras"
    __table_args__ = (
        UniqueConstraint("IntegracaoLayout_ID", "CampoDestino", "Ordem", name="UQ_IntegracaoRegras_Ordem"),
    )

    id: Mapped[int] = mapped_column("IntegracaoRegra_ID", Integer, primary_key=True)
    layout_id: Mapped[int] = mapped_column(
        "IntegracaoLayout_ID", ForeignKey("IntegracaoLayouts.IntegracaoLayout_ID")
    )
    campo_destino: Mapped[str] = mapped_column("CampoDestino", String(60))
    ordem: Mapped[int] = mapped_column("Ordem", Integer)
    tipo: Mapped[str] = mapped_column("Tipo", String(30))
    severidade: Mapped[str] = mapped_column("Severidade", String(10))
    parametros_json: Mapped[str] = mapped_column("ParametrosJson", UnicodeText)


class IntegracaoExecucao(Base):
    __tablename__ = "IntegracaoExecucoes"
    __table_args__ = (
        _dominio("Status", StatusExecucao, "CK_IntegracaoExecucoes_Status"),
        _dominio("Tipo", TipoExecucao, "CK_IntegracaoExecucoes_Tipo"),
        # Garante no banco que só uma execução por integração rode de cada vez.
        Index(
            "UX_IntegracaoExecucoes_Executando",
            "IntegracaoCliente_ID",
            unique=True,
            sqlite_where=text("Status = 'EXECUTANDO'"),
            mssql_where=text("Status = 'EXECUTANDO'"),
        ),
        Index("IX_IntegracaoExecucoes_Status", "Status"),
    )

    id: Mapped[int] = mapped_column("IntegracaoExecucao_ID", Integer, primary_key=True)
    integracao_id: Mapped[int] = mapped_column(
        "IntegracaoCliente_ID", ForeignKey("IntegracaoClientes.IntegracaoCliente_ID")
    )
    tipo: Mapped[str] = mapped_column("Tipo", String(20))
    status: Mapped[str] = mapped_column("Status", String(30), default=StatusExecucao.AGUARDANDO)
    solicitado_por: Mapped[str] = mapped_column("SolicitadoPor", Unicode(100))
    motivo: Mapped[str | None] = mapped_column("Motivo", Unicode(500))
    # Somente para REPROCESSAMENTO:
    arquivo_reprocessar_id: Mapped[int | None] = mapped_column(
        "ArquivoReprocessar_ID",
        ForeignKey(
            "IntegracaoArquivos.IntegracaoArquivo_ID", use_alter=True, name="FK_Execucoes_ArquivoReprocessar"
        ),
    )
    layout_forcado_id: Mapped[int | None] = mapped_column(
        "LayoutForcado_ID", ForeignKey("IntegracaoLayouts.IntegracaoLayout_ID")
    )
    permitir_reimportacao: Mapped[bool] = mapped_column("PermitirReimportacao", Boolean, default=False)
    criado_em: Mapped[datetime] = mapped_column("CriadoEm", DataHora, default=agora)
    inicio_em: Mapped[datetime | None] = mapped_column("InicioEm", DataHora)
    batimento_em: Mapped[datetime | None] = mapped_column("BatimentoEm", DataHora)
    fim_em: Mapped[datetime | None] = mapped_column("FimEm", DataHora)
    mensagem: Mapped[str | None] = mapped_column("Mensagem", UnicodeText)

    integracao: Mapped[IntegracaoCliente] = relationship()
    processamentos: Mapped[list["IntegracaoProcessamento"]] = relationship(back_populates="execucao")


class IntegracaoExecucaoEtapa(Base):
    """O que a execução foi fazendo, para acompanhamento no painel. Nunca guarda conteúdo de arquivo."""

    __tablename__ = "IntegracaoExecucaoEtapas"

    id: Mapped[int] = mapped_column(
        "IntegracaoExecucaoEtapa_ID", BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    execucao_id: Mapped[int] = mapped_column(
        "IntegracaoExecucao_ID", ForeignKey("IntegracaoExecucoes.IntegracaoExecucao_ID"), index=True
    )
    ocorrido_em: Mapped[datetime] = mapped_column("OcorridoEm", DataHora, default=agora)
    nivel: Mapped[str] = mapped_column("Nivel", String(20))
    mensagem: Mapped[str] = mapped_column("Mensagem", Unicode(500))


class IntegracaoArquivo(Base):
    """Arquivo original capturado. Uma linha por captura; o conteúdo fica no armazenamento."""

    __tablename__ = "IntegracaoArquivos"
    __table_args__ = (
        _dominio("Status", StatusArquivo, "CK_IntegracaoArquivos_Status"),
        Index("IX_IntegracaoArquivos_Hash", "IntegracaoCliente_ID", "HashSha256"),
        Index(
            "IX_IntegracaoArquivos_ChaveOrigem",
            "IntegracaoOrigem_ID",
            "ChaveOrigemHash",
            "HashSha256",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column("IntegracaoArquivo_ID", Integer, primary_key=True)
    integracao_id: Mapped[int] = mapped_column(
        "IntegracaoCliente_ID", ForeignKey("IntegracaoClientes.IntegracaoCliente_ID")
    )
    origem_id: Mapped[int] = mapped_column(
        "IntegracaoOrigem_ID", ForeignKey("IntegracaoOrigens.IntegracaoOrigem_ID")
    )
    execucao_id: Mapped[int] = mapped_column(
        "IntegracaoExecucao_ID", ForeignKey("IntegracaoExecucoes.IntegracaoExecucao_ID")
    )
    nome: Mapped[str] = mapped_column("Nome", Unicode(400))
    chave_origem_hash: Mapped[str] = mapped_column("ChaveOrigemHash", String(64))
    caminho_origem: Mapped[str] = mapped_column("CaminhoOrigem", UnicodeText)
    tamanho: Mapped[int] = mapped_column("Tamanho", BigInteger)
    hash_sha256: Mapped[str] = mapped_column("HashSha256", String(64))
    caminho: Mapped[str] = mapped_column("Caminho", UnicodeText)
    recebido_em: Mapped[datetime] = mapped_column("RecebidoEm", DataHora, default=agora)
    status: Mapped[str] = mapped_column("Status", String(20), default=StatusArquivo.BAIXADO)
    mensagem: Mapped[str | None] = mapped_column("Mensagem", UnicodeText)
    duplicado_de_id: Mapped[int | None] = mapped_column(
        "DuplicadoDe_ID", ForeignKey("IntegracaoArquivos.IntegracaoArquivo_ID")
    )

    integracao: Mapped[IntegracaoCliente] = relationship()
    processamentos: Mapped[list["IntegracaoProcessamento"]] = relationship(back_populates="arquivo")


class IntegracaoProcessamento(Base):
    """Resultado de um arquivo em uma execução. Reprocessar cria outra linha, sem alterar a anterior."""

    __tablename__ = "IntegracaoProcessamentos"
    __table_args__ = (
        _dominio("Status", StatusArquivo, "CK_IntegracaoProcessamentos_Status"),
        UniqueConstraint(
            "IntegracaoExecucao_ID", "IntegracaoArquivo_ID", name="UQ_Processamentos_ExecArquivo"
        ),
    )

    id: Mapped[int] = mapped_column("IntegracaoProcessamento_ID", Integer, primary_key=True)
    execucao_id: Mapped[int] = mapped_column(
        "IntegracaoExecucao_ID", ForeignKey("IntegracaoExecucoes.IntegracaoExecucao_ID")
    )
    arquivo_id: Mapped[int] = mapped_column(
        "IntegracaoArquivo_ID", ForeignKey("IntegracaoArquivos.IntegracaoArquivo_ID"), index=True
    )
    layout_id: Mapped[int | None] = mapped_column(
        "IntegracaoLayout_ID", ForeignKey("IntegracaoLayouts.IntegracaoLayout_ID")
    )
    status: Mapped[str] = mapped_column("Status", String(20))
    lidos: Mapped[int] = mapped_column("Lidos", Integer, default=0)
    aceitos: Mapped[int] = mapped_column("Aceitos", Integer, default=0)
    rejeitados: Mapped[int] = mapped_column("Rejeitados", Integer, default=0)
    descartados: Mapped[int] = mapped_column("Descartados", Integer, default=0)
    mensagem: Mapped[str | None] = mapped_column("Mensagem", UnicodeText)
    parametros_json: Mapped[str] = mapped_column("ParametrosEfetivosJson", UnicodeText)
    caminho_rejeicoes: Mapped[str | None] = mapped_column("CaminhoRejeicoes", UnicodeText)
    caminho_manifesto: Mapped[str | None] = mapped_column("CaminhoManifesto", UnicodeText)
    criado_em: Mapped[datetime] = mapped_column("CriadoEm", DataHora, default=agora)

    execucao: Mapped[IntegracaoExecucao] = relationship(back_populates="processamentos")
    arquivo: Mapped[IntegracaoArquivo] = relationship(back_populates="processamentos")
    layout: Mapped[IntegracaoLayout | None] = relationship()
    saida: Mapped["IntegracaoSaida | None"] = relationship(back_populates="processamento")


class IntegracaoRegistroErro(Base):
    __tablename__ = "IntegracaoRegistrosErros"

    id: Mapped[int] = mapped_column(
        "IntegracaoRegistroErro_ID", BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    processamento_id: Mapped[int] = mapped_column(
        "IntegracaoProcessamento_ID",
        ForeignKey("IntegracaoProcessamentos.IntegracaoProcessamento_ID"),
        index=True,
    )
    linha: Mapped[int] = mapped_column("Linha", Integer)
    campo: Mapped[str | None] = mapped_column("Campo", Unicode(200))
    valor_mascarado: Mapped[str | None] = mapped_column("ValorMascarado", Unicode(50))
    codigo: Mapped[str] = mapped_column("Codigo", String(40))
    descricao: Mapped[str] = mapped_column("Descricao", Unicode(500))
    severidade: Mapped[str] = mapped_column("Severidade", String(10))


class IntegracaoSaida(Base):
    __tablename__ = "IntegracaoSaidas"
    __table_args__ = (_dominio("Status", StatusSaida, "CK_IntegracaoSaidas_Status"),)

    id: Mapped[int] = mapped_column("IntegracaoSaida_ID", Integer, primary_key=True)
    processamento_id: Mapped[int] = mapped_column(
        "IntegracaoProcessamento_ID",
        ForeignKey("IntegracaoProcessamentos.IntegracaoProcessamento_ID"),
        unique=True,
    )
    caminho: Mapped[str] = mapped_column("Caminho", UnicodeText)
    hash_sha256: Mapped[str] = mapped_column("HashSha256", String(64))
    quantidade: Mapped[int] = mapped_column("Quantidade", Integer)
    status: Mapped[str] = mapped_column("Status", String(30), default=StatusSaida.AGUARDANDO_IMPORTACAO)
    gerada_em: Mapped[datetime] = mapped_column("GeradaEm", DataHora, default=agora)
    baixada_em: Mapped[datetime | None] = mapped_column("BaixadaEm", DataHora)
    atualizada_em: Mapped[datetime | None] = mapped_column("AtualizadaEm", DataHora)
    atualizada_por: Mapped[str | None] = mapped_column("AtualizadaPor", Unicode(100))

    processamento: Mapped[IntegracaoProcessamento] = relationship(back_populates="saida")


class ImportacaoBatimento(StrEnum):
    IMPORTADA = "IMPORTADA"
    NAO_IMPORTADA = "NAO_IMPORTADA"


class IntegracaoBatimento(Base):
    """Pedido de batimento de um cliente. O resumo só tem quantidades, avisos e nomes de arquivo."""

    __tablename__ = "IntegracaoBatimentos"
    __table_args__ = (
        _dominio("Status", StatusExecucao, "CK_IntegracaoBatimentos_Status"),
        Index("IX_IntegracaoBatimentos_Cliente", "IntegracaoCliente_ID", "Dia"),
    )

    id: Mapped[int] = mapped_column("IntegracaoBatimento_ID", Integer, primary_key=True)
    integracao_id: Mapped[int] = mapped_column(
        "IntegracaoCliente_ID", ForeignKey("IntegracaoClientes.IntegracaoCliente_ID")
    )
    dia: Mapped[date] = mapped_column("Dia", Date)
    status: Mapped[str] = mapped_column("Status", String(30), default=StatusExecucao.AGUARDANDO)
    confirmar_data: Mapped[bool] = mapped_column("ConfirmarData", Boolean, default=False)
    autorizar_inclusao: Mapped[bool] = mapped_column("AutorizarInclusao", Boolean, default=False)
    autorizar_devolucao: Mapped[bool] = mapped_column("AutorizarDevolucao", Boolean, default=False)
    refazer: Mapped[bool] = mapped_column("Refazer", Boolean, default=False)
    permitir_reimportacao: Mapped[bool] = mapped_column(
        "PermitirReimportacao", Boolean, default=False, server_default=text("0")
    )
    solicitado_por: Mapped[str] = mapped_column("SolicitadoPor", Unicode(100))
    criado_em: Mapped[datetime] = mapped_column("CriadoEm", DataHora, default=agora)
    inicio_em: Mapped[datetime | None] = mapped_column("InicioEm", DataHora)
    sinal_em: Mapped[datetime | None] = mapped_column("SinalEm", DataHora)
    fim_em: Mapped[datetime | None] = mapped_column("FimEm", DataHora)
    etapa: Mapped[str | None] = mapped_column("Etapa", Unicode(200))
    mensagem: Mapped[str | None] = mapped_column("Mensagem", UnicodeText)
    resumo_json: Mapped[str | None] = mapped_column("ResumoJson", UnicodeText)
    baixado_em: Mapped[datetime | None] = mapped_column("BaixadoEm", DataHora)
    importacao: Mapped[str | None] = mapped_column("Importacao", String(20))  # vazio: ninguém informou

    integracao: Mapped[IntegracaoCliente] = relationship()

    @property
    def ativo(self) -> bool:
        return self.status in (StatusExecucao.AGUARDANDO, StatusExecucao.EXECUTANDO)


class IntegracaoRegrasBatimento(Base):
    """Regras do batimento de um cliente. A versão 0 é o rascunho; as outras não mudam mais."""

    __tablename__ = "IntegracaoRegrasBatimento"
    __table_args__ = (
        UniqueConstraint("IntegracaoCliente_ID", "Versao", name="UQ_IntegracaoRegrasBatimento_Versao"),
    )

    id: Mapped[int] = mapped_column("IntegracaoRegrasBatimento_ID", Integer, primary_key=True)
    integracao_id: Mapped[int] = mapped_column(
        "IntegracaoCliente_ID", ForeignKey("IntegracaoClientes.IntegracaoCliente_ID")
    )
    versao: Mapped[int] = mapped_column("Versao", Integer)
    conteudo_json: Mapped[str] = mapped_column("ConteudoJson", UnicodeText)
    # Aumenta a cada gravação: impede que duas pessoas sobrescrevam o trabalho uma da outra.
    revisao: Mapped[int] = mapped_column("Revisao", Integer, default=1)
    atualizado_em: Mapped[datetime] = mapped_column("AtualizadoEm", DataHora, default=agora)
    atualizado_por: Mapped[str] = mapped_column("AtualizadoPor", Unicode(100))


class IntegracaoHistorico(Base):
    __tablename__ = "IntegracaoHistorico"

    id: Mapped[int] = mapped_column("IntegracaoHistorico_ID", Integer, primary_key=True)
    integracao_id: Mapped[int | None] = mapped_column(
        "IntegracaoCliente_ID", ForeignKey("IntegracaoClientes.IntegracaoCliente_ID"), index=True
    )
    ocorrido_em: Mapped[datetime] = mapped_column("OcorridoEm", DataHora, default=agora)
    usuario: Mapped[str] = mapped_column("Usuario", Unicode(100))
    evento: Mapped[str] = mapped_column("Evento", String(60))
    detalhe_json: Mapped[str] = mapped_column("DetalheJson", UnicodeText)


class IntegracaoUsuario(Base):
    __tablename__ = "IntegracaoUsuarios"
    __table_args__ = (_dominio("Perfil", Perfil, "CK_IntegracaoUsuarios_Perfil"),)

    id: Mapped[int] = mapped_column("IntegracaoUsuario_ID", Integer, primary_key=True)
    login: Mapped[str] = mapped_column("Login", String(60), unique=True)
    senha_hash: Mapped[str] = mapped_column("SenhaHash", String(200))
    perfil: Mapped[str] = mapped_column("Perfil", String(20))
    ativo: Mapped[bool] = mapped_column("Ativo", Boolean, default=True)

    @property
    def pode_operar(self) -> bool:
        return self.perfil in (Perfil.OPERADOR, Perfil.ADMINISTRADOR)

    @property
    def administra(self) -> bool:
        return self.perfil == Perfil.ADMINISTRADOR
