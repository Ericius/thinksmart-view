/* 网易云：我的歌单 / 热门歌单（2026-12-29 Claude r145，按四个来源的统一排版重写；取数沿用 Antigravity 12-29 的接口）
   墙上先是「我喜欢」「每日推荐」「私人 FM」，后面是自己的歌单；登录、换账号、音质在左边的「账号」里（account_ui.js）。搜索在左边的「搜索」里，和别的来源一起搜。
   公共部分（封面、列表页、正在放的那一张）在 sources.js，曲目行和播放用页面自己的 renderSongRows / playCurrentList。 */
let neStatus = null, neStatusAt = 0, neStatusErr = '';      // {logged_in, user, quality, skip_trial}；null = 还没问到
let neTab = 'mine', neKey = '', neTracks = [], neSeq = 0, neListSeq = 0;
const neLists = { mine: null, top: null }, neListAt = { mine: 0, top: 0 }, neListErr = { mine: '', top: '' }, neCache = new Map();

async function neApi(path, body = null, timeoutMs = 12000) {      // 自己取、不弹窗：这边连不上时只在这面墙上说
  const post = body !== null, ctrl = new AbortController(), tid = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const r = await fetch(path, { method: post ? 'POST' : 'GET', headers: post ? { 'Content-Type': 'application/json' } : undefined, body: post ? JSON.stringify(body) : undefined, cache: 'no-store', signal: ctrl.signal });
    return await r.json();
  } catch (_) {
    return { ok: false, error: '网易云没有回应，请稍后再试' };
  } finally {
    clearTimeout(tid);
  }
}
SRC.ne = {
  tab: () => 'netease',
  groups: () => [['mine', '我的歌单'], ['top', '热门歌单']],
  at: () => neTab,
  pick: k => { neTab = k; neKey = ''; srcOpen('netease', null); neDraw(); neLoad(); document.getElementById('neWall').scrollTop = 0; },
  back: () => { neKey = ''; srcOpen('netease', null); neDraw(); },
  keyOf: l => l === neTracks && neTracks.length && neKey ? 'ne:' + neKey : ''
};

/* ---------- 墙 ---------- */
const neTile = (key, name, o) => srcTile({ k: 'ne', v: key, key: 'ne:' + key, name, ...o });
const neFavOf = lists => (lists || []).find(p => /喜欢的音乐$/.test(p.name) && !p.subscribed) || null;
function neDraw() {
  const box = document.getElementById('neWall'), mine = neTab === 'mine', lists = neLists[neTab];
  if (!neStatus) return srcPut(box, neStatusErr ? srcMsg('网易云没有连上', neStatusErr, '<button type="button" class="btn-ghost" onclick="neLoad(true)">再试一次</button>') : srcMsg('', '正在连接网易云…'));
  if (!neStatus.logged_in && mine) return srcPut(box, srcMsg('还没有登录网易云', '登录以后，喜欢的音乐、每日推荐和自己的歌单都在这里', '<button type="button" class="btn-green" onclick="openAccount(\'ne\', \'netease\')">去登录</button><button type="button" class="btn-ghost" onclick="srcPick(\'top\')">先看热门歌单</button>'));
  const fav = mine ? neFavOf(lists) : null;
  const first = mine ? (fav ? neTile('pl:' + fav.id, '我喜欢', { art: SRC_ART.heart() }) : '') + neTile('day', '每日推荐', { art: SRC_ART.day() }) + neTile('fm', '私人 FM', { art: SRC_ART.fm() }) : '';
  const rest = (lists || []).filter(p => p !== fav).map(p => neTile('pl:' + p.id, p.name || '歌单', { cover: p.cover })).join('');
  const tail = lists ? (rest || mine ? '' : srcMsg('', '现在没有热门歌单')) : `<div class="src-tip">${esc(neListErr[neTab] || '正在读取歌单…')}</div>`;
  srcPut(box, first + rest + tail);
}
let neAskSeq = 0;
async function neAsk(force = false) {      // 登录了没有、是谁：一分钟问一次；「账号」页也用它
  if (!force && neStatus && monoNow() - neStatusAt < 60000) return;
  const seq = ++neAskSeq, r = await neApi('/api/music/netease/status', null, 6000);
  if (seq !== neAskSeq) return;
  if (r && r.ok) {
    neStatus = { logged_in: !!r.logged_in, user: r.user || null, quality: r.quality || 'exhigh', skip_trial: !!r.skip_trial };
    neStatusAt = monoNow();
    neStatusErr = '';
    if (!neStatus.logged_in) neLists.mine = null;
  } else if (!neStatus) neStatusErr = (r && r.error) || '请稍后再试';
  if (currentTab === 'netease') neDraw();
  accDraw();
}
async function neLoad(force = false) {      // 歌单五分钟读一次
  const seq = ++neSeq, tab = neTab;
  await neAsk(force);
  if (seq !== neSeq || !neStatus || (!neStatus.logged_in && tab === 'mine')) return;
  if (!force && neLists[tab] && monoNow() - neListAt[tab] < 300000) return;
  const r = await neApi(`/api/music/netease/playlists?kind=${tab === 'mine' ? 'user' : 'top'}`);
  if (seq !== neSeq) return;
  if (r && r.ok) {
    neLists[tab] = r.playlists || [];
    neListAt[tab] = monoNow();
    neListErr[tab] = '';
  } else neListErr[tab] = (r && r.error) || '歌单没有读出来，请稍后再试';
  neDraw();
  accDraw();
}
async function neFresh() {      // 登录、换人、退出以后：全部从头读
  neCache.clear();
  neStatus = null;
  neLists.mine = null;
  neTab = 'mine';
  neKey = '';
  srcOpen('netease', null);
  neDraw();
  await neLoad(true);
}

