/* Shared HA page. Only the local readiness endpoint is used while the page is closed. */
(() => {
  if (window.__tsHaPanel) return;
  const $ha = sel => page.querySelector(sel);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[c]);
  const line = d => '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '"/></svg>';
  const icons = {
    back: line('M15 5l-7 7 7 7'),
    next: line('M9 5l7 7-7 7'),
    up: line('M5 15l7-7 7 7'),
    down: line('M5 9l7 7 7-7'),
    edit: line('M13 6l5 5M4 20l5-1L21 7a2 2 0 0 0 0-3l-1-1a2 2 0 0 0-3 0L5 15zM13 20h8'),
    star: line('M12 2l3 6.2 6.8 1-4.9 4.8 1.1 6.9-6-3.3-6 3.3 1.1-6.9L2.2 9.2l6.8-1z'),
    refresh: line('M20 4v6h-6M4 20v-6h6M4 10a8 8 0 0 1 14-3l2 3M4 14l2 3a8 8 0 0 0 14-3'),
    add: line('M5 12h14M12 5v14'),
    minus: line('M5 12h14'),
    run: line('M8 5l11 7-11 7z'),
    light: line('M9 18h6M10 21h4M9 15c0-2-3-3-3-7a6 6 0 0 1 12 0c0 4-3 5-3 7z'),
    switch: line('M12 3v9m-5-6a8 8 0 1 0 10 0'),
    fan: line('M14 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0M12 10c0-5 3-9 6-7 3 3-2 7-6 7M14 12c5 0 9 3 7 6-3 3-7-2-7-6M12 14c0 5-3 9-6 7-3-3 2-7 6-7M10 12c-5 0-9-3-7-6 3-3 7 2 7 6'),
    climate: line('M4 4h16a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2M5 14v-3h14v3M17 7h1M8 17l-1 3m5-3v4m4-4 1 3'),
    cover: line('M2 4h20M4 4v16l6-2V4m10 0v16l-6-2V4M7 4v8m10-8v8'),
    media: line('M2 4h20v14H2zM9 21h6M10 8l5 3-5 3z'),
    scene: line('M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5zM19 2v6m-3-3h6'),
    vacuum: line('M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M5 15a8 8 0 0 0 14 0M14 9a2 2 0 1 1-4 0 2 2 0 0 1 4 0'),
    humidifier: line('M12 2C9 6 5 10 5 15a7 7 0 1 0 14 0c0-5-4-9-7-13M9 15a3 3 0 0 0 3 3'),
    temperature: line('M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0M12 9v8M18 5h2M18 9h2'),
    sensor: line('M2 12h5l3-8 4 16 3-8h5'),
  };

  const page = document.createElement('section');
  page.id = 'haPage';
  page.setAttribute('role', 'dialog');
  page.setAttribute('aria-modal', 'true');
  page.setAttribute('aria-labelledby', 'haTitle');
  page.hidden = true;
  page.innerHTML = `
    <header class="ha-header">
      <button id="haBack" aria-label="返回桌面">${icons.back}</button>
      <div class="ha-name"><h1 id="haTitle">智能家居</h1><div id="haConnection" role="status"></div></div>
      <div id="haSummary"></div>
      <div id="haTools">
        <div id="haPages" hidden>
          <button aria-label="上一页">${icons.back}</button><span></span>
          <button aria-label="下一页">${icons.next}</button>
        </div>
        <button id="haEdit" hidden>${icons.edit}<span>编辑常用</span></button>
        <button id="haSave" hidden>完成</button>
        <button id="haRefresh" aria-label="刷新设备状态">${icons.refresh}</button>
      </div>
    </header>
    <div id="haScenes" role="group" aria-label="快捷场景" hidden></div>
    <nav id="haFilters" aria-label="设备分类" hidden><div id="haTabs"></div><div id="haKinds"></div></nav>
    <div id="haBody"><div id="haGrid"></div><p id="haEmpty" role="status"></p></div>
    <div id="haNotice" role="status" hidden></div>
    <div id="haConfirm" role="alertdialog" aria-modal="true" aria-labelledby="haQuestion" hidden>
      <div><h2 id="haQuestion"></h2><p></p>
        <button id="haCancel">取消</button><button id="haAccept">确认执行</button>
      </div>
    </div>`;
  document.body.appendChild(page);
  const back = $ha('#haBack'), connection = $ha('#haConnection');
  const filters = $ha('#haFilters'), tabs = $ha('#haTabs'), kinds = $ha('#haKinds'), summary = $ha('#haSummary'), grid = $ha('#haGrid'), empty = $ha('#haEmpty');
  const body = $ha('#haBody'), notice = $ha('#haNotice'), refresh = $ha('#haRefresh');
  const edit = $ha('#haEdit'), save = $ha('#haSave'), scenes = $ha('#haScenes');
  const pages = $ha('#haPages'), prompt = $ha('#haConfirm');
  const busy = new Map();
  const favoritesKey = 'ts.ha.pins.v1', limit = 6;
  let integrated = false, stamp = '';
  let enabled = false, ready = false, online = false, cached = false, lastError = '';
  let rows = [], filter = '常用', trigger = null, epoch = 0, revision = 0;
  let polling = 0, messageTimer = 0, messageAt = 0, activeRead = null, refreshPending = false;
  let offset = 0, draft = null, pending = null, followUp = 0, followUpAt = 0, held = null, release = 0;
  let pins = null, configRev = '', pinWrite = null;
  const opened = () => !page.hidden;
  const available = () => enabled && ready;
  const awake = () => !document.hidden && !document.body.classList.contains('paused');
  const M = window.tsHaModel;
  const updates=M.followChanges({
    active:()=>awake()&&opened()&&available(),
    busy:()=>!!(activeRead||busy.size||scrub.active()||draft||pinWrite),
    request:async (watch,signal)=>{
      const r=await fetch('/api/home/ha/status?watch='+watch,{cache:'no-store',signal});
      if (!r.ok) throw new Error();
      return r.json();
    },
    refresh:()=>read(false,true),
  });
  const momentary = e => ['scene', 'script', 'button'].includes(e.domain);
  const {isOn,needsConfirm,roomNames,fanSpeeds} = M;
  const steps = ['warmer','cooler','less','more'];
  const entity = id => rows.find(e => e.entity_id === id);
  // Quick taps and sliders: shown at once, sent as one request when the finger rests.
  const wish = M.wishes({
    redraw:()=>render(),
    send:(id,data,leaving)=>{
      const e=entity(id);
      if (!e||!available()||!online||e.missing||e.unavailable) return false;
      if (leaving) return post({entity_id:id,...data},{keepalive:true}).then(()=>true,()=>false);
      return !opened()||!awake()?false:busy.has(id)?null:run(e,data);
    },
  });
  const devices = () => cards.pack(rows.map(wish.show),true);
  function loadPins() {
    try {
      const data = JSON.parse(localStorage.getItem(favoritesKey));
      if (Array.isArray(data)) pins = [...new Set(data.filter(id => typeof id === 'string'))].slice(0, limit);
    } catch (_) { /* The panel still works without persistent storage. */ }
  }
  const favorites=list=>M.favorites(list,pins,limit);
  // A value that can wait for the running request stays usable, a second switch command does not.
  const locked = (e,op) => !online || e.missing || e.unavailable || !e.controllable ||
    (busy.has(e.entity_id) && !(op==='stop' && busy.get(e.entity_id).stoppable) && !steps.includes(op) && !wish.knows(op));
  function message(text) {
    clearTimeout(messageTimer);
    messageAt = performance.now();
    notice.textContent = text;
    notice.hidden = false;
    messageTimer = setTimeout(() => { notice.hidden = true; }, 2400);
  }
  function shortcut(e) {
    const style = M.sceneArt(e.name);
    return `<button class="ha-scene" data-unit="${esc(e.entity_id)}" data-command="main" data-art="${style}"
       aria-label="执行${esc(e.name)}场景" ${locked(e) ? 'disabled' : ''}>${cards.art[style]||''}<span>${esc(e.name)}</span></button>`;
  }
  function order(list) {
    const sorted = [...draft.map(id=>list.find(x=>x.entity_id===id)).filter(Boolean), ...list.filter(e => !draft.includes(e.entity_id))];
    return sorted.map(e => {
      const name = esc(e.name), i = draft.indexOf(e.entity_id);
      const hint=[e.area,e.members?.length>1?e.members.length+' 项功能':''].filter(Boolean).join(' · ');
      const op = (key, text, icon, disabled) => `<button data-order="${key}" aria-label="${text}${name}" ${disabled ? 'disabled' : ''}>${icons[icon]}</button>`;
      return `<div class="ha-row" data-unit="${esc(e.entity_id)}"><b>${i < 0 ? '' : i+1}</b><strong>${name}${hint?'<small>'+esc(hint)+'</small>':''}</strong>${i < 0
        ? op('add','加入常用','add',draft.length >= limit)
        : op('up','前移','up',i===0) + op('down','后移','down',i===draft.length-1) + op('remove','移出常用','minus',false)}</div>`;
    }).join('');
  }
  function fill(el, html) {
    // A meter can update several times during a tap. Do not recreate unrelated
    // cards or their input nodes. A reorder or explicit reset gets a full pass.
    const slots=Array.isArray(html), prev=el._html;
    const patch=slots && Array.isArray(prev) && prev.length===html.length && el.children.length===html.length;
    // The card under a pressed finger waits, otherwise the tap would hit nothing.
    if (patch) html=html.map((markup,i)=>el.children[i]===held?prev[i]:markup);
    if (prev===html || (patch && html.every((markup,i)=>markup===prev[i]))) return;
    const ae = document.activeElement;
    const id = el.contains(ae) && ae.closest('[data-unit]')?.dataset.unit;
    const pos = body.scrollTop, left = el.scrollLeft;
    if (patch) {
      html.forEach((markup,i)=>{ if (markup!==prev[i]) el.children[i].outerHTML=markup; });
    } else el.innerHTML=slots?html.join(''):html;
    el._html = html;
    body.scrollTop = pos;
    el.scrollLeft = left;
    if (id && !ae.isConnected) {
      const btn = [...el.querySelectorAll('button:enabled,input:enabled')].find(
        node => node.closest('[data-unit]')?.dataset.unit === id &&
          node.dataset.command === ae.dataset.command && node.dataset.order === ae.dataset.order &&
          node.dataset.fx===ae.dataset.fx && node.dataset.fxPreset===ae.dataset.fxPreset && node.dataset.fv===ae.dataset.fv &&
          node.dataset.hc===ae.dataset.hc && node.dataset.sensor===ae.dataset.sensor && node.dataset.view===ae.dataset.view);
      btn?.focus({preventScroll:true});
    }
  }
  const cards = window.makeHaCards({page,esc,line,icons,locked,fill,online:()=>online,
    slow:id=>!!busy.get(id)?.slow, waiting:id=>busy.has(id)||wish.pending(id),
    ask:(id,key,value,wait)=>{const e=entity(id);if (e&&!locked(e,key)&&!pending&&!draft) wish.ask(e,key,value,wait);}});
  const redrawGrid = () => {grid._html=null;render();};
  const scrub = window.tsHaScrub(grid,{
    paint:el=>{
      const card=el.closest('.hc'), out=card.querySelector('output');
      el.parentElement.style.setProperty('--level',el.value+'%');
      if (out) out.innerHTML=el.value+'<i>%</i>';
    },
    commit:el=>{
      const e=entity(el.closest('[data-unit]').dataset.unit);
      if (e&&!locked(e,'brightness')) wish.ask(e,'brightness',Number(el.value),0);
      redrawGrid();
    },
    cancel:redrawGrid,
  });
  function render() {
    if (!opened()) return;
    wish.settle(rows);
    const list = devices(), single = list.length === 1;
    const quick = rows.filter(e => e.domain === 'scene');
    const fav = favorites(list);
    if (draft) draft = list.length < 2 ? null : draft.filter(id => list.some(e => e.entity_id === id));
    if (pending) {
      const target=entity(pending.id);
      if (!target || locked(target) || JSON.stringify(M.confirmState(target))!==JSON.stringify(pending.state)) {
        dismiss();
        message('设备状态已变化，请重新确认');
      }
    }
    connection.classList.toggle('online', online);
    connection.classList.toggle('bad', !online && !draft && !activeRead);
    connection.textContent = draft ? (!draft.length ? '至少选择 1 项' : `已选 ${draft.length} / ${limit}${draft.length<limit?'':'，移出一项后可再添加'}`) :
      online ? '已连接' : cached ? '离线缓存' : activeRead ? '连接中' : '未连接';
    $ha('#haTitle').textContent = draft ? '编辑常用' : '智能家居';
    refresh.hidden = !!draft;
    save.hidden = !draft;
    save.disabled = !draft?.length || !!pinWrite;
    back.disabled = !!pinWrite;
    back.setAttribute('aria-label',draft ? '取消编辑' : '返回桌面');
    fill(back, draft ? icons.back + '<span>取消</span>' : icons.back);
    page.classList.toggle('editing', !!draft);
    scenes.hidden = !!draft || !quick.length;
    scenes.dataset.n = quick.length > 4 ? 'many' : quick.length;
    if (!scenes.hidden) fill(scenes,quick.map(shortcut).join(''));
    filters.hidden = !!draft || list.length < 2;
    const groups = new Map([['常用',fav], ['全部',list]]);
    const locationOf=roomNames(list);
    for (const e of list) {
      const place=locationOf(e);
      if (!place) continue;
      const key = 'room:' + place;
      if (!groups.has(key)) groups.set(key,[]);
      groups.get(key).push(e);
    }
    groups.set('已开启',list.filter(M.isRunning));
    cards.classify(groups,list,filter);
    if (single || !groups.has(filter)) filter = '常用';
    if (!filters.hidden) {
      const bar=cards.filters(groups,filter);
      fill(tabs,bar.tabs);
      fill(kinds,bar.kinds);
    }
    edit.hidden = !!draft || list.length < 2 || filter !== '常用';
    const chip=(key,text,look)=>{
      const n=groups.get(key)?.length;
      return n||filter===key?`<button data-filter="${key}" class="${look}" aria-pressed="${filter===key}">${text}<b>${n||0}</b></button>`:'';
    };
    fill(summary,draft||single?'':chip('需关注','需关注','bad')+chip('已开启','开着',''));
    const items = groups.get(filter);
    const count = Math.ceil(items.length / limit);
    offset = Math.max(0, Math.min(count-1, offset));
    pages.hidden = !!draft || count <= 1;
    pages.firstElementChild.disabled = !offset;
    pages.lastElementChild.disabled = offset+1 >= count;
    pages.querySelector('span').textContent = `${offset+1} / ${count}`;
    const visible = items.slice(offset*limit, offset*limit+limit);
    const solo=single || visible.length===1 && !quick.length;
    page.classList.toggle('solo',solo && !draft);
    if (draft) delete grid.dataset.n; else grid.dataset.n=visible.length;
    if (!scrub.active()) fill(grid,draft ? order(list) : visible.map(cards.draw));
    cards.refresh(list);
    empty.hidden = !!draft || items.length > 0 || quick.length > 0 && !list.length;
    empty.textContent = rows.length ? (filter==='需关注'?'目前没有需要关注的设备':filter.startsWith('find:')?'暂无符合此条件的设备':'目前没有开启的设备') : activeRead ? '正在读取设备状态…' : (lastError || '暂时无法连接，请稍后刷新');
    body.hidden = !list.length && quick.length > 0;
    page.classList.toggle('only-scenes',body.hidden);
  }
  function cancelRead() {
    const prev = activeRead;
    activeRead = null;
    prev?.abort();
    refresh.disabled = false;
  }
  function clearBusy() {
    for (const ctrl of busy.values()) {
      try { ctrl.abort(); } catch (_) {}
    }
    busy.clear();
    wish.clear();
    refreshPending = false;
  }
  function clearView() {
    pinWrite?.abort();
    pinWrite = null;
    configRev = '';
    clearTimeout(followUp);
    followUp = 0; followUpAt = 0;
    dismiss();
    cards.hide(false);
    scrub.drop();
    wish.clear();
    held = draft = null;
    offset = 0;
    filter = '常用';
    for (const el of [grid,tabs,kinds,summary,scenes]) fill(el,'');
    body.scrollTop = tabs.scrollLeft = scenes.scrollLeft = 0;
  }
  function close() {
    if (!opened()) return;
    wish.flush();
    updates.stop(true);
    if (integrated) { clearInterval(polling); polling = 0; }
    cancelRead();
    clearBusy();
    ++revision;
    page.hidden = true;
    page.classList.remove('show');
    syncOverlayOpenCls();
    clearTimeout(messageTimer);
    notice.hidden = true;
    clearView();
    rows = [];
    online = cached = false;
    lastError = '';
    const restoreEl = trigger;
    trigger = null;
    queueMicrotask(() => {
      if (!opened() && restoreEl?.isConnected && awake()) restoreEl.focus({ preventScroll: true });
    });
  }
  function setReady(value) {
    if (ready === value) return;
    ready = value;
    if (!ready) close();
    renderDock();
    refreshHomeThemes();
  }
  function apply(data) {
    if (data.enabled === false || !data.configured ||
        (data.connected && Array.isArray(data.entities) && !data.entities.length)) {
      setReady(false);
      return;
    }
    if (!Array.isArray(data.entities)) return;
    if (typeof data.revision==='string') {
      if (configRev && configRev!==data.revision) clearView();
      configRev=data.revision;
      if (Array.isArray(data.favorites)) pins=data.favorites;
    }
    rows = data.entities;
    if (online && !data.connected) clearTimeout(followUp);
    online = !!data.connected && !data.stale;
    cached = !!data.stale && rows.length > 0;
    lastError = typeof data.error === 'string' ? data.error : '';
  }
  async function read(force = false, quiet = false) {
    if (!enabled || !awake() || pinWrite) return;
    if (activeRead) { if (opened() && force) refreshPending = true; return; }
    const full = opened();
    if (!full && integrated) return;
    if (full && busy.size) { refreshPending = true; return; }
    const controller = activeRead = new AbortController();
    const timer = setTimeout(() => controller.abort(), full ? 30000 : 5000);
    try {
      if (full && !quiet) { refresh.disabled = true; render(); }
      const tail = full ? (force ? '?force=1' : '') : '?summary=1';
      const r = await fetch('/api/home/ha/status' + tail, {cache:'no-store', signal:controller.signal});
      const result = await r.json();
      if (activeRead !== controller || !enabled) return;
      if (!r.ok || !result?.ok) throw new Error();
      if (full) { apply(result); if(opened()) updates.seen(result.watch); }
      else setReady(result.enabled === true && result.configured === true);
    } catch (_) {
      if (activeRead !== controller) return;
      if (full) { online = false; cached = rows.length > 0; lastError = ''; }
      else setReady(false);
    } finally {
      clearTimeout(timer);
      if (controller === activeRead) {
        activeRead = null;
        refresh.disabled = false;
        if (full) render();
        if (full && refreshPending && !busy.size && opened()) {
          refreshPending = false;
          read(true);
        }
      }
    }
  }
  function open() {
    if (!available() || !dockTiles.has('home_assistant') || opened() || !awake()) return;
    cancelRead();
    clearBusy();
    ++revision;
    loadPins();
    trigger = document.activeElement;
    page.hidden = false;
    page.classList.add('show');
    syncOverlayOpenCls();
    body.scrollTop = tabs.scrollLeft = 0;
    render();
    back.focus({preventScroll:true});
    if (integrated) polling = setInterval(readCurrent, 20000);
    read(true);
  }
  function dismiss() {
    const focus = pending?.focus;
    clearTimeout(pending?.timer);
    pending = null;
    prompt.hidden = true;
    if (focus?.isConnected && opened()) focus.focus({preventScroll:true});
  }
  function requestCommand(e, op, btn) {
    if (pending || draft || locked(e,op)) return;
    if (btn?.getAttribute('aria-pressed') === 'true' && (btn.dataset.fv != null && !btn.closest('.hf-transport'))) return;
    if (steps.includes(op)) {
      const next=M.nextStep(wish.show(e),op);
      if (next) wish.ask(e,next.key,next.value);
      return;
    }
    const gated = e.domain === 'cover' && op !== 'stop' &&
      ['door','garage','garage_door','gate'].includes(e.attributes?.device_class);
    const area=op.startsWith('fx:["vacuum_area"');
    const editing=op.startsWith('fx:') && /^(input_)?(number|select)$/.test(e.domain);
    if (needsConfirm(e,area?'vacuum_area':op)) {
      pending = {id:e.entity_id, op, focus:btn, state:M.confirmState(e),
        timer:setTimeout(()=>{dismiss();message('确认已过期，请重新操作');},30000)};
      const members=e.attributes?.member_count;
      $ha('#haQuestion').textContent = `${gated ? (op === 'open' ? '打开' : '关闭') : e.domain==='scene' ? '启动' : '执行'}「${e.name}」？`;
      $ha('#haConfirm p').textContent = gated ? '请确认门口安全' : e.domain==='button' ? '将向这台设备发送指令' :
        members>1 ? `会同时调整 ${members} 项设备` : '可能同时改变多台设备的状态';
      if (gated&&op.startsWith('fx:')) {
        const isTilt = op.startsWith('fx:["cover_tilt"');
        $ha('#haQuestion').textContent=`调整「${e.name}」${isTilt?'叶片角度':''}到 ${cards.action(e,op).option}%？`;
      }
      if (area || editing) {
        const isSelect = /^(input_)?select$/.test(e.domain);
        const target=area?btn.textContent:(isSelect && btn?.textContent?.trim()?btn.textContent.trim():cards.action(e,op).option);
        const unit = !area && e.domain.endsWith('number') && e.attributes?.unit_of_measurement ? ' ' + e.attributes.unit_of_measurement : '';
        $ha('#haQuestion').textContent=area?`清扫「${target}」？`:`将「${e.name}」设为「${target}${unit}」？`;
        $ha('#haConfirm p').textContent=area?'将启动所选房间的清扫':'此设置可能触发 HA 中的自动化';
      }
      prompt.hidden = false;
      $ha('#haCancel').focus({preventScroll:true});
    } else command(e, op);
  }
  $ha('#haCancel').onclick = dismiss;
  $ha('#haAccept').onclick = () => {
    if (!pending) return;
    const {id,op,state} = pending;
    dismiss();
    const e = entity(id);
    if (e) { cards.stopView(); command(e,op,state); }
  };
  // Domains whose switch shows its new position before the device has answered.
  const instant = ['light','switch','input_boolean','fan','humidifier','automation'];
  async function command(e, op, expected) {
    if (!available() || !opened() || !awake() || locked(e,op) || draft || pending || entity(e.entity_id) !== e) return;
    const data = {action:isOn(e) ? 'turn_off' : 'turn_on'};
    if (op === 'main') {
      if (e.domain === 'cover') return;
      if (e.domain === 'button') data.action = 'press';
      else if (e.domain === 'media_player' && ['playing','paused'].includes(e.state)) data.action = 'toggle';
      else if (instant.includes(e.domain)) {
        const done=wish.expect(e,'on',!isOn(e));
        done(await run(e,data,op,expected));
        return;
      }
    } else if (op.startsWith('fan-') && e.domain === 'fan' && isOn(e)) {
      data.percentage = Number(op.slice(4));
      if (!fanSpeeds(e).includes(data.percentage)) return;
      data.action = 'set_percentage';
    } else if (e.domain === 'cover' && ['open','stop','shut'].includes(op)) {
      data.action = {open:'turn_on',stop:'stop',shut:'turn_off'}[op];
    } else {
      const extra=cards.action(e,op);
      if (!extra) return;
      // A colour or a preset position behaves like the slider beside it.
      const [key,value]=op.startsWith('fx:')?JSON.parse(op.slice(3)):[];
      if (key && wish.knows(key) && !expected) { wish.ask(e,key,value,0); return; }
      Object.assign(data,extra);
    }
    run(e,data,op,expected);
  }
  const post = (data,options) => fetch('/api/home/ha/call', {
    method: 'POST', headers: {'Content-Type':'application/json'}, ...options,
    body: JSON.stringify(configRev?{...data,revision:configRev}:data),
  });
  async function run(e, data, op = '', expected = null) {
    const id = e.entity_id;
    data = {entity_id:id, ...data};
    if (expected && updates.supported()) data.expected=expected;
    if (activeRead || busy.size) refreshPending = true;
    cancelRead();
    const controller = new AbortController();
    controller.stoppable=M.stoppable(e,data.action);
    busy.set(id, controller);
    const gen = epoch, view = revision, mine = () => gen === epoch && busy.get(id) === controller;
    let done = false;
    render();
    const timer = setTimeout(() => controller.abort(), 35000);
    const patience = setTimeout(() => { controller.slow=true; if (mine()) render(); }, 700);
    try {
      const r = await post(data,{signal:controller.signal});
      const result = await r.json();
      if (!mine() || view !== revision) return false;
      if (result?.disabled) { syncFlag(false); return false; }
      if (!r.ok || !result?.ok) throw new Error(result?.error || '控制失败，请刷新后重试');
      done = true;
      if (result.status && !refreshPending) apply(result.status);
      else if (result.entity) rows = rows.map(row => row.entity_id === id ? result.entity : row);
      if (op.startsWith('fx:')) cards.clearEdited(id, JSON.parse(op.slice(3))[0]);
      if (result.message && opened() && (momentary(e) || !result.entity)) message(result.message);
      // Scenes affect other entities. The service normally refreshes only the target.
      if (opened() && (e.device || momentary(e) || e.domain === 'cover' || !op || (op === 'main' && e.state === result.entity?.state))) {
        const delay = e.domain === 'cover' ? 2200 : 850;
        const nextAt = Date.now() + delay;
        if (nextAt >= followUpAt) {
          clearTimeout(followUp);
          followUpAt = nextAt;
          followUp = setTimeout(() => {
            followUp = 0; followUpAt = 0;
            if (gen === epoch && view === revision && opened()) read(true);
          }, delay);
        }
      }
    } catch (err) {
      if (mine() && view === revision) {
        message(err.name === 'AbortError' ? '操作超时，正在核对状态' : err.message || '操作失败');
        refreshPending = true;
      }
    } finally {
      clearTimeout(timer);
      clearTimeout(patience);
      if (mine()) {
        busy.delete(id);
        if (revision !== view) refreshPending = true;
        render();
        if (!busy.size && refreshPending) {
          refreshPending = false;
          if (opened()) read(true);
        }
      }
    }
    return done;
  }
  // The home state carries local readiness and changes its ETag on every HA edit.
  // Older home services only provide the plugin flag and need the summary endpoint.
  function sync(data) {
    if (!data) return;
    const on = data.plugins?.home_assistant === true;
    if (!Object.prototype.hasOwnProperty.call(data, 'ha_rev')) {
      if (integrated) { integrated = false; stamp = ''; enabled = false; resetPanel(); }
      syncFlag(on);
      return;
    }
    const next = on && awake() && typeof data.ha_rev === 'string' ? data.ha_rev : '';
    if (integrated && enabled === on && stamp === next && ready === !!next) return;
    integrated = true;
    enabled = on;
    stamp = next;
    resetPanel(!!next);
  }
  function resetPanel(show = false) {
    ++epoch;
    updates.stop(true);
    cancelRead();
    clearBusy();
    clearInterval(polling);
    polling = 0;
    setReady(show);
    if (show && opened()) {
      rows = [];
      online = cached = false;
      clearView();
      notice.hidden = true;
      lastError = '';
      read(true);
      polling = setInterval(readCurrent, 20000);
    }
  }
  function readCurrent() { read(); }
  function syncFlag(next) {
    if (integrated) {
      // The shell may also report raw plugin flags. Only a fresh home state can grant access.
      if (!next && (enabled || ready)) {
        enabled = false;
        stamp = '';
        resetPanel();
      }
      return;
    }
    if (enabled === next) return;
    enabled = next;
    resetPanel();
    if (enabled) {
      read();
      polling = setInterval(readCurrent, 20000);
    }
  }
  function showGroup(key, index=0) {
    filter = key;
    offset = index;
    scrub.drop();
    body.scrollTop = 0;
    render();
  }
  cards.browse(grid,pages,step=>{
    if (pending || draft || scrub.active() || (step<0?pages.firstElementChild:pages.lastElementChild).disabled) return;
    showGroup(filter,offset+step);
  });
  page.addEventListener('pointerdown', event => {
    if (performance.now() - messageAt > 800) notice.hidden = true;
    clearTimeout(release);
    held = event.target.closest?.('#haGrid > .hc') || null;
  }, true);
  function letGo() {
    if (!held) return;
    clearTimeout(release);
    release = setTimeout(() => { held = null; render(); }, 120);     // the click of this touch comes first
  }
  for (const type of ['pointerup','pointercancel','blur']) window.addEventListener(type, letGo, true);
  page.addEventListener('click', event => {
    held = null;
    const b = event.target.closest('button');
    if (!b || b.disabled || pending || !page.contains(b)) return;
    const id = b.closest('[data-unit]')?.dataset.unit;
    if (b.dataset.hc) { cards.show(b,devices()); return; }
    if (cards.local(b,entity(id))) return;
    if ((b.dataset.fx || b.dataset.fxPreset) && id) {
      const e=entity(id), op=e&&cards.op(b,e);
      if (op) requestCommand(e,op,b);
      return;
    }
    if (b.dataset.command && id) {
      const e = entity(id);
      if (e) requestCommand(e,b.dataset.command,b);
    } else if (draft && !pinWrite && b.dataset.order && id) {
      const i = draft.indexOf(id), op = b.dataset.order;
      const y = body.scrollTop;
      if (op === 'add' && i < 0 && draft.length < limit) draft.push(id);
      else if (op === 'remove' && i >= 0) draft.splice(i,1);
      else if (i >= 0) {
        const to = i + (op === 'up' ? -1 : 1);
        if (to >= 0 && to < draft.length) draft.splice(to,0,...draft.splice(i,1));
      }
      render();
      body.scrollTop = y;
      if (op !== 'remove') [...grid.children].find(el => el.dataset.unit === id)?.scrollIntoView({block:'nearest'});
    } else if (b.dataset.filter) {
      cards.hide(false);
      // A second tap on "needs attention" or "running" leads back.
      showGroup(summary.contains(b) && filter === b.dataset.filter ? '常用' : b.dataset.filter);
      const next = page.querySelector('[aria-pressed="true"]:is([data-filter],[data-hc=types])');
      next?.focus({preventScroll:true});
      next?.scrollIntoView({block:'nearest',inline:'nearest'});
    } else if (pages.contains(b)) {
      showGroup(filter,offset+(b === pages.firstElementChild ? -1 : 1));
    }
  });
  window.matchMedia?.('(orientation: portrait)')?.addEventListener?.('change', () => {
    if (opened()) render();
  });
  edit.onclick = () => {
    if (busy.size || pinWrite) return message('正在更新，请稍后再试');
    draft = favorites(devices()).map(e => e.entity_id);
    showGroup('常用');
  };
  save.onclick = async () => {
    if (!draft?.length || pinWrite) return;
    const selection=draft.slice();
    if (configRev) {
      cancelRead();
      const controller=pinWrite=new AbortController();
      const timer=setTimeout(()=>controller.abort(),6000);
      render();
      try {
        const r=await fetch('/api/home/ha/favorites',{
          method:'POST',headers:{'Content-Type':'application/json','X-TS-HA-View':'1'},
          body:JSON.stringify({favorites:selection,revision:configRev}),signal:controller.signal
        });
        if (pinWrite!==controller) return;
        if (r.status===409) {
          pinWrite=null;
          draft=null;
          message('排布已更新，请重新选择常用设备');
          read();
          return;
        }
        const j=await r.json();
        if (pinWrite!==controller) return;
        if (!r.ok||!j.ok||!j.revision) throw new Error();
        if (integrated && stamp===configRev) stamp=j.revision;
        configRev=j.revision;
      } catch(_) {
        if (pinWrite===controller) message('未能保存常用设备，请刷新后再试');
        return;
      } finally {
        clearTimeout(timer);
        if (pinWrite===controller) {pinWrite=null;render();}
      }
    }
    pins = selection;
    draft = null;
    try { localStorage.setItem(favoritesKey,JSON.stringify(pins)); }
    catch (_) { if (!configRev) message('存储不可用，本次使用期间保留排序'); }
    tabs.scrollLeft = 0;
    showGroup('常用');
    edit.focus({preventScroll:true});
  };
  function goBack() {
    if (pinWrite) return;
    if (pending) dismiss();
    else if (cards.scope()) cards.hide();
    else if (draft) { draft = null; showGroup('常用'); edit.focus({preventScroll:true}); }
    else close();
  }
  back.onclick = goBack;
  refresh.onclick = () => read(true);
  window.addEventListener('keydown', event => {
    if (!opened()) return;
    if (['Escape','Backspace','BrowserBack'].includes(event.key)) {
      event.preventDefault();
      event.stopImmediatePropagation();
      goBack();
    } else if (event.key === 'Tab') {
      const scope = pending ? prompt : cards.scope() || page;
      const buttons = [...scope.querySelectorAll('button:enabled,input:enabled,summary,[tabindex="0"]')].filter(b => b.getClientRects().length);
      const first = buttons[0], last = buttons[buttons.length-1];
      if (!scope.contains(event.target) || event.target === (event.shiftKey ? first : last)) {
        event.preventDefault();
        (event.shiftKey ? last : first)?.focus();
      }
    }
  }, true);
  let wasAwake = awake();
  function visibility() {
    const now = awake();
    const changed = now !== wasAwake;
    wasAwake = now;
    if (!now || document.body.classList.contains('ringing')) close();
    if (!now) {
      cancelRead();
      setReady(false);
    } else if (changed && !integrated) read();
  }
  document.addEventListener('visibilitychange', visibility);
  new MutationObserver(visibility).observe(document.body, {attributes:true, attributeFilter:['class']});
  window.__tsHaPanel = { available, open, close, sync, refresh: () => read(true) };
  window.addEventListener('ts:plugins', event => syncFlag(event.detail?.home_assistant === true));
  if (typeof st !== 'undefined' && st) sync(st);
  else syncFlag(window.__tsPluginFlags?.home_assistant === true);
})();
