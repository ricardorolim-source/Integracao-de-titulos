-- Só para bancos criados antes da tela do batimento (sem a tabela IntegracaoBatimentos).
-- Em banco novo, execute apenas o 001.
-- Se a tabela já existir sem a coluna IntegracaoCliente_ID (versão anterior do batimento), guarde o que
-- precisar dela, apague-a (DROP TABLE IntegracaoBatimentos) e execute este script.
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET XACT_ABORT ON;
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
