-- Gerado por: integracao gerar-ddl. Não edite à mão; altere modelos.py e gere de novo.
-- Os índices filtrados exigem QUOTED_IDENTIFIER ON.
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET XACT_ABORT ON;
GO

CREATE TABLE [IntegracaoClientes] (
	[IntegracaoCliente_ID] INTEGER NOT NULL IDENTITY,
	[Pessoas_ID] INTEGER NOT NULL,
	[Codigo] VARCHAR(60) NOT NULL,
	[Nome] NVARCHAR(200) NOT NULL,
	[Descricao] NVARCHAR(max) NULL,
	[Ativo] BIT NOT NULL,
	[CriadoEm] DATETIME2(0) NOT NULL,
	PRIMARY KEY ([IntegracaoCliente_ID]),
	UNIQUE ([Codigo])
)
GO

CREATE INDEX [ix_IntegracaoClientes_Pessoas_ID] ON [IntegracaoClientes] ([Pessoas_ID])
GO

CREATE TABLE [IntegracaoUsuarios] (
	[IntegracaoUsuario_ID] INTEGER NOT NULL IDENTITY,
	[Login] VARCHAR(60) NOT NULL,
	[SenhaHash] VARCHAR(200) NOT NULL,
	[Perfil] VARCHAR(20) NOT NULL,
	[Ativo] BIT NOT NULL,
	PRIMARY KEY ([IntegracaoUsuario_ID]),
	CONSTRAINT [CK_IntegracaoUsuarios_Perfil] CHECK (Perfil IN ('CONSULTA', 'OPERADOR', 'ADMINISTRADOR')),
	UNIQUE ([Login])
)
GO

CREATE TABLE [IntegracaoAgendamentos] (
	[IntegracaoAgendamento_ID] INTEGER NOT NULL IDENTITY,
	[IntegracaoCliente_ID] INTEGER NOT NULL,
	[ParametrosJson] NVARCHAR(max) NOT NULL,
	[ProximaExecucao] DATETIME2(0) NOT NULL,
	[Ativo] BIT NOT NULL,
	PRIMARY KEY ([IntegracaoAgendamento_ID]),
	UNIQUE ([IntegracaoCliente_ID]),
	FOREIGN KEY([IntegracaoCliente_ID]) REFERENCES [IntegracaoClientes] ([IntegracaoCliente_ID])
)
GO

CREATE INDEX [ix_IntegracaoAgendamentos_ProximaExecucao] ON [IntegracaoAgendamentos] ([ProximaExecucao])
GO

CREATE TABLE [IntegracaoBatimentos] (
	[IntegracaoBatimento_ID] INTEGER NOT NULL IDENTITY,
	[IntegracaoCliente_ID] INTEGER NOT NULL,
	[Dia] DATE NOT NULL,
	[Status] VARCHAR(30) NOT NULL,
	[ConfirmarData] BIT NOT NULL,
	[AutorizarInclusao] BIT NOT NULL,
	[AutorizarDevolucao] BIT NOT NULL,
	[Refazer] BIT NOT NULL,
	[PermitirReimportacao] BIT NOT NULL DEFAULT 0,
	[SolicitadoPor] NVARCHAR(100) NOT NULL,
	[CriadoEm] DATETIME2(0) NOT NULL,
	[InicioEm] DATETIME2(0) NULL,
	[SinalEm] DATETIME2(0) NULL,
	[FimEm] DATETIME2(0) NULL,
	[Etapa] NVARCHAR(200) NULL,
	[Mensagem] NVARCHAR(max) NULL,
	[ResumoJson] NVARCHAR(max) NULL,
	[BaixadoEm] DATETIME2(0) NULL,
	[Importacao] VARCHAR(20) NULL,
	PRIMARY KEY ([IntegracaoBatimento_ID]),
	CONSTRAINT [CK_IntegracaoBatimentos_Status] CHECK (Status IN ('AGUARDANDO', 'EXECUTANDO', 'SUCESSO', 'SUCESSO_COM_REJEICOES', 'ERRO', 'CANCELADA')),
	FOREIGN KEY([IntegracaoCliente_ID]) REFERENCES [IntegracaoClientes] ([IntegracaoCliente_ID])
)
GO

CREATE INDEX [IX_IntegracaoBatimentos_Cliente] ON [IntegracaoBatimentos] ([IntegracaoCliente_ID], [Dia])
GO

