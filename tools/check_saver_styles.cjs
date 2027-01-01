// Offline touchscreen regression. Run with Node and Playwright WebKit.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const pw = require('playwright');
const device = path.resolve(__dirname, '../device');
const output = process.env.SAVER_OUTPUT;
const home = path.join(device, 'home/web');
const flags = { muse: true, messages: true, photos: true, monitor: false };
async function check(browser,width,height) {
  const page = await browser.newPage({ viewport: { width:1280,height:800 }, hasTouch: true });
  const errors = [];
  const saved = [], previews = [], retired = [];
  await page.clock.setFixedTime(new Date(2026,11,21,8,26));
  page.on('pageerror', e => { errors.push(e.message); console.log(e.message.slice(0,140)); });
  page.setDefaultTimeout(5500);
  await page.addInitScript(() => {
    window.EventSource = class extends EventTarget {
      constructor() { super(); window.testEvents = this; }
      close(){}
    };
    window.WebSocket = class extends EventTarget { close(){} send(){} };
  });
  await page.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), p = url.pathname;
    if (url.hostname !== '127.0.0.1') return route.abort();
    const file = p.split('/').pop() || 'index.html';
    const base = url.port === '8090' ? path.join(device, 'xiaozhi-client/web/v2') : home;
    const local = path.join(base, p.startsWith('/wx/') ? 'wx' : '', file);
    const reply = json => route.fulfill({ json, headers:{'Access-Control-Allow-Origin':'http://127.0.0.1:8090','Access-Control-Allow-Headers':'Content-Type, If-None-Match','Access-Control-Allow-Methods':'GET, POST, OPTIONS'} });
    if(req.method()==='OPTIONS') return reply({});
    if (/^[\w.-]+\.(html|js|css|svg|json|png|webp|jpg)$/.test(file) && fs.existsSync(local)) return route.fulfill({path:local});
    if(p==="/qrcode.js")return route.fulfill({path:path.join(device,"kiosk/web/qrcode.js")});
    if(p==='/api/screensaver' && req.method()==='POST'){
      const r=req.postDataJSON();
      saved.push(r);
      return reply({ok:true,screensaver:{enabled:true,minutes:2,night_skip:true,style:r.style}});
    }
    if(p==='/api/screensaver/preview'){
      previews.push(req.postDataJSON().style);
      return reply({ok:true,style:previews.at(-1)});
    }
    if(p==='/api/home/inbox')return reply({count:0,unread:[],muse_pending_cards:[]});
    if(p==='/api/home/state')return reply({ok:true,music:{},home_theme:{active:'classic'},alarms:[],plugins:flags,messages:{recent:[]}});
    if(p==='/api/home/muse/status')return reply({ok:true,plugin_enabled:true,paired:true,connected:true,inbox:[]});
    if(p==='/api/muse/saver' || (p==='/api/home/muse/family' && req.postDataJSON()?.action==='desktop')) retired.push(p);
    if(p.includes('calendar'))return reply({month:{days:[]},today:{}});
    if(p.includes('weather'))return reply({ok:false});
    return reply({ok:true,flags,plugins:flags,items:[],settings:{}});
  });
  await page.goto('http://127.0.0.1:8090/');
  await page.addScriptTag({path:path.join(device,'monitor/web/home_overlay.js')});
  await page.waitForSelector('#tsHomeLayer iframe');
  await page.waitForFunction(()=>window.testEvents && window.__tsHomeOverlay);

  await page.waitForTimeout(400);
  await page.evaluate(port => {
    document.documentElement.classList.toggle('ts-portrait', port);
    window.__tsUi.status.screensaver={enabled:true,style:'muse',minutes:2};
    window.openSettingsSheet('display');
  }, height>width);
  const group=page.locator('#svStyleSeg');
  await group.scrollIntoViewIfNeeded();
  await page.waitForTimeout(450);
  async function inspect(photos, muse, selected) {
    await page.evaluate(({photos,muse})=>{
      window.__tsPlugins={...window.__tsPlugins,photos,muse};
      window.dispatchEvent(new CustomEvent('ts-plugins-changed',{detail:window.__tsPlugins}));
    },{photos,muse});
    const items=await group.locator('button:visible').evaluateAll(nodes=>nodes.map(b=>({
      name:b.dataset.svStyle, top:b.offsetTop, left:b.offsetLeft, width:b.offsetWidth, height:b.offsetHeight,
      on:b.classList.contains('on'), fits:b.scrollWidth<=b.clientWidth+1 && b.scrollHeight<=b.clientHeight+1
    })));
    assert.deepEqual(items.map(i=>i.name),photos?['classic','flip','photo','black']:['classic','flip','black']);
    assert.deepEqual(items.filter(i=>i.on).map(i=>i.name),[selected]);
    assert(items.every((b,i)=>b.fits && b.top===items[0].top && b.height>=44 &&
      Math.abs(b.width-items[0].width)<=1 && (!i || b.left>=items[i-1].left+items[i-1].width-1)),JSON.stringify(items));
    return items.map(b=>b.width);
  }
  const four=await inspect(true,true,'flip');
  if(output) await page.screenshot({path:path.join(output,'one-row-'+width+'.png')});
  for(const style of ['classic','black','flip','photo']){
    await group.locator('[data-sv-style='+style+']').tap();
    await page.waitForFunction(s=>window.__tsUi.status.screensaver.style===s,style);
    await inspect(true,true,style);
  }
  const three=await inspect(false,true,'flip');
  assert(three[0]>four[0]);
  await inspect(false,false,'flip');
  await inspect(true,false,'photo');
  await inspect(false,true,'flip');
  await page.locator('#svPreviewBtn').tap();
  await page.waitForSelector('#tsSaverLayer.on[data-style="flip"]');
  assert.deepEqual(previews,['flip']);
  assert.deepEqual(saved,['classic','black','flip','photo'].map(style=>({style})));
  assert.deepEqual(retired,[]);
  assert.deepEqual(errors,[]);
  await page.close();
  console.log('PASS',width,height,'button widths',four,three,'tap, plugin toggle and preview');
}
(async()=>{
  const browser=await pw[process.env.BROWSER||'webkit'].launch({executablePath:process.env.BROWSER_PATH});
  try{for(const size of [[1280,800],[800,1280]])await check(browser,...size);}
  finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
