-- Só para bancos criados antes das regras do batimento por cliente (sem a tabela IntegracaoRegrasBatimento).
-- Em banco novo, execute apenas o 001.
-- Depois, um administrador cadastra as regras de cada cliente no painel: sem elas não há batimento.
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET XACT_ABORT ON;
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
