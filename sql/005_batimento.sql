-- Só para bancos criados antes da tela do batimento (sem a tabela IntegracaoBatimentos).
-- Em banco novo, execute apenas o 001.
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET XACT_ABORT ON;
GO

CREATE TABLE [IntegracaoBatimentos] (
	[IntegracaoBatimento_ID] INTEGER NOT NULL IDENTITY,
	[Dia] DATE NOT NULL,
	[Status] VARCHAR(30) NOT NULL,
	[ConfirmarData] BIT NOT NULL,
	[AutorizarInclusao] BIT NOT NULL,
	[AutorizarDevolucao] BIT NOT NULL,
	[Refazer] BIT NOT NULL,
	[SolicitadoPor] NVARCHAR(100) NOT NULL,
	[CriadoEm] DATETIME2(0) NOT NULL,
	[InicioEm] DATETIME2(0) NULL,
	[SinalEm] DATETIME2(0) NULL,
	[FimEm] DATETIME2(0) NULL,
	[Etapa] NVARCHAR(200) NULL,
	[Mensagem] NVARCHAR(max) NULL,
	[ResumoJson] NVARCHAR(max) NULL,
	PRIMARY KEY ([IntegracaoBatimento_ID]),
	CONSTRAINT [CK_IntegracaoBatimentos_Status] CHECK (Status IN ('AGUARDANDO', 'EXECUTANDO', 'SUCESSO', 'SUCESSO_COM_REJEICOES', 'ERRO', 'CANCELADA'))
)
GO

CREATE INDEX [ix_IntegracaoBatimentos_Dia] ON [IntegracaoBatimentos] ([Dia])
GO
