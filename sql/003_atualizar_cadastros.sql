-- Só para bancos em que 001_criar_tabelas.sql foi executado antes das telas de cadastro
-- (sem a tabela IntegracaoRascunhos). Em banco novo, execute apenas o 001.
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET XACT_ABORT ON;
GO

ALTER TABLE [IntegracaoUsuarios] DROP CONSTRAINT [CK_IntegracaoUsuarios_Perfil]
GO

ALTER TABLE [IntegracaoUsuarios] ADD CONSTRAINT [CK_IntegracaoUsuarios_Perfil] CHECK (Perfil IN ('CONSULTA', 'OPERADOR', 'ADMINISTRADOR'))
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
