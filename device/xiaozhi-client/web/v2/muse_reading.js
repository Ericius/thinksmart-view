// Loaded on the first reading event, shared by all five themes.
const words = { waiting: '等待空闲', preparing: '正在准备', playing: '正在朗读', paused: '已暂停', finished: '已读完' };
const reasons = { interrupted: '已暂停', synthesis: '合成失败', audio: '播放中断' };
const paths = {
  pause: 'M9 5v14M15 5v14', resume: 'M7 4l12 8-12 8z', restart: 'M4 10a8 8 0 1 1 1.5 7M4 4v6h6',
  stop: 'M6 6h12v12H6z', fold: 'M5 15l7-7 7 7', close: 'M6 6l12 12M6 18L18 6',
  voice: 'M3 11v2M7.5 7v10M12 3v18M16.5 8v8M21 10v4'
};
const icon = name => '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + paths[name] + '"/></svg>';
let node, job, pending;
function mount() {
  if (!document.getElementById('tsReaderStyle')) {
    const style = document.createElement('style');
    style.id = 'tsReaderStyle';
    style.textContent = `
#tsReader { --inset-y:16px; position:fixed; left:50%; top:var(--inset-y); transform:translateX(-50%); z-index:9160;
  display:flex; align-items:center; gap:10px; width:min(704px,calc(100vw - 40px)); padding:14px 16px;
  background:var(--card); color:var(--t1); border-radius:26px; box-shadow:0 0 0 1px var(--hair),var(--shadow);
  user-select:none; -webkit-user-select:none; font:400 18px/1.3 "Noto Sans CJK SC","PingFang SC",sans-serif; }
#tsReader,#tsReader * { box-sizing:border-box; }
#tsReader svg { width:25px; height:25px; stroke:currentColor; stroke-width:2.2; fill:none; stroke-linecap:round; stroke-linejoin:round; }
#tsReader button { display:flex; flex:none; align-items:center; justify-content:center; gap:5px; height:56px; min-width:56px;
  border:0; border-radius:28px; color:var(--t1); background:var(--ctl); font:inherit; font-weight:700; padding:0; touch-action:manipulation; }
#tsReader button:active { opacity:.68; }
#tsReader .main { min-width:110px; padding:0 14px; color:var(--mu-ink); background:var(--mu-soft); border:1px solid var(--mu); }
#tsReader .fold { background:none; color:var(--t2); min-width:48px; }
#tsReader .copy { flex:1; min-width:0; margin:0 8px 0 3px; }
#tsReader .title { display:block; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:22px; font-weight:700; }
#tsReader .detail { display:flex; align-items:center; gap:8px; color:var(--t2); margin:5px 0 10px; font-size:17px; font-variant-numeric:tabular-nums; }
#tsReader .detail svg { width:20px; height:20px; color:var(--mu); }
#tsReader .count { margin-left:auto; }
#tsReader .track { height:5px; border-radius:3px; background:var(--ctl2); overflow:hidden; }
#tsReader .bar { height:100%; width:100%; transform-origin:left; background:var(--mu); }
#tsReader .mini, #tsReader [hidden], body.ringing #tsReader { display:none; }
#tsReader.folded { padding:4px 6px; border-radius:36px; width:auto; gap:5px; }
#tsReader.folded .mini { display:flex; color:var(--mu-ink); align-items:center; gap:9px; margin-left:12px; white-space:nowrap; }
#tsReader.folded :is(.copy,.again,.stop) { display:none; }
#tsReader.folded .fold svg { transform:rotate(180deg); }
html.ts-portrait #tsReader { top:50%; left:100%; transform-origin:0 0; transform:rotate(90deg) translate(-50%,var(--inset-y)); max-width:calc(100vh - 32px); }
html.ts-portrait.ts-rot270 #tsReader { left:0; transform:rotate(-90deg) translate(-50%,var(--inset-y)); }
body:has(#tsVoicePill.show,#tsNotice.show) #tsReader { --inset-y:88px; }
body:has(#tsVoiceCard.show,#tsMsgCard.show,#tsMuseActCard.show) #tsReader { visibility:hidden; pointer-events:none; }
@media (max-width:620px),(max-height:620px) {
  #tsReader:not(.folded) { display:grid; grid-template-columns:auto 1fr auto auto; padding:12px; }
  #tsReader .copy { grid-column:1/-1; margin:0; }
  #tsReader .main { grid-column:2; grid-row:2; }
  #tsReader.folded { font-size:16px; }
  #tsReader.folded .main { min-width:88px; }
}
`;
    document.head.append(style);
  }
  node = document.createElement('section');
  node.id = 'tsReader';
  node.setAttribute('aria-label', 'Muse 朗读');
  node.innerHTML = `
    <div class="copy"><span class="title" dir="auto"></span>
      <div class="detail">${icon('voice')} <span class="state"></span><span class="count"></span></div>
      <div class="track" role="progressbar" aria-label="朗读进度"><div class="bar"></div></div>
    </div>
    <div class="mini">${icon('voice')}<span></span></div>
    <button class="main" type="button"></button>
    <button class="again" type="button" aria-label="从头朗读" data-action="restart">${icon('restart')}</button>
    <button class="stop" type="button" data-action="stop"></button>
    <button class="fold" type="button" aria-label="收起" aria-expanded="true">${icon('fold')}</button>`;
  node.addEventListener('click', onClick);
  document.body.append(node);
}
function fold(state) {
  node.classList.toggle('folded', state);
  const btn = node.querySelector('.fold');
  btn.setAttribute('aria-expanded', String(!state));
  btn.setAttribute('aria-label', state ? '展开' : '收起');
}
function showError(text) {
  if (typeof window.toast === 'function') window.toast(text, 'error');
  else if (node) {
    fold(false);
    node.querySelector('.state').textContent = text;
  }
}
async function onClick(e) {
  const button = e.target.closest('button');
  if (!button || !job) return;
  if (button.classList.contains('fold')) return fold(!node.classList.contains('folded'));
  const action = button.dataset.action;
  if (pending && action !== 'stop') return;
  const {job_id, version} = job;
  const task = pending = new AbortController();
  const timer = setTimeout(() => task.abort(), 5000);
  try {
    const response = await fetch('/api/muse/read', {method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action, job_id, version}), signal:task.signal});
    const result = await response.json();
    if (!result.ok && job?.job_id === job_id) showError(result.error || '请重试');
  } catch {
    if (job?.job_id === job_id) showError('连接中断，请重试');
  } finally {
    clearTimeout(timer);
    if (pending === task) pending = null;
  }
}
export function render(next) {
  if (!next?.job_id) {
    node?.remove();
    node = job = pending = null;
    return;
  }
  if (!node) mount();
  const changed = next.job_id !== job?.job_id;
  if (changed || next.status !== job?.status) {
    const finished = next.status === 'finished', paused = next.status === 'paused';
    const action = finished ? 'restart' : paused ? 'resume' : 'pause';
    const main = node.querySelector('.main');
    main.dataset.action = action;
    main.innerHTML = icon(action) + (finished ? '再读' : paused ? '继续' : '暂停');
    node.querySelector('.again').hidden = finished;
    const stop = node.querySelector('.stop');
    stop.innerHTML = icon(finished ? 'close' : 'stop');
    stop.setAttribute('aria-label', finished ? '关闭' : '停止朗读');
    node.querySelector('.title').textContent = next.title;
    if (changed || finished || next.reason === 'synthesis' || next.reason === 'audio') fold(false);
    if (next.reason === 'interrupted') fold(true);
  }
  job = next;
  const percent = Math.max(0, Math.min(100, job.percent | 0));
  node.querySelector('.state').textContent = reasons[job.reason] || words[job.status];
  node.querySelector('.count').textContent = '第 ' + job.part + ' / ' + job.parts + ' 段　' + percent + '%';
  node.querySelector('.mini span').textContent = '朗读 ' + percent + '%';
  node.querySelector('.track').setAttribute('aria-valuenow', percent);
  node.querySelector('.bar').style.transform = 'scaleX(' + (percent / 100) + ')';
}
