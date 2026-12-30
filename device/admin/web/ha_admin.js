/* Home Assistant · 设置 → 内容与服务 → 智能家居（4 分页卡片控制台与编排后台） */
(() => {
  if (window.__tsHaAdminInit) return;
  window.__tsHaAdminInit = true;

  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const READONLY_RE = /^(sensor|binary_sensor|weather|person|camera|lock|valve|alarm_control_panel|number|input_number|select|input_select)\./;

  function showToast(msg) {
    if (typeof window.toast === 'function') window.toast(msg);
  }

  async function haApi(path, opts) {
    if (typeof window.api === 'function') return window.api(path, opts);
    const method = (opts && opts.method) || 'GET';
    const headers = method !== 'GET' ? { 'X-TS-Admin': '1' } : {};
    let payload;
    if (opts && opts.json !== undefined) {
      headers['Content-Type'] = 'application/json';
      payload = JSON.stringify(opts.json);
    }
    const r = await fetch(`/admin/${path}`, {
      method,
      headers,
      body: payload,
      credentials: 'same-origin',
    });
    const j = await r.json();
    if (!r.ok || !j.ok) throw new Error((j && j.error) || `HTTP ${r.status}`);
    return j;
  }

  function injectStyle() {
    if (document.getElementById('haAdminStyle')) return;
    const st = document.createElement('style');
    st.id = 'haAdminStyle';
    st.textContent = window.tsHaPicker.style + (window.tsHaConsole?.style || '') + `
#haAdminCard .card + .card,#haAdminCard fieldset{margin:12px 0 0}
#haAdminCard fieldset{border:0;min-width:0;padding:0}
#haAdminCard .ha-head{flex-wrap:nowrap}
#haAdminCard .ha-head h2{flex:1}
#haAdminCard .ha-state{display:flex;align-items:center;gap:10px}
#haAdminCard .ha-subtabs{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:4px;padding:4px;margin:12px 0 0;border-radius:16px;background:var(--surface);border:1px solid var(--edge)}
#haAdminCard .ha-subtab{min-height:40px;padding:0 6px;border-radius:12px;border:0;background:transparent;color:var(--muted);font-size:14px;font-weight:700;display:inline-flex;align-items:center;justify-content:center;gap:4px;white-space:nowrap;min-width:0}
#haAdminCard .ha-subtab[aria-selected=true]{background:var(--acc-soft);color:var(--acc-ink);box-shadow:inset 0 0 0 2px var(--accent)}
#haAdminCard .ha-subtab b{font-size:12px;padding:1px 6px;border-radius:10px;background:var(--surface-2);color:var(--muted);font-weight:700}
#haAdminCard .ha-subtab[aria-selected=true] b{background:var(--accent);color:var(--on-fill)}
#haAdminCard .ha-subtab b:empty{display:none}
#haAdminCard .ha-pane{margin-top:12px}
#haAdminCard .ha-hint{font-size:13px;line-height:1.5;color:var(--muted);overflow-wrap:anywhere}
#haAdminCard .ha-acts{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin-top:12px}
#haAdminCard .ha-acts .btn{min-height:38px}
#haAdminCard .ha-sel-list{display:grid;grid-template-columns:minmax(0,1fr);gap:8px;margin-top:12px}
#haAdminCard .ha-sel-item{display:flex;align-items:center;gap:8px;padding:10px 12px;border-radius:14px;background:var(--surface-2);border:1px solid var(--line)}
#haAdminCard .ha-sel-meta{flex:1 1 0;min-width:0;overflow-wrap:anywhere}
#haAdminCard .ha-sel-id{font-size:12px;color:var(--muted)}
#haAdminCard .ha-sel-st{font-size:13px;color:var(--acc-ink);margin-left:6px}
#haAdminCard .ha-sel-st.warn{color:var(--bad-ink,#d9534f)}
#haAdminCard .ha-alias-inp{width:152px;min-width:0;min-height:38px;padding:6px 10px;font-size:14px}
#haAdminCard .ha-tools{display:flex;align-items:center;gap:6px}
#haAdminCard .ha-tools button{min-width:36px;min-height:36px;padding:0 10px}
#haAdminCard .ha-raw{margin-top:12px}
#haAdminCard .ha-raw summary{font-size:14px;color:var(--muted);cursor:pointer;padding:6px 0}
#haAdminCard .ha-raw-ta{min-height:94px;margin-top:6px;font-family:monospace;font-size:14px;padding:10px}
#haAdminCard .ha-imp-box{margin-top:10px;padding:10px;border-radius:12px;background:var(--surface-2);border:1px solid var(--line)}
#haAdminCard .ha-empty{border-radius:14px;padding:16px;background:var(--surface-2);font-size:14px;color:var(--muted);line-height:1.6}
#haAdminCard .ha-voice-box{margin-top:12px;padding:12px;border-radius:14px;background:var(--surface-2);border:1px solid var(--line)}
#haAdminCard .ha-voice-box summary{font-size:14px;font-weight:700;cursor:pointer;display:flex;align-items:center;justify-content:space-between}
#haAdminCard .ha-voice-chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
#haAdminCard .ha-voice-chips button{min-height:32px;padding:0 10px;border-radius:14px;border:1px solid var(--line);background:var(--surface);font-size:13px;color:var(--text)}
#haAdminCard .ha-voice-row{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}
#haAdminCard .ha-voice-row .inp{flex:1 1 180px;min-height:42px}
#haAdminCard .ha-voice-res{margin-top:8px;padding:10px 12px;border-radius:12px;background:var(--surface);border:1px solid var(--line);font-size:13px;line-height:1.5;overflow-wrap:anywhere}
#haAdminCard .ha-voice-res.err{color:var(--bad-ink);border-color:var(--bad-line,var(--bad-ink))}
#haAdminCard .ha-tok-wrap{display:flex;gap:8px;align-items:center}
#haAdminCard .ha-tok-wrap .inp{flex:1;min-width:0}
#haAdminCard .ha-diag{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-top:12px}
#haAdminCard .ha-diag div{padding:10px 12px;border-radius:12px;background:var(--surface-2)}
#haAdminCard .ha-diag span{display:block;font-size:12px;color:var(--muted)}
#haAdminCard .ha-diag b{display:block;font-size:15px;margin-top:2px}
#haAdminCard .ha-toolbar{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
#haAdminCard .ha-savebar{margin-top:14px}
@media(max-width:740px),(min-width:1120px) and (max-width:1200px){
 #haAdminCard .ha-sel-item{display:grid;grid-template-columns:minmax(0,1fr) auto}
 #haAdminCard .ha-sel-meta{grid-column:1/-1}
 #haAdminCard .ha-alias-inp,#haAdminCard .ha-raw-ta,#haAdminCard .hp-filter select{width:100%;font-size:16px}
}
@media(max-width:520px){
 #haAdminCard .ha-sel-item{grid-template-columns:minmax(0,1fr)}
 #haAdminCard .ha-tools{justify-content:flex-end}
 #haAdminCard .ha-diag{grid-template-columns:minmax(0,1fr)}
 #haAdminCard .ha-subtab{padding:0 4px;font-size:13px;gap:3px}
 #haAdminCard .ha-subtab b{font-size:11px;padding:1px 5px}
}
@media(max-width:450px){
 #haAdminCard .ha-head h2 span{display:none}
}
@media(max-width:370px){
 #haAdminCard .ha-head,#haAdminCard .ha-state{gap:6px}
 #haAdminCard .ha-head h2{font-size:16px}
}
`;
    document.head.appendChild(st);
  }

  const initialState = () => ({
    busy: '',
    error: '',
    rawDirty: false,
    loaded: false,
    dirty: false,
    tab: 'console',
    userPickedTab: false,
    enabled: null,
    liveConnected: false,
    url: '',
    discoveredUrl: '',
    tokenSet: false,
    tokenHint: '',
    clearToken: false,
    entities: [],
    savedEntities: new Set(),
    aliases: {},
    aliasMemory: {},
    liveById: {},
    discovered: [],
  });

  let state = initialState();
  let cardEl = null, picker = null, consoleView = null;
  window.addEventListener('beforeunload', ev => {
    if (cardEl && (state.dirty || state.rawDirty)) {
      ev.preventDefault();
      ev.returnValue = '';
    }
  });

  function setTab(next, userAction = false) {
    if (!cardEl) return;
    if (userAction) state.userPickedTab = true;
    state.tab = ['console', 'pick', 'layout', 'connect'].includes(next) ? next : 'console';
    for (const b of cardEl.querySelectorAll('[data-ha-tab]')) {
      b.setAttribute('aria-selected', String(b.dataset.haTab === state.tab));
    }
    for (const p of cardEl.querySelectorAll('[data-ha-pane]')) {
      p.hidden = p.dataset.haPane !== state.tab;
    }
    if (state.tab === 'console') consoleView?.render();
    if (state.tab === 'layout') renderVoiceSuggestions();
  }

  function missingIds() {
    return state.entities.filter(eid => {
      const live = state.liveById[eid] || state.discovered.find(x => x.entity_id === eid);
      return !!live?.missing || (state.discovered.length > 0 && !live);
    });
  }

  function markDirty() {
    state.dirty = true;
    picker.update();
    syncHeader();
    consoleView?.render();
  }

  function renderVoiceSuggestions() {
    if (!cardEl) return;
    const chips = cardEl.querySelector('#haVoiceChips');
    if (!chips) return;
    const rows = state.entities.map(id => state.liveById[id] || state.discovered.find(x => x.entity_id === id)).filter(Boolean);
    const { cards } = window.tsHaConsole.packCards(rows);
    const samples = [{ label: '查全部状态', op: 'status', target: '' }];
    for (const c of cards) {
      if (samples.length >= 6) break;
      if (c.domain === 'climate') {
        samples.push({ label: `查${c.name}`, op: 'status', target: c.name });
        samples.push({ label: `${c.name} 26°C`, op: 'control', target: c.name, action: 'set_temperature', temperature: 26 });
      } else if (c.domain === 'light') {
        samples.push({ label: `查${c.name}`, op: 'status', target: c.name });
      } else if (!c.controllable) {
        samples.push({ label: `查${c.name}`, op: 'status', target: c.name });
      }
    }
    chips.innerHTML = samples.map((s, i) => `<button type="button" data-voice-sample="${i}">${esc(s.label)}</button>`).join('');
    chips._samples = samples;
  }

  function renderSelected() {
    if (!cardEl) return;
    const box = cardEl.querySelector('#haSelList');
    const rawTa = cardEl.querySelector('#haRawEntities');
    const cards = picker.cards();
    const scenes = cards.filter(g => g.ids[0].startsWith('scene.')).length;
    const devCards = Math.max(0, cards.length - scenes);
    const pages = Math.max(1, Math.ceil(devCards / 6));
    cardEl.querySelector('#haCount').textContent = `${devCards} 张卡${scenes ? ' · ' + scenes + ' 场景' : ''} · ${state.entities.length} / 128 项`;
    const pageHint = cardEl.querySelector('#haLayoutHint');
    if (pageHint) pageHint.textContent = devCards ? `预计在大屏展示 ${devCards} 张卡片（共 ${pages} 页）${scenes ? ` + 顶部 ${scenes} 个快捷场景` : ''}` : '暂未选择卡片，可前往「选设备」快速勾选。';
    const dead = missingIds();
    const cleanBtn = cardEl.querySelector('#btnHaCleanMissing');
    if (cleanBtn) {
      cleanBtn.hidden = !dead.length;
      cleanBtn.textContent = `清理失效项 (${dead.length})`;
    }
    if (!state.rawDirty) rawTa.value = state.entities.join('\n');
    if (!state.entities.length) {
      box.innerHTML = '<div class="ha-empty">还没有选择功能。前往「选设备」发现后一键勾选，即可生成大屏卡片。</div>';
      renderVoiceSuggestions();
      return;
    }
    const savedConnection = !urlChanged() && !state.clearToken && !cardEl.querySelector('#haTokInp').value;
    const movable = new Set(cards.flatMap(g => g.ids.slice(1)));
    const rows = state.entities.map(eid => {
      const live = state.liveById[eid] || state.discovered.find(x => x.entity_id === eid);
      const missingInHa = !!live?.missing || (state.discovered.length > 0 && !live);
      const stTxt = missingInHa ? '未在 HA 中找到（可能已删除）'
        : live ? `${live.state_text}${live.extra && live.domain !== 'sensor' ? ' · ' + live.extra : ''}` : '';
      const defName = live?.friendly_name || live?.name || '';
      const aliasVal = state.aliases[eid] || '';
      const canCtrl = !missingInHa && !READONLY_RE.test(eid) && !!live?.controllable && !live.unavailable && !/^(button|scene|script|automation)\./.test(eid);
      const isSaved = state.savedEntities.has(eid);
      const ctlLabel = typeof live?.is_on === 'boolean' ? (live.is_on ? '关闭' : '开启') : '切换';
      return `<div class="ha-sel-item" data-eid="${esc(eid)}">
        <div class="ha-sel-meta">
          <div><b>${esc(aliasVal || defName || eid)}</b>${stTxt ? `<span class="ha-sel-st${missingInHa ? ' warn' : ''}">${esc(stTxt)}</span>` : ''}</div>
          <div class="ha-sel-id">${esc(eid)}</div>
        </div>
        <input class="inp ha-alias-inp" type="text" maxlength="32" placeholder="${esc(defName || '中文别名(可选)')}" value="${esc(aliasVal)}" data-ha-alias="${esc(eid)}" aria-label="中文别名">
        <div class="ha-tools">
          ${canCtrl && savedConnection && state.enabled && state.tokenSet && isSaved ? `<button type="button" class="btn sm" data-ha-test-ctl="${esc(eid)}">${ctlLabel}</button>` : ''}
          ${movable.has(eid) ? `<button type="button" class="btn sm" data-ha-up="${esc(eid)}" aria-label="在设备内上移该功能">↑</button>` : ''}
          <button type="button" class="btn sm" data-ha-del="${esc(eid)}" aria-label="移除">移除</button>
        </div>
      </div>`;
    });
    picker.selected(box, rows);
    renderVoiceSuggestions();
  }

  function syncHeader() {
    if (!cardEl) return;
    const pill = cardEl.querySelector('#haAdminPill');
    const sw = cardEl.querySelector('#haEnable');
    const note = cardEl.querySelector('#haAdminNote');
    const known = typeof state.enabled === 'boolean';
    const failed = state.error;
    sw.disabled = !known || !!state.busy;
    sw.classList.toggle('on', !!state.enabled);
    sw.setAttribute('aria-checked', String(!!state.enabled));
    pill.className = 'pill' + (state.enabled ? ' ok' : '');
    pill.textContent = state.busy === 'switch' ? '切换中' : !known ? (failed ? '未读取' : '读取中') : state.enabled ? '已开启' : '已关闭';
    const allCards = picker ? picker.cards() : [];
    const scCount = allCards.filter(g => g.ids[0].startsWith('scene.')).length;
    const devCards = Math.max(0, allCards.length - scCount);
    const deadCount = missingIds().length;
    note.textContent = failed || (!state.loaded ? '正在读取智能家居设置…'
      : !state.enabled ? (state.url && state.tokenSet && state.savedEntities.size
        ? `已保存 ${state.savedEntities.size} 项功能，大屏入口当前关闭。打开右上角开关即可同步显示。`
        : '关闭后隐藏大屏入口，保留连接设置和已选设备。')
      : !state.url || !state.tokenSet ? '请先在「连接」填写 Home Assistant 地址和长期访问令牌。'
      : !state.savedEntities.size ? '已连接 Home Assistant。请前往「选设备」勾选本屏要展示的卡片。'
      : `本屏 ${devCards} 张卡片${scCount ? ` · ${scCount} 个场景` : ''}（${state.savedEntities.size} 项）${deadCount ? ` · ${deadCount} 项已在 HA 中删除` : ''}`);
    const retryBtn = cardEl.querySelector('#btnHaRetry');
    retryBtn.hidden = !failed || !!state.busy;
    const quickOn = cardEl.querySelector('#btnHaQuickEnable');
    if (quickOn) quickOn.hidden = !!(failed || !state.loaded || state.enabled || state.busy || !state.url || !state.tokenSet || !state.savedEntities.size);
    if (retryBtn.parentElement?.classList.contains('ha-acts')) retryBtn.parentElement.hidden = retryBtn.hidden && (!quickOn || quickOn.hidden);

    // Tab badges
    const bCon = cardEl.querySelector('#haBadgeConsole');
    const bLay = cardEl.querySelector('#haBadgeLayout');
    const bPick = cardEl.querySelector('#haBadgePick');
    if (bCon) bCon.textContent = state.savedEntities.size ? String(devCards) : '';
    if (bLay) bLay.textContent = deadCount ? `!${deadCount}` : (state.entities.length ? String(state.entities.length) : '');
    if (bPick) bPick.textContent = state.discovered.length ? String(state.discovered.length) : '';

    cardEl.querySelector('#haForm').disabled = !state.loaded || !!state.busy;
    cardEl.querySelector('#haChanges').textContent = state.dirty ? '有更改尚未保存' : '';
    const sticky = cardEl.querySelector('#haStickySave');
    if (sticky) {
      sticky.hidden = !(state.dirty || state.rawDirty);
      const stTxt = cardEl.querySelector('#haStickyText');
      if (stTxt) stTxt.textContent = state.rawDirty ? '手动实体清单尚未应用' : `有未保存修改（${devCards} 张卡 · ${state.entities.length} / 128 项）`;
    }
    const token = cardEl.querySelector('#haTokInp');
    const clear = cardEl.querySelector('#btnHaClearTok');
    const changed = urlChanged();
    token.placeholder = state.tokenSet && !state.clearToken && !changed ? '留空保留原令牌' : '粘贴访问令牌';
    cardEl.querySelector('#haTokHint').textContent = state.clearToken ? '保存后将清除访问令牌。'
      : state.tokenSet && changed ? '服务地址已更改，请重新填写令牌。留空保存会清除原令牌。'
      : state.tokenSet ? `已保存令牌 ${state.tokenHint}`
      : '在 Home Assistant 个人资料的「安全」中创建长期访问令牌。';
    clear.hidden = !state.tokenSet;
    clear.textContent = state.clearToken ? '取消清除' : '清除令牌';

    const diagConn = cardEl.querySelector('#haDiagConn');
    const diagEnt = cardEl.querySelector('#haDiagEnt');
    const diagCap = cardEl.querySelector('#haDiagCap');
    if (diagConn) diagConn.textContent = state.url && state.tokenSet ? (state.liveConnected ? '在线正常' : '已配置') : '未配置';
    if (diagEnt) diagEnt.textContent = `${state.entities.length} / 128 项`;
    if (diagCap) diagCap.textContent = state.discovered.length ? `已发现 ${state.discovered.length} 项` : '尚未扫描';
  }

  function urlChanged() {
    const normalize = s => s.trim().replace(/\/+$/, '').toLowerCase();
    return normalize(cardEl.querySelector('#haUrlInp').value) !== normalize(state.url);
  }

  function setEnabled(value) {
    state.enabled = value;
    if (typeof adminPluginFlags !== 'undefined' && adminPluginFlags.home_assistant !== value) {
      adminPluginFlags.home_assistant = value;
      renderCfgList();
    }
    if (!value) {
      state.liveById = {};
      state.liveConnected = false;
    } else if (!Object.keys(state.liveById).length && state.discovered.length) {
      state.liveById = Object.fromEntries(state.discovered.map(e => [e.entity_id, e]));
    }
  }

  // Only send this flag. Configuration (including any unsaved token) stays out of the switch request.
  async function toggleEnabled() {
    if (state.busy || typeof state.enabled !== 'boolean') return;
    if (typeof plgBusy !== 'undefined' && plgBusy) return showToast('正在更新其他功能，请稍后再试');
    const view = cardEl, next = !state.enabled;
    state.busy = 'switch';
    syncHeader();
    try {
      const result = await applyPluginAction({ plugins: { home_assistant: next } });
      if (view !== cardEl) return;
      let actual = result?.flags?.home_assistant;
      if (typeof actual !== 'boolean') {
        actual = (await haApi('api/ha')).enabled;
        if (view !== cardEl) return;
      }
      if (typeof actual !== 'boolean') throw new Error();
      setEnabled(actual);
      if (actual && state.url && state.tokenSet && state.savedEntities.size) {
        try {
          const fresh = await haApi('api/ha?refresh=1');
          if (view === cardEl && Array.isArray(fresh?.status?.entities)) {
            state.liveConnected = !!fresh.status.connected;
            for (const e of fresh.status.entities) state.liveById[e.entity_id] = e;
          }
        } catch (_) {}
      }
      renderSelected();
      consoleView?.render();
      if (result && !result.error) showToast(actual === next ? (actual ? '已开启智能家居' : '已关闭智能家居') : '开关未生效，请稍后再试');
    } catch (_) {
      if (view !== cardEl) return;
      state.enabled = null;
      state.error = '没有读到开关状态，请重新读取。';
    } finally {
      if (view === cardEl) { state.busy = ''; syncHeader(); consoleView?.render(); }
    }
  }

  async function refreshLive(quiet = false) {
    if (!cardEl || !state.loaded || state.busy || !state.enabled || !state.url || !state.tokenSet || !state.savedEntities.size) return;
    const view = cardEl;
    state.busy = 'live';
    syncHeader();
    consoleView?.render();
    try {
      const j = await haApi('api/ha?refresh=1');
      if (view !== cardEl) return;
      state.liveConnected = !!j?.status?.connected;
      if (Array.isArray(j?.status?.entities)) {
        for (const e of j.status.entities) state.liveById[e.entity_id] = e;
      }
      renderSelected();
      if (!quiet) showToast(state.liveConnected ? '已刷新实时状态' : (j?.status?.error || 'HA 暂未响应，已显示缓存'));
    } catch (err) {
      if (view === cardEl && !quiet) showToast(err.message || '刷新实时状态失败');
    } finally {
      if (view === cardEl) { state.busy = ''; syncHeader(); consoleView?.render(); }
    }
  }

  function applyConfig(j) {
    const prevUrl = state.url;
    const normUrl = s => String(s || '').trim().replace(/\/+$/, '').toLowerCase();
    state.loaded = true;
    state.dirty = state.rawDirty = state.clearToken = false;
    state.url = j.url || '';
    state.tokenSet = !!j.token_set;
    state.tokenHint = j.token_hint || '';
    state.entities = Array.isArray(j.entities) ? j.entities.slice() : [];
    state.savedEntities = new Set(state.entities);
    state.aliases = (j.aliases && typeof j.aliases === 'object') ? { ...j.aliases } : {};
    Object.assign(state.aliasMemory, state.aliases);
    const matchesDiscovered = state.discoveredUrl && normUrl(state.discoveredUrl) === normUrl(state.url);
    if (!state.tokenSet || (prevUrl && normUrl(state.url) !== normUrl(prevUrl) && !matchesDiscovered)) {
      state.discovered = [];
      state.discoveredUrl = '';
      picker.clear();
    }
    state.liveById = state.discovered.length ? Object.fromEntries(state.discovered.map(e => [e.entity_id, e])) : {};
    setEnabled(!!j.enabled);
    state.liveConnected = !!j.status?.connected;
    if (state.enabled && Array.isArray(j.status?.entities)) {
      for (const e of j.status.entities) state.liveById[e.entity_id] = e;
    }
    cardEl.querySelector('#haUrlInp').value = state.url;
    const connected = !!(state.url && state.tokenSet);
    cardEl.querySelector('#hpConnect').open = !connected;
    cardEl.querySelector('#hpConnected').textContent = connected ? '已配置' : '待配置';
    cardEl.querySelector('#haTokInp').value = '';
    if (!state.userPickedTab) {
      const defTab = !connected ? 'connect' : state.entities.length ? 'console' : 'pick';
      setTab(defTab, false);
    } else {
      setTab(state.tab, false);
    }
    renderSelected();
    picker.render();
    consoleView?.render();
  }

  async function loadConfig() {
    if (!cardEl || state.busy) return;
    const view = cardEl;
    state.error = '';
    state.busy = 'read';
    syncHeader();
    try {
      const j = await haApi('api/ha');
      if (view !== cardEl) return;
      if (typeof j.enabled !== 'boolean') throw new Error('智能家居设置不完整，请重新读取。');
      if (state.dirty) {
        setEnabled(j.enabled);
        renderSelected();
      } else {
        applyConfig(j);
      }
    } catch (err) {
      if (view !== cardEl) return;
      state.enabled = null;
      state.error = err.message || '读取智能家居设置失败，请重试。';
    } finally {
      if (view === cardEl) {
        state.busy = '';
        syncHeader();
        consoleView?.render();
        // Hydrate live states in background when cache is empty and HA is active
        if (state.loaded && state.enabled && state.url && state.tokenSet && state.savedEntities.size && !state.liveConnected && !state.dirty) {
          refreshLive(true);
        }
      }
    }
  }

  async function saveConfig() {
    if (!state.loaded || state.busy) return;
    if (state.rawDirty) {
      showToast('请先应用手动编辑的实体列表');
      setTab('connect', true);
      cardEl.querySelector('.ha-raw').open = true;
      cardEl.querySelector('#btnHaApplyRaw').focus();
      return;
    }
    const view = cardEl;
    const body = {
      url: cardEl.querySelector('#haUrlInp').value.trim(),
      entities: state.entities,
      aliases: state.aliases,
    };
    const token = cardEl.querySelector('#haTokInp').value.trim();
    if (token) body.token = token;
    else if (state.clearToken) body.clear_token = true;
    state.busy = 'save';
    syncHeader();
    try {
      const j = await haApi('api/ha', { method: 'POST', json: body });
      if (view !== cardEl) return;
      if (typeof j.enabled !== 'boolean') throw new Error('未确认设置已保存，请重试');
      state.error = '';
      applyConfig(j);
      showToast(!state.enabled && state.url && state.tokenSet && state.savedEntities.size
        ? '配置已保存。请打开顶部「智能家居」开关以在大屏显示'
        : '智能家居配置已保存并同步大屏');
    } catch (err) {
      if (view === cardEl) showToast(err.message || '保存失败');
    } finally {
      if (view === cardEl) { state.busy = ''; syncHeader(); consoleView?.render(); }
    }
  }

  async function discoverDevices() {
    if (!state.loaded || state.busy) return;
    const view = cardEl;
    const urlVal = cardEl.querySelector('#haUrlInp').value.trim();
    const tokVal = cardEl.querySelector('#haTokInp').value.trim();
    if (!urlVal) {
      setTab('connect', true);
      cardEl.querySelector('#hpConnect').open = true;
      return showToast('请先填写 Home Assistant 服务地址');
    }
    if (state.clearToken && !tokVal) {
      setTab('connect', true);
      showToast('已标记清除令牌，请先输入新令牌或取消清除后再测试');
      return;
    }
    const btn = cardEl.querySelector('#btnHaDiscover');
    state.busy = 'discover';
    syncHeader();
    const oldText = btn.textContent;
    btn.textContent = '读取中…';
    try {
      const body = {};
      if (urlVal) body.url = urlVal;
      if (tokVal) body.token = tokVal;
      const j = await haApi('api/ha/discover', { method: 'POST', json: body, timeout: 28000 });
      if (view !== cardEl) return;
      state.discovered = Array.isArray(j.entities) ? j.entities : [];
      state.discoveredUrl = urlVal;
      state.liveConnected = true;
      for (const e of state.discovered) {
        state.liveById[e.entity_id] = { ...(state.liveById[e.entity_id] || {}), ...e };
      }
      picker.load(j);
      renderSelected();
      consoleView?.render();
      if (state.tab === 'connect') setTab('pick', true);
      showToast(j.truncated ? j.message : `已发现 ${state.discovered.length} 项可选功能`);
    } catch (err) {
      if (view === cardEl) {
        const msg = err.message || '连接 Home Assistant 失败';
        picker.error(msg);
        showToast(msg);
        btn.textContent = oldText;
      }
    } finally {
      if (view === cardEl) { state.busy = ''; syncHeader(); }
    }
  }

  async function sendCmd(payload, verbHint) {
    if (!cardEl || state.busy || !state.enabled || urlChanged() || state.clearToken) return;
    const view = cardEl, eid = payload.entity_id;
    const live = state.liveById[eid] || state.discovered.find(x => x.entity_id === eid);
    const dom = eid.split('.')[0];
    const dc = live?.attributes?.device_class || '';
    const gated = dom === 'cover' && payload.action !== 'stop' && ['door', 'garage', 'garage_door', 'gate'].includes(dc);
    const needConfirm = gated || /^(input_)?(number|select)$/.test(dom) ||
      (dom === 'scene' && live?.attributes?.member_count !== 1) ||
      (dom === 'script') ||
      (dom === 'button' && !/播放|暂停|音量|静音|频道|上一|下一|play|pause|volume|mute|next|prev/i.test(`${live?.friendly_name || ''} ${live?.name || ''}`));
    const labelTxt = state.aliases[eid] || live?.friendly_name || live?.name || eid;
    if (needConfirm && !window.confirm(`确认对「${labelTxt}」执行「${verbHint || payload.action}」？`)) return;
    state.busy = 'control';
    syncHeader();
    consoleView?.render();
    try {
      const j = await haApi('api/ha/call', { method: 'POST', json: payload });
      if (view !== cardEl) return;
      if (Array.isArray(j.status?.entities)) {
        state.liveConnected = !!j.status.connected;
        for (const row of j.status.entities) state.liveById[row.entity_id] = row;
      }
      if (j.entity) {
        state.liveById[eid] = j.entity;
        const dIdx = state.discovered.findIndex(x => x.entity_id === eid);
        if (dIdx >= 0) {
          state.discovered[dIdx] = {
            ...state.discovered[dIdx],
            state_text: j.entity.state_text,
            extra: j.entity.extra,
            unavailable: j.entity.unavailable,
            controllable: j.entity.controllable,
            is_on: j.entity.is_on,
          };
        }
        picker.patch?.(j.entity);
      }
      showToast(j.message || '操作已发送');
      renderSelected();
      picker.render();
      consoleView?.render();
    } catch (err) {
      if (view === cardEl) showToast(err.message || '操作失败');
    } finally {
      if (view === cardEl) { state.busy = ''; syncHeader(); consoleView?.render(); }
    }
  }

  async function runVoiceTest(payload) {
    if (!cardEl || state.busy) return;
    if (!state.enabled) return showToast('请先打开顶部「智能家居」开关');
    if (payload.op === 'control' && !window.confirm(`确认通过语音接口执行控制「${payload.target}」？`)) return;
    const out = cardEl.querySelector('#haVoiceRes');
    out.hidden = false;
    out.className = 'ha-voice-res';
    out.textContent = '正在请求小智智能家居语音接口…';
    try {
      const j = await haApi('api/ha/voice', { method: 'POST', json: payload });
      out.textContent = j.text || '执行完成';
      if (payload.op === 'control') refreshLive(true);
    } catch (err) {
      out.className = 'ha-voice-res err';
      out.textContent = err.message || '语音测试失败';
    }
  }

  function sortCardsBy(mode) {
    const list = picker.cards();
    if (list.length < 2) return;
    const priority = { climate: 0, light: 1, cover: 2, fan: 3, humidifier: 4, water_heater: 5, vacuum: 6, media: 7, plug: 8, switch: 9, lock: 10, camera: 11, alarm: 12 };
    list.sort((a, b) => {
      if (mode === 'room') {
        const ra = a.area || 'zzzz', rb = b.area || 'zzzz';
        return ra.localeCompare(rb, 'zh-CN') || a.name.localeCompare(b.name, 'zh-CN');
      }
      const pa = Object.hasOwn(priority, a.kind) ? priority[a.kind] : (a.ids[0].startsWith('scene.') ? 99 : 50);
      const pb = Object.hasOwn(priority, b.kind) ? priority[b.kind] : (b.ids[0].startsWith('scene.') ? 99 : 50);
      return pa - pb || a.name.localeCompare(b.name, 'zh-CN');
    });
    state.entities = list.flatMap(g => g.ids);
    markDirty();
    renderSelected();
    showToast(mode === 'room' ? '已按房间归类排序，请点击保存生效' : '已将空调、灯光等常用电器置顶，请点击保存生效');
  }

  function mountCard() {
    const page = document.getElementById('cfgPage-ha');
    if (!page || cardEl) return;
    injectStyle();
    cardEl = document.createElement('div');
    cardEl.id = 'haAdminCard';
    cardEl.innerHTML = `
      <div class="card">
        <div class="card-hd ha-head">
          <h2>Home Assistant<span> 智能家居</span></h2>
          <div class="ha-state">
            <span class="pill" id="haAdminPill" role="status">读取中</span>
            <button type="button" id="haEnable" class="plg-sw" role="switch" aria-label="启用智能家居" aria-checked="false" disabled></button>
          </div>
        </div>
        <p class="lead" id="haAdminNote"></p>
        <div class="ha-acts" style="margin-top:8px">
          <button type="button" class="btn sm" id="btnHaRetry" hidden>重新读取</button>
          <button type="button" class="btn sm solid" id="btnHaQuickEnable" hidden>立即开启大屏入口</button>
        </div>
      </div>

      <div class="ha-subtabs" role="tablist" aria-label="智能家居后台分区">
        <button type="button" class="ha-subtab" role="tab" data-ha-tab="console" aria-selected="true">控制台<b id="haBadgeConsole"></b></button>
        <button type="button" class="ha-subtab" role="tab" data-ha-tab="pick" aria-selected="false">选设备<b id="haBadgePick"></b></button>
        <button type="button" class="ha-subtab" role="tab" data-ha-tab="layout" aria-selected="false">排布<b id="haBadgeLayout"></b></button>
        <button type="button" class="ha-subtab" role="tab" data-ha-tab="connect" aria-selected="false">连接</button>
      </div>

      <fieldset id="haForm" disabled>
        <section class="ha-pane" data-ha-pane="console" id="haConsolePanel"></section>

        <section class="ha-pane" data-ha-pane="pick" hidden>
          <div class="card">${window.tsHaPicker.markup}</div>
        </section>

        <section class="ha-pane" data-ha-pane="layout" hidden>
          <div class="card">
            <div class="card-hd"><h2>大屏卡片排布与别名</h2><span class="sub" id="haCount"></span></div>
            <p class="lead" id="haLayoutHint">点名称展开功能、改别名或移除。箭头调整大屏卡片顺序。</p>
            <div class="ha-toolbar">
              <button type="button" class="btn sm" id="btnHaSortRoom">按房间归类</button>
              <button type="button" class="btn sm" id="btnHaSortCommon">常用电器置顶</button>
              <button type="button" class="btn sm bad" id="btnHaCleanMissing" hidden>清理失效项</button>
            </div>
            <details class="ha-voice-box" id="haVoiceBox">
              <summary>语音喊话速查与实测</summary>
              <p class="ha-hint" style="margin-top:6px">点击示例或输入设备名，立即预览小智语音如何查询与识别你的设备。</p>
              <div class="ha-voice-chips" id="haVoiceChips"></div>
              <div class="ha-voice-row">
                <input class="inp" id="haVoiceInp" type="text" placeholder="输入设备名，如：客厅空调、万达温湿度" maxlength="48">
                <button type="button" class="btn sm tint" id="btnHaVoiceQuery">测试查询</button>
              </div>
              <div class="ha-voice-res" id="haVoiceRes" role="status" hidden></div>
            </details>
            <div class="ha-sel-list" id="haSelList"></div>
            <div class="ha-acts">
              <button type="button" class="btn solid" id="btnHaSave">保存配置</button>
              <span id="haChanges" class="ha-hint" role="status"></span>
            </div>
          </div>
        </section>

        <section class="ha-pane" data-ha-pane="connect" hidden>
          <div class="card">
            <details class="hp-connect" id="hpConnect" open>
              <summary>Home Assistant 连接设置<span class="ha-hint" id="hpConnected"></span></summary>
              <label class="field" for="haUrlInp">服务地址
                <input class="inp" id="haUrlInp" type="url" placeholder="http://homeassistant.local:8123" maxlength="256" autocomplete="off" spellcheck="false">
              </label>
              <label class="field" for="haTokInp">长期访问令牌
                <div class="ha-tok-wrap">
                  <input class="inp" id="haTokInp" type="password" placeholder="粘贴访问令牌" maxlength="1024" autocomplete="new-password" aria-describedby="haTokHint">
                  <button type="button" class="btn sm" id="btnHaEye" aria-label="显示或隐藏令牌">显示</button>
                </div>
                <span class="ha-hint" id="haTokHint"></span>
              </label>
              <div class="ha-acts">
                <button type="button" class="btn sm tint" id="btnHaConnDiscover">测试连接并选设备</button>
                <button type="button" class="btn sm solid" id="btnHaConnSave">保存连接</button>
                <button type="button" class="btn sm" id="btnHaClearTok" hidden>清除令牌</button>
              </div>
            </details>
            <div class="ha-diag">
              <div><span>连接状态</span><b id="haDiagConn">读取中</b></div>
              <div><span>本屏功能额度</span><b id="haDiagEnt">0 / 128</b></div>
              <div><span>设备目录</span><b id="haDiagCap">未扫描</b></div>
            </div>
          </div>

          <div class="card">
            <div class="card-hd"><h2>跨屏迁移与高级编辑</h2></div>
            <p class="lead">支持将当前屏幕的卡片清单与别名一键复制到其他联想屏（不包含访问令牌）。</p>
            <div class="ha-acts">
              <button type="button" class="btn sm tint" id="btnHaExportJson">复制清单 JSON</button>
              <button type="button" class="btn sm" id="btnHaImportJson">导入清单 JSON</button>
            </div>
            <div class="ha-imp-box" id="haImpBox" hidden>
              <textarea class="inp ha-raw-ta" id="haImpJsonTa" aria-label="粘贴清单 JSON" placeholder='{"entities":["light.living_room"],"aliases":{}}' spellcheck="false"></textarea>
              <div class="ha-acts" style="margin-top:8px">
                <button type="button" class="btn sm solid" id="btnHaImpApply">确认导入</button>
                <button type="button" class="btn sm" id="btnHaImpCancel">取消</button>
              </div>
            </div>
            <details class="ha-raw">
              <summary>手动编辑实体 ID 列表（每行一个）</summary>
              <textarea class="inp ha-raw-ta" id="haRawEntities" aria-label="实体 ID，每行一个" placeholder="light.living_room&#10;switch.desk_lamp&#10;climate.bedroom" spellcheck="false"></textarea>
              <div class="ha-acts">
                <button type="button" class="btn sm" id="btnHaApplyRaw">应用列表</button>
              </div>
            </details>
            <p class="ha-hint" style="margin-top:12px">安全边界：门锁、安防、摄像头、阀门仅支持查看状态；车库门与大门开关需二次确认；重启/复位/格式化等维护实体自动屏蔽。</p>
          </div>
        </section>

        <div class="save-bar dirty ha-savebar" id="haStickySave" role="status" hidden>
          <span id="haStickyText">有更改尚未保存</span>
          <button type="button" class="btn sm" id="btnHaDiscard">放弃修改</button>
          <button type="button" class="btn sm solid" id="btnHaStickySave">保存并同步大屏</button>
        </div>
      </fieldset>`;
    page.appendChild(cardEl);

    picker = window.tsHaPicker.mount(cardEl, esc, () => state, saveConfig, (ids, add) => {
      const chosen = new Set(state.entities);
      let changed = false;
      for (const id of ids) {
        if (add && !chosen.has(id)) { chosen.add(id); changed = true; }
        else if (!add && chosen.has(id)) { chosen.delete(id); changed = true; }
      }
      if (!changed) return;
      if (chosen.size > 128) {
        showToast('每屏最多 128 项，请先减少选择。本次没有添加。');
        return;
      }
      if (!add) {
        for (const id of ids) {
          if (state.aliases[id]) state.aliasMemory[id] = state.aliases[id];
          delete state.aliases[id];
        }
      } else {
        for (const id of ids) {
          if (!state.aliases[id] && state.aliasMemory[id]) state.aliases[id] = state.aliasMemory[id];
        }
      }
      state.entities = [...chosen];
      markDirty();
      renderSelected();
    });

    consoleView = window.tsHaConsole.mount(cardEl, esc, {
      getState: () => state,
      sendCmd,
      refreshLive: () => refreshLive(false),
      goTab: t => setTab(t, true),
      jumpToCard: key => {
        setTab('layout', true);
        const target = [...cardEl.querySelectorAll('#haSelList .hp-current[data-card]')].find(el => el.dataset.card === key);
        if (target) {
          target.open = true;
          target.scrollIntoView({ behavior: 'smooth', block: 'center' });
          target.querySelector('input[data-ha-alias]')?.focus({ preventScroll: true });
        }
      },
    });

    cardEl.querySelector('.ha-subtabs').addEventListener('click', ev => {
      const b = ev.target.closest('[data-ha-tab]');
      if (b) setTab(b.dataset.haTab, true);
    });
    cardEl.querySelector('#haEnable').addEventListener('click', toggleEnabled);
    cardEl.querySelector('#btnHaQuickEnable').addEventListener('click', toggleEnabled);
    cardEl.querySelector('#btnHaRetry').addEventListener('click', refresh);
    cardEl.querySelector('#btnHaSortRoom').addEventListener('click', () => sortCardsBy('room'));
    cardEl.querySelector('#btnHaSortCommon').addEventListener('click', () => sortCardsBy('common'));
    cardEl.querySelector('#btnHaCleanMissing').addEventListener('click', () => {
      const dead = new Set(missingIds());
      if (!dead.size) return;
      state.entities = state.entities.filter(id => !dead.has(id));
      for (const id of dead) delete state.aliases[id];
      markDirty();
      renderSelected();
      picker.render();
      showToast(`已移除 ${dead.size} 项失效实体，请点击保存生效`);
    });
    cardEl.querySelector('#haVoiceChips').addEventListener('click', ev => {
      const b = ev.target.closest('[data-voice-sample]');
      if (!b) return;
      const sample = cardEl.querySelector('#haVoiceChips')._samples?.[Number(b.dataset.voiceSample)];
      if (!sample) return;
      if (sample.target) cardEl.querySelector('#haVoiceInp').value = sample.target;
      runVoiceTest(sample);
    });
    cardEl.querySelector('#btnHaVoiceQuery').addEventListener('click', () => {
      const q = cardEl.querySelector('#haVoiceInp').value.trim();
      runVoiceTest({ op: 'status', target: q });
    });
    cardEl.querySelector('#btnHaEye').addEventListener('click', () => {
      const inp = cardEl.querySelector('#haTokInp');
      const show = inp.type === 'password';
      inp.type = show ? 'text' : 'password';
      cardEl.querySelector('#btnHaEye').textContent = show ? '隐藏' : '显示';
    });
    cardEl.querySelector('#haRawEntities').addEventListener('input', () => {
      state.rawDirty = true;
      markDirty();
    });
    function connectionEdited() {
      state.discovered = [];
      state.liveById = {};
      state.liveConnected = false;
      picker.clear();
      cardEl.querySelector('#hpConnected').textContent = '待保存';
      markDirty();
      renderSelected();
      picker.render();
    }
    cardEl.querySelector('#haUrlInp').addEventListener('input', connectionEdited);
    cardEl.querySelector('#haTokInp').addEventListener('input', e => {
      if (e.target.value.trim()) state.clearToken = false;
      connectionEdited();
    });
    cardEl.querySelector('#btnHaSave').addEventListener('click', saveConfig);
    cardEl.querySelector('#btnHaConnSave').addEventListener('click', saveConfig);
    cardEl.querySelector('#btnHaStickySave').addEventListener('click', saveConfig);
    cardEl.querySelector('#btnHaDiscard').addEventListener('click', () => {
      state.dirty = state.rawDirty = false;
      loadConfig();
      showToast('已放弃未保存的修改');
    });
    cardEl.querySelector('#btnHaDiscover').addEventListener('click', discoverDevices);
    cardEl.querySelector('#btnHaConnDiscover').addEventListener('click', discoverDevices);
    cardEl.querySelector('#btnHaClearTok').addEventListener('click', () => {
      state.clearToken = !state.clearToken;
      cardEl.querySelector('#haTokInp').value = '';
      connectionEdited();
    });
    cardEl.querySelector('#haPickList').addEventListener('change', e => {
      const cb = e.target.closest('input[data-ha-pick]');
      if (!cb) return;
      const eid = cb.dataset.haPick;
      if (cb.checked) {
        if (!state.entities.includes(eid)) {
          if (state.entities.length >= 128) {
            cb.checked = false;
            showToast('每台屏最多选择 128 项功能');
            return;
          }
          state.entities.push(eid);
          if (!state.aliases[eid] && state.aliasMemory[eid]) state.aliases[eid] = state.aliasMemory[eid];
        }
      } else {
        state.entities = state.entities.filter(x => x !== eid);
        if (state.aliases[eid]) state.aliasMemory[eid] = state.aliases[eid];
        delete state.aliases[eid];
      }
      markDirty();
      picker.changed();
      renderSelected();
    });
    cardEl.querySelector('#haSelList').addEventListener('input', e => {
      const inp = e.target.closest('input[data-ha-alias]');
      if (!inp) return;
      const eid = inp.dataset.haAlias;
      const val = inp.value.trim();
      if (val) { state.aliases[eid] = val; state.aliasMemory[eid] = val; }
      else { delete state.aliases[eid]; delete state.aliasMemory[eid]; }
      const titleEl = inp.closest('.ha-sel-item')?.querySelector('.ha-sel-meta b');
      const live = state.liveById[eid] || state.discovered.find(x => x.entity_id === eid);
      const nextTitle = val || live?.friendly_name || live?.name || eid;
      if (titleEl) titleEl.textContent = nextTitle;
      const cardBox = inp.closest('.hp-current[data-card]');
      if (cardBox && cardBox.dataset.card === 'e:' + eid) {
        const sumB = cardBox.querySelector('summary .hp-meta b');
        if (sumB) sumB.textContent = nextTitle;
      }
      markDirty();
    });
    cardEl.querySelector('#haSelList').addEventListener('click', async e => {
      const delBtn = e.target.closest('[data-ha-del]');
      if (delBtn) {
        const eid = delBtn.dataset.haDel;
        state.entities = state.entities.filter(x => x !== eid);
        delete state.aliases[eid];
        markDirty();
        renderSelected();
        picker.render();
        return;
      }
      const up = e.target.closest('[data-ha-up]');
      if (up) {
        const list = picker.cards(), id = up.dataset.haUp;
        const group = list.find(g => g.ids.includes(id)), i = group?.ids.indexOf(id);
        if (i > 0) {
          const a = state.entities.indexOf(id), b = state.entities.indexOf(group.ids[i - 1]);
          [state.entities[a], state.entities[b]] = [state.entities[b], state.entities[a]];
          markDirty();
          renderSelected();
        }
        return;
      }
      const move = e.target.closest('button[data-move]:enabled');
      if (move) {
        const list = picker.cards(), i = Number(move.dataset.pos), j = i + Number(move.dataset.move);
        if (list[i] && list[j]) {
          [list[i], list[j]] = [list[j], list[i]];
          state.entities = list.flatMap(card => card.ids);
          markDirty();
          renderSelected();
          const dest = cardEl.querySelectorAll('.hp-current')[j];
          dest?.querySelector('summary')?.focus({ preventScroll: true });
          dest?.querySelector('summary')?.scrollIntoView({ block: 'nearest' });
        }
        return;
      }
      const ctlBtn = e.target.closest('[data-ha-test-ctl]');
      if (ctlBtn && !state.busy && state.enabled && !urlChanged() && !state.clearToken) {
        const eid = ctlBtn.dataset.haTestCtl;
        const live = state.liveById[eid] || state.discovered.find(x => x.entity_id === eid);
        const explicitAction = typeof live?.is_on === 'boolean' ? (live.is_on ? 'turn_off' : 'turn_on') : 'toggle';
        sendCmd({ entity_id: eid, action: explicitAction }, ctlBtn.textContent);
      }
    });
    cardEl.querySelector('#btnHaApplyRaw').addEventListener('click', () => {
      const raw = cardEl.querySelector('#haRawEntities').value || '';
      const tokens = raw.split(/[\s,，;；]+/).map(s => s.trim().toLowerCase()).filter(Boolean);
      const validRe = /^[a-z0-9_]+\.[a-z0-9_]+$/;
      const bad = tokens.filter(s => !validRe.test(s));
      const dedup = [...new Set(tokens.filter(s => validRe.test(s)))];
      if (bad.length && !dedup.length) return showToast(`实体 ID 格式无效：${bad[0]}`);
      if (dedup.length > 128) return showToast('最多添加 128 项功能，请缩减列表后再应用');
      state.rawDirty = false;
      const keepSet = new Set(dedup);
      for (const k of Object.keys(state.aliases)) {
        if (!keepSet.has(k)) delete state.aliases[k];
      }
      state.entities = dedup;
      markDirty();
      renderSelected();
      picker.render();
      showToast(bad.length ? `已载入 ${dedup.length} 个有效实体（已忽略 ${bad.length} 个无效项）` : `已载入 ${dedup.length} 个实体，请点「保存并同步大屏」生效`);
    });
    cardEl.querySelector('#btnHaExportJson').addEventListener('click', async () => {
      if (state.rawDirty) return showToast('请先点「应用列表」，再复制清单');
      if (!state.entities.length) return showToast('当前没有可复制的已选功能');
      const payload = JSON.stringify({ entities: state.entities, aliases: state.aliases });
      let copied = false;
      if (navigator.clipboard?.writeText) {
        try { await navigator.clipboard.writeText(payload); copied = true; } catch (_) {}
      }
      if (!copied) {
        const tmp = document.createElement('textarea');
        tmp.value = payload;
        tmp.setAttribute('readonly', '');
        tmp.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0';
        document.body.appendChild(tmp);
        tmp.select();
        tmp.setSelectionRange(0, payload.length);
        try { copied = !!document.execCommand('copy'); } catch (_) {}
        tmp.remove();
      }
      showToast(copied
        ? `已复制 ${state.entities.length} 项清单和别名（不含令牌），可粘贴到其他屏导入`
        : '当前浏览器禁止自动复制，请重试或改用手机系统浏览器');
    });
    const impBox = cardEl.querySelector('#haImpBox');
    const impTa = cardEl.querySelector('#haImpJsonTa');
    cardEl.querySelector('#btnHaImportJson').addEventListener('click', () => {
      impBox.hidden = !impBox.hidden;
      if (!impBox.hidden) { impTa.value = ''; impTa.focus(); }
    });
    cardEl.querySelector('#btnHaImpCancel').addEventListener('click', () => {
      impBox.hidden = true;
      impTa.value = '';
    });
    cardEl.querySelector('#btnHaImpApply').addEventListener('click', () => {
      const raw = (impTa.value || '').trim();
      if (!raw) return showToast('请先粘贴清单 JSON');
      try {
        const obj = JSON.parse(raw);
        if (!Array.isArray(obj?.entities)) throw new Error('缺少 entities 数组');
        const validRe = /^[a-z0-9_]+\.[a-z0-9_]+$/;
        const dedup = [...new Set(obj.entities.map(s => String(s || '').trim().toLowerCase()).filter(s => validRe.test(s)))];
        if (obj.entities.length && !dedup.length) throw new Error('未识别到任何有效实体 ID');
        if (dedup.length > 128) throw new Error('超过 128 项上限');
        const aliases = {};
        if (obj.aliases && typeof obj.aliases === 'object') {
          const lowerMap = new Map(Object.entries(obj.aliases).map(([k, v]) => [String(k).trim().toLowerCase(), v]));
          for (const id of dedup) {
            const rawV = lowerMap.get(id);
            if (typeof rawV !== 'string') continue;
            const v = rawV.trim().slice(0, 32);
            if (v) aliases[id] = v;
          }
        }
        state.rawDirty = false;
        state.entities = dedup;
        state.aliases = aliases;
        Object.assign(state.aliasMemory, aliases);
        impBox.hidden = true;
        impTa.value = '';
        markDirty();
        renderSelected();
        picker.render();
        showToast(`已导入 ${dedup.length} 项功能和 ${Object.keys(aliases).length} 个别名，请点「保存并同步大屏」`);
      } catch (err) {
        showToast('导入失败：' + (err.message || 'JSON 格式错误'));
      }
    });
  }

  function enter() {
    const alreadyMounted = !!cardEl;
    mountCard();
    if (alreadyMounted && state.loaded && (state.dirty || state.rawDirty)) return;
    loadConfig();
  }

  function refresh() {
    if (state.dirty) showToast('已保留未保存的修改，仅刷新开关状态');
    loadConfig();
  }

  function reset() {
    if (cardEl) {
      cardEl.querySelector('#haTokInp').value = '';
      cardEl.remove();
      cardEl = null;
      picker = null;
      consoleView = null;
    }
    state = initialState();
  }

  window.tsHaAdmin = { enter, refresh, reset };
  const page = document.getElementById('cfgPage-ha');
  if (page && !page.hidden && !page.closest('[hidden]')) enter();
})();
