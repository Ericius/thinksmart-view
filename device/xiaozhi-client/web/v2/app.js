// The kiosk's base page (127.0.0.1:8090). It renders what the voice client streams on /events and sends the buttons back.
// 2026-11-25 (Claude, the user's decision): 小麦 has no page of its own any more. Waking it shows the capsule and its
// cards over whatever is on screen (home_overlay.js reads #messages and the events from here); this page keeps the settings
// (with the conversation as one of its sections), the model sheet, Wi-Fi, the ringing alarm, toasts and the volume bar, and
// a base screen for when the home page cannot be reached.
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const pad = n => String(n).padStart(2, '0');
const WEEK = '日一二三四五六';
const ui = {
  status: { state: 'idle', connected: false, uploading: false },
  models: { current: null, options: [] },
  thread: { entry: null, messages: [] },
  ptt: false,
  alarms: { synced: true, items: [], missed: [], ringing: null, volume: 70, tone: 'coffee', tones: {} },
  bluetooth: null,
  airplay: null,
};

const SUGGEST = [
  ['今天天气怎么样？', 'ms', '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6L6 6M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4L6 18M18 6l1.4-1.4"/>'],
  ['放首周杰伦的歌', 'mu', '<path d="M9 18V6l11-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/>'],
  ['开始专注 25 分钟', 'fo', '<circle cx="12" cy="13.5" r="7"/><path d="M12 10v3.5l2.5 1.5M9.5 3h5"/>'],
  ['服务器状态都正常吗', 'sv', '<rect x="4" y="4" width="16" height="7" rx="2"/><rect x="4" y="13" width="16" height="7" rx="2"/><path d="M8 7.5h.01M8 16.5h.01"/>'],
];

/* ---- clock ---- */
let _xzClockMin = -1;
function tick() {
  const now = new Date();
  _xzClockMin = Math.floor(now.getTime() / 60000);
  const hm = pad(now.getHours()) + ':' + pad(now.getMinutes());
  for (const id of ['setClock', 'bigTime', 'ringTime']) if ($(id) && $(id).textContent !== hm) $(id).textContent = hm;
  const day = `${now.getMonth() + 1}月${now.getDate()}日 星期${WEEK[now.getDay()]}`;
  if ($('bigDate').textContent !== day) $('bigDate').textContent = day;
}

/* ---- sound level for the capsule's wave ---- */
// The mic level (RMS) in decibels, so a quiet voice visibly moves the wave. Measured on the device
// (2026-11-01, 9 listening turns): room noise -74..-80 dBFS with rare blips to -62, normal speech -60..-42 dBFS.
// Noise stays 0, a quiet voice (-55) reaches ~30%, a normal one (-45) ~58%, a loud one (-30) 100%.
const MIC_FLOOR = -66, MIC_FULL = -30;   // dBFS
const micLevel = rms => Math.min(1, Math.max(0, (20 * Math.log10(rms + 1e-6) - MIC_FLOOR) / (MIC_FULL - MIC_FLOOR)));

/* ---- status ---- */
function modelName() {
  const cur = ui.models.current;
  return cur ? cur.label : '模型';
}
const shownState = () => (ui.ptt ? 'listening' : ui.status.state);
// the capsule and its notices (home_overlay.js) read the same data
window.__tsUi = ui;
const uiChanged = () => { try { window.dispatchEvent(new CustomEvent('ts-ui-data')); } catch (e) { /* no overlay */ } };

const SAY = { idle: '说话', connecting: '正在连接', listening: '在听', thinking: '在想', speaking: '插一句' };
function renderStatus() {
  const shown = shownState(), micOff = ui.status.mic === false;
  document.body.dataset.state = shown;
  $('sayText').textContent = ui.ptt ? '松开发送' : micOff && shown === 'idle' ? '麦克风已关' : SAY[shown] || '说话';
  $('btnMic').classList.toggle('live', shown === 'listening');
  $('btnMic').classList.toggle('off', micOff);
  renderPending();
  settingsView?.renderStatusControls();
  uiChanged();
}

/* ---- models ---- */
const logoSrc = m => (m && m.logo ? `/static/logos/${m.logo}.svg` : '');

function renderModels() {
  const cur = ui.models.current;
  $('pillLogo').src = logoSrc(cur);
  $('pillLabel').textContent = cur ? cur.label : '选择模型';
  $('pillModel').textContent = cur ? (cur.model || cur.company || '') : '';
  if ($('setModelName')) $('setModelName').textContent = cur ? cur.label : '选择模型';
  const grid = $('grid');
  grid.textContent = '';
  for (const m of ui.models.options) {
    const on = cur && cur.entry === m.entry;
    const b = document.createElement('button');
    b.className = 'card' + (on ? ' on' : '');
    b.innerHTML = `<img class="tile" src="${esc(logoSrc(m))}" alt="">` + (on ? '<span class="badge">使用中</span>' : '') +
      `<span><b>${esc(m.label)}</b><small>${esc(m.model || '')}</small><small class="co">${esc(m.company || '')}</small></span>`;
    b.addEventListener('click', () => switchModel(m));
    grid.appendChild(b);
  }
  renderHead();
}

function syncSheetOpenClass() {
  document.body.classList.toggle('sheet-open', !!($('wifi')?.classList.contains('on') || $('sheet')?.classList.contains('on')));
}

function openSheet(on) {
  $('sheet').classList.toggle('on', on);
  syncSheetOpenClass();
}

// The page switches at once and the hub catches up; if it fails, back to what the client last said.
// While a switch is on its way, the client's events about the old model don't flip the page back.
const server = { models: null, thread: null };
const seenThreads = {};   // entry -> the client's messages for that model, shown at once when switching to it
let switching = null;

async function switchModel(m) {
  openSheet(false);
  if (ui.models.current && ui.models.current.entry === m.entry) return;
  switching = m.entry;
  ui.models = Object.assign({}, ui.models, { current: m });
  ui.thread = { entry: m.entry, messages: seenThreads[m.entry] || [] };
  renderModels(); renderThread(); renderStatus();
  let error = null;
  try {
    const r = await (await fetch('/api/model', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                 body: JSON.stringify({ kind: m.kind, vendor: m.vendor, entry: m.entry }) })).json();
    if (r.ok === false) error = r.error || '切换失败';
  } catch (e) {
    error = '切换失败：客户端没有响应';
  }
  if (switching !== m.entry) return;   // another switch since
  switching = null;
  if (error) {
    if (server.models) ui.models = server.models;
    if (server.thread) ui.thread = server.thread;
    renderModels(); renderThread(); renderStatus();
  }
  toast(error || `已切换到 ${m.label}`, error ? 'error' : '');
}

