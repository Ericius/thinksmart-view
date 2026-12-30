/* 网易云：我的歌单 / 热门歌单 / 账号（2026-12-29 Claude r145，按四个来源的统一排版重写；取数和扫码沿用 Antigravity 12-29 的接口）
   墙上先是「我喜欢」「每日推荐」「私人 FM」，后面是自己的歌单；没登录时二维码直接在这里。搜索在左边的「搜索」里，和别的来源一起搜。
   公共部分（封面、列表页、正在放的那一张）在 sources.js，曲目行和播放用页面自己的 renderSongRows / playCurrentList。 */
const NE_QUALITY = [['lossless', '无损'], ['exhigh', '极高 320k'], ['higher', '较高'], ['standard', '标准']];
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
  own: () => !neStatus ? null : neStatus.logged_in ? ['i-user', '账号'] : null,
  openOwn: () => { neDrawAccount(); srcOpen('netease', { page: 'own' }); },
  back: () => { neQrStop(); neKey = ''; srcOpen('netease', null); neDraw(); },
  keyOf: l => l === neTracks && neTracks.length && neKey ? 'ne:' + neKey : ''
};

/* ---------- 墙 ---------- */
const neTile = (key, name, o) => srcTile({ k: 'ne', v: key, key: 'ne:' + key, name, ...o });
const neFavOf = lists => (lists || []).find(p => /喜欢的音乐$/.test(p.name) && !p.subscribed) || null;
function neDraw() {
  const box = document.getElementById('neWall'), mine = neTab === 'mine', lists = neLists[neTab];
  if (!neStatus) return srcPut(box, neStatusErr ? srcMsg('网易云没有连上', neStatusErr, '<button type="button" class="btn-ghost" onclick="neLoad(true)">再试一次</button>') : srcMsg('', '正在连接网易云…'));
  if (!neStatus.logged_in && mine) {
    if (!box.querySelector('.src-qr')) { box._html = ''; srcPut(box, `<div class="src-msg" style="padding-top:8px">${neQrHtml('扫码登录网易云', '登录后，喜欢的音乐、每日推荐和自己的歌单都在这里')}</div>`); }
    return neQrStart(box);
  }
  neQrStop();
  const fav = mine ? neFavOf(lists) : null;
  const first = mine ? (fav ? neTile('pl:' + fav.id, '我喜欢', { art: SRC_ART.heart() }) : '') + neTile('day', '每日推荐', { art: SRC_ART.day() }) + neTile('fm', '私人 FM', { art: SRC_ART.fm() }) : '';
  const rest = (lists || []).filter(p => p !== fav).map(p => neTile('pl:' + p.id, p.name || '歌单', { cover: p.cover })).join('');
  const tail = lists ? (rest || mine ? '' : srcMsg('', '现在没有热门歌单')) : `<div class="src-tip">${esc(neListErr[neTab] || '正在读取歌单…')}</div>`;
  srcPut(box, first + rest + tail);
}
async function neLoad(force = false) {      // 状态一分钟问一次，歌单五分钟读一次
  const seq = ++neSeq, tab = neTab;
  if (force || !neStatus || monoNow() - neStatusAt > 60000) {
    const r = await neApi('/api/music/netease/status', null, 6000);
    if (seq !== neSeq) return;
    if (r && r.ok) {
      neStatus = { logged_in: !!r.logged_in, user: r.user || null, quality: r.quality || 'exhigh', skip_trial: !!r.skip_trial };
      neStatusAt = monoNow();
      neStatusErr = '';
      if (!neStatus.logged_in) neLists.mine = null;
    } else if (!neStatus) neStatusErr = (r && r.error) || '请稍后再试';
    neDraw();
    if (currentTab === 'netease') srcSync();
  }
  if (!neStatus || (!neStatus.logged_in && tab === 'mine')) return;
  if (!force && neLists[tab] && monoNow() - neListAt[tab] < 300000) return;
  const r = await neApi(`/api/music/netease/playlists?kind=${tab === 'mine' ? 'user' : 'top'}`);
  if (seq !== neSeq) return;
  if (r && r.ok) {
    neLists[tab] = r.playlists || [];
    neListAt[tab] = monoNow();
    neListErr[tab] = '';
  } else neListErr[tab] = (r && r.error) || '歌单没有读出来，请稍后再试';
  neDraw();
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

/* ---------- 账号 ---------- */
function neDrawAccount() {
  const box = document.getElementById('neOwn'), u = (neStatus && neStatus.user) || {}, vip = Number(u.vip_type) > 0;
  neQrStop();
  if (!neStatus || !neStatus.logged_in) return;
  box.innerHTML = `<div class="src-card"><div class="src-who"><span class="ava">${icon('i-user')}</span><span class="t"><b>${esc(u.nickname || '网易云用户')}</b><span>${vip ? '黑胶会员' : '普通账号，会员歌曲只能试听'}</span></span></div>` +
    `<div class="src-opts"><button type="button" class="btn-ghost" onclick="neRefresh()">${icon('i-refresh')}刷新歌单</button><button type="button" class="btn-ghost" onclick="neSwitch()">${icon('i-switch')}换个账号</button><button type="button" class="btn-ghost btn-logout" onclick="neLogout(this)">退出登录</button></div></div>` +
    `<div class="src-card"><h4>播放音质</h4><div class="src-opts" id="neQual">${NE_QUALITY.map(([k, n]) => `<button type="button" class="qual-btn${neStatus.quality === k ? ' active' : ''}" onclick="neSet({ quality: '${k}' })">${n}</button>`).join('')}</div></div>` +
    `<div class="src-card"><button type="button" class="src-sw${neStatus.skip_trial ? ' on' : ''}" role="switch" aria-checked="${neStatus.skip_trial}" onclick="neSet({ skip_trial: !neStatus.skip_trial })"><span>跳过只能试听 30 秒的歌</span><i></i></button></div>`;
}
async function neSet(change) {
  const was = { ...neStatus };
  Object.assign(neStatus, change);
  neDrawAccount();
  const r = await neApi('/api/music/netease/settings', change, 8000);
  if (r && r.ok) return favHud('已保存，下一首开始生效', true, 1800, false);
  neStatus = was;
  neDrawAccount();
  favHud((r && r.error) || '没有保存成功，请再试一次', false, 2600, false);
}
async function neRefresh() {
  neCache.clear();
  neTab = 'mine';
  await neLoad(true);
  favHud(neListErr.mine || `歌单刷新好了，共 ${(neLists.mine || []).length} 个`, !neListErr.mine, 2200, false);
}
function neSwitch() {
  const box = document.getElementById('neOwn');
  box.innerHTML = `<div class="src-card">${neQrHtml('用新的账号扫码', '扫码成功后换成新的账号，原来的自动退出')}</div>`;
  neQrStart(box);
}
let neLogoutT = 0;
async function neLogout(btn) {      // 按两下才退，免得误碰
  if (!btn.classList.contains('armed')) {
    btn.classList.add('armed');
    btn.textContent = '再按一下退出';
    clearTimeout(neLogoutT);
    neLogoutT = setTimeout(() => { btn.classList.remove('armed'); btn.textContent = '退出登录'; }, 4000);
    return;
  }
  clearTimeout(neLogoutT);
  const r = await neApi('/api/music/netease/logout', {}, 8000);
  if (!r || !r.ok) return favHud((r && r.error) || '没有退出成功，请再试一次', false, 2600, false);
  neStatus = { ...neStatus, logged_in: false, user: null };
  neStatusAt = monoNow();
  neLists.mine = null;
  neCache.clear();
  SRC.ne.back();
}

/* ---------- 扫码：只在看得见二维码的时候问，离开就停 ---------- */
let neQrSeq = 0, neQrKeyNow = '', neQrTimer = 0;
const neQrHtml = (title, text) => `<div class="src-qr"><b>${title}</b><div class="code">正在生成二维码…</div><span class="st" role="status">打开手机上的网易云音乐，扫一扫</span><span>${text}</span></div>`;
const neQrBox = () => ['neWall', 'neOwn'].map(id => document.querySelector(`#${id} .src-qr`)).find(e => e && e.offsetParent);
function neQrStop() {
  if (neQrKeyNow || neQrTimer) srcHoldSaver(false);
  neQrSeq++;
  neQrKeyNow = '';
  clearInterval(neQrTimer);
  neQrTimer = 0;
}
async function neQrStart(box) {
  const el = box.querySelector('.src-qr');
  if (!el || neQrKeyNow || !isPageActive()) return;
  neQrStop();
  const seq = neQrSeq, code = el.querySelector('.code'), st = el.querySelector('.st'), end = Date.now() + 180000;
  const over = why => { neQrStop(); st.textContent = why; code.innerHTML = `<button type="button" class="btn-green">${icon('i-refresh')}换一张</button>`; code.firstChild.onclick = () => neQrStart(box); };
  code.textContent = '正在生成二维码…';
  neQrKeyNow = '…';
  const r = await neApi('/api/music/netease/qr/create', {}, 10000);
  if (seq !== neQrSeq) return;
  const pic = safeQrImg((r && r.qr_data_url) || '');
  if (!r || !r.ok || !r.key || !pic) return over((r && r.error) || '二维码没有生成出来');
  neQrKeyNow = r.key;
  code.innerHTML = `<img src="${esc(pic)}" alt="二维码">`;
  st.textContent = '打开手机上的网易云音乐，扫一扫';
  srcHoldSaver(true);
  let busy = false;
  neQrTimer = setInterval(async () => {
    if (busy || !isPageActive()) return;
    if (!neQrBox() || currentTab !== 'netease') return neQrStop();
    if (Date.now() > end) return over('二维码过期了');
    busy = true;
    const c = await neApi('/api/music/netease/qr/check', { key: r.key }, 8000);
    busy = false;
    if (seq !== neQrSeq || !c || !c.ok) return;
    if (c.code === 800) return over('二维码过期了');
    st.textContent = c.message || '等手机扫码…';
    if (c.code !== 803) return;
    neQrStop();
    if (!c.logged_in) return over('没有登录成功，请再扫一次');
    neCache.clear();
    neStatus = null;
    neLists.mine = null;
    neTab = 'mine';
    neKey = '';
    srcOpen('netease', null);
    neDraw();
    await neLoad(true);
    favHud('网易云登录好了', true, 2200, false);
  }, 2500);
}

/* ---------- 进来、离开、看不见 ---------- */
function neEnter() {
  neDraw();
  neLoad();
  srcSync();
}
function neVisible() {      // 音乐页露面或盖住时，主脚本的 syncMusicVisibility 会叫它
  if (!isPageActive() || currentTab !== 'netease') return neQrStop();
  if (srcPage() === 'list') return;
  if (srcPage() === 'own') { const b = document.getElementById('neOwn'); return b.querySelector('.src-qr') ? neQrStart(b) : undefined; }
  neEnter();
}
