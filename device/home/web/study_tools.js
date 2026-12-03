/* ThinkSmart View 学习工具箱交互（英语快查词典 · 不规则动词与生词本 · 初高中数理化速查与单位换算） */
(() => {
  'use strict';

  const ICO_SPK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5L6 9H2v6h4l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14"/></svg>';
  const ICO_STAR = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l2.9 5.9 6.5.9-4.7 4.6 1.1 6.5L12 17.8 6.2 20.9l1.1-6.5L2.6 9.8l6.5-.9z"/></svg>';
  const ICO_BS = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 6H9l-6 6 6 6h12a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2z"/><path d="M17 9l-6 6M11 9l6 6"/></svg>';
  const ICO_SEARCH = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>';
  const HIST_KEY = 'ts.dictHist.v1';
  const TR_MAX = 6;

  let DATA = null, dataLoading = null, ttsQueueTimer = 0, ttsPlaySeq = 0;
  const stTool = {
    // Dict
    dictTab: 'lookup',     // lookup | verbs | vocab
    q: '',
    kbHide: false,
    bankCat: 'hist',       // hist | 中考 | 高考 | 写作替换
    curWord: null,
    wordStack: [],         // 点词连查返回栈
    trFull: false,
    onlineSugs: [],
    typos: [],
    offline: false,
    lookupSeq: 0,
    hist: loadHist(),
    verbGrp: 'ALL',        // ALL | CONF | RAND10 | AAA | ABA | ABB | ABC
    verbRand: [],
    verbMask: false,
    verbRevealed: new Set(),
    vocab: [],
    vocabLoaded: false,
    vcMode: 'all',         // all | mask_zh (看英想中) | mask_en (看中想英)
    vcRev: new Set(),
    // STEM
    stemTab: 'unit',       // unit | elem | sol | form
    ucCat: 'speed',
    ucUnit: 'km_h',
    ucVal: '72',
    ucSi: null,
    ucFresh: true,
    selZ: 26,              // Fe default
    solSel: [4, 3],        // BaSO4 default
    fmStage: 'ALL',        // ALL | 初中 | 高中
    fmSubj: 'ALL',         // ALL | 数学 | 物理 | 化学
    // FX
    fxGrp: 'hot',          // hot | all | asia | euus | other
    fxBase: 'CNY',
    fxPrev: 'USD',
    fxVal: '100',
    fxCny: null,
    fxFresh: true,
    fxRates: null,
    fxMeta: { source: '', quote_time: '', updated_at: 0, offline: false, loading: false },
    fxTimer: 0,
  };

  const LATIN_WORD_RE = /^[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s'.-]{0,49}$/;
  function cleanWordToken(w) {
    return String(w || '').replace(/[（(][^）)]*[）)]/g, '').split('/')[0].replace(/[’‘]/g, "'").trim();
  }

  async function ensureData() {
    if (DATA) return DATA;
    if (!dataLoading) {
      dataLoading = fetch('/study_data.json', { cache: 'no-cache' })
        .then(r => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
        .then(j => {
          DATA = j;
          if (j.core_words && j.core_words[0] && !stTool.curWord) stTool.curWord = j.core_words[0];
          if (!stTool.hist.length) stTool.bankCat = '中考';
          return j;
        })
        .catch(() => { dataLoading = null; return null; });
    }
    return dataLoading;
  }

  async function ensureVocab() {
    if (stTool.vocabLoaded) return;
    stTool.vocabLoaded = true;
    try {
      const r = await api('/api/home/vocab');
      if (r && Array.isArray(r.items)) stTool.vocab = r.items;
    } catch (e) { stTool.vocabLoaded = false; }
  }

  function loadHist() {
    try {
      const a = JSON.parse(localStorage.getItem(HIST_KEY) || '[]');
      return Array.isArray(a) ? a.filter(x => x && typeof x.w === 'string' && x.w).slice(0, 16) : [];
    } catch (e) { return []; }
  }

  function pushHist(w, e) {
    w = String(w || '').trim();
    if (!w) return;
    const wl = w.toLowerCase();
    const old = stTool.hist.find(x => x.w.toLowerCase() === wl);
    const tr0 = e && e.trs && e.trs[0] ? `${e.trs[0].pos || ''} ${e.trs[0].tran || ''}`.trim() : '';
    const m = (tr0 || (old && old.m) || '').slice(0, 42);
    stTool.hist = [{ w, m }, ...stTool.hist.filter(x => x.w.toLowerCase() !== wl)].slice(0, 16);
    try { localStorage.setItem(HIST_KEY, JSON.stringify(stTool.hist)); } catch (err) {}
  }

  function clearHist() {
    stTool.hist = [];
    if (stTool.bankCat === 'hist') stTool.bankCat = '中考';
    try { localStorage.removeItem(HIST_KEY); } catch (err) {}
  }

  // 重画一个页面：keep 时列表停在原处；reset 里列出的滚动区回到顶部
  function paint(pane, html, opt) {
    const keep = !!(opt && opt.keep), reset = (opt && opt.reset) || [];
    const pos = {};
    if (keep) pane.querySelectorAll('[data-sk]').forEach(el => { pos[el.dataset.sk] = [el.scrollTop, el.scrollLeft]; });
    pane.innerHTML = html;
    if (keep) pane.querySelectorAll('[data-sk]').forEach(el => {
      const p = pos[el.dataset.sk];
      if (p && !reset.includes(el.dataset.sk)) { el.scrollTop = p[0]; el.scrollLeft = p[1]; }
    });
  }

  // 按下就执行（用在不滚动的按键和标签上；滚动列表里的按钮用 click，滑动时不会误点）
  function fastTap(container, selector, handler) {
    if (!container) return;
    let act = null, repDelay = 0, repTick = 0;
    const stopRep = () => {
      if (repDelay) { clearTimeout(repDelay); repDelay = 0; }
      if (repTick) { clearInterval(repTick); repTick = 0; }
    };
    container.addEventListener('pointerdown', e => {
      if (e.button && e.button !== 0) return;
      const el = e.target.closest(selector);
      if (!el) return;
      e.preventDefault();
      stopRep();
      if (act && act !== el) act.classList.remove('tl-press');
      clearTimeout(el._tlT);
      act = el; el._tlAt = performance.now();
      el.classList.add('tl-press');
      handler(el, e);
      if (el.dataset && (el.dataset.dk === 'BS' || el.dataset.uck === 'BS' || el.dataset.fxk === 'BS')) {
        repDelay = setTimeout(() => {
          repDelay = 0;
          repTick = setInterval(() => {
            if (!el.isConnected || act !== el) { stopRep(); return; }
            handler(el, e);
          }, 65);
        }, 400);
      }
    });
    const rel = () => {
      stopRep();
      if (!act) return;
      const b = act; act = null;
      clearTimeout(b._tlT);
      b._tlT = setTimeout(() => b.classList.remove('tl-press'), Math.max(0, 85 - (performance.now() - (b._tlAt || 0))));
    };
    container.addEventListener('pointerup', rel);
    container.addEventListener('pointercancel', rel);
    container.addEventListener('pointerleave', rel);
    window.addEventListener('blur', rel);
  }

  function bindPressFx() {
    const root = $('toolPage');
    if (!root || root._tlFx) return;
    root._tlFx = true;
    let cur = null, x0 = 0, y0 = 0, t0 = 0;
    const off = () => {
      if (!cur) return;
      const b = cur; cur = null;
      clearTimeout(b._fxT);
      b._fxT = setTimeout(() => b.classList.remove('tl-tap'), Math.max(0, 90 - (performance.now() - t0)));
    };
    root.addEventListener('pointerdown', e => {
      const b = e.target && e.target.closest ? e.target.closest('.tl-pane button') : null;
      if (!b) return;
      off();
      cur = b; x0 = e.clientX; y0 = e.clientY; t0 = performance.now();
      clearTimeout(b._fxT);
      b.classList.add('tl-tap');
    }, true);
    root.addEventListener('pointermove', e => {
      if (cur && Math.max(Math.abs(e.clientX - x0), Math.abs(e.clientY - y0)) > 10) { cur.classList.remove('tl-tap'); cur = null; }
    }, true);
    window.addEventListener('pointerup', off, true);
    window.addEventListener('pointercancel', off, true);

    // 支持外接键盘在「英语词典」「单位换算」「汇率换算」直接输入
    window.addEventListener('keydown', e => {
      if (!root.classList.contains('show') || $('modal').classList.contains('show')) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const tool = root.dataset.tool;
      if (tool === 'dict' && stTool.dictTab === 'lookup') {
        if (e.key === 'Backspace') { e.preventDefault(); applyDictKey('BS'); }
        else if (e.key === 'Delete') { e.preventDefault(); applyDictKey('CLR'); }
        else if (e.key === 'Enter') { e.preventDefault(); applyDictKey('GO'); }
        else if (/^[a-zA-Z]$/.test(e.key)) { e.preventDefault(); applyDictKey(e.key.toLowerCase()); }
        else if (e.key === '-' || e.key === "'" || e.key === ' ') { e.preventDefault(); applyDictKey(e.key); }
      } else if (tool === 'stem' && stTool.stemTab === 'unit' && DATA) {
        if (/^[0-9.]$/.test(e.key)) { e.preventDefault(); ucKey(e.key); }
        else if (e.key === 'Backspace') { e.preventDefault(); ucKey('BS'); }
        else if (e.key === 'Delete') { e.preventDefault(); ucKey('AC'); }
        else if (e.key === 'e' || e.key === 'E') { e.preventDefault(); ucKey('E'); }
        else if (e.key === '-') { e.preventDefault(); ucKey('±'); }
      } else if (tool === 'fx') {
        if (/^[0-9.]$/.test(e.key)) { e.preventDefault(); fxKey(e.key); }
        else if (e.key === 'Backspace') { e.preventDefault(); fxKey('BS'); }
        else if (e.key === 'Delete') { e.preventDefault(); fxKey('AC'); }
        else if (e.key === 's' || e.key === 'S') { e.preventDefault(); fxKey('SWAP'); }
      }
    });
  }

  function stopDictAudio() {
    ttsPlaySeq++;
    clearTimeout(ttsQueueTimer);
    ttsQueueTimer = 0;
    const aud = $('tlDictAudio');
    if (aud) {
      aud.onended = null;
      aud.onerror = null;
      if (!aud.paused) { try { aud.pause(); } catch (e) {} }
      try { aud.removeAttribute('src'); aud.load(); } catch (e) {}
    }
    document.querySelectorAll('.iv-spk.on, .dc-tts-btn.on, .dc-sent-spk.on, .vc-btn.on').forEach(b => b.classList.remove('on'));
  }

  // 直接用原生 <audio> 播放后端解码好的 48kHz WAV（避免 WebKitGTK WebAudio 44.1kHz 流触发 ARM 重采样卡顿）
  async function playTtsUrl(url) {
    const seq = ttsPlaySeq;
    const aud = $('tlDictAudio');
    if (!aud) return 'err';
    return await new Promise(resolve => {
      let done = false;
      const fin = res => {
        if (done) return;
        done = true;
        aud.onended = null;
        aud.onerror = null;
        resolve(seq === ttsPlaySeq ? res : 'abort');
      };
      try { aud.pause(); } catch (e) {}
      aud.onended = () => fin('ok');
      aud.onerror = () => fin('err');
      aud.src = url;
      aud.load();
      const p = aud.play();
      if (p && p.catch) p.catch(() => fin('err'));
    });
  }

  function ttsUrlFor(w, type = 2) {
    if (type === 3) {
      const sent = String(w || '').trim().slice(0, 215);
      return sent ? `/api/home/dict/tts?word=${encodeURIComponent(sent)}&type=3` : '';
    }
    const clean = cleanWordToken(w);
    return (clean && LATIN_WORD_RE.test(clean))
      ? `/api/home/dict/tts?word=${encodeURIComponent(clean)}&type=${type}`
      : '';
  }

  function speakWord(w, type = 2, btn = null) {
    if (btn && btn.classList.contains('on')) { stopDictAudio(); return; }
    const url = ttsUrlFor(w, type);
    if (!url) return;
    stopDictAudio();
    const seq = ttsPlaySeq;
    if (btn) btn.classList.add('on');
    playTtsUrl(url).then(res => {
      if (seq !== ttsPlaySeq) return;
      if (btn) btn.classList.remove('on');
      if (res === 'err') toast('发音需要联网');
    });
  }

  // 不规则动词三态连读：依次朗读原形 → 过去式 → 过去分词（点击播放中的按钮可随时停止）
  async function speakVerbThree(iv, btn) {
    if (!iv) return;
    if (btn && btn.classList.contains('on')) { stopDictAudio(); return; }
    const isRead = iv.v === 'read';
    const forms = [iv.v, isRead ? 'red' : iv.pt, isRead ? 'red' : iv.pp].map(s => ttsUrlFor(s, 2)).filter(Boolean);
    if (!forms.length) return;
    stopDictAudio();
    const seq = ttsPlaySeq;
    if (btn) btn.classList.add('on');
    for (let i = 0; i < forms.length; i++) {
      if (seq !== ttsPlaySeq) break;
      const res = await playTtsUrl(forms[i]);
      if (seq !== ttsPlaySeq || res === 'abort') break;
      if (res === 'err') { toast('发音需要联网'); break; }
      if (i < forms.length - 1) {
        await new Promise(r => { ttsQueueTimer = setTimeout(r, 140); });
      }
    }
    if (btn && seq === ttsPlaySeq) btn.classList.remove('on');
  }

  function isVocabSaved(w) {
    const wl = String(w || '').toLowerCase();
    return stTool.vocab.some(x => String(x.w || '').toLowerCase() === wl);
  }

  function syncVocabUi() {
    const e = stTool.curWord, sb = $('dcStarBtn');
    if (sb && e) {
      const saved = isVocabSaved(e.w);
      sb.classList.toggle('saved', saved);
      const sp = sb.querySelector('span');
      if (sp) sp.textContent = saved ? '已收藏' : '加入生词';
    }
    const pill = document.querySelector('#dcSubBar [data-dtab="vocab"]');
    if (pill) pill.textContent = `我的生词本 (${stTool.vocab.length})`;
  }

  async function toggleVocabWord(entry) {
    if (!entry || !entry.w) return;
    const tr0 = (entry.trs && entry.trs[0]) ? `${entry.trs[0].pos || ''} ${entry.trs[0].tran || ''}`.trim() : '';
    try {
      const j = await api('/api/home/vocab', { action: 'toggle', w: entry.w, ph: entry.us || entry.uk || '', m: tr0.slice(0, 120) });
      if (j && Array.isArray(j.items)) {
        stTool.vocab = j.items;
        toast(j.saved ? `已加入生词本：${entry.w}` : `已移出生词本：${entry.w}`);
        syncVocabUi();
      }
    } catch (e) { toast('保存生词失败'); }
  }

  /* ==================== 1. 英语快查词典 + 不规则动词 + 生词本 ==================== */
  let dictTimer = 0;
  function ivEntry(iv) {
    return {
      w: iv.v, uk: iv.ph, us: iv.ph, exams: ['不规则动词'],
      trs: [{ pos: 'v.', tran: iv.zh }],
      wfs: [{ k: '过去式', v: iv.pt }, { k: '过去分词', v: iv.pp }],
      phrases: iv.warn ? [{ p: '考点提示', m: iv.warn }] : [], sents: [],
    };
  }
  const ivBase = iv => iv.v.split(' ')[0].toLowerCase();

  function localEntry(wl) {
    if (!DATA) return null;
    const cw = DATA.core_words.find(x => x.w.toLowerCase() === wl);
    if (cw) return Object.assign({ exams: cw.lvl ? [cw.lvl] : [] }, cw);
    const iv = DATA.irregular_verbs.find(x => ivBase(x) === wl || x.pt.toLowerCase().split('/').includes(wl) || x.pp.toLowerCase().split('/').includes(wl));
    return iv ? ivEntry(iv) : null;
  }

  // 轻量编辑距离（离线拼写容错，如 acheive → achieve）
  function editDist(a, b) {
    if (Math.abs(a.length - b.length) > 2) return 9;
    const dp = Array.from({ length: b.length + 1 }, (_, j) => j);
    for (let i = 1; i <= a.length; i++) {
      let prev = dp[0]; dp[0] = i;
      for (let j = 1; j <= b.length; j++) {
        const tmp = dp[j];
        dp[j] = a[i - 1] === b[j - 1] ? prev : 1 + Math.min(prev, dp[j], dp[j - 1]);
        prev = tmp;
      }
    }
    return dp[b.length];
  }

  function fuzzyLocalMatches(q) {
    if (!DATA || q.length < 4 || !/^[a-z]+$/i.test(q)) return [];
    const ql = q.toLowerCase(), maxD = ql.length >= 6 ? 2 : 1;
    const cand = [];
    for (const x of DATA.core_words) {
      const d = editDist(ql, x.w.toLowerCase());
      if (d > 0 && d <= maxD) cand.push({ d, w: x.w, m: (x.trs[0] && x.trs[0].tran) || '' });
    }
    for (const iv of DATA.irregular_verbs) {
      const b = ivBase(iv), d = editDist(ql, b);
      if (d > 0 && d <= maxD && !cand.some(c => c.w.toLowerCase() === b)) cand.push({ d, w: b, m: `v. ${iv.zh}` });
    }
    return cand.sort((a, b) => a.d - b.d).slice(0, 4);
  }

  function offlineMatches(q) {
    if (!DATA) return [];
    const ql = q.trim().toLowerCase();
    if (!ql) {
      if (stTool.bankCat === 'hist' && stTool.hist.length) return stTool.hist.slice(0, 14);
      const lvl = stTool.bankCat === 'hist' ? '中考' : stTool.bankCat;
      return DATA.core_words.filter(x => (x.lvl || '中考') === lvl).slice(0, 14)
        .map(x => ({ w: x.w, m: (x.trs[0] && x.trs[0].tran) || '', ref: x }));
    }
    const out = [], seen = new Set();
    // 先后：拼写完全一样 → 变形完全一样（found → find）→ 开头一样 → 变形开头一样 → 只是释义里提到（如「替换 good」）
    const rank = (wl, forms) => (wl === ql ? 0 : forms.includes(ql) ? 1 : wl.startsWith(ql) ? 2 : forms.some(p => p.startsWith(ql)) ? 3 : 4);
    for (const x of DATA.core_words) {
      const wl = x.w.toLowerCase();
      if (wl.startsWith(ql) || (x.trs && x.trs.some(t => String(t.tran || '').includes(ql)))) {
        seen.add(wl);
        out.push({ w: x.w, m: (x.trs[0] && x.trs[0].tran) || '', ref: x, r: rank(wl, []) });
      }
    }
    for (const iv of DATA.irregular_verbs) {
      const base = ivBase(iv);
      const forms = `${iv.pt}/${iv.pp}`.toLowerCase().split('/').map(p => p.trim());
      if (!seen.has(base) && (base.startsWith(ql) || forms.some(p => p.startsWith(ql)) || iv.zh.includes(ql))) {
        seen.add(base);
        out.push({ w: base, m: `v. ${iv.zh} (${iv.pt}/${iv.pp})`, ref: ivEntry(iv), r: rank(base, forms) });
      }
    }
    return out.sort((a, b) => a.r - b.r).slice(0, 12);
  }

  function mergeLocal(entry) {
    const wl = String(entry.w || '').toLowerCase();
    entry.phrases = Array.isArray(entry.phrases) ? entry.phrases : [];
    entry.wfs = Array.isArray(entry.wfs) ? entry.wfs : [];
    entry.exams = Array.isArray(entry.exams) ? entry.exams : [];
    const seenP = new Set(entry.phrases.map(p => String(p.p || '').toLowerCase()));
    const loc = DATA && DATA.core_words.find(x => x.w.toLowerCase() === wl);
    if (loc) {
      if (loc.lvl && !entry.exams.includes(loc.lvl)) entry.exams.unshift(loc.lvl);
      if (loc.phrases) for (const lp of loc.phrases.slice().reverse()) if (!seenP.has(lp.p.toLowerCase())) entry.phrases.unshift(lp);
    }
    const iv = DATA && DATA.irregular_verbs.find(x => ivBase(x) === wl);
    if (iv) {
      if (iv.warn && !seenP.has('考点提示')) entry.phrases.unshift({ p: '考点提示', m: iv.warn });
      const ks = new Set(entry.wfs.map(f => f.k));
      if (!ks.has('过去分词')) entry.wfs.unshift({ k: '过去分词', v: iv.pp });
      if (!ks.has('过去式')) entry.wfs.unshift({ k: '过去式', v: iv.pt });
    }
    return entry;
  }

  function setCurWord(e, pushBack = false) {
    const changed = stTool.curWord && e && String(stTool.curWord.w || '').toLowerCase() !== String(e.w || '').toLowerCase();
    if (changed) stopDictAudio();
    if (pushBack && changed) {
      stTool.wordStack.push(stTool.curWord);
      if (stTool.wordStack.length > 16) stTool.wordStack.shift();
    }
    stTool.curWord = e;
    stTool.trFull = false;
    renderDictDetail();
  }

  function triggerOnlineLookup(word, immediate = false, pushBack = false) {
    clearTimeout(dictTimer);
    const q = String(word || '').trim();
    if (!q) { stTool.onlineSugs = []; stTool.typos = []; stTool.offline = false; renderDictSugs(); return; }
    const run = async () => {
      const seq = ++stTool.lookupSeq;
      try {
        const j = await api(`/api/home/dict?q=${encodeURIComponent(q)}`);
        if (seq !== stTool.lookupSeq || !j) return;
        stTool.offline = !!j.offline;
        stTool.onlineSugs = Array.isArray(j.suggest) ? j.suggest : [];
        stTool.typos = Array.isArray(j.typos) ? j.typos : [];
        const canAutoShow = immediate
          || q.toLowerCase() === String((j.entry && j.entry.w) || '').toLowerCase()
          || !stTool.curWord
          || (q === stTool.q.trim() && !offlineMatches(q).length);
        if (j.entry && canAutoShow) {
          setCurWord(mergeLocal(j.entry), pushBack);
          if (immediate) pushHist(j.entry.w || q, j.entry);
        } else if (immediate && !j.entry) {
          if (j.offline) toast('没联网，只能查本地词库');
          else {
            if (!stTool.typos.length && !fuzzyLocalMatches(q).length) toast('未查到该词，请检查拼写');
            renderDictDetail();
          }
        }
        renderDictSugs();
      } catch (e) {
        if (seq !== stTool.lookupSeq) return;
        stTool.offline = true;
        renderDictSugs();
        if (immediate) toast('没联网，只能查本地词库');
      }
    };
    if (immediate) run();
    else dictTimer = setTimeout(run, 260);
  }

  function selectDictWord(w, fromJump = false) {
    const word = cleanWordToken(w);
    if (!word) return;
    if (fromJump) {
      stTool.q = word;
      const qt = $('dcQTxt');
      if (qt) { qt.textContent = word; qt.classList.remove('ph'); }
      syncInpClearBtn();
    }
    const loc = localEntry(word.toLowerCase());
    if (loc) {
      setCurWord(loc, fromJump);
      pushHist(loc.w || word, loc);
      fromJump = false; // 已经压栈过一次，在线补全不再重复压栈
    }
    renderDictBankBar();
    renderDictSugs();
    triggerOnlineLookup(word, true, fromJump);
  }

  function syncInpClearBtn() {
    const cb = $('dcClrX');
    if (cb) cb.style.display = stTool.q ? 'flex' : 'none';
  }

  function renderDictBankBar() {
    const bar = $('dcBankBar');
    if (!bar) return;
    if (stTool.q.trim()) { bar.style.display = 'none'; return; }
    bar.style.display = 'flex';
    const tabs = [];
    if (stTool.hist.length) tabs.push(['hist', `最近查过 (${stTool.hist.length})`]);
    tabs.push(['中考', '中考高频'], ['高考', '高考核心'], ['写作替换', '作文满分替换']);
    if (stTool.bankCat === 'hist' && !stTool.hist.length) stTool.bankCat = '中考';
    bar.innerHTML = tabs.map(([id, lbl]) =>
      `<button type="button" class="dc-bank-tab${stTool.bankCat === id ? ' on' : ''}" data-dbank="${esc(id)}">${esc(lbl)}</button>`
    ).join('') + (stTool.bankCat === 'hist' && stTool.hist.length ? '<button type="button" class="dc-bank-clr" id="dcClrHist">清空记录</button>' : '');
  }

  function renderDictSugs() {
    const box = $('dcSugs');
    if (!box) return;
    const q = stTool.q.trim();
    const curW = stTool.curWord ? String(stTool.curWord.w || '').toLowerCase() : '';
    const chip = (s, cls) => `<button type="button" class="dc-sug${cls || ''}${s.w.toLowerCase() === curW ? ' on' : ''}" data-dw="${esc(s.w)}"><b>${esc(s.w)}</b>${s.m ? `<span>${esc(s.m)}</span>` : ''}</button>`;
    let html = '';
    if (!q) {
      const list = offlineMatches('');
      html = list.map(s => chip(s, stTool.bankCat === 'hist' ? ' hist' : '')).join('');
      box.innerHTML = html || '<div class="dc-note">点下面的字母输入单词，马上联想释义</div>';
      return;
    }
    const loc = offlineMatches(q);
    const merged = [...loc];
    const seen = new Set(loc.map(x => x.w.toLowerCase()));
    for (const s of stTool.onlineSugs) {
      if (s.w && !seen.has(s.w.toLowerCase())) {
        seen.add(s.w.toLowerCase());
        merged.push(s);
      }
    }
    // 拼写完全一样的放第一个（本地词库没有、联网才查到的也一样）
    const ex = merged.findIndex(x => x.w.toLowerCase() === q.toLowerCase());
    if (ex > 0) merged.unshift(merged.splice(ex, 1)[0]);
    const typos = [...stTool.typos];
    for (const fz of fuzzyLocalMatches(q)) {
      if (!seen.has(fz.w.toLowerCase()) && !typos.some(t => t.w.toLowerCase() === fz.w.toLowerCase())) typos.push(fz);
    }
    if (typos.length && !merged.some(x => x.w.toLowerCase() === q.toLowerCase())) {
      html += `<div class="dc-sug-hd">拼写纠错 · 是不是要查：</div>${typos.slice(0, 4).map(t => chip(t, ' typo')).join('')}`;
    }
    html += merged.slice(0, 12).map(s => chip(s)).join('');
    if (stTool.offline) html += '<div class="dc-note">没联网：先显示本地词库（考纲核心词与不规则动词）里的词</div>';
    box.innerHTML = html || '<div class="dc-note">没有匹配的词，检查一下拼写或按「查词」联网搜</div>';
  }

  // 把英文例句里的单词变成可点词元（先分词再转义，避免破坏 HTML 实体或拆散缩写 can't）
  function sentWordsHtml(en, curW) {
    const cl = String(curW || '').toLowerCase();
    return String(en || '').split(/([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’-]{1,30})/g).map((seg, idx) => {
      if (idx % 2 === 0) return esc(seg);
      const m = /^(['’]*)(.*?)(['’]*)$/.exec(seg);
      const head = m ? m[1] : '', core = m ? m[2] : seg, tail = m ? m[3] : '';
      if (core.length < 2) return esc(seg);
      const norm = core.replace(/’/g, "'");
      const hi = norm.toLowerCase() === cl ? ' style="color:var(--sv-ink)"' : '';
      return `${esc(head)}<span class="dc-sw" data-sw="${esc(norm)}"${hi}>${esc(core)}</span>${esc(tail)}`;
    }).join('');
  }

  function renderDictDetail() {
    const box = $('dcDetail');
    if (!box) return;
    const q = stTool.q.trim();
    const e = stTool.curWord;
    if (!e) {
      box.innerHTML = '<div class="dc-empty">输入英文单词，马上看音标、同根派生、近义辨析与双语例句<br>也支持对小智说「打开英语词典查一下……」</div>';
      return;
    }
    const saved = isVocabSaved(e.w);
    const prevW = stTool.wordStack.length ? stTool.wordStack[stTool.wordStack.length - 1].w : '';
    const backBtn = prevW ? `<button type="button" class="dc-back-btn" id="dcBackBtn">← ${esc(prevW)}</button>` : '';
    const exams = (e.exams || []).slice(0, 4).map(x => `<span class="dc-exam">${esc(x)}</span>`).join('');
    const isAsciiWord = LATIN_WORD_RE.test(cleanWordToken(e.w));
    const ttsBtns = isAsciiWord
      ? `<button type="button" class="dc-tts-btn" data-tts="1">${ICO_SPK}<span>英 ${esc(e.uk || '')}</span></button>
         <button type="button" class="dc-tts-btn" data-tts="2">${ICO_SPK}<span>美 ${esc(e.us || '')}</span></button>`
      : '';

    const long = (e.trs || []).some(t => String(t.tran || '').split('；').length > TR_MAX);
    const trHtml = (e.trs || []).map(t => {
      let tx = String(t.tran || '');
      if (long && !stTool.trFull) {
        const parts = tx.split('；');
        if (parts.length > TR_MAX) tx = parts.slice(0, TR_MAX).join('；') + ' ……';
      }
      return `<div class="dc-tr">${t.pos ? `<span class="dc-pos">${esc(t.pos)}</span>` : ''}<span>${esc(tx)}</span></div>`;
    }).join('');
    const moreHtml = long ? `<button type="button" class="dc-more" id="dcMore">${stTool.trFull ? '收起释义' : '展开全部释义'}</button>` : '';

    // 拼写纠错横幅（若当前查询词与当前词不同且存在拼写纠错建议）
    const allTypos = [...stTool.typos, ...fuzzyLocalMatches(q)].filter((v, i, a) => a.findIndex(t => t.w.toLowerCase() === v.w.toLowerCase()) === i);
    const showTypoBox = q && String(e.w || '').toLowerCase() !== q.toLowerCase() && allTypos.length > 0;
    const typoHtml = showTypoBox
      ? `<div class="dc-typo-box"><b>「${esc(q)}」拼写可能有误，点下面正确的词直达：</b><div class="dc-chips">${allTypos.slice(0, 4).map(t =>
          `<button type="button" class="dc-chip" data-jump="${esc(t.w)}"><b>${esc(t.w)}</b><span>${esc(t.m || '')}</span></button>`
        ).join('')}</div></div>`
      : '';

    // 汉译英可点英文词条
    const ceHtml = (e.ce_words && e.ce_words.length)
      ? `<div class="dc-sec"><small>点英文词查看详细音标、用法与例句</small><div class="dc-chips">${e.ce_words.map(c =>
          `<button type="button" class="dc-chip" data-jump="${esc(c.w)}"><b>${esc(c.w)}</b><span>${esc(c.m)}</span></button>`
        ).join('')}</div></div>`
      : '';

    // 词形变化（可点连查）
    const wfHtml = (e.wfs && e.wfs.length)
      ? `<div class="dc-wfs">${e.wfs.map(w => {
          const target = cleanWordToken(w.v);
          return `<button type="button" class="dc-wf" data-jump="${esc(target)}"><span>${esc(w.k)}</span><b>${esc(w.v)}</b></button>`;
        }).join('')}</div>`
      : '';

    // 同根派生词族（语法填空词形转换核心！）
    const relHtml = (e.rels && e.rels.length)
      ? `<div class="dc-sec"><small><span>同根派生词族（语法填空必考词性转换 · 点词连查）</span></small><div class="dc-chips">${e.rels.map(r =>
          `<button type="button" class="dc-chip" data-jump="${esc(r.w)}"><em>${esc(r.pos)}</em><b>${esc(r.w)}</b><span>${esc(r.m)}</span></button>`
        ).join('')}</div></div>`
      : '';

    // 近义词与写作高级替换
    const synoHtml = (e.synos && e.synos.length)
      ? `<div class="dc-sec"><small><span>近义词与写作替换（点词连查）</span></small><div class="dc-chips">${e.synos.flatMap(s =>
          s.ws.map(w => `<button type="button" class="dc-chip" data-jump="${esc(w)}"><b>${esc(w)}</b><span>${esc(s.pos)} ${esc(s.m)}</span></button>`)
        ).slice(0, 8).join('')}</div></div>`
      : '';

    // 近义易混词辨析（完形填空核心！）
    const discHtml = (e.discrim && e.discrim.length)
      ? `<div class="dc-sec"><small><span>易混近义词辨析（完形填空高频）</span></small>${e.discrim.map(d =>
          `<div class="dc-disc"><button type="button" data-jump="${esc(d.w)}">${esc(d.w)}</button><span>${esc(d.u)}</span></div>`
        ).join('')}</div>`
      : '';

    // 高频考点与固定搭配
    const phHtml = (e.phrases && e.phrases.length)
      ? `<div class="dc-sec"><small><span>高频考点与固定搭配</span></small>${e.phrases.map(p =>
          `<div class="dc-phr"><b>${esc(p.p)}</b><span>${esc(p.m)}</span></div>`
        ).join('')}</div>`
      : '';

    // 双语例句（支持点任意生词连查 + 右侧整句真人发音）
    const stHtml = (e.sents && e.sents.length)
      ? `<div class="dc-sec"><small><span>双语例句（点句中任意生词即可连查 · 点喇叭整句朗读）</span></small>${e.sents.map(s =>
          `<div class="dc-sent"><div class="dc-sent-txt"><div class="dc-sent-en">${sentWordsHtml(s.en, e.w)}</div><div class="dc-sent-zh">${esc(s.zh)}</div></div><button type="button" class="dc-sent-spk" data-stts="${esc(s.en)}" aria-label="朗读例句">${ICO_SPK}</button></div>`
        ).join('')}</div>`
      : '';

    box.innerHTML = `
      <div class="dc-word-hd">
        ${backBtn}
        <div class="dc-hw-wrap"><div class="dc-hw">${esc(e.w)}</div>${exams ? `<div class="dc-exams">${exams}</div>` : ''}</div>
        <div class="dc-hw-acts">${ttsBtns}
        ${isAsciiWord ? `<button type="button" class="dc-star-btn${saved ? ' saved' : ''}" id="dcStarBtn">${ICO_STAR}<span>${saved ? '已收藏' : '加入生词'}</span></button>` : ''}</div>
      </div>
      <div class="tl-scroll" data-sk="detail">
        ${typoHtml}
        <div class="dc-trs">${trHtml || '<div class="dc-tr">本地词库里没有这个词，点「查词」联网查</div>'}${moreHtml}</div>
        ${ceHtml}${wfHtml}${phHtml}${relHtml}${synoHtml}${discHtml}${stHtml}
      </div>`;
  }

  function setDictKbHidden(hide) {
    stTool.kbHide = !!hide;
    const sp = $('dcSplit');
    if (sp) sp.classList.toggle('kb-hide', stTool.kbHide);
  }

  function applyDictKey(k) {
    if (k === 'HIDE') { setDictKbHidden(true); return; }
    if (k === 'GO') {
      const q = stTool.q.trim();
      if (q) selectDictWord(q, false);
      else toast('先输入要查的单词');
      return;
    }
    if (k === 'CLR') { stTool.q = ''; stTool.typos = []; stTool.onlineSugs = []; }
    else if (k === 'BS') { stTool.q = stTool.q.slice(0, -1); stTool.typos = []; }
    else if (k === ' ' && (!stTool.q || stTool.q.endsWith(' '))) return;
    else if (stTool.q.length + k.length <= 36) { stTool.q += k; stTool.typos = []; }
    const qt = $('dcQTxt');
    if (qt) { qt.textContent = stTool.q || '点字母输入单词（或让小智查中英文）…'; qt.classList.toggle('ph', !stTool.q); }
    syncInpClearBtn();
    renderDictBankBar();
    const loc = offlineMatches(stTool.q);
    if (stTool.q.trim() && loc[0] && loc[0].ref) setCurWord(loc[0].ref, false);
    renderDictSugs();
    triggerOnlineLookup(stTool.q, false, false);
  }

  function rollRandomVerbs() {
    if (!DATA) return;
    const pool = DATA.irregular_verbs.slice();
    for (let i = pool.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      const t = pool[i]; pool[i] = pool[j]; pool[j] = t;
    }
    stTool.verbRand = pool.slice(0, 10);
    stTool.verbGrp = 'RAND10';
    stTool.verbMask = true;
    stTool.verbRevealed.clear();
  }

  function renderDictPane(opt) {
    const pane = $('tlDictPane');
    if (!pane || !DATA) return;
    const t = stTool.dictTab;
    const subBar = `
      <div class="tl-subbar" id="dcSubBar">
        <button type="button" class="tl-subpill${t === 'lookup' ? ' on' : ''}" data-dtab="lookup">快查词典与发音</button>
        <button type="button" class="tl-subpill${t === 'verbs' ? ' on' : ''}" data-dtab="verbs">不规则动词速查 (${DATA.irregular_verbs.length})</button>
        <button type="button" class="tl-subpill${t === 'vocab' ? ' on' : ''}" data-dtab="vocab">我的生词本 (${stTool.vocab.length})</button>
      </div>`;

    if (t === 'lookup') {
      const rows = [
        ['q', 'w', 'e', 'r', 't', 'y', 'u', 'i', 'o', 'p'],
        ['a', 's', 'd', 'f', 'g', 'h', 'j', 'k', 'l'],
        ['CLR', 'z', 'x', 'c', 'v', 'b', 'n', 'm', 'BS'],
      ];
      const kbHtml = rows.map(r => `<div class="dc-kb-r">${r.map(k => {
        if (k === 'CLR') return '<button type="button" class="dc-k wide" data-dk="CLR">清空</button>';
        if (k === 'BS') return `<button type="button" class="dc-k wide" data-dk="BS" aria-label="退格">${ICO_BS}</button>`;
        return `<button type="button" class="dc-k" data-dk="${k}">${k}</button>`;
      }).join('')}</div>`).join('') +
        '<div class="dc-kb-r">' +
        '<button type="button" class="dc-k wide" data-dk="-">-</button>' +
        '<button type="button" class="dc-k wide" data-dk="&#39;" aria-label="撇号">&#39;</button>' +
        '<button type="button" class="dc-k sfx" data-dk="ing">-ing</button>' +
        '<button type="button" class="dc-k sfx" data-dk="ed">-ed</button>' +
        '<button type="button" class="dc-k sfx" data-dk="tion">-tion</button>' +
        '<button type="button" class="dc-k space" data-dk=" ">空格</button>' +
        '<button type="button" class="dc-k wide" data-dk="HIDE">收起</button>' +
        '<button type="button" class="dc-k go" data-dk="GO">查词</button></div>';

      paint(pane, subBar + `
        <div class="dc-split${stTool.kbHide ? ' kb-hide' : ''}" id="dcSplit">
          <section class="tl-card dc-left">
            <div class="dc-inp-row">
              <div class="dc-inp-box" id="dcInpBox">
                ${ICO_SEARCH}
                <span class="dc-qtxt${stTool.q ? '' : ' ph'}" id="dcQTxt">${esc(stTool.q || '点字母输入单词（或让小智查中英文）…')}</span>
                <button type="button" class="dc-clr-x" id="dcClrX" style="display:${stTool.q ? 'flex' : 'none'}" aria-label="清空输入">×</button>
              </div>
              <button type="button" class="dc-go-btn" id="dcGoBtn">查词</button>
            </div>
            <div class="dc-bank-bar" id="dcBankBar"></div>
            <div class="dc-sugs" id="dcSugs" data-sk="sugs"></div>
          </section>
          <section class="tl-card dc-right" id="dcDetail"></section>
          <section class="tl-card dc-kb-card" id="dcKbCard">
            <div class="dc-kb" id="dcKb">${kbHtml}</div>
            <button type="button" class="dc-kb-open" id="dcKbOpen">展开键盘输入单词</button>
          </section>
        </div>`, opt);
      renderDictBankBar();
      renderDictSugs();
      renderDictDetail();
      bindDictSubBar();
      fastTap($('dcKb'), '[data-dk]', el => applyDictKey(el.dataset.dk));
      if ($('dcKbOpen')) bindFastPress($('dcKbOpen'), () => setDictKbHidden(false));
      if ($('dcInpBox')) $('dcInpBox').addEventListener('pointerdown', e => {
        if (!e.target.closest('#dcClrX') && stTool.kbHide) setDictKbHidden(false);
      });
      if ($('dcGoBtn')) bindFastPress($('dcGoBtn'), () => applyDictKey('GO'));
      if ($('dcClrX')) bindFastPress($('dcClrX'), () => applyDictKey('CLR'));
      $('dcBankBar').addEventListener('pointerdown', e => {
        const bt = e.target.closest('[data-dbank]');
        if (bt) { e.preventDefault(); stTool.bankCat = bt.dataset.dbank; renderDictBankBar(); renderDictSugs(); return; }
        const clr = e.target.closest('#dcClrHist');
        if (clr) { e.preventDefault(); clearHist(); renderDictBankBar(); renderDictSugs(); toast('已清空查词记录'); }
      });
      $('dcSugs').addEventListener('click', e => {
        const b = e.target.closest('[data-dw]');
        if (b) selectDictWord(b.dataset.dw, false);
      });
      $('dcDetail').addEventListener('pointerdown', e => {
        const bb = e.target.closest('#dcBackBtn');
        if (bb && stTool.wordStack.length) {
          e.preventDefault();
          const prev = stTool.wordStack.pop();
          if (prev) {
            stTool.q = prev.w || '';
            const qt = $('dcQTxt');
            if (qt) { qt.textContent = stTool.q || '点字母输入单词（或让小智查中英文）…'; qt.classList.toggle('ph', !stTool.q); }
            syncInpClearBtn();
            renderDictBankBar();
            setCurWord(prev, false);
            renderDictSugs();
          }
          return;
        }
        const tb = e.target.closest('[data-tts]');
        if (tb && stTool.curWord) { e.preventDefault(); speakWord(stTool.curWord.w, +tb.dataset.tts || 2, tb); return; }
        const sb = e.target.closest('#dcStarBtn');
        if (sb && stTool.curWord) { e.preventDefault(); toggleVocabWord(stTool.curWord); }
      });
      $('dcDetail').addEventListener('click', e => {
        if (e.target.closest('#dcMore')) { stTool.trFull = !stTool.trFull; renderDictDetail(); return; }
        const stts = e.target.closest('[data-stts]');
        if (stts) { speakWord(stts.dataset.stts, 3, stts); return; }
        const jmp = e.target.closest('[data-jump]');
        if (jmp && jmp.dataset.jump) { selectDictWord(jmp.dataset.jump, true); return; }
        const sw = e.target.closest('[data-sw]');
        if (sw && sw.dataset.sw) { selectDictWord(sw.dataset.sw, true); }
      });
      return;
    }

    if (t === 'verbs') {
      const grps = [
        ['ALL', '全部'],
        ['RAND10', '随机抽查10词'],
        ['CONF', '易混必考辨析'],
        ['AAA', 'AAA 不变'],
        ['ABA', 'ABA 首尾同'],
        ['ABB', 'ABB 过去同'],
        ['ABC', 'ABC 全变'],
      ];
      let bodyHtml = '', prog = '';
      if (stTool.verbGrp === 'CONF') {
        bodyHtml = `<div class="fm-grid">${DATA.confusing_verbs.map(c => `<div class="fm-card"><h4><span>${esc(c.title)}</span><em class="st-sr">必辨</em></h4>${c.rows.map(r => `<p>• ${esc(r)}</p>`).join('')}</div>`).join('')}</div>`;
      } else {
        if (stTool.verbGrp === 'RAND10' && !stTool.verbRand.length) rollRandomVerbs();
        const list = stTool.verbGrp === 'RAND10'
          ? stTool.verbRand
          : DATA.irregular_verbs.filter(x => stTool.verbGrp === 'ALL' || x.grp === stTool.verbGrp);
        const cell = (x, f) => {
          const key = `${x.v}|${f}`;
          if (stTool.verbMask && !stTool.verbRevealed.has(key)) return `<button type="button" class="iv-mask" data-ivrev="${esc(key)}">点开核对</button>`;
          return `<span class="iv-f">${esc(x[f])}</span>`;
        };
        if (stTool.verbMask) {
          const n = list.reduce((s, x) => s + (stTool.verbRevealed.has(`${x.v}|pt`) ? 1 : 0) + (stTool.verbRevealed.has(`${x.v}|pp`) ? 1 : 0), 0);
          prog = `<span class="tl-prog num">已翻开 ${n} / ${list.length * 2}</span>`;
        }
        bodyHtml = `<div class="iv-table">
          <div class="iv-row hd"><span>原形（点词查用法）</span><span>过去式 (did)</span><span>过去分词 (done)</span><span>词义与高考/中考易错点</span><span>连读</span></div>
          ${list.map(x => `<div class="iv-row" data-iv="${esc(x.v)}">
              <button type="button" class="iv-v" data-ivjump="${esc(x.v.split(' ')[0])}">${esc(x.v)}</button>
              ${cell(x, 'pt')}${cell(x, 'pp')}
              <div class="iv-zh"><span>[${esc(x.grp)}] ${esc(x.zh)}</span>${x.warn ? `<small>${esc(x.warn)}</small>` : ''}</div>
              <button type="button" class="iv-spk" data-ivspk="${esc(x.v)}" aria-label="三态连读">${ICO_SPK}</button>
            </div>`).join('')}
        </div>`;
      }
      paint(pane, subBar + `
        <section class="tl-card tl-fill">
          <div class="tl-hrow" id="ivFilterBar">
            ${grps.map(([g, n]) => `<button type="button" class="tl-tag${stTool.verbGrp === g ? ' on' : ''}" data-ivg="${g}">${n}</button>`).join('')}
            ${stTool.verbGrp !== 'CONF' ? `<span class="tl-hrow-end">${prog}${stTool.verbGrp === 'RAND10' ? '<button type="button" class="tl-tag" id="ivReshuffle">换一批</button>' : ''}${stTool.verbMask && stTool.verbRevealed.size ? '<button type="button" class="tl-tag" id="ivResetMask">重新遮住</button>' : ''}<button type="button" class="tl-tag${stTool.verbMask ? ' on' : ''}" id="ivMaskBtn">${stTool.verbMask ? '退出自测' : '遮住变形自测'}</button></span>` : ''}
          </div>
          <div class="tl-scroll" id="ivListWrap" data-sk="iv">${bodyHtml}</div>
        </section>`, opt);
      bindDictSubBar();
      fastTap($('ivFilterBar'), '[data-ivg]', el => {
        const g = el.dataset.ivg;
        if (g === 'RAND10') rollRandomVerbs();
        else { stTool.verbGrp = g; stTool.verbRevealed.clear(); }
        renderDictPane();
      });
      if ($('ivReshuffle')) bindFastPress($('ivReshuffle'), () => { rollRandomVerbs(); renderDictPane(); });
      if ($('ivResetMask')) bindFastPress($('ivResetMask'), () => { stTool.verbRevealed.clear(); renderDictPane({ keep: true }); });
      if ($('ivMaskBtn')) bindFastPress($('ivMaskBtn'), () => { stTool.verbMask = !stTool.verbMask; stTool.verbRevealed.clear(); renderDictPane({ keep: true }); });
      $('ivListWrap').addEventListener('click', e => {
        const spk = e.target.closest('[data-ivspk]');
        if (spk) {
          const iv = DATA.irregular_verbs.find(x => x.v === spk.dataset.ivspk);
          if (iv) speakVerbThree(iv, spk);
          return;
        }
        const jmp = e.target.closest('[data-ivjump]');
        if (jmp) {
          stTool.dictTab = 'lookup';
          stTool.q = jmp.dataset.ivjump;
          renderDictPane();
          selectDictWord(jmp.dataset.ivjump, true);
          return;
        }
        const rev = e.target.closest('[data-ivrev]');
        if (rev) {
          const key = rev.dataset.ivrev, cut = key.lastIndexOf('|');
          const v = key.slice(0, cut), f = key.slice(cut + 1);
          stTool.verbRevealed.add(key);
          const iv = DATA.irregular_verbs.find(x => x.v === v);
          if (iv && (f === 'pt' || f === 'pp')) speakWord(v === 'read' ? 'red' : iv[f], 2);
          renderDictPane({ keep: true });
        }
      });
      return;
    }

    // 生词本（支持：全部显示 | 看英想中 | 看中想英）
    const vc = stTool.vocab;
    let vprog = '';
    if (vc.length && stTool.vcMode !== 'all') vprog = `<span class="tl-prog num">已翻开 ${vc.filter(it => stTool.vcRev.has(it.w)).length} / ${vc.length}</span>`;
    paint(pane, subBar + `
      <section class="tl-card tl-fill">
        <div class="tl-hrow" id="vcModeBar">
          <span class="tl-hint">${vc.length ? (stTool.vcMode === 'all' ? '点卡片看详细例句与派生词' : '自测中：点卡片先核对答案，再点可看详解') : '查词时点「加入生词」就会收到这里'}</span>
          ${vc.length ? `<span class="tl-hrow-end">${vprog}${vc.length >= 2 ? '<button type="button" class="tl-tag" id="vcShuffle">随机乱序</button>' : ''}${stTool.vcMode !== 'all' && stTool.vcRev.size ? '<button type="button" class="tl-tag" id="vcResetRev">重新遮住</button>' : ''}
            <span class="tl-seg" role="group" aria-label="背诵方式"><button type="button" class="tl-seg-b${stTool.vcMode === 'all' ? ' on' : ''}" data-vcm="all">显示全部</button><button type="button" class="tl-seg-b${stTool.vcMode === 'mask_zh' ? ' on' : ''}" data-vcm="mask_zh">看英想中</button><button type="button" class="tl-seg-b${stTool.vcMode === 'mask_en' ? ' on' : ''}" data-vcm="mask_en">看中默拼</button></span>
          </span>` : ''}
        </div>
        <div class="tl-scroll" id="vcList" data-sk="vc">
          ${vc.length ? `<div class="vc-grid">${vc.map(it => {
            const rev = stTool.vcRev.has(it.w);
            const hideZh = stTool.vcMode === 'mask_zh' && !rev;
            const hideEn = stTool.vcMode === 'mask_en' && !rev;
            return `<div class="vc-item" data-vcw="${esc(it.w)}">
              <div class="vc-hd">
                ${hideEn ? `<button type="button" class="vc-blank" data-vcrev="${esc(it.w)}">点开核对单词拼写</button>` : `<b>${esc(it.w)}</b><span>${esc(it.ph || '')}</span>`}
                <button type="button" class="vc-btn" data-vctts="${esc(it.w)}">${ICO_SPK}<span>发音</span></button>
                <button type="button" class="vc-btn" data-vcdel="${esc(it.w)}">移除</button>
              </div>
              ${hideZh ? `<button type="button" class="vc-blank" data-vcrev="${esc(it.w)}">点开看中文释义</button>` : `<div class="vc-m">${esc(it.m || '点卡片看详细释义')}</div>`}
            </div>`;
          }).join('')}</div>`
          : '<div class="tl-empty">生词本还是空的<br>在「快查词典」查完单词，点右上角「加入生词」就能收藏自测</div>'}
        </div>
      </section>`, opt);
    bindDictSubBar();
    fastTap($('vcModeBar'), '[data-vcm]', el => { stTool.vcMode = el.dataset.vcm; stTool.vcRev.clear(); renderDictPane({ keep: true }); });
    if ($('vcShuffle')) bindFastPress($('vcShuffle'), () => {
      for (let i = stTool.vocab.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        const t2 = stTool.vocab[i]; stTool.vocab[i] = stTool.vocab[j]; stTool.vocab[j] = t2;
      }
      stTool.vcRev.clear();
      renderDictPane();
    });
    if ($('vcResetRev')) bindFastPress($('vcResetRev'), () => { stTool.vcRev.clear(); renderDictPane({ keep: true }); });
    $('vcList').addEventListener('click', async e => {
      const tb = e.target.closest('[data-vctts]');
      if (tb) { speakWord(tb.dataset.vctts, 2, tb); return; }
      const db = e.target.closest('[data-vcdel]');
      if (db) {
        if (!db.classList.contains('arm')) {
          db.classList.add('arm'); db.textContent = '确认移除';
          clearTimeout(db._armT);
          db._armT = setTimeout(() => { db.classList.remove('arm'); db.textContent = '移除'; }, 3000);
          return;
        }
        clearTimeout(db._armT);
        const w = db.dataset.vcdel;
        const j = await api('/api/home/vocab', { action: 'remove', w }).catch(() => null);
        if (j && Array.isArray(j.items)) { stTool.vocab = j.items; stTool.vcRev.delete(w); toast(`已移出生词本：${w}`); renderDictPane({ keep: true }); }
        else toast('移除失败');
        return;
      }
      const rb = e.target.closest('[data-vcrev]');
      if (rb) {
        const w = rb.dataset.vcrev;
        stTool.vcRev.add(w);
        if (stTool.vcMode === 'mask_en') speakWord(w, 2);
        renderDictPane({ keep: true });
        return;
      }
      const card = e.target.closest('[data-vcw]');
      if (card) {
        const w = card.dataset.vcw;
        if (stTool.vcMode !== 'all' && !stTool.vcRev.has(w)) {
          stTool.vcRev.add(w);
          if (stTool.vcMode === 'mask_en') speakWord(w, 2);
          renderDictPane({ keep: true });
          return;
        }
        stTool.dictTab = 'lookup'; stTool.q = w; renderDictPane(); selectDictWord(w, true);
      }
    });
  }

  function bindDictSubBar() {
    fastTap($('dcSubBar'), '[data-dtab]', el => { stopDictAudio(); stTool.dictTab = el.dataset.dtab; renderDictPane(); });
  }

  /* ==================== 2. 初高中数理化速查 + 单位换算 ==================== */
  const toSI = (v, u) => v * u.k + (u.b || 0);
  const fromSI = (si, u) => (si - (u.b || 0)) / u.k;
  const ucNum = s => parseFloat(String(s || '0').replace(/−/g, '-')) || 0;

  function fmtUnitHtml(v) {
    if (!Number.isFinite(v)) return '—';
    if (v === 0) return '0';
    const a = Math.abs(v);
    if (a >= 1e7 || a < 1e-4) {
      const [m, ex] = v.toExponential(4).split('e');
      return `${esc(m.replace(/\.?0+$/, '').replace('-', '−'))}×10<sup>${esc(String(+ex).replace('-', '−'))}</sup>`;
    }
    const clean = Number(v.toPrecision(10));
    const parts = String(Math.abs(clean)).split('.');
    parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return (clean < 0 ? '−' : '') + parts.join('.');
  }

  function ucShowHtml(s) {
    s = String(s || '0');
    const i = s.indexOf('e');
    const fmtPlain = p => {
      const neg = p.startsWith('−');
      const body = neg ? p.slice(1) : p;
      const parts = body.split('.');
      parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',');
      return (neg ? '−' : '') + parts.join('.');
    };
    if (i < 0) return esc(fmtPlain(s));
    return `${esc(s.slice(0, i))}×10<sup>${esc(s.slice(i + 1) || 'n')}</sup>`;
  }

  function ucValStr(v) {
    if (!Number.isFinite(v) || v === 0) return '0';
    const a = Math.abs(v);
    let s;
    if (a >= 1e7 || a < 1e-4) {
      const [m, ex] = v.toExponential(4).split('e');
      s = `${m.replace(/\.?0+$/, '')}e${+ex}`;
    } else s = String(Number(v.toPrecision(10)));
    return s.replace(/-/g, '−');
  }

  function curUnitCat() {
    const cat = DATA.unit_cats.find(c => c.id === stTool.ucCat) || DATA.unit_cats[0];
    if (!cat.units.some(u => u.id === stTool.ucUnit)) stTool.ucUnit = cat.units[0].id;
    return [cat, cat.units.find(u => u.id === stTool.ucUnit) || cat.units[0]];
  }

  const curUcSi = srcU => stTool.ucSi !== null ? stTool.ucSi : toSI(ucNum(stTool.ucVal), srcU);

  function ucUpdate() {
    const [cat, srcU] = curUnitCat();
    const si = curUcSi(srcU);
    const lcd = $('ucValTxt');
    if (lcd) lcd.innerHTML = ucShowHtml(stTool.ucVal);
    document.querySelectorAll('#ucResGrid [data-ucu]').forEach(b => {
      const u = cat.units.find(x => x.id === b.dataset.ucu);
      const val = b.querySelector('b');
      if (u && val) val.innerHTML = u.id === srcU.id ? ucShowHtml(stTool.ucVal) : fmtUnitHtml(fromSI(si, u));
    });
  }

  function ucKey(k) {
    stTool.ucSi = null;
    let s = stTool.ucVal;
    const ei = s.indexOf('e');
    if (k === 'AC') { s = '0'; stTool.ucFresh = true; }
    else if (k === 'BS') { s = s.length > 1 ? s.slice(0, -1) : '0'; if (s === '−') s = '0'; stTool.ucFresh = false; }
    else if (k === '±') {
      if (ei >= 0) { const ex = s.slice(ei + 1); s = s.slice(0, ei + 1) + (ex.startsWith('−') ? ex.slice(1) : '−' + ex); }
      else s = s.startsWith('−') ? s.slice(1) : (s === '0' ? '0' : '−' + s);
      stTool.ucFresh = false;
    }
    else if (k === 'E') { if (ei < 0) { s = (s === '0' || s === '−0' ? '1' : s) + 'e'; stTool.ucFresh = false; } }
    else if (k === '.') {
      if (stTool.ucFresh) { s = '0.'; stTool.ucFresh = false; }
      else if (ei < 0 && !s.includes('.')) s += '.';
    } else {
      const d = k === '00' ? '0' : k;
      if (stTool.ucFresh || s === '0') { s = d; stTool.ucFresh = false; }
      else if (s === '−0') s = '−' + d;
      else if (ei >= 0) { if (s.slice(ei + 1).replace('−', '').length + k.length <= 3) s += d; }
      else if (s.replace(/[−.]/g, '').length + k.length <= 14) s += k;
    }
    stTool.ucVal = s;
    ucUpdate();
  }

  const GROUP_CN = ['', 'ⅠA', 'ⅡA', 'ⅢB', 'ⅣB', 'ⅤB', 'ⅥB', 'ⅦB', 'Ⅷ', 'Ⅷ', 'Ⅷ', 'ⅠB', 'ⅡB', 'ⅢA', 'ⅣA', 'ⅤA', 'ⅥA', 'ⅦA', '0'];
  function elPos(z) {
    if (z <= 2) return { p: 1, g: z === 1 ? 1 : 18 };
    if (z <= 18) { const i = (z - 3) % 8; return { p: z <= 10 ? 2 : 3, g: i < 2 ? i + 1 : i + 11 }; }
    if (z <= 54) { const p = z <= 36 ? 4 : 5; return { p, g: z - (p === 4 ? 18 : 36) }; }
    return { p: 6, g: z <= 56 ? z - 54 : (z >= 72 ? z - 68 : 3) };
  }
  function shellsOf(z) {
    if (z > 20) return '';
    const out = [];
    let r = z;
    for (const c of [2, 8, 8, 2]) { if (r <= 0) break; out.push(Math.min(c, r)); r -= c; }
    return out.join(' · ');
  }
  const EL_CAT = { met: '金属', non: '非金属', gas: '稀有气体' };

  function renderStemPane(opt) {
    const pane = $('tlStemPane');
    if (!pane || !DATA) return;
    const t = stTool.stemTab;
    const subBar = `
      <div class="tl-subbar" id="stSubBar">
        <button type="button" class="tl-subpill${t === 'unit' ? ' stem-on' : ''}" data-stab="unit">单位秒换算 (${DATA.unit_cats.length}类)</button>
        <button type="button" class="tl-subpill${t === 'elem' ? ' stem-on' : ''}" data-stab="elem">元素周期表与化合价 (${DATA.elements.length})</button>
        <button type="button" class="tl-subpill${t === 'sol' ? ' stem-on' : ''}" data-stab="sol">酸碱盐溶解性表</button>
        <button type="button" class="tl-subpill${t === 'form' ? ' stem-on' : ''}" data-stab="form">初高中数理化公式 (${DATA.formulas.length}组)</button>
      </div>`;

    if (t === 'unit') {
      const [cat, srcU] = curUnitCat();
      const si = curUcSi(srcU);
      const keys = ['7', '8', '9', 'AC', '4', '5', '6', 'BS', '1', '2', '3', 'E', '±', '0', '.', '00'];
      const half = Math.ceil(DATA.unit_cats.length / 2);
      const catTag = c => `<button type="button" class="tl-tag stem${c.id === cat.id ? ' on' : ''}" data-ucc="${esc(c.id)}">${esc(c.name)}</button>`;
      paint(pane, subBar + `
        <div class="uc-cats" id="ucCatBar">
          <div class="tl-hrow">${DATA.unit_cats.slice(0, half).map(catTag).join('')}</div>
          <div class="tl-hrow">${DATA.unit_cats.slice(half).map(catTag).join('')}</div>
        </div>
        <div class="uc-split">
          <section class="tl-card">
            <div class="uc-lcd"><span>输入 · ${esc(srcU.lbl.split('（')[0])}</span><b class="num" id="ucValTxt">${ucShowHtml(stTool.ucVal)}</b></div>
            <div class="tl-hrow" id="ucPreBar">
              ${(cat.presets || []).map(([pv, pu]) => {
                const uo = cat.units.find(x => x.id === pu) || cat.units[0];
                return `<button type="button" class="tl-tag" data-ucp="${esc(pv)}|${esc(pu)}">${esc(pv)} ${esc(uo.lbl.split('（')[0])}</button>`;
              }).join('')}
            </div>
            <div class="uc-pad" id="ucPad">
              ${keys.map(k => `<button type="button" class="uc-k${['AC', 'BS', 'E', '±', '00'].includes(k) ? ' fn' : ''} num" data-uck="${k}"${k === 'BS' ? ' aria-label="退格"' : ''}>${k === 'BS' ? ICO_BS : (k === 'E' ? '×10ⁿ' : k)}</button>`).join('')}
            </div>
          </section>
          <section class="tl-card">
            <div class="uc-tip">${esc(cat.tip)}</div>
            <div class="tl-scroll" data-sk="uc"><div class="uc-res-grid" id="ucResGrid">
              ${cat.units.map(u => `<button type="button" class="uc-item${u.id === srcU.id ? ' on' : ''}" data-ucu="${esc(u.id)}">
                <small>${esc(u.lbl)}${u.id === srcU.id ? '<em>输入中</em>' : ''}</small>
                <b class="num">${u.id === srcU.id ? ucShowHtml(stTool.ucVal) : fmtUnitHtml(fromSI(si, u))}</b>
              </button>`).join('')}
            </div></div>
            <div class="uc-hint">点任一张单位卡片，就改用它输入（数值不变）</div>
          </section>
        </div>`, opt);
      bindStemSubBar();
      fastTap($('ucCatBar'), '[data-ucc]', el => {
        stTool.ucCat = el.dataset.ucc;
        const nc = DATA.unit_cats.find(c => c.id === stTool.ucCat) || DATA.unit_cats[0];
        stTool.ucUnit = nc.presets && nc.presets[0] ? nc.presets[0][1] : nc.units[0].id;
        stTool.ucVal = nc.presets && nc.presets[0] ? nc.presets[0][0] : '1';
        stTool.ucSi = null;
        stTool.ucFresh = true;
        renderStemPane();
      });
      fastTap($('ucPreBar'), '[data-ucp]', el => {
        const [pv, pu] = el.dataset.ucp.split('|');
        stTool.ucVal = pv; stTool.ucUnit = pu; stTool.ucSi = null; stTool.ucFresh = true; renderStemPane({ keep: true });
      });
      fastTap($('ucPad'), '[data-uck]', el => ucKey(el.dataset.uck));
      $('ucResGrid').addEventListener('click', e => {
        const b = e.target.closest('[data-ucu]');
        if (!b || b.dataset.ucu === stTool.ucUnit) return;
        const [c2, u0] = curUnitCat();
        const u1 = c2.units.find(x => x.id === b.dataset.ucu);
        if (!u1) return;
        const si0 = curUcSi(u0);
        stTool.ucSi = si0;
        stTool.ucVal = ucValStr(fromSI(si0, u1));
        stTool.ucUnit = u1.id; stTool.ucFresh = true;
        renderStemPane({ keep: true });
      });
      return;
    }

    if (t === 'elem') {
      const sel = DATA.elements.find(x => x.z === stTool.selZ) || DATA.elements[0];
      const rh = DATA.chem_rhymes;
      const pos = elPos(sel.z), sh = shellsOf(sel.z);
      const cfgTxt = sel.ecfg ? ` · 价电子排布 ${sel.ecfg}` : (sh ? ` · 核外电子排布 ${sh}` : '');
      paint(pane, subBar + `
        <section class="tl-card tl-fill">
          <div class="pt-top">
            <div class="pt-badge"><small class="num">${sel.z}</small><b>${esc(sel.sym)}</b></div>
            <div class="pt-info">
              <div class="pt-info-h"><b>${esc(sel.zh)}（${esc(sel.py)}）</b><span class="num">相对原子质量：${esc(sel.mass)}</span><span>常见化合价：${esc(sel.val)}</span></div>
              <p class="pt-pos">第 ${pos.p} 周期 · ${GROUP_CN[pos.g]}族 · ${EL_CAT[sel.cat] || ''}${esc(cfgTxt)}</p>
              <p>${esc(sel.note)}</p>
            </div>
          </div>
          <div class="tl-scroll" data-sk="pt">
            <div class="pt-legend"><span><i class="met"></i>金属</span><span><i class="non"></i>非金属</span><span><i class="gas"></i>稀有气体</span><em>前四周期全覆盖及高中常考共 ${DATA.elements.length} 种，点格子看详情</em></div>
            <div class="pt-grid" id="ptGrid">
              ${DATA.elements.map(el => { const p = elPos(el.z); return `<button type="button" class="pt-el ${esc(el.cat)}${el.z === sel.z ? ' on' : ''}" data-elz="${el.z}" style="--r:${p.p};--c:${p.g}">
                <b>${el.z} ${esc(el.sym)}</b><small>${esc(el.zh)} ${esc(el.mass)}</small>
              </button>`; }).join('')}
            </div>
            <div class="fm-grid">
              <div class="fm-card"><h4><span>常见化合价记忆口诀</span><em>必背</em></h4>${rh.valence.map(l => `<p>• ${esc(l)}</p>`).join('')}</div>
              <div class="fm-card"><h4><span>常见原子团（根）化合价</span><em>必考</em></h4>${rh.radicals.map(r => `<p><b>${r.ion}</b> ${esc(r.name)}（<b>${esc(r.val)}价</b>）：${esc(r.tip)}</p>`).join('')}</div>
            </div>
            <div class="uc-tip">金属活动性顺序：${esc(rh.metal_activity)}</div>
          </div>
        </section>`, opt);
      bindStemSubBar();
      $('ptGrid').addEventListener('click', e => {
        const b = e.target.closest('[data-elz]');
        if (b) { stTool.selZ = +b.dataset.elz; renderStemPane({ keep: true }); }
      });
      return;
    }

    if (t === 'sol') {
      const sol = DATA.solubility;
      const [ri, ci] = stTool.solSel;
      const curRow = sol.rows[ri] || sol.rows[0];
      const curCell = (curRow && curRow.cells[ci]) || sol.rows[0].cells[0];
      const clsOf = s => s === '不' ? 's-no' : (s === '微' ? 's-sl' : (s === '—' ? 's-na' : 's-ok'));
      paint(pane, subBar + `
        <section class="tl-card tl-fill">
          <div class="pt-top sol-top">
            <div class="pt-info">
              <div class="pt-info-h"><b>${esc(curRow.cat)} + ${esc(sol.anions[ci])} → ${esc(curCell.f)}</b><span>溶解性：${esc(curCell.s)}</span></div>
              <p>${esc(curCell.d)}</p>
            </div>
          </div>
          <div class="sol-wrap" id="solWrap" data-sk="sol">
            <table class="sol-tbl">
              <thead><tr><th>阳 / 阴</th>${sol.anions.map(a => `<th>${esc(a)}</th>`).join('')}</tr></thead>
              <tbody>
                ${sol.rows.map((r, rIdx) => `<tr><td class="cat-h">${esc(r.cat)}</td>${r.cells.map((c, cIdx) =>
                  `<td class="sol-c ${clsOf(c.s)}${rIdx === ri && cIdx === ci ? ' on' : ''}" data-sol="${rIdx},${cIdx}">${esc(c.s)}${c.s === '不' ? '↓' : ''}</td>`
                ).join('')}</tr>`).join('')}
              </tbody>
            </table>
          </div>
          <div class="uc-tip">${esc(sol.rhyme)}</div>
        </section>`, opt);
      bindStemSubBar();
      $('solWrap').addEventListener('click', e => {
        const td = e.target.closest('[data-sol]');
        if (td) { stTool.solSel = td.dataset.sol.split(',').map(Number); renderStemPane({ keep: true }); }
      });
      return;
    }

    // 初高中数理化核心公式与考点宝典（按学段 × 科目快速筛选）
    const stages = [['ALL', '全部学段'], ['初中', '初中（中考）'], ['高中', '高中（高考）']];
    const subjs = [['ALL', '全部科目'], ['数学', '数学'], ['物理', '物理'], ['化学', '化学']];
    const matchStage = f => stTool.fmStage === 'ALL' || f.stage === stTool.fmStage || f.stage === '初高通用';
    const list = DATA.formulas.filter(f => matchStage(f) && (stTool.fmSubj === 'ALL' || f.subj === stTool.fmSubj));
    const stCls = s => s === '初中' ? 'st-jr' : (s === '高中' ? 'st-sr' : 'st-all');
    paint(pane, subBar + `
      <section class="tl-card tl-fill">
        <div class="tl-hrow fm-bar" id="fmCatBar">
          <span class="tl-seg stage" role="group" aria-label="学段">${stages.map(([id, lbl]) => `<button type="button" class="tl-seg-b${stTool.fmStage === id ? ' on' : ''}" data-fmst="${id}">${lbl}</button>`).join('')}</span>
          <span class="tl-seg stem" role="group" aria-label="科目">${subjs.map(([id, lbl]) => {
            const cnt = DATA.formulas.filter(f => matchStage(f) && (id === 'ALL' || f.subj === id)).length;
            return `<button type="button" class="tl-seg-b${stTool.fmSubj === id ? ' on' : ''}" data-fmsj="${id}">${lbl} (${cnt})</button>`;
          }).join('')}</span>
        </div>
        <div class="tl-scroll" data-sk="fm"><div class="fm-grid">
          ${list.map(f => `<div class="fm-card"><h4><span>${esc(f.title)}</span><em class="${stCls(f.stage)}">${esc(f.stage)}</em><em>${esc(f.subj)} · ${esc(f.cat)}</em></h4>${f.body.map(p => `<p>${p}</p>`).join('')}</div>`).join('')}
        </div></div>
      </section>`, opt);
    bindStemSubBar();
    fastTap($('fmCatBar'), '[data-fmst], [data-fmsj]', el => {
      if (el.dataset.fmst) stTool.fmStage = el.dataset.fmst;
      if (el.dataset.fmsj) stTool.fmSubj = el.dataset.fmsj;
      renderStemPane();
    });
  }

  function bindStemSubBar() {
    fastTap($('stSubBar'), '[data-stab]', el => { stTool.stemTab = el.dataset.stab; renderStemPane(); });
  }

  /* ==================== 3. 全球主要货币实时汇率换算 ==================== */
  const FX_LIST = [
    { code: 'CNY', zh: '人民币', sym: '¥', grp: ['hot', 'asia'], dec: 2 },
    { code: 'USD', zh: '美元', sym: '$', grp: ['hot', 'euus'], dec: 2 },
    { code: 'EUR', zh: '欧元', sym: '€', grp: ['hot', 'euus'], dec: 2 },
    { code: 'JPY', zh: '日元', sym: '¥', grp: ['hot', 'asia'], dec: 0 },
    { code: 'HKD', zh: '港币', sym: 'HK$', grp: ['hot', 'asia'], dec: 2 },
    { code: 'GBP', zh: '英镑', sym: '£', grp: ['hot', 'euus'], dec: 2 },
    { code: 'AUD', zh: '澳元', sym: 'A$', grp: ['hot', 'asia'], dec: 2 },
    { code: 'CAD', zh: '加元', sym: 'C$', grp: ['hot', 'euus'], dec: 2 },
    { code: 'SGD', zh: '新加坡元', sym: 'S$', grp: ['hot', 'asia'], dec: 2 },
    { code: 'KRW', zh: '韩元', sym: '₩', grp: ['hot', 'asia'], dec: 0 },
    { code: 'TWD', zh: '新台币', sym: 'NT$', grp: ['asia'], dec: 1 },
    { code: 'THB', zh: '泰铢', sym: '฿', grp: ['asia'], dec: 2 },
    { code: 'CHF', zh: '瑞士法郎', sym: 'Fr', grp: ['euus'], dec: 2 },
    { code: 'NZD', zh: '新西兰元', sym: 'NZ$', grp: ['asia'], dec: 2 },
    { code: 'MYR', zh: '马来西亚林吉特', sym: 'RM', grp: ['asia'], dec: 2 },
    { code: 'MOP', zh: '澳门元', sym: 'MOP$', grp: ['asia'], dec: 2 },
    { code: 'RUB', zh: '俄罗斯卢布', sym: '₽', grp: ['euus'], dec: 2 },
    { code: 'VND', zh: '越南盾', sym: '₫', grp: ['asia'], dec: 0 },
    { code: 'PHP', zh: '菲律宾比索', sym: '₱', grp: ['asia'], dec: 2 },
    { code: 'IDR', zh: '印尼盾', sym: 'Rp', grp: ['asia'], dec: 0 },
    { code: 'INR', zh: '印度卢比', sym: '₹', grp: ['asia'], dec: 2 },
    { code: 'AED', zh: '阿联酋迪拉姆', sym: 'AED', grp: ['other'], dec: 2 },
    { code: 'SAR', zh: '沙特里亚尔', sym: 'SAR', grp: ['other'], dec: 2 },
    { code: 'BRL', zh: '巴西雷亚尔', sym: 'R$', grp: ['other'], dec: 2 },
    { code: 'MXN', zh: '墨西哥比索', sym: 'MX$', grp: ['other'], dec: 2 },
    { code: 'TRY', zh: '土耳其里拉', sym: '₺', grp: ['other'], dec: 2 },
    { code: 'ZAR', zh: '南非兰特', sym: 'R', grp: ['other'], dec: 2 },
    { code: 'SEK', zh: '瑞典克朗', sym: 'kr', grp: ['euus'], dec: 2 },
    { code: 'NOK', zh: '挪威克朗', sym: 'kr', grp: ['euus'], dec: 2 },
    { code: 'DKK', zh: '丹麦克朗', sym: 'kr', grp: ['euus'], dec: 2 },
    { code: 'PLN', zh: '波兰兹罗提', sym: 'zł', grp: ['euus'], dec: 2 },
  ];
  const FX_SEED = {
    CNY: 1, USD: 0.1502, EUR: 0.1388, JPY: 24.11, HKD: 1.176, GBP: 0.1158, AUD: 0.2267, CAD: 0.2143,
    SGD: 0.1944, KRW: 198.5, TWD: 4.95, THB: 5.09, CHF: 0.1276, NZD: 0.278, MYR: 0.626, MOP: 1.212,
    RUB: 12.43, VND: 3946, PHP: 9.64, IDR: 2764, INR: 13.97, AED: 0.5516, SAR: 0.5636, BRL: 0.84,
    MXN: 2.941, TRY: 7.64, ZAR: 2.608, SEK: 1.556, NOK: 1.48, DKK: 1.037, PLN: 0.616,
  };

  const fxInfo = code => FX_LIST.find(x => x.code === code) || FX_LIST[0];
  const fxRates = () => stTool.fxRates || FX_SEED;
  const fxRate = code => { const r = Number(fxRates()[code]); return r > 0 ? r : (FX_SEED[code] || 1); };
  const fxValNum = s => Math.max(0, parseFloat(String(s || '0').replace(/,/g, '')) || 0);

  function fxNumToInput(v) {
    if (!Number.isFinite(v) || v <= 0) return '0';
    let s = v >= 1000 ? v.toFixed(2) : (v >= 1 ? v.toFixed(4) : (v >= 0.0001 ? v.toFixed(6) : v.toFixed(8)));
    if (s.includes('.')) s = s.replace(/(\.\d*?[1-9])0+$/, '$1').replace(/\.0+$/, '');
    const intLen = s.split('.')[0].length;
    if (intLen > 13) s = s.slice(0, 13);
    return s || '0';
  }

  function fxFmtRatio(r) {
    if (!Number.isFinite(r) || r <= 0) return '0';
    if (r >= 100) return r.toFixed(2);
    if (r >= 0.01) return r.toFixed(4);
    if (r >= 0.0001) return r.toFixed(6).replace(/(\.\d*?[1-9])0+$/, '$1');
    return r.toFixed(7).replace(/(\.\d*?[1-9])0+$/, '$1');
  }

  function fxFmtAmount(v, dec = 2) {
    if (!Number.isFinite(v) || v <= 0) return '0';
    let s;
    if (v >= 1000) s = v.toFixed(Math.min(dec, 2));
    else if (v >= 1) s = v.toFixed(Math.max(dec, 2));
    else if (v >= 0.01) s = v.toFixed(4);
    else if (v >= 0.0001) s = v.toFixed(6);
    else if (v >= 1e-6) s = v.toFixed(8);
    else return '< 0.000001';
    // 1 以上按币种的小数位写满（$ 185,426.10，不写成 185,426.1）；不到 1 的小数才去掉末尾的 0
    if (v < 1) s = s.replace(/(\.\d*?[1-9])0+$/, '$1').replace(/\.0+$/, '');
    const parts = s.split('.');
    parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return parts.join('.');
  }

  function fxFmtInput(s) {
    s = String(s || '0');
    const parts = s.split('.');
    parts[0] = (parts[0] || '0').replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return parts.join('.');
  }

  function fxTipText() {
    const base = fxInfo(stTool.fxBase);
    const peerCode = base.code === 'CNY' ? (stTool.fxPrev !== 'CNY' ? stTool.fxPrev : 'USD') : 'CNY';
    const peer = fxInfo(peerCode);
    const rBase = fxRate(base.code), rPeer = fxRate(peer.code);
    const oneToPeer = rPeer / rBase;
    const per100Base = 100 * oneToPeer;
    const oneFromPeer = rBase / rPeer;
    return `实时参考：1 ${base.code} (${base.zh}) = ${fxFmtRatio(oneToPeer)} ${peer.code} ｜ 100 ${base.code} = ${fxFmtAmount(per100Base, peer.dec)} ${peer.zh} ｜ 1 ${peer.code} = ${fxFmtRatio(oneFromPeer)} ${base.code}`;
  }

  function fxTimeShort(ts, fallback) {
    if (!ts) return fallback || '';
    const d = new Date(ts * 1000), now = new Date();
    const pad2 = n => String(n).padStart(2, '0');
    const hm = `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
    const sameDay = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
    return sameDay ? hm : `${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${hm}`;
  }

  function fxStatusText() {
    const m = stTool.fxMeta;
    if (m.loading && !stTool.fxRates) return '正在获取实时汇率…';
    if (!stTool.fxRates) return '参考汇率';
    const t = fxTimeShort(m.updated_at, m.quote_time);
    return m.offline
      ? `离线缓存 ${t || ''}`.trim()
      : `更新 ${t || '实时'} · 12h自动 · ${m.source || '新浪财经实时'}`.trim();
  }

  const curFxCny = () => stTool.fxCny !== null ? stTool.fxCny : fxValNum(stTool.fxVal) / fxRate(stTool.fxBase);

  function fxUpdate() {
    const base = fxInfo(stTool.fxBase);
    const rBase = fxRate(base.code);
    const cnyVal = curFxCny();
    const lcd = $('fxValTxt');
    if (lcd) lcd.textContent = fxFmtInput(stTool.fxVal);
    const tip = $('fxTipTxt');
    if (tip) tip.textContent = fxTipText();
    const stat = $('fxStatTxt');
    if (stat) stat.textContent = fxStatusText();
    document.querySelectorAll('#fxGrid [data-fxc]').forEach(card => {
      const c = card.dataset.fxc, info = fxInfo(c), rC = fxRate(c);
      const valEl = card.querySelector('.fx-val');
      const unitEl = card.querySelector('.fx-unit');
      if (valEl) valEl.textContent = c === base.code ? fxFmtInput(stTool.fxVal) : `${info.sym} ${fxFmtAmount(cnyVal * rC, info.dec)}`;
      if (unitEl) {
        const ratio = rC / rBase;
        unitEl.textContent = c === base.code ? '当前输入货币' : `1 ${base.code} = ${fxFmtRatio(ratio)} ${c}`;
      }
    });
  }

  function fxKey(k) {
    let s = stTool.fxVal;
    if (k === 'SWAP') {
      const target = (stTool.fxPrev && stTool.fxPrev !== stTool.fxBase) ? stTool.fxPrev : (stTool.fxBase === 'CNY' ? 'USD' : 'CNY');
      const cny0 = curFxCny();
      stTool.fxCny = cny0;
      stTool.fxPrev = stTool.fxBase;
      stTool.fxBase = target;
      stTool.fxVal = fxNumToInput(cny0 * fxRate(target));
      stTool.fxFresh = true;
      renderFxPane({ keep: true });
      return;
    }
    stTool.fxCny = null;
    if (k === 'AC') { s = '0'; stTool.fxFresh = true; }
    else if (k === 'BS') { s = s.length > 1 ? s.slice(0, -1) : '0'; stTool.fxFresh = false; }
    else if (k === '.') {
      if (stTool.fxFresh) { s = '0.'; stTool.fxFresh = false; }
      else if (!s.includes('.')) s += '.';
    } else {
      const zeros = (k === '00' || k === '000') ? k : '';
      if (stTool.fxFresh || s === '0') { s = zeros ? '0' : k; stTool.fxFresh = false; }
      else if (s.replace(/\./g, '').length + k.length <= 13) s += k;
    }
    stTool.fxVal = s;
    fxUpdate();
  }

  async function loadFxRates(force = false) {
    if (stTool.fxMeta.loading) return;
    stTool.fxMeta.loading = true;
    const rb = $('fxRefreshBtn');
    if (rb) rb.textContent = '更新中…';
    try {
      const j = await api(`/api/home/fx${force ? '?refresh=1' : ''}`);
      if (j && j.rates) {
        stTool.fxRates = j.rates;
        stTool.fxCny = null;
        stTool.fxMeta = { source: j.source || '', quote_time: j.quote_time || '', updated_at: Number(j.updated_at) || 0, offline: !!j.offline, loading: false };
        if (tlOpen() && $('toolPage').dataset.tool === 'fx') fxUpdate();
        if (force) toast(j.offline ? '当前未联网，已使用最近缓存汇率' : `汇率已更新（${fxTimeShort(stTool.fxMeta.updated_at, j.quote_time) || '实时'}）`);
      }
    } catch (e) {
      if (force) toast('汇率更新失败，暂用参考汇率');
    } finally {
      stTool.fxMeta.loading = false;
      const btn = $('fxRefreshBtn');
      if (btn) btn.textContent = '立即刷新';
    }
  }

  function stopFxTimer() {
    if (stTool.fxTimer) { clearInterval(stTool.fxTimer); stTool.fxTimer = 0; }
  }

  function startFxTimer() {
    stopFxTimer();
    stTool.fxTimer = setInterval(() => {
      if (tlOpen() && $('toolPage').dataset.tool === 'fx') loadFxRates(false);
      else stopFxTimer();
    }, 12 * 3600 * 1000);
  }

  function renderFxPane(opt) {
    const pane = $('tlFxPane');
    if (!pane) return;
    const base = fxInfo(stTool.fxBase);
    const cnyVal = curFxCny();
    const list = FX_LIST.filter(x => stTool.fxGrp === 'all' || x.grp.includes(stTool.fxGrp));
    if (!list.some(x => x.code === base.code)) list.unshift(base);
    const grps = [['hot', '热门 10 币种'], ['all', `全部 ${FX_LIST.length} 币种`], ['asia', '亚太'], ['euus', '欧美'], ['other', '中东/新兴']];
    const keys = ['7', '8', '9', 'AC', '4', '5', '6', 'BS', '1', '2', '3', '000', 'SWAP', '0', '.', '00'];
    const presets = ['VND', 'IDR'].includes(base.code)
      ? ['100000', '500000', '1000000', '10000000']
      : (['JPY', 'KRW'].includes(base.code) ? ['1000', '10000', '50000', '100000'] : ['100', '500', '1000', '10000']);

    paint(pane, `
      <div class="tl-subbar" id="fxTopBar">
        ${grps.map(([id, lbl]) => `<button type="button" class="tl-subpill${stTool.fxGrp === id ? ' fx-on' : ''}" data-fxg="${id}">${lbl}</button>`).join('')}
      </div>
      <div class="uc-split fx-split">
        <section class="tl-card fx-left">
          <div class="fx-lcd"><span>${esc(base.code)} · ${esc(base.zh)}</span><b class="num" id="fxValTxt">${esc(fxFmtInput(stTool.fxVal))}</b></div>
          <div class="tl-hrow" id="fxPreBar">
            ${presets.map(pv => `<button type="button" class="tl-tag" data-fxp="${pv}">${esc(base.sym)}${esc(fxFmtInput(pv))}</button>`).join('')}
          </div>
          <div class="uc-pad" id="fxPad">
            ${keys.map(k => `<button type="button" class="uc-k fx-k${['AC', 'BS', 'SWAP', '00', '000'].includes(k) ? ' fn' : ''} num" data-fxk="${k}"${k === 'BS' ? ' aria-label="退格"' : (k === 'SWAP' ? ' aria-label="互换常用货币"' : '')}>${k === 'BS' ? ICO_BS : (k === 'SWAP' ? '⇄ 互换' : k)}</button>`).join('')}
          </div>
        </section>
        <section class="tl-card fx-right">
          <div class="tl-hrow fx-meta">
            <span class="fx-stat" id="fxStatTxt">${esc(fxStatusText())}</span>
            <span class="tl-hrow-end"><button type="button" class="tl-tag" id="fxRefreshBtn">${stTool.fxMeta.loading ? '更新中…' : '立即刷新'}</button></span>
          </div>
          <div class="fx-tip" id="fxTipTxt">${esc(fxTipText())}</div>
          <div class="tl-scroll" data-sk="fx"><div class="fx-grid" id="fxGrid">
            ${list.map(it => {
              const on = it.code === base.code;
              const ratio = fxRate(it.code) / fxRate(base.code);
              return `<button type="button" class="fx-item${on ? ' on' : ''}" data-fxc="${esc(it.code)}">
                <div class="fx-it-hd"><b>${esc(it.code)} · ${esc(it.zh)}</b>${on ? '<em>输入中</em>' : ''}</div>
                <div class="fx-val num">${on ? esc(fxFmtInput(stTool.fxVal)) : `${esc(it.sym)} ${esc(fxFmtAmount(cnyVal * fxRate(it.code), it.dec))}`}</div>
                <div class="fx-unit num">${on ? '当前输入货币' : `1 ${esc(base.code)} = ${fxFmtRatio(ratio)} ${esc(it.code)}`}</div>
              </button>`;
            }).join('')}
          </div></div>
        </section>
      </div>`, opt);

    fastTap($('fxTopBar'), '[data-fxg]', el => { stTool.fxGrp = el.dataset.fxg; renderFxPane(); });
    if ($('fxRefreshBtn')) bindFastPress($('fxRefreshBtn'), () => loadFxRates(true));
    fastTap($('fxPreBar'), '[data-fxp]', el => { stTool.fxVal = el.dataset.fxp; stTool.fxCny = null; stTool.fxFresh = true; fxUpdate(); });
    fastTap($('fxPad'), '[data-fxk]', el => fxKey(el.dataset.fxk));
    $('fxGrid').addEventListener('click', e => {
      const card = e.target.closest('[data-fxc]');
      if (!card || card.dataset.fxc === stTool.fxBase) return;
      const nextCode = card.dataset.fxc;
      const cny0 = curFxCny();
      stTool.fxCny = cny0;
      stTool.fxPrev = stTool.fxBase;
      stTool.fxBase = nextCode;
      stTool.fxVal = fxNumToInput(cny0 * fxRate(nextCode));
      stTool.fxFresh = true;
      renderFxPane({ keep: true });
    });
  }

  window.stopStudyAudio = stopDictAudio;
  window.stopStudyTools = () => {
    stopDictAudio();
    stopFxTimer();
  };
  window.resumeStudyTools = () => {
    if (!tlOpen() || $('toolPage').dataset.tool !== 'fx') return;
    startFxTimer();
    const ageSec = stTool.fxMeta.updated_at ? (Date.now() / 1000 - stTool.fxMeta.updated_at) : 999999;
    if (!stTool.fxRates || ageSec >= 12 * 3600) loadFxRates(false);
  };

  // 供语音指令直达词典查词或子标签
  window.lookupStudyWord = async q => {
    const word = String(q || '').trim();
    if (!word) return;
    if (word === '__vocab__' || word === '__verbs__') {
      stTool.dictTab = word === '__vocab__' ? 'vocab' : 'verbs';
      await ensureData();
      await ensureVocab();
      renderDictPane();
      return;
    }
    if (['__unit__', '__elem__', '__sol__', '__form__'].includes(word)) {
      stTool.stemTab = word.slice(2, -2);
      await ensureData();
      renderStemPane();
      return;
    }
    stTool.dictTab = 'lookup';
    stTool.q = word;
    stTool.typos = [];
    stTool.onlineSugs = [];
    await ensureData();
    await ensureVocab();
    renderDictPane();
    selectDictWord(word, false);
  };

  window.renderStudyTools = async tab => {
    bindPressFx();
    if (tab !== 'fx') stopFxTimer();
    if (tab !== 'dict') stopDictAudio();
    if (tab === 'fx') {
      renderFxPane();
      startFxTimer();
      loadFxRates(false);
      return;
    }
    await ensureData();
    if (!DATA) {
      const pane = $({ dict: 'tlDictPane', stem: 'tlStemPane' }[tab]);
      if (pane) {
        pane.innerHTML = '<div class="tl-empty">学习资料没读出来<button type="button" class="tl-retry" id="tlRetry">再试一次</button></div>';
        const b = $('tlRetry');
        if (b) b.addEventListener('click', () => window.renderStudyTools(tab));
      }
      return;
    }
    if (tab === 'dict') { await ensureVocab(); renderDictPane(); }
    else if (tab === 'stem') renderStemPane();
  };
})();
