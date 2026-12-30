/* Read-only screen mockup and a draft of this display's favorites. No control calls. */
(() => {
  'use strict';
  const M=window.tsHaModel, C=window.tsHaConsole;
  const style=`
#haLayoutStudio{margin:16px 0;--hl-fill:var(--surface-2)}
#haLayoutStudio[hidden]{display:none}
#haLayoutStudio .hl-tools,#haLayoutStudio .hl-set,#haLayoutStudio .hl-bar{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
#haLayoutStudio .hl-tools,#haLayoutStudio .hl-bar{justify-content:space-between}
#haLayoutStudio .hl-tools{margin-bottom:10px}
#haLayoutStudio .hl-set{border-radius:12px;padding:3px;background:var(--hl-fill);gap:1px}
#haLayoutStudio button{cursor:pointer;font:inherit;font-weight:700;font-size:14px;line-height:1.3;border:0;background:transparent;color:inherit;padding:8px 12px;border-radius:10px;min-height:40px}
#haLayoutStudio button:disabled{cursor:default;opacity:.45}
#haLayoutStudio .hl-set button[aria-pressed=true],#haLayoutStudio button.hl-accent{background:var(--acc-soft);color:var(--acc-ink)}
#haLayoutStudio button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
#haLayoutStudio .hl-preview{margin:auto;border-radius:18px;background:linear-gradient(130deg,#122636,#254341);color:#f8ffff;padding:16px}
#haLayoutStudio .hl-preview.portrait{max-width:430px}
#haLayoutStudio .hl-head{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px;font-size:15px}
#haLayoutStudio .hl-head span{font-size:13px;color:#d0e5e8}
#haLayoutStudio .hl-scenes{display:flex;gap:6px;overflow-x:auto;margin-bottom:8px}
#haLayoutStudio .hl-scenes button{flex:none;max-width:100%;background:#ffffff1c;text-align:left}
#haLayoutStudio .hl-grid{display:grid;gap:8px;grid-template-columns:repeat(6,minmax(0,1fr))}
#haLayoutStudio button.hl-tile{display:flex;flex-direction:column;align-items:flex-start;justify-content:center;gap:4px;border-radius:13px;padding:12px;text-align:left;background:#ffffff12;border:1px solid #ffffff21;min-width:0;min-height:90px}
#haLayoutStudio button.hl-tile.active{background:#176254;border-color:#488479}
#haLayoutStudio button.hl-tile.attention{background:#623f36;border-color:#926351}
#haLayoutStudio button.hl-tile.offline{background:#00000029;color:#ccd4d9}
#haLayoutStudio .hl-tile svg,#haLayoutStudio .hl-scenes svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-linecap:round;stroke-linejoin:round;stroke-width:1.8}
#haLayoutStudio .hl-scenes svg{vertical-align:middle;margin-right:5px;width:17px}
#haLayoutStudio .hl-tile b,#haLayoutStudio .hl-tile small,#haLayoutStudio .hl-scenes button{max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#haLayoutStudio .hl-tile small{font-size:13px;font-weight:400;opacity:.9}
#haLayoutStudio .hl-bar{margin-top:8px}
#haLayoutStudio .hl-bar span{font-variant-numeric:tabular-nums;font-size:14px}
#haLayoutStudio .hl-pinlist{overflow:auto;max-height:360px;border:1px solid var(--line);border-radius:14px;margin:6px 0}
#haLayoutStudio .hl-row{display:flex;gap:4px;align-items:center;padding:6px 8px;min-height:54px}
#haLayoutStudio .hl-row+.hl-row{border-top:1px solid var(--line)}
#haLayoutStudio .hl-row button{flex:none;background:var(--hl-fill);font-size:17px;min-width:40px}
#haLayoutStudio .hl-row strong{flex:1;min-width:0;overflow-wrap:anywhere;font-size:14px;line-height:1.35}
#haLayoutStudio .hl-row small{display:block;color:var(--muted);font-size:12px;font-weight:400}
#haLayoutStudio .hl-row span{flex:none;width:19px;text-align:center;color:var(--acc-ink);font-weight:700}
#haLayoutStudio .hl-legend{font-size:13px;line-height:1.5;color:var(--muted);margin:6px 0;overflow-wrap:anywhere}
@media(max-width:550px){
 #haLayoutStudio .hl-preview{padding:10px}
 #haLayoutStudio .hl-grid{gap:5px}
 #haLayoutStudio button.hl-tile{min-height:81px;padding:8px}
 #haLayoutStudio .hl-tile small{font-size:12px}
 #haLayoutStudio button{padding-inline:9px}
}
@media(max-width:370px){
 #haLayoutStudio button.hl-tile{padding:6px}
 #haLayoutStudio .hl-row button{min-width:36px;padding-inline:6px}
 #haLayoutStudio .hl-row{gap:3px;padding-inline:5px}
}
`;
  // The screen uses three columns in landscape, two in portrait, and reclaims the empty cell.
  function span(i,n,lead,portrait) {
    if (n===1) return 6;
    if (portrait) {
      if(n===2||i===lead||(lead<0&&((n===3&&!i)||(n===5&&i===4)))) return 6;
      return 3;
    }
    if(lead>=0) return i===lead?4:2;
    return n===2||n===4||n===5&&i>=3?3:2;
  }
  function mount(root,s,esc,dirty,jump){
    const box=root.querySelector('#haLayoutStudio');
    let page=0,por=false,showFav=false,editing=false;
    function model(){
      const {cards,scenes}=C.packCards(C.selectedRows(s));
      const fav=M.favorites(cards,s.favorites);
      return {cards,scenes,fav};
    }
    function render(){
      if (s.tab!=='layout') return;
      const {cards,scenes,fav}=model();
      box.hidden=!cards.length&&!scenes.length;
      if (box.hidden){box.replaceChildren();return;}
      if (!cards.length) editing=showFav=false;
      const list=showFav?fav:cards;
      const total=Math.max(1,Math.ceil(list.length/6));
      page=Math.min(total-1,Math.max(0,page));
      const shown=list.slice(page*6,page*6+6);
      const solo=cards.length===1||shown.length===1&&!scenes.length;
      const lead=shown.indexOf(M.chooseLead(shown,solo,scenes.length>0,por));
      const view=(id,text,on)=>`<button type="button" data-hl="${id}" aria-pressed="${on}">${text}</button>`;
      const card=(c,i)=>{
        const status=C.subline(c);
        const kind=c.alert?'attention':c.down?'offline':M.isOn(c)?'active':'';
        const name=esc(c.name);
        return `<button type="button" data-hl-edit="${esc(c.key)}" class="hl-tile ${kind}" style="grid-column:span ${span(i,shown.length,lead,por)}" aria-label="编辑${name}，${esc(status)}">
          ${C.iconSvg(c.alert?'warn':c.groupKind)}<b>${name}</b><small>${esc(status)}</small></button>`;
      };
      const step=(op,label,name,id,disabled=false)=>`<button type="button" data-hl="${op}" data-id="${esc(id)}" aria-label="${esc(name)}"${disabled?' disabled':''}>${label}</button>`;
      const order=editing?[...fav,...cards.filter(x=>!fav.includes(x))]:[];
      const pin=(c,i)=>{
        const id=c.entity_id,active=i<fav.length;
        return `<div class="hl-row"><span>${active?i+1:''}</span><strong>${esc(c.name)}<small>${esc([c.room,M.typeOf(c)].filter(Boolean).join(' · '))}</small></strong>
          ${active?step('up','↑','前移'+c.name,id,!i)+step('down','↓','后移'+c.name,id,i===fav.length-1)+step('remove','−','移出常用'+c.name,id,fav.length===1):
            step('add','＋','加入常用'+c.name,id,fav.length>=6)}</div>`;
      };
      const hint=s.favorites===null?'原常用顺序保存在本屏。此处按默认顺序预览，编辑常用并保存后两端同步。':
        s.favorites.length?'常用顺序已单独指定。修改全部设备的排序不会改变常用。':'常用跟随全部设备的前六张卡片。';
      const pos=box.querySelector('.hl-pinlist')?.scrollTop||0;
      box.innerHTML=`<div class="hl-tools">
        ${cards.length?'<div class="hl-set">'+view('all','全部',!showFav)+view('fav','常用',showFav)+'</div>':''}
        <div class="hl-set">${view('landscape','横屏',!por)}${view('portrait','竖屏',por)}</div>
      </div>
      <div class="hl-preview ${por?'portrait':''}">
        <div class="hl-head"><strong>大屏排布预览</strong><span>${!s.enabled?'入口已关闭':s.dirty?'待保存':'仅预览'}</span></div>
        ${scenes.length?`<div class="hl-scenes">${scenes.map(x=>`<button type="button" data-hl-edit="e:${esc(x.entity_id)}">${C.sceneIcon(M.sceneArt(x.name))}${esc(x.name)}</button>`).join('')}</div>`:''}
        <div class="hl-grid">${shown.map(card).join('')}</div>
      </div>
      <div class="hl-bar">
        ${cards.length?`<button type="button" class="hl-accent" data-hl="manage" aria-expanded="${editing}">${editing?'收起常用':'编辑常用'} · ${fav.length}/6</button>`:''}
        ${total>1?`<div class="hl-set">${step('prev','‹','上一页','',!page)}<span>${page+1} / ${total}</span>${step('next','›','下一页','',page+1===total)}</div>`:''}
        ${editing?'<button type="button" data-hl="auto">跟随默认顺序</button>':''}
      </div>
      ${editing?`<p class="hl-legend">选 1 至 6 张卡片。↑ ↓ 调整顺序，− 移出，＋ 加入。修改后请保存。</p><div class="hl-pinlist">${order.map(pin).join('')}</div>`:''}
      <p class="hl-legend">${showFav?hint:'点预览卡片可定位到下方编辑项，无法控制家电。'}</p>`;
      const scroll=box.querySelector('.hl-pinlist');
      if(scroll) scroll.scrollTop=pos;
    }
    box.addEventListener('click',ev=>{
      const b=ev.target.closest('button');
      if(!b||b.disabled||s.busy) return;
      if (b.dataset.hlEdit) return jump(b.dataset.hlEdit);
      const {hl:op,id}=b.dataset;
      if (op==='manage') {editing=!editing;showFav=true;page=0;}
      else if (op==='all'||op==='fav') {showFav=op==='fav';page=0;if(!showFav) editing=false;}
      else if (op==='landscape'||op==='portrait') por=op==='portrait';
      else if (op==='prev'||op==='next') page+=op==='prev'?-1:1;
      else {
        const {cards,fav}=model(), ids=fav.map(x=>x.entity_id), i=ids.indexOf(id);
        if (op==='add'&&i<0&&ids.length<6&&cards.some(x=>x.entity_id===id)) ids.push(id);
        else if (op==='remove'&&i>=0&&ids.length>1) ids.splice(i,1);
        else if (op==='up'&&i>0) ids.splice(i-1,0,...ids.splice(i,1));
        else if (op==='down'&&i>=0&&i<ids.length-1) ids.splice(i+1,0,...ids.splice(i,1));
        else if (op==='auto') ids.length=0;
        else return;
        s.favorites=ids;
        s.favoritesEdited=true;
        dirty();
      }
      render();
      const focus=[...box.querySelectorAll('button[data-hl]')].find(v=>v.dataset.hl===op&&v.dataset.id===id&&!v.disabled);
      focus?.focus({preventScroll:true});
    });
    return {render,reset(){editing=false;page=0;showFav=false;}};
  }
  window.tsHaLayout={mount,style};
})();
