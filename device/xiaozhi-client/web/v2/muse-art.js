// Local-only drawing primitives shared by the screen and both preview surfaces.
// Model data never becomes markup, a resource address, a selector or executable CSS.
const colors = Object.freeze({
  midnight: ['#070f26','#1d386a','#6e96c0','#ffdfa5','#20385d','#101f40','#09142b'],
  jade: ['#05282f','#155359','#77b4a1','#ffe5ac','#225b5d','#123c47','#092430'],
  ember: ['#301931','#8a4046','#e89a6a','#ffe8b7','#924748','#632e42','#321d34'],
  iris: ['#211b45','#50448d','#bc96c5','#ffe0c2','#50447b','#352e60','#201f45'],
  slate: ['#11171f','#394858','#91a4b1','#e9f0f0','#394757','#24313d','#101b25']
});
const css = `
:host{display:block;position:absolute;inset:0;overflow:hidden;background:#101c36;color:#fffdf4;pointer-events:none}
*{box-sizing:border-box}[hidden]{display:none!important}
svg,.stage{position:absolute;inset:0;width:100%;height:100%;overflow:hidden}
.stage{isolation:isolate;font-family:"Noto Sans CJK SC","PingFang SC",system-ui,sans-serif;line-height:1.25;text-align:center;font-size:8px}
.content{position:absolute;left:7%;right:7%;top:42%;transform:translateY(-50%);display:flex;flex-direction:column;gap:var(--gap);align-items:center;text-shadow:0 .12em .6em #08142580}
.left .content{align-items:flex-start;text-align:left}.right .content{align-items:flex-end;text-align:right}
.brand{display:flex;align-items:center;gap:.65em;font:600 2.3em/1.15 system-ui,sans-serif;letter-spacing:.24em;color:var(--sun)}
.mark{position:relative;width:1em;height:1em;transform:rotate(45deg)}
.mark:after,.mark:before{content:"";position:absolute;inset:.41em .03em;background:currentColor;border-radius:100%}
.mark:after{transform:rotate(90deg)}
.time{display:flex;justify-content:center;align-items:center;line-height:1.08;font-family:"Helvetica Neue","Arial",sans-serif;font-weight:300;font-variant-numeric:tabular-nums;letter-spacing:-.05em;margin:0 -.035em;white-space:nowrap}
.time b{font:inherit}
.time i{border-radius:50%;width:.058em;height:.058em;margin:0 .1em;background:var(--sun);box-shadow:0 .22em 0 var(--sun);transform:translateY(-.11em)}
.mono .time{font-family:ui-monospace,"DejaVu Sans Mono",monospace}.bold .time{font-weight:700}
.detail{font-size:3.5em;font-weight:500;line-height:1.34;letter-spacing:.045em;max-width:100%}
.line{display:flex;align-items:center;gap:.9em;flex-wrap:wrap;justify-content:center}
.left .line{justify-content:flex-start}.right .line{justify-content:flex-end}
.line>span:not([hidden])+span:before{content:"";display:inline-block;height:.76em;width:.04em;background:currentColor;opacity:.6;margin-right:.9em}
.note{font-size:3.15em;letter-spacing:.06em;line-height:1.55;overflow-wrap:anywhere;white-space:pre-wrap;max-width:23em}
.portrait .content{top:43%;left:6%;right:6%}.portrait .brand{font-size:3.1em}.portrait .detail{font-size:4.15em}.portrait .note{font-size:3.8em;max-width:21em}
.portrait .line{flex-direction:column;gap:.42em}.portrait .line span+span:before{display:none}
.portrait.left .line{align-items:flex-start}.portrait.right .line{align-items:flex-end}
.anim .mark,.anim .spark{animation:pulse 5s ease-in-out infinite alternate}
.spark{position:absolute;border-radius:50%;background:#fff9d7;box-shadow:0 0 1em .12em #fff2bd88;width:.42em;height:.42em}
@keyframes pulse{from{opacity:.28}to{opacity:1}}
@media(prefers-reduced-motion:reduce){.anim .mark,.anim .spark{animation:none}}
`;
function append(p,tag,cls,txt) {
  const n=document.createElement(tag);
  if(cls)n.className=cls;
  if(txt!=null)n.textContent=txt;
  p.append(n); return n;
}
const ns='http://www.w3.org/2000/svg';
function shape(p,tag,attrs) {
  const n=document.createElementNS(ns,tag);
  for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);
  p.append(n);return n;
}
function scenery(stage,cfg,port) {
  const [sky,mid,haze,gold,far,hill,ink]=colors[cfg.palette];
  const w=port?800:1280, h=port?1280:800;
  const svg=shape(stage,'svg',{viewBox:`0 0 ${w} ${h}`,preserveAspectRatio:'none','aria-hidden':true});
  const defs=shape(svg,'defs',{});
  const grad=(id,stops,radial=false)=>{
    const n=shape(defs,radial?'radialGradient':'linearGradient',radial?{id}:{id,x1:0,x2:0,y1:0,y2:1});
    for(const [offset,color,opacity=1] of stops)shape(n,'stop',{offset,'stop-color':color,'stop-opacity':opacity});
    return `url(#${id})`;
  };
  const circle=(cx,cy,r,fill,opacity=1)=>shape(svg,'circle',{cx,cy,r,fill,opacity});
  const path=(d,fill,opacity=1)=>shape(svg,'path',{d,fill,opacity});
  const line=(d,stroke,opacity,width=1)=>shape(svg,'path',{d,stroke,opacity,fill:'none','stroke-width':width});
  const y=v=>Math.round(v*h);
  const x=v=>Math.round(v*w);
  const xSun=x(cfg.layout==='right'?.18:.82),ySun=y(port?.154:.192);
  const seed=(k)=>{const t=Math.sin(k*79.5+8.6)*4387.32;return t-Math.floor(t)};
  shape(svg,'rect',{width:w,height:h,fill:grad('sky',[[0,sky],[.54,mid],[.83,haze],[1,hill]])});
  circle(xSun,ySun,370,grad('halo',[[0,gold,.28],[.48,haze,.14],[1,haze,0]],true));
  if(cfg.scene==='stars'||cfg.scene==='orbit'){
    for(let i=0;i<138;i++){
      const px=seed(i)*w,py=seed(301+i)*h*.84;
      if(Math.hypot(px-xSun,py-ySun)<82)continue;
      circle(px,py,.46+seed(81+i)*1.2,'#fff6e4',.2+seed(807+i)*.6);
    }
    if(cfg.motion)for(let i=0;i<9;i++){
      const e=append(stage,'i','spark');
      e.style.left=`${seed(38+i)*94+3}%`;e.style.top=`${i<6?seed(145+i)*20:66+seed(172+i)*6}%`;
      e.style.animationDelay=`-${1+i*1.2}s`;
    }
  }
  if(cfg.scene==='orbit'){
    const orbit=shape(svg,'g',{transform:`translate(${xSun},${ySun}) rotate(-24)`});
    for(const r of [128,179,230,281,332])shape(orbit,'ellipse',{rx:r,ry:r*.59,fill:'none',stroke:gold,'stroke-width':1,opacity:.23});
    circle(xSun,ySun,port?61:72,grad('planet',[[0,gold],[.48,haze],[1,far]]));
    shape(orbit,'circle',{cx:-179,cy:0,r:7,fill:gold});
    shape(orbit,'circle',{cx:0,cy:136,r:4,fill:gold});
    line(`M${xSun-104} ${ySun+40} q-8 39 117 -19 t94 -70`,gold,.86,3);
    for(let i=0;i<16;i++)line(`M0 ${y(.96+i*.02)} Q${x(.5)} ${y(.63+i*.016)} ${w} ${y(.86+i*.016)}`,haze,.36);
    return;
  }
  if(cfg.scene==='stars'){
    const m=shape(defs,'mask',{id:'crescent'});
    shape(m,'circle',{cx:xSun,cy:ySun,r:53,fill:'white'});
    shape(m,'circle',{cx:xSun+23,cy:ySun-15,r:47,fill:'black'});
    circle(xSun,ySun,54,gold).setAttribute('mask','url(#crescent)');
    for(let i=0;i<3;i++){
      const dx=x(.1+.066*i),dy=y(.19-.043*i);
      line(`M${dx} ${dy}l69 -34`,gold,.46,1.1);
      circle(dx,dy,2,gold,.87);
    }
  }else{
    circle(xSun,ySun,port?49:62,gold,.96);
    for(let i=0;i<9;i++)line(`M${xSun-154+i*18} ${ySun+29+i*7}h${220-i*16}`,mid,.3,2);
  }
  if(cfg.scene==='sea'){
    shape(svg,'rect',{x:0,y:y(.716),width:w,height:h,fill:grad('ocean',[[0,far],[.46,hill],[1,sky]])});
    for(let i=0;i<90;i++){
      const t=seed(701+i);
      line(`M${xSun+(seed(i)-.5)*(85+205*t)} ${y(.72+.28*t)}h${5+seed(925+i)*53}`,gold,.55*(1-t),1+t);
    }
    for(let i=0;i<11;i++)line(`M0 ${y(.76+.025*i)}q${x(.22)} -28 ${x(.46)} -4 t${x(.55)} 3`,haze,.48-i*.028,1.2);
    const boat=x(.3),v=y(.777);
    path(`M${boat-24} ${v}h47l-8 8h-32z`,ink);
    path(`M${boat-17} ${v-4}l15 -43v43z M${boat+2} ${v-4}v-37l20 37z`,gold,.82);
    return;
  }
  for(let j=0;j<4;j++){
    const pts=[];
    for(let i=0;i<=92;i++){
      const t=i/92;
      const alt=.713+.079*j+.035*Math.sin(t*11+j*2)+.027*Math.sin(t*21-4*j)-.046*Math.cos(t*6)+seed(300*j+i)*.017;
      pts.push(`${x(t)},${y(alt)}`);
    }
    path('M'+pts.join(' L')+` L${w} ${h}H0Z`,[far,hill,ink,sky][j],j===0?.66:.94);
    if(j===0)line('M'+pts.join(' L'),gold,.45,1.25);
  }
}
const clock=n=>String(n).padStart(2,'0');
export function mount(host,cfg) {
  const layer=append(host,'div','ms-art'),root=layer.attachShadow({mode:'open'});
  Object.assign(layer.style,{position:'absolute',inset:'0',overflow:'hidden'});
  append(root,'style','',css);
  const bg=append(root,'div','stage');
  const content=append(root,'div','content');
  bg.append(content);
  const name=append(content,'div','brand');append(name,'i','mark');append(name,'span','','MUSE');
  const time=append(content,'div','time');
  const hr=append(time,'b');append(time,'i');const mn=append(time,'b');
  let port,previous,wx,day;
  const keys=cfg.details.split(',').filter(Boolean);
  let row;
  for(const k of keys){
    if(k==='note'){append(content,'div','detail note',cfg.note);row=null;continue}
    if(!row)row=append(content,'div','detail line');
    if(k==='weather')wx=append(row,'span');
    if(k==='date')day=append(row,'span');
  }
  bg.style.setProperty('--sun',colors[cfg.palette][3]);
  const resize=()=>{
    const width=layer.clientWidth,height=layer.clientHeight;
    if(!width||!height)return;
    bg.style.fontSize=Math.min(width,height)/100+'px';
    bg.style.setProperty('--gap',({tight:1.15,regular:2.1,airy:3.3})[cfg.spacing]+'em');
    if(port===(height>width))return;
    port=height>width;
    for(const n of bg.querySelectorAll('svg,.spark'))n.remove();
    bg.className=['stage',cfg.layout,cfg.face,port?'portrait':'',cfg.motion?'anim':''].join(' ');
    time.style.fontSize=({large:port?30:37,medium:port?25:30,small:port?20:23})[cfg.size]+'em';
    scenery(bg,cfg,port);bg.append(content);
  };
  const observer=new ResizeObserver(resize);
  observer.observe(layer);resize();
  return {
    update(d,weather){
      const key=[d.getFullYear(),d.getMonth(),d.getDate(),d.getHours(),d.getMinutes(),weather].join('/');
      if(previous===key)return;
      previous=key;hr.textContent=clock(d.getHours());mn.textContent=clock(d.getMinutes());
      if(day)day.textContent=`${d.getMonth()+1}月${d.getDate()}日  星期${'日一二三四五六'[d.getDay()]}`;
      if(wx){
        wx.textContent=String(weather||'').slice(0,18);
        wx.hidden=!weather;wx.parentElement.hidden=!weather&&!wx.parentElement.contains(day);
      }
    },
    destroy(){observer.disconnect();layer.remove()}
  };
}
