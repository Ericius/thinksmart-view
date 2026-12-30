'use strict';
// Two browser contexts, both Python API transports, and a change publisher on loopback.
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const readline = require('node:readline');
const {once} = require('node:events');
const {setTimeout:pause} = require('node:timers/promises');

module.exports = async function checkHaSync(browser, openPage) {
  const server = spawn('python3', ['-B','-u','device/tests/ha_live_fixture.py'], {stdio:['pipe','pipe','inherit']});
  const exited = once(server,'exit');
  const lines = readline.createInterface({input:server.stdout})[Symbol.asyncIterator]();
  const inject = async message => {
    if (message) server.stdin.write(JSON.stringify(message)+'\n');
    const item = await lines.next();
    assert(!item.done, 'HA test fixture stopped unexpectedly');
    return JSON.parse(item.value);
  };
  const ctrl = new AbortController(), pages=[], errors=[], times={}, requests=[], superseded=[];
  const until = async (check,ms=4000) => {
    const start=Date.now();
    do {
      const status=await inject({});
      if(check(status)) return status;
      await pause(50);
    } while(Date.now()-start<ms);
    throw new Error('change feed condition failed: '+String(check));
  };
  try {
    const info=await inject();
    async function open(app){
      const {page,errors:local}=await openPage(browser,app,1280,async (path,req)=>{
        if (path.startsWith('/api/home/ha/') || path.startsWith('/admin/api/ha')) {
          const url=info[app]+path+new URL(req.url()).search;
          requests.push(path+new URL(req.url()).search.replace(/watch=.*/,'watch'));
          try {
            const r=await fetch(url,{method:req.method(),signal:ctrl.signal,
              headers:{'Content-Type':'application/json',Origin:info[app],'X-TS-HA-View':'1'},
              body:req.postData()??undefined});
            const j=await r.json();
            if (r.status===400&&j.error?.startsWith('已发送停止指令')&&req.postData()?.includes('"cover.drape"'))
              superseded.push(app);
            else if (!r.ok) errors.push([path,r.status,j.error]);
            assert(!JSON.stringify(j).includes('offline-fixture'));
            return {status:r.status,json:j};
          } catch(e){
            if(!ctrl.signal.aborted) errors.push(String(e));
            return {status:503,json:{ok:false}};
          }
        }
        if(path==='/api/home/state') return {json:{ok:true,ha_rev:info.revision,plugins:{home_assistant:true},
          home_theme:{active:'vista'},alarms:[],messages:{recent:[]},music:{playing:false}}};
        return {json:{ok:true,logged_in:true,plugins:{home_assistant:true},items:[],settings:{},themes:[]}};
      });
      pages.push(page);errors.push(local);
      return page;
    }
    const panel=await open('home');
    await panel.waitForFunction(()=>window.__tsHaPanel?.available());
    await panel.evaluate(()=>window.__tsHaPanel.open());
    const admin=await open('admin');
    await admin.evaluate(()=>{location.hash='cfg-ha';});
    const toggle=['#haGrid [data-unit="input_boolean.desk"] [role=switch]',
      '#haConsolePanel [data-hc-eid="input_boolean.desk"][role=switch]'];
    const grid=['#haGrid','#hcAdminGrid'];
    const switched=on=>Promise.all(pages.map((p,i)=>p.locator(toggle[i]+`[aria-checked="${on}"]:enabled`).waitFor({timeout:4000})));
    const temperature=t=>Promise.all(pages.map((p,i)=>p.waitForFunction(([s,v])=>document.querySelector(s)?.innerText.includes(v),[grid[i],String(t)],{timeout:4000})));
    await switched(false);
    await temperature(19);
    const start=await until(s=>s.streams===1);
    assert.equal(start.subscriptions.length,1);
    assert.equal(start.subscriptions[0].length,8);
    assert(!start.subscriptions[0].includes('sensor.other'));
    await pause(350);
    const baseline=await inject({update:['sensor.other','74']});
    await panel.locator(toggle[0]).evaluate(n=>{ n.focus();window.held=n; });
    let now=Date.now();
    await inject({update:['sensor.climate','27.4']});
    await temperature(27.4);
    assert(await panel.locator(toggle[0]).evaluate(n=>n===window.held&&document.activeElement===n),
      'an unrelated sensor replaced a switch under the finger');
    times.sensor=Date.now()-now;
    const first=await inject({});
    assert.deepEqual(first.reads.slice(baseline.reads.length),['/api/states/sensor.climate']);
    now=Date.now();
    await inject({burst:[45,100,110,157,159,170,202,204]});
    await Promise.all(pages.map((p,i)=>p.waitForFunction(s=>document.querySelector(s)?.value==='80',
      ['#haGrid [data-unit="light.lamp"] input[type=range]','#haConsolePanel [data-hc-eid="light.lamp"][data-hc-range=set_brightness]'][i],{timeout:4000})));
    times.burst=Date.now()-now;
    const second=await inject({});
    assert.deepEqual(second.reads.slice(first.reads.length),['/api/states/light.lamp']);
    for (const i of [0,1]) {
      now=Date.now();
      await pages[i].locator(toggle[i]).tap();
      await switched(i===0);
      times[i?'adminToHome':'homeToAdmin']=Date.now()-now;
    }
    assert.deepEqual((await inject({})).commands.map(c=>c[0]),['/api/services/input_boolean/turn_on','/api/services/input_boolean/turn_off']);
    const pair=admin.locator('[data-hc-card="e:climate.dual"] input[type=number]').first();
    await admin.locator('[data-hc-card="e:climate.dual"] .hc-more-btn').click();
    await pair.fill('20.5');
    await pair.evaluate(n=>{window.kept=n;});
    await inject({update:['sensor.climate','26.8']});
    await temperature(26.8);
    assert(await pair.evaluate(n=>n.value==='20.5'&&n===window.kept&&document.activeElement===n),'lost edit on another card');
    const search=admin.locator('#hcSearch');
    await search.fill('温度');
    await search.evaluate(n=>{n.setSelectionRange(1,1);window.kept=n;});
    await inject({update:['sensor.climate','24.6']});
    await temperature(24.6);
    assert(await search.evaluate(n=>n.value==='温度'&&n===window.kept&&document.activeElement===n&&n.selectionStart===1));
    await search.fill('');
    assert.equal(await pair.inputValue(),'20.5');
    const slider=admin.locator('[data-hc-eid="light.lamp"][data-hc-range=set_brightness]');
    const drag=cancel=>slider.evaluate((n,cancel)=>{
      const ptr=type=>new PointerEvent(type,{pointerType:'touch',pointerId:4,isPrimary:true,bubbles:true});
      n.dispatchEvent(ptr('pointerdown'));
      for (const v of [20,40,47,64]) {
        n.value=v;
        n.dispatchEvent(new Event('input',{bubbles:true}));
      }
      window.dispatchEvent(ptr(cancel?'pointercancel':'pointerup'));
    },cancel);
    await drag(true);
    await pause(180);
    assert.equal((await inject({})).commands.length,2);
    assert.equal(await slider.inputValue(),'80');
    await drag(false);
    await until(s=>s.commands.length===3);
    await panel.waitForFunction(()=>document.querySelector('#haGrid [data-unit="light.lamp"] input[type=range]')?.value==='64');
    await pause(250);
    assert.equal((await inject({})).commands.at(-1)[1].brightness_pct,64);
    await inject({online:false});
    await Promise.all(pages.map((p,i)=>p.locator(toggle[i]+':enabled').waitFor({state:'hidden',timeout:4000})));
    await inject({online:true});
    await switched(false);
    // Other family members can run the scene while a confirmation is open.
    await panel.locator('#haScenes button').first().tap();
    const confirm=panel.locator('#haConfirm');
    await confirm.waitFor({timeout:3000});
    await inject({update:['scene.home','2026-11-01T12:00:00+00:00']});
    await confirm.waitFor({state:'hidden',timeout:4000});
    assert.equal((await inject({})).commands.length,3);
    // Do not leave a background connection when neither UI is in use.
    const hide=hidden=>admin.evaluate(h=>{
      if(h) Object.defineProperty(document,'hidden',{configurable:true,value:true});
      else delete document.hidden;
      document.dispatchEvent(new Event('visibilitychange'));
    },hidden);
    await hide(true);
    await panel.evaluate(()=>setVisible(false));
    await panel.waitForFunction(()=>!window.__tsHaPanel.available());
    await pause(300);
    const idle=requests.length;
    await inject({update:['sensor.climate','23.1']});
    await until(s=>s.streams===0,6000);
    assert.equal(requests.length,idle,'HA reads after both pages went idle');
    await inject({update:['sensor.climate','23.3']});
    await hide(false);
    await admin.waitForFunction(()=>document.querySelector('#hcAdminGrid')?.innerText.includes('23.3'),null,{timeout:4000});
    await panel.evaluate(()=>setVisible(true));
    await panel.waitForFunction(()=>window.__tsHaPanel.available(),null,{timeout:6000});
    await panel.evaluate(()=>window.__tsHaPanel.open());
    await temperature(23.3);
    await until(s=>s.streams===1);
    await admin.locator('[data-ha-tab="layout"]').click();
    await inject({update:['sensor.climate','20.3']});
    await panel.waitForFunction(()=>document.querySelector('#haGrid')?.innerText.includes('20.3'));
    await admin.locator('[data-ha-tab="console"]').click();
    await temperature(20.3);
    assert.equal((await inject({})).commands.length,3);
    const warmer=panel.locator('#haGrid [data-unit="climate.desk"] [data-command=warmer]');
    const reduce=admin.locator('[data-hc-eid="climate.desk"][aria-label="降低设定温度"]');
    await warmer.tap({timeout:3500});
    await temperature(24.25);
    await admin.locator('[data-hc-eid="climate.desk"][aria-label="提高设定温度"]:disabled').waitFor({timeout:3000});
    assert(await warmer.isDisabled());
    await reduce.tap();
    await panel.locator('#haGrid [data-unit="climate.desk"] [data-command=warmer]:enabled').waitFor({timeout:3500});
    assert.deepEqual((await inject({})).commands.slice(3).map(x=>x[1]),[
      {entity_id:'climate.desk',temperature:24.25},{entity_id:'climate.desk',temperature:24}
    ]);
    // "Stop" remains usable even while an integration is slow to acknowledge opening.
    for (const [i,button] of [
      k=>panel.locator('#haGrid [data-unit="cover.drape"] [data-command="'+k+'"]'),
      k=>admin.locator('[data-hc-eid="cover.drape"][data-hc-act="'+k+'"]')
    ].entries()) {
      const open=button(i?'turn_on':'open');
      await open.tap({timeout:3500});
      await until(s=>s.commands.length===6+2*i);
      assert(await open.isDisabled());
      if (!i) assert(await button('shut').isDisabled());   // in the admin the other direction waits for its turn
      assert(await button('stop').isEnabled(),'the stop key was locked during motion');
      await button('stop').tap({timeout:1800});
      await until(s=>s.commands.length===7+2*i&&superseded.length===i+1);
      await temperature('55%');
      assert.deepEqual((await inject({})).commands.slice(-2).map(x=>x[0]),[
        '/api/services/cover/open_cover','/api/services/cover/stop_cover'
      ]);
    }
    assert.deepEqual(superseded,['home','admin']);
    assert(requests.length<105,'unexpected HA polling loop');
    assert.deepEqual(errors,[[],[]]);
    console.log('HA loopback ms',JSON.stringify(times));
  } catch(e){
    console.error('HA test requests',requests.slice(-20),'errors',errors);
    for (const p of pages) {
      if(!p.isClosed()) console.error(await p.locator('#haGrid,#haConsolePanel').first().textContent({timeout:300}).then(t=>t.trim().replace(/\s+/g,' ').slice(0,350),()=>'-'));
    }
    throw e;
  } finally {
    ctrl.abort();
    await Promise.all(pages.map(p=>p.close()));
    server.stdin.end();
    const timer=setTimeout(()=>server.kill(),3500);
    try{await exited;}finally{clearTimeout(timer);}
  }
};
