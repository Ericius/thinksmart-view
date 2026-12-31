/* The web remote acts on selected entities only. Device badges and grouping come from ha_model. */
(() => {
  'use strict';
  const M=window.tsHaModel;
  const {attrs, number:num, tempUnit, label, readout, warning, setting, supports, modeText:mode}=M;
  const has=(e,k)=>!!e.panel_controls?.includes(k);
  const colors=[[255,74,59,'红'],[255,146,32,'橙'],[255,226,60,'黄'],[67,211,96,'绿'],
    [28,210,218,'青'],[35,117,255,'蓝'],[148,74,255,'紫'],[255,67,153,'粉']];
  const time=n=>Math.floor(n/60)+':'+String(Math.floor(n)%60).padStart(2,'0');
  const clamp=(v,min,max)=>Math.max(min,Math.min(max,v));
  const percent=v=>num(v)?clamp(Math.round(v),0,100):null;
  const offOnly=new Set(['climate','media_player','fan','humidifier']);
  const passive=new Set(['alarm_control_panel','camera','lock','valve']);
  const acts=e=>!!e.controllable&&!passive.has(e.domain);
  const operable=c=>c.members.some(acts);
  const readouts=c=>c.members.filter(x=>!acts(x) && x.domain!=='button').sort((a,b)=>M.useful(a)-M.useful(b));
  // A running command does not lock the page: the next one waits for its turn (ha_live.js).
  function available(s,e){
    return !!(s.enabled && s.liveConnected && (!s.busy||s.busy==='control') && !s.dirty && !s.rawDirty && !s.clearToken &&
      s.savedEntities.has(e.entity_id) && e.controllable && !e.unavailable && !e.missing &&
      !passive.has(e.domain) && s.liveIds.has(e.entity_id));
  }
  const fmt=(key,n)=>key==='light_kelvin'?n+' K':key==='media_seek'?time(n):n+'%';
  const scale=(key,n)=>key==='media_volume'?n/100:n;
  const tagOf=(id,k,opt)=>[id,k,opt===undefined?'':JSON.stringify(opt)].join('|');
  function create(esc) {
    const sent=new Set();                       // buttons whose command is still on its way
    const dis=x=>x?' disabled':'';
    const target=(e,key)=>`data-hc-act="${esc(key)}" data-hc-eid="${esc(e.entity_id)}"`;
    const option=(e,k,opt)=>(opt===undefined?'':` data-hc-opt="${esc(JSON.stringify(opt))}"`)+(sent.has(tagOf(e.entity_id,k,opt))?' data-wait aria-disabled="true"':'');
    function key(e,k,txt,disabled,opt,pressed,desc=''){
      return `<button type="button" ${target(e,k)}${dis(disabled)}${option(e,k,opt)}${pressed==null?'':` aria-pressed="${!!pressed}"`}${desc?` aria-label="${esc(desc)}"`:''}>${esc(txt)}</button>`;
    }
    const chips=(body,kind='',wide=0)=>body?`<div class="hc-chips ${kind}"${wide?` style="--w:${wide}px"`:''}>${body}</div>`:'';
    const note=t=>t?`<div class="hc-note">${esc(t)}</div>`:'';
    const toggle=(e,k,on,name,off,opt)=>`<button type="button" class="plg-sw${on?' on':''}" role="switch" aria-checked="${on}" aria-label="${esc(name)}" ${target(e,k)}${option(e,k,opt)}${dis(off)}></button>`;
    // "26.4 ℃": the unit is smaller than its number. Words stay as they are.
    function figure(e) {
      const text=String(readout(e)), m=text.match(/^([+-]?\d+(?:\.\d+)?)\s*([^\d\s]\D{0,8})$/);
      return m?`${esc(m[1])}<i>${esc(m[2])}</i>`:esc(text);
    }
    function power(e,name,s) {
      const d=e.domain;
      if (!e.controllable || passive.has(d) || setting(e) || ['button','cover','vacuum','script','scene'].includes(d)) return '';
      const on=M.isOn(e);
      if (d==='media_player' && (attrs(e).supported_features==null || !supports(e,on?256:128))) return '';
      return toggle(e,on?'turn_off':'turn_on',on,(on?'关闭':'开启')+name,!available(s,e));
    }
    const meter=e=>`<div class="hc-m${warning(e)?' alert':''}"><span>${esc(label(e))}</span><b>${figure(e)}</b></div>`;
    const metrics=rows=>rows.length?`<div class="hc-metrics">${rows.map(meter).join('')}</div>`:'';
    function adjust(e,k,txt,val,lo,hi,step,unit,off) {
      if (!num(val) || !num(lo) || !num(hi) || lo>=hi || !num(step) || step<=0) return '';
      const down=M.stepped(val,-step),up=M.stepped(val,step);
      return `<div class="hc-step">${key(e,k,'−',off||down<lo||down>hi,down,null,'降低'+txt)}
        <b><small>${esc(txt)}</small>${esc(val)}<i>${esc(unit)}</i></b>
        ${key(e,k,'＋',off||up>hi||up<lo,up,null,'提高'+txt)}</div>`;
    }
    function slider(e,k,title,val,lo,hi,step,off,fill='') {
      if (!num(lo)||!num(hi)||!num(step)||hi<=lo||step<=0) return '';
      const known=num(val)&&val>=lo&&val<=hi;
      const v=known?Number(val):lo;
      return `<label class="hc-slider-row"><span>${esc(title)}</span>
        <input type="range" aria-label="${esc(label(e)+' '+title)}" min="${+lo}" max="${+hi}" step="${+step}" value="${v}"
          style="--v:${((v-lo)/(hi-lo)).toFixed(4)}${fill?';--fill:'+fill:''}" data-hc-range="${k}" data-hc-eid="${esc(e.entity_id)}"${dis(off)}>
        <output>${known?fmt(k,v):k==='set_brightness'&&!e.is_on?'关':'—'}</output></label>`;
    }
    const section=(name,body)=>`<div class="hc-dsec"><div class="hc-dlbl">${esc(name)}</div>${body}</div>`;
    function choice(e,k,name,values,current,off,translate=mode) {
      if (!Array.isArray(values)||!values.length) return '';
      const opts=[...new Set(values)];
      const text=x=>String(translate(x)??x);
      const compact=opts.length<=5&&opts.every(v=>text(v).length<=5);
      const longest=Math.max(...opts.map(v=>text(v).length));
      return section(name,compact?chips(opts.map(v=>key(e,k,text(v),off,v,v===current)).join(''),'hc-options',longest*14+16):
        `<select class="inp" aria-label="${esc(name)}" ${target(e,k)}${dis(off)}>
          ${opts.includes(current)?'':'<option disabled selected>请选择</option>'}
          ${opts.map(v=>`<option value="${esc(JSON.stringify(v))}"${v===current?' selected':''}>${esc(text(v))}</option>`).join('')}
        </select>`);
    }
    const dims=e=>num(attrs(e).brightness)||!!attrs(e).supported_color_modes?.some(x=>!['onoff','unknown'].includes(x));
    const colour=e=>{
      const a=attrs(e);
      return e.is_on&&Array.isArray(a.rgb_color)&&['hs','rgb','rgbw','rgbww','xy'].includes(a.color_mode)?
        `rgb(${a.rgb_color.slice(0,3).map(v=>clamp(Math.round(+v)||0,0,255)).join(',')})`:'';
    };
    // What the second line of a card adds to "on" or "off". HTML, already escaped.
    function remarks(e,c) {
      const d=e.domain,a=attrs(e),u=tempUnit(e),out=[];
      if (e.unavailable||e.missing||!e.controllable) return out;
      const word=x=>x&&!/^(off|none)$/i.test(x)?mode(x):'';
      const air=x=>x&&!x.unavailable&&num(x.state)&&'PM2.5 '+M.shortNumber(x.state);
      if (d==='climate') {
        const {indoor,pm}=M.climateSensors(c);
        const now=num(a.current_temperature)?a.current_temperature+u:indoor?readout(indoor):'';
        out.push(now&&'室内 '+now,air(pm));
      } else if (d==='light' && e.is_on) {
        const rgb=colour(e);
        if (rgb) return [`<i class="hc-dot" style="--dot:${rgb}"></i>彩色`,esc(word(a.effect))].filter(Boolean);
        out.push(num(a.color_temp_kelvin)&&has(e,'light_kelvin')&&M.lightWord(a.color_temp_kelvin)+' '+Math.round(a.color_temp_kelvin)+' K',word(a.effect));
      } else if (d==='cover') out.push(percent(a.current_position)>0&&percent(a.current_position)<100&&percent(a.current_position)+'%');
      else if (d==='fan') {
        const pm=c.members.find(x=>M.cls(x)==='pm25'&&!x.unavailable);
        out.push(air(pm),e.is_on&&word(a.preset_mode),e.is_on&&has(e,'fan_oscillate')&&a.oscillating===true&&'摇头中');
      } else if (d==='water_heater'||d==='humidifier') {
        const now=d==='humidifier'?a.current_humidity:a.current_temperature;
        out.push(num(now)&&'当前 '+now+(d==='humidifier'?'%':u));
      } else if (d==='vacuum') out.push(num(a.battery_level)&&'电量 '+Math.round(a.battery_level)+'%');
      else if (d==='media_player' && e.state!=='off') out.push(a.media_title||a.source,a.media_artist);
      return out.filter(Boolean).map(x=>esc(x));
    }
    // The everyday controls: one or two rows on the card itself.
    function basic(e,c,s) {
      const d=e.domain, a=attrs(e), off=!available(s,e), u=tempUnit(e);
      if (!e.controllable || passive.has(d) || e.unavailable || e.missing) return '';
      if (d==='climate') {
        const {lo,hi,step}=M.climateRange(e);
        const modes=[...new Set(M.allowedModes(e))];
        return (M.isRange(e)?note('设定区间 '+a.target_temp_low+' – '+a.target_temp_high+u):
          adjust(e,'set_temperature','设定温度',a.temperature,lo,hi,step,u,off||!e.is_on||e.state==='fan_only'))+
          chips(modes.map(m=>key(e,'set_hvac_mode',mode(m),off,m,e.state===m)).join(''),'',Math.max(...modes.map(m=>mode(m).length))*14+12);
      }
      if (d==='light') {
        const b=num(a.brightness)&&a.brightness>0?clamp(Math.round(100*a.brightness/255),1,100):null;
        return dims(e)?slider(e,'set_brightness','亮度',e.is_on?b:null,1,100,1,off,colour(e)):'';
      }
      if (d==='cover') {
        const pos=percent(a.current_position), moving=['opening','closing'].includes(e.state);
        return (has(e,'cover_position')&&!M.needsConfirm(e,'cover_position')?slider(e,'cover_position','开合度',pos,0,100,1,off):'')+
          chips((supports(e,1)?key(e,'turn_on','打开',off||e.state==='opening'||(!moving&&pos===100)):'')+
            (supports(e,8)?key(e,'stop','停止',off):'')+
            (supports(e,2)?key(e,'turn_off','关闭',off||e.state==='closing'||(!moving&&pos===0)):''));
      }
      if (d==='fan') {
        const steps=M.fanSpeeds(e),cur=steps.length&&num(a.percentage)&&a.percentage>0?steps.reduce((x,y)=>Math.abs(x-a.percentage)<=Math.abs(y-a.percentage)?x:y):-1;
        return chips(steps.map((v,i)=>key(e,'set_percentage',(steps.length===2?'低高':'低中高')[i]+'速',off||!e.is_on,v,!!e.is_on&&v===cur)).join(''));
      }
      if (d==='water_heater'||d==='humidifier'){
        const h=d==='humidifier',{lo,hi,step,value}=M.limits(e);
        return adjust(e,h?'set_humidity':'set_temperature',h?'目标湿度':'设定水温',value,lo,hi,step,h?'%':u,off||e.state==='off');
      }
      if (d==='vacuum') return chips((supports(e,8192)?key(e,'turn_on',e.state==='paused'?'继续':'清扫',off||e.state==='cleaning'):'')+
        (supports(e,4)?key(e,'pause','暂停',off||!['cleaning','returning'].includes(e.state)):'')+
        (supports(e,16)?key(e,'turn_off','回充',off||['docked','returning'].includes(e.state)):''));
      if (d==='media_player') {
        const stop=off||e.state==='off',playing=e.state==='playing',known=a.supported_features!=null;
        return chips((has(e,'media_previous')?key(e,'media_previous','上一首',stop):'')+
            (known&&supports(e,playing?1:16384)?key(e,'media_play_pause',playing?'暂停':'播放',stop):'')+
            (has(e,'media_next')?key(e,'media_next','下一首',stop):''))+
          (has(e,'media_volume')?slider(e,'media_volume','音量',num(a.volume_level)?Math.round(a.volume_level*100):null,0,100,1,stop):
            known&&supports(e,1024)?chips(key(e,'volume_down','音量 −',stop)+key(e,'volume_up','音量 +',stop)):'');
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
    // Everything else, behind the arrow of the card.
    function extras(e,s) {
      const d=e.domain,a=attrs(e),off=!available(s,e);
      if (!e.controllable||e.unavailable||e.missing||passive.has(d)) return '';
      const stop=off||(offOnly.has(d)&&e.state==='off');
      const opts=(k,title,values,current,translate=mode)=>has(e,k)?choice(e,k,title,values,current,stop,translate):'';
      const flips=list=>{
        const body=list.filter(([k])=>has(e,k)).map(([k,title,on])=>
          `<div class="hc-br"><span>${title}</span>${toggle(e,k,!!on,title,stop,!on)}</div>`).join('');
        return body?`<div class="hc-tiles">${body}</div>`:'';
      };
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
        if (has(e,'light_kelvin')) html+=slider(e,'light_kelvin','色温',a.color_temp_kelvin,Math.ceil(a.min_color_temp_kelvin),Math.floor(a.max_color_temp_kelvin),1,stop);
        if (has(e,'light_rgb')) {
          const cur=e.is_on&&a.rgb_color;
          html+=section('灯光颜色',`<div class="hc-swatches">${colors.map(([r,g,b,n])=>{
            const rgb=[r,g,b],active=cur&&rgb.every((v,i)=>Math.abs(v-cur[i])<=18);
            return `<button type="button" aria-label="${n}色" aria-pressed="${!!active}" style="--sw:rgb(${rgb})" ${target(e,'light_rgb')} data-hc-opt="[${rgb}]"${dis(stop)}></button>`;
          }).join('')}</div>`);
        }
        html+=opts('light_effect','灯效',a.effect_list,a.effect,x=>x);
        if (!e.is_on&&html) html=note('调整色温、颜色或灯效会开灯。')+html;
      }
      if (d==='cover') {
        if (has(e,'cover_position')&&M.needsConfirm(e,'cover_position')) html+=slider(e,'cover_position','开合度',a.current_position,0,100,1,stop);
        if (has(e,'cover_tilt')) html+=slider(e,'cover_tilt','叶片角度',a.current_tilt_position,0,100,1,stop);
      }
      if (d==='fan') {
        if (num(a.percentage_step)&&a.percentage_step>0&&a.percentage_step<=25&&supports(e,1)){
          const st=Math.max(1,Math.round(a.percentage_step)),unit=100%st===0?st:1;
          html+=slider(e,'set_percentage','风速',a.percentage,unit,100,unit,stop);
        }
        html+=opts('fan_preset','模式',a.preset_modes,a.preset_mode);
        html+=opts('fan_direction','风向',['forward','reverse'],a.direction);
        html+=flips([['fan_oscillate','摇头',a.oscillating]]);
      }
      if (d==='media_player') {
        if (has(e,'media_seek')) html+=slider(e,'media_seek','进度',a.media_position,0,Math.floor(a.media_duration),1,stop);
        html+=flips([['media_mute','静音',a.is_volume_muted],['media_shuffle','随机播放',a.shuffle]]);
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
    const tile=(e,s)=>{
      const name=label(e),lost=e.unavailable||e.missing;
      return `<div class="hc-br"><span>${esc(name)}${lost?`<small>${esc(readout(e))}</small>`:''}</span>${power(e,name,s)}</div>`;
    };
    function branch(e,c,s){
      const name=label(e), extra=remarks(e,c);
      const title=`<div class="hc-br"><span>${esc(name)}<small>${[esc(readout(e)),...extra].join(' · ')}</small></span>${power(e,name,s)}</div>`;
      if (!e.controllable) return title;
      if (e.domain==='button') return chips(key(e,'press',name,!available(s,e)),'hc-keys');
      return `<section class="hc-sub">${title}${basic(e,c,s)}${extras(e,s)}</section>`;
    }
    // A card without anything to operate: the most useful reading large, up to three more below it.
    function readings(c,open) {
      const rows=readouts(c), shown=open?rows:rows.slice(0,4), rest=rows.length-shown.length;
      if (!rows.length) return '';
      const [first,...more]=shown, name=label(first);
      return `<div class="hc-hero${warning(first)?' alert':''}"><b>${figure(first)}</b>${c.name.endsWith(name)?'':`<small>${esc(name)}</small>`}</div>`+
        more.map(e=>`<div class="hc-line${warning(e)?' alert':''}"><span>${esc(label(e))}</span><b>${figure(e)}</b></div>`).join('')+
        (rest?`<div class="hc-line"><span>还有 ${rest} 项</span></div>`:'');
    }
    function contents(c,s,open){
      const e=c.primary,d=e.domain;
      const hints=!open?'':(c.down?note('设备离线，恢复连接后可操作。'):'')+(c.statusUnknown?note('尚未收到门锁状态，无法判断是否上锁。'):'')+
        (d==='camera'?note('在联想屏点击“播放视频”。视频不可用时尝试快照。'):'');
      if (!operable(c)) return {remarks:[],face:readings(c,open),drawer:hints};
      const sensors=readouts(c);
      const actuators=c.members.filter(acts);
      const mediaKeys=actuators.filter(x=>x.domain==='button' && c.groupKind==='media');
      const isRemote=mediaKeys.includes(e);
      const sub=actuators.filter(x=>(c.separate||x!==e)&&!mediaKeys.includes(x)&&
        !(d==='climate'&&!c.separate&&!e.unavailable&&x.domain==='switch'&&/^(电源|开关机状态|开关机)$/.test(M.raw(x))));
      // A device with several switches shows them on the card. One with more to set waits in the details.
      const plain=x=>x.domain==='switch'||x.domain==='input_boolean';
      const tiled=list=>list.length?`<div class="hc-tiles">${list.map(x=>tile(x,s)).join('')}</div>`:'';
      const tiles=c.separate?sub.filter(x=>power(x,'',s)&&(plain(x)||!open)).slice(0,4):[];
      const rest=sub.filter(x=>!tiles.includes(x));
      const primary=c.separate||isRemote?'':basic(e,c,s);
      const visible=(!primary||sensors.some(warning))&&tiles.length<3?sensors.slice(0,2):[];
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
      const media=()=>chips(mediaKeys.filter(x=>!duplicates(x)).map(x=>key(x,'press',label(x),!available(s,x))).join(''),'hc-keys');
      const face=metrics(visible)+primary+tiled(tiles)+(isRemote?media():'');
      const drawer=!open?'':hints+(c.separate?'':extras(e,s))+(isRemote?'':media())+tiled(rest.filter(plain))+
        rest.filter(x=>!plain(x)).map(x=>branch(x,c,s)).join('')+metrics(sensors.filter(x=>!visible.includes(x)));
      return {remarks:c.separate?[]:remarks(e,c),face,drawer};
    }
    return {contents,power,sent};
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
  // Commands that set one value: the value is shown at once and quick taps become one request.
  const WISH={set_temperature:['temperature','temperature'],set_humidity:['humidity','option'],set_brightness:['brightness','brightness_pct'],
    set_percentage:['fan_pct','percentage']};
  const instant=['light','switch','input_boolean','fan','humidifier','automation'];
  function wanted(e,data) {
    if (['turn_on','turn_off'].includes(data.action)) return instant.includes(e.domain)?['on',data.action==='turn_on']:null;
    const [key,field]=WISH[data.action]||[data.action,'option'];
    return M.needsConfirm(e,data.action)?null:[key,data[field]];
  }
  window.tsHaControls={create,available,operable,readouts,fmt,command,wanted,tagOf};
})();
