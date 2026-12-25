-- Relaciona IntegracaoClientes ao cadastro existente dbo.Pessoas (seção 6.1 do levantamento).
-- Execute somente se as tabelas de integração estiverem no mesmo banco de dbo.Pessoas.
-- O DDL de Pessoas não foi fornecido: o script confere o tipo de Pessoas_ID e para se não for INT.
SET XACT_ABORT ON;

IF OBJECT_ID(N'dbo.Pessoas', N'U') IS NULL
    THROW 50001, N'dbo.Pessoas não existe neste banco. A FK não foi criada.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.columns
    WHERE object_id = OBJECT_ID(N'dbo.Pessoas')
      AND name = N'Pessoas_ID'
      AND system_type_id = TYPE_ID(N'int')
)
    THROW 50002, N'Pessoas_ID não é INT. Ajuste modelos.py e gere o DDL de novo antes de criar a FK.', 1;

ALTER TABLE dbo.IntegracaoClientes WITH CHECK
    ADD CONSTRAINT FK_IntegracaoClientes_Pessoas
    FOREIGN KEY (Pessoas_ID) REFERENCES dbo.Pessoas (Pessoas_ID);
