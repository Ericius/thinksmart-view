/* The display owns the layout. Commands always target one of the selected, original HA rows. */
(() => {
  'use strict';
  const R=window.tsHaRecipes;
  const percentLow=R.matcher('<=20'), nonNegative=R.matcher('>=0'), unavailable=R.matcher('unavailable'), unknown=R.matcher('unknown');
  const modes = {auto:'自动',cool:'制冷',heat:'制热',dry:'除湿',fan_only:'送风',heat_cool:'冷暖',
    high:'高风',medium:'中风',middle:'中风',mid:'中风',low:'低风',silent:'静音',quiet:'静音',diffuse:'柔风',
    turbo:'强劲',vertical:'上下',horizontal:'左右',both:'上下左右',on:'开启',off:'关闭',
    eco:'节能',none:'无',sleep:'睡眠',comfort:'舒适',boost:'强劲',away:'离家',home:'在家',normal:'标准',natural:'自然风',
    idle:'待机',standby:'待机',performance:'高效',high_demand:'强力',electric:'电加热',gas:'燃气',heat_pump:'热泵',
    favorite:'最爱',standard:'标准',balanced:'均衡',strong:'强力',gentle:'轻柔',breeze:'微风',error:'异常'};
  const modeText = v => { const k = String(v||'').toLowerCase(); return Object.hasOwn(modes,k) ? modes[k] : v; };
  const titles = {light:'灯光',switch:'开关',climate:'空调',fan:'风扇',media_player:'媒体',humidifier:'加湿器',
    water_heater:'热水器',cover:'窗帘',vacuum:'扫地机',button:'按钮',sensor:'传感器',binary_sensor:'状态'};
  const number = n => n!=null && n!=='' && Number.isFinite(Number(n));
  const attrs = e => e?.attributes || {};
  const tempUnit = e => attrs(e).temperature_unit==='°F'?'°F':'°C';
  const setting = e => /^(input_)?(number|select)$/.test(e.domain);
  const powerName = /^(电源|总开关|开关|开关机状态|开关 开关|开关状态|开关机)$| (开关|电源)$|总开关$/;
  const raw = e => e?.device?.label || e?.friendly_name || e?.name || '';
  const isStrictAux = e => /指示灯|提示音|蜂鸣器|静音|童锁|定时|工作日|时段|闹钟|屏显|断电记忆|(?:^|[ _-])(?:indicator|backlight|child lock|beep|mute|status[ _-]?led|power[ _-]?led|indicator[ _-]?led|led[ _-]?indicator|timer)(?:$|[ _-])/i.test(raw(e));
  const isAux = e => isStrictAux(e) || /夜灯|氛围灯|灯效|电辅热|负离子|防直吹|自清洁|节能模式|睡眠模式|干燥|杀菌|除菌|除湿|新风|加湿|净化|除味|警戒|移动侦测|录像|隐私/.test(raw(e));
  function label(e) {
    if (e.device?.alias) return e.device.alias;
    const n = raw(e).replace(/^(?:温湿度传感器|环境参数|电视控制|BLE本地控制|播放控制|智能音箱|摄像机控制|开关) +/i,'');
    if (/^(电源|总开关|开关|开关机状态|开关状态|开关机|power|onoff|outlet|switch|main switch)$/i.test(n)) return '电源';
    if (/剩余电量百分比/.test(n)) return '电池电量';
    if (/^门 工作状态/.test(n)) return '门状态';
    if (/^室内PM2[.]5实际值/i.test(n)) return 'PM2.5';
    if (/^室内PM2[.]5等级/i.test(n)) return 'PM2.5等级';
    if (/烟雾浓度/.test(n)) return '烟雾浓度';
    return n.replace(/^温度值$/, '温度').replace(/^当前室内温度$/, '室温').replace(/^相对湿度$/, '湿度')
      .replace(/^目标温度$/, '设定温度').replace(/显示温度.℃.$/,'温度').replace(/^电池 电量低$/,'低电量')
      .replace(/功能状态$/, '') || titles[e.domain] || e.name;
  }
  function rank(e) {
    const d=e.domain;
    if (d==='climate') return 0;
    if (['lock','camera','alarm_control_panel','valve'].includes(d)) return 1;
    if (setting(e)) return 7;
    if (['water_heater','vacuum','cover','humidifier','media_player','fan'].includes(d)) return 1;
    if (d==='light' && !isAux(e)) return 2;
    if (d==='switch' && !isAux(e) && /^(?:power|main switch|开关|电源|总开关|开关机状态|开关机)$/i.test(raw(e))) return 3;
    if (d==='switch' && powerName.test(raw(e)) && !isAux(e)) return 4;
    if (d==='light' || d==='switch') return isAux(e) ? 6 : 5;
    if (d==='button') return 9;
    return 8;
  }
  const binaryText={
    smoke:['检测到烟雾','正常'],moisture:['检测到水浸','正常'],gas:['检测到气体','正常'],
    carbon_monoxide:['一氧化碳报警','正常'],heat:['过热','正常'],tamper:['防拆报警','正常'],
    safety:['异常','正常'],problem:['异常','正常'],battery:['低电量','正常'],connectivity:['已连接','已断开'],
    opening:['已打开','已关闭'],occupancy:['有人','无人'],presence:['在家','离家'],motion:['有移动','无移动'],
    lock:['未锁定','已锁定'],running:['运行中','已停止'],plug:['已插入','已拔出'],vibration:['有振动','无振动'],
  };
  const cls=e=>String(attrs(e).device_class||'').replace(/^(door|window|garage_door)$/,'opening');
  const hazard=new Set(['smoke','moisture','gas','carbon_monoxide','problem','tamper','safety','heat']);
  // A percentage hint is local to this display. Never infer alarms from voltage or battery life.
  function lowBattery(e) {
    const a=attrs(e);
    return !e.unavailable && e.domain==='sensor' && a.unit_of_measurement==='%' &&
      (cls(e)==='battery' || /电量|电池/.test(raw(e))) &&
      number(e.state) && nonNegative(e.state) && percentLow(e.state);
  }
  function trends(e) {
    return !e.missing && e.domain==='sensor' && (number(e.state)||
      ['power','energy','humidity','temperature','pm25','water','gas','battery','illuminance','aqi','carbon_dioxide','voltage','current','pressure'].includes(cls(e)));
  }
  function warning(e) {
    if (e.unavailable) return '';
    const k=cls(e);
    if (lowBattery(e)) return '电量偏低';
    if (e.domain==='binary_sensor' && e.state==='on' && (hazard.has(k)||k==='battery')) return readout(e);
    if (e.domain==='alarm_control_panel' && e.state==='triggered') return '警报触发';
    if (e.domain==='lock'&&e.state==='jammed') return '锁舌卡住';
    if (e.domain==='vacuum'&&e.state==='error') return '设备异常';
    return '';
  }
  function kindOf(e,name,items) {
    const d=e.domain;
    if (d==='media_player' || (items.some(x=>x.domain==='button' && /播放控制|电视控制/.test(raw(x))) && /电视|音箱|音响|播放器/.test(name))) return 'media';
    if (['purifier','hub','speaker','cooking'].includes(e.device?.kind)) return e.device.kind;
    if (['camera','lock','valve','climate','water_heater','fan','vacuum','cover','humidifier'].includes(d)) return d;
    if (d==='alarm_control_panel') return 'alarm';
    if (d==='light' && !isAux(e)) return 'light';
    if (e.device?.kind && !['scene','media'].includes(e.device.kind)) return e.device.kind;
    if (/门锁|保管箱/.test(name)) return 'lock';
    if (/冰箱/.test(name)) return 'fridge';
    if (/洗衣|干衣|洗碗/.test(name)) return 'laundry';
    if (d==='switch' && (cls(e)==='outlet'||/排插|插座/.test(name))) return 'plug';
    if (setting(e)) return d.replace(/^input_/,'');
    if (/摄像/.test(name)) return 'camera';
    if (/热水器/.test(name)) return 'water_heater';
    if (items.some(x=>x.domain==='binary_sensor'&&hazard.has(cls(x))) || /水浸|漏水|烟雾|烟感/.test(name)) return 'alarm';
    const types=items.map(cls);
    if (types.includes('opening')) return 'contact';
    if (types.some(k=>['motion','occupancy','presence'].includes(k))) return 'presence';
    if (types.includes('temperature')||/温湿度/.test(name)) return 'temperature';
    if (d==='sensor'||d==='binary_sensor') {
      if (['energy','power','current','voltage'].includes(cls(e))) return 'energy';
      if (['pm25','pm10','aqi','carbon_dioxide'].includes(cls(e))) return 'air';
      if (['humidity','water','battery','lock'].includes(cls(e))) return cls(e);
      if (cls(e)==='illuminance') return 'sun';
    }
    return e.icon_kind||d;
  }
  function pack(rows) {
    const map = new Map();
    for (const e of new R.RegistryFilter(rows).not().whereDomain('scene').toList()) {
      const k=e.device?.key ? 'd:'+e.device.key : 'e:'+e.entity_id;
      if (!map.has(k)) map.set(k,[]);
      map.get(k).push(e);
    }
    const packed = [...map.values()].map(items=>{
      const e=items.reduce((p,x)=>rank(x)<rank(p)?x:p);
      const g=e.device;
      if (!g && !['light','cover','fan','climate','water_heater','media_player','humidifier','vacuum',
        'camera','lock','valve','alarm_control_panel','sensor','binary_sensor'].includes(e.domain) && !setting(e)) return e;
      const d=e.domain;
      // Never present a specific relay (e.g. quick freeze or alarm) as whole-device power.
      const main=x=>/^(?:电源|开关|总开关|开关机状态|开关状态|开关机|电源开关|插座|插口|power|main switch|switch|onoff|outlet|plug|socket|relay|channel)$/i.test(raw(x));
      const switches=items.filter(x=>x.domain==='switch');
      const rawCh=items.filter(x=>x.domain===d);
      const nonAuxCh=rawCh.filter(x=>!(rawCh.length>1?isAux(x):isStrictAux(x)));
      const channels=nonAuxCh.length?nonAuxCh:rawCh;
      const multi=channels.length>1 && ['light','cover','fan','climate'].includes(d);
      const baseKind=kindOf(e,g?.name || e.name,items);
      const nonAuxSw=switches.filter(x=>!(switches.length>1?isAux(x):isStrictAux(x)));
      const singlePlug=d==='switch' && nonAuxSw.length===1 && !isStrictAux(e) && (['plug','switch'].includes(baseKind) || cls(e)==='outlet') && !/速冻|速冷|童锁|定时/.test(raw(e));
      const separate=multi || d==='switch' && (!singlePlug && ((nonAuxSw.length>1 && !/总开关|main switch/i.test(raw(e))) || !main(e) || isAux(e)));
      let name=g?.name || e.name;
      if (g?.alias && !separate && (items.length===1 || (e.controllable && e.domain!=='button'))) name=g.alias;
      if (!g?.alias && /电视$/.test(name) && name.length>7 && !/客厅|卧室|书房|餐厅/.test(name)) name='电视';
      if (g && items.length===1 && !e.controllable && !g.alias && !name.includes(label(e))) {
        const part=label(e);
        if (part.length<=8 && e.domain!=='sensor') name=name+' · '+part;
      }
      if (g?.area && !g.alias && /^(温湿度传感器|温湿度)$/.test(name)) {
        const place=g.area.split(' · ').pop();
        if (place && place.length<=6) name=place+'温湿度';
      }
      const groupKind=kindOf(e,name,items);
      if (groupKind==='hub' && d==='light' && !g?.alias) name+=' · 灯光';
      const fault=items.find(x=>warning(x) && cls(x)!=='battery') || items.find(warning);
      const alert=fault?warning(fault):'';
      const absent=items.filter(x=>x.missing).length;
      const down=items.every(x=>x.unavailable && !x.missing && !unknown(x.state));
      const lockEventOnly=groupKind==='lock' && items.some(x=>!x.unavailable && !x.missing) && !items.some(x=>x.missing || (x.unavailable && !unknown(x.state)));
      const missing=absent>0 || (!lockEventOnly && items.some(x=>x.unavailable && x.domain!=='button'));
      const is_on=separate?channels.some(x=>x.is_on && !x.unavailable):e.is_on;
      return {...e,name,primary:e,members:items,groupKind,recipes:R.suggestions(e),area:g?.area||'',separate,is_on,alert,down,missing,absent,
        controllable:separate?channels.some(x=>x.controllable):e.controllable,
        unavailable:separate?channels.every(x=>x.unavailable):(lockEventOnly?false:e.unavailable)};
    });
    const names = new Map();
    for (const c of packed) if (c.primary) {
      const same=names.get(c.name)||[];
      same.push(c);
      names.set(c.name,same);
    }
    for (const same of names.values()) if (same.length>1) {
      const rooms=same.map(c=>c.area.split(' · ').pop());
      same.forEach((c,i)=>{
        const place=rooms[i];
        c.name=place && rooms.indexOf(place)===rooms.lastIndexOf(place)
          ? place+' · '+c.name : c.name+' '+(i+1);
      });
    }
    return packed;
  }
  function useful(e) {
    const cls=attrs(e).device_class, n=label(e);
    if (warning(e)) return cls==='battery'?-2:-3;
    if (['lock','valve','alarm_control_panel'].includes(e.domain)||e.domain==='binary_sensor'&&cls!=='battery') return -1;
    if (/冷藏|冷冻|变温/.test(n)) return 0;
    if (/温度|湿度|PM2[.]5|功率|水浸|烟雾|剩余时间|工作状态|洗涤阶段|程序运行节点|火焰/.test(n)) return 1;
    if (cls==='energy' || /用电量|电量统计/.test(n)) return 1.5;
    if (['temperature','humidity','pm25','moisture','smoke','power','door','window','opening','motion'].includes(cls)) return 2;
    return cls==='battery'?4:3;
  }
  function readout(e) {
    if (e.missing) return '状态缺失';
    if (e.state==='unknown') return '未知';
    if (e.unavailable) return '离线';
    const key=cls(e);
    if (e.domain==='binary_sensor' && ['on','off'].includes(e.state) && Object.hasOwn(binaryText,key))
      return binaryText[key][e.state==='on'?0:1];
    if (e.domain==='lock' && e.state==='jammed') return '锁舌卡住';
    if (e.domain==='vacuum' && e.state==='error') return '设备异常';
    if (e.domain==='water_heater' && (!e.state_text || e.state_text===e.state)) return modeText(e.state);
    return e.state_text || e.state || '未知';
  }
  const allowedModes=e=>(Array.isArray(attrs(e).hvac_modes)?attrs(e).hvac_modes:[]).filter(m=>['auto','heat','cool','heat_cool','dry','fan_only'].includes(m));
  function options(e,k) {
    const a=attrs(e)[k+'s'];
    return Array.isArray(a)?a.filter(x=>typeof x==='string' && x.length>0 && x.length<=64):[];
  }
  function limits(e) {
    const a=attrs(e), water=e.domain==='water_heater', humidity=e.domain==='humidifier';
    const f=tempUnit(e)==='°F',lower=humidity?0:f?50:10, cap=humidity?100:f?185:85, fallbackHi=humidity?100:f?149:65;
    const lo=humidity?a.min_humidity:a.min_temp, hi=humidity?a.max_humidity:a.max_temp;
    return {lo:number(lo)?Math.max(lower,+lo):lower,hi:number(hi)?Math.min(cap,+hi):fallbackHi,
      step:water && number(a.target_temp_step) && +a.target_temp_step>0?Math.min(+a.target_temp_step,5):1,
      value:humidity?a.humidity:a.temperature};
  }
  function action(e,op) {
    const d=e.domain;
    if (d==='climate' && op.startsWith('mode:')) {
      const mode=op.slice(5);
      if (allowedModes(e).includes(mode) && e.state!==mode) return {action:'set_hvac_mode',hvac_mode:mode};
    }
    for (const k of ['fan_mode','swing_mode']) {
      if (d==='climate' && op.startsWith(k+':') && e.state!=='off') {
        const option=op.slice(k.length+1);
        if (options(e,k).includes(option) && attrs(e)[k]!==option) return {action:'set_'+k,option};
      }
    }
    if (d==='media_player' && ['media_off','media_on'].includes(op)) return {action:op==='media_on'?'turn_on':'turn_off'};
    if (d==='media_player' && ['media_play_pause','volume_up','volume_down'].includes(op)) return {action:op};
    if (d==='vacuum' && ['pause','stop','turn_on','turn_off'].includes(op)) return {action:op};
    if (['water_heater','humidifier'].includes(d) && ['less','more'].includes(op) && e.state!=='off') {
      const {lo,hi,step,value}=limits(e);
      const rawN=Number(value)+(op==='more'?step:-step);
      const n=d==='humidifier'?Math.round(rawN):Math.round(rawN*10)/10;
      if (number(value) && n>=lo && n<=hi) return d==='humidifier'?{action:'set_humidity',option:n}:{action:'set_temperature',temperature:n};
    }
    return null;
  }

  window.makeHaCards = function({page,esc,line,icons,controls,locked,isOn,supports,busy,online,climateRange,fill}) {
    const extra={
      lock:'M6 10h12a2 2 0 0 1 2 2v9H4v-9a2 2 0 0 1 2-2M7 10V7a5 5 0 1 1 10 0v3M12 14v3',
      fridge:'M5 2h14v20H5zM5 10h14M8 6v1M8 13v3',
      laundry:'M4 2h16v20H4zM4 7h16M7 4h1M16 14a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM8 14q2-2 4 0t4 0',
      alarm:'M6 16h12l-1-3V9a5 5 0 0 0-10 0v4zM10 20q2 2 4 0M2 11q0-5 3-8M22 11q0-5-3-8',
      camera:'M2 5h13v14H2zM15 10l7-4v12l-7-4',
      water_heater:'M12 2c1 6-6 9-6 14a6 6 0 0 0 12 0c0-3-1-6-3-7l-1 5z',
      number:'M3 8h5m4 0h9M3 16h10m4 0h4M8 5v6h4V5zM13 13v6h4v-6z',
      select:'M3 5h18v14H3zM8 10l4 4 4-4',
      valve:'M6 3h12M12 3v6M3 9l18 10V9L3 19z',
      cooking:'M4 9h16v7a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4zM2 9h20M10 6h4M8 2l-1 2m10-2-1 2',
      hub:'M4 14h16v6H4zM8 17h.2M12 17h.2M5 6q7-6 14 0m-11 3q4-3 8 0M12 11h.2',
      speaker:'M6 3h12v18H6zM9 14a3 3 0 1 1 6 0 3 3 0 1 1-6 0M12 7h.1',
      contact:'M3 21h18M6 21V3h12v18M14 12h.1',
      presence:'M15 5a3 3 0 1 1-6 0 3 3 0 0 1 6 0M5 21v-3a7 7 0 0 1 14 0v3M19 4q5 3 0 7',
      air:'M3 7h11a2.5 2.5 0 1 0-2.5-2.5M3 12h16a2.5 2.5 0 1 0-2.5-2.5M5 17h8a2.5 2.5 0 1 1-2.5 2.5',
      energy:'M14 2 4 14h7l-1 8 10-12h-7z',
      battery:'M3 6h16v12H3zM22 10v4M6 9v6M10 9v6',
      plug:'M8 3v5m8-5v5M5 8h14v3a7 7 0 0 1-14 0zM12 18v3',
      water:'M12 2 6 11a7 7 0 1 0 12 0zM9 14q0 3 3 3',
      sun:'M17 12a5 5 0 1 0-10 0 5 5 0 1 0 10 0M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
      trend:'M3 18l6-7 4 4 8-10M15 5h6v6',
      'mdi:thermostat-auto':'M3 11a9 9 0 0 1 16-5l2 3m0-5v5h-5M21 13a9 9 0 0 1-16 5l-2-3m0 5v-5h5M9 15l3-7 3 7M10 13h4',
      'mdi:snowflake':'M12 2v20M9 4l3 3 3-3M9 20l3-3 3 3M3 7l18 10M4 11l4-1-1-5M17 19l-1-5 4-1M3 17 21 7M7 19l1-5-4-1M20 11l-4-1 1-5',
      'mdi:sun-snowflake-variant':'M12 2v20M9 5l3 3 3-3M9 19l3-3 3 3M3 12h18M5 8l3 4-3 4M14 7a5 5 0 0 1 0 10',
      floor:'M4 21V8l8-6 8 6v13h-5v-8H9v8z',
      shield:'M12 2 3 6v6q0 6 9 10 9-4 9-10V6ZM9.5 9a2.5 2.5 0 1 1 4 2l-1.5 1v1M12 16v.1',
      warn:'M12 3 2 21h20ZM12 9v5m0 3v.1',
      offline:'M3 3l18 18M9 5q7-1 13 4M2 9l3-2M5 13q2-2 5-2M16 11l3 2M8 17q4-3 8 0M12 21v-.1',
      dots:'M5 12h.2M12 12h.2M19 12h.2',
      swing:'M3 4h18v5H3zM7 12l-3 4M12 12v6M17 12l3 4M4 19q8 5 16 0',
    };
    extra.humidity=extra.water;
    extra.purifier=extra.air;
    const glyph=k=>Object.hasOwn(extra,k)?line(extra[k]):Object.hasOwn(icons,k)?icons[k]:icons.sensor;
    const stop=(e,off)=>locked(e)||off?' disabled':'';
    const cmd=(e,op,text,off=false,active=null,title='')=>`<button data-command="${esc(op)}"${stop(e,off)}${title?' aria-label="'+esc(title)+'"':''}${active==null?'':' aria-pressed="'+active+'"'}>${text}</button>`;
    const launch=(what,html,title,off=false)=>`<button data-hc="${what}" aria-label="${esc(title)}"${off?' disabled':''}>${html}</button>`;
    const unit=e=>`data-unit="${esc(e.entity_id)}"`;
    function toggle(e,name) {
      if (setting(e)||!e.controllable||['button','cover','vacuum','script','automation'].includes(e.domain)) return '';
      if (e.domain==='media_player' && (!supports(e,e.state==='off'?128:256) || ['playing','paused'].includes(e.state))) return '';
      const on=e.domain==='media_player'? !['off','unknown','unavailable'].includes(e.state):isOn(e);
      return `<button class="ha-toggle" role="switch" data-command="${e.domain==='media_player'?(on?'media_off':'media_on'):'main'}" aria-checked="${on}" aria-label="${esc((on?'关闭':'开启')+name)}"${stop(e)}><i></i></button>`;
    }
    function level(e) {
      const {value:v,step,lo,hi}=limits(e);
      if (!number(v)) return '';
      const off=e.state==='off', h=e.domain==='humidifier';
      const down=Math.round((Number(v)-step)*10)/10, up=Math.round((Number(v)+step)*10)/10;
      return `<div class="ha-adjust">${cmd(e,'less',icons.minus,off||down<lo,null,h?'降低湿度':'降低水温')}<b>${esc(v)}${h?'%':tempUnit(e)}</b>${cmd(e,'more',icons.add,off||up>hi,null,h?'提高湿度':'提高水温')}</div>`;
    }
    function metric(e,small=false) {
      let title=label(e);
      const v=readout(e), k=cls(e);
      if (k==='battery' && !e.device?.alias) title=e.domain==='binary_sensor'?'电池状态':'剩余电量';
      const symbol={temperature:'temperature',humidity:'humidity',battery:'battery',power:'energy',energy:'energy',opening:'contact'}[k];
      const mark=symbol && title.length<=4?glyph(symbol):'';
      const normV=v.replace(/℃/g,'°C');
      const reduced=small||normV.length>7||/[^\x00-\xff]/.test(normV)&&normV.length>4;
      const style='hc-meter'+(reduced?' hc-reduced':'')+(warning(e)?' hc-alert':'');
      const link=trends(e);
      const inner=`<span>${mark}${esc(title)}</span><b>${esc(v)}</b>`;
      if (!link) return `<div class="${style}">${inner}</div>`;
      return `<button class="${style} hc-trend" data-hc="trend" data-sensor="${esc(e.entity_id)}"
        aria-label="${esc(title+' '+v+'，查看趋势')}"${online()?'':' disabled'}>${inner}<small>${glyph('trend')}趋势</small></button>`;
    }
    function metrics(card,small=false) {
      const sensors=card.members.filter(x=>!x.controllable && (!x.missing || x.domain.endsWith('sensor'))).sort((a,b)=>useful(a)-useful(b));
      if (!sensors.length) return '';
      return `<div class="hc-metrics">${sensors.slice(0,2).map(x=>metric(x,small)).join('')}</div>`;
    }
    function modeSymbol(m) {
      const icon=R.getHvacModeIcon(m);
      if (icon==='mdi:fan') return icons.fan;
      return glyph(icon==='mdi:water-percent'?'water':icon==='mdi:fire'?'water_heater':icon);
    }
    const isRange=e=>e.panel_controls?.includes('climate_range') && (!number(attrs(e).temperature) || ['heat_cool','auto'].includes(e.state));
    function dial(e) {
      const a=attrs(e), {lo,hi}=climateRange(e);
      if (!number(a.temperature) || hi<=lo ||
          e.unavailable || isRange(e) || +a.temperature<lo || +a.temperature>hi) return '';
      const pc=100*(+a.temperature-lo)/(hi-lo);
      const arc='M38.38 141.62 A73 73 0 1 1 141.62 141.62';
      return `<div class="hc-dial" role="img" aria-label="${esc('设定温度 '+a.temperature+tempUnit(e))}">
        <svg viewBox="0 0 180 158" aria-hidden="true">
        <path class="hc-track" pathLength="100" d="${arc}"/>
        <path pathLength="100" stroke-dasharray="${pc} 100" d="${arc}"/></svg>
        <span>设定温度<b>${esc(a.temperature)}${tempUnit(e)}</b></span></div>`;
    }
    // Do not borrow an unassigned reading from another zone of a multi-zone thermostat.
    function climateSensors(c) {
      if (c.separate) return {};
      const sensors=c.members.filter(x=>x.domain==='sensor' && !x.missing);
      const first=re=>sensors.find(x=>re.test(raw(x)));
      return {
        indoor:first(/当前室内温度|室内温度|current[ _]temperature|indoor[ _]temperature/i),
        target:first(/目标温度|设定温度|target[ _]temperature|set[ _]point/i),
        pm:sensors.find(x=>cls(x)==='pm25'||/PM[ _]?2[._]?5/i.test(raw(x))&&!/等级|level|grade/i.test(raw(x))),
        grade:first(/PM[ _]?2[._]?5.*(等级|grade|level)/i)
      };
    }
    function hvac(c,full,detail=false) {
      const e=c.primary, a=attrs(e), off=e.state==='off', busyNow=locked(e);
      const {indoor,pm,grade}=climateSensors(c);
      const current=number(a.current_temperature)?a.current_temperature+tempUnit(e):indoor?readout(indoor):null;
      const range=isRange(e);
      const face=detail && !range?dial(e):'';
      const adjust=range?`<b>${esc(a.target_temp_low)}–${esc(a.target_temp_high)}${tempUnit(e)}</b>`:controls(e,esc(c.name),!!face);
      if (!full) {
        const info=(current?'室温 '+esc(current):'')+(pm?(current?'　':'')+'PM2.5 '+esc(readout(pm)):'');
        return (info?`<div class="hc-compact">${info}</div>`:'')+(adjust?'<div class="ha-adjust">'+adjust+'</div>':'');
      }
      const modesShown=[...new Set(allowedModes(e))];
      const field=(name,text,sensor)=>{
        const inner=`<span>${name}</span><b>${text}</b>`;
        if (!sensor || !trends(sensor)) return `<div class="hc-reading">${inner}</div>`;
        const link=detail ? `${unit(sensor)} data-view="history"` : `data-hc="trend" data-sensor="${esc(sensor.entity_id)}"`;
        return `<button class="hc-reading hc-history" ${link} aria-label="${esc(name+' '+readout(sensor)+'，查看趋势')}"${online()?'':' disabled'}>
          <span>${name} ${glyph('trend')}</span><b>${text}</b></button>`;
      };
      const presetText=modeText(a.preset_mode);
      const preset=detail && R.suggestions(e).has('preset_modes') && a.preset_mode && !off
        ? '<div class="hc-compact">当前预设 · '+esc(presetText)+'</div>':'';
      let html=face+preset+`<div class="hc-temps">
        ${current?field('室内温度',esc(current),indoor):''}
        ${adjust?'<div class="hc-reading hc-target">'+(face?'':'<span>设定温度</span>')+'<div class="ha-adjust">'+adjust+'</div></div>':''}
        ${pm||grade?field('PM2.5',(pm?esc(readout(pm)):'')+(grade?'<small>'+esc(readout(grade))+'</small>':''),pm):''}
      </div>`;
      if (modesShown.length) html+=`<div class="hc-modes hc-symbols">${modesShown.map(m=>cmd(e,'mode:'+m,modeSymbol(m)+modes[m],false,e.state===m,modes[m])).join('')}</div>`;
      const pick=(k,title,ic)=>options(e,k).length?launch(k,`${glyph(ic)}${title}<b>${off?'—':esc(modeText(a[k])||'选择')}</b>${icons.next}`,title,off||busyNow):'';
      const opts=pick('fan_mode','风速','fan')+pick('swing_mode','摆风','swing');
      if (opts) html+=`<div class="hc-picks">${opts}</div>`;
      return html;
    }
    function vacuum(e) {
      const btns=(supports(e,8192)?cmd(e,'turn_on','清扫',e.state==='cleaning'):'')+
        (supports(e,4)?cmd(e,'pause','暂停',!['cleaning','returning'].includes(e.state)):'')+
        (supports(e,16)?cmd(e,'turn_off','回充',['docked','returning'].includes(e.state)):'');
      return btns?`<div class="hc-modes">${btns}</div>`:'';
    }
    function chooseLead(cards,solo,hasScenes) {
      const portrait=window.matchMedia?.('(orientation: portrait)').matches;
      if ((hasScenes && !solo && (!portrait || cards.length>=4)) || cards.length>5) return null;
      return cards.find((e,idx)=>e.primary && !e.separate && e.domain==='climate' &&
        (cards.length!==3 || idx===0) &&
        (cards.length!==4 || (portrait ? idx%2===0 : idx===0)) &&
        (cards.length!==5 || (idx%2===0 && idx%3!==2))) || null;
    }
    function lightTools(e) {
      const a=attrs(e), controls=e.panel_controls||[], tools=[], suggested=R.suggestions(e);
      if (number(a.brightness)||suggested.has('brightnessTile')) tools.push('亮度');
      if (controls.includes('light_kelvin') && suggested.has('colorTempTile')) tools.push('色温');
      if (controls.includes('light_rgb') && suggested.has('colorTile')) tools.push('颜色');
      if (controls.includes('light_effect') && suggested.has('effectsTile') && tools.length<3) tools.push('灯效');
      if (!tools.length) return '';
      const text=tools.join(' · ');
      const lo=a.min_color_temp_kelvin,hi=a.max_color_temp_kelvin;
      const scale=controls.includes('light_kelvin')&&number(lo)&&number(hi)&&+hi>+lo
        ? `<div class="hc-spectrum"><span>暖白 ${Math.ceil(+lo)} K</span><span>冷白 ${Math.floor(+hi)} K</span></div>`:'';
      return scale+launch('details',glyph('sun')+esc(text)+icons.next,'调整'+text,!online());
    }
    function extraCard(c) {
      const e=c.primary,a=attrs(e), r=c.recipes, has=k=>e.panel_controls?.includes(k);
      if (e.unavailable || c.separate) return '';
      const parts=[];
      let extraHtml='';
      if (e.domain==='light' && isOn(e)) {
        const cm=String(a.color_mode||'');
        if (['rgb','rgbw','rgbww','hs','xy'].includes(cm) && Array.isArray(a.rgb_color) && a.rgb_color.length>=3) {
          const rgb=a.rgb_color.slice(0,3).map(v=>Math.max(0,Math.min(255,Math.round(Number(v)||0)))).join(',');
          extraHtml=`<i class="hc-dot" style="--dot:rgb(${rgb})"></i>彩色`;
        } else if (number(a.color_temp_kelvin)) {
          parts.push(Math.round(+a.color_temp_kelvin)+' K');
        }
        if (a.effect && !/^(none|off)$/i.test(String(a.effect))) parts.push(a.effect);
      }
      if (e.domain==='cover') {
        const pos=number(a.current_position) ? Math.max(0,Math.min(100,R.getPosition(e))) : null;
        if (pos!=null) parts.push('开合 '+pos+'%');
        if (number(a.current_tilt_position)) parts.push('叶片 '+Math.max(0,Math.min(100,R.getTiltPosition(e)))+'%');
        if (pos!=null) return `<div class="hc-compact hc-caption">${esc(parts.join(' · '))}<div class="hc-bar" aria-hidden="true"><i style="width:${pos}%"></i></div></div>`;
      }
      if (e.domain==='fan') {
        const pm=c.members?.find(x=>cls(x)==='pm25'||/PM[ _]?2[._]?5/i.test(raw(x))&&!/等级|level|grade/i.test(raw(x)));
        if (pm && !pm.unavailable) parts.push('PM2.5 '+readout(pm));
        if (isOn(e)) {
          if (a.preset_mode) parts.push(modeText(a.preset_mode));
          else if (number(a.percentage) && !pm) parts.push('风速 '+R.getPercentage(e)+'%');
          if (parts.length<2 && has('fan_oscillate') && typeof a.oscillating==='boolean') parts.push(R.isOscillating(e)?'摇头中':'定向送风');
        }
      }
      if (e.domain==='vacuum' && a.fan_speed) parts.push('吸力 '+modeText(a.fan_speed));
      if (e.domain==='humidifier' && !number(a.current_humidity) && a.mode) {
        const mk=String(a.mode).toLowerCase();
        parts.push({high:'高',medium:'中',mid:'中',low:'低'}[mk] || modeText(a.mode));
      }
      if (e.domain==='water_heater' && !number(a.current_temperature) && a.operation_mode && a.operation_mode!==e.state) parts.push(modeText(a.operation_mode));
      if (r.has('mediaPlayerSourceCard') && a.source && !a.media_title) parts.push(a.source);
      if (extraHtml) return `<div class="hc-compact hc-caption">${extraHtml}${parts.length?' · '+esc(parts.join(' · ')):''}</div>`;
      return parts.length?'<div class="hc-compact hc-caption">'+esc(parts.join(' · '))+'</div>':'';
    }
    function draw(c,lead,solo) {
      const e=c.primary, a=attrs(e), d=e.domain;
      const isMedia=c.groupKind==='media';
      const allDown=c.down;
      const off=!online() || allDown;
      const rawComb=c.separate ? c.members.filter(x=>x.domain===d) : [];
      const nonAuxComb=rawComb.filter(x=>!isAux(x));
      const combined=nonAuxComb.length ? nonAuxComb : rawComb;
      const vacBat=d==='vacuum' && number(a.battery_level) && !allDown ? '电量 '+Math.round(a.battery_level)+'%' : '';
      const singleLabel=d==='switch' && !c.separate && label(e)!=='电源' && !c.name.includes(label(e)) ? label(e) : '';
      const summary=!online()?'离线缓存':allDown?'设备离线':busy.has(e.entity_id)?'操作中…':c.alert||
        (c.absent?c.absent===c.members.length?'状态缺失':'缺少 '+c.absent+' 项':'')||
        (c.separate?(combined.length>1?combined.filter(x=>x.is_on&&!x.unavailable).length+' / '+combined.length+' 项开启':label(e)+' · '+readout(e)):
        d==='button'?'':e.controllable?[singleLabel,readout(e),vacBat].filter(Boolean).join(' · '):'');
      const text=c.name;
      const detailName=isMedia?'遥控器':'更多功能';
      const icon=c.groupKind;
      let control=c.separate || allDown || e.unavailable?'':toggle(e,text);
      if (!control && isMedia && d==='media_player' && !allDown && ['playing','paused'].includes(e.state) &&
          a.supported_features!=null && supports(e,e.state==='playing'?1:16384)) {
        control=`<button class="hc-quick" data-command="media_play_pause" aria-label="${esc((e.state==='playing'?'暂停':'播放')+text)}"${stop(e)}>${e.state==='playing'?'暂停':'播放'}</button>`;
      }
      const place=c.area.split(' · ').pop();
      const area=place && !text.includes(place) && place.length<=12?place:'';
      const status=[summary || (c.missing && icon!=='lock'?'部分状态缺失':''),area].filter(Boolean).join(' · ');
      const unknownLock=icon==='lock' && !c.members.some(x=>!x.unavailable && !x.missing);
      const mark=c.alert?'warn':allDown?'offline':unknownLock?'shield':icon;
      const more=launch('details',glyph(mark)+`<span class="hc-title"><strong>${esc(text)}</strong>${status?'<small>'+esc(status)+'</small>':''}</span>${icons.next}`,text+' · '+detailName,!online());
      let middle='';
      if (c.separate) {
        const names=combined.slice(0,2).map(x=>`<div class="hc-meter hc-reduced ${x.is_on&&!x.unavailable?'hc-branch-on':'hc-branch-off'}"><span>${esc(label(x))}</span><b>${esc(readout(x))}</b></div>`).join('');
        middle=metrics(c,true) || (combined.length>1?'<div class="hc-metrics hc-branches">'+names+'</div>':'');
        middle+=launch('details',esc(combined.length>1?'分路控制 · '+combined.length:label(e))+' '+icons.next,'分项控制',!online());
      } else if (d==='climate') middle=hvac(c,lead||solo);
      else if (isMedia) {
        const now=allDown?'':[a.media_title,a.media_artist].filter(Boolean).join(' · ');
        if (now) middle='<div class="hc-compact">'+esc(now)+'</div>';
        middle+=launch('details',icons.media+(allDown?' 查看遥控器 ':' 遥控器 ')+icons.next,detailName,!online());
      }
      else if (setting(e)) middle=launch('details',(d.endsWith('number')?'调整数值':'选择选项')+' '+icons.next,'调整设置',!online());
      else if (d==='camera') middle=launch('details','摄像头详情 '+icons.next,'摄像头详情',!online());
      else if (d==='vacuum') middle=vacuum(e);
      else if (['water_heater','humidifier'].includes(d)) {
        const cur=d==='water_heater'?a.current_temperature:a.current_humidity;
        middle=(number(cur)?`<div class="hc-compact">当前 ${esc(cur)}${d==='water_heater'?tempUnit(e):'%'}</div>`:'')+level(e);
      } else if (d==='button') middle=launch('details','查看功能 '+icons.next,'查看功能',!online());
      else if (d==='automation'||d==='script') middle=cmd(e,'main',d==='automation'?'切换':'执行');
      else if (!e.controllable) middle=metrics(c);
      else {
        const adj=controls(e,esc(text));
        const lt=d==='light' && !allDown ? lightTools(e) : '';
        if (d==='light' && !isOn(e) && lt) middle=lt;
        else if (adj) middle=`<div class="ha-adjust">${adj}</div>`;
        else if (lt) middle=lt;
        else if (d==='cover' && !allDown) {
          const coverLbl=e.panel_controls?.includes('cover_tilt') && !e.panel_controls?.includes('cover_position') ? '调整叶片角度' : '调整开合度';
          middle=launch('details',coverLbl+' '+icons.next,coverLbl,!online());
        }
        else if (!middle && c.members.some(x=>!x.controllable)) middle=metrics(c,true);
        else if (!middle && c.members.length>1) middle=launch('details','全部功能 · '+c.members.length+' '+icons.next,'全部功能',!online());
      }
      if (d!=='climate') middle=extraCard(c)+middle;
      const activeSensor=(d==='lock' && e.state==='unlocked') ||
        (d==='valve' && e.state==='open') ||
        (!c.controllable && c.members.some(x=>x.domain==='binary_sensor' && x.state==='on' && ['opening','motion','occupancy','presence','lock'].includes(cls(x))));
      const isOffCard=c.controllable && !isOn(c) && !off && !['scene','button','script'].includes(d) && !setting(e) && !(d==='media_player' && ['paused','idle','standby'].includes(e.state));
      const classes=['ha-unit hc',isOn(c)?'is-on':'',isOffCard?'is-off':'',activeSensor?'hc-active':'',off?'muted':'',c.alert?'hc-warning':'',lead?'hc-lead':'',!middle?'basic':'',d==='climate'?'hc-climate':''];
      return `<article class="${classes.join(' ')}" ${unit(e)} data-kind="${esc(icon)}"${d==='climate'?' data-hvac="'+esc(e.state)+'"':''} aria-busy="${busy.has(e.entity_id)}">
        <div class="hc-head">${more}${control}</div>${middle}</article>`;
    }

    const veil=document.createElement('div');
    veil.id='hcOverlay'; veil.hidden=true;
    veil.innerHTML=`<section id="hcSheet" role="dialog" aria-modal="true" aria-labelledby="hcTitle">
      <header><h2 id="hcTitle"></h2><button data-hc="close" aria-label="返回设备卡">完成</button></header>
      <div id="hcContent"></div></section>`;
    page.append(veil);
    const body=veil.querySelector('#hcContent'), title=veil.querySelector('h2');
    let sheet=null, lastCards=[], dragId=null, dirtySheet=false;
    body.addEventListener('pointerdown',ev=>{
      if (ev.isPrimary && ev.target.matches('input[type=range]:not(:disabled)')) dragId=ev.pointerId;
    });
    function endSheetDrag(ev) {
      if (dragId==null || (ev?.pointerId!=null && ev.pointerId!==dragId)) return;
      dragId=null;
      if (dirtySheet && sheet) { dirtySheet=false; refresh(lastCards); }
    }
    window.addEventListener('pointerup',endSheetDrag,true);
    window.addEventListener('pointercancel',endSheetDrag,true);
    window.addEventListener('blur',()=>{ if (dragId!=null) { dragId=null; if (dirtySheet && sheet) { dirtySheet=false; refresh(lastCards); } } });
    document.addEventListener('visibilitychange',()=>{ if (document.hidden) dragId=null; });
    const fx=window.makeHaFeatures({esc,body,locked,label,readout,unit,refresh:()=>refresh(lastCards)});
    function hide(restore=true) {
      if (!sheet) return;
      const focus=sheet.trigger;
      dragId=null; dirtySheet=false;
      fx.stop(); fx.resetEdits(); lastCards=[]; sheet=null; veil.hidden=true; fill(body,'');
      if (restore && focus?.isConnected) focus.focus({preventScroll:true});
    }
    function media(c) {
      const e=c.primary,a=attrs(e), off=e.state==='off';
      const order=['开机','关机','播放','暂停','上一首','下一首','音量减','音量加'];
      const position=x=>{const i=order.findIndex(key=>label(x).startsWith(key));return i<0?order.length:i;};
      const buttons=c.members.filter(x=>x.domain==='button').sort((x,y)=>position(x)-position(y));
      let transport='';
      const keys=buttons.map(x=>`<div ${unit(x)}>${cmd(x,'main',esc(label(x)))}</div>`);
      const has=re=>buttons.some(x=>(!x.unavailable || e.unavailable) && re.test(raw(x)));
      if (e.domain==='media_player') {
        const play=!has(/播放控制 (播放|暂停)$|^(播放|暂停)$/) && supports(e,e.state==='playing'?1:16384) && a.supported_features!=null
          ? cmd(e,'media_play_pause',e.state==='playing'?'暂停':'播放',off) : '';
        transport=fx.transport(e,play,has);
        if (!has(/音量[加减]/) && supports(e,1024) && a.supported_features!=null)
          keys.push(cmd(e,'volume_down','音量 −',off),cmd(e,'volume_up','音量 +',off));
        if (['off','standby'].includes(e.state) && supports(e,128) && !has(/开机/)) keys.unshift(cmd(e,'media_on','开机'));
        if (!off && supports(e,256) && !has(/关机/))
          keys.unshift(cmd(e,'media_off','关闭'));
      }
      const info=[e.domain==='media_player'?readout(e):'',a.media_title,a.media_artist,number(a.volume_level)?'音量 '+Math.round(100*a.volume_level)+'%':''];
      const description=c.down?'':info.filter(Boolean).join(' · ');
      return `${description?'<p class="hc-note">'+esc(description)+'</p>':''}${transport}${keys.length?'<div class="hc-keys">'+keys.join('')+'</div>':''}`;
    }
    function field(e) {
      let right='';
      if (e.domain==='button'||e.domain==='script') right=cmd(e,'main','执行');
      else if (e.domain==='automation') right=cmd(e,'main','切换');
      else if (e.domain==='cover') { const cAdj=controls(e,esc(e.name)); if (cAdj) right=`<div class="ha-adjust">${cAdj}</div>`; }
      else if (e.controllable) right=toggle(e,label(e));
      const val=e.state==='unknown' && e.domain==='button'?'':readout(e);
      const display=!e.device && e.domain==='cover' ? '开合控制' : (!e.device && ['light','fan','switch'].includes(e.domain))?'电源与状态':label(e);
      return `<div class="hc-field${warning(e)?' hc-alert':''}" ${unit(e)}><span><b>${esc(display)}</b>${right?'<small>'+esc(val)+'</small>':''}</span>
        ${right||'<strong>'+esc(val)+'</strong>'}</div>`;
    }
    function detail(c) {
      const k=sheet.tab;
      const e=(k==='fan_mode'||k==='swing_mode')?(c.members.find(x=>x.entity_id===sheet.member)||c.primary):c.primary;
      const a=attrs(e), id=unit(e), t=esc(c.name);
      if (k==='fan_mode'||k==='swing_mode') {
        const opts=options(e,k);
        return `<div class="hc-subnav"><button data-hc="details" ${unit(c.primary)}>‹ 返回详情</button></div><div ${id} class="hc-keys">${opts.map(v=>cmd(e,k+':'+v,esc(modeText(v)),e.state==='off',a[k]===v)).join('')}</div>`;
      }
      const isMedia=c.groupKind==='media',hv=e.domain==='climate';
      const {indoor,target,pm,grade}=hv?climateSensors(c):{};
      const sub=c.members.filter(x=>{
        if (isMedia && (x.domain==='button'||x===e && x.domain==='media_player')) return false;
        if (hv && (x===e || x===pm || x===grade || x===indoor ||
            !x.missing && !c.separate && !e.unavailable && x.domain==='switch' && /^(电源|开关机状态|开关机)$/.test(raw(x)) ||
            x===target && number(a.temperature) && !trends(x))) return false;
        return true;
      });
      let content=isMedia?media(c):hv?`<div class="hc-panel" data-hvac="${esc(e.state)}"><div class="hc-head"><b>${c.separate?esc(label(e))+' · ':''}${esc(readout(e))}</b>${toggle(e,c.name)}</div>${hvac(c,true,true)}</div>`:'';
      if (e.domain==='vacuum') {
        if (number(a.battery_level)) content+=`<p class="hc-note">当前电量 ${Math.round(a.battery_level)}%</p>`;
        content+=vacuum(e);
        if (supports(e,8)) content+=`<div class="hc-keys">${cmd(e,'stop','停止清扫',['docked','idle'].includes(e.state))}</div>`;
      }
      if (e.domain==='water_heater'||e.domain==='humidifier') {
        const cur=e.domain==='water_heater'?a.current_temperature:a.current_humidity;
        if (number(cur)) content+=`<p class="hc-note">当前 ${esc(cur)}${e.domain==='water_heater'?tempUnit(e):'%'}</p>`;
        content+=level(e);
      }
      if (e.domain==='fan') {
        const fanAdj=controls(e,t);
        if (fanAdj) content+=`<div class="ha-adjust">${fanAdj}</div>`;
      }
      const ordered=[...sub].sort((a,b)=>Number(!!warning(b))-Number(!!warning(a))||
        Number(b===e)-Number(a===e)||Number(b.controllable)-Number(a.controllable));
      const fields=ordered.map(x=>{
        if (x===target && number(a.temperature) && trends(x)) {
          return `<button class="hf-inspect hc-setpoint" ${unit(x)} data-view="history">设定温度趋势 ${glyph('trend')}</button>`;
        }
        const fxHtml=fx.controls(x);
        let html=(setting(x) && fxHtml) ? '' : field(x);
        if (x!==e) {
          if (x.domain==='climate') html+=`<div class="hc-panel" data-hvac="${esc(x.state)}" ${unit(x)}>${hvac({...c,primary:x},true)}</div>`;
          if (x.domain==='fan') {
            const xFan=controls(x,esc(label(x)));
            if (xFan) html+=`<div class="ha-adjust" ${unit(x)}>${xFan}</div>`;
          }
          if (x.domain==='media_player') html+=`<div ${unit(x)}>${media({...c,primary:x,members:[x]})}</div>`;
          if (x.domain==='vacuum') html+=`<div ${unit(x)}>${vacuum(x)}</div>`;
          if (['water_heater','humidifier'].includes(x.domain)) html+=`<div ${unit(x)}>${level(x)}</div>`;
        }
        return html+fxHtml;
      });
      const note=!online()?'离线缓存':c.down?'设备离线，暂时无法控制':
        [c.alert,c.absent?'有 '+c.absent+' 项未返回状态':''].filter(Boolean).join(' · ');
      const meta=[c.area,note].filter(Boolean).join(' · ');
      const roNote=['lock','alarm_control_panel','valve'].includes(e.domain) || (c.groupKind==='lock' && !c.controllable)
        ? '<p class="hc-kind-note">出于安全考虑，屏端仅支持查看状态</p>' : '';
      return (meta?'<p class="hc-note hc-place">'+esc(meta)+'</p>':'')+roNote+(content?`<div ${id}>${content}</div>`:'')+(!sub.includes(e)?fx.controls(e):'')+fields.join('');
    }
    let sections=new Map(), active='';
    const byType={
      hub:'网关',cooking:'厨电',speaker:'影音',purifier:'净化器',
      light:'灯光',climate:'温控',fan:'风扇',humidifier:'加湿除湿',water_heater:'热水器',
      cover:'窗帘门窗',vacuum:'清扫',lock:'门锁安防',contact:'门锁安防',alarm:'门锁安防',
      camera:'摄像头',valve:'阀门',presence:'人体感应',media:'影音',fridge:'厨电',laundry:'洗护',
      plug:'开关插座',switch:'开关插座',input_boolean:'开关插座',energy:'用电',battery:'电池',
      temperature:'温湿度',humidity:'温湿度',air:'空气质量',sun:'光照',water:'用水',number:'调节设置',select:'调节设置',
    };
    function labelType(x) {
      const kind=x.groupKind||x.domain;
      return Object.hasOwn(byType,kind)?byType[kind]:!x.controllable?'传感器':
        ['script','automation','button'].includes(x.domain)?'快捷操作':'电器';
    }
    const smart={
      '电量偏低':['battery',c=>c.members?.some(x=>lowBattery(x)||cls(x)==='battery'&&warning(x))],
      '设备离线':['offline',c=>c.down || (!c.members && !c.missing && unavailable(c.state))],
      '状态缺失':['shield',c=>c.absent || (!c.members && c.missing)],
      '状态未知':['shield',c=>(c.members||[c]).some(x=>x.unavailable && unknown(x.state))],
      '历史趋势':['trend',c=>c.members?.some(trends)],
      '多路控制':['switch',c=>c.separate && c.members.filter(x=>x.domain===c.domain && !isAux(x)).length>1],
      '可调灯光':['sun',c=>c.domain==='light'&&(c.recipes?.has('brightnessTile')||number(attrs(c).brightness))],
    };
    function classify(groups,list,filter) {
      const selected=fn=>new R.RegistryFilter(list).where(fn).toList();
      const needs=selected(x=>x.alert || x.missing || x.unavailable || x.down);
      if (needs.length || filter==='需关注') groups.set('需关注',needs);
      const types=new Map();
      for (const x of list) {
        const group=labelType(x);
        if (!types.has(group)) types.set(group,[]);
        types.get(group).push(x);
      }
      const order=items=>Math.min(...items.map(x=>R.domainOrder[x.domain]??R.domainOrder.default));
      if (types.size>1) for (const [label,items] of [...types].sort((a,b)=>order(a[1])-order(b[1])))
        groups.set('type:'+label,items);
      for (const [name,[,fn]] of Object.entries(smart)) {
        const key='find:'+name, items=selected(fn);
        if (items.length && items.length<list.length || filter===key) groups.set(key,items);
      }
    }
    function filters(groups,filter) {
      sections=groups;active=filter;
      const keys=[...groups.keys()], rooms=keys.filter(k=>k.startsWith('room:'));
      const compact=rooms.length>2 || rooms.some(k=>k.length>9) || rooms.reduce((n,k)=>n+k.length-5,0)>6;
      const menu=(id,prefix,title)=> {
        const text=filter.startsWith(prefix)?filter.slice(5):'';
        return `<button data-hc="${id}" aria-pressed="${!!text}"><span>${esc(text||title)}</span>${icons.next}</button>`;
      };
      let html='';
      for (const [key,items] of groups) {
        if (key.startsWith('type:') || key.startsWith('find:')) continue;
        if (compact && rooms.includes(key)) {
          if (key===rooms[0]) html+=menu('rooms','room:','区域');
          continue;
        }
        const count=['已开启','需关注'].includes(key)?' '+items.length:'';
        html+=`<button data-filter="${esc(key)}" aria-pressed="${key===filter}">${key==='常用'?icons.star:''}${esc(key.replace(/^room:/,''))}${count}</button>`;
      }
      return html+(keys.some(k=>/^(type|find):/.test(k))?menu('types',filter.startsWith('find:')?'find:':'type:','分类'):'');
    }
    function browse(grid,pages,turn) {
      let start=null, blockUntil=0;
      const idle=()=>!pages.hidden && !sheet && !page.hidden && !page.querySelector('#haConfirm:not([hidden])');
      grid.addEventListener('pointerdown',ev=>{
        blockUntil=0;
        start=ev.isPrimary && idle() && !ev.target.closest('input,[role=slider]')
          ? {id:ev.pointerId,x:ev.clientX,y:ev.clientY,time:ev.timeStamp}:null;
      });
      const cancelSwipe=ev=>{ if (start && (ev?.pointerId==null || ev.pointerId===start.id)) start=null; };
      window.addEventListener('pointercancel',cancelSwipe,true);
      window.addEventListener('pointerup',ev=>{
        const point=start;
        if (!point || ev.pointerId!==point.id) return;
        start=null;
        if (!idle()) return;
        const dx=point.x-ev.clientX, dy=point.y-ev.clientY;
        if (Math.abs(dx)<58 || Math.abs(dx)<1.5*Math.abs(dy) || ev.timeStamp-point.time>900) return;
        blockUntil=performance.now()+380;
        turn(dx>0?1:-1);
      },true);
      grid.addEventListener('click',ev=>{
        if (performance.now()<blockUntil) {ev.preventDefault();ev.stopImmediatePropagation();}
      },true);
      grid.addEventListener('click',ev=>{
        if (ev.target.closest('button,input') || sheet || !online()) return;
        ev.target.closest('.hc')?.querySelector('.hc-head [data-hc=details]:enabled')?.click();
      });
    }
    function refresh(cards) {
      if (!sheet) return;
      lastCards=cards;
      if (sheet.tab==='rooms'||sheet.tab==='types') {
        const areas=sheet.tab==='rooms';
        const section=(prefix,heading)=>{
          const choices=[...sections].filter(([k])=>k.startsWith(prefix));
          if (!choices.length) return '';
          const rows=choices.map(([k,items])=>{
            const name=k.slice(5), first=items[0];
            const kind=areas?'floor':prefix==='find:'?smart[name][0]:first?.groupKind||first?.icon_kind||'sensor';
            const n=items.filter(isOn).length, issues=items.filter(x=>x.alert||x.missing||x.unavailable||x.down).length;
            const note=areas?[items.length+' 台',n?n+' 台开启':'',issues?issues+' 台需关注':''].filter(Boolean).join(' · '):'';
            return `<button data-filter="${esc(k)}" aria-pressed="${k===active}">${glyph(kind)}
              <span>${esc(name)}${note?'<small>'+esc(note)+'</small>':''}</span>${areas?icons.next:'<small>'+items.length+'</small>'}</button>`;
          }).join('');
          return (heading?'<h3 class="hc-group-label">'+heading+'</h3>':'')+'<div class="hc-keys hc-choices">'+rows+'</div>';
        };
        const html=areas?section('room:',''):section('find:','按功能和状态')+section('type:','按设备类型');
        if (!html) return hide(false);
        title.textContent=areas?'选择区域':'设备分类';
        fill(body,html);
        return;
      }
      const c=cards.find(x=>x.members && x.entity_id===sheet.id);
      if (!c || !online()) return hide(false);
      if (fx.keepView(c)) return;
      if (dragId!=null) { dirtySheet=true; return; }
      const k=sheet.tab;
      title.textContent=c.name+(k==='fan_mode'?' · 风速':k==='swing_mode'?' · 摆风':c.groupKind==='media'?' · 遥控器':'');
      const y=body.scrollTop;
      fx.repaint(()=>fill(body,detail(c)));
      body.scrollTop=y;
    }
    function show(btn,cards) {
      const k=btn.dataset.hc;
      if (k==='close') { hide();return; }
      if (!online() && k!=='rooms' && k!=='types') return;
      const id=btn.closest('[data-unit]')?.dataset.unit;
      fx.stop();
      sheet={id:sheet?.id||id,member:(k==='fan_mode'||k==='swing_mode')?id:(sheet?.id||id),tab:k,trigger:sheet?.trigger||btn};
      veil.hidden=false;
      refresh(cards);
      if (k==='trend' && sheet) {
        const item=cards.find(x=>x.entity_id===sheet.id)?.members?.find(x=>x.entity_id===btn.dataset.sensor);
        if (item && trends(item)) fx.view('history',item);
      }
      body.scrollTop=0;
      veil.querySelector('button').focus({preventScroll:true});
    }
    veil.addEventListener('click',ev=>{if (ev.target===veil)hide();});
    return {pack,classify,browse,action:(e,k)=>k.startsWith('fx:')?fx.action(e,k):action(e,k),draw,chooseLead,filters,show,refresh,hide,
      local:fx.local,clearEdited:fx.clearEdited,op:fx.op,stopView:fx.stop,scope:()=>sheet?veil:null};
  };
})();