/* ---- orientation-aware sheet touch scroll & smart range sliders ---- */
function sheetPoint(cx, cy) {
  const root = document.documentElement;
  if (!root.classList.contains('ts-portrait')) return { x: cx, y: cy };
  if (root.classList.contains('ts-rot270')) return { x: window.innerHeight - cy, y: cx };
  return { x: cy, y: window.innerWidth - cx };
}
function sliderValueFromEvent(el, e) {
  const r = el.getBoundingClientRect(), padPx = Number(el.dataset.pad) || 24;
  const min = el.min !== '' ? Number(el.min) : 0, max = el.max !== '' ? Number(el.max) : 100;
  const root = document.documentElement;
  let f = 0;
  if (root.classList.contains('ts-portrait') && r.height > r.width) {
    const raw = root.classList.contains('ts-rot270') ? (r.bottom - e.clientY - padPx) : (e.clientY - r.top - padPx);
    f = raw / Math.max(1, r.height - padPx * 2);
  } else {
    f = (e.clientX - r.left - padPx) / Math.max(1, r.width - padPx * 2);
  }
  return Math.round(min + Math.max(0, Math.min(1, f)) * (max - min));
}
// the filled part ends at the middle of the handle (28 px wide)
function setBarPos(el, v) {
  const min = el.min !== '' ? Number(el.min) : 0, max = el.max !== '' ? Number(el.max) : 100;
  const ratio = max > min ? Math.max(0, Math.min(1, ((v != null ? v : min) - min) / (max - min))) : 0;
  el.style.setProperty('--pos', `calc(14px + (100% - 28px) * ${ratio})`);
}

const elTarget = e => { const t = e && e.target; return t && t.nodeType === 3 ? t.parentElement : t; };
let sheetPs = null, sheetPsRaf = 0, sheetMomRaf = 0, sheetClickBlockUntil = 0, activeSliderDrag = false, touchLockOn = false;
function _onActiveTouchMove(e) {
  const t = elTarget(e);
  if (!e.cancelable || !t || !t.closest || !(t.closest('.sheet.on') || t.closest('.app'))) return;
  if (activeSliderDrag || (sheetPs && sheetPs.active)) e.preventDefault();
}
function setTouchMoveLock(on) {
  const next = !!on;
  if (next === touchLockOn) return;
  touchLockOn = next;
  if (next) addEventListener('touchmove', _onActiveTouchMove, { capture: true, passive: false });
  else removeEventListener('touchmove', _onActiveTouchMove, true);
}
function stopSheetScroll(clearActive = true) {
  if (sheetPsRaf) { cancelAnimationFrame(sheetPsRaf); sheetPsRaf = 0; }
  if (sheetMomRaf) { cancelAnimationFrame(sheetMomRaf); sheetMomRaf = 0; }
  if (clearActive) {
    sheetPs = null;
    if (!activeSliderDrag) setTouchMoveLock(false);
  }
}
function findSheetScroller(t) {
  for (let n = (t && t.nodeType === 3 ? t.parentElement : t); n && n.nodeType === 1; n = n.parentElement) {
    if ((n.classList && (n.classList.contains('sheet') || n.classList.contains('app'))) || n.id === 'tsVoiceCard') break;
    const cs = getComputedStyle(n);
    if ((cs.overflowY === 'auto' || cs.overflowY === 'scroll') && n.scrollHeight > n.clientHeight + 2) return n;
  }
  return null;
}
(function initSheetTouchScroll() {
  const flush = p => {
    if (!p || !p.active || p.goal == null) return;
    p.el.scrollTop = p.goal;
    if (p.el.scrollLeft) p.el.scrollLeft = 0;
    p.goal = null;
  };
  addEventListener('pointerdown', e => {
    stopSheetScroll(true);
    sheetClickBlockUntil = 0;
    if (e.button != null && e.button > 0) return;
    const t = elTarget(e);
    if (!t || !t.closest || t.closest('.tskb-dock')) return;
    const sh = t.closest('.sheet.on') || (document.documentElement.classList.contains('ts-portrait') && (t.closest('.app') || t.closest('#tsVoiceCard.show')));
    if (!sh || t.closest('input[type="text"], input[type="url"], input[type="password"], input[type="search"], input[type="range"], .bar, textarea, input[data-rc-range]')) return;
    const sc = findSheetScroller(t);
    if (!sc) return;
    const pt = sheetPoint(e.clientX, e.clientY);
    sheetPs = { el: sc, id: e.pointerId, x0: pt.x, y0: pt.y, ly: pt.y, lt: performance.now(), st0: sc.scrollTop, active: false, v: 0, goal: null };
  }, true);
  addEventListener('pointermove', e => {
    if (activeSliderDrag) { stopSheetScroll(true); return; }
    const p = sheetPs;
    if (!p || e.pointerId !== p.id) return;
    const pt = sheetPoint(e.clientX, e.clientY);
    const dx = pt.x - p.x0, dy = pt.y - p.y0;
    if (!p.active) {
      if (Math.max(Math.abs(dx), Math.abs(dy)) < 8) return;
      if (Math.abs(dy) < Math.abs(dx) * 0.9) { sheetPs = null; return; }
      p.active = true;
      setTouchMoveLock(true);
      p.el.style.scrollBehavior = 'auto';
      p.x0 = pt.x; p.y0 = pt.y; p.ly = pt.y; p.lt = performance.now(); p.st0 = p.el.scrollTop;
      return;
    }
    p.goal = p.st0 - (pt.y - p.y0);
    if (!sheetPsRaf) sheetPsRaf = requestAnimationFrame(() => { sheetPsRaf = 0; if (sheetPs === p) flush(p); });
    const now = performance.now(), dt = now - p.lt;
    if (dt > 0) {
      const v = (pt.y - p.ly) / dt;
      p.v = dt > 80 ? v : p.v * 0.4 + v * 0.6;
    }
    p.ly = pt.y; p.lt = now;
    if (e.cancelable) e.preventDefault();
  }, { capture: true, passive: false });
  function endSheetScroll(e, cancelled) {
    const p = sheetPs;
    if (!p || e.pointerId !== p.id) return;
    sheetPs = null;
    if (!activeSliderDrag) setTouchMoveLock(false);
    if (sheetPsRaf) { cancelAnimationFrame(sheetPsRaf); sheetPsRaf = 0; }
    if (!p.active) return;
    flush(p);
    sheetClickBlockUntil = performance.now() + 360;
    if (cancelled || performance.now() - p.lt > 90) return;
    let v = Math.max(-4, Math.min(4, p.v || 0));
    if (Math.abs(v) < 0.3) return;
    const el = p.el;
    let last = performance.now();
    const step = now => {
      const dt = Math.min(34, now - last); last = now;
      v *= Math.pow(0.935, dt / 16);
      el.scrollTop -= v * dt;
      sheetMomRaf = Math.abs(v) > 0.04 ? requestAnimationFrame(step) : 0;
    };
    sheetMomRaf = requestAnimationFrame(step);
  }
  addEventListener('pointerup', e => endSheetScroll(e, false), true);
  addEventListener('pointercancel', e => endSheetScroll(e, true), true);
  addEventListener('click', e => {
    if (sheetClickBlockUntil && performance.now() < sheetClickBlockUntil) {
      e.stopPropagation();
      e.preventDefault();
    }
    sheetClickBlockUntil = 0;
  }, true);
})();

