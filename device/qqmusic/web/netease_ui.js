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

  // Top-level let/const declarations in index.html live in the Global Lexical Environment, not on window.
  const getDefaultCover = () => (typeof DEFAULT_COVER === 'string' ? DEFAULT_COVER : '');
  const getCurMid = () => ((typeof state === 'object' && state && state.track && state.track.mid) || '');
  const getEqHtml = () => (typeof EQ_HTML === 'string' ? EQ_HTML : '<span class="eq"><b></b><b></b><b></b></span>');
  const learnTracks = items => {
    if (typeof kbLearn === 'function' && Array.isArray(items) && items.length) {
      try { kbLearn(items); } catch (_) {}
    }
  };

  function showToast(msg, ok = true) {
    if (typeof window.favHud === 'function') {
      window.favHud(String(msg || ''), ok, 2200, false);
    } else if (typeof tsBubble === 'function') {
      tsBubble(String(msg || ''));
    }
  }

  function hideTouchKeyboard() {
    const inp = viewEl && viewEl.querySelector('#neSearchInp');
    if (inp && document.activeElement === inp) inp.blur();
    const kb = window.ThinkSmartKeyboard;
    if (kb && typeof kb.hide === 'function') {
      try { kb.hide(); } catch (_) {}
    } else if (typeof window.closeTouchKbd === 'function') {
      try { window.closeTouchKbd(); } catch (_) {}
    }
  }

  function commitTouchKeyboard() {
    const kb = window.ThinkSmartKeyboard;
    if (kb && typeof kb.commit === 'function') {
      try { kb.commit(); } catch (_) {}
    }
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
#viewNetease .ne-top{display:block;flex-shrink:0;min-width:0;max-width:100%;margin-bottom:10px}
#viewNetease .ne-top>.chip-scroll{max-width:100%;min-width:0;scrollbar-width:none;-webkit-overflow-scrolling:touch}
#viewNetease .ne-top>.chip-scroll::-webkit-scrollbar{display:none}
#viewNetease .ne-sub-bar{display:flex;align-items:center;justify-content:space-between;gap:10px;margin:8px 0;flex-shrink:0}
#viewNetease .ne-search-row{display:flex;gap:8px;margin:8px 0;flex-shrink:0}
#viewNetease .ne-search-inp{flex:1 1 0;min-width:0;height:48px;padding:0 14px;border-radius:12px;border:1px solid var(--line);background:var(--panel-2);color:var(--text);font-size:16px;font-weight:400}
#viewNetease #nePlRow{-webkit-overflow-scrolling:touch;overscroll-behavior:contain;contain:layout paint}
#viewNetease .ne-list{flex:1 1 auto;min-height:0;overflow-y:auto;padding-bottom:18px;-webkit-overflow-scrolling:touch;overscroll-behavior:contain;contain:layout paint}
html.tskb-open #viewNetease .ne-list{padding-bottom:var(--tskb-height,316px)}
#viewNetease .ne-acc-box{display:flex;flex-direction:column;gap:14px;padding:18px;border-radius:18px;background:var(--panel);border:1px solid var(--line)}
#viewNetease .ne-qr-wrap{display:flex;align-items:center;gap:18px;flex-wrap:wrap}
#viewNetease .ne-qr-img{width:176px;height:176px;border-radius:12px;background:#ffffff;padding:8px;display:block}
#viewNetease .ne-btn{min-height:46px;padding:0 16px;border-radius:12px;background:var(--panel-2);border:1px solid var(--line);color:var(--text);font-size:15px;font-weight:700;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:6px}
#viewNetease .ne-btn.pri{background:var(--green);border-color:var(--green);color:var(--green-ink)}
#viewNetease .ne-msg{padding:26px 14px;text-align:center;color:var(--muted);font-size:16px;font-weight:400;line-height:24px}
#viewNetease .ne-opt-row{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 0;border-top:1px solid var(--line);font-size:15px;font-weight:400;flex-wrap:wrap}
#viewNetease .ne-seg{display:flex;flex-wrap:wrap;gap:6px}
#viewNetease .ne-seg-btn{min-height:44px;padding:0 13px;border-radius:10px;background:var(--panel-2);border:1px solid var(--line);color:var(--text);font-size:15px;font-weight:700;cursor:pointer}
#viewNetease .ne-seg-btn.active{background:var(--green);border-color:var(--green);color:var(--green-ink)}
@media (orientation: landscape){
  nav.rail{gap:2px;padding:6px 0;overflow-y:auto;scrollbar-width:none}
  nav.rail::-webkit-scrollbar{display:none}
  nav.rail>.home-btn:first-child{margin-bottom:2px}
  nav.rail .tab-btn,nav.rail .home-btn{min-height:50px;padding:4px 0;gap:2px;font-size:15px;line-height:18px}
  nav.rail .tab-btn svg.i,nav.rail .home-btn svg.i{width:22px;height:22px}
  nav.rail .rail-clock{font-size:18px;line-height:22px;margin-bottom:0}
}
`;
    document.head.appendChild(st);
  }

  const QUAL_OPTS = [
    { v: 'lossless', l: '无损' },
    { v: 'exhigh', l: '极高 320k' },
    { v: 'higher', l: '较高 192k' },
    { v: 'standard', l: '标准 128k' },
  ];

  const neState = {
    active: false,
    loadedOnce: false,
    sub: 'daily',
    status: { logged_in: false, user: null, quality: 'exhigh', skip_trial: false },
    tracks: [],
    playlists: [],
    searchQuery: '',
    searchPage: 1,
    searchHasMore: false,
    qrKey: '',
    qrTimer: null,
    qrDeadline: 0,
    qrInFlight: false,
  };

  let tabBtn = null;
  let viewEl = null;
  let subReqSeq = 0;
  let plReqSeq = 0;
  let qrReqSeq = 0;

  function stopQrPoll() {
    qrReqSeq++;
    if (neState.qrTimer) {
      clearInterval(neState.qrTimer);
      neState.qrTimer = null;
    }
    neState.qrKey = '';
    neState.qrDeadline = 0;
    neState.qrInFlight = false;
  }

  function renderSongList(box, tracks, emptyText, moreBtn = false) {
    if (!tracks || !tracks.length) {
      box.innerHTML = `<div class="ne-msg">${esc(emptyText || '暂无歌曲')}</div>`;
      return;
    }
    const defCov = getDefaultCover();
    const safeImgFn = typeof window.safeImg === 'function' ? window.safeImg : (u => u || '');
    const curMid = getCurMid();
    const eqHtml = getEqHtml();
    const rowsHtml = tracks.map((t, i) => {
      const cov = safeImgFn(t.thumb || t.cover || '');
      const sub = `${esc(t.artist || '未知歌手')}${t.album ? ' · ' + esc(t.album) : ''}`;
      const isCur = !!(curMid && t.mid && curMid === t.mid);
      return `<div class="song-row${isCur ? ' playing' : ''}" data-ne-idx="${i}" data-idx="${i}" data-mid="${esc(t.mid || '')}" data-title="${esc(t.title || '')}">
        <div class="row-idx">${isCur ? eqHtml : i + 1}</div>
        <img class="row-thumb" src="${cov ? esc(cov) : defCov}" loading="lazy" decoding="async" onerror="this.onerror=null;if(typeof DEFAULT_COVER==='string')this.src=DEFAULT_COVER" alt="">
        <div class="row-info">
          <div class="row-title">${esc(t.title)}</div>
          <div class="row-sub">${t.vip ? '<span class="tag">VIP</span>' : ''}<span class="tx">${sub}</span></div>
        </div>
        <div class="row-dur">${t.duration ? fmtTime(t.duration) : ''}</div>
      </div>`;
    }).join('');
    const moreHtml = moreBtn ? '<button type="button" class="list-more" id="neLoadMoreBtn">加载更多歌曲</button>' : '';
    box.innerHTML = rowsHtml + moreHtml;
    if (typeof window.syncEqState === 'function') window.syncEqState();
    learnTracks(tracks);
  }

  async function playTracks(tracks, idx) {
    if (!tracks || !tracks.length) return;
    if (typeof window.playCurrentList === 'function') {
      return window.playCurrentList(tracks, idx || 0);
    }
    try {
      const r = await neApi('/api/music/play_tracks', { tracks, index: idx || 0, open_ui: false }, 12000);
      if (r && r.ok) {
        if (typeof window.pollStatus === 'function') window.pollStatus(true);
      } else {
        showToast((r && r.error) || '播放失败', false);
      }
    } catch (_) {
      showToast('播放请求失败', false);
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
    const seq = ++subReqSeq;
    plReqSeq++;
    stopQrPoll();
    if (neState.sub !== 'search') hideTouchKeyboard();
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
        neState.tracks = [];
        neState.searchPage = 1;
        neState.searchHasMore = false;
        listBox.innerHTML = '<div class="ne-msg">输入歌名或歌手，点击「搜索」在网易云曲库中查找</div>';
        return;
      }
      neState.searchPage = 1;
      listBox.innerHTML = '<div class="ne-msg">正在搜索网易云曲库…</div>';
      try {
        const r = await neApi('/api/music/netease/search', { query: neState.searchQuery, limit: 25, page: 1 }, 12000);
        if (seq !== subReqSeq || neState.sub !== 'search') return;
        neState.tracks = (r && r.tracks) || [];
        neState.searchHasMore = !!(r && r.has_more);
        bar.innerHTML = `<span class="sec-title">搜索「${esc(neState.searchQuery)}」(${neState.tracks.length})</span>` +
          (neState.tracks.length ? '<button type="button" class="ne-btn pri" id="nePlayAllBtn">播放全部</button>' : '');
        renderSongList(listBox, neState.tracks, r && r.error ? r.error : '没有找到相关歌曲', neState.searchHasMore);
      } catch (_) {
        if (seq === subReqSeq) listBox.innerHTML = '<div class="ne-msg">搜索网易云失败，请稍后重试</div>';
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
        if (seq !== subReqSeq) return;
        neState.tracks = (r && r.tracks) || [];
        bar.innerHTML = `<span class="sec-title">${isFm ? '私人 FM' : '每日推荐'} (${neState.tracks.length})</span>` +
          `<div style="display:flex;gap:8px">` +
          (isFm ? '<button type="button" class="ne-btn" id="neReloadSubBtn">换一批</button>' : '') +
          (neState.tracks.length ? '<button type="button" class="ne-btn pri" id="nePlayAllBtn">播放全部</button>' : '') +
          `</div>`;
        renderSongList(listBox, neState.tracks, (r && r.error) || '暂无推荐歌曲');
      } catch (_) {
        if (seq === subReqSeq) listBox.innerHTML = '<div class="ne-msg">加载失败，请稍后重试</div>';
      }
      return;
    }

    if (neState.sub === 'mine' || neState.sub === 'top') {
      const kind = neState.sub === 'top' ? 'top' : 'user';
      listBox.innerHTML = '<div class="ne-msg">正在读取歌单…</div>';
      try {
        const r = await neApi(`/api/music/netease/playlists?kind=${kind}`, null, 12000);
        if (seq !== subReqSeq) return;
        neState.playlists = (r && r.playlists) || [];
        if (!neState.playlists.length) {
          listBox.innerHTML = `<div class="ne-msg">${esc((r && r.error) || '暂无歌单')}</div>`;
          return;
        }
        const safeImgFn = typeof window.safeImg === 'function' ? window.safeImg : (u => u || '');
        const defCov = getDefaultCover();
        plRow.innerHTML = neState.playlists.map((p, idx) => {
          const cov = safeImgFn(p.cover || '');
          return `<div class="pl-card${idx === 0 ? ' active' : ''}" data-ne-pid="${esc(p.id)}">
            <div class="pl-cover"><img src="${cov ? esc(cov) : defCov}" loading="lazy" onerror="this.onerror=null;if(typeof DEFAULT_COVER==='string')this.src=DEFAULT_COVER" alt=""><span class="cnt">${p.count || 0}</span></div>
            <div class="pl-name">${esc(p.name)}</div>
          </div>`;
        }).join('');
        await loadPlaylistTracks(neState.playlists[0].id);
      } catch (_) {
        if (seq === subReqSeq) listBox.innerHTML = '<div class="ne-msg">读取歌单失败，请稍后重试</div>';
      }
    }
  }

  async function loadMoreSearch(btn) {
    if (!neState.searchQuery || !neState.searchHasMore || btn.disabled) return;
    const seq = subReqSeq;
    const nextPage = neState.searchPage + 1;
    btn.disabled = true;
    btn.textContent = '加载中…';
    try {
      const r = await neApi('/api/music/netease/search', { query: neState.searchQuery, limit: 25, page: nextPage }, 12000);
      if (seq !== subReqSeq || neState.sub !== 'search') return;
      const more = (r && r.tracks) || [];
      if (more.length) {
        const seen = new Set(neState.tracks.map(t => t.mid));
        for (const t of more) {
          if (!seen.has(t.mid)) {
            seen.add(t.mid);
            neState.tracks.push(t);
          }
        }
        neState.searchPage = nextPage;
      }
      neState.searchHasMore = !!(r && r.has_more && more.length);
      const bar = viewEl.querySelector('#neSubBar');
      const listBox = viewEl.querySelector('#neListBox');
      bar.innerHTML = `<span class="sec-title">搜索「${esc(neState.searchQuery)}」(${neState.tracks.length})</span>` +
        (neState.tracks.length ? '<button type="button" class="ne-btn pri" id="nePlayAllBtn">播放全部</button>' : '');
      const y = listBox.scrollTop;
      renderSongList(listBox, neState.tracks, '没有找到相关歌曲', neState.searchHasMore);
      listBox.scrollTop = y;
    } catch (_) {
      btn.disabled = false;
      btn.textContent = '加载更多歌曲';
    }
  }

  async function loadPlaylistTracks(pid) {
    if (!viewEl || !pid) return;
    const seq = ++plReqSeq;
    const bar = viewEl.querySelector('#neSubBar');
    const listBox = viewEl.querySelector('#neListBox');
    for (const c of viewEl.querySelectorAll('#nePlRow .pl-card')) {
      c.classList.toggle('active', c.dataset.nePid === String(pid));
    }
    listBox.innerHTML = '<div class="ne-msg">正在加载歌单曲目…</div>';
    try {
      const r = await neApi(`/api/music/netease/playlist/${encodeURIComponent(pid)}`, null, 14000);
      if (seq !== plReqSeq || (neState.sub !== 'mine' && neState.sub !== 'top')) return;
      neState.tracks = (r && r.tracks) || [];
      const plName = (r && r.playlist && r.playlist.name) || '网易云歌单';
      bar.innerHTML = `<span class="sec-title">${esc(plName)} (${neState.tracks.length})</span>` +
        (neState.tracks.length ? '<button type="button" class="ne-btn pri" id="nePlayAllBtn">播放全部</button>' : '');
      renderSongList(listBox, neState.tracks, (r && r.error) || '这个歌单暂时没有歌曲');
    } catch (_) {
      if (seq === plReqSeq) listBox.innerHTML = '<div class="ne-msg">读取歌单曲目失败</div>';
    }
  }

  function renderAccountPane(box) {
    stopQrPoll();
    const st = neState.status;
    const u = st.user;
    const qualBtns = QUAL_OPTS.map(o =>
      `<button type="button" class="ne-seg-btn${st.quality === o.v ? ' active' : ''}" data-ne-qual="${o.v}">${o.l}</button>`
    ).join('');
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
        <div class="ne-seg" id="neQualSeg">${qualBtns}</div>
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
    box.querySelector('#neQualSeg').addEventListener('click', async e => {
      const btn = e.target.closest('[data-ne-qual]');
      if (!btn) return;
      const q = btn.dataset.neQual;
      if (q === neState.status.quality) return;
      const r = await neApi('/api/music/netease/settings', { quality: q });
      if (r && r.ok) {
        neState.status.quality = r.quality;
        renderAccountPane(box);
        showToast('网易云音质设置已保存');
      } else {
        showToast((r && r.error) || '保存失败', false);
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
    const mySeq = ++qrReqSeq;
    const wrap = viewEl.querySelector('#neQrWrap');
    const img = viewEl.querySelector('#neQrImg');
    const txt = viewEl.querySelector('#neQrText');
    if (!wrap || !img || !txt) return;
    wrap.style.display = 'flex';
    img.removeAttribute('src');
    txt.textContent = '正在获取二维码…';
    try {
      const r = await neApi('/api/music/netease/qr/create', {}, 10000);
      if (mySeq !== qrReqSeq || !neState.active || neState.sub !== 'account') return;
      if (!r || !r.ok || !r.key) {
        txt.textContent = (r && r.error) || '生成二维码失败';
        return;
      }
      neState.qrKey = r.key;
      neState.qrDeadline = Date.now() + 180000;
      if (r.qr_data_url) img.src = r.qr_data_url;
      txt.textContent = '请用网易云 APP 扫码登录';
      neState.qrTimer = setInterval(async () => {
        if (mySeq !== qrReqSeq || !neState.qrKey || !neState.active || neState.sub !== 'account') {
          stopQrPoll();
          return;
        }
        if (document.hidden) return;
        if (Date.now() > neState.qrDeadline) {
          stopQrPoll();
          txt.textContent = '二维码已过期，请点上方按钮刷新';
          return;
        }
        if (neState.qrInFlight) return;
        neState.qrInFlight = true;
        try {
          const chk = await neApi('/api/music/netease/qr/check', { key: neState.qrKey }, 8000, true);
          if (mySeq !== qrReqSeq) return;
          if (!chk || !chk.ok) return;
          txt.textContent = chk.message || '等待扫码';
          if (chk.code === 800) {
            stopQrPoll();
          } else if (chk.code === 803) {
            stopQrPoll();
            if (chk.logged_in) {
              await loadStatus();
              showToast('网易云音乐登录成功');
              neState.sub = 'daily';
              renderSubView();
            }
          }
        } catch (_) {
        } finally {
          neState.qrInFlight = false;
        }
      }, 2500);
    } catch (_) {
      if (mySeq === qrReqSeq) txt.textContent = '网络请求失败，请重试';
    }
  }

  function activateNeteaseTab(forceSub = '') {
    // Delegate cleanup & currentTab update to index.html's original switchTab first (stops QQ QR & saverHold).
    if (typeof window.__tsOrigSwitchTab === 'function') {
      try { window.__tsOrigSwitchTab('netease'); } catch (_) {}
    } else {
      for (const id of ['tabBtnMine', 'tabBtnQueue', 'tabBtnToplist', 'tabBtnRadio', 'tabBtnLibrary', 'tabBtnSearch', 'tabBtnAccount']) {
        const b = document.getElementById(id);
        if (b) b.classList.remove('active');
      }
      for (const id of ['viewMine', 'viewQueue', 'viewToplist', 'viewRadio', 'viewLibrary', 'viewSearch', 'viewAccount']) {
        const v = document.getElementById(id);
        if (v) v.classList.remove('active');
      }
    }
    neState.active = true;
    if (tabBtn) tabBtn.classList.add('active');
    if (viewEl) viewEl.classList.add('active');
    const pt = document.getElementById('pageTitle');
    if (pt) pt.textContent = '网易云音乐';
    hideTouchKeyboard();

    const prevLogged = neState.status.logged_in;
    const enterSubSeq = subReqSeq;
    const firstEnter = !neState.loadedOnce;
    if (forceSub) neState.sub = forceSub;
    loadStatus().then(() => {
      if (!neState.active || subReqSeq !== enterSubSeq) return;
      neState.loadedOnce = true;
      if (forceSub) {
        renderSubView();
        return;
      }
      if (firstEnter) {
        if (!neState.status.logged_in && neState.sub === 'daily') neState.sub = 'top';
        renderSubView();
      } else if (neState.status.logged_in !== prevLogged) {
        if (!neState.status.logged_in && (neState.sub === 'daily' || neState.sub === 'fm' || neState.sub === 'mine')) neState.sub = 'top';
        renderSubView();
      }
    });
  }

  function submitSearch() {
    commitTouchKeyboard();
    const inp = viewEl && viewEl.querySelector('#neSearchInp');
    neState.searchQuery = ((inp && inp.value) || '').trim();
    hideTouchKeyboard();
    renderSubView();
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
    tabBtn.addEventListener('click', () => {
      if (typeof window.switchTab === 'function') window.switchTab('netease');
      else activateNeteaseTab();
    });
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

    const searchGo = viewEl.querySelector('#neSearchGo');
    searchGo.addEventListener('pointerdown', e => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      e.preventDefault();
      submitSearch();
    });
    viewEl.addEventListener('click', e => {
      const t = e.target instanceof Element ? e.target : e.target && e.target.parentElement;
      if (!t) return;
      const subBtn = t.closest('[data-ne-sub]');
      if (subBtn) {
        neState.sub = subBtn.dataset.neSub;
        renderSubView();
        return;
      }
      const plCard = t.closest('[data-ne-pid]');
      if (plCard) {
        loadPlaylistTracks(plCard.dataset.nePid);
        return;
      }
      const moreBtn = t.closest('#neLoadMoreBtn');
      if (moreBtn) {
        loadMoreSearch(moreBtn);
        return;
      }
      const row = t.closest('[data-ne-idx]');
      if (row) {
        playTracks(neState.tracks, Number(row.dataset.neIdx));
        return;
      }
      if (t.closest('#nePlayAllBtn')) {
        playTracks(neState.tracks, 0);
        return;
      }
      if (t.closest('#neReloadSubBtn')) {
        renderSubView();
        return;
      }
      if (t.closest('#neSearchGo')) {
        if (!e.detail) submitSearch();
      }
    });
    const neInp = viewEl.querySelector('#neSearchInp');
    neInp.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !e.isComposing) {
        e.preventDefault();
        submitSearch();
      }
    });

    document.addEventListener('visibilitychange', () => {
      if (document.hidden) stopQrPoll();
    });
    window.addEventListener('message', e => {
      if (e.source !== window.parent) return;
      if (e.origin !== 'http://127.0.0.1:8090' && e.origin !== 'http://localhost:8090') return;
      const d = e.data;
      if (!d || typeof d !== 'object') return;
      if (d.ts === 'sub' && !d.visible) {
        stopQrPoll();
        hideTouchKeyboard();
      }
    });

    window.openNeteaseMine = () => activateNeteaseTab('mine');

    if (typeof window.switchTab === 'function' && !window.__tsOrigSwitchTab) {
      window.__tsOrigSwitchTab = window.switchTab;
      window.switchTab = function wrappedSwitchTab(tab) {
        if (tab === 'netease') {
          activateNeteaseTab();
          return;
        }
        neState.active = false;
        stopQrPoll();
        hideTouchKeyboard();
        if (tabBtn) tabBtn.classList.remove('active');
        if (viewEl) viewEl.classList.remove('active');
        return window.__tsOrigSwitchTab(tab);
      };
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();
