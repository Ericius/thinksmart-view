#!/opt/thinksmart/client/current/.venv/bin/python
"""r85 (Claude, 2026-12-17): 第三套大屏主题「小伙伴」(buddy)：黑底中间住着会动的「球球」。

- 主题目录：小伙伴排在经典桌面、画报后面，和它们共用底栏格子（各自存顺序），没有背景选项；
- 主页服务：/buddy.js 有路由；
- 主页：buddy.js 在 gallery.js 之后、所有脚本最后加载一次；render() 通知小伙伴；小伙伴停在桌面上（不是夜里）时和画报
  一样只是「软暂停」（借 saverHold.gallery 那一位，不发常亮，屏幕照常调暗、熄屏）；
- 大屏外层：主页发 {buddyFeed:true} 才转语音（状态、音量最多每 66 毫秒一次、小智回答的文字），关掉就什么都不转
  （在 JavaScriptCore 里真的跑一遍外层这段）；
- buddy.js：样式守大屏规矩（整数 px、400/700 字重、字号不小于 15px、不用 backdrop-filter、动画只动 transform / opacity），
  html 上的状态类只写成 html.bd-xxx；夜里和熄屏程序一致；回答文字 → 表情的关键词和先后（在 JavaScriptCore 里跑）；
  语音消息只收 8090 大屏外层发来的；
- 后台主题商店：小伙伴有自己的效果图画法和说明，四张真机效果图（两块整屏 + 一条底栏，尺寸核对）。
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

TESTS_DIR = Path(__file__).resolve().parent
DEV_DIR = TESTS_DIR.parent
IS_REPO = (DEV_DIR / 'system' / 'bin' / 'thinksmart_themes.py').is_file()
SYS_BIN = (DEV_DIR / 'system' / 'bin') if IS_REPO else Path('/usr/local/bin')
HOME_PY = (DEV_DIR / 'home' / 'thinksmart-home.py') if IS_REPO else Path('/usr/local/bin/thinksmart-home.py')
HOME_WEB = (DEV_DIR / 'home' / 'web') if IS_REPO else Path('/usr/local/share/thinksmart-home')
ADMIN_WEB = (DEV_DIR / 'admin' / 'web') if IS_REPO else Path('/usr/local/share/thinksmart-admin')
BLANKER = (DEV_DIR / 'kiosk' / 'idle-blanker.py') if IS_REPO else Path('/usr/local/bin/idle-blanker.py')
OVERLAY_JS = (DEV_DIR / 'monitor' / 'web' / 'home_overlay.js') if IS_REPO else Path('/usr/local/share/thinksmart-monitor/home_overlay.js')

BUDDY_JS = HOME_WEB / 'buddy.js'
HTML_STATE = ('bd-on', 'bd-ui', 'bd-night', 'bd-cov')
FEED_START = '  /* 2026-12-17 Claude r85：小伙伴主题（球球）跟着语音动。'


def _load_themes():
    loader = importlib.machinery.SourceFileLoader('thinksmart_themes_r85', str(SYS_BIN / 'thinksmart_themes.py'))
    spec = importlib.util.spec_from_loader('thinksmart_themes_r85', loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _load_r46():
    f = TESTS_DIR / 'test_r46_screensaver_claude_20261210.py'
    spec = importlib.util.spec_from_file_location('r46_for_r85', f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _buddy_css() -> str:
    src = BUDDY_JS.read_text(encoding='utf-8')
    parts = []
    for name in ('QCSS', 'CSS'):
        m = re.search(rf'const {name} = `(.*?)`;', src, re.S)
        assert m, f'buddy.js: const {name} block missing'
        parts.append(m.group(1))
    return re.sub(r'/\*.*?\*/', '', '\n'.join(parts), flags=re.S)


def _webp_size(path: Path) -> tuple[int, int]:
    b = path.read_bytes()[:40]
    four = b[12:16]
    if four == b'VP8X':
        return 1 + int.from_bytes(b[24:27], 'little'), 1 + int.from_bytes(b[27:30], 'little')
    if four == b'VP8 ':
        return struct.unpack('<H', b[26:28])[0] & 0x3FFF, struct.unpack('<H', b[28:30])[0] & 0x3FFF
    v = int.from_bytes(b[21:25], 'little')
    return (v & 0x3FFF) + 1, ((v >> 14) & 0x3FFF) + 1


class BuddyCatalogTests(unittest.TestCase):
    def setUp(self):
        self.t = _load_themes()

    def test_01_buddy_in_catalog_sharing_the_dock(self):
        t = self.t
        resp = t.build_admin_themes_response({}, plugin_flags={})
        got = [x['id'] for x in resp['themes']]
        self.assertEqual(got, [x['id'] for x in t.HOME_THEMES_CATALOG])
        self.assertEqual(got[:3], ['classic', 'gallery', 'buddy'], '经典桌面排第一，新主题往后加')
        self.assertEqual(t.default_dock_order('buddy'), t.default_dock_order('classic'))
        bd = next(x for x in resp['themes'] if x['id'] == 'buddy')
        self.assertEqual((bd['name'], bd.get('preview_style')), ('小伙伴', 'buddy'))
        self.assertTrue(bd['capabilities'].get('dock_order'))
        self.assertFalse(bd['capabilities'].get('backdrop'))
        self.assertNotIn('backdrops', bd)
        self.assertEqual(t.theme_backdrops('buddy'), ())
        self.assertIsNone(t.normalize_backdrop('buddy', 'photos'))
        self.assertTrue(bd['summary'] and len(bd['tags']) >= 4)

    def test_02_switch_and_dock_order(self):
        t = self.t
        cfg = {'city': '演示城', 'themes': {'gallery': {'dock_order': t.default_dock_order('gallery'), 'backdrop': 'weather'}}}
        up, err, msg = t.apply_theme_update(cfg, {'active_theme': 'buddy'})
        self.assertIsNone(err)
        self.assertIn('小伙伴', msg)
        p = t.active_home_theme_payload(up)
        self.assertEqual(p['active'], 'buddy')
        self.assertEqual(p['dock_order'], t.default_dock_order('buddy'))
        self.assertNotIn('backdrop', p, '小伙伴没有背景选项')
        self.assertEqual(up['themes']['gallery']['backdrop'], 'weather', '换主题不能把画报的背景选择丢掉')
        order = list(reversed(t.default_dock_order('buddy')))
        up2, err2, _ = t.apply_theme_update(up, {'theme_id': 'buddy', 'dock_order': order})
        self.assertIsNone(err2)
        self.assertEqual(t.active_home_theme_payload(up2)['dock_order'], order)
        res, e, _ = t.apply_theme_update(up, {'theme_id': 'buddy', 'backdrop': 'photos'})
        self.assertIsNone(res)
        self.assertTrue(e)


class BuddyHomeTests(unittest.TestCase):
    def setUp(self):
        self.html = (HOME_WEB / 'index.html').read_text(encoding='utf-8')
        self.js = BUDDY_JS.read_text(encoding='utf-8')

    def test_03_route_and_page_hooks(self):
        self.assertIn("app.router.add_get('/buddy.js', static_file('buddy.js', 'application/javascript'))", HOME_PY.read_text(encoding='utf-8'))
        tag = '<script src="/buddy.js"></script>'
        self.assertEqual(self.html.count(tag), 1)
        self.assertTrue(self.html.rstrip().endswith('<script src="/gallery.js"></script>\n' + tag + '\n</body>\n</html>'),
                        '小伙伴在画报之后、主页所有脚本最后加载')
        self.assertIn("if (typeof tsBuddyOnState === 'function') tsBuddyOnState();", self.html)
        m = re.search(r'^\s*const gallery = (.*);$', self.html, re.M)
        self.assertIsNotNone(m)
        self.assertIn("(typeof tsBuddyHoldsSaver === 'function' && tsBuddyHoldsSaver())", m.group(1), '小伙伴借画报那一位软暂停')
        self.assertIn('post({ saverHold: { focus, night, muse, photo: photoHeld, museOpen, gallery } });', self.html)
        for name in ('window.tsBuddyOnState = onState', 'window.tsBuddyHoldsSaver = holdsSaver', 'window.tsBuddy = {'):
            self.assertIn(name, self.js)
        # 小伙伴用到的主页函数和变量都还在（改名了这里会红）
        for fn in ('musicAct', 'openMessages', 'openCountdownPage', 'syncSaverHold', 'upItems', 'safeCover', 'post', 'pluginOn'):
            self.assertRegex(self.html, rf'(function|const) {fn}\b', fn)
        for c in ('wIcon', 'cover0', 'ambCover', 'ambMeta', 'UP_ICON'):
            self.assertRegex(self.html, rf'const {c} = ', c)
        for v in ('lastWeatherBase', 'visible', 'st'):
            self.assertRegex(self.html, rf'let [^;\n]*\b{v}\b', v)
        self.assertIn('document.documentElement.dataset.homeTheme = active;', self.html)

    def test_04_css_house_rules(self):
        css = _buddy_css()
        self.assertEqual(re.findall(r'\d+\.\d+px', css), [], '只用整数 px')
        self.assertEqual(sorted(set(re.findall(r'font-weight:\s*(\d+)', css)) - {'400', '700'}), [])
        small = [int(x) for x in re.findall(r'font-size:\s*(\d+)px', css) if int(x) < 15]
        self.assertEqual(small, [], '字号不小于 15px')
        self.assertIn('Math.max(15, px(D * k))', self.js, 'Z 的字号按球的大小算，也不小于 15px')
        code = re.sub(r'/\*.*?\*/', '', self.js, flags=re.S)
        self.assertFalse('backdrop-filter' in code, '大屏上不用 backdrop-filter')
        kfs = re.findall(r'@keyframes \w+ \{(.*?)\}\s*\}', css, re.S)
        self.assertGreaterEqual(len(kfs), 15)
        for kf in kfs:
            props = set(re.findall(r'([a-z-]+):', kf))
            self.assertTrue(props <= {'transform', 'opacity'}, props)
        # 每帧都改的东西不能挂 transition（r85 第一版嘴巴挂着 transform 过渡，设备上掉到 48 帧）
        sp = re.search(r'\.qb-sp \{([^}]*)\}', css)
        self.assertIsNotNone(sp)
        self.assertNotIn('transform', re.sub(r'transform-origin:[^;]*;', '', sp.group(1)))
        self.assertIn('if (t - last < 33) return;', self.js, '跟着音量动最多 30 帧')

    def test_05_html_state_classes_never_style_elements(self):
        css = _buddy_css()
        selectors = re.findall(r'(?:^|\})\s*([^{}@]+?)\s*\{', css, re.S)
        for sel in selectors:
            for part in sel.split(','):
                for cls in HTML_STATE:
                    for m in re.finditer(rf'\.{cls}(?![\w-])', part):
                        before = part[:m.start()]
                        self.assertTrue(re.search(r'html(?:\[[^\]]*\]|[.:][\w-]+(?:\([^)]*\))?)*(?::not\()?$', before),
                                        f'「{part.strip()}」：{cls} 是 <html> 上的状态，只能写成 html.{cls}')
        marks = set(re.findall(r'class="([^"]+)"', re.sub(r'/\*.*?\*/', '', self.js, flags=re.S)))
        used = {c for m in marks for c in m.split()}
        self.assertEqual(sorted(used & set(HTML_STATE)), [], '页面元素不能用 <html> 状态类的名字')

    def test_06_night_window_and_timing(self):
        m = re.search(r'const NIGHT_END = (\d+) \* 60 \+ (\d+);', self.js)
        self.assertIsNotNone(m)
        b = BLANKER.read_text(encoding='utf-8')
        mb = re.search(r'^NIGHT_FROM, NIGHT_TO = \((\d+), (\d+)\), \((\d+), (\d+)\)', b, re.M)
        self.assertIsNotNone(mb, 'idle-blanker NIGHT_FROM/NIGHT_TO')
        self.assertEqual((mb.group(1), mb.group(2)), ('0', '0'))
        self.assertEqual((m.group(1), m.group(2)), (mb.group(3), mb.group(4)), '小伙伴的夜里要和熄屏程序一致')
        self.assertIn('const UI_MS = 8000;', self.js)
        # 语音只收大屏外层（8090）发来的
        self.assertIn("const ORIGINS = ['http://127.0.0.1:8090', 'http://localhost:8090'];", self.js)
        self.assertIn('if (ORIGINS.indexOf(e.origin) < 0 || e.source !== window.parent) return;', self.js)

    def test_07_buddy_js_parses(self):
        node = shutil.which('node')
        if node:
            r = subprocess.run([node, '--check', str(BUDDY_JS)], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr[-400:])
            return
        out = _load_r46().run_js("var __out; try { new Function(" + repr_js(self.js) + "); __out = JSON.stringify({ok: 1}); }"
                                 " catch (e) { __out = JSON.stringify({err: String(e)}); }")
        if out is None:
            self.skipTest('没有 node / JavaScriptCore')
        self.assertEqual(out, {'ok': 1})

    def test_08_reply_text_to_emotion(self):
        src = self.js
        a = src.index('  const EMO_WORDS = [')
        e = src.index('  // 基础表情：', a)
        cases = {
            '哈哈，好呀！': 'laughing', '你真棒！为你骄傲': 'loving', '晚安，哈哈': 'sleepy', '没问题，已经设好了': 'cool',
            '首先我们看这道题': 'thinking', '哇塞，破纪录了': 'surprised', '猜猜我是谁': 'winking',
            '不好意思，我没听清': '', '明天多云，不用带伞。': '', '🤔 让我想想': 'thinking', '好呀😎': 'cool',
        }
        js = src[a:e] + 'var __out = JSON.stringify(' + repr_js_obj(list(cases)) + '.map(emotionOf));'
        out = _load_r46().run_js(js)
        if out is None:
            self.skipTest('没有可用的 JavaScriptCore')
        self.assertEqual(dict(zip(cases, out)), cases)
        # 和 ESP32 那边同样的先后：犯困 > 大笑 > 喜欢 > 眨眼 > 酷 > 惊讶 > 在想；没有难过脸
        order = re.findall(r"\['(\w+)', \[", src[a:e])
        self.assertEqual(order, ['sleepy', 'laughing', 'loving', 'winking', 'cool', 'surprised', 'thinking'])


FEED_SIM = r"""
var out = {};
const posted = [];
const HOME = 'http://127.0.0.1:8095';
const homeFrameRef = { contentWindow: { postMessage: (m, o) => posted.push([JSON.parse(JSON.stringify(m)), o]) } };
let museRoute = false, silent = false, ringing = false, now = 1000;
const isMuseRoute = () => museRoute, isMuseCall = () => false, isWakeSilent = () => silent;
const performance = { now: () => now };
const listeners = {};
function addEventListener(n, f) { (listeners[n] = listeners[n] || []).push(f); }
const fire = (n, d) => (listeners[n] || []).forEach(f => f({ detail: d }));
const window = {};
let mo = null;
function MutationObserver(cb) { this.observe = () => { mo = cb; }; }
const document = { body: { dataset: { state: 'idle' }, classList: { contains: c => c === 'ringing' && ringing } } };
/*BLOCK*/
const take = () => posted.splice(0).map(x => [x[0], x[1]]);
document.body.dataset.state = 'listening'; mo(); fire('ts-voice-level', { v: 0.5 }); fire('ts-voice-msg', { role: 'bot', text: '哈哈' });
out.off = take();
window.__tsBuddyFeed(true);
out.on = take();
mo(); out.same = take();
document.body.dataset.state = 'speaking'; museRoute = true; mo(); out.st = take();
fire('ts-voice-level', { v: 0.337 }); now += 30; fire('ts-voice-level', { v: 0.9 }); now += 40; fire('ts-voice-level', { v: 7 });
out.lvl = take();
fire('ts-voice-msg', { role: 'user', text: '讲个笑话' }); fire('ts-voice-msg', { role: 'bot', text: 'x'.repeat(500) }); fire('ts-voice-msg', null);
out.msg = take().map(x => x[0].voice.say.length);
ringing = true; mo(); out.ring = take();
window.__tsBuddyFeed(false);
document.body.dataset.state = 'idle'; mo(); now += 100; fire('ts-voice-level', { v: 0.2 }); fire('ts-voice-msg', { role: 'bot', text: '好' });
out.off2 = take();
var __out = JSON.stringify(out);
"""


class BuddyOverlayFeedTests(unittest.TestCase):
    """真的执行大屏外层转语音的那一段（桩代替外层的其它部分）。"""

    def test_09_feed_only_when_asked(self):
        ov = OVERLAY_JS.read_text(encoding='utf-8')
        a = ov.index(FEED_START)
        end = "    buddyPost({ say: m.text.slice(0, 400) });\n  });\n"
        block = ov[a:ov.index(end, a) + len(end)]
        out = _load_r46().run_js(FEED_SIM.replace('/*BLOCK*/', block))
        if out is None:
            self.skipTest('没有可用的 JavaScriptCore')
        H = 'http://127.0.0.1:8095'
        self.assertEqual(out['off'], [], '主页没要就什么都不转')
        self.assertEqual(out['on'], [[{'ts': 'home', 'voice': {'st': 'listening', 'ring': False, 'muse': False, 'silent': False}}, H]], '一打开马上发一次现在的状态')
        self.assertEqual(out['same'], [], '状态没变不重发')
        self.assertEqual(out['st'], [[{'ts': 'home', 'voice': {'st': 'speaking', 'ring': False, 'muse': True, 'silent': False}}, H]])
        self.assertEqual([x[0]['voice']['lvl'] for x in out['lvl']], [0.34, 1], '音量最多每 66 毫秒一次，0–1，两位小数')
        self.assertEqual(out['msg'], [400], '只转小智的回答，最多 400 字')
        self.assertTrue(out['ring'][0][0]['voice']['ring'])
        self.assertEqual(out['off2'], [], '关掉以后什么都不转')
        self.assertIn("} else if (typeof d.buddyFeed === 'boolean' && typeof window.__tsBuddyFeed === 'function') {", ov)


class BuddyAdminStoreTests(unittest.TestCase):
    def setUp(self):
        self.html = (ADMIN_WEB / 'index.html').read_text(encoding='utf-8').replace('\r\n', '\n')

    def test_10_store_renderer_and_texts(self):
        m = re.search(r'const _TS_PREVIEW_RENDERERS = \{(.*?)\};', self.html, re.S)
        self.assertIsNotNone(m)
        self.assertIn('  buddy: _tsPaintBuddy,', m.group(1))
        t = _load_themes()
        styles = {x.get('preview_style') or x['id'] for x in t.build_admin_themes_response({}, plugin_flags={})['themes']}
        self.assertEqual(styles, set(re.findall(r'(\w+): _tsPaint\w+', m.group(1))), '每套主题都要有效果图画法')
        mb = re.search(r'const _TS_SHOT_BANDS = \{([^}]*)\};', self.html)
        self.assertIsNotNone(mb)
        self.assertRegex(mb.group(1), r'\bbuddy: 2\b')
        self.assertIn('_tsPaintShot(scr, item, o, t, slots, hlId, tap ? 1 : 0, 2, tap);', self.html)
        self.assertRegex(self.html, r"\n  buddy: \['黑底中间住着会动的小球「球球」")
        self.assertIn("$('themeShotNote').textContent = _tsStyle(item) === 'buddy'", self.html)

    def test_11_store_screenshots(self):
        geo = {'land': (1280, 800), 'port': (800, 1280)}
        for o, (w, h) in geo.items():
            for tone in ('dark', 'light'):
                name = f'theme-buddy-{o}-{tone}.webp'
                self.assertRegex(name, r'theme-[a-z0-9_]{1,24}-(?:land|port)-(?:dark|light)\.webp', '后台只放行这种图片名')
                f = ADMIN_WEB / name
                self.assertTrue(f.is_file(), name)
                head = f.read_bytes()[:16]
                self.assertEqual((head[:4], head[8:12]), (b'RIFF', b'WEBP'), name)
                self.assertGreater(f.stat().st_size, 30_000, name)
                # 1.5 倍：两块整屏（平时·球球、点一下以后）+ 112 高的底栏一条
                self.assertEqual(_webp_size(f), (round(w * 1.5), round((2 * h + 112) * 1.5)), name)


def repr_js(s: str) -> str:
    import json
    return json.dumps(s, ensure_ascii=False)


def repr_js_obj(o) -> str:
    import json
    return json.dumps(o, ensure_ascii=False)


if __name__ == '__main__':
    unittest.main()
