/* ThinkSmart View: NetEase Cloud Music source tab inside qqmusic (:8091).
 * Reuses existing music page layout, tokens, and themes (dark/light/vista) with zero theme edits.
 */
(() => {
  if (window.__tsNeteaseUiInit) return;
  window.__tsNeteaseUiInit = true;

  const esc = s => (typeof window.esc === 'function'
    ? window.esc(s)
    : String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));

  const fmtTime = sec => {
    if (typeof window.fmtTime === 'function') return window.fmtTime(sec);
    const n = Math.max(0, Math.round(Number(sec) || 0));
    return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}`;
  };

  function showToast(msg) {
    if (typeof window.toast === 'function') window.toast(msg);
  }

  async function neApi(path, body, timeoutMs = 12000, silent = false) {
    if (!silent && typeof window.api === 'function') {
      try {
        return await window.api(path, body, timeoutMs);
      } catch (err) {
        return { ok: false, error: (err && err.message) || '请求失败' };
      }
    }
    const isPost = body !== null && body !== undefined;
    const ctrl = new AbortController();
    const tid = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const r = await fetch(path, {
        method: isPost ? 'POST' : 'GET',
        headers: isPost ? { 'Content-Type': 'application/json' } : undefined,
        body: isPost ? JSON.stringify(body) : undefined,
        cache: 'no-store',
        signal: ctrl.signal,
      });
      return await r.json();
    } catch (_) {
      return { ok: false, error: '网络连接失败' };
    } finally {
      clearTimeout(tid);
    }
  }

  function injectMinimalStyle() {
    if (document.getElementById('neUiStyle')) return;
    const st = document.createElement('style');
    st.id = 'neUiStyle';
    st.textContent = `
#viewNetease .ne-top{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:10px;flex-wrap:wrap}
#viewNetease .ne-sub-bar{display:flex;align-items:center;justify-content:space-between;gap:10px;margin:8px 0}
#viewNetease .ne-search-row{display:flex;gap:8px;margin:8px 0}
#viewNetease .ne-search-inp{flex:1 1 0;min-width:0;height:44px;padding:0 14px;border-radius:12px;border:1px solid var(--line);background:var(--panel-2);color:var(--text);font-size:16px;font-weight:400}
#viewNetease .ne-list{flex:1 1 auto;min-height:0;overflow-y:auto;padding-bottom:16px}
#viewNetease .ne-acc-box{display:flex;flex-direction:column;gap:14px;padding:18px;border-radius:18px;background:var(--panel);border:1px solid var(--line)}
#viewNetease .ne-qr-wrap{display:flex;align-items:center;gap:18px;flex-wrap:wrap}
#viewNetease .ne-qr-img{width:176px;height:176px;border-radius:12px;background:#ffffff;padding:8px;display:block}
#viewNetease .ne-btn{height:40px;padding:0 14px;border-radius:12px;background:var(--panel-2);border:1px solid var(--line);color:var(--text);font-size:15px;font-weight:700;cursor:pointer;display:inline-flex;align-items:center;gap:6px}
#viewNetease .ne-btn.pri{background:var(--green);border-color:var(--green);color:#0b1410}
#viewNetease .ne-msg{padding:26px 14px;text-align:center;color:var(--muted);font-size:16px;font-weight:400;line-height:24px}
#viewNetease .ne-opt-row{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 0;border-top:1px solid var(--line);font-size:15px;font-weight:400}
#viewNetease .ne-sel{height:38px;padding:0 10px;border-radius:10px;background:var(--panel-2);border:1px solid var(--line);color:var(--text);font-size:15px;font-weight:400}
`;
    document.head.appendChild(st);
  }

  const neState = {
    active: false,
    sub: 'daily',
    status: { logged_in: false, user: null, quality: 'exhigh', skip_trial: false },
    tracks: [],
    playlists: [],
    selectedPl: null,
    searchQuery: '',
    qrKey: '',
    qrTimer: null,
  };

  let tabBtn = null;
  let viewEl = null;

  function stopQrPoll() {
    if (neState.qrTimer) {
      clearInterval(neState.qrTimer);
      neState.qrTimer = null;
    }
    neState.qrKey = '';
  }

  function renderSongList(box, tracks, emptyText) {
    if (!tracks || !tracks.length) {
      box.innerHTML = `<div class="ne-msg">${esc(emptyText || '暂无歌曲')}</div>`;
      return;
    }
    const defCov = typeof window.DEFAULT_COVER === 'string' ? window.DEFAULT_COVER : '';
    const safeImgFn = typeof window.safeImg === 'function' ? window.safeImg : (u => u || '');
    box.innerHTML = tracks.map((t, i) => {
      const cov = safeImgFn(t.thumb || t.cover || '');
      const sub = `${esc(t.artist || '未知歌手')}${t.album ? ' · ' + esc(t.album) : ''}`;
      return `<div class="song-row" data-ne-idx="${i}">
        <div class="row-idx">${i + 1}</div>
        <img class="row-thumb" src="${cov ? esc(cov) : defCov}" loading="lazy" decoding="async" alt="">
        <div class="row-info">
          <div class="row-title">${esc(t.title)}</div>
          <div class="row-sub">${t.vip ? '<span class="tag">VIP</span>' : ''}<span class="tx">${sub}</span></div>
        </div>
        <div class="row-dur">${t.duration ? fmtTime(t.duration) : ''}</div>
      </div>`;
    }).join('');
  }

  async function playTracks(tracks, idx) {
    if (!tracks || !tracks.length) return;
    try {
      const r = await neApi('/api/music/play_tracks', { tracks, index: idx || 0, open_ui: false }, 12000);
      if (r && r.ok) {
        if (typeof window.poll === 'function') window.poll();
      } else {
        showToast((r && r.error) || '播放失败');
      }
    } catch (_) {
      showToast('播放请求失败');
    }
  }

  async function loadStatus() {
    try {
      const r = await neApi('/api/music/netease/status', null, 6000);
      if (r && r.ok) {
        neState.status = {
          logged_in: !!r.logged_in,
          user: r.user || null,
          quality: r.quality || 'exhigh',
          skip_trial: !!r.skip_trial,
        };
      }
    } catch (_) {}
  }

  async function renderSubView() {
    if (!viewEl) return;
    stopQrPoll();
    for (const c of viewEl.querySelectorAll('[data-ne-sub]')) {
      c.classList.toggle('active', c.dataset.neSub === neState.sub);
    }
    const bar = viewEl.querySelector('#neSubBar');
    const searchRow = viewEl.querySelector('#neSearchRow');
    const plRow = viewEl.querySelector('#nePlRow');
    const listBox = viewEl.querySelector('#neListBox');

    searchRow.style.display = neState.sub === 'search' ? 'flex' : 'none';
    plRow.style.display = (neState.sub === 'mine' || neState.sub === 'top') ? 'flex' : 'none';
    plRow.innerHTML = '';
    bar.innerHTML = '';

    if (neState.sub === 'account') {
      renderAccountPane(listBox);
      return;
    }

    if (neState.sub === 'search') {
      const inp = viewEl.querySelector('#neSearchInp');
      inp.value = neState.searchQuery;
      if (!neState.searchQuery) {
        listBox.innerHTML = '<div class="ne-msg">输入歌名或歌手，点击「搜索」在网易云曲库中查找</div>';
        return;
      }
      listBox.innerHTML = '<div class="ne-msg">正在搜索网易云曲库…</div>';
      try {
        const r = await neApi('/api/music/netease/search', { query: neState.searchQuery, limit: 30, page: 1 }, 12000);
        neState.tracks = (r && r.tracks) || [];
        bar.innerHTML = `<span class="sec-title">搜索「${esc(neState.searchQuery)}」(${neState.tracks.length})</span>` +
          (neState.tracks.length ? '<button type="button" class="ne-btn pri" id="nePlayAllBtn">播放全部</button>' : '');
        renderSongList(listBox, neState.tracks, r && r.error ? r.error : '没有找到相关歌曲');
      } catch (_) {
        listBox.innerHTML = '<div class="ne-msg">搜索网易云失败，请稍后重试</div>';
      }
      return;
    }

    if ((neState.sub === 'daily' || neState.sub === 'fm' || neState.sub === 'mine') && !neState.status.logged_in) {
      listBox.innerHTML = `<div class="ne-msg">该栏目需要登录网易云账号。<br><button type="button" class="ne-btn pri" id="neGoLoginBtn" style="margin-top:14px">去扫码登录</button></div>`;
      const goBtn = listBox.querySelector('#neGoLoginBtn');
      if (goBtn) goBtn.addEventListener('click', () => { neState.sub = 'account'; renderSubView(); });
      return;
    }

    if (neState.sub === 'daily' || neState.sub === 'fm') {
      const isFm = neState.sub === 'fm';
      listBox.innerHTML = `<div class="ne-msg">正在加载${isFm ? '私人 FM' : '每日推荐'}…</div>`;
      try {
        const r = await neApi(isFm ? '/api/music/netease/fm' : '/api/music/netease/daily', null, 12000);
        neState.tracks = (r && r.tracks) || [];
        bar.innerHTML = `<span class="sec-title">${isFm ? '私人 FM' : '每日推荐'} (${neState.tracks.length})</span>` +
          `<div style="display:flex;gap:8px">` +
          (isFm ? '<button type="button" class="ne-btn" id="neReloadSubBtn">换一批</button>' : '') +
          (neState.tracks.length ? '<button type="button" class="ne-btn pri" id="nePlayAllBtn">播放全部</button>' : '') +
          `</div>`;
        renderSongList(listBox, neState.tracks, (r && r.error) || '暂无推荐歌曲');
      } catch (_) {
        listBox.innerHTML = '<div class="ne-msg">加载失败，请稍后重试</div>';
      }
      return;
    }

    if (neState.sub === 'mine' || neState.sub === 'top') {
      const kind = neState.sub === 'top' ? 'top' : 'user';
      listBox.innerHTML = '<div class="ne-msg">正在读取歌单…</div>';
      try {
        const r = await neApi(`/api/music/netease/playlists?kind=${kind}`, null, 12000);
        neState.playlists = (r && r.playlists) || [];
        if (!neState.playlists.length) {
          listBox.innerHTML = `<div class="ne-msg">${esc((r && r.error) || '暂无歌单')}</div>`;
          return;
        }
        const safeImgFn = typeof window.safeImg === 'function' ? window.safeImg : (u => u || '');
        const defCov = typeof window.DEFAULT_COVER === 'string' ? window.DEFAULT_COVER : '';
        plRow.innerHTML = neState.playlists.map((p, idx) => {
          const cov = safeImgFn(p.cover || '');
          return `<div class="pl-card${idx === 0 ? ' active' : ''}" data-ne-pid="${esc(p.id)}">
            <div class="pl-cover"><img src="${cov ? esc(cov) : defCov}" loading="lazy" alt=""><span class="cnt">${p.count || 0}</span></div>
            <div class="pl-name">${esc(p.name)}</div>
          </div>`;
        }).join('');
        await loadPlaylistTracks(neState.playlists[0].id);
      } catch (_) {
        listBox.innerHTML = '<div class="ne-msg">读取歌单失败，请稍后重试</div>';
      }
    }
  }

  async function loadPlaylistTracks(pid) {
    if (!viewEl || !pid) return;
    const bar = viewEl.querySelector('#neSubBar');
    const listBox = viewEl.querySelector('#neListBox');
    for (const c of viewEl.querySelectorAll('#nePlRow .pl-card')) {
      c.classList.toggle('active', c.dataset.nePid === String(pid));
    }
    listBox.innerHTML = '<div class="ne-msg">正在加载歌单曲目…</div>';
    try {
      const r = await neApi(`/api/music/netease/playlist/${encodeURIComponent(pid)}`, null, 14000);
      neState.tracks = (r && r.tracks) || [];
      const plName = (r && r.playlist && r.playlist.name) || '网易云歌单';
      bar.innerHTML = `<span class="sec-title">${esc(plName)} (${neState.tracks.length})</span>` +
        (neState.tracks.length ? '<button type="button" class="ne-btn pri" id="nePlayAllBtn">播放全部</button>' : '');
      renderSongList(listBox, neState.tracks, (r && r.error) || '这个歌单暂时没有歌曲');
    } catch (_) {
      listBox.innerHTML = '<div class="ne-msg">读取歌单曲目失败</div>';
    }
  }

  function renderAccountPane(box) {
    const st = neState.status;
    const u = st.user;
    box.innerHTML = `<div class="ne-acc-box">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
        <div>
          <div class="sec-title">${st.logged_in ? esc((u && u.nickname) || '网易云用户') : '未登录网易云音乐'}</div>
          <div style="color:var(--muted);font-size:15px;margin-top:4px">${st.logged_in ? ((u && u.vip_type) ? '黑胶 VIP 已生效 · 可听高音质与每日推荐' : '普通账号已登录 · 支持歌单/日推/私人 FM') : '用手机网易云音乐 APP 扫码登录，支持同步歌单和每日推荐'}</div>
        </div>
        <div style="display:flex;gap:8px">
          <button type="button" class="ne-btn pri" id="neStartQrBtn">${st.logged_in ? '重新扫码' : '扫码登录'}</button>
          ${st.logged_in ? '<button type="button" class="ne-btn" id="neLogoutBtn">退出账号</button>' : ''}
        </div>
      </div>
      <div class="ne-qr-wrap" id="neQrWrap" style="display:none">
        <img class="ne-qr-img" id="neQrImg" alt="网易云登录二维码">
        <div>
          <div class="sec-title" id="neQrText">正在生成二维码…</div>
          <div style="color:var(--muted);font-size:15px;margin-top:6px">打开手机「网易云音乐 APP」扫一扫确认登录</div>
        </div>
      </div>
      <div class="ne-opt-row">
        <span>播放音质偏好</span>
        <select class="ne-sel" id="neQualSel">
          <option value="lossless"${st.quality === 'lossless' ? ' selected' : ''}>无损 FLAC（需黑胶 VIP）</option>
          <option value="exhigh"${st.quality === 'exhigh' ? ' selected' : ''}>极高 320k</option>
          <option value="higher"${st.quality === 'higher' ? ' selected' : ''}>较高 192k</option>
          <option value="standard"${st.quality === 'standard' ? ' selected' : ''}>标准 128k</option>
        </select>
      </div>
      <div class="ne-opt-row">
        <span>自动跳过 30 秒 VIP 试听</span>
        <button type="button" class="ne-btn${st.skip_trial ? ' pri' : ''}" id="neSkipTrialBtn">${st.skip_trial ? '已开启' : '已关闭'}</button>
      </div>
    </div>`;

    box.querySelector('#neStartQrBtn').addEventListener('click', startQrLogin);
    const outBtn = box.querySelector('#neLogoutBtn');
    if (outBtn) {
      outBtn.addEventListener('click', async () => {
        const r = await neApi('/api/music/netease/logout', {});
        if (r && r.ok) {
          await loadStatus();
          showToast('已退出网易云账号');
          renderAccountPane(box);
        }
      });
    }
    box.querySelector('#neQualSel').addEventListener('change', async e => {
      const r = await neApi('/api/music/netease/settings', { quality: e.target.value });
      if (r && r.ok) {
        neState.status.quality = r.quality;
        showToast('网易云音质设置已保存');
      }
    });
    box.querySelector('#neSkipTrialBtn').addEventListener('click', async () => {
      const next = !neState.status.skip_trial;
      const r = await neApi('/api/music/netease/settings', { skip_trial: next });
      if (r && r.ok) {
        neState.status.skip_trial = !!r.skip_trial;
        renderAccountPane(box);
        showToast(next ? '已开启自动跳过 30 秒试听' : '已关闭自动跳过试听');
      }
    });
  }

  async function startQrLogin() {
    stopQrPoll();
    const wrap = viewEl.querySelector('#neQrWrap');
    const img = viewEl.querySelector('#neQrImg');
    const txt = viewEl.querySelector('#neQrText');
    wrap.style.display = 'flex';
    txt.textContent = '正在获取二维码…';
    try {
      const r = await neApi('/api/music/netease/qr/create', {}, 10000);
      if (!r || !r.ok || !r.key) {
        txt.textContent = (r && r.error) || '生成二维码失败';
        return;
      }
      neState.qrKey = r.key;
      if (r.qr_data_url) img.src = r.qr_data_url;
      txt.textContent = '请用网易云 APP 扫码登录';
      neState.qrTimer = setInterval(async () => {
        if (!neState.qrKey) return;
        try {
          const chk = await neApi('/api/music/netease/qr/check', { key: neState.qrKey }, 8000, true);
          if (!chk || !chk.ok) return;
          txt.textContent = chk.message || '等待扫码';
          if (chk.code === 800) {
            stopQrPoll();
          } else if (chk.code === 803 && chk.logged_in) {
            stopQrPoll();
            await loadStatus();
            showToast('网易云音乐登录成功');
            neState.sub = 'daily';
            renderSubView();
          }
        } catch (_) {}
      }, 2500);
    } catch (_) {
      txt.textContent = '网络请求失败，请重试';
    }
  }

  function activateNeteaseTab() {
    const prevSwitch = window.__tsOrigSwitchTab;
    neState.active = true;
    for (const id of ['tabBtnMine', 'tabBtnQueue', 'tabBtnToplist', 'tabBtnRadio', 'tabBtnLibrary', 'tabBtnSearch', 'tabBtnAccount']) {
      const b = document.getElementById(id);
      if (b) b.classList.remove('active');
    }
    for (const id of ['viewMine', 'viewQueue', 'viewToplist', 'viewRadio', 'viewLibrary', 'viewSearch', 'viewAccount']) {
      const v = document.getElementById(id);
      if (v) v.classList.remove('active');
    }
    if (tabBtn) tabBtn.classList.add('active');
    if (viewEl) viewEl.classList.add('active');
    const pt = document.getElementById('pageTitle');
    if (pt) pt.textContent = '网易云音乐';
    if (typeof prevSwitch === 'function') {
      // keep existing keyboard/qr cleanup minimal
      if (typeof window.closeTouchKbd === 'function') {
        try { window.closeTouchKbd(); } catch (_) {}
      }
    }
    loadStatus().then(() => {
      if (!neState.status.logged_in && neState.sub === 'daily') neState.sub = 'top';
      renderSubView();
    });
  }

  function mount() {
    const rail = document.querySelector('nav.rail');
    const searchBtn = document.getElementById('tabBtnSearch');
    const rightPane = document.querySelector('main.right-pane');
    if (!rail || !rightPane || document.getElementById('tabBtnNetease')) return;
    injectMinimalStyle();

    tabBtn = document.createElement('button');
    tabBtn.type = 'button';
    tabBtn.className = 'tab-btn';
    tabBtn.id = 'tabBtnNetease';
    tabBtn.innerHTML = '<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>网易云';
    tabBtn.addEventListener('click', activateNeteaseTab);
    if (searchBtn) rail.insertBefore(tabBtn, searchBtn);
    else rail.appendChild(tabBtn);

    viewEl = document.createElement('section');
    viewEl.className = 'tab-view';
    viewEl.id = 'viewNetease';
    viewEl.innerHTML = `
      <div class="ne-top">
        <div class="chip-scroll">
          <button type="button" class="chip" data-ne-sub="daily">每日推荐</button>
          <button type="button" class="chip" data-ne-sub="fm">私人 FM</button>
          <button type="button" class="chip" data-ne-sub="mine">我的歌单</button>
          <button type="button" class="chip" data-ne-sub="top">热门歌单</button>
          <button type="button" class="chip" data-ne-sub="search">搜网易云</button>
          <button type="button" class="chip" data-ne-sub="account">账号设置</button>
        </div>
      </div>
      <div class="ne-search-row" id="neSearchRow" style="display:none">
        <input type="search" class="ne-search-inp" id="neSearchInp" maxlength="60" data-kb-lang="zh" enterkeyhint="search" placeholder="搜索网易云歌名或歌手…" autocomplete="off">
        <button type="button" class="ne-btn pri" id="neSearchGo">搜索</button>
      </div>
      <div class="pl-row" id="nePlRow" style="display:none"></div>
      <div class="ne-sub-bar" id="neSubBar"></div>
      <div class="ne-list" id="neListBox"></div>
    `;
    rightPane.appendChild(viewEl);

    viewEl.addEventListener('click', e => {
      const subBtn = e.target.closest('[data-ne-sub]');
      if (subBtn) {
        neState.sub = subBtn.dataset.neSub;
        renderSubView();
        return;
      }
      const plCard = e.target.closest('[data-ne-pid]');
      if (plCard) {
        loadPlaylistTracks(plCard.dataset.nePid);
        return;
      }
      const row = e.target.closest('[data-ne-idx]');
      if (row) {
        playTracks(neState.tracks, Number(row.dataset.neIdx));
        return;
      }
      if (e.target.closest('#nePlayAllBtn')) {
        playTracks(neState.tracks, 0);
        return;
      }
      if (e.target.closest('#neReloadSubBtn')) {
        renderSubView();
        return;
      }
      if (e.target.closest('#neSearchGo')) {
        neState.searchQuery = (viewEl.querySelector('#neSearchInp').value || '').trim();
        renderSubView();
      }
    });
    const neInp = viewEl.querySelector('#neSearchInp');
    neInp.addEventListener('focus', () => {
      if (window.ThinkSmartKeyboard && typeof window.ThinkSmartKeyboard.open === 'function') {
        try { window.ThinkSmartKeyboard.open(neInp); } catch (_) {}
      }
    });
    neInp.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !e.isComposing) {
        neState.searchQuery = (e.target.value || '').trim();
        if (typeof window.closeTouchKbd === 'function') { try { window.closeTouchKbd(); } catch (_) {} }
        renderSubView();
      }
    });

    if (typeof window.switchTab === 'function' && !window.__tsOrigSwitchTab) {
      window.__tsOrigSwitchTab = window.switchTab;
      window.switchTab = function wrappedSwitchTab(tab) {
        if (tab === 'netease') {
          activateNeteaseTab();
          return;
        }
        neState.active = false;
        stopQrPoll();
        if (tabBtn) tabBtn.classList.remove('active');
        if (viewEl) viewEl.classList.remove('active');
        return window.__tsOrigSwitchTab(tab);
      };
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();
