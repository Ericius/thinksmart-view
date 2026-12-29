/* ThinkSmart View Admin UI: Home Assistant configuration card & device discovery picker.
 * Self-mounts inside #cfgPage-features ("设置 -> 功能开关") with zero bloat in admin/web/index.html.
 */
(() => {
  if (window.__tsHaAdminInit) return;
  window.__tsHaAdminInit = true;

  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const READONLY_RE = /^(sensor|binary_sensor|weather|person)\./;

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
    st.textContent = `
#haAdminCard{margin-top:16px}
#haAdminCard .ha-row{display:grid;gap:10px;margin:10px 0}
#haAdminCard .ha-lbl{font-size:13px;color:var(--muted);display:block;margin-bottom:4px}
#haAdminCard .ha-acts{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
#haAdminCard .ha-sel-list{display:grid;gap:8px;margin-top:10px}
#haAdminCard .ha-sel-item{display:flex;align-items:center;gap:8px;padding:10px 12px;border-radius:12px;background:var(--surface-2);border:1px solid var(--line)}
#haAdminCard .ha-sel-meta{flex:1 1 0;min-width:0}
#haAdminCard .ha-sel-id{font-size:12px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#haAdminCard .ha-sel-st{font-size:12px;color:var(--accent);margin-left:6px}
#haAdminCard .ha-alias-inp{width:140px;max-width:38%;padding:6px 10px;font-size:13px}
#haAdminCard .ha-pick-wrap{margin-top:14px;padding:12px;border-radius:14px;background:var(--surface-2);border:1px solid var(--line)}
#haAdminCard .ha-pick-list{max-height:280px;overflow-y:auto;display:grid;gap:6px;margin-top:10px}
#haAdminCard .ha-pick-item{display:flex;align-items:center;gap:10px;padding:8px 10px;border-radius:10px;background:var(--surface);border:1px solid var(--line);cursor:pointer;font-size:13px}
#haAdminCard .ha-pick-item input{width:18px;height:18px;flex-shrink:0}
#haAdminCard .ha-pick-name{flex:1 1 0;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#haAdminCard .ha-pick-sub{font-size:12px;color:var(--muted)}
#haAdminCard details.ha-raw{margin-top:12px}
#haAdminCard details.ha-raw summary{font-size:13px;color:var(--muted);cursor:pointer;padding:6px 0}
#haAdminCard textarea.ha-raw-ta{width:100%;min-height:84px;margin-top:6px;font-family:monospace;font-size:12px}
`;
    document.head.appendChild(st);
  }

  const state = {
    loaded: false,
    dirty: false,
    enabled: false,
    url: '',
    tokenSet: false,
    tokenHint: '',
    clearToken: false,
    entities: [],
    savedEntities: new Set(),
    aliases: {},
    liveById: {},
    discovered: [],
    discoverQ: '',
  };

  let cardEl = null;
  let loadSeq = 0;
  let editSeq = 0;

  function markDirty() {
    state.dirty = true;
    editSeq++;
  }

  function renderSelected() {
    if (!cardEl) return;
    const box = cardEl.querySelector('#haSelList');
    const rawTa = cardEl.querySelector('#haRawEntities');
    if (rawTa) rawTa.value = state.entities.join('\n');
    if (!state.entities.length) {
      box.innerHTML = '<div class="empty">还没有添加家居设备。请先填写地址与令牌，点「测试连接并发现设备」一键勾选。</div>';
      return;
    }
    box.innerHTML = state.entities.map((eid, idx) => {
      const live = state.liveById[eid];
      const stTxt = live ? `${live.state_text}${live.extra && live.domain !== 'sensor' ? ' · ' + live.extra : ''}` : '';
      const defName = (live && live.friendly_name) || '';
      const aliasVal = state.aliases[eid] || '';
      const canCtrl = !READONLY_RE.test(eid) && (!live || live.controllable !== false);
      const isSaved = state.savedEntities.has(eid);
      return `<div class="ha-sel-item" data-eid="${esc(eid)}">
        <div class="ha-sel-meta">
          <div><b>${esc(aliasVal || defName || eid)}</b>${stTxt ? `<span class="ha-sel-st">${esc(stTxt)}</span>` : ''}</div>
          <div class="ha-sel-id">${esc(eid)}</div>
        </div>
        <input class="inp ha-alias-inp" type="text" maxlength="32" placeholder="${esc(defName || '中文别名(可选)')}" value="${esc(aliasVal)}" data-ha-alias="${esc(eid)}" aria-label="中文别名">
        ${canCtrl && state.enabled && state.tokenSet && isSaved ? `<button type="button" class="btn sm" data-ha-test-ctl="${esc(eid)}">切换</button>` : ''}
        <button type="button" class="btn sm" data-ha-up="${idx}" ${idx === 0 ? 'disabled' : ''} aria-label="上移">↑</button>
        <button type="button" class="btn sm" data-ha-del="${esc(eid)}" aria-label="删除">删</button>
      </div>`;
    }).join('');
  }

  function renderDiscovered() {
    if (!cardEl) return;
    const wrap = cardEl.querySelector('#haPickWrap');
    const listEl = cardEl.querySelector('#haPickList');
    if (!state.discovered.length) {
      wrap.hidden = true;
      return;
    }
    wrap.hidden = false;
    const q = state.discoverQ.trim().toLowerCase();
    const selSet = new Set(state.entities);
    const filtered = state.discovered.filter(it => {
      if (!q) return true;
      return (it.name || '').toLowerCase().includes(q)
        || (it.friendly_name || '').toLowerCase().includes(q)
        || (it.entity_id || '').toLowerCase().includes(q)
        || (it.domain || '').toLowerCase().includes(q);
    });
    if (!filtered.length) {
      listEl.innerHTML = '<div class="empty">没有匹配的设备</div>';
      return;
    }
    listEl.innerHTML = filtered.map(it => {
      const checked = selSet.has(it.entity_id);
      return `<label class="ha-pick-item">
        <input type="checkbox" data-ha-pick="${esc(it.entity_id)}" ${checked ? 'checked' : ''}>
        <span class="ha-pick-name"><b>${esc(it.name)}</b> <span class="ha-pick-sub">${esc(it.entity_id)}</span></span>
        <span class="ha-pick-sub">${esc(it.state_text || it.state)}</span>
      </label>`;
    }).join('');
  }

  function syncHeader() {
    if (!cardEl) return;
    const pill = cardEl.querySelector('#haAdminPill');
    const offNote = cardEl.querySelector('#haAdminOffNote');
    const tokHintEl = cardEl.querySelector('#haTokHint');
    const clearBtn = cardEl.querySelector('#btnHaClearTok');
    offNote.hidden = state.enabled;
    if (!state.enabled) {
      pill.className = 'pill';
      pill.innerHTML = '<i></i>插件关闭';
    } else if (state.url && state.tokenSet) {
      pill.className = 'pill ok';
      pill.innerHTML = `<i></i>已配置 · ${state.entities.length} 个设备`;
    } else {
      pill.className = 'pill warn';
      pill.innerHTML = '<i></i>待配置';
    }
    tokHintEl.textContent = state.clearToken
      ? '保存后将清除已保存的访问令牌'
      : (state.tokenSet ? `当前已保存令牌（${state.tokenHint || '已设置'}），留空保存将保持不变` : '在 Home Assistant 个人资料页底部创建「长期访问令牌」');
    clearBtn.hidden = !state.tokenSet || state.clearToken;
  }

  async function loadConfig(silent) {
    if (!cardEl) return;
    if (silent && state.dirty) return;
    const seq = ++loadSeq;
    const startEdit = editSeq;
    try {
      const j = await haApi('api/ha');
      if (seq !== loadSeq || (silent && (state.dirty || editSeq !== startEdit))) return;
      const prevUrl = state.url;
      state.loaded = true;
      state.dirty = false;
      state.enabled = !!j.enabled;
      state.url = j.url || '';
      state.tokenSet = !!j.token_set;
      state.tokenHint = j.token_hint || '';
      state.clearToken = false;
      state.entities = Array.isArray(j.entities) ? j.entities.slice() : [];
      state.savedEntities = new Set(state.entities);
      state.aliases = (j.aliases && typeof j.aliases === 'object') ? { ...j.aliases } : {};
      if (state.url !== prevUrl || !state.tokenSet) state.liveById = {};
      if (j.status && Array.isArray(j.status.entities)) {
        for (const e of j.status.entities) state.liveById[e.entity_id] = e;
      }
      cardEl.querySelector('#haUrlInp').value = state.url;
      cardEl.querySelector('#haTokInp').value = '';
      syncHeader();
      renderSelected();
      renderDiscovered();
    } catch (err) {
      if (seq === loadSeq && !silent) showToast(err.message || '读取 Home Assistant 配置失败');
    }
  }

  async function saveConfig() {
    const btn = cardEl.querySelector('#btnHaSave');
    btn.disabled = true;
    const seq = ++loadSeq;
    const startEdit = editSeq;
    const prevUrl = state.url;
    try {
      const urlVal = cardEl.querySelector('#haUrlInp').value.trim();
      const tokVal = cardEl.querySelector('#haTokInp').value.trim();
      const body = {
        url: urlVal,
        entities: state.entities,
        aliases: state.aliases,
      };
      if (tokVal) body.token = tokVal;
      else if (state.clearToken) body.clear_token = true;
      const j = await haApi('api/ha', { method: 'POST', json: body });
      if (seq !== loadSeq) return;
      state.loaded = true;
      state.enabled = !!j.enabled;
      state.url = j.url || '';
      state.tokenSet = !!j.token_set;
      state.tokenHint = j.token_hint || '';
      state.clearToken = false;
      state.savedEntities = new Set(Array.isArray(j.entities) ? j.entities : []);
      if (state.url !== prevUrl || !state.tokenSet) {
        state.liveById = {};
        state.discovered = [];
      }
      if (j.status && Array.isArray(j.status.entities)) {
        for (const e of j.status.entities) state.liveById[e.entity_id] = e;
      }
      if (editSeq === startEdit) {
        state.dirty = false;
        state.entities = Array.isArray(j.entities) ? j.entities.slice() : [];
        state.aliases = (j.aliases && typeof j.aliases === 'object') ? { ...j.aliases } : {};
        cardEl.querySelector('#haUrlInp').value = state.url;
        cardEl.querySelector('#haTokInp').value = '';
      }
      syncHeader();
      renderSelected();
      renderDiscovered();
      showToast('Home Assistant 配置已保存');
    } catch (err) {
      showToast(err.message || '保存失败');
    } finally {
      btn.disabled = false;
    }
  }

  async function discoverDevices() {
    const urlVal = cardEl.querySelector('#haUrlInp').value.trim();
    const tokVal = cardEl.querySelector('#haTokInp').value.trim();
    if (state.clearToken && !tokVal) {
      showToast('已标记清除令牌，请先输入新令牌或取消清除后再测试');
      return;
    }
    const btn = cardEl.querySelector('#btnHaDiscover');
    btn.disabled = true;
    btn.textContent = '连接测试中…';
    try {
      const body = {};
      if (urlVal) body.url = urlVal;
      if (tokVal) body.token = tokVal;
      const j = await haApi('api/ha/discover', { method: 'POST', json: body });
      state.discovered = Array.isArray(j.entities) ? j.entities : [];
      for (const e of state.discovered) state.liveById[e.entity_id] = e;
      renderDiscovered();
      renderSelected();
      showToast(j.truncated ? (j.message || '连接成功，实体过多请手动填写') : `连接成功，发现 ${j.total || state.discovered.length} 个可用设备`);
    } catch (err) {
      showToast(err.message || '连接 Home Assistant 失败');
    } finally {
      btn.disabled = false;
      btn.textContent = '测试连接并发现设备';
    }
  }

  function mountCard() {
    const featPage = document.getElementById('cfgPage-features');
    if (!featPage || document.getElementById('haAdminCard')) return;
    injectStyle();

    cardEl = document.createElement('div');
    cardEl.className = 'card';
    cardEl.id = 'haAdminCard';
    cardEl.innerHTML = `
      <div class="card-hd">
        <h2>Home Assistant 智能家居</h2>
        <span class="pill" id="haAdminPill"><i></i>读取中</span>
      </div>
      <div class="note warn" id="haAdminOffNote" hidden>当前功能开关处于关闭状态。开启后，填写地址和令牌，选择设备并保存。桌面底栏会显示「智能家居」，也可以用小智语音控制。</div>
      <div class="ha-row">
        <div>
          <label class="ha-lbl" for="haUrlInp">Home Assistant 服务地址</label>
          <input class="inp" id="haUrlInp" type="url" placeholder="http://homeassistant.local:8123 或 http://192.168.1.10:8123" maxlength="256" autocomplete="off">
        </div>
        <div>
          <label class="ha-lbl" for="haTokInp">长期访问令牌（Long-Lived Access Token）</label>
          <input class="inp" id="haTokInp" type="password" placeholder="粘贴令牌（留空则保留已保存的令牌）" maxlength="1024" autocomplete="new-password">
          <div class="ha-lbl" id="haTokHint" style="margin-top:4px"></div>
        </div>
      </div>
      <div class="ha-acts">
        <button type="button" class="btn sm solid" id="btnHaSave">保存配置</button>
        <button type="button" class="btn sm tint" id="btnHaDiscover">测试连接并发现设备</button>
        <button type="button" class="btn sm" id="btnHaClearTok" hidden>清除令牌</button>
      </div>
      <div class="ha-pick-wrap" id="haPickWrap" hidden>
        <input class="inp" id="haPickSearch" type="search" placeholder="搜索设备名称或 entity_id（勾选后点上方「保存配置」）" autocomplete="off">
        <div class="ha-pick-list" id="haPickList"></div>
      </div>
      <div style="margin-top:14px">
        <span class="ha-lbl">已选底栏面板与语音控制设备（最多 32 个，可填中文别名方便语音呼叫）</span>
        <div class="ha-sel-list" id="haSelList"></div>
      </div>
      <details class="ha-raw">
        <summary>高级：手动编辑实体 ID（每行一个）</summary>
        <textarea class="inp ha-raw-ta" id="haRawEntities" placeholder="light.living_room&#10;switch.desk_lamp&#10;climate.bedroom"></textarea>
        <div class="ha-acts"><button type="button" class="btn sm" id="btnHaApplyRaw">应用列表</button></div>
      </details>
    `;
    featPage.appendChild(cardEl);

    cardEl.querySelector('#haUrlInp').addEventListener('input', markDirty);
    cardEl.querySelector('#haTokInp').addEventListener('input', e => {
      markDirty();
      if (state.clearToken && (e.target.value || '').trim()) {
        state.clearToken = false;
        syncHeader();
      }
    });
    cardEl.querySelector('#btnHaSave').addEventListener('click', saveConfig);
    cardEl.querySelector('#btnHaDiscover').addEventListener('click', discoverDevices);
    cardEl.querySelector('#btnHaClearTok').addEventListener('click', () => {
      state.clearToken = true;
      markDirty();
      cardEl.querySelector('#haTokInp').value = '';
      syncHeader();
    });
    cardEl.querySelector('#haPickSearch').addEventListener('input', e => {
      state.discoverQ = e.target.value || '';
      renderDiscovered();
    });
    cardEl.querySelector('#haPickList').addEventListener('change', e => {
      const cb = e.target.closest('input[data-ha-pick]');
      if (!cb) return;
      const eid = cb.dataset.haPick;
      if (cb.checked) {
        if (!state.entities.includes(eid)) {
          if (state.entities.length >= 32) {
            cb.checked = false;
            showToast('最多选择 32 个设备');
            return;
          }
          state.entities.push(eid);
        }
      } else {
        state.entities = state.entities.filter(x => x !== eid);
      }
      markDirty();
      renderSelected();
    });
    cardEl.querySelector('#haSelList').addEventListener('input', e => {
      const inp = e.target.closest('input[data-ha-alias]');
      if (!inp) return;
      const eid = inp.dataset.haAlias;
      const val = inp.value.trim();
      if (val) state.aliases[eid] = val;
      else delete state.aliases[eid];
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
        renderDiscovered();
        return;
      }
      const upBtn = e.target.closest('[data-ha-up]');
      if (upBtn) {
        const i = Number(upBtn.dataset.haUp);
        if (i > 0 && i < state.entities.length) {
          const tmp = state.entities[i - 1];
          state.entities[i - 1] = state.entities[i];
          state.entities[i] = tmp;
          markDirty();
          renderSelected();
        }
        return;
      }
      const ctlBtn = e.target.closest('[data-ha-test-ctl]');
      if (ctlBtn) {
        const eid = ctlBtn.dataset.haTestCtl;
        ctlBtn.disabled = true;
        try {
          const j = await haApi('api/ha/call', { method: 'POST', json: { entity_id: eid, action: 'toggle' } });
          if (j.entity) state.liveById[eid] = j.entity;
          showToast(j.message || '操作已发送');
          renderSelected();
        } catch (err) {
          showToast(err.message || '操作失败');
        } finally {
          ctlBtn.disabled = false;
        }
      }
    });
    cardEl.querySelector('#btnHaApplyRaw').addEventListener('click', () => {
      const raw = cardEl.querySelector('#haRawEntities').value || '';
      const ids = raw.split(/[\s,，;；]+/).map(s => s.trim().toLowerCase()).filter(Boolean);
      const dedup = [];
      for (const id of ids) {
        if (!dedup.includes(id) && dedup.length < 32) dedup.push(id);
      }
      const keepSet = new Set(dedup);
      for (const k of Object.keys(state.aliases)) {
        if (!keepSet.has(k)) delete state.aliases[k];
      }
      state.entities = dedup;
      markDirty();
      renderSelected();
      renderDiscovered();
      showToast(`已载入 ${dedup.length} 个实体，请点「保存配置」生效`);
    });
  }

  function enhancePluginRow() {
    const featList = document.getElementById('plgFeatureList');
    if (!featList) return;
    const sw = featList.querySelector('button[data-plg-id="home_assistant"]');
    if (!sw) return;
    const on = sw.classList.contains('on');
    const wasOn = state.enabled;
    state.enabled = on;
    syncHeader();
    if (on !== wasOn) renderSelected();
    const row = sw.closest('.plg-row');
    if (row && !row.querySelector('[data-ha-jump]')) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn sm';
      btn.dataset.haJump = '1';
      btn.textContent = '配置';
      btn.addEventListener('click', () => {
        if (!state.loaded) loadConfig(false);
        if (cardEl) cardEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
      sw.parentNode.insertBefore(btn, sw);
    }
    if (!state.loaded || (on && !wasOn)) loadConfig(true);
  }

  function boot() {
    mountCard();
    const featList = document.getElementById('plgFeatureList');
    if (featList) {
      const mo = new MutationObserver(() => enhancePluginRow());
      mo.observe(featList, { childList: true, subtree: true });
      enhancePluginRow();
    }
    const featPage = document.getElementById('cfgPage-features');
    if (featPage) {
      const po = new MutationObserver(() => {
        if (!featPage.hidden) loadConfig(true);
      });
      po.observe(featPage, { attributes: true, attributeFilter: ['hidden'] });
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
