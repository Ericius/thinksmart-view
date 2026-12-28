// Offline interaction checks. No real devices or SDK requests.
'use strict';
const assert = require('node:assert/strict');
const path = require('node:path'), fs = require('node:fs'), pw = require('playwright');
const src = path.resolve(__dirname, '../device');
const flags = {muse:true, photos:false, messages:true};
async function check(browser, admin=false) {
  const page = await browser.newPage({ viewport:{width:1280,height:800}, hasTouch:true });
  const errors=[], actions=[];
  let room = {mode:'main',draft_key:'key-main',reports:'',name:'书房',revision:'0',ready:true,verified:false,called:false,test:'正在验证本机对话，请只回复“收到”，不调用工具，不播报。'};
  const state={music:{},home_theme:{active:'classic'},plugins:flags,alarms:[],messages:{recent:[]}};
  page.setDefaultTimeout(5000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{
    window.EventSource=class extends EventTarget {close(){}};
    window.WebSocket=class extends EventTarget {close(){} send(){}};
  });
  let inbox=[], taps=0;
  const status=()=>({ok:true,plugin_enabled:true,paired:true,installed:true,connected:true,room,inbox,voice_call:{active:false},voice_state:'idle'});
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
    const sub=(p.match(/^\/(wx|vista)\//)||[,''])[1];
    const primary=file==='qrcode.js'?'kiosk/web':(p.startsWith('/admin/')&&file!=='muse-room.js')?'admin/web':'home/web';
    const local=path.join(src,primary,sub,file);
    if(/^[\w.-]+\.(html|js|css|json|svg|png|jpg|ttf|webp)$/.test(file)){
      if(fs.existsSync(local))return route.fulfill({path:local});
      if(!p.includes('/api/')){
        errors.push(`missing static asset: ${p}`);
        return route.fulfill({status:404,contentType:'text/plain',body:'Not Found'});
      }
    }
    if(p==='/api/home/state')return json(state);
    if(p.endsWith('/muse/status'))return json(status());
    if(p.endsWith('/muse/card/action')){
      taps++;
      assert.equal(req.headers()['x-ts-room-revision'],room.revision);
      assert.equal(req.headers()['x-ts-room-key'],room.draft_key);
      assert.deepEqual(req.postDataJSON(),{card_id:inbox[0].id,action_id:'b'});
      await new Promise(r=>setTimeout(r,160));
      inbox[0].card.action_taken={id:'b',label:'乙',ok:true};
      return json({ok:true,action_taken:inbox[0].card.action_taken});
    }
    if(p.endsWith('/muse/room')){
      const data=req.postDataJSON();
      assert.equal(data.revision,room.revision);
      assert.equal(data.draft_key,room.draft_key);
      assert.ok(!data.session_id);
      actions.push(data.action);
      room={...room,revision:String(actions.length),mode:data.action==='main'?'main':'device',verified:true,reports:'ready',name:data.name||room.name};
      room.draft_key='key-'+room.mode;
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
        const prev=taps;
        inbox=[{id:'quiz-'+width+'-'+theme,at:Math.floor(Date.now()/1000),role:'muse',status:'card',
          text:'随堂练习',card:{title:'随堂练习',body:'请选择正确答案。',actions:[{id:'a',label:'甲'},{id:'b',label:'乙'},{id:'c',label:'丙'}]}}];
        if(admin) await page.evaluate(s=>{renderMuse(s,true);switchMuseSub('inbox');},status());
        else await page.evaluate(s=>{museData=s;renderMuseStatus(true);},status());
        const choice=page.locator(admin?'#museInboxList [data-choice=b]':'#museList [data-muse-card-act=b]');
        await choice.waitFor();
        await choice.scrollIntoViewIfNeeded();
        const box=await choice.boundingBox();
        assert(box.x>=0 && box.y>=0 && box.x+box.width<=width+1 && box.y+box.height<=height+1,JSON.stringify(box));
        await capture('choices-'+theme+width);
        await choice.evaluate(b=>{b.click();b.click();});
        await page.locator(admin?'#museInboxList .muse-choice-note':'#museList .ms-card-done').filter({hasText:'已选择 乙'}).waitFor();
        assert.equal(taps,prev+1);
        if(admin)await page.evaluate(()=>switchMuseSub('overview'));
        inbox=[];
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
    if(admin){
      const counts = await page.evaluate(j=>{
        const host = document.createElement('div'), calls=[];
        document.body.appendChild(host);
        for(const label of ['previous','current']){
          const sync=mountMuseRoom(host,async body=>{calls.push(label);return {room:j.room};});
          sync(j);
          host.querySelector('[data-place=device]').click();
        }
        host.querySelector('.mr-primary').click();
        host.remove();
        return calls;
      },status());
      assert.deepEqual(counts,['current']);
    } else {
      const values=await page.evaluate(async j=>{
        const inp=$('museTextInp'), send=window.sendMuseQuick;
        const other={...j,room:{...j.room, draft_key:'other-account'}};
        renderRoomControl(j);
        inp.value='仅原会话可见';
        try {
          window.sendMuseQuick=async()=>{renderRoomControl(other);return false;};
          $('museInputForm').dispatchEvent(new Event('submit',{cancelable:true}));
          await new Promise(r=>setTimeout(r,0));
          const changed=inp.value;
          renderRoomControl(j);
          return [changed,inp.value];
        } finally {window.sendMuseQuick=send;}
      },status());
      assert.deepEqual(values,['','仅原会话可见']);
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