CREATE TABLE [IntegracaoDestinos] (
	[IntegracaoDestino_ID] INTEGER NOT NULL IDENTITY,
	[IntegracaoCliente_ID] INTEGER NOT NULL,
	[ContratoJson] NVARCHAR(max) NOT NULL,
	[Homologado] BIT NOT NULL,
	PRIMARY KEY ([IntegracaoDestino_ID]),
	UNIQUE ([IntegracaoCliente_ID]),
	FOREIGN KEY([IntegracaoCliente_ID]) REFERENCES [IntegracaoClientes] ([IntegracaoCliente_ID])
)
GO

CREATE TABLE [IntegracaoHistorico] (
	[IntegracaoHistorico_ID] INTEGER NOT NULL IDENTITY,
	[IntegracaoCliente_ID] INTEGER NULL,
	[OcorridoEm] DATETIME2(0) NOT NULL,
	[Usuario] NVARCHAR(100) NOT NULL,
	[Evento] VARCHAR(60) NOT NULL,
	[DetalheJson] NVARCHAR(max) NOT NULL,
	PRIMARY KEY ([IntegracaoHistorico_ID]),
	FOREIGN KEY([IntegracaoCliente_ID]) REFERENCES [IntegracaoClientes] ([IntegracaoCliente_ID])
)
GO

CREATE INDEX [ix_IntegracaoHistorico_IntegracaoCliente_ID] ON [IntegracaoHistorico] ([IntegracaoCliente_ID])
GO

CREATE TABLE [IntegracaoLayouts] (
	[IntegracaoLayout_ID] INTEGER NOT NULL IDENTITY,
	[IntegracaoCliente_ID] INTEGER NOT NULL,
	[Nome] VARCHAR(60) NOT NULL,
	[Versao] INTEGER NOT NULL,
	[Formato] VARCHAR(20) NOT NULL,
	[VigenciaInicio] DATE NOT NULL,
	[VigenciaFim] DATE NULL,
	[Rejeicao] VARCHAR(10) NOT NULL,
	[ParametrosJson] NVARCHAR(max) NOT NULL,
	[HashConteudo] VARCHAR(64) NOT NULL,
	[CriadoEm] DATETIME2(0) NOT NULL,
	PRIMARY KEY ([IntegracaoLayout_ID]),
	CONSTRAINT [UQ_IntegracaoLayouts_Versao] UNIQUE ([IntegracaoCliente_ID], [Nome], [Versao]),
	FOREIGN KEY([IntegracaoCliente_ID]) REFERENCES [IntegracaoClientes] ([IntegracaoCliente_ID])
)
GO

CREATE TABLE [IntegracaoOrigens] (
	[IntegracaoOrigem_ID] INTEGER NOT NULL IDENTITY,
	[IntegracaoCliente_ID] INTEGER NOT NULL,
	[Nome] VARCHAR(60) NOT NULL,
	[Tipo] VARCHAR(20) NOT NULL,
	[CredencialRef] VARCHAR(60) NULL,
	[ParametrosJson] NVARCHAR(max) NOT NULL,
	[Ativo] BIT NOT NULL,
	PRIMARY KEY ([IntegracaoOrigem_ID]),
	CONSTRAINT [UQ_IntegracaoOrigens_Nome] UNIQUE ([IntegracaoCliente_ID], [Nome]),
	FOREIGN KEY([IntegracaoCliente_ID]) REFERENCES [IntegracaoClientes] ([IntegracaoCliente_ID])
)
GO

CREATE TABLE [IntegracaoRascunhos] (
	[IntegracaoRascunho_ID] INTEGER NOT NULL IDENTITY,
	[IntegracaoCliente_ID] INTEGER NOT NULL,
	[Nome] VARCHAR(60) NOT NULL,
	[ConteudoJson] NVARCHAR(max) NOT NULL,
	[Revisao] INTEGER NOT NULL,
	[AtualizadoEm] DATETIME2(0) NOT NULL,
	[AtualizadoPor] NVARCHAR(100) NOT NULL,
	PRIMARY KEY ([IntegracaoRascunho_ID]),
	CONSTRAINT [UQ_IntegracaoRascunhos_Nome] UNIQUE ([IntegracaoCliente_ID], [Nome]),
	FOREIGN KEY([IntegracaoCliente_ID]) REFERENCES [IntegracaoClientes] ([IntegracaoCliente_ID])
)
GO

