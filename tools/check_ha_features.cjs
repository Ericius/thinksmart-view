'use strict';
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const path=require('node:path');

// HA-like raw states go through the real Python projection, including capability flags.
function project(raw) {
  const source="import sys,json,thinksmart_ha as ha\nout=[]\n"+
    "for row in json.load(sys.stdin):\n e=ha._format_entity(row)\n if row.get('device'): e['device']=row['device']\n out.append(e)\nprint(json.dumps(out))";
  return JSON.parse(execFileSync(process.env.PYTHON||'python3',['-B','-c',source],
    {cwd:path.join(__dirname,'../device/system/bin'), input:JSON.stringify(raw), encoding:'utf8'}));
}
module.exports=async function checkHaFeatures(browser,openPage) {
  const state={ok:true,ha_rev:'10',plugins:{home_assistant:true},home_theme:{active:'vista'},
    alarms:[],messages:{recent:[]},music:{playing:false}};
  function item(entity_id,name,attrs={},state='on',device=null){
    return {entity_id,state,attributes:{friendly_name:name,...attrs},device};
  }
  const d=(key,name,label)=>({key,name,label,area:'客厅'});
  const projected=project([
    item('light.l','餐厅吊灯',{brightness:168,supported_features:4,supported_color_modes:['rgb','color_temp'],
      min_color_temp_kelvin:2200,max_color_temp_kelvin:6500,color_temp_kelvin:3900,rgb_color:[255,128,0],
      effect_list:['阅读','电影','晚安'],effect:'阅读'}),
    item('cover.c','纱帘',{supported_features:143,current_position:68,current_tilt_position:20},'open'),
    item('climate.ac','中央空调',{supported_features:534,temperature_unit:'°F',current_temperature:73,
      min_temp:55,max_temp:95,target_temp_step:0.5,target_temp_low:68,target_temp_high:77,hvac_modes:['heat_cool','cool','heat'],
      swing_horizontal_modes:['left','right'],humidity:45,preset_modes:['eco','boost']},'heat_cool'),
    item('fan.f','循环扇',{supported_features:15,oscillating:false,percentage:33,preset_modes:['natural','sleep'],
      preset_mode:'natural',direction:'forward'}),
    item('media_player.tv','影音中心',{supported_features:1|2|4|8|16|32|1024|2048|32768|65536|262144,media_duration:320,
      media_position:101,media_title:'Morning window',volume_level:0.28,source_list:['TV','HDMI 1'],source:'TV',
      sound_mode_list:['电影','音乐','人声'],is_volume_muted:false,shuffle:false,repeat:'off'},'playing'),
    item('vacuum.v','扫地机',{supported_features:16384|8192|16|8|4|32,fan_speed_list:['低','中','高'],fan_speed:'中'},'docked'),
    item('number.x','灌溉目标',{min:0.5,max:3,step:0.25,unit_of_measurement:'L'},'1.5'),
    item('select.y','工作模式',{options:['舒适','节能','<img src=x>','reset']},'舒适'),
    item('sensor.p','插座电量',{unit_of_measurement:'kWh',device_class:'energy',state_class:'total_increasing'},'42.8',d('p','书房插座','累计电量')),
    item('switch.p','书房插座',{},'on',d('p','书房插座','电源')),
    item('camera.cam','院门摄像头',{},'idle'),
    item('lock.entry','入户门锁',{},'locked'),
    item('cover.gate','车库门',{current_position:35,supported_features:15,device_class:'garage'},'open'),
    item('light.strip','灯带',{brightness:24,supported_color_modes:['brightness']},'on',d('a','卧室灯','主灯')),
    item('light.aux','小夜灯',{brightness:150,supported_color_modes:['brightness']},'on',d('a','卧室灯','小夜灯')),
    item('input_select.mode','风格',{options:['清晨','夜间','特长选项 / 关键字','舒缓','早安','晚安','外出','归家']},'外出'),
    item('input_number.num','水温设定',{min:15,max:80,step:1},'20'),
    item('light.off','壁灯',{supported_color_modes:['color_temp'],min_color_temp_kelvin:2700,max_color_temp_kelvin:6500},'off'),
    item('humidifier.hm','加湿器',{available_modes:['auto','sleep'],supported_features:1,mode:'auto',humidity:42}),
    item('water_heater.wh','热水器',{temperature:48,supported_features:3,operation_list:['eco','gas']},'gas')
  ]);
  let rows=projected,online=true,reads=[],writes=[];
  const status=()=>({ok:true,configured:true,enabled:true,connected:online,stale:!online,entities:rows});
  const {page:p,errors}=await openPage(browser,'home',1280,async (url,req)=>{
    if (url==='/api/home/state') return {json:state};
    if (url==='/api/home/ha/status') return {json:status()};
    if (url==='/api/home/ha/call') {
      const cmd=req.postDataJSON();writes.push(cmd);
      const e=rows.find(r=>r.entity_id===cmd.entity_id);
      return {json:{ok:true,status:status(),entity:e}};
    }
    if (url==='/api/home/ha/inspect') {
      const x=req.postDataJSON(); reads.push(x);
      assert.equal(req.headers()['x-ts-ha-view'],'1');
      if (x.kind==='areas') return {json:{ok:true,areas:{room_a:'书房',room_b:'客厅'}}};
      if (x.kind==='video'||x.kind==='mjpeg') return {status:502,json:{error:'无视频流'}};
      if (x.kind==='camera') return {contentType:'image/png',
        body:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=','base64')};
      const end=1774000000, start=end-x.hours*3600;
      return {json:{ok:true,start,end,min:38,max:42.8,delta:4.8,points:Array.from({length:65},
        (_,i)=>[start+(end-start)*i/64,38+i*0.06+(i>=14?0.5:0)+(i>=39?0.46:0)])}};
    }
  });
  const el=sel=>p.locator('#haPage').locator(sel),tap=sel=>el(sel).tap(),detail=id=>tap('#haGrid [data-unit="'+id+'"] .hc-head [data-hc=details]');
  const close=()=>tap('#hcSheet [data-hc=close]');
  const idle=()=>p.waitForFunction(()=>!document.querySelector('#haGrid [aria-busy=true],#haRefresh:disabled'));
  const selector=k=>'#hcContent [data-fx="'+k+'"]';
  const edit=async(k,value,i=0)=>{
    const ctrl=el('[data-editor="'+k+'"] input').nth(i);
    await ctrl.evaluate((el,val)=>{el.value=String(val);el.dispatchEvent(new Event('input',{bubbles:true}));},value);
    assert.equal(writes.length,0);
  };
  const check=async (btn,expected,confirm=false)=>{
    await btn.tap();
    if(confirm) {
      assert(await el('#haConfirm').isVisible());
      assert.equal(writes.length,0);
      await tap('#haAccept');
    }
    await idle();
    assert.deepEqual(writes.splice(0),[expected]);
  };
  function action(key,id,value,i=0,confirm=false) {
    const expected={entity_id:id,action:key};
    if(value!==undefined) expected.option=value;
    return check(el(selector(key)).nth(i),expected,confirm);
  }
  // Harmless values that can be taken back follow the finger: letting go sends them, moving sends nothing.
  async function live(key,id,value,sent={option:value},box='[data-editor="'+key+'"]',i=0) {
    const input=el('#hcContent '+box+' input').nth(i);
    assert.equal(await el('#hcContent '+box+' button[data-fx="'+key+'"]:not([data-fv])').count(),0);
    await input.evaluate((n,v)=>{n.value=String(v);n.dispatchEvent(new Event('input',{bubbles:true}));},value);
    assert.equal(writes.length,0);
    await input.dispatchEvent('change');
    for(let t=0;!writes.length&&t<40;t++) await p.waitForTimeout(50);
    await idle();
    assert.deepEqual(writes.splice(0),[{entity_id:id,action:key,...sent}]);
  }
  async function shot(name) {
    const bad=await el('#hcContent').evaluate(n=>{
      const bounds=n.getBoundingClientRect(), issues=[];
      if(n.scrollWidth>n.clientWidth+2) issues.push('width '+(n.scrollWidth-n.clientWidth));
      for (const b of n.querySelectorAll('button,input')) {
        if (!b.getClientRects().length) continue;
        const r=b.getBoundingClientRect();
        if (r.left<bounds.left-1||r.right>bounds.right+1||r.height<41) issues.push(b.outerHTML.slice(0,78));
      }
      return issues;
    });
    assert.deepEqual(bad,[],name+' '+bad);
    if (process.env.HA_TEST_SHOTS) await p.locator('#haPage').screenshot({path:path.join(process.env.HA_TEST_SHOTS,name+'.png')});
  }
  const next=()=>tap('#haPages button:last-child');
  try {
    await p.setViewportSize({width:800,height:1280});
    await p.waitForFunction(()=>window.__tsHaPanel?.available());
    await p.evaluate(()=>window.__tsHaPanel.open());
    await el('#haGrid [data-unit="light.l"]').waitFor();
    await tap('[data-filter="全部"]');
    assert.equal(await el('#haGrid>.ha-unit').count(),6);
    await detail('light.l');
    await shot('灯光调色');
    await live('light_kelvin','light.l',4100);
    await live('light_rgb','light.l',120,{option:[0,255,0]});
    await action('light_effect','light.l','电影',1);
    await close();
    await detail('cover.c');
    await live('cover_position','cover.c',75);
    await live('cover_tilt','cover.c',35);
    await close();
    await detail('climate.ac');
    await shot('区间温控');
    await edit('climate_range',83);
    assert(await el(selector('climate_range')).isDisabled());
    await edit('climate_range',69.5);
    await action('climate_range','climate.ac',[69.5,77]);
    await action('climate_preset','climate.ac','eco');
    await action('climate_swing_h','climate.ac','right',1);
    await live('climate_humidity','climate.ac',50);
    await close();
    await detail('fan.f');
    await shot('风扇');
    await action('fan_oscillate','fan.f',true);
    await action('fan_preset','fan.f','sleep',1);
    await action('fan_direction','fan.f','reverse',1);
    await close();
    await detail('media_player.tv');
    await shot('媒体遥控');
    await live('media_seek','media_player.tv',120);
    await live('media_volume','media_player.tv',40,{option:0.4});
    await action('media_mute','media_player.tv',true);
    await action('media_next','media_player.tv');
    await action('media_previous','media_player.tv');
    await action('media_source','media_player.tv','HDMI 1',1);
    await action('media_sound','media_player.tv','音乐',1);
    await action('media_shuffle','media_player.tv',true);
    await action('media_repeat','media_player.tv','one',1);
    await close();
    await detail('vacuum.v');
    assert.equal(reads.length,0);
    await action('vacuum_power','vacuum.v','高',2);
    await tap('[data-view=areas]');
    await el(selector('vacuum_area')).first().waitFor();
    await shot('分区清扫');
    await action('vacuum_area','vacuum.v','room_b',1,true);
    await close();
    await next();
    await p.setViewportSize({width:1280,height:800});
    await detail('number.x');
    await tap('.hf-line [data-incr="1"]');
    await action('number_value','number.x',1.75,0,true);
    await close();
    await detail('select.y');
    assert.equal(await el('#hcContent img').count(),0);
    assert.equal(await el(selector('select_value')).count(),3);
    await action('select_value','select.y','节能',1,true);
    await close();
    await detail('switch.p');
    await tap('[data-view=history]');
    await el('.hf-chart').waitFor();
    await shot('用电趋势');
    await tap('[data-hours="168"]');
    await el('.hf-chart').waitFor();
    assert.equal(reads.at(-1).hours,168);
    assert.equal(reads.at(-1).entity_id,'sensor.p');
    await tap('[data-viewback]');
    await close();
    await detail('lock.entry');
    assert.equal(await el('#hcContent [data-fx],#hcContent [data-command]').count(),0);
    await close();
    await detail('cover.gate');
    // A door is not a curtain: it asks first, and there is nothing to confirm until something was moved.
    assert(await el(selector('cover_position')).isDisabled());
    await edit('cover_position',50);
    await tap(selector('cover_position'));
    assert.match(await el('#haQuestion').innerText(),/50%/);
    await tap('#haCancel');
    assert.equal(writes.length,0);
    await close();
    await detail('camera.cam');
    assert.equal(reads.filter(x=>x.kind==='camera').length,0);
    await tap('[data-view=camera]');
    await el('.hf-result img').waitFor();
    assert.equal(await el('.hf-result img').evaluate(x=>x.naturalWidth),1);
    assert.match(await el('.hf-mode').textContent(),/快照/);
    assert.deepEqual(reads.filter(r=>r.entity_id==='camera.cam').map(r=>r.kind).slice(-2),['mjpeg','camera']);
    await tap('[data-cam-full]');
    assert(await el('#hcSheet.hf-full').isVisible());
    await tap('[data-cam-full]');
    assert.equal(await el('.hf-full').count(),0);
    await close();
    assert.equal(await el('.hf-result img').count(),0);
    // Split both the length and payload. Leave the stream pending, then verify close and reopen.
    await p.evaluate(()=>{
      const original=window.fetch, canvas=document.createElement('canvas');
      canvas.width=16;canvas.height=9;
      const b=Uint8Array.from(atob(canvas.toDataURL('image/jpeg').split(',')[1]),c=>c.charCodeAt(0));
      const length=new Uint8Array(4);
      new DataView(length.buffer).setUint32(0,b.length);
      const probe=window.cameraProbe={cancelled:0,starts:[],stops:[],restore(){window.fetch=original;}};
      window.fetch=async (path,opts)=>{
        if (path!=='/api/home/ha/inspect') return original(path,opts);
        const data=JSON.parse(opts.body);
        if (data.kind==='video') return new Response(null,{status:502});
        if (data.kind==='stop_video') {
          probe.stops.push(data.preview);
          return new Response(null,{status:204});
        }
        if (data.kind!=='mjpeg') return original(path,opts);
        probe.starts.push(data.preview);
        const stream=new ReadableStream({
          start(c){for(const part of [length.slice(0,2),length.slice(2),b.slice(0,7),b.slice(7)]) c.enqueue(part);},
          cancel(){probe.cancelled++;}
        });
        return new Response(stream,{headers:{'Content-Type':'application/x-ts-jpeg'}});
      };
    });
    for (let i=1;i<=2;i++) {
      await detail('camera.cam');
      await tap('[data-view=camera]');
      await el('.hf-result img').waitFor();
      assert.equal(await el('.hf-result img').evaluate(x=>x.naturalWidth),16);
      assert.match(await el('.hf-mode').textContent(),/兼容预览/);
      await close();
      await p.waitForFunction(n=>window.cameraProbe.cancelled===n,i);
    }
    const probe=await p.evaluate(()=>{
      const x=window.cameraProbe;
      x.restore();
      delete window.cameraProbe;
      return {starts:x.starts,stops:x.stops};
    });
    assert.equal(new Set(probe.starts).size,2);
    assert.deepEqual(probe.stops,probe.starts);
    await next();
    await detail('light.strip');
    await shot('多路灯光');
    await live('brightness','light.aux',45,{action:'set_brightness',brightness_pct:45},'[data-unit="light.aux"] [data-editor=brightness]');
    await close();
    await detail('input_select.mode');
    await tap('#hcContent summary');
    await action('input_select_value','input_select.mode','夜间',1,true);
    await close();
    await detail('input_number.num');
    assert(await el(selector('input_number_value')).isDisabled());
    await edit('input_number_value',25);
    await action('input_number_value','input_number.num',25,0,true);
    await close();
    await detail('light.off');
    assert.equal(await el('#hcContent output').allInnerTexts().then(xs=>xs.filter(x=>x==='待设置').length),2);
    assert.match(await el('.hf-hint').innerText(),/会开灯/);
    await live('light_kelvin','light.off',3450);
    await close();
    await detail('humidifier.hm');
    await action('humidifier_mode','humidifier.hm','sleep',1);
    await close();
    await detail('water_heater.wh');
    await action('heater_mode','water_heater.wh','eco');
    online=false;
    await p.evaluate(()=>window.__tsHaPanel.refresh());
    await idle();
    assert(!await el('#hcSheet').isVisible());
    assert.equal(await el('#haGrid [data-command]:enabled').count(),0);
    assert.equal(reads.filter(x=>x.kind==='camera').length,1);
    assert.deepEqual(writes,[]);
    assert.deepEqual(errors,[]);
  } finally {await p.close();}
};

// Shared offline projection for the web console's interaction tests.
module.exports.project=project;
