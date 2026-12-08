// ============================================================================
// ARPego Unificado - Frontend dos Módulos de Horas, Despesas, Banco de Horas,
// Configurações PSOffice e Reconhecimento de Voz (Tecla G)
// ============================================================================

let todosApontamentos = [];
let apontamentosVisiveis = [];
let todasDespesas = [];
let listaClientesHoras = [];
let dadosMesCorrenteGlobal = null;
let horasModuloInicializado = false;

// ==================== HELPERS DE HORÁRIO E DATA ====================
function hTimeToMinutes(timeStr) {
  if (!timeStr) return null;
  const parts = String(timeStr).split(':');
  if (parts.length < 2) return null;
  const h = parseInt(parts[0], 10);
  const m = parseInt(parts[1], 10);
  if (isNaN(h) || isNaN(m)) return null;
  return h * 60 + m;
}

function hMinutesToTime(mins) {
  if (mins === null || isNaN(mins)) return '';
  const norm = ((Math.round(mins) % 1440) + 1440) % 1440;
  const h = String(Math.floor(norm / 60)).padStart(2, '0');
  const m = String(Math.floor(norm % 60)).padStart(2, '0');
  return `${h}:${m}`;
}

function hNormalizarDataInput(dataStr) {
  if (!dataStr) return '';
  let s = String(dataStr).trim();
  if (s.includes('T')) s = s.split('T')[0];
  if (s.includes('/')) {
    const p = s.split('/');
    if (p.length === 3) return `${p[2]}-${p[1].padStart(2, '0')}-${p[0].padStart(2, '0')}`;
  }
  return s;
}

function hHojeIso() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function hObterDiaSemana(dataStr) {
  if (!dataStr || dataStr === 'Sem Data') return { curto: '', completo: '' };
  const parts = dataStr.split('-');
  if (parts.length !== 3) return { curto: '', completo: '' };
  const dt = new Date(parseInt(parts[0], 10), parseInt(parts[1], 10) - 1, parseInt(parts[2], 10));
  if (isNaN(dt.getTime())) return { curto: '', completo: '' };
  const curto = ['Dom', 'Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb'];
  const comp = ['Domingo', 'Segunda-feira', 'Terça-feira', 'Quarta-feira', 'Quinta-feira', 'Sexta-feira', 'Sábado'];
  return { curto: curto[dt.getDay()], completo: comp[dt.getDay()] };
}

function hCalcHorarios(origem, prefix) {
  const elIn = document.getElementById(prefix + 'HoraInicio');
  const elFm = document.getElementById(prefix + 'HoraFim');
  const elHr = document.getElementById(prefix + 'Horas');
  if (!elIn || !elFm || !elHr) return;

  const minIn = hTimeToMinutes(elIn.value);
  const minFm = hTimeToMinutes(elFm.value);
  const valHr = parseFloat(elHr.value);

  if (origem === 'inicio' || origem === 'fim') {
    if (minIn !== null && minFm !== null) {
      let diff = minFm - minIn;
      if (diff < 0) diff += 1440;
      elHr.value = Math.round((diff / 60) * 100) / 100;
    } else if (origem === 'inicio' && minIn !== null && !isNaN(valHr) && valHr > 0) {
      elFm.value = hMinutesToTime(minIn + valHr * 60);
    } else if (origem === 'fim' && minFm !== null && !isNaN(valHr) && valHr > 0) {
      elIn.value = hMinutesToTime(minFm - valHr * 60);
    }
  } else if (origem === 'horas' && !isNaN(valHr) && valHr > 0) {
    if (minIn !== null) elFm.value = hMinutesToTime(minIn + valHr * 60);
    else if (minFm !== null) elIn.value = hMinutesToTime(minFm - valHr * 60);
  }
}

function hToast(msg) {
  if (typeof showToast === 'function') showToast(msg);
  else alert(msg);
}

// ==================== COMPETÊNCIA E INICIALIZAÇÃO ====================
function initHorasModule() {
  if (horasModuloInicializado) return;
  horasModuloInicializado = true;

  const now = new Date();
  const selAno = document.getElementById('hSelectAno');
  const selMes = document.getElementById('hSelectMes');
  if (selAno) {
    const anoAtual = String(now.getFullYear());
    if (!Array.from(selAno.options).some(o => o.value === anoAtual)) {
      const opt = document.createElement('option');
      opt.value = anoAtual;
      opt.text = anoAtual;
      selAno.insertBefore(opt, selAno.options[1] || null);
    }
    selAno.value = anoAtual;
  }
  if (selMes) selMes.value = String(now.getMonth() + 1);

  const inDataDesp = document.getElementById('hDespData');
  if (inDataDesp && !inDataDesp.value) inDataDesp.value = hHojeIso();

  carregarClientesHoras();
  carregarConfigHoras();
  inicializarVozUnificada();
  window.addEventListener('online', () => flushHorasOfflineQueue());
  if (navigator.onLine) flushHorasOfflineQueue();
}

// ==================== FILA OFFLINE (HORAS & DESPESAS MOBILE) ====================
const H_OFFLINE_Q_KEY = 'arpego_horas_offline_queue';

function enqueueHorasOffline(endpoint, payload) {
  try {
    const q = JSON.parse(localStorage.getItem(H_OFFLINE_Q_KEY) || '[]');
    q.push({ endpoint, payload, ts: new Date().toISOString() });
    localStorage.setItem(H_OFFLINE_Q_KEY, JSON.stringify(q));
  } catch (e) {}
}

async function flushHorasOfflineQueue() {
  if (!navigator.onLine) return;
  let q = [];
  try { q = JSON.parse(localStorage.getItem(H_OFFLINE_Q_KEY) || '[]'); } catch (e) { return; }
  if (!q.length) return;
  const remaining = [];
  let sent = 0;
  for (const item of q) {
    try {
      const res = await fetch(item.endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(item.payload)
      });
      if (res.ok) sent++;
      else remaining.push(item);
    } catch (e) {
      remaining.push(item);
    }
  }
  localStorage.setItem(H_OFFLINE_Q_KEY, JSON.stringify(remaining));
  if (sent > 0) {
    hToast(`🟢 ${sent} lançamento(s) offline sincronizado(s)!`);
    carregarApontamentosHoras();
    carregarDespesasHoras();
  }
}

function onCompetenciaChange() {
  const secHoras = document.getElementById('section-horas');
  const secDesp = document.getElementById('section-despesas');
  const secBh = document.getElementById('section-banco-horas');
  if (secHoras && secHoras.style.display !== 'none') carregarApontamentosHoras();
  if (secDesp && secDesp.style.display !== 'none') carregarDespesasHoras();
  if (secBh && secBh.style.display !== 'none') carregarBancoHorasUnificado();
}

// ==================== CLIENTES E CONFIGURAÇÕES ====================
async function carregarClientesHoras() {
  try {
    const res = await fetch('/api/clientes');
    const data = await res.json();
    if (!Array.isArray(data)) return;
    listaClientesHoras = data;

    const dl = document.getElementById('dlClientesHoras');
    if (dl) dl.innerHTML = data.map(c => `<option value="${c.Nome}">`).join('');

    const sel = document.getElementById('hFiltroCliente');
    if (sel) {
      const val = sel.value || 'TODOS';
      sel.innerHTML = '<option value="TODOS">Todos os Clientes</option>' +
        data.map(c => `<option value="${c.Nome}">${c.Nome}</option>`).join('');
      sel.value = val;
    }
  } catch (e) {
    console.warn('[Horas] Erro ao carregar clientes:', e);
  }
}

