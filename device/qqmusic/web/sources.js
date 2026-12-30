/* 音乐页四个来源的公共部分（2026-12-29 Claude r145）
   左边选来源（QQ音乐 / 网易云 / 电台 / 本地），上面一行选分组，下面一面封面墙；点封面看里面的歌，点封面上的播放键直接放。
   这里只放大家共用的：来源表、上面一行、封面、列表页的开合、正在放的那一张怎么标。
   电台、本地、网易云各自的内容在 radio_ui.js / library_ui.js / netease_ui.js，QQ 的数据函数还在 index.html。
   本文件在主脚本前面载入：顶层只放函数和常量，主脚本里的变量都是用到时才读。 */
const SRC_OF = { mine: 'qq', toplist: 'qq', account: 'qq', netease: 'ne', radio: 'radio', library: 'local' };
const SRC_VIEWS = { mine: 'viewMine', toplist: 'viewToplist', account: 'viewAccount', netease: 'viewNetease', radio: 'viewRadio', library: 'viewLibrary', search: 'viewSearch', queue: 'viewQueue' };
const SRC = {};          // 来源 → { tab, groups, at, pick, own, openOwn, back, keyOf }
const SRC_ACT = {};      // 封面的种类 → { open(值, 封面), play(值, 封面) }；没有 open 的（直播电台）点哪里都是播放

/* ---------- 封面 ---------- */
const srcSvg = (d, cls = '') => `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true">${d}</svg>`;
const srcShade = (a, b, s, l1, l2) => `background:linear-gradient(145deg,hsl(${a} ${s}% ${l1}%),hsl(${b} ${s - 4}% ${l2}%))`;
const srcPic = (a, b, s, inner) => `<span class="src-art" style="${srcShade(a, b, s, 58, 36)}">${inner}</span>`;
const SRC_ART = {
  heart: () => srcPic(348, 338, 74, srcSvg('<path d="M12 20.8 4.2 13a5.3 5.3 0 0 1 7.5-7.5l.3.3.3-.3a5.3 5.3 0 0 1 7.5 7.5Z"/>', 'fill')),
  fm: () => srcPic(262, 252, 52, srcSvg('<path d="M8.3 15.7a5.2 5.2 0 0 1 0-7.4M15.7 8.3a5.2 5.2 0 0 1 0 7.4M5.4 18.6a9.3 9.3 0 0 1 0-13.2M18.6 5.4a9.3 9.3 0 0 1 0 13.2"/><circle cx="12" cy="12" r="1.6" fill="currentColor"/>')),
  dice: () => srcPic(172, 184, 46, srcSvg('<path d="M16 4h4v4M4 20 20 4M20 16v4h-4M14.5 14.5 20 20M4 4l5 5"/>')),
  all: () => srcPic(204, 216, 46, srcSvg('<path d="M9 18V6l11-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/>')),
  day: () => { const d = new Date(); return srcPic(214, 226, 72, `<em><small>${d.getMonth() + 1} 月</small>${d.getDate()}</em>`); },
  word: (w, h) => `<span class="src-art" style="background:linear-gradient(150deg,hsl(${h} 38% 41%),hsl(${h + 8} 42% 23%))"><em${srcWide(w) > 2 ? ' class="s"' : ''}>${esc(w)}</em></span>`
};
const srcWide = w => Array.from(String(w || '')).reduce((n, c) => n + (c.charCodeAt(0) > 255 ? 1 : .6), 0);      // 按汉字算有几个字宽
const srcHue = s => { let n = 0; for (const c of String(s || '')) n = (n * 31 + c.codePointAt(0)) % 360; return n; };
const srcWord = name => { const s = String(name || '').replace(/[\s·・（）()《》「」【】\-—_]+/g, ''); return /^[\x00-\x7f]{2,}/.test(s) ? s.match(/^[\x00-\x7f]{2,4}/)[0].toUpperCase() : Array.from(s).slice(0, 2).join('') || '歌单'; };
/* 封面里面的东西：画好的图案，或者图片；图片打不开时露出下面用名字头两个字画的一张 */
function srcCover(o) {
  if (o.art) return o.art;
  const pic = safeImg(o.cover || '');
  return SRC_ART.word(srcWord(o.name), srcHue(o.name)) + (pic ? `<img src="${esc(pic)}" alt="" loading="lazy" decoding="async" onerror="this.remove()">` : '');
}
function srcTile(o) {      // {k: 种类, v: 值, key: 正在播放的标记, name, sub: 排成一行时的小字, art | cover, prog: 听到百分之几}
  const n = esc(o.name), bar = o.prog ? `<span class="src-prog"><i style="width:${Math.max(4, Math.min(100, Math.round(o.prog)))}%"></i></span>` : '';
  return `<div class="src-tile" data-k="${esc(o.k)}" data-v="${esc(o.v)}" data-key="${esc(o.key || '')}" data-name="${n}"><span class="src-box"><button type="button" class="src-cov" aria-label="${n}">${srcCover(o)}</button>${bar}` +
    `<button type="button" class="src-play" aria-label="播放 ${n}">${srcSvg('<path d="M7 4.6v14.8a.9.9 0 0 0 1.37.77l11.9-7.4a.9.9 0 0 0 0-1.54L8.37 3.83A.9.9 0 0 0 7 4.6Z"/>', 'go')}${srcSvg('<rect x="6" y="4.5" width="4.4" height="15" rx="1.3"/><rect x="13.6" y="4.5" width="4.4" height="15" rx="1.3"/>', 'pause')}</button></span><b>${n}</b>${o.sub ? `<small>${esc(o.sub)}</small>` : ''}</div>`;
}
const srcMsg = (title, text = '', btn = '') => `<div class="src-msg">${title ? `<b>${esc(title)}</b>` : ''}${esc(text)}${btn ? `<div>${btn}</div>` : ''}</div>`;
let srcWallSeq = 0;
function srcPut(box, html) {      // 没变就不重画：滚动位置和图片都留着
  if (typeof box === 'string') box = document.getElementById(box);
  if (!box) return;
  if (box._html !== html) { box._html = html; box.innerHTML = html; srcWallSeq++; }
  srcMarks();
}

