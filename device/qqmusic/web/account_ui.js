/* 账号：QQ音乐和网易云的登录都在左边的「账号」里（2026-12-30 Claude r150）
   上面两块写着两家各是谁、登录了没有，点哪块下面就是哪一家：没登录是二维码，登录了是刷新、换账号、退出和音质。
   同一时间只有一张二维码，看得见才去问；换一家、离开这一页、音乐页被盖住，都会停。
   QQ 的状态跟着主脚本的 pollStatus 走，网易云的是 netease_ui.js 里的 neStatus。
   本文件在主脚本前面载入：顶层只放函数和自己的变量，主脚本里的变量都是用到时才读。 */
const ACC_NAME = { qq: 'QQ音乐', ne: '网易云' };
const ACC_QUALITY = { qq: [['lossless', '无损'], ['hq', '高品 320k'], ['standard', '标准']], ne: [['lossless', '无损'], ['exhigh', '极高 320k'], ['higher', '较高'], ['standard', '标准']] };
let accPart = 'qq', accBack = '';           // 在看哪一家；「去登录」是从哪一页来的，登录好了回那里
let accSwap = '', accPad = false;           // 登录着还要扫码：'qq' / 'ne' 换个账号，'renew' 同一个 QQ 再扫一次；accPad：在按 QQ 号
let accQuiet = '', accWant = '', accBusy = '';      // 过期了但说了「先不扫」的账号；刚点的音质；正在刷新歌单的那一家
let accArmed = '', accArmedAt = 0, accArmedT = 0;   // 「退出登录」按过第一下的那一家
let lastAccSig = '';

const qqExpired = () => qqSignedIn() && !!state.login_health && state.login_health.state === 'expired';
const qqLate = () => qqSignedIn() && !!state.login_health && ['soon', 'expired'].includes(state.login_health.state);      // 该重新扫一次了
const accWhen = n => n === 0 ? '今天到期' : n === 1 ? '明天到期' : n > 1 ? `还有 ${n} 天到期` : '快到期了';
const accReady = p => p === 'qq' ? accountStatusReady : !!neStatus;
const accIn = p => p === 'qq' ? qqSignedIn() : !!(neStatus && neStatus.logged_in);
const accScan = p => accReady(p) && (!accIn(p) || accSwap === p || p === 'qq' && (accSwap === 'renew' || qqExpired() && accQuiet !== accSigOf(state.user_profile)));

/* ---------- 打开、离开 ---------- */
function openAccount(part = '', back = '', swap = '') {      // 不说哪一家：QQ 过期了先看 QQ，不然看正在用的那个来源
  const src = SRC_OF[currentTab];
  accPart = part || (qqExpired() ? 'qq' : src === 'qq' || src === 'ne' ? src : accPart);
  accBack = back;
  accSwap = swap;
  accPad = false;
  if (currentTab === 'account') accEnter(); else switchTab('account');
}
function accEnter() {
  qrRetryAfter = 0;
  if (qqSignedIn()) accMode = state.user_profile.loginType === 'wx' ? 'wx' : 'qq';      // 上次用微信扫的，这次先摆微信的码
  accDraw();
  neAsk();
}
function accLeave() {
  accQrStop();
  accBack = accSwap = accQuiet = accArmed = '';
  accPad = false;
  qrRetryAfter = 0;
  if (state.login_health) updateLoginWarn(state.login_health);
}
function accVisible() {      // 音乐页露面或盖住时，主脚本的 syncMusicVisibility 会叫它
  if (!isPageActive()) accQrStop();
  else if (currentTab === 'account') accEnter();
}
function accPick(p) {
  if (p === accPart) return;
  accPart = p;
  accSwap = accArmed = '';
  accPad = false;
  qrRetryAfter = 0;
  accDraw();
}
function accSwitch(p) {
  accSwap = p === 'qq' && qqLate() ? 'renew' : p;
  accPad = false;
  accDraw();
}
function accCancel() {      // 不换了、先不扫：回到这一家的账号卡片
  if (accPart === 'qq' && qqExpired()) accQuiet = accSigOf(state.user_profile);
  accSwap = '';
  accPad = false;
  accDraw();
}
function accShowPad(on) { accPad = on; accDraw(); }

