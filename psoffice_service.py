# -*- coding: utf-8 -*-
"""
=============================================================================
ARPego Unificado - Automação Playwright Python para Portal PSOffice
=============================================================================
Port fiel de psoffice-browser-service.js para Playwright Python, mantendo o
projeto 100% Python (zero node_modules dentro do OneDrive).
Usa o Edge/Chrome já instalado no Windows (channel='msedge' / 'chrome').
"""

import calendar
import re
import threading
import unicodedata
from datetime import datetime, date, timezone, timedelta

import horas_service

TZ_BR = timezone(timedelta(hours=-3))
_ACTIVE_PORTAL_THREAD = None


def _get_now_br():
    return datetime.now(timezone.utc).astimezone(TZ_BR).replace(tzinfo=None)


def _norm(s):
    if not s:
        return ''
    return ''.join(c for c in unicodedata.normalize('NFD', str(s).lower()) if unicodedata.category(c) != 'Mn').strip()


def _import_playwright():
    try:
        from playwright.sync_api import sync_playwright
        return sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Biblioteca 'playwright' para Python não instalada. "
            "Execute o script 'scripts\\1_MIGRAR_DADOS_PARA_ASSISTPE.bat' ou 'pip install playwright'."
        ) from exc


def _launch_browser(p, headless=False):
    args = ['--window-size=1024,768', '--window-position=150,100']
    for channel in ('msedge', 'chrome', None):
        try:
            kwargs = {'headless': headless, 'slow_mo': 250, 'args': args}
            if channel:
                kwargs['channel'] = channel
            return p.chromium.launch(**kwargs)
        except Exception:
            continue
    raise RuntimeError("Não foi possível iniciar o Edge/Chrome via Playwright.")


def _check_login_error(page):
    return page.evaluate("""() => {
        const text = document.body ? document.body.innerText : '';
        if (text.includes('Usuário e/ou senha inválido(s)')) {
            return 'Usuário e/ou senha do PSOffice incorretos. Verifique nas Configurações.';
        }
        const errElem = document.querySelector('.error, .errorMessage, #msg_error, .alert');
        if (errElem && errElem.innerText.trim()) return errElem.innerText.trim();
        return null;
    }""")


def _get_horas_url(page):
    return page.evaluate("""() => {
        const a = document.querySelector('a[href*="horasnew.do"]');
        if (a) return a.href;
        const fb = Array.from(document.querySelectorAll('a')).find(el => (el.innerText || '').includes('Horas'));
        return fb ? fb.href : null;
    }""")


def _get_despesas_url(page):
    return page.evaluate("""() => {
        const a = document.querySelector('a[href*="despesas"], a[href*="naoenviados.do"]');
        if (a) return a.href;
        const fb = Array.from(document.querySelectorAll('a')).find(el => (el.innerText || '').includes('Despesas'));
        return fb ? fb.href : null;
    }""")


def _login_psoffice(page, base_url, username, password):
    page.goto(f"{base_url}/ez/core/util/login.do", wait_until='domcontentloaded', timeout=30000)
    page.fill('#user_login', username)
    page.fill('#user_pass', password)
    page.click('#button_processLogin')
    page.wait_for_timeout(2000)

    err = _check_login_error(page)
    if err:
        raise RuntimeError(f"Falha no login do PSOffice: {err}")

    try:
        page.wait_for_function("() => !window.location.href.includes('login.do')", timeout=15000)
    except Exception:
        pass

    if 'login.do' in page.url:
        try:
            page.evaluate("() => { const f = document.querySelector('form'); if (f) f.submit(); }")
            page.wait_for_function("() => !window.location.href.includes('login.do')", timeout=15000)
        except Exception:
            pass

    err2 = _check_login_error(page)
    if err2:
        raise RuntimeError(f"Falha no login do PSOffice: {err2}")


