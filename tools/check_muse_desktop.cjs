// Offline touchscreen regression. Run with Node and Playwright WebKit.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const pw = require('playwright');
const device = path.resolve(__dirname, '../device');
const output = process.env.MUSE_OUTPUT;
const home = path.join(device, 'home/web');
const flags = { muse: true, messages: true, photos: false, monitor: false };
async function check(browser,width,height) {
  const page = await browser.newPage({ viewport: { width:1280,height:800 }, hasTouch: true });
  const errors = [];
  let mode='normal', reads=0;
  const tasks=[{pinned:true,title:'研学出发前',due:'2026-12-21 09:35',todo:['带上水壶和雨衣','检查学生证','在学校东门集合'],done:2,total:5},
    {title:'取快递',due:'2026-12-21 15:30'},{title:'家庭晚餐',due:'2026-12-21 18:00'}];
  await page.clock.setFixedTime(new Date(2026,11,21,8,26));
  let wakes = 0;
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
    if(p==='/api/screensaver/wake') wakes++;
    if(p==='/api/screensaver' && req.method()==='POST'){
      const r=req.postDataJSON();
      assert.deepEqual(r,{style:'muse'});
      return reply({ok:true,screensaver:{enabled:true,minutes:2,night_skip:true,style:r.style}});
    }
    if(p==='/api/screensaver/preview')return reply({ok:true,style:req.postDataJSON().style});
    if(p==='/api/home/inbox')return reply({count:0,unread:[],muse_pending_cards:[]});
    if(p==='/api/home/state')return reply({ok:true,music:{},home_theme:{active:'classic'},alarms:[],plugins:flags,messages:{recent:[]}});
    if(p==='/api/home/muse/status')return reply({ok:true,plugin_enabled:true,paired:true,connected:true,inbox:[]});
    if(p==='/api/home/muse/family'){
      const r=req.postDataJSON();
      if(r.action==='desktop'){
        reads++;
        if(mode==='denied')return reply({ok:false});
        if(mode==='empty')return reply({ok:true,tasks:[]});
        if(mode==='long')return reply({ok:true,tasks:[{...tasks[0],title:'测'.repeat(60)},...tasks.slice(1)],total:3,note:'测'.repeat(45)+'<b>'});
        return reply({ok:true,tasks,total:3,note:'晚上一起吃饭，回家路上记得买牛奶。',pending:2});
      }
      return reply({ok:true,pin:null});
    }
    if(p.includes('calendar'))return reply({month:{days:[]},today:{}});
    if(p.includes('weather'))return reply({ok:false});
    return reply({ok:true,flags,plugins:flags,items:[],settings:{}});
  });
  await page.goto('http://127.0.0.1:8090/');
  await page.addScriptTag({path:path.join(device,'monitor/web/home_overlay.js')});
  await page.waitForSelector('#tsHomeLayer iframe');
  await page.waitForFunction(()=>window.testEvents && window.__tsHomeOverlay);

  await page.waitForTimeout(400);
  const phase=phase=>page.evaluate(phase=>window.dispatchEvent(new CustomEvent('ts-screen-phase',
    {detail:{phase,style:'muse',preview:true}})),phase);
  await page.evaluate(port=>{
    document.documentElement.classList.toggle('ts-portrait',port);
    window.__tsUi.status.screensaver={enabled:true,style:'flip',night_skip:true,minutes:2};
    window.openSettingsSheet('display');
  },height>width);
  const desk=page.locator('#tsSvDesk');
  const shot=async name=>{
    await page.evaluate(()=>window.__tsSaverMeta({wxKind:'sun',wxText:'晴',wxTemp:'19'}));
    await page.waitForTimeout(470);
    if(output)await page.screenshot({path:path.join(output,'desk-'+width+'-'+name+'.png')});
  };
  if(process.env.MUSE_DESIGN){
    await require('./check_muse_saver.cjs')(page,{width,height,phase,desk,shot,reads:()=>reads});
    assert.deepEqual(errors,[]);
    await page.close();
    return;
  }
  const select=page.locator('#svStyleSeg button[data-sv-style=muse]');
  await select.scrollIntoViewIfNeeded();
  await page.waitForTimeout(500);
  await select.tap();
  await page.waitForFunction(()=>window.__tsUi.status.screensaver.style==='muse');
  assert.match(await page.locator('#svNote').innerText(),/空闲 2 分钟后显示Muse 桌面/);
  assert(await select.evaluate(b=>b.scrollWidth<=b.clientWidth+1));
  await page.locator('#svPreviewBtn').tap();
  await desk.getByText('研学出发前').waitFor();
  if(height>width){
    const rect=await desk.boundingBox();
    assert(rect.width===1280&&rect.height===800,JSON.stringify(rect));
    // The hardware rotates a landscape framebuffer. Also inspect the upright layout.
    await page.setViewportSize({width,height});
    await page.addStyleTag({content:'html.ts-portrait #tsSaverLayer{width:100vw!important;height:100vh!important;transform:none!important}'});
  }
  await shot('morning');
  const when=await desk.locator('.md-date').boundingBox(),meta=await desk.locator('.md-meta').boundingBox();
  assert(meta.y>when.y+when.height,'date overlaps mail');
  assert.equal(reads,1);
  assert.match(await desk.innerText(),/待处理/);
  for(const [hour,slot] of [[13,'day'],[18,'dusk'],[22,'night']]){
    await page.clock.setFixedTime(new Date(2026,11,21,hour,5));
    await phase('saver');
    await desk.locator('.md-clock[aria-label="'+hour+':05"]').waitFor();
    await shot(slot);
    assert.equal(await desk.getAttribute('data-time'),slot);
  }
  assert.equal(reads,4,'refresh while on screen');
  await phase('blank');
  await desk.waitFor({state:'hidden'});
  assert.equal(await desk.textContent(),'');
  assert.equal(wakes,0);
  mode='long';
  await phase('saver');
  await desk.getByText('测'.repeat(60)).waitFor();
  assert.equal(await desk.locator('b').count(),0);
  const box=await desk.locator('.md-panel').boundingBox();
  assert(box.y>0&&box.y+box.height<height,JSON.stringify(box));
  await phase('awake');
  for(mode of ['empty','denied']){
    await phase('saver');
    await page.waitForTimeout(300);
    assert(!await desk.locator('.md-panel').isVisible());
    if(mode==='empty')await shot('idle');
    await phase('awake');
  }
  mode='normal';
  await phase('saver');
  await desk.getByText('研学出发前').waitFor();
  await page.evaluate(()=>{window.__tsPlugins.muse=false;window.dispatchEvent(new CustomEvent('ts-plugins-changed',{detail:window.__tsPlugins}));});
  await page.waitForSelector('#tsSaverLayer.on[data-style="flip"]');
  assert.equal(await desk.textContent(),'');
  assert.deepEqual(errors,[]);
  await page.close();
  console.log('PASS',width,height,'desktop, clock, note, privacy, fallback');
}
(async()=>{
  const browser=await pw[process.env.BROWSER||'webkit'].launch({executablePath:process.env.BROWSER_PATH});
  try{for(const size of [[1280,800],[800,1280]])await check(browser,...size);}
  finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