/* ---------- 画 ---------- */
function accDraw() {
  document.getElementById('tabBtnAcc').classList.toggle('need', qqLate());
  if (currentTab !== 'account') return;
  srcPut('accTabs', accTab('qq') + accTab('ne'));
  const p = accPart, scan = accScan(p), pad = scan && accPad && p === 'qq';
  srcPut('accBody', !accReady(p) ? (p === 'ne' && neStatusErr ? srcMsg('网易云没有连上', neStatusErr, '<button type="button" class="btn-ghost" onclick="neAsk(true)">再试一次</button>') : srcMsg('', '正在读取…')) :
    pad ? accPadHtml() : scan ? accScanHtml(p) : p === 'qq' ? accQqHtml() : accNeHtml());
  if (scan && !pad && isPageActive()) accQrStart(); else accQrStop();
}
function accTab(p) {
  const on = p === accPart, u = (p === 'qq' ? state.user_profile : neStatus && neStatus.user) || {}, sign = accIn(p), old = p === 'qq' && qqExpired();
  const pic = sign ? safeImg((p === 'qq' ? u.avatarUrl : u.avatar) || '') : '';
  const who = !accReady(p) ? (p === 'ne' && neStatusErr ? '没有连上' : '正在读取…') : !sign ? '没有登录' : old ? '登录过期了' : u.nickname || ACC_NAME[p] + '用户';
  return `<button type="button" class="qual-btn acc-tab${on ? ' active' : ''}" aria-pressed="${on}" onclick="accPick('${p}')"><span class="ava">${icon(p === 'qq' ? 'i-note' : 'i-cloud')}${pic ? `<img src="${esc(pic)}" alt="" onerror="this.remove()">` : ''}</span>` +
    `<span class="t"><b>${ACC_NAME[p]}</b><span${old ? ' class="bad"' : ''}>${esc(who)}</span></span></button>`;
}
const accBtn = (text, call, cls = 'btn-ghost', pic = '') => `<button type="button" class="${cls}" onclick="${call}">${pic ? icon(pic) : ''}${text}</button>`;
function accCard(p, line, bad = false) {
  return `<div class="src-card"><p class="acc-line${bad ? ' bad' : ''}">${esc(line)}</p><div class="src-opts">${accBtn(accBusy === p ? '正在刷新…' : '刷新歌单', `accRefresh('${p}')`, 'btn-ghost', 'i-refresh')}${accBtn(bad ? '重新扫码' : '换个账号', `accSwitch('${p}')`, 'btn-ghost', 'i-switch')}` +
    accBtn(accArmed === p ? '再按一下退出' : '退出登录', `accLogout('${p}')`, `btn-ghost btn-logout${accArmed === p ? ' armed' : ''}`) + '</div></div>';
}
const accQual = (p, now, more = '') => `<div class="src-card"><h4>播放音质</h4><div class="src-opts">${ACC_QUALITY[p].map(([k, n]) => accBtn(n, `accSetQuality('${p}', '${k}')`, `qual-btn${k === now ? ' active' : ''}`)).join('')}</div>${more}</div>`;
function accQqHtml() {
  const u = state.user_profile, h = state.login_health || {}, n = myPlaylists.length;
  const how = u.loginType === 'wx' ? '微信扫码登录' : u.isVip === false ? '只填了 QQ 号，扫码以后才能听会员歌曲' : '手机 QQ 扫码登录';
  const line = qqExpired() ? '登录过期了，重新扫码以后才能听会员歌曲和自己的歌单' : qqLate() ? `登录${accWhen(h.days_left)}，重新扫一下码就能接着用` : [how, n ? `${n} 个歌单` : loadingMine ? '正在读取歌单…' : '还没有读到歌单', h.deadline_text ? h.deadline_text + '到期' : ''].filter(Boolean).join(' · ');
  return accCard('qq', line, qqLate()) + accQual('qq', accWant || state.quality_level || 'lossless');
}
function accNeHtml() {
  const vip = Number((neStatus.user || {}).vip_type) > 0, n = (neLists.mine || []).length, skip = !!neStatus.skip_trial;
  return accCard('ne', [vip ? '黑胶会员' : '普通账号，会员歌曲只能试听', n ? `${n} 个歌单` : ''].filter(Boolean).join(' · ')) +
    accQual('ne', neStatus.quality, `<button type="button" class="src-sw" role="switch" aria-checked="${skip}" onclick="neSet({ skip_trial: ${!skip} })"><span>跳过只能试听 30 秒的歌</span><i></i></button>`);
}
/* 扫码和按 QQ 号是同一张卡片：左边一格是二维码或者数字键，右边是说明和按钮，来回换时位置不动 */
function accScanHtml(p) {
  const swap = accSwap === p, again = !swap && accIn(p);
  const title = swap ? '换个账号' : again ? '重新扫码登录' : p === 'qq' ? '扫码登录 QQ音乐' : '扫码登录网易云';
  const text = swap ? '用新的账号扫一下，原来的会自动退出' : again ? (qqExpired() ? '登录过期了，扫一下就能接着听' : `登录${accWhen((state.login_health || {}).days_left)}，扫一下就能接着用`) : p === 'qq' ? '登录以后，能听自己的歌单和会员歌曲' : '登录以后，喜欢的音乐、每日推荐和自己的歌单都能听';
  const seg = p === 'qq' ? `<div class="seg">${[['qq', '手机 QQ'], ['wx', '微信']].map(([k, t]) => accBtn(t, `accSetMode('${k}')`, `chip${k === accMode ? ' active' : ''}`)).join('')}</div>` : '';
  const more = (p === 'qq' && !again ? accBtn('输入 QQ 号', 'accShowPad(true)') : '') + (accIn(p) ? accBtn(swap ? '不换了' : '先不扫', 'accCancel()') : '');
  return `<div class="src-card acc-scan"><div class="code" id="accCode"></div><div class="t"><b>${title}</b><p>${text}</p>${seg}<span class="st" id="accSt" role="status"></span>${more ? `<div class="src-opts">${more}</div>` : ''}</div></div>`;
}
const accPadHtml = () => `<div class="src-card acc-scan"><div class="numpad">${[...'123456789x0<'].map(k => `<button type="button" class="num-key${k === 'x' || k === '<' ? ' fn' : ''}" data-n="${esc(k)}">${k === 'x' ? '清空' : k === '<' ? '⌫' : k}</button>`).join('')}</div>` +
  `<div class="t"><b>输入 QQ 号</b><p>不用扫码，能听公开的「我喜欢」和歌单；会员歌曲要扫码登录</p><input id="uinInput" class="uin-input" placeholder="QQ 号" readonly><span class="st" id="accSt" role="status"></span><div class="src-opts">${accBtn('改用扫码', 'accShowPad(false)')}${accBtn('登录', 'bindUin()', 'btn-green')}</div></div></div>`;
{      // 数字键：按住 ⌫ 连着删
  const box = document.getElementById('accBody');
  let t = 0, held = false;
  const put = n => { const e = document.getElementById('uinInput'); if (e) e.value = n === 'x' ? '' : n === '<' ? e.value.slice(0, -1) : (e.value + n).slice(0, 12); };
  box.addEventListener('click', e => { const k = e.target.closest('.num-key'); if (k && !held) put(k.dataset.n); held = false; });
  box.addEventListener('pointerdown', e => {
    const at = monoNow();
    clearInterval(t);
    held = false;
    if (e.target.closest('.num-key[data-n="<"]')) t = setInterval(() => { if (monoNow() - at > 400) { held = true; put('<'); } }, 70);
  });
  for (const n of ['pointerup', 'pointercancel']) box.addEventListener(n, () => clearInterval(t));
}