def open_portal_visual(username, password, base_url='https://psofficeapp.com.br'):
    """Abre o portal PSOffice autenticado na tela de Horas e mantém a janela aberta."""
    if not username or not password:
        raise ValueError("Usuário e senha do PSOffice não configurados.")
    base_url = base_url.rstrip('/')
    sync_playwright = _import_playwright()

    result_box = {"done": False, "url": None, "error": None}
    evt = threading.Event()

    def _runner():
        try:
            with sync_playwright() as p:
                browser = _launch_browser(p, headless=False)
                context = browser.new_context(viewport={'width': 1024, 'height': 768})
                page = context.new_page()
                _login_psoffice(page, base_url, username, password)
                try:
                    page.wait_for_selector('a[href*="horasnew.do"]', state='attached', timeout=5000)
                except Exception:
                    pass
                horas_url = _get_horas_url(page)
                if horas_url:
                    try:
                        page.goto(horas_url, wait_until='domcontentloaded', timeout=25000)
                    except Exception:
                        pass
                result_box["url"] = horas_url or page.url
                result_box["done"] = True
                evt.set()
                # Mantém a janela aberta até o usuário fechá-la manualmente
                while browser.is_connected() and len(context.pages) > 0:
                    try:
                        page.wait_for_timeout(1500)
                    except Exception:
                        break
        except Exception as exc:
            result_box["error"] = str(exc)
            evt.set()

    t = threading.Thread(target=_runner, daemon=True)
    t.start()
    evt.wait(timeout=45)

    if result_box["error"]:
        raise RuntimeError(result_box["error"])
    if not result_box["done"]:
        return {"success": True, "url": f"{base_url}/ez/core/util/login.do", "message": "Portal PSOffice abrindo em segundo plano."}
    return {
        "success": True,
        "url": result_box["url"],
        "message": "Portal PSOffice aberto, autenticado e direcionado para a tela de Horas!"
    }


def test_connection_visual(username, password, base_url='https://psofficeapp.com.br'):
    """Testa login visual no PSOffice e fecha o navegador após validar."""
    if not username or not password:
        raise ValueError("Usuário e senha do PSOffice são obrigatórios.")
    base_url = base_url.rstrip('/')
    sync_playwright = _import_playwright()

    with sync_playwright() as p:
        browser = _launch_browser(p, headless=False)
        try:
            context = browser.new_context(viewport={'width': 1024, 'height': 768})
            page = context.new_page()
            _login_psoffice(page, base_url, username, password)
            try:
                page.wait_for_selector('a[href*="horasnew.do"]', state='attached', timeout=5000)
            except Exception:
                pass
            horas_url = _get_horas_url(page)
            if horas_url:
                try:
                    page.goto(horas_url, wait_until='domcontentloaded', timeout=25000)
                except Exception:
                    pass
                page.wait_for_timeout(2000)
            final_url = horas_url or page.url
            return {
                "success": True,
                "url": final_url,
                "message": "Login no PSOffice validado com sucesso na tela de Horas!"
            }
        finally:
            try:
                browser.close()
            except Exception:
                pass


def _wait_msg_salvar(page, comentario_sel=None, timeout_ms=8000):
    """Aguarda a confirmação AJAX do PSOffice (#msgSalvar .l-salvo / .l-erro)."""
    cond_com = ""
    if comentario_sel:
        cond_com = f" && (!document.querySelector('{comentario_sel}') || document.querySelector('{comentario_sel}').readOnly === false)"
    try:
        page.wait_for_function(
            f"() => !!document.querySelector('#msgSalvar .l-salvo, #msgSalvar .l-erro'){cond_com}",
            timeout=timeout_ms,
        )
    except Exception:
        page.wait_for_timeout(800)