function bindSmartSlider(el, onScrub, onCommit) {
  if (!el) return;
  let st = null;
  function detach() {
    removeEventListener('pointermove', onMove, true);
    removeEventListener('pointerup', onUp, true);
    removeEventListener('pointercancel', onCancel, true);
    removeEventListener('blur', abortDrag);
    el.removeEventListener('lostpointercapture', onCancel);
  }
  function abortDrag() {
    if (!st) return;
    const cur = st;
    st = null;
    detach();
    activeSliderDrag = false;
    setTouchMoveLock(false);
    try { el.releasePointerCapture(cur.id); } catch (err) {}
    if (cur.mode === 'drag') onCommit(cur.val);
  }
  function onMove(e) {
    if (!st || e.pointerId !== st.id) return;
    if (!el.isConnected || el.disabled) { abortDrag(); return; }
    if (e.cancelable) e.preventDefault();
    if (st.sc && st.sc.scrollTop !== st.scTop) st.sc.scrollTop = st.scTop;
    const next = sliderValueFromEvent(el, e);
    if (next !== st.val) {
      st.val = next;
      onScrub(next);
    }
  }
  function finish(e, cancelled) {
    if (!st || e.pointerId !== st.id) return;
    const cur = st;
    st = null;
    detach();
    activeSliderDrag = false;
    setTouchMoveLock(false);
    try { el.releasePointerCapture(e.pointerId); } catch (err) {}
    const finalVal = (cancelled || !el.isConnected || el.disabled) ? cur.val : sliderValueFromEvent(el, e);
    if (finalVal !== cur.val) onScrub(finalVal);
    onCommit(finalVal);
  }
  function onUp(e) { finish(e, false); }
  function onCancel(e) { finish(e, true); }
  el.addEventListener('mousedown', e => { if (e.button === 0) e.preventDefault(); });
  el.addEventListener('pointerdown', e => {
    if (st || e.isPrimary === false || (e.button != null && e.button > 0) || el.disabled) return;
    if (e.cancelable) e.preventDefault();
    detach();
    stopSheetScroll(true);
    activeSliderDrag = true;
    setTouchMoveLock(true);
    const sc = findSheetScroller(el);
    const initVal = sliderValueFromEvent(el, e);
    st = { id: e.pointerId, mode: 'drag', val: initVal, sc, scTop: sc ? sc.scrollTop : 0 };
    try { el.setPointerCapture(e.pointerId); } catch (err) { /* fallback without capture */ }
    onScrub(initVal);
    addEventListener('pointermove', onMove, { capture: true, passive: false });
    addEventListener('pointerup', onUp, true);
    addEventListener('pointercancel', onCancel, true);
    addEventListener('blur', abortDrag);
    el.addEventListener('lostpointercapture', onCancel);
  });
}

// The conversation feeds the voice overlay even while Settings is unmounted.
// Keep that node alive and move it into the sheet only for the duration of a visit.
let settingsView = null, settingsLoad = null, settingsSection = true, settingsReleaseTimer = 0;
let setSection = 'display', screenRevision = 0, dispPollTimer = 0, shellSeq = 0;
const dispState = { loaded: false, auto: false, level: 100, lux: null, sensor_ok: false, dimmed: false };
const settingsOpen = () => $('settings').classList.contains('on') || $('wifi').classList.contains('on');
function releaseSettingsLater() {
  clearTimeout(settingsReleaseTimer);
  if (settingsOpen() || !settingsView) return;
  settingsReleaseTimer = setTimeout(() => {
    if (!settingsView || settingsOpen()) return;
    if (settingsView.busy()) return releaseSettingsLater();
    settingsView.dispose();
    settingsView = null;
  }, 10 * 60 * 1000);
}
const sheetLife = new MutationObserver(releaseSettingsLater);
for (const id of ['settings', 'wifi']) sheetLife.observe($(id), { attributes: true, attributeFilter: ['class'] });

function openSettingsSheet(section = true) {
  clearTimeout(settingsReleaseTimer);
  if (settingsView) return settingsView.open(section);
  settingsSection = section;
  if (settingsLoad) return;
  const undo = [], abort = new AbortController();
  const clean = fn => undo.push(fn);
  function listen(target, type, fn, options) {
    target.addEventListener(type, fn, options);
    clean(() => target.removeEventListener(type, fn, options));
  }
  function dispose() {
    abort.abort();
    while (undo.length) {
      try { undo.pop()(); } catch (err) { console.error(err); }
    }
    $('chatHome').appendChild($('chatSection'));
    for (const id of ['wifi', 'settings']) {
      $(id).classList.remove('on');
      $(id).textContent = '';
    }
  }
  const ticket = settingsLoad = { dispose };
  function script(name) {
    return new Promise((resolve, reject) => {
      const tag = document.createElement('script');
      function finish(ok) {
        const mount = tag.mountSettings;
        delete tag.mountSettings;
        tag.onload = tag.onerror = null;
        tag.remove();
        if (ok && typeof mount === 'function') resolve(mount);
        else reject(new Error('无法加载 ' + name));
      }
      tag.src = '/static/v2/' + name;
      tag.onload = () => finish(true);
      tag.onerror = () => finish(false);
      clean(() => { if (tag.onload) finish(false); });
      document.head.appendChild(tag);
    });
  }
  const deadline = setTimeout(() => abort.abort(), 12000);
  const markup = fetch('/static/v2/settings.html', { signal: abort.signal }).then(r => {
    if (!r.ok) throw new Error('设置页面读取失败');
    return r.text();
  });
  const timeout = new Promise((_, reject) => abort.signal.addEventListener('abort', () => reject(new Error('设置加载超时')), { once: true }));
  Promise.race([Promise.all([markup, script('settings_base.js'), script('settings.js')]), timeout]).then(([html, base, advanced]) => {
    if (settingsLoad !== ticket) return;
    const tpl = document.createElement('template');
    tpl.innerHTML = html;
    for (const id of ['settings', 'wifi']) $(id).append(...tpl.content.querySelector('#' + id).childNodes);
    $('chatSlot').replaceWith($('chatSection'));
    const view = base(listen, clean);
    const saving = advanced(listen, clean);
    settingsView = { ...view, dispose, busy: () => view.busy() || saving() };
    applySettingsPluginVisibility(window.__tsPlugins);
    settingsView.open(settingsSection);
    settingsLoad = null;
  }).catch(err => {
    if (settingsLoad !== ticket) return;
    settingsLoad = settingsView = null;
    dispose();
    console.error(err);
    toast('设置加载失败，请重试', 'error');
  }).finally(() => clearTimeout(deadline));
}
function closeBaseSheets() {
  if (settingsLoad) { settingsLoad.dispose(); settingsLoad = null; }
  if (settingsView) return settingsView.close();
  cancelMicHold();
  stopSheetScroll(true);
  blurSheetInput();
  openSheet(false);
}
function pollDisplayState() { return settingsView?.pollDisplayState(); }
function refreshBrightness() { settingsView?.refreshBrightness(); }

