/* Live state for the active HA console. Discovery and layout drafts are never control targets. */
(() => {
  'use strict';
  const M=window.tsHaModel;
  const normalUrl=x=>String(x||'').trim().replace(/\/+$/,'').toLowerCase();
  function receive(s,status) {
    const values=Array.isArray(status?.entities)?status.entities:[];
    s.liveIds.clear();
    s.updatedAt=Number(status?.updated_at)||0;
    for (const e of values) {
      if (!s.savedEntities.has(e.entity_id)) continue;
      s.liveIds.add(e.entity_id);
      s.liveById[e.entity_id]=e;
    }
    s.liveConnected=!!s.enabled && !!status?.connected && !status.stale && s.liveIds.size>0;
    s.liveError=s.liveConnected?'':status?.error||'';
    s.received=performance.now();
    s.receivedWall=Date.now();
  }
  function confirmMessage(e,payload,verb) {
    const k=payload.action;
    if (!M.needsConfirm(e,k)) return '';
    const who=[e.device?.area,e.device?.name,e.device?.alias||e.friendly_name||e.name||e.entity_id].filter(Boolean);
    const name=[...new Set(who)].join(' · ');
    if (e.domain==='cover'){
      const what=k==='turn_on'?'打开':k==='turn_off'?'关闭':
        (k==='cover_tilt'?'叶片角度':'开合度')+'调到 '+payload.option+'%';
      return `请确认门口安全。将「${name}」${what}？`;
    }
    if (M.setting(e)) return `将「${name}」设为「${payload.option}${M.attrs(e).unit_of_measurement||''}」？可能触发自动化。`;
    if (e.domain==='scene') return `执行场景「${name}」？可能同时改变多台设备的状态。`;
    return `确认执行「${name}」${verb&&verb!==name?' · '+verb:''}？`;
  }
  function mount(root,s,{active,api,toast,sync,paint,redraw,view,picker,load}) {
    let timer=0,poll=null,needsRefresh=false,failures=0,command=0;
    const turns=[];                              // commands waiting for the running one
    const shown=()=>active()&&s.tab==='console'&&!document.hidden&&root.getClientRects().length>0;
    const ready=()=>s.loaded&&s.enabled&&s.url&&s.tokenSet&&s.savedEntities.size&&!s.dirty&&!s.rawDirty&&!s.clearToken;
    const busy=()=>s.busy||view.interacting();
    const updates=M.followChanges({
      request:(cursor,signal)=>api('api/ha?watch='+cursor,{signal,timeout:15000,noEtag:true}),
      active:()=>shown()&&ready(),
      busy:()=>!!poll||busy(),
      refresh:()=>refresh(true,true)
    });
    const age=()=>Math.max(performance.now()-(s.received??0),Date.now()-(s.receivedWall??Date.now()));
    const expired=()=>!s.liveConnected||age()>=20000;
    function guard(){
      if (s.liveConnected&&age()>=45000) {
        fail('状态已过期，正在重新确认。');
        sync();view.clearTyping();view.render();
      }
    }
    function later(ms=20000) {
      clearTimeout(timer);
      if (!shown()||!ready()) return;
      timer=setTimeout(()=>{
        if (!shown()||!ready()) return;
        if (!s.busy) guard();
        if (busy()) return later(1600);
        refresh(true);
      },ms);
    }
    function stop(leave=true){
      if (leave) {
        updates.stop();
        view.flush();                            // the last taps still go out
        // A server without a live feed can change even during a short tab switch.
        if (s.loaded && ready()) needsRefresh=true;
      }
      clearTimeout(timer);
      if (poll && s.busy==='live') { s.busy=''; sync(); }
      poll?.abort();
      poll=null;
    }
    function kick(){
      if (!shown()||!ready()) return stop();
      updates.start();
      if (!s.busy) guard();
      if (busy()) return later(1500);
      if (expired()||needsRefresh) return refresh(true);
      later();
    }
    function fail(msg){
      s.liveConnected=false;s.liveIds.clear();
      s.liveError=msg||'连接中断，已暂停控制。';
      failures=Math.min(failures+1,3);
    }
    async function refresh(quiet=false, fromChange=false) {
      if (!active()||!ready()||s.busy||poll) return;
      if (quiet&&!shown()) return;
      clearTimeout(timer);
      const controller=poll=new AbortController();
      let reloadAfter=false;
      if (!quiet){
        s.busy='live';
        view.clearTyping();
        sync();view.render();
      }
      try {
        const j=await api('api/ha?refresh='+(fromChange?'sync':'1'),{signal:controller.signal,timeout:28000});
        if (!active()||poll!==controller||s.dirty||s.rawDirty) return;
        if (typeof j.enabled!=='boolean'||typeof j.url!=='string'||!Array.isArray(j.entities))
          throw new Error('设备状态不完整，请重新读取。');
        if (j.enabled!==s.enabled || normalUrl(j.url)!==normalUrl(s.url) ||
            (j.revision && s.revision && j.revision!==s.revision) ||
            (Array.isArray(j.entities)&&JSON.stringify(j.entities)!==JSON.stringify(s.entities))) {
          fail('本屏设置有变动，正在重新读取。');
          reloadAfter=true;
          return;
        }
        if (quiet&&busy()) {needsRefresh=true;return;}
        needsRefresh=false;
        receive(s,j.status);
        updates.seen(j.watch);
        if (s.liveConnected) failures=0;
        else fail(s.liveError||'未能确认设备状态，已暂停控制。');
        if (!quiet) toast(s.liveConnected?'已刷新设备状态':s.liveError);
      } catch(e) {
        if (!active()||controller.signal.aborted||poll!==controller) return;
        fail('未能刷新状态，已暂停控制。');
        if (!quiet) toast(e.message||s.liveError);
      } finally {
        if (active()&&poll===controller) {
          poll=null;
          if (!quiet) s.busy='';
          if (!s.dirty&&!s.rawDirty&&(!quiet||!busy()||!s.liveConnected)){
            sync();view.render(quiet);
            if (!quiet||s.tab==='layout') paint();
          }
          if (reloadAfter) {reloadAfter=false;needsRefresh=false;load();}
          else later(needsRefresh?1600:!s.liveConnected?Math.min(30000,4000*2**Math.max(0,failures-1)):20000);
        }
      }
    }
    // how: '' asks and reports · 'quiet' the control itself shows the result · 'wish' comes back later
    // when something is running (null) · 'leaving' the page is going away, nobody waits for the answer.
    async function send(payload,hint='',how=''){
      const eid=payload.entity_id;
      const body=()=>s.revision?{...payload,revision:s.revision}:{...payload};
      if (how==='leaving') {
        fetch('api/ha/call',{method:'POST',keepalive:true,credentials:'same-origin',
          headers:{'Content-Type':'application/json','X-TS-Admin':'1'},body:JSON.stringify(body())}).catch(()=>{});
        needsRefresh=true;
        return true;
      }
      if (how==='wish'&&s.busy) return null;
      if (age()>=45000) {guard();kick();return false;}
      const e=s.liveById[eid];
      const allowed=()=>shown()&&ready()&&!!s.liveById[eid]&&window.tsHaControls.available(s,s.liveById[eid]);
      if (!e||!allowed()) return false;
      if (root.querySelector('#haTokInp').value||normalUrl(root.querySelector('#haUrlInp').value)!==normalUrl(s.url)) return false;
      const q=confirmMessage(e,payload,hint), state=JSON.stringify(M.confirmState(e));
      const before=performance.now();
      if (q&&!window.confirm(q)) return false;
      if (q&&performance.now()-before>=30000) {toast('确认已过期，请重新操作');needsRefresh=true;kick();return false;}
      if (age()>=45000) {guard();kick();return false;}
      // One command at a time. The next one waits for its turn, "stop" does not.
      while (s.busy==='control'&&payload.action!=='stop') await new Promise(go=>turns.push(go));
      if (!allowed()||q&&JSON.stringify(M.confirmState(s.liveById[eid]))!==state) {
        if (active()) toast('设备状态有变动，这一步没有执行，请再试一次');
        return false;
      }
      stop(false);
      const ticket=++command;
      s.busy='control';
      sync();view.render(true);
      try {
        const json=body();
        if (q&&updates.supported()) json.expected=M.confirmState(e);
        const j=await api('api/ha/call',{method:'POST',json,timeout:28000});
        if (!active()||ticket!==command) return false;
        if (j.status) receive(s,j.status);
        if (j.entity?.entity_id===eid){
          const row=s.liveById[eid]={...s.liveById[eid],...j.entity};
          const idx=s.discovered.findIndex(x=>x.entity_id===eid);
          if (idx>=0) {
            Object.assign(s.discovered[idx],{state_text:row.state_text,extra:row.extra,unavailable:row.unavailable,controllable:row.controllable,is_on:row.is_on});
            picker.patch?.(row);
          }
        }
        if (!j.status&&!j.entity) fail('已发送，等待设备返回状态。');
        if (!how) toast(j.message||'操作已发送');
        needsRefresh=true;
        return true;
      } catch(err){
        if (active()&&ticket===command) {
          fail('未确认操作结果，正在核对状态。');
          needsRefresh=true;
          toast(err.message||'操作失败','error');
        }
        return false;
      } finally {
        if (active()&&ticket===command) {
          s.busy='';
          sync();view.render(true);
          if (s.tab==='layout') paint();
          if (s.tab==='pick') redraw();
          updates.start();
          later(e.domain==='cover'?2200:1050);
        }
        turns.shift()?.();
      }
    }
    const switchPage=()=>{
      if (!shown()) stop();
      else kick();
    };
    const observer=new MutationObserver(switchPage);
    for(let n=root.parentElement;n;n=n.parentElement)
      observer.observe(n,{attributes:true,attributeFilter:['hidden']});
    document.addEventListener('visibilitychange',switchPage);
    window.addEventListener('pageshow',switchPage);
    function destroy(){
      stop();observer.disconnect();view.destroy();
      while (turns.length) turns.shift()();
      document.removeEventListener('visibilitychange',switchPage);
      window.removeEventListener('pageshow',switchPage);
    }
    return {send,refresh,kick,stop,destroy,receive:(status,cursor)=>{receive(s,status);updates.seen(cursor);}};
  }
  window.tsHaLive={mount};
})();
