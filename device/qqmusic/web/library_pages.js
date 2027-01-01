/* 飞牛完整曲库只保留当前页。播放交给设备续接，不依赖音乐页常驻。 */
const FN_ALL = 'fnmusic:all', libById = id => document.getElementById(id);
function fnPager() {
  let bar = libById('fnPages');
  if (!bar) {
    bar = document.createElement('nav');
    bar.id = 'fnPages';
    bar.setAttribute('aria-label', '歌曲翻页');
    bar.innerHTML = `<button type="button" class="btn-ghost">上一页</button>
      <input type="range" min="1" step="1" aria-label="选择歌曲页">
      <span></span>
      <button type="button" class="btn-ghost">下一页</button>`;
    libById('libContentBox').before(bar);
    const [prev, range, counter, next] = bar.children;
    const change = page => readFnPage(page, libTracks.fnPage);
    range.oninput = () => { counter.textContent = range.value + ' / ' + range.max; };
    range.onchange = () => change(Number(range.value));
    prev.onclick = () => change(libTracks.fnPage.page - 1);
    next.onclick = () => change(libTracks.fnPage.page + 1);
  }
  return bar;
}

function hideFnPager() { const el = libById('fnPages'); if (el) el.hidden = true; }

function setFnPager(meta, busy) {
  const bar = fnPager(), [prev, range, counter, next] = bar.children;
  const pages = Math.ceil(meta.total / meta.size);
  bar.hidden = meta.page === 1 && !meta.more;
  prev.disabled = busy || meta.page === 1;
  next.disabled = busy || !meta.more;
  range.hidden = !pages;
  range.disabled = busy;
  range.max = pages || meta.page;
  range.value = meta.page;
  counter.textContent = pages ? meta.page + ' / ' + pages : '第 ' + meta.page + ' 页';
}

async function fnPageTracks(page) {
  const r = await api('/api/music/playlist/tracks', { id: page === 1 ? FN_ALL : FN_ALL + ':' + page }, 8500);
  if (!r || !r.ok || !r.scope || r.page !== page) throw new Error(r?.error || '请重新读取飞牛曲库');
  const {tracks, size, scope, total, more} = r;
  tracks.fnPage = {page, size, scope, total, more};
  return tracks;
}

const fnPageLabel = ({total, page}) => total == null ? '第 ' + page + ' 页' : '曲库共 ' + total + ' 首';

async function readFnPage(page, previous) {
  const seq = ++libReqSeq, sig = lastSubSig, box = libById('libContentBox');
  const here = () => seq === libReqSeq && sig === lastSubSig && libNasNow() === 'fnmusic' && libNasViewBySrc.fnmusic === FN_ALL;
  const sub = libById('libSub');
  if (previous) {
    setFnPager(previous, true);
    sub.textContent = '正在读第 ' + page + ' 页…';
  } else {
    hideFnPager();
    libTracks = [];
    setListEmpty(box, '<div class="list-empty">正在读取歌曲…</div>');
  }
  try {
    const tracks = await fnPageTracks(page);
    if (!here()) return;
    if (previous && (previous.scope !== tracks.fnPage.scope || (tracks.fnPage.total != null && (page - 1) * tracks.fnPage.size >= tracks.fnPage.total))) return readFnPage(1);
    libTracks = tracks;
    sub.textContent = fnPageLabel(tracks.fnPage);
    setFnPager(tracks.fnPage, false);
    if (page !== previous?.page) box.scrollTop = 0;
    renderSongRows(tracks, 'libContentBox', 'libTracks', false,
      tracks.fnPage.total === 0 ? '曲库里还没有歌曲' : '本页没有可播放的歌曲');
  } catch (e) {
    if (!here()) return;
    const msg = nasErrText(e, nasNameOf('fnmusic'));
    if (previous) {
      setFnPager(previous, false);
      sub.textContent = fnPageLabel(previous);
      favHud(msg, false);
    } else {
      sub.textContent = '读取失败';
      setListEmpty(box, `<div class="list-empty">${esc(msg)}<button type="button" class="btn-ghost" onclick="readFnPage(1)">重试</button></div>`);
    }
  }
}

function updateQueueCount(st) {
  const n = st.queue_len || 0, key = st.fn_scope ? 'all-' + n : n;
  if (lastQCount === key) return;
  lastQCount = key;
  libById('qCount').textContent = n || '';
  libById('queueSub').textContent = !n ? '' : st.fn_scope ? `本批 ${n} 首 · 自动续播` : `${n} 首，点哪首放哪首`;
}

function shuffleWholeLibrary(scope) {
  return playCurrentList({fnPage: {scope, page: 1}}, null, 'lib:' + FN_ALL, true);
}

