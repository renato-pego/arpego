# -*- coding: utf-8 -*-
r"""
=============================================================================
ARPego Unificado - Serviço de Acessos & Projetos de Clientes (ex-ClienteIndex)
=============================================================================
- Desktop (SQL Server ASSISTPE / fallback SQLite assistpe_desktop.db):
  Gerenciamento completo: projetos, pasta local em C:\Protheus, links rápidos,
  execução de scripts locais (.cmd/.bat) e observações ESTRITAMENTE LOCAIS.
- Cloud / Mobile (SQLite assistpe.db no Render):
  Somente consulta da lista de projetos e endereços (URLs).
  ZERO observações e ZERO caminhos de pastas locais enviados para a Nuvem.
"""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import webbrowser
from datetime import datetime, timedelta, timezone

TZ_BR = timezone(timedelta(hours=-3))
PROTHEUS_ROOT = r"C:\Protheus"


def get_now_br():
    return datetime.now(timezone.utc).astimezone(TZ_BR).replace(tzinfo=None)


def sanitize_project_name(raw_name):
    name = re.sub(r'[\\/:*?"<>|]', '', str(raw_name or ''))
    name = re.sub(r'\s+', ' ', name).strip().rstrip('.')
    return name


def normalize_links(links):
    result = []
    if not isinstance(links, list):
        return result
    for item in links:
        if not isinstance(item, dict):
            continue
        url = str(item.get('url') or '').strip()
        if not url:
            continue
        label = str(item.get('label') or '').strip() or url
        result.append({"label": label, "url": url})
    return result


def safe_protheus_path(rel_or_abs):
    """Garante que o caminho resolvido permanece estritamente dentro de C:\\Protheus\\."""
    raw = str(rel_or_abs or '').strip().strip('"').strip("'")
    if not raw:
        raise ValueError("Caminho vazio.")
    root_abs = os.path.abspath(PROTHEUS_ROOT)
    if os.path.isabs(raw):
        full = os.path.abspath(raw)
    else:
        full = os.path.abspath(os.path.join(root_abs, raw))
    root_prefix = root_abs.rstrip("\\/") + os.sep
    if not full.lower().startswith(root_prefix.lower()):
        raise ValueError(f"Caminho fora de {PROTHEUS_ROOT}: {raw}")
    return full


# ==================== INICIALIZAÇÃO DE TABELAS ====================

def init_acessos_sqlserver_tables(conn):
    cur = conn.cursor()
    cur.execute("""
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
    """)
    conn.commit()


