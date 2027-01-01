import {mount} from './muse-art.js';
const example={scene:'stars',palette:'midnight',layout:'center',face:'light',size:'large',spacing:'regular',details:'date,weather',motion:true};
const css=`
:host{font:16px/1.54 system-ui,"Noto Sans CJK SC",sans-serif;position:fixed;inset:0;display:grid;place-items:center;z-index:3000;background:#03091bc9;color:#f6f8ff;box-sizing:border-box;padding:3%;container-type:size;text-align:left}
*{box-sizing:border-box}
[hidden]{display:none!important}
main{background:#141e32;width:min(100%,1040px);max-height:100%;border:1px solid #38445a;border-radius:24px;padding:24px;overflow:auto;overscroll-behavior:contain;box-shadow:0 20px 60px #02081756}
header,footer,.row,.buttons{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
header,.row{justify-content:space-between}header{margin-bottom:20px}
h2,h3,p{margin:0}h2{font-size:1.42em;letter-spacing:.01em}h2 i{font:600 1em system-ui;color:#ffd594;margin-right:10px}
h3{font-size:1.07em}p{font-size:.94em;color:#bdc9e0}small{color:#a9bad3;font-size:.87em}
button{appearance:none;border:1px solid transparent;border-radius:13px;font:inherit;font-weight:550;padding:10px 16px;min-height:46px;color:#f1f6ff;background:#283652;cursor:pointer;touch-action:manipulation}
button:focus-visible{outline:2px solid #e8bc78}button:active{opacity:.75}button:disabled{opacity:.44;cursor:default}
button.primary{background:#ffda9e;color:#272118}button.muted{background:transparent;border-color:#44516a}
.modes button[aria-pressed=true]{background:#435679;color:white}#enable[aria-checked=true]{background:#194a43;color:#90f4da}
.grid{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(285px,1fr);gap:25px}
#view{height:clamp(270px,48cqh,410px);background:#0a1121;display:grid;place-items:center;border-radius:16px;overflow:hidden}
#art{position:relative;overflow:hidden;border-radius:9px;background:#081632}
#label{font-size:.95em;margin:0 0 12px}.modes{display:flex;background:#0b1428;border-radius:12px;padding:3px}
.modes button{padding:6px 14px;min-height:40px;font-size:.9em;background:transparent;border-radius:10px}
aside{display:flex;flex-direction:column;gap:13px}#target{font:600 1.35em ui-monospace,monospace;color:#ffdc9c;letter-spacing:.09em}
#sample{padding:13px 15px;background:#202e49;border-radius:14px;font-size:.96em;color:#f0f4ff;user-select:text}
.rule{border-top:1px solid #35405a;padding-top:14px}
footer{margin-top:18px}#message{flex:1;min-width:180px;color:#ffda9e}
@container(max-width:790px){.grid{grid-template-columns:1fr;gap:16px}#view{height:clamp(218px,34cqh,440px)}main{padding:18px}}
@container(max-width:500px){main{padding:13px;border-radius:16px}header{margin-bottom:12px}h2{font-size:1.15em}button{padding:8px 11px}aside{gap:7px}#view{height:clamp(182px,27cqh,264px)}#sample{padding:9px 12px}footer.rule{margin-top:10px;padding:9px 0 0;position:sticky;bottom:-1px;background:#141e32;box-shadow:0 10px 0 #141e32;gap:7px}#message{flex-basis:100%}.modes button{padding:6px 10px}}
`;
let active;
export function openDesign(device=false){
  const parent=device?document.getElementById('settings'):document.body;
  if(!parent||device&&!parent.classList.contains('on'))return;
  active?.();
  const box=document.createElement('div');
  box.id='museDesignDialog';
  if(device)box.style.position='absolute';
  const root=box.attachShadow({mode:'open'});
  root.innerHTML=`<style>${css}</style><main role="dialog" aria-modal="true" aria-labelledby="title">
    <header><h2 id="title"><i>✦</i>Muse 屏保设计</h2><button id="close" class="muted">关闭</button></header>
    <div class="grid"><section>
      <div class="row" id="label"><h3 id="source">示例效果</h3>
        <div class="modes"><button id="land">横屏</button><button id="port">竖屏</button></div></div>
      <div id="view"><div id="art"></div></div>
    </section>
    <aside>
      <div class="row"><h3>接收手机设计</h3><button role="switch" id="enable" aria-checked="false" disabled>未开启</button></div>
      <p id="intro">只更改本机的 Muse 屏保。其他样式、开关和亮度保持原样。</p>
      <div class="row" id="number" hidden><small>这台屏的设计编号</small><b id="target"></b></div>
      <p id="sample">正在读取…</p>
      <div class="buttons"><button id="read">刷新草稿</button><button id="compare" hidden>看当前设计</button></div>
      <div class="buttons rule" id="history" hidden><button id="undo" class="muted">恢复上一版</button><button id="reset" class="muted">恢复默认</button></div>
      <small>使用时请手动选择「Muse 桌面」。预览中的天气是示例，实际显示本地天气。</small>
    </aside></div>
    <footer class="rule"><p id="message" role="status"></p><button id="cancel" hidden>取消</button><button id="discard" hidden>删除草稿</button><button class="primary" id="accept" hidden>应用到 Muse 屏保</button></footer>
  </main>`;
  const el=id=>root.getElementById(id);
  const last=document.activeElement;
  const abort=new AbortController();
  let model=null,art,busy=false,showDraft=true,confirm='',portrait=device?document.documentElement.classList.contains('ts-portrait'):innerHeight>innerWidth;
  const fit=()=>{
    const view=el('view'),r=portrait? .625:1.6;
    const w=Math.min(view.clientWidth,view.clientHeight*r);
    Object.assign(el('art').style,{width:w+'px',height:w/r+'px'});
  };
  const resize=new ResizeObserver(fit);
  const close=()=>{
    abort.abort();observer.disconnect();resize.disconnect();art?.destroy();box.remove();
    if(last?.isConnected)last.focus({preventScroll:true});
    if(active===close)active=null;
  };
  const observer=new MutationObserver(()=>{
    if(!box.isConnected||device&&!parent.classList.contains('on'))close();
  });
  const draw=()=>{
    const m=model||{},on=!!m.target,draft=!!m.draft&&showDraft;
    const cfg=draft?m.draft:m.current;
    el('source').textContent=draft?'待确认草稿':cfg?'当前设计':'示例效果';
    el('enable').textContent=on?'已开启':'未开启';
    el('enable').setAttribute('aria-checked',String(on));
    el('number').hidden=!on;el('target').textContent=m.target||'';
    el('intro').textContent=on?'把编号和设计要求发给手机 Muse，收到回复后点「刷新草稿」。':'仅允许向本机提交 Muse 屏保草稿。确认后才生效，不会切换当前屏保。';
    el('sample').textContent=!model?'正在读取…':!m.paired?'请先配对 Muse，确认本机对话可用。':on?
      '例如，给 '+m.target+' 设计 Muse 屏保，深蓝星空，大号时钟，下面显示日期和天气。':
      '开启后会显示本机编号。可选星空、山峦、海面、星轨，也能指定配色、字体和一句公开短句。';
    el('port').setAttribute('aria-pressed',String(portrait));
    el('land').setAttribute('aria-pressed',String(!portrait));
    el('history').hidden=!m.undo&&!m.current;
    el('compare').hidden=!m.draft||!m.current;
    el('compare').textContent=draft?'看当前设计':'看草稿';
    el('reset').hidden=!m.current;el('undo').hidden=!m.undo;
    art?.destroy();fit();
    art=mount(el('art'),cfg||example);
    art.update(new Date(),'晴  18°');
    actions();
  };
  const questions={accept:'只替换本机 Muse 屏保设计，确认应用？',disable:'关闭接收并清除待确认草稿？已应用的设计会保留。',reset:'恢复内置 Muse 桌面并清除草稿？',undo:'切换回上一个 Muse 屏保版本？',discard:'删除这份未应用的草稿？'};
  function actions(){
    for(const btn of root.querySelectorAll('button')){
      if(btn.id!=='close')btn.disabled=busy||!!confirm&&!['cancel','accept'].includes(btn.id);
    }
    if(!model?.paired)el('enable').disabled=true;
    el('discard').hidden=!!confirm||!model?.draft||!showDraft;
    el('cancel').hidden=!confirm;
    el('accept').hidden=!confirm&&!(model?.draft&&showDraft);
    if(confirm)el('cancel').before(el('accept'));else el('discard').after(el('accept'));
    el('accept').textContent=confirm?'确认':'应用到 Muse 屏保';
  }
  async function send(action){
    if(busy)return;
    const body=action==='read'?{action}:{action,rev:model.rev};
    busy=true;confirm='';actions();
    const ctrl=new AbortController(),stop=()=>ctrl.abort();
    abort.signal.addEventListener('abort',stop);
    const timer=setTimeout(stop,8500);
    try{
      const r=await fetch(device?'/api/muse/saver':'./api/muse/saver',{method:'POST',cache:'no-store',credentials:'same-origin',
        signal:ctrl.signal,redirect:'error',headers:{'Content-Type':'application/json','X-TS-Saver':'1','X-TS-Admin':'1'},body:JSON.stringify(body)});
      const v=await r.json();
      if(abort.signal.aborted)return;
      if(!r.ok||!v?.ok)throw new Error(v?.error||'请刷新重试');
      model=v;showDraft=true;draw();
      el('message').textContent=v.draft?'草稿未应用，24 小时内有效。':action==='read'?(v.paired?(v.current?'已使用自定义设计':'当前使用内置 Muse 桌面'):'尚未配对') :
        ({enable:'已开启，仅本机有效',accept:'设计已应用，原屏保开关和样式未改动',disable:'已关闭接收',reset:'已恢复内置 Muse 桌面',discard:'已删除草稿',undo:'已恢复上一版'})[action];
    }catch(e){
      if(!abort.signal.aborted){
        model=null;draw();el('sample').textContent='请刷新后再操作。';
        el('message').textContent=e.name==='AbortError'?'读取超时，请刷新':e.message;
      }
    }finally{
      clearTimeout(timer);abort.signal.removeEventListener('abort',stop);busy=false;actions();
    }
  }
  root.addEventListener('click',e=>{
    const id=e.target.closest('button')?.id;
    if(!id)return;
    if(id==='close')return close();
    if(busy)return;
    if(confirm){
      if(id==='accept')return send(confirm);
      if(id==='cancel'){confirm='';actions();el('message').textContent='已取消'}
      return;
    }
    if(id==='land'||id==='port'){portrait=id==='port';draw();return}
    if(id==='compare'){showDraft=!showDraft;draw();return}
    const action=id==='enable'&&model?.target?'disable':id;
    if(questions[action]){confirm=action;actions();el('message').textContent=questions[action];el('cancel').focus();el('accept').scrollIntoView({block:'nearest'});return}
    if(action==='enable'||action==='read')send(action);
  });
  const listen=(p,name,fn)=>p.addEventListener(name,fn,{capture:true,signal:abort.signal});
  listen(document,'keydown',e=>{
    if(e.key==='Escape'){e.stopPropagation();e.preventDefault();close()}
    if(e.key==='Tab'){const bs=[...root.querySelectorAll('button')].filter(b=>b.offsetWidth&&!b.disabled);
      e.preventDefault();bs[(bs.indexOf(root.activeElement)+bs.length+(e.shiftKey?-1:1))%bs.length]?.focus()}
  });
  listen(window,'hashchange',close);listen(window,'pagehide',close);
  listen(document,'visibilitychange',()=>{if(document.hidden)close()});
  listen(window,'ts-screen-phase',e=>{if(e.detail?.phase!=='awake')close()});
  listen(window,'ts-plugins-changed',e=>{if(e.detail?.muse===false)close()});
  listen(window,'ts-saver-close',close);
  active=close;parent.append(box);
  observer.observe(parent,{attributes:true,attributeFilter:['class'],childList:true});
  resize.observe(el('view'));el('close').focus();send('read');
}
