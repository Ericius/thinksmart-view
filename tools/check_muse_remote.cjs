// Offline touchscreen regression: why the cloud is away, remote-control drafts. Run with Node and Playwright WebKit.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const pw = require('playwright');
const device = path.resolve(__dirname, '../device');
const home = path.join(device, 'home/web');
const flags = {muse:true, messages:true, photos:false, monitor:false};
const online = {ok:true, plugin_enabled:true, paired:true, connected:true, mic_on:true, inbox:[]};
const away = (state, seconds, more) => ({...online, connected:false,
  connection:{state, down_since:Math.floor(Date.now()/1000)-seconds, last_online:0, retry_in:20}, ...more});
// name, status, title, whole message shown when a key or button needs the cloud
const links = [
  ['drop', away('disconnected',20), /正在连接/, /请稍等/],
  ['asleep', away('wake_refused',4000), /休眠/, /手机上的 Muse App/],
  ['asleep-502', away('unreachable',90), /休眠/, /手机上的 Muse App/],
  ['retrying-502', away('unreachable',20), /正在连接/, /请稍等/],
  ['network', away('offline',90), /连不上 Muse/, /网络或代理/],
  ['stuck', away('refreshing',900), /还没连上/, /立即重连/],
  ['stopped', away('inactive',900), /没在运行/, /立即重连/],
  ['unpaired', {...online, connected:false, paired:false, connection:{state:'unpaired'}}, /没有配对/, /完成.*配对/],
];