/* ---------- 扫码：一次只有一张，看得见才问，离开就停 ---------- */
let accMode = 'qq';      // QQ音乐用手机 QQ 还是微信扫
const accQr = { of: '', key: '', seq: 0, timer: 0 };      // of：这张码是给谁的；过期了 of 还在，不会自己再换一张
const accSay = t => String(t || '').replace(/，?请(重新)?点击刷新.*$/, '');      // 服务的话里那句「请点击刷新」说的是后台的按钮，这里按钮就在二维码上
const ACC_SCAN = {
  qq: {
    app: () => accMode === 'wx' ? '微信' : '手机 QQ', life: 300, every: 2000,
    make: () => api('/api/music/qr/create', { mode: accMode }).then(r => ({ ...r, key: r && r.qrsig, pic: r && r.qr_img })),
    ask: key => api('/api/music/qr/check', { qrsig: key, mode: accMode }).then(r => !r || !r.ok ? { end: accSay(r && r.error) || '没有登录成功，请再扫一次' } : r.code === 0 ? { in: true } : r.code === 66 ? {} : r.code === 67 ? { seen: true } : { end: r.code !== 65 && accSay(r.message) || '二维码过期了' }),
    fresh: () => accQqFresh()
  },
  ne: {
    app: () => '网易云音乐', life: 180, every: 2500,
    make: () => neApi('/api/music/netease/qr/create', {}, 10000).then(r => ({ ...r, pic: r && r.qr_data_url })),
    ask: key => neApi('/api/music/netease/qr/check', { key }, 8000).then(r => !r || !r.ok ? {} : r.code === 803 ? (r.logged_in ? { in: true } : { end: '没有登录成功，请再扫一次' }) : r.code === 802 ? { seen: true } : r.code === 800 ? { end: '二维码过期了' } : {}),
    fresh: () => neFresh()
  }
};
function accSetMode(m) {
  if (m === accMode) return;
  accMode = m;
  qrRetryAfter = 0;
  accDraw();
}
function accQrStop() {
  accQr.seq++;
  clearInterval(accQr.timer);
  accQr.timer = 0;
  if (accQr.key) srcHoldSaver(false);
  accQr.of = accQr.key = '';
}
async function accQrStart(again = false) {
  const p = accPart, s = ACC_SCAN[p], of = p === 'qq' ? p + accMode : p, code = document.getElementById('accCode'), st = document.getElementById('accSt');
  if (!again && (accQr.of === of || monoNow() < qrRetryAfter)) return;      // 已经有一张，或者刚才没生成出来、过一会儿再试
  accQrStop();
  const seq = accQr.seq, now = () => seq === accQr.seq;
  accQr.of = of;
  qrRetryAfter = 0;
  const over = (why, retry = false) => {
    if (accQr.key) srcHoldSaver(false);
    clearInterval(accQr.timer);
    accQr.key = '';
    if (retry) { accQr.of = ''; qrRetryAfter = monoNow() + 10000; }
    st.textContent = why;
    code.innerHTML = accBtn('换一张', 'accQrStart(true)', 'btn-green', 'i-refresh');
  };
  code.textContent = '正在生成二维码…';
  st.textContent = '';
  let r = null;
  try { r = await s.make(); } catch (_) { r = null; }
  if (!now()) return;
  const pic = safeQrImg((r && r.pic) || '');
  if (!r || !r.ok || !r.key || !pic) return over((r && r.error) || '二维码没有生成出来，看看大屏的网络', true);
  accQr.key = r.key;
  code.innerHTML = `<img src="${esc(pic)}" alt="二维码">`;
  st.textContent = `打开${s.app()}，扫一扫`;
  srcHoldSaver(true);      // 等着人扫的时候不会有人碰屏幕：先别进屏保，码自己过期了就放开
  const end = monoNow() + s.life * 1000;
  let busy = false;
  accQr.timer = setInterval(async () => {
    if (busy || !isPageActive()) return;
    if (monoNow() > end) return over('二维码过期了');
    busy = true;
    let a = {};
    try { a = await s.ask(r.key); } catch (_) { a = {}; } finally { busy = false; }
    if (!now()) return;
    if (a.end) return over(a.end);
    if (a.seen) st.textContent = '扫到了，请在手机上点确认';
    if (!a.in) return;
    accQrStop();
    st.textContent = '登录好了，正在读取歌单…';
    accQr.of = of;      // 新的状态读回来以前别又摆一张
    await s.fresh();
    if (accQr.of === of && !accQr.key) { accQr.of = ''; qrRetryAfter = monoNow() + 10000; }      // 状态没读回来：等下一次，10 秒后还是没登录再换一张
    accDone(p);
  }, s.every);
}
function accDone(p) {
  const back = accBack;
  accBack = accSwap = '';
  accPad = false;
  favHud(ACC_NAME[p] + '登录好了', true, 2200, false);
  if (currentTab === 'account' && back) switchTab(back);
  else accDraw();
}

