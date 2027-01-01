'use strict';
let kmFormRevision = 0, cfFormRevision = 0;

function hasCF(mode) { return mode === 'cf' || mode === 'cf_kuma'; }
function hasKuma(mode) { return mode === 'kuma' || mode === 'both' || mode === 'cf_kuma'; }

function clearCFTest() {
  cfFormRevision++;
  setTestMsg('resTestCF', '', '');
}
function syncCFPassword() {
  const host = $('cfHost'), input = $('cfPassword');
  const same = host.value.trim().replace(/\/+$/, '') === host.dataset.saved && input.dataset.saved === '1';
  $('cfClearBox').hidden = !same || !!input.value;
  if ($('cfClearBox').hidden) $('cfClear').checked = false;
  input.disabled = $('cfClear').checked;
  input.placeholder = same && !input.disabled ? '已保存，原地址留空沿用' : '公开面板留空';
}
function cfPayload() {
  return { cf_url: $('cfHost').value.trim(), cf_proxy: $('cfProxy').value.trim(),
           cf_password: $('cfPassword').value, cf_clear: $('cfClear').checked };
}

function paintMonitorForm(ex, keep) {
  const [nzCls, nzTxt] = { ok: ['ok', ex.nezha_servers + ' 台服务器'], down: ['warn', '连不上'], empty: ['warn', '没有服务器'],
    wait: ['acc', '正在连接'], unset: ['', '还没填地址'] }[ex.nezha_state] || ['', '监控没有运行'];
  const active = ex.monitor_source || 'nezha', cf = hasCF(active);
  $('cfSrvPill').className = 'pill ' + (cf ? nzCls : 'acc');
  $('cfSrvPill').innerHTML = '<i></i>' + esc(cf ? nzTxt : ex.cf_url ? '已保存' : '只读');
  $('cfWhy').textContent = !cf ? '' : ex.nezha_state === 'down' ? ex.nezha_reason || 'CF 面板暂时无法连接'
    : ex.nezha_state === 'empty' ? '面板已连接，暂时没有可见的服务器。' : '';
  $('cfWhy').hidden = !$('cfWhy').textContent;
  $('nzSrvPill').className = 'pill ' + (cf ? 'acc' : nzCls);
  $('nzSrvPill').innerHTML = `<i></i>${cf ? '未启用' : nzTxt}`;
  $('nzWhy').textContent = ex.nezha_state === 'down' ? `现在拿不到数据。${ex.nezha_reason || '连不上面板'}。`
    : ex.nezha_state === 'empty' ? '面板连上了，但没有看到服务器。到哪吒面板看一下，是不是都设成了「对游客隐藏」。' : '';
  $('nzWhy').hidden = cf || !$('nzWhy').textContent;
  const kmPill = $('kmSrvPill'), kmWhy = $('kmWhy');
  if (kmPill) {
    let kCls = 'acc', kTxt = '只读', kErr = '';
    if (ex.nezha_state === 'off') { kCls = ''; kTxt = '监控未运行'; }
    else if (ex.kuma_configured) {
      if (ex.kuma_stale) { kCls = 'warn'; kTxt = '待更新'; kErr = ex.kuma_error ? `Kuma 同步失败：${ex.kuma_error}` : 'Kuma 数据暂未刷新'; }
      else if (ex.kuma_down > 0) { kCls = 'bad'; kTxt = `${ex.kuma_down} 项异常 / ${ex.kuma_total || 0}`; }
      else if (ex.kuma_total > 0) { kCls = 'ok'; kTxt = `${ex.kuma_total} 项正常`; }
      else { kCls = 'acc'; kTxt = '正在同步'; }
    } else if (ex.kuma_url) { kCls = 'acc'; kTxt = '已保存'; }
    kmPill.className = 'pill ' + kCls;
    kmPill.innerHTML = `<i></i>${esc(kTxt)}`;
    if (kmWhy) { kmWhy.textContent = kErr; kmWhy.hidden = !kErr; }
  }
  if (!keep.has('nezha')) {
    if ($('kmUrl').value !== (ex.kuma_url || '') || $('kmKind').value !== (ex.kuma_kind || 'public')
        || $('monSource').value !== (ex.monitor_source || 'nezha') || $('kmKey').value) clearKumaTest();
    if ($('cfHost').value !== (ex.cf_url || '') || $('cfProxy').value !== (ex.cf_proxy || '')
        || $('monSource').value !== active || $('cfPassword').value || $('cfClear').checked) clearCFTest();
    $('monSource').value = active;
    $('cfHost').value = $('cfHost').dataset.saved = ex.cf_url || '';
    $('cfProxy').value = ex.cf_proxy || '';
    $('cfPassword').value = '';
    $('cfPassword').type = 'password';
    $('cfPassword').dataset.saved = ex.cf_key_saved ? '1' : '';
    $('cfForget').checked = $('cfClear').checked = false;
    $('kmKind').value = ex.kuma_kind || 'public';
    $('kmUrl').value = ex.kuma_url || '';
    $('kmUrl').dataset.saved = ex.kuma_url || '';
    delete $('kmUrl').dataset.public;
    $('kmKey').value = '';
    $('kmKey').type = 'password';
    $('kmKey').dataset.saved = ex.kuma_key_saved ? '1' : '';
    $('kmKey').placeholder = ex.kuma_key_saved ? '已保存，原地址留空沿用' : '填写指标接口的 API Key';
    $('kmForget').checked = false;
    $('kmForgetBox').dataset.saved = ex.kuma_url ? '1' : '';
    syncMonitorForm();
    $('nzHost').value = /^https?:\/\/(nezha\.)?example\.com$/.test(ex.nezha_host || '') ? '' : ex.nezha_host || '';
    $('nzProxy').value = ex.nezha_proxy != null ? ex.nezha_proxy : 'http://127.0.0.1:7890';
    for (const id of ['nzHost','nzProxy']) $(id).dataset.original = $(id).value;
  }
}

