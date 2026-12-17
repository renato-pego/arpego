# -*- coding: utf-8 -*-
"""
=============================================================================
ARPego Unificado - Serviço de Horas, Despesas, Banco de Horas e Fechamento
=============================================================================
Opera nativamente sobre o banco único ASSISTPE (SQL Server via pyodbc) com
fallback automático para SQLite (assistpe_desktop.db) e blindagem UTC-3 (BRT).
"""

import os
import json
import calendar
import sqlite3
from datetime import datetime, timedelta, timezone, date

import voice_nlp

TZ_BR = timezone(timedelta(hours=-3))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_HORAS_FILE = os.path.join(BASE_DIR, "config_horas.json")

DEFAULT_CONFIG = {
    "nomeEmpresa": "ARPego - Assistente Pessoal",
    "empresaFaturamento": "BOA Digital",
    "valorHoraBase": 88.0,
    "psofficeUrl": "https://psofficeapp.com.br",
    "psofficeUser": "",
    "psofficePass": "",
    "psofficeAutoSync": False,
    "psofficeVisualBrowser": True,
    "acessosBrowser": "default",
    "acessosBrowserCustomPath": "",
    "db": {
        "server": "localhost",
        "database": "ASSISTPE",
        "user": "ASSISTPE",
        "password": "ASSISTPE"
    }
}


def get_now_br():
    return datetime.now(timezone.utc).astimezone(TZ_BR).replace(tzinfo=None)


def load_horas_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if os.path.exists(CONFIG_HORAS_FILE):
        try:
            with open(CONFIG_HORAS_FILE, 'r', encoding='utf-8') as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                cfg.update({k: v for k, v in saved.items() if k != 'db'})
                if isinstance(saved.get('db'), dict):
                    cfg['db'].update(saved['db'])
        except Exception:
            pass
    return cfg


def save_horas_config(payload):
    current = load_horas_config()
    if not isinstance(payload, dict):
        return current
    for key in ('nomeEmpresa', 'empresaFaturamento', 'psofficeUrl', 'psofficeUser', 'psofficePass', 'acessosBrowser', 'acessosBrowserCustomPath'):
        if key in payload and payload[key] is not None:
            current[key] = str(payload[key]).strip()
    if 'valorHoraBase' in payload and payload['valorHoraBase'] is not None:
        try:
            v = float(payload['valorHoraBase'])
            if v > 0:
                current['valorHoraBase'] = v
        except Exception:
            pass
    if 'psofficeAutoSync' in payload:
        current['psofficeAutoSync'] = bool(payload['psofficeAutoSync'])
    if 'psofficeVisualBrowser' in payload:
        current['psofficeVisualBrowser'] = bool(payload['psofficeVisualBrowser'])
    if isinstance(payload.get('db'), dict):
        current['db'].update(payload['db'])

    with open(CONFIG_HORAS_FILE, 'w', encoding='utf-8') as f:
        json.dump(current, f, indent=2, ensure_ascii=False)
    return current


def format_time_str(val):
    if val is None or val == '':
        return ''
    s = str(val).strip()
    try:
        num = float(s)
        if 0 < num < 1:
            total_secs = int(round(num * 86400))
            hrs = total_secs // 3600
            mins = (total_secs % 3600) // 60
            return f"{hrs:02d}:{mins:02d}"
    except Exception:
        pass
    return s


def get_holidays_for_year(year):
    y = int(year)
    holidays = {}

    def add(m, d, name):
        holidays[f"{y}-{m:02d}-{d:02d}"] = name

    add(1, 1, 'Ano Novo')
    add(1, 25, 'Aniversário de São Paulo')
    add(4, 21, 'Tiradentes')
    add(5, 1, 'Dia do Trabalho')
    add(7, 9, 'Revolução Constitucionalista')
    add(9, 7, 'Independência do Brasil')
    add(10, 12, 'Nossa Senhora Aparecida / Dia das Crianças')
    add(11, 2, 'Finados')
    add(11, 15, 'Proclamação da República')
    add(11, 20, 'Consciência Negra')
    add(12, 24, 'Véspera de Natal')
    add(12, 25, 'Natal')
    add(12, 31, 'Véspera de Ano Novo')

    # Cálculo da Páscoa (Algoritmo de Meeus/Jones/Butcher)
    a = y % 19
    b = y // 100
    c = y % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    easter_month = (h + l - 7 * m + 114) // 31
    easter_day = ((h + l - 7 * m + 114) % 31) + 1
    easter_dt = date(y, easter_month, easter_day)

    for offset, name in (
        (-48, 'Segunda de Carnaval'),
        (-47, 'Carnaval'),
        (-46, 'Quarta de Cinzas'),
        (-2, 'Paixão de Cristo'),
        (60, 'Corpus Christi')
    ):
        dt = easter_dt + timedelta(days=offset)
        holidays[dt.strftime('%Y-%m-%d')] = name

    return holidays


def calcular_horas_previstas_mes(ano, mes):
    req_ano = int(ano)
    req_mes = int(mes)
    holidays_map = get_holidays_for_year(req_ano)
    total_days = calendar.monthrange(req_ano, req_mes)[1]
    previsto = 0.0
    for d in range(1, total_days + 1):
        dt = date(req_ano, req_mes, d)
        iso_str = dt.strftime('%Y-%m-%d')
        if dt.weekday() < 5 and iso_str not in holidays_map:
            previsto += 8.0
    return previsto


