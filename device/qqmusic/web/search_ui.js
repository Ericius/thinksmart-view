/* 搜索：一个搜索框搜完四个来源（2026-12-29 Claude r145，搜索框、联想和翻页从 index.html 搬来）
   默认搜全部：找到的电台在最前面，再是本机和 NAS 里的歌，QQ音乐 和网易云的一首隔一首；每行写清是哪边的。
   歌走 /api/music/find（一次问完、超过几秒没回应的不等），电台在页面里找。本文件在主脚本前面载入。 */
let searchSource = 'all';
let searchTracks = [];
const SINGERS = [
  '周杰伦', '陈奕迅', '林俊杰', '邓紫棋', '刀郎', '王菲', '张学友', '孙燕姿',
  '毛不易', '薛之谦', 'Beyond', '张杰', '李荣浩', '蔡依林', '五月天', '伍佰',
  '陶喆', '凤凰传奇', '粤语经典', '8090怀旧', '抖音热歌', 'Kpop热歌', '民谣精选', '轻音乐'
];
const AVA_COLORS = [
  ['#2bd389', '#0d7a55'], ['#5b8cff', '#2a46b3'], ['#ff7a8a', '#b8324a'], ['#ffb547', '#b86e12'],
  ['#a77bff', '#5b33b8'], ['#33c6e0', '#14778a'], ['#ff8f5a', '#b0461c'], ['#e86bd0', '#8e2a7c']
];
function initSingers() {
  const grid = document.getElementById('singerGrid');
  grid.innerHTML = SINGERS.map((name, i) => {
    const [a, b] = AVA_COLORS[i % AVA_COLORS.length];
    const ch = /^[A-Za-z0-9]/.test(name) ? name.slice(0, 2) : name.slice(0, 1);
    return `<button class="singer-btn" data-name="${esc(name)}" onclick="quickSinger(this.dataset.name)">
      <span class="singer-ava" style="background:linear-gradient(140deg, ${a}, ${b})">${esc(ch)}</span>
      <span>${esc(name)}</span>
    </button>`;
  }).join('');
}

// ===== 搜索框用屏幕键盘（和别的页面同一套中文拼音），QQ 音乐联想照旧 =====
// 2026-12-04 Claude：原来这里有一套音乐页自己的拼音键盘，用户要输入法统一，改用 kiosk 注入的 keyboard.js：
// 搜索框 data-kb-lang="zh" 默认中文，回车键叫「搜索」；词库里的歌手、歌名在这页排前面（pinyin.prefer('music')），
// 列表里见过的歌名、歌手也加进词库（只在这页的内存里）。拼音没选完时 keyboard.js 发 tskb-compose，拿「已上屏的字 +
// 正在拼的字母」去要联想；页面的「搜索」按钮先把没选的拼音按首选上屏再搜。
const smartboxCache = new Map();
let suggestTimer = 0;
let suggestAbort = null;
let kbComp = '';  // 屏幕键盘上正在拼、还没选的字母
const tsKb = () => window.ThinkSmartKeyboard || null;
const searchInp = () => document.getElementById('searchInput');
const searchTyping = () => document.activeElement === searchInp();

// 纯中文 2～8 个字的歌名、歌手加进拼音词库；括号里的版本说明、「 - 电视剧插曲」这类先去掉
const kbSeen = new Set(), kbLists = new WeakSet();
function kbLearn(items) {
  const k = tsKb();
  if (!items || !k || !k.pinyin || typeof k.pinyin.addWords !== 'function') return;
  if (typeof items === 'object' && !Array.isArray(items)) return;
  if (kbLists.has(items)) return;
  kbLists.add(items);
  const add = [];
  const take = s => {
    s = String(s || '').replace(/[（(【\[].*?[)）】\]]/g, '').split(/\s+[-–—]\s+/)[0].trim();
    if (/^[一-鿿]{2,8}$/.test(s) && !kbSeen.has(s) && kbSeen.size < 3000) { kbSeen.add(s); add.push(s); }
  };
  for (const t of items) {
    if (!t) continue;
    if (typeof t === 'string') { take(t); continue; }
    take(t.title || t.name);
    for (const s of String(t.artist || t.singer || '').split(/\s*[\/、,，&;；]\s*/)) take(s);
  }
  if (add.length) k.pinyin.addWords(add);
}