CREATE TABLE [IntegracaoRegrasBatimento] (
	[IntegracaoRegrasBatimento_ID] INTEGER NOT NULL IDENTITY,
	[IntegracaoCliente_ID] INTEGER NOT NULL,
	[Versao] INTEGER NOT NULL,
	[ConteudoJson] NVARCHAR(max) NOT NULL,
	[Revisao] INTEGER NOT NULL,
	[AtualizadoEm] DATETIME2(0) NOT NULL,
	[AtualizadoPor] NVARCHAR(100) NOT NULL,
	PRIMARY KEY ([IntegracaoRegrasBatimento_ID]),
	CONSTRAINT [UQ_IntegracaoRegrasBatimento_Versao] UNIQUE ([IntegracaoCliente_ID], [Versao]),
	FOREIGN KEY([IntegracaoCliente_ID]) REFERENCES [IntegracaoClientes] ([IntegracaoCliente_ID])
)
GO

CREATE TABLE [IntegracaoExecucoes] (
	[IntegracaoExecucao_ID] INTEGER NOT NULL IDENTITY,
	[IntegracaoCliente_ID] INTEGER NOT NULL,
	[Tipo] VARCHAR(20) NOT NULL,
	[Status] VARCHAR(30) NOT NULL,
	[SolicitadoPor] NVARCHAR(100) NOT NULL,
	[Motivo] NVARCHAR(500) NULL,
	[ArquivoReprocessar_ID] INTEGER NULL,
	[LayoutForcado_ID] INTEGER NULL,
	[PermitirReimportacao] BIT NOT NULL,
	[CriadoEm] DATETIME2(0) NOT NULL,
	[InicioEm] DATETIME2(0) NULL,
	[BatimentoEm] DATETIME2(0) NULL,
	[FimEm] DATETIME2(0) NULL,
	[Mensagem] NVARCHAR(max) NULL,
	PRIMARY KEY ([IntegracaoExecucao_ID]),
	CONSTRAINT [CK_IntegracaoExecucoes_Status] CHECK (Status IN ('AGUARDANDO', 'EXECUTANDO', 'SUCESSO', 'SUCESSO_COM_REJEICOES', 'ERRO', 'CANCELADA')),
	CONSTRAINT [CK_IntegracaoExecucoes_Tipo] CHECK (Tipo IN ('AGENDADA', 'MANUAL', 'REPROCESSAMENTO')),
	FOREIGN KEY([IntegracaoCliente_ID]) REFERENCES [IntegracaoClientes] ([IntegracaoCliente_ID]),
	FOREIGN KEY([LayoutForcado_ID]) REFERENCES [IntegracaoLayouts] ([IntegracaoLayout_ID])
)
GO

CREATE INDEX [IX_IntegracaoExecucoes_Status] ON [IntegracaoExecucoes] ([Status])
GO

CREATE UNIQUE INDEX [UX_IntegracaoExecucoes_Executando] ON [IntegracaoExecucoes] ([IntegracaoCliente_ID]) WHERE Status = 'EXECUTANDO'
GO

CREATE TABLE [IntegracaoLayoutCampos] (
	[IntegracaoLayoutCampo_ID] INTEGER NOT NULL IDENTITY,
	[IntegracaoLayout_ID] INTEGER NOT NULL,
	[Ordem] INTEGER NOT NULL,
	[CampoDestino] VARCHAR(60) NOT NULL,
	[FonteJson] NVARCHAR(max) NOT NULL,
	[Obrigatorio] BIT NOT NULL,
	[ValorPadrao] NVARCHAR(300) NULL,
	PRIMARY KEY ([IntegracaoLayoutCampo_ID]),
	CONSTRAINT [UQ_LayoutCampos_Destino] UNIQUE ([IntegracaoLayout_ID], [CampoDestino]),
	FOREIGN KEY([IntegracaoLayout_ID]) REFERENCES [IntegracaoLayouts] ([IntegracaoLayout_ID])
)
GO

