'use strict';
const assert=require('node:assert/strict');

// Exercise the production touch handlers against local fixtures only.
module.exports = async function checkHaCards(browser, openPage) {
  const state={ok:true,ha_rev:'1',plugins:{home_assistant:true},home_theme:{active:'vista'},
    alarms:[],messages:{recent:[]},music:{playing:false}};
  function row(id,key,name,label,value='on',attrs={},area='客厅') {
    const domain=id.split('.')[0];
    return {entity_id:id, name:name+' '+label, domain, state:value, state_text:value, attributes:attrs,
      controllable:!['sensor','binary_sensor'].includes(domain),is_on:!['off','unavailable','unknown'].includes(value),
      unavailable:['unknown','unavailable'].includes(value),device:{key,name,label,area}};
  }
  const ac=row('climate.a','a','立式空调','温控','cool',{temperature:27,current_temperature:27.5,
    min_temp:16,max_temp:30,target_temp_step:0.5,hvac_modes:['cool','heat','auto','fan_only','dry','off','invalid'],
    fan_modes:['auto','medium'],fan_mode:'auto',swing_modes:['off','both'],swing_mode:'off'});
  const home=[row('light.a','l','灯泡','灯','on',{brightness:190},'主卧'),
    row('switch.a','a','立式空调','电源'),row('sensor.pm','a','立式空调','室内PM2.5实际值','22'),
    row('sensor.grade','a','立式空调','室内PM2.5等级','优'),ac,
    row('sensor.d','d','门锁','工作状态','unknown'),row('sensor.b','d','门锁','电池','50%',{device_class:'battery'}),
    row('sensor.t','t','电表','今日用电','30.5kWh',{},'书房'),row('sensor.h','t','电表','累计用电','12845.7kWh',{},'书房'),
    row('media_player.tv','v','电视','电视','unavailable',{supported_features:384}),
    ...['播放','暂停','开机','关机','音量加','音量减'].map((l,i)=>row('button.b'+i,'v','电视','电视控制 '+l,'unavailable'))];
  const more=[row('switch.one','b1','排插','插口 1'),row('switch.two','b1','排插','插口 2','off'),
    row('cover.x','b2','窗帘','窗帘','open',{current_position:68,supported_features:11}),
    row('vacuum.x','b3','扫地机','扫地机','cleaning',{supported_features:8220}),
    row('fan.x','b4','风扇','风扇','on',{percentage_step:33.33,percentage:33,supported_features:1}),
    row('water_heater.x','b5','热水器','热水器','on',{current_temperature:41,temperature:42,min_temp:40,max_temp:43}),
    row('humidifier.x','b6','加湿器','加湿器','on',{current_humidity:35,humidity:50,max_humidity:50}),
    row('switch.quick','b7','冰箱','速冻功能状态'),row('switch.cool','b7','冰箱','速冷功能状态'),
    row('sensor.y','b7','冰箱','冷藏温度','4°C'),row('sensor.z','b7','冰箱','冷冻温度','-18°C'),
    row('sensor.q','b8','洗衣机','剩余时间','50分'),row('binary_sensor.g','b9','漏水报警','水浸','on',{device_class:'moisture'}),
    row('media_player.p','b10','客厅音箱','音箱','playing',{supported_features:1025,volume_level:0.4}),
    row('switch.one2','b11','排插','壁插','off',{},'书房'),row('scene.night','sc','晚安','晚安','on',{member_count:2})];
  let rows=home,connected=true;
  const writes=[];
  const status=()=>({ok:true,enabled:true,configured:true,connected,stale:!connected,entities:rows});
  const {page:p,errors}=await openPage(browser,'home',1280,async(url,req)=>{
    if(url==='/api/home/state') return {json:state};
    if(url==='/api/home/ha/status') return {json:status()};
    if(url==='/api/home/ha/call') {
      const cmd=req.postDataJSON();
      writes.push(cmd);
      const e=rows.find(x=>x.entity_id===cmd.entity_id);
      if(cmd.option!=null) e.attributes[cmd.action.slice(4)]=cmd.option;
      if(cmd.temperature) e.attributes.temperature=cmd.temperature;
      if(cmd.hvac_mode) e.state=cmd.hvac_mode;
      return {json:{ok:true,status:status(),entity:e}};
    }
  });
  const el=s=>p.locator('#haPage').locator(s), tap=s=>el(s).tap();
  const idle=()=>p.waitForFunction(()=>!document.querySelector('#haPage [aria-busy=true],#haRefresh:disabled'));
  const send=async(selector,entity_id,action,fields={})=>{
    await tap(selector);
    await idle();
    assert.deepEqual(writes.splice(0),[{entity_id,action,...fields}]);
  };
  const layout=async()=>{
    for (const active of ['classic','vista','gallery','buddy','spectrum']) {
      state.home_theme={active};
      await p.evaluate(view=>{st=view;render();},state);
      await p.waitForFunction(id=>document.documentElement.dataset.homeTheme===id,active);
      for (const [width,height] of [[1024,600],[600,1024],[1280,800],[800,1280]]) {
        await p.setViewportSize({width,height});
        await p.evaluate(()=>document.fonts.ready);
        const failures=await p.evaluate(()=>{
          const list=[];
          const b=document.querySelector('#haBody'), bar=document.querySelector('#haFilters');
          if (bar.scrollWidth>bar.clientWidth+1) list.push('tabs');
          if (b.scrollHeight>b.clientHeight+1) list.push('vertical scroll '+(b.scrollHeight-b.clientHeight));
          for(const unit of b.querySelectorAll('.ha-unit')) {
            const r=unit.getBoundingClientRect();
            const seen=list=>[...list].filter(x=>x.getClientRects().length);
            for(const x of seen(unit.querySelectorAll('button,input'))) {
              const q=x.getBoundingClientRect();
              if(q.left<r.left-1||q.right>r.right+1||q.top<r.top-1||q.bottom>r.bottom+1||x.scrollWidth>x.clientWidth+1)
                list.push(unit.dataset.unit+' '+(x.dataset.command||x.dataset.hc||x.tagName));
            }
            // The figure keeps its own place between the name and the keys.
            const parts=seen(unit.children).map(x=>x.getBoundingClientRect());
            if(parts.some((q,i)=>q.bottom>r.bottom+1||i&&q.top<parts[i-1].bottom-1)) list.push(unit.dataset.unit+' overlap');
            for(const x of unit.querySelectorAll('.hc-big:not(.hc-word)>b,.hc-metric:not(.hc-word)>b')) {
              const size=parseFloat(getComputedStyle(x).fontSize);
              if(x.scrollWidth>x.clientWidth+1||size<20||size%1) list.push(unit.dataset.unit+' digits '+x.textContent+' '+size);
            }
            const face=unit.querySelector('.hc-face');
            if(face&&face.scrollHeight>face.clientHeight+1) list.push(unit.dataset.unit+' figure '+(face.scrollHeight-face.clientHeight));
          }
          return list;
        });
        assert.deepEqual(failures,[],active+' '+width+' '+failures);
      }
    }
  };
  try {
    await p.waitForFunction(()=>window.__tsHaPanel?.available());
    await p.evaluate(()=>window.__tsHaPanel.open());
    await el('#haGrid>[data-kind=climate]').waitFor();
    assert.equal(await el('#haGrid .ha-unit').count(),5);
    assert.equal(await el('#haGrid>[data-kind=climate] .hc-modes button').count(),5);
    assert.match(await el('#haGrid>[data-kind=climate]').innerText(),/22/);
    assert.equal(await el('[data-kind=lock] [data-command]').count(),0);
    assert.match(await el('[data-kind=lock]').innerText(),/未知/);
    await layout();
    await tap('#haTabs [data-filter="room:主卧"]');
    assert.equal(await el('#haGrid .ha-unit').count(),1);
    await tap('[data-filter="常用"]');
    // Fan and swing have a key of their own on a card with enough room; it opens the details.
    await p.setViewportSize({width:800,height:1280});
    await tap('#haGrid [data-hc=fan_mode]');
    assert.equal(await el('#hcSheet').getAttribute('data-hvac'),'cool');   // same colour as the card
    await send('#hcContent [data-command="fan_mode:medium"]','climate.a','set_fan_mode',{option:'medium'});
    await tap('#hcSheet [data-hc=close]');
    await tap('#haGrid [data-hc=swing_mode]');
    await send('#hcContent [data-command="swing_mode:both"]','climate.a','set_swing_mode',{option:'both'});
    await tap('#hcSheet [data-hc=close]');
    await send('#haGrid [data-command=cooler]','climate.a','set_temperature',{temperature:26.5});
    await send('#haGrid [data-command="mode:heat"]','climate.a','set_hvac_mode',{hvac_mode:'heat'});
    await tap('#haGrid [data-kind=media] .hc-name');
    assert.equal(await el('#hcSheet').getAttribute('data-hvac'),'');
    assert.equal(await el('#hcContent .hc-keys button').count(),6);
    assert.equal(await el('#hcContent button:enabled').count(),0);
    await tap('#hcSheet [data-hc=close]');
    await tap('#haEdit');
    assert.equal(await el('#haGrid [data-unit]').count(),5);
    await tap('#haBack');
    rows=more; state.ha_rev='2';
    await p.evaluate(()=>poll());
    await el('#haGrid>[data-unit="switch.one"]').waitFor();
    await tap('[data-filter="全部"]');
    assert.equal(await el('#haGrid .ha-unit').count(),6);
    await layout();
    assert.match(await el('#haGrid>[data-unit="switch.one"] .hc-title').innerText(),/客厅/);
    // Every socket has its own key, on the card and in the details. There is no switch for "the first one".
    assert.equal(await el('#haGrid>[data-unit="switch.one"] .hc-head [data-command]').count(),0);
    assert.deepEqual(await el('#haGrid>[data-unit="switch.one"] .hc-chan').evaluateAll(a=>a.map(x=>[x.dataset.unit,x.getAttribute('aria-checked')])),
      [['switch.one','true'],['switch.two','false']]);
    await send('#haGrid .hc-chan[data-unit="switch.two"]','switch.two','turn_on');
    await tap('#haGrid>[data-unit="switch.one"] .hc-name');
    await send('#hcContent [data-unit="switch.one"] [data-command=main]','switch.one','turn_off');
    await tap('#hcSheet [data-hc=close]');
    await send('#haGrid [data-command=shut]','cover.x','turn_off');
    await send('#haGrid [data-command=pause]','vacuum.x','pause');
    await send('#haGrid [data-command="fan-100"]','fan.x','set_percentage',{percentage:100});
    await send('#haGrid [data-unit="water_heater.x"] [data-command=more]','water_heater.x','set_temperature',{temperature:43});
    assert(await el('[data-unit="humidifier.x"] [data-command=more]').isDisabled());
    await send('#haGrid [data-unit="humidifier.x"] [data-command=less]','humidifier.x','set_humidity',{option:49});
    await tap('#haPages button:last-child');
    assert.equal(await el('#haGrid .ha-unit').count(),5);
    assert.match(await el('[data-kind=fridge]').innerText(),/-18/);
    assert.equal(await el('#haGrid>[data-kind=fridge] .hc-head [data-command]').count(),0);
    assert.equal(await el('#haGrid>[data-kind=fridge] .hc-chan').count(),2);
    await tap('[data-kind=fridge] .hc-head [data-hc=details]');
    assert.match(await el('#hcContent [data-unit="switch.quick"]').innerText(),/速冻/);
    await tap('#hcSheet [data-hc=close]');
    assert.match(await el('[data-kind=alarm]').innerText(),/检测到水浸/);
    assert.match(await el('[data-kind=laundry]').innerText(),/50分/);
    await tap('#haGrid [data-kind=media] .hc-name');
    await send('#hcContent [data-command=volume_up]','media_player.p','volume_up');
    await tap('#hcSheet [data-hc=close]');
    await tap('#haScenes [data-unit]');
    await tap('#haCancel');
    assert.deepEqual(writes,[]);
    connected=false;
    await p.evaluate(()=>window.__tsHaPanel.refresh());
    await idle();
    assert.equal(await el('#haGrid [data-command]:enabled,#haScenes button:enabled').count(),0);
    assert.deepEqual(errors,[]);
  } finally {await p.close();}
};
