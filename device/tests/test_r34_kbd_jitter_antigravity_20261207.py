#!/usr/bin/env python3
"""Regression tests for ThinkSmart on-screen keyboard vertical jitter fix (all pages)."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    from .test_music_page import music_page
except ImportError:      # run as a single file
    from test_music_page import music_page


TESTS_DIR = Path(__file__).resolve().parent
IS_REPO = (TESTS_DIR.parent / 'kiosk' / 'web' / 'keyboard.js').is_file()
DEV_DIR = TESTS_DIR.parent if IS_REPO else None


def _path(dev_rel: str, repo_rel: str) -> Path:
    if IS_REPO:
        return DEV_DIR / repo_rel
    return Path(dev_rel)


def _rule_body(css: str, selector: str) -> str:
    m = re.search(re.escape(selector) + r'\s*\{([^}]*)\}', css)
    assert m, f'missing CSS rule for {selector!r}'
    return m.group(1)


def _px(body: str, prop: str) -> int:
    m = re.search(rf'(?:^|;)\s*{re.escape(prop)}\s*:\s*(\d+)px\b', body)
    assert m, f'missing {prop} px in {body!r}'
    return int(m.group(1))


def _pad_tb(body: str) -> int:
    m = re.search(r'(?:^|;)\s*padding\s*:\s*(\d+)px(?:\s+(\d+)px)?(?:\s+(\d+)px)?', body)
    assert m, f'missing padding in {body!r}'
    top = int(m.group(1))
    bot = int(m.group(3)) if m.group(3) is not None else top
    return top + bot


GI_EVAL = """
import sys
try:
    import gi
    for v in ('4.1', '4.0', '6.0'):
        try:
            gi.require_version('JavaScriptCore', v)
            break
        except ValueError:
            pass
    from gi.repository import JavaScriptCore
except Exception:
    sys.stdout.write('NOENGINE')
    sys.exit(0)
