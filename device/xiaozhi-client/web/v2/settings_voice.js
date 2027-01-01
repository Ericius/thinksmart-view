// Lazy settings extension. All five desktops share this sheet and its disposal.
document.currentScript.mountSettings = function ({listen, clean, api, val, row, step}) {
  const labels = {IndexStreamTTS: '最自然', EdgeTTS: '音色多', DoubaoV3TTS: '在线合成'};
  let pending, sound, watchdog, current, awaitingTap = false;
  const selected = (key, base) => val('assistant', key, base);
  const control = (key, id, text, on, info = '') =>
    `<button type="button" class="${on ? 'on' : ''}" data-c="seg" data-p="assistant" data-k="${key}" data-v="${esc(id)}">${esc(text)}${info ? '<small>' + esc(info) + '</small>' : ''}</button>`;

  function engines(t, eng) {
    const list = t.engines;
    if (list.length < 2) return '';
    const buttons = list.map(e => control('tts_engine', e.id, e.label, e.id === eng, labels[e.id] || '自定义'));
    const cols = list.length === 3 ? ' three' : '';
    return `<div class="rw col"><div class="lb"><b>用哪个声音</b></div><div class="opts${cols}">${buttons.join('')}</div></div>`;
  }
  function seed(t, eng) {
    const cfg = t.doubao_v3;
    if (!cfg) return '';
    if (!t.engines.some(e => e.id === 'DoubaoV3TTS')) {
      return row('豆包语音合成 3.0', '在网页后台「说话的声音」配置密钥后可用', '');
    }
    if (eng !== 'DoubaoV3TTS') return '';
    const voices = {...cfg.voices};
    if (!Object.hasOwn(voices, cfg.voice)) voices[cfg.voice] = '自定义';
    const voice = selected('doubao_v3_voice', cfg.voice);
    current = {doubao_v3_voice: voice, doubao_v3_speed: selected('doubao_v3_speed', cfg.speed),
               doubao_v3_volume: selected('doubao_v3_volume', cfg.volume)};
    const buttons = Object.entries(voices).map(([id, name]) => control('doubao_v3_voice', id, name, id === voice));
    const times = x => Number(x).toFixed(2).replace(/0$/, '') + ' 倍';
    const caption = awaitingTap ? '播放' : pending || sound ? '停止' : '试听';
    return `<div class="rw col"><div class="lb"><b>豆包音色</b></div><div class="opts voices">${buttons.join('')}</div></div>`
      + row('语速', '', step('assistant', 'doubao_v3_speed', cfg.speed, .5, 2, .05, times))
      + row('说话音量', '', step('assistant', 'doubao_v3_volume', cfg.volume, .5, 2, .05, times))
      + row(voices[voice] + ' · 3.0', '试听和使用可能计费', `<button class="bt" type="button" data-voice-preview>${caption}</button>`);
  }

  const panel = document.getElementById('settingsPanel');
  function label(value) {
    const btn = panel.querySelector('[data-voice-preview]');
    if (btn) btn.textContent = value;
  }
  function stop() {
    clearInterval(watchdog);
    awaitingTap = false;
    pending?.abort();
    pending = null;
    if (sound) {
      sound.onended = null;
      sound.pause();
      sound.removeAttribute('src');
      sound.load();
      sound = null;
    }
    label('试听');
  }
  function available() {
    const ui = window.__tsUi?.status || {};
    return !document.hidden && !window.__tsUi?.reading && !ui.wake_busy && (!ui.state || ui.state === 'idle') && !ui.muse_call
      && !['saver', 'blank'].includes(ui.screen_phase) && !!panel.querySelector('[data-voice-preview]')?.offsetWidth;
  }
  async function start(ctl) {
    const retry = awaitingTap;
    awaitingTap = false;
    label('停止');
    try { await sound.play(); } catch (err) {
      if (ctl.signal.aborted) return;
      // Some WebKit builds require a gesture *after* the network response.
      if (!retry && err.name === 'NotAllowedError') {
        awaitingTap = true;
        label('播放');
      } else {
        stop();
        toast('试听播放失败', 'error');
      }
    }
  }
  async function play() {
    if (awaitingTap && available()) return start(pending);
    if (pending || sound) return stop();
    if (!available()) return toast('请在空闲时试听');
    const ctl = pending = new AbortController();
    label('停止');
    const until = performance.now() + 30000;
    watchdog = setInterval(() => { if (!available() || performance.now() > until) stop(); }, 150);
    const res = await api('/api/settings', {part: 'voice_preview', values: current},
                          {readOnly: true, signal: ctl.signal, timeoutMs: 14000});
    if (ctl.signal.aborted) return;
    if (!available()) return stop();
    if (!res.ok || !res.audio) {
      stop();
      return toast(res.error || '没有收到试听音频', 'error');
    }
    sound = new Audio('data:audio/wav;base64,' + res.audio);
    sound.onended = stop;
    return start(ctl);
  }
  listen(panel, 'click', e => {
    if (e.target.closest('[data-voice-preview]')) play();
    else if (pending || sound) stop();
  }, true);
  listen(panel, 'pointerdown', e => {
    if ((pending || sound) && !e.target.closest('[data-voice-preview]')) stop();
  }, true);
  listen(window, 'ts-settings-section', stop);
  listen(window, 'ts-reading', stop);
  listen(window, 'pagehide', stop);
  clean(stop);
  return {engines, seed, stop};
};
