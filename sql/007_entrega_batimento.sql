-- Só para bancos criados antes da trava de refazer o batimento (IntegracaoBatimentos sem a coluna BaixadoEm).
-- Em banco novo, execute apenas o 001. Pare o painel e o agendador antes.
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET XACT_ABORT ON;
GO

-- As duas partes numa transação só: se a segunda falhar, as colunas também não ficam e dá para repetir.
BEGIN TRANSACTION
GO

ALTER TABLE [IntegracaoBatimentos] ADD
	[BaixadoEm] DATETIME2(0) NULL,
	[Importacao] VARCHAR(20) NULL,
	[PermitirReimportacao] BIT NOT NULL DEFAULT 0
GO

-- Os downloads antigos estão no histórico. Na dúvida sobre o arquivo, contam: refazer pedirá confirmação.
UPDATE b SET [BaixadoEm] = h.[Em]
FROM [IntegracaoBatimentos] b
JOIN (
	SELECT CAST(JSON_VALUE([DetalheJson], '$.batimento_id') AS INTEGER) AS [Batimento], MAX([OcorridoEm]) AS [Em]
	FROM [IntegracaoHistorico]
	WHERE [Evento] = 'BATIMENTO_BAIXADO'
	GROUP BY CAST(JSON_VALUE([DetalheJson], '$.batimento_id') AS INTEGER)
) h ON h.[Batimento] = b.[IntegracaoBatimento_ID]

COMMIT TRANSACTION
GO