/* ---------- 一个列表 ---------- */
const neUrl = key => key === 'day' ? '/api/music/netease/daily' : key === 'fm' ? '/api/music/netease/fm' : '/api/music/netease/playlist/' + encodeURIComponent(key.slice(3));
async function neTracksOf(key) {
  const hit = neCache.get(key);
  if (hit && key !== 'fm' && monoNow() - hit.at < 180000) return hit.tracks;
  const r = await neApi(neUrl(key), null, 15000);
  if (!r || r.ok === false) throw new Error((r && r.error) || '歌单没有读出来，请稍后再试');
  const tracks = r.tracks || [];
  if (key !== 'fm') { neCache.set(key, { tracks, at: monoNow() }); while (neCache.size > 10) neCache.delete(neCache.keys().next().value); }
  return tracks;
}
async function neOpen(key, again = false) {
  const seq = ++neListSeq, p = [...(neLists.mine || []), ...(neLists.top || [])].find(x => 'pl:' + x.id === key), fav = p && p === neFavOf(neLists.mine);
  neKey = key;
  const name = key === 'day' ? '每日推荐' : key === 'fm' ? '私人 FM' : fav ? '我喜欢' : p ? p.name : '歌单', sub = document.getElementById('neSub'), box = document.getElementById('neSongs');
  srcOpen('netease', { name, sub: p && p.count ? `${p.count} 首` : '', cover: p && p.cover, art: key === 'day' ? SRC_ART.day() : key === 'fm' ? SRC_ART.fm() : fav ? SRC_ART.heart() : '' });
  document.getElementById('neBtnNext').hidden = key !== 'fm';
  document.getElementById('neBtnShuffle').hidden = key === 'fm';
  if (!again) { neTracks = []; setListEmpty(box, '<div class="list-empty">正在加载…</div>'); }
  try {
    const tracks = await neTracksOf(key);
    if (seq !== neListSeq || neKey !== key) return;
    neTracks = tracks;
    sub.textContent = p && p.count > tracks.length && tracks.length >= 100 ? `前 ${tracks.length} 首（共 ${p.count} 首）` : `${tracks.length} 首`;
    renderSongRows(neTracks, 'neSongs', 'neTracks', false, '这里还没有歌');
    box.scrollTop = 0;
  } catch (e) {
    if (seq === neListSeq && neKey === key) setListEmpty(box, listFailHtml(e, '歌单没有读出来'));
    if (seq === neListSeq && neKey === key) retryList(() => seq === neListSeq && neKey === key && currentTab === 'netease', () => neOpen(key));
  }
}
function neFavChanged() {      // 点了爱心，或者手机上改了：「我喜欢」下次重新读
  neCache.clear();
  neListAt.mine = 0;
  const fav = neFavOf(neLists.mine);
  if (currentTab === 'netease' && fav && neKey === 'pl:' + fav.id) neOpen(neKey, true);
}
SRC_ACT.ne = { open: key => neOpen(key), play: (key, el) => srcPlay(el, 'ne:' + key, () => neTracksOf(key)) };
window.openNeteaseMine = async () => {      // 长按爱心、主页的「我喜欢」：正在放网易云的歌时打开这边的
  neTab = 'mine';
  neKey = '';
  if (currentTab !== 'netease') switchTab('netease');
  else { srcOpen('netease', null); neDraw(); }
  if (!neLists.mine) await neLoad(true);
  const fav = neFavOf(neLists.mine);
  if (fav && currentTab === 'netease' && neTab === 'mine') neOpen('pl:' + fav.id);
};

/* ---------- 进来、露面 ---------- */
function neEnter() {
  neDraw();
  neLoad();
  srcSync();
}
function neVisible() {      // 音乐页露面或盖住时，主脚本的 syncMusicVisibility 会叫它
  if (isPageActive() && currentTab === 'netease' && srcPage() !== 'list') neEnter();
}