function syncMonitorForm() {
  const mode = $('monSource').value, priv = $('kmKind').value === 'metrics';
  const cf = hasCF(mode), kuma = hasKuma(mode);
  $('cfgNzCard').hidden = cf || mode === 'kuma';
  $('cfgCfCard').hidden = !cf;
  $('cfgKumaCard').hidden = !kuma;
  $('cfForgetBox').hidden = cf || !$('cfHost').dataset.saved;
  $('kmForgetBox').hidden = kuma || !$('kmForgetBox').dataset.saved;
  if ($('cfForgetBox').hidden) $('cfForget').checked = false;
  if ($('kmForgetBox').hidden) $('kmForget').checked = false;
  syncCFPassword();
  $('monNote').textContent = kuma && mode !== 'kuma'
    ? '默认显示' + (cf ? ' CF 服务器' : '哪吒') + '，点顶栏或左右滑动切换到服务监控。'
    : '切换数据源会保留原有配置。' + (mode === 'kuma' ? '当前只显示服务监控。' : '');
  $('kmKeyBox').hidden = !priv;
  $('kmUrlLabel').textContent = priv ? 'Kuma 站点地址' : '公开状态页地址';
  $('kmUrl').placeholder = priv ? 'https://kuma.example.com' : 'https://kuma.example.com/status/home';
  $('kmHelp').textContent = priv
    ? '使用 HTTPS 直连 /metrics。请在 Kuma 设置中生成 API Key。首次生成会停用指标接口原有的账号密码认证。更换地址需重新填写。'
    : '只显示此页面公开的服务。粘贴含 /status/ 的完整链接，无需账号或密钥。';
}
function clearKumaTest() {
  kmFormRevision++;
  setTestMsg('resTestKuma', '', '');
}
function clearNezhaTest() {
  nzFormRevision++;
  setTestMsg('resTestNezha', '', '');
}
function kumaPayload() {
  return { kuma_kind: $('kmKind').value, kuma_url: $('kmUrl').value.trim(),
    kuma_key: $('kmKind').value === 'metrics' ? $('kmKey').value.trim() : '' };
}
function buildNezhaPayload() {
  const mode = $('monSource').value;
  const payload = {monitor_source: mode,
    ...(!hasKuma(mode) ? {forget_kuma: $('kmForget').checked} : kumaPayload())};
  if (hasCF(mode)) Object.assign(payload, cfPayload());
  else if ($('cfForget').checked) payload.forget_cf = true;
  if (!hasCF(mode) && mode !== 'kuma') {
    for (const [id, key] of [['nzHost','nezha_host'],['nzProxy','nezha_proxy']]) {
      if ($(id).dataset.original !== $(id).value) payload[key] = $(id).value.trim();
    }
  }
  return payload;
}

function bindMonitorForm() {
  $('monSource').addEventListener('change', syncMonitorForm);
  $('kmKind').addEventListener('change', () => {
    const address = $('kmUrl'), old = address.value.trim();
    if ($('kmKind').value === 'metrics') {
      address.dataset.public = old;
      address.value = old.replace(/\/status\/[\w-]+\/?$/, '');
    } else {
      $('kmKey').value = '';
      const prior = address.dataset.public || '';
      if (prior && old === prior.replace(/\/status\/[\w-]+\/?$/, '')) address.value = prior;
    }
    syncMonitorForm();
  });
  $('kmUrl').addEventListener('input', () => {
    const savedU = ($('kmUrl').dataset.saved || '').trim().replace(/\/+$/, '');
    const curU = $('kmUrl').value.trim().replace(/\/+$/, '');
    const keySaved = $('kmKey').dataset.saved === '1';
    $('kmKey').placeholder = (keySaved && savedU && curU === savedU)
      ? '已保存，原地址留空沿用'
      : '地址变化后请填写新地址的 API Key';
  });

  for (const id of ['kmUrl','kmKind','kmKey','monSource']) {
    $(id).addEventListener('input', clearKumaTest);
    $(id).addEventListener('change', clearKumaTest);
  }
  for (const id of ['nzHost','nzProxy','monSource']) {
    $(id).addEventListener('input', clearNezhaTest);
    $(id).addEventListener('change', clearNezhaTest);
  }
  $('btnTestKuma').addEventListener('click', async e => {
    const b = e.currentTarget, gen = _authGen, rev = kmFormRevision;
    b.disabled = true;
    setTestMsg('resTestKuma', '正在测试…', '');
    try {
      const j = await api('api/settings/test', { method: 'POST', json: { kind: 'kuma', ...kumaPayload() }, timeout: 16000 });
      if (gen === _authGen && loggedIn && rev === kmFormRevision) setTestMsg('resTestKuma', '✓ ' + j.message, 'ok');
    } catch (err) {
      if (gen === _authGen && loggedIn && rev === kmFormRevision) setTestMsg('resTestKuma', '✕ ' + err.message, 'bad');
    } finally {
      b.disabled = false;
    }
  });

  for (const id of ['cfHost','cfPassword','cfProxy','cfClear','monSource']) {
    for (const event of ['input', 'change']) $(id).addEventListener(event, () => {
      clearCFTest();
      syncCFPassword();
    });
  }
  $('btnTestCF').addEventListener('click', e => {
    const rev = cfFormRevision;
    return runLiveTest(e.currentTarget, 'resTestCF', {kind:'cf', ...cfPayload()}, 16000, () => rev === cfFormRevision);
  });
}
