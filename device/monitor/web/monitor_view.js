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

function switchSource(d){
  const cf=d.server_provider==='cf';
  for(const id of ['dmUniTabs','dmUniMs','dmIspSwitch'])$(id).style.display=cf?'none':'';
  $('carrierBtn').setAttribute('aria-label','查看主力线路三网实时延迟');
  delete $('carrierBtn').dataset.sig;
  $('dmUniSvg').setAttribute('viewBox','0 0 460 124');
  delete $('dmUniSvg').dataset.sig;
}
function samples(hist,lastData,id){
  const local=hist.get(id)||[];
  const backend=lastData?.speed_hist?.[String(id)]||[];
  return backend.length>=local.length?backend:local;
}
function record(hist,lastData,id,upBps,downBps,live){
  if(!live||lastData.cf_feed)return;
  const backend=lastData?.speed_hist?.[String(id)];
  if(Array.isArray(backend)&&backend.length>=2){
    hist.set(id,backend.slice(-60));
    return;
  }
  let arr=hist.get(id);
  if(!arr){arr=[];hist.set(id,arr)}
  arr.push([Math.max(0,Number(upBps)||0),Math.max(0,Number(downBps)||0)]);
  if(arr.length>60)arr.shift();
}

return {size,full,uptime,shortBw,shortTraf,shortOffDur,parseTrafficLimitBytes,empty,switchSource,samples,record};
})();