/* ---------- QQ音乐 ---------- */
function updateAccountUi(profile) {      // 状态有变化、歌单读完，主脚本都会叫它
  if (!accountStatusReady) return accDraw();
  const sig = accSigOf(profile);
  if (sig !== lastAccSig) {
    lastAccSig = sig;
    favMid = '';
    favLiked = null;
    if (isPageActive()) syncFav();
    if (!myPlaylists.length) renderMineWall();      // 「去登录」和「正在读取」互换
  }
  accDraw();
  if (mineLoadedForAcc !== sig && !loadingMine && monoNow() >= mineRetryAfter && isPageActive()) {
    mineLoadedForAcc = sig;
    loadMine(true);
  }
}
async function accQqFresh() {      // 登录、换人、退出以后：歌单从头读
  lastAccSig = '';
  mineReqSeq++;
  loadingMine = false;
  mineLoadedForAcc = '';
  mineRetryAfter = 0;
  accSwap = '';
  plTracksCache.clear();
  myPlaylists = [];
  myPlaylistSongs = [];
  selectedPlId = '';
  srcOpen('mine', null);
  await pollStatus(true);
  if (!loadingMine && !mineLoadedForAcc) await loadMine(true);
}
let bindBusy = false;
async function bindUin() {
  const val = document.getElementById('uinInput').value.trim(), say = t => { const e = document.getElementById('accSt'); if (e) e.textContent = t; };
  if (!val || bindBusy) return;
  if (!/^[1-9]\d{4,11}$/.test(val.replace(/^0+/, ''))) return say('请输入 5～12 位的 QQ 号');
  bindBusy = true;
  stateMutSeq++;
  say('正在读取歌单…');
  try {
    const res = await api('/api/music/bind', { input: val });
    if (!res || !res.ok) return say((res && res.error) || '没有登录成功，请再试一次');
    await accQqFresh();
    accDone('qq');
  } catch (e) {
    say(errText(e, '没有登录成功，请稍后再试'));
  } finally {
    bindBusy = false;
  }
}

