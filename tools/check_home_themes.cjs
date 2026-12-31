// 桌面端离线回归。需 Node、Playwright（含 WebKit）和 Python 3（含 aiohttp）。
// node tools/check_home_themes.cjs  或  BROWSER=chromium node tools/check_home_themes.cjs
'use strict';
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const playwright = require('playwright');
const device = path.resolve(__dirname, '../device');
const day = time => new Date('2026-06-20T' + time + ':00Z');
const json = data => ({ json: data });
const track = { title: '同名曲', mid: 'a', artist: '甲' };
const music = { playing: true, paused: false, elapsed: 87, duration: 269, track };
const catalog = () => JSON.parse(execFileSync('python3', ['-B', '-c',
  'import json, thinksmart_themes as t; print(json.dumps(t.build_admin_themes_response({})))'
], { cwd: path.join(device, 'system/bin') }));

async function openPage(browser, app, width, handle, framed = false, clock = day('08:26')) {
  const page = await browser.newPage({ viewport: { width, height: width === 390 ? 844 : 800 },
    hasTouch: true, timezoneId: 'UTC', serviceWorkers: 'block' });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.setDefaultTimeout(6000);
  await page.clock.setFixedTime(clock);
  await page.addInitScript(() => {
    window.fieldDraws = 0;
    for (const [ctor, method] of [
      [window.CanvasRenderingContext2D, 'drawImage'],
      [window.WebGLRenderingContext, 'drawArrays']
    ]) {
      if (!ctor) continue;
      const original = ctor.prototype[method];
      ctor.prototype[method] = function (...args) {
        if (this.canvas.classList.contains('field')) window.fieldDraws++;
        return original.apply(this, args);
      };
    }
    window.EventSource = class extends EventTarget {
      constructor(url) { super(); if (url.includes('/api/music/spectrum')) window.spMeter = this; }
      close() { this.closed=true; }
    };
    window.WebSocket = class extends EventTarget { close() {} send() {} };
  });
  await page.route('**/*', async route => {
    const request = route.request();
    const url = new URL(request.url());
    // WebKit routes local image/video blobs through the interception hook too.
    if (url.protocol==='blob:' && url.origin==='http://127.0.0.1:8095') return route.continue();
    if (url.hostname !== '127.0.0.1') return route.abort();
    if (framed && url.port === '8090') {
      const bridge = fs.readFileSync(path.join(device, 'kiosk/web/spectrum_layer.js'), 'utf8');
      return route.fulfill({ contentType: 'text/html', body: `<!doctype html><html class="ts-home">
        <body style="margin:0"><div id="tsVoiceCard"></div><div id="tsHomeLayer">
        <iframe style="width:1280px;height:800px;border:0" src="http://127.0.0.1:8095/"></iframe></div>
        <script>
        window.fromPlayer = [];
        window.webkit = { messageHandlers: { thinksmart: { postMessage(m) {
          if (m.cmd !== 'spectrum') return;
          fromPlayer.push(m);
          if (!m.stop && !window.dropReplies) {
            window.tsSpectrumAck({ seq: m.seq, ok: true, readout: !!m.info && !window.disablePanel });
          }
        } } } };
        ${bridge}</script>` });
    }
    const file = url.pathname.split('/').pop() || 'index.html';
    const dir = file === 'qrcode.js' ? 'kiosk' : file === 'muse-room.js' ? 'home' : app;
    const local = path.join(device, dir, 'web', (url.pathname.match(/^\/(wx|vista)\//) || [, ''])[1], file);
    if (/^[\w.-]+\.(html|js|css|svg|json|png|webp|ttf)$/.test(file)) {
      if (app === 'admin' && file === 'ha_admin.js') {
        const pieces = ['ha_picker.js','ha_controls.js','ha_live.js','ha_console.js','ha_layout.js','ha_sort.js','ha_admin.js'].map(name => fs.readFileSync(path.join(device, 'admin/web', name),'utf8'));
        pieces.unshift(fs.readFileSync(path.join(device, 'home/web/ha_model.js'),'utf8'));
        return route.fulfill({contentType:'application/javascript',body:pieces.join('\n')});
      }
      if (fs.existsSync(local)) return route.fulfill({ path: local });
      if (!url.pathname.includes('/api/')) {
        errors.push(`missing static asset: ${url.pathname}`);
        return route.fulfill({ status: 404, contentType: 'text/plain', body: 'Not Found' });
      }
    }
    const response = await handle(url.pathname, request);
    await route.fulfill(response || json({ ok: true, logged_in: true, plugins: {}, items: [], settings: {} }));
  });
  await page.goto(framed ? 'http://127.0.0.1:8090/' : app === 'admin' ? 'http://127.0.0.1:8097/admin/#themes' : 'http://127.0.0.1:8095/');
  return { page, errors };
}

async function checkHome(browser) {
  const writes = [];
  const state = { ok: true, music, home_theme: { active: 'classic' }, alarms: [],
    plugins: { qqmusic: true, photos: true, weather: true }, messages: { recent: [] } };
  let releaseLyrics, releasePhoto, upcoming = [];
  const nextFrame = () => page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
  const { page, errors } = await openPage(browser, 'home', 1280, async (url, req) => {
    if (url === '/api/home/state') return json(state);
    if (url === '/api/home/music' && req.method() === 'POST') writes.push(req.postDataJSON());
    if (url === '/api/home/music/lyrics') {
      if (state.music.track?.mid === 'b') await new Promise(resolve => { releaseLyrics = resolve; });
      return json({ ok: true, lyrics: [[0, '测试歌词']] });
    }
    if (url === '/api/home/photos') {
      return json({ ok: true, photos: [{ id: 'old', caption: '旧照片' }], settings: { interval: 30 } });
    }
    if (url === '/api/home/photos/file/old') {
      await new Promise(resolve => { releasePhoto = resolve; });
      return { path: path.join(device, 'home/web/wx/clear-day.webp') };
    }
    if (url.includes('calendar')) return json({ month: { days: [] }, today: { coming: upcoming } });
    if (url.includes('weather')) return json({ ok: false });
  });
  const update = async changes => {
    Object.assign(state, changes);
    await page.evaluate(view => { st = view; render(); }, state);
  };
  const theme = async active => {
    await update({ home_theme: { active } });
    await page.waitForFunction(id => document.documentElement.dataset.homeTheme === id, active);
  };
  const hold = async selector => {
    const bar = page.locator(selector);
    await bar.waitFor({ state: 'visible' });
    const r = await bar.boundingBox();
    await page.mouse.move(r.x + r.width * 0.7, r.y + r.height / 2);
    await page.mouse.down();
    return r;
  };
  await page.waitForFunction(() => lrcTimer && $('mLyric').textContent === '测试歌词');
  await page.tap('#dock [data-app=tools]');
  await page.tap('#tlHome');
  assert.equal(await page.evaluate(() => tlOpen()), false, '工具箱返回不应打开世界时钟');

  // 同名歌曲切换时，暂停返回第二首的歌词，清空队列后再放行。
  const response = page.waitForResponse('**/api/home/music/lyrics');
  const request = page.waitForRequest('**/api/home/music/lyrics');
  await update({ music: { ...music, track: { ...track, mid: 'b' } } });
  await request;
  assert.notEqual(await page.locator('#mLyric').textContent(), '测试歌词');
  await update({ music: { track: null, playing: false } });
  releaseLyrics();
  await (await response).finished();
  await nextFrame();
  assert.deepEqual(await page.evaluate(() => homeLyrics), [], '迟到的歌词不能写回空队列');
  await update({ music: { ...music, playing: false, duration: 14976, elapsed: 13844 } });
  await page.waitForFunction(() => {
    const t = $('mThumb').getBoundingClientRect();
    return t.width && Math.abs(t.left + t.width / 2 - $('mFill').getBoundingClientRect().right) < 1;
  });
  await hold('#mBar');
  assert.ok(await page.evaluate(() => mSeekDrag));
  await page.dispatchEvent('#mBar', 'pointerup', { pointerType: 'touch', pointerId: 88, isPrimary: false });
  assert.ok(await page.evaluate(() => mSeekDrag), '第二根手指不能提交进度');
  await page.setViewportSize({ width: 800, height: 1280 });
  await page.waitForFunction(() => !mSeekDrag);
  await page.mouse.up();

  await update({ home_theme: { active: 'spectrum' }, music: { ...music, volume: 42 } });
  await page.waitForFunction(() => window.spMeter && !window.spMeter.closed);
  assert.ok(await page.evaluate(() => !lrcTimer), '光谱打开后不需要经典桌面的歌词定时器');
  await page.evaluate(() => {
    window.failedSource = spMeter;
    failedSource.readyState = 2;
    failedSource.onerror();
  });
  await page.waitForFunction(() => failedSource.closed && spMeter !== failedSource && !spMeter.closed);
  const sp = name => page.locator('#tsSpectrum [data-act=' + name + ']:visible').first();
  const snap = async () => page.evaluate(() => document.querySelector('#tsSpectrum canvas').toDataURL());
  const frame = async vals => {
    await page.evaluate(data => spMeter.onmessage({ data: JSON.stringify(data) }), vals);
    await nextFrame();
  };
  await page.waitForFunction(() => document.querySelector('.l-word span').textContent === '测试歌词');
  const quiet = await snap();
  // 只给重拍，让频段和相位保持不变。比较 20 和 30 帧下同一时刻的实际画面。
  const pulse = await page.evaluate(() => {
    const field = document.querySelector('#tsSpectrum canvas.field');
    const probe = document.createElement('canvas');
    probe.width = probe.height = 64;
    const ctx = probe.getContext('2d');
    const sample = () => {
      ctx.clearRect(0, 0, 64, 64);
      ctx.drawImage(field, 0, 0, 64, 64);
      return ctx.getImageData(0, 0, 64, 64).data;
    };
    const base = sample();
    const raf = window.requestAnimationFrame;
    const clock = Object.getOwnPropertyDescriptor(performance, 'now');
    let start = performance.now();
    let paint;
    try {
      window.requestAnimationFrame = fn => { paint = fn; return -1; };
      Object.defineProperty(performance, 'now', { configurable: true, value: () => start });
      function play(times) {
        spMeter.onmessage({ data: '[0,0,0,1]' });
        const changes = times.map(time => {
          paint(start + time);
          return sample().reduce((sum, x, i) => sum + Math.abs(x - base[i]), 0);
        });
        const before = fieldDraws;
        spMeter.onmessage({ data: '[0,0,0,0]' });
        start += 1000;
        return { changes, still: fieldDraws === before };
      }
      const regular = play([0, 33, 66, 100, 133, 166, 200, 300, 500, 800]);
      const slower = play([0, 50, 100, 150, 200]);
      return { ...regular, slowPeak: slower.changes[2] };
    } finally {
      if (clock) Object.defineProperty(performance, 'now', clock);
      else delete performance.now;
      window.requestAnimationFrame = raf;
    }
  });
  const peak = Math.max(...pulse.changes);
  assert.equal(pulse.changes[3], pulse.slowPeak, '相同时间的重拍形态不应依赖绘制次数');
  assert.ok(pulse.changes[0] > 0 && pulse.changes[0] < peak, '重拍应立即响应并在后续帧逐步展开');
  assert.ok(pulse.changes.at(-1) < peak, '单个重拍应自然回落');
  assert.ok(pulse.still, '静音时保留当前形态，不能突然缩回');
  const ticks = await page.evaluate(async () => {
    const start = fieldDraws;
    spMeter.onmessage({ data: '[0.85,0.5,0.2,1]' });
    for (let i = 0; i < 5; i++) await new Promise(requestAnimationFrame);
    return fieldDraws - start;
  });
  assert.ok(ticks > 1, '两次音频数据之间要根据显示刷新平滑过渡');
  assert.ok(quiet !== await snap(), '重拍应改变光环');
  await frame([0, 0, 0, 0]);
  const idleDraws = await page.evaluate(() => fieldDraws);
  const still = await snap();
  await page.waitForTimeout(300);
  assert.ok(still === await snap(), '没有音乐数据时不能自发跳拍');
  assert.equal(await page.evaluate(() => fieldDraws), idleDraws, '静音后不能继续空绘');
  await frame([.7, .3, .2, .8]);
  await page.waitForTimeout(320);
  const afterGap = await page.evaluate(() => fieldDraws);
  await nextFrame();
  assert.equal(await page.evaluate(() => fieldDraws), afterGap, '停止收包后应自动停绘');
  const ring = await hold('#tsSpectrum .tapring');
  await page.mouse.move(ring.x + ring.width * 0.7 - 26, ring.y + ring.height / 2);
  await page.mouse.up();
  assert.equal(await page.locator('.waveview').getAttribute('data-mode'), 'home', '短滑不应误入沉浸模式');
  await sp('glow').tap();
  await page.waitForSelector('.waveview[data-mode=glow]');
  await sp('home').tap();
  await sp('lines').tap();
  assert.equal(await page.locator('.lyricstage .read').textContent(), '测试歌词');
  await sp('adjust').tap();
  assert.ok(await page.evaluate(() => spMeter.closed), '切离光效页应关闭音频订阅');
  await sp('color').tap();
  await sp('reduce').tap();
  await sp('glow').tap();
  assert.ok(await page.evaluate(() => spMeter.closed), '减少动态效果不订阅音频');
  await sp('adjust').tap();
  await sp('reduce').tap();
  await sp('home').tap();
  await page.waitForFunction(() => !spMeter.closed);
  const band = await hold('#tsSpectrum .band');
  const hint = page.locator('#tsSpectrum .seek-hint');
  assert.ok(await hint.isVisible());
  assert.match(await hint.textContent(), /^3:0[78]$/);
  const cursor = await page.locator('#tsSpectrum .cursor').boundingBox();
  const label = await hint.boundingBox();
  assert.ok(Math.abs(cursor.x - (label.x + label.width / 2)) < 2, '拖动提示应跟随进度指针');
  await page.mouse.move(band.x + band.width * .5, band.y - 88);
  assert.equal(await page.locator('#tsSpectrum .trackline time').first().textContent(), '松手取消');
  assert.ok(!await hint.isVisible());
  await page.mouse.up();
  await hold('#tsSpectrum .band');
  await page.setViewportSize({ width: 1280, height: 800 });
  await nextFrame();
  await page.mouse.up();
  assert.ok(!await hint.isVisible(), '旋转会结束拖动');
  await hold('#tsSpectrum .band');
  await update({ music: { ...music, volume: 42, track: { ...track, mid: 'other' } } });
  await page.mouse.up();
  assert.ok(!await hint.isVisible(), '同名歌曲切换会结束拖动');
  await sp('apps').tap();
  await sp('calendar').tap();
  assert.ok(await page.evaluate(() => calW === $('calView').clientWidth));
  const plugins = state.plugins;
  await update({ plugins: { ...plugins, calendar: false, weather: false, qqmusic: false } });
  assert.equal(await page.locator('.waveview').getAttribute('data-mode'), 'home');
  await sp('apps').tap();
  assert.ok(!await page.locator('.sp-grid').getByText(/^(天气|日历|音乐)$/).count());
  await update({ plugins, music: { ...music, playing:false, paused:true } });
  assert.ok(await page.locator('.sp-grid').getByText('音乐', { exact: true }).isVisible());
  await sp('home').tap();
  assert.ok(await page.evaluate(() => spMeter.closed));
  await update({ music: { track:null, playing:false, volume:40 } });
  assert.equal(await page.locator('.l-title').textContent(), '选一首歌');
  await update({ music: { ...music, volume:40 } });
  await page.waitForFunction(() => !spMeter.closed);
  const beforeLoss = await page.evaluate(() => {
    const canvas = document.querySelector('#tsSpectrum .field');
    const gl = canvas.getContext('webgl');
    if (gl) {
      const ext = gl.getExtension('WEBGL_lose_context');
      if (ext) ext.loseContext();
      else canvas.dispatchEvent(new Event('webglcontextlost'));
    }
    return fieldDraws;
  });
  await page.waitForFunction(() => !!document.querySelector('#tsSpectrum .field').getContext('2d'));
  await frame([.8, .4, .1, 1]);
  assert.ok(await page.evaluate(() => fieldDraws) > beforeLoss, '丢失图形上下文后仍可绘制');
  await theme('classic');
  await nextFrame();
  assert.ok(await page.evaluate(() => spMeter.closed && !document.documentElement.hasAttribute('data-sp-pane')));
  assert.ok(!await page.isVisible('#tsSpectrum'));

  await theme('buddy');
  await page.clock.setFixedTime(day('02:02'));
  await page.evaluate(() => tickClock());
  await page.waitForFunction(() => tsBuddy.state().base === 'sleepy' && $('bdTime').textContent === '02:02');
  await theme('gallery');
  await page.waitForFunction(() => tsGallery.state().night);
  await page.clock.setFixedTime(day('08:26'));
  await page.evaluate(() => tickClock());
  const photo = page.waitForRequest('**/api/home/photos/file/old');
  await update({ photos: { count: 1, rev: 1 }, home_theme: { active: 'gallery', backdrop: 'photos' } });
  await photo;
  await update({ photos: { count: 0, rev: 2 } });
  releasePhoto();
  await nextFrame();
  assert.equal(await page.evaluate(() => tsGallery.state().photoShown || !!document.querySelector('.gal-img')), false);
  assert.doesNotMatch(await page.locator('#galCap').textContent(), /旧照片/);

  // 升级时已有个人倒数日。异步加载窗景、转屏和切回经典都不能等下一次轮询才排对。
  const saved = { plugins: state.plugins, countdowns: state.countdowns, messages: state.messages, timer: state.timer };
  const birthday = { id: 'birthday', title: '妈妈', days: 18, kind: 'yearly_lunar', target_date: '2026-07-08' };
  const withCountdown = { seq: 1, count: 1, top: birthday, today_items: [] };
  await theme('classic');
  await update({ countdowns: withCountdown, plugins: { ...saved.plugins, messages: true, countdown: true, study: true, focus: true } });
  assert.equal(await page.locator('#sCdBox').count(), 1);
  // 窗景：照片、玻璃和数字字体都取得到；点日期换成日历，再点回来；底栏一直是一排，竖屏超过 9 个左右滑；换走以后不留痕迹
  await theme('vista');
  await page.waitForFunction(() => document.querySelector('#tsVista .vs-ph.in'));
  const checkMessageRow = async () => {
    await nextFrame();
    assert.equal(await page.locator('#side #sAll').count(), 1, '横屏窗景须保留完整留言板');
    const board = await page.locator('#side').boundingBox(), player = await page.locator('#musicCard').boundingBox();
    assert.ok(board && player && board.x > player.x + player.width && board.x + board.width <= 1280 &&
      board.y < player.y && board.y + board.height === player.y + player.height, JSON.stringify({ board, player }));
  };
  await checkMessageRow();
  const nextDates = page.locator('#vsActivity .vs-event[data-cd]');
  assert.equal(await page.locator('#upNext').isVisible(), false);
  assert.equal(await page.locator('#tsVista .vs-chip').isVisible(), true);
  assert.ok(await nextDates.isVisible());
  assert.equal(await nextDates.count(), 1);
  assert.match(await nextDates.first().innerText(), /妈妈.*18 天后/s);
  await nextDates.first().tap();
  assert.ok(await page.evaluate(() => cpOpen() && cdSelId === 'birthday'));
  await page.evaluate(() => closeCountdownPage());
  assert.equal(await page.locator('#vsActivity button').count(), 1, '只呈现已有的倒数日');
  const checkIdleBoard = async () => {
    await checkMessageRow();
    assert.equal(await page.locator('#vsActivity').isVisible(), false, '没有进行中事项时整行收起');
    assert.equal(await page.locator('#vsActivity').locator('button').count(), 0);
    const inbox = await page.locator('#vsInbox').boundingBox(), board = await page.locator('#side').boundingBox();
    assert.equal(inbox.height, board.height, '没有占位或空白分隔线');
    const note = await page.locator('#vsInbox :is(.s-empty, .msg-single)').boundingBox();
    const actions = await page.locator('#vsInbox .s-btns').boundingBox();
    assert.ok(note && actions && note.y + note.height <= actions.y, '提醒和留言同时出现时按钮应位于正文下方');
  };
  await update({ countdowns: { count: 1, active_count: 0, top: null, today_items: [] } });
  await checkIdleBoard();
  for (const id of ['sHome', 'sReply']) {
    const button = await page.locator('#' + id).boundingBox();
    assert.deepEqual([button.width, button.height], [265, 58], '留言板保留原有按钮尺寸');
  }
  await page.tap('#dock [data-app=focus]');
  assert.ok(await page.locator('#tpGo').isVisible(), '计时从原来的专注睡眠入口开启');
  await page.tap('#tpHome');
  await update({ checkins: { due_now: 1, pending: 1, total: 1, due_label: '08:20 提醒' } });
  await checkIdleBoard();
  await page.tap('#sAll');
  await page.waitForSelector('#mpTabMsg.on');
  await page.evaluate(() => closeModal());
  await update({ messages: { recent: [{ id: 'preview', at: day('08:20').getTime() / 1000,
    source: 'phone', kind: 'voice', transcript: '早上好，路上注意安全。'.repeat(8) }], unread: 1 },
    alarms: [{ at: day('09:15').getTime() / 1000, label: '出发' }] });
  await checkIdleBoard();
  for (const id of ['sAll', 'sMedBar', 'sReply', 'sMsgQuick']) await page.locator('#' + id).tap({ trial: true });
  await page.locator('#side .vs-soon').tap({ trial: true });
  for (const reminder of [
    { total: 2, pending: 2, due_now: 2, due_label: '08:20 用药提醒（饭前）' },
    { total: 0, next_label: '12月30日 19:00 晚间用药（饭后）' },
  ]) {
    await update({ checkins: reminder });
    await checkIdleBoard();
    const med = page.locator('#vsInbox .vs-med');
    assert.equal(await med.locator('time').innerText(), reminder.total ? '08:20' : '12月30日 19:00');
    assert.equal(await med.locator('small').innerText(), reminder.total ? '饭前' : '饭后');
    assert.ok(await med.evaluate(el => {
      const r = el.getBoundingClientRect();
      return [...el.querySelectorAll('time, small, strong')].every(node => {
        const b = node.getBoundingClientRect();
        return b.width > 0 && b.left >= r.left && b.right <= r.right && b.top >= r.top && b.bottom <= r.bottom && node.scrollWidth <= node.clientWidth;
      });
    }), '横屏闹钟和吃药提醒并列时，时间和用药条件仍然完整');
  }
  const secondTimer = { kind: 'timer', at: day('08:31').getTime() / 1000, label: '蒸蛋' };
  const focusStudy = { focus: { phase: 'focus', minutes: 25, break_minutes: 5, remaining: 600 } };
  await update({ study: focusStudy, alarms: [secondTimer, { at: day('09:10').getTime() / 1000, label: '体检' }],
    checkins: { total: 1, pending: 1, due_now: 1, due_label: '08:20 用药提醒（饭后）' } });
  await checkMessageRow();
  assert.ok(await page.locator('#side.st-focus #vsActivity #sideRingBox').isVisible());
  assert.equal(await page.locator('#vsSoonTime').innerText(), '05:00');
  assert.equal(await page.locator('#vsInbox .vs-soon small').innerText(), '+1');
  assert.ok(await page.evaluate(() => {
    const fields = document.querySelectorAll('#vsInbox :is(.s-meta, .vs-med-info span, .vs-soon b, #vsSoonTime)');
    return fields.length === 4 && [...fields].every(el => el.clientWidth && el.scrollWidth <= el.clientWidth);
  }), '两项计时、用药和语音留言同屏时，四字药名、时间和留言状态应完整');
  const quick = await page.locator('#sMsgQuick').elementHandle();
  await page.clock.setFixedTime(day('08:27'));
  await page.evaluate(() => tickSec());
  assert.equal(await page.locator('#vsSoonTime').innerText(), '04:00');
  assert.ok(await quick.evaluate(el => el === $('sMsgQuick')), '刷新倒计时不替换留言按钮');
  await quick.dispose();
  await page.clock.setFixedTime(day('08:31'));
  await page.evaluate(() => tickSec());
  assert.equal(await page.locator('#vsSoonTime').count(), 0);
  assert.match(await page.locator('#vsInbox .vs-soon').innerText(), /体检/);
  assert.ok(await page.locator('#sideRingTime').isVisible());
  await page.clock.setFixedTime(day('08:26'));
  await update({ alarms: [], messages: saved.messages, checkins: undefined });
  await update({ study: undefined });
  await checkIdleBoard();
  await update({ countdowns: withCountdown });
  await page.setViewportSize({ width: 800, height: 1280 });
  const dates = page.locator('#upNext [data-cd="birthday"]');
  await dates.waitFor();
  assert.equal(await nextDates.isVisible(), false);
  const left = await page.locator('#upNext').boundingBox(), right = await page.locator('#side').boundingBox();
  assert.ok(left.x + left.width < right.x && left.y === right.y && left.height === right.height);
  assert.match(await dates.innerText(), /妈妈.*18/s);
  assert.ok(await page.locator('#side #sAll').isVisible());
  assert.equal(await page.locator('#side .s-med-bar.unset').isVisible(), false);
  await dates.tap();
  assert.ok(await page.evaluate(() => cpOpen() && cdSelId === 'birthday'));
  await page.evaluate(() => closeCountdownPage());
  const newMessage = { id: 'portrait', source: 'phone', at: day('08:25').getTime() / 1000, text: '先休息一下' };
  await update({ study: focusStudy });
  const runRow = page.locator('#upNext [data-go="run"]');
  await runRow.waitFor();
  assert.match(await dates.innerText(), /妈妈.*18 天后/s);
  assert.match(await runRow.innerText(), /专注中.*[0-9]+:[0-9]{2}/s);
  await page.evaluate(() => { window.vistaRunRow = $('upNext').querySelector('[data-go="run"]'); });
  await update({ messages: { unread: 1, recent: [newMessage] }, alarms: [{ at: day('09:00').getTime() / 1000, label: '出门' }] });
  assert.ok(await page.evaluate(() => window.vistaRunRow === $('upNext').querySelector('[data-go="run"]')), '收到留言或闹钟变更不重建专注计时');
  assert.match(await page.locator('#side #sMsg').innerText(), /先休息一下/);
  for (const selector of ['#upNext [data-go="alarms"]', '#upNext [data-go="run"]', '#side #sReply']) {
    await page.locator(selector).tap({ trial: true });
  }
  await dates.tap();
  assert.ok(await page.evaluate(() => cpOpen() && cdSelId === 'birthday'));
  await page.evaluate(() => { closeCountdownPage(); delete window.vistaRunRow; });
  await update({ study: undefined, alarms: [] });
  assert.ok(await dates.isVisible(), '计时结束保留倒数日和右侧未读留言');
  assert.ok(await page.locator('#side #sMsg').isVisible());
  const checkPortrait = async height => {
    await nextFrame();
    const cards = await page.evaluate(() => ['upNext', 'side'].map(id => {
      const r = $(id).getBoundingClientRect();
      return [r.height, r.bottom];
    }));
    assert.deepEqual(cards, [[height, 1004], [height, 1004]], '左右同高，向上最多增加 24 像素');
    assert.equal((await page.locator('#sReply').boundingBox()).height, 54);
    assert.equal(await page.locator('#side #sMedBar, #side .focus-box, #side .vs-event').count(), 0);
    assert.ok(await page.locator('#upNext .un').evaluateAll(nodes => nodes.length > 0 && nodes.every(el => {
      const r = el.getBoundingClientRect(), label = el.querySelector('b'), value = el.querySelector('small');
      return r.height >= 50 && label.clientWidth > 0 && value.offsetHeight > 0 && value.scrollWidth <= value.clientWidth &&
        label.getBoundingClientRect().right <= value.getBoundingClientRect().left && el.scrollWidth <= el.clientWidth;
    })), '清单每项一行，右侧时间完整，长标题只在本行省略');
  };
  const originalDates = await page.evaluate(() => upComing);
  upcoming = [{ kind: 'off', name: '国庆节', days: 103, date: '2026-10-01' }];
  await page.evaluate(dates => { upComing = dates; }, upcoming);
  await update({ messages: saved.messages, countdowns: { top: null, active_count: 0, count: 1, today_items: [] } });
  assert.equal(await page.locator('#upNext [data-clock]').count(), 0);
  assert.match(await page.locator('#upNext').innerText(), /国庆节.*103 天后/s);
  await checkPortrait(216);
  const laterMsg = { id: 'later', due: day('09:45').getTime() / 1000, text: '带好水杯', source: 'phone' };
  await update({ messages: { recent: [laterMsg, { ...laterMsg, id: 'later2', text: '记得出发', due: laterMsg.due + 600 }] } });
  assert.match(await page.locator('#sMsg').innerText(), /带好水杯/);
  assert.doesNotMatch(await page.locator('#upNext').innerText(), /带好水杯/);
  assert.match(await page.locator('#upNext').innerText(), /记得出发/);
  await update({ messages: saved.messages });
  const dose = { due_now: 1, pending: 1, total: 1, due_label: '08:00 早餐提醒（饭后）' };
  await update({ checkins: dose });
  await checkPortrait(216);
  const med = page.locator('#upNext [data-go="checkins"]');
  assert.match(await med.innerText(), /吃药.*饭后.*08:00/s);
  assert.match(await med.getAttribute('aria-label'), /早餐提醒/);
  assert.ok(await page.evaluate(() => {
    const badge = $('ab-messages');
    return badge.textContent === '吃药1' && badge.clientHeight > 0 && badge.scrollHeight <= badge.clientHeight;
  }), '竖屏吃药角标保持一行');
  await med.tap();
  await page.waitForSelector('#mpTabCheckin.on');
  await page.evaluate(() => closeModal());
  await update({ checkins: { total: 0, next_label: '12月31日 23:55 晚间用药（睡前）' } });
  await checkPortrait(216);
  assert.ok(await med.locator('b').evaluate(el => el.scrollWidth <= el.clientWidth), '跨月提醒标题完整');
  assert.match(await med.innerText(), /下次吃药.*睡前.*12月31日 23:55/s);
  const today = Array.from({ length: 4 }, (_, i) => ({ ...birthday, id: 'today-' + i, days: 0, target_date: '2026-06-20' }));
  await update({ checkins: undefined, countdowns: { count: 4, top: today[0], next: today[1], today_items: today } });
  await checkPortrait(240);
  assert.deepEqual(await page.locator('#upNext [data-cd]').evaluateAll(nodes => nodes.map(n => n.dataset.cd)),
    today.map(x => x.id), '当天纪念日全部保留，去除重复项后再补节日');
  const listTrack = page.locator('#tsVista .vs-list-track');
  assert.ok(!await listTrack.isVisible());
  await update({ checkins: dose });
  await checkPortrait(240);
  await nextFrame();
  assert.ok(await med.evaluate(el => {
    const rect = el.getBoundingClientRect(), card = $('upNext').getBoundingClientRect();
    return rect.top >= card.top && rect.bottom <= card.bottom && $('upNext').scrollTop > 0;
  }), '四条全天纪念日之后新到点的吃药提醒要完整滑入卡内');
  await update({ checkins: undefined });
  assert.equal(await page.evaluate(() => $('upNext').scrollTop), 0);
  assert.ok(!await listTrack.isVisible());
  await update({ study: focusStudy, countdowns: withCountdown,
    checkins: { ...dose, due_label: '08:00 ' + '较长的提醒名称'.repeat(6) + '（饭前）' },
    messages: { unread: 1, recent: [{ ...newMessage, kind: 'voice', transcript: '早上出门时记得带好钥匙。'.repeat(6) }] } });
  await checkPortrait(240);
  assert.match(await med.innerText(), /饭前.*08:00/s);
  assert.ok(await page.evaluate(() => {
    const area = id => $(id).getBoundingClientRect();
    return area('sMsg').height <= 78 && area('sMsg').bottom <= area('sReply').top && area('sReply').bottom < area('side').bottom;
  }), '语音留言摘要不能挤出操作按钮');
  for (const sel of ['#sReply', '#sMsgQuick', '#upNext [data-go="checkins"]', '#upNext [data-go="run"]']) {
    await page.locator(sel).tap({ trial: true });
  }
  await update({ alarms: [secondTimer, { at: day('09:10').getTime() / 1000, label: '体检' }] });
  await checkPortrait(240);
  assert.equal(await page.locator('#upNext .un').count(), 5);
  assert.ok(await listTrack.isVisible(), '超过四项时提示可滑动');
  const orderedTitles = () => page.locator('#upNext .un-t b').allTextContents();
  assert.deepEqual(await orderedTitles(), ['吃药提醒', '倒计时 · 蒸蛋', '专注中', '体检', '妈妈']);
  assert.match(await page.locator('#upNext .un').nth(1).innerText(), /倒计时.*蒸蛋.*05:00/s);
  const bottom = page.locator('#upNext .un').last();
  await bottom.scrollIntoViewIfNeeded();
  await bottom.tap({ trial: true });
  assert.ok(await page.evaluate(() => $('upNext').scrollTop > 0));
  await nextFrame();
  assert.ok(await listTrack.evaluate(el => el.firstElementChild.getBoundingClientRect().top > el.getBoundingClientRect().top));
  await page.clock.setFixedTime(day('08:27'));
  await page.evaluate(() => tickSec());
  assert.match(await page.locator('#upNext .un').nth(1).innerText(), /蒸蛋.*04:00/s);
  assert.ok(await page.evaluate(() => $('upNext').scrollTop > 0), '计时刷新不重置滚动位置');
  await bottom.tap();
  assert.ok(await page.evaluate(() => cpOpen() && cdSelId === 'birthday'));
  await page.evaluate(() => closeCountdownPage());
  await page.locator('#upNext .un').nth(3).tap();
  await page.waitForSelector('#mpTabAlarm.on');
  await page.evaluate(() => closeModal());
  await update({ study: undefined, countdowns: null, alarms: [secondTimer], checkins: undefined });
  assert.ok(await page.evaluate(() => vistaClocks && !!secTimer), '只有后台倒计时也需要刷新');
  await page.clock.setFixedTime(day('08:32'));
  await page.evaluate(() => tickSec());
  assert.equal(await page.locator('#upNext [data-clock]').count(), 0);
  assert.equal(await page.evaluate(() => vistaClocks), false);
  // 同一秒到期的闹钟、专注和后台计时一起退场。即使下一次轮询尚未返回也不能留下半张卡。
  const yearEnd = new Date('2026-12-31T23:58:00Z'), midnight = yearEnd.getTime() / 1000 + 120;
  upcoming = [{ kind: 'off', name: '国庆节', days: 274, date: '2027-10-01' }];
  await page.clock.setFixedTime(yearEnd);
  await page.evaluate(dates => { upComing = dates; }, upcoming);
  const stop = midnight - 10;
  const early = { at: stop, label: '关灯' };
  const late = { at: midnight + 1800, label: '喝水' };
  const doseAtNight = { day: '2026-12-31', total: 1, pending: 1, due_now: 0, next_label: '00:20 睡前提醒（睡前）' };
  const tomorrow = { ...birthday, target_date: '2027-01-01', days: 1 };
  await update({ messages: saved.messages, countdowns: { ...withCountdown, top: tomorrow }, checkins: doseAtNight,
    alarms: [late, early, { ...secondTimer, at: stop }],
    study: { focus: { ...focusStudy.focus, ends_at: stop, remaining: 110 } } });
  await checkPortrait(240);
  assert.deepEqual(await orderedTitles(), ['关灯', '倒计时 · 蒸蛋', '专注中', '妈妈', '下次吃药', '喝水']);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.waitForSelector('#vsActivity #sideRingTime');
  await checkMessageRow();
  assert.match(await page.locator('#vsInbox .vs-soon').innerText(), /关灯/);
  await page.setViewportSize({ width: 800, height: 1280 });
  await runRow.waitFor();
  await page.clock.setFixedTime(new Date(stop * 1000));
  await page.evaluate(() => tickSec());
  assert.deepEqual(await orderedTitles(), ['妈妈', '下次吃药', '喝水', '国庆节']);
  assert.equal(await page.locator('#ab-messages').textContent(), '00:30', '闹钟角标跳过已到期的条目');
  assert.ok(!await page.locator('#ab-focus').isVisible());
  assert.ok(!await listTrack.isVisible());
  await update({ study: undefined, countdowns: null, alarms: [late],
    checkins: { total: 0, next_label: '1月1日 00:35 睡前提醒（睡前）' } });
  await checkPortrait(216);
  assert.deepEqual(await orderedTitles(), ['喝水', '下次吃药', '国庆节']);
  await page.clock.setFixedTime(new Date((midnight + 600) * 1000));
  await update({ alarms: [late], checkins: doseAtNight });
  assert.deepEqual(await orderedTitles(), ['下次吃药', '喝水', '国庆节']);
  await update({ checkins: { ...doseAtNight, due_now: 1, due_label: '23:55 晚间用药（饭后）' } });
  assert.deepEqual(await orderedTitles(), ['晚间用药', '喝水', '国庆节']);
  await update({ checkins: null, timer: { mode: 'stopwatch', elapsed: 3, phase: 'running' } });
  assert.deepEqual(await orderedTitles(), ['喝水', '国庆节', '正向计时']);
  await update({ timer: { phase: 'paused', total: 120, remaining: 60 } });
  assert.deepEqual(await orderedTitles(), ['喝水', '国庆节', '倒计时']);
  await update({ timer: saved.timer });
  await page.clock.setFixedTime(day('08:26'));
  await update({ alarms: [] });
  await update({ messages: saved.messages, checkins: undefined, study: undefined, countdowns: null });
  await checkPortrait(216);
  upcoming = originalDates;
  await page.evaluate(savedDates => { upComing = savedDates; }, originalDates);
  await update({ timer: { phase: 'paused', total: 120, remaining: 60 } });
  await runRow.waitFor();
  assert.match(await runRow.innerText(), /已暂停.*1:00/s);
  await theme('classic');
  await page.waitForSelector('#side #sTmrPause');
  assert.equal(await page.locator('#upNext.vs-list').count(), 0);
  await theme('vista');
  await runRow.waitFor();
  assert.equal(await page.locator('#sideRingBox').count(), 0);
  await runRow.tap();
  assert.ok(await page.evaluate(() => tpOpen() && $('tpage').dataset.view === 'run'));
  await page.tap('#trHome');
  assert.equal(await page.locator('#upNext [data-cd]').count(), 0);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.waitForSelector('#vsActivity #sTmrPause');
  assert.equal(await page.locator('#sideRingBox').count(), 1);
  assert.equal(await page.locator('#upNext [data-clock]').count(), 0);
  await update({ timer: saved.timer, countdowns: withCountdown });
  await checkMessageRow();
  await theme('classic');
  assert.equal(await page.locator('#sCdBox').count(), 1);
  await theme('vista');
  await checkMessageRow();
  const note = { id: 'm1', at: day('08:20').getTime() / 1000, source: 'phone', text: '晚饭见' };
  await update({ messages: { recent: [note], unread: 1 } });
  await checkMessageRow();
  assert.match(await page.locator('#sMsg').innerText(), /晚饭见/);
  await update({ messages: { recent: [{ ...note, read_at: note.at + 5 }], unread: 0 } });
  await checkMessageRow();
  await page.tap('#sReply');
  await page.waitForSelector('#mpTabMsg.on');
  await page.evaluate(() => closeModal());
  await update({ messages: saved.messages, timer: { phase: 'paused', total: 120, remaining: 60 } });
  assert.equal(await page.locator('#side.st-tmr').count(), 1);
  assert.ok(await page.locator('#vsActivity #sTmrPause').isVisible());
  await checkMessageRow();
  await page.evaluate(() => { window.timerRing = $('sideRingBox'); });
  await update({ messages: { recent: [note], unread: 1 } });
  assert.match(await page.locator('#vsInbox #sMsg').innerText(), /晚饭见/);
  assert.ok(await page.evaluate(() => !!window.timerRing && window.timerRing === $('sideRingBox')), '新留言不应替换正在运行的计时器');
  await page.tap('#vsInbox #sReply');
  await page.waitForSelector('#mpTabMsg.on');
  await page.evaluate(() => { closeModal(); delete window.timerRing; });
  await update({ messages: saved.messages, timer: saved.timer });
  assert.ok(await nextDates.isVisible(), '结束计时自动恢复倒数日');
  await checkMessageRow();
  await update({ countdowns: { seq: 2, count: 2, top: { ...birthday, kind: 'countup', days: 800, target_date: '2024-04-11' },
    today_items: [{ ...birthday, id: 'today', title: '今天的生日', days: 0, target_date: '2026-06-20' }] } });
  await checkMessageRow();
  assert.equal(await nextDates.count(), 1);
  assert.match(await nextDates.innerText(), /今天的生日.*今天.*\+1/s);
  await update({ countdowns: { ...withCountdown, seq: 3, top: { ...birthday, kind: 'countup', days: 800, target_date: '2024-04-11' } } });
  assert.match(await nextDates.innerText(), /累计 800 天/);
  await update({ countdowns: withCountdown, plugins: { ...state.plugins, messages: false } });
  assert.equal(await page.locator('#sCdBox').count(), 0);
  assert.equal(await nextDates.count(), 1, '关闭留言功能后倒数日仍在卡片上方');
  await update({ timer: { phase: 'paused', total: 120, remaining: 60 } });
  assert.ok(await page.locator('#sTmrPause').isVisible(), '关闭留言时计时控件也应正常挂载');
  assert.equal(await page.locator('#sActMsgBtn').count(), 0);
  assert.ok((await page.locator('#side').boundingBox()).y < (await page.locator('#musicCard').boundingBox()).y);
  await update({ timer: saved.timer });
  await update({ plugins: { ...state.plugins, messages: true, countdown: false } });
  await checkMessageRow();
  assert.equal(await nextDates.count(), 0);
  await checkIdleBoard();
  assert.ok(await page.locator('#tsVista .vs-chip').isVisible());
  await page.tap('#tsVista .vs-date');
  assert.ok(await page.locator('#calCard').isVisible());
  assert.equal(await page.locator('#tsVista [data-vs=cd]').isVisible(), false, '关闭倒数日后，月历不能留有无效入口');
  await page.tap('#tsVista [data-vs=home]');
  await update({ alarms: [{ label: '起床', at: day('09:15').getTime() / 1000 }], plugins: { ...state.plugins, alarms: true } });
  assert.match(await page.locator('#side .vs-soon').innerText(), /09:15.*起床/s);
  await page.tap('#side .vs-soon');
  await page.waitForSelector('#mpTabAlarm.on');
  await page.evaluate(() => closeModal());
  await update({ ...saved, alarms: [] });
  assert.equal(await page.locator('#side .vs-soon').count(), 0);
  await page.evaluate(() => {
    lastWeatherBase = { tz: 'UTC', city: '测试', updated: Date.now() / 1000, now: { temp: -3, icon: 100 },
      daily: Array.from({ length: 5 }, (_, i) => ({ date: '2026-06-' + (20 + i), icon: 100, max: -11, min: -22 })) };
    weatherLoaded = true;
    tsVistaOnState();
  });
  const forecast = page.locator('#tsVista .vs-days');
  assert.equal(await forecast.locator('button').count(), 3);
  const rect = await forecast.boundingBox();
  const player = await page.locator('#musicCard').boundingBox(), board = await page.locator('#side').boundingBox();
  assert.ok(rect && rect.x === player.x && rect.width === player.width && rect.y + rect.height === player.y, '三日天气和播放器无间隙、无触控重叠');
  assert.ok(await page.evaluate(() => {
    const backdrop = getComputedStyle(document.querySelector('#tsVista .vs-days'), '::before');
    const player = getComputedStyle($('musicCard'));
    return parseFloat(backdrop.height) === $('side').offsetHeight && backdrop.pointerEvents === 'none' &&
      player.backgroundImage === 'none' && player.boxShadow === 'none';
  }), '两块内容共用整张玻璃背景');
  for (const id of ['mPlay', 'mPrev', 'mNext']) await page.locator('#' + id).tap({ trial: true });
  assert.equal(rect.y, board.y, '右侧卡片顶端与三日预报对齐');
  const conditions = await page.locator('#tsVista .vs-wx').boundingBox();
  const vistaDock = await page.locator('#dock').boundingBox();
  assert.deepEqual(rect, { x: 32, y: 440, width: 612, height: 92 });
  assert.deepEqual(player, { x: 32, y: 532, width: 612, height: 140 });
  assert.deepEqual(board, { x: 660, y: 440, width: 588, height: 232 });
  assert.ok(conditions && board.y - (conditions.y + conditions.height) >= 62, '天气概况与底部卡片之间留出风景');
  assert.equal(vistaDock.y - (board.y + board.height), 20, '卡片与应用栏保留原间距');
  assert.equal(vistaDock.y + vistaDock.height, 792, '横屏底部留出 8 像素');
  assert.ok(await page.locator('#dock .app, #dock .qk').evaluateAll(items =>
    items.length > 0 && items.every(item => item.getBoundingClientRect().height === 100)), '底栏保留原触控高度');
  for (const [id, size] of [['mArt', 112], ['mPrev', 56], ['mPlay', 84], ['mNext', 56]]) {
    const bounds = await page.locator('#' + id).boundingBox();
    assert.deepEqual([bounds.width, bounds.height], [size, size], id + ' 保留原尺寸');
  }
  assert.ok(await forecast.locator('button').evaluateAll(days => days.every(day => {
    const icon = day.querySelector('svg').getBoundingClientRect();
    const date = day.querySelector('small').getBoundingClientRect();
    const temps = day.querySelector('.num').getBoundingClientRect();
    return Math.max(icon.top, date.top) < Math.min(icon.bottom, date.bottom) &&
      temps.top >= Math.max(icon.bottom, date.bottom) && day.clientHeight >= 48 &&
      day.scrollWidth <= day.clientWidth && day.scrollHeight <= day.clientHeight;
  })), '三天各占一列，图标和日期在上行，高低温在下行');
  assert.equal(board.y + board.height, player.y + player.height, '右侧卡片底端与音乐对齐');
  await page.setViewportSize({ width: 800, height: 1280 });
  await page.waitForFunction(() => !document.getElementById('vsActivity') && document.querySelectorAll('.vs-days button').length === 5);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.waitForFunction(() => document.querySelectorAll('.vs-days button').length === 3);
  await forecast.locator('button').last().tap();
  assert.ok(await page.evaluate(() => $('wpage').classList.contains('show') && wpDayIdx === 2 && $('wpage').dataset.vsTab === 'd'));
  await page.evaluate(() => { closeWeatherPage(); lastWeatherBase = null; weatherLoaded = false; tsVistaOnState(); });
  assert.equal(await page.locator('#tsVista .vs-time').textContent(), '08:26');
  assert.match(await page.locator('#tsVista .vs-cred').textContent(), /摄影 .+，CC BY/);
  assert.ok(await page.evaluate(async () => (await document.fonts.load('100px "TS Vista"', '08:26')).length));
  await page.tap('#tsVista .vs-date');
  await page.waitForFunction(() => document.documentElement.dataset.vsPane === 'cal' && $('calCard').getBoundingClientRect().height > 400);
  assert.deepEqual(await page.locator('#dock').boundingBox(), vistaDock, '切换日历时保持底栏位置');
  await page.tap('#tsVista [data-vs=home]');
  assert.equal(await page.evaluate(() => document.documentElement.dataset.vsPane), undefined);
  const rows = () => page.evaluate(() => new Set([...$('dock').querySelectorAll('.app,.qk')].map(e => Math.round(e.getBoundingClientRect().top))).size);
  assert.equal(await rows(), 1);
  await page.setViewportSize({ width: 800, height: 1280 });
  await page.waitForFunction(() => /-p\.webp/.test(getComputedStyle(document.querySelector('#wpage')).backgroundImage));
  assert.equal(await rows(), 1);
  // 竖屏的底栏：9 个以内平分；多了就左右滑，边上露出半个、淡出，滑到头两边留白一样
  const dock = () => page.evaluate(() => {
    const d = $('dock'), b = [...d.querySelectorAll('.app,.qk')].map(e => e.getBoundingClientRect()), s = d.getBoundingClientRect();
    return { n: b.length, ...document.documentElement.dataset, room: d.scrollWidth - d.clientWidth, first: Math.round(b[0].left - s.left), last: Math.round(s.right - b.at(-1).right),
      cut: b.some(r => r.left < s.right - 20 && r.right > s.right + 20) };
  });
  const extra = on => update({ plugins: { ...state.plugins, muse: on, market: on, server: on, tutor: on, photos: true, qqmusic: true } });
  await extra(true);
  const many = await dock();
  assert.ok(many.n > 9 && many.vsDock === 'slide' && many.vsMore === 'r' && many.room > 50 && many.cut && many.first === 10, JSON.stringify(many));
  assert.equal(await rows(), 1);
  await page.evaluate(() => { $('dock').scrollLeft = 9999; });
  await page.waitForFunction(() => document.documentElement.dataset.vsMore === 'l');
  assert.equal((await dock()).last, 10);
  await extra(false);
  const few = await dock();
  assert.ok(few.n <= 9 && few.vsDock === 'fit' && !few.vsMore && few.room === 0 && few.first === few.last, JSON.stringify(few));
  assert.equal(await rows(), 1);
  const missing = await page.evaluate(async () => {
    const css = getComputedStyle($('wpage')), bad = [];
    const glass = css.getPropertyValue('--vs-glass');
    if (!glass || glass !== getComputedStyle($('musicCard')).getPropertyValue('--vs-glass')) bad.push('musicCard');
    for (const k of ['photo', 'glass', 'pg-msg', 'pg-time', 'pg-tool', 'pg-muse', 'pg-days', 'pg-run']) {
      const u = /url\(["']?([^"')]+)/.exec(css.getPropertyValue(k.startsWith('pg') ? '--' + k : '--vs-' + k));
      if (!u || !(await fetch(u[1])).ok) bad.push(k);
    }
    return bad;
  });
  assert.deepEqual(missing, [], '每一页的底图都要取得到');
  await page.setViewportSize({ width: 1280, height: 800 });
  await theme('classic');
  await nextFrame();
  assert.ok(!await page.isVisible('#tsVista'));
  assert.ok(await page.isVisible('#time'));
  assert.deepEqual(writes, [], '取消拖动和切换主题都不应向播放器发送指令');
  assert.deepEqual(errors, []);
  await page.close();
}

async function checkVistaWake(browser) {
  const start = new Date('2026-12-31T23:58:00Z'), ts = start.getTime() / 1000;
  const old = { id: 'dec', title: '年末聚会', days: 0, target_date: '2026-12-31' };
  const first = { id: 'jan', title: '迎新年', days: 1, target_date: '2027-01-01' };
  const morning = { id: 'next', label: '喝水', at: ts + 1800 };
  const checks = { day: '2026-12-31', total: 1, pending: 1, due_now: 0, next_label: '00:20 晚间用药（睡前）' };
  const initial = { ok: true, now: ts, home_theme: { active: 'vista' },
    plugins: { focus: true, sleep: true, messages: true, alarms: true, checkins: true, countdown: true },
    countdowns: { active_count: 2, top: old, next: first, today_items: [old] }, checkins: checks,
    alarms: [{ id: 'past', label: '关灯', at: ts + 20 }, morning],
    messages: { recent: [{ id: 'due', source: 'phone', due: ts + 55, text: '出发' }] },
    music: { sleep_session: { label: '雨声', remaining: 90, ends_at: ts + 90 }, sleep: { mode: 'time', remaining: 90, total: 10 } },
    study: { focus: { phase: 'focus', remaining: 55, ends_at: ts + 55, minutes: 5 } } };
  let state = initial, count = 0, block;
  const { page, errors } = await openPage(browser, 'home', 1280, async url => {
    if (url === '/api/home/state') {
      count++;
      const reply = state;
      if (block) await block;
      return json(reply);
    }
    if (url.includes('calendar')) return json({ month: { days: [] }, today: { coming: [
      { name: '小寒', kind: 'jq', days: 6, date: '2027-01-05' }] } });
    if (url.includes('weather')) return json({ ok: false });
  }, true, start);
  const frame = page.frames().find(f => f.url().startsWith('http://127.0.0.1:8095/'));
  const signal = data => page.evaluate(msg => document.querySelector('iframe').contentWindow.postMessage(
    { ts: 'home', ...msg }, 'http://127.0.0.1:8095'), data);
  const rotate = portrait => page.locator('iframe').evaluate((el, tall) => {
    el.style.width = tall ? '800px' : '1280px';
    el.style.height = tall ? '1280px' : '800px';
  }, portrait);
  await frame.waitForSelector('#tsVista .vs-ph.in');
  await rotate(true);
  await frame.waitForSelector('#upNext.vs-scroll');
  const rows = frame.locator('#upNext .un-t b');
  assert.match(await frame.locator('#upNext').innerText(), /年末聚会.*关灯.*倒计时.*睡眠中.*迎新年/s);
  // 休眠前发出的响应卡住。保持 iframe 可见，仅从设备叠层发送熄屏/唤醒通知。
  await frame.waitForFunction(() => !pollBusy);
  let releaseOld, releaseNew;
  block = new Promise(resolve => { releaseOld = resolve; });
  const oldReq = page.waitForRequest('**/api/home/state');
  await frame.evaluate(() => { void poll(); });
  await oldReq;
  await signal({ screenBlank: true });
  await frame.waitForFunction(() => ntBlanked);
  const before = count;
  block = new Promise(resolve => { releaseNew = resolve; });
  state = { ...initial, now: ts + 720, alarms: [morning, { id: 'fresh', label: '新闹钟', at: ts + 800 }],
    music: {}, study: {}, messages: { recent: [] }, countdowns: { top: { ...first, days: 0 }, active_count: 1 } };
  await page.clock.setFixedTime(new Date((ts + 720) * 1000));
  const newReq = page.waitForRequest('**/api/home/state');
  await signal({ screenWake: true });
  await frame.waitForFunction(() => document.querySelector('.vs-time').textContent === '00:10');
  await newReq;
  assert.deepEqual(await rows.allTextContents(), ['迎新年', '下次吃药', '喝水', '小寒']);
  assert.match(await frame.locator('#upNext').innerText(), /迎新年.*今天.*00:20.*喝水.*今天 00:28.*小寒.*4 天后/s);
  assert.equal(await frame.locator('#ab-messages').textContent(), '00:28');
  assert.ok(!await frame.locator('#ab-focus').isVisible());
  await rotate(false);
  await frame.waitForSelector('#vsActivity .vs-event');
  assert.match(await frame.locator('#vsActivity').innerText(), /迎新年.*今天/s);
  assert.doesNotMatch(await frame.locator('#side').innerText(), /年末聚会|\+1|关灯|出发|睡眠中/);
  releaseNew();
  await frame.waitForFunction(() => $('vsInbox').innerText.includes('新闹钟'));
  releaseOld();
  block = null;
  await rotate(true);
  await frame.waitForSelector('#upNext.vs-list');
  assert.equal(count, before + 1);
  assert.deepEqual(await rows.allTextContents(), ['迎新年', '新闹钟', '下次吃药', '喝水']);
  await signal({ visible: false, saver: true });
  await frame.waitForFunction(() => !visible);
  await page.clock.setFixedTime(new Date('2027-01-01T04:00:00Z'));
  await signal({ visible: true });
  await frame.waitForFunction(() => visible);
  assert.deepEqual(await rows.allTextContents(), ['迎新年', '小寒']);
  assert.ok(!await frame.locator('#tsVista .vs-list-track').isVisible());
  assert.deepEqual(errors, []);
  await page.close();
}

async function checkSpectrumLayer(browser) {
  const state = { ok: true, music: { ...music, volume: 42 }, home_theme: { active: 'spectrum' },
    alarms: [], plugins: { qqmusic: true }, messages: { recent: [] } };
  const { page, errors } = await openPage(browser, 'home', 1280, url => {
    if (url === '/api/home/state') return json(state);
    if (url.includes('lyrics')) return json({ ok: true, lyrics: [[0, '播放测试']] });
    if (url.includes('calendar')) return json({ month: { days: [] }, today: {} });
    if (url.includes('weather')) return json({ ok: false });
  }, true);
  const frame = page.frames().find(f => f.url().startsWith('http://127.0.0.1:8095/'));
  await frame.waitForFunction(() => window.spMeter && !spMeter.closed);
  await frame.evaluate(() => {
    window.thinksmartShell = { spectrum: true };
    window.feed = setInterval(() => spMeter.onmessage({ data: '[0.5,0.3,0.25,0.9]' }), 40);
  });
  const live = mode => page.waitForFunction(m => window.fromPlayer.at(-1)?.mode === m, mode);
  const stopped = () => page.waitForFunction(() => window.fromPlayer.at(-1)?.stop);
  await live('home');
  await page.waitForFunction(() => window.fromPlayer.length >= 5);
  const webControls = visible => frame.waitForFunction(show =>
    ['.trackline time:first-child', '.bars', '.playhead', '.l-word'].every(selector =>
      document.querySelector('#tsSpectrum ' + selector).style.opacity === (show ? '' : '0')), visible);
  await webControls(false);
  await frame.evaluate(() => {
    const t = liveMusicSec();
    homeLyrics = [[0, '播放测试'], [t + 0.5, '第二句'], [t + 16, '第三句']];
  });
  await page.waitForFunction(() => window.fromPlayer.at(-1)?.info?.[3] === '第二句');
  const [box, elapsed, duration, line, next] = await page.evaluate(() => fromPlayer.at(-1).info);
  assert.equal(box.length, 7);
  assert.ok(box.every(x => Number.isInteger(x) && x > 0 && x < 1280));
  assert.ok(elapsed >= 87 && elapsed < duration);
  assert.deepEqual([duration, line, next], [269, '第二句', '第三句']);
  assert.equal(await frame.locator('#tsSpectrum .l-word').getAttribute('aria-label'), line);
  const before = await frame.evaluate(() => fieldDraws);
  const count = await page.evaluate(() => fromPlayer.length);
  await page.waitForFunction(n => window.fromPlayer.length >= n + 6, count);
  assert.equal(await frame.evaluate(() => fieldDraws), before, '接管后网页应停止重复绘制');
  await page.evaluate(() => { window.disablePanel = true; });
  await webControls(true);
  assert.equal(await frame.locator('#tsSpectrum .l-word span').textContent(), line);
  await page.evaluate(() => { window.disablePanel = false; });
  await webControls(false);
  const bar = await frame.locator('#tsSpectrum .band input').boundingBox();
  await page.mouse.move(bar.x + bar.width * .6, bar.y + bar.height / 2);
  await page.mouse.down();
  await webControls(true);
  await frame.locator('#tsSpectrum .seek-hint').waitFor();
  await page.mouse.move(bar.x + bar.width * .6, bar.y - 80);
  await page.mouse.up();
  await webControls(false);
  await page.evaluate(() => document.querySelector('#tsVoiceCard').classList.add('show'));
  await stopped();
  await webControls(true);
  await frame.waitForFunction(n => fieldDraws > n, before);
  await page.evaluate(() => document.querySelector('#tsVoiceCard').classList.remove('show'));
  await live('home');
  await frame.locator('#tsSpectrum .tapring').tap();
  await live('glow');
  assert.equal(await page.evaluate(() => fromPlayer.at(-1).info), null);
  await webControls(true);
  await page.evaluate(() => { window.dropReplies = true; });
  await stopped();
  const resume = await frame.evaluate(() => fieldDraws);
  await frame.waitForFunction(n => fieldDraws > n, resume);
  await frame.evaluate(() => {
    clearInterval(window.feed);
    spMeter.onmessage({ data: '[0,0,0,0]' });
  });
  assert.deepEqual(errors, []);
  await page.close();
}

async function checkStore(browser, width) {
  const data = catalog();
  data.themes.find(t => t.id === 'vista').dock_slots.forEach(s => { s.visible = true; });   // 插件全开，按钮最多的时候
  const { page, errors } = await openPage(browser, 'admin', width, (url, req) => {
    if (url !== '/admin/api/themes') return;
    if (req.method() === 'POST') {
      const body = req.postDataJSON();
      if (body.theme_id) Object.assign(data.themes.find(t => t.id === body.theme_id), body);
      if (body.active_theme) {
        data.active_theme = body.active_theme;
        for (const t of data.themes) t.active = t.id === data.active_theme;
      }
    }
    return json(data);
  });
  await page.locator('[data-theme-card=spectrum]').waitFor();
  assert.deepEqual(await page.locator('[data-theme-card]').evaluateAll(a => a.map(x => x.dataset.themeCard)),
    ['classic', 'vista', 'gallery', 'buddy', 'spectrum'], '正在用的排第一，新主题排第二');
  await page.tap('button[data-theme-open=spectrum]');
  await page.tap('[data-ts-gview=clock]');
  assert.equal(await page.locator('#themeDockPreview[data-key=spectrum-1]').count(), 1);
  assert.ok(await page.locator('#themeDockLive').evaluate(strip => {
    const rect = strip.getBoundingClientRect();
    return !rect.width || [...strip.querySelectorAll('.ts-sp-grid span')].every(tile => {
      const r = tile.getBoundingClientRect();
      return r.top >= rect.top && r.bottom <= rect.bottom && r.height > 15;
    });
  }), '手机排序预览要显示完整的应用网格');
  await page.tap('[data-ts-gview=tap]');
  const size = await page.locator('#themeDockPreview .ts-sp-grid span').count();
  await page.tap('[data-dock-hide=music]');
  assert.equal(await page.locator('#themeDockPreview .ts-sp-grid span').count(), size - 1);
  await page.tap('[data-dock-hide=music]');
  await page.tap('#btnThemeBack');

  // 窗景：图标按大屏的排法摆在玻璃上，一直是一排；竖屏超过 9 个露出半个，正在挪的那个跟着露出来，关到 9 个以内平分
  await page.tap('button[data-theme-open=vista]');
  await page.tap('[data-ts-orient=port]');
  const tiles = () => page.locator('#themeDockPreview').evaluate(scr => {
    const box = scr.querySelector('.ts-vs-dock'), s = box.getBoundingClientRect(), own = [...scr.querySelectorAll('.ts-vs-tile')], all = own.map(e => e.getBoundingClientRect()), hl = own.find(e => e.classList.contains('hl'));
    const inside = r => r.left >= s.left - 1 && r.right <= s.right + 1 && r.top >= s.top - 1 && r.bottom <= s.bottom + 1;
    return { n: all.length, rows: new Set(all.map(r => Math.round(r.top))).size, inside: all.every(inside), more: box.className.slice(10).trim(), hl: hl && hl.dataset.vsId, seen: !!hl && inside(hl.getBoundingClientRect()) };
  });
  await page.waitForTimeout(400);
  const full = await tiles();
  assert.ok(full.n > 9 && full.rows === 1 && !full.inside && full.more === 'r', JSON.stringify(full));
  await page.tap('.ts-dock-row[data-dock-id=settings] .ts-dock-name');
  await page.waitForTimeout(400);
  const end = await tiles();
  assert.ok(end.hl === 'settings' && end.seen && end.more === 'l', JSON.stringify(end));
  for (const id of ['photos', 'focus', 'server', 'tutor', 'muse', 'tools']) {
    if (await page.locator('[data-dock-hide=' + id + '][aria-checked=true]').count()) await page.tap('[data-dock-hide=' + id + ']');
  }
  await page.waitForTimeout(400);
  const few = await tiles();
  assert.ok(few.n <= 9 && few.rows === 1 && few.inside && !few.more, JSON.stringify(few));
  await page.evaluate(() => closeThemeDetail(true));
  await page.tap('button[data-theme-open=gallery]');
  await page.tap('[data-dock-hide=music]');
  for (const selector of ['[data-ts-backdrop=weather]', '#btnThemeActivate', '#btnThemeDockSave']) {
    const response = page.waitForResponse(r => r.url().endsWith('/admin/api/themes') && r.request().method() === 'POST');
    await page.tap(selector);
    await response;
    await page.waitForFunction(() => !_themeBusy);
    assert.deepEqual(await page.evaluate(() => _themeDraftHidden), ['music']);
    assert.equal(await page.evaluate(() => _themeHasUnsaved()), selector !== '#btnThemeDockSave');
  }
  assert.deepEqual(data.themes.find(t => t.id === 'gallery').dock_hidden, ['music']);
  assert.deepEqual(errors, []);
  await page.close();
}

(async () => {
  const engine = process.env.BROWSER || 'webkit';
  const browser = await playwright[engine].launch({ executablePath: process.env.BROWSER_PATH });
  try {
    await checkHome(browser);
    await require('./check_ha_dock.cjs')(browser, openPage);
    await require('./check_ha_panel.cjs')(browser, openPage);
    await require('./check_ha_picker.cjs')(browser, openPage);
    await require('./check_ha_cards.cjs')(browser, openPage);
    await require('./check_ha_layout.cjs')(browser, openPage);
    await require('./check_ha_resilience.cjs')(browser, openPage);
    await require('./check_ha_features.cjs')(browser, openPage);
    await require('./check_ha_console.cjs')(browser, openPage);
    await require('./check_ha_sync.cjs')(browser, openPage);
    await checkVistaWake(browser);
    await checkSpectrumLayer(browser);
    for (const width of [390, 1440]) await checkStore(browser, width);
    console.log(engine, '五套主题与商店回归通过');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
