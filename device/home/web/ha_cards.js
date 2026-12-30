/* The display owns the layout. Commands always target one of the selected, original HA rows. */
(() => {
  'use strict';
  const R=window.tsHaRecipes;
  const unavailable=R.matcher('unavailable'), unknown=R.matcher('unknown');
  const {modes,modeText,titles,number,attrs,tempUnit,setting,raw,isAux,label,cls,lowBattery,trends,
    warning,pack,useful,readout,allowedModes,options,limits,isRange,climateSensors,needsAttention,
    hasRemote,lightLabels,statusHint,stepped}=window.tsHaModel;
  const art = {
    home: `<svg data-scene="home" viewBox="0 0 168 82" fill="none" aria-hidden="true">
      <circle cx="106" cy="31" r="22" fill="#ffdf91"/>
      <path d="M0 66Q41 34 74 50T141 38L170 28V85H0Z" fill="#dba578"/>
      <path d="M44 82L87 53L116 49L166 31L173 85Z" fill="#b97d5e"/>
      <path d="M98 70V41L118 23L151 44V70Z" fill="#f5daab"/>
      <path d="M119 24L151 43V70H119Z" fill="#cc8053"/>
      <path d="M92 45L117 21H132L159 45H141L117 26L96 45Z" fill="#79453c"/>
      <path d="M128 47H138V57H128ZM105 48H114V66H105Z" fill="#fcf2bd"/>
      <path d="M25 83Q51 69 82 70Q103 68 116 65Q138 58 168 67V85Z" fill="#84604c"/>
      <path d="M76 67L85 38L93 67ZM144 71L154 31L164 71Z" fill="#626551"/>
    </svg>`,
    away: `<svg data-scene="away" viewBox="0 0 168 82" fill="none" aria-hidden="true">
      <circle cx="124" cy="27" r="17" fill="#ffe2a0"/>
      <path d="M65 23h27m-15-5h12m50 8h18" stroke="#d5f5ed" stroke-width="3" stroke-linecap="round"/>
      <path d="M0 78L72 32l23 13 14-7 18 8 26-15 20 7v45H0Z" fill="#84bfb8"/>
      <path d="M17 82Q84 32 132 49L168 40V82Z" fill="#48978d"/>
      <path d="M102 49Q137 54 115 60T106 83H65Q67 71 100 62T102 49Z" fill="#ffe1aa"/>
      <path d="M48 76l14-37 14 37Zm17-4 8-20 9 20Zm73-3 12-36 12 36Zm-17 12 14-31 14 31Z" fill="#205859"/>
      <path d="M98 80Q143 63 170 66V83H98Z" fill="#256862"/>
    </svg>`,
    movie: `<svg data-scene="movie" viewBox="0 0 168 82" fill="none" aria-hidden="true">
      <path d="M165 9L67 32V48L165 72Z" fill="#dcdaf5" opacity=".34"/>
      <path d="M81 11L151 15L146 64L76 60Z" fill="#fff" opacity=".24"/>
      <rect x="78" y="14" width="73" height="49" rx="7" fill="#465681"/>
      <rect x="82" y="18" width="65" height="41" rx="4" fill="#bfc6ee"/>
      <path d="M110 29Q110 27 112 28L127 37Q129 38 127 39L112 48Q110 49 110 47Z" fill="#545793"/>
      <path d="M99 67H130" stroke="#485780" stroke-width="3" stroke-linecap="round"/>
      <path d="M40 82Q43 69 63 69H72Q87 69 87 80Q87 71 100 71H116Q126 71 127 80Q128 67 139 67H164Q173 67 177 82Z" fill="#525985"/>
      <path d="M56 23V31M52 27H60M157 9V16M154 12H160" stroke="#fefbdf" stroke-width="1.7" stroke-linecap="round"/>
    </svg>`,
    night: `<svg data-scene="night" viewBox="0 0 168 82" fill="none" aria-hidden="true">
      <path d="M123 11A19 19 0 1 0 141 35A18 18 0 0 1 123 11" fill="#f3f3cc"/>
      <path d="M0 82L65 45L83 51L106 40L127 51L168 33V82Z" fill="#719eb0"/>
      <path d="M46 82L72 62L107 57L128 67L147 58L168 41V82Z" fill="#386583"/>
      <path d="M59 82L69 47L79 82ZM71 82L83 62L93 82ZM140 82L154 40L169 82Z" fill="#284967"/>
      <path d="M77 17V25M73 21H81M148 12V17M145 14H151M94 32V37M91 34H97" stroke="#e5f7fb" stroke-width="1.65" stroke-linecap="round"/>
      <g fill="#f5fdfb"><circle cx="54" cy="35" r="1.5"/><circle cx="99" cy="9" r="1.3"/><circle cx="142" cy="45" r="1.3"/></g>
    </svg>`,
  };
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
      const rawN=stepped(value,op==='more'?step:-step);
      const n=d==='humidifier'?Math.round(rawN):rawN;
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
      const on=isOn(e);
      if (e.domain==='media_player' && (attrs(e).supported_features==null || !supports(e,on?256:128) || ['playing','paused'].includes(e.state))) return '';
      return `<button class="ha-toggle" role="switch" data-command="${e.domain==='media_player'?(on?'media_off':'media_on'):'main'}" aria-checked="${on}" aria-label="${esc((on?'关闭':'开启')+name)}"${stop(e)}><i></i></button>`;
    }
    function level(e) {
      const {value:v,step,lo,hi}=limits(e);
      if (!number(v)) return '';
      const off=e.state==='off', h=e.domain==='humidifier';
      const down=stepped(v,-step), up=stepped(v,step);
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
        return `<button class="hc-reading hc-history" ${link} aria-label="${esc((sensor===pm?'PM2.5':name)+' '+readout(sensor)+'，查看趋势')}"${online()?'':' disabled'}>
          <span>${name} ${glyph('trend')}</span><b>${text}</b></button>`;
      };
      const presetText=modeText(a.preset_mode);
      const preset=detail && R.suggestions(e).has('preset_modes') && a.preset_mode && !off
        ? '<div class="hc-compact">当前预设 · '+esc(presetText)+'</div>':'';
      // Separate the unit from the large digits so a reading and its grade fit together.
      const air=pm?readout(pm):'';
      const parts=air.match(/^([+-]?\d+(?:\.\d+)?)\s*([μµu]g\/m[³3])$/i);
      const pmTitle='PM2.5'+(parts?' <span class="hc-air-unit">'+esc(parts[2])+'</span>':'');
      const pmValue='<span class="hc-air-value">'+esc(parts?parts[1]:air)+'</span>';
      let html=face+preset+`<div class="hc-temps">
        ${current?field('室内温度',esc(current),indoor):''}
        ${adjust?'<div class="hc-reading hc-target">'+(face?'':'<span>设定温度</span>')+'<div class="ha-adjust">'+adjust+'</div></div>':''}
        ${pm||grade?field(pmTitle,pmValue+(grade?'<small>'+esc(readout(grade))+'</small>':''),pm):''}
      </div>`;
      if (modesShown.length) html+=`<div class="hc-modes hc-symbols">${modesShown.map(m=>cmd(e,'mode:'+m,modeSymbol(m)+modes[m],false,e.state===m,modes[m])).join('')}</div>`;
      const pick=(k,title,ic)=>options(e,k).length?launch(k,`${glyph(ic)}${title}<b>${off?'—':esc(modeText(a[k])||'选择')}</b>${icons.next}`,title,off||busyNow):'';
      const opts=pick('fan_mode','风速','fan')+pick('swing_mode','摆风','swing');
      if (opts) html+=`<div class="hc-picks">${opts}</div>`;
      return html;
    }
    function vacuum(e) {
      const btns=(supports(e,8192)?cmd(e,'turn_on',e.state==='paused'?'继续':'清扫',e.state==='cleaning'):'')+
        (supports(e,4)?cmd(e,'pause','暂停',!['cleaning','returning'].includes(e.state)):'')+
        (supports(e,16)?cmd(e,'turn_off','回充',['docked','returning'].includes(e.state)):'');
      return btns?`<div class="hc-modes">${btns}</div>`:'';
    }
    const chooseLead=(cards,solo,scenes)=>window.tsHaModel.chooseLead(cards,solo,scenes,
      window.matchMedia?.('(orientation: portrait)').matches);
    function lightTools(e) {
      const a=attrs(e), controls=e.panel_controls||[], tools=lightLabels(e).slice(0,3);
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
      const combined=c.channels;
      const vacBat=d==='vacuum' && number(a.battery_level) && !allDown ? '电量 '+Math.round(a.battery_level)+'%' : '';
      const singleLabel=d==='switch' && !c.separate && label(e)!=='电源' && !c.name.includes(label(e)) ? label(e) : '';
      const summary=!online()?'离线缓存':c.members.some(x=>busy.has(x.entity_id))?'操作中…':statusHint(c)||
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
      const unknownLock=icon==='lock' && c.statusUnknown;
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
      const has=re=>hasRemote(c,re);
      if (e.domain==='media_player') {
        const play=!has(e.state==='playing'?/^(暂停|播放暂停|pause|play pause)$/i:/^(播放|播放暂停|play|play pause)$/i) && supports(e,e.state==='playing'?1:16384) && a.supported_features!=null
          ? cmd(e,'media_play_pause',e.state==='playing'?'暂停':'播放',off) : '';
        transport=fx.transport(e,play,has);
        if (supports(e,1024) && a.supported_features!=null) {
          if (!has(/^(音量[减-]|volume down)$/i)) keys.push(cmd(e,'volume_down','音量 −',off));
          if (!has(/^(音量[加+]|volume up)$/i)) keys.push(cmd(e,'volume_up','音量 +',off));
        }
        if (a.supported_features!=null && ['off','standby'].includes(e.state) && supports(e,128) && !has(/开机|power on/i)) keys.unshift(cmd(e,'media_on','开机'));
        if (a.supported_features!=null && !off && e.state!=='standby' && supports(e,256) && !has(/关机|power off/i))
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
      const note=!online()?'离线缓存':c.down?'设备离线，暂时无法控制':statusHint(c);
      const meta=[c.area,note].filter(Boolean).join(' · ');
      const roNote=['lock','alarm_control_panel','valve'].includes(e.domain) || (c.groupKind==='lock' && !c.controllable)
        ? '<p class="hc-kind-note">出于安全考虑，屏端仅支持查看状态</p>' : '';
      return (meta?'<p class="hc-note hc-place">'+esc(meta)+'</p>':'')+roNote+(content?`<div ${id}>${content}</div>`:'')+(!sub.includes(e)?fx.controls(e):'')+fields.join('');
    }
    let sections=new Map(), active='';
    const labelType=window.tsHaModel.typeOf;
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
      const needs=selected(needsAttention);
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
            const n=items.filter(isOn).length, issues=items.filter(needsAttention).length;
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
    return {art,pack,classify,browse,action:(e,k)=>k.startsWith('fx:')?fx.action(e,k):action(e,k),draw,chooseLead,filters,show,refresh,hide,
      local:fx.local,clearEdited:fx.clearEdited,op:fx.op,stopView:fx.stop,scope:()=>sheet?veil:null};
  };
})();