/* 2026-12-01 Claude：QQ 登录快到期 / 已过期时顶上提醒，点一下去扫码；点 × 这次先不提示。左边「账号」上的小点一直在 */
let loginWarnHidden = '';
function updateLoginWarn(lh) {
  let el = document.getElementById('loginWarn');
  const stt = lh && typeof lh === 'object' ? lh.state : '';
  const show = (stt === 'soon' || stt === 'expired') && currentTab !== 'account';
  const n = lh && Number.isInteger(lh.days_left) ? lh.days_left : null;
  const sig = show ? `${stt}:${n}` : '';
  if (!show || loginWarnHidden === sig) { if (el) el.classList.remove('show'); return; }
  const dt = lh && typeof lh.deadline_text === 'string' ? lh.deadline_text : '';
  const txt = stt === 'expired' ? 'QQ 音乐登录已过期，点这里重新扫码'
    : (n === 0 ? 'QQ 音乐登录今天到期，点这里重新扫码'
      : n === 1 ? 'QQ 音乐登录明天到期，点这里重新扫码'
        : `QQ 音乐登录还有 ${n} 天到期${dt ? `（${dt}）` : ''}，点这里重新扫码`);
  if (!el) {
    el = document.createElement('div');
    el.id = 'loginWarn';
    el.className = 'login-warn';
    el.setAttribute('role', 'status');
    el.innerHTML = '<button type="button" class="lw-go"></button><button type="button" class="lw-x" aria-label="这次先不提示">×</button>';
    el.querySelector('.lw-go').addEventListener('click', () => { el.classList.remove('show'); loginWarnHidden = el.dataset.sig || ''; openAccount('qq', '', 'renew'); });
    el.querySelector('.lw-x').addEventListener('click', (e) => { e.stopPropagation(); loginWarnHidden = el.dataset.sig || ''; el.classList.remove('show'); });
    document.body.appendChild(el);
  }
  el.dataset.sig = sig;
  el.classList.toggle('expired', stt === 'expired');
  const go = el.querySelector('.lw-go');
  if (go.textContent !== txt) go.textContent = txt;
  el.classList.add('show');
}

