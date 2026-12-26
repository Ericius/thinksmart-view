document.currentScript.mountHomePart = function (part, photoCore) {
'use strict';
const { pfInflightImgs, pfAbortInflight, pfIsPortraitScreen, pfPhotoUrl, pfShuffle, pfPhotoOri, pfPairUp, pfMemoryYears, pfBuildSlides, pfPreload, pfMakeBackdrop, pfFmtTaken, tsFrostFree, tsFrostGrainUrl } = photoCore;
const container = $('photoFramePage');
container.className = 'pf-page pf-kb';
container.innerHTML = `
  <div class="pf-stage" id="pfStage" data-own-drag="1">
    <div class="pf-layer" id="pfLayerA"></div>
    <div class="pf-layer" id="pfLayerB"></div>
  </div>
  <div class="pf-scrim" aria-hidden="true"></div>
  <div class="pf-pause-badge" id="pfPauseBadge"><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5v14M15 5v14"/></svg>已暂停轮播</div>
  <div class="pf-hud" id="pfHud">
    <div class="pf-clock-box" id="pfClockBox">
      <div class="pf-time num" id="pfTime">--:--</div>
      <div class="pf-meta"><span id="pfDate"></span><span id="pfWx"></span></div>
    </div>
    <div class="pf-cap-box" id="pfCapBox">
      <div class="pf-mem" id="pfMem" hidden></div>
      <div class="pf-cap" id="pfCap"></div>
      <div class="pf-sub" id="pfSub" hidden></div>
    </div>
  </div>
  <div class="pf-empty" id="pfEmpty">
    <div class="pf-empty-ico"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="8.5" cy="9.5" r="1.8"/><path d="M21 15l-5-5-6 6-2.5-2.5L3 18"/></svg></div>
    <h3 id="pfEmptyH">相框里还没有照片</h3>
    <p id="pfEmptyP">上传家庭照片或连接 NAS 文件夹后，这里会自动开始轮播：竖图两张并排，横图满屏，还会提醒「那年今日」。</p>
    <div class="pf-empty-steps" id="pfEmptySteps"><span><b>1</b>手机或电脑打开管理后台</span><span><b>2</b>「电子相框」里上传照片或连 NAS</span><span><b>3</b>回到这里自动播放</span></div>
    <div style="display:flex;gap:12px;justify-content:center;flex-wrap:wrap"><button class="pf-btn main" id="pfEmptyAll" type="button" hidden>切回全部照片</button><button class="pf-btn" id="pfEmptyClose" type="button">返回主页</button></div>
  </div>
  <div class="pf-top" id="pfTopBar">
    <button class="pf-btn" id="pfBackBtn" type="button"><svg class="i" viewBox="0 0 24 24"><path d="M15 18l-6-6 6-6"/></svg>主页</button>
    <button class="pf-btn" id="pfAlbumBtn" type="button"><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="8.5" cy="9.5" r="1.6"/><path d="M21 15l-4.8-4.8-5.7 5.7-2.4-2.4L3 18"/></svg><span id="pfAlbumTxt">全部照片</span><svg class="i pf-chev" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></button>
    <span class="pf-spacer"></span>
    <span class="pf-count num" id="pfCount"></span>
    <button class="pf-btn" id="pfFitBtn" type="button"><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="8" height="14" rx="2"/><rect x="13" y="5" width="8" height="14" rx="2"/></svg><span id="pfFitTxt">智能双拼</span></button>
  </div>
  <div class="pf-albums" id="pfAlbumDrawer"></div>
  <div class="pf-albums pf-pick" id="pfPick"></div>
  <div class="pf-bot" id="pfBotBar">
    <button class="pf-btn" id="pfPrevBtn" type="button"><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 18l-6-6 6-6"/></svg>上一张</button>
    <button class="pf-btn main" id="pfPlayBtn" type="button"><svg class="i pf-ic-pause" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5v14M15 5v14"/></svg><svg class="i pf-ic-play" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5l11 7-11 7z"/></svg><span id="pfPlayTxt">暂停</span></button>
    <button class="pf-btn" id="pfNextBtn" type="button">下一张<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18l6-6-6-6"/></svg></button>
    <i class="pf-bot-sep" aria-hidden="true"></i>
    <button class="pf-btn" id="pfFavBtn" type="button"><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20s-7-4.4-9.2-8.6A5 5 0 0 1 12 6a5 5 0 0 1 9.2 5.4C19 15.6 12 20 12 20z"/></svg><span id="pfFavTxt">收藏</span></button>
    <button class="pf-btn" id="pfHideBtn" type="button"><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3l18 18"/><path d="M10.6 6.1A9.6 9.6 0 0 1 12 6c5 0 9 6 9 6a17 17 0 0 1-3.1 3.6M6.6 6.6C4.3 8.1 3 12 3 12s4 6 9 6a9 9 0 0 0 4.4-1.2"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>隐藏</button>
  </div>
`;
container.hidden = false;
part.cleanup(() => {
  container.hidden = true;
  container.className = '';
  container.textContent = '';
});
/* ---------- Digital Photo Frame Gallery ---------- */
let pfRev = 0, pfPhotos = [], pfAlbums = [], pfSlides = [], pfIdx = 0, pfShownItems = [];
let pfSettings = { interval: 15, order: 'shuffle', fit_mode: 'collage', active_album: '', show_clock: true, show_weather: true, show_caption: true, ken_burns: true };
let pfPaused = false, pfTimer = 0, pfClockT = 0, pfCtlT = 0, pfActiveSlot = 0, pfRenderGen = 0, pfLoadGen = 0;
let pfLoading = false, pfFetching = false, pfLoadStartedAt = 0, pfLastAdvanceAt = 0, pfMetaPollT = 0, pfLoadRetryT = 0;
let pfNeedRelayout = false, pfFailedCurrent = false, pfMutating = 0, pfResetStagePtr = null;
let pfReady = new Map(), pfSeenRev = 0, pfTotal = 0, pfFavTotal = 0;
let pfLoadCtl = null, pfPrefetchCtl = null;
const PF_FIT_LABELS = { collage: '智能双拼', blur: '完整显示', cover: '全屏铺满' };
const PF_FIT_CYCLE = ['collage', 'blur', 'cover'];
function pfAbortFetches() {
  if (pfLoadCtl) { try { pfLoadCtl.abort(); } catch (_) {} pfLoadCtl = null; }
  if (pfPrefetchCtl) { try { pfPrefetchCtl.abort(); } catch (_) {} pfPrefetchCtl = null; }
}
function pfDropReadyEntry(ent) {
  if (!ent) return;
  ent.dropped = true;
  try { if (ent.ctl) ent.ctl.abort(); } catch (_) {}
  if (ent.img) { try { ent.img.src = ''; } catch (_) {} ent.img = null; }
}
function pfClearReady() {
  for (const ent of pfReady.values()) pfDropReadyEntry(ent);
  pfReady.clear();
}
function pfCheckPendingRev() {
  if (pfMutating === 0 && pfOpen() && visible && !document.hidden && pfSeenRev && pfSeenRev !== pfRev && !pfFetching) {
    pfLoadData(true);
  }
}
async function pfPostJson(url, body, timeoutMs = 10000) {
  const ctl = new AbortController();
  const to = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: ctl.signal });
    const d = r.ok ? await r.json().catch(() => null) : null;
    return { ok: !!(r.ok && d && d.ok !== false), d };
  } catch (_) {
    return { ok: false, d: null };
  } finally {
    clearTimeout(to);
  }
}
function pfOpen() { return !!$('photoFramePage')?.classList.contains('show'); }
// 清单、方向或摆法变了要重新排：正在看的照片留在原处，看过的还在前面，没看的顺序不变，新来的照片接着就放。
// 以前是整个重新洗牌：隐藏一张、转一下屏幕，后面就全换了一遍。hold：屏幕上这一组原样留着，不重新配对
function pfArrange({ reshuffle = false, hold = false } = {}) {
  const mode = pfSettings.fit_mode, byId = new Map(pfPhotos.map(p => [p.id, p]));
  const flat = list => list.flatMap(sl => sl.items.map(p => p.id)).filter(id => byId.has(id));
  const pack = ids => { const list = ids.map(id => byId.get(id)); return mode === 'collage' ? pfPairUp(list) : list.map(p => ({ mode, items: [p] })); };
  const cur = pfShownItems.map(p => p.id).filter(id => byId.has(id)), seen = new Set(flat(pfSlides.slice(0, pfIdx)));
  let line = pfPhotos.map(p => p.id);
  if (pfSettings.order === 'shuffle') {
    const known = reshuffle ? [] : flat(pfSlides), old = new Set(known);
    line = pfShuffle(line.filter(id => !old.has(id))).concat(known);
  }
  line = line.filter(id => !cur.includes(id));
  const head = pack(line.filter(id => seen.has(id))), rest = line.filter(id => !seen.has(id));
  const now = hold && cur.length ? [{ mode, ...pfSlides[pfIdx], items: cur.map(id => byId.get(id)) }] : [];
  pfSlides = head.concat(now, pack(now.length ? rest : cur.concat(rest)));
  pfIdx = head.length;
}
// 大屏的浏览器为了省内存关了缓存，取回来的照片没人拿着就丢：下一组先取好攥着，轮到它直接放上去，不用再取一遍、再解一遍
function pfPausePrefetch() {
  pfClearReady();
  clearTimeout(pfMetaPollT); pfMetaPollT = 0;
  if (pfPrefetchCtl) { pfPrefetchCtl.abort(); pfPrefetchCtl = null; }
}
function pfHoldNext() {
  if (pfPaused || !visible || document.hidden || !pfOpen()) return pfClearReady();
  const keep = new Map(), nxt = pfSlides[pfIdx + 1];
  for (const p of (nxt ? nxt.items : [])) {
    const u = pfPhotoUrl(p);
    let ent = pfReady.get(u);
    if (!ent) {
      const ctl = typeof AbortController === 'function' ? new AbortController() : null;
      ent = { ctl, img: null, dropped: false, taken: false, promise: null };
      ent.promise = pfPreload(u, 12000, false, ctl ? ctl.signal : null).then(r => {
        if (r && r.ok && r.img) {
          if (ent.dropped) {
            try { r.img.src = ''; } catch (_) {}
            return { ok: false, w: 0, h: 0, img: null, timedOut: false };
          }
          if (!ent.taken) ent.img = r.img;
        }
        return r;
      });
    }
    keep.set(u, ent);
  }
  for (const [u, ent] of pfReady.entries()) {
    if (!keep.has(u)) {
      ent.dropped = true;
      try { if (ent.ctl) ent.ctl.abort(); } catch (_) {}
      if (ent.img) { try { ent.img.src = ''; } catch (_) {} ent.img = null; }
    }
  }
  pfReady = keep;
}
async function pfTake(u, gen) {
  const ent = pfReady.get(u);
  pfReady.delete(u);
  const stale = () => (gen !== undefined && typeof pfRenderGen === 'number' && gen !== pfRenderGen)
    || (typeof pfOpen === 'function' && !pfOpen())
    || (typeof visible === 'boolean' && !visible);
  if (ent) {
    ent.taken = true;
    const hasInflight = typeof pfInflightImgs !== 'undefined' && pfInflightImgs;
    const abortHeld = () => { ent.dropped = true; try { if (ent.ctl) ent.ctl.abort(); } catch (_) {} };
    if (hasInflight) pfInflightImgs.add(abortHeld);
    try {
      const r = await ent.promise;
      ent.img = null;
      if (stale()) {
        if (r && r.img) { try { r.img.src = ''; } catch (_) {} }
        return { ok: false, w: 0, h: 0, img: null, timedOut: false };
      }
      if (r && r.ok && r.img) return r;
    } finally {
      if (hasInflight) pfInflightImgs.delete(abortHeld);
    }
  }
  if (stale()) return { ok: false, w: 0, h: 0, img: null, timedOut: false };
  return pfPreload(u, 18000, true);
}
function pfClearLayer(el) {
  if (!el) return;
  try {
    el.querySelectorAll('canvas').forEach(c => { c.width = 0; c.height = 0; });
    el.querySelectorAll('img').forEach(im => { im.onload = null; im.onerror = null; im.removeAttribute('src'); });
  } catch (_) {}
  el.innerHTML = '';
  el.className = 'pf-layer';
  el.removeAttribute('style');
}
let pfClearT = 0, pfKbStep = 0;
const pfBgCss = bg => `background:radial-gradient(ellipse at 50% 45%,${esc(bg)} 0%,#0b0d14 78%,#06080d 100%)`;
function pfRebuildFutureSlides() {
  if (pfSettings.fit_mode !== 'collage' || pfIdx + 1 >= pfSlides.length) return;
  const rem = [];
  for (let i = pfIdx + 1; i < pfSlides.length; i++) {
    for (const p of (pfSlides[i].items || [])) rem.push(p);
  }
  pfSlides = pfSlides.slice(0, pfIdx + 1).concat(pfPairUp(rem));
  pfSyncControls();
}
function pfMergeRemoteMeta(metaMap) {
  if (!metaMap || typeof metaMap !== 'object') return false;
  let updated = false;
  for (const p of pfPhotos) {
    const m = metaMap[p.id];
    if (!m) continue;
    if (m.w) p.w = m.w;
    if (m.h) p.h = m.h;
    if (m.orientation && p.orientation !== m.orientation) { p.orientation = m.orientation; updated = true; }
    if (m.bg_color && m.bg_color !== '#12151f') p.bg_color = m.bg_color;
    if (m.taken_at && !p.taken_at) p.taken_at = m.taken_at;
  }
  if (updated) pfRebuildFutureSlides();
  if (pfShownItems.some(p => metaMap[p.id])) pfRenderSlideMeta(pfShownItems);
  return updated;
}
function pfCollectUpcomingRemoteIds(startIdx, maxCount = 4) {
  const ids = [], seen = new Set();
  const n = pfSlides.length;
  if (!n) return ids;
  for (let off = 0; off < Math.min(n, 2) && ids.length < maxCount; off++) {
    const sl = pfSlides[(startIdx + off) % n];
    for (const p of (sl.items || [])) {
      if (p.remote && !seen.has(p.id)) {
        seen.add(p.id);
        ids.push(p.id);
        if (ids.length >= maxCount) break;
      }
    }
  }
  return ids;
}
async function pfPrefetchWindow(startIdx, waitFirst = false, followUpsLeft = 2) {
  const ids = pfCollectUpcomingRemoteIds(startIdx);
  if (!ids.length || !pfOpen() || !visible || document.hidden) return null;
  if (pfPrefetchCtl) { try { pfPrefetchCtl.abort(); } catch (_) {} }
  const ctl = pfPrefetchCtl = new AbortController();
  const to = setTimeout(() => ctl.abort(), 10000);
  try {
    const r = await fetch('/api/home/photos/prefetch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids, wait_first: !!waitFirst }),
      signal: ctl.signal,
    });
    if (!r.ok || !pfOpen() || pfPrefetchCtl !== ctl) return null;
    const d = await r.json();
    if (!pfOpen() || pfPrefetchCtl !== ctl) return null;
    if (d && d.meta) pfMergeRemoteMeta(d.meta);
    const remFollow = typeof followUpsLeft === 'number' ? followUpsLeft : (followUpsLeft ? 2 : 0);
    if (remFollow > 0 && pfOpen() && visible && !document.hidden && d && Number(d.unknown_count) > 0 && !pfMetaPollT) {
      pfMetaPollT = setTimeout(() => {
        pfMetaPollT = 0;
        if (pfOpen() && visible && !document.hidden) pfPrefetchWindow(pfIdx + 1, false, remFollow - 1);
      }, 2600);
    }
    return d;
  } catch (_) {
    return null;
  } finally {
    clearTimeout(to);
    if (pfPrefetchCtl === ctl) pfPrefetchCtl = null;
  }
}
function pfUpdateHudClock() {
  if (!pfOpen()) return;
  syncSaverHold();
  const d = new Date();
  const wk = ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六'];
  const clk = !!pfSettings.show_clock, nowS = d.getTime() / 1000;      // 时钟和天气是两个开关，关掉时钟天气还在
  setText($('pfTime'), clk ? `${pad(d.getHours())}:${pad(d.getMinutes())}` : '');
  setText($('pfDate'), clk ? `${d.getMonth() + 1}月${d.getDate()}日 ${wk[d.getDay()]}` : '');
  const wxOk = pfSettings.show_weather && pluginOn('weather') && (saverMeta.wxText || saverMeta.wxTemp) && !(saverMeta.wxAt && nowS - saverMeta.wxAt > 10800);
  const wx = wxOk ? `${saverMeta.wxText || ''}${saverMeta.wxTemp ? ' ' + saverMeta.wxTemp + '°' : ''}`.trim() : '';
  setText($('pfWx'), wx);
  setDisp($('pfClockBox'), clk || wx ? '' : 'none');
  const slot = Math.floor(d.getTime() / 180000);
  const hud = $('pfHud');
  if (hud) {
    hud.style.setProperty('--pf-dx', (((slot * 5) % 11) - 5) + 'px');
    hud.style.setProperty('--pf-dy', (((slot * 3) % 7) - 3) + 'px');
  }
  // 播放看门狗：避免任何单次图片超时、网络抖动或后台刷新异常导致轮播永久卡停
  if (visible && !document.hidden && !pfPaused && !pfFetching && !pfNeedRelayout) {
    if (pfSlides.length > 1) {
      const ivMs = Math.max(5, Math.min(300, Number(pfSettings.interval) || 15)) * 1000;
      const nowMs = monoNow();
      if (pfLoading && pfLoadStartedAt && (nowMs - pfLoadStartedAt) > 32000) {
        pfLoading = false;
        pfAbortInflight();
        pfShowSlide(pfIdx + 1, 0, 1);
      } else if (!pfTimer && !pfLoading) {
        if (pfLastAdvanceAt && (nowMs - pfLastAdvanceAt) >= ivMs) pfShowSlide(pfIdx + 1, 0, 1);
        else pfScheduleNext();
      }
    } else if (pfSlides.length === 1 && pfFailedCurrent && !pfTimer && !pfLoading) {
      pfShowSlide(pfIdx, 0, 1);
    }
  }
}
function pfCurrentSlide() { return pfSlides.length ? pfSlides[((pfIdx % pfSlides.length) + pfSlides.length) % pfSlides.length] : null; }
function pfActiveItems() {
  return pfShownItems.length ? pfShownItems : [];
}
function pfSyncControls() {
  const page = $('photoFramePage');
  if (!page) return;
  page.classList.toggle('pf-paused', pfPaused);
  page.classList.toggle('pf-kb', !!pfSettings.ken_burns);
  page.classList.toggle('pf-empty-on', !pfSlides.length);
  setText($('pfPlayTxt'), pfPaused ? '继续' : '暂停');
  setText($('pfFitTxt'), PF_FIT_LABELS[pfSettings.fit_mode] || '智能双拼');
  const alb = pfSettings.active_album || '';
  let albLabel = '全部照片';
  if (alb === '__fav__') albLabel = '精选收藏';
  else if (alb) {
    const f = pfAlbums.find(a => a.id === alb);
    if (f) albLabel = f.name;
  }
  setText($('pfAlbumTxt'), albLabel);
  const albBtn = $('pfAlbumBtn');
  if (albBtn) albBtn.setAttribute('aria-expanded', $('pfAlbumDrawer')?.classList.contains('show') ? 'true' : 'false');
  setText($('pfCount'), pfSlides.length ? `${(pfIdx % pfSlides.length) + 1} / ${pfSlides.length}` : '');
  const items = pfActiveItems();
  const favBtn = $('pfFavBtn');
  if (favBtn) {
    const isFav = items.length > 0 && items.every(p => p.favorite);
    favBtn.classList.toggle('on', isFav);
    favBtn.setAttribute('aria-pressed', isFav ? 'true' : 'false');
    setText($('pfFavTxt'), isFav ? '已收藏' : '收藏');
  }
}
// 说明、日期（两张不一样就都写）、那年今日；只有一个相册在放时不用报它的名字。屏保相框 svpRenderMeta 是同一套规则
function pfRenderSlideMeta(items) {
  const capBox = $('pfCapBox');
  if (!capBox) return;
  const list = pfSettings.show_caption ? (items || []) : [], uniq = f => Array.from(new Set(list.map(f).filter(Boolean)));
  const caps = uniq(p => (p.caption || '').trim()).join(' / '), days = uniq(p => pfFmtTaken(p.taken_at)).join(' / ');
  const mem = Math.max(0, ...list.map(pfMemoryYears)), one = pfSettings.active_album && pfSettings.active_album !== '__fav__';
  const alb = list.length && !one && pfAlbums.filter(x => x.count > 0).length > 1 ? pfAlbums.find(x => x.id === list[0].album) : null;
  const sub = [days, (alb && alb.name) || ''].filter(Boolean).join(' · ');
  setText($('pfCap'), caps);
  const subEl = $('pfSub'), memEl = $('pfMem');
  if (subEl) { subEl.hidden = !sub; setText(subEl, sub); }
  if (memEl) { memEl.hidden = !mem; setText(memEl, mem ? `那年今日 · ${mem} 年前` : ''); }
  setDisp(capBox, (caps || sub || mem) ? '' : 'none');
}
// 没有照片可放时说清楚是哪一种：整个相框是空的，还是选的这个相册是空的
function pfFillEmpty() {
  const alb = pfSettings.active_album || '', picked = alb && pfTotal > 0, name = (pfAlbums.find(a => a.id === alb) || {}).name || '这个相册';
  setText($('pfEmptyH'), !picked ? '相框里还没有照片' : (alb === '__fav__' ? '还没有收藏的照片' : `「${name}」里还没有照片`));
  setText($('pfEmptyP'), !picked ? '上传家庭照片或连接 NAS 文件夹后，这里会自动开始轮播：竖图两张并排，横图满屏，还会提醒「那年今日」。'
    : (alb === '__fav__' ? '看照片时点一下屏幕，再点「收藏」，喜欢的照片就会出现在这里。' : '可以在管理后台的「电子相框」里把照片放进这个相册，或者先看全部照片。'));
  setDisp($('pfEmptySteps'), picked ? 'none' : '');
}
async function pfShowSlide(index, skipTry = 0, dir = 1) {
  clearTimeout(pfTimer); pfTimer = 0;
  if (!pfOpen() || !visible) return;
  const emptyEl = $('pfEmpty');
  const emptyAllBtn = $('pfEmptyAll');
  if (!pfSlides.length) {
    pfLoading = false;
    pfShownItems = [];
    pfFailedCurrent = false;
    pfClearReady();
    pfAbortInflight();
    if (emptyEl) emptyEl.classList.add('show');
    if (emptyAllBtn) emptyAllBtn.hidden = !(pfSettings.active_album && pfSettings.active_album !== '');
    pfClearLayer($('pfLayerA'));
    pfClearLayer($('pfLayerB'));
    pfRenderSlideMeta(null);
    pfFillEmpty();
    pfSyncControls();
    pfShowControls(true);
    return;
  }
  $('pfPick')?.classList.remove('show');
  if (index >= pfSlides.length && pfPhotos.length > 1 && (pfSettings.fit_mode === 'collage' || pfSettings.order === 'shuffle')) {
    const last = pfShownItems.map(p => p.id);
    pfSlides = pfBuildSlides(pfPhotos, pfSettings.fit_mode, pfSettings.order);
    if (pfSlides.length > 1 && pfSlides[0].items.some(p => last.includes(p.id))) pfSlides.push(pfSlides.shift());      // 新一轮别又从刚看完的那张开始
    index = 0;
  }
  const wasEmpty = !!(emptyEl && emptyEl.classList.contains('show'));
  if (emptyEl) emptyEl.classList.remove('show');
  if (emptyAllBtn) emptyAllBtn.hidden = true;
  if (wasEmpty || ($('photoFramePage')?.classList.contains('ctl-on') && !pfCtlT && !$('pfAlbumDrawer')?.classList.contains('show'))) {
    pfShowControls(false);
  }
  pfIdx = ((index % pfSlides.length) + pfSlides.length) % pfSlides.length;
  const sl = pfSlides[pfIdx];
  const gen = ++pfRenderGen;
  pfAbortInflight();
  pfLoading = true;
  pfLoadStartedAt = monoNow();
  const slowT = setTimeout(() => { if (gen === pfRenderGen && pfLoading) setText($('pfCount'), '正在读取…'); }, 900);      // NAS 慢的时候，点了「下一张」看得出在动
  try {
    const urls = sl.items.map(p => pfPhotoUrl(p));
    for (const [url, entry] of pfReady) {
      if (!urls.includes(url)) { pfDropReadyEntry(entry); pfReady.delete(url); }
    }
    const resList = await Promise.all(urls.map(u => pfTake(u, gen)));
    if (gen !== pfRenderGen || !pfOpen() || !visible) {
      resList.forEach(r => { if (r && r.img) { try { r.img.src = ''; } catch (_) {} r.img = null; } });
      return;
    }
    let learnedOri = false;
    resList.forEach((lr, i) => {
      const p = sl.items[i];
      if (lr && lr.ok && lr.w > 0 && lr.h > 0 && p && (!p.w || p.orientation === 'unknown')) {
        p.w = lr.w; p.h = lr.h;
        p.orientation = lr.w > lr.h * 1.06 ? 'landscape' : (lr.h > lr.w * 1.06 ? 'portrait' : 'square');
        learnedOri = true;
      }
    });
    if (learnedOri) pfRebuildFutureSlides();
    const okPairs = sl.items.map((p, i) => ({ p, u: urls[i], res: resList[i], ok: !!(resList[i] && resList[i].ok) })).filter(x => x.ok);
    if (!okPairs.length) {
      if (pfSlides.length > 1 && skipTry < Math.min(4, pfSlides.length - 1)) {
        return pfShowSlide(pfIdx + (dir < 0 ? -1 : 1), skipTry + 1, dir);
      }
      const isRemote = sl.items.some(p => p && p.remote);
      // 断线期间每隔十几秒会再试一次，提示只在刚断的时候说一遍
      if (!pfFailedCurrent) toast(isRemote ? 'NAS 暂时离线，稍后自动重试' : '照片加载失败，稍后自动重试');
      pfFailedCurrent = true;
      const hasActiveLayer = !!($('pfLayerA')?.classList.contains('active') || $('pfLayerB')?.classList.contains('active'));
      if (!hasActiveLayer && emptyEl) {
        setText($('pfEmptyH'), isRemote ? '暂时连不上 NAS 照片' : '照片暂时无法读取');
        setText($('pfEmptyP'), '会自动重试，也可以点左上角切换其他相册或返回主页。');
        setDisp($('pfEmptySteps'), 'none');
        if (emptyAllBtn) emptyAllBtn.hidden = !(pfSettings.active_album && pfSettings.active_album !== '');
        emptyEl.classList.add('show');
        pfShowControls(true);
      }
      pfSyncControls();
      pfLastAdvanceAt = monoNow();
      if (pfSlides.length <= 1) {
        if (pfOpen() && !pfPaused && visible && !document.hidden) {
          pfTimer = setTimeout(() => { pfTimer = 0; pfShowSlide(pfIdx, 0, 1); }, 15000);
        }
      } else {
        pfLoading = false;
        pfScheduleNext();
      }
      return;
    }
    pfFailedCurrent = false;
    pfShownItems = okPairs.map(x => x.p);

    const nextSlot = pfActiveSlot ? 0 : 1;
    const inEl = nextSlot ? $('pfLayerB') : $('pfLayerA');
    const outEl = nextSlot ? $('pfLayerA') : $('pfLayerB');
    const sw = window.innerWidth || 1280, sh = window.innerHeight || 800;
    const first = okPairs[0];
    // 智能模式下单张照片和屏幕比例只差一点（裁掉 ≤7%）就铺满，否则完整显示 + 柔光衬底，不裁人脸
    let kind = (sl.mode === 'pair' && okPairs.length === 2) ? 'pair' : (sl.mode === 'cover' ? 'cover' : (sl.mode === 'blur' ? 'fit' : 'auto'));
    if (kind === 'auto') {
      const pw = first.res.w || first.p.w || 0, ph = first.res.h || first.p.h || 0;
      const crop = (pw > 0 && ph > 0) ? 1 - Math.min((pw / ph) / (sw / sh), (sw / sh) / (pw / ph)) : 1;
      kind = crop <= 0.07 ? 'cover' : 'fit';
    }
    let html = '';
    if (kind === 'pair') html = `<div class="pf-pair${sl.vertical ? ' vertical' : ''}"><div class="pf-slot"></div><div class="pf-slot"></div></div>`;
    else if (kind === 'cover') html = `<div class="pf-single cover"></div>`;
    else html = `<div class="pf-bd" style="${pfBgCss(first.p.bg_color || '#12151f')}"></div><div class="pf-single"></div>`;
    pfClearLayer(inEl);
    inEl.innerHTML = html;
    inEl.querySelectorAll('.pf-slot, .pf-single').forEach((box, i) => { okPairs[i].res.img.alt = ''; box.appendChild(okPairs[i].res.img); });
    if (kind === 'fit') {
      const cv = pfMakeBackdrop(first.res.img, sw, sh);
      const bd = inEl.querySelector('.pf-bd');
      if (cv && bd) {
        bd.style.setProperty('--pf-grain', tsFrostGrainUrl());
        bd.appendChild(cv);
      }
    }
    resList.forEach(r => { if (r && r.img) r.img = null; });
    // 慢速推拉（ImmichFrame 的 ImageZoom / ImagePan）：时长盖过停留和淡入淡出，画面一直在缓慢动
    const kbDur = Math.max(5, Math.min(300, Number(pfSettings.interval) || 15)) + 3;
    let kbCls = 'kb-soft', kbOrigin = '50% 50%';
    if (kind === 'cover') {
      const pts = ['50% 42%', '32% 38%', '68% 38%', '38% 62%', '62% 62%'];
      kbOrigin = pts[pfKbStep % pts.length];
      kbCls = (pfKbStep % 2) ? 'kb-out' : 'kb-in';
    }
    pfKbStep++;
    inEl.className = `pf-layer ${kbCls}`;
    inEl.style.setProperty('--pf-kb-d', `${kbDur}s`);
    inEl.style.setProperty('--pf-kb-o', kbOrigin);
    void inEl.offsetWidth;
    inEl.classList.add('active');
    outEl.classList.remove('active');
    outEl.classList.add('leaving');
    clearTimeout(pfClearT);
    pfClearT = setTimeout(() => { pfClearT = 0; if (outEl && !outEl.classList.contains('active')) pfClearLayer(outEl); }, 1350);
    pfActiveSlot = nextSlot;
    pfLastAdvanceAt = monoNow();
    pfRenderSlideMeta(pfShownItems);
    pfSyncControls();

    // 保留下一组的原图。远程元数据只看紧邻的两组（双拼至多四张）。
    if (!pfPaused && pfSlides.length > 1) pfPrefetchWindow(pfIdx + 1, false, 2);
    pfHoldNext();
    pfLoading = false;
    pfScheduleNext();
  } finally {
    clearTimeout(slowT);
    if (gen === pfRenderGen) pfLoading = false;
  }
}
function pfScheduleNext() {
  clearTimeout(pfTimer); pfTimer = 0;
  if (!pfOpen() || pfPaused || pfLoading || pfFetching || pfSlides.length <= 1 || !visible || document.hidden) return;
  const ms = Math.max(5, Math.min(300, Number(pfSettings.interval) || 15)) * 1000;
  pfTimer = setTimeout(() => {
    pfTimer = 0;
    if ($('pfPick')?.classList.contains('show')) pfScheduleNext();      // 正在问「隐藏哪一张」，先别换
    else pfShowSlide(pfIdx + 1, 0, 1);
  }, ms);
}
function pfShowControls(on) {
  const page = $('photoFramePage');
  if (!page) return;
  clearTimeout(pfCtlT); pfCtlT = 0;
  const effOn = !pfSlides.length ? true : !!on;
  page.classList.toggle('ctl-on', effOn);
  if (!effOn) for (const id of ['pfAlbumDrawer', 'pfPick']) $(id)?.classList.remove('show');
  const albBtn = $('pfAlbumBtn');
  if (albBtn) albBtn.setAttribute('aria-expanded', $('pfAlbumDrawer')?.classList.contains('show') ? 'true' : 'false');
  if (effOn && pfSlides.length && !$('pfAlbumDrawer')?.classList.contains('show')) {      // 「隐藏哪一张」也一起收：没人选就接着放，不能一直停在那里
    pfCtlT = setTimeout(() => { pfCtlT = 0; pfShowControls(false); }, 8000);
  }
}
function pfRenderAlbumDrawer() {
  const dr = $('pfAlbumDrawer');
  if (!dr) return;
  const cur = pfSettings.active_album || '';
  const chips = [
    { id: '', label: `全部照片 (${pfTotal})` },
    { id: '__fav__', label: `精选收藏 (${pfFavTotal})` },
    ...pfAlbums.map(a => ({ id: a.id, label: `${a.name} (${a.count || 0})` })),
  ];
  dr.innerHTML = chips.map(c => `<button class="pf-alb-chip${cur === c.id ? ' on' : ''}" type="button" data-pf-alb="${esc(c.id)}">${esc(c.label)}</button>`).join('');
}
async function pfLoadData(keepIndex = false) {
  if (!pluginOn('photos')) return;
  clearTimeout(pfLoadRetryT); pfLoadRetryT = 0;
  if (!keepIndex) pfClearReady();
  if (pfLoadCtl) { try { pfLoadCtl.abort(); } catch (_) {} }
  const loadGen = ++pfLoadGen;
  pfFetching = true;
  const was = { fit: pfSettings.fit_mode, order: pfSettings.order, album: pfSettings.active_album || '' };
  const ctl = pfLoadCtl = new AbortController();
  const to = setTimeout(() => ctl.abort(), 12000);
  const recoverOnFail = () => {
    if (loadGen !== pfLoadGen || !pfOpen() || !visible || document.hidden) return;
    const hasActiveLayer = !!($('pfLayerA')?.classList.contains('active') || $('pfLayerB')?.classList.contains('active'));
    if (pfSlides.length > 1 && hasActiveLayer) {
      pfScheduleNext();
      if (pfSeenRev && pfSeenRev !== pfRev) {
        pfLoadRetryT = setTimeout(() => { pfLoadRetryT = 0; if (pfOpen() && visible && !document.hidden && !pfFetching) pfLoadData(true); }, 15000);
      }
    } else {
      pfLoadRetryT = setTimeout(() => { pfLoadRetryT = 0; if (pfOpen() && visible && !document.hidden) pfLoadData(keepIndex); }, 15000);
    }
  };
  try {
    const r = await fetch('/api/home/photos', { cache: 'no-store', signal: ctl.signal });
    if (!r.ok || loadGen !== pfLoadGen || !pfOpen()) {
      if (loadGen === pfLoadGen) pfFetching = false;
      recoverOnFail();
      return;
    }
    const d = await r.json();
    if (!d || !d.ok || loadGen !== pfLoadGen || !pfOpen()) {
      if (loadGen === pfLoadGen) pfFetching = false;
      recoverOnFail();
      return;
    }
    pfRev = Number(d.rev) || pfRev;
    pfPhotos = Array.isArray(d.photos) ? d.photos : [];
    pfAlbums = Array.isArray(d.albums) ? d.albums : [];
    if (d.settings && typeof d.settings === 'object') pfSettings = { ...pfSettings, ...d.settings };
    pfTotal = Number(d.total_visible) || pfPhotos.length;
    pfFavTotal = Number(d.favorite_count) || 0;
    // 后台传照片、NAS 同步时清单一直在变：正在看的照片还在、摆法没改，就只换清单，画面不动。
    // 以前每变一次就重新排一遍、照片重新淡入一次，传三十张照片大屏跟着闪三十下
    const keep = keepIndex && pfShownItems.length > 0 && was.album === (pfSettings.active_album || '');
    let still = false;
    if (keep) {
      still = was.fit === pfSettings.fit_mode && pfShownItems.every(p => pfPhotos.some(x => x.id === p.id));
      pfArrange({ reshuffle: was.order !== pfSettings.order, hold: still });
      if (still) pfShownItems = pfShownItems.map(p => pfPhotos.find(x => x.id === p.id));
    } else {
      pfSlides = pfBuildSlides(pfPhotos, pfSettings.fit_mode, pfSettings.order);
      pfIdx = 0;
    }
    pfRenderAlbumDrawer();
    pfFetching = false;
    if (pfPhotos.some(p => p.remote)) {
      pfPrefetchWindow(pfIdx, false, 2);
    }
    pfUpdateHudClock();
    if (still) {
      pfRenderSlideMeta(pfShownItems);
      pfSyncControls();
      pfHoldNext();
      if (!pfTimer && !pfLoading) pfScheduleNext();
    } else {
      await pfShowSlide(pfIdx, 0, 1);
    }
    if (pfSeenRev > pfRev && loadGen === pfLoadGen && pfOpen() && pfMutating === 0) { pfSeenRev = 0; pfLoadData(true); }      // 取清单的这会儿又变了，再取一次
  } catch (_) {
    if (loadGen === pfLoadGen) pfFetching = false;
    recoverOnFail();
  } finally {
    clearTimeout(to);
    if (pfLoadCtl === ctl) pfLoadCtl = null;
    if (loadGen === pfLoadGen) pfFetching = false;
  }
}
function openPhotoFrame() {
  if (!pluginOn('photos')) return toast('电子相框插件已关闭');
  if ($('modal').classList.contains('show')) closeModal();
  if (typeof closeMarket === 'function' && marketFrame) closeMarket();
  if (wpOpen()) closeWeatherPage();
  if (cpOpen()) closeCountdownPage();
  if (tlOpen()) closeToolPage();
  if (mpMuseOpen()) closeMusePage();
  if (tpOpen()) closeTimerPage();
  const page = $('photoFramePage');
  if (!page) return;
  clearTimeout(photoReleaseTimer);
  const wasOpen = pfOpen();
  page.classList.add('show');
  page.setAttribute('aria-hidden', 'false');
  syncOverlayOpenCls();
  pfPaused = false;
  pfNeedRelayout = false;
  clearTimeout(pfCtlT); pfCtlT = 0;
  page.classList.remove('ctl-on');
  for (const id of ['pfAlbumDrawer', 'pfPick']) $(id)?.classList.remove('show');
  syncSaverHold();
  clearInterval(pfClockT); pfClockT = 0;
  if (!wasOpen || !pfSlides.length) {
    pfLoadData(false);
    pfUpdateHudClock();
  } else {
    pfSyncControls();
    pfUpdateHudClock();
    pfHoldNext();
    pfScheduleNext();
  }
  if (visible && !document.hidden) pfClockT = setInterval(pfUpdateHudClock, 15000);
  if (tValidFocus(page)) page.focus({ preventScroll: true });
}
function closePhotoFrame() {
  const page = $('photoFramePage');
  if (!page || !page.classList.contains('show')) return;
  suspend();
  pfNeedRelayout = false;
  pfFailedCurrent = false;
  pfLastAdvanceAt = 0;
  pfSeenRev = 0;
  pfPhotos = [];
  pfAlbums = [];
  pfSlides = [];
  pfShownItems = [];
  page.classList.remove('show', 'ctl-on', 'pf-paused', 'pf-empty-on');
  page.setAttribute('aria-hidden', 'true');
  pfClearLayer($('pfLayerA'));
  pfClearLayer($('pfLayerB'));
  tsFrostFree();
  for (const id of ['pfAlbumDrawer', 'pfPick']) {
    $(id).classList.remove('show');
    $(id).textContent = '';
  }
  if (page.contains(document.activeElement)) document.activeElement.blur();
  syncOverlayOpenCls();
  syncSaverHold();
  releaseFrameLater();
}
function command(act, album) {
  const on = pfOpen();
  if (act === 'open') {
    openPhotoFrame();
    if (on && typeof album === 'string' && album !== (pfSettings.active_album || '')) pfLoadData(false);
  } else if (act === 'close') {
    closePhotoFrame();
  } else if (act === 'next' || act === 'prev') {
    if (!on) openPhotoFrame();
    else pfShowSlide(pfIdx + (act === 'next' ? 1 : -1), 0, act === 'next' ? 1 : -1);
  } else if (act === 'pause' && on) {
    pfPaused = true;
    pfPausePrefetch();
    clearTimeout(pfTimer); pfTimer = 0;
    pfSyncControls();
  } else if (act === 'resume' && on) {
    pfPaused = false;
    pfHoldNext();
    pfSyncControls();
    if (pfFailedCurrent && pfSlides.length === 1) pfShowSlide(pfIdx, 0, 1);
    else pfScheduleNext();
  }
}
function sync(rev) {
  pfSeenRev = rev;
  if (rev && rev !== pfRev && pfOpen() && pfMutating === 0 && !pfFetching) pfLoadData(true);
}
(() => {
  const page = $('photoFramePage'), stage = $('pfStage');
  if (!page || !stage) return;
  let sx = 0, sy = 0, pid = null, ptrDownAt = 0, lastTouchAt = 0;
  stage.addEventListener('pointerdown', e => {
    if (e.button && e.button !== 0) return;
    if (pid !== null && !(e.isPrimary && (monoNow() - ptrDownAt) > 2500)) return;
    if (e.pointerType === 'mouse' && monoNow() - lastTouchAt < 900) return;
    if (e.cancelable) e.preventDefault();   // 告知 tapguard.js 已接管本次触摸，拦截 WebKitGTK 补发的鼠标幽灵事件避免菜单闪一下又消失
    sx = e.clientX; sy = e.clientY; pid = e.pointerId; ptrDownAt = monoNow();
    try { stage.setPointerCapture(e.pointerId); } catch (_) {}
  });
  stage.addEventListener('pointerup', e => {
    if (pid === null || e.pointerId !== pid) return;
    pid = null; ptrDownAt = 0;
    try { stage.releasePointerCapture(e.pointerId); } catch (_) {}
    if (e.pointerType !== 'mouse') lastTouchAt = monoNow();
    const dx = e.clientX - sx, dy = e.clientY - sy;
    if (Math.abs(dx) >= 48 && Math.abs(dx) > Math.abs(dy) * 1.2) {
      if (pfSlides.length > 1) pfShowSlide(dx < 0 ? pfIdx + 1 : pfIdx - 1, 0, dx < 0 ? 1 : -1);
      return;
    }
    if (Math.abs(dx) < 24 && Math.abs(dy) < 24) {
      pfShowControls(!page.classList.contains('ctl-on'));
    }
  });
  const resetPfPtr = e => {
    if (pid !== null && (!e || e.pointerId === pid)) {
      const oldPid = pid;
      pid = null; ptrDownAt = 0;
      if (e && e.pointerType !== 'mouse') lastTouchAt = monoNow();
      try { stage.releasePointerCapture(oldPid); } catch (_) {}
    }
  };
  pfResetStagePtr = () => resetPfPtr(null);
  stage.addEventListener('pointercancel', resetPfPtr);
  stage.addEventListener('lostpointercapture', resetPfPtr);
  part.on(window, 'blur', () => resetPfPtr(null));
  part.on(document, 'visibilitychange', () => { if (document.hidden) resetPfPtr(null); });
  for (const barId of ['pfTopBar', 'pfBotBar']) {
    const bar = $(barId);
    if (bar) bar.addEventListener('pointerdown', () => { if (page.classList.contains('ctl-on')) pfShowControls(true); }, { passive: true });
  }
  $('pfBackBtn').onclick = closePhotoFrame;
  $('pfEmptyClose').onclick = closePhotoFrame;
  if ($('pfEmpty')) {
    $('pfEmpty').addEventListener('click', e => {
      if (e.target && e.target.closest && e.target.closest('button')) return;
      pfShowControls(true);
    });
  }
  let pfAlbSaving = false, pfAlbPending = null;
  async function pfSwitchAlbum(alb) {
    pfAlbPending = alb;
    if (pfAlbSaving) return;
    pfAlbSaving = true;
    pfMutating++;
    let ok = false;
    try {
      while (pfAlbPending !== null) {
        const targetAlb = pfAlbPending;
        pfAlbPending = null;
        const prevAlb = pfSettings.active_album || '';
        pfSettings.active_album = targetAlb;
        pfSyncControls();
        const { ok: reqOk, d } = await pfPostJson('/api/home/photos/settings', { active_album: targetAlb }, 10000);
        if (reqOk) {
          ok = true;
          if (d && d.rev) pfRev = Number(d.rev) || pfRev;
        } else {
          if (pfAlbPending === null) {
            pfSettings.active_album = prevAlb;
            if (pfOpen()) { pfSyncControls(); pfRenderAlbumDrawer(); toast('切换相册失败，请稍后重试'); }
          }
        }
      }
    } finally {
      pfAlbSaving = false;
      pfMutating = Math.max(0, pfMutating - 1);
    }
    if (!pfOpen()) return;
    if (ok) pfLoadData(false);
    else pfCheckPendingRev();
  }
  if ($('pfEmptyAll')) {
    $('pfEmptyAll').onclick = () => pfSwitchAlbum('');
  }
  $('pfPrevBtn').onclick = () => { pfShowControls(true); if (pfSlides.length) pfShowSlide(pfIdx - 1, 0, -1); };
  $('pfNextBtn').onclick = () => { pfShowControls(true); if (pfSlides.length) pfShowSlide(pfIdx + 1, 0, 1); };
  $('pfPlayBtn').onclick = () => {
    pfPaused = !pfPaused;
    if (pfPaused) pfPausePrefetch(); else pfHoldNext();
    pfShowControls(true);
    pfSyncControls();
    if (pfPaused) { clearTimeout(pfTimer); pfTimer = 0; }
    else if (pfFailedCurrent && pfSlides.length === 1) pfShowSlide(pfIdx, 0, 1);
    else pfScheduleNext();
  };
  let pfFitSaving = false, pfFitPending = '';
  async function pfFlushFitSave() {
    if (pfFitSaving) return;
    pfFitSaving = true;
    pfMutating++;
    try {
      while (pfFitPending) {
        const modeToSave = pfFitPending;
        pfFitPending = '';
        const { ok, d } = await pfPostJson('/api/home/photos/settings', { fit_mode: modeToSave }, 10000);
        if (ok && d && d.rev) pfRev = Number(d.rev) || pfRev;
        else if (!ok && pfOpen()) toast('显示模式保存失败，下次打开会恢复原设置');
      }
    } finally {
      pfFitSaving = false;
      pfMutating = Math.max(0, pfMutating - 1);
      pfCheckPendingRev();
    }
  }
  $('pfFitBtn').onclick = async () => {
    pfShowControls(true);
    const cur = pfSettings.fit_mode || 'collage';
    const nxt = PF_FIT_CYCLE[(PF_FIT_CYCLE.indexOf(cur) + 1) % PF_FIT_CYCLE.length];
    pfSettings.fit_mode = nxt;
    pfArrange();
    pfFitPending = nxt;
    pfFlushFitSave();
    let targetIdx = pfIdx;
    if (nxt === 'collage') {
      // 从正在看的往后找第一组双拼，一切过去就看得到效果
      const pairCount = pfSlides.filter(s => s.mode === 'pair').length, isPair = (s, i) => s.mode === 'pair' && i >= pfIdx;
      targetIdx = Math.max(0, pfSlides.some(isPair) ? pfSlides.findIndex(isPair) : (pairCount ? pfSlides.findIndex(s => s.mode === 'pair') : pfIdx));
      if (pairCount > 0) {
        toast(`智能双拼（共 ${pairCount} 组双拼）`);
      } else if (pfPhotos.some(p => p.remote && pfPhotoOri(p) === 'unknown')) {
        toast('智能双拼（正在识别 NAS 照片方向…）');
        pfPrefetchWindow(0, false, 2);
      } else {
        toast(pfIsPortraitScreen() ? '智能双拼（竖屏需至少 2 张横图或方图才会双拼）' : '智能双拼（横屏需至少 2 张竖图或方图才会双拼）');
      }
    } else {
      toast(`已切换：${PF_FIT_LABELS[nxt] || nxt}`);
    }
    await pfShowSlide(targetIdx, 0, 1);
  };
  let pfFavBusy = false;
  $('pfFavBtn').onclick = async () => {
    if (pfFavBusy) return;
    pfShowControls(true);
    const items = pfActiveItems().slice();
    if (!items.length) return;
    pfFavBusy = true;
    pfMutating++;
    const prevFavs = items.map(p => !!p.favorite);
    const want = !prevFavs.every(Boolean);      // 两张里有一张没收藏，点一下就都收上
    items.forEach(p => { p.favorite = want; });
    pfSyncControls();
    let failedCount = 0;
    try {
      for (let i = 0; i < items.length; i++) {
        const p = items[i];
        const { ok, d } = await pfPostJson('/api/home/photos/favorite', { id: p.id, favorite: want }, 10000);
        if (!ok) {
          p.favorite = prevFavs[i];
          failedCount++;
        } else {
          if (d && d.rev) pfRev = Number(d.rev) || pfRev;
          if (prevFavs[i] !== want) pfFavTotal = Math.max(0, pfFavTotal + (want ? 1 : -1));
        }
      }
    } finally {
      pfFavBusy = false;
      pfMutating = Math.max(0, pfMutating - 1);
    }
    if (!pfOpen()) return;
    pfSyncControls();
    pfRenderAlbumDrawer();
    if (failedCount === items.length) {
      toast('收藏状态保存失败，请稍后重试');
      pfCheckPendingRev();
      return;
    }
    if (failedCount > 0) {
      toast('部分照片收藏状态保存失败');
    } else {
      toast(want ? (items.length === 2 ? '已收藏本组双拼照片' : '已加入精选收藏') : '已取消收藏');
    }
    if (!want && pfSettings.active_album === '__fav__') {
      pfDrop(items.filter(p => !p.favorite).map(p => p.id));
    }
    pfCheckPendingRev();
  };
  // 从正在放的清单里拿掉几张：同组的另一张留在屏幕上，后面的顺序不变
  function pfDrop(ids) {
    if (!ids.length || !pfOpen()) return;
    const onScreen = pfShownItems.some(p => ids.includes(p.id));
    pfPhotos = pfPhotos.filter(p => !ids.includes(p.id));
    pfArrange({ hold: !onScreen });
    if (onScreen || !pfSlides.length) pfShowSlide(pfIdx, 0, 1);
    else { pfSyncControls(); pfHoldNext(); if (!pfTimer && !pfLoading) pfScheduleNext(); }
  }
  let pfHideBusy = false;
  async function pfHide(items) {
    if (pfHideBusy || !items.length) return;
    pfHideBusy = true;
    pfMutating++;
    const done = [];
    try {
      for (const p of items) {
        const { ok, d } = await pfPostJson('/api/home/photos/hide', { id: p.id, hidden: true }, 10000);
        if (!ok) break;
        if (d && d.rev) pfRev = Number(d.rev) || pfRev;
        done.push(p.id);
        pfTotal = Math.max(0, pfTotal - 1);
        if (p.favorite) pfFavTotal = Math.max(0, pfFavTotal - 1);
        const alb = pfAlbums.find(a => a.id === p.album);
        if (alb && alb.count > 0) alb.count--;
      }
    } finally {
      pfHideBusy = false;
      pfMutating = Math.max(0, pfMutating - 1);
    }
    if (!pfOpen()) return;
    if (done.length < items.length) toast('隐藏照片失败，请稍后重试');
    else toast(done.length > 1 ? '已隐藏这两张照片（后台可恢复）' : '已隐藏该照片（后台可恢复）');
    pfRenderAlbumDrawer();
    pfDrop(done);
    pfCheckPendingRev();
  }
  let pfPickItems = [];
  $('pfHideBtn').onclick = () => {
    if (pfHideBusy) return;
    const items = pfActiveItems().slice(), box = $('pfPick'), ask = items.length === 2 && !box.classList.contains('show');
    $('pfAlbumDrawer').classList.remove('show');
    box.classList.toggle('show', ask);
    pfShowControls(true);
    if (!ask) { if (items.length === 1) pfHide(items); return; }
    // 两张并排时先问是哪张。以前直接藏第一张，想藏的要是另一张就藏错了
    const up = !!document.querySelector('.pf-layer.active .pf-pair.vertical');
    pfPickItems = items;
    box.innerHTML = '<b>隐藏哪一张？</b>' + [up ? '上面这张' : '左边这张', up ? '下面这张' : '右边这张', '两张都隐藏']
      .map((t, i) => `<button class="pf-alb-chip" type="button" data-pf-hide="${i}">${t}</button>`).join('');
  };
  $('pfPick').onclick = e => {
    const btn = e.target.closest('[data-pf-hide]');
    if (!btn) return;
    const which = Number(btn.dataset.pfHide);
    $('pfPick').classList.remove('show');
    pfShowControls(true);
    const chosen = which === 2 ? pfPickItems.slice() : [pfPickItems[which]].filter(Boolean);
    pfPickItems = [];
    pfHide(chosen);
  };
  $('pfAlbumBtn').onclick = () => {
    const dr = $('pfAlbumDrawer');
    const willOpen = !dr.classList.contains('show');
    $('pfPick').classList.remove('show');
    dr.classList.toggle('show', willOpen);
    pfShowControls(true);
  };
  $('pfAlbumDrawer').onclick = e => {
    const btn = e.target.closest('[data-pf-alb]');
    if (!btn) return;
    const alb = btn.dataset.pfAlb || '';
    $('pfAlbumDrawer').classList.remove('show');
    pfShowControls(true);
    pfSwitchAlbum(alb);
  };
  let pfResizeT = 0, pfLastViewport = `${window.innerWidth}x${window.innerHeight}`;
  part.cleanup(() => clearTimeout(pfResizeT));
  part.on(window, 'resize', () => {
    const vp = `${window.innerWidth}x${window.innerHeight}`;
    if (vp === pfLastViewport) return;
    pfLastViewport = vp;
    if (!pfOpen() || !pfPhotos.length) return;
    if (!visible) {
      pfNeedRelayout = true;
      return;
    }
    clearTimeout(pfResizeT);
    pfResizeT = setTimeout(() => {
      pfResizeT = 0;
      if (!pfOpen() || !pfPhotos.length || !visible) return;
      if (pfSettings.fit_mode === 'collage') {
        pfArrange();
        pfShowSlide(pfIdx, 0, 1);
      } else if (pfSettings.fit_mode === 'blur') {
        pfShowSlide(pfIdx, 0, 1);
      }
    }, 120);
  });
})();

