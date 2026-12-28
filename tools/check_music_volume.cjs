// Offline test of the real device shell, music page and their cross-origin messages.
'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const pw = require('playwright');
const device = path.resolve(__dirname, '../device');
const shell = 'http://127.0.0.1:8090/';
const player = 'http://127.0.0.1:8091/';

async function check(browser) {
  const page = await browser.newPage({viewport:{width:1280,height:800},hasTouch:true,serviceWorkers:'block'});
  page.setDefaultTimeout(5500);
  const errors = [], writes = [];
  let volume = 65;
  page.on('pageerror', e => { errors.push(e.message); console.error(e.message); });
  await page.addInitScript(() => {
    window.EventSource = class extends EventTarget {
      constructor(url) { super(); if (url === '/events') window.testEvents = this; }
      close() {}
    };
    window.WebSocket = class extends EventTarget { send() {} close() {} };
  });
  await page.route('**/*', async route => {
    const req = route.request(), u = new URL(req.url()), p = u.pathname;
    if (u.hostname !== '127.0.0.1') return route.abort();
    const reply = json => route.fulfill({json,headers:{'Access-Control-Allow-Origin':shell.slice(0,-1),
      'Access-Control-Allow-Headers':'Content-Type,If-None-Match','Access-Control-Allow-Methods':'GET,POST,OPTIONS'}});
    if (req.method() === 'OPTIONS') return reply({});
    const app = {'8090':'xiaozhi-client/web/v2', '8091':'qqmusic/web'}[u.port];
    if (app) {
      const file = p.split('/').pop() || 'index.html';
      const local = path.join(device, app, file);
      if (/^[\w.-]+\.(html|css|js|svg|png|webp|ttf)$/.test(file) && fs.existsSync(local)) return route.fulfill({path:local});
    }
    if (u.port === '8095' && p === '/') return route.fulfill({contentType:'text/html',
      body:'<script>parent.postMessage({ts:"home",ready:true},"http://127.0.0.1:8090")</script>'});
    if (p === '/api/music/status') return reply({ok:true,volume,playing:false,queue:[],queue_len:0});
    if (p === '/api/music/volume') {
      const data = req.postDataJSON();
      writes.push(data);
      volume = data.volume ?? volume + data.delta;
      return reply({ok:true,volume});
    }
    return reply({ok:true,flags:{qqmusic:true},items:[],settings:{}});
  });
  await page.goto(shell);
  await page.addScriptTag({path:path.join(device,'monitor/web/home_overlay.js')});
  await page.waitForFunction(() => window.testEvents && window.__tsOpenSub);
  await page.evaluate(url => window.__tsOpenSub(url),player);
  const frame = await (await page.waitForSelector('#tsSubLayer.ready iframe.active')).contentFrame();
  const synced = v => frame.waitForFunction(n => document.getElementById('volNum').textContent === n + '%' &&
    document.getElementById('volSlider').value === String(n), v);
  const push = (v,source='key',ring=false) => page.evaluate(data => window.testEvents.dispatchEvent(
    new MessageEvent('volume',{data:JSON.stringify(data)})),{volume:v,source,ring});
  const poll = async v => {
    volume = v;
    await frame.evaluate(() => pollStatus(true));
    await synced(v);
  };
  const checkHud = async v => {
    await page.waitForFunction(n => document.querySelector('#hud.on #hudNum')?.textContent === String(n),v);
    assert.equal(await frame.locator('#volHud.show').count(),0,'music duplicated the shell volume bar');
  };
  await synced(65);
  assert.equal(await frame.locator('#volHud.show').count(),0);
  await push(70);
  await poll(70);
  if (process.env.HUD_SHOT) {
    await page.waitForTimeout(250);
    await page.screenshot({path:process.env.HUD_SHOT});
  }
  await checkHud(70);
  for (const v of [75,80,75,0,75]) { await push(v); await poll(v); await checkHud(v); }
  assert.deepEqual(writes,[]);
  await frame.locator('[onclick="adjVol(-5)"]').tap();
  await synced(70);
  await checkHud(70);
  const slid = page.waitForResponse(r => r.url().endsWith('/api/music/volume') && r.request().method() === 'POST');
  await frame.locator('#volSlider').evaluate(el => {
    el.value = 42;
    el.dispatchEvent(new Event('input',{bubbles:true}));
  });
  await checkHud(42);
  await slid;
  assert.deepEqual(writes,[{delta:-5},{volume:42}]);
  await push(42,'page');
  await push(47);
  await poll(47);
  await checkHud(47);
  await push(60,'key',true);
  await checkHud(60);
  await synced(47);
  await page.waitForFunction(() => !document.querySelector('#hud.on'));
  // Neither a stale poll nor a hidden, malformed or unrelated frame may show a new bar.
  await poll(52);
  assert.equal(await frame.locator('#volHud.show').count(),0);
  assert.equal(await page.locator('#hud.on').count(),0,'a status poll must not replay the volume popup');
  const post = where => where.evaluate(() => {
    for (const volume of [101, -1, '55']) {
      parent.postMessage({ts:'sub',cmd:'volumeHud',volume}, 'http://127.0.0.1:8090');
    }
  });
  await post(frame);
  await page.evaluate(() => window.postMessage({ts:'sub',cmd:'volumeHud',volume:88},location.origin));
  await frame.evaluate(() => parent.postMessage({ts:'sub',cmd:'close'},'http://127.0.0.1:8090'));
  await page.waitForFunction(() => !document.documentElement.classList.contains('ts-sub'));
  await frame.evaluate(() => parent.postMessage({ts:'sub',cmd:'volumeHud',volume:88},'http://127.0.0.1:8090'));
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  assert.equal(await page.locator('#hud.on').count(),0);
  await page.goto(player);
  await page.waitForFunction(() => document.querySelector('#volNum').textContent === '52%');
  assert.equal(await page.locator('#volHud.show').count(),0);
  volume = 57;
  await page.evaluate(() => pollStatus(true));
  await page.waitForSelector('#volHud.show');
  assert.equal(await page.locator('#volHudVal').textContent(),'57%');
  assert.deepEqual(errors,[]);
  await page.close();
}
(async () => {
  const browser = await pw[process.env.BROWSER || 'webkit'].launch({executablePath:process.env.BROWSER_PATH});
  try { await check(browser); console.log('PASS music volume controls, remote, ring and standalone'); }
  finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
