/* Optional, capability-driven controls for one selected entity. Keep edits local until Apply. */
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
  window.makeHaFeatures=function({esc,body,locked,label,readout,unit,refresh}) {
    const has=(e,k)=>e.panel_controls?.includes(k);
    const disabled=(e,k)=>locked(e)||(e.state==='off'&&k!=='heater_mode'&&/^(climate|media|fan|water_heater|humidifier)/.test(e.domain))?' disabled':'';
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
      if (choices.length>6) return `<details class="hf-fold" data-fold="${esc(key)}"><summary>${esc(heading)} · ${esc(trans(selected)||'选取')}</summary>${grid}</details>`;
      return row(heading,grid);
    }
    function track(e,key,name,min,max,step,value,suffix='',style='',missing=!numeric(value),btnStep=null) {
      if (![min,max,step].every(numeric)||+min>=+max||+step<=0) return '';
      const mid=+min===1&&+max===100&&+step===1?50:(+min+Math.round(((+min+Number(max))/2-+min)/+step)*+step);
      const v=Math.min(+max,Math.max(+min,numeric(value)?+value:mid));
      const off=disabled(e,key);
      const bs=btnStep&&btnStep>+step?` data-bstep="${+btnStep}"`:'';
      return `<div class="hf-track ${style}">
        <div class="hf-label">${esc(name)}<output>${esc(format(v,suffix))}</output></div>
        <div class="hf-line"><button data-incr="-1" aria-label="减少${esc(name)}"${off}>−</button>
        <input type="range" aria-label="${esc(name)}" min="${+min}" max="${+max}" step="${+step}" value="${v}"${bs}
          data-suffix="${esc(suffix)}"${missing?' data-pending="1"':''} style="--hf-level:${100*(v-min)/(max-min)}%"${off}>
        <button data-incr="1" aria-label="增加${esc(name)}"${off}>＋</button></div></div>`;
    }
    function apply(e,key,inner,name='应用') {
      if (!inner) return '';
      return `<section class="hf-set hf-range" data-editor="${key}"><div>${inner}</div>${button(e,key,name)}</section>`;
    }
    function color(e,a) {
      const [h,s]=hue(a.rgb_color||[255,0,0]);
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
    function transport(e,play,existing) {
      const prev=has(e,'media_previous')&&!existing(/上一曲|上一首/)?button(e,'media_previous','上一首'):'';
      const next=has(e,'media_next')&&!existing(/下一曲|下一首/)?button(e,'media_next','下一首'):'';
      return prev||play||next?`<div class="hf-transport">${prev}${play}${next}</div>`:'';
    }
    function controls(e) {
      const a=e.attributes||{},d=e.domain;
      let out='';
      const bar=(key,...args)=>{if(has(e,key)) out+=apply(e,key,track(e,key,...args));};
      const pair=(key,title,attr)=>{if(has(e,key))out+=row(title,'<div class="hf-options">'+
        [true,false].map(v=>button(e,key,v?'开':'关',v,a[attr]===v)).join('')+'</div>');};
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
          out='<p class="hf-hint">灯已关闭。应用设置、选颜色或灯效会开灯。</p>'+out;
      }
      if (has(e,'cover_position')) {
        const pos=numeric(a.current_position)?Math.round(+a.current_position):null;
        const off=disabled(e,'cover_position');
        const presets=[[0,'全关'],[25,'25%'],[50,'50%'],[75,'75%'],[100,'全开']].map(([v,t])=>
          `<button data-fx-preset="cover_position" data-fv="${v}"${pos===v?' aria-pressed="true"':''}${off}>${t}</button>`).join('');
        out+=row('快捷开合',`<div class="hf-presets">${presets}</div>`);
        out+=apply(e,'cover_position',track(e,'cover_position','开合度',0,100,1,a.current_position,'%','',undefined,5));
      }
      bar('cover_tilt','叶片角度',0,100,1,a.current_tilt_position,'%','',undefined,5);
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
        out+=apply(e,'fan_pct',track(e,'fan_pct','风速百分比',fmin,100,stepVal,a.percentage,'%','',!numeric(a.percentage),Math.max(fstep,10)));
      }
      pair('fan_oscillate','摇头','oscillating');
      let now=numeric(a.media_position)?+a.media_position:0;
      const stamp=Date.parse(a.media_position_updated_at);
      if (numeric(a.media_position)&&e.state==='playing'&&Number.isFinite(stamp)) now+=Math.max(0,Date.now()-stamp)/1000;
      bar('media_seek','进度 / '+seconds(a.media_duration),0,Math.floor(a.media_duration),1,Math.floor(now),'time','',!numeric(a.media_position),15);
      bar('media_volume','音量',0,100,1,Math.round(100*(a.volume_level||0)),'%','',!numeric(a.volume_level),5);
      if (d==='media_player') {
        const switches=[['media_mute','静音','is_volume_muted'],['media_shuffle','随机播放','shuffle']]
          .filter(([k])=>has(e,k)).map(([k,name,attr])=>button(e,k,name+' · '+(a[attr]?'开':'关'),!a[attr],a[attr])).join('');
        if (switches) out+='<div class="hf-transport">'+switches+'</div>';
      }
      if (isValue(d)) bar(d+'_value',label(e),a.min,a.max,a.step??1,e.state,a.unit_of_measurement||'');
      for (const key of Object.keys(names)) if (has(e,key)) out+=choice(e,key,a);
      if (has(e,'vacuum_area')) out+=inspect('areas','指定清扫房间',e.unavailable);
      if (d==='camera') out+=inspect('camera','查看实时画面',e.state==='unavailable'||e.state==='off');
      if (!e.missing&&d==='sensor'&&(numeric(e.state)||['power','energy','humidity','temperature','pm25','water','gas','battery','illuminance','aqi','carbon_dioxide','voltage','current','pressure'].includes(a.device_class)))
        out+=inspect('history',['energy','power'].includes(a.device_class)?'用电统计与趋势':'查看历史趋势',false);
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
      let value;
      if (b.dataset.fv!=null) value=JSON.parse(b.dataset.fv);
      else if (box) {
        const vals=values(box);
        value=key==='light_rgb'?hsv(...vals):key==='climate_range'?vals:key==='media_volume'?vals[0]/100:vals[0];
        if (key==='climate_range'&&value[0]>=value[1]) return '';
      }
      return 'fx:'+JSON.stringify([key,value]);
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
      box.querySelector('[data-fx]').disabled=pending||input.disabled;
      input.style.setProperty('--hf-level',(100*(val-input.min)/(input.max-input.min))+'%');
      if (box.dataset.editor==='light_rgb') {
        const [h,s]=values(box);
        box.style.setProperty('--hf-preview',pending?'var(--ha-sheet-ctrl,var(--ha-ctrl))':'rgb('+hsv(h,s).join(',')+')');
        box.style.setProperty('--hf-sat','rgb('+hsv(h,100).join(',')+')');
      }
      if (box.dataset.editor==='climate_range') {
        const [lo,hi]=values(box);
        box.classList.toggle('hf-invalid',lo>=hi);
        box.querySelector('[data-fx]').disabled=lo>=hi||input.disabled;
      }
    }
    const editedValues=new Map();
    body.addEventListener('input',ev=>{
      if (ev.target.matches('.hf-track input')) {
        ev.target.dataset.edited='1';
        editedValues.set(trackKey(ev.target),ev.target.value);
        const group=ev.target.closest('.hf-range');
        for(const el of group.querySelectorAll('input')) paint(el);
      }
    });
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
    function resetEdits() { editedValues.clear(); }
    function trackKey(el) {
      return [el.closest('[data-unit]').dataset.unit,el.closest('[data-editor]').dataset.editor,el.getAttribute('aria-label')].join('|');
    }

    // A detail request is tied to the selection and the visible sheet, including camera refreshes.
    let viewing=null;
    const inspected=(e,kind)=>kind==='history'&&!e.missing&&e.domain==='sensor'||kind==='areas'&&has(e,'vacuum_area')||
      kind==='camera'&&e.domain==='camera'&&e.state!=='unavailable'&&e.state!=='off';
    function stop() {
      if (!viewing) return;
      const v=viewing;
      viewing=null;
      clearTimeout(v.next);clearTimeout(v.deadline);
      v.request?.abort();
      if (v.url) URL.revokeObjectURL(v.url);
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
      dest.innerHTML=`<div class="hf-stats">${stat('最低',min)}${stat('最高',max)}${numeric(x.delta)?stat('记录用量',x.delta):numeric(x.kwh)?stat('估算用电',x.kwh,' kWh'):''}
        <div class="hf-point"><span></span><b></b></div></div>
        <div class="hf-plot" role="slider" aria-label="查看历史读数" aria-valuemin="0" aria-valuemax="${last}" tabindex="0">
          <svg class="hf-chart" viewBox="0 0 638 176" aria-hidden="true">
          <path class="hf-axis" d="M10 20H628M10 88H628M10 156H628"/>
          <text class="hf-ylabel" x="12" y="16">${esc(near(max)+u)}</text>
          <text class="hf-ylabel" x="12" y="172">${esc(near(min)+u)}</text>
          <path class="hf-series" d="${path}"/>${dots}
          <g class="hf-marker"><path d="M0 -170V170"/><circle r="6"/></g></svg>
        </div>
        <div class="hf-ends"><span>${esc(time(x.start))}</span><span>${esc(time(x.end))}</span></div>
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
    async function load(v,e) {
      if (v!==viewing || v.paused || document.hidden) return;
      const kind=v.kind,dest=body.querySelector('.hf-result');
      const ctrl=v.request=new AbortController();
      const timer=setTimeout(()=>ctrl.abort(),14000);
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
          const url=URL.createObjectURL(blob);
          const pre=new Image();
          pre.alt='实时预览';
          pre.src=url;
          if (pre.decode) { try { await pre.decode(); } catch(_){} }
          if (v!==viewing || v.paused) { URL.revokeObjectURL(url); return; }
          const old=v.url;
          v.url=url;
          const existing=dest.querySelector('img');
          if (existing) { existing.src=url; dest.querySelector('.hf-cam-bar')?.remove(); }
          else dest.replaceChildren(pre);
          if(old) URL.revokeObjectURL(old);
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
            clearTimeout(v.deadline);
            const bar=document.createElement('div');
            bar.className='hf-cam-bar';
            bar.innerHTML=`<span>${esc(msg)}</span><button data-cam-retry>重试</button>`;
            const existing=dest.querySelector('img');
            dest.querySelector('.hf-cam-bar')?.remove();
            if (existing) dest.append(bar);
            else dest.replaceChildren(bar);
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
        ${kind==='camera'?'<p class="hf-hint">实时预览 · 定时刷新 · 60 秒后自动暂停</p>':''}
        <div class="hf-result" role="status">读取中…</div></div>`;
      body.scrollTop=0;
      if (kind==='camera') v.deadline=setTimeout(()=>{
        if (v!==viewing) return;
        v.paused=true;
        clearTimeout(v.next); v.request?.abort();
        const dest=body.querySelector('.hf-result');
        if (dest) {
          dest.querySelector('.hf-cam-bar')?.remove();
          const bar=document.createElement('div');
          bar.className='hf-cam-bar';
          bar.innerHTML='<span>已预览 60 秒，为节省流量已暂停</span><button data-cam-retry>继续预览</button>';
          dest.append(bar);
        }
      },60000);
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
      if (b.hasAttribute('data-cam-retry')) {view('camera',e);return true;}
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
          input.dispatchEvent(new Event('input',{bubbles:true}));
        }
        return true;
      }
      return false;
    }
    document.addEventListener('visibilitychange',()=>{if (document.hidden&&viewing) {stop();refresh();}});
    window.addEventListener('pagehide',stop);
    return {op,action,controls,transport,local,clearEdited,resetEdits,view,stop,keepView,repaint,isValue,unitOf};
  };
})();