function resume() {
  if (!pfOpen()) return;
  clearInterval(pfClockT);
  if (!pfSlides.length) {
    if (!pfFetching) pfLoadData(false);
  } else if (pfNeedRelayout || (!$('pfLayerA')?.classList.contains('active') && !$('pfLayerB')?.classList.contains('active'))) {
    if (pfNeedRelayout && pfSettings.fit_mode === 'collage' && pfPhotos.length) pfArrange();
    pfNeedRelayout = false;
    if (!pfFetching) pfShowSlide(pfIdx, 0, 1);
  } else if (!pfLoading && !pfFetching && !pfTimer) {
    pfHoldNext();
    pfScheduleNext();
  }
  pfUpdateHudClock();
  pfClockT = setInterval(pfUpdateHudClock, 15000);
}
function suspend() {
  if (!pfOpen()) return;
  clearTimeout(pfTimer); pfTimer = 0;
  clearInterval(pfClockT); pfClockT = 0;
  clearTimeout(pfCtlT); pfCtlT = 0;
  clearTimeout(pfClearT); pfClearT = 0;
  clearTimeout(pfMetaPollT); pfMetaPollT = 0;
  clearTimeout(pfLoadRetryT); pfLoadRetryT = 0;
  pfLoading = pfFetching = false;
  pfRenderGen++;
  pfLoadGen++;
  pfAbortFetches();
  pfClearReady();
  pfAbortInflight();
  if (pfResetStagePtr) pfResetStagePtr();
  for (const id of ['pfLayerA', 'pfLayerB']) {
    const layer = $(id);
    if (layer?.classList.contains('leaving')) pfClearLayer(layer);
  }
}
return { command, sync, resume, suspend, close: closePhotoFrame, clock: pfUpdateHudClock, controls: pfShowControls };
};
