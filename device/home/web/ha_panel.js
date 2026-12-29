/* Shared HA page. Only the local readiness endpoint is used while the page is closed. */
(() => {
  if (window.__tsHaPanel) return;
  const $ha = sel => page.querySelector(sel);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[c]);
  const line = d => '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '"/></svg>';
  const icons = {
    back: line('M20 12H4m7-7-7 7 7 7'),
    refresh: line('M20 4v6h-6M4 20v-6h6M4 10a8 8 0 0 1 14-3l2 3M4 14l2 3a8 8 0 0 0 14-3'),
    add: line('M5 12h14M12 5v14'),
    minus: line('M5 12h14'),
    run: line('M8 5l11 7-11 7z'),
    light: line('M9 18h6M10 21h4M9 15c0-2-3-3-3-7a6 6 0 0 1 12 0c0 4-3 5-3 7z'),
    switch: line('M12 3v9m-5-6a8 8 0 1 0 10 0'),
    fan: line('M14 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0M12 10c0-5 3-9 6-7 3 3-2 7-6 7M14 12c5 0 9 3 7 6-3 3-7-2-7-6M12 14c0 5-3 9-6 7-3-3 2-7 6-7M10 12c-5 0-9-3-7-6 3-3 7 2 7 6'),
    climate: line('M4 4h16a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2M5 14v-3h14v3M17 7h1M8 17l-1 3m5-3v4m4-4 1 3'),
    cover: line('M2 4h20M4 4v16l6-2V4m10 0v16l-6-2V4M7 4v8m10-8v8'),
    media: line('M2 4h20v14H2zM9 21h6M10 8l5 3-5 3z'),
    scene: line('M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5zM19 2v6m-3-3h6'),
    vacuum: line('M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M5 15a8 8 0 0 0 14 0M14 9a2 2 0 1 1-4 0 2 2 0 0 1 4 0'),
    humidifier: line('M12 2C9 6 5 10 5 15a7 7 0 1 0 14 0c0-5-4-9-7-13M9 15a3 3 0 0 0 3 3'),
    temperature: line('M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0M12 9v8M18 5h2M18 9h2'),
    sensor: line('M2 12h5l3-8 4 16 3-8h5'),
  };

  const page = document.createElement('section');
  page.id = 'haPage';
  page.setAttribute('role', 'dialog');
  page.setAttribute('aria-modal', 'true');
  page.setAttribute('aria-labelledby', 'haTitle');
  page.hidden = true;
  page.innerHTML = `
    <header class="ha-header">
      <button id="haBack" aria-label="返回桌面">${icons.back}</button>
      <div><h1 id="haTitle">智能家居</h1><p id="haSummary"></p></div>
      <div id="haConnection" role="status"></div>
      <button id="haRefresh" aria-label="刷新设备状态">${icons.refresh}<span>刷新</span></button>
    </header>
    <nav id="haFilters" aria-label="设备分类"></nav>
    <div id="haBody"><div id="haGrid"></div><p id="haEmpty" role="status"></p></div>
    <div id="haNotice" role="status" hidden></div>`;
  document.body.appendChild(page);
  const back = $ha('#haBack'), connection = $ha('#haConnection');
  const filters = $ha('#haFilters'), grid = $ha('#haGrid'), empty = $ha('#haEmpty');
  const body = $ha('#haBody'), notice = $ha('#haNotice'), refresh = $ha('#haRefresh');
  const busy = new Map();
  let enabled = false, ready = false, online = false, cached = false, lastError = '';
  let rows = [], filter = '全部', trigger = null, epoch = 0, revision = 0;
  let polling = 0, messageTimer = 0, activeRead = null, refreshPending = false;
  const opened = () => !page.hidden;
  const available = () => enabled && ready;
  const awake = () => !document.hidden && !document.body.classList.contains('paused');
  const momentary = e => ['scene', 'script', 'button'].includes(e.domain);
  const isOn = e => e.controllable && !e.unavailable && !momentary(e) && e.is_on;
  const categories = ['全部', '已开启', '灯光', '电器', '传感器', '场景'];
  const category = e => !e.controllable ? '传感器' : momentary(e) ? '场景' :
    e.domain === 'light' ? '灯光' : '电器';
  const matches = (e, name) => name === '全部' || (name === '已开启' ? isOn(e) : category(e) === name);
  function climateRange(e) {
    const a = e?.attributes || {};
    const loRaw = a.min_temp != null && a.min_temp !== '' ? Number(a.min_temp) : NaN;
    const hiRaw = a.max_temp != null && a.max_temp !== '' ? Number(a.max_temp) : NaN;
    const stepRaw = a.target_temp_step != null && a.target_temp_step !== '' ? Number(a.target_temp_step) : NaN;
    const lo = Number.isFinite(loRaw) ? Math.max(5, Math.min(30, loRaw)) : 16;
    const hi = Number.isFinite(hiRaw) ? Math.max(lo + 1, Math.min(38, hiRaw)) : Math.max(lo + 1, 32);
    const step = (Number.isFinite(stepRaw) && stepRaw >= 0.5 && stepRaw <= 2) ? stepRaw : 1;
    return { lo, hi, step };
  }
  function message(text) {
    clearTimeout(messageTimer);
    notice.textContent = text;
    notice.hidden = false;
    messageTimer = setTimeout(() => { notice.hidden = true; }, 2400);
  }
  function tile(e) {
    const isBusy = busy.has(e.entity_id);
    const locked = !online || e.unavailable || isBusy;
    const on = isOn(e), once = momentary(e);
    let kind = e.icon_kind;
    if (e.domain === 'sensor') {
      if (/温度|°C|℃/.test(e.name + e.state_text)) kind = 'temperature';
      else if (/湿度/.test(e.name)) kind = 'humidifier';
    }
    if (e.domain === 'water_heater') kind = 'temperature';
    const id = esc(e.entity_id), name = esc(e.name);
    const unavailable = e.unavailable || !online;
    const extra = e.domain !== 'sensor' && e.extra ? ' · ' + e.extra : '';
    const detail = once && !e.unavailable ? (e.domain === 'scene' ? '场景' : '快捷操作') :
      (e.state_text || e.state) + extra;
    const action = once ? '执行' : e.domain === 'vacuum' ? (on ? '回充' : '清扫') :
      e.domain === 'cover' && ['opening','closing'].includes(e.state) ? '停止' : '';
    const control = !e.controllable ? '' : action
      ? `<span class="ha-run">${icons.run}${action}</span>`
      : '<span class="ha-toggle" aria-hidden="true"></span>';
    const tag = e.controllable ? 'button' : 'div';
    const attr = e.controllable ? `data-command="main" aria-label="${esc(action || (on ? '关闭' : '开启'))}${name}"${action ? '' : ' aria-pressed="' + on + '"'}${locked ? ' disabled' : ''}` : '';
    const temp = e.attributes?.temperature;
    let adjust = '';
    if (e.domain === 'climate' && on && temp != null && temp !== '' && Number.isFinite(Number(temp))) {
      const { lo, hi, step: stp } = climateRange(e);
      const tNum = Number(temp);
      const stepBtn = (delta, label, icon) =>
        `<button data-command="${delta}" aria-label="${name}${label}" ${locked || tNum + delta < lo || tNum + delta > hi ? 'disabled' : ''}>${icon}</button>`;
      adjust = `<div class="ha-temp">${stepBtn(-stp,'降温',icons.minus)}<b>${tNum}°C</b>${stepBtn(stp,'升温',icons.add)}</div>`;
    }
    const text = adjust ? [e.state_text, e.attributes.current_temperature != null ? '室内 ' + e.attributes.current_temperature + '°C' : ''].filter(Boolean).join(' · ') : detail;
    return `<article class="ha-unit${on ? ' is-on' : ''}${adjust ? ' adjustable' : ''}${unavailable ? ' muted' : ''}" data-unit="${id}" data-kind="${esc(kind)}" aria-busy="${isBusy}">
      <${tag} class="ha-main" ${attr}>
        <span class="ha-top"><span class="ha-glyph">${icons[kind] || icons.switch}</span>${control}</span>
        <span class="ha-info"><strong>${name}</strong><span>${esc(isBusy ? '操作中…' : text)}</span></span>
      </${tag}>${adjust}</article>`;
  }
  function render() {
    if (!opened()) return;
    const running = rows.filter(isOn).length;
    $ha('#haSummary').textContent = rows.length ? `${rows.length} 个设备 · ${running} 项开启` : 'Home Assistant';
    connection.classList.toggle('online', online);
    connection.textContent = online ? '已连接' : cached ? '离线缓存' : activeRead ? '连接中' : '未连接';
    const groups = categories.filter(name => name === '全部' || name === '已开启' || rows.some(e => matches(e, name)));
    if (!groups.includes(filter)) filter = '全部';
    const nav = groups.map(name => `<button data-filter="${name}" aria-pressed="${filter === name}">${name}</button>`).join('');
    if (nav !== filters.dataset.key) {
      filters.innerHTML = nav;
      filters.dataset.key = nav;
    }
    const items = rows.filter(e => matches(e, filter));
    const content = items.map(tile).join('');
    if (content !== lastGrid) {
      const ae = document.activeElement;
      const focusUnit = ae && grid.contains(ae) ? ae.closest('[data-unit]')?.dataset.unit : '';
      const focusCmd = focusUnit ? ae.dataset.command : '';
      const y = body.scrollTop;
      grid.innerHTML = content;
      body.scrollTop = y;
      lastGrid = content;
      if (focusUnit && focusCmd) {
        const nextBtn = [...grid.querySelectorAll('button[data-command]')].find(
          b => !b.disabled && b.dataset.command === focusCmd && b.closest('[data-unit]')?.dataset.unit === focusUnit
        );
        if (nextBtn) nextBtn.focus({ preventScroll: true });
      }
    }
    empty.hidden = items.length > 0;
    empty.textContent = rows.length ? '目前没有开启的设备' : activeRead ? '正在读取设备状态…' : (lastError || '暂时无法连接，请稍后刷新');
  }
  let lastGrid = '';
  function cancelRead() {
    const prev = activeRead;
    activeRead = null;
    prev?.abort();
    refresh.disabled = false;
  }
  function clearBusy() {
    for (const ctrl of busy.values()) {
      try { ctrl.abort(); } catch (_) {}
    }
    busy.clear();
    refreshPending = false;
  }
  function close() {
    if (!opened()) return;
    cancelRead();
    clearBusy();
    ++revision;
    page.hidden = true;
    page.classList.remove('show');
    syncOverlayOpenCls();
    clearTimeout(messageTimer);
    notice.hidden = true;
    grid.replaceChildren();
    lastGrid = '';
    rows = [];
    online = cached = false;
    lastError = '';
    const restoreEl = trigger;
    trigger = null;
    queueMicrotask(() => {
      if (!opened() && restoreEl?.isConnected && awake()) restoreEl.focus({ preventScroll: true });
    });
  }
  function setReady(value) {
    if (ready === value) return;
    ready = value;
    if (!ready) close();
    renderDock();
    refreshHomeThemes();
  }
  function apply(data) {
    if (data.enabled === false || !data.configured ||
        (data.connected && Array.isArray(data.entities) && !data.entities.length)) {
      setReady(false);
      return;
    }
    if (!Array.isArray(data.entities)) return;
    rows = data.entities;
    online = !!data.connected;
    cached = !!data.stale && rows.length > 0;
    lastError = typeof data.error === 'string' ? data.error : '';
  }
  async function read(force = false) {
    if (!enabled || !awake() || activeRead) return;
    const full = opened();
    if (full && busy.size) { refreshPending = true; return; }
    const controller = activeRead = new AbortController();
    const timer = setTimeout(() => controller.abort(), full ? 30000 : 5000);
    try {
      if (full) { refresh.disabled = true; render(); }
      const tail = full ? (force ? '?force=1' : '') : '?summary=1';
      const r = await fetch('/api/home/ha/status' + tail, {cache:'no-store', signal:controller.signal});
      const result = await r.json();
      if (activeRead !== controller || !enabled) return;
      if (!r.ok || !result?.ok) throw new Error();
      if (full) apply(result);
      else setReady(result.enabled === true && result.configured === true);
    } catch (_) {
      if (activeRead !== controller) return;
      if (full) { online = false; cached = rows.length > 0; lastError = ''; }
      else setReady(false);
    } finally {
      clearTimeout(timer);
      if (controller === activeRead) {
        activeRead = null;
        refresh.disabled = false;
        if (full) render();
      }
    }
  }
  function open() {
    if (!available() || !dockTiles.has('home_assistant') || opened() || !awake()) return;
    cancelRead();
    clearBusy();
    ++revision;
    filter = '全部';
    trigger = document.activeElement;
    page.hidden = false;
    page.classList.add('show');
    syncOverlayOpenCls();
    body.scrollTop = filters.scrollLeft = 0;
    render();
    back.focus({preventScroll:true});
    read(true);
  }
  async function command(e, op) {
    const id = e.entity_id;
    if (!available() || !opened() || !online || !e.controllable || e.unavailable || busy.has(id)) return;
    let action = 'toggle', temperature;
    if (op !== 'main') {
      if (e.domain !== 'climate' || !isOn(e)) return;
      const { lo, hi } = climateRange(e);
      action = 'set_temperature';
      temperature = Math.round((Number(e.attributes?.temperature) + Number(op)) * 10) / 10;
      if (!Number.isFinite(temperature) || temperature < lo || temperature > hi) return;
    } else if (e.domain === 'cover' && ['opening','closing'].includes(e.state)) {
      action = 'stop';
    } else if (e.domain === 'button') action = 'press';
    else if (momentary(e)) action = 'turn_on';
    else if (e.domain === 'water_heater') action = e.is_on ? 'turn_off' : 'turn_on';
    cancelRead();
    if (busy.size) refreshPending = true;
    const controller = new AbortController();
    busy.set(id, controller);
    const gen = epoch, view = revision;
    render();
    const timer = setTimeout(() => controller.abort(), 35000);
    try {
      const r = await fetch('/api/home/ha/call', {
        method: 'POST', headers: {'Content-Type':'application/json'}, signal:controller.signal,
        body: JSON.stringify({entity_id:id, action, temperature}),
      });
      const result = await r.json();
      if (gen !== epoch || view !== revision) return;
      if (!r.ok || !result?.ok) throw new Error(result?.error || '控制失败，请刷新后重试');
      if (result.status && !refreshPending) apply(result.status);
      else if (result.entity) rows = rows.map(row => row.entity_id === id ? result.entity : row);
      if (result.message && opened()) message(result.message);
    } catch (err) {
      if (gen === epoch && view === revision) {
        message(err.name === 'AbortError' ? '操作超时，正在核对状态' : err.message || '操作失败');
        refreshPending = true;
      }
    } finally {
      clearTimeout(timer);
      if (gen === epoch && busy.get(id) === controller) {
        busy.delete(id);
        if (revision !== view) refreshPending = true;
        render();
        if (!busy.size && refreshPending) {
          refreshPending = false;
          if (opened()) read(true);
        }
      }
    }
  }
  function syncFlag(next) {
    if (enabled === next) return;
    enabled = next;
    ++epoch;
    cancelRead();
    clearBusy();
    clearInterval(polling);
    if (enabled) {
      read();
      polling = setInterval(() => read(), 20000);
    } else setReady(false);
  }
  grid.addEventListener('click', event => {
    const t = event.target instanceof Element ? event.target : event.target?.parentElement;
    const b = t?.closest?.('button[data-command]');
    if (!b || b.disabled) return;
    const unit = b.closest('[data-unit]');
    const e = unit && rows.find(row => row.entity_id === unit.dataset.unit);
    if (e) command(e, b.dataset.command);
  });
  filters.addEventListener('click', event => {
    const t = event.target instanceof Element ? event.target : event.target?.parentElement;
    const button = t?.closest?.('button[data-filter]');
    if (!button) return;
    filter = button.dataset.filter;
    body.scrollTop = 0;
    render();
    filters.querySelector('[aria-pressed="true"]')?.focus({preventScroll:true});
  });
  back.onclick = close;
  refresh.onclick = () => read(true);
  window.addEventListener('keydown', event => {
    if (!opened()) return;
    if (['Escape','Backspace','BrowserBack'].includes(event.key)) {
      event.preventDefault();
      event.stopImmediatePropagation();
      close();
    } else if (event.key === 'Tab') {
      const buttons = page.querySelectorAll('button:not(:disabled)');
      const last = buttons[buttons.length-1];
      if (!page.contains(event.target) || (event.shiftKey ? event.target === back : event.target === last)) {
        event.preventDefault();
        (event.shiftKey ? last : back).focus();
      }
    }
  }, true);
  let wasAwake = awake();
  function visibility() {
    const now = awake();
    const changed = now !== wasAwake;
    wasAwake = now;
    if (!now || document.body.classList.contains('ringing')) close();
    if (!now) cancelRead();
    else if (changed) read();
  }
  document.addEventListener('visibilitychange', visibility);
  new MutationObserver(visibility).observe(document.body, {attributes:true, attributeFilter:['class']});
  window.__tsHaPanel = { available, open, close, refresh: () => read(true) };
  window.addEventListener('ts:plugins', event => syncFlag(event.detail?.home_assistant === true));
  syncFlag(window.__tsPluginFlags?.home_assistant === true);
})();
