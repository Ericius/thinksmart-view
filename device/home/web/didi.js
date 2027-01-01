(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const fields = ['start', 'end'];
  const selected = {}, inputs = {start:{}, end:{}};
  const chosen = new Set();
  let cfg, session, active, busy, quote, closed = false, requestId = 0;
  let expiry, qrExpiry, warning, pendingVoice;
  function tellParent(ts, on) {
    if (parent !== window) parent.postMessage({ts, on}, location.origin);
  }
  function message(text = '') {
    clearTimeout(warning);
    $('error').textContent = text;
    $('error').hidden = !text;
    if (text) warning = setTimeout(() => message(), 4800);
  }
  function clearCode() {
    $('qr').width = 0;
    $('qr').height = 0;
  }
  function cancel() {
    requestId++;
    busy?.abort();
    busy = null;
    $('status').textContent = '';
    message();
  }
  function endSession() {
    if (closed) return;
    closed = true;
    cancel();
    clearTimeout(expiry);
    clearTimeout(qrExpiry);
    clearCode();
    $('panels').hidden = true;
    // Keep cleanup in the desktop's context when WebKit destroys this frame immediately.
    if (session) {
      const host = parent;
      const opts = options({action:'close', session}, {keepalive:true});
      try { host.fetch('/api/home/didi', opts).catch(() => {}); } catch (_) {}
    }
    session = cfg = null;
  }
  function exit() {
    endSession();
    if (parent === window) location.replace('/');
    else tellParent('closeMarket');
  }
  function options(payload, extra = {}) {
    return {method:'POST', headers:{'Content-Type':'application/json','X-TS-Didi':'1'},
      cache:'no-store', body:JSON.stringify(payload), ...extra};
  }
  async function run(action, data, status, done) {
    if (busy || closed) return;
    const id = ++requestId, ctrl = busy = new AbortController();
    const timeout = setTimeout(() => ctrl.abort(), 14500);
    $('status').textContent = status;
    message();
    try {
      const r = await fetch('/api/home/didi', options({session, action, ...data}, {signal:ctrl.signal}));
      if (id !== requestId) return;
      if (r.status === 403) return exit();
      const result = await r.json();
      if (id !== requestId) return;
      if (!result.ok) {
        if (!cfg) $('guide').hidden = false;
        return message(result.error || '请重新打开打车页');
      }
      busy = null;
      done(result);
    } catch (_) {
      if (id !== requestId) return;
      if (!cfg) $('guide').hidden = false;
      message('暂时无法连接，请稍后重试');
    } finally {
      clearTimeout(timeout);
      if (id === requestId) {
        busy = null;
        $('status').textContent = '';
      }
    }
  }
  function invalidate() {
    quote = null;
    chosen.clear();
    clearCode();
    clearTimeout(qrExpiry);
  }
  function render(stage) {
    for (const name of ['search','fare','qr']) $(name+'Pane').hidden = stage !== name;
    for (const k of fields) {
      const p = selected[k], el = $(k);
      el.setAttribute('aria-pressed', String(stage === 'search' && k === active));
      el.querySelector('strong').textContent = p?.name || (k === 'start' ? '从哪里出发？' : '想去哪里？');
      el.querySelector('small').textContent = p ? [p.city,p.address].filter(Boolean).join(' · ') : '';
    }
    $('estimate').disabled = !(selected.start && selected.end);
    $('note').textContent = stage === 'search' ? '请核对具体地点，建议选择附近的门或出入口。' : '预估价格仅供参考，费用以滴滴 App 为准。';
    $('edit').scrollTop = 0;
  }
  function add(parentId, title, fn, sub = '', tag = 'small') {
    const b = document.createElement('button');
    const t = document.createElement('span');
    t.textContent = title;
    b.appendChild(t);
    if (sub) {
      const el = document.createElement(tag);
      el.textContent = sub;
      b.appendChild(el);
    }
    b.onclick = fn;
    $(parentId).appendChild(b);
    return b;
  }
  function resultHint(text) {
    const p = document.createElement('p');
    p.textContent = text;
    $('results').replaceChildren(p);
  }
  function edit(k, auto = false) {
    cancel();
    invalidate();
    active = k;
    $('title').textContent = k === 'start' ? '选择上车点' : '选择目的地';
    $('city').value = inputs[k].city || cfg.city;
    $('query').value = inputs[k].query || '';
    $('places').replaceChildren();
    cfg.places.forEach(p => add('places', p.label, () => {
      if (busy) return;
      $('city').value = p.city;
      $('query').value = p.address;
      search();
    }));
    resultHint('输入地址或地点名称，搜索后点选匹配的结果。');
    render('search');
    if (auto && $('query').value && !selected[k]) search();
  }
  function search() {
    const city = $('city').value.trim(), query = $('query').value.trim();
    if (busy) return;
    if (!city || !query) return message('请填写城市和要搜索的地点');
    document.activeElement?.blur();
    selected[active] = null;
    inputs[active] = {city, query};
    render('search');
    $('results').replaceChildren();
    run('search', {city,query}, '正在查找地点…', ({points}) => {
      if (!points.length) return resultHint('没找到匹配的地点，换个关键词或城市试试。');
      for (const p of points) add('results', p.name, () => {
        selected[active] = p;
        const other = active === 'start' ? 'end' : 'start';
        if (!selected[other]) return edit(other, true);
        render('search');
        resultHint('已选择' + (active === 'start' ? '上车点' : '目的地') + '，核对后点击「查看预估车费」。');
      }, [p.city,p.address].filter(Boolean).join(' · '));
    });
  }
  function estimate() {
    if (busy || !selected.start || !selected.end) return;
    invalidate();
    render('fare');
    $('fares').replaceChildren();
    $('generate').disabled = true;
    run('estimate', {start:selected.start.id, end:selected.end.id}, '正在估价…', result => {
      quote = result.quote;
      result.fares.forEach((p,i) => {
        const b = add('fares', p.name, () => {
          if (busy) return;
          if (chosen.has(i)) chosen.delete(i); else chosen.add(i);
          b.setAttribute('aria-pressed',String(chosen.has(i)));
        }, p.price, 'strong');
        b.setAttribute('aria-pressed','false');
      });
      if (!result.fares.length) $('fares').textContent = '暂时没有车型报价，可以扫码到滴滴 App 查看。';
      $('generate').disabled = false;
      qrExpiry = setTimeout(() => {
        cancel();
        invalidate();
        render('fare');
        $('fares').textContent = '本次估价已过期，请重新估价。';
        $('generate').disabled = true;
      }, 120000);
    });
  }
  function drawCode(link) {
    const code = window.qrcode(0,'M');
    code.addData(link);
    code.make();
    const n = code.getModuleCount(), scale = 6, canvas = $('qr');
    canvas.width = canvas.height = (n + 8) * scale;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#fff';
    ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.fillStyle = '#000';
    for (let y=0; y<n; y++) for (let x=0; x<n; x++) {
      if (code.isDark(y,x)) ctx.fillRect((x+4)*scale,(y+4)*scale,scale,scale);
    }
  }
  function voice() {
    if (!cfg?.configured || !pendingVoice) return;
    const [a, b] = pendingVoice.split('|');
    pendingVoice = '';
    if (!b) return;
    for (const k of fields) {
      const target = k === 'start' ? a : b;
      const place = cfg.places.find(p => p.label === target);
      inputs[k] = {city:place?.city || cfg.city, query:place?.address || target};
    }
    edit(a ? 'start' : 'end', true);
  }
  function open() {
    run('open', {}, '正在读取设置…', data => {
      cfg = data;
      session = cfg.session;
      clearTimeout(expiry);
      expiry = setTimeout(exit, 295000);
      $('guide').hidden = cfg.configured;
      $('panels').hidden = !cfg.configured;
      if (cfg.configured) {
        edit('start');
        voice();
      }
    });
  }
  for (const k of fields) $(k).onclick = () => edit(k);
  for (const k of ['city', 'query']) {
    $(k).onkeydown = e => { if (e.key === 'Enter' && !e.isComposing) search(); };
    $(k).oninput = () => {
      cancel();
      $('results').replaceChildren();
      inputs[active] = {city:$('city').value, query:$('query').value};
      if (selected[active]) { selected[active] = null; render('search'); }
    };
  }
  $('swap').onclick = () => {
    [selected.start,selected.end] = [selected.end,selected.start];
    [inputs.start,inputs.end] = [inputs.end,inputs.start];
    edit(selected.start ? 'end' : 'start');
  };
  $('exit').onclick = exit;
  $('search').onclick = search;
  $('estimate').onclick = estimate;
  $('change').onclick = () => { clearCode(); render('fare'); };
  $('retry').onclick = open;
  $('generate').onclick = () => {
    if (!quote) return;
    run('link', {quote,products:[...chosen]}, '正在生成打车码…', ({link}) => {
      try { drawCode(link); render('qr'); }
      catch (_) { clearCode(); message('无法显示二维码，请在手机上叫车'); }
    });
  };
  window.addEventListener('message', e => {
    if (e.source !== parent || e.origin !== location.origin || e.data?.ts !== 'marketVisible') return;
    if (!e.data.on) return exit();
    if (typeof e.data.query === 'string' && e.data.query) {
      pendingVoice = e.data.query;
      voice();
    }
  });
  window.addEventListener('pagehide', endSession);
  window.addEventListener('keydown', e => { if (e.key === 'Escape') exit(); });
  for (const ev of ['pointerdown','pointerup','pointercancel']) {
    window.addEventListener(ev, () => tellParent('touch',ev === 'pointerdown'), {passive:true});
  }
  try {
    const root = parent.document.documentElement;
    if (root.matches('[data-theme="light"],.ts-light')) document.documentElement.dataset.theme = 'light';
  } catch (_) {}
  open();
})();
