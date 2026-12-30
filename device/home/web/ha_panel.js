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

  const art = {
    home: `<svg data-scene="home" viewBox="0 0 168 82" fill="none" aria-hidden="true">
      <circle cx="106" cy="31" r="22" fill="#ffdf91"/>
      <path d="M0 66Q41 34 74 50T141 38L170 28V85H0Z" fill="#dba578"/>
      <path d="M44 82L87 53L116 49L166 31L173 85Z" fill="#b97d5e"/>
      <path d="M98 70V41L118 23L151 44V70Z" fill="#f5daab"/>
      <path d="M119 24L151 43V70H119Z" fill="#cc8053"/>
      <path d="M92 45L117 21H132L159 45H141L117 26L96 45Z" fill="#79453c"/>
      <path d="M128 47H138V57H128ZM105 48H114V66H105Z" fill="#fcf2bd"/>
      <path d="M25 83Q51 69 82 70Q103 68 116 65Q138 58 168 67V85Z" fill="#84604c"/>
      <path d="M76 67L85 38L93 67ZM144 71L154 31L164 71Z" fill="#626551"/>
    </svg>`,
    movie: `<svg data-scene="movie" viewBox="0 0 168 82" fill="none" aria-hidden="true">
      <path d="M165 9L67 32V48L165 72Z" fill="#dcdaf5" opacity=".34"/>
      <path d="M81 11L151 15L146 64L76 60Z" fill="#fff" opacity=".24"/>
      <rect x="78" y="14" width="73" height="49" rx="7" fill="#465681"/>
      <rect x="82" y="18" width="65" height="41" rx="4" fill="#bfc6ee"/>
      <path d="M110 29Q110 27 112 28L127 37Q129 38 127 39L112 48Q110 49 110 47Z" fill="#545793"/>
      <path d="M99 67H130" stroke="#485780" stroke-width="3" stroke-linecap="round"/>
      <path d="M40 82Q43 69 63 69H72Q87 69 87 80Q87 71 100 71H116Q126 71 127 80Q128 67 139 67H164Q173 67 177 82Z" fill="#525985"/>
      <path d="M56 23V31M52 27H60M157 9V16M154 12H160" stroke="#fefbdf" stroke-width="1.7" stroke-linecap="round"/>
    </svg>`,
    night: `<svg data-scene="night" viewBox="0 0 168 82" fill="none" aria-hidden="true">
      <path d="M123 11A19 19 0 1 0 141 35A18 18 0 0 1 123 11" fill="#f3f3cc"/>
      <path d="M0 82L65 45L83 51L106 40L127 51L168 33V82Z" fill="#719eb0"/>
      <path d="M46 82L72 62L107 57L128 67L147 58L168 41V82Z" fill="#386583"/>
      <path d="M59 82L69 47L79 82ZM71 82L83 62L93 82ZM140 82L154 40L169 82Z" fill="#284967"/>
      <path d="M77 17V25M73 21H81M148 12V17M145 14H151M94 32V37M91 34H97" stroke="#e5f7fb" stroke-width="1.65" stroke-linecap="round"/>
      <g fill="#f5fdfb"><circle cx="54" cy="35" r="1.5"/><circle cx="99" cy="9" r="1.3"/><circle cx="142" cy="45" r="1.3"/></g>
    </svg>`,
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
      <h1 id="haTitle">智能家居</h1>
      <div id="haConnection" role="status"></div>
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
    <nav id="haFilters" aria-label="设备分类" hidden></nav>
    <div id="haBody"><div id="haGrid"></div><p id="haEmpty" role="status"></p></div>
    <div id="haNotice" role="status" hidden></div>
    <div id="haConfirm" role="alertdialog" aria-modal="true" aria-labelledby="haQuestion" hidden>
      <div><h2 id="haQuestion"></h2><p></p>
        <button id="haCancel">取消</button><button id="haAccept">确认执行</button>
      </div>
    </div>`;
  document.body.appendChild(page);
  const back = $ha('#haBack'), connection = $ha('#haConnection');
  const filters = $ha('#haFilters'), grid = $ha('#haGrid'), empty = $ha('#haEmpty');
  const body = $ha('#haBody'), notice = $ha('#haNotice'), refresh = $ha('#haRefresh');
  const edit = $ha('#haEdit'), save = $ha('#haSave'), scenes = $ha('#haScenes');
  const pages = $ha('#haPages'), prompt = $ha('#haConfirm');
  const busy = new Map();
  const favoritesKey = 'ts.ha.pins.v1', limit = 6;
  let integrated = false, stamp = '';
  let enabled = false, ready = false, online = false, cached = false, lastError = '';
  let rows = [], filter = '常用', trigger = null, epoch = 0, revision = 0;
  let polling = 0, messageTimer = 0, messageAt = 0, activeRead = null, refreshPending = false;
  let offset = 0, draft = null, pending = null, sliding = null, followUp = 0, followUpAt = 0;
  let pins = null, pointer = null;
  const pendingLevels = new Map();
  const opened = () => !page.hidden;
  const available = () => enabled && ready;
  const awake = () => !document.hidden && !document.body.classList.contains('paused');
  const momentary = e => ['scene', 'script', 'button'].includes(e.domain);
  const isOn = e => !!(e.controllable && !e.unavailable && !momentary(e) && e.is_on);
  const entity = id => rows.find(e => e.entity_id === id);
  const devices = () => cards ? cards.pack(rows) : rows.filter(e => e.domain !== 'scene');
  const categories = ['灯光', '电器', '传感器', '场景'];
  const category = e => e.groupKind==='media' ? '电器' : !e.controllable ? '传感器' : momentary(e) ? '场景' :
    e.domain === 'light' ? '灯光' : '电器';
  // A display alias such as "茶室·壁灯" can override the usual room prefix.
  const KNOWN_ROOMS = /^(客厅|起居室|卧室|主卧|次卧|儿童房|老人房|客房|书房|餐厅|厨房|卫生间|浴室|阳台|玄关|门厅|走廊|车库|庭院|露台)/;
  function room(e) {
    if (e.area && !e.device?.alias) return e.area.split(' · ').pop();
    for (const label of [e.name, e.friendly_name]) {
      const s = String(label || '').trim();
      const known = s.match(KNOWN_ROOMS);
      if (known) return known[1];
      const match = s.match(/^([^·｜|:：]{1,6})[·｜|:：]/);
      if (match && !/灯|空调|风扇|窗帘|电视|音箱|开关|插座|传感器|冰箱|洗衣机/.test(match[1])) return match[1].trim();
    }
    return e.area?.split(' · ').pop() || '';
  }
  function loadPins() {
    try {
      const data = JSON.parse(localStorage.getItem(favoritesKey));
      if (Array.isArray(data)) pins = [...new Set(data.filter(id => typeof id === 'string'))].slice(0, limit);
    } catch (_) { /* The panel still works without persistent storage. */ }
  }
  function favorites(list) {
    const valid = [...new Set((pins || []).map(id => list.find(e => e.entity_id === id || e.members?.some(m => m.entity_id === id))).filter(Boolean))];
    if (valid.length) return valid;
    const fav = list.slice(0,limit);
    const ac = fav.find(x=>x.domain==='climate' && x.device && !x.separate) || fav.find(x=>x.domain==='climate' && x.device);
    return ac && fav.length<=5 ? [ac,...fav.filter(x=>x!==ac)] : fav;
  }
  const finite = n => n != null && n !== '' && Number.isFinite(Number(n));
  const supports = (e, bit) => e.attributes?.supported_features == null ||
    !!(e.attributes.supported_features & bit);
  const locked = e => !online || e.unavailable || busy.has(e.entity_id) || !e.controllable;
  const moving = e => ['opening','closing'].includes(e.state);
  function fanSpeeds(e) {
    const step = Number(e.attributes?.percentage_step);
    const count = step > 0 ? Math.round(100 / step) : 3;
    if (!supports(e, 1) || count < 2 || (!finite(e.attributes?.percentage) && e.attributes?.supported_features == null)) return [];
    if (count === 2) return [50, 100];
    return [Math.max(1,Math.round(count/3)), Math.round(2*count/3), count].map(n => Math.max(1, Math.floor(n * 100 / count)));
  }
  function climateRange(e) {
    const a = e?.attributes || {};
    const loRaw = a.min_temp != null && a.min_temp !== '' ? Number(a.min_temp) : NaN;
    const hiRaw = a.max_temp != null && a.max_temp !== '' ? Number(a.max_temp) : NaN;
    const stepRaw = a.target_temp_step != null && a.target_temp_step !== '' ? Number(a.target_temp_step) : NaN;
    const f=a.temperature_unit==='°F';
    const lo = Number.isFinite(loRaw) ? Math.max(f?41:5,loRaw) : f?61:16;
    const hi = Number.isFinite(hiRaw) ? Math.min(f?100:38,hiRaw) : f?90:32;
    const step = (Number.isFinite(stepRaw) && stepRaw >= 0.5 && stepRaw <= 2) ? stepRaw : 1;
    return { lo, hi, step };
  }
  function message(text) {
    clearTimeout(messageTimer);
    messageAt = performance.now();
    notice.textContent = text;
    notice.hidden = false;
    messageTimer = setTimeout(() => { notice.hidden = true; }, 2400);
  }
  function controls(e, name, dial=false) {
    const a = e.attributes || {}, on = isOn(e), disabled = locked(e);
    const button = (op, label, html, off, selected) =>
      `<button data-command="${op}" aria-label="${name}${label}"${disabled || off ? ' disabled' : ''}${selected == null ? '' : ' aria-pressed="' + selected + '"'}>${html}</button>`;
    if (e.domain === 'climate' && finite(a.temperature)) {
      const {lo, hi, step} = climateRange(e), n = Number(a.temperature);
      const down = Math.round((n - step) * 10) / 10, up = Math.round((n + step) * 10) / 10;
      return button('cooler','降温',icons.minus,!on || e.state==='fan_only' || down < lo) +
        `<b>${dial?'调温':n+(a.temperature_unit==='°F'?'°F':'°C')}</b>` + button('warmer','升温',icons.add,!on || e.state==='fan_only' || up > hi);
    }
    if (e.domain === 'light' && finite(a.brightness)) {
      const pct = pendingLevels.has(e.entity_id) ? pendingLevels.get(e.entity_id) : Math.min(100,window.tsHaRecipes.getBrightness(e));
      if (on) return `<input type="range" aria-label="${name}亮度" min="1" max="100" value="${pct}"
        style="--level:${pct}%" ${disabled ? 'disabled' : ''}><output>${pct}%</output>`;
      if (a.brightness > 0) return `<span>上次亮度 ${pct}%</span>`;
    }
    if (e.domain === 'cover') {
      if (!supports(e,1) && !supports(e,2) && !supports(e,8)) return '';
      const pos = finite(a.current_position) ? Number(a.current_position) : null;
      return button('open','打开','开',!supports(e,1) || e.state === 'opening' || (pos === 100 && !moving(e))) +
        button('stop','停止','停',!supports(e,8)) +
        button('shut','关闭','关',!supports(e,2) || e.state === 'closing' || (pos === 0 && !moving(e)));
    }
    if (e.domain === 'fan') {
      const speeds = fanSpeeds(e);
      if (speeds.length) {
        const current = speeds.reduce((l,r) => Math.abs(l-a.percentage) <= Math.abs(r-a.percentage) ? l : r);
        return speeds.map((pct,i) => {
          const level = (speeds.length === 2 ? '低高' : '低中高')[i];
          return button('fan-' + pct, level + '速', level, !on, on && a.percentage > 0 && current === pct);
        }).join('');
      }
    }
    if (!e.controllable && !e.unavailable) {
      const humidity = finite(a.humidity) && Number(a.humidity) >= 0 && Number(a.humidity) <= 100;
      if (e.domain === 'weather' && finite(a.temperature)) {
        const tu = a.temperature_unit === '°F' ? '°F' : '°C';
        return `<b>${Number(a.temperature)}<small>${tu}</small></b>` + (humidity ? `<i></i><b>${Number(a.humidity)}<small>%</small></b>` : '');
      }
      if (e.domain === 'sensor' && finite(e.state)) return `<b>${esc(e.state)}<small>${esc(a.unit_of_measurement)}</small></b>`;
    }
    return '';
  }
  function tile(e, solo) {
    const name = esc(e.name), on = isOn(e), once = momentary(e);
    const a = e.attributes || {}, off = !online || e.unavailable, id = esc(e.entity_id);
    let kind = e.icon_kind || e.domain;
    if (e.domain === 'sensor' || e.domain === 'weather') {
      if (/温度|温湿度|°C|℃/.test(e.name + e.state_text) || e.domain === 'weather') kind = 'temperature';
      else if (/湿度/.test(e.name)) kind = 'humidifier';
    }
    if (e.domain === 'water_heater') kind = 'temperature';
    const action = once ? '执行' : e.domain === 'vacuum' ? (on ? '回充' : '清扫') :
      e.domain === 'media_player' && ['playing','paused'].includes(e.state) ? (on ? '暂停' : '继续') : '';
    const adjustable = controls(e, name);
    const hero = solo && e.controllable && !action && e.domain !== 'cover';
    const main = !e.controllable || e.domain === 'cover' ? '' :
      `<button class="${action ? 'ha-run' : hero ? 'ha-power' : 'ha-toggle'}" data-command="main"
        aria-label="${action || (on ? '关闭' : '开启')}${name}" ${locked(e) ? 'disabled' : ''}
        ${action ? '' : 'role="switch" aria-checked="' + on + '"'}>${action ? icons.run + action : hero ? icons.switch : '<i></i>'}</button>`;
    let detail = e.state_text || e.state || '';
    if (adjustable && e.domain === 'sensor') detail = '实时读数';
    else if (adjustable && e.domain === 'climate' && finite(a.current_temperature)) detail += ' · 室内 ' + a.current_temperature + (a.temperature_unit === '°F' ? '°F' : '°C');
    else if (e.extra && !(adjustable && ['light','climate'].includes(e.domain))) detail += ' · ' + e.extra;
    if (e.unavailable) detail = e.state==='unknown'?'状态未知':'设备离线';
    else if (!online) detail = '上次状态 · ' + detail;
    else if (busy.has(e.entity_id)) detail = '操作中…';
    const glyph = Object.prototype.hasOwnProperty.call(icons,kind) ? icons[kind] : icons.switch;
    return `<article class="ha-unit${on ? ' is-on' : ''}${off ? ' muted' : ''}${hero ? ' hero' : ''}${!adjustable ? ' basic' : ''}"
      data-unit="${id}" data-kind="${esc(kind)}" aria-busy="${busy.has(e.entity_id)}">
      <div class="ha-top"><span class="ha-glyph">${glyph}</span>
        <span class="ha-info"><strong>${name}</strong><span>${esc(detail)}</span></span>${main}
      </div>${adjustable ? `<div class="ha-adjust${e.controllable ? '' : ' metrics'}">${adjustable}</div>` : ''}</article>`;
  }
  function shortcut(e) {
    const style = /晚安|睡眠|睡觉|离家|夜间|night/i.test(e.name) ? 'night' :
      /观影|电影|影音|追剧|影院|movie/i.test(e.name) ? 'movie' : 'home';
    return `<button class="ha-scene" data-unit="${esc(e.entity_id)}" data-command="main" data-art="${style}"
       aria-label="执行${esc(e.name)}场景" ${locked(e) ? 'disabled' : ''}>${art[style]}<span>${esc(e.name)}</span></button>`;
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
    if (el._html === html) return;
    const ae = document.activeElement;
    const id = el.contains(ae) && ae.closest('[data-unit]')?.dataset.unit;
    const pos = body.scrollTop, left = el.scrollLeft;
    el.innerHTML = html;
    el._html = html;
    body.scrollTop = pos;
    el.scrollLeft = left;
    if (id) {
      const btn = [...el.querySelectorAll('button:enabled,input:enabled')].find(
        node => node.closest('[data-unit]')?.dataset.unit === id &&
          node.dataset.command === ae.dataset.command && node.dataset.order === ae.dataset.order &&
          node.dataset.fx===ae.dataset.fx && node.dataset.fxPreset===ae.dataset.fxPreset && node.dataset.fv===ae.dataset.fv &&
          node.dataset.hc===ae.dataset.hc && node.dataset.sensor===ae.dataset.sensor && node.dataset.view===ae.dataset.view);
      btn?.focus({preventScroll:true});
    }
  }
  const cards = window.makeHaCards?.({page,esc,line,icons,controls,locked,isOn,supports,busy,online:()=>online,climateRange,fill});
  function render() {
    if (!opened()) return;
    const list = devices(), single = list.length === 1;
    const quick = rows.filter(e => e.domain === 'scene');
    const fav = favorites(list);
    if (draft) draft = list.length < 2 ? null : draft.filter(id => list.some(e => e.entity_id === id));
    if (pending && (!entity(pending.id) || locked(entity(pending.id)))) dismiss();
    connection.classList.toggle('online', online);
    connection.textContent = draft ? (draft.length ? `已选 ${draft.length} / ${limit}` : '至少选择 1 项') :
      online ? '已连接' : cached ? '离线缓存' : activeRead ? '连接中' : '未连接';
    $ha('#haTitle').textContent = draft ? '编辑常用' : '智能家居';
    edit.hidden = !!draft || list.length < 2;
    refresh.hidden = !!draft;
    save.hidden = !draft;
    save.disabled = !draft?.length;
    back.setAttribute('aria-label',draft ? '取消编辑' : '返回桌面');
    fill(back, draft ? icons.back + '<span>取消</span>' : icons.back);
    page.classList.toggle('editing', !!draft);
    scenes.hidden = !!draft || !quick.length;
    if (!scenes.hidden) fill(scenes,quick.map(shortcut).join(''));
    filters.hidden = !!draft || list.length < 2;
    const groups = new Map([['常用',fav], ['全部',list]]);
    const locations=new Map();
    for (const e of list) {
      const label=room(e), all=locations.get(label)||new Set();
      if (e.area) all.add(e.area);
      locations.set(label,all);
    }
    for (const e of list) {
      const label=room(e);
      const place=locations.get(label).size>1 && e.area ? e.area : label;
      if (!place) continue;
      const key = 'room:' + place;
      if (!groups.has(key)) groups.set(key,[]);
      groups.get(key).push(e);
    }
    groups.set('已开启',list.filter(isOn));
    if (cards) cards.classify(groups,list,filter);
    else for (const type of categories) {
      const items = list.filter(e => category(e) === type);
      if (items.length && items.length < list.length) groups.set(type,items);
    }
    if (single || !groups.has(filter)) filter = '常用';
    if (!filters.hidden) fill(filters,cards ? cards.filters(groups,filter) : [...groups].map(([key,items]) =>
      `<button data-filter="${esc(key)}" aria-pressed="${filter === key}">${key === '常用' ? icons.star : ''}${esc(key.replace(/^room:/,''))}${key === '已开启' ? ' ' + items.length : ''}</button>`).join(''));
    const items = groups.get(filter);
    const count = Math.ceil(items.length / limit);
    offset = Math.max(0, Math.min(count-1, offset));
    pages.hidden = !!draft || count <= 1;
    pages.firstElementChild.disabled = !offset;
    pages.lastElementChild.disabled = offset+1 >= count;
    pages.querySelector('span').textContent = `${offset+1} / ${count}`;
    const visible = items.slice(offset*limit, offset*limit+limit);
    if (sliding && (draft || !visible.some(e => e.entity_id === sliding && !locked(e) && isOn(e)))) {
      sliding = pointer = null;
    }
    const solo=single || visible.length===1 && !quick.length;
    page.classList.toggle('solo',solo && !draft);
    grid.classList.toggle('paged',!pages.hidden);
    const lead=cards?.chooseLead(visible,solo,quick.length>0);
    if (!sliding) fill(grid,draft ? order(list) : visible.map(e => e.primary ? cards.draw(e,e===lead,solo) : tile(e,solo)).join(''));
    cards?.refresh(list);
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
    pendingLevels.clear();
    refreshPending = false;
  }
  function clearView() {
    clearTimeout(followUp);
    followUp = 0; followUpAt = 0;
    dismiss();
    cards?.hide(false);
    pointer = sliding = draft = null;
    offset = 0;
    filter = '常用';
    for (const el of [grid,filters,scenes]) fill(el,'');
    body.scrollTop = filters.scrollLeft = scenes.scrollLeft = 0;
  }
  function close() {
    if (!opened()) return;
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
    rows = data.entities;
    if (online && !data.connected) clearTimeout(followUp);
    online = !!data.connected && !data.stale;
    cached = !!data.stale && rows.length > 0;
    lastError = typeof data.error === 'string' ? data.error : '';
  }
  async function read(force = false) {
    if (!enabled || !awake()) return;
    if (activeRead) { if (opened() && force) refreshPending = true; return; }
    const full = opened();
    if (!full && integrated) return;
    if (full && busy.size) { refreshPending = true; return; }
    const controller = activeRead = new AbortController();
    const timer = setTimeout(() => controller.abort(), full ? 30000 : 5000);
    try {
      if (full) { refresh.disabled = true; render(); }
      const tail = full ? (force ? '?force=1' : '') : '?summary=1';
      const r = await fetch('/api/home/ha/status' + tail, {cache:'no-store', signal:controller.signal});
      const result = await r.json();
      if (activeRead !== controller || !enabled) return;
      if (!r.ok || !result?.ok) throw new Error();
      if (full) apply(result);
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
    body.scrollTop = filters.scrollLeft = 0;
    render();
    back.focus({preventScroll:true});
    if (integrated) polling = setInterval(readCurrent, 20000);
    read(true);
  }
  function dismiss() {
    const focus = pending?.focus;
    pending = null;
    prompt.hidden = true;
    if (focus?.isConnected && opened()) focus.focus({preventScroll:true});
  }
  const SAFE_REMOTE_MEDIA = /播放|暂停|音量|静音|频道|上一|下一|play|pause|volume|mute|channel|next|prev/i;
  const SAFE_REMOTE_NAV = /主页|返回|菜单|方向|确认|home|back|menu/i;
  function requestCommand(e, op, btn) {
    if (pending || draft || locked(e)) return;
    if (btn?.getAttribute('aria-pressed') === 'true' && (btn.dataset.fv != null && !btn.closest('.hf-transport'))) return;
    const gated = e.domain === 'cover' && op !== 'stop' &&
      ['door','garage','garage_door','gate'].includes(e.attributes?.device_class);
    const area=op.startsWith('fx:["vacuum_area"');
    const editing=op.startsWith('fx:') && /^(input_)?(number|select)$/.test(e.domain);
    const btnText = `${e.device?.label||''} ${e.friendly_name||''} ${e.name||''}`;
    const isMediaCtx = ['media','speaker'].includes(e.device?.kind) || /电视|音箱|音响|播放器|影院|遥控|tv|media/i.test(`${e.device?.name||''} ${btnText}`);
    const safeRemoteBtn = e.domain === 'button' && (SAFE_REMOTE_MEDIA.test(btnText) || (isMediaCtx && SAFE_REMOTE_NAV.test(btnText))) && !/关机|开机|电源|power|turn_off|turn_on/i.test(`${btnText} ${e.entity_id||''}`);
    const once = momentary(e) && !safeRemoteBtn && !(e.domain === 'scene' && e.attributes?.member_count === 1);
    if (once || gated || area || editing) {
      pending = {id:e.entity_id, op, focus:btn};
      $ha('#haQuestion').textContent = `${gated ? (op === 'open' ? '打开' : '关闭') : '执行'}「${e.name}」？`;
      $ha('#haConfirm p').textContent = gated ? '请确认门口安全。' : e.domain==='button' ? '将向这台设备发送指令。' : '此操作可能同时改变多台设备的状态。';
      if (gated&&op.startsWith('fx:')) {
        const isTilt = op.startsWith('fx:["cover_tilt"');
        $ha('#haQuestion').textContent=`调整「${e.name}」${isTilt?'叶片角度':''}到 ${cards.action(e,op).option}%？`;
      }
      if (area || editing) {
        const isSelect = /^(input_)?select$/.test(e.domain);
        const target=area?btn.textContent:(isSelect && btn?.textContent?.trim()?btn.textContent.trim():cards.action(e,op).option);
        const unit = !area && e.domain.endsWith('number') && e.attributes?.unit_of_measurement ? ' ' + e.attributes.unit_of_measurement : '';
        $ha('#haQuestion').textContent=area?`清扫「${target}」？`:`将「${e.name}」设为「${target}${unit}」？`;
        $ha('#haConfirm p').textContent=area?'将启动所选房间的清扫。':'此设置可能触发 HA 中的自动化。';
      }
      prompt.hidden = false;
      $ha('#haCancel').focus({preventScroll:true});
    } else command(e, op, undefined, btn);
  }
  $ha('#haCancel').onclick = dismiss;
  $ha('#haAccept').onclick = () => {
    if (!pending) return;
    const {id,op,focus} = pending;
    dismiss();
    const e = entity(id);
    if (e) { cards?.stopView(); command(e,op,undefined,focus); }
  };
  async function command(e, op, value, srcBtn) {
    const id = e.entity_id;
    if (!available() || !opened() || !awake() || locked(e) || draft || pending || entity(id) !== e) return;
    const data = {entity_id:id, action:isOn(e) ? 'turn_off' : 'turn_on'};
    if (op === 'main') {
      if (e.domain === 'cover') return;
      if (e.domain === 'button') data.action = 'press';
      else if (e.domain === 'media_player' && ['playing','paused'].includes(e.state)) data.action = 'toggle';
    } else if (op === 'warmer' || op === 'cooler') {
      if (e.domain !== 'climate' || e.state==='fan_only' || !isOn(e) || !finite(e.attributes?.temperature)) return;
      const {lo,hi,step} = climateRange(e);
      data.action = 'set_temperature';
      data.temperature = Math.round((Number(e.attributes.temperature) + (op === 'warmer' ? step : -step))*10)/10;
      if (data.temperature < lo || data.temperature > hi) return;
    } else if (op === 'brightness' && e.domain === 'light' && isOn(e)) {
      if (!Number.isInteger(value) || value < 1 || value > 100) return;
      data.action = 'set_brightness';
      data.brightness_pct = value;
      pendingLevels.set(id, value);
    } else if (op.startsWith('fan-') && e.domain === 'fan' && isOn(e)) {
      data.percentage = Number(op.slice(4));
      if (!fanSpeeds(e).includes(data.percentage)) return;
      data.action = 'set_percentage';
    } else if (e.domain === 'cover' && ['open','stop','shut'].includes(op)) {
      data.action = {open:'turn_on',stop:'stop',shut:'turn_off'}[op];
    } else {
      const extra=cards?.action(e,op);
      if (!extra) return;
      Object.assign(data,extra);
    }
    if (activeRead || busy.size) refreshPending = true;
    cancelRead();
    const controller = new AbortController();
    busy.set(id, controller);
    const gen = epoch, view = revision;
    render();
    const timer = setTimeout(() => controller.abort(), 35000);
    try {
      const r = await fetch('/api/home/ha/call', {
        method: 'POST', headers: {'Content-Type':'application/json'}, signal:controller.signal,
        body: JSON.stringify(data),
      });
      const result = await r.json();
      if (gen !== epoch || view !== revision) return;
      if (result?.disabled) { syncFlag(false); return; }
      if (!r.ok || !result?.ok) throw new Error(result?.error || '控制失败，请刷新后重试');
      if (result.status && !refreshPending) apply(result.status);
      else if (result.entity) rows = rows.map(row => row.entity_id === id ? result.entity : row);
      if (op.startsWith('fx:')) {
        try { cards?.clearEdited?.(id, JSON.parse(op.slice(3))[0]); } catch (_) {}
      }
      if (result.message && opened() && (momentary(e) || !result.entity)) message(result.message);
      // Scenes affect other entities. The service normally refreshes only the target.
      if (opened() && (e.device || momentary(e) || e.domain === 'cover' || op === 'brightness' || (op === 'main' && e.state === result.entity?.state))) {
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
      if (gen === epoch && view === revision) {
        message(err.name === 'AbortError' ? '操作超时，正在核对状态' : err.message || '操作失败');
        refreshPending = true;
      }
    } finally {
      clearTimeout(timer);
      if (gen === epoch && busy.get(id) === controller) {
        pendingLevels.delete(id);
        busy.delete(id);
        if (revision !== view) refreshPending = true;
        render();
        if (!busy.size && refreshPending) {
          refreshPending = false;
          if (opened()) read(true);
        }
      }
    }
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
    sliding = pointer = null;
    body.scrollTop = 0;
    render();
  }
  cards?.browse(grid,pages,step=>{
    if (pending || draft || sliding || (step<0?pages.firstElementChild:pages.lastElementChild).disabled) return;
    showGroup(filter,offset+step);
  });
  page.addEventListener('pointerdown', () => { if (performance.now() - messageAt > 800) notice.hidden = true; }, true);
  page.addEventListener('click', event => {
    const b = event.target.closest('button');
    if (!b || b.disabled || pending || !page.contains(b)) return;
    const id = b.closest('[data-unit]')?.dataset.unit;
    if (b.dataset.hc) { cards?.show(b,devices()); return; }
    if (cards?.local(b,entity(id))) return;
    if ((b.dataset.fx || b.dataset.fxPreset) && id) {
      const e=entity(id), op=e&&cards?.op(b,e);
      if (op) requestCommand(e,op,b);
      return;
    }
    if (b.dataset.command && id) {
      const e = entity(id);
      if (e) requestCommand(e,b.dataset.command,b);
    } else if (draft && b.dataset.order && id) {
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
      cards?.hide(false);
      showGroup(b.dataset.filter);
      const next = filters.querySelector('[aria-pressed="true"]');
      next?.focus({preventScroll:true});
      next?.scrollIntoView({block:'nearest',inline:'nearest'});
    } else if (pages.contains(b)) {
      showGroup(filter,offset+(b === pages.firstElementChild ? -1 : 1));
    }
  });
  // Keep the input alive through polling. Send just the committed level, never every tick.
  grid.addEventListener('pointerdown', event => {
    const el = event.target;
    if (el.type !== 'range' || el.disabled || !event.isPrimary) return;
    pointer = event.pointerId;
    sliding = el.closest('[data-unit]').dataset.unit;
  });
  grid.addEventListener('input', event => {
    const el = event.target;
    if (el.type !== 'range') return;
    sliding = el.closest('[data-unit]').dataset.unit;
    el.style.setProperty('--level', el.value + '%');
    el.nextElementSibling.textContent = el.value + '%';
  });
  function finishLevel(el, commit) {
    if (!sliding || el?.type !== 'range' || !grid.contains(el) ||
        el.closest('[data-unit]').dataset.unit !== sliding) return;
    const e = entity(sliding);
    sliding = pointer = null;
    if (commit && el.value !== el.defaultValue && e) command(e,'brightness',Number(el.value));
    else {
      grid._html = null;
      render();
    }
  }
  grid.addEventListener('change', event => {
    if (pointer == null) finishLevel(event.target,true);
  });
  function pointerEnd(event) {
    if (pointer !== event.pointerId) return;
    pointer = null;
    const el = [...grid.querySelectorAll('input')].find(n => n.closest('[data-unit]').dataset.unit === sliding);
    if (event.type === 'pointercancel') finishLevel(el,false);
    // Touch WebKit can send input + pointerup without change. Let native change
    // win when present, then deduplicate against the original node and id.
    else setTimeout(() => { if (pointer == null) finishLevel(el,true); },0);
  }
  window.addEventListener('pointerup', pointerEnd, true);
  window.addEventListener('pointercancel', pointerEnd, true);
  window.addEventListener('blur', () => {
    if (sliding || pointer != null) { pointer = sliding = null; grid._html = null; if (opened()) render(); }
  });
  window.matchMedia?.('(orientation: portrait)')?.addEventListener?.('change', () => {
    if (opened()) render();
  });
  grid.addEventListener('focusout', event => {
    if (pointer == null) finishLevel(event.target,true);
  });
  edit.onclick = () => {
    draft = favorites(devices()).map(e => e.entity_id);
    showGroup('常用');
  };
  save.onclick = () => {
    if (!draft?.length) return;
    pins = draft;
    draft = null;
    try { localStorage.setItem(favoritesKey,JSON.stringify(pins)); }
    catch (_) { message('存储不可用，本次使用期间保留排序'); }
    filters.scrollLeft = 0;
    showGroup('常用');
    edit.focus({preventScroll:true});
  };
  function goBack() {
    if (pending) dismiss();
    else if (cards?.scope()) cards.hide();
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
      const scope = pending ? prompt : cards?.scope() || page;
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