/* ---------- 来源、上面一行、列表页的开合 ---------- */
const srcView = tab => document.getElementById(SRC_VIEWS[tab || currentTab]);
const srcPage = () => { const v = srcView(), p = v ? v.dataset.page || '' : ''; return p === 'flat' ? '' : p; };      // flat：只有一层的列表，上面一行照样在
const srcCur = () => SRC[SRC_OF[currentTab]] || null;
const qqSignedIn = () => !!(state.user_profile && state.user_profile.userId);
const srcNeedLogin = () => accountStatusReady && !qqSignedIn() && !myPlaylists.length;
let srcLastTab = {};      // 每个来源上次停在哪个分组
function goSource(src) {
  if (SRC_OF[currentTab] !== src) return switchTab(SRC[src].tab());
  if (srcPage() || currentTab === 'account' && qqSignedIn()) return srcBack();      // 已经在这个来源里：先从里面退回封面墙，再点一次回到最上面
  const w = srcView().querySelector('.src-wall');
  if (w) w.scrollTop = 0;
}
function srcOpen(tab, o) {      // o 有内容：打开这个来源的列表页；null：回到封面墙
  const v = srcView(tab);
  if (!v) return;
  if (!o) delete v.dataset.page;
  else {
    v.dataset.page = o.page || 'list';
    const hd = o.page === 'own' ? null : v.querySelector(':scope > .src-hd'), box = hd && hd.querySelector('.src-box');
    if (box) box.innerHTML = srcCover(o);
    if (hd && o.name) hd.querySelector('.t b').textContent = o.name;
    if (hd && 'sub' in o) hd.querySelector('.t span').textContent = o.sub || '';
  }
  srcSync();
}
function srcBack() { const s = srcCur(); if (s && s.back) s.back(); }
function srcPick(k) { const s = srcCur(); if (s) { s.pick(k); srcSync(); } }
function srcOwn() { const s = srcCur(); if (s) s.openOwn(); }
let srcTopSig = '';
function srcSync() {
  const src = SRC_OF[currentTab] || '', s = SRC[src], inner = !!srcPage() || currentTab === 'account' && qqSignedIn();
  if (src && currentTab !== 'account' && srcLastTab[src] !== currentTab) {
    srcLastTab[src] = currentTab;
    try { localStorage.setItem('ts_src_tab', currentTab); } catch (_) { /* 记不住就从 QQ音乐 开始 */ }
  }
  for (const b of document.querySelectorAll('.rail .src-btn')) b.classList.toggle('active', b.dataset.src === (src || currentTab));
  const q = document.getElementById('btnQueue');
  if (q) q.classList.toggle('on', currentTab === 'queue');
  const top = document.getElementById('srcTop');
  if (!top) return;
  top.hidden = !s || inner;
  if (top.hidden) return;
  const at = s.at(), groups = s.groups(), own = s.own(), sig = JSON.stringify([src, at, groups, own]);
  if (sig === srcTopSig) return;
  srcTopSig = sig;
  const tabs = document.getElementById('srcTabs'), me = document.getElementById('srcMe');
  tabs.innerHTML = groups.map(([k, n]) => `<button type="button" class="chip${k === at ? ' active' : ''}" data-g="${esc(k)}">${esc(n)}</button>`).join('');
  me.hidden = !own;
  if (own) me.innerHTML = icon(own[0]) + esc(own[1]);
  tabs.classList.remove('tight');
  tabs.classList.toggle('tight', tabs.scrollWidth > tabs.clientWidth + 2);      // 三种 NAS 加本机、U盘都在时挤一挤，还是一行放完
  const on = tabs.querySelector('.chip.active');
  if (on && tabs.scrollWidth > tabs.clientWidth + 2) tabs.scrollLeft = on.offsetLeft - 24;
}