const isSaverOrBlank = () => ui.status.screen_phase === 'saver' || ui.status.screen_phase === 'blank';
async function postJson(path, body) {
  try {
    const r = await (await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                         body: JSON.stringify(body || {}) })).json();
    if (r.ok === false) toast(r.error || '没保存上', 'error');
    return r;
  } catch (e) {
    toast('没保存上：客户端没有响应', 'error');
    return { ok: false };
  }
}
function dayText(t) {
  const d = new Date(t * 1000), today = new Date();
  today.setHours(0, 0, 0, 0);
  const days = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()) - today) / 86400000);
  return { '-1': '昨天', 0: '今天', 1: '明天', 2: '后天' }[days] || `${d.getMonth() + 1}月${d.getDate()}日 星期${WEEK[d.getDay()]}`;
}
let holdTimer = null, pttSeq = 0, pttCurSeq = 0, pttCurPid = '';
function cancelMicHold() {
  if (holdTimer) { clearTimeout(holdTimer); holdTimer = null; }
  if (ui.ptt) { const s = pttCurSeq, pid = pttCurPid; pttCurPid = ''; pttEnd(); post('/api/ptt/stop', { seq: s, press_id: pid }); }
}
function renderAlarms() {
  const a = ui.alarms;
  if (a.ringing) cancelMicHold();
  document.body.classList.toggle('ringing', !!a.ringing);
  renderRing();
  uiChanged();
}
function showWakeLabel(label) {
  if (!label || label === ui.wakeLabel) return;
  ui.wakeLabel = label;
  $('chatEmpty').querySelector('p').textContent = `喊「${label}」，或者试试这样问`;
  if (ui.alarms?.ringing) renderRing();
  window.dispatchEvent(new CustomEvent('ts-wake-label'));
}
function renderRing() {
  const r = ui.alarms.ringing;
  if (!r) return;
  const items = r.items || [];
  // 吃药提醒：说清楚是谁的什么药，「吃过了」一下就停铃又打勾，不用再去翻页面
  const isMed = v => String(v.label || '').startsWith('吃药提醒 · '), med = items.some(isMed);
  $('ringKind').textContent = [...new Set(items.map(v => isMed(v) ? '吃药提醒' : v.type))].join('、') || '闹钟';
  const names = items.map(v => isMed(v) ? v.label.slice(7) : v.label).filter(Boolean);
  const len = names.join('').length, rows = med || names.length > 1 && len > 20;   // 几种药、几条长名字一起到点：一条一行，不会看串
  $('ringLabel').textContent = (names.length > 8 ? [...names.slice(0, 7), `还有 ${names.length - 7} 条`] : names).join(rows ? '\n' : '、');
  $('ringLabel').classList.toggle('many', rows && (names.length > 2 || len > 44));
  $('ring').classList.toggle('full', rows && (names.length > 4 || len > 80));   // 横屏放不下时先收起铃铛，按钮永远留在屏幕里
  $('ringNote').textContent = (r.notes || []).join('；');
  $('ringTaken').style.display = med ? '' : 'none';
  $('ringStop').classList.toggle('sub', med);
  $('ringSnooze').textContent = med || items.some(v => v.kind !== 'alarm') ? '10 分钟后再响' : '再睡 10 分钟';
  const label = ui.wakeLabel;
  $('ringHint').textContent = !label ? '也可以喊唤醒词停下'
    : med ? `也可以说「${label}，药吃过了」` : `也可以喊「${label}」停下`;
}
$('ringStop').addEventListener('click', () => post('/api/alarms/stop'));
$('ringTaken').addEventListener('click', () => {
  const b = $('ringTaken');
  if (b.disabled) return;
  b.disabled = true;
  postJson('/api/alarms/taken').then(r => { if (r.ok) toast(`已打勾：${(r.punched || []).join('、')}`); }).finally(() => { b.disabled = false; });
});
$('ringSnooze').addEventListener('click', () => {
  postJson('/api/alarms/snooze').then(r => { if (r.ok) toast('好的，10 分钟后再叫你'); });   // postJson shows the error
});

window.__tsOpenSettings = openSettingsSheet;
$('baseDock').addEventListener('click', e => {
  const t = elTarget(e), b = t && t.closest && t.closest('button');
  if (!b) return;
  if (b.dataset.go === 'home') { if (typeof window.__tsGoHome === 'function') window.__tsGoHome(); else location.reload(); }
  else if (b.dataset.go === 'settings') openSettingsSheet(true);
  else if (b.dataset.go === 'wake') post('/api/wake');
  else if (typeof window.__tsOpenSub === 'function') window.__tsOpenSub(`http://127.0.0.1:${b.dataset.go}/`);
});
function blurSheetInput() {
  const ae = document.activeElement;
  if (ae && ae.closest && ae.closest('#settings, #wifi, #sheet') && typeof ae.blur === 'function') ae.blur();
  window.ThinkSmartKeyboard?.hide?.();
}
window.__tsCloseBaseSheets = closeBaseSheets;
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape' || document.body.classList.contains('ringing')) return;
  if (settingsLoad) { closeBaseSheets(); e.preventDefault(); return; }
  if ($('sheet').classList.contains('on')) {
    openSheet(false);
    e.preventDefault();
  } else if ($('wifi').classList.contains('on')) {
    settingsView?.backWifi();
    e.preventDefault();
  } else if ($('settings').classList.contains('on')) {
    $('settingsClose').click();
    e.preventDefault();
  }
});

/* ---- 设置 → 对话: the current model's conversation ---- */
function entryModel(entry) {
  return ui.models.options.find(o => o.entry === entry) || ui.models.current;
}

function renderHead() {
  const n = ui.thread.messages.length;
  $('headMeta').textContent = n ? `${n} 条` : '';
  $('chatEmpty').hidden = n > 0 || !!$('pending');
}

function fmtTime(t) {
  const d = new Date(t * 1000);
  return pad(d.getHours()) + ':' + pad(d.getMinutes());
}

