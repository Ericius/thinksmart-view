/* Shared display / admin model. Pure functions, no DOM, networking or stored credentials. */
(() => {
  'use strict';
  const R=window.tsHaRecipes;
  const percentLow=R?.matcher('<=20') || (n=>+n<=20), nonNegative=R?.matcher('>=0') || (n=>+n>=0);
  const unknown=R?.matcher('unknown') || (s=>s==='unknown');
  const modes = {auto:'自动',cool:'制冷',heat:'制热',dry:'除湿',fan_only:'送风',heat_cool:'冷暖',
    high:'高风',medium:'中风',middle:'中风',mid:'中风',low:'低风',silent:'静音',quiet:'静音',diffuse:'柔风',
    turbo:'强劲',vertical:'上下',horizontal:'左右',both:'上下左右',on:'开启',off:'关闭',
    eco:'节能',none:'无',sleep:'睡眠',comfort:'舒适',boost:'强劲',away:'离家',home:'在家',normal:'标准',natural:'自然风',
    idle:'待机',standby:'待机',performance:'高效',high_demand:'强力',electric:'电加热',gas:'燃气',heat_pump:'热泵',
    forward:'正转',reverse:'反转',one:'单曲',all:'列表',left:'向左',right:'向右',center:'居中',nature:'自然风',smart:'智能',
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
    if (e.unavailable || e.missing) return '';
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
    return d==='input_boolean'?'switch':e.icon_kind||d;
  }
  function pack(rows, includeBasic=false) {
    const map = new Map();
    const devices=R ? new R.RegistryFilter(rows).not().whereDomain('scene').toList() : rows.filter(e=>e.domain!=='scene');
    for (const e of devices) {
      const k=e.device?.key ? 'd:'+e.device.key : 'e:'+e.entity_id;
      if (!map.has(k)) map.set(k,[]);
      map.get(k).push(e);
    }
    const packed = [...map.values()].map(items=>{
      const e=items.reduce((p,x)=>rank(x)<rank(p)?x:p);
      const g=e.device;
      if (!includeBasic && !g && !['light','cover','fan','climate','water_heater','media_player','humidifier','vacuum',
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
      let name=g?.name || e.name || e.entity_id;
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
      // Event-only locks often have a valid battery level but no recent door event.
      // Keep that information separate from an actual "locked" report or a link failure.
      const statusUnknown=groupKind==='lock' && !down && !absent &&
        !items.some(x=>!x.unavailable&&!unknown(x.state)&&
          (x.domain==='lock'||['lock','opening'].includes(cls(x))||/门状态|开锁|门 工作状态|锁状态/.test(label(x))));
      const lockEventOnly=statusUnknown && items.some(x=>!x.unavailable && !x.missing) &&
        !items.some(x=>x.missing || (x.unavailable && !unknown(x.state)));
      const offline=items.filter(x=>x.unavailable && !x.missing && !unknown(x.state)).length;
      const missing=absent>0 || offline>0 || (!lockEventOnly && items.some(x=>x.unavailable && x.domain!=='button'));
      const is_on=separate?channels.some(x=>x.is_on && !x.unavailable):e.is_on;
      // A television drops off the network whenever it is switched off. That is no fault.
      const resting=d==='media_player' && e.state==='unavailable' && !absent && (cls(e)==='tv'||/电视|投影|\btv\b/i.test(name));
      return {...e,name,primary:e,members:items,groupKind,resting,key:g?.key?'d:'+g.key:'e:'+e.entity_id,channels,recipes:R?.suggestions(e),area:g?.area||'',separate,is_on,alert,down,missing,absent,
        statusUnknown,offline,controllable:separate?channels.some(x=>x.controllable):e.controllable,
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
    // A side reading that is offline never pushes away one that works.
    return cls==='battery'?4:e.unavailable?5:3;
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
  // Same rounding as reading() in thinksmart_ha_features.py, for numbers that arrive raw (history).
  function shortNumber(value,unit='',kind='') {
    const n=Number(value),size=Math.abs(n);
    const digits=/^(°C|°F|℃|℉)$/.test(unit)?1:unit==='%'?(size>=10||['humidity','battery'].includes(kind)?0:1):
      unit==='W'?(size>=100?0:1):/^k?Wh$/.test(unit)?(size>=100?1:2):2;
    const near=+n.toFixed(digits);
    return String(near||!n?near||0:+n.toPrecision(2));
  }
  const lightWord=k=>k<3500?'暖白':k<5000?'自然光':'冷白';
  const airWord=v=>v<=35?'优':v<=75?'良':v<=115?'轻度污染':v<=150?'中度污染':v<=250?'重度污染':'严重污染';
  function ago(since,now=Date.now()/1000) {
    const s=Math.max(0,now-since);
    return !(since>0)?'':s<60?'刚刚':s<3600?Math.floor(s/60)+' 分钟前':s<86400?Math.floor(s/3600)+' 小时前':s<8640000?Math.floor(s/86400)+' 天前':'';
  }
  const allowedModes=e=>(Array.isArray(attrs(e).hvac_modes)?attrs(e).hvac_modes:[]).filter(m=>['auto','heat','cool','heat_cool','dry','fan_only'].includes(m));
  function options(e,k) {
    const a=attrs(e)[k+'s'];
    return Array.isArray(a)?a.filter(x=>typeof x==='string' && x.length>0 && x.length<=64):[];
  }
  // Keep fractional thermostat ticks intact all the way to the service call.
  const stepped=(value,delta)=>+(Number(value)+delta).toFixed(6);
  const tempStep=a=>number(a.target_temp_step)&&a.target_temp_step>=0.01&&a.target_temp_step<=5?+a.target_temp_step:1;
  function limits(e) {
    const a=attrs(e), water=e.domain==='water_heater', humidity=e.domain==='humidifier';
    const f=tempUnit(e)==='°F',lower=humidity?0:f?50:10, cap=humidity?100:f?185:85, fallbackHi=humidity?100:f?149:65;
    const lo=humidity?a.min_humidity:a.min_temp, hi=humidity?a.max_humidity:a.max_temp;
    return {lo:number(lo)?Math.max(lower,+lo):lower,hi:number(hi)?Math.min(cap,+hi):fallbackHi,
      step:water?tempStep(a):1,
      value:humidity?a.humidity:a.temperature};
  }
  const KNOWN_ROOMS = /^(客厅|起居室|卧室|主卧|次卧|儿童房|老人房|客房|书房|餐厅|厨房|卫生间|浴室|阳台|玄关|门厅|走廊|车库|庭院|露台)/;
  function room(e) {
    if (e.area && !e.device?.alias) return e.area.split(' · ').pop();
    for (const label of [e.name, e.friendly_name]) {
      const s = String(label || '').trim();
      const known = s.match(KNOWN_ROOMS);
      if (known) return known[1];
      const match = s.match(/^([^·｜|:：]{1,6})[·｜|:：]/);
      if (match && !/灯|空调|风扇|窗帘|电视|音箱|开关|插座|传感器|冰箱|洗衣机/.test(match[1])) return match[1].trim();
    }
    return e.area?.split(' · ').pop() || '';
  }
  const supports = (e, bit) => e.attributes?.supported_features == null ||
    !!(e.attributes.supported_features & bit);
  const stoppable=(e,action)=>e.domain==='cover'&&supports(e,8)&&
    ['turn_on','turn_off','cover_position'].includes(action);
  function fanSpeeds(e) {
    const step = Number(e.attributes?.percentage_step);
    const count = step > 0 ? Math.round(100 / step) : 3;
    if (!supports(e, 1) || count < 2 || (!number(e.attributes?.percentage) && e.attributes?.supported_features == null)) return [];
    if (count === 2) return [50, 100];
    return [Math.max(1,Math.round(count/3)), Math.round(2*count/3), count].map(n => Math.max(1, Math.floor(n * 100 / count)));
  }
  function climateRange(e) {
    const a = e?.attributes || {};
    const loRaw = a.min_temp != null && a.min_temp !== '' ? Number(a.min_temp) : NaN;
    const hiRaw = a.max_temp != null && a.max_temp !== '' ? Number(a.max_temp) : NaN;
    const f=a.temperature_unit==='°F';
    const lo = Number.isFinite(loRaw) ? Math.max(f?41:5,loRaw) : f?61:16;
    const hi = Number.isFinite(hiRaw) ? Math.min(f?100:38,hiRaw) : f?90:32;
    return { lo, hi, step:tempStep(a) };
  }
  const isRange=e=>e.panel_controls?.includes('climate_range') && number(attrs(e).target_temp_low) &&
    number(attrs(e).target_temp_high) && (!number(attrs(e).temperature) || ['heat_cool','auto'].includes(e.state));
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
  const SAFE_REMOTE_MEDIA = /^(?:播放|暂停|播放暂停|音量[加减+-]|静音|频道[加减+-]|[上下]一[曲首]|play|pause|play pause|volume (?:up|down)|mute|channel (?:up|down)|next|prev(?:ious)?)$/i;
  const SAFE_REMOTE_NAV = /^(?:主页|返回|菜单|方向[上下左右]|确认|home|back|menu|up|down|left|right|ok)$/i;
  function remoteKey(e){
    return raw(e).replace(/^(?:电视控制|播放控制|遥控器|智能音箱|BLE本地控制|tv|media)[ _-]+/i,'').replace(/[_-](?=[a-z])/gi,' ').trim();
  }
  function hasRemote(c,re){
    return c.members.some(x=>x.domain==='button' && !x.missing && (!x.unavailable||c.down) && re.test(remoteKey(x)));
  }
  function statusHint(c) {
    if (c.down) return '设备离线';
    if (c.alert) return c.alert;
    if (c.absent) return c.absent===c.members.length?'状态缺失':`缺少 ${c.absent} 项`;
    if (c.statusUnknown) return '门锁状态未知';
    return c.offline?'部分功能离线':'';
  }
  function lightLabels(e){
    const a=attrs(e), features=e.panel_controls||[], labels=[];
    if(number(a.brightness)||a.supported_color_modes?.some(v=>!['onoff','unknown'].includes(v))) labels.push('亮度');
    if(features.includes('light_kelvin')) labels.push('色温');
    if(features.includes('light_rgb')) labels.push('颜色');
    if(features.includes('light_effect')) labels.push('灯效');
    return labels;
  }

  // Only the exact, harmless remote keys may skip the confirmation.
  function needsConfirm(e, op) {
    const gated=e.domain==='cover' && op!=='stop' &&
      ['door','garage','garage_door','gate'].includes(attrs(e).device_class);
    if (gated || setting(e) || op==='vacuum_area' || e.domain==='script') return true;
    if (e.domain==='scene') return attrs(e).member_count!==1;
    if (e.domain!=='button') return false;
    const text=raw(e);
    const media=['media','speaker'].includes(e.device?.kind)||/电视|音箱|音响|播放器|影院|遥控|tv|media/i.test((e.device?.name||'')+' '+text);
    const power=/关机|开机|电源|power|turn[_ -]?(?:on|off)|shutdown/i;
    return power.test([text,e.friendly_name,e.name,e.entity_id].join(' ')) ||
      !media || !(SAFE_REMOTE_MEDIA.test(remoteKey(e)) || SAFE_REMOTE_NAV.test(remoteKey(e)));
  }
  // Match the original confirmed target, not a later state under the same ID.
  function confirmState(e) {
    const a=attrs(e);
    return [e.state,e.friendly_name||'',a.device_class??null,a.current_position??null,
      a.current_tilt_position??null,a.member_count??null,a.unit_of_measurement??null];
  }
  // The console count and filter describe power, not whether a track is playing.
  const isOn=e=>!!(e.controllable && !e.unavailable &&
    !['scene','script','button'].includes(e.domain) &&
    (e.domain==='media_player'?['on','paused','idle','playing','buffering'].includes(e.state):e.is_on));
  // An enabled automation is not something that is running at home.
  const isRunning=e=>isOn(e)&&e.domain!=='automation';
  // A lock may still report a battery level while its door state is unknown.
  // Include that reading in the review list without labelling the lock offline.
  const needsAttention=c=>!!(c.alert||!c.resting&&(c.missing||c.unavailable||c.down)||
    (c.statusUnknown&&c.members?.some(x=>x.domain!=='button'&&unknown(x.state))));
  // Artwork is a visual hint only. Never infer membership or command targets from a title.
  function sceneArt(name) {
    if (/离家|出门|外出|出行|出差|上班|度假|\b(?:away|leaving|depart(?:ure)?|vacation)\b/i.test(name)) return 'away';
    if (/晚安|睡眠|睡觉|夜间|入睡|就寝|night|sleep|bedtime/i.test(name)) return 'night';
    if (/观影|电影|影音|追剧|影院|movie|cinema/i.test(name)) return 'movie';
    return 'home';
  }
  function favorites(list,pins,limit=6) {
    const valid=[...new Set((pins||[]).map(id=>list.find(e=>e.entity_id===id || e.members?.some(m=>m.entity_id===id))).filter(Boolean))];
    if (valid.length) return valid.slice(0,limit);
    const fav=list.slice(0,limit);
    const ac=fav.find(x=>x.domain==='climate' && x.device && !x.separate) || fav.find(x=>x.domain==='climate' && x.device);
    return ac && fav.length<=5 ? [ac,...fav.filter(x=>x!==ac)] : fav;
  }
  function roomNames(cards) {
    const labels=new Map();
    for (const c of cards) {
      const label=room(c);
      if (!labels.has(label)) labels.set(label,new Set());
      if (c.area) labels.get(label).add(c.area);
    }
    return c=>labels.get(room(c))?.size>1 && c.area ? c.area : room(c);
  }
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
  // What somebody asked for is shown at once. Taps on − / ＋ add up to one request, a slider sends
  // its last value, and a slow device keeps the wanted value until it reports or refuses.
  const WISHES={
    on:{read:e=>!!e.is_on,near:0},
    temperature:{read:e=>attrs(e).temperature,near:.005,set:v=>({temperature:v}),call:v=>({action:'set_temperature',temperature:v})},
    humidity:{read:e=>attrs(e).humidity,near:.5,set:v=>({humidity:v}),call:v=>({action:'set_humidity',option:v})},
    climate_humidity:{read:e=>attrs(e).humidity,near:.5,set:v=>({humidity:v})},
    brightness:{read:e=>attrs(e).brightness/2.55,near:1.1,set:v=>({brightness:v*2.55}),lights:true,call:v=>({action:'set_brightness',brightness_pct:v})},
    light_kelvin:{read:e=>attrs(e).color_temp_kelvin,near:60,set:v=>({color_temp_kelvin:v,color_mode:'color_temp'}),lights:true},
    light_rgb:{read:e=>attrs(e).rgb_color,near:8,set:v=>({rgb_color:v,color_mode:'rgb'}),lights:true},
    fan_pct:{read:e=>attrs(e).percentage,near:1,set:v=>({percentage:v}),call:v=>({action:'set_percentage',percentage:Math.round(v)})},
    media_volume:{read:e=>attrs(e).volume_level,near:.011,set:v=>({volume_level:v})},
    media_seek:{read:()=>null,near:0,set:v=>({media_position:v,media_position_updated_at:new Date().toISOString()})},
    cover_position:{read:e=>attrs(e).current_position,near:2,hold:45000},
    cover_tilt:{read:e=>attrs(e).current_tilt_position,near:2,hold:20000},
  };
  const travelling=e=>['opening','closing'].includes(e.state);
  // The next value behind − / ＋. Nothing at the limit or while the function is off.
  function nextStep(e,op) {
    const up=op==='warmer'||op==='more', climate=e.domain==='climate';
    if (climate?!['warmer','cooler'].includes(op)||!isOn(e)||e.state==='fan_only':
      !['less','more'].includes(op)||!['water_heater','humidifier'].includes(e.domain)||e.state==='off') return null;
    const {lo,hi,step,value:now=attrs(e).temperature}=climate?climateRange(e):limits(e);
    if (!number(now)) return null;
    const value=stepped(now,up?step:-step);
    return value<lo||value>hi?null:{key:e.domain==='humidifier'?'humidity':'temperature',value};
  }
  function wishes({send,redraw,delay=650,hold=4000}) {
    const all=new Map(), close=(k,a,b)=>typeof b==='boolean'?a===b:Array.isArray(b)?
      Array.isArray(a)&&b.every((v,i)=>Math.abs(a[i]-v)<=WISHES[k].near):number(a)&&Math.abs(a-b)<=WISHES[k].near;
    const call=(w,leaving)=>send(w.id,WISHES[w.key].call?.(w.value)||{action:w.key,option:w.value},leaving);
    const forget=w=>{clearTimeout(w.timer);clearTimeout(w.end);all.delete(w.slot);};
    const waiting=w=>!!(w.timer||w.running||w.again);
    function put(e,key,value) {
      const slot=e.entity_id+'|'+key;
      let w=all.get(slot);
      if (!w) all.set(slot,w={slot,id:e.entity_id,key,from:WISHES[key].read(e)});
      clearTimeout(w.timer);clearTimeout(w.end);
      w.value=value;w.timer=w.end=0;
      return w;
    }
    function ended(w,ok) {
      if (all.get(w.slot)!==w) return;
      w.running=false;
      if (!ok) forget(w);
      else if (w.again) {w.again=false;fire(w);return;}
      else if (!w.timer) w.end=setTimeout(()=>{forget(w);redraw();},WISHES[w.key].hold||hold);
      redraw();
    }
    async function fire(w) {
      w.timer=0;
      if (w.running) {w.again=true;return;}
      w.running=true;
      const ok=await call(w,false);
      if (ok===null&&all.get(w.slot)===w) {w.running=w.again=false;w.timer=setTimeout(fire,220,w);} // the device is still busy with something else
      else ended(w,ok);
    }
    return {
      // Ask for a value. It goes out when the finger rests; wait=0 sends it now.
      ask(e,key,value,wait=delay) {
        const w=put(e,key,value);
        w.timer=setTimeout(fire,wait,w);
        redraw();
      },
      // The caller sends the request itself and reports the result.
      expect(e,key,value) {const w=put(e,key,value);w.running=true;return ok=>ended(w,ok);},
      knows:key=>Object.hasOwn(WISHES,key),
      pending:id=>[...all.values()].some(w=>w.id===id&&waiting(w)),
      show(e) {
        if (e.unavailable||e.missing) return e;
        let out=e;
        for (const w of all.values()) if (w.id===e.entity_id) {
          const {set,lights}=WISHES[w.key];
          out={...out,wants:{...out.wants,[w.key]:w.value}};
          if (set) out.attributes={...out.attributes,...set(w.value)};
          if (w.key==='on'||lights) {
            const on=w.value!==false, words=e.domain==='automation'?['已停用','已启用']:['已关闭','已开启'];
            Object.assign(out,{is_on:on,state:on?'on':'off',state_text:words[+on]});
          }
        }
        return out;
      },
      // A reported value ends the wait: the wanted one, or a third one the device chose itself.
      // A lamp may fade and a curtain travels, their steps in between do not count.
      settle(rows) {
        for (const w of [...all.values()]) {
          const e=rows.find(x=>x.entity_id===w.id);
          if (!e||e.unavailable||e.missing) {forget(w);continue;}
          if (waiting(w)) continue;
          const now=WISHES[w.key].read(e);
          if (close(w.key,now,w.value)||now!=null&&!close(w.key,now,w.from)&&!travelling(e)&&!WISHES[w.key].lights&&w.key!=='media_seek') forget(w);
        }
      },
      // Leaving the page must not lose the last taps.
      flush() {for (const w of [...all.values()]) if (w.timer||w.again) {clearTimeout(w.timer);w.timer=0;w.again=false;call(w,true);}},
      clear() {for (const w of [...all.values()]) forget(w);},
    };
  }
  // Only the active panel/console waits for updates. Older servers omit the
  // cursor entirely. Neither a hint nor a retry is allowed to issue an action.
  function followChanges({request,active,busy,refresh}) {
    let cursor='', timer=0, flight=null, queued=false, failures=0, epoch=0, applying=false;
    const valid=x=>typeof x==='string' && /^\d{1,24}$/.test(x);
    function stop(reset=false){
      ++epoch;
      clearTimeout(timer);timer=0;
      flight?.abort();flight=null;applying=false;
      if (reset) {cursor='';queued=false;failures=0;}
    }
    function start(delay=70){
      if(!active()||!cursor||timer||flight||applying) return;
      timer=setTimeout(run,delay);
    }
    function seen(v){
      if(!valid(v)) {stop(true);return;}
      cursor=v;
      start();
    }
    async function run(){
      timer=0;
      if(!active()||!cursor) return;
      const current=epoch;
      if(queued){
        if(busy()) return start(240);
        queued=false;applying=true;
        try{await refresh();}
        catch(_){ /* The existing status refresh handles loss of connectivity. */ }
        finally{if(current===epoch){applying=false;start(140);}}
        return;
      }
      const ctl=flight=new AbortController(), from=cursor;
      const timeout=setTimeout(()=>ctl.abort(),15000);
      let delay=130;
      try {
        const j=await request(from,ctl.signal);
        if (current!==epoch||!active()||from!==cursor) return;
        if (typeof j?.changed!=='boolean'||(!valid(j.watch)&&j.watch!=='')) throw new Error();
        if (j.changed) {queued=true; cursor=j.watch||from;}
        else if(j.watch!==from) throw new Error();
        failures=0;
      }catch(_){
        if(current===epoch) delay=Math.min(30000,1500*2**Math.min(5,failures++));
      }finally{
        clearTimeout(timeout);
        if(current===epoch){flight=null;start(delay);}
      }
    }
    return {start,seen,stop,supported:()=>!!cursor};
  }
  window.tsHaModel=Object.freeze({typeOf:labelType,modes, modeText, titles, number, attrs, tempUnit, setting, raw, isAux, label,
    cls, lowBattery, trends, warning, pack, useful, readout, shortNumber, lightWord, airWord, ago, allowedModes, options, limits, supports, stoppable,
    fanSpeeds, climateRange, stepped, isRange, climateSensors, needsConfirm, isOn, isRunning, needsAttention, favorites, roomNames,
    statusHint, lightLabels, remoteKey, hasRemote, sceneArt, nextStep, wishes, followChanges, confirmState});
})();
