// Offline touchscreen regression. Run with Node and Playwright WebKit.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const pw = require('playwright');
const device = path.resolve(__dirname, '../device');
const output = process.env.MUSE_OUTPUT;
const home = path.join(device, 'home/web');
const key = 'e'.repeat(32);
const flags = { muse: true, messages: true, photos: false, monitor: false };
const photo = { title: '周日一起去野餐吗？', body: '我选了**湖边草坪**，上午出发。\n\n- 带上野餐垫和水\n- 午饭我来准备', popup: true,
  attachment: { preview: key, path: '家庭/湖边草坪.jpg', location: 'nas', size: 2383903 },
  actions: [{ id: 'yes', label: '一起去', style: 'primary' }, { id: 'later', label: '下午再去' }, { id: 'no', label: '这次不去' }] };
const file = { title: '明天的课程安排', popup: true, body: '请看一下 **美术课** 需要带的材料。', attachment: { path: '课表.md', location: 'local', size: 198,
  excerpt: '09:00  语文\n10:00  数学\n14:00  美术（彩笔、剪刀）' } };
async function check(browser) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, hasTouch: true });
  const errors = [], requests = [];
  let cards = [], inboxReads = 0, wakes = 0;
  let releaseChoice;
  const delayed = new Promise(resolve => { releaseChoice = resolve; });
  const now = Math.floor(Date.now()/1000);
  const card = (id, data) => ({ id, at: now, card: data });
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
    const reply = json => route.fulfill({ json, headers:{'Access-Control-Allow-Origin':'http://127.0.0.1:8090','Access-Control-Allow-Headers':'Content-Type, If-None-Match, X-TS-Room-Revision, X-TS-Room-Key','Access-Control-Allow-Methods':'GET, POST, OPTIONS'} });
    if(req.method()==='OPTIONS') return reply({});
    if (/^[\w.-]+\.(html|js|css|svg|json|png|webp|jpg)$/.test(file) && fs.existsSync(local)) return route.fulfill({path:local});
    if(p==="/qrcode.js")return route.fulfill({path:path.join(device,"kiosk/web/qrcode.js")});
    if(p==='/api/screensaver/wake') wakes++;
    if(p==='/api/home/inbox'){inboxReads++;return reply({count:0,unread:[],muse_pending_card:cards[0],muse_pending_cards:cards});}
    if(p==='/api/home/state')return reply({ok:true, music:{}, home_theme:{active:'classic'},alarms:[],plugins:flags,messages:{recent:[]}});
    if(p==='/api/home/muse/status')return reply({ok:true,plugin_enabled:true,paired:true,connected:true,inbox:cards.map(m=>({...m,role:'muse',status:'card',text:m.card.body}))});
    if(p==='/api/home/muse/family'){
      const r=req.postDataJSON();
      if(r.action==='list')return reply({ok:true,tasks:[],editable:true,library:true,editions:[],info:{},times:{}});
      if(r.action==='receipts')return reply({ok:true,receipts:[{id:'0123456789abcdef',state:'pending',
        at:'2026-12-24T18:00',category:'学校',title:'研学通知',items:['雨衣'],place:'学校东门',due:'2026-12-25 09:35',
        path:'收件箱/学校/通知.png',source:'local',method:'图片识别',excerpt:'请携带雨衣。'}]});
      return reply({ok:true,pin:null});
    }
    if(p==='/api/home/muse/card/action'){
      if (req.postDataJSON().card_id === 'lagging') {
        await delayed;
        return reply({ok:true,action_taken:{label:'上次通话的选择'}});
      }
      if (req.postDataJSON().card_id === 'call') {
        assert.equal(req.headers()['x-ts-room-key'],'key-1');
        assert.equal(req.headers()['x-ts-room-revision'],'rev-1');
        if (req.postDataJSON().action_id === 'retry')
          return route.fulfill({status:503,json:{ok:false,error:'选择未保存，请重试'},headers:{'Access-Control-Allow-Origin':'http://127.0.0.1:8090'}});
        cards = [];
        return reply({ok:true,already_handled:true,action_taken:{id:'retry',label:'原选项'}});
      }
      requests.push(req.postDataJSON());
      cards=cards.filter(m=>m.id!==requests.at(-1).card_id);
      await new Promise(r=>setTimeout(r,120));return reply({ok:true});
    }
    if(p.endsWith('/preview/'+key))return route.fulfill({path:path.join(home,'muse-avatar.jpg')});
    if(p.includes('calendar'))return reply({month:{days:[]},today:{}});
    if(p.includes('weather'))return reply({ok:false});
    return reply({ok:true,flags,plugins:flags,items:[],settings:{}});
  });
  await page.goto('http://127.0.0.1:8090/');
  await page.addScriptTag({path:path.join(device,'monitor/web/home_overlay.js')});
  await page.waitForSelector('#tsHomeLayer iframe');
  await page.waitForFunction(()=>window.testEvents && window.__tsHomeOverlay);
  const push = async data => {
    cards = data;
    const count=inboxReads;
    await page.evaluate(()=>window.testEvents.dispatchEvent(new MessageEvent('muse_card',{data:'{}'})));
    for(let i=0; i<70 && inboxReads===count; ++i) await page.waitForTimeout(35);
    assert(inboxReads>count,'SSE did not refresh inbox');
    await page.waitForTimeout(85);
  };
  const popup=page.locator('#tsMuseActCard');
  const shown=page.locator('#tsMuseActCard.show:not(.folded)');
  const snapshot = async name => { if(output) await page.screenshot({path:path.join(output,name+'.png')}); };
  await page.waitForTimeout(450);
  await push([card('A', photo)]);
  await page.locator('#tsMuseActCard.show.folded').waitFor();
  await snapshot('capsule');
  await shown.waitFor();
  await page.waitForTimeout(280);
  await snapshot('image');
  assert.equal(await popup.locator('strong').innerText(), '湖边草坪');
  assert.equal(await popup.locator('img').evaluate(i=>i.naturalWidth>0),true);
  await popup.locator('[data-tma-zoom]').tap();
  assert(await popup.evaluate(el=>el.classList.contains('zoom')));
  await popup.locator('[data-tma-zoom]').tap();
  await popup.locator('.tma-icon[data-tma-fold]').tap();
  await popup.locator('.tma-brand').tap();
  await shown.waitFor();
  await push([card('B',file),card('A',photo)]);
  assert.equal(await popup.locator('.tma-ttl').innerText(),photo.title);
  await popup.locator('[data-tma-act="later"]').evaluate(b=>{b.click();b.click()});
  await page.waitForTimeout(350);
  assert.deepEqual(requests,[{card_id:'A',action_id:'later'}]);
  assert.match(await popup.innerText(),/已选择「下午再去」/);
  await shown.getByText('课表.md', {exact:true}).waitFor();
  assert.match(await popup.innerText(),/彩笔、剪刀/);
  await page.evaluate(()=>document.documentElement.classList.add('ts-light'));
  const homeFrame = page.frameLocator('#tsHomeLayer iframe');
  await homeFrame.locator('html').evaluate(el=>el.setAttribute('data-theme','light'));
  await page.waitForTimeout(1300);
  await snapshot('file');
  for(const rev of [false,true]){
    await page.evaluate(r=>{document.documentElement.classList.add('ts-portrait');document.documentElement.classList.toggle('ts-rot270',r)},rev);
    const rect=await popup.boundingBox();
    assert(rect.x>=0 && rect.y>=0 && rect.x+rect.width<=1281 && rect.y+rect.height<=801);
  }
  await page.evaluate(()=>document.documentElement.classList.remove('ts-portrait','ts-rot270'));
  await popup.locator('[data-tma-close]').tap();
  await popup.waitFor({state:'hidden'});
  await push([card('C',{...photo,dnd_silent:true})]);
  assert(!await popup.isVisible());
  // Only a freshly authorized night card can appear. The screen-off event
  // hides it even when transitioning from a lit clock to a blank clock.
  const phase = ph => page.evaluate(phase => window.dispatchEvent(new CustomEvent('ts-screen-phase', {
    detail:{phase,night:phase!=='awake',style:'classic',preview:phase==='saver'}
  })),ph);
  const night = card('night',{...photo,dnd_silent:true,silent_popup:true});
  await push([night]);
  await shown.waitFor();
  assert.equal(await popup.locator('[data-tma-act]').count(),3);
  await phase('saver');
  await page.locator('html.ts-saver-on #tsSaverLayer.on').waitFor();
  await page.waitForTimeout(500);
  await shown.waitFor();
  assert(await popup.locator('[data-tma-act]').first().evaluate(b=>{
    const r=b.getBoundingClientRect();
    return b.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
  }));
  await snapshot('night');
  cards = [];
  await phase('blank');
  await popup.waitFor({state:'hidden'});
  await phase('awake');
  await page.waitForTimeout(200);
  assert(!await popup.isVisible());
  assert.equal(wakes,0);
  await push([card('D',{title:'消息',body:'# 重点\n1. 任务\n2. 确认\n<img src="https://example.org/a">',popup:true})]);
  await shown.waitFor();
  assert.equal(await popup.locator('img').count(),0);
  assert.equal(await popup.locator('.mc-item').count(),2);
  await page.evaluate(()=>document.body.classList.add('ringing'));
  await popup.waitFor({state:'hidden'});
  await page.evaluate(()=>document.body.classList.remove('ringing'));
  await popup.waitFor({state:'visible'});
  await popup.locator('[data-tma-close]').tap();
  await push([card('E',photo)]);
  await shown.waitFor();
  await popup.locator('[data-tma-open]').tap();
  const frame = page.frameLocator('#tsHomeLayer iframe');
  const history = frame.locator('#musePage.show #museList .ms-attachment');
  await history.waitFor();
  assert.match(await history.innerText(),/湖边草坪/);
  const historyPic = history.locator('[data-ms-picture]');
  await historyPic.tap();
  assert(await historyPic.evaluate(el=>el.classList.contains('big')));
  assert.equal(await frame.locator('#museList [data-muse-card-act]').count(),3);
  await popup.waitFor({state:'hidden'});
  assert.equal(requests.length,1);
  await homeFrame.locator('html').evaluate(()=>window.closeMusePage());
  await page.waitForTimeout(450);
  const callKey = 'c'.repeat(24);
  await page.evaluate(k => {
    const view = (typeof ui !== 'undefined' && ui) || (window.__tsUi = {});
    view.status={state:'listening',muse_call:true,muse_card_key:k};
    document.body.dataset.state='listening';
    document.getElementById('tsVoicePill').classList.add('show');
  }, callKey);
  await push([card('old', {...photo,call_key:'b'.repeat(24)})]);
  assert(!await popup.isVisible());
  const current = {...card('call', {title:'随堂练习',body:'请选择正确答案。', call_key:callKey,
    actions:[{id:'retry',label:'重试项'},{id:'ok',label:'另一个答案'}]}),room_revision:'rev-1',room_key:'key-1'};
  const lagging = {...current,id:'lagging',card:{...current.card,title:'上一轮练习'}};
  await push([lagging]);
  await shown.waitFor();
  await popup.locator('[data-tma-act=ok]').tap();
  await popup.getByText('正在提交…').waitFor();
  await page.evaluate(() => {
    const view = (typeof ui !== 'undefined' && ui) || window.__tsUi;
    view.status = {state:'idle',muse_call:false};
    document.body.dataset.state='idle';
    document.getElementById('tsVoicePill').classList.remove('show');
  });
  await push([lagging]);
  assert(!await popup.isVisible(), 'an old call popup survived disconnect');
  await page.evaluate(k => {
    const view = (typeof ui !== 'undefined' && ui) || window.__tsUi;
    view.status={state:'listening',muse_call:true,muse_card_key:k};
    document.body.dataset.state='listening';
    document.getElementById('tsVoicePill').classList.add('show');
  }, 'd'.repeat(24));
  current.card.call_key = 'd'.repeat(24);
  await push([current,lagging]);
  await shown.waitFor();
  releaseChoice();
  await page.waitForTimeout(240);
  assert(await popup.locator('[data-tma-act=ok]').isEnabled());
  assert(!await popup.getByText('上次通话的选择',{exact:false}).count());
  await push([current]);
  await shown.waitFor();
  for (const rotation of [0,90,270]) {
    await page.evaluate(r=>{
      document.documentElement.classList.toggle('ts-portrait',!!r);
      document.documentElement.classList.toggle('ts-rot270',r===270);
    },rotation);
    await page.waitForTimeout(250);
    const v=await page.locator('#tsVoicePill').boundingBox(), c=await shown.boundingBox();
    assert(c.x>=-1 && c.y>=-1 && c.x+c.width<=1281 && c.y+c.height<=801);
    if (v) assert(v.y+v.height<=c.y || v.x+v.width<=c.x || c.x+c.width<=v.x);
    await snapshot('call'+rotation);
  }
  await page.evaluate(()=>document.documentElement.classList.remove('ts-portrait','ts-rot270'));
  await popup.locator('[data-tma-act=retry]').tap();
  await popup.getByText('选择未保存，请重试').waitFor();
  assert(await popup.locator('[data-tma-act=retry]').isEnabled());
  await popup.locator('[data-tma-act=ok]').tap();
  await popup.getByText('✓ 已选择「原选项」').waitFor();
  await popup.waitFor({state:'hidden'});
  await page.evaluate(()=>{
    const view = (typeof ui !== 'undefined' && ui) || window.__tsUi;
    view.status={state:'idle',muse_call:false};
    document.body.dataset.state='idle';
    document.getElementById('tsVoicePill').classList.remove('show');
  });
  await push([card('F',{title:'研学通知',body:'请携带雨衣。',popup:true,
    actions:[{id:'mi_task_0123456789abcdef',label:'加入任务',style:'primary',dismiss_only:true}]})]);
  await shown.waitFor();
  await popup.locator('[data-tma-act="mi_task_0123456789abcdef"]').tap();
  const form=frame.locator('#mfPane form[data-form=receipt]');
  await form.waitFor();
  assert.equal(await form.locator('[name=items]').inputValue(),'雨衣');
  assert.equal(requests.length,1,'local task should not reply to phone');
  assert.deepEqual(errors,[]);
  console.log('PASS  capsule, rich text, attachment zoom, queue, one reply, file, rotation, quiet mode, lit clock, blank screen, no wake, alarm full Muse view and inbox popup');
}
(async()=>{const engine=process.env.BROWSER||'webkit';const browser=await pw[engine].launch({executablePath:process.env.BROWSER_PATH});try{await check(browser)}finally{await browser.close()}})()
  .catch(e=>{console.error(e);process.exitCode=1});