function playLibrary(shuffle) {
  if (!libTracks.fnPage) return shuffle ? shufflePlayList(libTracks) : playCurrentList(libTracks, 0);
  return playCurrentList(libTracks, null, 'lib:' + FN_ALL, shuffle);
}

function fnPlayRequest(list, idx, shuffle) {
  const {scope, page} = list.fnPage;
  return {fn_library: {scope, page, mid: list[idx]?.mid, shuffle}};
}

function packPlayTracks(list, idx) {
  let sub = list, outIdx = Math.max(0, Math.min(idx | 0, list.length - 1));
  if (list.length > 200) {
    const start = Math.max(0, Math.min(outIdx - 100, list.length - 200));
    sub = list.slice(start, start + 200);
    outIdx -= start;
  }
  return { tracks: sub.map(({ headers, ...rest }) => rest), index: outIdx };
}

/* ---------- NAS：一个歌单、一张专辑 ---------- */
async function selectLibNasView(viewId, btnEl, force = false) {
  const src = activeNasSource(), key = String(viewId || `${src}:random`), random = key === `${src}:random`, star = key === `${src}:starred`;
  libNasViewBySrc[src] = key;
  if (!libNasNow()) return;
  hideFnPager();
  const refresh = libById('btnLibRefresh');
  refresh.hidden = !random;
  refresh.disabled = false;
  libById('btnLibShuffle').hidden = random;
  if (key === FN_ALL) {
    srcOpen('library', { name: '全部歌曲', sub: '读取中…', art: SRC_ART.all() });
    const prev = force !== true && libTracks.fnPage;
    return readFnPage(prev?.page || 1, prev);
  }
  const reqSeq = ++libReqSeq, name = nasNameOf(src);
  const al = subAlbumsCacheBySrc[src].list.find(a => a.pl_id === key), sp = (myNasPlaylists[src] || []).find(x => x.id === key);
  let title = random ? '随便听听' : star ? '我喜欢' : al ? al.name : sp ? cleanName(sp.name) : name;
  if (title.startsWith(name + ' · ')) title = title.slice(name.length + 3);
  const by = al ? [al.artist, al.year].filter(Boolean).join(' · ') : '', sub = (n, total) => [by, random && src === 'fnmusic' && total ? `随机 ${n} / 共 ${total} 首` : `${n} 首`].filter(Boolean).join(' · ');
  const n0 = al?.song_count ?? (!random && sp?.count), subEl = libById('libSub');
  srcOpen('library', { name: title, sub: n0 ? sub(n0) : by || '读取中…', art: random ? SRC_ART.dice() : star ? SRC_ART.heart() : '', cover: (al || sp)?.cover });
  const box = libById('libContentBox'), cached = (!force || force === 'batch') && plTracksCache.get(key);
  const here = () => reqSeq === libReqSeq && libNasNow() === src && libNasViewBySrc[src] === key;
  if (cached) {
    libTracks = cached.tracks;
    subEl.textContent = sub(libTracks.length, cached.total);
    renderSongRows(libTracks, 'libContentBox', 'libTracks', false);
    if (!force && monoNow() - cached.at <= 180000) return;
  } else if (force !== 'keep' || !box.firstChild) {
    libTracks = [];
    setListEmpty(box, `<div class="list-empty">正在读取${esc(name)}…</div>`);
  }
  refresh.disabled = key === 'fnmusic:random';
  try {
    const res = await api('/api/music/playlist/tracks', { id: key }, 12000);
    if (res?.ok === false) throw new Error(res.error || '');
    const tracks = res.tracks || [], nextSig = tracksSig(tracks);
    if (!here()) return;
    plTracksCache.set(key, { tracks, total: res.total, sig: nextSig, at: monoNow() });
    while (plTracksCache.size > 10) plTracksCache.delete(plTracksCache.keys().next().value);
    libTracks = tracks;
    subEl.textContent = sub(tracks.length, res.total);
    if (!cached || nextSig !== cached.sig || !box.querySelector('.song-row')) renderSongRows(libTracks, 'libContentBox', 'libTracks', false);
  } catch (e) {
    if (!here()) return;
    if (cached && force === 'batch') favHud(nasErrText(e, name), false);
    if (!cached && (force !== 'keep' || !box.querySelector('.song-row'))) setListEmpty(box, `<div class="list-empty">${esc(nasErrText(e, name))}</div>`);
  } finally {
    if (here()) refresh.disabled = false;
  }
}
SRC_ACT.lib = { open: id => selectLibNasView(id, null, /:random$/.test(id)), play: (id, el) => srcPlay(el, 'lib:' + id, () => id === FN_ALL ? fnPageTracks(1) : plTracksOf(id)) };
