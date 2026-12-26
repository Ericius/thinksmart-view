// 画报和相框共用解码、排版算法。每个使用方独立管理解码任务与画布。
document.currentScript.mountHomePart = function (part) {
'use strict';
const pfInflightImgs = new Set();
function pfAbortInflight() {
  for (const abort of Array.from(pfInflightImgs)) {
    try { abort(); } catch (_) {}
  }
  pfInflightImgs.clear();
}
function pfIsPortraitScreen() { return window.innerHeight > window.innerWidth; }
function pfPhotoUrl(p) {
  const id = (p && typeof p === 'object') ? p.id : p;
  const base = `/api/home/photos/file/${encodeURIComponent(id)}`;
  return (p && typeof p === 'object' && !p.remote && p.size_bytes) ? `${base}?v=${encodeURIComponent(p.size_bytes)}` : base;
}
function pfShuffle(arr) {
  const out = arr.slice();
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}
function pfPhotoOri(p) {
  if (!p) return 'unknown';
  const o = String(p.orientation || '').toLowerCase();
  if (o === 'landscape' || o === 'portrait' || o === 'square') return o;
  const w = Number(p.w) || 0, h = Number(p.h) || 0;
  if (w > 0 && h > 0) return w > h * 1.06 ? 'landscape' : (h > w * 1.06 ? 'portrait' : 'square');
  return 'unknown';
}
// 横屏两张竖图/方图并排，竖屏两张横图/方图上下拼；原地向后就近配对（不把第一张竖图推迟到一堆横图后面）
function pfPairUp(list) {
  const portScreen = pfIsPortraitScreen();
  const primaryOri = portScreen ? 'landscape' : 'portrait';
  const oris = list.map(pfPhotoOri);
  const used = new Uint8Array(list.length);
  const out = [];
  for (let i = 0; i < list.length; i++) {
    if (used[i]) continue;
    const o = oris[i];
    if (o !== primaryOri && o !== 'square') {
      used[i] = 1;
      out.push({ mode: 'auto', items: [list[i]] });
      continue;
    }
    let partner = -1, fallback = -1;
    for (let j = i + 1; j < list.length; j++) {
      if (used[j]) continue;
      const oj = oris[j];
      if (oj === o) { partner = j; break; }
      if (fallback < 0 && (oj === primaryOri || oj === 'square')) fallback = j;
    }
    const pick = partner >= 0 ? partner : fallback;
    if (pick >= 0) {
      used[i] = 1;
      used[pick] = 1;
      out.push({ mode: 'pair', vertical: portScreen, items: [list[i], list[pick]] });
    } else {
      used[i] = 1;
      out.push({ mode: 'auto', items: [list[i]] });
    }
  }
  return out;
}
// 那年今日（ImmichFrame 的 memories）：拍摄日期是往年的今天，返回几年前，否则 0
function pfMemoryYears(p) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String((p && p.taken_at) || ''));
  if (!m) return 0;
  const now = new Date();
  if (+m[2] !== now.getMonth() + 1 || +m[3] !== now.getDate()) return 0;
  const yrs = now.getFullYear() - (+m[1]);
  return yrs > 0 ? yrs : 0;
}
function pfBuildSlides(list, fitMode, orderMode) {
  let src = orderMode === 'shuffle' ? pfShuffle(list) : list.slice();
  if (orderMode === 'shuffle') {
    const mem = src.filter(p => pfMemoryYears(p) > 0);
    if (mem.length) src = mem.concat(src.filter(p => !pfMemoryYears(p)));
  }
  if (fitMode !== 'collage') return src.map(p => ({ mode: fitMode, items: [p] }));
  return pfPairUp(src);
}
function pfPreload(url, timeoutMs = 18000, track = true, signal = null) {
  return new Promise(resolve => {
    const img = new Image();
    let done = false;
    const finish = (ok, timedOut = false) => {
      if (done) return;
      done = true;
      clearTimeout(tid);
      img.onload = null;
      img.onerror = null;
      if (track) pfInflightImgs.delete(abortFn);
      if (signal) signal.removeEventListener('abort', abortFn);
      if (!ok || !img.naturalWidth || !img.naturalHeight) {
        try { img.src = ''; } catch (_) {}
        resolve({ ok: false, w: 0, h: 0, img: null, timedOut });
      } else {
        resolve({ ok: true, w: img.naturalWidth, h: img.naturalHeight, img, timedOut: false });
      }
    };
    const abortFn = () => finish(false, false);
    if (track) pfInflightImgs.add(abortFn);
    const tid = setTimeout(() => finish(false, true), timeoutMs);
    if (signal) {
      if (signal.aborted) { abortFn(); return; }
      signal.addEventListener('abort', abortFn, { once: true });
    }
    img.onload = () => {
      if (typeof img.decode === 'function') img.decode().then(() => finish(true, false), () => finish(true, false));
      else finish(true, false);
    };
    img.onerror = () => finish(false, false);
    img.src = url;
  });
}
/* tsFrost 开始 —— 磨砂玻璃底。主页 index.html（全屏相框、画报主题）和 home_overlay.js（屏保相框）里是同一段，改一处要两处一起改，测试会比对 */
// 照片缩到 80×50，先加一点浓度，再和错开几格的自己各取一半、来回叠 12 遍，得到一层匀净的柔光，拉满全屏就是磨砂。
// 不读像素（别的端口来的照片也能画），不用 CSS 模糊滤镜。两张照片时各铺一半，中间自然混在一起。
// willReadFrequently 是让 WebKit 用内存里的小画布：交给显卡反而慢。10 寸屏实测一张约 20 毫秒，都在淡入开始之前。
// 最后一步用高质量放大到 320×200：只放大到 160×100 能省 12 毫秒，但细看有横纹。
const tsFrostTmp = [];
let tsFrostGrain = '';
function tsFrostPad(i, w, h) {
  const c = tsFrostTmp[i] || (tsFrostTmp[i] = document.createElement('canvas'));
  if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
  const x = c.getContext('2d', { willReadFrequently: true });
  x.globalAlpha = 1;
  x.globalCompositeOperation = 'source-over';
  if (typeof x.clearRect === 'function') x.clearRect(0, 0, w, h);
  x.imageSmoothingEnabled = true;
  return x;
}
function tsFrost(imgs, sw, sh) {
  try {
    const list = (imgs || []).filter(im => im && im.naturalWidth && im.naturalHeight), n = list.length;
    if (!n || !sw || !sh) return null;
    const land = sw >= sh, W = land ? 80 : 50, H = land ? 50 : 80;
    const big = tsFrostPad(0, W * 4, H * 4), mid = tsFrostPad(1, W * 2, H * 2);
    list.forEach((im, i) => {
      const bw = land ? W * 4 / n : W * 4, bh = land ? H * 4 : H * 4 / n;
      const s = Math.max(bw / im.naturalWidth, bh / im.naturalHeight), cw = bw / s, ch = bh / s;
      big.drawImage(im, (im.naturalWidth - cw) / 2, (im.naturalHeight - ch) / 2, cw, ch, land ? bw * i : 0, land ? 0 : bh * i, bw, bh);
    });
    mid.drawImage(big.canvas, 0, 0, W * 2, H * 2);
    let a = tsFrostPad(2, W, H), b = tsFrostPad(3, W, H);
    a.drawImage(mid.canvas, 0, 0, W, H);
    b.drawImage(a.canvas, 0, 0);
    a.globalCompositeOperation = 'overlay';
    a.globalAlpha = .3;
    a.drawImage(b.canvas, 0, 0);
    a.globalCompositeOperation = 'source-over';
    for (const d of [1, -1, 2, -2, 3, -3]) {
      for (const [dx, dy] of [[d, 0], [0, d]]) {
        b.globalAlpha = 1; b.drawImage(a.canvas, 0, 0);
        b.globalAlpha = .5; b.drawImage(a.canvas, dx, dy);
        [a, b] = [b, a];
      }
    }
    const out = document.createElement('canvas');
    out.width = W * 4; out.height = H * 4;
    const o = out.getContext('2d', { willReadFrequently: true });
    o.imageSmoothingEnabled = true;
    o.imageSmoothingQuality = 'high';
    o.drawImage(a.canvas, 0, 0, W * 4, H * 4);
    return out;
  } catch (_) {
    return null;
  }
}
// 磨砂的细颗粒：画一小块随机灰点平铺，顺带盖住深色渐变里的色带。只画一次
function tsFrostGrainUrl() {
  if (tsFrostGrain) return tsFrostGrain;
  try {
    const c = document.createElement('canvas');
    c.width = c.height = 128;
    const x = c.getContext('2d'), d = x.createImageData(128, 128);
    for (let i = 0; i < d.data.length; i += 4) {
      d.data[i] = d.data[i + 1] = d.data[i + 2] = Math.random() < .5 ? 0 : 255;
      d.data[i + 3] = Math.random() * 15;
    }
    x.putImageData(d, 0, 0);
    tsFrostGrain = `url(${c.toDataURL('image/png')})`;
  } catch (_) {
    tsFrostGrain = 'none';
  }
  return tsFrostGrain;
}
function tsFrostFree() {
  for (const c of tsFrostTmp) if (c) { c.width = 0; c.height = 0; }
}
/* tsFrost 结束 */
// 完整显示时的背景（画报主题也用它）
function pfMakeBackdrop(img, sw, sh) { return tsFrost([img], sw, sh); }
function pfFmtTaken(t) {
  const m = /^(\d{4})-(\d{2})(?:-(\d{2}))?/.exec(String(t || ''));
  if (!m) return '';
  return m[3] ? `${+m[1]}年${+m[2]}月${+m[3]}日` : `${+m[1]}年${+m[2]}月`;
}

part.cleanup(() => { pfAbortInflight(); tsFrostFree(); });
return { pfInflightImgs, pfAbortInflight, pfIsPortraitScreen, pfPhotoUrl, pfShuffle, pfPhotoOri, pfPairUp, pfMemoryYears, pfBuildSlides, pfPreload, pfMakeBackdrop, pfFmtTaken, tsFrostFree, tsFrostGrainUrl };
};
