// Loaded only when the user opens this plugin's settings.
(() => {
  'use strict';
  function open(api) {
    if (document.getElementById('didiPrefs')) return;
    const dlg = document.createElement('dialog');
    const ctrl = new AbortController();
    const find = s => dlg.querySelector(s);
    let rev, busy = false;
    dlg.id = 'didiPrefs';
    dlg.setAttribute('aria-labelledby','didiTitle');
    dlg.innerHTML = `<style>
      #didiPrefs {width:min(710px,94vw);max-height:90dvh;background:var(--surface);color:var(--text);
        border:1px solid var(--line);border-radius:20px;padding:clamp(14px,3vw,26px);overscroll-behavior:contain}
      #didiPrefs::backdrop {background:var(--shade)}
      #didiPrefs h2,#didiPrefs h3,#didiPrefs p {margin:0}
      #didiPrefs p {font-size:14px;line-height:1.65;color:var(--muted)}
      #didiPrefs a {color:var(--accent)}
      #didiPrefs .rowD {display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
      #didiPrefs label {display:grid;gap:5px;font-size:15px}
      #didiPrefs input {min-width:0;width:100%;box-sizing:border-box;padding:11px;
        color:var(--text);background:var(--surface-2);border:1px solid var(--line);border-radius:9px;font:inherit}
      #didiPrefs fieldset {display:grid;gap:14px;min-width:0;padding:0;margin:14px 0;border:0}
      #didiPrefs .whereD {display:grid;gap:8px;grid-template-columns:1fr 1.1fr 2.6fr auto;align-items:center;margin-bottom:10px}
      #didiPrefs [data-clear],#didiPrefs [role=alert] {color:var(--danger)}
      #didiPrefs [role=alert] {margin-bottom:9px}
      #didiPrefs [data-save] {margin-left:auto}
      #didiPrefs .actionsD {background:var(--surface);position:sticky;bottom:0;padding:9px 0 0;border-top:1px solid var(--line)}
      #didiPrefs .whereD input {scroll-margin-bottom:88px}
      @media(max-width:580px){
        #didiPrefs .whereD {grid-template-columns:1fr 1fr auto;padding:8px 0;border-bottom:1px solid var(--line)}
        #didiPrefs .whereD [name=address] {grid-column:1/-1;grid-row:2}
      }
    </style>
    <div class="rowD"><h2 id="didiTitle">滴滴打车</h2><button class="btn sm" data-close>关闭</button></div>
    <fieldset disabled>
      <p>保存后，在「出行」中单独打开开关。查地点和估价会把所选行程发给滴滴，订单由你在手机上确认。</p>
      <label>常用城市<input name="city" placeholder="例如，北京市" maxlength="32" autocomplete="off"></label>
      <label>滴滴 MCP Key<input name="key" type="password" maxlength="512" autocomplete="new-password" spellcheck="false"></label>
      <p><a href="https://mcp.didichuxing.com/" target="_blank" rel="noopener noreferrer">前往滴滴开放平台获取密钥 ↗</a>　密钥仅保存在这台设备上，读取设置时不会回传。</p>
      <div class="rowD"><h3>常用地点</h3><button class="btn sm" data-add>＋ 添加地点</button></div>
      <p>最多 12 个，简称不能重复。城市留空时，保存为当前常用城市。启用后，任何使用这台屏幕的人都能点选常用地点。语音只填草稿，点选常用地点或搜索才会向滴滴查询。</p>
      <div data-list></div>
    </fieldset>
    <p role="alert">正在读取设置…</p>
    <div class="rowD actionsD">
      <button class="btn sm" data-clear hidden>删除密钥和地点</button>
      <button class="btn primary" data-save disabled>保存设置</button>
    </div>`;
    const error = find('[role=alert]'), city = find('[name=city]'), key = find('[name=key]');
    const clear = find('[data-clear]'), add = find('[data-add]'), list = find('[data-list]');
    const save = find('[data-save]');
    function addPlace(p = {}) {
      if (list.childElementCount >= 12) return;
      const row = document.createElement('div');
      row.className = 'whereD';
      for (const [k, hint, max] of [['label','简称，如家',14],['city','所在城市',32],['address','具体地址或地点',72]]) {
        const input = document.createElement('input');
        input.name = k;
        input.maxLength = max;
        input.value = p[k] || '';
        input.placeholder = hint;
        input.setAttribute('aria-label',hint);
        input.autocomplete = 'off';
        row.appendChild(input);
      }
      const del = document.createElement('button');
      del.className = 'btn sm';
      del.textContent = '移除';
      del.onclick = () => { row.remove(); add.disabled = false; };
      row.appendChild(del);
      list.appendChild(row);
      add.disabled = list.childElementCount >= 12;
      return row;
    }
    function lock(state) {
      busy = state;
      clear.disabled = save.disabled = find('fieldset').disabled = state || rev === undefined;
    }
    async function request(action) {
      if (busy || (action && rev === undefined)) return;
      lock(true);
      const opts = {signal:ctrl.signal,noEtag:true};
      if (action) {
        opts.method = 'POST';
        opts.json = {action,rev};
        if (action === 'save') {
          const places = Array.from(list.children, row => Object.fromEntries(
            Array.from(row.querySelectorAll('input'), el => [el.name,el.value.trim()])));
          Object.assign(opts.json,{places,city:city.value.trim(),key:key.value.trim()});
        }
      }
      try {
        const data = await api('api/didi',opts);
        if (!dlg.open) return;
        if (action) return dlg.close();
        rev = data.rev;
        city.value = data.city;
        key.placeholder = data.configured ? '已保存，留空沿用原密钥' : '只填 Key，不要粘贴整条网址';
        data.places.forEach(addPlace);
        clear.hidden = !data.configured;
        error.textContent = '';
      } catch (e) {
        if (dlg.open) error.textContent = e.message || '无法访问配置，请重试';
      } finally {
        if (dlg.open) lock(false);
      }
    }
    find('[data-close]').onclick = () => dlg.close();
    save.onclick = () => request('save');
    clear.onclick = () => {
      if (window.confirm('确认从这台设备删除滴滴密钥、常用城市和全部常用地点？')) request('clear');
    };
    add.onclick = () => addPlace()?.querySelector('input').focus();
    dlg.onclose = () => {
      ctrl.abort();
      key.value = '';
      dlg.remove();
      dlg.replaceChildren();
    };
    document.body.appendChild(dlg);
    dlg.showModal();
    request();
  }
  window.tsDidiAdmin = {open};
})();
