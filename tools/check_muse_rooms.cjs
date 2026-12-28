// Offline interaction checks. No real devices or SDK requests.
'use strict';
const assert = require('node:assert/strict');
const path = require('node:path'), fs = require('node:fs'), pw = require('playwright');
const src = path.resolve(__dirname, '../device');
const flags = {muse:true, photos:false, messages:true};
async function check(browser, admin=false) {
  const page = await browser.newPage({ viewport:{width:1280,height:800}, hasTouch:true });
  const errors=[], actions=[];
  let room = {mode:'main',reports:'',name:'书房',revision:'0',ready:true,verified:false,called:false,test:'正在验证本机对话，请只回复“收到”，不调用工具，不播报。'};
  const state={music:{},home_theme:{active:'classic'},plugins:flags,alarms:[],messages:{recent:[]}};
  page.setDefaultTimeout(5000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{
    window.EventSource=class extends EventTarget {close(){}};
    window.WebSocket=class extends EventTarget {close(){} send(){}};
  });
  const status=()=>({ok:true,plugin_enabled:true,paired:true,installed:true,connected:true,room,inbox:[],voice_call:{active:false},voice_state:'idle'});
  await page.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url()),p=url.pathname;
    if(url.hostname!=='127.0.0.1')return route.abort();
    const json = obj=>route.fulfill({json:obj});
    if(p==='/admin/') {
      const html = fs.readFileSync(path.join(src,'admin/web/index.html'),'utf8');
      return route.fulfill({contentType:'text/html',body:html.replace('\nbootSession();\n',
        "\ncur='muse'; loggedIn=true; $('app').hidden=false; document.querySelector('section[data-view=muse]').hidden=false;\n")});
    }
    const file=p.split('/').pop()||'index.html';
    const local=path.join(src,file==='qrcode.js'?'kiosk/web':'home/web',(p.match(/^\/(wx|vista)\//)||[,''])[1],file);
    if(/^[\w.-]+\.(html|js|css|json|svg|png|jpg|ttf|webp)$/.test(file)&&fs.existsSync(local))return route.fulfill({path:local});
    if(p==='/api/home/state')return json(state);
    if(p.endsWith('/muse/status'))return json(status());
    if(p.endsWith('/muse/room')){
      const data=req.postDataJSON();
      assert.equal(data.revision,room.revision);
      assert.ok(!data.session_id);
      actions.push(data.action);
      room={...room,revision:String(actions.length),mode:data.action==='main'?'main':'device',verified:true,reports:'ready',name:data.name||room.name};
      return json({ok:true,room});
    }
    if(p.includes('calendar'))return json({month:{days:[]},today:{}});
    if(p.includes('weather'))return json({ok:false});
    return json({ok:true,flags,plugins:flags,items:[],settings:{},unread:[],muse_pending_cards:[]});
  });
  const capture=async id=>{
    if(process.env.MUSE_OUTPUT)await page.waitForTimeout(220);
    if(process.env.MUSE_OUTPUT)await page.screenshot({path:path.join(process.env.MUSE_OUTPUT,id+'.png')});
  };
  try {
    await page.goto(admin?'http://127.0.0.1:8097/admin/':'http://127.0.0.1:8095/');
    const open=async()=>{if(!admin)await page.tap('#mrOpen');};
    if(admin)await page.evaluate(j=>renderMuse(j,false),status());
    for(const theme of (admin?['admin']:['classic','gallery','buddy','vista','spectrum'])){
      state.home_theme.active=theme;
      if(!admin){
        await page.evaluate(s=>{st=s;render();pluginFlags.muse=true;},state);
        await page.waitForFunction(id=>document.documentElement.dataset.homeTheme===id,theme);
        await page.evaluate(()=>openMusePage());
      }
      for(const [width,height] of (admin?[[1100,850],[390,844]]:[[1280,800],[800,1280]])){
        await page.setViewportSize({width,height});
        if(!admin) await page.evaluate(()=>{ $('museTextInp').value = '主会话草稿'; });
        await open();
        await page.tap('[data-place="device"]');
        const btn=page.locator('.mr-primary');
        assert.ok(await page.isVisible('.mr-report'));
        assert.ok((await page.innerText('.mr-report')).includes(room.verified?'已独立':'首次发送'));
        assert.ok((await page.innerText('.mr-info')).includes('文字问答和语音通话'));
        assert.equal(await btn.textContent(),actions.length?'切到本机专属':'发送一条测试消息并启用');
        if(!actions.length)assert.ok((await page.innerText('.mr-hint')).includes(room.test));
        assert.ok(await page.evaluate(()=>['.mr-form','.mr-options','.mr-name','.ms-head'].every(q=>{
          const el=document.querySelector(q);return !el||el.scrollWidth<=el.clientWidth+1;
        })),theme+width+' overflow');
        await btn.scrollIntoViewIfNeeded();
        if(!actions.length || theme==='spectrum'||admin)await capture(theme+width);
        await btn.tap();
        if(!admin)await page.waitForSelector('#mrLayer[hidden]',{state:'attached'});
        await open();
        if(!admin && actions.length===1) {
          assert.equal(await page.inputValue('#museTextInp'), '');
          await page.evaluate(()=>{ $('museTextInp').value = '专属草稿'; });
        }
        if(!actions.slice(1).length){
          await page.fill('.mr-name input','客厅屏');
          await page.tap('[data-act="rename"]');
          if(!admin)await page.waitForSelector('#mrLayer[hidden]',{state:'attached'});
          assert.equal(room.name,'客厅屏');
          await open();
        }
        await page.tap('[data-place="main"]');
        assert.ok((await page.innerText('.mr-info')).includes('同一账号'));
        assert.ok((await page.innerText('.mr-info')).includes('实时通话仍记在本机'));
        await btn.tap();
        if(!admin)await page.waitForSelector('#mrLayer[hidden]',{state:'attached'});
        await page.waitForFunction(()=>document.querySelector('#museRoomCurrent,#mrOpen span')?.textContent==='主会话');
        assert.equal(room.mode,'main');
        if(!admin) assert.equal(await page.inputValue('#museTextInp'), '主会话草稿');
        console.log('PASS',theme,width,height);
      }
      if(!admin)await page.evaluate(()=>closeMusePage());
    }
    if(!admin) {
      // The screen can miss unpairing while closed. The same mode under a
      // different pairing must not inherit the previous account's draft.
      await page.evaluate(j=>{
        $('museTextInp').value = '旧配对草稿';
        j.room = {...j.room, draft_key:'new-pairing', revision:'new-owner'};
        renderRoomControl(j);
      },status());
      assert.equal(await page.inputValue('#museTextInp'), '');
    }
    assert.deepEqual(actions.slice(0,3),['create','rename','main']);
    assert.equal(actions.filter(a=>a==='create').length,1);
    assert.deepEqual(errors,[]);
  } catch(e) { console.error(errors);await capture('room-error');throw e; }
  finally {await page.close();}
}
(async()=>{
  const b=await pw[process.env.BROWSER||'chromium'].launch({executablePath:process.env.BROWSER_PATH});
  try {await check(b);await check(b,true);} finally {await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