/* 二维码等着人扫的时候不会有人碰屏幕：扫完以前先别进屏保 */
const srcHolds = { qr: false, full: false };      // 等着扫的二维码、放着歌的全屏播放页：各记各的，收了一个不会把另一个也放掉
function srcHoldSaver(want, why = 'qr') {
  srcHolds[why] = want;
  const on = srcHolds.qr || srcHolds.full;
  if (window.parent === window) return;
  try { window.parent.postMessage({ ts: 'sub', cmd: 'saverHold', on }, parentOrigin()); } catch (_) { /* 单独打开这一页时没有屏保 */ }
}

/* ---------- 正在放的那一张 ----------
   播放时记下是哪张封面里的歌，再记下播放列表的指纹；列表换了（别处点歌、语音点歌）就不再标。电台按台认，不用记。 */
let srcPlaying = null, srcQueueSeen = '', srcQueueHash = '', srcMarkSig = '', srcPlaySeq = 0;
try { srcPlaying = JSON.parse(localStorage.getItem('ts_src_playing') || 'null'); } catch (_) { srcPlaying = null; }
const srcQueueId = () => `${lastBootId}:${clientQSeq}`;
function srcHash(q) {
  let h = 0;
  for (const t of q || []) {
    let x = 5381;
    for (const c of String(t.mid || t.url || t.file || t.title || '')) x = (x * 33 + c.charCodeAt(0)) | 0;
    h = (h + x) | 0;
  }
  return `${(q || []).length}:${h}`;
}
function srcKeep() { try { if (srcPlaying && srcPlaying.h) localStorage.setItem('ts_src_playing', JSON.stringify(srcPlaying)); else localStorage.removeItem('ts_src_playing'); } catch (_) { /* 只是少一个记号 */ } }
function srcStarted(key) {      // 返回一个函数：没有放成时调用，记号退回原来那一张
  const was = srcPlaying;
  srcPlaying = key ? { key, h: '', from: srcQueueId() } : null;
  srcKeep();
  srcMarks();
  return () => { srcPlaying = was; srcKeep(); srcMarks(); };
}
function srcKeyOf(list) {      // 这份歌单是哪张封面里的
  for (const s of Object.values(SRC)) { const k = s.keyOf && s.keyOf(list); if (k) return k; }
  return list && list === state.queue && srcPlaying ? srcPlaying.key : '';
}
function srcOfTrack(t) {
  if (!t) return '';
  if (t.radio_id || t.is_live) return 'radio';
  if (t.is_netease || String(t.mid || '').startsWith('ne:')) return 'ne';
  return t.is_local || t.is_subsonic || (!t.mid && (t.file || t.url)) ? 'local' : 'qq';
}
const srcPlayingKey = () => { const t = state.track; return !t ? '' : t.radio_id ? 'rd:' + t.radio_id : srcPlaying ? srcPlaying.key : ''; };
function srcMarks() {
  const id = srcQueueId();
  if (id !== srcQueueSeen) {
    srcQueueSeen = id;
    srcQueueHash = srcHash(state.queue);
    if (srcPlaying && !srcPlaying.h && id !== srcPlaying.from) {
      srcPlaying = { key: srcPlaying.key, h: srcQueueHash };
      srcKeep();
    } else if (srcPlaying && srcPlaying.h && clientQSeq && srcPlaying.h !== srcQueueHash) srcStarted('');
  }
  const key = srcPlayingKey(), run = !!state.playing, src = run ? srcOfTrack(state.track) : '', sig = [key, run, src, currentTab, srcWallSeq].join('|');
  if (sig === srcMarkSig) return;
  srcMarkSig = sig;
  for (const b of document.querySelectorAll('.rail .src-btn')) b.classList.toggle('now', !!src && b.dataset.src === src);
  const v = srcView();
  if (v) for (const t of v.querySelectorAll('.src-tile')) {
    const on = !!key && t.dataset.key === key;
    if (t.classList.contains('on') !== on) t.classList.toggle('on', on);
    t.classList.toggle('run', on && run);
  }
}
/* 点封面上的播放键：正在放的就是它 → 暂停 / 继续；不是 → 取歌、从头放。连点几张时只听最后一张的 */
async function srcPlay(el, key, load) {
  if (key && key === srcPlayingKey() && (state.playing || state.paused)) return togglePlay();
  const seq = ++srcPlaySeq;
  document.querySelectorAll('.src-tile.busy').forEach(x => x.classList.remove('busy'));
  if (el) el.classList.add('busy');
  try {
    const tracks = await load();
    if (seq !== srcPlaySeq) return;
    if (!tracks || !tracks.length) return favHud('这里还没有歌', false, 2400, false);
    await playCurrentList(tracks, 0, key);
  } catch (e) {
    if (seq === srcPlaySeq) favHud(errText(e, '没有放出来，请再试一次'), false, 3200, false);
  } finally {
    if (el) el.classList.remove('busy');
  }
}
document.querySelector('.right-pane').addEventListener('click', e => {
  const chip = e.target.closest('#srcTabs .chip');
  if (chip) return srcPick(chip.dataset.g);
  const t = e.target.closest('.src-tile'), act = t && SRC_ACT[t.dataset.k];
  if (act) (e.target.closest('.src-play') || !act.open ? act.play : act.open)(t.dataset.v, t);
});
let srcBeforeQueue = '';
function toggleQueue() {      // 播放栏最右边：打开播放列表，再点一次回到刚才那一页；全屏播放页里也是它
  if (currentTab === 'queue') return switchTab(srcBeforeQueue || SRC.qq.tab(), true);
  srcBeforeQueue = currentTab;
  switchTab('queue');
}
let srcBooted = false;
function srcBoot() {      // 第一次露面：回到上次用的那个来源
  if (srcBooted) return;
  srcBooted = true;
  let tab = '';
  try { tab = localStorage.getItem('ts_src_tab') || ''; } catch (_) { tab = ''; }
  if (currentTab === 'mine' && tab !== 'mine' && SRC_OF[tab] && tab !== 'account') switchTab(tab);
  else srcSync();
}

