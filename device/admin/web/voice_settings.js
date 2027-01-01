/* Voice forms in the authenticated admin UI. Stored keys never enter the DOM. */
const voiceForms = (() => {
  const el = id => document.getElementById(id);
  const grid = el('ttsModeGrid');
  grid.insertAdjacentHTML('beforeend', `
    <button type="button" class="v-card" data-tts="DoubaoV3TTS"><b>豆包 3.0<i></i></b><small>火山引擎在线合成</small></button>`);
  grid.insertAdjacentHTML('afterend', `
    <div id="ttsBox-DoubaoV3TTS" hidden>
      <div class="note">需要开通语音合成 3.0。试听和使用均可能计费，试听不会切换当前声音。</div>
      <div class="cfg-grid">
        <div class="field">
          <div class="lbl-row"><label for="ttsSeedKey">API Key</label>
            <button class="chip" type="button" data-clrsec="ttsSeedKey" id="clrBtn-ttsSeedKey" hidden>清除已存密钥</button>
          </div>
          <div class="sec-wrap">
            <input class="inp" type="password" id="ttsSeedKey" autocomplete="off" maxlength="512" spellcheck="false">
            <button class="sec-eye" type="button" data-eye="ttsSeedKey" aria-label="显示或隐藏密钥"><svg class="i s"><use href="#i-eye"/></svg></button>
          </div>
          <div class="chips"><button type="button" class="chip" id="ttsSeedReuse" aria-pressed="false">复用豆包识别密钥</button></div>
          <small id="ttsSeedHelp"></small>
        </div>
        <div class="field"><label for="ttsSeedChoice">音色</label>
          <select class="sel" id="ttsSeedChoice"></select>
          <input aria-label="自定义音色 ID" class="inp" type="text" id="ttsSeedId" hidden placeholder="输入音色 ID" maxlength="128" spellcheck="false" autocomplete="off">
        </div>
      </div>
      <div class="cfg-grid">
        <label class="field">语速倍数（0.5～2）
          <input class="inp" type="number" inputmode="decimal" id="ttsSeedSpeed" min="0.5" max="2" step="0.05">
        </label>
        <label class="field">音量倍数（0.5～2）
          <input class="inp" type="number" inputmode="decimal" id="ttsSeedVolume" min="0.5" max="2" step="0.05">
        </label>
      </div>
    </div>`);
  const box = el('ttsBox-DoubaoV3TTS');
  const choice = el('ttsSeedChoice'), custom = el('ttsSeedId');
  const key = el('ttsSeedKey'), reuse = el('ttsSeedReuse');
  let changed = false, useAsr = false;

  function syncReuse(on) {
    useAsr = on;
    reuse.classList.toggle('on', on);
    reuse.setAttribute('aria-pressed', String(on));
    reuse.textContent = on ? '已选识别密钥 · 取消' : '复用豆包识别密钥';
    if (on) {
      cfgUi.clearSecrets.ttsSeedKey = false;
      key.placeholder = '将复用已保存的识别密钥';
    } else syncClearSecretUi(key.id);
    key.disabled = on;
    el('clrBtn-ttsSeedKey').hidden = on || !cfgUi.secretMeta.ttsSeedKey?.isSet;
    el('ttsSeedHelp').textContent = reuse.disabled ? '复用需要先保存新版识别 API Key，旧版令牌不适用。' :
      on ? '保存时复制一次，请确认该项目已开通合成权限。' : '单独填写密钥，或复用同一项目的识别密钥。';
  }
  function edit() {
    changed = true;
    clearPendingTtsPv();
    setTestMsg('resTestTts', '', '');
  }
  reuse.addEventListener('click', () => {
    syncReuse(!useAsr);
    edit();
    touchCfg(reuse);
  });
  box.addEventListener('input', edit);
  box.addEventListener('change', () => { custom.hidden = !!choice.value; edit(); });
  el('clrBtn-ttsSeedKey').addEventListener('click', edit);

  function fill(cfg) {
    const voices = cfg.voices || {};
    choice.replaceChildren(...Object.entries(voices).map(([id, name]) => new Option(name + ' 3.0', id)),
                           new Option('自定义音色 ID', ''));
    choice.value = Object.hasOwn(voices, cfg.voice) ? cfg.voice : '';
    custom.hidden = !!choice.value;
    custom.value = choice.value ? '' : cfg.voice || '';
    el('ttsSeedSpeed').value = cfg.speed ?? 1;
    el('ttsSeedVolume').value = cfg.volume ?? 1;
    key.type = 'password';
    setSecretHint(key.id, cfg.key_set, '', '火山引擎 API Key');
    reuse.disabled = !cfg.can_reuse;
    syncReuse(false);
    changed = false;
  }
  function draft(force = false) {
    const clear = !!cfgUi.clearSecrets.ttsSeedKey;
    if (!force && !changed && !clear) return undefined;
    return {
      voice: choice.value || custom.value.trim(),
      speed: el('ttsSeedSpeed').valueAsNumber,
      volume: el('ttsSeedVolume').valueAsNumber,
      api_key: useAsr ? '' : key.value.trim(),
      reuse_asr: useAsr, clear_api_key: clear,
    };
  }
  function chips(id, options, selected, attr) {
    el(id).replaceChildren(...options.map(name => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = name === selected ? 'chip on' : 'chip';
      b.dataset[attr] = name;
      b.textContent = name;
      return b;
    }));
  }
  function openai(oa, model, voice) {
    chips('ttsOaModelChips', oa.models || ['Qwen3-TTS-12Hz-1.7B-Base-bf16', 'tts-1', 'tts-1-hd', 'gpt-4o-mini-tts'], model, 'oamchip');
    chips('ttsOaVoiceChips', oa.voices || ['xiaohe', 'alloy', 'nova', 'shimmer', 'echo', 'onyx'], voice, 'oavchip');
  }
  return {fill, draft, openai};
})();