function atualizarDatalistProjetosHoras(lista) {
  const dl = document.getElementById('dlProjetosHoras');
  if (!dl || !Array.isArray(lista)) return;
  const unicos = Array.from(new Set(lista.map(x => (x.Projeto || '').trim()).filter(Boolean))).sort();
  if (unicos.length > 0) {
    dl.innerHTML = unicos.map(p => `<option value="${p}">`).join('');
  }
}

async function carregarConfigHoras() {
  try {
    const res = await fetch('/api/config');
    const cfg = await res.json();
    if (!cfg || cfg.error) return;
    const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v ?? ''; };
    setVal('cfgNomeEmpresa', cfg.nomeEmpresa || 'ARPego - Assistente Pessoal');
    setVal('cfgEmpresaFat', cfg.empresaFaturamento || 'BOA Digital');
    setVal('cfgValorHora', cfg.valorHoraBase || 88);
    setVal('cfgPsUser', cfg.psofficeUser || '');
    setVal('cfgPsPass', cfg.psofficePass || '');
    const chkVis = document.getElementById('cfgPsVisual');
    if (chkVis) chkVis.checked = cfg.psofficeVisualBrowser !== false;
    const lblFat = document.getElementById('hLblEmpresaFat');
    if (lblFat) lblFat.innerText = cfg.empresaFaturamento || 'BOA Digital';
  } catch (e) {}
}

