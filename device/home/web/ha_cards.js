/* The details sheet, the device groups and swiping between pages. The cards are drawn in ha_faces.js.
   Commands always target one of the selected, original HA rows. */
(() => {
  'use strict';
  const R=window.tsHaRecipes;
  const unknown=R.matcher('unknown');
  const {typeOf,modeText,number,attrs,tempUnit,setting,raw,isAux,label,cls,lowBattery,trends,warning,pack,readout,
    shortNumber,ago,allowedModes,options,climateRange,isRange,climateSensors,isOn,isRunning,needsAttention,hasRemote,
    statusHint,supports,nextStep}=window.tsHaModel;

  // The request behind a key. Anything the device does not offer, or already has, is dropped.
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
    return null;
  }

  window.makeHaCards=function({page,esc,line,icons,locked,online,slow,waiting,fill,ask}) {
    const faces=window.makeHaFaces({esc,line,icons,locked,online,slow,waiting});
    const {glyph,unit,cmd,toggle,split,modeKeys,titleOf,markOf}=faces;
    const veil=document.createElement('div');
    veil.id='hcOverlay'; veil.hidden=true;
    veil.innerHTML=`<section id="hcSheet" role="dialog" aria-modal="true" aria-labelledby="hcTitle">
      <header><span id="hcMark" class="hc-ico"></span><div><h2 id="hcTitle"></h2><small id="hcSub"></small></div>
      <div id="hcPower"></div><button data-hc="close" aria-label="关闭">${glyph('close')}</button></header>
      <div id="hcContent"></div></section>`;
    page.append(veil);
    const at=id=>veil.querySelector(id), body=at('#hcContent'), title=at('#hcTitle');
    let sheet=null, lastCards=[], down=false, late=0;
    const fx=window.makeHaFeatures({esc,body,locked,label,unit,ask,refresh:()=>refresh(lastCards)});
    const scrub=window.tsHaScrub(body,{paint:fx.touch,commit:el=>fx.commit(el),cancel:()=>refresh(lastCards)});
    // New data never replaces a key or a slider under a finger.
    veil.addEventListener('pointerdown',()=>{down=true;clearTimeout(late);},true);
    const lift=()=>{
      if (!down) return;
      down=false;
      late=setTimeout(()=>{if (!down) refresh(lastCards);},120);
    };
    for (const type of ['pointerup','pointercancel','blur']) window.addEventListener(type,lift,true);
    function hide(restore=true) {
      if (!sheet) return;
      const focus=sheet.trigger;
      clearTimeout(late); down=false; scrub.drop();
      fx.stop(); fx.resetEdits(); lastCards=[]; sheet=null; veil.hidden=true; fill(body,'');
      if (restore && focus?.isConnected) focus.focus({preventScroll:true});
    }

    function dial(e,room) {
      const a=attrs(e), {lo,hi}=climateRange(e), arc='M38.38 141.62 A73 73 0 1 1 141.62 141.62';
      const level=100*Math.max(0,Math.min(1,(+a.temperature-lo)/(hi-lo||1)));
      return `<div class="hc-round">${cmd(e,'cooler',icons.minus,!nextStep(e,'cooler'),null,'降低温度')}
        <div class="hc-dial" role="img" aria-label="${esc('设定温度 '+a.temperature+tempUnit(e))}"><svg viewBox="0 0 180 158" aria-hidden="true">
        <path class="hc-track" pathLength="100" d="${arc}"/><path pathLength="100" stroke-dasharray="${level} 100" d="${arc}"/></svg>
        <span>设定温度<b>${split(a.temperature+tempUnit(e))}</b>${room?'室内 '+esc(room):''}</span></div>
        ${cmd(e,'warmer',icons.add,!nextStep(e,'warmer'),null,'提高温度')}</div>`;
    }
    function climate(c,e) {
      const a=attrs(e), u=tempUnit(e), off=e.state==='off', {indoor}=climateSensors(c);
      const room=number(a.current_temperature)?shortNumber(a.current_temperature,u)+u:indoor&&!indoor.unavailable?readout(indoor):'';
      const choose=(k,name)=>{
        const list=options(e,k);
        if (!list.length) return '';
        const keys=`<div class="hf-options">${list.map(v=>cmd(e,k+':'+v,esc(modeText(v)),off,a[k]===v)).join('')}</div>`;
        return list.length>6?fx.fold(k,name,modeText(a[k])||'选取',keys):fx.row(name,keys);
      };
      return `<div class="hc-panel" data-hvac="${esc(e.state)}" ${unit(e)}>${isRange(e)||!number(a.temperature)?
        room?`<p class="hc-note">室内 ${esc(room)}</p>`:'':dial(e,room)}${modeKeys(e)}</div>
        <div class="hf-controls" ${unit(e)}>${choose('fan_mode','风速')}${choose('swing_mode','摆风')}</div>`;
    }
    function media(c,e) {
      const a=attrs(e), player=e.domain==='media_player', known=a.supported_features!=null, off=['off','standby'].includes(e.state);
      const order=['开机','关机','播放','暂停','上一首','下一首','音量减','音量加'];
      const place=x=>{const i=order.findIndex(k=>label(x).startsWith(k));return i<0?order.length:i;};
      const keys=c.members.filter(x=>x.domain==='button').sort((x,y)=>place(x)-place(y))
        .map(x=>`<div ${unit(x)}>${cmd(x,'main',esc(label(x)))}</div>`);
      const has=re=>hasRemote(c,re);
      let html='';
      if (player && !e.unavailable) {
        const now=[a.media_title,a.media_artist].filter(Boolean).join(' · ');
        if (now && !off) html+=`<p class="hc-now">${esc(now)}</p>`;
        const playing=e.state==='playing';
        const play=known && !off && supports(e,playing?1:16384) && !has(playing?/^(暂停|播放暂停|pause|play pause)$/i:/^(播放|播放暂停|play|play pause)$/i)
          ? cmd(e,'media_play_pause',glyph(playing?'pause':'play'),false,null,playing?'暂停':'播放'):'';
        html+=fx.transport(e,play,has,glyph);
        if (known && supports(e,1024) && !e.panel_controls?.includes('media_volume')) {
          if (!has(/^(音量[减-]|volume down)$/i)) keys.push(cmd(e,'volume_down',glyph('quieter')+'音量减',off));
          if (!has(/^(音量[加+]|volume up)$/i)) keys.push(cmd(e,'volume_up',glyph('louder')+'音量加',off));
        }
      }
      return `<div ${unit(e)}>${html}${keys.length?`<div class="hc-keys">${keys.join('')}</div>`:''}</div>`;
    }
    // The large controls of one function.
    function block(c,e) {
      const d=e.domain, panel=html=>html?`<div class="hc-panel" ${unit(e)}>${html}</div>`:'';
      if (d==='climate') return climate(c,e);
      if (d==='media_player') return media(c,e);
      if (d==='cover') {
        const {face,ctl}=faces.cover(e);
        return panel(face+(ctl.includes('data-command')?ctl:''));
      }
      if (d==='fan') {
        const keys=faces.speedKeys(e).html;
        return panel(keys && fx.row('风速',keys));
      }
      if (d==='water_heater'||d==='humidifier') return panel(faces.tank(e).face);
      return d==='vacuum'?panel(faces.vacuumKeys(e)+
        (supports(e,8)?`<div class="hc-modes">${cmd(e,'stop','停止清扫',['docked','idle'].includes(e.state))}</div>`:'')):'';
    }
    function reading(e,title=titleOf(e),value=readout(e)) {
      const when=e.domain==='binary_sensor'?ago(e.since):'';
      const inner=`<span>${esc(title)}${when?`<small>${when}</small>`:''}</span><strong>${esc(value)}</strong>`;
      const look='hc-field'+(warning(e)?' hc-alert':'');
      return trends(e)?`<button class="${look} hc-history" ${unit(e)} data-view="history" aria-label="${esc(`${title} ${value}，查看趋势`)}"${
        online()?'':' disabled'}>${inner}${glyph('trend')}</button>`:`<div class="${look}" ${unit(e)}>${inner}</div>`;
    }
    function row(e) {
      const once=['button','script'].includes(e.domain), value=once?'':readout(e);
      const key=once?cmd(e,'main',e.domain==='script'?'运行':'执行'):toggle(e,label(e));
      return `<div class="hc-field" ${unit(e)}><span>${esc(label(e))}${key&&value?`<small>${esc(value)}</small>`:''}</span>${key||`<strong>${esc(value)}</strong>`}</div>`;
    }
    function detail(c) {
      const e=c.primary, single=!c.separate, remote=c.groupKind==='media', {target}=e.domain==='climate'?climateSensors(c):{};
      const spare=x=>remote && x.domain==='button' || single && x===e && e.controllable ||
        e.domain==='climate' && single && !x.missing && !e.unavailable && x.domain==='switch' && /^(电源|开关机状态|开关机)$/.test(raw(x));
      const rest=c.members.filter(x=>!spare(x)).sort((x,y)=>Number(!!warning(y))-Number(!!warning(x))||Number(y.controllable)-Number(x.controllable));
      const part=x=>{
        if (!x.controllable) return x===target && number(attrs(e).temperature)?
          (trends(x)?reading(x,'设定温度','查看趋势').replace('hc-history','hc-history hc-setpoint'):''):reading(x)+(x.domain==='sensor'?'':fx.controls(x));
        const extra=fx.controls(x);
        return setting(x)&&extra?extra:row(x)+(x.domain==='button'?'':block({...c,primary:x,members:[x],separate:false},x))+extra;
      };
      const noFeed=c.groupKind==='camera' && !c.members.some(x=>x.domain==='camera'&&!x.missing);
      const hint=c.down?'设备离线，暂时无法控制':noFeed?
        '当前仅有控制或状态。请在后台选择 HA 摄像头实体（camera.*）以查看画面。':'';
      const closed=['lock','alarm_control_panel','valve'].includes(e.domain)||c.groupKind==='lock' && !c.controllable;
      const main=single && e.controllable && !c.down?(remote && e.domain!=='media_player'?'':block(c,e))+fx.controls(e):'';
      const keys=remote && (c.down || e.domain!=='media_player')?media(c,{...e,domain:'button'}):'';
      const html=main+keys+rest.map(part).join('');
      return (hint?`<p class="hc-note">${hint}</p>`:'')+(closed?'<p class="hc-kind-note">出于安全考虑，屏端仅支持查看状态</p>':'')+
        (html||'<p class="hc-note">只有开关，没有其他可调的功能</p>');
    }

    let sections=new Map(), active='';
    const smart={
      '电量偏低':['battery',c=>c.members.some(x=>lowBattery(x)||cls(x)==='battery'&&warning(x))],
      '设备离线':['offline',c=>c.down],
      '状态缺失':['shield',c=>c.absent],
      '状态未知':['shield',c=>c.members.some(x=>x.unavailable && unknown(x.state))],
      '历史趋势':['trend',c=>c.members.some(trends)],
      '多路控制':['switch',c=>c.separate && c.members.filter(x=>x.domain===c.domain && !isAux(x)).length>1],
      '可调灯光':['sun',c=>c.domain==='light'&&(c.recipes?.has('brightnessTile')||number(attrs(c).brightness))],
    };
    function classify(groups,list,filter) {
      const selected=fn=>new R.RegistryFilter(list).where(fn).toList();
      const needs=selected(needsAttention);
      if (needs.length || filter==='需关注') groups.set('需关注',needs);
      const types=new Map();
      for (const x of list) {
        const group=typeOf(x);
        if (!types.has(group)) types.set(group,[]);
        types.get(group).push(x);
      }
      const order=items=>Math.min(...items.map(x=>R.domainOrder[x.domain]??R.domainOrder.default));
      if (types.size>1) for (const [name,items] of [...types].sort((a,b)=>order(a[1])-order(b[1])))
        groups.set('type:'+name,items);
      for (const [name,[,fn]] of Object.entries(smart)) {
        const key='find:'+name, items=selected(fn);
        if (items.length && items.length<list.length || filter===key) groups.set(key,items);
      }
    }
    // Rooms stand in the open, everything else behind one key.
    function filters(groups,filter) {
      sections=groups;active=filter;
      const keys=[...groups.keys()], total=groups.get('全部').length;
      const tabs=keys.filter(k=>['常用','全部'].includes(k)||k.startsWith('room:') && groups.get(k).length<total);
      const kind=/^(type|find):/.test(filter)?filter.slice(5):'';
      return {tabs:tabs.map(k=>`<button data-filter="${esc(k)}" aria-pressed="${k===filter}">${esc(k.replace(/^room:/,''))}</button>`).join(''),
        kinds:keys.some(k=>/^(type|find):/.test(k))?`<button data-hc="types" aria-pressed="${!!kind}">${glyph('filter')}<span>${esc(kind||'分类')}</span></button>`:''};
    }
    function groupList() {
      const section=(prefix,heading)=>{
        const choices=[...sections].filter(([k])=>k.startsWith(prefix));
        if (!choices.length) return '';
        const rooms=prefix==='room:';
        return `<h3 class="hc-group-label">${heading}</h3><div class="hc-choices">${choices.map(([k,items])=>{
          const name=k.slice(5), on=items.filter(isRunning).length, first=items[0];
          return `<button data-filter="${esc(k)}" aria-pressed="${k===active}">${glyph(rooms?'floor':prefix==='find:'?smart[name][0]:first?.groupKind||'sensor')}
            <span>${esc(name)}${rooms && on?`<small>${on} 台开着</small>`:''}</span><small>${items.length}</small></button>`;
        }).join('')}</div>`;
      };
      return section('room:','区域')+section('find:','功能和状态')+section('type:','设备类型');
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
    function head(name,sub,mark,power='',look='') {
      title.textContent=name;
      at('#hcSub').textContent=sub; at('#hcSub').hidden=!sub;
      fill(at('#hcMark'),mark); at('#hcMark').className='hc-ico '+look;
      fill(at('#hcPower'),power);
    }
    function refresh(cards) {
      if (!sheet) return;
      lastCards=cards;
      if (down || scrub.active()) return;
      if (sheet.tab==='types') {
        head('设备分类','',glyph('filter'));
        fill(body,groupList());
        return;
      }
      const c=cards.find(x=>x.entity_id===sheet.id);
      if (!c || !online()) return hide(false);
      const e=c.primary, single=!c.separate && !c.down && !e.unavailable, place=c.area.split(' · ').pop();
      const word=e.controllable && !setting(e) && !['button','script'].includes(e.domain) && !c.separate?readout(e):'';
      head(c.name,[c.name.includes(place)?'':place,statusHint(c)||word].filter(Boolean).join(' · '),glyph(markOf(c)),
        single?`<div ${unit(e)}>${toggle(e,c.name)}</div>`:'',c.alert?'bad':isOn(c)?'on':'');
      Object.assign(at('#hcSheet').dataset,{kind:c.groupKind,hvac:e.domain==='climate'?e.state:''});
      if (fx.keepView(c)) return;
      const y=body.scrollTop;
      fx.repaint(()=>fill(body,detail(c)));
      body.scrollTop=y;
    }
    function show(btn,cards) {
      const k=btn.dataset.hc;
      if (k==='close') { hide();return; }
      if (!online() && k!=='types') return;
      const id=btn.closest('[data-unit]')?.dataset.unit;
      const card=cards.find(c=>c.members.some(x=>x.entity_id===id));
      down=false;
      fx.stop();
      sheet={id:sheet?.id||card?.entity_id,tab:k,trigger:sheet?.trigger||btn};
      veil.hidden=false;
      refresh(cards);
      if (sheet && ['trend','camera'].includes(k)) {
        const kind=k==='trend'?'history':k;
        const item=card?.members.find(x=>x.entity_id===(k==='trend'?btn.dataset.sensor:id));
        if (item) fx.view(kind,item);
      }
      body.scrollTop=0;
      at('[data-hc=close]').focus({preventScroll:true});
    }
    veil.addEventListener('click',ev=>{if (ev.target===veil)hide();});
    return {art:faces.art,pack,classify,browse,action:(e,k)=>k.startsWith('fx:')?fx.action(e,k):action(e,k),draw:faces.draw,filters,show,refresh,hide,
      local:fx.local,op:fx.op,clearEdited:fx.clearEdited,stopView:fx.stop,scope:()=>sheet?veil:null};
  };
})();
