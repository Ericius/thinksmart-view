// Both local UIs render the same device-owned choice. IDs never come from the browser.
window.mountMuseRoom = function (root, submit) {
  root.innerHTML = '<style>' +
    '.mr-form{font-size:var(--mr-size,15px);line-height:1.55;color:var(--mr-fg);text-align:left;min-width:0}' +
    '.mr-form [hidden]{display:none!important}.mr-form p{margin:0;color:var(--mr-dim);overflow-wrap:anywhere}' +
    '.mr-options,.mr-actions,.mr-name{display:flex;align-items:center;gap:10px;margin:14px 0}' +
    '.mr-form button,.mr-form input{font:inherit;min-height:46px;min-width:0;padding:9px 15px;border:1px solid var(--line);border-radius:13px;background:var(--mr-well);color:var(--mr-fg);cursor:pointer}' +
    '.mr-form button{font-weight:700}.mr-options button,.mr-name input{flex:1}' +
    '.mr-options button[aria-pressed=true]{background:var(--mr-soft);border-color:var(--mr-accent);color:var(--mr-ink)}' +
    '.mr-options button[aria-pressed=true]:before{content:"✓";margin-right:6px}' +
    '.mr-form input{width:7em;cursor:text;user-select:text;-webkit-user-select:text}.mr-name button{flex:none}' +
    '.mr-form .mr-hint{padding:12px 16px;border-radius:13px;background:var(--mr-well);margin-top:12px}' +
    '.mr-actions{flex-wrap:wrap;margin-bottom:0}.mr-form button:disabled{opacity:.55;cursor:default}' +
    '.mr-actions .mr-primary{background:var(--mr-accent);color:var(--mr-on);border-color:transparent}' +
    '.mr-form .mr-report{display:flex;align-items:center;gap:10px;background:var(--mr-well);padding:12px 14px;border-radius:14px;margin-top:12px}' +
    '.mr-report b{color:var(--mr-fg)}.mr-report small{display:block;line-height:1.5;font-size:.86em;margin-top:2px}' +
    '.mr-report i{flex:none;width:9px;height:9px;border-radius:50%;background:var(--mr-dim)}.mr-report.ready i{background:var(--mr-accent)}' +
    '.mr-form .mr-state{font-size:.91em;color:var(--mr-ink);margin-top:10px}.mr-form .mr-error{color:var(--mr-warn);margin-top:8px}' +
    '@media(max-width:480px){.mr-form button,.mr-form input{padding:8px 9px}.mr-options,.mr-name{gap:6px}.mr-name label{display:none}}' +
    '</style><div class="mr-form">' +
    '<div class="mr-options" role="group" aria-label="对话位置"><button type="button" data-place="main">主会话</button><button type="button" data-place="device">本机专属</button></div>' +
    '<p class="mr-info"></p>' +
    '<div class="mr-name"><label>本机名称</label><input type="text" aria-label="本机名称" maxlength="24" data-kb-lang="zh" autocomplete="off" placeholder="本机名称"><button type="button" data-act="rename">保存名称</button></div>' +
    '<p class="mr-state"></p><div class="mr-report" hidden><i></i><p><b></b><small></small></p></div><p class="mr-hint"></p><p class="mr-error" role="status"></p>' +
    '<div class="mr-actions"><button type="button" class="mr-primary"></button><button type="button" data-act="retry">再次发送测试消息</button></div></div>';
  // A logout can reuse the host element. Bind only to this mount's controls.
  const form = root.querySelector('.mr-form');
  const get = s => form.querySelector(s), name = get('input'), apply = get('.mr-primary');
  let r, selected, busy = false, calling = false, online = false;
  function draw() {
    const device = selected === 'device', blocked = !!r.problem;
    const pending = r.pending && device;
    get('.mr-options').hidden = blocked;
    form.querySelectorAll('[data-place]').forEach(b => {
      b.setAttribute('aria-pressed', String(selected === b.dataset.place));
      b.disabled = busy;
    });
    get('.mr-info').textContent = blocked ? (r.problem === 'paired_again' ? '配对已更换，旧会话已隔离。' :
      r.problem === 'offline' ? '暂时无法确认配对，已暂停发送。请先恢复连接。' : '本机会话配置无法读取，已暂停发送。') :
      device ? '文字问答和语音通话共用本机的日常对话，跨天保留。名称仅本机可见。' :
      r.verified ? '用同一账号的主会话收发消息。实时通话仍记在本机日常对话里。' :
      '与同一账号的手机和其他屏共用主会话。启用本机专属后，日常对话和固定汇报各自独立。';
    const report = get('.mr-report');
    report.hidden = blocked || !(device || r.verified);
    report.classList.toggle('ready', r.reports === 'ready');
    get('.mr-report b').textContent = '固定汇报 · ' + (r.reports === 'ready' ? '已独立' :
      r.reports === 'unknown' ? '待检查' : '首次发送时单独建立');
    get('.mr-report small').textContent = '在本机专属对话里问“刚才的早报说了什么”，可引用最近两天已发送的汇报。';
    get('.mr-name').hidden = !device;
    name.disabled = busy;
    const rename = get('[data-act=rename]');
    rename.hidden = !r.verified;
    rename.disabled = busy || calling || name.value.trim() === r.name || !name.value.trim();
    get('.mr-state').textContent = blocked ? '' : (r.mode === 'device' ? '当前使用本机专属' : '当前使用主会话') +
      (device || r.pending || r.verified ? '　·　消息' + (r.verified ? '已验证' : '待确认') +
      '　·　通话' + (r.called ? '已验证' : '待验证') : '');
    const hint = calling ? '通话结束后可以更改对话位置。' : !r.ready ? '请先配对并连接 Muse。' :
      blocked ? '确认后将使用当前账号的主会话。旧记录不会合并。' :
      pending ? '上次结果待确认。检查不会发送消息。再次发送会沿用同一个会话。' :
      device && !r.verified ? '首次启用会发送一条消息，屏幕不播报。\n“' + r.test + '”' : '';
    get('.mr-hint').textContent = hint;
    get('.mr-hint').style.whiteSpace = 'pre-line';
    get('.mr-hint').hidden = !hint;
    const action = blocked ? 'reset' : pending ? 'check' : device && !r.verified ? 'create' : selected;
    apply.dataset.act = action;
    apply.textContent = busy ? '正在确认…' : ({reset:'确认使用主会话',create:'发送一条测试消息并启用',check:'检查并启用',main:'切回主会话',device:'切到本机专属'})[action];
    const retry = get('[data-act=retry]');
    retry.hidden = !pending;
    retry.disabled = apply.disabled = busy || calling || !r.ready || (!online && (pending || action === 'create'));
    get('.mr-actions').hidden = selected === r.mode && !blocked || !r.ready;
  }
  function sync(data, force = false) {
    const next = data && data.room;
    if (!next || !next.mode || busy) return;
    if (force || !r || next.revision !== r.revision || next.draft_key !== r.draft_key || next.problem !== r.problem) {
      const keepErr = !force && r && !r.pending && next.pending && !next.verified && !!get('.mr-error').textContent;
      selected = next.pending ? 'device' : next.mode;
      name.value = next.name;
      if (!keepErr) get('.mr-error').textContent = '';
    } else if (r.name !== next.name && name.value === r.name) name.value = next.name;
    const active = !!data.voice_call?.active, connected = !!data.connected;
    if (!force && r && JSON.stringify(next) === JSON.stringify(r) && active === calling && connected === online) return;
    r = next; calling = active; online = connected;
    draw();
  }
  name.addEventListener('input', draw);
  name.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); name.blur(); } });
  form.addEventListener('click', async e => {
    const b = e.target.closest('button');
    if (!b || b.disabled || busy || !r) return;
    get('.mr-error').textContent = '';
    if (b.dataset.place) { selected = b.dataset.place; draw(); return; }
    const action = b.dataset.act;
    if (!action) return;
    const body = {action, revision:r.revision};
    if (r.draft_key) body.draft_key = r.draft_key;
    if (selected === 'device') body.name = name.value.trim();
    busy = true; draw();
    try {
      const result = await submit(body);
      busy = false;
      sync({room:result.room,connected:online,voice_call:{active:calling}}, true);
    } catch (error) {
      busy = false; draw();
      get('.mr-error').textContent = error.message || '请刷新对话位置';
    }
  });
  return sync;
};
