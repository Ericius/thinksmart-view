/* The web remote acts on selected entities only. Device badges and grouping come from ha_model. */
(() => {
  'use strict';
  const M=window.tsHaModel;
  const {attrs, number:num, tempUnit, label, readout, warning, setting, supports, modeText:mode}=M;
  const has=(e,k)=>e.panel_controls?.includes(k);
  const colors=[[255,74,59,'红'],[255,146,32,'橙'],[255,226,60,'黄'],[67,211,96,'绿'],
    [28,210,218,'青'],[35,117,255,'蓝'],[148,74,255,'紫'],[255,67,153,'粉']];
  const time=n=>Math.floor(n/60)+':'+String(Math.floor(n)%60).padStart(2,'0');
  const clamp=(v,min,max)=>Math.max(min,Math.min(max,v));
  const offOnly=new Set(['climate','media_player','fan','humidifier']);
  const passive=new Set(['alarm_control_panel','camera','lock','valve']);
  function available(s,e,op){
    const interrupt=s.busy==='control' && op==='stop' && s.stoppable===e.entity_id && e.domain==='cover';
    return !!(s.enabled && s.liveConnected && (!s.busy||interrupt) && !s.dirty && !s.rawDirty && !s.clearToken &&
      s.savedEntities.has(e.entity_id) && e.controllable && !e.unavailable && !e.missing &&
      !passive.has(e.domain) && s.liveIds.has(e.entity_id));
  }
  const fmt=(key,n)=>key==='light_kelvin'?n+' K':key==='media_seek'?time(n):n+'%';
  const scale=(key,n)=>key==='media_volume'?n/100:n;
  function create(esc) {
    const dis=x=>x?' disabled':'';
    const target=(e,key)=>`data-hc-act="${esc(key)}" data-hc-eid="${esc(e.entity_id)}"`;
    function key(e,k,txt,disabled,opt,pressed,desc=''){
      return `<button type="button" ${target(e,k)}${dis(disabled)}${opt===undefined?'':' data-hc-opt="'+esc(JSON.stringify(opt))+'"'}${pressed==null?'':' aria-pressed="'+!!pressed+'"'}${desc?' aria-label="'+esc(desc)+'"':''}>${esc(txt)}</button>`;
    }
    const chips=(body,kind='')=>body?`<div class="hc-chips ${kind}">${body}</div>`:'';
    const note=t=>t?`<div class="hc-note">${esc(t)}</div>`:'';
    function power(e,name,s) {
      const d=e.domain;
      if (!e.controllable || passive.has(d) || setting(e) || ['button','cover','vacuum','script','scene'].includes(d)) return '';
      const media=d==='media_player';
      const on=M.isOn(e);
      if (media && (attrs(e).supported_features==null || !supports(e,on?256:128))) return '';
      const verb=on?'关闭':'开启';
      return `<button type="button" class="plg-sw${on?' on':''}" role="switch" aria-checked="${on}" aria-label="${esc(verb+name)}" ${target(e,on?'turn_off':'turn_on')}${dis(!available(s,e))}></button>`;
    }
    function meter(e) {
      const title=label(e);
      const kind=M.cls(e),value=String(readout(e));
      const icon=['humidity','temperature','battery','opening','energy','power','pm25','water'].includes(kind)?
        window.tsHaConsole.iconSvg(kind):'';
      return `<div class="hc-m${warning(e)?' alert':''}"><span>${icon}${esc(title)}</span><b${value.length>7?' class="long"':''}>${esc(value)}</b></div>`;
    }
    const metrics=rows=>rows.length?`<div class="hc-metrics">${rows.map(meter).join('')}</div>`:'';
    function readouts(c){
      return c.members.filter(x=>!x.controllable && x.domain!=='button').sort((a,b)=>M.useful(a)-M.useful(b));
    }
    function adjust(e,k,txt,val,lo,hi,step,unit,off) {
      if (!num(val) || !num(lo) || !num(hi) || lo>=hi || !num(step) || step<=0) return '';
      const down=M.stepped(val,-step),up=M.stepped(val,step);
      return `<div class="hc-step">${key(e,k,'−',off||down<lo||down>hi,down,null,'降低'+txt)}
        <b><small>${esc(txt)}</small>${esc(val)}${esc(unit)}</b>
        ${key(e,k,'＋',off||up>hi||up<lo,up,null,'提高'+txt)}</div>`;
    }
    function slider(e,k,title,val,lo,hi,step,off) {
      if (!num(lo)||!num(hi)||!num(step)||hi<=lo||step<=0) return '';
      const known=num(val)&&val>=lo&&val<=hi;
      const v=known?Number(val):lo;
      return `<label class="hc-slider-row"><span>${esc(title)}</span>
        <input type="range" aria-label="${esc(label(e)+' '+title)}" min="${+lo}" max="${+hi}" step="${+step}" value="${v}"
          data-hc-range="${k}" data-hc-eid="${esc(e.entity_id)}"${dis(off)}>
        <output>${known?fmt(k,v):'—'}</output></label>`;
    }
    function choice(e,k,name,values,current,off,translate=mode) {
      if (!Array.isArray(values)||!values.length) return '';
      const opts=[...new Set(values)];
      const text=x=>String(translate(x)??x);
      const compact=opts.length<=5&&opts.every(v=>text(v).length<=5);
      const body=compact?chips(opts.map(v=>key(e,k,text(v),off,v,v===current)).join(''),'hc-options'):
        `<select class="inp" aria-label="${esc(name)}" ${target(e,k)}${dis(off)}>
          ${opts.includes(current)?'':'<option disabled selected>请选择</option>'}
          ${opts.map(v=>`<option value="${esc(JSON.stringify(v))}"${v===current?' selected':''}>${esc(text(v))}</option>`).join('')}
        </select>`;
      return `<div class="hc-dsec"><div class="hc-dlbl"><span>${esc(name)}</span></div>${body}</div>`;
    }
    function basic(e,c,s) {
      const d=e.domain, a=attrs(e), off=!available(s,e), u=tempUnit(e);
      if (!e.controllable || passive.has(d)) return '';
      if (e.unavailable || e.missing) return '';
      if (d==='climate') {
        const {indoor,pm,grade}=M.climateSensors(c);
        const ct=num(a.current_temperature)?a.current_temperature+u:indoor?readout(indoor):'';
        const pm25=[pm,grade].filter(Boolean).map(readout).join(' ');
        const range=M.isRange(e);
        const {lo,hi,step}=M.climateRange(e);
        const modes=[...new Set(M.allowedModes(e))];
        const detail=(k,v)=>v?`<div class="hc-m"><span>${k}</span><b>${esc(v)}</b></div>`:'';
        const top=detail('室内温度',ct)+detail('PM2.5',pm25);
        return (top?`<div class="hc-metrics">${top}</div>`:'')+(range?note('设定区间 '+a.target_temp_low+' – '+a.target_temp_high+u):
          adjust(e,'set_temperature','设定温度',a.temperature,lo,hi,step,u,off||!e.is_on||e.state==='fan_only'))+
          chips(modes.map(m=>key(e,'set_hvac_mode',mode(m),off,m,e.state===m)).join(''),'hc-hvac');
      }
      if (d==='light') {
        const b=num(a.brightness)?clamp(Math.round(100*a.brightness/255),1,100):null;
        const show=Array.isArray(a.rgb_color)&&['hs','rgb','rgbw','rgbww','xy'].includes(a.color_mode);
        const rgb=show?a.rgb_color.slice(0,3).map(v=>clamp(Math.round(+v)||0,0,255)).join(','):'';
        const info=[!show && num(a.color_temp_kelvin)?Math.round(a.color_temp_kelvin)+' K':'', a.effect].filter(x=>x&&!/^(off|none)$/i.test(x)).join(' · ');
        if (!e.is_on) return has(e,'light_kelvin')?`<div class="hc-spec" aria-hidden="true"></div>`:'';
        return (show||info?`<div class="hc-note">${show?`<i class="hc-dot" style="--dot:rgb(${rgb})"></i>彩色 `:''}${esc(info)}</div>`:'')+
          (b==null?'':slider(e,'set_brightness','亮度',b,1,100,1,off));
      }
      if (d==='cover') {
        const pos=num(a.current_position)?clamp(Math.round(a.current_position),0,100):null;
        const moving=['opening','closing'].includes(e.state);
        return (pos!=null?`<div class="hc-prog-wrap"><div class="hc-prog-lbl"><span>开合度</span><b>${pos}%</b></div><div class="hc-prog"><i style="width:${pos}%"></i></div></div>`:'')+
          chips((supports(e,1)?key(e,'turn_on','打开',off||e.state==='opening'||(!moving&&pos===100)):'')+
            (supports(e,8)?key(e,'stop','停止',!available(s,e,'stop')):'')+
            (supports(e,2)?key(e,'turn_off','关闭',off||e.state==='closing'||(!moving&&pos===0)):''));
      }
      if (d==='fan') {
        const steps=M.fanSpeeds(e),cur=steps.length&&num(a.percentage)&&a.percentage>0?steps.reduce((x,y)=>Math.abs(x-a.percentage)<=Math.abs(y-a.percentage)?x:y):-1;
        const pm=c.members.find(x=>M.cls(x)==='pm25'&&!x.unavailable);
        return note([pm?'PM2.5 '+readout(pm):'',e.is_on&&mode(a.preset_mode),e.is_on&&has(e,'fan_oscillate')&&typeof a.oscillating==='boolean'?(a.oscillating?'摇头中':'定向送风'):''].filter(Boolean).join(' · '))+
          chips(steps.map((v,i)=>key(e,'set_percentage',(steps.length===2?'低高':'低中高')[i]+'速',off||!e.is_on,v,!!e.is_on&&v===cur)).join(''));
      }
      if (d==='water_heater'||d==='humidifier'){
        const h=d==='humidifier',unit=h?'%':u,cur=h?a.current_humidity:a.current_temperature;
        const {lo,hi,step,value}=M.limits(e);
        return note(num(cur)?'当前 '+cur+unit:'')+adjust(e,h?'set_humidity':'set_temperature',h?'目标湿度':'设定水温',value,lo,hi,step,unit,off||e.state==='off');
      }
      if (d==='vacuum') {
        return note([a.fan_speed?'吸力 '+mode(a.fan_speed):'',num(a.battery_level)?'电量 '+Math.round(a.battery_level)+'%':''].filter(Boolean).join(' · '))+
          chips((supports(e,8192)?key(e,'turn_on',e.state==='paused'?'继续':'清扫',off||e.state==='cleaning'):'')+
            (supports(e,4)?key(e,'pause','暂停',off||!['cleaning','returning'].includes(e.state)):'')+
            (supports(e,16)?key(e,'turn_off','回充',off||['docked','returning'].includes(e.state)):''));
      }
      if (d==='media_player') {
        const stop=off||e.state==='off',playing=e.state==='playing';
        const play=a.supported_features!=null&&supports(e,playing?1:16384);
        const step=a.supported_features!=null&&supports(e,1024);
        return note([a.media_title||a.source,a.media_artist].filter(Boolean).join(' · '))+
          chips((has(e,'media_previous')?key(e,'media_previous','上一首',stop):'')+
            (play?key(e,'media_play_pause',playing?'暂停':'播放',stop):'')+
            (has(e,'media_next')?key(e,'media_next','下一首',stop):''))+
          (has(e,'media_volume')?slider(e,'media_volume','音量',num(a.volume_level)?Math.round(a.volume_level*100):null,0,100,1,stop):
            step?chips(key(e,'volume_down','音量 −',stop)+key(e,'volume_up','音量 +',stop)):'');
      }
      if (setting(e)) {
        const k=d+'_value';
        if (!has(e,k)) return note('此设置只读');
        if (d.endsWith('select')) return choice(e,k,label(e),a.options,e.state,off,x=>x);
        return adjust(e,k,'目标值',e.state,+a.min,+a.max,+(a.step??1),a.unit_of_measurement||'',off);
      }
      if (d==='button'||d==='script') return chips(key(e,d==='script'?'turn_on':'press',d==='script'?'执行脚本':label(e),off));
      return '';
    }
    function extras(e,s) {
      const d=e.domain,a=attrs(e),off=!available(s,e);
      if (!e.controllable||e.unavailable||e.missing||passive.has(d)) return '';
      const stop=off||(offOnly.has(d)&&e.state==='off');
      const opts=(k,title,values,current,translate=mode)=>has(e,k)?choice(e,k,title,values,current,stop,translate):'';
      let html='';
      if (d==='climate') {
        if (M.isRange(e)) {
          const {lo,hi}=M.climateRange(e),step=num(a.target_temp_step)&&a.target_temp_step>0?+a.target_temp_step:1;
          const input=(name,value)=>`<label>${name}<input type="number" class="inp" step="${step}" min="${lo}" max="${hi}" value="${+value}"${dis(stop)}></label>`;
          html+=`<div class="hc-pair">${input('下限 '+tempUnit(e),a.target_temp_low)}${input('上限 '+tempUnit(e),a.target_temp_high)}
            ${key(e,'climate_range','应用',stop)}</div>`;
        }
        html+=choice(e,'set_fan_mode','风速',M.options(e,'fan_mode'),a.fan_mode,stop);
        html+=choice(e,'set_swing_mode','摆风',M.options(e,'swing_mode'),a.swing_mode,stop);
        html+=opts('climate_swing_h','左右摆风',a.swing_horizontal_modes,a.swing_horizontal_mode);
        html+=opts('climate_preset','温控预设',a.preset_modes,a.preset_mode);
        if (has(e,'climate_humidity')) html+=slider(e,'climate_humidity','目标湿度',a.humidity,
          num(a.min_humidity)?Math.max(0,Math.ceil(a.min_humidity)):30,num(a.max_humidity)?Math.min(100,Math.floor(a.max_humidity)):99,1,stop);
      }
      if (d==='light') {
        if (!num(a.brightness)||!e.is_on) {
          if (num(a.brightness)||a.supported_color_modes?.some(x=>!['onoff','unknown'].includes(x)))
            html+=slider(e,'set_brightness','亮度',a.brightness>0?Math.round(100*a.brightness/255):null,1,100,1,stop);
        }
        if (has(e,'light_kelvin')) html+=slider(e,'light_kelvin','色温',a.color_temp_kelvin,Math.ceil(a.min_color_temp_kelvin),Math.floor(a.max_color_temp_kelvin),1,stop);
        if (has(e,'light_rgb')) {
          const cur=a.rgb_color;
          html+=`<div class="hc-dsec"><div class="hc-dlbl">灯光颜色</div><div class="hc-swatches">${colors.map(([r,g,b,n])=>{
            const rgb=[r,g,b],active=cur&&rgb.every((v,i)=>Math.abs(v-cur[i])<=18);
            return `<button type="button" aria-label="${n}色" aria-pressed="${!!active}" style="--sw:rgb(${rgb})" ${target(e,'light_rgb')} data-hc-opt="[${rgb}]"${dis(stop)}></button>`;
          }).join('')}</div></div>`;
        }
        html+=opts('light_effect','灯效',a.effect_list,a.effect,x=>x);
        if (!e.is_on&&html) html=note('调整亮度、颜色或灯效会开灯。')+html;
      }
      if (d==='cover') {
        if (has(e,'cover_position')){
          html+=slider(e,'cover_position','开合度',a.current_position,0,100,1,stop);
          html+=chips([0,25,50,75,100].map(v=>key(e,'cover_position',v===0?'全关':v===100?'全开':v+'%',stop,v,a.current_position===v)).join(''),'hc-hvac');
        }
        if (has(e,'cover_tilt')) html+=slider(e,'cover_tilt','叶片角度',a.current_tilt_position,0,100,1,stop);
      }
      if (d==='fan') {
        if (num(a.percentage_step)&&a.percentage_step>0&&a.percentage_step<=25&&supports(e,1)){
          const st=Math.max(1,Math.round(a.percentage_step)),unit=100%st===0?st:1;
          html+=slider(e,'set_percentage','风速',a.percentage,unit,100,unit,stop);
        }
        html+=opts('fan_oscillate','摇头',[true,false],a.oscillating,v=>v?'开':'关');
        html+=opts('fan_preset','模式',a.preset_modes,a.preset_mode);
        html+=opts('fan_direction','风向',['forward','reverse'],a.direction);
      }
      if (d==='media_player') {
        if (has(e,'media_seek')) html+=slider(e,'media_seek','进度',a.media_position,0,Math.floor(a.media_duration),1,stop);
        const switches=[['media_mute','静音','is_volume_muted'],['media_shuffle','随机播放','shuffle']]
          .filter(([k])=>has(e,k)).map(([k,t,aKey])=>key(e,k,t+(a[aKey]?' · 开':' · 关'),stop,!a[aKey],!!a[aKey]));
        html+=chips(switches.join(''));
        html+=opts('media_repeat','循环模式',['off','one','all'],a.repeat);
        html+=opts('media_source','输入源',a.source_list,a.source,x=>x);
        html+=opts('media_sound','声音模式',a.sound_mode_list,a.sound_mode,x=>x);
      }
      if (d==='water_heater') html+=opts('heater_mode','加热模式',a.operation_list,a.operation_mode||e.state);
      if (d==='humidifier') html+=opts('humidifier_mode','运行模式',a.available_modes,a.mode);
      if (d==='vacuum') {
        html+=opts('vacuum_power','清扫吸力',a.fan_speed_list,a.fan_speed);
        if (supports(e,8)) html+=chips(key(e,'stop','停止清扫',stop||['docked','idle'].includes(e.state)));
        if (has(e,'vacuum_area')) html+=note('在联想屏上可以选择清扫房间。');
      }
      return html;
    }
    function branch(e,c,s){
      const name=label(e), title=`<div class="hc-br"><span>${esc(name)}<small>${esc(readout(e))}</small></span>${power(e,name,s)}</div>`;
      if (!e.controllable) return title;
      if (e.domain==='button') return chips(key(e,'press',name,!available(s,e)));
      return `<section class="hc-sub">${title}${basic(e,c,s)}${extras(e,s)}</section>`;
    }
    function contents(c,s,open){
      const e=c.primary,d=e.domain;
      const sensors=readouts(c);
      const actuators=c.members.filter(x=>x.controllable);
      const mediaKeys=actuators.filter(x=>x.domain==='button' && c.groupKind==='media');
      const isRemote=mediaKeys.includes(e);
      const sub=actuators.filter(x=>(c.separate||x!==e)&&!mediaKeys.includes(x)&&
        !(d==='climate'&&!c.separate&&!e.unavailable&&x.domain==='switch'&&/^(电源|开关机状态|开关机)$/.test(M.raw(x))));
      const switches=c.separate&&sub.every(x=>x.domain==='switch');
      const faceSwitches=switches&&!sensors.length?sub.slice(0,2):[];
      const primary=c.separate||isRemote?'':basic(e,c,s);
      const showMetrics=(!primary||sensors.some(warning))&&sensors.length>0;
      const visible=showMetrics?sensors.slice(0,2):[];
      const moreSensors=sensors.filter(x=>!visible.includes(x));
      const extraAct=sub.filter(x=>!faceSwitches.includes(x));
      const duplicates=x=>{
        if (e.domain!=='media_player'||e.unavailable||e.missing) return false;
        const name=M.remoteKey(x);
        const playable=e.state!=='off'&&attrs(e).supported_features!=null;
        if (playable&&e.state==='playing'&&supports(e,1)&&/^(暂停|pause)$/i.test(name)) return true;
        if (playable&&e.state!=='playing'&&supports(e,16384)&&/^(播放|play)$/i.test(name)) return true;
        if (playable&&has(e,'media_previous')&&/^(上一首|上一曲|previous)$/i.test(name)) return true;
        if (playable&&has(e,'media_next')&&/^(下一首|下一曲|next)$/i.test(name)) return true;
        return playable&&!has(e,'media_volume')&&supports(e,1024)&&/^(音量[加减+-]|volume[ _-](up|down))$/i.test(name);
      };
      const media=chips(mediaKeys.filter(x=>!duplicates(x)).map(x=>key(x,'press',label(x),!available(s,x))).join(''));
      let face=primary+metrics(visible)+faceSwitches.map(x=>branch(x,c,s)).join('')+(isRemote?media:'');
      let drawer='';
      if (open) {
        const aux=extraAct.map(x=>branch(x,c,s)).join('');
        drawer=(c.separate?'':extras(e,s))+(isRemote?'':media)+aux+metrics(moreSensors);
        if (d==='camera') drawer+=note('摄像头仅在本机屏幕上按需取图。');
        if (c.down) drawer=note('设备离线，恢复连接后可操作。')+drawer;
        if (c.statusUnknown) drawer=note('尚未收到门锁状态，无法判断是否上锁。')+drawer;
      }
      const expand=extraAct.length||(!isRemote&&media)||moreSensors.length||(!c.separate&&(
        e.panel_controls?.some(k=>!['media_previous','media_next','media_volume'].includes(k)&&!k.endsWith('_value'))||
        (d==='climate'&&(attrs(e).fan_modes?.length||attrs(e).swing_modes?.length))||
        d==='camera'||d==='vacuum'||(d==='fan'&&attrs(e).percentage_step<=25)||(d==='light'&&!e.is_on&&attrs(e).supported_color_modes?.some(x=>x!=='onoff'))));
      const caption=c.separate&&extraAct.length?'分路控制 · '+c.channels.length:
        c.groupKind==='media'&&expand?'遥控器':d==='light'&&expand&&M.lightLabels(e).length?
          M.lightLabels(e).slice(0,3).join(' · '):expand?'更多功能':'';
      return {face,drawer,caption};
    }
    return {contents,power};
  }
  function command(el){
    const k=el.dataset.hcRange||el.dataset.hcAct;
    const data={entity_id:el.dataset.hcEid,action:k};
    let v;
    if (el.matches('input[type="range"]')) v=scale(k,+el.value);
    else if (el.matches('select')) v=JSON.parse(el.value);
    else if (el.dataset.hcOpt!=null) v=JSON.parse(el.dataset.hcOpt);
    else if (k==='climate_range'){
      const inputs=[...el.closest('.hc-pair').querySelectorAll('input')];
      if (inputs.some(i=>!i.value||!i.checkValidity())) throw Error('请按空调支持的范围和步长填写温度');
      v=inputs.map(x=>+x.value);
      if (v.length!==2||v[0]>=v[1]) throw Error('温度下限需要低于上限');
    }
    if (v!==undefined) {
      const field=({set_hvac_mode:'hvac_mode',set_temperature:'temperature',set_percentage:'percentage',set_brightness:'brightness_pct'})[k]||'option';
      data[field]=v;
    }
    return data;
  }
  window.tsHaControls={create,available,fmt,command};
})();