async function salvarConfigHoras() {
  const payload = {
    nomeEmpresa: (document.getElementById('cfgNomeEmpresa')?.value || '').trim(),
    empresaFaturamento: (document.getElementById('cfgEmpresaFat')?.value || '').trim(),
    valorHoraBase: parseFloat(document.getElementById('cfgValorHora')?.value) || 88.0,
    psofficeUser: (document.getElementById('cfgPsUser')?.value || '').trim(),
    psofficePass: document.getElementById('cfgPsPass')?.value || '',
    psofficeVisualBrowser: !!document.getElementById('cfgPsVisual')?.checked
  };
  try {
    const res = await fetch('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const d = await res.json();
    if (res.ok && d.success) {
      hToast('✅ Configurações de Faturamento & PSOffice salvas!');
      carregarConfigHoras();
    } else {
      alert('❌ Erro ao salvar: ' + (d.error || 'Falha desconhecida'));
    }
  } catch (e) {
    alert('❌ Erro de conexão ao salvar configurações.');
  }
}

// ==================== APONTAMENTOS DE HORAS ====================
async function carregarApontamentosHoras() {
  const ano = document.getElementById('hSelectAno')?.value || '';
  const mes = document.getElementById('hSelectMes')?.value || '';
  const modo = document.getElementById('hModoVisualizacao')?.value || 'agrupado_dia';

  if (modo === 'planilha_mes_corrente') {
    await carregarGrelhaExcelMesCorrente();
    return;
  }

  restaurarCabecalhoHorasPadrao();
  const tbody = document.getElementById('hTabelaCorpo');

  const cacheKey = `arpego_u_apont_${ano || 'all'}_${mes || 'all'}`;
  const cached = localStorage.getItem(cacheKey);
  if (cached) {
    try {
      const parsed = JSON.parse(cached);
      if (Array.isArray(parsed)) {
        todosApontamentos = parsed;
        filtrarTabelaHoras();
        atualizarDatalistProjetosHoras(todosApontamentos);
      }
    } catch (e) {}
  } else if (tbody) {
    tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; padding:26px; color:#94a3b8;">Carregando apontamentos do ASSISTPE...</td></tr>';
  }

  try {
    const res = await fetch(`/api/apontamentos?ano=${ano}&mes=${mes}&limit=500`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    if (Array.isArray(data)) {
      todosApontamentos = data;
      localStorage.setItem(cacheKey, JSON.stringify(data));
      filtrarTabelaHoras();
      atualizarDatalistProjetosHoras(todosApontamentos);
      if (typeof checkApontamentosStatus === 'function') checkApontamentosStatus();
    }
  } catch (e) {
    console.warn('[Horas] Erro ao carregar apontamentos:', e);
    if (tbody && (!todosApontamentos || todosApontamentos.length === 0)) {
      tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; padding:26px; color:#facc15;">⚠️ Não foi possível consultar apontamentos no momento.</td></tr>';
    }
  }
}

function restaurarCabecalhoHorasPadrao() {
  const thead = document.getElementById('hTabelaCabecalho');
  if (!thead) return;
  thead.innerHTML = `
    <tr>
      <th>Data</th>
      <th>Cliente / Projeto</th>
      <th>Horário</th>
      <th style="text-align:center;">Horas</th>
      <th>Descrição da Atividade</th>
      <th style="text-align:center;">Status PSOffice</th>
      <th style="text-align:center;">Ações</th>
    </tr>
  `;
}

function filtrarTabelaHoras() {
  const q = (document.getElementById('hFiltroBusca')?.value || '').toLowerCase().trim();
  const stF = document.getElementById('hFiltroStatus')?.value || 'TODOS';
  const cliF = document.getElementById('hFiltroCliente')?.value || 'TODOS';

  const filtrados = (todosApontamentos || []).filter(item => {
    const st = (item.StatusPsoffice || '').toLowerCase().trim();
    let okSt = true;
    if (stF === 'ok') okSt = (st === 'ok' || st === 'lancado');
    else if (stF === 'sem_tarefa') okSt = (st === 'sem_tarefa' || st === 'tarefa');
    else if (stF === 'nao_lancado') okSt = (st === 'nao_lancado' || st === '' || st === 'pendente');

    const okCli = (cliF === 'TODOS') || ((item.NomeCliente || '').toLowerCase() === cliF.toLowerCase());
    const okTxt = !q ||
      (item.NomeCliente && item.NomeCliente.toLowerCase().includes(q)) ||
      (item.Projeto && item.Projeto.toLowerCase().includes(q)) ||
      (item.DescricaoTarefa && item.DescricaoTarefa.toLowerCase().includes(q));

    return okSt && okCli && okTxt;
  });

  renderizarTabelaHoras(filtrados);
}

function atualizarResumoHorasUI(dias, totalHoras, media, qtd, statusSource) {
  const setT = (id, v) => { const el = document.getElementById(id); if (el) el.innerText = v; };
  setT('hResDias', dias || 0);
  setT('hResTotal', `${(totalHoras || 0).toFixed(1)}h`);
  setT('hResMedia', `${(media || 0).toFixed(1)}h/dia`);
  setT('hResQtd', qtd || 0);

  let lH = 0, lQ = 0, sH = 0, sQ = 0, nH = 0, nQ = 0;
  if (Array.isArray(statusSource)) {
    statusSource.forEach(it => {
      const st = (it.StatusPsoffice || '').toLowerCase().trim();
      const hr = parseFloat(it.HorasTrabalhadas) || 0;
      if (st === 'ok' || st === 'lancado') { lH += hr; lQ++; }
      else if (st === 'sem_tarefa' || st === 'tarefa') { sH += hr; sQ++; }
      else { nH += hr; nQ++; }
    });
  } else if (statusSource && typeof statusSource === 'object') {
    lH = statusSource.lancadoHs || 0; lQ = statusSource.lancadoQtd || 0;
    sH = statusSource.semTarefaHs || 0; sQ = statusSource.semTarefaQtd || 0;
    nH = statusSource.naoLancadoHs || 0; nQ = statusSource.naoLancadoQtd || 0;
  }
  setT('hResLanc', `${lH.toFixed(1)}h (${lQ})`);
  setT('hResSem', `${sH.toFixed(1)}h (${sQ})`);
  setT('hResNao', `${nH.toFixed(1)}h (${nQ})`);
}

function renderStatusSelectHoras(id, statusAtual) {
  const st = (statusAtual || '').toLowerCase().trim();
  let cls = 'h-st-nao';
  if (st === 'ok' || st === 'lancado') cls = 'h-st-ok';
  else if (st === 'sem_tarefa' || st === 'tarefa') cls = 'h-st-sem';

  return `
    <select onchange="atualizarStatusApontamento(${id}, this.value)" class="h-status-sel ${cls}">
      <option value="nao_lancado" ${st === 'nao_lancado' || st === 'pendente' || (!st) ? 'selected' : ''}>⚪ NÃO LANÇADO</option>
      <option value="lancado" ${st === 'ok' || st === 'lancado' ? 'selected' : ''}>🟢 LANÇADO</option>
      <option value="sem_tarefa" ${st === 'sem_tarefa' || st === 'tarefa' ? 'selected' : ''}>🟡 SEM TAREFA</option>
    </select>
  `;
}

function agruparHorasPorData(lista) {
  const map = {};
  (lista || []).forEach(it => {
    const k = it.DataApontamento || 'Sem Data';
    if (!map[k]) map[k] = [];
    map[k].push(it);
  });
  return Object.keys(map).sort((a, b) => b.localeCompare(a)).map(k => {
    const itens = map[k].sort((a, b) => (a.HoraInicio || '').localeCompare(b.HoraInicio || ''));
    const totalHoras = itens.reduce((s, x) => s + (parseFloat(x.HorasTrabalhadas) || 0), 0);
    const dataFmt = k !== 'Sem Data' ? k.split('-').reverse().join('/') : 'Sem Data';
    const ds = hObterDiaSemana(k);
    return { dataKey: k, dataFmt, diaSemana: ds.completo, diaCurto: ds.curto, totalHoras, itens };
  });
}

function renderizarTabelaHoras(lista) {
  apontamentosVisiveis = lista || [];
  const tbody = document.getElementById('hTabelaCorpo');
  if (!tbody) return;
  const modo = document.getElementById('hModoVisualizacao')?.value || 'agrupado_dia';

  if (!lista || lista.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="7" style="text-align:center; padding:32px; color:#94a3b8;">
          <div style="margin-bottom:10px;">Nenhum registro encontrado para a competência/filtros selecionados.</div>
          <button class="btn-sync" onclick="limparFiltrosCompetenciaHoras()">🌐 Exibir Todos os Lançamentos</button>
        </td>
      </tr>`;
    atualizarResumoHorasUI(0, 0, 0, 0, []);
    return;
  }

  const grupos = agruparHorasPorData(lista);
  const totalGeral = lista.reduce((s, x) => s + (parseFloat(x.HorasTrabalhadas) || 0), 0);
  const media = grupos.length > 0 ? totalGeral / grupos.length : 0;
  atualizarResumoHorasUI(grupos.length, totalGeral, media, lista.length, lista);

  let html = '';
  if (modo === 'agrupado_dia') {
    html = grupos.map(g => {
      const hdr = `
        <tr style="background:#0f172a;">
          <td colspan="7" style="padding:8px 12px; border-top:2px solid #334155;">
            <div style="display:flex; justify-content:space-between; align-items:center;">
              <div>
                <span style="color:#facc15; font-family:monospace; font-weight:800;">📅 ${g.dataFmt}</span>
                ${g.diaSemana ? `<span style="background:#1e293b; color:#e2e8f0; padding:2px 7px; border-radius:5px; font-size:0.72rem; margin-left:6px;">${g.diaSemana}</span>` : ''}
                <span style="color:#94a3b8; font-size:0.72rem; margin-left:6px;">(${g.itens.length} lançamento${g.itens.length === 1 ? '' : 's'})</span>
              </div>
              <div>
                <span style="color:#94a3b8; font-size:0.72rem; margin-right:6px;">Total do Dia:</span>
                <span style="color:#4ade80; font-family:monospace; font-weight:800; background:#065f4630; border:1px solid #16a34a60; padding:2px 9px; border-radius:999px;">${g.totalHoras.toFixed(1)}h</span>
              </div>
            </div>
          </td>
        </tr>`;
      const rows = g.itens.map(item => {
        const hor = (item.HoraInicio && item.HoraFim) ? `${item.HoraInicio} - ${item.HoraFim}` : (item.HoraInicio || '-');
        return `
          <tr>
            <td style="font-family:monospace; font-size:0.78rem; color:#94a3b8; padding-left:18px;">└─ <strong style="color:#e2e8f0;">${g.dataFmt}</strong> ${g.diaCurto ? `(${g.diaCurto})` : ''}</td>
            <td><strong style="color:#fff;">${item.NomeCliente}</strong> <span style="color:#94a3b8; font-size:0.75rem;">(${item.Projeto})</span></td>
            <td style="font-family:monospace; font-size:0.78rem; color:#cbd5e1;">${hor}</td>
            <td style="text-align:center; font-family:monospace; font-weight:800; color:#4ade80;">${item.HorasTrabalhadas}h</td>
            <td style="font-size:0.8rem; color:#cbd5e1; white-space:pre-wrap; max-width:340px;">${item.DescricaoTarefa || '-'}</td>
            <td style="text-align:center;">${renderStatusSelectHoras(item.Id, item.StatusPsoffice)}</td>
            <td style="text-align:center; white-space:nowrap;">
              <button class="btn-icon" onclick="copiarApontamentoHoras(${item.Id})" title="Copiar">📋</button>
              <button class="btn-icon" onclick="abrirModalApontamentoHoras(${item.Id})" title="Editar">✏️</button>
              <button class="btn-icon" onclick="excluirApontamentoHoras(${item.Id})" title="Excluir" style="border-color:#ef444460; color:#f87171;">🗑️</button>
            </td>
          </tr>`;
      }).join('');
      return hdr + rows;
    }).join('');
  } else if (modo === 'resumo_dia') {
    html = grupos.map(g => {
      const clis = Array.from(new Set(g.itens.map(x => `${x.NomeCliente} (${x.Projeto})`))).join(', ');
      const hor = (g.itens[0]?.HoraInicio && g.itens[g.itens.length - 1]?.HoraFim) ? `${g.itens[0].HoraInicio} - ${g.itens[g.itens.length - 1].HoraFim}` : `${g.itens.length} lanç.`;
      const descs = g.itens.map(x => x.DescricaoTarefa).filter(Boolean).join(' | ');
      return `
        <tr>
          <td style="font-family:monospace; font-weight:700; color:#facc15;">📅 ${g.dataFmt} <span style="color:#94a3b8; font-weight:400;">(${g.diaSemana})</span></td>
          <td style="color:#fff; font-weight:600;">${clis}</td>
          <td style="font-family:monospace; color:#cbd5e1;">${hor}</td>
          <td style="text-align:center; font-family:monospace; font-weight:800; color:#4ade80;">${g.totalHoras.toFixed(1)}h</td>
          <td style="font-size:0.8rem; color:#cbd5e1;">${descs || '-'}</td>
          <td style="text-align:center; font-size:0.75rem; color:#94a3b8;">${g.itens.length} item(ns)</td>
          <td style="text-align:center;"><button class="btn-icon" onclick="document.getElementById('hModoVisualizacao').value='agrupado_dia'; renderizarTabelaHoras(apontamentosVisiveis);">🔍 Detalhar</button></td>
        </tr>`;
    }).join('');
  } else {
    html = lista.map(item => {
      const dataFmt = item.DataApontamento ? item.DataApontamento.split('-').reverse().join('/') : '-';
      const ds = hObterDiaSemana(item.DataApontamento);
      const hor = (item.HoraInicio && item.HoraFim) ? `${item.HoraInicio} - ${item.HoraFim}` : (item.HoraInicio || '-');
      return `
        <tr>
          <td style="font-family:monospace; font-size:0.78rem; color:#cbd5e1;">${dataFmt} ${ds.curto ? `(${ds.curto})` : ''}</td>
          <td><strong style="color:#fff;">${item.NomeCliente}</strong> <span style="color:#94a3b8; font-size:0.75rem;">(${item.Projeto})</span></td>
          <td style="font-family:monospace; font-size:0.78rem; color:#cbd5e1;">${hor}</td>
          <td style="text-align:center; font-family:monospace; font-weight:800; color:#4ade80;">${item.HorasTrabalhadas}h</td>
          <td style="font-size:0.8rem; color:#cbd5e1; white-space:pre-wrap; max-width:340px;">${item.DescricaoTarefa || '-'}</td>
          <td style="text-align:center;">${renderStatusSelectHoras(item.Id, item.StatusPsoffice)}</td>
          <td style="text-align:center; white-space:nowrap;">
            <button class="btn-icon" onclick="copiarApontamentoHoras(${item.Id})" title="Copiar">📋</button>
            <button class="btn-icon" onclick="abrirModalApontamentoHoras(${item.Id})" title="Editar">✏️</button>
            <button class="btn-icon" onclick="excluirApontamentoHoras(${item.Id})" title="Excluir" style="border-color:#ef444460; color:#f87171;">🗑️</button>
          </td>
        </tr>`;
    }).join('');
  }

  html += `
    <tr style="background:#0f172a; font-weight:800; border-top:2px solid #22c55e80;">
      <td colspan="3" style="text-align:right; color:#cbd5e1;">TOTAL DO PERÍODO (${grupos.length} dias):</td>
      <td style="text-align:center; font-family:monospace; color:#4ade80; font-size:0.95rem;">${totalGeral.toFixed(1)}h</td>
      <td colspan="3" style="color:#94a3b8; font-weight:400;">${lista.length} lançamento(s)</td>
    </tr>`;
  tbody.innerHTML = html;
}

function limparFiltrosCompetenciaHoras() {
  const a = document.getElementById('hSelectAno');
  const m = document.getElementById('hSelectMes');
  if (a) a.value = '';
  if (m) m.value = '';
  carregarApontamentosHoras();
}

// ==================== GRELHA MÊS CORRENTE (ESTILO EXCEL) ====================
async function carregarGrelhaExcelMesCorrente() {
  const now = new Date();
  const ano = document.getElementById('hSelectAno')?.value || now.getFullYear();
  const mes = document.getElementById('hSelectMes')?.value || (now.getMonth() + 1);
  try {
    const res = await fetch(`/api/mes-corrente?ano=${ano}&mes=${mes}`);
    const data = await res.json();
    dadosMesCorrenteGlobal = data;
    const diasTrab = (data.dias || []).filter(d => d.realizado > 0).length;
    const totReal = data.resumo?.totalRealizado || 0;
    const med = diasTrab > 0 ? totReal / diasTrab : 0;
    atualizarResumoHorasUI(diasTrab, totReal, med, data.resumo?.totalApontamentos || 0, data.resumo?.statusResumo);
    renderizarGrelhaExcel(data);
  } catch (e) {
    hToast('⚠️ Erro ao carregar grelha mensal.');
  }
}

function renderizarGrelhaExcel(data) {
  const thead = document.getElementById('hTabelaCabecalho');
  const tbody = document.getElementById('hTabelaCorpo');
  if (!thead || !tbody) return;

  thead.innerHTML = `
    <tr style="font-size:0.7rem;">
      <th>DATA</th><th style="text-align:center;">OBS</th><th style="text-align:center;">ENTRADA</th>
      <th style="text-align:center;">SAÍDA</th><th style="text-align:center;">INTERV.</th>
      <th style="text-align:center;">PREVISTO</th><th style="text-align:center; color:#4ade80;">REALIZADO</th>
      <th style="text-align:center; color:#facc15;">HE</th><th>FERIADO / NOTA</th>
      <th style="text-align:center;">ACUM. PREV</th><th style="text-align:center; color:#4ade80;">ACUM. REAL</th>
      <th style="text-align:center; color:#facc15;">ACUM. HE</th>
    </tr>`;

  const r = data.resumo || { totalPrevisto: 0, totalRealizado: 0, totalHE: 0 };
  const f = v => Number(v || 0).toFixed(2).replace('.', ',');
  const heCor = r.totalHE >= 0 ? '#4ade80' : '#f87171';

  let html = `
    <tr style="background:#0f172a; font-weight:800; border-bottom:2px solid #22c55e80; font-family:monospace;">
      <td colspan="5" style="text-align:right; color:#e2e8f0;">TOTAL DO MÊS (${data.dias.length} dias):</td>
      <td style="text-align:center;">${f(r.totalPrevisto)}h</td>
      <td style="text-align:center; color:#4ade80;">${f(r.totalRealizado)}h</td>
      <td style="text-align:center; color:${heCor};">${r.totalHE >= 0 ? '+' : ''}${f(r.totalHE)}h</td>
      <td></td>
      <td style="text-align:center;">${f(r.totalPrevisto)}h</td>
      <td style="text-align:center; color:#4ade80;">${f(r.totalRealizado)}h</td>
      <td style="text-align:center; color:${heCor};">${r.totalHE >= 0 ? '+' : ''}${f(r.totalHE)}h</td>
    </tr>`;

  (data.dias || []).forEach(d => {
    const isFds = d.obs1 === 'FDS';
    const isFer = d.obs1 === 'Feriado';
    const bg = isFds ? 'background:#0b1120; color:#64748b;' : (isFer ? 'background:#451a0330; color:#fde68a;' : '');
    const cHe = d.he > 0 ? '#4ade80' : (d.he < 0 ? '#f87171' : '#64748b');
    const cAcHe = d.acumuladoHE > 0 ? '#4ade80' : (d.acumuladoHE < 0 ? '#f87171' : '#94a3b8');
    html += `
      <tr style="cursor:pointer; font-family:monospace; font-size:0.78rem; ${bg}" onclick="abrirModalApontamentoHoras(null, '${d.dataIso}')" title="Clique para lançar em ${d.dataIso}">
        <td>${d.dataStr}</td>
        <td style="text-align:center;">${d.obs1 || ''}</td>
        <td style="text-align:center;">${d.entrada || '-'}</td>
        <td style="text-align:center;">${d.saida || '-'}</td>
        <td style="text-align:center;">${d.intervalo}</td>
        <td style="text-align:center;">${f(d.previsto)}</td>
        <td style="text-align:center; color:${d.realizado > 0 ? '#4ade80' : '#64748b'}; font-weight:${d.realizado > 0 ? '800' : '400'};">${f(d.realizado)}</td>
        <td style="text-align:center; color:${cHe}; font-weight:700;">${d.he > 0 ? '+' : ''}${f(d.he)}</td>
        <td style="font-family:sans-serif; font-size:0.75rem;">${d.obs2 || ''}</td>
        <td style="text-align:center;">${f(d.acumuladoPrevisto)}</td>
        <td style="text-align:center; color:#4ade80;">${f(d.acumuladoRealizado)}</td>
        <td style="text-align:center; color:${cAcHe}; font-weight:700;">${d.acumuladoHE > 0 ? '+' : ''}${f(d.acumuladoHE)}</td>
      </tr>`;
  });
  tbody.innerHTML = html;
}

// ==================== CRUD APONTAMENTOS ====================
function abrirModalApontamentoHoras(editId = null, dataIso = null) {
  const modal = document.getElementById('modalApontamentoHoras');
  if (!modal) return;
  const titleEl = document.getElementById('hModalTitle');
  const idEl = document.getElementById('hFormId');
  const stGroup = document.getElementById('hFormStatusGroup');

  if (editId) {
    const item = (todosApontamentos || []).find(x => x.Id == editId);
    if (!item) return;
    titleEl.innerText = '✏️ Editar Apontamento de Horas';
    idEl.value = item.Id;
    document.getElementById('hFormData').value = hNormalizarDataInput(item.DataApontamento);
    document.getElementById('hFormCliente').value = item.NomeCliente || '';
    document.getElementById('hFormProjeto').value = item.Projeto || '';
    document.getElementById('hFormHoraInicio').value = item.HoraInicio || '08:00';
    document.getElementById('hFormHoraFim').value = item.HoraFim || '17:00';
    document.getElementById('hFormHoras').value = item.HorasTrabalhadas || 8.0;
    document.getElementById('hFormDescricao').value = item.DescricaoTarefa || '';
    const st = (item.StatusPsoffice || 'nao_lancado').toLowerCase();
    document.getElementById('hFormStatus').value = (st === 'ok' || st === 'lancado') ? 'lancado' : (st === 'sem_tarefa' ? 'sem_tarefa' : 'nao_lancado');
    if (stGroup) stGroup.style.display = 'block';
  } else {
    titleEl.innerText = '✏️ Novo Apontamento de Horas';
    idEl.value = '';
    document.getElementById('hFormData').value = dataIso || hHojeIso();
    if (!dataIso) {
      document.getElementById('hFormHoraInicio').value = '08:00';
      document.getElementById('hFormHoraFim').value = '17:00';
      document.getElementById('hFormHoras').value = '8';
    }
    if (stGroup) stGroup.style.display = 'none';
  }
  modal.style.display = 'flex';
}

function fecharModalApontamentoHoras() {
  const modal = document.getElementById('modalApontamentoHoras');
  if (modal) modal.style.display = 'none';
}

function copiarApontamentoHoras(id) {
  const item = (todosApontamentos || []).find(x => x.Id == id);
  if (!item) return;
  abrirModalApontamentoHoras(null, hNormalizarDataInput(item.DataApontamento));
  document.getElementById('hFormCliente').value = item.NomeCliente || '';
  document.getElementById('hFormProjeto').value = item.Projeto || '';
  document.getElementById('hFormHoraInicio').value = item.HoraInicio || '08:00';
  document.getElementById('hFormHoraFim').value = item.HoraFim || '17:00';
  document.getElementById('hFormHoras').value = item.HorasTrabalhadas || 8.0;
  document.getElementById('hFormDescricao').value = item.DescricaoTarefa || '';
}

async function salvarApontamentoHoras() {
  const idVal = document.getElementById('hFormId').value;
  const nomeCli = (document.getElementById('hFormCliente').value || '').trim();
  const match = (listaClientesHoras || []).find(c => (c.Nome || '').toLowerCase() === nomeCli.toLowerCase());
  const payload = {
    id: idVal ? parseInt(idVal, 10) : null,
    clienteId: match ? match.Id : null,
    nomeCliente: nomeCli,
    data: document.getElementById('hFormData').value,
    horaInicio: document.getElementById('hFormHoraInicio').value || '',
    horaFim: document.getElementById('hFormHoraFim').value || '',
    horas: parseFloat(document.getElementById('hFormHoras').value) || 0,
    projeto: (document.getElementById('hFormProjeto').value || nomeCli).trim(),
    descricao: document.getElementById('hFormDescricao').value || '',
    status: document.getElementById('hFormStatus')?.value || 'nao_lancado'
  };
  if (!payload.data || !payload.nomeCliente || payload.horas <= 0) {
    return alert('Preencha Data, Cliente e Horas trabalhadas.');
  }
  const url = idVal ? '/api/apontamentos/update' : '/api/apontamentos';
  try {
    if (!navigator.onLine) throw new Error('offline');
    const res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const d = await res.json();
    if (res.ok && d.success) {
      hToast(idVal ? '✅ Apontamento atualizado!' : '✅ Apontamento salvo!');
      fecharModalApontamentoHoras();
      document.getElementById('hFormDescricao').value = '';
      carregarClientesHoras();
      carregarApontamentosHoras();
    } else {
      alert('❌ Erro: ' + (d.error || 'Falha ao salvar'));
    }
  } catch (e) {
    enqueueHorasOffline(url, payload);
    if (!idVal) {
      todosApontamentos.unshift({
        Id: 'off_' + Date.now(),
        DataApontamento: payload.data,
        HoraInicio: payload.horaInicio,
        HoraFim: payload.horaFim,
        HorasTrabalhadas: payload.horas,
        Projeto: payload.projeto,
        DescricaoTarefa: (payload.descricao || '') + ' ⚡ [Offline]',
        StatusPsoffice: 'nao_lancado',
        NomeCliente: payload.nomeCliente
      });
      filtrarTabelaHoras();
    }
    fecharModalApontamentoHoras();
    hToast('💾 Salvo offline! Sincronizará ao reconectar.');
  }
}

async function atualizarStatusApontamento(id, novoStatus) {
  try {
    const res = await fetch('/api/apontamentos/status', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id, status: novoStatus })
    });
    if (res.ok) {
      const it = todosApontamentos.find(x => x.Id == id);
      if (it) it.StatusPsoffice = novoStatus;
      filtrarTabelaHoras();
      hToast('✅ Status PSOffice atualizado!');
    }
  } catch (e) {
    alert('❌ Erro ao atualizar status.');
  }
}

async function excluirApontamentoHoras(id) {
  if (!confirm('Deseja excluir permanentemente este apontamento no banco ASSISTPE?')) return;
  try {
    const res = await fetch('/api/apontamentos/delete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id })
    });
    if (res.ok) {
      todosApontamentos = todosApontamentos.filter(x => x.Id != id);
      filtrarTabelaHoras();
      hToast('🗑️ Apontamento excluído!');
      if (typeof checkApontamentosStatus === 'function') checkApontamentosStatus();
    }
  } catch (e) {
    alert('❌ Erro ao excluir apontamento.');
  }
}

// ==================== EXPORTAÇÃO PARA E-MAIL ====================
function abrirModalExportarEmailHoras() {
  const m = document.getElementById('modalExportarEmailHoras');
  if (m) m.style.display = 'flex';
  gerarTextoEmailHoras();
}

function fecharModalExportarEmailHoras() {
  const m = document.getElementById('modalExportarEmailHoras');
  if (m) m.style.display = 'none';
}

function gerarTextoEmailHoras() {
  const formato = document.getElementById('hExpFormato')?.value || 'tabela';
  const ordem = document.getElementById('hExpOrdem')?.value || 'cliente_data_hora';
  const ano = document.getElementById('hSelectAno')?.value || 'Todos';
  const selM = document.getElementById('hSelectMes');
  const mesTxt = selM ? selM.options[selM.selectedIndex].text : 'Todos';

  const base = (apontamentosVisiveis && apontamentosVisiveis.length > 0) ? apontamentosVisiveis : todosApontamentos;
  const lista = [...base].sort((a, b) => {
    if (ordem === 'data_hora') {
      return (a.DataApontamento || '').localeCompare(b.DataApontamento || '') || (a.HoraInicio || '').localeCompare(b.HoraInicio || '');
    }
    return (a.NomeCliente || '').localeCompare(b.NomeCliente || '', 'pt-BR') ||
      (a.DataApontamento || '').localeCompare(b.DataApontamento || '') ||
      (a.HoraInicio || '').localeCompare(b.HoraInicio || '');
  });

  const totH = lista.reduce((s, x) => s + (parseFloat(x.HorasTrabalhadas) || 0), 0);
  const fmtSt = s => {
    const k = (s || '').toLowerCase();
    if (k === 'ok' || k === 'lancado') return 'LANÇADO';
    if (k === 'sem_tarefa' || k === 'tarefa') return 'SEM TAREFA';
    return 'NÃO LANÇADO';
  };

  let txt = '';
  if (formato === 'tabela') {
    txt += `ARPEGO - TABELA DE APONTAMENTOS (${mesTxt}/${ano})\n\n`;
    txt += `CLIENTE              | DATA       | INÍCIO | FIM   | HORAS | STATUS       | PROJETO / TAREFA\n`;
    txt += `---------------------+------------+--------+-------+-------+--------------+----------------------------------------\n`;
    lista.forEach(it => {
      const cli = (it.NomeCliente || '').substring(0, 20).padEnd(20);
      const dt = (it.DataApontamento ? it.DataApontamento.split('-').reverse().join('/') : '-').padEnd(10);
      const hi = (it.HoraInicio || '-').padEnd(6);
      const hf = (it.HoraFim || '-').padEnd(5);
      const hr = `${(parseFloat(it.HorasTrabalhadas) || 0).toFixed(1)}h`.padEnd(5);
      const st = fmtSt(it.StatusPsoffice).padEnd(12);
      const pr = it.Projeto ? `[${it.Projeto}] ` : '';
      const ds = (it.DescricaoTarefa || '-').replace(/\r?\n/g, ' ');
      txt += `${cli} | ${dt} | ${hi} | ${hf} | ${hr} | ${st} | ${pr}${ds}\n`;
    });
    txt += `---------------------+------------+--------+-------+-------+--------------+----------------------------------------\n`;
    txt += `TOTAL: ${lista.length} lançamentos | HORAS TOTAL: ${totH.toFixed(1)}h\n`;
  } else if (formato === 'lista') {
    txt += `ARPEGO - RELATÓRIO DE APONTAMENTOS (${mesTxt}/${ano})\nTotal: ${lista.length} lançamentos | ${totH.toFixed(1)}h\n\n`;
    lista.forEach(it => {
      const dt = it.DataApontamento ? it.DataApontamento.split('-').reverse().join('/') : '-';
      txt += `• [${dt}] ${it.NomeCliente} - ${it.Projeto} (${it.HorasTrabalhadas}h) [${it.HoraInicio}-${it.HoraFim}]\n  Atividade: ${it.DescricaoTarefa || '-'}\n  Status: ${fmtSt(it.StatusPsoffice)}\n\n`;
    });
  } else {
    txt += `ARPEGO - RESUMO POR CLIENTE (${mesTxt}/${ano})\n\n`;
    const mapa = {};
    lista.forEach(it => {
      const c = it.NomeCliente || 'Outros';
      mapa[c] = (mapa[c] || 0) + (parseFloat(it.HorasTrabalhadas) || 0);
    });
    Object.keys(mapa).sort().forEach(c => {
      const pct = Math.round((mapa[c] / (totH || 1)) * 100);
      txt += `• ${c}: ${mapa[c].toFixed(1)}h (${pct}%)\n`;
    });
    txt += `\nTOTAL: ${totH.toFixed(1)}h\n`;
  }
  const ta = document.getElementById('hExpTextarea');
  if (ta) ta.value = txt;
}

async function copiarTextoEmailHoras() {
  const ta = document.getElementById('hExpTextarea');
  if (!ta) return;
  try {
    await navigator.clipboard.writeText(ta.value);
  } catch (e) {
    ta.select();
    document.execCommand('copy');
  }
  hToast('✅ Relatório copiado para a área de transferência!');
}

// ==================== DESPESAS ====================
async function carregarDespesasHoras() {
  const ano = document.getElementById('hSelectAno')?.value || '';
  const mes = document.getElementById('hSelectMes')?.value || '';
  try {
    const res = await fetch(`/api/despesas?ano=${ano}&mes=${mes}&limit=200`);
    const data = await res.json();
    if (Array.isArray(data)) {
      todasDespesas = data;
      renderizarTabelaDespesasHoras(todasDespesas);
    }
  } catch (e) {
    renderizarTabelaDespesasHoras([]);
  }
}

function filtrarDespesasHoras() {
  const q = (document.getElementById('hDespFiltro')?.value || '').toLowerCase().trim();
  const list = (todasDespesas || []).filter(it =>
    !q || (it.NomeCliente || '').toLowerCase().includes(q) ||
    (it.Projeto || '').toLowerCase().includes(q) || (it.Descricao || '').toLowerCase().includes(q)
  );
  renderizarTabelaDespesasHoras(list);
}

function renderizarTabelaDespesasHoras(lista) {
  const tbody = document.getElementById('hDespTabelaCorpo');
  const lblTot = document.getElementById('hDespTotal');
  const lblQtd = document.getElementById('hDespQtd');
  if (!tbody) return;

  if (!lista || lista.length === 0) {
    tbody.innerHTML = '<tr><td colspan="6" style="text-align:center; padding:26px; color:#94a3b8;">Nenhuma despesa registrada nesta competência.</td></tr>';
    if (lblTot) lblTot.innerText = 'R$ 0,00';
    if (lblQtd) lblQtd.innerText = '0';
    return;
  }

  const tot = lista.reduce((s, x) => s + (parseFloat(x.Valor) || 0), 0);
  if (lblTot) lblTot.innerText = 'R$ ' + tot.toLocaleString('pt-BR', { minimumFractionDigits: 2 });
  if (lblQtd) lblQtd.innerText = lista.length;

  tbody.innerHTML = lista.map(it => {
    const val = (parseFloat(it.Valor) || 0).toLocaleString('pt-BR', { minimumFractionDigits: 2 });
    const st = (it.StatusPsoffice || '').toLowerCase();
    const cls = (st === 'ok' || st === 'lancado') ? 'h-st-ok' : (st === 'sem_tarefa' ? 'h-st-sem' : 'h-st-nao');
    return `
      <tr>
        <td style="font-family:monospace; font-size:0.78rem;">${it.DataDespesa || ''}</td>
        <td><strong style="color:#fff;">${it.NomeCliente || it.Projeto}</strong><div style="font-size:0.72rem; color:#94a3b8;">${it.Projeto}</div></td>
        <td style="text-align:right; font-family:monospace; font-weight:800; color:#facc15;">R$ ${val}</td>
        <td style="font-size:0.8rem; color:#cbd5e1;">${it.Descricao || '-'}</td>
        <td style="text-align:center;">
          <select onchange="atualizarStatusDespesaHoras(${it.Id}, this.value)" class="h-status-sel ${cls}">
            <option value="ok" ${st === 'ok' || st === 'lancado' ? 'selected' : ''}>🟢 LANÇADO</option>
            <option value="sem_tarefa" ${st === 'sem_tarefa' ? 'selected' : ''}>🟡 SEM TAREFA</option>
            <option value="nao_lancado" ${!st || st === 'nao_lancado' ? 'selected' : ''}>⚪ NÃO LANÇADO</option>
          </select>
        </td>
        <td style="text-align:center;">
          <button class="btn-icon" onclick="excluirDespesaHoras(${it.Id})" style="border-color:#ef444460; color:#f87171;">🗑️</button>
        </td>
      </tr>`;
  }).join('');
}

async function salvarDespesaHoras() {
  const nomeCli = (document.getElementById('hDespCliente')?.value || '').trim();
  const match = (listaClientesHoras || []).find(c => (c.Nome || '').toLowerCase() === nomeCli.toLowerCase());
  const payload = {
    clienteId: match ? match.Id : null,
    nomeCliente: nomeCli,
    data: document.getElementById('hDespData')?.value,
    valor: parseFloat(document.getElementById('hDespValor')?.value) || 0,
    projeto: (document.getElementById('hDespProjeto')?.value || nomeCli).trim(),
    descricao: (document.getElementById('hDespDesc')?.value || '').trim()
  };
  if (!payload.data || payload.valor <= 0 || !payload.projeto) {
    return alert('Preencha Data, Cliente/Projeto e Valor R$.');
  }
  try {
    if (!navigator.onLine) throw new Error('offline');
    const res = await fetch('/api/despesas', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const d = await res.json();
    if (res.ok && d.success) {
      hToast('✅ Despesa registrada!');
      document.getElementById('hDespValor').value = '';
      document.getElementById('hDespDesc').value = '';
      carregarClientesHoras();
      carregarDespesasHoras();
    } else {
      alert('❌ Erro: ' + (d.error || 'Falha ao salvar despesa'));
    }
  } catch (e) {
    enqueueHorasOffline('/api/despesas', payload);
    todasDespesas.unshift({
      Id: 'off_' + Date.now(),
      DataDespesa: payload.data,
      Valor: payload.valor,
      Projeto: payload.projeto,
      Descricao: (payload.descricao || '') + ' ⚡ [Offline]',
      StatusPsoffice: 'nao_lancado',
      NomeCliente: payload.nomeCliente || payload.projeto
    });
    renderizarTabelaDespesasHoras(todasDespesas);
    document.getElementById('hDespValor').value = '';
    document.getElementById('hDespDesc').value = '';
    hToast('💾 Despesa salva offline! Sincronizará ao reconectar.');
  }
}

async function atualizarStatusDespesaHoras(id, status) {
  try {
    await fetch('/api/despesas/status', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id, status })
    });
    hToast('✅ Status da despesa atualizado!');
    carregarDespesasHoras();
  } catch (e) {}
}

async function excluirDespesaHoras(id) {
  if (!confirm('Deseja apagar esta despesa?')) return;
  try {
    const res = await fetch('/api/despesas/delete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id })
    });
    if (res.ok) {
      hToast('🗑️ Despesa excluída!');
      carregarDespesasHoras();
    }
  } catch (e) {}
}

// ==================== BANCO DE HORAS (14 COLUNAS) ====================
async function carregarBancoHorasUnificado() {
  const ano = document.getElementById('hSelectAno')?.value || new Date().getFullYear();
  const lblAno = document.getElementById('hBhAno');
  if (lblAno) lblAno.innerText = ano;

  try {
    const res = await fetch(`/api/banco-horas?ano=${ano}`);
    const data = await res.json();
    if (!data || !data.meses) return;

    const r = data.resumoAnual;
    const moeda = v => 'R$ ' + Number(v || 0).toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

    const elSaldo = document.getElementById('hBhSaldoTotal');
    if (elSaldo) {
      elSaldo.innerText = (r.saldoBancoHoras > 0 ? '+' : '') + r.saldoBancoHoras.toFixed(1) + 'h';
      elSaldo.style.color = r.saldoBancoHoras >= 0 ? '#4ade80' : '#f87171';
    }
    const setT = (id, v) => { const el = document.getElementById(id); if (el) el.innerText = v; };
    setT('hBhHorasTrab', `${r.totalHorasTrabalhadas.toFixed(1)}h / ${r.totalHorasUteis.toFixed(0)}h`);
    setT('hBhFatBruto', moeda(r.totalBruto));
    setT('hBhNfLiq', moeda(r.totalLiquidoNF));
    setT('hBhImp', `Impostos (6%): ${moeda(r.totalImposto)}`);

    const tbody = document.getElementById('hBhTabelaCorpo');
    const tfoot = document.getElementById('hBhTabelaRodape');
    const mesNow = new Date().getMonth() + 1;
    const anoNow = new Date().getFullYear();

    if (tbody) {
      tbody.innerHTML = data.meses.map(m => {
        const isAt = (m.mes === mesNow && String(ano) === String(anoNow));
        const cS = m.saldoMes >= 0 ? '#4ade80' : '#f87171';
        const cA = m.saldoAcumulado >= 0 ? '#4ade80' : '#f87171';
        const cV = m.variacaoBase >= 0 ? '#4ade80' : '#f87171';
        return `
          <tr style="${isAt ? 'background:#451a0330; border-left:3px solid #f59e0b;' : ''}">
            <td style="font-family:sans-serif; font-weight:700; color:#fff; white-space:nowrap;">${m.nomeMes} <span style="color:#64748b; font-size:0.7rem;">(${m.dataCompetencia})</span></td>
            <td style="text-align:right; color:#94a3b8;">${m.horasUteis.toFixed(1)}</td>
            <td style="text-align:right; color:${m.horasTrabalhadas > 0 ? '#38bdf8' : '#64748b'}; font-weight:700;">${m.horasTrabalhadas.toFixed(1)}</td>
            <td style="text-align:right; color:${cS}; font-weight:700;">${m.saldoMes > 0 ? '+' : ''}${m.saldoMes.toFixed(1)}</td>
            <td style="text-align:right; color:${cA}; font-weight:700; background:#0f172a80;">${m.saldoAcumulado > 0 ? '+' : ''}${m.saldoAcumulado.toFixed(1)}</td>
            <td style="text-align:right;">${moeda(m.valorHoras)}</td>
            <td style="text-align:right; color:${m.despesas > 0 ? '#c084fc' : '#64748b'};">${moeda(m.despesas)}</td>
            <td style="text-align:right; color:#fff; font-weight:700;">${moeda(m.totalBruto)}</td>
            <td style="text-align:right; color:#94a3b8;">${moeda(m.adiantamento)}</td>
            <td style="text-align:right; color:#facc15; font-weight:800;">${moeda(m.nfValorLiquido)}</td>
            <td style="text-align:right; color:#94a3b8;">${moeda(m.nfDespesas)}</td>
            <td style="text-align:center;">
              <input type="text" value="${m.numeroNF || ''}" placeholder="-"
                onchange="salvarFechamentoInlineHoras(${ano}, ${m.mes}, this.value, ${m.adiantamento}, ${m.horasUteis})"
                style="width:58px; background:#0b1120; border:1px solid #334155; color:#4ade80; text-align:center; font-weight:700; border-radius:5px; padding:2px 4px; font-size:0.75rem;" />
            </td>
            <td style="text-align:right; color:${cV};">${m.variacaoBase > 0 ? '+' : ''}${moeda(m.variacaoBase)}</td>
            <td style="text-align:right; color:#f87171;">${moeda(m.imposto)}</td>
          </tr>`;
      }).join('');
    }

    if (tfoot) {
      const cF = r.saldoBancoHoras >= 0 ? '#4ade80' : '#f87171';
      tfoot.innerHTML = `
        <tr style="background:#0f172a; font-weight:800; border-top:2px solid #475569;">
          <td>TOTAL ${ano}</td>
          <td style="text-align:right;">${r.totalHorasUteis.toFixed(1)}</td>
          <td style="text-align:right; color:#38bdf8;">${r.totalHorasTrabalhadas.toFixed(1)}</td>
          <td style="text-align:right; color:${cF};">${r.saldoBancoHoras > 0 ? '+' : ''}${r.saldoBancoHoras.toFixed(1)}</td>
          <td style="text-align:right; color:${cF};">${r.saldoBancoHoras > 0 ? '+' : ''}${r.saldoBancoHoras.toFixed(1)}</td>
          <td style="text-align:right;">${moeda(r.totalBruto - r.totalDespesas)}</td>
          <td style="text-align:right; color:#c084fc;">${moeda(r.totalDespesas)}</td>
          <td style="text-align:right; color:#fff;">${moeda(r.totalBruto)}</td>
          <td style="text-align:right;">-</td>
          <td style="text-align:right; color:#facc15;">${moeda(r.totalLiquidoNF)}</td>
          <td style="text-align:right;">-</td>
          <td style="text-align:center;">-</td>
          <td style="text-align:right;">-</td>
          <td style="text-align:right; color:#f87171;">${moeda(r.totalImposto)}</td>
        </tr>`;
    }
  } catch (e) {
    console.warn('[BancoHoras] Erro:', e);
  }
}

async function salvarFechamentoInlineHoras(ano, mes, numeroNF, adiantamento, horasUteis) {
  try {
    const res = await fetch('/api/banco-horas/salvar', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ano, mes, numeroNF, adiantamento, horasUteis })
    });
    if (res.ok) hToast(`✅ NF do mês ${mes}/${ano} salva!`);
  } catch (e) {}
}

// ==================== PSOFFICE (PLAYWRIGHT PYTHON) ====================
async function abrirPortalPsofficeUnificado() {
  hToast('🌐 Abrindo portal PSOffice via Playwright...');
  try {
    const res = await fetch('/api/psoffice/open-portal', { method: 'POST' });
    const d = await res.json();
    if (res.ok && d.success) {
      hToast('✅ Portal PSOffice aberto!');
    } else {
      alert('⚠️ ' + (d.error || d.message || 'Falha ao abrir portal PSOffice'));
    }
  } catch (e) {
    alert('❌ Erro ao abrir PSOffice: ' + e.message);
  }
}

async function testarPsofficeUnificado() {
  const user = (document.getElementById('cfgPsUser')?.value || '').trim();
  const pass = document.getElementById('cfgPsPass')?.value || '';
  if (!user || !pass) return alert('Informe usuário e senha do PSOffice primeiro.');
  hToast('⚡ Testando conexão com PSOffice...');
  try {
    const res = await fetch('/api/psoffice/test-connection', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: user, password: pass })
    });
    const d = await res.json();
    if (res.ok && d.success) alert('✅ ' + d.message);
    else alert('❌ ' + (d.error || d.message || 'Falha no login'));
  } catch (e) {
    alert('❌ Erro de comunicação ao testar PSOffice.');
  }
}

async function sincronizarPsofficeUnificado(tipo) {
  const ano = document.getElementById('hSelectAno')?.value || new Date().getFullYear();
  const mes = document.getElementById('hSelectMes')?.value || (new Date().getMonth() + 1);
  hToast('🚀 Sincronizando com PSOffice (aguarde a janela do navegador)...');
  try {
    const res = await fetch('/api/psoffice/sync', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tipo, ano, mes })
    });
    const d = await res.json();
    if (res.ok && d.success) {
      alert('🚀 ' + d.message);
      if (tipo === 'despesas') carregarDespesasHoras();
      else carregarApontamentosHoras();
    } else {
      alert('❌ ' + (d.error || d.message || 'Falha na sincronização PSOffice'));
    }
  } catch (e) {
    alert('❌ Erro de comunicação na sincronização PSOffice.');
  }
}

// ==================== COMANDO POR VOZ (PUSH-TO-TALK TECLA G) ====================
let hRecognition = null;
let hGravandoVoz = false;
let hTranscricaoVoz = '';

function inicializarVozUnificada() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) return;
  hRecognition = new SR();
  hRecognition.lang = 'pt-BR';
  hRecognition.continuous = true;
  hRecognition.interimResults = true;
  hRecognition.onresult = (ev) => {
    let f = '', it = '';
    for (let i = ev.resultIndex; i < ev.results.length; i++) {
      if (ev.results[i].isFinal) f += ev.results[i][0].transcript;
      else it += ev.results[i][0].transcript;
    }
    hTranscricaoVoz = (f || it).trim();
    const el = document.getElementById('hVozTxt');
    if (el) el.innerText = hTranscricaoVoz || 'Ouvindo...';
  };
  hRecognition.onend = () => { if (hGravandoVoz) { try { hRecognition.start(); } catch (e) {} } };

  window.addEventListener('keydown', (e) => {
    if (e.key === 'g' || e.key === 'G') {
      const tag = document.activeElement ? document.activeElement.tagName : '';
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (!hGravandoVoz) { e.preventDefault(); iniciarVozHoras(); }
    }
  });
  window.addEventListener('keyup', (e) => {
    if ((e.key === 'g' || e.key === 'G') && hGravandoVoz) { e.preventDefault(); pararVozHoras(); }
  });
}

function iniciarVozHoras() {
  if (hGravandoVoz) return;
  hGravandoVoz = true;
  hTranscricaoVoz = '';
  const box = document.getElementById('hToastVoz');
  const txt = document.getElementById('hVozTxt');
  if (box) box.style.display = 'block';
  if (txt) txt.innerText = '🎙️ Ouvindo... (solte G para lançar)';
  if (hRecognition) { try { hRecognition.start(); } catch (e) {} }
}

async function pararVozHoras() {
  if (!hGravandoVoz) return;
  hGravandoVoz = false;
  if (hRecognition) { try { hRecognition.stop(); } catch (e) {} }
  const box = document.getElementById('hToastVoz');
  const txt = document.getElementById('hVozTxt');
  const cmd = hTranscricaoVoz.trim();
  if (!cmd) {
    if (txt) txt.innerText = 'Nenhum comando detectado.';
    setTimeout(() => { if (box) box.style.display = 'none'; }, 1200);
    return;
  }
  if (txt) txt.innerText = `Processando: "${cmd}"...`;
  try {
    const res = await fetch('/api/apontamentos/voz', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ texto: cmd })
    });
    const d = await res.json();
    if (res.ok && d.success) {
      if (txt) txt.innerText = `✅ ${d.mensagem || 'Comando executado!'}`;
      carregarClientesHoras();
      carregarApontamentosHoras();
    } else {
      if (txt) txt.innerText = `❌ ${d.error || 'Erro ao interpretar comando.'}`;
    }
  } catch (e) {
    if (txt) txt.innerText = '❌ Erro de comunicação.';
  }
  setTimeout(() => { if (box) box.style.display = 'none'; }, 2800);
}
