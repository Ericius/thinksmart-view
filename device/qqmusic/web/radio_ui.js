/* 电台：收藏 / 音乐 / 广播 / 故事英语 / 相声评书（2026-12-29 Claude r145，数据和播放部分从 index.html 搬来）
   每个台一张封面：大字是台标，同一类一个颜色。直播点哪里都是播放；故事、相声点封面看选集，点播放键接着上次听。
   听了一半的在底边有一条进度。本文件在主脚本前面载入，公共部分在 sources.js。 */
let radioStations = [], radioFavSet = new Set(), selectedRadioCat = 'fav', radioCatPicked = false, activeRadioId = '', radioLoading = false, radioPlayBusy = false, radioLoadErr = false;
let pickerRadioId = '', pickerEpisodes = [], pickerResume = null, pickerLoading = false, pickerDesc = false;
let radioAudioMode = 'hifi';
const RADIO_AUDIO_LABELS = { hifi: '臻享增强', voice: '清澈人声', raw: '原声直通' };
const RADIO_GROUPS = [['fav', '收藏'], ['music_fm', '音乐'], ['fm', '广播'], ['kids', '故事英语'], ['crosstalk', '相声评书']];
const RADIO_HUE = { music_fm: 258, fm: 208, kids: 164, crosstalk: 22 };
SRC.radio = {
  tab: () => 'radio',
  groups: () => RADIO_GROUPS,
  at: () => radioCatNow(),
  pick: k => selectRadioCat(k),
  own: () => ['i-tune', '音效'],
  openOwn: () => { syncRadioAudioModeUi(radioAudioMode); srcOpen('radio', { page: 'own' }); },
  back: () => { if (pickerRadioId) closeRadioEpisodes(); else srcOpen('radio', null); }
};

/* ---------- 封面上写什么 ----------
   服务器给每个台一个两三字的台标；名字以地名开头的台，台标常常只是地名加一个字，看不懂，改成小字写地名、大字写内容。 */
const RADIO_WORDS = { '新概': '新概念', '单老': '单田芳', '米圈': '米小圈', '岳孙': '岳云鹏', '杨家': '杨家将' };
function stationArt(s) {
  const t = String(s.title || ''), h = RADIO_HUE[s.cat] || 208;
  const m = /^(?!经典|古典|爵士|欧美|怀旧|音乐|故事|英语)([\u4e00-\u9fff]{2})(音乐|经典|粤语|热歌|新闻|交通|文艺|综合|相声|普通话|电台(?:一|二)台)/.exec(t);
  if (!m || (s.cat !== 'fm' && s.cat !== 'music_fm')) return SRC_ART.word(RADIO_WORDS[s.mark] || s.mark || srcWord(t), h);
  const w = m[2].replace('电台', '');
  return SRC_ART.word(w, h).replace(/<em( class="s")?>/, `<em$1><small>${esc(m[1])}</small>`);
}
const stationProg = s => { const r = s.resume; return r && fmtResumeShort(r) ? (Number(r.dur) > 0 ? Number(r.sec) / Number(r.dur) * 100 : 8) : 0; };
const stationTile = s => srcTile({ k: s.kind === 'live' ? 'live' : 'ch', v: s.id, key: 'rd:' + s.id, name: s.title, art: stationArt(s), prog: stationProg(s) });
const stationAt = s => (s.resume && s.resume.updated) || 0;
function radioListOf(cat) {      // 收藏：收藏的在前，再接最近听了一半的（最多三个）；别的分类：听了一半的排前面
  const half = radioStations.filter(s => s.kind === 'channel' && fmtResumeShort(s.resume)).sort((a, b) => stationAt(b) - stationAt(a));
  if (cat !== 'fav') {
    const list = radioStations.filter(s => s.cat === cat), top = half.filter(s => s.cat === cat);
    return [...top, ...list.filter(s => !top.includes(s))];
  }
  const favs = [...radioFavSet].map(id => radioStations.find(s => s.id === id)).filter(Boolean);
  return [...favs, ...half.filter(s => !radioFavSet.has(s.id)).slice(0, 3)];
}
function radioCatNow() {      // 还没收藏过的，先看音乐台
  return selectedRadioCat === 'fav' && !radioCatPicked && radioStations.length && !radioListOf('fav').length ? 'music_fm' : selectedRadioCat;
}
function selectRadioCat(cat) {
  selectedRadioCat = cat;
  radioCatPicked = true;
  if (pickerRadioId) closeRadioEpisodes(false);
  else srcOpen('radio', null);
  renderRadioView();
  document.getElementById('radioGrid').scrollTop = 0;
}
function renderRadioView() {
  if (!radioStations.length) {
    return srcPut('radioGrid', radioLoadErr ? srcMsg('电台列表没有加载出来', '看看大屏的网络', '<button type="button" class="btn-ghost" onclick="loadRadioCatalog(true)">再试一次</button>') : srcMsg('', '正在读取电台…'));
  }
  const cat = radioCatNow(), list = radioListOf(cat);
  srcPut('radioGrid', srcTile({ k: 'rshuf', v: cat, name: '随便听个台', art: SRC_ART.dice() }) + list.map(stationTile).join('') +
    (cat === 'fav' && list.length < 8 ? '<div class="src-tip">听到喜欢的台，点下面的爱心就收藏到这里</div>' : ''));
  if (currentTab === 'radio') srcSync();
}
async function radioTile(id, el, run) {      // 正在放的再点一下是暂停；接通前播放键转一圈
  if (id && id === srcPlayingKey().replace(/^rd:/, '') && state.track && state.track.radio_id === id && (state.playing || state.paused)) return togglePlay();
  document.querySelectorAll('.src-tile.busy').forEach(x => x.classList.remove('busy'));
  if (el) el.classList.add('busy');
  try { await run(); } finally { if (el) el.classList.remove('busy'); }
}
function radioRandom(cat) {
  const live = cat === 'fav' && !radioListOf('fav').length ? radioStations.filter(s => s.kind === 'live') : radioListOf(cat);
  const pool = live.length > 1 ? live.filter(s => s.id !== activeRadioId) : live;
  const s = pool[Math.floor(Math.random() * pool.length)];
  return s ? playRadioStation(s.id, s.kind === 'channel') : undefined;
}
SRC_ACT.live = { play: (id, el) => radioTile(id, el, () => playRadioStation(id)) };
SRC_ACT.ch = { open: id => openRadioEpisodes(id), play: (id, el) => radioTile(id, el, () => playRadioStation(id)) };
SRC_ACT.rshuf = { play: (cat, el) => radioTile('', el, () => radioRandom(cat)) };