function initSearchKbd() {
  const k = tsKb(), inp = searchInp();
  if (k && k.pinyin && typeof k.pinyin.prefer === 'function') k.pinyin.prefer('music');
  kbLearn(SINGERS);
  inp.addEventListener('tskb-compose', e => {
    const t = (e.detail && e.detail.text) || '';
    if (t === kbComp) return;
    kbComp = t;
    if (t && (searchTracks.length || searchLoading || searchQuery)) resetSearchState();
    syncSearchFieldVal();
    syncSearchPanel();
    scheduleSmartbox();
  });
  inp.addEventListener('focus', () => {
    syncSearchPanel();
    if (inp.value.trim() || kbComp) scheduleSmartbox();
  });
  // 键盘收起（收起键、点了别处、换页）：联想收掉，歌手格子回来
  inp.addEventListener('blur', () => setTimeout(() => { if (!searchTyping()) closeTouchKbd(); }, 80));
  // 「键盘/收起」「搜索」「×」、联想行和搜索来源标签不抢输入框的焦点：键盘不收，拼了一半的字母还在。
  // WebKitGTK 4.1 + tapguard.js 在 pointerdown.preventDefault() 后会抑制 click，因此直接由 pointerdown / scroll-safe pointerup 触发。
  const KEEP_SEL = '#btnToggleKbd, #btnSearchGo, #searchClearBtn, .sug-row, #searchSourceChips .chip';
  const bar = document.getElementById('viewSearch');
  let scrollTap = null;
  bar.addEventListener('pointerdown', e => {
    const t = e.target && e.target.closest && e.target.closest(KEEP_SEL);
    if (!t) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    e.preventDefault();
    if (t.id === 'btnToggleKbd') { toggleTouchKbd(); return; }
    if (t.id === 'btnSearchGo') { doSearch(); return; }
    if (t.id === 'searchClearBtn') { kbdClear(); return; }
    scrollTap = { id: e.pointerId, el: t, x: e.clientX, y: e.clientY };
  });
  bar.addEventListener('pointermove', e => {
    if (!scrollTap || e.pointerId !== scrollTap.id) return;
    if (Math.hypot(e.clientX - scrollTap.x, e.clientY - scrollTap.y) >= 10) scrollTap = null;
  }, { passive: true });
  bar.addEventListener('pointerup', e => {
    if (!scrollTap || e.pointerId !== scrollTap.id) return;
    const tap = scrollTap;
    scrollTap = null;
    if (Math.hypot(e.clientX - tap.x, e.clientY - tap.y) >= 10) return;
    if (!tap.el.isConnected) return;
    if (tap.el.classList.contains('sug-row')) replaceAndSearch(tap.el.dataset.q);
    else if (tap.el.dataset.ssrc) setSearchSource(tap.el.dataset.ssrc);
  });
  bar.addEventListener('pointercancel', e => { if (scrollTap && e.pointerId === scrollTap.id) scrollTap = null; });
  bar.addEventListener('mousedown', e => {
    if (e.target && e.target.closest && e.target.closest(KEEP_SEL)) e.preventDefault();
  });
}

function syncSearchFieldVal() {
  const inp = searchInp();
  const wrap = document.getElementById('searchFieldWrap');
  if (wrap && inp) wrap.classList.toggle('has-val', !!(inp.value || kbComp));
}

// 歌手格子：没在打字、也没有搜索结果时显示（键盘开着、框里没字时也在，点一下就搜）；一打字就换成联想
function syncSearchPanel() {
  const inp = searchInp(), typing = searchTyping();
  const busy = searchTracks.length > 0 || searchLoading || !!searchQuery;  // 搜过了（含「搜索失败」「没找到」）就留着那块
  const showSingers = !(busy || (typing && (inp.value.trim() || kbComp)));
  document.getElementById('singerGrid').style.display = showSingers ? '' : 'none';
  document.getElementById('searchSongs').style.display = showSingers ? 'none' : '';
  const tg = document.getElementById('btnToggleKbd');
  const want = typing ? '收起' : '键盘';
  if (tg.dataset.st !== want) { tg.dataset.st = want; tg.innerHTML = icon(typing ? 'i-down' : 'i-kbd') + want; }
}

function cancelSuggestWork() {
  if (suggestTimer) { clearTimeout(suggestTimer); suggestTimer = 0; }
  if (suggestAbort) { try { suggestAbort.abort(); } catch (e) {} suggestAbort = null; }
}

function renderSmartboxList(items) {
  if (!searchTyping()) return;
  if (searchTracks.length > 0 || searchLoading) return;
  const box = document.getElementById('searchSongs');
  if (!items || !items.length) {
    if (box.querySelector('.sug-row')) box.innerHTML = '';
    return;
  }
  box.innerHTML = items.map(it =>
    `<div class="sug-row" data-q="${esc(it.query || it.title)}" onclick="if(!event.detail)replaceAndSearch(this.dataset.q)">` +
      `<span class="sug-badge${it.type === 'singer' ? ' singer' : ''}">${it.type === 'singer' ? '歌手' : '单曲'}</span>` +
      `<span class="sug-title">${esc(it.title)}</span>` +
      `<span class="sug-sub">${esc(it.sub || '')}</span>` +
    `</div>`
  ).join('');
}

