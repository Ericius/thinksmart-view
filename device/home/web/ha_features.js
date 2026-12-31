/* Optional, capability-driven controls for one selected entity. A harmless slider acts when the finger
   leaves it. A value that may start something else keeps its own button. */
(() => {
  'use strict';
  const numeric=n=>n!=='' && n!=null && Number.isFinite(Number(n));
  const tidy=n=>String(+Number(n).toFixed(6));
  const labels={
    off:'关闭',on:'开启',none:'无',auto:'自动',eco:'节能',boost:'强劲',normal:'标准',standard:'标准',
    balanced:'均衡',strong:'强力',gentle:'轻柔',mop:'拖地',custom:'自定义',away:'离家',
    comfort:'舒适',home:'在家',sleep:'睡眠',quiet:'静音',silent:'静音',turbo:'强劲',natural:'自然风',nature:'自然风',
    breeze:'微风',diffuse:'柔风',smart:'智能',favorite:'最爱',low:'低',medium:'中',middle:'中',mid:'中',high:'高',max:'强力',
    heat:'加热',electric:'电加热',gas:'燃气',heat_pump:'热泵',high_demand:'强力',performance:'高效',
    idle:'待机',standby:'待机',unknown:'未知',unavailable:'离线',
    forward:'正转',reverse:'反转',one:'单曲',all:'列表',
    left:'向左',right:'向右',center:'居中',horizontal:'左右',vertical:'上下',both:'双向',
  };
  const names={
    light_effect:['灯效','effect_list','effect'],climate_preset:['温控预设','preset_modes','preset_mode'],
    climate_swing_h:['左右摆风','swing_horizontal_modes','swing_horizontal_mode'],
    fan_direction:['旋转方向',['forward','reverse'],'direction'],fan_preset:['风扇模式','preset_modes','preset_mode'],
    media_source:['输入源','source_list','source'],media_sound:['声音模式','sound_mode_list','sound_mode'],
    media_repeat:['循环播放',['off','one','all'],'repeat'],vacuum_power:['清扫吸力','fan_speed_list','fan_speed'],
    heater_mode:['加热模式','operation_list','operation_mode'],humidifier_mode:['运行模式','available_modes','mode'],
    select_value:['选择','options'],input_select_value:['选择','options']
  };
  function seconds(v) {
    const n=Math.max(0,Math.floor(Number(v)||0)),two=x=>String(x).padStart(2,'0');
    return (n>=3600?Math.floor(n/3600)+':':'')+two(Math.floor(n/60)%60)+':'+two(n%60);
  }
  function hsv(h,s) {
    const k=n=>(n+h/60)%6;
    return [5,3,1].map(n=>Math.round(255*(1-s/100*Math.max(0,Math.min(k(n),4-k(n),1)))));
  }
  function hue(rgb) {
    const [r,g,b]=rgb,hi=Math.max(...rgb),lo=Math.min(...rgb),delta=hi-lo;
    if (!delta) return [0,0];
    const n=hi===r?(g-b)/delta:hi===g?(b-r)/delta+2:(r-g)/delta+4;
    return [Math.round((n*60+360)%360),Math.round(delta/hi*100)];
  }
  const format=(val,u)=>u==='time'?seconds(val):tidy(val)+u;
  const isValue=d=>['number','input_number','select','input_select'].includes(d);
  const unitOf=e=>e.attributes?.temperature_unit==='°F'?'°F':'°C';
  // Brightness, volume, a curtain: easy to see and to undo. Doors and gates are never moved by a slider alone.
  const LIVE=new Set(['brightness','light_kelvin','light_rgb','media_volume','media_seek','fan_pct','climate_humidity','cover_position','cover_tilt']);
  const live=(e,key)=>LIVE.has(key)&&!(e.domain==='cover'&&['door','garage','garage_door','gate'].includes(e.attributes?.device_class));
  window.makeHaFeatures=function({esc,body,locked,label,unit,ask,refresh}) {
    const has=(e,k)=>e.panel_controls?.includes(k);
    const disabled=(e,k)=>locked(e,k)||(e.state==='off'&&k!=='heater_mode'&&/^(climate|media|fan|water_heater|humidifier)/.test(e.domain))?' disabled':'';
    function button(e,key,text,value,pressed=null) {
      return `<button data-fx="${esc(key)}"${value===undefined?'':' data-fv="'+esc(JSON.stringify(value))+'"'}${pressed==null?'':' aria-pressed="'+pressed+'"'}${disabled(e,key)}>${esc(text)}</button>`;
    }
    function row(title,html) {
      return `<section class="hf-set"><div class="hf-label">${esc(title)}</div>${html}</section>`;
    }
    function choice(e,key,a) {
      const [title,list,current]=names[key], choices=Array.isArray(list)?list:a[list]||[];
      const heading=(key==='select_value'||key==='input_select_value')?(label(e)||title):title;
      const selected=current?a[current]:e.state;
      const trans=x=>key==='media_source'?x:
        Object.hasOwn(labels,String(x).toLowerCase())?labels[String(x).toLowerCase()]:x;
      if (!choices.length) return '';
      const grid=`<div class="hf-options">${choices.map(v=>button(e,key,trans(v),v,v===selected)).join('')}</div>`;
      return choices.length>6?fold(key,heading,trans(selected)||'选取',grid):row(heading,grid);
    }
    const fold=(key,name,now,html)=>`<details class="hf-fold" data-fold="${esc(key)}"><summary><span>${esc(name)}</span><b>${esc(now)}</b></summary>${html}</details>`;
    function track(e,key,name,min,max,step,value,suffix='',style='',missing=!numeric(value),btnStep=null) {
      if (![min,max,step].every(numeric)||+min>=+max||+step<=0) return '';
      const mid=+min===1&&+max===100&&+step===1?50:(+min+Math.round(((+min+Number(max))/2-+min)/+step)*+step);
      const v=Math.min(+max,Math.max(+min,numeric(value)?+value:mid));
      const off=disabled(e,key);
      const bs=btnStep&&btnStep>+step?` data-bstep="${+btnStep}"`:'';
      return `<div class="hf-track ${style}">
        <div class="hf-label">${esc(name)}<output>${esc(format(v,suffix))}</output></div>
        <div class="hf-line"><button data-incr="-1" aria-label="减少${esc(name)}"${off}>−</button>
        <input type="range" aria-label="${esc(name)}" min="${+min}" max="${+max}" step="${+step}" value="${v}" data-was="${v}"${bs}
          data-suffix="${esc(suffix)}"${missing?' data-pending="1"':''} style="--hf-level:${100*(v-min)/(max-min)}%"${off}>
        <button data-incr="1" aria-label="增加${esc(name)}"${off}>＋</button></div></div>`;
    }
    function apply(e,key,inner,name='应用') {
      if (!inner) return '';
      return live(e,key)?`<section class="hf-set hf-range" data-editor="${key}" data-live><div>${inner}</div></section>`:
        `<section class="hf-set hf-range" data-editor="${key}"><div>${inner}</div>${button(e,key,name)}</section>`;
    }
    function color(e,a) {
      const [measured,s]=hue(a.rgb_color||[255,0,0]), h=!s&&hues.has(e.entity_id)?hues.get(e.entity_id):measured;
      const colors=[[255,74,59],[255,146,32],[255,226,60],[67,211,96],[28,210,218],[35,117,255],[148,74,255],[255,67,153]];
      const cur=Array.isArray(a.rgb_color)&&a.rgb_color.length>=3?a.rgb_color:null;
      const swatches=colors.map((v,i)=>{
        const active=cur && Math.abs(cur[0]-v[0])<=18 && Math.abs(cur[1]-v[1])<=18 && Math.abs(cur[2]-v[2])<=18;
        return `<button aria-label="${['红','橙','黄','绿','青','蓝','紫','粉'][i]}色" data-fx="light_rgb"
        data-fv="${JSON.stringify(v)}"${active?' aria-pressed="true"':''} style="--sw:rgb(${v.join(',')})"${disabled(e,'light_rgb')}></button>`;
      }).join('');
      const cm=String(a.color_mode||'');
      const modeHint=e.state==='on'?(cm==='color_temp'?' · 当前色温模式':['rgb','rgbw','rgbww','hs','xy'].includes(cm)?' · 当前彩色模式':''):'';
      return row('快捷颜色'+modeHint,`<div class="hf-colors">${swatches}</div>`)+apply(e,'light_rgb',
        track(e,'light_rgb','色相',0,359,1,h,'°','hf-hue',!a.rgb_color,15)+track(e,'light_rgb','饱和度',0,100,1,s,'%','hf-sat',!a.rgb_color,5),'调色');
    }
    function transport(e,play,existing,glyph) {
      const jump=(key,icon,name)=>has(e,key)&&!existing(new RegExp(name.slice(0,2)+'[曲首]'))?
        `<button data-fx="${key}" aria-label="${name}"${disabled(e,key)}>${glyph(icon)}</button>`:'';
      const prev=jump('media_previous','previous','上一首'), next=jump('media_next','following','下一首');
      return prev||play||next?`<div class="hf-transport">${prev}${play}${next}</div>`:'';
    }
    function controls(e) {
      const a=e.attributes||{},d=e.domain;
      let out='';
      const bar=(key,...args)=>{if(has(e,key)) out+=apply(e,key,track(e,key,...args));};
      // On or off: one line with the same switch as on the card.
      const flip=(key,title,on)=>{if(has(e,key)) out+=`<div class="hc-field"><span>${title}</span><button class="ha-toggle" role="switch" aria-checked="${
        on===true}" aria-label="${title}" data-fx="${key}" data-fv="${on!==true}"${disabled(e,key)}><i></i></button></div>`;};
      if (d==='light') {
        if (numeric(a.brightness)||window.tsHaRecipes.suggestions(e).has('brightnessTile')) {
          const hasCur=numeric(a.brightness)&&(e.state==='on'||+a.brightness>0);
          out+=apply(e,'brightness',track(e,'brightness','亮度',1,100,1,hasCur?Math.min(100,window.tsHaRecipes.getBrightness(e)):null,'%','',!hasCur,5));
        }
        const klo=numeric(a.min_color_temp_kelvin)?Math.ceil(+a.min_color_temp_kelvin):a.min_color_temp_kelvin;
        const khi=numeric(a.max_color_temp_kelvin)?Math.floor(+a.max_color_temp_kelvin):a.max_color_temp_kelvin;
        bar('light_kelvin','色温',klo,khi,1,a.color_temp_kelvin,' K','hf-white',undefined,250);
        if (has(e,'light_rgb')) out+=color(e,a);
        if (e.state==='off' && (out || has(e,'light_effect')))
          out='<p class="hf-hint">灯已关闭，滑动或选一种颜色会开灯</p>'+out;
      }
      if (has(e,'cover_position')) {
        const goal=e.wants?.cover_position??a.current_position, pos=numeric(goal)?Math.round(+goal):null;
        const off=disabled(e,'cover_position');
        const presets=[[0,'全关'],[25,'25%'],[50,'50%'],[75,'75%'],[100,'全开']].map(([v,t])=>
          `<button data-fx-preset="cover_position" data-fv="${v}"${pos===v?' aria-pressed="true"':''}${off}>${t}</button>`).join('');
        out+=row('快捷开合',`<div class="hf-presets">${presets}</div>`);
        out+=apply(e,'cover_position',track(e,'cover_position','开合度',0,100,1,goal,'%','',undefined,5));
      }
      bar('cover_tilt','叶片角度',0,100,1,e.wants?.cover_tilt??a.current_tilt_position,'%','',undefined,5);
      if (has(e,'climate_range')) {
        const f=unitOf(e)==='°F',lo=Math.max(f?41:5,a.min_temp??(f?61:16)),hi=Math.min(f?100:38,a.max_temp??(f?90:32));
        const t=(n,v)=>track(e,'climate_range',n,lo,hi,a.target_temp_step||1,v,unitOf(e));
        out+=apply(e,'climate_range',t('温度下限',a.target_temp_low)+t('温度上限',a.target_temp_high),'设定');
      }
      const hlo=numeric(a.min_humidity)?Math.max(0,Math.ceil(+a.min_humidity)):30, hhi=numeric(a.max_humidity)?Math.min(100,Math.floor(+a.max_humidity)):99;
      bar('climate_humidity','目标湿度',hlo,hhi,1,a.humidity,'%','',undefined,5);
      if (d==='fan' && ((a.supported_features!=null && (a.supported_features&1)) || (a.supported_features==null && numeric(a.percentage))) && numeric(a.percentage_step) && +a.percentage_step>0 && +a.percentage_step<=25) {
        const fstep=Math.max(1,Math.round(+a.percentage_step));
        const exact=100%fstep===0;
        const fmin=exact?fstep:1, stepVal=exact?fstep:1;
        out+=apply(e,'fan_pct',track(e,'fan_pct','精细风速',fmin,100,stepVal,a.percentage,'%','',!numeric(a.percentage),Math.max(fstep,10)));
      }
      flip('fan_oscillate','摇头',a.oscillating);
      let now=numeric(a.media_position)?+a.media_position:0;
      const stamp=Date.parse(a.media_position_updated_at);
      if (numeric(a.media_position)&&e.state==='playing'&&Number.isFinite(stamp)) now+=Math.max(0,Date.now()-stamp)/1000;
      bar('media_seek','进度 / '+seconds(a.media_duration),0,Math.floor(a.media_duration),1,Math.floor(now),'time','',!numeric(a.media_position),15);
      bar('media_volume','音量',0,100,1,Math.round(100*(a.volume_level||0)),'%','',!numeric(a.volume_level),5);
      flip('media_mute','静音',a.is_volume_muted);
      flip('media_shuffle','随机播放',a.shuffle);
      if (isValue(d)) bar(d+'_value',label(e),a.min,a.max,a.step??1,e.state,a.unit_of_measurement||'');
      for (const key of Object.keys(names)) if (has(e,key)) out+=choice(e,key,a);
      if (has(e,'vacuum_area')) out+=inspect('areas','指定清扫房间',e.unavailable);
      if (d==='camera') out+=inspect('camera','播放视频',e.state==='unavailable'||e.state==='off');
      return out?`<div class="hf-controls" ${unit(e)}>${out}</div>`:'';
    }
    function inspect(kind,name,off) {
      return `<button class="hf-inspect" data-view="${kind}"${off?' disabled':''}>${esc(name)}<span>›</span></button>`;
    }
    function values(box) {
      return [...box.querySelectorAll('input')].map(x=>Number(x.value));
    }
    function op(b,e) {
      const key=b.dataset.fx || b.dataset.fxPreset;
      if (!key || (key!=='brightness'&&key!=='fan_pct'&&!has(e,key))) return '';
      const box=b.closest('.hf-range');
      const value=b.dataset.fv!=null?JSON.parse(b.dataset.fv):box?valueOf(box,key):undefined;
      return key==='climate_range'&&value[0]>=value[1]?'':'fx:'+JSON.stringify([key,value]);
    }
    function valueOf(box,key) {
      const all=values(box);
      return key==='light_rgb'?hsv(...all):key==='climate_range'?all:key==='media_volume'?all[0]/100:all[0];
    }
    function action(e,str) {
      const [action,option]=JSON.parse(str.slice(3));
      if (action==='brightness' && e.domain==='light') return {action:'set_brightness',brightness_pct:option};
      if (action==='fan_pct' && e.domain==='fan') return {action:'set_percentage',percentage:Math.round(option)};
      if (!has(e,action)) return null;
      return option==null?{action}:{action,option};
    }
    function paint(input) {
      const box=input.closest('.hf-range'),val=+input.value;
      const pending=input.hasAttribute('data-pending') && !box.querySelector('input[data-edited]');
      input.closest('.hf-track').querySelector('output').textContent=pending?'待设置':format(val,input.dataset.suffix);
      const key=box.querySelector('[data-fx]');              // nothing to apply until something was moved
      if (key) key.disabled=pending||input.disabled||[...box.querySelectorAll('input')].every(x=>x.value===x.dataset.was);
      input.style.setProperty('--hf-level',(100*(val-input.min)/(input.max-input.min))+'%');
      if (box.dataset.editor==='light_rgb') {
        const [h,s]=values(box);
        box.style.setProperty('--hf-sat','rgb('+hsv(h,100).join(',')+')');
      }
      if (box.dataset.editor==='climate_range') {
        const [lo,hi]=values(box);
        box.classList.toggle('hf-invalid',lo>=hi);
        if (lo>=hi) key.disabled=true;
      }
    }
    const editedValues=new Map(), hues=new Map();   // white has no hue: keep the one that was chosen
    function touch(el) {
      if (!el.closest('.hf-track')) return;
      el.dataset.edited='1';
      editedValues.set(trackKey(el),el.value);
      for(const x of el.closest('.hf-range').querySelectorAll('input')) paint(x);
    }
    function commit(el,wait=0) {
      const box=el.closest('.hf-range');
      if (box?.dataset.live==null) {refresh();return;}
      const id=el.closest('[data-unit]').dataset.unit,key=box.dataset.editor,value=valueOf(box,key);
      if (key==='light_rgb') hues.set(id,values(box)[0]);
      for(const x of box.querySelectorAll('input')) {delete x.dataset.edited;editedValues.delete(trackKey(x));}
      ask(id,key,value,wait);
    }
    function repaint(render) {
      const folds=new Set();
      const foldKey=n=>n.closest('[data-unit]').dataset.unit+'|'+n.dataset.fold;
      for(const el of body.querySelectorAll('details[data-fold][open]')) folds.add(foldKey(el));
      for(const el of body.querySelectorAll('input[data-edited]')) editedValues.set(trackKey(el),el.value);
      render();
      for(const el of body.querySelectorAll('details[data-fold]')) if (folds.has(foldKey(el))) el.open=true;
      const inputs=[...body.querySelectorAll('.hf-track input')];
      for(const el of inputs) {
        const k=trackKey(el);
        if (editedValues.has(k)) {el.value=editedValues.get(k);el.dataset.edited='1';}
      }
      for(const el of inputs) paint(el);
    }
    function resetEdits() { editedValues.clear(); hues.clear(); }
    function trackKey(el) {
      return [el.closest('[data-unit]').dataset.unit,el.closest('[data-editor]').dataset.editor,el.getAttribute('aria-label')].join('|');
    }

    // A detail request is tied to the selection and the visible sheet, including camera refreshes.
    let viewing=null;
    const inspected=(e,kind)=>kind==='history'&&!e.missing&&e.domain==='sensor'||kind==='areas'&&has(e,'vacuum_area')||
      kind==='camera'&&!e.missing&&e.domain==='camera'&&e.state!=='unavailable'&&e.state!=='off';
    function stop() {
      if (!viewing) return;
      const v=viewing;
      viewing=null;
      clearTimeout(v.next);clearTimeout(v.deadline);
      releaseVideo(v);
      body.closest('#hcSheet')?.classList.remove('hf-full');
      body.replaceChildren();
      body._html=null;
    }
    function keepView(c) {
      if (!viewing) return false;
      const v=viewing,e=c.members.find(r=>r.entity_id===v.id);
      if (e && inspected(e,v.kind) && !document.hidden) return true;
      stop();
      return false;
    }
    function chart(e,x,dest) {
      const rows=Array.isArray(x.points)?x.points:[];
      const samples=rows.filter(([t,n])=>Number.isFinite(t)&&Number.isFinite(n));
      if (!samples.length || !(x.end>x.start)) {
        dest.textContent='此时段没有历史记录';
        return;
      }
      const u=e.attributes?.unit_of_measurement||'',min=x.min,max=x.max;
      const y=n=>+(156-(min===max?68:(n-min)/(max-min)*136)).toFixed(1);
      const time=t=>new Date(t*1000).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
      const pos=t=>+(10+618*Math.max(0,Math.min(1,(t-x.start)/(x.end-x.start)))).toFixed(1);
      const isPower=e.attributes?.device_class==='power';
      let path='',line=false,dots='';
      for (const [i,[t,n]] of rows.entries()) {
        if (!Number.isFinite(t)||!Number.isFinite(n)) {line=false;continue;}
        const px=pos(t), py=y(n);
        path+=line?(isPower?`H${px}V${py}`:`L${px} ${py}`):`M${px} ${py}`;
        if (!line && !Number.isFinite(rows[i+1]?.[1]))
          dots+=`<circle cx="${px}" cy="${py}" r="4"/>`;
        line=true;
      }
      const near=(v,suffix=u)=>window.tsHaModel.shortNumber(v,suffix.trim(),e.attributes?.device_class);
      const stat=(label,v,suffix=u)=>`<div>${label}<b>${near(v,suffix)}${esc(suffix)}</b></div>`;
      const note=numeric(x.delta)?'按累计读数变化估算用量':numeric(x.kwh)?'仅估算有功率记录的时段':'';
      const last=samples.length-1;
      // Marks at whole hours or days, so a peak can be placed without touching the curve.
      const gap=x.end-x.start>4e5?86400:x.end-x.start>5e4?21600:7200, day=new Date(x.start*1000), marks=[];
      for (let t=day.setHours(0,0,0,0)/1000;t<x.end;t+=gap) {
        const at=new Date(t*1000), part=pos(t)/6.38;
        if (t>x.start&&part>5&&part<95) marks.push([pos(t),part,at.getHours()?String(at.getHours()).padStart(2,'0')+':00':`${at.getMonth()+1}/${at.getDate()}`]);
      }
      dest.innerHTML=`<div class="hf-stats">${stat('最低',min)}${stat('最高',max)}${numeric(x.delta)?stat('记录用量',x.delta):numeric(x.kwh)?stat('估算用电',x.kwh,' kWh'):''}
        <div class="hf-point"><span></span><b></b></div></div>
        <div class="hf-plot" role="slider" aria-label="查看历史读数" aria-valuemin="0" aria-valuemax="${last}" tabindex="0">
          <svg class="hf-chart" viewBox="0 0 638 176" aria-hidden="true">
          <path class="hf-axis" d="M10 20H628M10 88H628M10 156H628${marks.map(([p])=>`M${p} 20V156`).join('')}"/>
          <text class="hf-ylabel" x="12" y="16">${esc(near(max)+u)}</text>
          <text class="hf-ylabel" x="12" y="172">${esc(near(min)+u)}</text>
          <path class="hf-series" d="${path}"/>${dots}
          <g class="hf-marker"><path d="M0 -170V170"/><circle r="6"/></g></svg>
        </div>
        <div class="hf-ticks" aria-hidden="true">${marks.map(([,part,text])=>`<span style="left:${part.toFixed(1)}%">${text}</span>`).join('')}</div>
        <p class="hf-hint">${last?'点按或拖动曲线查看最近的记录':'此时段只有一条记录'}${note?' · '+note:''}</p>`;
      const plot=dest.querySelector('.hf-plot'),marker=plot.querySelector('.hf-marker');
      const stamp=dest.querySelector('.hf-point span'),value=dest.querySelector('.hf-point b');
      let index=-1;
      function select(i) {
        if (i===index || i<0 || i>last) return;
        index=i;
        const [t,n]=samples[i];
        stamp.textContent=(i===last?'最新 · ':'')+time(t);
        value.textContent=near(n)+u;
        marker.setAttribute('transform',`translate(${pos(t)} ${y(n)})`);
        plot.setAttribute('aria-valuenow',String(i));
        plot.setAttribute('aria-valuetext',stamp.textContent+' '+value.textContent);
      }
      function point(ev) {
        const box=plot.getBoundingClientRect();
        const target=x.start+(x.end-x.start)*((ev.clientX-box.left)*638/box.width-10)/618;
        let left=0,right=last;
        while(left<right) {
          const mid=(left+right)>>1;
          if(samples[mid][0]<target) left=mid+1;
          else right=mid;
        }
        if(left && target-samples[left-1][0]<samples[left][0]-target) --left;
        select(left);
      }
      plot.onpointerdown=ev=>{
        if(!ev.isPrimary || ev.button!==0)return;
        point(ev);
        plot.setPointerCapture(ev.pointerId);
      };
      plot.onpointermove=ev=>{if(plot.hasPointerCapture(ev.pointerId))point(ev);};
      plot.onkeydown=ev=>{
        const direction={ArrowLeft:index-1,ArrowDown:index-1,ArrowRight:index+1,ArrowUp:index+1,Home:0,End:last};
        if (Object.hasOwn(direction,ev.key)) {ev.preventDefault();select(direction[ev.key]);}
      };
      select(last);
    }
    // Keep the access token and HA playlist private. The local response contains media only.
    const active=v=>viewing===v&&!v.paused&&!document.hidden;
    function releaseVideo(v) {
      clearTimeout(v.watch);
      clearTimeout(v.loadTimer);clearTimeout(v.prebuffer);
      v.request?.abort();
      v.request=null;
      if (v.preview) {
        fetch('/api/home/ha/inspect',{method:'POST',cache:'no-store',keepalive:true,
          headers:{'Content-Type':'application/json','X-TS-HA-View':'1'},
          body:JSON.stringify({kind:'stop_video',preview:v.preview})}).catch(()=>{});
        v.preview=null;
      }
      if (v.video) {
        v.video.onplaying=v.video.ontimeupdate=v.video.onerror=null;
        v.video.pause();
        v.video.removeAttribute('src');
        v.video.load();
        v.video.remove();
        v.video=null;
      }
      if (v.image) {v.image.removeAttribute('src');v.image=null;}
      if (v.url) {URL.revokeObjectURL(v.url);v.url='';}
    }
    function once(target,event,signal) {
      return new Promise((resolve,reject)=>{
        function end(e) {
          target.removeEventListener(event,end);
          signal.removeEventListener('abort',end);
          if (e.type===event) resolve(); else reject(Error('结束播放'));
        }
        if (signal.aborted) return reject(Error('结束播放'));
        signal.addEventListener('abort',end);
        target.addEventListener(event,end);
      });
    }
    async function playMP4(v,response,ctrl,mime) {
      if (!MediaSource.isTypeSupported(mime)) throw Error('编码不支持');
      const video=v.video=document.createElement('video');
      video.muted=true;video.playsInline=true;video.autoplay=false;
      video.disablePictureInPicture=true;
      const ms=new MediaSource();
      const ready=once(ms,'sourceopen',ctrl.signal);
      video.onerror=()=>ctrl.abort();
      video.onplaying=()=>{if (active(v)&&v.video===video) v.hint.textContent='实时视频 · 静音';};
      let lastTime=-1;
      video.ontimeupdate=()=>{
        if (active(v)&&!ctrl.signal.aborted&&!video.paused&&video.currentTime>lastTime) {
          lastTime=video.currentTime;
          v.arm(10000);
        }
      };
      video.src=v.url=URL.createObjectURL(ms);
      v.dest.replaceChildren(video);
      await ready;
      const sb=ms.addSourceBuffer(mime);
      sb.onerror=()=>ctrl.abort();
      let started=false;
      for await (const value of mediaBlocks(v,response,ctrl,12*1024*1024)) {
        if (!active(v)||ctrl.signal.aborted) break;
        if (sb.buffered.length && video.currentTime-sb.buffered.start(0)>14) {
          sb.remove(0,video.currentTime-6);
          await once(sb,'updateend',ctrl.signal);
        }
        sb.appendBuffer(value);
        await once(sb,'updateend',ctrl.signal);
        if (!sb.buffered.length) continue;
        const end=sb.buffered.end(sb.buffered.length-1);
        const start=sb.buffered.start(sb.buffered.length-1);
        // Ordinary HLS can deliver a complete 4–6 second GOP at a time.
        // Preserve its runway. Seeking near its end starves the decoder on every start.
        if (!started) {
          if (start>0) video.currentTime=start;
          started=true;
          v.prebuffer=setTimeout(()=>{
            if (active(v)&&!ctrl.signal.aborted) video.play().catch(()=>ctrl.abort());
          },end-start>2?850:350);
        } else if (end-video.currentTime>12 || (video.readyState<3 && video.currentTime<start-.15)) {
          video.currentTime=Math.max(start,end-5);
        }
      }
    }
    // WebKit may split a single fMP4 fragment across dozens of reads. Submit the
    // whole fragment to the decoder once, never a partial sample or half a header.
    async function* mediaBlocks(v,response,ctrl,limit) {
      const reader=response.body.getReader();
      const cancel=()=>{reader.cancel().catch(()=>{});};
      if (ctrl.signal.aborted) {cancel();return;}
      ctrl.signal.addEventListener('abort',cancel,{once:true});
      let bytes=new Uint8Array(4),used=0,header=true;
      while (active(v)&&!ctrl.signal.aborted) {
        const {done,value}=await reader.read();
        if (done||ctrl.signal.aborted) break;
        for (let pos=0;pos<value.length;) {
          const n=Math.min(bytes.length-used,value.length-pos);
          bytes.set(value.subarray(pos,pos+n),used);used+=n;pos+=n;
          if (used!==bytes.length) continue;
          used=0;
          if (header) {
            const size=new DataView(bytes.buffer).getUint32(0);
            if (size===0) continue;
            if (size<12||size>limit) throw Error('画面数据异常');
            bytes=new Uint8Array(size);header=false;continue;
          }
          yield bytes;
          if (!active(v)||ctrl.signal.aborted) return;
          bytes=new Uint8Array(4);header=true;
        }
      }
    }
    async function showFrame(v,ctrl,blob,alt) {
      // Keep the previous image visible until its replacement has decoded.
      const img=new Image(), url=URL.createObjectURL(blob);
      const discard=()=>{img.removeAttribute('src');URL.revokeObjectURL(url);};
      img.alt=alt;
      ctrl.signal.addEventListener('abort',discard,{once:true});
      try {
        img.src=url;
        await img.decode();
        if (!active(v)||ctrl.signal.aborted) return false;
        v.dest.replaceChildren(img);
        if (v.url) URL.revokeObjectURL(v.url);
        v.image=img;
        v.url=url;
        return true;
      } catch (_) {
        throw Error('画面解析失败，请重试');
      } finally {
        ctrl.signal.removeEventListener('abort',discard);
        if (v.url!==url&&!ctrl.signal.aborted) discard();
      }
    }
    async function playJPEG(v,response,ctrl) {
      for await (const bytes of mediaBlocks(v,response,ctrl,3*1024*1024)) {
        if (!active(v)||ctrl.signal.aborted) break;
        if (!await showFrame(v,ctrl,new Blob([bytes],{type:'image/jpeg'}),'摄像头兼容预览')) break;
        if (!active(v)||ctrl.signal.aborted) break;
        v.arm(9000);
        if (v.hint.textContent!=='兼容预览 · 静音') v.hint.textContent='兼容预览 · 静音';
      }
    }
    async function playCamera(v,e) {
      for (const kind of ['video','mjpeg']) {
        if (!active(v)) return;
        if (kind==='video'&&!window.MediaSource) continue;
        const ctrl=v.request=new AbortController();
        v.arm=ms=>{clearTimeout(v.watch);v.watch=setTimeout(()=>ctrl.abort(),ms);};
        v.arm(kind==='video'?18000:10000);
        v.hint.textContent=kind==='video'?'正在连接视频…':'正在尝试兼容预览…';
        try {
          v.preview=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
          const response=await fetch('/api/home/ha/inspect',{method:'POST',cache:'no-store',signal:ctrl.signal,
            headers:{'Content-Type':'application/json','X-TS-HA-View':'1','X-TS-Fragments':'1'},
            body:JSON.stringify({kind,entity_id:v.id,preview:v.preview})});
          if (!active(v)) return;
          if (!response.ok) v.preview=null;
          if (response.status===403) break;
          const mime=response.headers.get(kind==='video'?'X-TS-Media':'Content-Type')||'';
          if (response.ok&&kind==='video'&&mime.startsWith('video/mp4')) await playMP4(v,response,ctrl,mime);
          if (response.ok&&kind==='mjpeg'&&mime==='application/x-ts-jpeg') await playJPEG(v,response,ctrl);
        } catch (_) { /* Try the next screen-supported representation. */ }
        finally { releaseVideo(v); }
        if (active(v)) v.dest.textContent='正在连接…';
      }
      if (!active(v)) return;
      v.hint.textContent='视频不可用 · 定时快照';
      load(v,e);
    }
    async function load(v,e) {
      if (v!==viewing || v.paused || document.hidden) return;
      const kind=v.kind,dest=body.querySelector('.hf-result');
      const ctrl=v.request=new AbortController();
      const timer=v.loadTimer=setTimeout(()=>ctrl.abort(),14000);
      try {
        const response=await fetch('/api/home/ha/inspect',{method:'POST',cache:'no-store',signal:ctrl.signal,
          headers:{'Content-Type':'application/json','X-TS-HA-View':'1'},
          body:JSON.stringify({entity_id:e.entity_id,kind,hours:v.hours})});
        if (kind==='camera'&&response.ok) {
          const blob=await response.blob();
          if (v!==viewing || v.paused) return;
          if (!['image/jpeg','image/webp','image/png'].includes(blob.type) || blob.size<12) throw Error('未获取到画面');
          const sig=new Uint8Array(await blob.slice(0,12).arrayBuffer());
          if (v!==viewing || v.paused) return;
          const okImg=(sig[0]===0xff&&sig[1]===0xd8&&sig[2]===0xff)||
            (sig[0]===0x89&&sig[1]===0x50&&sig[2]===0x4e&&sig[3]===0x47)||
            (sig[0]===0x52&&sig[1]===0x49&&sig[2]===0x46&&sig[3]===0x46&&sig[8]===0x57&&sig[9]===0x45&&sig[10]===0x42&&sig[11]===0x50);
          if (!okImg) throw Error('画面解析失败，请重试');
          if (ctrl.signal.aborted) throw Error('读取超时，请重试');
          if (!await showFrame(v,ctrl,blob,'摄像头快照')||!active(v)) return;
          v.next=setTimeout(()=>load(v,e),2500);
          return;
        }
        const x=await response.json().catch(()=>null);
        if (v!==viewing || v.paused) return;
        if (!response.ok||!x?.ok) throw Error(x?.error||'暂时无法读取');
        if (kind==='history') chart(e,x,dest);
        if (kind==='areas') {
          const rooms=Object.entries(x.areas||{});
          dest.innerHTML=rooms.length?row('选择清扫区域','<div class="hf-options">'+rooms.map(([id,n])=>
            button(e,'vacuum_area',n,id)).join('')+'</div>'):'请先在 HA 中为扫地机映射房间，或检查读取权限。';
        }
      } catch(err) {
        if (v===viewing && !v.paused) {
          const msg=err.name==='AbortError'?'读取超时，请稍后重试':err.message;
          if (kind==='camera') {
            v.hint.textContent='连接中断';
            clearTimeout(v.deadline);
            const bar=document.createElement('div');
            bar.className='hf-cam-bar';
            bar.innerHTML=`<span>${esc(msg)}</span><button data-cam-retry>重试</button>`;
            releaseVideo(v);
            dest.replaceChildren(bar);
          } else {
            dest.textContent=msg;
            if (v.url) {URL.revokeObjectURL(v.url);v.url='';}
          }
        }
      } finally { clearTimeout(timer); }
    }
    function view(kind,e,hours=24) {
      if (!e||!inspected(e,kind)) return;
      stop();
      const v=viewing={id:e.entity_id,kind,hours,paused:false};
      body._html=null;
      body.innerHTML=`<div class="hf-view" ${unit(e)}><div class="hf-nav"><button data-viewback>‹ 返回</button>
        <b>${esc(label(e))}</b></div>
        ${kind==='history'?'<div class="hf-period">'+[[6,'6 小时'],[24,'24 小时'],[168,'7 天']].map(([n,t])=>
          '<button data-hours="'+n+'" aria-pressed="'+(hours===n)+'">'+t+'</button>').join('')+'</div>':''}
        ${kind==='camera'?'<div class="hf-cam-bar"><span class="hf-mode"></span><button data-cam-full>全屏</button></div>':''}
        <div class="hf-result" role="status">读取中…</div></div>`;
      body.scrollTop=0;
      if (kind==='camera') {
        v.dest=body.querySelector('.hf-result');
        v.hint=body.querySelector('.hf-mode');
        v.deadline=setTimeout(()=>{
          if (v!==viewing) return;
          v.paused=true;
          clearTimeout(v.next);
          releaseVideo(v);
          v.hint.textContent='已暂停';
          v.dest.innerHTML='<div class="hf-cam-bar"><span>已预览 60 秒</span><button data-cam-retry>继续预览</button></div>';
        },60000);
        playCamera(v,e);
        return;
      }
      load(v,e);
    }
    function clearEdited(entityId,fxKey) {
      if (!entityId || !fxKey) return;
      const prefix=entityId+'|'+fxKey+'|';
      for (const k of [...editedValues.keys()]) if (k.startsWith(prefix)) editedValues.delete(k);
      for (const el of body.querySelectorAll('.hf-track input')) {
        if (trackKey(el).startsWith(prefix)) delete el.dataset.edited;
      }
    }
    function local(b,e) {
      if (b.hasAttribute('data-viewback')) {stop();refresh();return true;}
      if (b.hasAttribute('data-cam-full')) {
        const full=body.closest('#hcSheet').classList.toggle('hf-full');
        b.textContent=full?'退出全屏':'全屏';
        body.scrollTop=0;
        return true;
      }
      if (b.hasAttribute('data-cam-retry')) {
        const full=body.closest('#hcSheet')?.classList.contains('hf-full');
        view('camera',e);
        const expand=body.querySelector('[data-cam-full]');
        if (full && expand && !body.closest('#hcSheet').classList.contains('hf-full')) local(expand,e);
        return true;
      }
      if (b.dataset.hours) {view('history',e,+b.dataset.hours);return true;}
      if (b.dataset.view) {view(b.dataset.view,e);return true;}
      if (b.dataset.incr) {
        const input=b.closest('.hf-line').querySelector('input');
        if (!input.disabled) {
          const dir=Number(b.dataset.incr)>0?1:-1;
          const bstep=Number(input.dataset.bstep);
          if (bstep>0) {
            const min=+input.min, max=+input.max, st=+input.step||1;
            const cur=Number(input.value);
            let next=Math.max(min,Math.min(max,cur+dir*bstep));
            next=min+Math.round((next-min)/st)*st;
            input.value=String(Math.max(min,Math.min(max,+next.toFixed(6))));
          } else {
            dir>0?input.stepUp():input.stepDown();
          }
          touch(input);
          if (input.closest('[data-live]')) commit(input,650);      // several taps add up to one request
        }
        return true;
      }
      return false;
    }
    document.addEventListener('visibilitychange',()=>{if (document.hidden&&viewing) {stop();refresh();}});
    window.addEventListener('pagehide',stop);
    return {op,action,controls,row,fold,transport,local,touch,commit,clearEdited,resetEdits,view,stop,keepView,repaint};
  };
})();
