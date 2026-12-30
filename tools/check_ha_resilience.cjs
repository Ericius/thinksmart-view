'use strict';
// Deterministic fixtures. No browser request can reach a home or change an appliance.
const assert=require('node:assert/strict');
module.exports=async function(browser, openPage) {
  const state={ok:true,plugins:{home_assistant:true},ha_rev:'r1',home_theme:{active:'vista'},
    music:{playing:false},alarms:[],messages:{recent:[]}};
  const row=(id,key,name,label,value,attributes={})=>{
    const domain=id.split('.')[0];
    return {entity_id:id,domain,device:{key,name,label,area:'一楼 · 书房'},name,
      state:value,state_text:value,is_on:['on','cool','heat'].includes(value),attributes,
      unavailable:['unavailable','unknown'].includes(value),controllable:!domain.endsWith('sensor'),panel_controls:[]};
  };
  const a=row('light.west','dual','双路阅读灯','西侧','off');
  const b=row('light.east','dual','双路阅读灯','东侧','on');
  const absent={...a,state:'unavailable',missing:true,unavailable:true,controllable:false};
  const ac=row('climate.room','ac','房间空调','温控','cool',{current_temperature:23,temperature:24,min_temp:16,max_temp:31,
    target_temp_step:0.5,hvac_modes:['off','auto','cool','heat','dry','heat_cool','fan_only'],fan_modes:['auto','high','low']});
  const t=row('sensor.room','ac','房间空调','当前室内温度','23',{device_class:'temperature',unit_of_measurement:'°C'});
  const target=row('sensor.set','ac','房间空调','目标温度','24',{device_class:'temperature',unit_of_measurement:'°C'});
  const mode={...row('select.mode','opts','会议室风机','场景','一',{options:['一','二','三','四','五','六','七','八']}),panel_controls:['select_value']};
  const full=[a,b,ac,t,target,mode];
  let rows=full,online=true,gap=false,single=false;
  const reads=[],writes=[];
  const status=()=>({ok:true,enabled:true,configured:true,connected:online,stale:!online,entities:rows});
  const {page:p,errors}=await openPage(browser,'home',1280,async(url,req)=>{
    if(url==='/api/home/state')return {json:state};
    if(url==='/api/home/ha/status')return {json:status()};
    if(url==='/api/home/ha/inspect'){
      const q=req.postDataJSON();reads.push(q);
      const start=1788000000,end=start+q.hours*3600;
      const points=single?[[start,0]]:gap?[[start,0],[start+2500,null],[end,24]]:[[start,0],[start+300,23],[end,24]];
      return {json:{ok:true,start,end,min:0,max:single?0:24,points}};
    }
    if(url==='/api/home/ha/call'){
      const q=req.postDataJSON();writes.push(q);
      return {json:{ok:true,status:status(),entity:rows.find(r=>r.entity_id===q.entity_id)}};
    }
    if(url.includes('/ha/'))errors.push('unexpected '+url);
  });
  const el=s=>p.locator('#haPage').locator(s), tap=s=>el(s).tap({timeout:3400});
  const idle=()=>p.waitForFunction(()=>!document.querySelector('#haRefresh:disabled,#haPage [aria-busy=true]'));
  const refresh=async items=>{rows=items;await p.evaluate(()=>window.__tsHaPanel.refresh());await idle();};
  const details=id=>tap('#haGrid>[data-unit="'+id+'"] .hc-head [data-hc=details]');
  const close=()=>tap('#hcSheet [data-hc=close]');
  try{
    await p.waitForFunction(()=>window.__tsHaPanel?.available());
    await p.evaluate(()=>window.__tsHaPanel.open());
    await el('#haGrid>.ha-unit').first().waitFor();await idle();
    await tap('[data-filter="全部"]');
    await refresh([absent,...full.slice(1)]);
    const west='#haGrid>[data-unit="light.west"]';
    assert.equal(await el(west+' .hc-head [data-command]').count(),0,'a channel cannot become master');
    assert(await el(west+' .hc-chan[data-unit="light.west"]').isDisabled());
    assert(await el(west+' .hc-chan[data-unit="light.east"]').isEnabled());
    assert.match(await el(west).innerText(),/缺少 1 项/);
    await tap('[data-hc=types]');await tap('[data-filter="find:状态缺失"]');
    assert.equal(await el('#haGrid>.ha-unit').count(),1);
    await details('light.west');
    assert.equal(await el('#hcContent [data-unit="light.west"] [data-command]:enabled').count(),0);
    await tap('#hcContent [data-unit="light.east"] [data-command=main]');await idle();
    assert.deepEqual(writes,[{entity_id:'light.east',action:'turn_off'}]);
    await close();await refresh(full);
    assert.match(await el('#haEmpty').innerText(),/暂无符合/);
    await tap('[data-filter="全部"]');
    await details('select.mode');
    await tap('.hf-fold summary');
    await refresh([...full.slice(0,-1),{...mode,state:'二'}]);
    assert(await el('.hf-fold[open]').isVisible());
    await tap('.hf-fold button[data-fx=select_value]:last-child');
    assert(await el('#haConfirm').isVisible());
    online=false;await refresh(full);
    assert(await el('#haConfirm').isHidden());assert(await el('#hcSheet').isHidden());
    assert.equal(await el('#haGrid [data-command]:enabled,#haGrid [data-hc=trend]:enabled').count(),0);
    online=true;await refresh(full);
    assert.equal(reads.length,0);
    for(const [width,height] of [[800,1280],[1280,800]]){
      await p.setViewportSize({width,height});
      await details('climate.room');
      const content=el('#hcContent');
      assert(await content.evaluate(n=>n.scrollWidth<=n.clientWidth+1));
      assert.equal(await el('#hcContent .hc-symbols button').count(),6);
      gap=true;
      await tap('.hc-setpoint');
      const plot=el('.hf-plot');await plot.waitFor({timeout:3200});
      assert.equal(reads.at(-1).entity_id,'sensor.set');
      assert.equal(await el('.hf-series').getAttribute('d').then(s=>s.includes('L')),false);
      assert.equal(await el('.hf-chart>circle').count(),2);
      await plot.tap({position:{x:10,y:35}});
      assert.equal(await el('.hf-point b').innerText(),'0°C');
      await plot.press('End');assert.equal(await el('.hf-point b').innerText(),'24°C');
      await plot.press('ArrowLeft');assert.equal(await plot.getAttribute('aria-valuenow'),'0');
      const box=await plot.boundingBox();
      await p.mouse.move(box.x+10,box.y+50);await p.mouse.down();
      await p.mouse.move(box.x+box.width-10,box.y+47,{steps:8});await p.mouse.up();
      assert.equal(await plot.getAttribute('aria-valuenow'),'1');
      single=true;await tap('[data-hours="6"]');
      await el('.hf-plot[aria-valuemax="0"]').waitFor({timeout:3200});
      assert.equal(await el('.hf-point b').innerText(),'0°C');
      assert.match(await el('.hf-hint').innerText(),/一条记录/);
      assert(await content.evaluate(n=>n.scrollWidth<=n.clientWidth+1));
      await tap('[data-viewback]');single=false;gap=false;
      await tap('#hcContent .hc-history[data-unit="sensor.room"]');
      await plot.waitFor({timeout:3200});
      assert.equal(reads.at(-1).entity_id,'sensor.room');
      await refresh([a,b,ac,{...t,missing:true,unavailable:true},target,mode]);
      assert.equal(await plot.count(),0);
      await close();await refresh(full);
    }
    assert.deepEqual(reads.map(i=>i.hours),[24,6,24,24,6,24]);
    await refresh([ac,{...ac,entity_id:'climate.second',device:{...ac.device,label:'次卧'}},t,target,mode]);
    await details('climate.room');
    assert.equal(await el('#hcContent .hc-panel').count(),2);
    // Two units share these sensors: they stand on their own and belong to neither dial.
    assert.equal(await el('#hcContent .hc-setpoint,#hcContent .hc-panel .hc-history').count(),0);
    assert.equal(await el('#hcContent [data-view=history]').count(),2);
    await close();
    await refresh(Array.from({length:128},(_,i)=>row('sensor.v'+i,'v'+i,'表计 '+i,'电量',String(i),{device_class:'energy'})));
    assert.equal(await el('#haGrid>.ha-unit').count(),6);
    assert.match(await el('#haPages span').innerText(),/1 \/ 22/);
    assert.equal(reads.length,6);assert.equal(writes.length,1);
    assert.deepEqual(errors,[]);
  }finally{await p.close();}
};