/* ---------- 音效 ---------- */
function syncRadioAudioModeUi(mode) {
  if (!mode || !RADIO_AUDIO_LABELS[mode]) return;
  radioAudioMode = mode;
  document.querySelectorAll('#radioQualSeg .qual-btn').forEach(el => el.classList.toggle('active', el.dataset.rq === mode));
}
let radioDspBusy = false;
async function setRadioAudioMode(mode) {
  if (!RADIO_AUDIO_LABELS[mode] || radioDspBusy) return;
  radioDspBusy = true;
  stateMutSeq++;
  mutInFlight++;
  let mutDone = false;
  const finishMut = () => { if (!mutDone) { mutDone = true; mutInFlight = Math.max(0, mutInFlight - 1); } };
  syncRadioAudioModeUi(mode);
  try {
    const r = await api('/api/music/radio/audio_mode', { mode }, 6000);
    if (r && r.ok) {
      syncRadioAudioModeUi(r.radio_audio_mode || mode);
      const desc = mode === 'hifi' ? '电台音质：臻享增强（全频母带调音+稳压）' : (mode === 'voice' ? '电台音质：清澈人声（强化评书吐字）' : '电台音质：原声直通');
      favHud(desc);
    } else if (r && r.error) {
      favHud(r.error, false);
    }
    finishMut();
    await pollStatus(true);
  } catch (e) {
    finishMut();
    await pollStatus(true);
  } finally {
    finishMut();
    radioDspBusy = false;
  }
}

