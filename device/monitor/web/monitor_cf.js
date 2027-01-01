'use strict';
// Read-only CF display. Do not infer Nezha probe histories or billing periods.
const cfView=(()=>{
const $=id=>document.getElementById(id);
function strip(btn,d){
  const rows=d.isp_map?.[String(d.main_id)]||{};
  const status = !d.connected ? '待更新' : d.cf_live ? '实时' : '定时刷新';
  const probes=Object.entries(rows).filter(([,v])=>v.ms!=null);
  const title='CF 监控';
  const sig='cf:'+status+JSON.stringify(probes[0]);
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
      <text x="${width-132}" y="${y}" text-anchor="end">${ms}</text>
      <text x="${width-2}" y="${y}" text-anchor="end" fill="var(--muted)">丢包 ${loss}</text></g>`;
  }).join('');
}

function pair(used,limit){
  const qty=n=>{const [v,u]=monitorView.size(n);return Number(v)+u};
  const pct=Math.round(100*used/limit);
  return qty(used)+' / '+qty(limit)+' ('+(pct>999?'>999':pct)+'%)';
}
function remaining(rule){
  const day=rule.reset_day;
  const reset=day===0?'不重置':day?'每月'+day+'日重置':'按月重置';
  return '剩 '+monitorView.full(rule.remaining_bytes)+' · '+reset;
}
function unavailable(data){
  return {...data,connected:false,cf_live:false,upstream_error:'offline',upstream_reason:'设备监控服务暂时没有回应'};
}
return {pair,remaining,strip,probes,unavailable};
})();
