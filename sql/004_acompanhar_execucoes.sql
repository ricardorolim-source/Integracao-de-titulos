-- Só para bancos criados antes da tela de andamento das execuções
-- (sem a tabela IntegracaoExecucaoEtapas). Em banco novo, execute apenas o 001.
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET XACT_ABORT ON;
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