/* ---------- 台单 ---------- */
let radioReqSeq = 0, pickerReqSeq = 0, radioPlaySeq = 0;
async function loadRadioCatalog(force = false) {
  if (radioLoading && !force) return;
  radioLoading = true;
  const mySeq = ++radioReqSeq;
  if (!radioStations.length && currentTab === 'radio' && !pickerRadioId) {
    radioLoadErr = false;
    renderRadioView();
  }
  try {
    const rRes = await apiCached('radio', '/api/music/radio', 6000, force);
    if (mySeq !== radioReqSeq) return;
    if (rRes && rRes.notModified && radioStations.length) {
      radioLoadErr = false;
      return;
    }
    const r = rRes ? rRes.data : null;
    if (r && r.ok && Array.isArray(r.stations)) {
      radioLoadErr = false;
      radioStations = r.stations;
      radioFavSet = new Set(Array.isArray(r.favs) ? r.favs : r.stations.filter(s => s.fav).map(s => s.id));
      if (typeof r.active_radio_id === 'string') activeRadioId = r.active_radio_id;
      if (r.radio_audio_mode) syncRadioAudioModeUi(r.radio_audio_mode);
      renderRadioView();
      renderFav();
    } else if (!radioStations.length) {
      radioLoadErr = true;
      if (currentTab === 'radio' && !pickerRadioId) renderRadioView();
    }
  } catch (e) {
    if (mySeq === radioReqSeq && !radioStations.length) {
      radioLoadErr = true;
      if (currentTab === 'radio' && !pickerRadioId) renderRadioView();
    }
  } finally {
    if (mySeq === radioReqSeq) radioLoading = false;
  }
}

function fmtResumeShort(res) {
  if (!res) return '';
  const idx = Number(res.idx) || 0;
  const sec = Number(res.sec) || 0;
  if (idx <= 0 && sec < 3) return '';
  return `续播 第${idx + 1}集 ${fmtTime(sec)}`;
}
function jsAttr(v) { return esc(JSON.stringify(String(v == null ? '' : v))); }

async function clearRadioProgress(sid) {
  try {
    const r = await api('/api/music/radio/progress', { id: sid, clear: true }, 5000);
    if (r && r.ok) {
      const st = radioStations.find(x => x.id === sid);
      if (st) st.resume = null;
      if (pickerRadioId === sid) { pickerResume = null; renderPickerEpisodes(); }
      renderRadioView();
      favHud('进度清掉了，下次从第一集开始', true, 2400, false);
    } else favHud((r && r.error) || '没有清掉，请再试一次', false, 2400, false);
  } catch (e) { favHud(errText(e, '没有清掉，请再试一次'), false, 2400, false); }
}

/* ---------- 选集 ---------- */
function syncPickerFav() {
  const b = document.getElementById('repBtnFav'), on = radioFavSet.has(pickerRadioId);
  b.classList.toggle('active', on);
  b.innerHTML = icon('i-heart').replace('class="i"', on ? 'class="i f"' : 'class="i"') + (on ? '已收藏' : '收藏');
}
async function openRadioEpisodes(sid) {
  const st = radioStations.find(s => s.id === sid);
  const mySeq = ++pickerReqSeq;
  pickerRadioId = sid;
  pickerEpisodes = [];
  pickerDesc = false;
  pickerResume = st ? st.resume : null;
  srcOpen('radio', { name: st ? st.title : '节目选集', sub: '正在加载分集列表…', art: st ? stationArt(st) : '' });
  document.getElementById('repBtnClear').hidden = true;
  syncPickerFav();
  document.getElementById('repBtnSort').textContent = '正序 ↑';
  setListEmpty(document.getElementById('radioEpList'), '<div class="list-empty">正在加载节目单…</div>');
  pickerLoading = true;
  try {
    const r = await api('/api/music/radio/episodes?id=' + encodeURIComponent(sid), null, 12000);
    if (mySeq !== pickerReqSeq || pickerRadioId !== sid) return;
    if (r && r.ok && Array.isArray(r.episodes)) {
      pickerEpisodes = r.episodes;
      pickerResume = r.resume || null;
      if (st) st.resume = pickerResume;
      renderPickerEpisodes(true);
    } else {
      document.getElementById('repSub').textContent = (r && r.error) || '加载失败';
      setListEmpty(document.getElementById('radioEpList'), '<div class="list-empty">暂时未能获取到分集列表，请稍后重试</div>');
    }
  } catch (e) {
    if (mySeq === pickerReqSeq && pickerRadioId === sid) {
      document.getElementById('repSub').textContent = '网络请求超时';
      setListEmpty(document.getElementById('radioEpList'), '<div class="list-empty">网络较慢，请返回再试一次</div>');
    }
  } finally {
    if (mySeq === pickerReqSeq) pickerLoading = false;
  }
}

function togglePickerSort() {
  if (!pickerRadioId || !pickerEpisodes.length) return;
  pickerDesc = !pickerDesc;
  renderPickerEpisodes(false);
}