ctx = JavaScriptCore.Context()
val = ctx.evaluate(open(sys.argv[1], encoding='utf-8').read() + '\\n__out', -1)
exc = ctx.get_exception()
sys.stdout.write('JSERROR ' + exc.get_message() if exc else val.to_string())
"""


def _run_js(src: str):
    with tempfile.TemporaryDirectory(prefix='r34-kbd-') as d:
        f = Path(d) / 'run.js'
        f.write_text(src, 'utf-8')
        for py in dict.fromkeys((sys.executable, '/usr/bin/python3')):
            if not py or not os.path.exists(py):
                continue
            r = subprocess.run([py, '-I', '-c', GI_EVAL, str(f)], capture_output=True, text=True, timeout=60)
            out = r.stdout.strip()
            if out == 'NOENGINE':
                continue
            if r.returncode != 0 or not out.startswith('{'):
                raise AssertionError((out + '\n' + r.stderr)[-2000:])
            return json.loads(out)
    return None


class KeyboardJitterRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kb_p = _path('/usr/local/share/thinksmart-kiosk/keyboard.js', 'kiosk/web/keyboard.js')
        cls.kb = cls.kb_p.read_text(encoding='utf-8')
        cls.ho = _path('/usr/local/share/thinksmart-monitor/home_overlay.js', 'monitor/web/home_overlay.js').read_text(encoding='utf-8')
        cls.app_css = _path('/opt/thinksmart/client/current/web/v2/app.css', 'xiaozhi-client/web/v2/app.css').read_text(encoding='utf-8')
        cls.app_js = _path('/opt/thinksmart/client/current/web/v2/app.js', 'xiaozhi-client/web/v2/app.js').read_text(encoding='utf-8')
        cls.welcome = _path('/usr/local/share/thinksmart-kiosk/welcome.html', 'kiosk/web/welcome.html').read_text(encoding='utf-8')
        cls.home = _path('/usr/local/share/thinksmart-home/index.html', 'home/web/index.html').read_text(encoding='utf-8')
        cls.qq = music_page(_path('/usr/local/share/thinksmart-qqmusic/index.html', 'qqmusic/web/index.html'))
        cls.tutor = _path('/usr/local/share/thinksmart-tutor/index.html', 'tutor/web/index.html').read_text(encoding='utf-8')

    def test_01_keyboard_touch_and_layer_stability(self):
        kb = self.kb
        self.assertLess(self.kb_p.stat().st_size, 260_000)
        css = kb.split('const CSS = `', 1)[1].split('`;', 1)[0]
        for s in (
            'touch-action: none',
            'overscroll-behavior: none',
            'backface-visibility: hidden',
            'transform: translate3d(0, 105%, 0)',
            'transform: translate3d(0, 0, 0)',
            '.tskb-dock.open.settled { transition: none; }',
            '.tskb-key:active, .tskb-key.hit { background: var(--k-hit); }',
            '.tskb-cand:active, .tskb-pg:active { transform: translateZ(0); opacity: .72; }',
            '.tskb-cand.hit, .tskb-pg.hit { opacity: .72; }',
        ):
            self.assertIn(s, css)
        self.assertNotIn('scale(.95)', css)
        self.assertNotIn('scale(.94)', css)
        for s in (
            "root.addEventListener('touchstart', blockTouch, { passive: false })",
            "root.addEventListener('touchmove', blockTouch, { passive: false })",
            "dock.addEventListener('touchstart', blockDockTouch, { passive: false })",
            "dock.addEventListener('touchmove', blockDockTouch, { passive: false })",
            'setHit(b)',
            'clearHit()',
            'settleTimer',
            'scrollTimer',
            'if (!wasOpen || prevField !== el)',
        ):
            self.assertIn(s, kb)

    def test_02_zero_px_en_zh_height_parity_across_orientations(self):
        kb_css = self.kb.split('const CSS = `', 1)[1].split('`;', 1)[0]
        # Landscape (.tskb base)
        kb_r = _rule_body(kb_css, '.tskb')
        gap = _px(kb_r, 'gap')
        pad = _pad_tb(kb_r)
        key_h = _px(_rule_body(kb_css, '.tskb-key'), 'height')
        strip_h = _px(_rule_body(kb_css, '.tskb-cands'), 'height')
        zkey_h = _px(_rule_body(kb_css, 'html .tskb-dock .tskb.zh .tskb-key, .tskb.zh .tskb-key'), 'height')
        self.assertEqual(pad + 4 * key_h + 3 * gap, pad + strip_h + 4 * zkey_h + 4 * gap)

        # Portrait 8090 / home_overlay.js
        ho_pad = _pad_tb(_rule_body(self.ho, 'html.ts-portrait .tskb-dock .tskb'))
        ho_gap = _px(_rule_body(self.ho, 'html.ts-portrait .tskb-dock .tskb'), 'gap')
        ho_key = _px(_rule_body(self.ho, 'html.ts-portrait .tskb-dock .tskb-key'), 'height')
        ho_strip = _px(_rule_body(self.ho, 'html.ts-portrait .tskb-dock .tskb.zh .tskb-cands,html.ts-portrait .tskb-dock .tskb.zh .tskb-list,html.ts-portrait .tskb-dock .tskb.zh .tskb-cand,html.ts-portrait .tskb-dock .tskb.zh .tskb-pg'), 'height')
        ho_zkey = _px(_rule_body(self.ho, 'html.ts-portrait .tskb-dock .tskb.zh .tskb-key'), 'height')
        self.assertEqual(ho_pad + 4 * ho_key + 3 * ho_gap, ho_pad + ho_strip + 4 * ho_zkey + 4 * ho_gap)

        # Portrait welcome.html
        w_pad = _pad_tb(_rule_body(self.welcome, 'html.ts-portrait .tskb-dock .tskb'))
        w_gap = _px(_rule_body(self.welcome, 'html.ts-portrait .tskb-dock .tskb'), 'gap')
        w_key = _px(_rule_body(self.welcome, 'html.ts-portrait .tskb-dock .tskb-key'), 'height')
        w_strip = _px(_rule_body(self.welcome, 'html.ts-portrait .tskb-dock .tskb.zh .tskb-cands,\nhtml.ts-portrait .tskb-dock .tskb.zh .tskb-list,\nhtml.ts-portrait .tskb-dock .tskb.zh .tskb-cand,\nhtml.ts-portrait .tskb-dock .tskb.zh .tskb-pg'), 'height')
        w_zkey = _px(_rule_body(self.welcome, 'html.ts-portrait .tskb-dock .tskb.zh .tskb-key'), 'height')
        self.assertEqual(w_pad + 4 * w_key + 3 * w_gap, w_pad + w_strip + 4 * w_zkey + 4 * w_gap)

        # Portrait tutor/web/index.html
        t_pad = _pad_tb(_rule_body(self.tutor, 'html.portrait-ui .tskb-dock .tskb'))
        t_gap = _px(_rule_body(self.tutor, 'html.portrait-ui .tskb-dock .tskb'), 'gap')
        t_key = _px(_rule_body(self.tutor, 'html.portrait-ui .tskb-dock .tskb-key'), 'height')
        t_strip = _px(_rule_body(self.tutor, 'html.portrait-ui .tskb-dock .tskb.zh .tskb-cands,\nhtml.portrait-ui .tskb-dock .tskb.zh .tskb-list,\nhtml.portrait-ui .tskb-dock .tskb.zh .tskb-cand,\nhtml.portrait-ui .tskb-dock .tskb.zh .tskb-pg'), 'height')
        t_zkey = _px(_rule_body(self.tutor, 'html.portrait-ui .tskb-dock .tskb.zh .tskb-key'), 'height')
        self.assertEqual(t_pad + 4 * t_key + 3 * t_gap, t_pad + t_strip + 4 * t_zkey + 4 * t_gap)

    def test_03_all_portrait_scroll_shims_skip_tskb_dock(self):
        self.assertIn(".tskb-dock'", self.home)
        self.assertIn("el.closest('.tskb-dock')", self.home)
        self.assertIn(".tskb-dock'", self.qq)
        self.assertIn("el.closest('.tskb-dock')", self.qq)
        self.assertIn("t.closest('.tskb-dock')", self.app_js)
        self.assertIn(".tskb-dock')", self.tutor)
        self.assertIn("el.closest('.tskb-dock')", self.tutor)
        self.assertIn("t.closest('input, .tskb-dock')", self.welcome)
        self.assertIn('translate3d(0, -100%, 0)', self.app_css)
        self.assertIn("behavior: 'auto'", self.tutor.split("el.id === 'feynmanTxtInp'", 1)[1][:450])

    def test_04_jsc_syntax_and_touch_preventdefault_runtime(self):
        harness = r"""