function scheduleSmartbox() {
  cancelSuggestWork();
  if (!isPageActive()) return;
  const committed = (searchInp().value || '').trim();
  const cleanPy = kbComp.replace(/'/g, '');
  const key = (committed && cleanPy) ? (committed + cleanPy) : (cleanPy || committed);
  if (!key) {
    renderSmartboxList([]);
    return;
  }
  const hit = smartboxCache.get(key);
  if (hit) {
    renderSmartboxList(hit.items || []);
    return;
  }
  suggestTimer = setTimeout(async () => {
    suggestTimer = 0;
    if (!isPageActive()) return;
    const ctrl = new AbortController();
    suggestAbort = ctrl;
    const tmr = setTimeout(() => ctrl.abort(), 2800);
    try {
      const r = await fetch('/api/music/suggest?q=' + encodeURIComponent(key), { cache: 'no-store', signal: ctrl.signal });
      if (!r.ok) return;
      const data = await r.json();
      if (!isPageActive() || ctrl.signal.aborted || suggestAbort !== ctrl || !data || !data.ok) return;
      if (smartboxCache.size >= 80) smartboxCache.delete(smartboxCache.keys().next().value);
      smartboxCache.set(key, { words: data.words || [], items: data.items || [] });
      kbLearn(data.words || []);
      const curPy = kbComp.replace(/'/g, '');
      const curVal = (searchInp().value || '').trim();
      const curKey = (curVal && curPy) ? (curVal + curPy) : (curPy || curVal);
      const stillMatches = curKey === key && (cleanPy ? curPy === cleanPy : !kbComp);
      if (!stillMatches || currentTab !== 'search') return;
      renderSmartboxList(data.items || []);
    } catch (e) {} finally {
      clearTimeout(tmr);
      if (suggestAbort === ctrl) suggestAbort = null;
    }
  }, 130);
}

function openTouchKbd() {
  const inp = searchInp();
  if (document.activeElement !== inp) inp.focus();
  syncSearchPanel();
}

function closeTouchKbd() {
  cancelSuggestWork();
  if (searchTyping()) {
    const k = tsKb();
    if (k && typeof k.hide === 'function') k.hide();  // 没选的拼音一起丢掉
    searchInp().blur();
  }
  kbComp = '';
  const box = document.getElementById('searchSongs');
  if (box && box.querySelector('.sug-row')) box.innerHTML = '';  // 只收联想；搜索结果、「正在搜索」「搜索失败」都留着
  syncSearchFieldVal();
  syncSearchPanel();
}

function toggleTouchKbd() {
  if (searchTyping()) closeTouchKbd();
  else openTouchKbd();
}

const cap60 = s => Array.from(String(s || '')).slice(0, 60).join('');

function resetSearchState() {
  ++searchReqSeq;
  searchLoading = false;
  searchFailed = false;
  searchRetryAfter = 0;
  searchTracks = [];
  searchQuery = '';
  searchPage = 0;
  searchHasMore = false;
  setListEmpty(document.getElementById('searchSongs'), '');
}

// 没选的拼音丢掉（点了联想、歌手格子：那一项就是要搜的）
function dropSearchComp() {
  const k = tsKb();
  if (kbComp && k && typeof k.cancel === 'function') k.cancel();
  kbComp = '';
}

function replaceAndSearch(q) {
  dropSearchComp();
  searchInp().value = cap60(q);
  syncSearchFieldVal();
  doSearch();
}

function kbdClear() {
  cancelSuggestWork();
  dropSearchComp();
  resetSearchState();
  searchInp().value = '';
  syncSearchFieldVal();
  syncSearchPanel();
}

function onSearchInputManual(ev) {
  if (ev && ev.isComposing) {
    syncSearchFieldVal();
    return;
  }
  const el = searchInp();
  const capped = cap60(el.value);
  if (el.value !== capped) el.value = capped;
  if (searchTracks.length || searchLoading || searchQuery) resetSearchState();
  syncSearchFieldVal();
  syncSearchPanel();
  scheduleSmartbox();
}

async function quickSinger(name) {
  dropSearchComp();
  document.getElementById('searchInput').value = cap60(name);
  syncSearchFieldVal();
  await doSearch();
}

// Search results come 30 at a time; the next page loads when the list is scrolled near its end
// (or via the button at the bottom). Tapping a song / 播放全部 plays everything loaded so far.
const SEARCH_PAGE_SIZE = 30;
let searchQuery = '', searchPage = 0, searchHasMore = false, searchLoading = false, searchReqSeq = 0, searchFailed = false, searchRetryAfter = 0;

const SEARCH_SOURCES = [['all', '全部'], ['qq', 'QQ音乐'], ['ne', '网易云'], ['radio', '电台'], ['local', '本地']];
function renderSearchSourceChips() {
  srcPut('searchSourceChips', SEARCH_SOURCES.map(([k, n]) => `<button type="button" class="chip${searchSource === k ? ' active' : ''}" data-ssrc="${k}" onclick="if(!event.detail)setSearchSource('${k}')">${n}</button>`).join(''));
}

function setSearchSource(src) {
  if (!SEARCH_SOURCES.some(s => s[0] === src) || searchSource === src) return;
  const kbd = tsKb();
  if (kbComp && kbd && typeof kbd.commit === 'function') kbd.commit();
  syncSearchFieldVal();
  searchSource = src;
  renderSearchSourceChips();
  if ((document.getElementById('searchInput').value || '').trim()) doSearch();
}

/* 电台不用问服务器：台单已经在页面里，名字、说明里有这几个字就算。全部里最多放三个，排在最前面 */
const plainText = s => String(s || '').toLowerCase().replace(/[\s·・\-—_]+/g, '');
function searchStations(q, max) {
  const k = plainText(q);
  if (!k) return [];
  const score = s => { const t = plainText(s.title); return t === k ? 3 : t.includes(k) ? 2 : k.length >= 2 && (plainText(s.sub).includes(k) || (t.length >= 3 && k.includes(t))) ? 1 : 0; };
  return radioStations.map(s => [score(s), s]).filter(x => x[0]).sort((a, b) => b[0] - a[0]).slice(0, max).map(x => x[1]);
}
const stationRow = s => `<div class="song-row st-row" onclick="${s.kind === 'live' ? `playRadioStation(${jsAttr(s.id)})` : `openStation(${jsAttr(s.id)})`}"><div class="row-idx">${icon('i-radio')}</div><span class="src-box">${stationArt(s)}</span>
  <div class="row-info"><div class="row-title">${esc(s.title)}</div><div class="row-sub"><span class="src-tag">电台</span><span class="tx">${esc(s.sub)}</span></div></div><div class="row-dur${s.kind === 'live' ? ' live-tag' : ''}">${s.kind === 'live' ? '直播' : ''}</div></div>`;
async function openStation(id) {      // 搜到的故事、相声：到电台里打开它的选集
  switchTab('radio');
  if (!radioStations.length) await loadRadioCatalog();
  openRadioEpisodes(id);
}
const searchTagOf = t => t.is_subsonic ? nasSourceBadge(t) : { ne: '网易云', local: '本地', qq: 'QQ' }[srcOfTrack(t)] || 'QQ';

async function doSearch() {
  // 屏幕键盘上拼了一半就按了「搜索」：没选的拼音按首选上屏再搜
  const kbd = tsKb();
  if (kbComp && searchTyping() && kbd && typeof kbd.commit === 'function') kbd.commit();
  syncSearchFieldVal();
  const q = document.getElementById('searchInput').value.trim();
  if (!q) return;
  closeTouchKbd();
  document.getElementById('singerGrid').style.display = 'none';
  document.getElementById('searchSongs').style.display = '';
  ++searchReqSeq;
  searchQuery = q; searchPage = 0; searchTracks = []; searchHasMore = true; searchLoading = false; searchFailed = false; searchRetryAfter = 0;
  const box = document.getElementById('searchSongs');
  box.scrollTop = 0;
  if (searchSource !== 'qq' && searchSource !== 'ne' && searchSource !== 'local' && !radioStations.length) loadRadioCatalog().then(() => { if (searchQuery === q) putStations(); });
  if (searchSource === 'radio') {
    searchHasMore = false;
    return setListEmpty(box, searchStations(q, 40).map(stationRow).join('') || `<div class="list-empty">${radioStations.length ? `没有找到叫「${esc(q)}」的电台` : '正在读取电台…'}</div>`);
  }
  setListEmpty(box, '<div class="list-empty">正在搜索…</div>');
  await loadMoreSearch();
}

function putStations() {      // 全部：找到的电台放在歌的前面
  const box = document.getElementById('searchSongs');
  if (searchSource === 'radio') return void setListEmpty(box, searchStations(searchQuery, 40).map(stationRow).join('') || `<div class="list-empty">没有找到叫「${esc(searchQuery)}」的电台</div>`);
  if (searchSource !== 'all') return;
  box.querySelectorAll('.st-row').forEach(e => e.remove());
  const rows = searchStations(searchQuery, 3).map(stationRow).join('');
  if (!rows) return;
  if (!searchTracks.length && !searchLoading) setListEmpty(box, rows);
  else if (searchTracks.length) box.insertAdjacentHTML('afterbegin', rows);
}
async function loadMoreSearch() {
  if (searchLoading || !searchHasMore || !searchQuery) return;
  const q = searchQuery, reqSeq = searchReqSeq;
  searchFailed = false;
  searchLoading = true; updateSearchMore();
  try {
    const res = await api('/api/music/find', { query: q, limit: SEARCH_PAGE_SIZE, page: searchPage + 1, source: searchSource }, 14000);
    if (reqSeq !== searchReqSeq) return;                 // a newer search replaced this one
    if (res && res.login) {      // 只搜网易云，可是还没登录
      searchHasMore = false;
      return setListEmpty(document.getElementById('searchSongs'), srcMsg('还没有登录网易云', '登录以后才能搜那边的歌', '<button type="button" class="btn-green" onclick="openAccount(\'ne\', \'search\')">去登录</button>'));
    }
    if (!res || res.ok === false) throw new Error((res && res.error) || 'search failed');
    const seen = new Set(searchTracks.map(t => t.mid || t.url).filter(Boolean));
    const fresh = (res.tracks || []).filter(t => {
      const k = t.mid || t.url;
      if (!k || seen.has(k)) return false;
      seen.add(k);
      return true;
    });
    searchPage += 1;
    searchHasMore = !!res.has_more && fresh.length > 0;
    const box = document.getElementById('searchSongs');
    const prevLen = searchTracks.length;
    searchTracks = searchTracks.concat(fresh);
    if (prevLen > 0 && box.querySelector('.song-row')) {
      if (fresh.length) {
        const html = fresh.map((t, j) => songRowHtml(t, prevLen + j, 'searchTracks')).join('');
        const moreBtn = document.getElementById('searchMore');
        if (moreBtn && moreBtn.parentNode === box) moreBtn.insertAdjacentHTML('beforebegin', html);
        else box.insertAdjacentHTML('beforeend', html);
        syncEqState();
      }
    } else {
      const top = box.scrollTop;
      renderSongRows(searchTracks, 'searchSongs', 'searchTracks', false, `没有找到「${q}」，换个歌名或歌手试试`);
      box.scrollTop = top;
      if (!prevLen) putStations();
    }
    if ((res.away || []).length) favHud(`${res.away.join('、')}现在连不上，没搜到那边的歌`, false, 6000);
  } catch (e) {
    if (reqSeq === searchReqSeq) {
      searchFailed = true;
      searchRetryAfter = monoNow() + 3000;
      if (!searchTracks.length) {
        setListEmpty(document.getElementById('searchSongs'), `<div class="list-empty">${esc(errText(e, '搜索没有完成，请稍后再试'))}</div>`);
        searchLoading = false;
        putStations();
      }
    }
  } finally {
    if (reqSeq === searchReqSeq) { searchLoading = false; updateSearchMore(); }
  }
}

function updateSearchMore() {
  const box = document.getElementById('searchSongs');
  let b = document.getElementById('searchMore');
  if (!searchTracks.length) { if (b) b.remove(); return; }
  if (!b) {
    b = document.createElement('button');
    b.id = 'searchMore'; b.className = 'load-more'; b.onclick = () => loadMoreSearch();
  }
  if (b.parentNode !== box || box.lastElementChild !== b) box.appendChild(b);
  b.disabled = searchLoading || !searchHasMore;
  b.textContent = searchLoading ? '正在加载更多…'
    : searchFailed && searchHasMore ? `加载失败，点此重试（已显示 ${searchTracks.length} 首）`
    : searchHasMore ? `加载更多（已显示 ${searchTracks.length} 首）`
    : `共 ${searchTracks.length} 首，已全部显示`;
}

document.getElementById('searchSongs').addEventListener('scroll', (e) => {
  const box = e.target;
  if (box.scrollTop > 36 && searchTracks.length > 0 && !kbComp && searchTyping()) closeTouchKbd();
  if (monoNow() >= searchRetryAfter && box.scrollHeight - box.scrollTop - box.clientHeight < 240) loadMoreSearch();
}, { passive: true });
