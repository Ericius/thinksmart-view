// One static landscape per light period. No canvas, video, internet or animation loop.
export const mdSky = dark => {
  const stars = Array.from({length:88},(_,i)=>`<circle cx="${(71*i*i+171)%1279}" cy="${i*97%426}" r="${i%3*.45+.55}" opacity=".${i%6+2}"/>`).join('');
  const waves = Array.from({length:52},(_,i)=>`<path d="M${(i*259)%1253} ${566+i*61%208}h${12+i*7%80}"/>`).join('');
  const glints = Array.from({length:24},(_,i)=>`<path d="M${365+i*19%51-i} ${559+i*6}h${13+i*7%34+i}"/>`).join('');
  return `<svg class="md-art" viewBox="0 0 1280 800" preserveAspectRatio="none" aria-hidden="true">
    <defs>
      <linearGradient id="mdSky" x2="0" y2="1"><stop stop-color="var(--sky)"/><stop offset=".72" stop-color="var(--mist)"/><stop offset="1" stop-color="var(--rim)"/></linearGradient>
      <linearGradient id="mdWater" x2="0" y2="1"><stop stop-color="var(--lake)"/><stop offset="1" stop-color="var(--ink)"/></linearGradient>
      <radialGradient id="mdHalo"><stop stop-color="var(--ac)" stop-opacity=".56"/><stop offset="1" stop-color="var(--ac)" stop-opacity="0"/></radialGradient>
      <path id="mdTree" d="M0 0l-6 23 3 -1 -8 18 5 -2 -9 18 12 -2 v12h5v-12l12 2 -8 -18 5 2 -8 -18 3 1z"/>
    </defs>
    <path fill="url(#mdSky)" d="M0 0h1280v560H0z"/>
    <g fill="#fff">${dark?stars:''}</g>
    <circle cx="403" cy="490" r="207" fill="url(#mdHalo)"/>
    <circle cx="403" cy="489" r="${dark?35:52}" fill="${dark?'#f2f7ff':'#ffefc2'}"/>
    <g fill="var(--land)">
      <path opacity=".4" d="M0 455L138 477 197 466 270 486 340 512 390 521 432 511 493 490 566 481 628 446 762 463 988 385 1280 428V560H0Z"/>
      <path opacity=".72" d="M0 444L63 464 119 461 190 487 218 491 262 513 338 531 422 546 509 510 560 506 616 481 649 478 725 438 896 458 1204 390 1280 415V560H0Z"/>
    </g>
    <path fill="var(--ink)" opacity=".76" d="M0 474L78 501 135 507 229 529 289 535 356 552 435 554 518 536 576 514 620 510 745 466 1280 430V569H0Z"/>
    <path fill="url(#mdWater)" d="M0 556h1280v244H0Z"/>
    <ellipse cx="403" cy="564" rx="214" ry="196" fill="url(#mdHalo)" opacity=".62"/>
    <g stroke="#fff" opacity=".13">${waves}</g><g stroke="var(--ac)" stroke-width="2" opacity=".58">${glints}</g>
    <g fill="var(--ink)"><path d="M0 503Q107 541 210 552L261 566H0Z"/>
      ${Array.from({length:43},(_,i)=>`<use href="#mdTree" transform="translate(${5*i} ${480+i*1.52}) scale(${1.16-i*.021})"/>`).join('')}
      <path d="M0 659L42 658 99 673 140 677 173 701 280 735 420 783 518 800H0Z"/>
      ${Array.from({length:48},(_,i)=>`<use href="#mdTree" transform="translate(${i*7} ${623+i*3.1}) scale(${.82+i*11%5*.19})"/>`).join('')}
      <path d="M523 635l63 -3 -11 10h-42z"/><path d="M557 631v-65" stroke="var(--ink)" stroke-width="2"/>
    </g>
    <path d="M553 572v55h-33zM561 587v40h20z" fill="#ffedd0" opacity=".93"/>
    <path d="M522 647h63m-50 5h32m-13 7h16" stroke="#ffffff6e" stroke-width="2"/>
    <path d="M186 449q8 -1 13 7 2 -8 12 -10m17 -16q5 -1 10 5 2 -6 8 -7m-75 38q6 0 9 4 3 -5 8 -6" stroke="var(--ink)" stroke-width="2.5" fill="none"/>
  </svg>`;
};

// The chosen design is local to the display. No inbox or reminder query for custom screens.
export async function custom(el,signal,previous){
  let cfg;
  try{
    const res=await fetch('/api/muse/saver',{method:'POST',cache:'no-store',redirect:'error',signal,
      headers:{'Content-Type':'application/json','X-TS-Saver':'1'},body:JSON.stringify({action:'live'})});
    const data=res.ok?await res.json():null;
    if(!data?.ok)throw Error();
    cfg=data.current;
  }catch{
    if(signal.aborted)return previous;
    // When the state is unavailable, show a neutral clock until the next refresh.
    cfg={scene:'ridge',palette:'slate',layout:'center',size:'medium',spacing:'regular',face:'light',details:'date'};
  }
  if(signal.aborted)return previous;
  if(!cfg){
    previous?.destroy();
    return null;
  }
  const key=JSON.stringify(cfg);
  if(previous?.key===key)return previous;
  const {mount}=await import('./muse-art.js');
  if(signal.aborted)return previous;
  previous?.destroy();
  el.replaceChildren();el._h='';
  return {...mount(el,cfg),key};
}