# ==================== INICIALIZAÇÃO DE SCHEMA OPERACIONAL ====================
def init_horas_sqlserver_tables(conn):
    """Cria as 4 tabelas operacionais no banco ASSISTPE caso não existam."""
    cur = conn.cursor()

    cur.execute("""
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
    """)

    cur.execute("""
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
    """)

    cur.execute("""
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
    """)

    cur.execute("""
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
    ELSE
    BEGIN
        IF COL_LENGTH('dbo.FechamentoMensal', 'Adiantamento') IS NULL
            ALTER TABLE dbo.FechamentoMensal ADD Adiantamento DECIMAL(18, 2) NOT NULL DEFAULT 2500.0;
        IF COL_LENGTH('dbo.FechamentoMensal', 'AliquotaImposto') IS NULL
            ALTER TABLE dbo.FechamentoMensal ADD AliquotaImposto DECIMAL(18, 2) NOT NULL DEFAULT 6.0;
    END
    """)

    cur.execute("""
    IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'tb_credenciais')
    BEGIN
        CREATE TABLE dbo.tb_credenciais (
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
    """)

    conn.commit()


def init_horas_sqlite_tables(sqlite_path):
    """Garante as 4 tabelas operacionais + tb_credenciais no SQLite fallback."""
    conn = sqlite3.connect(sqlite_path)
    cur = conn.cursor()
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS Clientes (
        Id INTEGER PRIMARY KEY AUTOINCREMENT,
        Nome TEXT NOT NULL,
        TipoPessoa TEXT DEFAULT 'J',
        CpfCnpj TEXT,
        Email TEXT,
        Telefone TEXT,
        Endereco TEXT,
        Cidade TEXT,
        UF TEXT,
        DataCadastro TEXT DEFAULT CURRENT_TIMESTAMP,
        Ativo INTEGER DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS ApontamentosHoras (
        Id INTEGER PRIMARY KEY AUTOINCREMENT,
        ClienteId INTEGER REFERENCES Clientes(Id),
        DataApontamento TEXT NOT NULL,
        HoraInicio TEXT,
        HoraFim TEXT,
        HorasTrabalhadas REAL NOT NULL,
        Projeto TEXT NOT NULL,
        DescricaoTarefa TEXT,
        StatusPsoffice TEXT DEFAULT 'nao_lancado',
        Ano INTEGER NOT NULL,
        DataCadastro TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS Despesas (
        Id INTEGER PRIMARY KEY AUTOINCREMENT,
        ClienteId INTEGER REFERENCES Clientes(Id),
        DataDespesa TEXT NOT NULL,
        Valor REAL NOT NULL DEFAULT 0.0,
        Projeto TEXT NOT NULL,
        Descricao TEXT,
        StatusPsoffice TEXT DEFAULT 'nao_lancado',
        Ano INTEGER NOT NULL,
        DataCadastro TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS FechamentoMensal (
        Id INTEGER PRIMARY KEY AUTOINCREMENT,
        Ano INTEGER NOT NULL,
        Mes INTEGER NOT NULL,
        HorasUteis REAL DEFAULT 168.0,
        HorasTrabalhadas REAL DEFAULT 0.0,
        NumeroNF TEXT,
        ValorHoras REAL DEFAULT 0.0,
        Despesas REAL DEFAULT 0.0,
        ValorTotalNF REAL DEFAULT 0.0,
        ValorHoraBase REAL DEFAULT 88.0,
        Adiantamento REAL DEFAULT 2500.0,
        AliquotaImposto REAL DEFAULT 6.0,
        DataCadastro TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS tb_credenciais (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        categoria TEXT NOT NULL,
        titulo TEXT NOT NULL,
        usuario TEXT,
        senha_cifrada TEXT NOT NULL,
        iv TEXT NOT NULL,
        salt TEXT NOT NULL,
        observacoes TEXT,
        data_criacao TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """)
    conn.commit()
    conn.close()


# ==================== CLIENTES ====================
def listar_clientes(conn, use_sql):
    cur = conn.cursor()
    tbl = "dbo.Clientes" if use_sql else "Clientes"
    cur.execute(f"SELECT Id, Nome FROM {tbl} WHERE Ativo = 1 ORDER BY Nome ASC;")
    return [{"Id": r[0], "Nome": r[1]} for r in cur.fetchall()]


def get_or_create_cliente(conn, use_sql, nome_cliente, cliente_id=None):
    if cliente_id:
        try:
            cid = int(cliente_id)
            if cid > 0:
                return cid
        except Exception:
            pass
    nome = (nome_cliente or '').strip()
    if not nome:
        return None
    cur = conn.cursor()
    tbl = "dbo.Clientes" if use_sql else "Clientes"
    cur.execute(f"SELECT Id FROM {tbl} WHERE LOWER(Nome) = LOWER(?);", (nome,))
    row = cur.fetchone()
    if row:
        return int(row[0])
    cur.execute(f"INSERT INTO {tbl} (Nome, TipoPessoa, Ativo) VALUES (?, 'J', 1);", (nome,))
    if use_sql:
        new_id = cur.execute("SELECT CAST(SCOPE_IDENTITY() AS INT);").fetchone()[0]
    else:
        new_id = cur.lastrowid
    conn.commit()
    return int(new_id) if new_id else None


# ==================== APONTAMENTOS DE HORAS ====================
def listar_apontamentos(conn, use_sql, ano='', mes='', cliente_id='', limit=500):
    cur = conn.cursor()
    lim = max(1, min(int(limit or 500), 2000))
    conds = []
    params = []

    if ano:
        if use_sql:
            conds.append("YEAR(a.DataApontamento) = ?")
        else:
            conds.append("CAST(strftime('%Y', a.DataApontamento) AS INT) = ?")
        params.append(int(ano))

    if mes:
        if use_sql:
            conds.append("MONTH(a.DataApontamento) = ?")
        else:
            conds.append("CAST(strftime('%m', a.DataApontamento) AS INT) = ?")
        params.append(int(mes))

    if cliente_id:
        conds.append("a.ClienteId = ?")
        params.append(int(cliente_id))

    where_sql = ("WHERE " + " AND ".join(conds)) if conds else ""

    if use_sql:
        sql = f"""
        SELECT TOP {lim}
            a.Id,
            CONVERT(VARCHAR(10), a.DataApontamento, 120) AS DataApontamento,
            ISNULL(a.HoraInicio, '') AS HoraInicio,
            ISNULL(a.HoraFim, '') AS HoraFim,
            a.HorasTrabalhadas,
            a.Projeto,
            ISNULL(a.DescricaoTarefa, '') AS DescricaoTarefa,
            ISNULL(a.StatusPsoffice, 'nao_lancado') AS StatusPsoffice,
            ISNULL(c.Nome, a.Projeto) AS NomeCliente
        FROM dbo.ApontamentosHoras a
        LEFT JOIN dbo.Clientes c ON a.ClienteId = c.Id
        {where_sql}
        ORDER BY a.DataApontamento DESC, a.Id DESC;
        """
    else:
        sql = f"""
        SELECT
            a.Id,
            strftime('%Y-%m-%d', a.DataApontamento) AS DataApontamento,
            IFNULL(a.HoraInicio, '') AS HoraInicio,
            IFNULL(a.HoraFim, '') AS HoraFim,
            a.HorasTrabalhadas,
            a.Projeto,
            IFNULL(a.DescricaoTarefa, '') AS DescricaoTarefa,
            IFNULL(a.StatusPsoffice, 'nao_lancado') AS StatusPsoffice,
            IFNULL(c.Nome, a.Projeto) AS NomeCliente
        FROM ApontamentosHoras a
        LEFT JOIN Clientes c ON a.ClienteId = c.Id
        {where_sql}
        ORDER BY a.DataApontamento DESC, a.Id DESC
        LIMIT {lim};
        """

    cur.execute(sql, params)
    rows = []
    for r in cur.fetchall():
        rows.append({
            "Id": r[0],
            "DataApontamento": str(r[1])[:10] if r[1] else '',
            "HoraInicio": format_time_str(r[2]),
            "HoraFim": format_time_str(r[3]),
            "HorasTrabalhadas": float(r[4] or 0.0),
            "Projeto": r[5] or '',
            "DescricaoTarefa": r[6] or '',
            "StatusPsoffice": r[7] or 'nao_lancado',
            "NomeCliente": r[8] or r[5] or ''
        })
    return rows


def criar_apontamento(conn, use_sql, payload):
    data_str = (payload.get('data') or '').strip()
    horas = float(payload.get('horas') or 0)
    nome_cli = (payload.get('nomeCliente') or '').strip()
    cli_id = get_or_create_cliente(conn, use_sql, nome_cli, payload.get('clienteId'))
    if not data_str or horas <= 0 or not cli_id:
        return False, "Campos cliente, data e horas são obrigatórios.", 400

    hora_ini = (payload.get('horaInicio') or '').strip()
    hora_fim = (payload.get('horaFim') or '').strip()
    projeto = (payload.get('projeto') or nome_cli or 'Geral').strip()
    descricao = (payload.get('descricao') or '').strip()
    ano = int(data_str.split('-')[0]) if '-' in data_str else get_now_br().year
    status_ps = (payload.get('status') or 'nao_lancado').strip()

    cur = conn.cursor()
    tbl = "dbo.ApontamentosHoras" if use_sql else "ApontamentosHoras"

    # Anti-duplicidade estrita
    if use_sql:
        cur.execute(f"""
        SELECT COUNT(*) FROM {tbl}
        WHERE ClienteId = ? AND CONVERT(VARCHAR(10), DataApontamento, 120) = ?
          AND ISNULL(HoraInicio, '') = ? AND ISNULL(HoraFim, '') = ?;
        """, (cli_id, data_str, hora_ini, hora_fim))
    else:
        cur.execute(f"""
        SELECT COUNT(*) FROM {tbl}
        WHERE ClienteId = ? AND DataApontamento = ?
          AND IFNULL(HoraInicio, '') = ? AND IFNULL(HoraFim, '') = ?;
        """, (cli_id, data_str, hora_ini, hora_fim))

    if cur.fetchone()[0] > 0:
        return True, "Apontamento já existente. Duplicação evitada.", 200

    cur.execute(f"""
    INSERT INTO {tbl} (ClienteId, DataApontamento, HoraInicio, HoraFim, HorasTrabalhadas, Projeto, DescricaoTarefa, StatusPsoffice, Ano)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
    """, (cli_id, data_str, hora_ini, hora_fim, horas, projeto, descricao, status_ps, ano))
    conn.commit()
    return True, "Apontamento registrado com sucesso no banco ASSISTPE!", 201


def atualizar_apontamento(conn, use_sql, payload):
    item_id = payload.get('id')
    data_str = (payload.get('data') or '').strip()
    horas = float(payload.get('horas') or 0)
    if not item_id or not data_str or horas <= 0:
        return False, "Campos id, data e horas são obrigatórios.", 400

    nome_cli = (payload.get('nomeCliente') or '').strip()
    cli_id = get_or_create_cliente(conn, use_sql, nome_cli, payload.get('clienteId'))
    hora_ini = (payload.get('horaInicio') or '').strip()
    hora_fim = (payload.get('horaFim') or '').strip()
    projeto = (payload.get('projeto') or nome_cli or 'Geral').strip()
    descricao = (payload.get('descricao') or '').strip()
    status_ps = (payload.get('status') or 'nao_lancado').strip()
    ano = int(data_str.split('-')[0]) if '-' in data_str else get_now_br().year

    cur = conn.cursor()
    tbl = "dbo.ApontamentosHoras" if use_sql else "ApontamentosHoras"
    cur.execute(f"""
    UPDATE {tbl}
    SET ClienteId = ?, DataApontamento = ?, HoraInicio = ?, HoraFim = ?,
        HorasTrabalhadas = ?, Projeto = ?, DescricaoTarefa = ?, StatusPsoffice = ?, Ano = ?
    WHERE Id = ?;
    """, (cli_id, data_str, hora_ini, hora_fim, horas, projeto, descricao, status_ps, ano, int(item_id)))
    conn.commit()
    return True, "Apontamento atualizado com sucesso!", 200


def atualizar_status_apontamento(conn, use_sql, item_id, status_ps):
    if not item_id or not status_ps:
        return False, "Campos id e status são obrigatórios."
    cur = conn.cursor()
    tbl = "dbo.ApontamentosHoras" if use_sql else "ApontamentosHoras"
    cur.execute(f"UPDATE {tbl} SET StatusPsoffice = ? WHERE Id = ?;", (status_ps.strip(), int(item_id)))
    conn.commit()
    return True, "Status atualizado com sucesso!"


def excluir_apontamento(conn, use_sql, item_id):
    if not item_id:
        return False, "Parâmetro id é obrigatório."
    cur = conn.cursor()
    tbl = "dbo.ApontamentosHoras" if use_sql else "ApontamentosHoras"
    cur.execute(f"DELETE FROM {tbl} WHERE Id = ?;", (int(item_id),))
    conn.commit()
    return True, "Apontamento excluído com sucesso!"


def deduplicar_apontamentos(conn, use_sql):
    cur = conn.cursor()
    if use_sql:
        cur.execute("""
        WITH CTE_Duplicates AS (
            SELECT Id,
                   ROW_NUMBER() OVER (
                       PARTITION BY ClienteId, CONVERT(VARCHAR(10), DataApontamento, 120), ISNULL(HoraInicio, ''), ISNULL(HoraFim, '')
                       ORDER BY Id ASC
                   ) AS RowNum
            FROM dbo.ApontamentosHoras
        )
        DELETE FROM CTE_Duplicates WHERE RowNum > 1;
        """)
    else:
        cur.execute("""
        DELETE FROM ApontamentosHoras
        WHERE Id NOT IN (
            SELECT MIN(Id) FROM ApontamentosHoras
            GROUP BY ClienteId, DataApontamento, IFNULL(HoraInicio, ''), IFNULL(HoraFim, '')
        );
        """)
    conn.commit()
    return True, "Registros duplicados removidos com sucesso!"


# ==================== GRELHA MÊS CORRENTE (ESTILO EXCEL) ====================
def obter_mes_corrente(conn, use_sql, ano=None, mes=None):
    now = get_now_br()
    req_ano = int(ano) if ano else now.year
    req_mes = int(mes) if mes else now.month
    cfg = load_horas_config()
    valor_hora = float(cfg.get('valorHoraBase') or 88.0)

    cur = conn.cursor()
    if use_sql:
        cur.execute("""
        SELECT CONVERT(VARCHAR(10), DataApontamento, 120), ROUND(SUM(HorasTrabalhadas), 2)
        FROM dbo.ApontamentosHoras
        WHERE YEAR(DataApontamento) = ? AND MONTH(DataApontamento) = ?
        GROUP BY CONVERT(VARCHAR(10), DataApontamento, 120);
        """, (req_ano, req_mes))
    else:
        cur.execute("""
        SELECT strftime('%Y-%m-%d', DataApontamento), ROUND(SUM(HorasTrabalhadas), 2)
        FROM ApontamentosHoras
        WHERE CAST(strftime('%Y', DataApontamento) AS INT) = ?
          AND CAST(strftime('%m', DataApontamento) AS INT) = ?
        GROUP BY strftime('%Y-%m-%d', DataApontamento);
        """, (req_ano, req_mes))

    map_realizados = {str(r[0])[:10]: float(r[1] or 0.0) for r in cur.fetchall() if r[0]}

    # Status detalhado do mês
    if use_sql:
        cur.execute("""
        SELECT ISNULL(StatusPsoffice, 'nao_lancado'), HorasTrabalhadas
        FROM dbo.ApontamentosHoras
        WHERE YEAR(DataApontamento) = ? AND MONTH(DataApontamento) = ?;
        """, (req_ano, req_mes))
    else:
        cur.execute("""
        SELECT IFNULL(StatusPsoffice, 'nao_lancado'), HorasTrabalhadas
        FROM ApontamentosHoras
        WHERE CAST(strftime('%Y', DataApontamento) AS INT) = ?
          AND CAST(strftime('%m', DataApontamento) AS INT) = ?;
        """, (req_ano, req_mes))

    lanc_hs = sem_hs = nao_hs = 0.0
    lanc_q = sem_q = nao_q = 0
    total_apont = 0
    for st_raw, hrs_raw in cur.fetchall():
        total_apont += 1
        st = (st_raw or '').lower().strip()
        hrs = float(hrs_raw or 0.0)
        if st in ('ok', 'lancado'):
            lanc_hs += hrs
            lanc_q += 1
        elif st in ('sem_tarefa', 'tarefa'):
            sem_hs += hrs
            sem_q += 1
        else:
            nao_hs += hrs
            nao_q += 1

    holidays_map = get_holidays_for_year(req_ano)
    total_days = calendar.monthrange(req_ano, req_mes)[1]
    dias_semana = ['segunda-feira', 'terça-feira', 'quarta-feira', 'quinta-feira', 'sexta-feira', 'sábado', 'domingo']

    dias = []
    acum_prev = acum_real = acum_he = 0.0

    for d in range(1, total_days + 1):
        dt = date(req_ano, req_mes, d)
        iso_str = dt.strftime('%Y-%m-%d')
        wd = dt.weekday()  # 0=seg ... 5=sab, 6=dom
        data_str = f"{d:02d} - {dias_semana[wd]}"

        is_fds = wd >= 5
        feriado_nome = holidays_map.get(iso_str, '')

        obs1 = ''
        entrada = ''
        saida = ''
        intervalo = '01:00'
        previsto = 0.0
        obs2 = ''

        if is_fds:
            obs1 = 'FDS'
        elif feriado_nome:
            obs1 = 'Feriado'
            obs2 = feriado_nome
        else:
            entrada = '09:00'
            saida = '18:00'
            previsto = 8.0

        realizado = map_realizados.get(iso_str, 0.0)
        he = round(realizado - previsto, 2)
        acum_prev += previsto
        acum_real += realizado
        acum_he += he

        dias.append({
            "dia": d,
            "dataIso": iso_str,
            "dataStr": data_str,
            "obs1": obs1,
            "entrada": entrada,
            "saida": saida,
            "intervalo": intervalo,
            "previsto": previsto,
            "realizado": realizado,
            "he": he,
            "obs2": obs2,
            "acumuladoPrevisto": round(acum_prev, 2),
            "acumuladoRealizado": round(acum_real, 2),
            "acumuladoHE": round(acum_he, 2)
        })

    return {
        "ano": req_ano,
        "mes": req_mes,
        "resumo": {
            "totalPrevisto": round(acum_prev, 2),
            "totalRealizado": round(acum_real, 2),
            "totalHE": round(acum_he, 2),
            "totalApontamentos": total_apont,
            "totalFaturamento": round(acum_real * valor_hora, 2),
            "statusResumo": {
                "lancadoHs": round(lanc_hs, 2), "lancadoQtd": lanc_q,
                "semTarefaHs": round(sem_hs, 2), "semTarefaQtd": sem_q,
                "naoLancadoHs": round(nao_hs, 2), "naoLancadoQtd": nao_q
            }
        },
        "dias": dias
    }


# ==================== BANCO DE HORAS & FECHAMENTO MENSAL ====================
def obter_banco_horas(conn, use_sql, ano=None):
    req_ano = int(ano) if ano else get_now_br().year
    cfg = load_horas_config()
    valor_hora = float(cfg.get('valorHoraBase') or 88.0)
    base_mes_valor = 168.0 * valor_hora

    cur = conn.cursor()
    tbl_fech = "dbo.FechamentoMensal" if use_sql else "FechamentoMensal"
    cur.execute(f"""
    SELECT Mes, HorasUteis, HorasTrabalhadas, NumeroNF, ValorHoras, Despesas, ValorTotalNF, ValorHoraBase, Adiantamento, AliquotaImposto
    FROM {tbl_fech} WHERE Ano = ? ORDER BY Mes ASC;
    """, (req_ano,))
    fech_map = {}
    for r in cur.fetchall():
        fech_map[int(r[0])] = {
            "HorasUteis": r[1], "HorasTrabalhadas": r[2], "NumeroNF": r[3],
            "ValorHoras": r[4], "Despesas": r[5], "ValorTotalNF": r[6],
            "ValorHoraBase": r[7], "Adiantamento": r[8], "AliquotaImposto": r[9]
        }

    if use_sql:
        cur.execute("""
        SELECT MONTH(DataApontamento), ROUND(SUM(HorasTrabalhadas), 2)
        FROM dbo.ApontamentosHoras WHERE YEAR(DataApontamento) = ?
        GROUP BY MONTH(DataApontamento);
        """, (req_ano,))
    else:
        cur.execute("""
        SELECT CAST(strftime('%m', DataApontamento) AS INT), ROUND(SUM(HorasTrabalhadas), 2)
        FROM ApontamentosHoras WHERE CAST(strftime('%Y', DataApontamento) AS INT) = ?
        GROUP BY CAST(strftime('%m', DataApontamento) AS INT);
        """, (req_ano,))
    horas_map = {int(r[0]): float(r[1] or 0.0) for r in cur.fetchall() if r[0]}

    if use_sql:
        cur.execute("""
        SELECT MONTH(DataDespesa), ROUND(SUM(Valor), 2)
        FROM dbo.Despesas WHERE YEAR(DataDespesa) = ?
        GROUP BY MONTH(DataDespesa);
        """, (req_ano,))
    else:
        cur.execute("""
        SELECT CAST(strftime('%m', DataDespesa) AS INT), ROUND(SUM(Valor), 2)
        FROM Despesas WHERE CAST(strftime('%Y', DataDespesa) AS INT) = ?
        GROUP BY CAST(strftime('%m', DataDespesa) AS INT);
        """, (req_ano,))
    desp_map = {int(r[0]): float(r[1] or 0.0) for r in cur.fetchall() if r[0]}

    nomes_meses = [
        'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
        'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro'
    ]

    meses_data = []
    acum_uteis = acum_trab = acum_saldo = acum_bruto = acum_desp = acum_nf = acum_imp = 0.0

    for m in range(1, 13):
        fech = fech_map.get(m, {})
        horas_uteis = float(fech['HorasUteis']) if fech.get('HorasUteis') is not None else calcular_horas_previstas_mes(req_ano, m)
        dif_base = round(horas_uteis - 168.0, 2)

        h_apont = horas_map.get(m, 0.0)
        h_fech = float(fech.get('HorasTrabalhadas') or 0.0)
        horas_trab = h_apont if h_apont > 0 else h_fech

        saldo_mes = round(horas_trab - horas_uteis, 2)
        acum_saldo = round(acum_saldo + saldo_mes, 2)

        numero_nf = (fech.get('NumeroNF') or '').strip()
        v_hora_mes = float(fech['ValorHoraBase']) if fech.get('ValorHoraBase') else valor_hora
        valor_horas = round(horas_trab * v_hora_mes, 2)

        d_app = desp_map.get(m, 0.0)
        d_fech = float(fech.get('Despesas') or 0.0)
        despesas = d_app if d_app > 0 else d_fech

        total_bruto = round(valor_horas + despesas, 2)
        adto = float(fech['Adiantamento']) if fech.get('Adiantamento') is not None else 2500.0
        nf_despesas = round(adto + despesas, 2)
        nf_valor_liq = round(valor_horas - adto, 2)
        var_base = round(total_bruto - (168.0 * v_hora_mes), 2)
        aliq = float(fech['AliquotaImposto']) if fech.get('AliquotaImposto') else 6.0
        imposto = round(nf_valor_liq * (aliq / 100.0), 2) if nf_valor_liq > 0 else 0.0

        acum_uteis += horas_uteis
        acum_trab += horas_trab
        acum_bruto += total_bruto
        acum_desp += despesas
        if nf_valor_liq > 0:
            acum_nf += nf_valor_liq
        acum_imp += imposto

        ult_dia = calendar.monthrange(req_ano, m)[1]
        meses_data.append({
            "mes": m,
            "nomeMes": nomes_meses[m - 1],
            "dataCompetencia": f"{ult_dia:02d}/{m:02d}/{req_ano}",
            "horasUteis": horas_uteis,
            "difBase": dif_base,
            "horasTrabalhadas": horas_trab,
            "saldoMes": saldo_mes,
            "saldoAcumulado": acum_saldo,
            "numeroNF": numero_nf,
            "valorHora": v_hora_mes,
            "valorHoras": valor_horas,
            "despesas": despesas,
            "totalBruto": total_bruto,
            "adiantamento": adto,
            "nfDespesas": nf_despesas,
            "nfValorLiquido": nf_valor_liq,
            "variacaoBase": var_base,
            "aliquotaImposto": aliq,
            "imposto": imposto,
            "temLancamentos": horas_trab > 0
        })

    return {
        "ano": req_ano,
        "valorHoraBase": valor_hora,
        "baseMesHoras": 168.0,
        "baseMesValor": base_mes_valor,
        "resumoAnual": {
            "totalHorasUteis": round(acum_uteis, 2),
            "totalHorasTrabalhadas": round(acum_trab, 2),
            "saldoBancoHoras": acum_saldo,
            "totalBruto": round(acum_bruto, 2),
            "totalDespesas": round(acum_desp, 2),
            "totalLiquidoNF": round(acum_nf, 2),
            "totalImposto": round(acum_imp, 2)
        },
        "meses": meses_data
    }


def salvar_fechamento_mensal(conn, use_sql, payload):
    ano = payload.get('ano')
    mes = payload.get('mes')
    if not ano or not mes:
        return False, "Ano e Mês são obrigatórios."
    ano, mes = int(ano), int(mes)
    num_nf = (str(payload.get('numeroNF')).strip() if payload.get('numeroNF') is not None else '') or None
    adto = float(payload.get('adiantamento', 2500.0))
    h_uteis = float(payload.get('horasUteis', 168.0))

    cur = conn.cursor()
    tbl = "dbo.FechamentoMensal" if use_sql else "FechamentoMensal"
    cur.execute(f"SELECT Id FROM {tbl} WHERE Ano = ? AND Mes = ?;", (ano, mes))
    row = cur.fetchone()
    if row:
        cur.execute(f"UPDATE {tbl} SET NumeroNF = ?, Adiantamento = ?, HorasUteis = ? WHERE Id = ?;",
                    (num_nf, adto, h_uteis, row[0]))
    else:
        cur.execute(f"""
        INSERT INTO {tbl} (Ano, Mes, NumeroNF, Adiantamento, HorasUteis, HorasTrabalhadas, ValorHoras, Despesas, ValorTotalNF)
        VALUES (?, ?, ?, ?, ?, 0, 0, 0, 0);
        """, (ano, mes, num_nf, adto, h_uteis))
    conn.commit()
    return True, "Dados do fechamento salvos com sucesso!"


# ==================== DESPESAS ====================
def listar_despesas(conn, use_sql, ano='', mes='', cliente_id='', limit=200):
    cur = conn.cursor()
    lim = max(1, min(int(limit or 200), 1000))
    conds = []
    params = []

    if ano:
        conds.append("YEAR(d.DataDespesa) = ?" if use_sql else "CAST(strftime('%Y', d.DataDespesa) AS INT) = ?")
        params.append(int(ano))
    if mes:
        conds.append("MONTH(d.DataDespesa) = ?" if use_sql else "CAST(strftime('%m', d.DataDespesa) AS INT) = ?")
        params.append(int(mes))
    if cliente_id:
        conds.append("d.ClienteId = ?")
        params.append(int(cliente_id))

    where_sql = ("WHERE " + " AND ".join(conds)) if conds else ""

    if use_sql:
        sql = f"""
        SELECT TOP {lim}
            d.Id, CONVERT(VARCHAR(10), d.DataDespesa, 120), d.Valor, d.Projeto,
            ISNULL(d.Descricao, ''), ISNULL(d.StatusPsoffice, 'nao_lancado'), ISNULL(c.Nome, d.Projeto)
        FROM dbo.Despesas d
        LEFT JOIN dbo.Clientes c ON d.ClienteId = c.Id
        {where_sql}
        ORDER BY d.DataDespesa DESC, d.Id DESC;
        """
    else:
        sql = f"""
        SELECT
            d.Id, strftime('%Y-%m-%d', d.DataDespesa), d.Valor, d.Projeto,
            IFNULL(d.Descricao, ''), IFNULL(d.StatusPsoffice, 'nao_lancado'), IFNULL(c.Nome, d.Projeto)
        FROM Despesas d
        LEFT JOIN Clientes c ON d.ClienteId = c.Id
        {where_sql}
        ORDER BY d.DataDespesa DESC, d.Id DESC
        LIMIT {lim};
        """

    cur.execute(sql, params)
    return [
        {
            "Id": r[0],
            "DataDespesa": str(r[1])[:10] if r[1] else '',
            "Valor": float(r[2] or 0.0),
            "Projeto": r[3] or '',
            "Descricao": r[4] or '',
            "StatusPsoffice": r[5] or 'nao_lancado',
            "NomeCliente": r[6] or r[3] or ''
        }
        for r in cur.fetchall()
    ]


def criar_despesa(conn, use_sql, payload):
    data_str = (payload.get('data') or '').strip()
    try:
        valor = float(payload.get('valor') or 0)
    except Exception:
        valor = 0.0
    nome_cli = (payload.get('nomeCliente') or '').strip()
    projeto = (payload.get('projeto') or nome_cli).strip()
    if not data_str or valor <= 0 or (not payload.get('clienteId') and not nome_cli and not projeto):
        return False, "Campos data, valor e projeto/cliente são obrigatórios.", 400

    cli_id = get_or_create_cliente(conn, use_sql, nome_cli, payload.get('clienteId'))
    descricao = (payload.get('descricao') or '').strip()
    ano = int(data_str.split('-')[0]) if '-' in data_str else get_now_br().year

    cur = conn.cursor()
    tbl = "dbo.Despesas" if use_sql else "Despesas"
    cur.execute(f"""
    INSERT INTO {tbl} (ClienteId, DataDespesa, Valor, Projeto, Descricao, StatusPsoffice, Ano)
    VALUES (?, ?, ?, ?, ?, 'nao_lancado', ?);
    """, (cli_id, data_str, valor, projeto, descricao, ano))
    conn.commit()
    return True, "Despesa registrada com sucesso!", 201


def atualizar_status_despesa(conn, use_sql, item_id, status_ps):
    if not item_id or not status_ps:
        return False, "Campos id e status são obrigatórios."
    cur = conn.cursor()
    tbl = "dbo.Despesas" if use_sql else "Despesas"
    cur.execute(f"UPDATE {tbl} SET StatusPsoffice = ? WHERE Id = ?;", (status_ps.strip(), int(item_id)))
    conn.commit()
    return True, "Status da despesa atualizado!"


def excluir_despesa(conn, use_sql, item_id):
    if not item_id:
        return False, "Parâmetro id é obrigatório."
    cur = conn.cursor()
    tbl = "dbo.Despesas" if use_sql else "Despesas"
    cur.execute(f"DELETE FROM {tbl} WHERE Id = ?;", (int(item_id),))
    conn.commit()
    return True, "Despesa excluída com sucesso!"


# ==================== COMANDO DE VOZ ====================
def processar_comando_voz(conn, use_sql, texto):
    if not texto or not texto.strip():
        return {"success": False, "error": "Nenhum texto de voz fornecido."}, 400

    clients_list = listar_clientes(conn, use_sql)
    parsed = voice_nlp.parse_voice_command(texto, clients_list, get_now_br())
    if not parsed:
        return {"success": False, "error": "Não foi possível interpretar o comando de voz."}, 400

    action = parsed['action']
    cur = conn.cursor()
    tbl = "dbo.ApontamentosHoras" if use_sql else "ApontamentosHoras"

    if action == 'delete':
        conds = ["1=1"]
        params = []
        if parsed.get('clientId'):
            conds.append("ClienteId = ?")
            params.append(int(parsed['clientId']))
        if parsed.get('date'):
            conds.append("DataApontamento = ?")
            params.append(parsed['date'])
        if parsed.get('deleteLast'):
            cid = int(parsed['clientId'] or 0)
            conds.append(f"Id = (SELECT MAX(Id) FROM {tbl} WHERE ClienteId = ?)")
            params.append(cid)
        cur.execute(f"DELETE FROM {tbl} WHERE {' AND '.join(conds)};", params)
        conn.commit()
        return {"success": True, "action": "delete", "mensagem": "Apontamento(s) excluído(s) por voz!"}, 200

    if action == 'bulk_create':
        cid = parsed.get('clientId')
        if not cid:
            return {"success": False, "error": f"Cliente '{parsed.get('clientName') or 'não identificado'}' não encontrado."}, 400
        now = get_now_br()
        holidays_map = get_holidays_for_year(now.year)
        total_days = calendar.monthrange(now.year, now.month)[1]
        count = 0
        for d in range(1, total_days + 1):
            dt = date(now.year, now.month, d)
            iso_str = dt.strftime('%Y-%m-%d')
            if dt.weekday() < 5 and iso_str not in holidays_map:
                ok, _, code = criar_apontamento(conn, use_sql, {
                    "clienteId": cid,
                    "nomeCliente": parsed.get('clientName'),
                    "data": iso_str,
                    "horaInicio": parsed['horaInicio'],
                    "horaFim": parsed['horaFim'],
                    "horas": parsed['horas'],
                    "projeto": parsed['projeto'],
                    "descricao": parsed['descricao']
                })
                if ok and code == 201:
                    count += 1
        return {
            "success": True,
            "action": "bulk_create",
            "count": count,
            "mensagem": f"Criados {count} apontamentos nos dias úteis para {parsed['clientName']}!"
        }, 200

    if action == 'update':
        conds = ["1=1"]
        params = [parsed.get('descricao') or '']
        if parsed.get('clientId'):
            conds.append("ClienteId = ?")
            params.append(int(parsed['clientId']))
        if parsed.get('date'):
            conds.append("DataApontamento = ?")
            params.append(parsed['date'])
        cur.execute(f"UPDATE {tbl} SET DescricaoTarefa = ? WHERE {' AND '.join(conds)};", params)
        conn.commit()
        return {"success": True, "action": "update", "mensagem": "Descrição atualizada por voz!"}, 200

    # Default: CREATE
    cid = get_or_create_cliente(conn, use_sql, parsed.get('clientName'), parsed.get('clientId'))
    if not cid:
        return {"success": False, "error": "Cliente não identificado no comando de voz."}, 400

    ok, msg, code = criar_apontamento(conn, use_sql, {
        "clienteId": cid,
        "nomeCliente": parsed.get('clientName'),
        "data": parsed.get('date') or get_now_br().strftime('%Y-%m-%d'),
        "horaInicio": parsed['horaInicio'],
        "horaFim": parsed['horaFim'],
        "horas": parsed['horas'],
        "projeto": parsed['projeto'],
        "descricao": parsed['descricao']
    })
    return {
        "success": ok,
        "action": "create",
        "mensagem": f"Apontamento de {parsed['horas']}h para {parsed.get('clientName') or parsed['projeto']} registrado por voz!" if ok else msg,
        "error": None if ok else msg
    }, code
