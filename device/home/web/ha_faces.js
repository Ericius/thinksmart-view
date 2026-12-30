/* Faces of the smart home cards. One skeleton for every device: name, one big figure, one row of controls. */
(() => {
  'use strict';
  const R=window.tsHaRecipes;
  const {modes,modeText,number,attrs,tempUnit,setting,raw,label,cls,trends,warning,useful,readout,shortNumber,lightWord,airWord,ago,
    allowedModes,options,limits,supports,isRange,climateSensors,fanSpeeds,nextStep,statusHint,isOn}=window.tsHaModel;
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
  const paths = {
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
    garage:'M3 21V9l9-6 9 6v12M7 21v-9h10v9M7 15h10M7 18h10',
    floor:'M4 21V8l8-6 8 6v13h-5v-8H9v8z',
    shield:'M12 2 3 6v6q0 6 9 10 9-4 9-10V6ZM9.5 9a2.5 2.5 0 1 1 4 2l-1.5 1v1M12 16v.1',
    warn:'M12 3 2 21h20ZM12 9v5m0 3v.1',
    offline:'M3 3l18 18M9 5q7-1 13 4M2 9l3-2M5 13q2-2 5-2M16 11l3 2M8 17q4-3 8 0M12 21v-.1',
    dots:'M5 12h.2M12 12h.2M19 12h.2',
    swing:'M3 4h18v5H3zM7 12l-3 4M12 12v6M17 12l3 4M4 19q8 5 16 0',
    weather:'M8 19h9a4 4 0 0 0 .6-7.9A6 6 0 0 0 6.3 12.4 3.4 3.4 0 0 0 8 19ZM9 3v1.4M3.6 5.4l1 1M14.4 5.4l-1 1',
    remote:'M8 2h8v20H8zM12 6v.1M12 10v.1M10.5 14v.1M13.5 14v.1M12 18v.1',
    play:'M8 5l11 7-11 7z', pause:'M9 5v14M15 5v14', previous:'M19 5v14L9 12zM5 5v14', following:'M5 5v14l10-7zM19 5v14',
    quieter:'M3 9v6h4l5 4V5L7 9zM16 12h6', louder:'M3 9v6h4l5 4V5L7 9zM16 12h6M19 9v6',
    close:'M6 6l12 12M18 6L6 18', filter:'M4 6h16M7 12h10M10 18h4',
  };
  Object.assign(paths,{humidity:paths.water,purifier:paths.air,automation:paths['mdi:thermostat-auto']});
  const GATES=['door','garage','garage_door','gate'];
  const figures=/^[+-]?\d/;
  const isBattery=e=>cls(e)==='battery'||/电量|电池/.test(raw(e))&&attrs(e).unit_of_measurement==='%';
  const isAir=e=>cls(e)==='pm25'||/PM[ _]?2[._]?5/i.test(raw(e))&&!/等级|level|grade/i.test(raw(e));
  const dims=e=>number(attrs(e).brightness)||!!attrs(e).supported_color_modes?.some(m=>!['onoff','unknown'].includes(m));
  const titleOf=e=>isBattery(e)&&!e.device?.alias?(e.domain==='sensor'?'电量':'电池'):label(e).replace(/(.)状态$/,'$1');

  window.makeHaFaces=function({esc,line,icons,locked,online,slow,waiting}) {
    const glyph=k=>Object.hasOwn(paths,k)?line(paths[k]):Object.hasOwn(icons,k)?icons[k]:icons.sensor;
    const has=(e,k)=>!!e.panel_controls?.includes(k);
    const unit=e=>`data-unit="${esc(e.entity_id)}"`;
    const extras=(off,pressed,title)=>(off?' disabled':'')+(title?` aria-label="${esc(title)}"`:'')+(pressed==null?'':` aria-pressed="${pressed}"`);
    const cmd=(e,op,html,off=false,pressed=null,title='')=>`<button data-command="${esc(op)}"${extras(locked(e,op)||off,pressed,title)}>${html}</button>`;
    const fx=(e,key,html,value,off=false,pressed=null,title='')=>
      `<button data-fx="${key}"${value===undefined?'':` data-fv="${esc(JSON.stringify(value))}"`}${extras(locked(e)||off,pressed,title)}>${html}</button>`;
    const launch=(what,html,title,off=!online())=>`<button data-hc="${what}"${extras(off,null,title)}>${html}</button>`;
    // "26.4°C": large digits, small unit. A word stays in one piece.
    function split(text) {
      const m=String(text).replace(/℃/g,'°C').match(/^([+-]?\d+(?:\.\d+)?)\s*([^\d\s]\D{0,8})?$/);
      return m?esc(m[1])+(m[2]?`<i>${esc(m[2])}</i>`:''):esc(text);
    }
    // The width of a figure in ems of its own size: a long one gets smaller type, digits are never cut off.
    const ems=t=>[...t.replace(/&[^;]+;/g,'x')].reduce((w,c)=>w+(/[.,:;' ]/.test(c)?.3:/[°³²·-]/.test(c)?.4:/[\d–+a-zµμ]/.test(c)?.6:1),0);
    const width=html=>{const [n,u='']=html.replace(/<\/?output>|<\/i>/g,'').split('<i>');return +(ems(n)+(u?.15+ems(u)/2:0)).toFixed(2);};
    // A remark that is too long loses whole parts from its end, never half a word.
    const bits=text=>text.split(' · ').map((x,i)=>`<span>${i?' · ':''}${x}</span>`).join('');
    const figure=(html,note='',word=false,bad=false)=>`<div class="hc-big${word?' hc-word':''}${bad?' hc-alert':''}"${word?'':` style="--len:${width(html)}"`}><b>${html}</b>${note?`<small>${bits(note)}</small>`:''}</div>`;
    const join=list=>list.filter(Boolean).join(' · ');
    function toggle(e,name) {
      const on=isOn(e), player=e.domain==='media_player';
      if (setting(e)||!e.controllable||['button','cover','vacuum','script','scene'].includes(e.domain)||
        player&&(attrs(e).supported_features==null||!supports(e,on?256:128))) return '';
      const verb=e.domain==='automation'?['启用','停用']:['开启','关闭'];
      return `<button class="ha-toggle" role="switch" data-command="${player?(on?'media_off':'media_on'):'main'}" aria-checked="${on}"${
        extras(locked(e),null,verb[+on]+name)}><i></i></button>`;
    }
    function stepper(e,ops,html,note,what) {
      const key=(op,icon,verb)=>cmd(e,op,icon,!nextStep(e,op),null,verb+what);
      return `<div class="hc-step">${key(ops[0],icons.minus,'降低')}${figure(html,note)}${key(ops[1],icons.add,'提高')}</div>`;
    }
    function modeSymbol(m) {
      const icon=R.getHvacModeIcon(m);
      return icon==='mdi:fan'?icons.fan:glyph(icon==='mdi:water-percent'?'water':icon==='mdi:fire'?'water_heater':icon);
    }
    function modeKeys(e) {
      const list=[...new Set(allowedModes(e))];
      return list.length?`<div class="hc-modes hc-symbols">${list.map(m=>
        cmd(e,'mode:'+m,modeSymbol(m)+`<span>${modes[m]}</span>`,false,e.state===m,modes[m])).join('')}</div>`:'';
    }
    // A short list of the device's own modes fits on the card, a longer one waits in the details.
    function ownModes(e,key,list,now) {
      const items=(Array.isArray(attrs(e)[list])?attrs(e)[list]:[]).filter(x=>typeof x==='string');
      const short=m=>({high:'高',medium:'中',middle:'中',mid:'中',low:'低'})[m.toLowerCase()]||modeText(m);
      return has(e,key)&&items.length>1&&items.length<5?`<div class="hc-modes">${items.map(m=>
        fx(e,key,esc(short(m)),m,e.state==='off'&&key!=='heater_mode',m===now)).join('')}</div>`:'';
    }
    function picks(e) {
      const off=e.state==='off', key=(k,title,icon)=>options(e,k).length?
        launch(k,`${glyph(icon)}<span>${title}</span><b>${off?'—':esc(modeText(attrs(e)[k])||'选择')}</b>`,title,!online()||off||locked(e)):'';
      const html=key('fan_mode','风速','fan')+key('swing_mode','摆风','swing');
      return html?`<div class="hc-picks">${html}</div>`:'';
    }
    function climate(c,e) {
      const a=attrs(e), off=e.state==='off', u=tempUnit(e), {indoor,pm}=climateSensors(c);
      const room=number(a.current_temperature)?shortNumber(a.current_temperature,u)+u:indoor&&!indoor.unavailable?readout(indoor):'';
      const air=pm&&!pm.unavailable&&number(pm.state)?`PM2.5 ${shortNumber(pm.state)} ${airWord(+pm.state)}`:'';
      const notes=esc(join([room&&'室内 '+room,air]));
      const face=!off&&isRange(e)?figure(`${esc(a.target_temp_low)}–${esc(a.target_temp_high)}<i>${u}</i>`,notes):
        !off&&e.state!=='fan_only'&&number(a.temperature)?stepper(e,['cooler','warmer'],split(a.temperature+u),notes,'温度'):
        room?figure(split(room),esc(join(['室内温度',air]))):figure(esc(readout(e)),esc(air),true);
      return {face,ctl:modeKeys(e)+picks(e)};
    }
    // The colour that the lamp gives now, as a word and for the bar.
    function beam(a) {
      const rgb=a.rgb_color, k=+a.color_temp_kelvin;
      if (['rgb','rgbw','rgbww','hs','xy'].includes(a.color_mode)&&Array.isArray(rgb)&&rgb.length>2)
        return ['彩色',`rgb(${rgb.slice(0,3).map(v=>Math.max(0,Math.min(255,Math.round(+v||0)))).join(',')})`];
      return k>0?[lightWord(k),`var(--hc-${k<3500?'warm':k<5000?'day':'cool'})`]:['',''];
    }
    function light(c,e) {
      const a=attrs(e), on=isOn(e), last=R.getBrightness(e), pct=on?last:0, [word,tint]=on?beam(a):['',''];
      const effect=on&&a.effect&&!/^(none|off)$/i.test(a.effect)?String(a.effect):'';
      const face=on&&pct?figure(`<output>${pct}<i>%</i></output>`,join([word&&`<em style="--dot:${tint}"></em>${word}`,esc(effect)])):
        figure(on?'已开启':'已关闭',last&&!on&&!waiting(e.entity_id)?`上次亮度 ${last}%`:'',true);
      return {face,said:on&&pct?'':on?'已开启':'已关闭',ctl:`<div class="hc-dim" style="--level:${pct||0}%${tint?';--beam:'+tint:''}"><input type="range" min="1" max="100"
        value="${pct||last||50}" aria-label="${esc(c.name)}亮度"${on?'':' data-any'}${locked(e,'brightness')?' disabled':''}>${on?'':'<span>滑动开灯</span>'}</div>`};
    }
    function cover(e) {
      const a=attrs(e), pos=number(a.current_position)?R.getPosition(e):null, moving=['opening','closing'].includes(e.state);
      const word=readout(e), part=pos??(e.state==='closed'?0:100), between=pos>0&&pos<100;
      const tilt=number(a.current_tilt_position)?`叶片 ${R.getTiltPosition(e)}%`:'';
      const face=`<div class="hc-cover"><span class="hc-window${GATES.includes(a.device_class)?' gate':''}" style="--open:${part}%" aria-hidden="true"><i></i><i></i></span>${
        between?figure(`${pos}<i>%</i>`,esc(join([word,tilt]))):figure(esc(word),tilt,true)}</div>`;
      const ctl=[1,2,8].some(bit=>supports(e,bit))?`<div class="hc-modes">${
        cmd(e,'open','打开',!supports(e,1)||e.state==='opening'||pos===100&&!moving)}${
        cmd(e,'stop','停止',!supports(e,8))}${
        cmd(e,'shut','关闭',!supports(e,2)||e.state==='closing'||pos===0&&!moving)}</div>`:
        `<div class="hc-modes">${launch('details',has(e,'cover_position')?'调整开合度':'调整叶片角度','调整开合')}</div>`;
      return {face,ctl,said:word};
    }
    function speedKeys(e) {
      const a=attrs(e), on=isOn(e), speeds=fanSpeeds(e), words=speeds.length===2?'低高':'低中高';
      const near=on&&a.percentage>0&&speeds.length?speeds.reduce((l,r)=>Math.abs(l-a.percentage)<=Math.abs(r-a.percentage)?l:r):null;
      return {word:near?words[speeds.indexOf(near)]+'速':'',html:speeds.length?`<div class="hc-modes">${speeds.map((pct,i)=>
        cmd(e,'fan-'+pct,words[i],!on,near===pct,words[i]+'速')).join('')}</div>`:''};
    }
    function fan(c,e) {
      const a=attrs(e), on=isOn(e), pm=c.members.find(x=>isAir(x)&&!x.unavailable&&number(x.state)), keys=speedKeys(e);
      const word=!on?'已关闭':a.preset_mode?String(modeText(a.preset_mode)):keys.word||(number(a.percentage)?R.getPercentage(e)+'%':'已开启');
      const swing=on&&a.oscillating===true?'摇头中':'';
      return {ctl:keys.html||ownModes(e,'fan_preset','preset_modes',a.preset_mode),said:pm?'':word,
        face:pm?figure(split(readout(pm)),esc(join(['PM2.5 '+airWord(+pm.state),on&&word]))):figure(esc(word),swing,true)};
    }
    function tank(e) {
      const a=attrs(e), humid=e.domain==='humidifier', u=humid?'%':tempUnit(e), {value}=limits(e);
      const now=humid?a.current_humidity:a.current_temperature, note=number(now)?`${humid?'当前':'水温'} ${shortNumber(now,u)}${u}`:'';
      const word=readout(e), off=e.state==='off';
      return {said:off?word:'',face:off||!number(value)?figure(esc(word),note,true):
        stepper(e,['less','more'],split(value+u),note,humid?'湿度':'水温'),
        ctl:humid?ownModes(e,'humidifier_mode','available_modes',a.mode):ownModes(e,'heater_mode','operation_list',a.operation_mode??e.state)};
    }
    function vacuumKeys(e) {
      const html=(supports(e,8192)?cmd(e,'turn_on',e.state==='paused'?'继续':'清扫',e.state==='cleaning'):'')+
        (supports(e,4)?cmd(e,'pause','暂停',!['cleaning','returning'].includes(e.state)):'')+
        (supports(e,16)?cmd(e,'turn_off','回充',['docked','returning'].includes(e.state)):'');
      return html?`<div class="hc-modes">${html}</div>`:'';
    }
    function vacuum(e) {
      const a=attrs(e), word=readout(e);
      return {said:word,ctl:vacuumKeys(e),face:figure(esc(word),
        esc(join([number(a.battery_level)&&`电量 ${Math.round(a.battery_level)}%`,a.fan_speed&&'吸力 '+modeText(a.fan_speed)])),true,e.state==='error')};
    }
    function media(c,e) {
      const a=attrs(e), player=e.domain==='media_player', live=['playing','paused','buffering'].includes(e.state);
      const title=live&&a.media_title, word=player?readout(e):'';
      const play=player&&live&&a.supported_features!=null&&supports(e,e.state==='playing'?1:16384)?
        cmd(e,'media_play_pause',glyph(e.state==='playing'?'pause':'play'),false,null,e.state==='playing'?'暂停':'播放'):'';
      const jump=(key,icon,name)=>play&&has(e,key)?fx(e,key,glyph(icon),undefined,false,null,name):'';
      return {said:title?'':word,face:word?figure(esc(title||word),esc(title?a.media_artist||'':live||e.state==='idle'?a.source||'':''),true):'',
        ctl:`<div class="hc-modes">${jump('media_previous','previous','上一首')}${play}${jump('media_next','following','下一首')}${
          launch('details',glyph('remote')+'<span>遥控器</span>',c.name+'遥控器')}</div>`};
    }
    const readings=c=>c.members.filter(x=>!x.controllable&&(!x.missing||x.domain.endsWith('sensor'))).sort((x,y)=>useful(x)-useful(y));
    const brief=x=>`<span${warning(x)?' class="hc-bad"':''}>${esc(titleOf(x)+' '+readout(x))}</span>`;
    function metric(e) {
      const title=titleOf(e), text=readout(e), body=`<span>${esc(title)}</span><b>${split(text)}</b>`;
      const look='hc-metric'+(warning(e)?' hc-alert':'')+(figures.test(text)?'':' hc-word');
      return trends(e)?`<button class="${look}" data-hc="trend" data-sensor="${esc(e.entity_id)}"${
        extras(!online(),null,`${title} ${text}，查看趋势`)}>${body}</button>`:`<div class="${look}">${body}</div>`;
    }
    function metrics(all) {
      const list=all.slice(0,2), len=Math.max(1,...list.map(readout).filter(t=>figures.test(t)).map(t=>width(split(t))));
      return `<div class="hc-metrics${len>3.2?' hc-long':''}" style="--n:${list.length};--len:${len}">${list.map(metric).join('')}</div>`;
    }
    // A sensor: one word with its time, or up to two numbers. The battery is a remark.
    function status(c,e) {
      const known=readings(c).filter(x=>!(c.statusUnknown&&x.unavailable)), list=known.filter(x=>!isBattery(x)), cells=known.filter(isBattery);
      if (c.statusUnknown) return {face:figure('状态未知',[...list,...cells].slice(0,2).map(brief).join(' · '),true),said:'门锁状态未知'};
      if (e.domain==='weather'&&number(attrs(e).temperature)) return {face:figure(split(attrs(e).temperature+tempUnit(e)),
        esc(join([readout(e),number(attrs(e).humidity)&&`湿度 ${Math.round(attrs(e).humidity)}%`])))};
      const others=lead=>[...list,...cells].filter(x=>x!==lead).slice(0,2).map(brief);
      if (e.unavailable&&e.controllable) return {face:figure(esc(readout(e)),others().join(' · '),true),said:readout(e)};
      const own=['sensor','binary_sensor'].includes(e.domain), first=own&&useful(list[0]||known[0]||e)>4?known[0]:list[0];
      const lead=list.find(x=>!x.unavailable)||first||(own?cells[0]:null);
      if (!lead) return {face:figure(esc(readout(e)),esc(ago(e.since)),true),said:readout(e)};
      const word=readout(lead);
      if (!figures.test(word)) return {said:word,face:figure(esc(word),
        [esc(ago(lead.since)),...others(lead)].filter(Boolean).join(' · '),true,!!warning(lead))};
      const shown=[...list,...cells].filter(x=>figures.test(readout(x))).slice(0,2);
      return {face:metrics(shown),ctl:[...list,...cells].filter(x=>!shown.includes(x)).slice(0,2).map(brief).join(' · ').replace(/^(.+)$/s,(_,x)=>`<p class="hc-remark">${bits(x)}</p>`)};
    }
    // Several switches in one device: each has its own key on the card.
    function channels(c) {
      const list=c.channels, power=['light','switch'].includes(c.domain), extra=readings(c).filter(x=>!isBattery(x)&&!x.unavailable);
      const key=x=>power?`<button class="hc-chan" ${unit(x)} data-command="main" role="switch" aria-checked="${isOn(x)}" aria-busy="${waiting(x.entity_id)}"${
        extras(locked(x),null,(isOn(x)?'关闭':'开启')+label(x))}><i></i><span>${esc(label(x))}</span></button>`:
        launch('details',`<span>${esc(label(x))}</span><b>${esc(readout(x))}</b>`,label(x));
      const room=extra.length?2:4, all=list.length>room;
      const keys=`<div class="hc-chans">${list.slice(0,all?room-1:room).map(key).join('')}${
        all?launch('details',`<span>全部 ${list.length} 路</span>`,'全部分路'):''}</div>`;
      return extra.length?{face:metrics(extra),ctl:keys}:{ctl:keys};
    }
    // Nothing to read, only to press: the lower half of the card is the key.
    function tile(e) {
      const once=['button','script'].includes(e.domain), word=once?(e.domain==='button'?'按一下':'运行'):readout(e);
      return {said:word,solid:true,ctl:`<button class="hc-tile ha-power" data-command="main"${once?'':` role="switch" aria-checked="${isOn(e)}"`}${
        extras(locked(e),null,once?word:(isOn(e)?'关闭':'开启')+'，现在'+word)}><i>${glyph(once?'play':'switch')}</i><span>${esc(word)}</span></button>`};
    }
    function face(c) {
      const e=c.primary, d=e.domain;
      if (c.down||c.resting) return {face:figure('设备离线',c.resting?'电视关机后也会离线':'请检查设备的电源和网络',true),said:'设备离线',solid:true};
      if (c.separate) return {...channels(c),solid:true};
      if (e.unavailable&&d!=='button') return {...status(c,e),solid:true};
      if (c.groupKind==='media') return media(c,e);
      if (d==='climate') return climate(c,e);
      if (d==='light') return dims(e)?light(c,e):tile(e);
      if (d==='cover') return cover(e);
      if (d==='fan') return fan(c,e);
      if (d==='water_heater'||d==='humidifier') return tank(e);
      if (d==='vacuum') return vacuum(e);
      if (d==='camera') return {ctl:`<button class="hc-tile" data-hc="camera"${extras(!online()||e.state==='off')}><i>${glyph('camera')}</i><span>看实时画面</span></button>`};
      if (setting(e)) return {face:figure(split(readout(e)),'',!figures.test(readout(e))),said:readout(e),
        ctl:`<div class="hc-modes">${launch('details','调整','调整'+c.name)}</div>`};
      if (!e.controllable) return status(c,e);
      const list=readings(c).filter(x=>!isBattery(x)&&!x.unavailable);
      return list.length?{face:metrics(list)}:tile(e);
    }
    const markOf=c=>c.alert?'warn':c.down?'offline':c.groupKind==='lock'&&c.statusUnknown?'shield':
      c.domain==='cover'&&GATES.includes(cls(c.primary))?'garage':c.groupKind;
    function draw(c) {
      const e=c.primary, d=e.domain, gone=!online()||c.down, {face:big='',ctl='',said='',solid=false}=face(c);
      const own=d==='switch'&&!c.separate&&label(e)!=='电源'&&!c.name.includes(label(e))?label(e):'';
      const state=c.separate?(c.channels.length>1&&['light','switch'].includes(d)?`${c.channels.filter(isOn).length} / ${c.channels.length} 路开着`:''):
        e.controllable&&!c.down&&!['button','script'].includes(d)&&!setting(e)?readout(e):'';
      const hint=statusHint(c), told=hint&&hint!==said, place=c.area.split(' · ').pop(), area=place&&place.length<13&&!c.name.includes(place)?place:'';
      const late=c.members.some(x=>slow(x.entity_id)), key=solid||e.unavailable?'':toggle(e,c.name);
      const sub=join([late?'操作中…':told?`<span${c.alert?' class="hc-bad"':''}>${esc(hint)}</span>`:
        esc(join([own,state===said?'':state])),esc(area)]);
      const mark=markOf(c);
      // A long name takes two lines instead of ending in dots.
      const width=[...c.name].reduce((n,x)=>n+(x<'\u0100'?.55:1),key?0:-3.5), long=late||told||width<=6?'':` data-long="${width>7.5?2:1}"`;
      const active=d==='lock'&&e.state==='unlocked'||d==='valve'&&e.state==='open'||!c.controllable&&c.members.some(x=>
        x.domain==='binary_sensor'&&x.state==='on'&&['opening','motion','occupancy','presence','lock'].includes(cls(x)));
      const off=c.controllable&&!isOn(c)&&!gone&&!['scene','button','script'].includes(d)&&!setting(e)&&
        !(d==='media_player'&&['paused','idle','standby'].includes(e.state));
      const washing=c.groupKind==='laundry'&&c.members.some(x=>cls(x)==='duration'&&+x.state>0);
      const look=['ha-unit hc',(isOn(c)||washing)&&!gone&&'is-on',off&&'is-off',active&&'hc-active',gone&&'muted',c.alert&&'hc-warning'].filter(Boolean).join(' ');
      return `<article class="${look}" ${unit(e)} data-kind="${esc(c.groupKind)}"${d==='climate'?` data-hvac="${esc(e.state)}"`:''} aria-busy="${
        c.members.some(x=>waiting(x.entity_id))}"><div class="hc-head"><button class="hc-name" data-hc="details"${
        extras(!online(),null,c.name+(c.groupKind==='media'?' · 遥控器':' · 更多功能'))}><span class="hc-ico">${glyph(mark)}</span><span class="hc-title"${long}><strong>${
        esc(c.name)}</strong>${sub?`<small>${sub}</small>`:''}</span>${icons.next}</button>${key}</div>${
        big?`<div class="hc-face">${big}</div>`:''}${ctl}</article>`;
    }
    return {art,glyph,unit,cmd,split,toggle,modeKeys,cover,speedKeys,tank,vacuumKeys,titleOf,markOf,draw};
  };

  // One finger, one value. Nothing leaves while the finger is down, and a swipe up or down
  // that happened to begin on a slider changes nothing.
  window.tsHaScrub=function(root,{paint,commit,cancel=()=>{}}) {
    const range=el=>el?.type==='range'&&!el.disabled;
    let drag=null;
    function finish(el,keep) {
      const moved=el.isConnected&&(el.value!==el.defaultValue||el.dataset.any!=null);
      if (moved&&keep) {
        el.defaultValue=el.value;                       // a late "change" for the same touch is not a second wish
        delete el.dataset.any;
        commit(el);
        return;
      }
      if (moved) {el.value=el.defaultValue;paint(el);}
      cancel(el);
    }
    root.addEventListener('pointerdown',ev=>{
      if (ev.isPrimary&&range(ev.target)) drag={el:ev.target,id:ev.pointerId,x:ev.clientX,y:ev.clientY,dx:0,dy:0};
    },true);
    window.addEventListener('pointermove',ev=>{
      if (drag?.id!==ev.pointerId) return;
      drag.dx=Math.max(drag.dx,Math.abs(ev.clientX-drag.x));
      drag.dy=Math.max(drag.dy,Math.abs(ev.clientY-drag.y));
    },true);
    root.addEventListener('input',ev=>{if (range(ev.target)) paint(ev.target);});
    root.addEventListener('change',ev=>{if (range(ev.target)&&!drag) finish(ev.target,true);});
    // Touch WebKit may send no "change" at all, so the end of the touch counts.
    const end=ev=>{
      const d=drag;
      if (!d||ev.pointerId!==d.id) return;
      setTimeout(()=>{
        if (drag!==d) return;
        drag=null;
        finish(d.el,ev.type==='pointerup'&&!(d.dy>28&&d.dy>1.4*d.dx));
      },0);
    };
    window.addEventListener('pointerup',end,true);
    window.addEventListener('pointercancel',end,true);
    window.addEventListener('blur',()=>{const d=drag;drag=null;if (d) finish(d.el,false);});
    return {active:()=>drag?.el||null,drop:()=>{drag=null;}};
  };
})();
