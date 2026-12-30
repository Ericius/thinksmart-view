'use strict';
const assert = require('node:assert/strict');

// Render only local fixture data. No command is expected, including for a swipe or a details tap.
module.exports = async function checkHaLayout(browser, openPage) {
  const state={ok:true,ha_rev:'1',plugins:{home_assistant:true},home_theme:{active:'vista'},
    alarms:[],messages:{recent:[]},music:{playing:false}};
  function row(id,key,name,label,value,attributes={},area='客厅') {
    const domain=id.split('.')[0];
    return {entity_id:id,domain,name,device:{key,name,label,area},attributes,
      state:value,state_text:value,unavailable:['unknown','unavailable'].includes(value),
      controllable:!['sensor','binary_sensor','lock'].includes(domain),is_on:value==='on'};
  }
  const ac=row('climate.ac','ac','客厅空调','空调','cool',{temperature:26,current_temperature:25,min_temp:16,max_temp:30,
    hvac_modes:['auto','heat','cool','dry','fan_only'],fan_modes:['low','high'],swing_modes:['off','both']});
  const lamp={...row('light.a','l','阅读灯','灯','off',{supported_color_modes:['color_temp'],
    min_color_temp_kelvin:2700,max_color_temp_kelvin:6500}),panel_controls:['light_kelvin']};
  const smoke=row('binary_sensor.b','d','厨房告警','烟雾','on',{device_class:'smoke'},'厨房');
  const sample=[lamp,row('sensor.t','d','厨房告警','温度','20°C',{device_class:'temperature'},'厨房'),
    row('sensor.h','d','厨房告警','湿度','40%',{device_class:'humidity'},'厨房'),smoke,
    row('binary_sensor.w','w','阳台窗','接触','off',{device_class:'window'},'东区 · 阳台'),
    row('sensor.p','p','插座','瞬时功率','12 W',{device_class:'power'},'西区 · 阳台'),
    row('light.m1','m','双路灯','左侧','on'),row('light.m2','m','双路灯','右侧','off'),
    row('media_player.tv','v','电视','播放','unavailable'),ac,
    row('sensor.t1','t','温度计','室温','23°C',{device_class:'temperature'},'Living Room')];
  let rows=sample,online=true;
  const writes=[],reads=[];
  const {page:p,errors}=await openPage(browser,'home',800,async(url,req)=>{
    if(url==='/api/home/state') return {json:state};
    if(url==='/api/home/ha/status') return {json:{ok:true,enabled:true,configured:true,connected:online,stale:!online,entities:rows}};
    if(url==='/api/home/ha/inspect'){
      const payload=req.postDataJSON();
      assert.equal(req.headers()['x-ts-ha-view'],'1');
      reads.push(payload);
      return {json:{ok:true,start:1773913600,end:1774000000,min:20,max:25,delta:5,points:[[1773913600,20],[1774000000,25]]}};
    }
    if(url.startsWith('/api/home/ha/')) writes.push([url,req.method()]);
  });
  const at=s=>p.locator('#haPage').locator(s),tap=s=>at(s).tap();
  const idle=()=>p.waitForFunction(()=>!document.querySelector('#haRefresh:disabled'));
  const refresh=async data=>{
    rows=data;
    await p.evaluate(()=>window.__tsHaPanel.refresh());
    await idle();
  };
  const inspect=async key=>{
    const issues=await p.evaluate(()=>{
      const b=document.querySelector('#haBody'),bar=document.querySelector('#haFilters'),out=[];
      if(b.scrollHeight>b.clientHeight+1)out.push('body overflow');
      if(bar.scrollWidth>bar.clientWidth+1)out.push('filter overflow');
      for(const card of b.querySelectorAll('.ha-unit')){
        const r=card.getBoundingClientRect();
        for(const el of card.querySelectorAll('button,input,.hc-face,.hc-metrics,.hc-modes,.hc-dim,.hc-chans')){
          if(!el.getClientRects().length) continue;
          const q=el.getBoundingClientRect();
          if (q.left<r.left-1||q.right>r.right+1||q.top<r.top-1||q.bottom>r.bottom+1 ||
              el.tagName==='BUTTON' && q.height<43) out.push([card.dataset.unit,el.className,q.width,q.height]);
        }
      }
      return out;
    });
    assert.deepEqual(issues,[],key+' '+JSON.stringify(issues));
  };
  async function swipe(locator,dx,dy=0){
    await locator.evaluate((el,[dx,dy])=>{
      const fire=(name,x,y)=>el.dispatchEvent(new PointerEvent(name,{bubbles:true,pointerId:5,isPrimary:true,
        clientX:x,clientY:y,pointerType:'touch'}));
      fire('pointerdown',360,180);fire('pointerup',360+dx,180+dy);
    },[dx,dy]);
  }
  try {
    await p.setViewportSize({width:800,height:1280});
    await p.waitForFunction(()=>window.__tsHaPanel?.available());
    await p.evaluate(()=>window.__tsHaPanel.open());
    await at('.ha-unit').first().waitFor();
    await idle();
    await tap('[data-filter="全部"]');
    assert.equal(await at('.hc-warning').count(),1);
    assert.match(await at('.hc-warning .hc-face').innerText(),/检测到烟雾/);
    assert.match(await at('[data-kind="contact"]').innerText(),/已关闭/);
    assert.equal(await at('[data-kind="energy"]').count(),1);
    // Two circuits: a key for each of them on the card, no switch that would stand for both.
    assert.equal(await at('#haGrid>[data-unit="light.m1"] .hc-head [data-command]').count(),0);
    assert.equal(await at('#haGrid>[data-unit="light.m1"] .hc-chan').count(),2);
    assert.equal(await at('[data-kind="media"] .ha-toggle').count(),0);
    const lampFace=at('#haGrid>[data-unit="light.a"] .hc-face');
    await lampFace.tap();                  // the free area of a card opens the details
    assert(await at('[data-editor="light_kelvin"] input').isVisible());
    await tap('[data-hc="close"]');
    // The television is only switched off: it is no fault, and "设备离线" below still finds it.
    await tap('[data-filter="需关注"]');
    assert.equal(await at('#haGrid>.ha-unit').count(),1);
    assert.equal(await at('#haGrid>[data-unit="media_player.tv"]').count(),0);
    await tap('[data-hc="types"]');
    for (const [name,id] of [['多路控制','light.m1'],['可调灯光','light.a'],['设备离线','media_player.tv']]) {
      await tap('[data-filter="find:'+name+'"]');
      assert.equal(await at('#haGrid>.ha-unit').count(),1);
      assert.equal(await at('#haGrid>.ha-unit').getAttribute('data-unit'),id);
      await tap('[data-hc="types"]');
    }
    await tap('[data-filter="type:灯光"]');
    assert.equal(await at('#haGrid>.ha-unit').count(),2);
    await tap('[data-hc="types"]');
    assert.equal(await at('#hcContent [data-filter$="阳台"]').count(),2);
    await tap('#hcContent [data-filter="room:西区 · 阳台"]');
    assert.equal(await at('#haGrid .ha-unit').count(),1);
    await tap('[data-filter="全部"]');
    await swipe(lampFace,-125,185);
    assert(await at('#haPages button:first-child').isDisabled());
    await swipe(lampFace,-125,5);
    assert(await at('#haPages button:last-child').isDisabled());
    assert.equal(await at('#haGrid>.ha-unit').count(),2);
    await swipe(at('.ha-unit').first(),150);
    assert(await at('#haPages button:first-child').isDisabled());
    const others=[lamp,...sample.slice(1,4),sample[4],sample[5],...sample.slice(6,8)].reduce((sets,e)=>{
      (sets[e.device.key]??=[]).push(e); return sets;
    },{});
    const groups=Object.values(others);
    const scene=row('scene.n','n','晚安','快捷','on');
    for(const [width,height] of [[600,1024],[1024,600],[800,1280],[1280,800]]){
      await p.setViewportSize({width,height});
      for(let n=1;n<=6;n++)for(let place=0;place<n;place++){
        const list=groups.slice(0,n-1);
        list.splice(place,0,[ac]);
        await refresh(list.flat());
        assert.equal(await at('#haGrid>.ha-unit').count(),n);
        await inspect(`${width}/${n}/${place}`);
      }
      await refresh([scene,ac,...groups.flat()]);
      await inspect('scenes '+width);
    }
    const battery=(key,value,unit='%')=>row('sensor.'+key,key,'电池 '+key,'电量',value,{device_class:'battery',unit_of_measurement:unit});
    const pm=row('sensor.pm','ac','客厅空调','PM2.5','124',{device_class:'pm25',unit_of_measurement:'µg/m³'});
    const h=row('sensor.h','th','书房温湿度','湿度','40',{device_class:'humidity',unit_of_measurement:'%'});
    const t=row('sensor.t','th','书房温湿度','温度','23',{device_class:'temperature',unit_of_measurement:'°C'});
    const main=[{...ac,is_on:true},pm,t,h,battery('low','20'),battery('ok','21'),battery('volts','3.1','V')];
    await refresh(main);
    assert.equal(await at('#haGrid>.ha-unit').count(),5);
    assert.equal(await at('#haGrid .hc-warning').count(),1);
    await tap('[data-hc=types]');
    assert.equal(await at('.hc-group-label').count(),3);      // kinds, quick search, rooms
    await tap('[data-filter="find:电量偏低"]');
    assert.equal(await at('#haGrid>.ha-unit').count(),1);
    assert.match(await at('#haGrid').innerText(),/电量偏低/);
    await refresh(main.filter(e=>e.entity_id!=='sensor.low'));
    assert.match(await at('#haEmpty').innerText(),/暂无符合/);
    await tap('[data-filter="全部"]');
    await tap('[data-hc=types]');
    // All four remaining devices have history. A filter should narrow the list.
    assert.equal(await at('[data-filter="find:历史趋势"]').count(),0);
    await tap('[data-hc=close]');
    await refresh([...main.filter(e=>e.entity_id!=='sensor.low'),lamp]);
    await tap('[data-hc=types]');
    await tap('[data-filter="find:历史趋势"]');
    assert.equal(await at('#haGrid>.ha-unit').count(),4);
    await tap('[data-filter="全部"]');
    assert.deepEqual(reads,[]);
    for(const [w,hgt] of [[800,1280],[1280,800]]) {
      await p.setViewportSize({width:w,height:hgt});
      await refresh(main);
      await inspect('trend '+w);
      await tap('[data-kind=climate] .hc-head [data-hc=details]');
      assert.equal(await at('#hcContent .hc-symbols button svg').count(),5);
      assert.equal(await at('#hcContent .hc-dial').count(),1);
      assert.equal((await at('#hcContent').innerText()).match(/26°C/g)?.length,1);
      assert(await at('#hcContent [data-command=warmer]').isEnabled());
      assert(await at('#hcContent .hc-panel').evaluate(n=>n.scrollWidth<=n.clientWidth+1));
      await tap('#hcContent .hc-history');
      await at('.hf-chart').waitFor({timeout:3000});
      assert.equal(reads.at(-1).entity_id,'sensor.pm');
      await tap('[data-viewback]');
      assert(await at('#hcContent .hc-dial').isVisible());
      await tap('[data-hc=close]');
      await tap('[data-hc=trend][data-sensor="sensor.h"]');
      await at('.hf-chart').waitFor({timeout:3000});
      assert.equal(reads.at(-1).kind,'history');
      assert.equal(reads.at(-1).hours,24);
      assert.equal(reads.at(-1).entity_id,'sensor.h');
      await tap('[data-hc=close]');
    }
    online=false;
    await refresh(main);
    assert.equal(await at('#haGrid [data-hc=trend]:enabled').count(),0);
    assert.equal(await at('#haGrid [data-command]:enabled').count(),0);
    assert.equal(reads.length,4);
    online=true;
    await refresh([lamp,{...sample[5],state:'unknown',unavailable:true},sample[7]]);
    await tap('[data-hc=types]');
    assert.equal(await at('[data-filter="find:设备离线"]').count(),0);
    await tap('[data-filter="find:状态未知"]');
    assert.equal(await at('#haGrid>.ha-unit').count(),1);
    assert.equal(await at('#haGrid>.ha-unit').getAttribute('data-unit'),'sensor.p');
    await tap('[data-filter="需关注"]');
    assert.equal(await at('#haGrid>.ha-unit').count(),1);
    await refresh([lamp,sample[5],sample[7]]);
    assert.match(await at('#haEmpty').innerText(),/关注/);
    assert.deepEqual(writes,[]);
    assert.deepEqual(errors,[]);
  } finally {await p.close();}
};