def init_acessos_sqlite_tables(db_file, include_observacoes=False):
    conn = sqlite3.connect(db_file)
    cur = conn.cursor()
    if include_observacoes:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS tb_acessos_projetos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL UNIQUE,
            dir_relativo TEXT,
            links_json TEXT NOT NULL DEFAULT '[]',
            observacoes TEXT,
            ordem INTEGER NOT NULL DEFAULT 0,
            data_cadastro TEXT DEFAULT CURRENT_TIMESTAMP,
            ultima_atualizacao TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """)
    else:
        # Cloud / Mobile: arquiteturalmente SEM coluna observacoes e SEM dir_relativo
        cur.execute("""
        CREATE TABLE IF NOT EXISTS tb_acessos_projetos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            id_usuario INTEGER NOT NULL DEFAULT 1,
            nome TEXT NOT NULL,
            links_json TEXT NOT NULL DEFAULT '[]',
            ordem INTEGER NOT NULL DEFAULT 0,
            ultima_atualizacao TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(id_usuario, nome)
        );
        """)
    conn.commit()
    conn.close()


# ==================== CONSULTA & MANUTENÇÃO ====================

def listar_acessos(conn, use_sql, include_observacoes=True, uid=1):
    cur = conn.cursor()
    if use_sql:
        cur.execute("""
        SELECT id, nome, dir_relativo, links_json, observacoes, ordem
        FROM dbo.tb_acessos_projetos
        ORDER BY ordem ASC, id ASC;
        """)
        rows = cur.fetchall()
        out = []
        for r in rows:
            try:
                links = json.loads(r[3] or "[]")
            except Exception:
                links = []
            item = {
                "id": int(r[0]),
                "nome": r[1] or "",
                "links": normalize_links(links),
                "ordem": int(r[5] or 0),
            }
            if include_observacoes:
                item["dir_relativo"] = r[2] or ""
                item["observacoes"] = r[4] or ""
            out.append(item)
        return out
    else:
        if include_observacoes:
            cur.execute("""
            SELECT id, nome, dir_relativo, links_json, observacoes, ordem
            FROM tb_acessos_projetos
            ORDER BY ordem ASC, id ASC;
            """)
            rows = cur.fetchall()
            out = []
            for r in rows:
                try:
                    links = json.loads(r[3] or "[]")
                except Exception:
                    links = []
                out.append({
                    "id": int(r[0]),
                    "nome": r[1] or "",
                    "dir_relativo": r[2] or "",
                    "links": normalize_links(links),
                    "observacoes": r[4] or "",
                    "ordem": int(r[5] or 0),
                })
            return out
        else:
            cur.execute("""
            SELECT id, nome, links_json, ordem
            FROM tb_acessos_projetos
            WHERE id_usuario = ?
            ORDER BY ordem ASC, id ASC;
            """, (uid,))
            rows = cur.fetchall()
            out = []
            for r in rows:
                try:
                    links = json.loads(r[2] or "[]")
                except Exception:
                    links = []
                out.append({
                    "id": int(r[0]),
                    "nome": r[1] or "",
                    "links": normalize_links(links),
                    "ordem": int(r[3] or 0),
                })
            return out


def listar_acessos_para_sync_cloud(conn, use_sql):
    """
    Retorna SOMENTE nome, links (endereços) e ordem para envio à Nuvem/Celular.
    NUNCA inclui observacoes nem dir_relativo.
    """
    itens = listar_acessos(conn, use_sql, include_observacoes=False)
    safe_list = []
    for item in itens:
        clean_links = []
        for l in item.get("links", []):
            url = str(l.get("url") or "").strip().strip('"')
            label = str(l.get("label") or "").strip() or url
            if url:
                clean_links.append({"label": label, "url": url})
        safe_list.append({
            "nome": item["nome"],
            "links": clean_links,
            "ordem": item.get("ordem", 0),
        })
    return safe_list


def sync_acessos_cloud(conn, uid, acessos_list):
    """Atualiza a tabela somente-consulta na Nuvem (assistpe.db) a partir do Desktop."""
    if not isinstance(acessos_list, list):
        return 0
    cur = conn.cursor()
    now_str = get_now_br().strftime('%Y-%m-%d %H:%M:%S')
    nomes_recebidos = set()
    applied = 0

    for idx, item in enumerate(acessos_list):
        nome = str(item.get("nome") or "").strip()
        if not nome:
            continue
        nomes_recebidos.add(nome.lower())
        links = normalize_links(item.get("links") or [])
        links_json = json.dumps(links, ensure_ascii=False)
        ordem = int(item.get("ordem") if item.get("ordem") is not None else idx + 1)

        cur.execute("SELECT id FROM tb_acessos_projetos WHERE id_usuario = ? AND LOWER(nome) = LOWER(?);", (uid, nome))
        ex = cur.fetchone()
        if ex:
            cur.execute("""
            UPDATE tb_acessos_projetos
            SET nome = ?, links_json = ?, ordem = ?, ultima_atualizacao = ?
            WHERE id = ?;
            """, (nome, links_json, ordem, now_str, ex[0]))
        else:
            cur.execute("""
            INSERT INTO tb_acessos_projetos (id_usuario, nome, links_json, ordem, ultima_atualizacao)
            VALUES (?, ?, ?, ?, ?);
            """, (uid, nome, links_json, ordem, now_str))
        applied += 1

    # Remove da nuvem projetos que foram excluídos no Desktop (quando lista não vazia)
    if nomes_recebidos:
        cur.execute("SELECT id, nome FROM tb_acessos_projetos WHERE id_usuario = ?;", (uid,))
        for r in cur.fetchall():
            if (r[1] or "").lower() not in nomes_recebidos:
                cur.execute("DELETE FROM tb_acessos_projetos WHERE id = ?;", (r[0],))

    return applied


def criar_projeto_acesso(conn, use_sql, nome_raw, prefixo="5", criar_pasta=True, links=None):
    nome = sanitize_project_name(nome_raw)
    if not nome:
        return {"success": False, "error": "Nome de projeto inválido."}, 400

    tbl = "dbo.tb_acessos_projetos" if use_sql else "tb_acessos_projetos"
    cur = conn.cursor()
    cur.execute(f"SELECT id FROM {tbl} WHERE LOWER(nome) = LOWER(?);", (nome,))
    if cur.fetchone():
        return {"success": False, "error": "Projeto já cadastrado."}, 409

    dir_relativo = ""
    full_path = ""
    pref = re.sub(r'[^0-9]', '', str(prefixo or ''))
    if criar_pasta and pref:
        dir_relativo = f"{pref}.{nome}"
        full_path = safe_protheus_path(dir_relativo)
        os.makedirs(full_path, exist_ok=True)

    links_norm = normalize_links(links or [])
    links_json = json.dumps(links_norm, ensure_ascii=False)

    cur.execute(f"SELECT COALESCE(MAX(ordem), 0) + 1 FROM {tbl};")
    prox_ordem = int(cur.fetchone()[0] or 1)
    now_val = get_now_br() if use_sql else get_now_br().strftime('%Y-%m-%d %H:%M:%S')

    cur.execute(f"""
    INSERT INTO {tbl} (nome, dir_relativo, links_json, observacoes, ordem, data_cadastro, ultima_atualizacao)
    VALUES (?, ?, ?, ?, ?, ?, ?);
    """, (nome, dir_relativo or None, links_json, "", prox_ordem, now_val, now_val))
    conn.commit()

    if full_path and os.path.isdir(full_path):
        try:
            subprocess.Popen(["explorer.exe", full_path])
        except Exception:
            pass

    return {
        "success": True,
        "path": full_path,
        "project": {
            "nome": nome,
            "dir_relativo": dir_relativo,
            "links": links_norm,
            "observacoes": "",
            "ordem": prox_ordem,
        }
    }, 200


def salvar_links_projeto(conn, use_sql, nome, links):
    nome_clean = str(nome or "").strip()
    if not nome_clean:
        return {"success": False, "error": "Nome do projeto obrigatório."}, 400
    tbl = "dbo.tb_acessos_projetos" if use_sql else "tb_acessos_projetos"
    links_norm = normalize_links(links or [])
    links_json = json.dumps(links_norm, ensure_ascii=False)
    now_val = get_now_br() if use_sql else get_now_br().strftime('%Y-%m-%d %H:%M:%S')

    cur = conn.cursor()
    cur.execute(f"UPDATE {tbl} SET links_json = ?, ultima_atualizacao = ? WHERE LOWER(nome) = LOWER(?);",
                (links_json, now_val, nome_clean))
    conn.commit()
    return {"success": True, "links": links_norm}, 200


def salvar_observacao_projeto(conn, use_sql, nome, texto):
    """Salva observações ESTRITAMENTE na base local (ASSISTPE / assistpe_desktop.db)."""
    nome_clean = str(nome or "").strip()
    if not nome_clean:
        return {"success": False, "error": "Nome do projeto obrigatório."}, 400
    tbl = "dbo.tb_acessos_projetos" if use_sql else "tb_acessos_projetos"
    now_val = get_now_br() if use_sql else get_now_br().strftime('%Y-%m-%d %H:%M:%S')

    cur = conn.cursor()
    cur.execute(f"UPDATE {tbl} SET observacoes = ?, ultima_atualizacao = ? WHERE LOWER(nome) = LOWER(?);",
                (str(texto or ""), now_val, nome_clean))
    if cur.rowcount == 0:
        return {"success": False, "error": f"Projeto '{nome_clean}' não encontrado na base local."}, 404
    conn.commit()
    return {"success": True}, 200


def excluir_projeto_acesso(conn, use_sql, nome):
    nome_clean = str(nome or "").strip()
    if not nome_clean:
        return {"success": False, "error": "Nome do projeto obrigatório."}, 400
    tbl = "dbo.tb_acessos_projetos" if use_sql else "tb_acessos_projetos"
    cur = conn.cursor()
    cur.execute(f"DELETE FROM {tbl} WHERE LOWER(nome) = LOWER(?);", (nome_clean,))
    conn.commit()
    return {"success": True}, 200


def abrir_pasta_projeto(dir_relativo):
    try:
        full = safe_protheus_path(dir_relativo)
    except ValueError as e:
        return {"success": False, "error": str(e)}, 400
    if not os.path.isdir(full):
        return {"success": False, "error": f"Pasta não encontrada: {full}"}, 404
    subprocess.Popen(["explorer.exe", full])
    return {"success": True, "path": full}, 200


def executar_alvo_local(target_path):
    """Abre/executa arquivo ou script local (.cmd, .bat, etc.) dentro de C:\\Protheus."""
    try:
        full = safe_protheus_path(target_path)
    except ValueError as e:
        return {"success": False, "error": str(e)}, 400
    if not os.path.exists(full):
        return {"success": False, "error": f"Arquivo não encontrado: {full}"}, 404
    if os.path.isdir(full):
        subprocess.Popen(["explorer.exe", full])
    else:
        os.startfile(full)
    return {"success": True, "path": full}, 200


# ==================== SELEÇÃO DE NAVEGADOR (ACESSOS DESKTOP) ====================

_BROWSER_CATALOG = [
    {
        "id": "chrome",
        "nome": "Google Chrome",
        "exes": ["chrome.exe"],
        "paths": [
            r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
            r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
            r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe",
        ],
    },
    {
        "id": "edge",
        "nome": "Microsoft Edge",
        "exes": ["msedge.exe"],
        "paths": [
            r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
            r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
            r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe",
        ],
    },
    {
        "id": "firefox",
        "nome": "Mozilla Firefox",
        "exes": ["firefox.exe"],
        "paths": [
            r"%ProgramFiles%\Mozilla Firefox\firefox.exe",
            r"%ProgramFiles(x86)%\Mozilla Firefox\firefox.exe",
            r"%LOCALAPPDATA%\Mozilla Firefox\firefox.exe",
        ],
    },
    {
        "id": "brave",
        "nome": "Brave",
        "exes": ["brave.exe"],
        "paths": [
            r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"%ProgramFiles(x86)%\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe",
        ],
    },
    {
        "id": "opera",
        "nome": "Opera / Opera GX",
        "exes": ["opera.exe", "launcher.exe"],
        "paths": [
            r"%LOCALAPPDATA%\Programs\Opera\opera.exe",
            r"%LOCALAPPDATA%\Programs\Opera GX\opera.exe",
            r"%ProgramFiles%\Opera\opera.exe",
            r"%ProgramFiles%\Opera\launcher.exe",
        ],
    },
    {
        "id": "vivaldi",
        "nome": "Vivaldi",
        "exes": ["vivaldi.exe"],
        "paths": [
            r"%LOCALAPPDATA%\Vivaldi\Application\vivaldi.exe",
            r"%ProgramFiles%\Vivaldi\Application\vivaldi.exe",
        ],
    },
]


def _lookup_app_paths_windows(exe_name):
    """Consulta App Paths no Registro do Windows sem exigir winreg fora do Windows."""
    if os.name != "nt":
        return None
    try:
        import winreg
        subkey = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, subkey) as k:
                    val, _ = winreg.QueryValueEx(k, None)
                    candidate = str(val or "").strip().strip('"')
                    if candidate and os.path.isfile(candidate):
                        return candidate
            except OSError:
                continue
    except Exception:
        pass
    return None


def _find_browser_exe_windows(entry):
    for raw_p in entry.get("paths", []):
        expanded = os.path.expandvars(raw_p)
        if expanded and os.path.isfile(expanded):
            return expanded
    for exe_name in entry.get("exes", []):
        found = shutil.which(exe_name)
        if found and os.path.isfile(found):
            return found
        reg_path = _lookup_app_paths_windows(exe_name)
        if reg_path:
            return reg_path
    return None


def detectar_navegadores_disponiveis():
    """Retorna os navegadores detectados no sistema + Padrão do Windows + Personalizado."""
    itens = [
        {"id": "default", "nome": "Padrão do Windows", "path": "", "disponivel": True}
    ]
    for entry in _BROWSER_CATALOG:
        exe_path = _find_browser_exe_windows(entry)
        if exe_path:
            itens.append({
                "id": entry["id"],
                "nome": entry["nome"],
                "path": exe_path,
                "disponivel": True,
            })
    itens.append({
        "id": "custom",
        "nome": "Personalizado (.exe)...",
        "path": "",
        "disponivel": True,
    })
    return itens


def abrir_link_navegador(url, browser_id="default", custom_path=""):
    """Abre uma URL http/https no navegador escolhido sem depender do Edge App Mode."""
    clean_url = str(url or "").strip().strip('"').strip("'")
    if not re.match(r"^https?://", clean_url, flags=re.IGNORECASE):
        return {"success": False, "error": "Apenas URLs http:// ou https:// são suportadas."}, 400

    bid = str(browser_id or "default").strip().lower() or "default"
    if bid == "default":
        try:
            if os.name == "nt":
                os.startfile(clean_url)
            else:
                webbrowser.open(clean_url)
            return {
                "success": True,
                "browser": "Padrão do Windows",
                "path": "",
                "url": clean_url,
            }, 200
        except Exception as e:
            return {"success": False, "error": f"Falha ao abrir no navegador padrão: {e}"}, 500

    if bid == "custom":
        exe_path = os.path.expandvars(str(custom_path or "").strip().strip('"').strip("'"))
        if not exe_path:
            return {"success": False, "error": "Informe o caminho (.exe) do navegador personalizado."}, 400
        if not exe_path.lower().endswith(".exe"):
            return {"success": False, "error": "O navegador personalizado deve apontar para um arquivo .exe válido."}, 400
        if not os.path.isfile(exe_path):
            return {"success": False, "error": f"Executável não encontrado: {exe_path}"}, 404
        nome_browser = os.path.basename(exe_path)
    else:
        entry = next((x for x in _BROWSER_CATALOG if x["id"] == bid), None)
        if not entry:
            return {"success": False, "error": f"Navegador desconhecido: {bid}"}, 400
        exe_path = _find_browser_exe_windows(entry)
        if not exe_path:
            return {"success": False, "error": f"Navegador '{entry['nome']}' não foi encontrado nesta máquina."}, 404
        nome_browser = entry["nome"]

    try:
        subprocess.Popen([exe_path, clean_url])
        return {
            "success": True,
            "browser": nome_browser,
            "path": exe_path,
            "url": clean_url,
        }, 200
    except Exception as e:
        return {"success": False, "error": f"Erro ao iniciar {nome_browser}: {e}"}, 500
