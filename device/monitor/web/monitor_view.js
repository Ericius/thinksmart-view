'use strict';
const monitorView=(()=>{
const $=id=>document.getElementById(id);
function parseTrafficLimitBytes(tl){
  const m=/^\s*(\d+(?:\.\d+)?)\s*(TB|GB|T|G)\s*$/i.exec(String(tl||''));
  if(!m)return 0;
  const v=parseFloat(m[1]),u=m[2].toUpperCase();
  return u.startsWith('T')?v*1e12:v*1e9;
}
function size(n,rate=false){
  n=Math.max(0,Number(n)||0);
  const units=['B','KiB','MiB','GiB','TiB'];
  let i=0;while(n>=1024&&i<4){n/=1024;i++}
  return [n.toFixed(i===0?0:n<10?2:n<100?1:0),units[i]+(rate?'/s':'')];
}
function full(n,rate=false){return size(n,rate).join(' ')}
function uptime(n){
  n=Math.max(0,Number(n)||0);
  if(!n)return '—';
  const days=Math.floor(n/86400),hours=Math.floor(n%86400/3600),mins=Math.floor(n%3600/60);
  return days?days+'天 '+hours+'时':hours?hours+'时 '+mins+'分':mins+'分钟';
}
function shortBw(bw){return bw?String(bw).replace(/Mbps/i,'M').replace(/Gbps/i,'G').trim():''}
function shortTraf(tl){return tl?String(tl).replace(/GB/i,'G').replace(/TB/i,'T').trim():''}
function shortOffDur(sec){
  sec=Math.max(1,Math.round(Number(sec)||0));
  if(sec<60)return sec+'秒';
  const m=Math.floor(sec/60);
  if(m<60)return m+'分';
  const h=Math.floor(m/60),rm=m%60;
  if(h<24)return rm?h+'时'+rm+'分':h+'时';
  return Math.floor(h/24)+'天';
}
function empty(title,note){
  let el=$('monEmpty');
  if(!title){if(el)el.remove();return}
  if(!el){el=document.createElement('div');el.id='monEmpty';el.className='mon-empty';el.innerHTML='<strong></strong><span></span>';$('servers').appendChild(el)}
  el.firstChild.textContent=title;el.lastChild.textContent=note;
}

function strip(btn,d){
  const rows=d.isp_map?.[String(d.main_id)]||{};
  const status = !d.connected ? '待更新' : d.cf_live ? '实时' : '定时刷新';
  const probes=Object.entries(rows).filter(([,v])=>v.ms!=null);
  const title=d.preview?'CF · 模拟':'CF 监控';
  const sig='cf:'+title+status+JSON.stringify(probes);
  btn.hidden=false;
  if(btn.dataset.sig===sig)return;
  btn.dataset.sig=sig;
  btn.setAttribute('aria-label','查看 CF 首台服务器的三网探测');
  btn.replaceChildren();
  for(const label of [title,status,...(d.connected ? probes.slice(0,1).map(([name,v])=>name+' '+Math.round(v.ms)+' ms') : [])]){
    const el=document.createElement('span');
    el.className='c-item';
    el.textContent=label;
    btn.appendChild(el);
  }
}
function probes(d,sid){
  const rows=d.isp_map?.[String(sid)]||{};
  const svg=$('dmUniSvg');
  const box=svg.getBoundingClientRect();
  const width=box.height?Math.max(360,Math.round(box.width*124/box.height)):460;
  const sig='cf:'+JSON.stringify([width,d.connected,rows]);
  if(svg.dataset.sig===sig)return;
  svg.dataset.sig=sig;
  svg.setAttribute('viewBox','0 0 '+width+' 124');
  $('dmUniTitle').textContent='三网探测';
  const pill=$('dmUniPill'), items=['联通','电信','移动'];
  const active=d.connected&&items.some(name=>rows[name]);
  pill.className='m-pill'+(active?'':' warn');
  pill.textContent=active?'最近上报':d.connected?'暂无数据':'待更新';
  $('dmUniStats').textContent='CF 面板上报的延迟与丢包率';
  const max=Math.max(100,...items.map(n=>Number(rows[n]?.ms)||0));
  svg.innerHTML=items.map((name,i)=>{
    const p=d.connected&&rows[name],y=23+i*39;
    const ms=p?.ms==null ? (p?'超时':'—') : Math.round(p.ms)+' ms';
    const loss=p?.loss==null ? '—' : Number(p.loss.toFixed(1))+'%';
    const tint=p?.status==='bad'?'var(--bad)':p?.status==='warn'?'var(--warn)':'var(--teal)';
    return `<g font-size="18" fill="currentColor">
      <text x="2" y="${y}">${name}</text>
      <rect x="60" y="${y-12}" rx="4" width="${width-300}" height="8" fill="var(--line)"/>
      <rect x="60" y="${y-12}" rx="4" width="${(width-300)*(p?.ms||0)/max}" height="8" fill="${tint}"/>
      <text x="${width-128}" y="${y}" text-anchor="end">${ms}</text>
      <text x="${width-2}" y="${y}" text-anchor="end" fill="var(--muted)">丢包 ${loss}</text></g>`;
  }).join('');
}
function switchSource(d){
  const cf=d.server_provider==='cf';
  for(const id of ['dmUniTabs','dmUniMs','dmIspSwitch'])$(id).style.display=cf?'none':'';
  $('carrierBtn').setAttribute('aria-label','查看主力线路三网实时延迟');
  delete $('carrierBtn').dataset.sig;
  $('dmUniSvg').setAttribute('viewBox','0 0 460 124');
  delete $('dmUniSvg').dataset.sig;
}
function pair(used,limit){
  return full(used)+' / '+full(limit)+' ('+Math.round(100*used/limit)+'%)';
}
return {pair,size,full,uptime,shortBw,shortTraf,shortOffDur,parseTrafficLimitBytes,empty,strip,probes,switchSource};
})();
