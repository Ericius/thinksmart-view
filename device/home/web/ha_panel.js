/* ThinkSmart View: Home Assistant minimal quick-control panel for big screen.
 * Completely hidden & zero network polling when the home_assistant plugin is disabled or unconfigured.
 */
(() => {
  if (window.__tsHaPanelInit) return;
  window.__tsHaPanelInit = true;

  const POLL_MS = 20000;
  let pluginEnabled = false;
  let open = false;
  let pollTimer = null;
  let inflight = false;
  let state = { configured: false, connected: false, stale: false, error: '', entities: [] };
  const busyIds = new Set();

  const ICONS = {
    home: '<svg class="ha-fab-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 10.5L12 3l9 7.5"/><path d="M5 9.5V20h14V9.5"/><path d="M9.5 20v-6h5v6"/></svg>',
    light: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18h6"/><path d="M10 22h4"/><path d="M12 2a7 7 0 0 0-4 12.7V17h8v-2.3A7 7 0 0 0 12 2z"/></svg>',
    switch: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2v10"/><path d="M18.4 6.6a9 9 0 1 1-12.8 0"/></svg>',
    fan: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="2"/><path d="M12 10c0-4 3-7 5-5s-1 5-5 5z"/><path d="M14 12c4 0 7 3 5 5s-5-1-5-5z"/><path d="M12 14c0 4-3 7-5 5s1-5 5-5z"/><path d="M10 12c-4 0-7-3-5-5s5 1 5 5z"/></svg>',
    climate: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 14.76V3.5a2.5 2.5 0 0 0-5 0v11.26a4.5 4.5 0 1 0 5 0z"/></svg>',
    cover: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/><path d="M12 9v11"/></svg>',
    scene: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l2.2 5.3L20 10.5l-5.8 2.2L12 18l-2.2-5.3L4 10.5l5.8-2.2z"/></svg>',
    media: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"/><polygon points="10,9 16,12 10,15"/></svg>',
    vacuum: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3"/></svg>',
    humidifier: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3s6 6.8 6 11a6 6 0 1 1-12 0c0-4.2 6-11 6-11z"/></svg>',
    sensor: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12h4l3-7 4 14 3-7h4"/></svg>',
    refresh: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><polyline points="21 3 21 9 15 9"/></svg>',
    close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6L6 18"/><path d="M6 6l12 12"/></svg>',
  };

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function showToast(msg) {
    if (typeof window.toast === 'function') {
      window.toast(msg);
    }
  }

  const fab = document.createElement('button');
  fab.id = 'haFab';
  fab.type = 'button';
  fab.hidden = true;
  fab.setAttribute('aria-label', '智能家居快捷面板');
  fab.innerHTML = `${ICONS.home}<span class="ha-fab-cnt" id="haFabCnt">0</span>`;

  const backdrop = document.createElement('div');
  backdrop.id = 'haBackdrop';

  const drawer = document.createElement('aside');
  drawer.id = 'haDrawer';
  drawer.setAttribute('role', 'dialog');
  drawer.setAttribute('aria-modal', 'true');
  drawer.setAttribute('aria-label', '智能家居快捷控制');
  drawer.innerHTML = `
    <div class="ha-hd">
      <div class="ha-hd-l">
        <span class="ha-hd-title">智能家居</span>
        <span class="ha-hd-pill" id="haConnPill">在线</span>
      </div>
      <div class="ha-hd-acts">
        <button type="button" class="ha-icon-btn" id="haRefreshBtn" aria-label="刷新状态">${ICONS.refresh}</button>
        <button type="button" class="ha-icon-btn" id="haCloseBtn" aria-label="关闭">${ICONS.close}</button>
      </div>
    </div>
    <div class="ha-body">
      <div class="ha-err" id="haErrBox" hidden></div>
      <div class="ha-grid" id="haGrid"></div>
    </div>
    <div class="ha-foot">也可直接对小智说「打开客厅灯」或「空调调到26度」</div>
  `;

  document.body.appendChild(fab);
  document.body.appendChild(backdrop);
  document.body.appendChild(drawer);

  const cntEl = fab.querySelector('#haFabCnt');
  const pillEl = drawer.querySelector('#haConnPill');
  const errEl = drawer.querySelector('#haErrBox');
  const gridEl = drawer.querySelector('#haGrid');

  function setOpen(next) {
    open = !!next;
    backdrop.classList.toggle('open', open);
    drawer.classList.toggle('open', open);
    if (open) fetchStatus(true);
  }

  function render() {
    const ents = Array.isArray(state.entities) ? state.entities : [];
    const show = pluginEnabled && state.configured && ents.length > 0;
    fab.hidden = !show;
    if (!show) {
      if (open) setOpen(false);
      return;
    }
    const onCount = ents.filter(e => e.controllable && e.is_on).length;
    cntEl.textContent = state.connected ? String(onCount) : '!';
    fab.classList.toggle('has-on', state.connected && onCount > 0);
    fab.classList.toggle('is-off', !state.connected);

    if (state.connected) {
      pillEl.textContent = onCount > 0 ? `${onCount} 项开启` : '全部关闭';
      pillEl.className = 'ha-hd-pill';
    } else if (state.stale) {
      pillEl.textContent = '离线缓存';
      pillEl.className = 'ha-hd-pill warn';
    } else {
      pillEl.textContent = '连接异常';
      pillEl.className = 'ha-hd-pill bad';
    }

    if (state.error) {
      errEl.textContent = state.error;
      errEl.hidden = false;
    } else {
      errEl.hidden = true;
    }

    if (!ents.length) {
      gridEl.innerHTML = '<div class="ha-empty">尚未配置家居设备</div>';
      return;
    }

    gridEl.innerHTML = ents.map(e => {
      const ico = ICONS[e.icon_kind] || ICONS.switch;
      const isBusy = busyIds.has(e.entity_id);
      const cls = [
        'ha-card',
        e.controllable ? 'ctrl' : 'ro',
        e.is_on ? 'on' : '',
        e.domain === 'climate' ? 'climate' : '',
        e.domain === 'scene' || e.domain === 'script' ? 'scene' : '',
        e.unavailable ? 'unavail' : '',
        isBusy ? 'busy' : '',
      ].filter(Boolean).join(' ');
      const sub = e.extra && e.domain !== 'sensor' ? `${e.state_text} · ${e.extra}` : (e.state_text || e.state);
      let climBar = '';
      if (e.domain === 'climate' && e.is_on && e.attributes && e.attributes.temperature != null) {
        const curT = Number(e.attributes.temperature);
        if (Number.isFinite(curT)) {
          climBar = `<div class="ha-clim-row">` +
            `<button type="button" class="ha-step-btn" data-ha-step="-1" data-ha-id="${esc(e.entity_id)}" data-ha-temp="${curT}" aria-label="降低温度">−</button>` +
            `<span class="ha-clim-val">${curT}°C</span>` +
            `<button type="button" class="ha-step-btn" data-ha-step="1" data-ha-id="${esc(e.entity_id)}" data-ha-temp="${curT}" aria-label="升高温度">+</button>` +
            `</div>`;
        }
      }
      return `<div class="${cls}" data-ha-card="${esc(e.entity_id)}" data-ha-ctrl="${e.controllable ? '1' : '0'}" role="${e.controllable ? 'button' : 'group'}" tabindex="${e.controllable ? '0' : '-1'}">` +
        `<div class="ha-card-top"><span class="ha-ico-wrap">${ico}</span><span class="ha-dot"></span></div>` +
        `<div><div class="ha-name">${esc(e.name)}</div><div class="ha-st">${esc(sub)}</div></div>` +
        climBar +
        `</div>`;
    }).join('');
  }

  async function fetchStatus(force) {
    if (!pluginEnabled || inflight) return;
    if (!force && (document.hidden || document.body.classList.contains('paused'))) return;
    inflight = true;
    try {
      const r = await fetch(`/api/home/ha/status${force ? '?force=1' : ''}`, { cache: 'no-store' });
      const j = await r.json();
      if (j && j.ok) {
        if (j.enabled === false) {
          pluginEnabled = false;
          state = { configured: false, connected: false, stale: false, error: '', entities: [] };
          stopPoll();
        } else {
          state = {
            configured: !!j.configured,
            connected: !!j.connected,
            stale: !!j.stale,
            error: String(j.error || ''),
            entities: Array.isArray(j.entities) ? j.entities : [],
          };
        }
        render();
      }
    } catch (_) {
      // keep previous state silently
    } finally {
      inflight = false;
    }
  }

  async function sendControl(entityId, body) {
    if (busyIds.has(entityId)) return;
    busyIds.add(entityId);
    render();
    try {
      const r = await fetch('/api/home/ha/call', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ entity_id: entityId, ...body }),
      });
      const j = await r.json();
      if (j && j.ok) {
        if (j.status && Array.isArray(j.status.entities)) {
          state = {
            configured: !!j.status.configured,
            connected: !!j.status.connected,
            stale: !!j.status.stale,
            error: String(j.status.error || ''),
            entities: j.status.entities,
          };
        }
        if (j.message) showToast(j.message);
      } else {
        showToast((j && j.error) || '家居控制失败');
      }
    } catch (_) {
      showToast('家居控制请求失败');
    } finally {
      busyIds.delete(entityId);
      render();
    }
  }

  function startPoll() {
    if (pollTimer) return;
    pollTimer = setInterval(() => fetchStatus(false), POLL_MS);
  }

  function stopPoll() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function syncPluginFlag(enabled) {
    const next = enabled === true;
    if (next === pluginEnabled) return;
    pluginEnabled = next;
    if (pluginEnabled) {
      startPoll();
      fetchStatus(true);
    } else {
      stopPoll();
      state = { configured: false, connected: false, stale: false, error: '', entities: [] };
      render();
    }
  }

  fab.addEventListener('click', () => setOpen(true));
  backdrop.addEventListener('click', () => setOpen(false));
  drawer.querySelector('#haCloseBtn').addEventListener('click', () => setOpen(false));
  drawer.querySelector('#haRefreshBtn').addEventListener('click', () => fetchStatus(true));

  gridEl.addEventListener('click', e => {
    const stepBtn = e.target.closest('[data-ha-step]');
    if (stepBtn) {
      e.stopPropagation();
      const id = stepBtn.dataset.haId;
      const cur = Number(stepBtn.dataset.haTemp);
      const delta = Number(stepBtn.dataset.haStep);
      const nextT = Math.max(16, Math.min(32, cur + delta));
      sendControl(id, { action: 'set_temperature', temperature: nextT });
      return;
    }
    const card = e.target.closest('[data-ha-card]');
    if (!card || card.dataset.haCtrl !== '1') return;
    sendControl(card.dataset.haCard, { action: 'toggle' });
  });

  window.addEventListener('keydown', e => {
    if (e.key === 'Escape' && open) setOpen(false);
  });

  window.addEventListener('ts:plugins', e => {
    const flags = e && e.detail;
    if (flags && typeof flags === 'object') {
      syncPluginFlag(flags.home_assistant === true);
    }
  });
  if (window.__tsPluginFlags && typeof window.__tsPluginFlags === 'object') {
    syncPluginFlag(window.__tsPluginFlags.home_assistant === true);
  }

  document.addEventListener('visibilitychange', () => {
    if (document.hidden && open) setOpen(false);
    else if (!document.hidden && pluginEnabled) fetchStatus(false);
  });

  if (typeof MutationObserver === 'function') {
    new MutationObserver(() => {
      if (open && document.body.classList.contains('paused')) setOpen(false);
    }).observe(document.body, { attributes: true, attributeFilter: ['class'] });
  }

  window.__tsHaPanel = { open: () => setOpen(true), close: () => setOpen(false), refresh: () => fetchStatus(true) };
})();