def _salvar_linha_inout(page, sfx, hora_ini, hora_fim, descricao):
    """Preenche início, fim e comentário via handlers AJAX nativos do PSOffice e valida persistência."""
    for sel, val in ((f"#hrInicio{sfx}", hora_ini or '08:00'), (f"#hrFim{sfx}", hora_fim or '12:00')):
        page.evaluate("""({sel, val}) => {
            const el = document.querySelector(sel);
            if (!el) return;
            const msg = document.querySelector('#msgSalvar');
            if (msg) msg.innerHTML = '';
            el.value = val;
            if (typeof salvaApontamentoInOut === 'function') {
                salvaApontamentoInOut(el);
            } else {
                el.dispatchEvent(new Event('change', {bubbles: true}));
                el.dispatchEvent(new Event('blur', {bubbles: true}));
            }
        }""", {"sel": sel, "val": val})
        _wait_msg_salvar(page)
        page.wait_for_timeout(250)

    if descricao and page.query_selector(f"#comentario{sfx}"):
        page.evaluate("""({sel, desc}) => {
            const el = document.querySelector(sel);
            if (!el) return;
            const msg = document.querySelector('#msgSalvar');
            if (msg) msg.innerHTML = '';
            el.readOnly = false;
            el.value = desc;
            if (typeof salvarComentarioInOut === 'function') {
                salvarComentarioInOut(el);
            } else {
                el.dispatchEvent(new Event('blur', {bubbles: true}));
            }
        }""", {"sel": f"#comentario{sfx}", "desc": descricao})
        _wait_msg_salvar(page, comentario_sel=f"#comentario{sfx}", timeout_ms=10000)
        page.wait_for_timeout(250)

    page.reload(wait_until='domcontentloaded', timeout=25000)
    page.wait_for_timeout(700)
    return page.evaluate("""({sfx}) => {
        const ini = document.querySelector('#hrInicio' + sfx);
        const fim = document.querySelector('#hrFim' + sfx);
        return !!(ini && ini.value && ini.value.trim() && fim && fim.value && fim.value.trim());
    }""", {"sfx": sfx})


def _ler_apontamentos_mes(page, base_url, ano, mes):
    total_days = calendar.monthrange(ano, mes)[1]
    today = _get_now_br()
    max_day = min(today.day, total_days) if (ano == today.year and mes == today.month) else total_days

    entries = []
    for d in range(1, max_day + 1):
        dt = date(ano, mes, d)
        if dt.weekday() >= 5:
            continue
        dt_iso = dt.strftime('%Y-%m-%d')
        dt_br = dt.strftime('%d/%m/%Y')
        url_dia = (
            f"{base_url}/ez/psoffice/horas/horasnew.do?"
            f"controller=com.mcfox.cron.controller.HorasNewController&state=ExibeInOut"
            f"&_mn_cdg=horasminha&_nm_ctx=minhaPagina&usuId=25&dtRef={dt_br}"
        )
        try:
            page.goto(url_dia, wait_until='domcontentloaded', timeout=20000)
        except Exception:
            continue
        page.wait_for_timeout(700)

        day_rows = page.evaluate("""(dtInfo) => {
            const rows = [];
            const hrInis = Array.from(document.querySelectorAll('input[id^="hrInicio"]'));
            const hrFims = Array.from(document.querySelectorAll('input[id^="hrFim"]'));
            const descs = Array.from(document.querySelectorAll('textarea[id^="comentario"]'));
            for (let i = 0; i < hrInis.length; i++) {
                const ini = (hrInis[i].value || '').trim();
                const fim = (hrFims[i] ? hrFims[i].value : '').trim();
                const desc = (descs[i] ? descs[i].value : '').trim();
                if (ini && fim) {
                    const [h1, m1] = ini.split(':').map(Number);
                    const [h2, m2] = fim.split(':').map(Number);
                    const horas = Math.round(((h2 + m2 / 60) - (h1 + m1 / 60)) * 100) / 100;
                    let projText = '';
                    let prev = hrInis[i].closest('tr');
                    while (prev && !projText) {
                        const txt = (prev.innerText || '').toUpperCase();
                        if (txt.includes('IFF') || txt.includes('MEXICO') || txt.includes('CALDIC') ||
                            txt.includes('QUANTIQ') || txt.includes('UNIMED') || txt.includes('BOA') ||
                            txt.includes('FACCHINI') || txt.includes('PROJETO')) {
                            projText = prev.innerText;
                        }
                        prev = prev.previousElementSibling;
                    }
                    rows.push({
                        data: dtInfo.iso, dataBr: dtInfo.br, horaInicio: ini, horaFim: fim,
                        horas: horas, descricao: desc,
                        contexto: projText.split('\\n').filter(Boolean).slice(0, 3).join(' | ')
                    });
                }
            }
            return rows;
        }""", {"iso": dt_iso, "br": dt_br})
        if day_rows:
            entries.extend(day_rows)
    return entries


