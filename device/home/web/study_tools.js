/* ThinkSmart View 学习工具箱交互（英语词典 · 48国际音标真人点读 · 双孩课程表 · 全球实时汇率换算） */
(() => {
  'use strict';

  const ICO_SPK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5L6 9H2v6h4l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14"/></svg>';
  const ICO_STAR = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l2.9 5.9 6.5.9-4.7 4.6 1.1 6.5L12 17.8 6.2 20.9l1.1-6.5L2.6 9.8l6.5-.9z"/></svg>';
  const ICO_BS = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 6H9l-6 6 6 6h12a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2z"/><path d="M17 9l-6 6M11 9l6 6"/></svg>';
  const ICO_SEARCH = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>';
  const ICO_SUN = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
  const ICO_TWI = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v3M4.9 8.9l2.1 2.1M19.1 8.9l-2.1 2.1M3 16h18M7 16a5 5 0 0 1 10 0M6 20h12"/></svg>';
  const ICO_MOON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z"/></svg>';
  const HIST_KEY = 'ts.dictHist.v1';
  const TR_MAX = 6;
  const tlGetEtags = new Map();

  async function apiGetCached(path) {
    const prev = tlGetEtags.get(path);
    const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), 9000);
    try {
      const r = await fetch(path, { cache: 'no-store', headers: prev && prev.etag ? { 'If-None-Match': prev.etag } : undefined, signal: ctl.signal });
      if (r.status === 304 && prev && prev.data) return prev.data;
      const j = await r.json().catch(() => null);
      if (!r.ok || !j) throw new Error((j && j.error) || '服务暂时不可用');
      const et = r.headers.get('ETag') || '';
      if (et) {
        if (tlGetEtags.size >= 96 && !tlGetEtags.has(path)) tlGetEtags.delete(tlGetEtags.keys().next().value);
        tlGetEtags.set(path, { etag: et, data: j });
      }
      return j;
    } finally { clearTimeout(t); }
  }

  let DATA = null, dataLoading = null, schedLoading = null, schedSaveSeq = 0, wcLoading = null, wcSaveSeq = 0, ipaWarmed = false, ttsQueueTimer = 0, ttsPlaySeq = 0;
  const stTool = {
    // Dict + 48 IPA
    dictTab: 'lookup',     // lookup | ipa | verbs | vocab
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
    ipaGrp: 'ALL',         // ALL | VOW | CON
    ipaCurId: 1,
    ipaQuiz: false,
    ipaQTarget: 0,
    ipaQOpts: [],
    ipaQPicked: 0,
    ipaQOk: 0,
    ipaQTot: 0,
    ipaQStreak: 0,
    verbGrp: 'ALL',        // ALL | CONF | RAND10 | AAA | ABA | ABB | ABC
    verbRand: [],
    verbMask: false,
    verbRevealed: new Set(),
    vocab: [],
    vocabLoaded: false,
    vcMode: 'all',         // all | mask_zh (看英想中) | mask_en (看中想英)
    vcRev: new Set(),
    // Two-Kid Schedule
    schedData: null,
    scKid: 'kid1',         // kid1 | kid2
    scEdit: false,
    scBrush: '语文',
    scClrArm: false,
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
    // World Clock
    wcCities: ['Asia/Shanghai', 'Asia/Tokyo', 'America/New_York', 'America/Los_Angeles', 'Europe/London', 'Europe/Paris'],
    wcHour12: false,
    wcLoaded: false,
    wcView: 'clocks',      // clocks | add
    wcManage: false,
    wcAddGrp: 'hot',       // hot | asia | eu | am | other
    wcQuery: '',
    wcOffsetMin: 0,
    wcTimer: 0,
  };

  const LATIN_WORD_RE = /^[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s'.-]{0,49}$/;
  // 2026-12-04 Claude：词典键盘的「中/英」键。中文模式下字母拼成拼音，键盘上方的候选条选中文去查英文
  // （拼音词库用屏幕键盘 keyboard.js 里那份：window.ThinkSmartKeyboard.pinyin，没有它就不出这个键）
  const dcIme = { zh: false, py: '', cands: [], pages: [0], next: 0 };
  const dcPinyin = () => { const k = window.ThinkSmartKeyboard; return k && k.pinyin && typeof k.pinyin.candidates === 'function' ? k.pinyin : null; };
  const dcPh = () => (dcIme.zh ? '打拼音输入中文，查英文怎么说…' : '点字母输入单词（或让小智查中英文）…');
  function cleanWordToken(w) {
    return String(w || '').replace(/[（(][^）)]*[）)]/g, '').split('/')[0].replace(/[’‘]/g, "'").trim();
  }

  async function ensureData() {
    if (DATA) return DATA;
    if (!dataLoading) {
      dataLoading = fetch('/study_data.json', { cache: 'no-cache' })
        .then(r => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
        .then(j => {
          if (Array.isArray(j.core_words)) {
            for (const x of j.core_words) {
              x._wl = String(x.w || '').toLowerCase();
              x._trJoin = Array.isArray(x.trs) ? x.trs.map(t => String((t && t.tran) || '').toLowerCase()).join('\n') : '';
            }
          }
          if (Array.isArray(j.irregular_verbs)) {
            for (const iv of j.irregular_verbs) {
              iv._base = ivBase(iv);
              iv._ptArr = String(iv.pt || '').toLowerCase().split('/').map(p => p.trim());
              iv._ppArr = String(iv.pp || '').toLowerCase().split('/').map(p => p.trim());
              iv._forms = iv._ptArr.concat(iv._ppArr);
            }
          }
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
      const r = await apiGetCached('/api/home/vocab');
      if (r && Array.isArray(r.items)) stTool.vocab = r.items.slice();
    } catch (e) { stTool.vocabLoaded = false; }
  }

  async function ensureSchedules() {
    if (stTool.schedData) return stTool.schedData;
    if (!schedLoading) {
      schedLoading = apiGetCached('/api/home/schedules')
        .then(j => {
          if (j && Array.isArray(j.kids)) {
            stTool.schedData = { version: j.version || 2, kids: JSON.parse(JSON.stringify(j.kids)) };
            window.__tsSchedKids = j.kids.map(k => k.name).filter(Boolean);
          }
          schedLoading = null;
          return stTool.schedData;
        })
        .catch(() => { schedLoading = null; return null; });
    }
    return schedLoading;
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

  let activeFastTapRel = null;
  window.addEventListener('blur', () => {
    if (activeFastTapRel) activeFastTapRel();
  });

  // 按下就执行（用在不滚动的按键和标签上；滚动列表里的按钮用 click，滑动时不会误点）
  function fastTap(container, selector, handler) {
    if (!container) return;
    let act = null, repDelay = 0, repTick = 0;
    const stopRep = () => {
      if (repDelay) { clearTimeout(repDelay); repDelay = 0; }
      if (repTick) { clearInterval(repTick); repTick = 0; }
    };
    const rel = () => {
      stopRep();
      if (activeFastTapRel === rel) activeFastTapRel = null;
      if (!act) return;
      const b = act; act = null;
      clearTimeout(b._tlT);
      b._tlT = setTimeout(() => b.classList.remove('tl-press'), Math.max(0, 85 - (performance.now() - (b._tlAt || 0))));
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
      activeFastTapRel = rel;
      el.classList.add('tl-press');
      handler(el, e);
      if (el.dataset && (el.dataset.dk === 'BS' || el.dataset.fxk === 'BS')) {
        repDelay = setTimeout(() => {
          repDelay = 0;
          repTick = setInterval(() => {
            if (!el.isConnected || act !== el) { stopRep(); return; }
            handler(el, e);
          }, 65);
        }, 400);
      }
    });
    container.addEventListener('pointerup', rel);
    container.addEventListener('pointercancel', rel);
    container.addEventListener('pointerleave', rel);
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

    window.addEventListener('resize', () => {
      if (root.classList.contains('show') && root.dataset.tool === 'dict' && stTool.dictTab === 'lookup' && dcIme.zh) drawDictPyc();
    });

    // 支持外接键盘在「英语词典」「汇率换算」直接输入（排除真实 input 框聚焦态）
    window.addEventListener('keydown', e => {
      if (!root.classList.contains('show') || $('modal').classList.contains('show')) return;
      const ae = document.activeElement;
      if (ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA')) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const tool = root.dataset.tool;
      if (tool === 'dict' && stTool.dictTab === 'lookup') {
        if (e.key === 'Backspace') { e.preventDefault(); applyDictKey('BS'); }
        else if (e.key === 'Delete') { e.preventDefault(); applyDictKey('CLR'); }
        else if (e.key === 'Enter') { e.preventDefault(); applyDictKey('GO'); }
        else if (/^[a-zA-Z]$/.test(e.key)) { e.preventDefault(); applyDictKey(e.key.toLowerCase()); }
        else if (e.key === '-' || e.key === "'" || e.key === ' ') { e.preventDefault(); applyDictKey(e.key); }
      } else if (tool === 'fx') {
        if (/^[0-9.]$/.test(e.key)) { e.preventDefault(); fxKey(e.key); }
        else if (e.key === 'Backspace') { e.preventDefault(); fxKey('BS'); }
        else if (e.key === 'Delete') { e.preventDefault(); fxKey('AC'); }
        else if (e.key === 's' || e.key === 'S') { e.preventDefault(); fxKey('SWAP'); }
      }
    });
  }

  function stopDictAudio(clearSrc = false) {
    ttsPlaySeq++;
    clearTimeout(ttsQueueTimer);
    ttsQueueTimer = 0;
    const aud = $('tlDictAudio');
    if (aud) {
      aud.onended = null;
      aud.onerror = null;
      if (!aud.paused) { try { aud.pause(); } catch (e) {} }
      if (clearSrc) {
        delete aud.dataset.ttsUrl;
        try { aud.removeAttribute('src'); aud.load(); } catch (e) {}
      } else {
        try { aud.currentTime = 0; } catch (e) {}
      }
    }
    document.querySelectorAll('.iv-spk.on, .dc-tts-btn.on, .dc-sent-spk.on, .vc-btn.on, .ipa-play-btn.on, .ipa-wbtn.on').forEach(b => b.classList.remove('on'));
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
      if (aud.dataset.ttsUrl === url && aud.readyState >= 2) {
        try { aud.currentTime = 0; } catch (e) {}
      } else {
        aud.dataset.ttsUrl = url;
        aud.src = url;
        aud.load();
      }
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

  const ipaUrlFor = id => `/api/home/dict/ipa/${id}`;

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

  function speakIpaSingle(id, btn = null) {
    if (btn && btn.classList.contains('on')) { stopDictAudio(); return; }
    stopDictAudio();
    const seq = ttsPlaySeq;
    if (btn) btn.classList.add('on');
    playTtsUrl(ipaUrlFor(id)).then(res => {
      if (seq !== ttsPlaySeq) return;
      if (btn) btn.classList.remove('on');
      if (res === 'err') toast('音标音频读取失败');
    });
  }

  async function speakIpaCombo(item, btn = null) {
    if (!item) return;
    if (btn && btn.classList.contains('on')) { stopDictAudio(); return; }
    stopDictAudio();
    const seq = ttsPlaySeq;
    if (btn) btn.classList.add('on');
    const r0 = await playTtsUrl(ipaUrlFor(item.id));
    if (seq === ttsPlaySeq && r0 === 'ok') {
      const wUrls = (item.words || []).map(w => ttsUrlFor(w[0], 1)).filter(Boolean);
      for (let i = 0; i < wUrls.length; i++) {
        await new Promise(r => { ttsQueueTimer = setTimeout(r, 180); });
        if (seq !== ttsPlaySeq) break;
        const rw = await playTtsUrl(wUrls[i]);
        if (seq !== ttsPlaySeq || rw === 'abort') break;
        if (rw === 'err') { toast('单音已读，例词发音需要联网'); break; }
      }
    }
    if (btn && seq === ttsPlaySeq) btn.classList.remove('on');
  }

  async function speakIpaPair(idA, idB, btn = null) {
    if (btn && btn.classList.contains('on')) { stopDictAudio(); return; }
    stopDictAudio();
    const seq = ttsPlaySeq;
    if (btn) btn.classList.add('on');
    const r1 = await playTtsUrl(ipaUrlFor(idA));
    if (seq === ttsPlaySeq && r1 === 'ok') {
      await new Promise(r => { ttsQueueTimer = setTimeout(r, 240); });
      if (seq === ttsPlaySeq) await playTtsUrl(ipaUrlFor(idB));
    }
    if (btn && seq === ttsPlaySeq) btn.classList.remove('on');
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
      tlGetEtags.delete('/api/home/vocab');
      if (j && Array.isArray(j.items)) {
        stTool.vocab = j.items;
        toast(j.saved ? `已加入生词本：${entry.w}` : `已移出生词本：${entry.w}`);
        syncVocabUi();
      }
    } catch (e) { toast('保存生词失败'); }
  }

  /* ==================== 1. 英语快查词典 + 48国际音标点读 + 不规则动词 + 生词本 ==================== */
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
    const cw = DATA.core_words.find(x => (x._wl || x.w.toLowerCase()) === wl);
    if (cw) return Object.assign({ exams: cw.lvl ? [cw.lvl] : [] }, cw);
    const iv = DATA.irregular_verbs.find(x => (x._base || ivBase(x)) === wl || (x._ptArr || x.pt.toLowerCase().split('/')).includes(wl) || (x._ppArr || x.pp.toLowerCase().split('/')).includes(wl));
    return iv ? ivEntry(iv) : null;
  }

  const _edDp = new Uint8Array(64);
  let fzMemo = { q: '', v: [] };
  let offMemo = { k: '', v: [] };
  // 轻量编辑距离（离线拼写容错，如 acheive → achieve）
  function editDist(a, b) {
    if (Math.abs(a.length - b.length) > 2 || b.length > 62) return 9;
    for (let j = 0; j <= b.length; j++) _edDp[j] = j;
    for (let i = 1; i <= a.length; i++) {
      let prev = _edDp[0]; _edDp[0] = i;
      for (let j = 1; j <= b.length; j++) {
        const tmp = _edDp[j];
        _edDp[j] = a[i - 1] === b[j - 1] ? prev : 1 + Math.min(prev, _edDp[j], _edDp[j - 1]);
        prev = tmp;
      }
    }
    return _edDp[b.length];
  }

  function fuzzyLocalMatches(q) {
    if (!DATA || q.length < 4 || !/^[a-z]+$/i.test(q)) return [];
    const ql = q.toLowerCase(), maxD = ql.length >= 6 ? 2 : 1;
    if (fzMemo.q === ql) return fzMemo.v;
    const cand = [];
    for (const x of DATA.core_words) {
      const d = editDist(ql, x._wl || x.w.toLowerCase());
      if (d > 0 && d <= maxD) cand.push({ d, w: x.w, m: (x.trs[0] && x.trs[0].tran) || '' });
    }
    for (const iv of DATA.irregular_verbs) {
      const b = iv._base || ivBase(iv), d = editDist(ql, b);
      if (d > 0 && d <= maxD && !cand.some(c => c.w.toLowerCase() === b)) cand.push({ d, w: b, m: `v. ${iv.zh}` });
    }
    const res = cand.sort((a, b) => a.d - b.d).slice(0, 4);
    fzMemo = { q: ql, v: res };
    return res;
  }

  function offlineMatches(q) {
    if (!DATA) return [];
    const ql = q.trim().toLowerCase();
    const mk = ql ? 'q:' + ql : 'b:' + stTool.bankCat + ':' + stTool.hist.length + ':' + ((stTool.hist[0] && stTool.hist[0].w) || '');
    if (offMemo.k === mk) return offMemo.v;
    const run = () => {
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
        const wl = x._wl || x.w.toLowerCase();
        if (wl.startsWith(ql) || (x._trJoin !== undefined ? x._trJoin.includes(ql) : (x.trs && x.trs.some(t => String(t.tran || '').includes(ql))))) {
          seen.add(wl);
          out.push({ w: x.w, m: (x.trs[0] && x.trs[0].tran) || '', ref: x, r: rank(wl, []) });
        }
      }
      for (const iv of DATA.irregular_verbs) {
        const base = iv._base || ivBase(iv);
        const forms = iv._forms || `${iv.pt}/${iv.pp}`.toLowerCase().split('/').map(p => p.trim());
        if (!seen.has(base) && (base.startsWith(ql) || forms.some(p => p.startsWith(ql)) || iv.zh.includes(ql))) {
          seen.add(base);
          out.push({ w: base, m: `v. ${iv.zh} (${iv.pt}/${iv.pp})`, ref: ivEntry(iv), r: rank(base, forms) });
        }
      }
      return out.sort((a, b) => a.r - b.r).slice(0, 12);
    };
    const res = run();
    offMemo = { k: mk, v: res };
    return res;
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
        const j = await apiGetCached(`/api/home/dict?q=${encodeURIComponent(q)}`);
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
      fromJump = false;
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

    const allTypos = [...stTool.typos, ...fuzzyLocalMatches(q)].filter((v, i, a) => a.findIndex(t => t.w.toLowerCase() === v.w.toLowerCase()) === i);
    const showTypoBox = q && String(e.w || '').toLowerCase() !== q.toLowerCase() && allTypos.length > 0;
    const typoHtml = showTypoBox
      ? `<div class="dc-typo-box"><b>「${esc(q)}」拼写可能有误，点下面正确的词直达：</b><div class="dc-chips">${allTypos.slice(0, 4).map(t =>
          `<button type="button" class="dc-chip" data-jump="${esc(t.w)}"><b>${esc(t.w)}</b><span>${esc(t.m || '')}</span></button>`
        ).join('')}</div></div>`
      : '';

    const ceHtml = (e.ce_words && e.ce_words.length)
      ? `<div class="dc-sec"><small>点英文词查看详细音标、用法与例句</small><div class="dc-chips">${e.ce_words.map(c =>
          `<button type="button" class="dc-chip" data-jump="${esc(c.w)}"><b>${esc(c.w)}</b><span>${esc(c.m)}</span></button>`
        ).join('')}</div></div>`
      : '';

    const wfHtml = (e.wfs && e.wfs.length)
      ? `<div class="dc-wfs">${e.wfs.map(w => {
          const target = cleanWordToken(w.v);
          return `<button type="button" class="dc-wf" data-jump="${esc(target)}"><span>${esc(w.k)}</span><b>${esc(w.v)}</b></button>`;
        }).join('')}</div>`
      : '';

    const relHtml = (e.rels && e.rels.length)
      ? `<div class="dc-sec"><small><span>同根派生词族（语法填空必考词性转换 · 点词连查）</span></small><div class="dc-chips">${e.rels.map(r =>
          `<button type="button" class="dc-chip" data-jump="${esc(r.w)}"><em>${esc(r.pos)}</em><b>${esc(r.w)}</b><span>${esc(r.m)}</span></button>`
        ).join('')}</div></div>`
      : '';

    const synoHtml = (e.synos && e.synos.length)
      ? `<div class="dc-sec"><small><span>近义词与写作替换（点词连查）</span></small><div class="dc-chips">${e.synos.flatMap(s =>
          s.ws.map(w => `<button type="button" class="dc-chip" data-jump="${esc(w)}"><b>${esc(w)}</b><span>${esc(s.pos)} ${esc(s.m)}</span></button>`)
        ).slice(0, 8).join('')}</div></div>`
      : '';

    const discHtml = (e.discrim && e.discrim.length)
      ? `<div class="dc-sec"><small><span>易混近义词辨析（完形填空高频）</span></small>${e.discrim.map(d =>
          `<div class="dc-disc"><button type="button" data-jump="${esc(d.w)}">${esc(d.w)}</button><span>${esc(d.u)}</span></div>`
        ).join('')}</div>`
      : '';

    const phHtml = (e.phrases && e.phrases.length)
      ? `<div class="dc-sec"><small><span>高频考点与固定搭配</span></small>${e.phrases.map(p =>
          `<div class="dc-phr"><b>${esc(p.p)}</b><span>${esc(p.m)}</span></div>`
        ).join('')}</div>`
      : '';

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

  /* ----- 2026-12-04 Claude：词典键盘的中文拼音（dc-ime begin … end 这一段测试会单独拿出来跑） ----- */
  // dc-ime begin
  function dictPyCands(py) {
    const p = dcPinyin();
    if (!py || !p) return [];
    try { return p.candidates(py) || []; } catch (e) { return []; }
  }
  function setDictPy(py) {
    dcIme.py = py;
    dcIme.cands = dictPyCands(py);
    dcIme.pages = [0];
    drawDictPyc();
  }
  function takeDictCand(c) {  // 选一个候选：用掉它的那几个字母，剩下的接着拼
    dcIme.py = dcIme.py.slice(c.len).replace(/^'+/, '');
    dcIme.cands = dictPyCands(dcIme.py);
    dcIme.pages = [0];
    return c.text;
  }
  function pickDictCand(i) {
    const c = dcIme.cands[i];
    if (!c) return;
    const t = takeDictCand(c);
    drawDictPyc();
    dictKeyCore(t);
  }
  function commitDictPy() {  // 还没选的拼音：每段按第一个候选上屏，拼不出字的字母原样上屏
    let t = '';
    for (let g = 0; dcIme.py && dcIme.cands.length && g < 40; g++) t += takeDictCand(dcIme.cands[0]);
    if (dcIme.py) { t += dcIme.py.replace(/'/g, ''); dcIme.py = ''; dcIme.cands = []; dcIme.pages = [0]; }
    drawDictPyc();
    if (t) dictKeyCore(t);
  }
  // 中文模式的按键：处理完返回 true；返回 false 的接着按英文模式走（没在拼时的退格、清空、空格、查词、收起）
  function dictImeKey(k) {
    if (/^[a-z]$/.test(k)) { if (dcIme.py.length < 30) setDictPy(dcIme.py + k); return true; }
    if (k === "'") { if (dcIme.py && !dcIme.py.endsWith("'")) setDictPy(dcIme.py + "'"); return true; }
    if (!dcIme.py) return false;
    if (k === 'BS') { setDictPy(dcIme.py.slice(0, -1)); return true; }
    if (k === ' ') { if (dcIme.cands.length) pickDictCand(0); else commitDictPy(); return true; }
    if (k === 'GO') { commitDictPy(); return false; }
    if (k === 'CLR' || k === 'HIDE') { setDictPy(''); return false; }
    return true;
  }
  function toggleDictLang() {
    if (!dcPinyin()) return;
    if (dcIme.py) { const raw = dcIme.py.replace(/'/g, ''); setDictPy(''); dictKeyCore(raw); }  // 拼到一半切英文：字母原样留下
    dcIme.zh = !dcIme.zh;
    if (dcIme.zh) setTimeout(() => dictPyCands('zm'), 350);  // 词库第一次用时要读一下（设备上约 0.3 秒），先读好
    syncDictLang();
  }
  // dc-ime end
  function dcLangHtml() {
    return dcIme.zh ? '<span class="dc-lang"><b>中</b>/英</span>' : '<span class="dc-lang">中/<b>英</b></span>';
  }
  function syncDictLang() {
    const card = $('dcKbCard');
    if (card) card.classList.toggle('zh', dcIme.zh);
    const lk = document.querySelector('#dcKb [data-dk="LANG"]');
    if (lk) lk.innerHTML = dcLangHtml();
    const ap = document.querySelector('#dcKb [data-dk="\'"]');
    if (ap) ap.textContent = dcIme.zh ? '分词' : "'";
    const qt = $('dcQTxt');
    if (qt && !stTool.q) qt.textContent = dcPh();
    drawDictPyc();
  }
  function drawDictPyc() {
    const sp = document.querySelector('#dcKb [data-dk=" "]');
    if (sp) sp.textContent = dcIme.zh && dcIme.py ? '选定' : '空格';
    const bar = $('dcPyc'), list = $('dcCands'), py = $('dcPy');
    if (!bar || !list || !py) return;
    bar.classList.toggle('idle', !dcIme.py);
    if (!dcIme.py) {
      py.firstElementChild.textContent = '';
      list.innerHTML = '<span class="dc-pyc-hint">打拼音，在这里选中文</span>';
      return;
    }
    py.firstElementChild.textContent = dcIme.cands.spell || dcIme.py;
    const at = dcIme.pages[dcIme.pages.length - 1];
    const page = dcIme.cands.slice(at, at + 12);
    list.innerHTML = page.length
      ? page.map((c, i) => `<button type="button" class="dc-cand${at + i === 0 ? ' first' : ''}" data-dpc="${at + i}">${esc(c.text)}</button>`).join('')
      : '<span class="dc-pyc-hint">没有这个拼音，按退格改一改</span>';
    let n = page.length;
    const w = list.clientWidth;
    if (n && w > 0) {  // 只留放得下的，其余的翻到下一页
      n = 0;
      while (n < list.children.length && list.children[n].offsetLeft + list.children[n].offsetWidth <= w) n++;
      n = Math.max(n, 1);
      while (list.children.length > n) list.removeChild(list.lastChild);
    }
    dcIme.next = at + n;
    bar.querySelector('[data-dpg="prev"]').disabled = dcIme.pages.length <= 1;
    bar.querySelector('[data-dpg="next"]').disabled = dcIme.next >= dcIme.cands.length;
  }
  function pageDictPyc(dir) {
    if (dir === 'next' && dcIme.next < dcIme.cands.length) dcIme.pages.push(dcIme.next);
    else if (dir === 'prev' && dcIme.pages.length > 1) dcIme.pages.pop();
    else return;
    drawDictPyc();
  }

  function setDictKbHidden(hide) {
    stTool.kbHide = !!hide;
    const sp = $('dcSplit');
    if (sp) sp.classList.toggle('kb-hide', stTool.kbHide);
  }

  function applyDictKey(k) {
    if (k === 'LANG') { toggleDictLang(); return; }
    if (dcIme.zh && dictImeKey(k)) return;
    dictKeyCore(k);
  }

  function dictKeyCore(k) {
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
    if (qt) { qt.textContent = stTool.q || dcPh(); qt.classList.toggle('ph', !stTool.q); }
    syncInpClearBtn();
    renderDictBankBar();
    const loc = offlineMatches(stTool.q);
    if (stTool.q.trim() && loc[0] && loc[0].ref) setCurWord(loc[0].ref, false);
    renderDictSugs();
    if (!dcIme.py) triggerOnlineLookup(stTool.q, false, false);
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

  /* ----- 48 国际音标真人点读与听音辨音 ----- */
  const ipaList = () => (DATA && Array.isArray(DATA.ipa_phonemes)) ? DATA.ipa_phonemes : [];
  const ipaById = id => ipaList().find(x => x.id === +id) || ipaList()[0] || null;

  function ipaFiltered() {
    const all = ipaList();
    if (stTool.ipaGrp === 'VOW') return all.filter(x => x.cat.startsWith('v_'));
    if (stTool.ipaGrp === 'CON') return all.filter(x => x.cat.startsWith('c_'));
    return all;
  }

  function rollIpaQuiz(autoSpeak = true) {
    const pool = ipaFiltered();
    if (pool.length < 4) return;
    const target = pool[Math.floor(Math.random() * pool.length)];
    const sameMajor = ipaList().filter(x => x.id !== target.id && x.cat[0] === target.cat[0]);
    const opts = [target.id];
    if (target.pair && sameMajor.some(x => x.id === target.pair)) opts.push(target.pair);
    const shuffled = sameMajor.slice().sort(() => Math.random() - 0.5);
    for (const cand of shuffled) {
      if (opts.length >= 4) break;
      if (!opts.includes(cand.id)) opts.push(cand.id);
    }
    opts.sort(() => Math.random() - 0.5);
    stTool.ipaQTarget = target.id;
    stTool.ipaQOpts = opts;
    stTool.ipaQPicked = 0;
    stTool.ipaCurId = target.id;
    if (autoSpeak) speakIpaSingle(target.id);
  }

  function renderIpaDetailHtml() {
    if (stTool.ipaQuiz) {
      if (!stTool.ipaQTarget || stTool.ipaQOpts.length < 4) rollIpaQuiz(false);
      const target = ipaById(stTool.ipaQTarget);
      const picked = stTool.ipaQPicked ? ipaById(stTool.ipaQPicked) : null;
      const answered = !!stTool.ipaQPicked;
      const isRight = answered && stTool.ipaQPicked === stTool.ipaQTarget;
      return `
        <div class="ipa-det-hd">
          <span class="ipa-badge">听音辨音自测</span>
          <span class="tl-prog num" style="margin-left:auto">答对 ${stTool.ipaQOk} / ${stTool.ipaQTot}${stTool.ipaQStreak >= 2 ? ` · 连对 ${stTool.ipaQStreak}` : ''}</span>
        </div>
        <div class="ipa-quiz-box">
          <div class="ipa-acts">
            <button type="button" class="ipa-play-btn" id="ipaQReplay">${ICO_SPK}<span>再听一遍目标音</span></button>
            ${answered && !isRight && target ? `<button type="button" class="ipa-play-btn sub" id="ipaQCompare">⇄ 对比 ${esc(picked.sym)} 与 ${esc(target.sym)}</button>` : ''}
            ${answered ? '<button type="button" class="ipa-play-btn sub" id="ipaQNext">下一题 →</button>' : ''}
          </div>
          <div class="ipa-q-opts" id="ipaQOpts">
            ${stTool.ipaQOpts.map(oid => {
              const o = ipaById(oid);
              if (!o) return '';
              let cls = '';
              if (answered) {
                if (oid === stTool.ipaQTarget) cls = ' ok';
                else if (oid === stTool.ipaQPicked) cls = ' bad';
              }
              return `<button type="button" class="ipa-q-opt${cls}" data-iqo="${oid}"><span>${esc(o.sym)}</span>${answered ? `<small>${esc(o.words[0][0])}</small>` : ''}</button>`;
            }).join('')}
          </div>
          <div class="ipa-q-msg">${!answered
            ? '仔细听真人发音，从上面 4 个易混音标中选出刚读的那一个'
            : (isRight
              ? `回答正确！${esc(target.sym)} · 代表词 ${esc(target.words[0][0])}（${esc(target.words[0][2])}）`
              : `刚才读的是 ${esc(target.sym)}（${esc(target.words[0][0])}），你选的是 ${esc(picked ? picked.sym : '')}，可点对比再听一次`)}</div>
        </div>`;
    }

    const cur = ipaById(stTool.ipaCurId);
    if (!cur) return '<div class="dc-empty">点任意音标听真人发音</div>';
    const pair = cur.pair ? ipaById(cur.pair) : null;
    return `
      <div class="ipa-det-hd">
        <div class="ipa-big">${esc(cur.sym)}</div>
        <span class="ipa-badge${cur.voice === 'vd' ? ' vd' : ''}">${esc(cur.tag)}</span>
      </div>
      <div class="ipa-acts" id="ipaDetActs">
        <button type="button" class="ipa-play-btn" data-ipaspk="${cur.id}">${ICO_SPK}<span>单音点读</span></button>
        <button type="button" class="ipa-play-btn sub" data-ipacombo="${cur.id}">${ICO_SPK}<span>音标+三词连读</span></button>
        ${pair ? `<button type="button" class="ipa-play-btn sub" data-ipapair="${cur.id},${pair.id}">⇄ 对比 ${esc(pair.sym)}</button>` : ''}
      </div>
      <div class="ipa-tip-box">
        <p>${esc(cur.tip)}</p>
        <div class="ipa-let">常见发音字母组合：<b>${esc(cur.letters)}</b></div>
      </div>
      <div class="tl-scroll" data-sk="ipadet">
        <div class="ipa-words">
          ${(cur.words || []).map(([w, ph, zh]) => `
            <div class="ipa-wrow">
              <b>${esc(w)}</b><i>${esc(ph)}</i><span>${esc(zh)}</span>
              <button type="button" class="ipa-wbtn" data-ipawtts="${esc(w)}">${ICO_SPK}<span>读词</span></button>
              <button type="button" class="ipa-wbtn" data-ipawjmp="${esc(w)}"><span>详解</span></button>
            </div>`).join('')}
        </div>
      </div>`;
  }

  function renderDictPane(opt) {
    const pane = $('tlDictPane');
    if (!pane || !DATA) return;
    const t = stTool.dictTab;
    const subBar = `
      <div class="tl-subbar" id="dcSubBar">
        <button type="button" class="tl-subpill${t === 'lookup' ? ' on' : ''}" data-dtab="lookup">快查词典</button>
        <button type="button" class="tl-subpill${t === 'ipa' ? ' on' : ''}" data-dtab="ipa">48音标点读</button>
        <button type="button" class="tl-subpill${t === 'verbs' ? ' on' : ''}" data-dtab="verbs">不规则动词 (${DATA.irregular_verbs.length})</button>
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
        `<button type="button" class="dc-k wide" data-dk="&#39;" aria-label="撇号">${dcIme.zh ? '分词' : '&#39;'}</button>` +
        '<button type="button" class="dc-k sfx" data-dk="ing">-ing</button>' +
        '<button type="button" class="dc-k sfx" data-dk="ed">-ed</button>' +
        '<button type="button" class="dc-k sfx" data-dk="tion">-tion</button>' +
        (dcPinyin() ? `<button type="button" class="dc-k wide lang" data-dk="LANG" aria-label="中英文切换">${dcLangHtml()}</button>` : '') +
        `<button type="button" class="dc-k space" data-dk=" ">${dcIme.zh && dcIme.py ? '选定' : '空格'}</button>` +
        '<button type="button" class="dc-k wide" data-dk="HIDE">收起</button>' +
        '<button type="button" class="dc-k go" data-dk="GO">查词</button></div>';

      paint(pane, subBar + `
        <div class="dc-split${stTool.kbHide ? ' kb-hide' : ''}" id="dcSplit">
          <section class="tl-card dc-left">
            <div class="dc-inp-row">
              <div class="dc-inp-box" id="dcInpBox">
                ${ICO_SEARCH}
                <span class="dc-qtxt${stTool.q ? '' : ' ph'}" id="dcQTxt">${esc(stTool.q || dcPh())}</span>
                <button type="button" class="dc-clr-x" id="dcClrX" style="display:${stTool.q ? 'flex' : 'none'}" aria-label="清空输入">×</button>
              </div>
              <button type="button" class="dc-go-btn" id="dcGoBtn">查词</button>
            </div>
            <div class="dc-bank-bar" id="dcBankBar"></div>
            <div class="dc-sugs" id="dcSugs" data-sk="sugs"></div>
          </section>
          <section class="tl-card dc-right" id="dcDetail"></section>
          <section class="tl-card dc-kb-card${dcIme.zh ? ' zh' : ''}" id="dcKbCard">
            <div class="dc-pyc idle" id="dcPyc"><span class="dc-py" id="dcPy"><span></span></span><div class="dc-cands" id="dcCands"></div><button type="button" class="dc-pg" data-dpg="prev" aria-label="上一页">‹</button><button type="button" class="dc-pg" data-dpg="next" aria-label="下一页">›</button></div>
            <div class="dc-kb" id="dcKb">${kbHtml}</div>
            <button type="button" class="dc-kb-open" id="dcKbOpen">展开键盘输入单词</button>
          </section>
        </div>`, opt);
      renderDictBankBar();
      renderDictSugs();
      renderDictDetail();
      bindDictSubBar();
      fastTap($('dcKb'), '[data-dk]', el => applyDictKey(el.dataset.dk));
      fastTap($('dcPyc'), '[data-dpc],[data-dpg]', el => {
        if (el.disabled) return;
        if (el.dataset.dpg) pageDictPyc(el.dataset.dpg); else pickDictCand(+el.dataset.dpc);
      });
      drawDictPyc();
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
            if (qt) { qt.textContent = stTool.q || dcPh(); qt.classList.toggle('ph', !stTool.q); }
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

    if (t === 'ipa') {
      if (!ipaWarmed) {
        ipaWarmed = true;
        setTimeout(() => { fetch('/api/home/dict/ipa/1').catch(() => {}); fetch('/api/home/dict/ipa/2').catch(() => {}); }, 80);
      }
      const secs = [
        ['v_long', '长元音 (5) · 饱满拉长', false],
        ['v_short', '短元音 (7) · 短促有力', false],
        ['v_diph', '双元音 (8) · 前长后短自然滑动', false],
        ['c_pair', '清浊成对辅音 (20) · 蓝标清音送气 / 橙标浊音振声带', true],
        ['c_other', '其他辅音 (8) · 鼻音 / 摩擦 / 舌边 / 半元音', false],
      ].filter(([cat]) => stTool.ipaGrp === 'ALL' || (stTool.ipaGrp === 'VOW' ? cat.startsWith('v_') : cat.startsWith('c_')));

      const chartHtml = secs.map(([cat, title, isPair]) => {
        const items = ipaList().filter(x => x.cat === cat);
        return `<div class="ipa-sec">
          <div class="ipa-sec-hd"><span>${esc(title)}</span></div>
          <div class="ipa-grid${isPair ? ' pairs' : ''}">
            ${items.map(it => {
              const vTag = it.voice ? `<em>${it.voice === 'vl' ? '清' : '浊'}</em>` : '';
              return `<button type="button" class="ipa-cell${it.voice === 'vd' ? ' vd' : ''}${!stTool.ipaQuiz && stTool.ipaCurId === it.id ? ' on' : ''}" data-ipa="${it.id}">
                <div class="ipa-cell-top"><b>${esc(it.sym)}</b>${vTag}</div>
                <span>${esc(it.words[0][0])}</span>
              </button>`;
            }).join('')}
          </div>
        </div>`;
      }).join('');

      paint(pane, subBar + `
        <div class="ipa-split">
          <section class="tl-card ipa-left">
            <div class="tl-hrow" id="ipaTopBar">
              <span class="tl-seg" role="group" aria-label="音标分类">
                <button type="button" class="tl-seg-b${stTool.ipaGrp === 'ALL' ? ' on' : ''}" data-ipag="ALL">全部 48 音</button>
                <button type="button" class="tl-seg-b${stTool.ipaGrp === 'VOW' ? ' on' : ''}" data-ipag="VOW">元音 20</button>
                <button type="button" class="tl-seg-b${stTool.ipaGrp === 'CON' ? ' on' : ''}" data-ipag="CON">辅音 28</button>
              </span>
              <span class="tl-hrow-end">
                <button type="button" class="tl-tag${stTool.ipaQuiz ? ' on' : ''}" id="ipaQuizBtn">${stTool.ipaQuiz ? '退出自测' : '听音辨音自测'}</button>
              </span>
            </div>
            <div class="tl-scroll" id="ipaChart" data-sk="ipa">${chartHtml}</div>
          </section>
          <section class="tl-card ipa-right" id="ipaRight">${renderIpaDetailHtml()}</section>
        </div>`, opt);

      bindDictSubBar();
      fastTap($('ipaTopBar'), '[data-ipag]', el => {
        stTool.ipaGrp = el.dataset.ipag;
        const first = ipaFiltered()[0];
        if (first && !ipaFiltered().some(x => x.id === stTool.ipaCurId)) stTool.ipaCurId = first.id;
        if (stTool.ipaQuiz) rollIpaQuiz(true);
        renderDictPane({ keep: true });
      });
      if ($('ipaQuizBtn')) bindFastPress($('ipaQuizBtn'), () => {
        stTool.ipaQuiz = !stTool.ipaQuiz;
        if (stTool.ipaQuiz) rollIpaQuiz(true);
        else stopDictAudio();
        renderDictPane({ keep: true });
      });
      $('ipaChart').addEventListener('click', e => {
        const cell = e.target.closest('[data-ipa]');
        if (!cell) return;
        const id = +cell.dataset.ipa;
        if (stTool.ipaQuiz) {
          stTool.ipaQuiz = false;
          stTool.ipaCurId = id;
          renderDictPane({ keep: true });
        } else {
          stTool.ipaCurId = id;
          $('ipaChart').querySelectorAll('.ipa-cell.on').forEach(b => b.classList.toggle('on', b === cell));
          const right = $('ipaRight');
          if (right) right.innerHTML = renderIpaDetailHtml();
        }
        speakIpaSingle(id);
      });
      $('ipaRight').addEventListener('click', e => {
        const spk = e.target.closest('[data-ipaspk]');
        if (spk) { speakIpaSingle(+spk.dataset.ipaspk, spk); return; }
        const cmb = e.target.closest('[data-ipacombo]');
        if (cmb) { speakIpaCombo(ipaById(+cmb.dataset.ipacombo), cmb); return; }
        const pr = e.target.closest('[data-ipapair]');
        if (pr) {
          const [a, b] = pr.dataset.ipapair.split(',').map(Number);
          speakIpaPair(a, b, pr);
          return;
        }
        const wt = e.target.closest('[data-ipawtts]');
        if (wt) { speakWord(wt.dataset.ipawtts, 1, wt); return; }
        const wj = e.target.closest('[data-ipawjmp]');
        if (wj) {
          stTool.dictTab = 'lookup';
          stTool.q = wj.dataset.ipawjmp;
          renderDictPane();
          selectDictWord(wj.dataset.ipawjmp, true);
          return;
        }
        if (e.target.closest('#ipaQReplay')) { speakIpaSingle(stTool.ipaQTarget, $('ipaQReplay')); return; }
        if (e.target.closest('#ipaQCompare')) { speakIpaPair(stTool.ipaQPicked, stTool.ipaQTarget, $('ipaQCompare')); return; }
        if (e.target.closest('#ipaQNext')) { rollIpaQuiz(true); renderDictPane({ keep: true }); return; }
        const optBtn = e.target.closest('[data-iqo]');
        if (optBtn) {
          const oid = +optBtn.dataset.iqo;
          if (!stTool.ipaQPicked) {
            stTool.ipaQPicked = oid;
            stTool.ipaQTot++;
            if (oid === stTool.ipaQTarget) { stTool.ipaQOk++; stTool.ipaQStreak++; }
            else stTool.ipaQStreak = 0;
            renderDictPane({ keep: true });
            speakIpaSingle(oid);
          } else {
            speakIpaSingle(oid);
          }
        }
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
        bodyHtml = `<div class="iv-conf-grid">${DATA.confusing_verbs.map(c => `<div class="iv-conf-card"><h4><span>${esc(c.title)}</span><em>必辨</em></h4>${c.rows.map(r => `<p>• ${esc(r)}</p>`).join('')}</div>`).join('')}</div>`;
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
          const hadAny = stTool.verbRevealed.size > 0;
          stTool.verbRevealed.add(key);
          const iv = DATA.irregular_verbs.find(x => x.v === v);
          if (iv && (f === 'pt' || f === 'pp')) {
            speakWord(v === 'read' ? 'red' : iv[f], 2);
            if (!hadAny) {
              renderDictPane({ keep: true });
            } else {
              const sp = document.createElement('span');
              sp.className = 'iv-f';
              sp.textContent = iv[f];
              rev.replaceWith(sp);
              const progEl = document.querySelector('#ivFilterBar .tl-prog');
              if (progEl) {
                const listNow = stTool.verbGrp === 'RAND10' ? stTool.verbRand : DATA.irregular_verbs.filter(x => stTool.verbGrp === 'ALL' || x.grp === stTool.verbGrp);
                const cnt = listNow.reduce((s, x) => s + (stTool.verbRevealed.has(`${x.v}|pt`) ? 1 : 0) + (stTool.verbRevealed.has(`${x.v}|pp`) ? 1 : 0), 0);
                progEl.textContent = `已翻开 ${cnt} / ${listNow.length * 2}`;
              }
            }
          } else {
            renderDictPane({ keep: true });
          }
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
        tlGetEtags.delete('/api/home/vocab');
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
    fastTap($('dcSubBar'), '[data-dtab]', el => {
      if (dcIme.py) setDictPy('');
      stopDictAudio();
      stTool.dictTab = el.dataset.dtab;
      renderDictPane();
    });
  }

  /* ==================== 2. 双孩课程表（上下午分界 · 学科辨识色 · 侧栏排课） ==================== */
  const DOW_ZH = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日'];
  const SUBJ_BRUSHES = [
    '语文', '数学', '英语', '科学',
    '物理', '化学', '道法', '历史',
    '地理', '生物', '体育', '足球',
    '网球', '音乐', '美术', '信息',
    '阅读', '写字', '书法', '编程',
    '班会', '自习',
  ];

  function subjCatCls(s) {
    if (!s) return ' empty';
    if (/语文|阅读|写字|作文|古诗/.test(s)) return ' s-cn';
    if (/数学|奥数|思维/.test(s)) return ' s-ma';
    if (/英语|外教|口语/.test(s)) return ' s-en';
    if (/物理|化学|生物|科学|信息|编程|创客|实验/.test(s)) return ' s-sci';
    if (/体育|篮球|足球|网球|羽毛球|乒乓球|游泳|武术|舞蹈|音乐|美术|画画|书法|手工|社团/.test(s)) return ' s-art';
    if (/自习|班会|托管|晚托|晨读/.test(s)) return ' s-self';
    return '';
  }

  function detectGearHints(subjs) {
    const joined = subjs.join(' ');
    const hints = [];
    if (/足球/.test(joined)) hints.push('有足球课·穿球鞋');
    if (/网球/.test(joined)) hints.push('有网球课·带球拍运动鞋');
    if (/体育|篮球|田径|武术|跳绳/.test(joined)) hints.push('有体育课·穿运动鞋');
    if (/舞蹈|形体/.test(joined)) hints.push('有舞蹈课·练功鞋');
    if (/美术|画画|水彩|手工/.test(joined)) hints.push('有美术课·带画具');
    if (/书法/.test(joined)) hints.push('有书法课·笔墨');
    if (/游泳/.test(joined)) hints.push('有游泳课·泳具');
    return hints.slice(0, 2);
  }

  function computeSchedDays(kid) {
    const now = new Date();
    const jsDay = now.getDay(); // 0=Sun .. 6=Sat
    const todayDow = jsDay === 0 ? 7 : jsDay;
    const satHasClass = !!(kid.has_sat && (kid.grid['6'] || []).slice(0, kid.periods).some(Boolean));
    let tmrDow = 1, tmrLabel = '明日';
    if (todayDow >= 1 && todayDow <= 4) {
      tmrDow = todayDow + 1;
      tmrLabel = '明日';
    } else if (todayDow === 5) {
      if (satHasClass) { tmrDow = 6; tmrLabel = '明日'; }
      else { tmrDow = 1; tmrLabel = '下周一'; }
    } else if (todayDow === 6) {
      tmrDow = 1; tmrLabel = '下周一';
    } else {
      tmrDow = 1; tmrLabel = '明日';
    }
    return { todayDow, tmrDow, tmrLabel };
  }

  // 课名长的换小一号字：4 个字 20px，5 个字以上 18px 排两行，不挤出格子（画格子和点格子就地更新都用它）
  function schedLenCls(v) {
    const n = Array.from(String(v || '')).length;
    return n >= 5 ? ' sc-l5' : (n === 4 ? ' sc-l4' : '');
  }

  // 两个孩子课表里用过、又不在常用画笔里的课名（当前孩子的在前），排课时留作画笔
  function schedCustomSubjects(kid, kids) {
    const out = [];
    for (const k of [kid].concat((kids || []).filter(x => x !== kid))) {
      for (const d of (k.has_sat ? ['1', '2', '3', '4', '5', '6'] : ['1', '2', '3', '4', '5'])) {
        for (const v of (k.grid[d] || []).slice(0, k.periods)) {
          const s = String(v || '').trim();
          if (s && !SUBJ_BRUSHES.includes(s) && !out.includes(s)) out.push(s);
        }
      }
    }
    return out;
  }

  // 屏幕键盘的拼音词库记住自定义课名，下次打字直接出
  function kbLearnWords(words) {
    const k = window.ThinkSmartKeyboard;
    if (words && words.length && k && k.pinyin && typeof k.pinyin.addWords === 'function') k.pinyin.addWords(words);
  }

  async function saveSchedAction(payload, keepScroll = true, rerender = true) {
    const targetKid = stTool.scKid === 'kid2' ? 'kid2' : 'kid1';
    const seq = ++schedSaveSeq;
    tlGetEtags.delete('/api/home/schedules');
    try {
      const j = await api('/api/home/schedules', Object.assign({ kid: targetKid }, payload));
      if (seq !== schedSaveSeq) return true;
      if (j && Array.isArray(j.kids)) {
        stTool.schedData = { version: j.version || 2, kids: JSON.parse(JSON.stringify(j.kids)) };
        window.__tsSchedKids = j.kids.map(k => k.name).filter(Boolean);
        if (rerender && tlOpen() && $('toolPage').dataset.tool === 'sched') renderSchedPane({ keep: keepScroll });
      }
      return true;
    } catch (e) {
      if (seq === schedSaveSeq) toast((e && e.message) || '保存课表失败');
      return false;
    }
  }

  function buildKidTableHtml(kid, days, editable) {
    const cols = kid.has_sat ? [1, 2, 3, 4, 5, 6] : [1, 2, 3, 4, 5];
    const am = Math.min(Math.max(3, Number(kid.am_periods) || 4), kid.periods - 1);
    let html = `<div class="sc-row hd" style="--sc-cols:${cols.length}">
      <div class="sc-pno">节次</div>
      ${cols.map(d => {
        const isTmr = d === days.tmrDow;
        const isToday = d === days.todayDow;
        const badge = isTmr ? `<em>${esc(days.tmrLabel)}</em>` : (isToday ? '<em>今日</em>' : '');
        return `<div class="sc-dh${isTmr ? ' tmr' : ''}${isToday ? ' today' : ''}"><span>${DOW_ZH[d]}</span>${badge}</div>`;
      }).join('')}
    </div>`;

    for (let p = 0; p < kid.periods; p++) {
      if (p === am) {
        html += `<div class="sc-noon-bar"><span>上午 ${am} 节</span><i></i><span>午休 · 下午课程</span><i></i></div>`;
      }
      const isPm = p >= am;
      const pTag = p >= 8 ? '晚间' : `第${p + 1}节`;
      html += `<div class="sc-row per" style="--sc-cols:${cols.length}">
        <div class="sc-pno num${isPm ? ' pm' : ''}"><b>${pTag}</b></div>
        ${cols.map(d => {
          const val = String((kid.grid[String(d)] || [])[p] || '').trim();
          const isTmr = d === days.tmrDow;
          const catCls = subjCatCls(val);
          return `<button type="button" class="sc-cell${catCls}${schedLenCls(val)}${isTmr ? ' tmr' : ''}${editable ? ' editable' : ''}" data-sccell="${d},${p}">${esc(val || (editable ? '+ 点填' : '—'))}</button>`;
        }).join('')}
      </div>`;
    }
    return html;
  }

  function renderSchedPane(opt) {
    const pane = $('tlSchedPane');
    if (!pane || !stTool.schedData) return;
    const kids = stTool.schedData.kids;
    const kIdx = stTool.scKid === 'kid2' ? 1 : 0;
    const kid = kids[kIdx] || kids[0];

    const subBarHtml = `
      <div class="tl-subbar" id="scSubBar">
        <button type="button" class="tl-subpill${kIdx === 0 ? ' sc-on' : ''}" data-sckid="kid1">${esc(kids[0].name)}课表</button>
        <button type="button" class="tl-subpill${kIdx === 1 ? ' sc-on' : ''}" data-sckid="kid2">${esc(kids[1].name)}课表</button>
        <button type="button" class="tl-subpill${stTool.scEdit ? ' sc-on' : ''}" id="scEditToggle">${stTool.scEdit ? '✓ 完成排课' : '编辑排课'}</button>
      </div>`;

    const days = computeSchedDays(kid);
    const am = Math.min(Math.max(3, Number(kid.am_periods) || 4), kid.periods - 1);
    const tmrTitle = days.tmrLabel.includes('周') ? days.tmrLabel : `${days.tmrLabel}·${DOW_ZH[days.tmrDow]}`;
    const tmrSubjs = (kid.grid[String(days.tmrDow)] || []).slice(0, kid.periods).map(x => String(x || '').trim()).filter(Boolean);
    const gearHtml = detectGearHints(tmrSubjs).map(g => `<span class="sc-gear-tag">${esc(g)}</span>`).join('');
    const sumTxt = tmrSubjs.length
      ? `${kid.name}${tmrTitle}共 ${tmrSubjs.length} 节课：${tmrSubjs.join(' · ')}`
      : `${kid.name}${tmrTitle}暂未填课，点右上角「编辑排课」即可录入`;

    if (!stTool.scEdit) {
      paint(pane, subBarHtml + `
        <section class="tl-card sc-card-fit">
          <div class="sc-sum-bar">
            <span class="sc-sum-pill">${esc(tmrTitle)}</span>
            <span class="sc-sum-txt">${esc(sumTxt)}</span>
            ${gearHtml ? `<span class="sc-gear-tags">${gearHtml}</span>` : ''}
          </div>
          <div class="sc-tbl-wrap" id="scTblWrap" data-sk="sctbl">${buildKidTableHtml(kid, days, false)}</div>
        </section>`, opt);

      fastTap($('scSubBar'), '[data-sckid]', el => {
        stTool.scKid = el.dataset.sckid;
        renderSchedPane();
      });
      if ($('scEditToggle')) bindFastPress($('scEditToggle'), () => {
        stTool.scEdit = true;
        stTool.scClrArm = false;
        renderSchedPane({ keep: true });
      });
      $('scTblWrap').addEventListener('click', e => {
        if (e.target.closest('[data-sccell]')) toast('点右上角「编辑排课」可修改课程');
      });
      return;
    }

    const isCustomBrush = Boolean(stTool.scBrush && !SUBJ_BRUSHES.includes(stTool.scBrush));
    const extraBrushes = schedCustomSubjects(kid, kids);
    if (isCustomBrush && !extraBrushes.includes(stTool.scBrush)) extraBrushes.unshift(stTool.scBrush);
    const extras = extraBrushes.slice(0, 5);
    kbLearnWords(extras);
    paint(pane, subBarHtml + `
      <div class="sc-edit-split">
        <section class="tl-card sc-card-fit sc-main-card">
          <div class="tl-hrow">
            <span class="sc-top-hint">正在排「${esc(kid.name)}」课表 · 当前画笔：「${esc(stTool.scBrush || '橡皮擦')}」（点格子填入，再点同科清空）</span>
          </div>
          <div class="sc-tbl-wrap" id="scTblWrap" data-sk="sctbl">${buildKidTableHtml(kid, days, true)}</div>
        </section>
        <aside class="tl-card sc-pal-card" id="scEditBox">
          <div class="sc-pal-lbl"><span>孩子称呼与节数</span></div>
          <div class="sc-edit-row">
            <input type="text" class="sc-inp" id="scNameInp" maxlength="10" data-kb-lang="zh" enterkeyhint="done" value="${esc(kid.name)}" placeholder="孩子称呼">
            <button type="button" class="tl-tag sc-on" id="scSaveName">保存</button>
          </div>
          <div class="sc-edit-names">
            ${['大宝', '二宝', '哥哥', '姐姐', '弟弟', '妹妹'].map(n => `<button type="button" class="tl-tag${kid.name === n ? ' sc-on' : ''}" data-scpreset="${n}">${n}</button>`).join('')}
          </div>
          <div class="sc-edit-row">
            <span class="sc-step"><button type="button" class="sc-step-b" id="scPerMinus" aria-label="减少总节数">−</button><span class="num">共${kid.periods}节</span><button type="button" class="sc-step-b" id="scPerPlus" aria-label="增加总节数">+</button></span>
            <span class="sc-step"><button type="button" class="sc-step-b" id="scAmMinus" aria-label="减少上午节数">−</button><span class="num">上午${am}</span><button type="button" class="sc-step-b" id="scAmPlus" aria-label="增加上午节数">+</button></span>
            <button type="button" class="tl-tag${kid.has_sat ? ' sc-on' : ''}" id="scSatBtn" style="margin-left:auto">${kid.has_sat ? '周六 ✓' : '+周六'}</button>
          </div>
          <div class="sc-pal-lbl"><span>点选科目画笔，再点课表格子填入</span></div>
          <div class="sc-edit-row">
            <input type="text" class="sc-inp" id="scCustomInp" maxlength="6" data-kb-lang="zh" enterkeyhint="done" value="${isCustomBrush ? esc(stTool.scBrush) : ''}" placeholder="自定义课名（如舞蹈/晚托）">
            <button type="button" class="tl-tag" id="scCustomBtn">用作画笔</button>
          </div>
          <div class="sc-brushes" id="scBrushes">
            ${SUBJ_BRUSHES.map(b => `<button type="button" class="sc-brush${stTool.scBrush === b ? ' on' : ''}" data-scb="${esc(b)}">${esc(b)}</button>`).join('')}
            <button type="button" class="sc-brush clr${extras.length ? ' one' : ''}${stTool.scBrush === '' ? ' on' : ''}" data-scb="">橡皮清空</button>
            ${extras.map(b => `<button type="button" class="sc-brush mine${Array.from(b).length >= 5 ? ' sc-l5' : ''}${stTool.scBrush === b ? ' on' : ''}" data-scb="${esc(b)}">${esc(b)}</button>`).join('')}
          </div>
          <div class="sc-pal-foot">
            <button type="button" class="sc-pal-btn${stTool.scClrArm ? ' arm' : ''}" id="scClearGrid">${stTool.scClrArm ? '再点确认清空' : '清空整张课表'}</button>
            <button type="button" class="sc-pal-btn pri" id="scDoneBtn">✓ 完成排课</button>
          </div>
        </aside>
      </div>`, opt);

    fastTap($('scSubBar'), '[data-sckid]', el => {
      stTool.scKid = el.dataset.sckid;
      stTool.scClrArm = false;
      renderSchedPane();
    });
    const exitEdit = () => { stTool.scEdit = false; stTool.scClrArm = false; renderSchedPane({ keep: true }); };
    if ($('scEditToggle')) bindFastPress($('scEditToggle'), exitEdit);
    if ($('scDoneBtn')) bindFastPress($('scDoneBtn'), exitEdit);

    if ($('scSaveName')) $('scSaveName').addEventListener('click', () => {
      const v = ($('scNameInp') && $('scNameInp').value || '').trim();
      if (!v) { toast('请输入孩子称呼'); return; }
      saveSchedAction({ action: 'update_kid', name: v });
      toast(`已保存称呼：${v}`);
    });
    const enterTo = (inp, btn) => { if ($(inp) && $(btn)) $(inp).addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); $(btn).click(); } }); };
    enterTo('scNameInp', 'scSaveName');
    enterTo('scCustomInp', 'scCustomBtn');
    if ($('scCustomBtn')) $('scCustomBtn').addEventListener('click', () => {
      const v = ($('scCustomInp') && $('scCustomInp').value || '').trim().slice(0, 6);
      if (!v) { toast('请先输入自定义课名'); return; }
      stTool.scBrush = v;
      renderSchedPane({ keep: true });
      toast(`当前画笔已切换为「${v}」`);
    });
    $('scEditBox').addEventListener('click', e => {
      const pre = e.target.closest('[data-scpreset]');
      if (pre) { saveSchedAction({ action: 'update_kid', name: pre.dataset.scpreset }); return; }
      const br = e.target.closest('[data-scb]');
      if (br) { stTool.scBrush = br.dataset.scb; renderSchedPane({ keep: true }); }
    });
    if ($('scPerMinus')) bindFastPress($('scPerMinus'), () => {
      if (kid.periods > 5) saveSchedAction({ action: 'update_kid', periods: kid.periods - 1 });
    });
    if ($('scPerPlus')) bindFastPress($('scPerPlus'), () => {
      if (kid.periods < 9) saveSchedAction({ action: 'update_kid', periods: kid.periods + 1 });
    });
    if ($('scAmMinus')) bindFastPress($('scAmMinus'), () => {
      if (am > 3) saveSchedAction({ action: 'update_kid', am_periods: am - 1 });
    });
    if ($('scAmPlus')) bindFastPress($('scAmPlus'), () => {
      if (am < Math.min(5, kid.periods - 1)) saveSchedAction({ action: 'update_kid', am_periods: am + 1 });
    });
    if ($('scSatBtn')) bindFastPress($('scSatBtn'), () => {
      saveSchedAction({ action: 'update_kid', has_sat: !kid.has_sat });
    });
    if ($('scClearGrid')) $('scClearGrid').addEventListener('click', () => {
      if (!stTool.scClrArm) {
        stTool.scClrArm = true;
        renderSchedPane({ keep: true });
        setTimeout(() => { if (stTool.scClrArm) { stTool.scClrArm = false; if (tlOpen()) renderSchedPane({ keep: true }); } }, 3800);
        return;
      }
      stTool.scClrArm = false;
      saveSchedAction({ action: 'clear_grid' });
      toast(`已清空${kid.name}的课表，可点涂录入新课表`);
    });

    $('scTblWrap').addEventListener('click', e => {
      const cell = e.target.closest('[data-sccell]');
      if (!cell) return;
      const liveKids = stTool.schedData && stTool.schedData.kids;
      const liveKid = (liveKids && (liveKids[stTool.scKid === 'kid2' ? 1 : 0] || liveKids[0])) || kid;
      const [dStr, pStr] = cell.dataset.sccell.split(',');
      const p = +pStr;
      const curVal = String((liveKid.grid[dStr] || [])[p] || '').trim();
      const nextVal = (stTool.scBrush && curVal === stTool.scBrush) ? '' : stTool.scBrush;
      liveKid.grid[dStr][p] = nextVal;
      const isTmr = +dStr === days.tmrDow;
      const paintCell = val => {
        cell.className = `sc-cell${subjCatCls(val)}${schedLenCls(val)}${isTmr ? ' tmr' : ''} editable`;
        cell.textContent = val || '+ 点填';
      };
      paintCell(nextVal);
      saveSchedAction({ action: 'set_cell', day: dStr, period: p, subject: nextVal }, true, false).then(ok => {
        const curKids = stTool.schedData && stTool.schedData.kids;
        const curKid = (curKids && (curKids[stTool.scKid === 'kid2' ? 1 : 0] || curKids[0])) || liveKid;
        if (!ok && String((curKid.grid[dStr] || [])[p] || '').trim() === nextVal) {
          curKid.grid[dStr][p] = curVal;
          if (tlOpen() && $('toolPage').dataset.tool === 'sched') renderSchedPane({ keep: true });
          else paintCell(curVal);
        }
      });
    });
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
      const j = force ? await api('/api/home/fx?refresh=1') : await apiGetCached('/api/home/fx');
      if (force) tlGetEtags.delete('/api/home/fx');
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

  /* ---------- 世界时钟（多城市大字实时时钟 · 昼夜时差 · 夏令时 · 时间换算滑块） ---------- */
  const WC_CITIES = [
    // 亚洲
    { tz: 'Asia/Shanghai', zh: '北京 / 上海', en: 'Beijing / Shanghai', country: '中国', grp: 'hot asia', py: 'beijing shanghai zhongguo bj sh shenzhen guangzhou hangzhou chengdu chongqing wuhan nanjing xian suzhou tianjin 深圳 广州 杭州 成都 重庆 武汉 南京 西安 苏州 天津' },
    { tz: 'Asia/Hong_Kong', zh: '香港', en: 'Hong Kong', country: '中国香港', grp: 'hot asia', py: 'xianggang hk 澳门 aomen macau' },
    { tz: 'Asia/Taipei', zh: '台北', en: 'Taipei', country: '中国台湾', grp: 'asia', py: 'taibei tw 高雄 gaoxiong 台中 taizhong' },
    { tz: 'Asia/Urumqi', zh: '乌鲁木齐', en: 'Urumqi', country: '中国新疆', grp: 'asia', py: 'wulumuqi xinjiang 新疆' },
    { tz: 'Asia/Tokyo', zh: '东京', en: 'Tokyo', country: '日本', grp: 'hot asia', py: 'dongjing riben jp osaka kyoto yokohama sapporo nagoya fukuoka 大阪 京都 横滨 札幌 名古屋 福冈' },
    { tz: 'Asia/Seoul', zh: '首尔', en: 'Seoul', country: '韩国', grp: 'hot asia', py: 'shouer hanguo kr busan incheon 釜山 仁川' },
    { tz: 'Asia/Singapore', zh: '新加坡', en: 'Singapore', country: '新加坡', grp: 'hot asia', py: 'xinjiapo sg' },
    { tz: 'Asia/Bangkok', zh: '曼谷', en: 'Bangkok', country: '泰国', grp: 'asia', py: 'mangu taiguo th phuket chiangmai 普吉 清迈' },
    { tz: 'Asia/Kuala_Lumpur', zh: '吉隆坡', en: 'Kuala Lumpur', country: '马来西亚', grp: 'asia', py: 'jilongpo malaixiya my penang 槟城' },
    { tz: 'Asia/Jakarta', zh: '雅加达', en: 'Jakarta', country: '印度尼西亚', grp: 'asia', py: 'yajiada yinni id bali 巴厘岛' },
    { tz: 'Asia/Manila', zh: '马尼拉', en: 'Manila', country: '菲律宾', grp: 'asia', py: 'manila feilvbin ph cebu 宿务' },
    { tz: 'Asia/Ho_Chi_Minh', zh: '胡志明市', en: 'Ho Chi Minh', country: '越南', grp: 'asia', py: 'huzhiming yuenan vn hanoi 河内 西贡' },
    { tz: 'Asia/Yangon', zh: '仰光', en: 'Yangon', country: '缅甸', grp: 'asia', py: 'yangguang miandian mm' },
    { tz: 'Asia/Dhaka', zh: '达卡', en: 'Dhaka', country: '孟加拉国', grp: 'asia', py: 'daka mengjiala bd' },
    { tz: 'Asia/Kathmandu', zh: '加德满都', en: 'Kathmandu', country: '尼泊尔', grp: 'asia', py: 'jiademandu niboer np' },
    { tz: 'Asia/Kolkata', zh: '新德里 / 孟买', en: 'New Delhi / Mumbai', country: '印度', grp: 'asia', py: 'xindeli mengmai yindu in bangalore bengaluru chennai 班加罗尔 加尔各答' },
    { tz: 'Asia/Colombo', zh: '科伦坡', en: 'Colombo', country: '斯里兰卡', grp: 'asia', py: 'kelunpo sililanka lk' },
    { tz: 'Asia/Karachi', zh: '卡拉奇', en: 'Karachi', country: '巴基斯坦', grp: 'asia', py: 'kalaqi bajisitan pk islamabad lahore 伊斯兰堡 拉合尔' },
    { tz: 'Asia/Almaty', zh: '阿拉木图', en: 'Almaty', country: '哈萨克斯坦', grp: 'asia', py: 'alamutu hasakesitan kz astana 阿斯塔纳' },
    { tz: 'Asia/Tashkent', zh: '塔什干', en: 'Tashkent', country: '乌兹别克斯坦', grp: 'asia', py: 'tashigan wuzibieke uz' },
    { tz: 'Asia/Ulaanbaatar', zh: '乌兰巴托', en: 'Ulaanbaatar', country: '蒙古', grp: 'asia', py: 'wulanbatuo menggu mn' },
    // 欧洲
    { tz: 'Europe/London', zh: '伦敦', en: 'London', country: '英国', grp: 'hot eu', py: 'lundun yingguo uk gb manchester edinburgh cambridge oxford 曼彻斯特 爱丁堡 剑桥 牛津' },
    { tz: 'Europe/Paris', zh: '巴黎', en: 'Paris', country: '法国', grp: 'hot eu', py: 'bali faguo fr lyon marseille nice 里昂 马赛 尼斯' },
    { tz: 'Europe/Berlin', zh: '柏林', en: 'Berlin', country: '德国', grp: 'hot eu', py: 'bolin deguo de frankfurt munich hamburg cologne 法兰克福 慕尼黑 汉堡 科隆 斯图加特' },
    { tz: 'Europe/Zurich', zh: '苏黎世', en: 'Zurich', country: '瑞士', grp: 'eu', py: 'sulishi ruishi ch geneva bern 日内瓦 伯尔尼' },
    { tz: 'Europe/Amsterdam', zh: '阿姆斯特丹', en: 'Amsterdam', country: '荷兰', grp: 'eu', py: 'amusitedan helan nl rotterdam 鹿特丹 海牙' },
    { tz: 'Europe/Brussels', zh: '布鲁塞尔', en: 'Brussels', country: '比利时', grp: 'eu', py: 'bulusaier bilishi be antwerp 安特卫普' },
    { tz: 'Europe/Vienna', zh: '维也纳', en: 'Vienna', country: '奥地利', grp: 'eu', py: 'weiyena aodili at' },
    { tz: 'Europe/Prague', zh: '布拉格', en: 'Prague', country: '捷克', grp: 'eu', py: 'bulage jieke cz' },
    { tz: 'Europe/Budapest', zh: '布达佩斯', en: 'Budapest', country: '匈牙利', grp: 'eu', py: 'budapeisi xiongyali hu' },
    { tz: 'Europe/Rome', zh: '罗马', en: 'Rome', country: '意大利', grp: 'eu', py: 'luoma yidali it milan venice florence 米兰 威尼斯 佛罗伦萨' },
    { tz: 'Europe/Madrid', zh: '马德里', en: 'Madrid', country: '西班牙', grp: 'eu', py: 'madeli xibanya es barcelona valencia 巴塞罗那 瓦伦西亚' },
    { tz: 'Europe/Lisbon', zh: '里斯本', en: 'Lisbon', country: '葡萄牙', grp: 'eu', py: 'lisiben putaoya pt porto 波尔图' },
    { tz: 'Europe/Dublin', zh: '都柏林', en: 'Dublin', country: '爱尔兰', grp: 'eu', py: 'dubolin aierlan ie' },
    { tz: 'Europe/Copenhagen', zh: '哥本哈根', en: 'Copenhagen', country: '丹麦', grp: 'eu', py: 'gebenhagen danmai dk' },
    { tz: 'Europe/Oslo', zh: '奥斯陆', en: 'Oslo', country: '挪威', grp: 'eu', py: 'aosilu nuowei no' },
    { tz: 'Europe/Stockholm', zh: '斯德哥尔摩', en: 'Stockholm', country: '瑞典', grp: 'eu', py: 'sidegeermo ruidian se' },
    { tz: 'Europe/Helsinki', zh: '赫尔辛基', en: 'Helsinki', country: '芬兰', grp: 'eu', py: 'heerxinji fenlan fi' },
    { tz: 'Europe/Warsaw', zh: '华沙', en: 'Warsaw', country: '波兰', grp: 'eu', py: 'huasha bolan pl krakow 克拉科夫' },
    { tz: 'Europe/Athens', zh: '雅典', en: 'Athens', country: '希腊', grp: 'eu', py: 'yadian xila gr' },
    { tz: 'Europe/Bucharest', zh: '布加勒斯特', en: 'Bucharest', country: '罗马尼亚', grp: 'eu', py: 'bujialesite luomaniya ro' },
    { tz: 'Europe/Kyiv', zh: '基辅', en: 'Kyiv', country: '乌克兰', grp: 'eu', py: 'jifu wukelan ua kiev' },
    { tz: 'Europe/Moscow', zh: '莫斯科', en: 'Moscow', country: '俄罗斯', grp: 'eu', py: 'mosike eluosi ru saint petersburg 圣彼得堡' },
    { tz: 'Europe/Istanbul', zh: '伊斯坦布尔', en: 'Istanbul', country: '土耳其', grp: 'eu', py: 'yisitanbuer tuerqi tr ankara 安卡拉' },
    { tz: 'Atlantic/Reykjavik', zh: '雷克雅未克', en: 'Reykjavik', country: '冰岛', grp: 'eu', py: 'leikeyaweike bingdao is' },
    // 美洲
    { tz: 'America/New_York', zh: '纽约', en: 'New York', country: '美国', grp: 'hot am', py: 'niuyue meiguo us nyc washington boston miami atlanta philadelphia detroit 华盛顿 波士顿 迈阿密 亚特兰大 费城 底特律' },
    { tz: 'America/Los_Angeles', zh: '洛杉矶', en: 'Los Angeles', country: '美国', grp: 'hot am', py: 'luoshanji meiguo us la san francisco seattle san jose san diego las vegas silicon valley 旧金山 三藩市 硅谷 西雅图 圣何塞 圣迭戈 拉斯维加斯' },
    { tz: 'America/Chicago', zh: '芝加哥', en: 'Chicago', country: '美国', grp: 'am', py: 'zhijiage meiguo us houston dallas austin 休斯顿 达拉斯 奥斯汀' },
    { tz: 'America/Denver', zh: '丹佛', en: 'Denver', country: '美国', grp: 'am', py: 'danfo meiguo us salt lake city 盐湖城' },
    { tz: 'America/Phoenix', zh: '菲尼克斯', en: 'Phoenix', country: '美国', grp: 'am', py: 'feinikesi fenghuangcheng meiguo us 凤凰城 亚利桑那' },
    { tz: 'America/Toronto', zh: '多伦多', en: 'Toronto', country: '加拿大', grp: 'hot am', py: 'duolunduo jianada ca montreal ottawa 蒙特利尔 渥太华' },
    { tz: 'America/Vancouver', zh: '温哥华', en: 'Vancouver', country: '加拿大', grp: 'am', py: 'wengehua jianada ca' },
    { tz: 'America/Edmonton', zh: '卡尔加里', en: 'Calgary / Edmonton', country: '加拿大', grp: 'am', py: 'kaerjiali aidemengdun jianada ca 埃德蒙顿' },
    { tz: 'America/Mexico_City', zh: '墨西哥城', en: 'Mexico City', country: '墨西哥', grp: 'am', py: 'moxige mx' },
    { tz: 'America/Bogota', zh: '波哥大', en: 'Bogota', country: '哥伦比亚', grp: 'am', py: 'bogeda gelunbiya co' },
    { tz: 'America/Lima', zh: '利马', en: 'Lima', country: '秘鲁', grp: 'am', py: 'lima bilu pe' },
    { tz: 'America/Santiago', zh: '圣地亚哥', en: 'Santiago', country: '智利', grp: 'am', py: 'shengdiyage zhili cl' },
    { tz: 'America/Sao_Paulo', zh: '圣保罗', en: 'Sao Paulo', country: '巴西', grp: 'am', py: 'shengbaoluo baxi br rio 里约热内卢' },
    { tz: 'America/Argentina/Buenos_Aires', zh: '布宜诺斯艾利斯', en: 'Buenos Aires', country: '阿根廷', grp: 'am', py: 'buyinuosiailisi agenting ar' },
    { tz: 'Pacific/Honolulu', zh: '火奴鲁鲁', en: 'Honolulu', country: '美国夏威夷', grp: 'am', py: 'huonululu xiaweiyi hawaii 檀香山' },
    { tz: 'America/Anchorage', zh: '安克雷奇', en: 'Anchorage', country: '美国阿拉斯加', grp: 'am', py: 'ankeleiqi alasijia' },
    // 大洋洲 / 中东 / 非洲
    { tz: 'Australia/Sydney', zh: '悉尼', en: 'Sydney', country: '澳大利亚', grp: 'hot other', py: 'xini aodaliya au canberra 堪培拉' },
    { tz: 'Australia/Melbourne', zh: '墨尔本', en: 'Melbourne', country: '澳大利亚', grp: 'other', py: 'moerben aodaliya au' },
    { tz: 'Australia/Brisbane', zh: '布里斯班', en: 'Brisbane', country: '澳大利亚', grp: 'other', py: 'bulisiban aodaliya au gold coast 黄金海岸' },
    { tz: 'Australia/Perth', zh: '珀斯', en: 'Perth', country: '澳大利亚', grp: 'other', py: 'posi aodaliya au' },
    { tz: 'Pacific/Auckland', zh: '奥克兰', en: 'Auckland', country: '新西兰', grp: 'other', py: 'aokelan xinxilan nz wellington 惠灵顿' },
    { tz: 'Asia/Jerusalem', zh: '耶路撒冷 / 特拉维夫', en: 'Jerusalem / Tel Aviv / Haifa', country: '以色列', grp: 'hot other', py: 'yelusaleng telaweifu haifa yiselie il 海法 特拉维夫 以色列' },
    { tz: 'Asia/Dubai', zh: '迪拜', en: 'Dubai', country: '阿联酋', grp: 'hot other', py: 'dibai alianqiu ae abu dhabi 阿布扎比' },
    { tz: 'Asia/Qatar', zh: '多哈', en: 'Doha', country: '卡塔尔', grp: 'other', py: 'duoha kataer qa' },
    { tz: 'Asia/Riyadh', zh: '利雅得', en: 'Riyadh', country: '沙特阿拉伯', grp: 'other', py: 'liyade shate sa jeddah mecca 吉达 麦加' },
    { tz: 'Asia/Tehran', zh: '德黑兰', en: 'Tehran', country: '伊朗', grp: 'other', py: 'deheilan yilang ir' },
    { tz: 'Africa/Cairo', zh: '开罗', en: 'Cairo', country: '埃及', grp: 'other', py: 'kailuo aiji eg' },
    { tz: 'Africa/Johannesburg', zh: '约翰内斯堡', en: 'Johannesburg', country: '南非', grp: 'other', py: 'yuehanneisibao nanfei za cape town 开普敦' },
    { tz: 'Africa/Nairobi', zh: '内罗毕', en: 'Nairobi', country: '肯尼亚', grp: 'other', py: 'neiluobi kenniya ke' },
    { tz: 'Africa/Lagos', zh: '拉各斯', en: 'Lagos', country: '尼日利亚', grp: 'other', py: 'lagesi niriliya ng' },
    { tz: 'Africa/Casablanca', zh: '卡萨布兰卡', en: 'Casablanca', country: '摩洛哥', grp: 'other', py: 'kasabulanka moluoge ma' },
  ];
  const WC_MAP = new Map(WC_CITIES.map(c => [c.tz, c]));
  const WC_ALL_IANA = (() => {
    try { return typeof Intl.supportedValuesOf === 'function' ? Intl.supportedValuesOf('timeZone') : []; } catch (e) { return []; }
  })();
  const WC_LOCAL_TZ = (() => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch (e) { return ''; } })();
  const wcFmtCache = new Map();
  const wcDstCache = new Map();
  const _WC_NO_DST_ZONES = new Set(['Africa/Casablanca', 'Africa/El_Aaiun']);
  const WC_WEEK = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
  let wcKbLearned = false;

  function wcCityMeta(tz) {
    const m = WC_MAP.get(tz);
    if (m) return m;
    const tail = String(tz || '').split('/').pop().replace(/_/g, ' ');
    return { tz, zh: tail || tz, en: tail || tz, country: String(tz || '').split('/')[0] || '', grp: 'other', py: tail.toLowerCase() };
  }

  function wcGetFmt(tz) {
    let f = wcFmtCache.get(tz);
    if (f) {
      wcFmtCache.delete(tz);
      wcFmtCache.set(tz, f);
    } else {
      f = new Intl.DateTimeFormat('en-US', {
        timeZone: tz,
        year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', second: '2-digit',
        weekday: 'short', hourCycle: 'h23',
      });
      if (wcFmtCache.size >= 96) wcFmtCache.delete(wcFmtCache.keys().next().value);
      wcFmtCache.set(tz, f);
    }
    return f;
  }

  function wcParts(date, tz) {
    try {
      const parts = wcGetFmt(tz).formatToParts(date);
      const o = {};
      for (const p of parts) if (p.type !== 'literal') o[p.type] = p.value;
      const y = +o.year, mo = +o.month, d = +o.day, h = +o.hour % 24, mi = +o.minute, s = +o.second;
      const asUtc = Date.UTC(y, mo - 1, d, h, mi, s);
      const offsetMin = Math.round((asUtc - date.getTime()) / 60000);
      const wdIdx = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 }[o.weekday] ?? new Date(Date.UTC(y, mo - 1, d)).getUTCDay();
      return { y, mo, d, h, mi, offsetMin, wdIdx, dayNum: Math.floor(Date.UTC(y, mo - 1, d) / 86400000) };
    } catch (e) {
      return null;
    }
  }

  function wcIsDst(date, tz, curOff) {
    if (_WC_NO_DST_ZONES.has(tz)) return false;
    try {
      const y = date.getUTCFullYear();
      const key = `${y}|${tz}`;
      let span = wcDstCache.get(key);
      if (!span) {
        const jan = wcParts(new Date(Date.UTC(y, 0, 1, 12, 0, 0)), tz);
        const jul = wcParts(new Date(Date.UTC(y, 6, 1, 12, 0, 0)), tz);
        const dstOff = (jan && jul && jan.offsetMin !== jul.offsetMin) ? Math.max(jan.offsetMin, jul.offsetMin) : null;
        span = { dstOff };
        if (wcDstCache.size >= 128) wcDstCache.delete(wcDstCache.keys().next().value);
        wcDstCache.set(key, span);
      }
      return span.dstOff !== null && curOff === span.dstOff;
    } catch (e) {
      return false;
    }
  }

  function wcFmtHours(mins) {
    const abs = Math.abs(mins);
    const h = Math.floor(abs / 60), m = abs % 60;
    if (!h) return `${m} 分钟`;
    if (!m) return `${h} 小时`;
    if (m === 30) return `${h}.5 小时`;
    return `${h} 小时 ${m} 分`;
  }

  function wcFmtUtc(offMin) {
    const sign = offMin >= 0 ? '+' : '-';
    const abs = Math.abs(offMin);
    const h = Math.floor(abs / 60), m = abs % 60;
    return m ? `UTC${sign}${h}:${String(m).padStart(2, '0')}` : `UTC${sign}${h}`;
  }

  function wcCompute(date, tz, hour12, localDayNum, localOffMin, needDst = true) {
    const p = wcParts(date, tz);
    if (!p) return null;
    let hh = p.h, ampm = '';
    if (hour12) {
      ampm = p.h < 12 ? '上午' : '下午';
      hh = p.h % 12 || 12;
    }
    const hm = `${String(hh).padStart(2, '0')}:${String(p.mi).padStart(2, '0')}`;
    const dDiff = p.dayNum - localDayNum;
    const relMap = { '-2': '前天', '-1': '昨天', '0': '今天', '1': '明天', '2': '后天' };
    const rel = relMap[String(dDiff)];
    const dateStr = rel ? `${rel} · ${p.mo}月${p.d}日 ${WC_WEEK[p.wdIdx]}` : `${p.mo}月${p.d}日 ${WC_WEEK[p.wdIdx]}`;
    const diffMin = p.offsetMin - localOffMin;
    const isLocal = tz === WC_LOCAL_TZ;
    const diffStr = isLocal
      ? '本地时间'
      : (diffMin === 0 ? '与本地同区' : (diffMin > 0 ? `快 ${wcFmtHours(diffMin)}` : `慢 ${wcFmtHours(diffMin)}`));
    const phase = (p.h >= 7 && p.h <= 17) ? 'day' : ((p.h >= 5 && p.h < 7) || (p.h >= 18 && p.h <= 19) ? 'twi' : 'night');
    const dst = needDst ? wcIsDst(date, tz, p.offsetMin) : false;
    return { hm, ampm, dateStr, diffStr, utcStr: wcFmtUtc(p.offsetMin), dst, phase, isLocal };
  }

  function wcTargetDate() {
    return new Date(Date.now() + stTool.wcOffsetMin * 60000);
  }

  function wcScrubStatusText() {
    if (!stTool.wcOffsetMin) return '实时同步中 · 拖动滑块预览全球对应时间';
    const sign = stTool.wcOffsetMin > 0 ? '+' : '-';
    const abs = Math.abs(stTool.wcOffsetMin);
    const h = Math.floor(abs / 60), m = abs % 60;
    const span = h && m ? `${h} 小时 ${m} 分` : (h ? `${h} 小时` : `${m} 分钟`);
    return `预览模式 · 较当前 ${sign}${span}`;
  }

  async function ensureWorldClock() {
    if (stTool.wcLoaded) return;
    if (!wcLoading) {
      const seq0 = wcSaveSeq;
      wcLoading = apiGetCached('/api/home/worldclock')
        .then(j => {
          if (seq0 === wcSaveSeq && j && Array.isArray(j.cities)) {
            stTool.wcCities = j.cities.slice();
            stTool.wcHour12 = !!j.hour12;
            stTool.wcLoaded = true;
          }
          wcLoading = null;
        })
        .catch(() => { wcLoading = null; });
    }
    return wcLoading;
  }

  async function postWorldClock(payload) {
    const seq = ++wcSaveSeq;
    try {
      const r = await api('/api/home/worldclock', payload);
      tlGetEtags.delete('/api/home/worldclock');
      if (seq !== wcSaveSeq) return null;
      if (r && Array.isArray(r.cities)) {
        stTool.wcCities = r.cities.slice();
        stTool.wcHour12 = !!r.hour12;
        if (!stTool.wcCities.length) stTool.wcManage = false;
        stTool.wcLoaded = true;
      }
      return r;
    } catch (e) {
      if (seq === wcSaveSeq) toast((e && e.message) || '保存世界时钟失败');
      return null;
    }
  }

  function stopWcTimer() {
    if (stTool.wcTimer) { clearTimeout(stTool.wcTimer); stTool.wcTimer = 0; }
  }

  function startWcTimer() {
    stopWcTimer();
    const now = new Date();
    const delay = 60000 - now.getSeconds() * 1000 - now.getMilliseconds() + 30;
    stTool.wcTimer = setTimeout(() => {
      stTool.wcTimer = 0;
      if (tlOpen() && $('toolPage').dataset.tool === 'worldclock') {
        updateWcTimes();
        startWcTimer();
      }
    }, delay);
  }

  function wcLocalRef(nowReal, refTarget) {
    const localDayNum = Math.floor(Date.UTC(nowReal.getFullYear(), nowReal.getMonth(), nowReal.getDate()) / 86400000);
    const localOffMin = -(refTarget || nowReal).getTimezoneOffset();
    return { localDayNum, localOffMin };
  }

  function updateWcTimes() {
    const nowReal = new Date();
    const target = wcTargetDate();
    const { localDayNum, localOffMin } = wcLocalRef(nowReal, target);
    const stat = $('wcScrubStat');
    if (stat) {
      stat.textContent = wcScrubStatusText();
      stat.classList.toggle('preview', stTool.wcOffsetMin !== 0);
    }
    const rst = $('wcNowBtn');
    if (rst) rst.classList.toggle('wc-on', stTool.wcOffsetMin !== 0);
    const sld = $('wcSlider');
    if (sld && +sld.value !== stTool.wcOffsetMin) sld.value = String(stTool.wcOffsetMin);
    document.querySelectorAll('#wcGrid [data-wctz]').forEach(card => {
      const info = wcCompute(target, card.dataset.wctz, stTool.wcHour12, localDayNum, localOffMin, true);
      if (!info) return;
      card.classList.toggle('is-night', info.phase === 'night');
      const ico = card.querySelector('.wc-ico');
      if (ico) {
        ico.className = `wc-ico ${info.phase}`;
        ico.innerHTML = info.phase === 'day' ? ICO_SUN : (info.phase === 'twi' ? ICO_TWI : ICO_MOON);
      }
      const dstEl = card.querySelector('.wc-dst');
      if (dstEl) dstEl.style.display = info.dst ? '' : 'none';
      const tm = card.querySelector('.wc-time');
      if (tm) tm.innerHTML = `${esc(info.hm)}${info.ampm ? `<span class="wc-ampm">${esc(info.ampm)}</span>` : ''}`;
      const utc = card.querySelector('.wc-utc');
      if (utc) utc.textContent = info.utcStr;
      const dt = card.querySelector('.wc-date');
      if (dt) dt.textContent = info.dateStr;
      const df = card.querySelector('.wc-diff');
      if (df) df.textContent = info.diffStr;
    });
    const pickRef = wcLocalRef(nowReal, nowReal);
    document.querySelectorAll('#wcPickGrid [data-wcpick]').forEach(btn => {
      const tz = btn.dataset.wcpick;
      const info = wcCompute(nowReal, tz, stTool.wcHour12, pickRef.localDayNum, pickRef.localOffMin, false);
      if (!info) return;
      const sub = btn.querySelector('.wc-pick-l span');
      if (sub) sub.textContent = `${wcCityMeta(tz).country} · ${info.utcStr}`;
      const b = btn.querySelector('.wc-pick-r b');
      if (b) b.textContent = info.ampm ? `${info.ampm} ${info.hm}` : info.hm;
    });
  }

  function wcLearnCityWords() {
    if (wcKbLearned) return;
    wcKbLearned = true;
    const words = [];
    for (const c of WC_CITIES) {
      for (const part of String(c.zh || '').split('/')) {
        const w = part.trim();
        if (w && w.length >= 2) words.push(w);
      }
      const country = String(c.country || '').trim();
      if (country && country.length >= 2) words.push(country);
    }
    kbLearnWords(words);
  }

  function wcSyncActivePage() {
    return tlOpen() && $('toolPage').dataset.tool === 'worldclock';
  }

  function renderWcPane(opt) {
    const pane = $('tlWcPane');
    if (!pane) return;
    const nowReal = new Date();
    const target = wcTargetDate();
    const { localDayNum, localOffMin } = wcLocalRef(nowReal, target);

    const topBar = `
      <div class="tl-subbar wc-bar" id="wcTopBar">
        <div class="wc-bar-l">
          <button type="button" class="tl-subpill${stTool.wcView === 'clocks' ? ' wc-on' : ''}" data-wcv="clocks">我的时钟 (${stTool.wcCities.length})</button>
          <button type="button" class="tl-subpill${stTool.wcView === 'add' ? ' wc-on' : ''}" data-wcv="add">+ 添加城市</button>
        </div>
        <div class="wc-bar-r">
          <span class="tl-seg wc-seg" role="group" aria-label="小时制">
            <button type="button" class="tl-seg-b${!stTool.wcHour12 ? ' on' : ''}" data-wch12="0">24h</button>
            <button type="button" class="tl-seg-b${stTool.wcHour12 ? ' on' : ''}" data-wch12="1">12h</button>
          </span>
          ${stTool.wcView === 'clocks' ? `<button type="button" class="tl-tag${stTool.wcManage ? ' wc-on' : ''}" id="wcManageBtn">${stTool.wcManage ? '完成排序' : '排序管理'}</button>` : ''}
        </div>
      </div>`;

    if (stTool.wcView === 'add') {
      wcLearnCityWords();
      let wcComp = '';
      const cats = [
        ['hot', '热门城市'],
        ['all', `全部 ${WC_CITIES.length}`],
        ['asia', '亚洲'],
        ['eu', '欧洲'],
        ['am', '美洲'],
        ['other', '大洋洲 / 中东非洲'],
      ];
      const q = stTool.wcQuery.trim().toLowerCase();
      const buildPickHtml = () => {
        const pickNow = new Date();
        const pickRef = wcLocalRef(pickNow, pickNow);
        const qNow = (stTool.wcQuery + wcComp).trim().toLowerCase();
        const addedSet = new Set(stTool.wcCities);
        const list = WC_CITIES.filter(c => {
          if (qNow) return c.zh.toLowerCase().includes(qNow) || c.en.toLowerCase().includes(qNow) || c.country.toLowerCase().includes(qNow) || c.py.toLowerCase().includes(qNow) || c.tz.toLowerCase().includes(qNow);
          return stTool.wcAddGrp === 'all' || c.grp.includes(stTool.wcAddGrp);
        });
        if (qNow && list.length < 18 && WC_ALL_IANA.length) {
          const seenTz = new Set(list.map(c => c.tz));
          for (const tz of WC_ALL_IANA) {
            if (seenTz.has(tz) || !tz.includes('/')) continue;
            if (tz.toLowerCase().replace(/_/g, ' ').includes(qNow) || tz.toLowerCase().includes(qNow)) {
              seenTz.add(tz);
              list.push(wcCityMeta(tz));
              if (list.length >= 24) break;
            }
          }
        }
        return list.length ? `<div class="wc-pick-grid" id="wcPickGrid">${list.map(c => {
          const added = addedSet.has(c.tz);
          const info = wcCompute(pickNow, c.tz, stTool.wcHour12, pickRef.localDayNum, pickRef.localOffMin, false);
          const tDisp = info ? (info.ampm ? `${info.ampm} ${info.hm}` : info.hm) : '--:--';
          return `<button type="button" class="wc-pick-item${added ? ' added' : ''}" data-wcpick="${esc(c.tz)}">
            <div class="wc-pick-l"><b>${esc(c.zh)}</b><span>${esc(c.country)} · ${esc(info ? info.utcStr : c.tz)}</span></div>
            <div class="wc-pick-r"><b class="num">${esc(tDisp)}</b><em>${added ? '已添加' : '+ 添加'}</em></div>
          </button>`;
        }).join('')}</div>` : '<div class="tl-empty">没有匹配的城市，可试输入国家名或英文时区名</div>';
      };
      paint(pane, topBar + `
        <section class="tl-card wc-add-card">
          <div class="wc-add-top">
            <input type="text" class="wc-search" id="wcSearchInp" maxlength="32" data-kb-lang="zh" enterkeyhint="search" autocomplete="off" spellcheck="false" value="${esc(stTool.wcQuery)}" placeholder="输入城市、国家或拼音，如 海法 / 旧金山 / London / niuyue…">
            <button type="button" class="tl-tag" id="wcSearchClr" style="display:${q ? 'inline-flex' : 'none'}">清空</button>
            <button type="button" class="tl-tag" id="wcResetBtn">恢复默认 6 城</button>
          </div>
          <div class="wc-cat-bar" id="wcCatBar">
            ${cats.map(([id, lbl]) => `<button type="button" class="tl-tag${!q && stTool.wcAddGrp === id ? ' wc-on' : ''}" data-wcg="${id}">${esc(lbl)}</button>`).join('')}
          </div>
          <div class="tl-scroll" id="wcPickWrap" data-sk="wc-add">${buildPickHtml()}</div>
        </section>`, opt);

      bindWcTopBar();
      const refreshPick = () => {
        const wrap = $('wcPickWrap');
        if (wrap) wrap.innerHTML = buildPickHtml();
        const hasQ = !!(stTool.wcQuery + wcComp).trim();
        const clr = $('wcSearchClr');
        if (clr) clr.style.display = hasQ ? 'inline-flex' : 'none';
        const cb = $('wcCatBar');
        if (cb) {
          cb.querySelectorAll('[data-wcg]').forEach(b => b.classList.toggle('wc-on', !hasQ && stTool.wcAddGrp === b.dataset.wcg));
        }
      };
      const inp = $('wcSearchInp');
      const blurSearch = () => { if (inp && document.activeElement === inp) inp.blur(); };
      if (inp) {
        inp.addEventListener('input', () => {
          wcComp = '';
          stTool.wcQuery = inp.value;
          refreshPick();
        });
        inp.addEventListener('tskb-compose', e => {
          wcComp = String((e && e.detail && e.detail.text) || '');
          refreshPick();
        });
        inp.addEventListener('blur', () => {
          if (wcComp) {
            wcComp = '';
            refreshPick();
          }
        });
      }
      if ($('wcSearchClr')) bindFastPress($('wcSearchClr'), () => {
        wcComp = '';
        stTool.wcQuery = '';
        if (inp) inp.value = '';
        refreshPick();
      });
      if ($('wcResetBtn')) bindFastPress($('wcResetBtn'), async () => {
        blurSearch();
        const r = await postWorldClock({ action: 'reset' });
        if (r && wcSyncActivePage()) { toast('已恢复默认 6 个城市'); renderWcPane({ keep: true }); }
      });
      fastTap($('wcCatBar'), '[data-wcg]', el => {
        blurSearch();
        wcComp = '';
        stTool.wcQuery = '';
        stTool.wcAddGrp = el.dataset.wcg;
        if (inp) inp.value = '';
        refreshPick();
      });
      if ($('wcPickWrap')) $('wcPickWrap').addEventListener('click', async e => {
        const btn = e.target.closest('[data-wcpick]');
        if (!btn) return;
        const tz = btn.dataset.wcpick;
        const exists = stTool.wcCities.includes(tz);
        if (!exists && stTool.wcCities.length >= 16) { toast('最多添加 16 个城市'); return; }
        const r = await postWorldClock({ action: exists ? 'remove' : 'add', tz });
        if (!r || !wcSyncActivePage()) return;
        toast(exists ? `已移除 ${wcCityMeta(tz).zh}` : `已添加 ${wcCityMeta(tz).zh}`);
        if (stTool.wcView === 'clocks') {
          renderWcPane({ keep: true });
          return;
        }
        refreshPick();
        const tabBtn = document.querySelector('#wcTopBar [data-wcv="clocks"]');
        if (tabBtn) tabBtn.textContent = `我的时钟 (${stTool.wcCities.length})`;
      });
      return;
    }

    const total = stTool.wcCities.length;
    if (!total && stTool.wcManage) stTool.wcManage = false;
    const cardsHtml = total
      ? `<div class="wc-grid${total <= 4 ? ' few' : ''}" id="wcGrid">${stTool.wcCities.map((tz, i) => {
          const meta = wcCityMeta(tz);
          const info = wcCompute(target, tz, stTool.wcHour12, localDayNum, localOffMin, true);
          if (!info) return '';
          const ico = info.phase === 'day' ? ICO_SUN : (info.phase === 'twi' ? ICO_TWI : ICO_MOON);
          const acts = stTool.wcManage ? `
            <div class="wc-acts">
              <button type="button" class="wc-act-b" data-wcmv="${esc(tz)}" data-wcdir="-1"${i === 0 ? ' disabled' : ''}>← 前移</button>
              <button type="button" class="wc-act-b" data-wcmv="${esc(tz)}" data-wcdir="1"${i === total - 1 ? ' disabled' : ''}>后移 →</button>
              <button type="button" class="wc-act-b del" data-wcdel="${esc(tz)}">删除</button>
            </div>` : '';
          return `<article class="wc-card${info.isLocal ? ' is-local' : ''}${info.phase === 'night' ? ' is-night' : ''}" data-wctz="${esc(tz)}">
            <div class="wc-hd">
              <span class="wc-ico ${info.phase}">${ico}</span>
              <div class="wc-city-wrap"><b class="wc-city">${esc(meta.zh)}</b><span class="wc-country">${esc(meta.country)}</span></div>
              <span class="wc-dst"${info.dst ? '' : ' style="display:none"'}>夏令时</span>
            </div>
            <div class="wc-time-row">
              <div class="wc-time num">${esc(info.hm)}${info.ampm ? `<span class="wc-ampm">${esc(info.ampm)}</span>` : ''}</div>
              <span class="wc-utc num">${esc(info.utcStr)}</span>
            </div>
            <div class="wc-ft"><span class="wc-date">${esc(info.dateStr)}</span><span class="wc-diff">${esc(info.diffStr)}</span></div>
            ${acts}
          </article>`;
        }).join('')}</div>`
      : `<div class="tl-empty">还没有添加城市<div class="tl-hrow"><button type="button" class="tl-retry" id="wcEmptyAdd">去添加城市</button><button type="button" class="tl-tag" id="wcEmptyReset">恢复默认 6 城</button></div></div>`;

    paint(pane, topBar + `
      <div class="wc-main">
        <div class="tl-scroll wc-grid-wrap" data-sk="wc-main">${cardsHtml}</div>
        <section class="tl-card wc-scrub-card" aria-label="跨时区时间换算滑块">
          <div class="wc-scrub-hd">
            <span class="wc-scrub-stat${stTool.wcOffsetMin ? ' preview' : ''}" id="wcScrubStat">${esc(wcScrubStatusText())}</span>
            <div class="wc-scrub-btns" id="wcScrubBtns">
              <button type="button" class="tl-tag num" data-wcstep="-60">-1h</button>
              <button type="button" class="tl-tag num" data-wcstep="60">+1h</button>
              <button type="button" class="tl-tag${stTool.wcOffsetMin ? ' wc-on' : ''}" id="wcNowBtn">回到现在</button>
            </div>
          </div>
          <div class="wc-range-row">
            <span class="wc-range-lbl num">-12h</span>
            <input type="range" class="wc-slider" id="wcSlider" min="-720" max="720" step="15" value="${stTool.wcOffsetMin}" aria-label="拖动预览全球对应时间">
            <span class="wc-range-lbl num">+12h</span>
          </div>
        </section>
      </div>`, opt);

    bindWcTopBar();
    const sld = $('wcSlider');
    if (sld) sld.addEventListener('input', () => {
      stTool.wcOffsetMin = +sld.value || 0;
      updateWcTimes();
    });
    if ($('wcNowBtn')) bindFastPress($('wcNowBtn'), () => {
      if (stTool.wcOffsetMin === 0) return;
      stTool.wcOffsetMin = 0;
      updateWcTimes();
    });
    fastTap($('wcScrubBtns'), '[data-wcstep]', el => {
      const next = Math.max(-720, Math.min(720, stTool.wcOffsetMin + (+el.dataset.wcstep || 0)));
      stTool.wcOffsetMin = next;
      updateWcTimes();
    });
    if ($('wcEmptyAdd')) bindFastPress($('wcEmptyAdd'), () => { stTool.wcView = 'add'; renderWcPane(); });
    if ($('wcEmptyReset')) bindFastPress($('wcEmptyReset'), async () => {
      const r = await postWorldClock({ action: 'reset' });
      if (r && wcSyncActivePage()) renderWcPane();
    });
    if ($('wcGrid')) $('wcGrid').addEventListener('click', async e => {
      const del = e.target.closest('[data-wcdel]');
      if (del) {
        const tz = del.dataset.wcdel;
        const r = await postWorldClock({ action: 'remove', tz });
        if (r && wcSyncActivePage()) { toast(`已移除 ${wcCityMeta(tz).zh}`); renderWcPane({ keep: true }); }
        return;
      }
      const mv = e.target.closest('[data-wcmv]');
      if (mv && !mv.disabled) {
        const r = await postWorldClock({ action: 'move', tz: mv.dataset.wcmv, dir: +mv.dataset.wcdir });
        if (r && wcSyncActivePage()) renderWcPane({ keep: true });
      }
    });
  }

  function bindWcTopBar() {
    fastTap($('wcTopBar'), '[data-wcv]', el => {
      if (stTool.wcView === el.dataset.wcv) return;
      const actEl = document.activeElement;
      if ($('tlWcPane') && $('tlWcPane').contains(actEl) && typeof actEl.blur === 'function') actEl.blur();
      stTool.wcView = el.dataset.wcv;
      if (stTool.wcView === 'add') stTool.wcManage = false;
      renderWcPane();
    });
    fastTap($('wcTopBar'), '[data-wch12]', async el => {
      const next = el.dataset.wch12 === '1';
      if (stTool.wcHour12 === next) return;
      const prev = stTool.wcHour12;
      stTool.wcHour12 = next;
      const syncH12Ui = () => {
        document.querySelectorAll('#wcTopBar [data-wch12]').forEach(b => b.classList.toggle('on', (b.dataset.wch12 === '1') === stTool.wcHour12));
        updateWcTimes();
      };
      syncH12Ui();
      const seqSent = wcSaveSeq + 1;
      const r = await postWorldClock({ action: 'set_hour12', hour12: next });
      if (!r && wcSyncActivePage() && wcSaveSeq === seqSent) {
        stTool.wcHour12 = prev;
        syncH12Ui();
      }
    });
    if ($('wcManageBtn')) bindFastPress($('wcManageBtn'), () => {
      stTool.wcManage = !stTool.wcManage;
      renderWcPane({ keep: true });
    });
  }

  window.resetWorldClockPreview = () => {
    stTool.wcOffsetMin = 0;
  };

  window.cancelStudyIme = () => {
    if (dcIme && dcIme.py) { setDictPy(''); return true; }
    return false;
  };
  window.stopStudyAudio = stopDictAudio;
  window.stopStudyTools = () => {
    if (dcIme && dcIme.py) setDictPy('');
    stopDictAudio(true);
    stopFxTimer();
    stopWcTimer();
  };
  window.resumeStudyTools = () => {
    if (!tlOpen()) return;
    const tool = $('toolPage').dataset.tool;
    if (tool === 'worldclock') {
      startWcTimer();
      updateWcTimes();
      const seq0 = wcSaveSeq;
      const prevSig = JSON.stringify([stTool.wcHour12, stTool.wcCities]);
      apiGetCached('/api/home/worldclock').then(j => {
        if (seq0 !== wcSaveSeq || !j || !Array.isArray(j.cities)) return;
        stTool.wcCities = j.cities.slice();
        stTool.wcHour12 = !!j.hour12;
        stTool.wcLoaded = true;
        if (wcSyncActivePage() && JSON.stringify([stTool.wcHour12, stTool.wcCities]) !== prevSig) {
          if (stTool.wcView === 'add' && $('wcSearchInp') && document.activeElement === $('wcSearchInp')) {
            const tabBtn = document.querySelector('#wcTopBar [data-wcv="clocks"]');
            if (tabBtn) tabBtn.textContent = `我的时钟 (${stTool.wcCities.length})`;
          } else {
            renderWcPane({ keep: true });
          }
        }
      }).catch(() => {});
      return;
    }
    if (tool === 'sched') {
      const seq0 = schedSaveSeq;
      apiGetCached('/api/home/schedules').then(j => {
        if (seq0 !== schedSaveSeq) return;
        if (j && Array.isArray(j.kids)) {
          stTool.schedData = { version: j.version || 2, kids: JSON.parse(JSON.stringify(j.kids)) };
          window.__tsSchedKids = j.kids.map(k => k.name).filter(Boolean);
          if (tlOpen() && $('toolPage').dataset.tool === 'sched') renderSchedPane({ keep: true });
        }
      }).catch(() => {});
      return;
    }
    if (tool !== 'fx') return;
    startFxTimer();
    const ageSec = stTool.fxMeta.updated_at ? (Date.now() / 1000 - stTool.fxMeta.updated_at) : 999999;
    if (!stTool.fxRates || ageSec >= 12 * 3600) loadFxRates(false);
  };

  // 供语音指令直达词典查词、48音标、生词本或双孩课表
  window.lookupStudyWord = async q => {
    const word = String(q || '').trim();
    if (!word) return;
    if (word === '__kid1__' || word === '__kid2__') {
      stTool.scKid = word === '__kid2__' ? 'kid2' : 'kid1';
      stTool.scEdit = false;
      await ensureSchedules();
      renderSchedPane();
      return;
    }
    if (word === '__vocab__' || word === '__verbs__' || word === '__ipa__') {
      stTool.dictTab = word === '__vocab__' ? 'vocab' : (word === '__verbs__' ? 'verbs' : 'ipa');
      await ensureData();
      if (word === '__vocab__') await ensureVocab();
      else ensureVocab().then(() => syncVocabUi());
      renderDictPane();
      return;
    }
    stTool.dictTab = 'lookup';
    stTool.q = word;
    stTool.typos = [];
    stTool.onlineSugs = [];
    await ensureData();
    ensureVocab().then(() => syncVocabUi());
    renderDictPane();
    selectDictWord(word, false);
  };

  window.renderStudyTools = async tab => {
    bindPressFx();
    if (tab !== 'fx') stopFxTimer();
    if (tab !== 'worldclock') stopWcTimer();
    if (tab !== 'dict') stopDictAudio();
    if (tab === 'worldclock') {
      const firstInit = !stTool.wcLoaded;
      const prevSig = JSON.stringify([stTool.wcHour12, stTool.wcCities]);
      renderWcPane();
      startWcTimer();
      await ensureWorldClock();
      if (wcSyncActivePage()) {
        const nextSig = JSON.stringify([stTool.wcHour12, stTool.wcCities]);
        if (firstInit || nextSig !== prevSig) {
          if (stTool.wcView === 'add' && $('wcSearchInp') && document.activeElement === $('wcSearchInp')) {
            const tabBtn = document.querySelector('#wcTopBar [data-wcv="clocks"]');
            if (tabBtn) tabBtn.textContent = `我的时钟 (${stTool.wcCities.length})`;
          } else {
            renderWcPane({ keep: true });
          }
        }
      }
      return;
    }
    if (tab === 'fx') {
      renderFxPane();
      startFxTimer();
      loadFxRates(false);
      return;
    }
    if (tab === 'sched') {
      await ensureSchedules();
      const pane = $('tlSchedPane');
      if (!stTool.schedData) {
        if (pane) {
          pane.innerHTML = '<div class="tl-empty">课表读取失败<button type="button" class="tl-retry" id="tlSchedRetry">再试一次</button></div>';
          const b = $('tlSchedRetry');
          if (b) b.addEventListener('click', () => window.renderStudyTools('sched'));
        }
        return;
      }
      renderSchedPane();
      return;
    }
    await ensureData();
    if (!DATA) {
      const pane = $('tlDictPane');
      if (pane) {
        pane.innerHTML = '<div class="tl-empty">学习资料没读出来<button type="button" class="tl-retry" id="tlRetry">再试一次</button></div>';
        const b = $('tlRetry');
        if (b) b.addEventListener('click', () => window.renderStudyTools(tab));
      }
      return;
    }
    if (tab === 'dict') {
      renderDictPane();
      if (!stTool.vocabLoaded) ensureVocab().then(() => { if (tlOpen() && $('toolPage').dataset.tool === 'dict') { if (stTool.dictTab === 'vocab') renderDictPane({ keep: true }); else syncVocabUi(); } });
    }
  };
})();