CREATE TABLE [IntegracaoRegras] (
	[IntegracaoRegra_ID] INTEGER NOT NULL IDENTITY,
	[IntegracaoLayout_ID] INTEGER NOT NULL,
	[CampoDestino] VARCHAR(60) NOT NULL,
	[Ordem] INTEGER NOT NULL,
	[Tipo] VARCHAR(30) NOT NULL,
	[Severidade] VARCHAR(10) NOT NULL,
	[ParametrosJson] NVARCHAR(max) NOT NULL,
	PRIMARY KEY ([IntegracaoRegra_ID]),
	CONSTRAINT [UQ_IntegracaoRegras_Ordem] UNIQUE ([IntegracaoLayout_ID], [CampoDestino], [Ordem]),
	FOREIGN KEY([IntegracaoLayout_ID]) REFERENCES [IntegracaoLayouts] ([IntegracaoLayout_ID])
)
GO

CREATE TABLE [IntegracaoArquivos] (
	[IntegracaoArquivo_ID] INTEGER NOT NULL IDENTITY,
	[IntegracaoCliente_ID] INTEGER NOT NULL,
	[IntegracaoOrigem_ID] INTEGER NOT NULL,
	[IntegracaoExecucao_ID] INTEGER NOT NULL,
	[Nome] NVARCHAR(400) NOT NULL,
	[ChaveOrigemHash] VARCHAR(64) NOT NULL,
	[CaminhoOrigem] NVARCHAR(max) NOT NULL,
	[Tamanho] BIGINT NOT NULL,
	[HashSha256] VARCHAR(64) NOT NULL,
	[Caminho] NVARCHAR(max) NOT NULL,
	[RecebidoEm] DATETIME2(0) NOT NULL,
	[Status] VARCHAR(20) NOT NULL,
	[Mensagem] NVARCHAR(max) NULL,
	[DuplicadoDe_ID] INTEGER NULL,
	PRIMARY KEY ([IntegracaoArquivo_ID]),
	CONSTRAINT [CK_IntegracaoArquivos_Status] CHECK (Status IN ('BAIXADO', 'EM_ANALISE', 'PROCESSADO', 'REJEITADO', 'DUPLICADO', 'ERRO')),
	FOREIGN KEY([IntegracaoCliente_ID]) REFERENCES [IntegracaoClientes] ([IntegracaoCliente_ID]),
	FOREIGN KEY([IntegracaoOrigem_ID]) REFERENCES [IntegracaoOrigens] ([IntegracaoOrigem_ID]),
	FOREIGN KEY([IntegracaoExecucao_ID]) REFERENCES [IntegracaoExecucoes] ([IntegracaoExecucao_ID]),
	FOREIGN KEY([DuplicadoDe_ID]) REFERENCES [IntegracaoArquivos] ([IntegracaoArquivo_ID])
)
GO

CREATE UNIQUE INDEX [IX_IntegracaoArquivos_ChaveOrigem] ON [IntegracaoArquivos] ([IntegracaoOrigem_ID], [ChaveOrigemHash], [HashSha256])
GO

CREATE INDEX [IX_IntegracaoArquivos_Hash] ON [IntegracaoArquivos] ([IntegracaoCliente_ID], [HashSha256])
GO

CREATE TABLE [IntegracaoExecucaoEtapas] (
	[IntegracaoExecucaoEtapa_ID] BIGINT NOT NULL IDENTITY,
	[IntegracaoExecucao_ID] INTEGER NOT NULL,
	[OcorridoEm] DATETIME2(0) NOT NULL,
	[Nivel] VARCHAR(20) NOT NULL,
	[Mensagem] NVARCHAR(500) NOT NULL,
	PRIMARY KEY ([IntegracaoExecucaoEtapa_ID]),
	FOREIGN KEY([IntegracaoExecucao_ID]) REFERENCES [IntegracaoExecucoes] ([IntegracaoExecucao_ID])
)
GO

CREATE INDEX [ix_IntegracaoExecucaoEtapas_IntegracaoExecucao_ID] ON [IntegracaoExecucaoEtapas] ([IntegracaoExecucao_ID])
GO