async function check(browser, width, height, theme) {
  const page = await browser.newPage({viewport:{width,height}, hasTouch:true});
  const errors = [];
  let status = online;
  page.on('pageerror', e => { errors.push(e.message); console.error(e.message.slice(0,150)); });
  page.setDefaultTimeout(4800);
  await page.addInitScript(() => {
    window.EventSource = class extends EventTarget { close(){} };
    window.WebSocket = class extends EventTarget { close(){} send(){} };
  });
  await page.route('**/*', async route => {
    const url = new URL(route.request().url()), p = url.pathname;
    if (url.hostname !== '127.0.0.1') return route.abort();
    const file = p.split('/').pop() || 'index.html', local = path.join(home, p.startsWith('/wx/') ? 'wx' : '', file);
    if (/^[\w.-]+\.(html|js|css|svg|json|png|webp|jpg)$/.test(file) && fs.existsSync(local)) return route.fulfill({path:local});
    if (p === '/qrcode.js') return route.fulfill({path:path.join(device, 'kiosk/web/qrcode.js')});
    const reply = json => route.fulfill({json:{ok:true, ...json}});
    if (p === '/api/home/state') return reply({music:{}, home_theme:{active:'classic'}, alarms:[], plugins:flags, messages:{recent:[]}});
    if (p === '/api/home/muse/status') return reply(status);
    if (p === '/api/home/muse/family') return reply({pin:null, tasks:[], editable:true, library:false, editions:[], times:{}});
    if (p === '/api/home/inbox') return reply({count:0, unread:[], muse_pending_cards:[]});
    if (p.includes('calendar')) return reply({month:{days:[]}, today:{}});
    if (p.includes('weather')) return reply({ok:false});
    return reply({flags, plugins:flags, items:[], settings:{}});
  });
  const show = data => { status = data; return page.evaluate(d => { museData = d; renderMuseStatus(); updateMuseSendBtn(); }, data); };
  // One remote key: what the page answers the client, and what it then shows.
  const press = (key, result, hold) => page.evaluate(([key, result, hold]) => new Promise(done => {
    const {port1, port2} = new MessageChannel(), inp = $('museTextInp');
    tsBubble.hide();
    port1.onmessage = e => {
      if (e.data === 'draft' && !hold) port1.postMessage(result || {ok:true});
      window.heldKey = port1;
      setTimeout(() => done({mode:e.data, toast:document.querySelector('.tsb-i.on > span')?.textContent || '', text:inp.value}), 50);
    };
    remoteMuseInput(key, port2);
  }), [key, result, hold]);
  const type = text => page.evaluate(t => { const i = $('museTextInp'); i.value = t; i.setSelectionRange(t.length, t.length); i.dispatchEvent(new Event('input', {bubbles:true})); }, text);
  try {
    await page.goto('http://127.0.0.1:8095/');
    await page.evaluate(t => { pluginFlags.muse = true; document.documentElement.setAttribute('data-theme', t); openMusePage(); }, theme);
    await page.waitForTimeout(350);
    for (const [name, data, title, tip] of links) {
      await show(data);
      const seen = await page.evaluate(() => ({
        title:$('museStateTtl').textContent, list:$('museList').textContent, pill:$('museConnPill').textContent,
        clipped:['#museStateTtl','#museStateSub','#museConnPill span'].filter(q => { const e = document.querySelector(q); return e.scrollWidth > e.clientWidth+1 || e.scrollHeight > e.clientHeight+1; }),
        lines:Math.round($('museStateSub').getBoundingClientRect().height / parseFloat(getComputedStyle($('museStateSub')).lineHeight)),
        reconnect:!$('museReconnBtn').hidden,
      }));
      assert.match(seen.title, title, name);
      assert.match(seen.list, tip, name);
      assert.deepEqual(seen.clipped, [], name);
      assert(seen.lines <= 2, name + ' hint takes ' + seen.lines + ' lines');
      assert.equal(seen.reconnect, name !== 'unpaired', name);
      assert.equal(/尚未配对/.test(seen.pill), name === 'unpaired', name);
      await type('帮我查一下明天的天气');
      const sent = await press('confirm');
      assert.match(sent.toast, tip, name);
      assert.equal(sent.text, '帮我查一下明天的天气');
      if (process.env.MUSE_OUTPUT) {
        await page.evaluate(() => tsBubble.hide());
        await type('');
        await page.waitForTimeout(260);
        await page.screenshot({path:path.join(process.env.MUSE_OUTPUT, `link-${width}-${theme}-${name}.png`)});
      }
    }

    await show(online);
    await type('');
    assert.deepEqual(await press('voice', {ok:true, text:'你好'}), {mode:'draft', toast:'', text:'你好'});
    assert.equal((await press('voice', {ok:false, error:'没有识别到文字，请重试'})).toast, '没有识别到文字，请重试');
    // A long sentence keeps what fits, never half an emoji.
    await type('字'.repeat(395));
    let r = await press('voice', {ok:true, text:'一二三四👍六'});
    assert.equal(r.text, '字'.repeat(395) + '一二三四');
    assert.match(r.toast, /400 字/);
    r = await press('voice', {ok:true, text:'好的'});
    assert.equal(r.text.length, 400);
    assert(r.text.endsWith('好'));
    r = await press('voice', {ok:true, text:'再说'});
    assert.equal(r.text.length, 400);
    assert.match(r.toast, /写满/);
    assert.equal((await press('erase')).text.length, 399);

    // A key the page cannot use now says why. Arrow keys stay silent.
    for (const [on, off, why] of [
      ['museQrOpen = true', 'museQrOpen = false', /二维码/],
      ['museSendBusy = true', 'museSendBusy = false', /上一条/],
      ['musePttActive = true', 'musePttActive = false', /屏幕上的按钮/],
    ]) {
      await page.evaluate(on);
      r = await press('voice');
      assert.equal(r.mode, 'blocked');
      assert.match(r.toast, why);
      assert.deepEqual([(await press('left')).mode, (await press('left')).toast], ['blocked', '']);
      await page.evaluate(off);
    }
    await type('');
    const first = await press('voice', null, true);
    assert.equal(first.mode, 'draft');
    await page.evaluate(() => { window.firstKey = window.heldKey; });
    r = await press('voice');
    assert.equal(r.mode, 'blocked');
    assert.match(r.toast, /还在识别/);
    await page.evaluate(() => window.firstKey.postMessage({ok:true, text:'第一句'}));
    await page.waitForFunction(() => $('museTextInp').value === '第一句');

    // The family tab hides the draft: there the remote works as on any other page.
    await page.tap('#mfLaunch');
    await page.waitForSelector('#mfPane .mfgrid');
    assert.deepEqual([(await press('voice')).mode, (await press('confirm')).mode], ['direct', 'direct']);
    await page.tap('#mfPane [data-do=back]');
    assert.equal((await press('left')).mode, 'draft');
    assert.deepEqual(errors, []);
    console.log('PASS', width, height, theme, 'link states, drafts, blocked keys, family tab');
  } finally { await page.close(); }
}

(async () => {
  const browser = await pw[process.env.BROWSER || 'webkit'].launch({executablePath:process.env.BROWSER_PATH || undefined});
  try {
    await Promise.all([[1280,800,'dark'], [800,1280,'light'], [1280,800,'light'], [800,1280,'dark']].map(a => check(browser, ...a)));
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