// A reply grows sentence by sentence; attach optional native rich media card container (.msg-rich)
function fillMsg(el, m) {
  const txt = m.text || '';
  const ts = fmtTime(m.time);
  const root = el.roleRoot || (el.roleRoot = (m.role === 'bot' ? el.querySelector('.body-txt') : el));
  if (!el._txtNode) {
    root.textContent = '';
    el._txtNode = document.createTextNode(txt);
    root.appendChild(el._txtNode);
    el._cutEl = null;
    if (m.interrupted) {
      el._cutEl = document.createElement('span');
      el._cutEl.className = 'cut';
      el._cutEl.textContent = '已打断';
      root.appendChild(el._cutEl);
    }
    el._tsEl = document.createElement('span');
    el._tsEl.className = 'ts';
    el._tsEl.textContent = ts;
    root.appendChild(el._tsEl);
  } else {
    if (el._txtNode.nodeValue !== txt) el._txtNode.nodeValue = txt;
    if (m.interrupted && !el._cutEl) {
      el._cutEl = document.createElement('span');
      el._cutEl.className = 'cut';
      el._cutEl.textContent = '已打断';
      root.insertBefore(el._cutEl, el._tsEl);
    } else if (!m.interrupted && el._cutEl) {
      el._cutEl.remove();
      el._cutEl = null;
    }
    if (el._tsEl && el._tsEl.textContent !== ts) el._tsEl.textContent = ts;
  }
  if (m.role === 'bot') {
    const rc = el._rcEl || (el._rcEl = el.querySelector('.msg-rich'));
    if (rc && typeof window.__tsDecorateBotMsg === 'function') window.__tsDecorateBotMsg(rc, m);
  }
}

let msgElById = new Map();
function msgEl(m) {
  const el = document.createElement('div');
  el.className = 'msg ' + m.role;
  el.dataset.id = m.id;
  if (m.role === 'bot') {
    el.innerHTML = `<img class="tile" src="${esc(logoSrc(entryModel(m.entry)))}" alt=""><div class="body"><div class="body-txt"></div><div class="msg-rich"></div></div>`;
  }
  fillMsg(el, m);
  if (m.id != null) msgElById.set(String(m.id), el);
  return el;
}