CREATE TABLE [IntegracaoProcessamentos] (
	[IntegracaoProcessamento_ID] INTEGER NOT NULL IDENTITY,
	[IntegracaoExecucao_ID] INTEGER NOT NULL,
	[IntegracaoArquivo_ID] INTEGER NOT NULL,
	[IntegracaoLayout_ID] INTEGER NULL,
	[Status] VARCHAR(20) NOT NULL,
	[Lidos] INTEGER NOT NULL,
	[Aceitos] INTEGER NOT NULL,
	[Rejeitados] INTEGER NOT NULL,
	[Descartados] INTEGER NOT NULL,
	[Mensagem] NVARCHAR(max) NULL,
	[ParametrosEfetivosJson] NVARCHAR(max) NOT NULL,
	[CaminhoRejeicoes] NVARCHAR(max) NULL,
	[CaminhoManifesto] NVARCHAR(max) NULL,
	[CriadoEm] DATETIME2(0) NOT NULL,
	PRIMARY KEY ([IntegracaoProcessamento_ID]),
	CONSTRAINT [CK_IntegracaoProcessamentos_Status] CHECK (Status IN ('BAIXADO', 'EM_ANALISE', 'PROCESSADO', 'REJEITADO', 'DUPLICADO', 'ERRO')),
	CONSTRAINT [UQ_Processamentos_ExecArquivo] UNIQUE ([IntegracaoExecucao_ID], [IntegracaoArquivo_ID]),
	FOREIGN KEY([IntegracaoExecucao_ID]) REFERENCES [IntegracaoExecucoes] ([IntegracaoExecucao_ID]),
	FOREIGN KEY([IntegracaoArquivo_ID]) REFERENCES [IntegracaoArquivos] ([IntegracaoArquivo_ID]),
	FOREIGN KEY([IntegracaoLayout_ID]) REFERENCES [IntegracaoLayouts] ([IntegracaoLayout_ID])
)
GO

CREATE INDEX [ix_IntegracaoProcessamentos_IntegracaoArquivo_ID] ON [IntegracaoProcessamentos] ([IntegracaoArquivo_ID])
GO

CREATE TABLE [IntegracaoRegistrosErros] (
	[IntegracaoRegistroErro_ID] BIGINT NOT NULL IDENTITY,
	[IntegracaoProcessamento_ID] INTEGER NOT NULL,
	[Linha] INTEGER NOT NULL,
	[Campo] NVARCHAR(200) NULL,
	[ValorMascarado] NVARCHAR(50) NULL,
	[Codigo] VARCHAR(40) NOT NULL,
	[Descricao] NVARCHAR(500) NOT NULL,
	[Severidade] VARCHAR(10) NOT NULL,
	PRIMARY KEY ([IntegracaoRegistroErro_ID]),
	FOREIGN KEY([IntegracaoProcessamento_ID]) REFERENCES [IntegracaoProcessamentos] ([IntegracaoProcessamento_ID])
)
GO

CREATE INDEX [ix_IntegracaoRegistrosErros_IntegracaoProcessamento_ID] ON [IntegracaoRegistrosErros] ([IntegracaoProcessamento_ID])
GO

CREATE TABLE [IntegracaoSaidas] (
	[IntegracaoSaida_ID] INTEGER NOT NULL IDENTITY,
	[IntegracaoProcessamento_ID] INTEGER NOT NULL,
	[Caminho] NVARCHAR(max) NOT NULL,
	[HashSha256] VARCHAR(64) NOT NULL,
	[Quantidade] INTEGER NOT NULL,
	[Status] VARCHAR(30) NOT NULL,
	[GeradaEm] DATETIME2(0) NOT NULL,
	[BaixadaEm] DATETIME2(0) NULL,
	[AtualizadaEm] DATETIME2(0) NULL,
	[AtualizadaPor] NVARCHAR(100) NULL,
	PRIMARY KEY ([IntegracaoSaida_ID]),
	CONSTRAINT [CK_IntegracaoSaidas_Status] CHECK (Status IN ('AGUARDANDO_IMPORTACAO', 'IMPORTADA', 'IMPORTACAO_COM_ERRO', 'CANCELADA')),
	UNIQUE ([IntegracaoProcessamento_ID]),
	FOREIGN KEY([IntegracaoProcessamento_ID]) REFERENCES [IntegracaoProcessamentos] ([IntegracaoProcessamento_ID])
)
GO

ALTER TABLE [IntegracaoExecucoes] ADD CONSTRAINT [FK_Execucoes_ArquivoReprocessar] FOREIGN KEY([ArquivoReprocessar_ID]) REFERENCES [IntegracaoArquivos] ([IntegracaoArquivo_ID])
GO