var window = this, __timers = [], __tid = 0;
function setTimeout(fn){ __timers.push({id:++__tid, fn:fn}); return __tid; }
function clearTimeout(id){ __timers = __timers.filter(function(x){ return x.id !== id; }); }
function setInterval(){ return ++__tid; }
function clearInterval(){}
function addEventListener(){}
function getComputedStyle(){ return { visibility: 'visible' }; }
var innerHeight = 800;
function CustomEvent(t, i){ this.type = t; this.detail = i && i.detail; }
function InputEvent(t, i){ this.type = t; this.inputType = i && i.inputType; }
function KeyboardEvent(t, i){ this.type = t; this.key = i && i.key; }
window.dispatchEvent = function(){ return true; };
function El(t){ this.tagName=t.toUpperCase(); this.children=[]; this._cls=[]; this.dataset={}; this.attrs={}; this.handlers={}; this.style={setProperty:function(){}}; this.offsetHeight=316; this.clientWidth=600; this.isConnected=true; this.events=[]; this.value=''; this.selectionStart=0; this.selectionEnd=0; this.maxLength=-1; }
Object.defineProperty(El.prototype, 'className', {get:function(){return this._cls.join(' ');}, set:function(v){this._cls=String(v).split(/\s+/).filter(Boolean);}});
Object.defineProperty(El.prototype, 'classList', {get:function(){var el=this; return {add:function(){for(var i=0;i<arguments.length;i++)if(el._cls.indexOf(arguments[i])<0)el._cls.push(arguments[i]);}, remove:function(){var a=[].slice.call(arguments); el._cls=el._cls.filter(function(x){return a.indexOf(x)<0;});}, toggle:function(c,on){if(on===undefined)on=el._cls.indexOf(c)<0; if(on)this.add(c); else this.remove(c); return on;}, contains:function(c){return el._cls.indexOf(c)>=0;}};}});
Object.defineProperty(El.prototype, 'textContent', {get:function(){return this._t||'';}, set:function(v){this.children=[]; this._t=String(v);}});
El.prototype.appendChild = function(c){ c.parentNode = this; this.children.push(c); return c; };
El.prototype.removeChild = function(c){ this.children = this.children.filter(function(x){ return x !== c; }); c.parentNode = null; return c; };
El.prototype.addEventListener = function(t,f,opts){ (this.handlers[t]=this.handlers[t]||[]).push({fn:f, opts:opts}); };
El.prototype.getAttribute = function(n){ return n in this.attrs ? this.attrs[n] : null; };
El.prototype.setAttribute = function(n,v){ this.attrs[n] = String(v); };
El.prototype.dispatchEvent = function(e){ this.events.push(e); return true; };
El.prototype.getClientRects = function(){ return [1]; };
El.prototype.getBoundingClientRect = function(){ return {top:0, bottom:10}; };
El.prototype.scrollIntoView = function(){};
El.prototype.setRangeText = function(t,s,e){ this.value = this.value.slice(0,s)+t+this.value.slice(e); this.selectionStart=this.selectionEnd=s+t.length; };
var __doc = {focusin:[], focusout:[], keydown:[]};
var document = {head:new El('head'), body:new El('body'), documentElement:new El('html'), activeElement:null, getElementById:function(){return null;}, createElement:function(t){return new El(t);}, addEventListener:function(t,f){(__doc[t]=__doc[t]||[]).push(f);}};
""" + self.kb + r"""
var inp = new El('input'); inp.attrs.type = 'text'; document.body.appendChild(inp); document.activeElement = inp;
__doc.focusin.forEach(function(f){ f({target: inp}); });
var dock = document.body.children.filter(function(c){ return c.classList.contains('tskb-dock'); })[0];
var kbRoot = dock.children[0];
var touchStartPassiveFalse = (dock.handlers.touchstart || []).some(function(h){ return h.opts && h.opts.passive === false; });
var rootTouchMovePassiveFalse = (kbRoot.handlers.touchmove || []).some(function(h){ return h.opts && h.opts.passive === false; });
var ev = { cancelable: true, defaultPrevented: false, stopped: false, preventDefault: function(){ this.defaultPrevented = true; }, stopPropagation: function(){ this.stopped = true; } };
dock.handlers.touchstart[0].fn(ev);
var ev2 = { cancelable: true, defaultPrevented: false, stopped: false, preventDefault: function(){ this.defaultPrevented = true; }, stopPropagation: function(){ this.stopped = true; } };
kbRoot.handlers.touchmove[0].fn(ev2);
var __out = JSON.stringify({ dockTouch: touchStartPassiveFalse, rootMove: rootTouchMovePassiveFalse, dp1: ev.defaultPrevented, sp1: ev.stopped, dp2: ev2.defaultPrevented, sp2: ev2.stopped });
"""
        data = _run_js(harness)
        if data is None:
            self.skipTest('no JavaScriptCore engine')
        self.assertTrue(data['dockTouch'])
        self.assertTrue(data['rootMove'])
        self.assertTrue(data['dp1'] and data['sp1'])
        self.assertTrue(data['dp2'] and data['sp2'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
