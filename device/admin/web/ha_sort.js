/* Order of the cards in the smart home admin: drag the grip, or use the arrow keys while it has the focus. */
(() => {
  'use strict';
  const dots=[6,12,18].map(y=>`<circle cx="9" cy="${y}" r="1.7"/><circle cx="15" cy="${y}" r="1.7"/>`).join('');
  const grip=name=>`<button type="button" class="ts-dock-grip" aria-label="拖动「${name}」排序，也可以用上下方向键" title="按住上下拖">
    <svg viewBox="0 0 24 24" aria-hidden="true"><g fill="currentColor">${dots}</g></svg></button>`;
  const middle=el=>{const b=el.getBoundingClientRect();return b.top+b.height/2;};
  // move(from,to) stores the new order and draws the list again.
  function mount(list,move) {
    let drag=null;
    const place=row=>[...list.children].indexOf(row);
    // Near the upper or lower edge of the window the page scrolls along.
    function pull(y) {
      const bar=document.getElementById('topbar')?.getBoundingClientRect().bottom||0, top=Math.max(90,bar+40);
      return y<top?y-top:Math.max(0,y-innerHeight+110);
    }
    // The row under the finger stays where it is in the page, its neighbours step aside.
    function settle() {
      const {row,y}=drag;
      let el;
      while ((el=row.nextElementSibling)&&y>middle(el)) list.insertBefore(el,row);
      while ((el=row.previousElementSibling)&&y<middle(el)) list.insertBefore(el,row.nextElementSibling);
    }
    function glide() {
      if (!drag) return;
      const speed=pull(drag.y);
      drag.frame=speed?requestAnimationFrame(glide):0;
      if (speed) {window.scrollBy(0,speed/6);settle();}
    }
    function onMove(ev) {
      if (!drag||ev.pointerId!==drag.id) return;
      if (ev.cancelable) ev.preventDefault();
      drag.y=ev.clientY;
      settle();
      if (!drag.frame&&pull(drag.y)) drag.frame=requestAnimationFrame(glide);
    }
    function end(ev) {
      if (!drag||ev.pointerId!==undefined&&ev.pointerId!==drag.id) return;
      const {row,from,frame}=drag;
      cancelAnimationFrame(frame);
      drag=null;
      row.classList.remove('dragging');
      for (const [name,fn] of events) window.removeEventListener(name,fn);
      const to=place(row);
      if (to<0||to===from) return;
      // An interrupted drag puts everything back.
      if (ev.type==='pointerup') move(from,to);
      else list.insertBefore(row,list.children[from<to?from:from+1]||null);
    }
    const events=[['pointermove',onMove],['pointerup',end],['pointercancel',end],['blur',end]];
    list.addEventListener('pointerdown',ev=>{
      const handle=ev.target.closest('.ts-dock-grip');
      if (!handle||handle.disabled||drag||list.children.length<2||ev.pointerType==='mouse'&&ev.button) return;
      ev.preventDefault();
      handle.focus({preventScroll:true});
      const row=[...list.children].find(x=>x.contains(handle)), top=row.getBoundingClientRect().top;
      // Opened cards would make long jumps: close them, the row stays under the finger.
      for (const d of list.querySelectorAll('details[open]')) d.open=false;
      window.scrollBy(0,row.getBoundingClientRect().top-top);
      drag={id:ev.pointerId,row,from:place(row),y:ev.clientY,frame:0};
      row.classList.add('dragging');
      for (const [name,fn] of events) window.addEventListener(name,fn,name==='pointermove'?{passive:false}:undefined);
    });
    list.addEventListener('keydown',ev=>{
      const step={ArrowUp:-1,ArrowDown:1}[ev.key], handle=ev.target.closest('.ts-dock-grip');
      if (!step||!handle||drag) return;
      ev.preventDefault();
      const from=place([...list.children].find(x=>x.contains(handle))), to=from+step;
      if (list.children[to]) move(from,to);
    });
    return {focus:i=>{
      const handle=list.children[i]?.querySelector('.ts-dock-grip');
      handle?.focus({preventScroll:true});
      handle?.scrollIntoView({block:'nearest'});
    }};
  }
  window.tsHaSort={mount,grip};
})();