/* ---------- QQ音乐：我的歌单、排行榜 ---------- */
const QQ_CHARTS = [[26, '热歌榜', '热歌', 352], [62, '飙升榜', '飙升', 352], [27, '新歌榜', '新歌', 352], [4, '流行指数榜', '流行', 352], [5, '内地榜', '内地', 214], [59, '香港地区榜', '香港', 214], [61, '台湾地区榜', '台湾', 214], [3, '欧美榜', '欧美', 214], [16, '韩国榜', '韩国', 214], [17, '日本榜', '日本', 214]];
const qqChart = id => QQ_CHARTS.find(c => c[0] === Number(id)) || QQ_CHARTS[0];
const qqListOf = id => myPlaylists.find(p => String(p.id) === String(id)) || null;
SRC.qq = {
  tab: () => srcNeedLogin() ? 'account' : srcLastTab.qq || 'mine',
  groups: () => [['mine', '我的歌单'], ['toplist', '排行榜']],
  at: () => currentTab === 'toplist' ? 'toplist' : 'mine',
  pick: k => { if (k !== currentTab) switchTab(k); },
  own: () => currentTab === 'account' ? null : ['i-user', accountStatusReady && !qqSignedIn() ? '登录' : '账号'],
  openOwn: () => switchTab('account'),
  back: () => {
    if (currentTab === 'account') {
      if (qqSignedIn() && document.getElementById('loginPanelContainer').style.display !== 'none') return cancelSwitchAccount();      // 二维码先收起来，还在账号页
      return switchTab(srcLastTab.qq || 'mine');
    }
    if (currentTab === 'mine') selectedPlId = '';
    srcOpen(currentTab, null);
  },
  keyOf: l => l === myPlaylistSongs && selectedPlId ? 'pl:' + selectedPlId : l === toplistTracks && toplistTracks.length ? 'top:' + selectedTopId : ''
};
function renderMineWall(msg = '') {      // msg：一个歌单也没有时说什么
  const lists = [...myPlaylists].sort((a, b) => (b.id === 'dir_201') - (a.id === 'dir_201'));      // 「我喜欢」总在第一张
  srcPut('mineWall', lists.map(p => srcTile({ k: 'pl', v: p.id, key: 'pl:' + p.id, name: cleanName(p.name) || '歌单', art: p.id === 'dir_201' ? SRC_ART.heart() : '', cover: p.cover })).join('') || msg || srcMsg('', '正在读取歌单…'));
}
function renderTopWall() {
  srcPut('topWall', QQ_CHARTS.map(([id, name, w, h]) => srcTile({ k: 'top', v: id, key: 'top:' + id, name, art: SRC_ART.word(w, h) })).join(''));
}
function openMineList(id) {
  const p = qqListOf(id) || { id, name: id === 'dir_201' ? '我喜欢' : '歌单', cover: '' };
  srcOpen('mine', { name: cleanName(p.name), sub: p.count ? `${p.count} 首` : '', art: id === 'dir_201' ? SRC_ART.heart() : '', cover: p.cover });
  return selectMyPlaylist(id, p.name);
}
function openChart(id) {
  const c = qqChart(id);
  srcOpen('toplist', { name: c[1], art: SRC_ART.word(c[2], c[3]) });
  return loadToplist(c[0]);
}
/* 不打开列表、直接播放时取歌：三分钟内看过的不再取；「随便听听」每次都换一批 */
async function srcTracksOf(cache, id, get, max) {
  const hit = cache.get(id), fresh = /:random$/.test(id);
  if (hit && hit.tracks.length && !fresh && monoNow() - hit.at < 180000) return hit.tracks;
  const r = await get();
  if (r && r.ok === false && r.error) throw new Error(r.error);
  const tracks = (r && r.tracks) || [];
  if (!fresh && tracks.length) {
    cache.set(id, { tracks, sig: tracksSig(tracks), at: monoNow(), max: r.max || 0 });
    while (cache.size > max) cache.delete(cache.keys().next().value);
  }
  return tracks;
}
const plTracksOf = id => srcTracksOf(plTracksCache, id, () => api('/api/music/playlist/tracks', { id }, 15000), 10);
SRC_ACT.pl = { open: openMineList, play: (id, el) => srcPlay(el, 'pl:' + id, () => plTracksOf(id)) };
SRC_ACT.top = { open: openChart, play: (id, el) => srcPlay(el, 'top:' + id, () => srcTracksOf(topTracksCache, Number(id), () => api(`/api/music/toplist?id=${Number(id)}`, null, 30000), 12)) };
