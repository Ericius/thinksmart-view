'use strict';
// Exercises the real authenticated bundle through the admin shell. Every API call is intercepted.
const assert=require('node:assert/strict');
const {project}=require('./check_ha_features.cjs');
const reply=json=>({json});
const loc='http://ha.invalid:8123';
const device=(key,name,label,area='客厅')=>({key,name,label,area});
const item=(entity_id,state,name,attributes={},device=null)=>({entity_id,state,attributes:{friendly_name:name,...attributes},device});
function sample(){
  const strip=Array.from({length:7},(_,i)=>item('switch.p'+i,i%2?'on':'off','插孔'+(i+1),{},device('plugs','书桌排插','插孔'+(i+1),'书房')));
  return project([
    item('climate.ac','heat','空调',{min_temp:16,max_temp:32,temperature:24,current_temperature:22,
      target_temp_step:0.5,hvac_modes:['heat','cool','off'],fan_modes:['low','auto','high'],fan_mode:'auto'},device('ac','客厅空调','空调')),
    item('sensor.indoor','21.5','室温',{device_class:'temperature',unit_of_measurement:'°C'},device('ac','客厅空调','室内温度')),
    item('light.room','on','顶灯',{brightness:153,supported_color_modes:['rgb','color_temp'],rgb_color:[2,110,220],
      color_temp_kelvin:3600,min_color_temp_kelvin:2500,max_color_temp_kelvin:6500},device('led','顶灯','灯光')),
    item('light.office','off','顶灯',{supported_color_modes:['onoff']},device('led2','顶灯','灯光','书房')),
    ...strip,
    item('input_select.preset','选项1','自定义选项',{options:Array.from({length:10},(_,i)=>'选项'+i)}),
    item('sensor.state','unknown','门状态',{},device('door','门锁','门 工作状态','玄关')),
    item('sensor.power','73','电量',{device_class:'battery',unit_of_measurement:'%'},device('door','门锁','电量','玄关')),
    item('media_player.tv','playing','电视',{supported_features:1|4|256|1024,volume_level:0.22},device('tv','电视','电视')),
    item('button.pause','unknown','暂停',{},device('tv','电视','播放控制 暂停')),
    item('button.turnoff','unknown','关闭',{},device('tv','电视','电视控制 关机')),
    item('climate.dual','heat_cool','双温区空调',{supported_features:2,hvac_modes:['heat_cool'],min_temp:16,max_temp:32,
      target_temp_low:19,target_temp_high:27,target_temp_step:0.5}),
    item('cover.car','open','车库',{device_class:'garage',supported_features:15,current_position:70}),
    item('button.other','unknown','display mode'),
    item('button.unsafe','unknown','display reset'),
    item('scene.movie','unknown','观影'),
    item('scene.away','unknown','离家'),
    item('scene.sleep','unknown','晚安'),
    item('sensor.broken','unavailable','温度',{device_class:'temperature'}),
  ]);
}
module.exports=async function checkHaConsole(browser,openPage){
  const rows=sample(),writes=[],saves=[],other=[],reads=[];
  let available=true,omit=false,fail=false,enabled=true,revision='100',favorites=null,slow=null;
  const status=()=>({ok:true,configured:true,enabled,connected:available,stale:!available,
    entities:rows.filter(e=>!omit||e.entity_id!=='light.room')});
  const settings=()=>({ok:true,enabled,url:loc,token_set:true,entities:rows.map(e=>e.entity_id),aliases:{},favorites,revision,status:status()});
  const {page:p,errors}=await openPage(browser,'admin',390,async(url,req)=>{
    if(url==='/admin/api/ha/call'){
      writes.push(req.postDataJSON());
      await slow;
      return reply({ok:true,status:status()});
    }
    if(url==='/admin/api/ha'){
      if(req.method()==='POST'){
        const body=req.postDataJSON();saves.push(body);
        favorites=body.favorites??favorites;revision=String(+revision+1);
      }else reads.push(req.url());
      if(fail) return {status:502,json:{ok:false,error:'连接中断'}};
      return reply(settings());
    }
    if(req.method()==='POST'&&url.includes('/ha/'))other.push(url);
    return reply({ok:true,logged_in:true,plugins:{home_assistant:true},settings:{},items:[],themes:[]});
  });
  const $=sel=>p.locator(sel);
  const card=k=>$('#haConsolePanel [data-hc-card="'+k+'"]');
  const ctrl=(eid,act)=>$('#haConsolePanel [data-hc-eid="'+eid+'"][data-hc-act="'+act+'"]');
  const expand=k=>card(k).locator('.hc-more-btn').click();
  const ready=()=>p.waitForFunction(()=>!document.querySelector('#haForm')?.disabled&&document.querySelector('#hcAdminGrid'));
  const expectWrite=async(doAction,data)=>{
    const n=writes.length;
    await doAction();
    // Steps of a slider or a button go out as one command, a moment after the last one.
    for(let i=0;i<60&&writes.length===n;i++) await p.waitForTimeout(50);
    await p.waitForTimeout(120);
    assert.equal(writes.length,n+1,JSON.stringify(data));assert.deepEqual(writes[n],{...data,revision});
    assert.equal(await $('#haForm').evaluate(f=>f.disabled),false);
  };
  const drag=(eid,k,v)=>p.locator('[data-hc-eid="'+eid+'"][data-hc-range="'+k+'"]').evaluate((el,v)=>{
    el.value=String(v);
    el.dispatchEvent(new Event('input',{bubbles:true}));
    el.dispatchEvent(new Event('change',{bubbles:true}));
  },v);
  const width=async w=>{
    await p.setViewportSize({width:w,height:830});
    const issues=await p.evaluate(()=>{
      const result=[];
      for(const el of document.querySelectorAll('#haAdminCard, #haAdminCard :is(.hc-card,.hc-drawer,.hc-chips,.hl-preview,.hl-grid,.hl-row,.hc-hd)')){
        if(el.offsetWidth>0 && (el.scrollWidth>el.clientWidth+2 || el.getBoundingClientRect().right>innerWidth+2))
          result.push([el.className,el.clientWidth,el.scrollWidth]);
      }
      return result;
    });
    assert.deepEqual(issues,[],'overflow '+w+': '+JSON.stringify(issues));
  };
  const refresh=async()=>{await $('#btnHaLiveRefresh').click();await ready();};
  const tab=t=>$('[data-ha-tab="'+t+'"]').click();
  try {
    await p.evaluate(()=>{location.hash='cfg-ha';window.prompts=[];window.confirm=m=>{prompts.push(m);return !!window.approve;};});
    await ready();
    assert.equal(await $('#hcAdminGrid article').count(),12);
    assert.equal(await ctrl('button.unsafe','press').count(),0);
    assert.match(await card('d:door').innerText(),/状态未知/);
    assert.equal(await card('d:door').locator('[data-hc-act]').count(),0);
    await $('[data-hc-flt=need]').click();
    assert(await card('d:door').isVisible());
    assert.doesNotMatch(await card('d:door').innerText(),/离线/);
    await $('[data-hc-flt=all]').click();
    assert(await p.evaluate(()=>['playing','paused','idle'].every(state=>
      tsHaModel.isOn({state,domain:'media_player',controllable:true,is_on:false}))));
    assert.match(await card('d:led').innerText(),/客厅/);
    assert.match(await card('d:led2').innerText(),/书房/);
    assert.equal(await card('d:plugs').locator('.hc-hd [role=switch]').count(),0);
    assert.equal(await card('d:led2').locator('input[type=range]').count(),0);
    await expand('d:plugs');
    assert.equal(await card('d:plugs').locator('[role=switch]').count(),7);
    await expand('d:tv');
    assert.equal(await ctrl('button.pause','press').count(),0);
    assert.equal(await ctrl('media_player.tv','media_play_pause').count(),1);
    await ctrl('button.turnoff','press').click();
    await ctrl('button.other','press').click();
    await ctrl('cover.car','turn_off').click();
    assert.equal(await p.evaluate(()=>prompts.length),3);
    const select=ctrl('input_select.preset','input_select_value');
    assert.equal(await select.locator('option').count(),10);
    await select.selectOption({label:'选项9'});
    assert.equal(await select.inputValue(),JSON.stringify('选项1'));
    assert.equal(writes.length,0);
    await p.evaluate(()=>{window.approve=true;});
    await expectWrite(()=>select.selectOption({label:'选项9'}),{entity_id:'input_select.preset',action:'input_select_value',option:'选项9'});
    await expectWrite(()=>ctrl('switch.p6','turn_on').click(),{entity_id:'switch.p6',action:'turn_on'});
    await expectWrite(()=>ctrl('climate.ac','set_temperature').last().click(),{entity_id:'climate.ac',action:'set_temperature',temperature:24.5});
    // Safari on phones drops the tap if a button is built anew in the same moment: a refresh leaves them all in place.
    await p.evaluate(()=>{window.marked=[...document.querySelectorAll('#haConsolePanel button')];});
    await expectWrite(async()=>{for(let i=0;i<3;i++) await ctrl('climate.ac','set_temperature').last().click();},
      {entity_id:'climate.ac',action:'set_temperature',temperature:26});   // on top of the 24.5 from above
    assert.deepEqual(await p.evaluate(()=>marked.filter(b=>!b.isConnected).map(b=>b.outerHTML.slice(0,120))),[]);
    // A slow command locks nothing. The next one waits for its turn, both show their result at once.
    let go;slow=new Promise(r=>{go=r;});
    const first=writes.length,sockets=card('d:plugs').locator('[role=switch]');
    await sockets.nth(0).click();
    await sockets.nth(2).click();
    assert.deepEqual(await sockets.evaluateAll(els=>els.slice(0,3).map(x=>x.getAttribute('aria-checked'))),['true','true','true']);
    assert.equal(await $('#haForm').evaluate(f=>f.disabled),false);
    assert.equal(await sockets.evaluateAll(els=>els.filter(x=>x.disabled).length),0);
    await p.waitForTimeout(200);
    assert.equal(writes.length,first+1);
    slow=null;go();
    for(let i=0;i<60&&writes.length<first+2;i++) await p.waitForTimeout(50);
    assert.deepEqual(writes.slice(first).map(w=>[w.entity_id,w.action]),[['switch.p0','turn_on'],['switch.p2','turn_on']]);
    await p.waitForTimeout(120);
    await expectWrite(()=>drag('light.room','set_brightness',73),{entity_id:'light.room',action:'set_brightness',brightness_pct:73});
    await expand('d:led');
    await expectWrite(()=>drag('light.room','light_kelvin',4200),{entity_id:'light.room',action:'light_kelvin',option:4200});
    await expectWrite(()=>drag('media_player.tv','media_volume',46),{entity_id:'media_player.tv',action:'media_volume',option:0.46});
    await expand('e:climate.dual');
    const pair=card('e:climate.dual').locator('input[type=number]');
    await pair.first().fill('29');
    const count=writes.length;
    await ctrl('climate.dual','climate_range').click();
    assert.equal(writes.length,count);
    await pair.first().fill('20.5');
    await expectWrite(()=>ctrl('climate.dual','climate_range').click(),{entity_id:'climate.dual',action:'climate_range',option:[20.5,27]});
    for (const w of [320,390,820,1440]) {
      await width(w);
      assert(await $('#hcType').evaluate(el=>el.getBoundingClientRect().height>=44),'type filter too short');
      assert(await select.evaluate(el=>el.getBoundingClientRect().height>=44),'option picker too short');
    }
    await $('#hcSearch').fill('书房 插孔7');
    assert.equal(await $('#hcAdminGrid article:visible').count(),1);
    await $('#hcSearch').fill('');
    await $('[data-hc-flt=scenes]').click();
    assert.equal(await $('#hcAdminGrid').count(),0);
    assert.equal(await $('[data-hc-eid="scene.movie"]').count(),1);
    assert.deepEqual(await $('.hc-sc-btn').evaluateAll(els=>els.map(e=>e.dataset.art)),['movie','away','night']);
    const scene=()=>ctrl('scene.away','turn_on').click();
    await p.evaluate(()=>{window.approve=false;});
    const beforeScene=writes.length;
    await scene();
    assert.match(await p.evaluate(()=>prompts.at(-1)),/离家/);
    assert.equal(writes.length,beforeScene);
    await p.evaluate(()=>{window.approve=true;});
    await expectWrite(scene,{entity_id:'scene.away',action:'turn_on'});
    await $('[data-hc-flt=all]').click();
    let n=writes.length;
    await tab('layout');
    assert.equal(await $('.hl-tile').count(),6);
    await $('[data-hl=next]').click();assert.equal(await $('.hl-tile').count(),6);
    await $('[data-hl=portrait]').click();
    await $('[data-hl=manage]').click();
    await $('[data-hl=remove]').first().click();
    await $('[data-hl=add][data-id="media_player.tv"]').click();
    await $('[data-hl=up][data-id="media_player.tv"]').click();
    for (const w of [320,390,1440]) await width(w);
    assert.deepEqual([writes.length,saves.length],[n,0]);
    const order=await $('.hl-tile').evaluateAll(els=>els.map(el=>el.dataset.hlEdit));
    assert.equal(order[4],'d:tv');
    await tab('console');
    assert.equal(await $('#haConsolePanel :is([data-hc-act],[data-hc-range]):enabled').count(),0);
    await $('#btnHaSave').click();
    await ready();
    assert.equal(saves.length,1);
    assert.equal(saves[0].favorites.length,6);
    assert.equal(saves[0].favorites[4],'media_player.tv');
    assert.equal(saves[0].revision,'100');
    assert.equal('token' in saves[0],false);
    omit=true;await refresh();
    assert.match(await card('d:led').innerText(),/缺失/);
    assert.equal(await ctrl('light.room','turn_off').count(),0);
    omit=false;available=false;await refresh();
    assert.equal(await $('#haConsolePanel :is([data-hc-act],[data-hc-range]):enabled').count(),0);
    available=true;await refresh();
    assert.ok(await ctrl('light.room','turn_off').isEnabled());
    fail=true;await refresh();
    assert.equal(await $('#haConsolePanel :is([data-hc-act],[data-hc-range]):enabled').count(),0);
    fail=false;await refresh();
    assert.ok(await ctrl('light.room','turn_off').isEnabled());
    await p.clock.setFixedTime(new Date('2026-06-20T08:28:00Z'));
    await ctrl('light.room','turn_off').click();
    await p.waitForFunction(()=>document.querySelector('[data-hc-eid="light.room"][data-hc-act="turn_off"]:enabled'));
    assert.equal(writes.length,n);
    await tab('layout');
    const hiddenReads=reads.length;
    await p.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'));});
    await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
    assert.equal(reads.length,hiddenReads);
    // The admin shell rechecks local settings on resume. It must not force a network HA refresh in layout.
    await p.evaluate(()=>{delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));});
    await p.waitForFunction(()=>!document.querySelector('#haForm').disabled);
    assert.ok(reads.slice(hiddenReads).every(u=>!new URL(u).searchParams.has('refresh')));
    await tab('console');
    enabled=false;
    await $('#btnHaLiveRefresh').click();
    await p.waitForFunction(()=>document.querySelector('#haEnable').getAttribute('aria-checked')==='false');
    assert.equal(await $('#haConsolePanel :is([data-hc-act],[data-hc-range],.hc-card)').count(),0);
    assert.equal(writes.length,n);
    assert.deepEqual(other,[]);
    assert.deepEqual(errors,[]);
  }finally{await p.close();}

  const state={ok:true,ha_rev:revision,plugins:{home_assistant:true},home_theme:{active:'vista'},
    alarms:[],messages:{recent:[]},music:{playing:false}};
  enabled=true;
  const changes=[];
  const screen=await openPage(browser,'home',1280,async(url,req)=>{
    if(url==='/api/home/state')return reply(state);
    if(url==='/api/home/ha/status')return reply({...status(),revision,favorites});
    if(url==='/api/home/ha/favorites'){
      changes.push({data:req.postDataJSON(),local:req.headers()['x-ts-ha-view']});
      revision=state.ha_rev=String(+revision+1);
      favorites=req.postDataJSON().favorites;
      return reply({ok:true,revision});
    }
    if(url==='/api/home/ha/call')return reply({ok:!other.push('unexpected command')});
  });
  const panel=screen.page;
  try {
    await panel.waitForFunction(()=>window.__tsHaPanel?.available());
    await panel.evaluate(()=>{localStorage.setItem('ts.ha.pins.v1','["switch.p1"]');window.__tsHaPanel.open();});
    await panel.locator('#haGrid article').first().waitFor();
    const order=()=>panel.locator('#haGrid article').evaluateAll(els=>els.map(x=>x.dataset.unit));
    assert.deepEqual(await order(),favorites);
    await panel.locator('#haEdit').click();
    const expected=[favorites[1],favorites[0],...favorites.slice(2)], base=revision;
    await panel.locator('#haGrid button[data-order=down]').first().click();
    await panel.locator('#haSave').click();
    await panel.locator('#haGrid article').first().waitFor();
    assert.deepEqual(changes,[{data:{revision:base,favorites:expected},local:'1'}]);
    assert.deepEqual(await order(),expected);
    assert.deepEqual(other,[]);
    assert.deepEqual(screen.errors,[]);
  }finally{await panel.close();}
};
