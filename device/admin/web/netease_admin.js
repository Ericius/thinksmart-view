/* ThinkSmart View Admin UI: NetEase Cloud Music QR login & settings card.
 * Self-mounts inside #cfgPage-music ("设置 -> 音乐") with zero bloat in admin/web/index.html.
 */
(() => {
  if (window.__tsNeteaseAdminInit) return;
  window.__tsNeteaseAdminInit = true;

  function showToast(msg) {
    if (typeof window.toast === 'function') window.toast(msg);
  }

  async function neAdminApi(path, opts) {
    if (typeof window.api === 'function') return window.api(path, opts);
    const method = (opts && opts.method) || 'GET';
    const headers = method !== 'GET' ? { 'X-TS-Admin': '1' } : {};
    let payload;
    if (opts && opts.json !== undefined) {
      headers['Content-Type'] = 'application/json';
      payload = JSON.stringify(opts.json);
    }
    const r = await fetch(`/admin/${path}`, { method, headers, body: payload, credentials: 'same-origin' });
    const j = await r.json();
    if (!r.ok || !j.ok) throw new Error((j && j.error) || `HTTP ${r.status}`);
    return j;
  }

  let card = null;
  let qrTimer = null;
  let qrKey = '';
  let qrSeq = 0;
  let qrInFlight = false;
  let qrDeadline = 0;
  let qrFailStreak = 0;

  function isCardVisible() {
    const musicPage = document.getElementById('cfgPage-music');
    const cfgView = document.querySelector('[data-view="cfg"]');
    if (!musicPage || musicPage.hidden) return false;
    if (cfgView && cfgView.hidden) return false;
    return !document.hidden;
  }

  function stopQr() {
    qrSeq++;
    if (qrTimer) {
      clearInterval(qrTimer);
      qrTimer = null;
    }
    qrKey = '';
    qrInFlight = false;
    qrDeadline = 0;
    qrFailStreak = 0;
  }

  function applyStatus(st) {
    if (!card || !st) return;
    const pill = card.querySelector('#neAdmPill');
    const note = card.querySelector('#neAdmNote');
    const outBtn = card.querySelector('#btnNeAdmLogout');
    const qualSel = card.querySelector('#neAdmQuality');
    const skipSw = card.querySelector('#neAdmSkipTrial');
    const u = st.user || null;

    if (st.logged_in) {
      pill.className = 'pill ok';
      pill.innerHTML = '<i></i>已登录';
      note.textContent = `当前账号：${(u && u.nickname) || '网易云用户'}${u && u.vip_type ? '（黑胶 VIP）' : ''}。大屏「音乐 → 网易云」与小智语音（如「用网易云放每日推荐」）均可直接使用。`;
      outBtn.hidden = false;
    } else {
      pill.className = 'pill';
      pill.innerHTML = '<i></i>未登录';
      note.textContent = '扫码登录网易云账号后，可在大屏浏览「每日推荐」「私人 FM」「我的歌单」，或直接对小智说「用网易云放歌」。';
      outBtn.hidden = true;
    }
    if (st.quality) qualSel.value = st.quality;
    skipSw.checked = !!st.skip_trial;
  }

  async function loadStatus(silent) {
    if (!card) return;
    try {
      const j = await neAdminApi('api/netease/status');
      applyStatus(j);
    } catch (err) {
      if (!silent) showToast(err.message || '读取网易云状态失败');
    }
  }

  async function startQr() {
    stopQr();
    const mySeq = ++qrSeq;
    const box = card.querySelector('#neAdmQrBox');
    const img = card.querySelector('#neAdmQrImg');
    const txt = card.querySelector('#neAdmQrStatus');
    box.hidden = false;
    img.removeAttribute('src');
    txt.textContent = '正在获取二维码…';
    try {
      const r = await neAdminApi('api/netease/qr/create', { method: 'POST', json: {} });
      if (mySeq !== qrSeq || box.hidden) return;
      qrKey = r.key || '';
      qrDeadline = Date.now() + 180000;
      qrFailStreak = 0;
      if (r.qr_data_url) img.src = r.qr_data_url;
      txt.textContent = '请用手机网易云音乐 APP 扫码登录';
      qrTimer = setInterval(async () => {
        if (mySeq !== qrSeq || !qrKey || box.hidden) {
          stopQr();
          return;
        }
        if (!isCardVisible()) return;
        if (Date.now() > qrDeadline) {
          stopQr();
          txt.textContent = '二维码已过期，请重新点击扫码登录';
          return;
        }
        if (qrInFlight) return;
        qrInFlight = true;
        try {
          const rChk = await fetch('/admin/api/netease/qr/check', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-TS-Admin': '1' },
            body: JSON.stringify({ key: qrKey }),
            credentials: 'same-origin',
            cache: 'no-store',
          });
          if (mySeq !== qrSeq) return;
          if (rChk.status === 401) {
            stopQr();
            box.hidden = true;
            if (typeof window.showLogin === 'function') window.showLogin();
            return;
          }
          const chk = await rChk.json();
          if (!rChk.ok || !chk || !chk.ok) {
            qrFailStreak++;
            if (qrFailStreak >= 5) {
              stopQr();
              txt.textContent = (chk && chk.error) || '检查扫码状态失败，请重试';
            }
            return;
          }
          qrFailStreak = 0;
          txt.textContent = chk.message || '等待扫码';
          if (chk.code === 800) {
            stopQr();
          } else if (chk.code === 803) {
            stopQr();
            if (chk.logged_in) {
              box.hidden = true;
              showToast('网易云音乐登录成功');
              loadStatus(true);
            }
          }
        } catch (_) {
          qrFailStreak++;
          if (qrFailStreak >= 5) {
            stopQr();
            txt.textContent = '网络异常，请重新点击扫码登录';
          }
        } finally {
          qrInFlight = false;
        }
      }, 2500);
    } catch (err) {
      if (mySeq === qrSeq) txt.textContent = err.message || '生成二维码失败';
    }
  }

  function mount() {
    const musicPage = document.getElementById('cfgPage-music');
    if (!musicPage || document.getElementById('cfgNeteaseCard')) return;

    card = document.createElement('div');
    card.className = 'card';
    card.id = 'cfgNeteaseCard';
    card.innerHTML = `
      <div class="card-hd">
        <h2>网易云音乐</h2>
        <span class="pill" id="neAdmPill"><i></i>检测中</span>
      </div>
      <div class="note" id="neAdmNote">正在读取网易云音乐状态…</div>
      <div class="act-bar">
        <button class="btn sm tint" type="button" id="btnNeAdmQr">网易云扫码登录</button>
        <button class="btn sm bad" type="button" id="btnNeAdmLogout" hidden>退出账号</button>
      </div>
      <div class="qr-box" id="neAdmQrBox" hidden>
        <img id="neAdmQrImg" alt="网易云登录二维码">
        <div>
          <b id="neAdmQrStatus">请用网易云 APP 扫码登录</b>
          <p class="lead">在手机网易云音乐点确认后，这里会自动完成登录并持久化保存。</p>
          <button class="btn sm" type="button" id="btnCloseNeAdmQr">关闭</button>
        </div>
      </div>
      <div class="cfg-grid">
        <label class="field">音质偏好
          <select class="sel" id="neAdmQuality">
            <option value="lossless">无损 FLAC（需黑胶 VIP）</option>
            <option value="exhigh">极高 320k</option>
            <option value="higher">较高 192k</option>
            <option value="standard">标准 128k</option>
          </select>
        </label>
      </div>
      <div class="sw-list">
        <label class="sw-row">
          <span>自动跳过 30 秒 VIP 试听<small>遇到仅返回 30 秒试听的 VIP 曲目时自动跳到下一首</small></span>
          <input class="sw" type="checkbox" id="neAdmSkipTrial">
        </label>
      </div>
    `;

    const qqCard = document.getElementById('cfgQqCard');
    if (qqCard && qqCard.nextSibling) musicPage.insertBefore(card, qqCard.nextSibling);
    else musicPage.appendChild(card);

    card.querySelector('#btnNeAdmQr').addEventListener('click', startQr);
    card.querySelector('#btnCloseNeAdmQr').addEventListener('click', () => {
      stopQr();
      card.querySelector('#neAdmQrBox').hidden = true;
    });
    card.querySelector('#btnNeAdmLogout').addEventListener('click', async () => {
      try {
        const j = await neAdminApi('api/netease/logout', { method: 'POST', json: {} });
        applyStatus(j);
        showToast('已退出网易云音乐账号');
      } catch (err) {
        showToast(err.message || '退出失败');
      }
    });
    card.querySelector('#neAdmQuality').addEventListener('change', async e => {
      try {
        const j = await neAdminApi('api/netease/settings', { method: 'POST', json: { quality: e.target.value } });
        applyStatus(j);
        showToast('网易云音质设置已保存');
      } catch (err) {
        showToast(err.message || '保存失败');
        loadStatus(true);
      }
    });
    card.querySelector('#neAdmSkipTrial').addEventListener('change', async e => {
      try {
        const j = await neAdminApi('api/netease/settings', { method: 'POST', json: { skip_trial: e.target.checked } });
        applyStatus(j);
        showToast(e.target.checked ? '已开启跳过 30 秒试听' : '已关闭跳过试听');
      } catch (err) {
        showToast(err.message || '保存失败');
        loadStatus(true);
      }
    });

    const syncVisibility = () => {
      if (isCardVisible()) {
        loadStatus(true);
      } else {
        stopQr();
        const box = card.querySelector('#neAdmQrBox');
        if (box) box.hidden = true;
      }
    };
    const mo = new MutationObserver(syncVisibility);
    mo.observe(musicPage, { attributes: true, attributeFilter: ['hidden'] });
    const cfgView = document.querySelector('[data-view="cfg"]');
    if (cfgView) mo.observe(cfgView, { attributes: true, attributeFilter: ['hidden'] });
    if (isCardVisible()) loadStatus(true);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();