def _ler_despesas_mes(page, base_url, ano, mes):
    filtro = f"/{mes:02d}/{ano}"
    abas = [
        f"{base_url}/ez/psoffice/despesas/naoenviados.do?controller=com.mcfox.cron.controller.ResumoDespesasNaoEnviadosController&state=InitSearchList&_mn_cdg=despminha&_nm_ctx=minhaPagina",
        f"{base_url}/ez/psoffice/despesas/enviados.do?controller=com.mcfox.cron.controller.ResumoDespesasEnviadosController&state=InitSearchList&_mn_cdg=despminha&_nm_ctx=minhaPagina",
        f"{base_url}/ez/psoffice/despesas/aprovados.do?controller=com.mcfox.cron.controller.ResumoDespesasAprovadosController&state=InitSearchList&_mn_cdg=despminha&_nm_ctx=minhaPagina",
        f"{base_url}/ez/psoffice/despesas/finalizados.do?controller=com.mcfox.cron.controller.ResumoDespesasFinalizadosController&state=InitSearchList&_mn_cdg=despminha&_nm_ctx=minhaPagina",
    ]
    todas = []
    keys_proc = set()

    for url_aba in abas:
        try:
            page.goto(url_aba, wait_until='domcontentloaded', timeout=25000)
        except Exception:
            continue
        page.wait_for_timeout(1000)
        resumos = page.evaluate("""(filtro) => {
            const rows = [];
            for (const tr of document.querySelectorAll('table tr')) {
                const tds = Array.from(tr.querySelectorAll('td'));
                if (tds.length >= 6) {
                    const txts = tds.map(t => (t.innerText || '').trim());
                    const dataIdx = txts.findIndex(t => /^\\d{2}\\/\\d{2}\\/\\d{4}$/.test(t));
                    if (dataIdx !== -1 && txts[dataIdx].endsWith(filtro)) {
                        const valorStr = txts[dataIdx + 1] || txts[txts.length - 1];
                        const valorLimpo = parseFloat(valorStr.replace(/[^\\d.,]/g, '').replace(',', '.')) || 0;
                        const linkEdit = tr.querySelector('a[href*="InitUpdate"]');
                        const linkKey = linkEdit ? linkEdit.href : null;
                        const km = linkKey ? linkKey.match(/key=(\\d+)/) : null;
                        const resumoNome = txts[1] || txts[0];
                        const projNome = txts[4] || '';
                        if (resumoNome && !resumoNome.includes('Saldo a receber') && resumoNome !== 'Ações' && resumoNome !== 'Resumo') {
                            rows.push({ key: km ? km[1] : null, resumo: resumoNome, projeto: projNome, dataRef: txts[dataIdx], valorTotal: valorLimpo, linkKey });
                        }
                    }
                }
            }
            return rows;
        }""", filtro)

        for r in resumos:
            if r.get('key') and r['key'] in keys_proc:
                continue
            if r.get('key'):
                keys_proc.add(r['key'])
            d, m, y = r['dataRef'].split('/')
            todas.append({
                "data": f"{y}-{m}-{d}",
                "valor": r['valorTotal'],
                "descricao": r['resumo'],
                "projeto": r['projeto'] or 'Projeto'
            })
    return todas


