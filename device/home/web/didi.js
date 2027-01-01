(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const fields = ['start', 'end'];
  const selected = {}, inputs = {start:{}, end:{}};
  const chosen = new Set();
  let cfg, session, active, busy, quote, closed = false, requestId = 0;
  let expiry, ticker, arm, warning, pendingVoice, review, code, deadline, lastCheck, check;
  let edited = false, armed = false, seenAll = false;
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
    clearTimeout(arm);
    armed = seenAll = false;
    $('generate').disabled = true;
    check?.abort();
    check = review = code = null;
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
    invalidate();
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
  async function run(action, data, status, done, fail) {
    if (busy || closed) return;
    const id = ++requestId, ctrl = busy = new AbortController();
    const timeout = setTimeout(() => ctrl.abort(), 14500);
    $('status').textContent = status;
    message();
    try {
      const r = await fetch('/api/home/didi', options({session, action, seq:id, ...data}, {signal:ctrl.signal}));
      if (id !== requestId) return;
      if (r.status === 403) return exit();
      const result = await r.json();
      if (id !== requestId) return;
      if (result.expired) return exit();
      if (!r.ok || !result.ok) {
        fail?.();
        if (!cfg) $('guide').hidden = false;
        return message(result.error || '请重新打开打车页');
      }
      busy = null;
      done(result);
    } catch (_) {
      if (id !== requestId) return;
      if (!cfg) $('guide').hidden = false;
      fail?.();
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
    clearInterval(ticker);
    quote = null;
    chosen.clear();
    $('review').disabled = true;
    $('summary').replaceChildren();
    clearCode();
  }
  function discard(action = 'reset') {
    const notify = busy || quote;
    cancel();
    if (notify && session) {
      fetch('/api/home/didi', options({session, action, seq:requestId})).catch(() => {});
    }
    if (action === 'reset') invalidate();
    else clearCode();
  }
  function render(stage) {
    for (const name of ['search','fare','review','qr']) $(name+'Pane').hidden = stage !== name;
    for (const k of fields) {
      const p = selected[k], el = $(k);
      el.setAttribute('aria-pressed', String(stage === 'search' && k === active));
      el.querySelector('strong').textContent = p?.name || (inputs[k].query ? inputs[k].query + '（待选）' : '') || (k === 'start' ? '从哪里出发？' : '想去哪里？');
      el.querySelector('small').textContent = p ? [p.city,p.address].filter(Boolean).join(' · ') : '';
    }
    $('estimate').disabled = !(selected.start && selected.end);
    $('estimate').textContent = stage === 'search' ? '查看预估车费' : '重新估价';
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
  function edit(k) {
    discard();
    active = k;
    $('title').textContent = k === 'start' ? '选择上车点' : '选择目的地';
    $('city').value = inputs[k].city ?? cfg.city;
    $('query').value = inputs[k].query || '';
    $('places').replaceChildren();
    cfg.places.forEach(p => {
      const b = add('places', p.label, () => {
        if (busy) return;
        $('city').value = p.city;
        $('query').value = p.label;
        inputs[k] = {city:p.city, query:p.label, place:p.id};
        search();
      });
      b.setAttribute('aria-pressed', String(inputs[k].place === p.id));
    });
    resultHint(inputs[k].place ? '已填入常用地点，点「搜索」查找具体位置。'
      : inputs[k].query ? '核对城市和地点后点「搜索」，再选择具体位置。' : '输入地点后搜索，或点选上方的常用地点。');
    render('search');
  }
  function search() {
    const city = $('city').value.trim(), query = $('query').value.trim();
    if (busy || closed) return;
    if (!city || !query) return message('请填写城市和要搜索的地点');
    edited = true;
    document.activeElement?.blur();
    const item = inputs[active], other = active === 'start' ? 'end' : 'start';
    const place = item.city === city && item.query === query ? item.place : null;
    selected[active] = null;
    inputs[active] = {city, query, place};
    for (const [i,b] of Array.from($('places').children).entries()) {
      b.setAttribute('aria-pressed', String(cfg.places[i].id === place));
    }
    render('search');
    $('results').replaceChildren();
    const args = place ? {place} : {city,query};
    args.keep = selected[other]?.id || '';
    run('search', args, '正在查找地点…', ({points}) => {
      if (!points.length) return resultHint('没找到匹配的地点，换个关键词或城市试试。');
      for (const p of points) add('results', p.name, () => {
        selected[active] = p;
        if (!selected[other]) return edit(other);
        render('search');
        resultHint('核对两个地点后，点击「查看预估车费」。');
      }, [p.city,p.address].filter(Boolean).join(' · '));
    });
  }
  function expire(text) {
    discard();
    render('fare');
    $('fares').textContent = text || '本次估价已过期，请重新估价。';
  }
  // The countdown can only shorten. Revalidate a visible code locally, never poll DiDi.
  // Sleep may pause the monotonic clock. Wall clock corrections must not extend a code.
  let offset = Date.now() - performance.now();
  function now() {
    const mono = performance.now();
    offset = Math.max(offset, Date.now() - mono);
    return offset + mono;
  }
  function limit(ttl) {
    if (!Number.isSafeInteger(ttl) || ttl < 1 || ttl > 120000) return false;
    deadline = Math.min(deadline, now() + ttl);
    return deadline > now();
  }
  async function tick() {
    const remaining = deadline - now();
    if (!(remaining > 0)) return expire();
    if (!code) return;
    $('countdown').textContent = '本屏将在 ' + Math.ceil(remaining/1000) + ' 秒后隐藏打车码';
    if (check || now() - lastCheck < 4000) return;
    const ctrl = check = new AbortController();
    lastCheck = now();
    const timer = setTimeout(() => ctrl.abort(), 3000);
    try {
      const res = await fetch('/api/home/didi', options({action:'status',session,quote,code}, {signal:ctrl.signal}));
      if (check !== ctrl) return;
      if (res.status === 403 || res.status === 409) return exit();
      const data = await res.json();
      if (check === ctrl && (!res.ok || !data.ok || !limit(data.ttl))) expire();
    } catch (_) {
      if (check === ctrl) expire('无法确认打车码有效，请重新估价。');
    } finally {
      clearTimeout(timer);
      if (check === ctrl) check = null;
    }
  }
  function route() {
    return {start:selected.start.id, end:selected.end.id};
  }
  function estimate() {
    if (busy || !selected.start || !selected.end) return;
    invalidate();
    render('fare');
    $('fares').replaceChildren();
    run('estimate', route(), '正在估价…', result => {
      deadline = Infinity;
      if (!limit(result.ttl) || !result.fares.length) return expire();
      quote = result.quote;
      result.fares.forEach((p,i) => {
        const b = add('fares', p.name, () => {
          if (busy || !quote) return;
          if (chosen.has(i)) chosen.delete(i); else chosen.add(i);
          b.setAttribute('aria-pressed',String(chosen.has(i)));
          $('review').disabled = !chosen.size;
        }, p.price, 'strong');
        b.setAttribute('aria-pressed','false');
      });
      ticker = setInterval(tick, 500);
    }, () => { $('fares').textContent = '未取得可核对的报价，请重新估价。'; });
  }
  function line(parent, tag, text) {
    const node = document.createElement(tag);
    node.textContent = text;
    parent.appendChild(node);
  }
  function readyToGenerate() {
    if (!review || $('reviewPane').hidden) return;
    const list = $('summary');
    if (list.scrollHeight - list.clientHeight <= list.scrollTop + 2) seenAll = true;
    $('reviewHint').textContent = seenAll ? '尚未下单' : '向上滑动，核对全部内容';
    $('generate').disabled = !armed || !seenAll || busy || now() >= deadline;
  }
  $('summary').addEventListener('scroll', readyToGenerate, {passive:true});
  window.addEventListener('resize', readyToGenerate);
  function confirmRoute() {
    if (busy || !quote || !chosen.size) return;
    if (now() >= deadline) return expire();
    run('review', {...route(),quote,products:[...chosen]}, '正在核对…', data => {
      if (!limit(data.ttl)) return expire();
      review = data.review;
      const summary = $('summary');
      summary.replaceChildren();
      data.stops.forEach((p,i) => {
        const row = document.createElement('article');
        line(row,'label',i ? '目的地' : '上车点');
        line(row,'strong',p.name);
        line(row,'p',[p.city,p.address].filter(Boolean).join(' · '));
        summary.appendChild(row);
      });
      for (const f of data.fares) {
        const row = document.createElement('div');
        line(row,'span',f.name);
        line(row,'b',f.price);
        summary.appendChild(row);
      }
      render('review');
      summary.scrollTop = 0;
      readyToGenerate();
      // A double tap on "review" must never activate the new button underneath.
      arm = setTimeout(() => {
        if (review === data.review) {
          armed = true;
          readyToGenerate();
        }
      }, 550);
    }, () => expire('请重新估价并核对行程。'));
  }
  function back() {
    discard('back');
    render('fare');
  }
  function generate() {
    if (busy || !quote || !review || !armed || !seenAll || $('generate').disabled) return;
    if (now() >= deadline) return expire();
    armed = false;
    $('generate').disabled = true;
    run('link', {quote,review}, '正在生成打车码…', data => {
      if (!limit(data.ttl)) return expire();
      try {
        drawCode(data.link);
        code = data.code;
        lastCheck = now();
        render('qr');
        tick();
      } catch (_) {
        back();
        message('无法显示二维码，请在手机上叫车');
      }
    }, back);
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
    if (edited || !cfg?.configured || !pendingVoice || closed) return;
    const parts = pendingVoice.split('|');
    pendingVoice = '';
    if (parts.length !== 2 || !parts[1] || parts.some(s => s.length > 72)) return;
    edited = true;
    const alias = s => s.normalize('NFKC').replace(/\s/g,'').toLowerCase();
    for (const [i,k] of fields.entries()) {
      const target = parts[i];
      const p = cfg.places.find(p => alias(p.label) === alias(target));
      inputs[k] = {city:p?.city || cfg.city, query:p?.label || target, place:p?.id};
    }
    edit(parts[0] ? 'start' : 'end');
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
  for (const k of fields) $(k).onclick = () => { edited = true; edit(k); };
  for (const k of ['city', 'query']) {
    $(k).onkeydown = e => { if (e.key === 'Enter' && !e.isComposing) search(); };
    $(k).oninput = () => {
      edited = true;
      discard();
      for (const b of $('places').children) b.setAttribute('aria-pressed','false');
      $('results').replaceChildren();
      inputs[active] = {city:$('city').value, query:$('query').value};
      selected[active] = null;
      render('search');
    };
  }
  $('swap').onclick = () => {
    edited = true;
    [selected.start,selected.end] = [selected.end,selected.start];
    [inputs.start,inputs.end] = [inputs.end,inputs.start];
    edit(selected.start ? 'end' : 'start');
  };
  $('exit').onclick = exit;
  $('search').onclick = search;
  $('estimate').onclick = estimate;
  $('change').onclick = $('back').onclick = back;
  $('retry').onclick = open;
  $('review').onclick = confirmRoute;
  $('generate').onclick = generate;
  document.addEventListener('visibilitychange', () => { if (document.hidden && !closed) exit(); });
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
