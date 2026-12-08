# -*- coding: utf-8 -*-
"""
=============================================================================
ARPego Unificado: Gestão e Governança de Apontamentos (Banco ASSISTPE)
=============================================================================
Monitora horas apontadas hoje, últimos 5 dias úteis e pendências PSOffice
diretamente no banco único ASSISTPE (SQL Server + fallback assistpe_desktop.db).
"""

import sys
import os
import sqlite3
from datetime import datetime, timezone, timedelta

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

TZ_BR = timezone(timedelta(hours=-3))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SQLITE_FALLBACK = os.path.join(BASE_DIR, "assistpe_desktop.db")


def get_now_br():
    return datetime.now(timezone.utc).astimezone(TZ_BR).replace(tzinfo=None)


def get_assistpe_connection():
    """Conecta ao banco unificado ASSISTPE (SQL Server) ou fallback SQLite local."""
    try:
        import pyodbc
        for driver in ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server", "SQL Server"):
            if driver not in pyodbc.drivers():
                continue
            extra = "Encrypt=no;TrustServerCertificate=yes;" if "18" in driver else ("" if driver == "SQL Server" else "TrustServerCertificate=yes;")
            for auth in ("UID=ASSISTPE;PWD=ASSISTPE;", "Trusted_Connection=yes;"):
                try:
                    conn_str = f"DRIVER={{{driver}}};SERVER=localhost;DATABASE=ASSISTPE;{auth}{extra}"
                    return pyodbc.connect(conn_str, timeout=2), "sqlserver"
                except Exception:
                    continue
    except Exception:
        pass

    if os.path.exists(SQLITE_FALLBACK):
        try:
            return sqlite3.connect(SQLITE_FALLBACK), "sqlite"
        except Exception:
            pass

    return None, None


def obter_status_apontamentos():
    """Retorna diagnóstico das horas do dia, dias úteis recentes e pendências PSOffice."""
    now_br = get_now_br()
    hoje_str = now_br.strftime('%Y-%m-%d')
    conn, engine = get_assistpe_connection()

    if not conn:
        return {
            "status": "erro",
            "mensagem": "Não foi possível conectar ao banco ASSISTPE.",
            "horas_hoje": 0.0,
            "dias_pendentes": []
        }

    cur = conn.cursor()
    try:
        tbl = "dbo.ApontamentosHoras" if engine == "sqlserver" else "ApontamentosHoras"
        cur.execute(f"SELECT COALESCE(SUM(HorasTrabalhadas), 0) FROM {tbl} WHERE DataApontamento = ?;", (hoje_str,))
        row_h = cur.fetchone()
        horas_hoje = float(row_h[0]) if row_h and row_h[0] is not None else 0.0

        dias_a_verificar = []
        d = now_br.date()
        for i in range(10):
            check_date = d - timedelta(days=i)
            if check_date.weekday() < 5:
                dias_a_verificar.append(check_date.strftime('%Y-%m-%d'))
            if len(dias_a_verificar) >= 5:
                break

        resumo_dias = []
        dias_pendentes = []
        for dia in dias_a_verificar:
            cur.execute(f"SELECT COALESCE(SUM(HorasTrabalhadas), 0), COUNT(*) FROM {tbl} WHERE DataApontamento = ?;", (dia,))
            r = cur.fetchone()
            tot = float(r[0]) if r and r[0] is not None else 0.0
            qtd = int(r[1]) if r else 0

            is_hoje = (dia == hoje_str)
            ok = (tot >= 8.0)
            if not ok and not is_hoje:
                dias_pendentes.append({"data": dia, "horas": tot, "faltam": round(8.0 - tot, 1)})
            resumo_dias.append({
                "data": dia,
                "horas": tot,
                "qtd_lancamentos": qtd,
                "completo": ok,
                "is_hoje": is_hoje
            })

        query_ps = (
            f"SELECT TOP 10 DataApontamento, Projeto, HorasTrabalhadas, StatusPsoffice, DescricaoTarefa "
            f"FROM {tbl} WHERE StatusPsoffice IN ('sem_tarefa', 'nao_lancado') ORDER BY DataApontamento DESC;"
            if engine == "sqlserver" else
            f"SELECT DataApontamento, Projeto, HorasTrabalhadas, StatusPsoffice, DescricaoTarefa "
            f"FROM {tbl} WHERE StatusPsoffice IN ('sem_tarefa', 'nao_lancado') ORDER BY DataApontamento DESC LIMIT 10;"
        )
        cur.execute(query_ps)
        pendencias_ps = [
            {
                "data": str(p[0])[:10],
                "projeto": p[1],
                "horas": float(p[2] or 0),
                "status_ps": p[3],
                "descricao": p[4]
            }
            for p in cur.fetchall()
        ]

        conn.close()
        return {
            "status": "ok",
            "banco": "ASSISTPE",
            "data_hoje": hoje_str,
            "horas_hoje": round(horas_hoje, 2),
            "meta_atingida": (horas_hoje >= 8.0),
            "resumo_dias": resumo_dias,
            "dias_pendentes": dias_pendentes,
            "pendencias_psoffice": pendencias_ps,
            "total_pendencias_ps": len(pendencias_ps)
        }
    except Exception as e:
        try:
            conn.close()
        except Exception:
            pass
        return {
            "status": "erro",
            "mensagem": str(e),
            "horas_hoje": 0.0,
            "dias_pendentes": []
        }


if __name__ == '__main__':
    print("STATUS APONTAMENTOS (ASSISTPE):", obter_status_apontamentos())