/* ---------- 两家一样的几个动作 ---------- */
async function accRefresh(p) {
  if (accBusy) return;
  accBusy = p;
  accDraw();
  let ok = false, why = '';
  try {
    if (p === 'qq') ok = await loadMine(true, true);
    else { neCache.clear(); await neLoad(true); why = neListErr.mine; ok = !why; }
  } finally {
    accBusy = '';
    accDraw();
  }
  favHud(ok ? `歌单刷新好了，共 ${(p === 'qq' ? myPlaylists : neLists.mine || []).length} 个` : why || '歌单没有读出来，请再试一次', ok, 2200, false);
}
async function accLogout(p) {      // 按两下才退，免得误碰；一下子连点两次不算
  const now = monoNow();
  clearTimeout(accArmedT);
  if (accArmed !== p || now - accArmedAt < 400) {
    if (accArmed !== p) accArmedAt = now;
    accArmed = p;
    accArmedT = setTimeout(() => { accArmed = ''; accDraw(); }, 5000);
    return accDraw();
  }
  accArmed = '';
  accDraw();
  if (p === 'ne') {
    const r = await neApi('/api/music/netease/logout', {}, 8000);
    if (!r || !r.ok) return favHud((r && r.error) || '没有退出成功，请再试一次', false, 2600, false);
    return neFresh();
  }
  mutInFlight++;
  stateMutSeq++;
  let out = false;
  try { out = (await api('/api/music/logout', {})).ok !== false; } catch (e) { out = false; } finally { mutInFlight = Math.max(0, mutInFlight - 1); }
  if (!out) return favHud('没有退出成功，请再试一次', false, 2600, false);
  await accQqFresh();
  renderFav();
}
async function accSetQuality(p, q) {
  if (p === 'ne') return neSet({ quality: q });
  accWant = q;
  accDraw();
  mutInFlight++;
  stateMutSeq++;
  let ok = false;
  try { ok = (await api('/api/music/quality', { quality_level: q })).ok !== false; } catch (e) { ok = false; } finally { mutInFlight = Math.max(0, mutInFlight - 1); }
  await pollStatus(true);
  if (accWant === q) accWant = '';
  accDraw();
  favHud(ok ? '已保存，下一首开始生效' : '没有保存成功，请再试一次', ok, ok ? 1800 : 2600, false);
}
async function neSet(change) {
  const was = { ...neStatus };
  Object.assign(neStatus, change);
  accDraw();
  const r = await neApi('/api/music/netease/settings', change, 8000);
  if (r && r.ok) return favHud('已保存，下一首开始生效', true, 1800, false);
  neStatus = was;
  accDraw();
  favHud((r && r.error) || '没有保存成功，请再试一次', false, 2600, false);
}