function renderPickerEpisodes(autoScroll = false) {
  if (!pickerRadioId) return;
  const eps = pickerEpisodes;
  const res = pickerResume;
  const resShort = fmtResumeShort(res);
  document.getElementById('repSub').textContent = `共 ${eps.length} 集${resShort ? ' · 上次' + resShort.replace('续播 ', '') : ''}`;
  document.getElementById('repResumeLbl').textContent = resShort ? '续播上次' : '播放全部';
  document.getElementById('repBtnSort').textContent = pickerDesc ? '倒序 ↓' : '正序 ↑';
  document.getElementById('repBtnClear').hidden = !resShort;

  const box = document.getElementById('radioEpList');
  if (!eps.length) {
    setListEmpty(box, '<div class="list-empty">暂无分集</div>');
    return;
  }
  const curMid = (state.track && state.track.mid) || '';
  const curRid = (state.track && state.track.radio_id) || '';
  const indices = eps.map((_, idx) => idx);
  if (pickerDesc) indices.reverse();
  let playPos = -1, resPos = -1;
  for (let p = 0; p < indices.length; p++) {
    const origIdx = indices[p], t = eps[origIdx];
    const isCur = !!(curRid === pickerRadioId && ((curMid && t.mid === curMid) || (!curMid && state.index === origIdx)));
    if (isCur && playPos < 0) { playPos = p; break; }
    if (resPos < 0 && res && ((res.mid && t.mid === res.mid) || (!res.mid && res.idx === origIdx)) && (res.idx > 0 || res.sec >= 3)) resPos = p;
  }
  const targetPos = playPos >= 0 ? playPos : resPos;
  const epSig = `${pickerRadioId}:${pickerDesc ? 1 : 0}:${indices.length}`;
  const prevShown = (!autoScroll && box._epSig === epSig && box._epShown) ? box._epShown : 0;
  const targetMin = targetPos >= 0 ? Math.min(indices.length, Math.ceil((targetPos + 16) / ROWS_STEP) * ROWS_STEP) : 0;
  const initialCount = autoScroll
    ? (targetPos >= 0 ? Math.max(ROWS_STEP, targetMin) : Math.min(indices.length, ROWS_STEP))
    : Math.max(Math.min(indices.length, ROWS_STEP), prevShown, targetMin);
  const rowHtmlAt = pos => {
    const origIdx = indices[pos], t = eps[origIdx];
    const isCur = !!(curRid === pickerRadioId && ((curMid && t.mid === curMid) || (!curMid && state.index === origIdx)));
    const isRes = !isCur && !!(res && ((res.mid && t.mid === res.mid) || (!res.mid && res.idx === origIdx)) && (res.idx > 0 || res.sec >= 3));
    const thumbUrl = safeImg(t.thumb || t.cover || '') || DEFAULT_COVER;
    const resPill = isRes ? `<span class="rep-mark">上次 ${fmtTime(res.sec || 0)}</span>` : '';
    return `<div class="song-row${isCur ? ' playing' : ''}${isRes ? ' bookmarked' : ''}" data-mid="${esc(t.mid || '')}" data-title="${esc(t.title || '')}" data-idx="${origIdx}" onclick="playRadioEpisode(${jsAttr(pickerRadioId)}, ${origIdx})">
      <div class="row-idx">${isCur ? EQ_HTML : origIdx + 1}</div>
      <img class="row-thumb" src="${esc(thumbUrl)}" loading="lazy" decoding="async" onerror="this.onerror=null;this.src=DEFAULT_COVER">
      <div class="row-info">
        <div class="row-title">${resPill}${esc(t.title)}</div>
        <div class="row-sub"><span class="tx">${esc(t.artist || '')}</span></div>
      </div>
      <div class="row-dur">${t.duration ? fmtTime(t.duration) : ''}</div>
    </div>`;
  };
  const put = (from, count) => {
    const end = Math.min(indices.length, from + count);
    const parts = [];
    for (let p = from; p < end; p++) parts.push(rowHtmlAt(p));
    const left = indices.length - end;
    return left > 0 ? parts.join('') + listMoreHtml(`继续显示（还有 ${left} 集）`) : parts.join('');
  };
  setListEmpty(box, put(0, initialCount));
  let shown = initialCount;
  box._epSig = epSig;
  box._epShown = shown;
  if (shown < indices.length) {
    watchListMore(box, btn => {
      btn.insertAdjacentHTML('beforebegin', put(shown, ROWS_STEP));
      shown = Math.min(indices.length, shown + ROWS_STEP);
      box._epShown = shown;
      btn.remove();
      syncEqState();
    });
  }
  syncEqState();
  if (autoScroll) {
    requestAnimationFrame(() => {
      const target = box.querySelector('.song-row.playing') || box.querySelector('.song-row.bookmarked');
      if (target) target.scrollIntoView({ block: 'center' });
      else box.scrollTop = 0;
    });
  }
}