const chatOn = () => setSection === 'chat' && $('settings').classList.contains('on');
// force: the section was just opened. Otherwise only when the end is in view: reading older messages isn't pulled away.
function scrollDown(force) {
  const box = $('messages');
  if (force || (chatOn() && box.scrollHeight - box.scrollTop - box.clientHeight < 260)) box.scrollTop = box.scrollHeight;
}
const dayKey = t => { const d = new Date(t * 1000); return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`; };
function dayEl(t) {
  const el = document.createElement('div');
  el.className = 'day';
  el.dataset.t = t;
  el.textContent = dayText(t);
  return el;
}
// 这一页一开就是好几天：昨天写上的「今天」要改成「昨天」。新的一天有话时、打开「对话」时重写一遍
function refreshDays() {
  for (const el of $('messages').querySelectorAll('.day')) el.textContent = dayText(+el.dataset.t);
}

let liveMsgEl = null;
function renderThread() {
  const box = $('messages');
  liveMsgEl = null;
  msgElById.clear();
  box.textContent = '';
  let day = '';
  for (const m of ui.thread.messages) {
    if (m.time && dayKey(m.time) !== day) { day = dayKey(m.time); box.appendChild(dayEl(m.time)); }
    box.appendChild(msgEl(m));
  }
  markLive();
  renderPending();
  renderHead();
  scrollDown(true);
}

function upsertMessage(m) {
  if (m.entry !== ui.thread.entry) return;
  const i = ui.thread.messages.findIndex(x => x.id === m.id);
  // a rich card belongs to the answer its tool was called for: the tool of this turn, kept while the answer grows
  if (m.role === 'user' && i < 0) ui.lastTool = null;
  if (m.role === 'bot') {
    const had = i >= 0 ? ui.thread.messages[i]._tool : null;
    if (had) m._tool = had;
    else if (ui.lastTool && Math.abs((m.time || (Date.now() / 1000)) - (ui.lastTool.time || 0)) < 35) m._tool = ui.lastTool;
  }
  const box = $('messages');
  if (i >= 0) {
    ui.thread.messages[i] = m;
    let el = m.id != null ? msgElById.get(String(m.id)) : null;
    if (!el || !el.isConnected) el = box.querySelector(`[data-id="${m.id}"]`);
    if (el) {
      if (m.id != null) msgElById.set(String(m.id), el);
      fillMsg(el, m);
    }
  } else {
    const last = ui.thread.messages[ui.thread.messages.length - 1];
    if (m.time && (!last || !last.time || dayKey(last.time) !== dayKey(m.time))) { refreshDays(); box.insertBefore(dayEl(m.time), $('pending')); }
    ui.thread.messages.push(m);
    const end = chatOn() && (box.scrollHeight - box.scrollTop - box.clientHeight < 260);
    box.insertBefore(msgEl(m), $('pending'));
    while (ui.thread.messages.length > 200) {
      const old = ui.thread.messages.shift();
      if (old && old.id != null) {
        const key = String(old.id);
        const oldEl = msgElById.get(key) || box.querySelector(`[data-id="${old.id}"]`);
        if (oldEl) {
          if (liveMsgEl === oldEl) liveMsgEl = null;
          oldEl.remove();
        }
        msgElById.delete(key);
      }
      while (
        box.firstElementChild &&
        box.firstElementChild.classList.contains('day') &&
        (!box.firstElementChild.nextElementSibling ||
         box.firstElementChild.nextElementSibling.classList.contains('day') ||
         box.firstElementChild.nextElementSibling.id === 'pending')
      ) {
        box.firstElementChild.remove();
      }
    }
    if (end) box.scrollTop = box.scrollHeight;
  }
  markLive();
  renderHead();
  scrollDown();
  try { window.dispatchEvent(new CustomEvent('ts-voice-msg', { detail: m })); } catch (e) {}
}

function markLive() {
  // the reply being spoken right now: its logo gets a ring
  const box = $('messages');
  if (liveMsgEl && liveMsgEl.isConnected) liveMsgEl.classList.remove('live');
  liveMsgEl = null;
  const last = ui.thread.messages[ui.thread.messages.length - 1];
  if (ui.status.state === 'speaking' && last && last.role === 'bot') {
    let el = last.id != null ? msgElById.get(String(last.id)) : null;
    if (!el || !el.isConnected) el = box.querySelector(`[data-id="${last.id}"]`);
    if (el) { el.classList.add('live'); liveMsgEl = el; }
  }
}

// Placeholder at the end of the conversation while the user talks or the model thinks
function renderPending() {
  const shown = shownState();
  // recognising: the user stopped and the hub is turning it into text (it can take a few seconds)
  const kind = ui.status.recognising && !ui.ptt ? 'user recog' : shown === 'listening' ? (ui.ptt ? 'user ptt' : 'user') :
    shown === 'thinking' ? 'bot' : '';
  let el = $('pending');
  if (el && el.dataset.kind === kind) return;
  if (el) el.remove();
  if (!kind) return;
  el = document.createElement('div');
  el.id = 'pending';
  el.dataset.kind = kind;
  el.className = 'msg pending ' + kind;
  if (kind.startsWith('user')) {
    el.innerHTML = `<span class="wave">${'<b></b>'.repeat(5)}</span>${kind === 'user recog' ? '正在识别…' : ui.ptt ? '说完松开' : '正在听…'}`;
  } else {
    el.innerHTML = `<img class="tile" src="${esc(logoSrc(entryModel(ui.thread.entry)))}" alt="">` +
      `<div class="body"><span class="dots"><i></i><i></i><i></i></span><span class="label">正在思考</span></div>`;
  }
  const box = $('messages'), end = chatOn() && (box.scrollHeight - box.scrollTop - box.clientHeight < 260);
  box.appendChild(el);
  if (end) box.scrollTop = box.scrollHeight;
  renderHead();
}

/* ---- overlays ---- */
function toast(text, kind) { tsBubble(text, { kind }); }      // kind：'error'、'info'，不写就按文字认

let hudTimer = null;
function showVolume(v) {
  $('hudFill').style.transform = `scaleX(${Math.max(0, Math.min(100, v)) / 100})`;
  $('hudNum').textContent = v;
  $('hud').classList.add('on');
  clearTimeout(hudTimer);
  hudTimer = setTimeout(() => $('hud').classList.remove('on'), 1600);
}

/* ---- events from the client ---- */
const recentBotTools = new Map();
function saveBotTools(msgs) {
  if (!Array.isArray(msgs)) return;
  for (const m of msgs) {
    if (m && m.role === 'bot' && m._tool && m.text) {
      const k = `${m.entry || ''}\n${m.text}`;
      recentBotTools.delete(k);
      recentBotTools.set(k, m._tool);
      while (recentBotTools.size > 32) recentBotTools.delete(recentBotTools.keys().next().value);
    }
  }
}
function restoreBotTools(msgs) {
  if (!Array.isArray(msgs)) return;
  for (const m of msgs) {
    if (m && m.role === 'bot' && !m._tool && m.text) {
      const t = recentBotTools.get(`${m.entry || ''}\n${m.text}`);
      if (t) m._tool = t;
    }
  }
}
const handlers = {
  muse_card() {
    window.dispatchEvent(new CustomEvent('ts-muse-card'));
  },
  snapshot(s) {
    if (ui.build && s.build && s.build !== ui.build) return location.reload();   // client restarted (deployed)
    ui.build = s.build;
    showWakeLabel(s.wake_label);
    pttEnd();
    saveBotTools(ui.thread.messages);
    restoreBotTools(s.thread && s.thread.messages);
    ui.status = s.status; ui.models = server.models = s.models; ui.thread = server.thread = s.thread;
    switching = null;
    for (const k in seenThreads) delete seenThreads[k];
    seenThreads[s.thread.entry] = s.thread.messages;
    if (s.update) { ui.version = s.version; ui.update = s.update; }
    if (s.alarms) ui.alarms = s.alarms;
    if (s.bluetooth) ui.bluetooth = s.bluetooth;
    if (s.airplay) ui.airplay = s.airplay;
    if (s.display) handlers.display(s.display);
    renderModels(); renderThread(); renderStatus(); renderAlarms(); settingsView?.renderBluetooth(); settingsView?.renderAirplay();
    if (s.status && s.status.screen_phase) {   // 'awake' too: the event that ended the screensaver may have been missed while reconnecting
      handlers.screen({
        phase: s.status.screen_phase,
        night: !!s.status.screen_night,
        style: s.status.screen_style || s.status.screensaver?.style,
        preview: !!s.status.screen_preview,
        reason: 'snapshot',
      });
    }
  },
  screen(d) {
    if (!d || typeof d !== 'object') return;
    screenRevision++;
    if (d.phase) ui.status.screen_phase = d.phase;
    ui.status.screen_night = !!d.night;
    if (d.phase === 'saver' || d.phase === 'blank') {
      clearTimeout(dispPollTimer); dispPollTimer = 0;
    } else if (d.phase === 'awake' && $('settings').classList.contains('on') && setSection === 'display' && !document.hidden) {
      clearTimeout(dispPollTimer);
      dispPollTimer = setTimeout(pollDisplayState, 350);
    }
    if (d.phase === 'awake' || d.reason === 'clock_tick') _syncXzClockOnWake();
    try { window.dispatchEvent(new CustomEvent('ts-screen-phase', { detail: d })); } catch (e) {}
  },
  power(p) {
    const reboot = p.state === 'reboot';
    $('powerOffTitle').textContent = reboot ? '正在重启' : '正在关机';
    $('powerOffSub').textContent = reboot ? '大约 1 分钟后自动亮起来' : '屏幕变黑后等 10 秒再拔掉电源';
    $('powerOff').classList.toggle('on', reboot || p.state === 'off');
  },
  update(u) {
    ui.update = u;
    settingsView?.renderUpdate();
  },
  state(s) {
    ui.status = s;
    if (s && s.brightness && typeof s.brightness.level === 'number' && !dispState.auto) {
      dispState.level = s.brightness.level;
      dispState.dimmed = !!s.brightness.dimmed;
      refreshBrightness();
    }
    renderStatus(); markLive(); renderHead();
  },
  model(m) {
    server.models = m;
    if (switching && (!m.current || m.current.entry !== switching)) return;
    ui.models = m; renderModels(); renderStatus();
  },
  thread(t) {
    saveBotTools(ui.thread.messages);
    if (t.reset) {
      for (const k in seenThreads) delete seenThreads[k];   // cleared, or the hub's history loaded
      if (!t.messages || !t.messages.length) recentBotTools.clear();
    } else if (t.evict_from && Array.isArray(t.evict_ids) && seenThreads[t.evict_from]) {
      const gone = new Set(t.evict_ids);
      seenThreads[t.evict_from] = seenThreads[t.evict_from].filter(x => !x || !gone.has(x.id));
    }
    restoreBotTools(t.messages);
    server.thread = t;
    seenThreads[t.entry] = t.messages;
    if (switching && t.entry !== switching) return;
    ui.thread = t; renderThread();
  },
  message: m => upsertMessage(m),
  toast: t => toast(t.text, t.kind),
  volume(v) {
    // a ring's own volume (keys while it rings) is shown, but isn't the device volume
    if (!v.ring) { ui.status.volume = v.volume; settingsView?.renderVol(); }
    if (v.source !== 'page') showVolume(v.volume);
  },
  alarms(a) {
    ui.alarms = a; renderAlarms();
  },
  bluetooth(b) {
    ui.bluetooth = b; settingsView?.renderBluetooth();
  },
  airplay(ap) {
    settingsView?.resetAirplay();
    ui.airplay = ap; settingsView?.renderAirplay();
  },
  display(d) {
    if (!d || typeof d !== 'object') return;
    Object.assign(dispState, {
      loaded: true,
      auto: !!d.auto,
      level: typeof d.level === 'number' ? d.level : dispState.level,
      lux: d.lux,
      sensor_ok: !!d.sensor_ok,
      dimmed: !!d.dimmed,
    });
    refreshBrightness();
  },
  theme(d) {
    if (!d || !d.theme) return;
    if (window.__tsTheme && typeof window.__tsTheme.set === 'function') {
      window.__tsTheme.set(d.theme);
    } else if (d.theme === 'auto') {
      try { localStorage.setItem('ts.themeMode', 'auto'); } catch (e) {}
      const h = new Date().getHours();
      const autoLight = h >= 7 && h < 19;
      try { localStorage.setItem('ts.theme', autoLight ? 'light' : 'dark'); } catch (e) {}
      document.documentElement.classList.toggle('ts-light', autoLight);
    } else if (d.theme === 'light' || d.theme === 'dark') {
      try { localStorage.setItem('ts.themeMode', 'manual'); localStorage.setItem('ts.theme', d.theme); } catch (e) {}
      document.documentElement.classList.toggle('ts-light', d.theme === 'light');
    }
    refreshBrightness();
  },
  remote_input({key, token}) {
    const home = document.querySelector('#tsHomeLayer iframe')?.contentWindow;
    if (!home || document.hidden) return;
    // A per-press reply port keeps unsent speech out of the shared event stream.
    const {port1, port2} = new MessageChannel();
    const timeout = setTimeout(() => port1.close(), 1250);
    port1.onmessage = async ({data:mode}) => {
      clearTimeout(timeout);
      port1.onmessage = null;
      const ctl = new AbortController();
      const timer = setTimeout(() => ctl.abort(), key === 'voice' ? 51000 : 1800);
      let result = {ok:false, error:'录入中断，请重试'};
      try {
        const r = await fetch('/api/remote-input', {
          method:'POST', headers:{'Content-Type':'application/json', 'X-Remote-Input':'1'},
          body:JSON.stringify({token, mode}), signal:ctl.signal, cache:'no-store'
        });
        if (r.ok) result = await r.json();
      } catch (_) {} finally {
        clearTimeout(timer);
        port1.postMessage(result);
        port1.close();
      }
    };
    home.postMessage({ts:'home', remoteInput:key}, 'http://127.0.0.1:8095', [port2]);
  },
  navigate(n) {
    if (!n || !n.page || document.body.classList.contains('ringing')) return;
    if (typeof window.__tsNavigate === 'function') {
      window.__tsNavigate(n);
      return;
    }
    const p = n.page;
    if (p === 'home') {
      closeBaseSheets();
      if (typeof window.__tsGoHome === 'function') window.__tsGoHome();
    } else if (p === 'music' && typeof window.__tsOpenSub === 'function') {
      window.__tsOpenSub('http://127.0.0.1:8091/');
    } else if (p === 'radio' && typeof window.__tsOpenSub === 'function') {
      window.__tsOpenSub('http://127.0.0.1:8091/', 'openRadio');
    } else if (p === 'server' && typeof window.__tsOpenSub === 'function') {
      window.__tsOpenSub('http://127.0.0.1:8092/', 'overview');
    } else if (p === 'tutor' && typeof window.__tsOpenSub === 'function') {
      window.__tsOpenSub('http://127.0.0.1:8096/');
    } else if (p === 'settings') {
      if (typeof window.__tsCloseSub === 'function') window.__tsCloseSub(false);
      if (typeof window.__tsOpenUnifiedSettings === 'function') window.__tsOpenUnifiedSettings(n.section || true);
      else if (typeof window.__tsOpenSettings === 'function') window.__tsOpenSettings(n.section || true);
    } else if (p === 'weather' && typeof window.__tsOpenHomeWeather === 'function') {
      window.__tsOpenHomeWeather(n.city || '');
    } else if (p === 'alarms' && typeof window.__tsOpenHomeAlarms === 'function') {
      window.__tsOpenHomeAlarms();
    } else if (p === 'messages' && typeof window.__tsOpenHomeMessages === 'function') {
      window.__tsOpenHomeMessages();
    } else if (p === 'countdown' && typeof window.__tsOpenHomeCountdown === 'function') {
      window.__tsOpenHomeCountdown();
    } else if (p === 'timer' && typeof window.__tsOpenHomeFocus === 'function') {
      window.__tsOpenHomeFocus();
    } else if (p === 'sleep' && typeof window.__tsOpenHomeSleep === 'function') {
      window.__tsOpenHomeSleep();
    } else if (p === 'muse' && typeof window.__tsOpenHomeMuse === 'function') {
      window.__tsOpenHomeMuse();
    }
  },
  tool(t) {
    const card = window.__tsHasCard;   // a lookup (the time, a search) doesn't push out a tool that has a card
    if (!(t && t.source === 'hub' && /^(?:self\.|self_)/.test(t.name || ''))) {
      if (!(typeof card === 'function' && card(ui.lastTool) && !card(t))) ui.lastTool = t;
    }
    try { window.dispatchEvent(new CustomEvent('ts-voice-tool', { detail: t })); } catch (e) {}
  },
  level(l) {
    const v = ui.status.state === 'speaking' ? Math.min(1, l.out * 6) : micLevel(l.mic);
    if (ui.status.state === 'listening' || ui.status.state === 'speaking') {
      const now = performance.now();
      if (!ui._lvlSentAt || now - ui._lvlSentAt >= 48) {
        ui._lvlSentAt = now;
        try { window.dispatchEvent(new CustomEvent('ts-voice-level', { detail: { v, state: ui.status.state } })); } catch (e) {}
      }
    }
  },
  plugins(d) {
    window.__tsPlugins = (d && d.flags) ? d.flags : {};
    applySettingsPluginVisibility(window.__tsPlugins);
    try { window.dispatchEvent(new CustomEvent('ts-plugins-changed', { detail: window.__tsPlugins })); } catch (e) {}
  },
  ota(d) {
    if (d && typeof d === 'object') {
      try { window.dispatchEvent(new CustomEvent('ts-ota-changed', { detail: d })); } catch (e) {}
    }
  },
  wake_test(d) {
    if (d && typeof d === 'object') {
      try { window.dispatchEvent(new CustomEvent('ts-wake-test', { detail: d })); } catch (e) {}
    }
  },
  assistant(d) {
    if (d && typeof d === 'object') {
      showWakeLabel(d.wake_label);
      try { window.dispatchEvent(new CustomEvent('ts-assistant-changed', { detail: d })); } catch (e) {}
    }
  },
};

function applySettingsPluginVisibility(flags) {
  const f = (flags && typeof flags === 'object') ? flags : {};
  const dockMap = { '8092': 'monitor', '8096': 'tutor' };
  for (const [go, pid] of Object.entries(dockMap)) {
    const btn = $('baseDock')?.querySelector(`button[data-go="${go}"]`);
    if (btn) btn.hidden = f[pid] === false;
  }
  const navVis = {
    study: f.study !== false || f.tutor !== false || f.focus !== false,
  };
  for (const [sec, ok] of Object.entries(navVis)) {
    const nb = $('setNav')?.querySelector(`button[data-sec="${sec}"]`);
    if (nb) nb.hidden = !ok;
  }
  const svPhotoBtn = $('svStyleSeg')?.querySelector('button[data-sv-style="photo"]');
  if (svPhotoBtn) svPhotoBtn.hidden = f.photos === false;
  const svMuseBtn = $('svStyleSeg')?.querySelector('button[data-sv-style="muse"]');
  if (svMuseBtn) svMuseBtn.hidden = f.muse === false;
  const svMarketBtn = $('svStyleSeg')?.querySelector('button[data-sv-style="market"]');
  if (svMarketBtn) svMarketBtn.hidden = !f.market;
  settingsView?.refreshPlugins();
  if ($('settings')?.classList.contains('on')) {
    const curBtn = $('setNav')?.querySelector(`button[data-sec="${setSection}"]`);
    if (curBtn && curBtn.hidden) settingsView?.showSection('plugins');
  }
}
window.addEventListener('ts-plugins-changed', e => applySettingsPluginVisibility((e && e.detail) || window.__tsPlugins));
if (window.__tsPlugins) applySettingsPluginVisibility(window.__tsPlugins);

function connectEvents() {
  const es = new EventSource('/events');
  for (const [name, fn] of Object.entries(handlers)) es.addEventListener(name, e => {
    fn(JSON.parse(e.data));
    if (name === 'state' || name === 'snapshot') _syncXzClockOnWake();
  });
}

/* ---- buttons ---- */
function post(path, body) {
  const opts = { method: 'POST' };
  if (body) Object.assign(opts, { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  return fetch(path, opts).catch(() => toast('客户端没有响应', 'error'));
}

// Mic: a tap wakes (or interrupts a reply and listens); holding it is push-to-talk
function pttStart() {
  ui.ptt = true;
  $('btnMic').classList.add('hold');
  renderStatus();
}
function pttEnd() {
  ui.ptt = false;
  $('btnMic').classList.remove('hold');
  renderStatus();
}
addEventListener('blur', cancelMicHold);
document.addEventListener('visibilitychange', () => { if (document.hidden) cancelMicHold(); });
$('btnMic').addEventListener('pointerdown', e => {
  if (e.isPrimary === false || (e.pointerType === 'mouse' && e.button !== 0)) return;
  e.preventDefault();
  try { $('btnMic').setPointerCapture(e.pointerId); } catch (_) {}
  if (!ui.status.connected && ui.status.state === 'idle' && ui.status.mic !== false && !ui.ringing && !(ui.alarms && ui.alarms.ringing)) fetch('/api/prewarm', { method: 'POST' }).catch(() => {});
  if (holdTimer) clearTimeout(holdTimer);
  holdTimer = setTimeout(() => {
    holdTimer = null;
    pttCurSeq = ++pttSeq;
    pttCurPid = `xz-${Date.now()}-${pttCurSeq}`;
    pttStart();
    post('/api/ptt/start', { seq: pttCurSeq, press_id: pttCurPid });
  }, 350);
});
function release() {
  if (holdTimer) {
    clearTimeout(holdTimer);
    holdTimer = null;
    post('/api/wake');
  } else if (ui.ptt) {
    const s = pttCurSeq, pid = pttCurPid;
    pttCurPid = '';
    pttEnd();
    post('/api/ptt/stop', { seq: s, press_id: pid });
  }
}
$('btnMic').addEventListener('pointerup', release);
$('btnMic').addEventListener('pointercancel', cancelMicHold);
$('btnMic').addEventListener('lostpointercapture', () => {
  if (holdTimer) { clearTimeout(holdTimer); holdTimer = null; }
  else if (ui.ptt) release();
});
$('btnMic').addEventListener('pointerleave', e => {
  if ($('btnMic').hasPointerCapture && $('btnMic').hasPointerCapture(e.pointerId)) return;
  if (holdTimer) { clearTimeout(holdTimer); holdTimer = null; }
  else if (ui.ptt) release();
});
$('modelPill').addEventListener('click', () => openSheet(true));
$('sheetClose').addEventListener('click', () => openSheet(false));
document.addEventListener('contextmenu', e => e.preventDefault());

for (const [q, tint, icon] of SUGGEST) {
  const b = document.createElement('button');
  b.className = 'chip';
  b.innerHTML = `<i style="background:var(--${tint}-soft);color:var(--${tint}-ink)"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${icon}</svg></i>${esc(q)}`;
  b.addEventListener('click', () => post('/api/text', { text: q }));
  $('chips').appendChild(b);
}
$('chatSendForm').addEventListener('submit', async e => {
  e.preventDefault();
  const inp = $('chatInp'), btn = $('chatSendBtn');
  const txt = (inp.value || '').trim();
  if (!txt || btn.disabled) return;
  btn.disabled = true;
  try {
    const r = await postJson('/api/text', { text: txt });
    if (r && r.ok !== false) {
      inp.value = '';
      blurSheetInput();
      scrollDown(true);
    }
  } finally {
    btn.disabled = false;
  }
});

let _xzClockT = 0;
function scheduleXzClock() {
  clearTimeout(_xzClockT);
  tick();
  const now = new Date();
  _xzClockT = setTimeout(scheduleXzClock, 60000 - now.getSeconds() * 1000 - now.getMilliseconds() + 50);
}
scheduleXzClock();
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) {
    scheduleXzClock();
    if ($('settings').classList.contains('on') && setSection === 'display' && !isSaverOrBlank()) pollDisplayState();
  }
});
const _syncXzClockOnWake = () => { if (Math.floor(Date.now() / 60000) !== _xzClockMin) scheduleXzClock(); };
for (const ev of ['pointerdown', 'touchstart']) addEventListener(ev, _syncXzClockOnWake, { capture: true, passive: true });
renderStatus();
renderThread();
connectEvents();
