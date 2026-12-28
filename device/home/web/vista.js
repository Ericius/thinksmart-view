/* 窗景 · ThinkSmart View（2026-12-23 Claude r116）
   一张安静的风景照铺满屏幕，时间和天气直接写在上面，其余放在磨砂玻璃上。
   主页的卡片、按钮和各种状态（计时、留言、吃药、播放）还是原来那一份，样子在 vista.css 里改；这里只做三件事：
   1. 挑照片：天气 × 清晨/白天/傍晚/夜里 × 深浅色。照片在 web/vista/，每张都裁过、调过明暗，写字的地方不花（出处见 vista/CREDITS.md）；
   2. 写左上角的时间、日期、天气和下面的预报；
   3. 日历平时收起来，点日期才打开。 */
document.currentScript.mountHomePart = function (part, prepareOnly) {
  'use strict';
  const de = document.documentElement;
  const VER = '1224b';
  // 地方、作者、许可（CC BY / CC BY-SA 必须署名），链接和改动说明在 vista/CREDITS.md
  const FROM = {
    'clear-dawn': ['新西兰·西尔维斯特湖', 'Michal Klajban', 'CC BY-SA 4.0'],
    'clear-day': ['瑞士·圣莫里茨湖', 'Isiwal', 'CC BY-SA 4.0'],
    'clear-dusk': ['冰岛·杰古沙龙冰河湖', 'Kenny Muir', 'CC BY 2.0'],
    'partly-dusk': ['尼泊尔·朗塘', 'Sergey Pesterev', 'CC BY-SA 4.0'],
    'cloudy-day': ['波兰·贝斯基德山', 'Pudelek', 'CC BY-SA 4.0'],
    'cloudy-dusk': ['加拿大·艾萨克湖', 'Trougnouf', 'CC BY 4.0'],
    'rain-day': ['苏格兰·拉斯丘陵', 'Michal Klajban', 'CC BY-SA 4.0'],
    'storm-day': ['老挝·万荣', 'Basile Morin', 'CC BY-SA 4.0'],
    'storm-night': ['突尼斯·加利特岛', 'Atef Ouni', 'CC BY-SA 4.0'],
    'snow-dawn': ['意大利·马尔莫拉达峰', 'Dmitry A. Mottl', 'CC BY-SA 3.0'],
    'snow-day': ['俄罗斯·塔加奈山', 'Евгений774', 'CC BY-SA 4.0'],
    'snow-dusk': ['德国·特鲁帕赫河谷', 'Ermell', 'CC BY-SA 4.0'],
    'snow-night': ['瑞士·楚格老城', 'Roy Egloff', 'CC BY-SA 4.0'],
    'fog-dawn': ['爱沙尼亚·卡凯尔达亚沼泽', 'Abrget47j', 'CC BY-SA 3.0'],
    'fog-day': ['乌克兰·锡涅维尔', 'Rbrechko', 'CC BY-SA 4.0'],
    'fog-dusk': ['法国·孚日山区', 'Thomas Bresson', 'CC BY 3.0']
  };
  const SRC = {
    dawn: 'clear-dawn', sunny: 'clear-day', dusk: 'clear-dusk', night: 'clear-dawn', partly: 'partly-dusk', cloudy: 'cloudy-day', gold: 'cloudy-dusk',
    rain: 'rain-day', wet: 'cloudy-day', storm: 'storm-day', bolt: 'storm-night', peak: 'snow-dawn', snow: 'snow-day', town: 'snow-night', sea: 'fog-dusk', mist: 'fog-dusk',
    ldawn: 'clear-dawn', lsunny: 'clear-day', lpartly: 'partly-dusk', lcloudy: 'fog-day', lfog: 'fog-dawn', lrain: 'rain-day', lsnow: 'snow-day', lwinter: 'snow-dusk'
  };
  // 每种天气 [清晨, 白天, 傍晚, 夜里]。深色用压暗的照片配白字，浅色用提亮的照片配深字
  const PICK = {
    dark: {
      clear: ['dawn', 'sunny', 'dusk', 'night'], partly: ['dawn', 'partly', 'partly', 'night'], cloudy: ['gold', 'cloudy', 'gold', 'wet'],
      rain: ['rain', 'rain', 'rain', 'wet'], storm: ['storm', 'storm', 'bolt', 'bolt'], snow: ['peak', 'snow', 'peak', 'town'], fog: ['sea', 'cloudy', 'sea', 'mist']
    },
    light: {
      clear: ['ldawn', 'lsunny', 'lpartly', 'lsunny'], partly: ['ldawn', 'lpartly', 'lpartly', 'lpartly'], cloudy: ['lcloudy', 'lcloudy', 'lcloudy', 'lcloudy'],
      rain: ['lrain', 'lrain', 'lrain', 'lrain'], storm: ['lrain', 'lrain', 'lrain', 'lrain'], snow: ['lwinter', 'lsnow', 'lwinter', 'lsnow'], fog: ['lfog', 'lcloudy', 'lfog', 'lfog']
    }
  };
  const PER = { dawn: 0, day: 1, dusk: 2, night: 3 };
  // 天气的细线图标，和照片上的字一个分量
  const WX = {
    sun: '<circle cx="12" cy="12" r="4.3"/><path d="M12 2.800v2M12 19.200v2M2.800 12h2M19.200 12h2M5.500 5.500l1.400 1.400M17.100 17.100l1.400 1.400M18.500 5.500l-1.400 1.400M6.900 17.100l-1.400 1.400"/>',
    moon: '<path d="M19.500 14.300A8 8 0 0 1 9.700 4.500a8 8 0 1 0 9.800 9.800z"/>',
    cloud: '<path d="M7 18a4.200 4.200 0 0 1-.4-8.400A5.700 5.700 0 0 1 17.600 11 3.600 3.600 0 0 1 17 18z"/>',
    partly: '<path d="M8.500 19a3.600 3.600 0 0 1-.3-7.200A4.900 4.900 0 0 1 17.600 13 3 3 0 0 1 17.200 19z"/><path d="M13.500 5.500a4 4 0 0 1 5.300 5.300M16 1.800v1.400M21.800 7.600h-1.400M20.100 3.500l-1 1"/>',
    partlyN: '<path d="M8.500 19a3.600 3.600 0 0 1-.3-7.200A4.900 4.900 0 0 1 17.600 13 3 3 0 0 1 17.200 19z"/><path d="M12.500 5.200A5 5 0 0 0 18.900 9.300 5 5 0 1 0 12.500 5.200z"/>',
    rain: '<path d="M7 14.500a4 4 0 0 1-.3-8A5.500 5.500 0 0 1 17.300 8 3.300 3.300 0 0 1 17 14.500"/><path d="M8.500 17.500l-1 3M12.500 17.500l-1 3M16.500 17.500l-1 3"/>',
    thunder: '<path d="M7 14.500a4 4 0 0 1-.3-8A5.500 5.500 0 0 1 17.300 8 3.300 3.300 0 0 1 17 14.500"/><path d="M12.800 12.500l-3 4.500h4l-2.600 4.500"/>',
    snow: '<path d="M7 14.500a4 4 0 0 1-.3-8A5.500 5.500 0 0 1 17.300 8 3.300 3.300 0 0 1 17 14.500"/><path d="M8 18.500v.01M12 17v.01M12 21v.01M16 18.500v.01" stroke-width="2.800"/>',
    fog: '<path d="M7 13.500a3.800 3.800 0 0 1-.2-7.600A5.300 5.300 0 0 1 17 7.500a3.100 3.100 0 0 1 .4 6"/><path d="M4 17h16M7 20.500h10"/>',
    dust: '<path d="M3 9h11a2.700 2.700 0 1 0-2.600-3.500M3 14h15a2.700 2.700 0 1 1-2.600 3.500M3 19h7"/>'
  };
  const line = (d, cls = '') => `<svg class="vs-i${cls ? ' ' + cls : ''}" viewBox="0 0 24 24" aria-hidden="true">${d}</svg>`;
  const wxLine = (code, cls) => line(WX[wKind(code)] || WX.cloud, cls);
  const CAL = '<rect x="4" y="5" width="16" height="15" rx="3"/><path d="M8 3v4M16 3v4M4 10h16"/>';
  const BACK = '<path d="M14.500 5l-7 7 7 7"/>';

  let on = false, root = null, scene = '', want = '', force = null, failed = '', retryAt = 0;
  const one = s => root.querySelector(s);
  const desk = document.querySelector('.wrap'), weatherPage = $('wpage');
  const light = () => de.getAttribute('data-theme') === 'light';
  const tall = () => innerHeight > innerWidth;
  const url = f => `/vista/${f}.webp?v=${VER}`;

  function kind() {
    if (force && force.kind) return force.kind;
    const w = pluginOn('weather') && lastWeatherBase, code = w && w.now ? w.now.icon : null;
    return { sun: 'clear', moon: 'clear', partly: 'partly', partlyN: 'partly', cloud: 'cloudy', rain: 'rain', thunder: 'storm', snow: 'snow', fog: 'fog', dust: 'fog' }[code == null ? 'sun' : wKind(code)] || 'cloudy';
  }
  function period() {
    if (force && force.period) return force.period;
    const d = new Date(), m = d.getHours() * 60 + d.getMinutes(), s = typeof sunTimes === 'undefined' ? null : sunTimes;
    const rise = s ? s.rise : 400, set = s ? s.set : 1040;
    if (m < rise) return m >= rise - 60 ? 'dawn' : 'night';
    if (m >= set) return m < set + 40 ? 'dusk' : 'night';
    return m < rise + 80 ? 'dawn' : (m > set - 80 ? 'dusk' : 'day');
  }
  const pick = () => (force && force.name) || (PICK[light() ? 'light' : 'dark'][kind()] || PICK.dark.cloudy)[PER[period()]];

  // 照片先在后台解码好，再连同它的磨砂版一起换上，不闪白
  let activeGlass = null, pending = null, fadeTimer = 0, layoutFrame = 0, keepFrame = 0, kept = [], keptFor = '';
  const sceneKey = () => pick() + (tall() ? '-p' : '-l');
  function drop(img) {
    img.onload = img.onerror = null;
    img.removeAttribute('src');
    img.remove();
  }
  function cancelPending() {
    const task = pending;
    pending = null;
    want = '';
    if (task) task.cancel();
  }
  part.cleanup(cancelPending);
  function prepare(key) {
    cancelPending();
    want = key;
    const pic = new Image(), glass = new Image();
    return new Promise(resolve => {
      const task = pending = { cancel: () => finish(false) };
      const deadline = setTimeout(() => finish(false), 4500);
      let settled = false;
      function finish(ok) {
        if (settled) return;
        settled = true;
        clearTimeout(deadline);
        if (pending === task) {
          pending = null;
          want = '';
          if (!ok) { failed = key; retryAt = Date.now() + 5000; }
        }
        pic.onload = pic.onerror = glass.onload = glass.onerror = null;
        if (!ok) { drop(pic); drop(glass); }
        resolve(ok ? { key, pic, glass } : null);
      }
      function ready(img, file) {
        img.src = url(file);
        if (img.decode) return img.decode();
        return new Promise((ok, no) => { img.onload = ok; img.onerror = no; });
      }
      Promise.all([ready(pic, key), ready(glass, key + '-g')]).then(() => finish(true), () => finish(false));
    });
  }
  function present(pair) {
    const { pic, key } = pair, first = !scene;
    scene = key;
    failed = '';
    // Limit inherited style invalidation to the two surfaces using these images.
    weatherPage.style.setProperty('--vs-photo', `url(${url(key)})`);
    for (const el of [desk, weatherPage]) el.style.setProperty('--vs-glass', `url(${url(key + '-g')})`);
    if (activeGlass) drop(activeGlass);
    activeGlass = pair.glass;
    const box = one('.vs-bg');
    pic.className = first ? 'vs-ph in' : 'vs-ph in vs-fade';
    pic.alt = '';
    clearTimeout(fadeTimer);
    while (box.children.length > 1) drop(box.firstElementChild);
    if (box.lastElementChild) {
      box.lastElementChild.onanimationend = null;
      box.lastElementChild.classList.remove('vs-fade');
    }
    box.appendChild(pic);
    if (!first) {
      const finishFade = () => {
        pic.onanimationend = null;
        clearTimeout(fadeTimer);
        if (pic.previousElementSibling) drop(pic.previousElementSibling);
        pic.classList.remove('vs-fade');
      };
      pic.onanimationend = finishFade;
      fadeTimer = setTimeout(finishFade, 1200);
    }
    const f = FROM[SRC[key.slice(0, -2)]];
    setText(one('.vs-cred'), f ? `${f[0]}　摄影 ${f[1]}，${f[2]}` : '');
  }
  function paint() {
    if (!on) return;
    const key = sceneKey();
    if (key === want) return;
    if (key === scene || (key === failed && Date.now() < retryAt)) return cancelPending();
    prepare(key).then(pair => {
      if (!pair) return;
      if (on && key === sceneKey() && !pending) present(pair);
      else { drop(pair.pic); drop(pair.glass); }
    });
  }

  // 六张内页底图随方向、配色准备，主图切换和天气轮询不会重新计时或抢占它们。
  function clearKept() {
    kept.forEach(drop);
    kept = [];
    keptFor = '';
  }
  function keep(retry = true) {
    const now = (light() ? 'l' : 'd') + (tall() ? 'p' : 'l');
    if (!on || keptFor === now || keepFrame) return;
    const css = getComputedStyle(de);
    const urls = ['msg', 'time', 'tool', 'muse', 'days', 'run'].map(k =>
      /url\(["']?([^"')]+)/.exec(css.getPropertyValue('--pg-' + k))?.[1]);
    // WebKit can report empty custom properties for a newly enabled stylesheet.
    // Keep the last complete set until all six current URLs are available.
    if (urls.some(u => !u)) {
      if (retry) keepFrame = requestAnimationFrame(() => { keepFrame = 0; keep(false); });
      return;
    }
    const next = urls.map(src => {
      const img = new Image();
      img.decoding = 'async';
      img.src = src;
      return img;
    });
    clearKept();
    kept = next;
    keptFor = now;
  }

  const hm = m => `${Math.floor(m / 60)}:${pad(Math.round(m) % 60)}`;
  function weatherLine(w) {
    const n = w.now || {}, bits = [];
    const air = w.air && w.air.aqi ? String(w.air.category || '') : '';
    if (air) bits.push(air.length > 1 ? air : '空气' + air);
    const s = sunTimes, d = new Date(), m = d.getHours() * 60 + d.getMinutes();
    if (s) bits.push(m < s.rise ? `${hm(s.rise)} 日出` : m < s.set ? `${hm(s.set)} 日落` :
      s.next != null ? `明早 ${hm(s.next)} 日出` : '已日落');
    return `${wxLine(n.icon, 'big')}<b class="num">${esc(n.temp ?? '--')}°</b><span>${esc(wxCondition(w))}</span>${bits.map(x => `<i></i><span class="num">${esc(x)}</span>`).join('')}${wxOld(w.updated) ? '<i></i><span class="vs-old">待更新</span>' : ''}`;
  }
  // 横屏只用三日概况；竖屏再用天气详情补齐第 4、5 天。保留已经取得的详情。
  // 超过 3 小时再取一次，取不到就隔 15 分钟再试，不然过一会儿就从 5 天变回 3 天
  let far = null, farTry = null;
  function days(w) {
    const limit = tall() ? 5 : 3;
    const city = homeCityName(), hit = weatherCityMap.get(city);
    // A new location can have the same name. Never append rows from the previous selection.
    if (far && far.generation !== weatherGeneration) far = null;
    if (farTry && farTry.generation !== weatherGeneration) farTry = null;
    if (hit && hit.data && wxDays(hit.data).length > 3) far = { city, data: hit.data, at: hit.at, generation: weatherGeneration };
    const own = far && far.city === city;
    if (limit > 3 && (typeof visible === 'undefined' || visible) && (!own || elapsedSince(far.at) > 10800) && (!farTry || farTry.city !== city || elapsedSince(farTry.at) > 900)) {
      farTry = { city, at: monoNow(), generation: weatherGeneration };
      fetchCityDetail(city, false).then(() => { if (on) update(); }).catch(() => {});
    }
    let a = wxDays(w);
    if (own && a.length < limit) { const last = a.length ? a[a.length - 1].date : ''; a = a.concat(wxDays(far.data).filter(d => d.date > last)); }
    return a.slice(0, limit).map((d, i) => `<button type="button" data-vs="day" data-day="${i}"><small>${esc(fmtDayLabel(d.date, i, w.tz))}</small>${wxLine(d.icon)}<span class="num"><b>${esc(d.max)}°</b> ${esc(d.min)}°</span></button>`).join('');
  }
  function put(el, sigOf, html) { if (el.dataset.sig !== sigOf) { el.dataset.sig = sigOf; el.innerHTML = html; } }

  // 整分钟由主页时钟刷新。两次整分钟之间只约一次最近的到点刷新，不发请求。
  let dueTimer = 0, dueAt = 0;
  function scheduleDue() {
    const now = Date.now();
    let next = Infinity;
    const consider = at => { if (at * 1000 > now) next = Math.min(next, at * 1000); };
    if (visible && st) {
      if (pluginOn('alarms')) consider(vistaNextAlarm(now / 1000)?.at);
      if (pluginOn('messages')) {
        for (const m of st.messages?.recent || []) if (m && !m.fired) consider(m.due);
      }
      if (focusEnabled()) {
        const f = st.study?.focus;
        if (f?.phase) consider(f.ends_at);
        const timer = vistaTimer();
        if (timer && !timer.isSw && timer.t.phase === 'running') consider(now / 1000 + timer.rem);
        if (timer && timer.t.phase === 'done' && st.now > 0) consider(st.now + 90);
      }
      if (sleepEnabled()) consider(sleepNow()?.ends_at);
    }
    if (next - now > 61000) next = 0;
    if (next === dueAt) return;
    clearTimeout(dueTimer);
    dueAt = next;
    if (next) dueTimer = setTimeout(() => {
      dueAt = dueTimer = 0;
      if (!on || !visible || !st) return;
      refreshVistaReminders();
      update();
    }, Math.ceil(next - now));
  }
  function update() {
    if (!on) return;
    scheduleDue();
    paint();
    if (st) renderUpNext();
    const now = new Date();
    setText(one('.vs-time'), $('time').textContent);
    setText(one('.vs-date b'), $('date').textContent);
    const lunar = ($('lunar').firstChild && $('lunar').firstChild.nodeType === 3 ? $('lunar').firstChild.data : '').trim();
    const moon = lunar ? `农历${lunar.replace(/^农历/, '')}` : '';
    setText(one('.vs-date span'), moon);
    const w = pluginOn('weather') ? lastWeatherBase : null;
    toggleCls(de, 'vs-nowx', !pluginOn('weather'));
    toggleCls(de, 'vs-nocal', !pluginOn('calendar'));
    const forecast = w ? days(w) : '';
    toggleCls(de, 'vs-nodays', !forecast);
    put(one('.vs-days'), forecast, forecast);
    if (pluginOn('weather')) {
      const line = w ? weatherLine(w) : `<span>${esc($('wEmpty').textContent || '天气加载中…')}</span>`;
      put(one('.vs-wx'), line, line);
    }
    const a = wxAlert(), badge = one('.vs-alert');
    setDisp(badge, a ? '' : 'none');
    if (a) {
      const full = a.n > 1 ? `${a.short}等 ${a.n} 条` : a.short;
      const level = String(a.color || '').toLowerCase();
      const compact = ['red', 'orange', 'yellow', 'blue'].includes(level);
      const label = compact ? a.short.replace(/[红橙黄蓝]色(?=预警$)/, '') : a.short;
      if (badge.getAttribute('aria-label') !== full) badge.setAttribute('aria-label', full);
      setText(one('.vs-alert span'), label);
      setText(one('.vs-alert em'), a.n > 1 ? `· ${a.n}` : '');
    }
    // 竖屏保留「接下来」及原有卡片宽度。
    const n = $('upNext').children.length;
    const rows = String(Math.min(4, n));
    if (de.dataset.vsUp !== rows) de.dataset.vsUp = rows;
    // 清单固定最多露出四行，更多事项只在卡内滑动。
    const size = n >= 4 ? '1' : '0';
    if (de.dataset.vsDense !== size) de.dataset.vsDense = size;
    listPosition();
    dockFit();
    keep();
    if (de.dataset.vsPane === 'cal') {
      setText(one('.vs-cal .vs-n'), String(now.getDate()));
      setText(one('.vs-cal .vs-w'), `${now.getMonth() + 1}月，${WEEK[now.getDay()]}`);
      setText(one('.vs-cal .vs-l'), moon);
      const next = vistaHolidays(now).filter(x => x.kind === 'off' || x.kind === 'jq').slice(0, 2);
      setText(one('.vs-cal .vs-c'), next.map(x => `${x.days <= 0 ? '今天' : x.days === 1 ? '明天' : `再过 ${x.days} 天`}${x.kind === 'off' ? `放${x.name.replace(/节$/, '')}假` : x.name}`).join('\n'));
    }
  }
  // 仅在还有事项可滑动时显示位置。和卡片分层，防止滚动条跟着文字滑走。
  function listPosition() {
    if (!on) return;
    const list = $('upNext'), track = one('.vs-list-track');
    const scrollable = list.classList.contains('vs-scroll');
    const view = scrollable ? list.clientHeight : 0, total = view ? list.scrollHeight : 0;
    const hide = total <= view;
    if (track.hidden !== hide) track.hidden = hide;
    if (hide) return;
    // 仅在用药刚到点时，滚动最短距离让该行完整可见。不能移动整个页面。
    const dose = list.vsReveal;
    if (dose && dose.parentElement === list) {
      delete list.vsReveal;
      const inset = list.firstElementChild.offsetTop;
      const top = dose.offsetTop - inset;
      const bottom = top + dose.offsetHeight;
      const contentHeight = view - 2 * inset;
      if (top < list.scrollTop) list.scrollTop = top;
      else if (bottom > list.scrollTop + contentHeight) list.scrollTop = bottom - contentHeight;
    }
    const offset = Math.min(total - view, Math.max(0, list.scrollTop));
    const thumb = track.firstElementChild;
    thumb.style.height = (100 * view / total) + '%';
    thumb.style.transform = 'translateY(' + (100 * offset / view) + '%)';
  }
  // 底栏永远一排。竖屏最多平分 9 格，再多就左右滑；哪边还有没露出来的，哪边就淡出（样式按 data-vs-more 走）
  const FIT = 9;
  let backT = 0;
  function dockFit() {
    const d = $('dock'), n = d.querySelectorAll('.app,.qk').length, slide = tall() && n > FIT;
    const cols = String(Math.max(1, n));
    if (d.style.getPropertyValue('--vs-cols') !== cols) d.style.setProperty('--vs-cols', cols);
    if (de.dataset.vsDock !== (slide ? 'slide' : 'fit')) {
      const wasScrolling = de.dataset.vsDock === 'slide';
      de.dataset.vsDock = slide ? 'slide' : 'fit';
      if (wasScrolling) d.scrollLeft = 0;
    }
    dockEdge();
  }
  function dockEdge() {
    if (de.dataset.vsDock !== 'slide') { delete de.dataset.vsMore; return; }
    const d = $('dock'), max = d.scrollWidth - d.clientWidth, x = d.scrollLeft;
    const more = max < 3 ? '' : (x > 2 ? 'l' : '') + (x < max - 2 ? 'r' : '');
    if ((de.dataset.vsMore || '') !== more) { if (more) de.dataset.vsMore = more; else delete de.dataset.vsMore; }
  }
  // 滑开以后放着不动，30 秒后自己回到开头，下一个人看到的还是最常用的那几个
  function dockMoved() {
    dockEdge();
    clearTimeout(backT);
    if (on && $('dock').scrollLeft > 2) backT = setTimeout(() => { if (on) $('dock').scrollTo({ left: 0, behavior: 'smooth' }); }, 30000);
  }
  function wxTab(t) {
    $('wpage').dataset.vsTab = t;
    $('wpage').querySelectorAll('.vs-wxtabs button').forEach(b => b.classList.toggle('on', b.dataset.t === t));
  }
  function pane(name) {
    if (name) de.dataset.vsPane = name; else delete de.dataset.vsPane;
    calLayout();
    update();
  }

  function build() {
    root = part.own(document.createElement('div'));
    root.id = 'tsVista';
    root.innerHTML = `<div class="vs-bg" aria-hidden="true"></div>
<div class="vs-top">
 <button type="button" class="vs-time" data-vs="clock" aria-label="时间，点开世界时钟"></button>
 <button type="button" class="vs-date" data-vs="cal"><b></b><span></span><em class="vs-chip">${line(CAL)}日历</em></button>
 <div class="vs-weather-row">
  <button type="button" class="vs-wx" data-vs="wx"></button>
  <button type="button" class="vs-alert vs-g" data-vs="alert" style="display:none">${line('<path d="M12 4L3 19.500h18z"/><path d="M12 10v4.500M12 17v.4"/>')}<span></span><em></em></button>
 </div>
</div>
<div class="vs-days vs-g"></div>
<span class="vs-list-track" hidden aria-hidden="true"><i></i></span>
<div class="vs-dockbg vs-g" aria-hidden="true"></div>
<div class="vs-cal"><small class="vs-w"></small><b class="vs-n"></b><span class="vs-l"></span><span class="vs-c"></span>
 <div class="vs-btns"><button type="button" class="vs-b on" data-vs="home">${line(BACK)}回主页</button><button type="button" class="vs-b vs-g" data-vs="cd">倒数日</button></div></div>
<div class="vs-cred"></div>`;
    desk.prepend(root);
    root.addEventListener('click', e => {
      const t = e.target && e.target.nodeType === 3 ? e.target.parentElement : e.target;
      const b = t && t.closest ? t.closest('[data-vs]') : null;
      if (!b) return;
      const a = b.dataset.vs;
      if (a === 'clock') { if (pluginOn('worldclock')) openToolPage('worldclock'); }
      else if (a === 'cal') { if (pluginOn('calendar')) pane('cal'); }
      else if (a === 'home') pane('');
      else if (a === 'cd') openCountdownPage();
      else if (a === 'wx') { if (weatherLoaded) { wxTab('h'); openWeatherPage(0); } else refreshWeather(true); }
      else if (a === 'day') { wxTab('d'); openWeatherPage(+b.dataset.day || 0); }
      else if (a === 'alert') openWxAlert();
    });
    // 天气页下面那块：四样内容点标签换着看，别的主题里这排标签不显示
    const wp = $('wpage'), tabs = document.createElement('div');
    part.own(tabs);
    tabs.className = 'vs-wxtabs';
    tabs.innerHTML = [['h', '24 小时'], ['d', '7 天'], ['a', '空气'], ['l', '穿衣出行']].map(([t, n]) => `<button type="button" data-t="${t}">${n}</button>`).join('');
    wp.querySelector('.wp-grid').prepend(tabs);
    tabs.addEventListener('click', e => { const t = e.target && e.target.nodeType === 3 ? e.target.parentElement : e.target; const b = t && t.closest ? t.closest('[data-t]') : null; if (b) wxTab(b.dataset.t); });
    wxTab('h');
    part.on(window, 'resize', () => { if (on) { upSig = ''; update(); } });
    part.on($('upNext'), 'scroll', listPosition, { passive: true });
    part.on($('dock'), 'scroll', () => { if (on) dockMoved(); }, { passive: true });
  }
  function activate(yes, initial) {
    if (yes === on) return;
    on = yes;
    // Only panels with countdown names need the Vista-specific label length.
    let refill = false;
    for (const x of calPanels()) {
      if (x.querySelector('[data-cdid]')) { x.dataset.ok = ''; refill = true; }
    }
    if (calView && refill) calFillAll();
    if (yes) {
      build();
      if (initial) present(initial);
      upSig = '';
      update();
    } else {
      cancelPending();
      clearTimeout(dueTimer);
      dueAt = dueTimer = 0;
      clearKept();
      if (activeGlass) drop(activeGlass);
      activeGlass = null;
      clearTimeout(backT);
      clearTimeout(fadeTimer);
      const fading = root?.querySelector('.vs-fade');
      if (fading) fading.onanimationend = null;
      cancelAnimationFrame(layoutFrame);
      cancelAnimationFrame(keepFrame);
      for (const key of ['vsPane', 'vsUp', 'vsDense', 'vsDock', 'vsMore']) delete de.dataset[key];
      delete $('wpage').dataset.vsTab;
      $('dock').style.removeProperty('--vs-cols');
      weatherPage.style.removeProperty('--vs-photo');
      for (const el of [desk, weatherPage]) el.style.removeProperty('--vs-glass');
      de.classList.remove('vs-nowx', 'vs-nodays', 'vs-nocal');
      scene = upSig = '';
      if (st) renderUpNext();
    }
    if (yes) layoutFrame = requestAnimationFrame(calLayout);
    else if (de.dataset.homeTheme !== 'spectrum') calLayout();
    if (typeof syncMusicVisibility === 'function') syncMusicVisibility();
  }
  async function firstScene() {
    const pair = await prepare(sceneKey());
    // The screen can rotate or receive its first weather reading during decode.
    if (!pair || pair.key === sceneKey()) return pair;
    drop(pair.pic);
    drop(pair.glass);
    return prepare(sceneKey());
  }
  function mount(first) {
    part.cleanup(() => {
      delete window.tsVistaOnState;
      delete window.tsVistaGoHome;
      delete window.tsVistaOpenCalendar;
      delete window.tsVistaDebug;
    });
    window.tsVistaOnState = update;
    window.tsVistaGoHome = () => { if (on && de.dataset.vsPane) pane(''); };
    window.tsVistaOpenCalendar = () => { if (on && pluginOn('calendar')) pane('cal'); };
    window.tsVistaDebug = { scene: x => { force = x || null; paint(); }, now: () => scene };
    const themeObserver = new MutationObserver(() => update());
    themeObserver.observe(de, { attributes: true, attributeFilter: ['data-theme'] });
    part.cleanup(() => themeObserver.disconnect());
    try { activate(true, first); }
    finally { part.cleanup(() => activate(false)); }
  }
  // Pages already open during an update still use the synchronous mount contract.
  if (!prepareOnly) return mount(null);
  return firstScene().then(first => {
    if (!first && de.dataset.homeTheme) throw new Error('窗景底图未就绪');
    return () => mount(first);
  });
};
document.currentScript.mountHomePart.canPrepare = true;