def sincronizar_com_psoffice(conn, use_sql, tipo='apontamentos', ano=None, mes=None):
    """Envia pendências do ASSISTPE para o PSOffice e faz reconciliação bidirecional."""
    cfg = horas_service.load_horas_config()
    username = cfg.get('psofficeUser')
    password = cfg.get('psofficePass')
    base_url = (cfg.get('psofficeUrl') or 'https://psofficeapp.com.br').rstrip('/')
    headless = not bool(cfg.get('psofficeVisualBrowser', True))

    if not username or not password:
        raise ValueError("Credenciais do PSOffice não configuradas. Preencha na aba Configurações.")

    now = _get_now_br()
    req_ano = int(ano) if ano else now.year
    req_mes = int(mes) if mes else now.month
    sync_playwright = _import_playwright()

    cur = conn.cursor()
    synced_count = 0
    sem_tarefa_count = 0
    reconciliados_count = 0
    importados_count = 0

    if tipo == 'apontamentos':
        tbl_a = "dbo.ApontamentosHoras" if use_sql else "ApontamentosHoras"
        tbl_c = "dbo.Clientes" if use_sql else "Clientes"
        date_expr = "CONVERT(VARCHAR(10), a.DataApontamento, 120)" if use_sql else "strftime('%Y-%m-%d', a.DataApontamento)"
        cur.execute(f"""
        SELECT a.Id, {date_expr}, a.HoraInicio, a.HoraFim, a.HorasTrabalhadas, a.Projeto, a.DescricaoTarefa, c.Nome
        FROM {tbl_a} a LEFT JOIN {tbl_c} c ON a.ClienteId = c.Id
        WHERE a.StatusPsoffice IN ('nao_lancado', 'pendente', 'erro') OR a.StatusPsoffice IS NULL;
        """)
        pendentes = [
            {
                "Id": r[0], "DataApontamento": str(r[1])[:10], "HoraInicio": horas_service.format_time_str(r[2]),
                "HoraFim": horas_service.format_time_str(r[3]), "HorasTrabalhadas": float(r[4] or 0),
                "Projeto": r[5] or '', "DescricaoTarefa": r[6] or '', "NomeCliente": r[7] or r[5] or ''
            }
            for r in cur.fetchall()
        ]
        sem_desc = [x for x in pendentes if not x['DescricaoTarefa'].strip()]
        com_desc = [x for x in pendentes if x['DescricaoTarefa'].strip()]

        for item in sem_desc:
            cur.execute(f"UPDATE {tbl_a} SET StatusPsoffice = 'sem_tarefa' WHERE Id = ?;", (item['Id'],))
            sem_tarefa_count += 1
        conn.commit()

        ps_entries = []
        with sync_playwright() as p:
            browser = _launch_browser(p, headless=headless)
            try:
                context = browser.new_context(viewport={'width': 1024, 'height': 768})
                page = context.new_page()
                _login_psoffice(page, base_url, username, password)

                for item in com_desc:
                    try:
                        y, m, d = item['DataApontamento'].split('-')
                        dt_ref = f"{d}/{m}/{y}"
                        url_dia = (
                            f"{base_url}/ez/psoffice/horas/horasnew.do?"
                            f"controller=com.mcfox.cron.controller.HorasNewController&state=ExibeInOut"
                            f"&_mn_cdg=horasminha&_nm_ctx=minhaPagina&usuId=25&dtRef={dt_ref}"
                        )
                        page.goto(url_dia, wait_until='domcontentloaded', timeout=25000)
                        page.wait_for_timeout(1800)

                        cli_n = _norm(item['NomeCliente'])
                        proj_n = _norm(item['Projeto'])

                        # Verifica se já existe no dia
                        already = page.evaluate("""({cliN, hIni, hFim}) => {
                            const norm = s => (s||'').toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,'').trim();
                            const normT = t => { if(!t) return ''; const p = t.trim().split(':'); return `${parseInt(p[0],10)}:${p[1]||'00'}`; };
                            const match = txt => {
                                const t = norm(txt);
                                if (cliN.includes('caldic') || cliN.includes('quantiq')) return t.includes('caldic') || t.includes('quantiq');
                                if (cliN.includes('iff') || cliN.includes('mexico')) return t.includes('iff') || t.includes('mexico');
                                if (cliN.includes('unimed')) return t.includes('unimed');
                                if (cliN.includes('facchini')) return t.includes('facchini');
                                if (cliN.includes('boa')) return t.includes('boa');
                                return cliN && t.includes(cliN);
                            };
                            for (const ini of document.querySelectorAll('input[id^="hrInicio"]')) {
                                let prev = ini.closest('tr'), ok = false;
                                while (prev) { if (match(prev.innerText)) { ok = true; break; } prev = prev.previousElementSibling; }
                                if (ok) {
                                    const sfx = ini.id.replace('hrInicio', '');
                                    const fim = document.querySelector('#hrFim' + sfx);
                                    if (normT(ini.value) === normT(hIni) && normT(fim ? fim.value : '') === normT(hFim)) return true;
                                }
                            }
                            return false;
                        }""", {"cliN": cli_n, "hIni": item['HoraInicio'], "hFim": item['HoraFim']})

                        if already:
                            cur.execute(f"UPDATE {tbl_a} SET StatusPsoffice = 'lancado' WHERE Id = ?;", (item['Id'],))
                            synced_count += 1
                            continue

                        target_id = page.evaluate("""({cliN, projN}) => {
                            const norm = s => (s||'').toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,'').trim();
                            const match = txt => {
                                const t = norm(txt);
                                if (cliN.includes('caldic') || cliN.includes('quantiq')) return t.includes('caldic') || t.includes('quantiq');
                                if (cliN.includes('iff') || cliN.includes('mexico')) return t.includes('iff') || t.includes('mexico');
                                if (cliN.includes('unimed')) return t.includes('unimed');
                                if (cliN.includes('facchini')) return t.includes('facchini');
                                if (cliN.includes('boa')) return t.includes('boa');
                                return (cliN && t.includes(cliN)) || (projN && t.includes(projN));
                            };
                            for (const ini of document.querySelectorAll('input[id^="hrInicio"]')) {
                                let prev = ini.closest('tr'), ok = false;
                                while (prev) { if (match(prev.innerText)) { ok = true; break; } prev = prev.previousElementSibling; }
                                if (ok && (!ini.value || !ini.value.trim())) return ini.id;
                            }
                            return null;
                        }""", {"cliN": cli_n, "projN": proj_n})

                        if target_id:
                            sfx = target_id.replace('hrInicio', '')
                            saved_ok = _salvar_linha_inout(
                                page,
                                sfx,
                                item['HoraInicio'] or '08:00',
                                item['HoraFim'] or '12:00',
                                item['DescricaoTarefa'],
                            )
                            if saved_ok:
                                cur.execute(f"UPDATE {tbl_a} SET StatusPsoffice = 'lancado' WHERE Id = ?;", (item['Id'],))
                                synced_count += 1
                            else:
                                cur.execute(f"UPDATE {tbl_a} SET StatusPsoffice = 'pendente' WHERE Id = ?;", (item['Id'],))
                        else:
                            cur.execute(f"UPDATE {tbl_a} SET StatusPsoffice = 'sem_tarefa' WHERE Id = ?;", (item['Id'],))
                            sem_tarefa_count += 1
                    except Exception:
                        cur.execute(f"UPDATE {tbl_a} SET StatusPsoffice = 'sem_tarefa' WHERE Id = ?;", (item['Id'],))
                        sem_tarefa_count += 1
                conn.commit()

                try:
                    ps_entries = _ler_apontamentos_mes(page, base_url, req_ano, req_mes)
                except Exception:
                    ps_entries = []
            finally:
                try:
                    browser.close()
                except Exception:
                    pass

        # Reconciliação bidirecional (PSOffice -> ASSISTPE)
        for entry in ps_entries:
            ctx = (entry.get('contexto') or '').upper()
            inferred_cli, inferred_proj = 'Outros', 'Projeto'
            if 'IFF' in ctx:
                inferred_cli, inferred_proj = 'IFF MÉXICO', 'Testes Integrados'
            elif 'CALDIC' in ctx or 'QUANTIQ' in ctx:
                inferred_cli, inferred_proj = 'Caldic', 'Controle de lotes'
            elif 'UNIMED' in ctx:
                inferred_cli, inferred_proj = 'Unimed Campinas', 'Suporte Pós Go Live'
            elif 'FACCHINI' in ctx:
                inferred_cli, inferred_proj = 'FACCHINI', 'apoio em ABAP'
            elif 'BOA' in ctx:
                inferred_cli, inferred_proj = 'Boa Assist', 'Pré Venda'

            date_cond = "CONVERT(VARCHAR(10), DataApontamento, 120) = ?" if use_sql else "DataApontamento = ?"
            cur.execute(f"""
            SELECT Id, StatusPsoffice FROM {tbl_a}
            WHERE {date_cond} AND HoraInicio = ? AND HoraFim = ?;
            """, (entry['data'], entry['horaInicio'], entry['horaFim']))
            found = cur.fetchone()
            if found:
                if (found[1] or '').lower() not in ('lancado', 'ok'):
                    cur.execute(f"UPDATE {tbl_a} SET StatusPsoffice = 'lancado' WHERE Id = ?;", (found[0],))
                    reconciliados_count += 1
            else:
                cid = horas_service.get_or_create_cliente(conn, use_sql, inferred_cli)
                ok, _, code = horas_service.criar_apontamento(conn, use_sql, {
                    "clienteId": cid, "nomeCliente": inferred_cli,
                    "data": entry['data'], "horaInicio": entry['horaInicio'], "horaFim": entry['horaFim'],
                    "horas": entry['horas'], "projeto": inferred_proj,
                    "descricao": entry.get('descricao') or 'Apontamento importado do PSOffice',
                    "status": "lancado"
                })
                if ok and code == 201:
                    importados_count += 1
        conn.commit()
    else:
        # Reconciliação de despesas
        tbl_d = "dbo.Despesas" if use_sql else "Despesas"
        with sync_playwright() as p:
            browser = _launch_browser(p, headless=headless)
            try:
                context = browser.new_context(viewport={'width': 1024, 'height': 768})
                page = context.new_page()
                _login_psoffice(page, base_url, username, password)
                ps_desp = _ler_despesas_mes(page, base_url, req_ano, req_mes)
            finally:
                try:
                    browser.close()
                except Exception:
                    pass

        for entry in ps_desp:
            date_cond = "CONVERT(VARCHAR(10), DataDespesa, 120) = ?" if use_sql else "DataDespesa = ?"
            cur.execute(f"SELECT Id, StatusPsoffice FROM {tbl_d} WHERE {date_cond} AND ABS(Valor - ?) < 0.05;",
                        (entry['data'], entry['valor']))
            found = cur.fetchone()
            if found:
                if (found[1] or '').lower() not in ('lancado', 'ok'):
                    cur.execute(f"UPDATE {tbl_d} SET StatusPsoffice = 'lancado' WHERE Id = ?;", (found[0],))
                    reconciliados_count += 1
            else:
                ok, _, code = horas_service.criar_despesa(conn, use_sql, {
                    "nomeCliente": entry['projeto'], "projeto": entry['projeto'],
                    "data": entry['data'], "valor": entry['valor'],
                    "descricao": entry['descricao']
                })
                if ok and code == 201:
                    importados_count += 1
        conn.commit()

    parts = []
    lbl = 'despesa(s)' if tipo == 'despesas' else 'apontamento(s)'
    if synced_count:
        parts.append(f"{synced_count} {lbl} enviada(s) ao PSOffice")
    if sem_tarefa_count:
        parts.append(f"{sem_tarefa_count} marcada(s) como 'Sem Tarefa'")
    if reconciliados_count:
        parts.append(f"{reconciliados_count} atualizada(s) como 'Lançado'")
    if importados_count:
        parts.append(f"{importados_count} importada(s) do PSOffice")
    msg = (", ".join(parts) + ".") if parts else "Tudo já está 100% sincronizado entre o ARPego (ASSISTPE) e o PSOffice!"

    return {
        "success": True,
        "count": synced_count,
        "semTarefaCount": sem_tarefa_count,
        "reconciliadosCount": reconciliados_count,
        "importadosCount": importados_count,
        "message": msg
    }
