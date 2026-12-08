-- =====================================================================
-- BANCO DE DADOS: ASSISTPE (SQL Server Local)
-- PROJETO: Assistente Pessoal (ARPego) - Base Forte Desktop
-- =====================================================================

USE ASSISTPE;
GO

-- 1. Tabela de Projetos
IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'tb_projetos')
BEGIN
    CREATE TABLE tb_projetos (
        id INT IDENTITY(1,1) PRIMARY KEY,
        nome NVARCHAR(150) NOT NULL,
        sigla NVARCHAR(20),
        tipo NVARCHAR(50) DEFAULT 'Profissional'
    );
END
GO

-- 2. Tabela de Tarefas
IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'tb_tarefas')
BEGIN
    CREATE TABLE tb_tarefas (
        id INT IDENTITY(1,1) PRIMARY KEY,
        codigo NVARCHAR(20) NOT NULL UNIQUE,
        id_projeto INT NULL,
        titulo NVARCHAR(255) NOT NULL,
        tipo NVARCHAR(50) DEFAULT 'Profissional',
        prioridade NVARCHAR(50) DEFAULT 'Média',
        status NVARCHAR(50) DEFAULT 'Não iniciada',
        observacoes NVARCHAR(MAX) NULL,
        data_conclusao NVARCHAR(50) NULL,
        recorrencia_dias INT DEFAULT 0,
        data_recorrencia NVARCHAR(50) NULL,
        sync_pendente BIT DEFAULT 0,
        ultima_atualizacao DATETIME DEFAULT GETDATE(),
        CONSTRAINT FK_tb_tarefas_projetos FOREIGN KEY (id_projeto) REFERENCES tb_projetos(id)
    );
END
GO

-- Adicionar colunas se tabela já existia sem elas
IF NOT EXISTS (SELECT * FROM sys.columns WHERE object_id = OBJECT_ID('tb_tarefas') AND name = 'sync_pendente')
BEGIN
    ALTER TABLE tb_tarefas ADD sync_pendente BIT DEFAULT 0;
END
GO

IF NOT EXISTS (SELECT * FROM sys.columns WHERE object_id = OBJECT_ID('tb_tarefas') AND name = 'recorrencia_dias')
BEGIN
    ALTER TABLE tb_tarefas ADD recorrencia_dias INT DEFAULT 0;
END
GO

IF NOT EXISTS (SELECT * FROM sys.columns WHERE object_id = OBJECT_ID('tb_tarefas') AND name = 'data_recorrencia')
BEGIN
    ALTER TABLE tb_tarefas ADD data_recorrencia NVARCHAR(50) NULL;
END
GO

-- 3. Tabela de Histórico de Ações
IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'tb_historico')
BEGIN
    CREATE TABLE tb_historico (
        id INT IDENTITY(1,1) PRIMARY KEY,
        codigo_tarefa NVARCHAR(20) NULL,
        descricao NVARCHAR(MAX) NOT NULL,
        data_hora DATETIME DEFAULT GETDATE()
    );
END
GO

-- 4. Tabela de Credenciais Criptografadas (Vault Zero-Knowledge)
IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'tb_credenciais')
BEGIN
    CREATE TABLE tb_credenciais (
        id INT IDENTITY(1,1) PRIMARY KEY,
        categoria NVARCHAR(100) NOT NULL,
        titulo NVARCHAR(200) NOT NULL,
        usuario NVARCHAR(150) NULL,
        senha_cifrada NVARCHAR(MAX) NOT NULL,
        iv NVARCHAR(100) NOT NULL,
        salt NVARCHAR(100) NOT NULL,
        observacoes NVARCHAR(MAX) NULL,
        data_criacao DATETIME DEFAULT GETDATE()
    );
END
GO

-- 5. Tabela de Auditoria de Sincronização Local <-> Nuvem
IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'tb_sync_log')
BEGIN
    CREATE TABLE tb_sync_log (
        id INT IDENTITY(1,1) PRIMARY KEY,
        data_hora DATETIME DEFAULT GETDATE(),
        direcao NVARCHAR(20) NOT NULL, -- 'PUSH', 'PULL', 'FULL'
        itens_enviados INT DEFAULT 0,
        itens_recebidos INT DEFAULT 0,
        status NVARCHAR(50) NOT NULL,  -- 'SUCESSO', 'ERRO'
        mensagem NVARCHAR(MAX) NULL
    );
END
GO

-- 6. Índices de Performance
IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_tb_tarefas_codigo')
BEGIN
    CREATE INDEX IX_tb_tarefas_codigo ON tb_tarefas(codigo);
END
GO

IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_tb_tarefas_status')
BEGIN
    CREATE INDEX IX_tb_tarefas_status ON tb_tarefas(status);
END
GO

-- =====================================================================
-- 7. MÓDULO UNIFICADO: CLIENTES, APONTAMENTOS, DESPESAS E FECHAMENTO
--    (Migrado de IADBMNG para ASSISTPE)
-- =====================================================================

IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'Clientes')
BEGIN
    CREATE TABLE dbo.Clientes (
        Id INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        Nome NVARCHAR(150) NOT NULL,
        TipoPessoa CHAR(1) NOT NULL DEFAULT 'J',
        CpfCnpj VARCHAR(20) NULL,
        Email VARCHAR(100) NULL,
        Telefone VARCHAR(20) NULL,
        Endereco NVARCHAR(200) NULL,
        Cidade NVARCHAR(100) NULL,
        UF CHAR(2) NULL,
        DataCadastro DATETIME NOT NULL DEFAULT GETDATE(),
        Ativo BIT NOT NULL DEFAULT 1
    );
END
GO

IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'ApontamentosHoras')
BEGIN
    CREATE TABLE dbo.ApontamentosHoras (
        Id INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        ClienteId INT NULL,
        DataApontamento DATE NOT NULL,
        HoraInicio NVARCHAR(50) NULL,
        HoraFim NVARCHAR(50) NULL,
        HorasTrabalhadas FLOAT NOT NULL,
        Projeto NVARCHAR(100) NOT NULL,
        DescricaoTarefa NVARCHAR(MAX) NULL,
        StatusPsoffice VARCHAR(20) NOT NULL DEFAULT 'nao_lancado',
        Ano INT NOT NULL,
        DataCadastro DATETIME NOT NULL DEFAULT GETDATE(),
        CONSTRAINT FK_ApontamentosHoras_Clientes FOREIGN KEY (ClienteId) REFERENCES dbo.Clientes(Id)
    );
END
GO

IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'Despesas')
BEGIN
    CREATE TABLE dbo.Despesas (
        Id INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        ClienteId INT NULL,
        DataDespesa DATE NOT NULL,
        Valor DECIMAL(18, 2) NOT NULL DEFAULT 0.00,
        Projeto NVARCHAR(150) NOT NULL,
        Descricao NVARCHAR(500) NULL,
        StatusPsoffice VARCHAR(20) NOT NULL DEFAULT 'nao_lancado',
        Ano INT NOT NULL,
        DataCadastro DATETIME NOT NULL DEFAULT GETDATE(),
        CONSTRAINT FK_Despesas_Clientes FOREIGN KEY (ClienteId) REFERENCES dbo.Clientes(Id)
    );
END
GO

IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'FechamentoMensal')
BEGIN
    CREATE TABLE dbo.FechamentoMensal (
        Id INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        Ano INT NOT NULL,
        Mes INT NOT NULL,
        HorasUteis DECIMAL(18, 2) NOT NULL DEFAULT 168.0,
        HorasTrabalhadas DECIMAL(18, 2) NOT NULL DEFAULT 0.0,
        NumeroNF NVARCHAR(50) NULL,
        ValorHoras DECIMAL(18, 2) NOT NULL DEFAULT 0.0,
        Despesas DECIMAL(18, 2) NOT NULL DEFAULT 0.0,
        ValorTotalNF DECIMAL(18, 2) NOT NULL DEFAULT 0.0,
        ValorHoraBase DECIMAL(18, 2) NOT NULL DEFAULT 88.0,
        Adiantamento DECIMAL(18, 2) NOT NULL DEFAULT 2500.0,
        AliquotaImposto DECIMAL(18, 2) NOT NULL DEFAULT 6.0,
        DataCadastro DATETIME NOT NULL DEFAULT GETDATE()
    );
END
GO

IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_Apontamentos_DataApontamento')
    CREATE INDEX IX_Apontamentos_DataApontamento ON dbo.ApontamentosHoras(DataApontamento);
IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_Apontamentos_ClienteId')
    CREATE INDEX IX_Apontamentos_ClienteId ON dbo.ApontamentosHoras(ClienteId);
IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_Despesas_DataDespesa')
    CREATE INDEX IX_Despesas_DataDespesa ON dbo.Despesas(DataDespesa);
IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_Fechamento_AnoMes')
    CREATE INDEX IX_Fechamento_AnoMes ON dbo.FechamentoMensal(Ano, Mes);
GO

-- 11. Catálogo de Acessos & Projetos de Clientes (ex-ClienteIndex, observações estritamente locais)
IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'tb_acessos_projetos')
BEGIN
    CREATE TABLE dbo.tb_acessos_projetos (
        id INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        nome NVARCHAR(150) NOT NULL UNIQUE,
        dir_relativo NVARCHAR(255) NULL,
        links_json NVARCHAR(MAX) NOT NULL DEFAULT '[]',
        observacoes NVARCHAR(MAX) NULL,
        ordem INT NOT NULL DEFAULT 0,
        data_cadastro DATETIME NOT NULL DEFAULT GETDATE(),
        ultima_atualizacao DATETIME NOT NULL DEFAULT GETDATE()
    );
END
GO

PRINT 'Esquema ASSISTPE unificado criado/verificado com sucesso!';
GO
