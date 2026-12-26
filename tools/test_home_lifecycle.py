"""Run with python3 -B tools/test_home_lifecycle.py (Playwright, offline)."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

DEVICE = Path(__file__).resolve().parents[1] / "device"
THEMES = ("buddy", "gallery", "spectrum", "vista")
INIT = r"""
window.streams = new Set();
window.EventSource = class {
  constructor(url) { this.url = url; streams.add(this); }
  close() { streams.delete(this); }
  addEventListener() {}
};
// Drive only idle eviction timers manually. Animations, fades and network timers stay real.
const timeouts = new Map(), originalTimeout = window.setTimeout, cancel = window.clearTimeout;
window.setTimeout = (fn, ms, ...args) => {
  const id = originalTimeout(fn, ms, ...args);
  if (ms === 600000 && /releaseFrame|settingsView/.test(String(fn))) timeouts.set(id, fn);
  return id;
};
window.clearTimeout = id => { timeouts.delete(id); cancel(id); };
window.expire = () => {
  const n = timeouts.size;
  for (const [id, fn] of Array.from(timeouts)) { clearTimeout(id); fn(); }
  return n;
};
window.tracked = new Map();
for (const el of [document, window]) {
  const add = el.addEventListener, remove = el.removeEventListener;
  el.addEventListener = function (type, fn, opts) {
    if (/\/(?:static\/v2\/|buddy|gallery|spectrum|vista|photo_frame)/.test(new Error().stack)) tracked.set(fn, type);
    return add.call(this, type, fn, opts);
  };
  el.removeEventListener = function (type, fn, opts) {
    tracked.delete(fn);
    return remove.call(this, type, fn, opts);
  };
}
"""
INSPECT = """() => ({
  nodes: document.querySelectorAll('*').length,
  listeners: tracked.size,
  roots: Array.from(document.querySelectorAll('#tsGal,#tsBuddy,#tsVista,#tsSpectrum'), e=>e.id),
  hooks: ['Buddy','Gallery','Vista','Spectrum'].filter(t => window['ts'+t+'OnState']),
  sheets: Array.from(document.querySelectorAll('link[rel=stylesheet]'), e=>e.getAttribute('href')),
  canvases: document.querySelectorAll('canvas').length,
  meters: Array.from(streams).filter(s=>s.url.endsWith('/api/music/spectrum')).length
})"""


def run(browser, width, height):
    page = browser.new_page(viewport={"width": width, "height": height}, has_touch=True)
    page.set_default_timeout(6000)
    errors = []
    seen = Counter()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == 'error' and 'Failed to load resource' not in m.text else None)
    page.add_init_script(INIT)
    state = dict(home_theme=dict(active="vista"), plugins=dict(photos=True, qqmusic=True),
                 photos=dict(enabled=True, count=4, rev=1, cmd_seq=3),
                 music=dict(playing=False, volume=35, duration=90, elapsed=2,
                            track=dict(mid="test-track", name="Test", singer="Test")))
    root = DEVICE / 'home/web'
    v2 = DEVICE / 'xiaozhi-client/web/v2'

    def route(r):
        u = urlsplit(r.request.url)
        if u.hostname != '127.0.0.1':
            return r.abort()
        key = u.path
        seen[key] += 1
        body = {"ok": True}
        if key == "/api/home/state":
            body.update(state)
        elif key == "/api/home/photos":
            body.update(rev=1, photos=[dict(id=str(i), w=1280, h=800) for i in range(4)],
                        settings=dict(order='newest', fit_mode="blur", interval=60))
        elif key.startswith("/api/home/photos/file/"):
            return r.fulfill(path=root / 'vista/sea-l.webp')
        elif key == '/api/wifi':
            body.update(networks=[])
        elif key.startswith("/api/home/weather"):
            body["ok"] = False
        elif key == "/qrcode.js":
            return r.fulfill(path=DEVICE / 'kiosk/web/qrcode.js')
        elif key.startswith("/static/v2/"):
            return r.fulfill(path=v2 / key.split('/')[-1])
        elif key == "/" and u.port == 8090:
            return r.fulfill(path=v2 / "index.html")
        else:
            path = root / (key.lstrip('/') or 'index.html')
            if path.is_file() and root in path.resolve().parents:
                return r.fulfill(path=path)
        return r.fulfill(json=body)

    def theme(t):
        state['home_theme']['active'] = t
        page.evaluate('t => applyHomeTheme({active:t})', t)
        page.wait_for_function("t => document.documentElement.dataset.homeTheme === t", arg=t)
        page.wait_for_timeout(85)
        info = page.evaluate(INSPECT)
        assert info['hooks'] == ([t.title()] if t in THEMES else []), info
        assert len(info['roots']) == len(info['hooks']), info
        assert info['canvases'] == (1 if t == 'spectrum' else 0), info
        assert info['meters'] == (1 if t == 'spectrum' else 0), info
        if t == "spectrum":
            page.evaluate("""() => {
                for (let i=0; i<5; i++) setTimeout(() => {
                  for (const s of streams) if (s.url.endsWith('/api/music/spectrum'))
                    s.onmessage({data:JSON.stringify([.2+i*.1,.4,.8,.7])});
                },i*32);
            }""")
            page.wait_for_timeout(210)
            assert page.evaluate("document.querySelector('#tsSpectrum canvas').width > 0")
        return info

    page.route('**/*', route)
    try:
        page.goto('http://127.0.0.1:8095/', wait_until='domcontentloaded')
        page.wait_for_function("() => window.tsVistaDebug?.now()")
        page.wait_for_timeout(2300)
        assert not any(seen['/'+name+'.js'] for name in (*THEMES[:3], 'photo_core', 'photo_frame'))
        assert not page.locator('#pfStage').count()
        assert page.evaluate("document.querySelectorAll('#tsVista .vs-bg img').length") == 1
        state['music']['playing'] = True
        page.evaluate("m=>{st.music=m;render()}", state['music'])
        page.wait_for_timeout(180)
        initial = page.evaluate(INSPECT)
        for i in range(3):
            for t in THEMES:
                result = theme(t)
            assert initial == result, (initial, result)
        # Late scripts after a cancelled switch must not mount or register hooks.
        page.evaluate("() => ['buddy','spectrum','gallery','vista'].forEach(active=>applyHomeTheme({active}))")
        page.wait_for_timeout(350)
        assert initial == page.evaluate(INSPECT)
        assert not seen['/photo_frame.js']
        assert not seen['/photo_frame.css']
        page.evaluate("() => {pfCommand('open',4);pfCommand('close',5)}")
        page.wait_for_timeout(200)
        assert not page.locator('#pfStage').count()
        for seq in (6, 7):
            page.evaluate("seq => {pfCommand('open', seq);pfCommand('open', seq)}", seq)
            page.wait_for_selector('.pf-layer.active img')
            page.evaluate("() => pfCommand('pause')")
            assert page.evaluate('expire()') == 0
            page.evaluate("() => {pfCommand('resume');pfCommand('next')}")
            page.wait_for_function("""() => !!document.querySelector('.pf-layer.active img[src*="/file/1"]')""")
            page.evaluate('closePhotoFrame()')
            assert not page.locator('#photoFramePage img, #photoFramePage canvas').count()
            assert page.evaluate("expire()") == 1
            assert not page.locator('#pfStage').count()
            page.evaluate("seq=>handlePhotoStateSync({cmd_seq:seq,cmd_fresh:true,cmd_action:'open'})",seq)
            assert not page.evaluate("pfOpen()")
        assert initial == page.evaluate(INSPECT)
        classic = theme("classic")
        assert not page.locator('#tsGalTop,.vs-wxtabs,#ts-buddy-css,#ts-gallery-css').count()
        assert not page.evaluate("document.documentElement.style.getPropertyValue('--vs-photo')")
        assert not errors, errors
        print(width, height, 'themes', initial, 'after cycles', result, 'classic', classic["nodes"], flush=True)
        page.goto('http://127.0.0.1:8090/', wait_until='domcontentloaded')
        page.wait_for_timeout(230)
        assert not seen['/static/v2/settings.js'] and not page.locator('#settingsPanel').count()
        assert not seen['/api/settings']
        page.evaluate("() => {window.chatNode = $('messages'); openSettingsSheet('sys'); closeBaseSheets()}")
        page.wait_for_timeout(220)
        assert not page.locator('#settingsPanel').count()
        count = page.evaluate('tracked.size')
        for i in range(2):
            page.evaluate("window.__tsOpenSettings('display')")
            page.wait_for_selector('#settings.on #svSwitch')
            for section in ['voice', 'chat', 'weather', 'music', 'study', 'net', 'plugins', 'sys', 'sound', 'display']:
                page.evaluate("s=>window.__tsOpenSettings(s)", section)
                page.wait_for_timeout(85)
                assert page.locator('#settingsPanel .sec.on').get_attribute('data-sec') == section
                assert page.evaluate("window.chatNode === $('messages')")
            assert page.evaluate("expire()") == 0
            page.evaluate("closeBaseSheets()")
            page.wait_for_timeout(180)
            page.evaluate("window.__tsOpenSettings('sound')")
            assert page.evaluate('expire()') == 0
            page.evaluate("closeBaseSheets()")
            page.wait_for_timeout(150)
            assert page.evaluate('expire()') == 1
            assert not page.locator('#settingsPanel').count()
            assert page.evaluate("window.chatNode === $('messages')")
            assert page.evaluate('tracked.size') == count, page.evaluate('Array.from(tracked.values())')
            assert not errors, errors
        print('settings remount ok', flush=True)
    except Exception:
        print('errors', errors[:6], 'files', list(seen)[-14:], 'current', page.evaluate(INSPECT), flush=True)
        raise
    finally:
        page.close()


if __name__ == '__main__':
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser()
    parser.add_argument('--engine', choices=('chromium', 'webkit'), default='webkit')
    parser.add_argument('--executable')
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = getattr(pw, args.engine).launch(executable_path=args.executable)
        for w, h in ((800, 1280), (1920, 1200)):
            run(browser, w, h)
        browser.close()