function closeRadioEpisodes(reload = true) {
  pickerReqSeq++;
  pickerLoading = false;
  pickerRadioId = '';
  pickerEpisodes = [];
  pickerDesc = false;
  setListEmpty(document.getElementById('radioEpList'), '');
  srcOpen('radio', null);
  if (reload) loadRadioCatalog(true);
  renderRadioView();
}

function playRadioEpisode(sid, idx) {
  playRadioStation(sid, false, idx, false);
}

function playPickerChannelResume() {
  if (!pickerRadioId) return;
  playRadioStation(pickerRadioId, false, null, false);
}

function syncRadioActiveUi(nextRadioId, isPlaying) {
  const rid = nextRadioId || '';
  const prevId = activeRadioId;
  if (rid === prevId) return;
  activeRadioId = rid;
  if (pickerRadioId && pickerEpisodes.length) renderPickerEpisodes(false);
  else {      // 刚听过的有声书：进度变了，墙上那条进度跟着变
    const prevSt = prevId ? radioStations.find(s => s.id === prevId) : null;
    if (currentTab === 'radio' && prevSt && prevSt.kind === 'channel') loadRadioCatalog(true);
  }
  renderFav();
}

async function playRadioStation(sid, shuffle = false, trackIndex = null, restart = false) {
  const op = beginCtrlOp(true, true);
  radioPlaySeq = op.seq;
  radioPlayBusy = true;
  clearPendingSeek();
  radioReqSeq++;
  radioLoading = false;
  const prevRadioId = activeRadioId;
  const st = radioStations.find(x => x.id === sid);
  if (st) {
    activeRadioId = sid;
    favHud(shuffle ? `正在换一批「${st.title}」…` : `正在连接「${st.title}」…`, true);
  }
  const payload = { id: sid, shuffle: !!shuffle, restart: !!restart };
  if (typeof trackIndex === 'number') payload.track_index = trackIndex;
  try {
    const r = await api('/api/music/radio/play', payload, 15000, op.signal);
    if (!op.isCurrent()) return;
    if (r && r.ok) {
      if (restart) {
        if (st) st.resume = null;
        if (pickerRadioId === sid) pickerResume = null;
      }
      if (op.seq === radioPlaySeq) radioPlayBusy = false;
      op.done();
      if (op.isCurrent() && mutInFlight === 0) await pollStatus(true);
      if (pickerRadioId === sid) renderPickerEpisodes(false);
      else if (currentTab === 'radio') loadRadioCatalog(true);
      if (r.message) favHud(r.message, true);
    } else {
      if (st && activeRadioId === sid) activeRadioId = prevRadioId;
      favHud((r && r.error) || '电台连接失败，请换一个试试', false);
      if (!radioStations.length && currentTab === 'radio' && !pickerRadioId) loadRadioCatalog(true);
    }
  } catch (e) {
    if (!op.isCurrent()) return;
    if (st && activeRadioId === sid) activeRadioId = prevRadioId;
    favHud('电台连接超时，请稍后重试', false);
    if (!radioStations.length && currentTab === 'radio' && !pickerRadioId) loadRadioCatalog(true);
  } finally {
    if (op.seq === radioPlaySeq) radioPlayBusy = false;
    op.done();
  }
}

async function toggleRadioStationFav(sid) {
  if (favBusy) return;
  favBusy = true;
  renderFav();
  try {
    if (!radioStations.length) await loadRadioCatalog(true);
    const want = !radioFavSet.has(sid);
    radioReqSeq++;
    radioLoading = false;
    const r = await api('/api/music/radio/fav', { id: sid, fav: want }, 6000);
    if (r && r.ok) {
      if (r.fav) radioFavSet.add(sid);
      else radioFavSet.delete(sid);
      favHud(r.message || (r.fav ? '已收藏频道' : '已取消收藏'), !!r.fav);
      renderRadioView();
      syncPickerFav();
      renderFav();
    } else {
      favHud((r && r.error) || '收藏操作失败，请重试', false);
    }
  } catch (e) {
    favHud('收藏操作失败，请检查网络', false);
  } finally {
    favBusy = false;
    renderFav();
  }
}
