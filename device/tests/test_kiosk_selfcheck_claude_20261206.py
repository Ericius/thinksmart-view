#!/opt/thinksmart-addons/venv/bin/python
"""Claude 2026-12-06 r26：屏幕主页自检（用户 12-06「加自检」）。

12-05 11:23 起屏幕一直停在 8090 底座「主页正在打开…」，第二天才发现：r25 的脚本白名单带了端口（WebKitGTK 2.52
不认端口，两个叠加脚本都没注入）；白名单修好后，pass-4 又在 try { } 块外引用块里的 syncVoiceCard，严格模式下
ReferenceError，loadHome() 走不到 frame.src。

现在 kiosk 每 20 秒问一次 8090 页面「主页出来没有」（只读几个 class），结果写 $XDG_RUNTIME_DIR/
thinksmart-kiosk-home.json；不正常时 journal 记一条错误（journalctl -t thinksmart-kiosk-session -p err；kiosk 的输出记在会话下，-u 看不到）、自动重新加载一次
（刚碰过屏幕不重载）、底座上给家人一句提示。

- 01–06 判定函数和自检状态机：用 ast 从 kiosk.py 里取出来，配假的页面和时钟跑，不碰真屏幕；
- 07 两个叠加脚本的白名单不带端口，kiosk 里自检接好了；
- 08 home_overlay.js（严格模式）块里声明、块外使用的扫描，能抓到 12-05 的 syncVoiceCard；
- 09 只在设备上：kiosk 运行超过 2 分钟时状态文件必须是 ok，两个叠加脚本都在（刚重启的最多等 90 秒）。
只读。KIOSK_PY / HOME_OVERLAY / KIOSK_HOME_STATUS 可以指向待装的副本。"""
import ast
import json
import os
import pathlib
import pwd
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
import urllib.parse

sys.dont_write_bytecode = True
KIOSK_PY = pathlib.Path(os.environ.get('KIOSK_PY', '/usr/local/bin/thinksmart-kiosk.py'))
HOME_OVERLAY = pathlib.Path(os.environ.get('HOME_OVERLAY', '/usr/local/share/thinksmart-monitor/home_overlay.js'))
SELFCHECK_NAMES = ('home_check_verdict', 'web_process_paused', 'home_status_path', 'same_origin', 'HomeSelfCheck')
URL = 'http://127.0.0.1:8090/'


def _status_path():
    if os.environ.get('KIOSK_HOME_STATUS'):
        return pathlib.Path(os.environ['KIOSK_HOME_STATUS'])
    try:
        uid = pwd.getpwnam('ubuntu').pw_uid
    except KeyError:
        uid = 1000
    return pathlib.Path('/run/user/%d/thinksmart-kiosk-home.json' % uid)


# ---------- the kiosk's self-check, taken out of kiosk.py with ast, run with a fake page and clock ----------

class Clock:
    strftime = staticmethod(time.strftime)      # (before `def time` below shadows the module in this body)
    localtime = staticmethod(time.localtime)

    def __init__(self):
        self.t = 5000.0

    def monotonic(self):
        return self.t

    def time(self):
        return 1.79e9 + self.t


class Page:
    """Stands in for the WebKit2.WebView: questions wait in .asked until answer() delivers one."""

    def __init__(self, uri=URL):
        self.uri, self.asked, self.notes = uri, [], []

    def get_uri(self):
        return self.uri

    def evaluate_javascript(self, script, _length, _world, _source, _cancel, callback=None, *_user_data):
        if callback is None:
            self.notes.append(script)
        else:
            self.asked.append((script, callback))

    def evaluate_javascript_finish(self, res):
        if isinstance(res, Exception):
            raise res
        return types.SimpleNamespace(to_string=lambda: json.dumps(res))

    def answer(self, probe):
        _script, cb = self.asked.pop(0)
        cb(self, probe)


LOAD = types.SimpleNamespace(STARTED=0, REDIRECTED=1, COMMITTED=2, FINISHED=3)


def load_selfcheck(clock):
    tree = ast.parse(KIOSK_PY.read_text(encoding='utf-8'))
    keep = [n for n in tree.body
            if (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id.startswith('HOME_') for t in n.targets))
            or (isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in SELFCHECK_NAMES)]
    got = {n.name for n in keep if not isinstance(n, ast.Assign)}
    assert got == set(SELFCHECK_NAMES), 'kiosk.py is missing %s' % sorted(set(SELFCHECK_NAMES) - got)
    timers = []
    ns = {'__name__': 'kiosk_selfcheck', 'os': os, 'json': json, 'urllib': urllib, 'time': clock,
          'WebKit2': types.SimpleNamespace(LoadEvent=LOAD),
          'GLib': types.SimpleNamespace(timeout_add_seconds=lambda s, fn: timers.append((s, fn)) or len(timers))}
    exec(compile(ast.Module(body=keep, type_ignores=[]), str(KIOSK_PY), 'exec'), ns)
    ns['_timers'] = timers
    return ns


OK = {'v': 1, 'ready': 'complete', 'overlay': True, 'qq': True, 'home': True, 'frame': 'first', 'note': '主页正在打开…'}
LOADING = dict(OK, home=False)
MISSING = dict(OK, overlay=False, qq=False, home=False, frame='none')
STUCK = dict(OK, home=False, frame='empty')
RETRYING = dict(OK, home=False, frame='retry', note='主页暂时打不开，正在重试。下面的可以直接用')


class SelfCheckLogic(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.ns = load_selfcheck(self.clock)
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'home.json')
        self.lines, self.reloads = [], []
        self.page = Page()
        self.state = {'welcome': False, 'waiting': False}
        self.sc = self.ns['HomeSelfCheck'](self.page, URL, self.state, lambda: self.reloads.append(self.clock.t),
                                           path=self.path, log=self.lines.append)

    def tearDown(self):
        self.tmp.cleanup()

    def status(self):
        with open(self.path, encoding='utf-8') as f:
            return json.load(f)

    def load(self):
        self.sc.load_changed(LOAD.STARTED)
        self.clock.t += 1
        self.sc.load_changed(LOAD.FINISHED)

    def step(self, probe, secs=20):
        """One timer tick `secs` later; the page answers `probe` (None: it stays silent)."""
        self.clock.t += secs
        self.sc.tick()
        if probe is not None:
            while self.page.asked:
                self.page.answer(probe)

    def logs(self, level):
        return [ln for ln in self.lines if ln.startswith('<%d>' % level)]

    def test_01_verdicts(self):
        v = self.ns['home_check_verdict']
        cases = [
            ({'page': False, 'where': 'welcome'}, ('other', 'welcome')),
            ({'page': False}, ('other', 'not-home-url')),
            ({'page': True, 'paused': True, 'silent': 500}, ('paused', 'screen-dark')),
            ({'page': True, 'silent': 30, 'probe': OK}, ('wait', 'no-answer')),
            ({'page': True, 'silent': 130, 'probe': OK}, ('bad', 'page-unresponsive')),
            ({'page': True, 'age': 999}, ('wait', 'no-answer')),
            ({'page': True, 'age': 999, 'probe': {'err': 'GError'}}, ('wait', 'probe-error')),
            ({'page': True, 'age': 3, 'probe': OK}, ('ok', 'home')),
            ({'page': True, 'age': 999, 'probe': OK}, ('ok', 'home')),
            ({'page': True, 'age': 59, 'probe': MISSING}, ('wait', 'loading')),
            ({'page': True, 'age': 61, 'probe': MISSING}, ('bad', 'overlay-missing')),
            ({'page': True, 'age': 61, 'probe': STUCK}, ('bad', 'overlay-stuck')),
            ({'page': True, 'age': 61, 'probe': dict(STUCK, frame='first')}, ('bad', 'overlay-stuck')),
            ({'page': True, 'age': 61, 'probe': dict(STUCK, frame='none')}, ('bad', 'overlay-stuck')),
            ({'page': True, 'age': 200, 'probe': RETRYING}, ('wait', 'home-retrying')),
            ({'page': True, 'age': 301, 'probe': RETRYING}, ('bad', 'home-unreachable')),
        ]
        for obs, want in cases:
            self.assertEqual(v(obs), want, obs)
        self.assertTrue(self.ns['same_origin']('http://127.0.0.1:8090/?x=1#a', URL))
        self.assertFalse(self.ns['same_origin']('http://127.0.0.1:8095/', URL))
        self.assertFalse(self.ns['same_origin']('file:///usr/local/share/thinksmart-kiosk/welcome.html', URL))
        self.assertFalse(self.ns['same_origin']('', URL))

    def test_02_normal_start_logs_one_ok_line(self):
        self.assertEqual(self.status()['status'], 'start')
        self.sc.start()
        self.assertEqual(self.ns['_timers'][0][0], self.ns['HOME_CHECK_SECONDS'])
        self.load()
        self.step(LOADING)
        self.assertEqual((self.sc.status, self.sc.reason), ('wait', 'loading'))
        for _ in range(5):
            self.step(OK)
        st = self.status()
        self.assertEqual((st['status'], st['reason']), ('ok', 'home'))
        self.assertTrue(st['probe']['overlay'] and st['probe']['qq'] and st['probe']['home'])
        self.assertEqual(st['pid'], os.getpid())
        self.assertEqual(len(self.logs(6)), 1)
        self.assertEqual(self.logs(3) + self.logs(4) + self.logs(5), [])
        self.assertEqual((self.reloads, self.page.notes), ([], []))
        self.assertEqual(len(self.page.asked), 0)
        self.assertIn('#tsHomeLayer iframe', self.ns['HOME_PROBE_JS'])
        self.assertIn('__tsHomeOverlay', self.ns['HOME_PROBE_JS'])

    def test_03_overlay_missing_reloads_once_then_recovers(self):
        self.load()
        for _ in range(2):
            self.step(MISSING)
        self.assertEqual((self.sc.status, self.sc.reason), ('wait', 'loading'))
        self.step(MISSING, 21)                   # 61 s after the page loaded
        self.assertEqual((self.sc.status, self.sc.reason), ('bad', 'overlay-missing'))
        self.assertEqual(len(self.logs(3)), 1)
        self.assertIn('home_overlay.js', self.logs(3)[0])
        self.assertEqual(len(self.reloads), 1)
        self.assertTrue(any(json.dumps(self.ns['HOME_NOTE'], ensure_ascii=False) in s for s in self.page.notes))
        self.load()                              # the kiosk's reload() loads the page again
        for _ in range(8):
            self.step(MISSING)
        self.assertEqual(self.sc.status, 'bad')
        self.assertEqual(len(self.logs(3)), 2)
        self.assertIn('已自动重新加载过一次', self.logs(3)[1])
        self.assertEqual(len(self.reloads), 1, 'only one reload per bad spell')
        self.assertEqual(self.status()['reloads'], 1)
        self.step(OK)
        self.assertEqual(self.sc.status, 'ok')
        self.assertEqual(len(self.logs(5)), 2)   # 自动重新加载一次 + 恢复正常
        self.assertIn('恢复正常', self.logs(5)[-1])
        self.assertEqual(self.logs(6), [])

    def test_04_no_reload_right_after_a_touch_and_not_for_a_home_service_that_is_down(self):
        self.load()
        for _ in range(2):
            self.step(STUCK)
        self.sc.touched()
        self.step(STUCK, 21)                     # 62 s: bad, but touched 21 s ago
        self.assertEqual((self.sc.status, self.sc.reason), ('bad', 'overlay-stuck'))
        self.assertEqual(self.reloads, [])
        self.assertEqual(len(self.page.notes), 1)
        self.step(STUCK, 10)                     # 31 s after the touch
        self.assertEqual(len(self.reloads), 1)
        self.assertEqual(len(self.logs(3)), 1)
        # the overlay retrying a home service that is down: its own job until HOME_RETRY_ALARM
        notes = len(self.page.notes)
        sc2 = self.ns['HomeSelfCheck'](self.page, URL, self.state, lambda: self.reloads.append('x'),
                                       path=self.path, log=self.lines.append)
        self.sc = sc2
        self.load()
        for _ in range(14):
            self.step(RETRYING)
        self.assertEqual(sc2.status, 'wait')
        self.step(RETRYING, 30)                  # 311 s
        self.assertEqual((sc2.status, sc2.reason), ('bad', 'home-unreachable'))
        self.assertEqual(self.reloads.count('x'), 0)
        self.assertEqual(len(self.page.notes), notes, 'the overlay already says it is retrying')

    def test_05_dark_screen_is_paused_and_a_hung_page_is_reported(self):
        paused = {'v': True}
        self.ns['web_process_paused'] = lambda: paused['v']
        self.load()
        self.step(OK)
        self.assertEqual(self.sc.status, 'ok')
        for _ in range(30):                      # the blanker stopped the web process: 10 minutes, no answers
            self.step(None)
        self.assertEqual((self.sc.status, self.sc.reason), ('paused', 'screen-dark'))
        self.assertEqual(len(self.page.asked), 1, 'no new questions while it is stopped')
        paused['v'] = False                      # the screen wakes up; the old question is answered
        self.page.answer(OK)
        self.step(OK)
        self.assertEqual(self.sc.status, 'ok')
        self.assertEqual(self.logs(3), [])
        for _ in range(7):                       # running but silent for 140 s
            self.step(None)
        self.assertEqual((self.sc.status, self.sc.reason), ('bad', 'page-unresponsive'))
        self.assertEqual(len(self.logs(3)), 1)
        self.assertLessEqual(len(self.page.asked), 3, 'asks again at most once a minute')
        self.assertEqual(self.reloads, [])
        # woke up between two ticks without answering yet: the clocks start again, no false alarm
        sc = self.ns['HomeSelfCheck'](self.page, URL, self.state, lambda: None, path=self.path, log=self.lines.append)
        self.sc, paused['v'], self.page.asked = sc, True, []
        self.load()
        for _ in range(10):
            self.step(None)
        self.assertEqual(sc.status, 'paused')
        paused['v'] = False
        self.step(None)
        self.assertEqual((sc.status, sc.reason), ('wait', 'no-answer'))
        self.step(STUCK)
        self.assertEqual((sc.status, sc.reason), ('wait', 'loading'), 'the page gets its grace again after waking')

    def test_06_other_pages_answers_from_old_pages_and_the_proc_scan(self):
        self.state['welcome'] = True
        self.step(None)
        self.assertEqual((self.sc.status, self.sc.reason), ('other', 'welcome'))
        self.assertEqual(self.page.asked, [])
        self.state['welcome'] = False
        self.load()
        self.step(None)                          # asked ...
        self.load()                              # ... then the page went away before it answered
        self.page.answer(MISSING)
        self.assertEqual(self.sc.probe, None)
        self.page.uri = 'http://127.0.0.1:8095/'
        self.step(None)
        self.assertEqual((self.sc.status, self.sc.reason), ('other', 'not-home-url'))
        self.page.uri = URL
        self.step(RuntimeError('page went away'))
        self.assertEqual((self.sc.status, self.sc.reason), ('wait', 'probe-error'))
        with tempfile.TemporaryDirectory() as proc:
            def put(pid, comm, st, ppid):
                os.makedirs(os.path.join(proc, str(pid)))
                with open(os.path.join(proc, str(pid), 'stat'), 'w') as f:
                    f.write('%d (%s) %s %d 1 1 0 -1\n' % (pid, comm, st, ppid))
            os.makedirs(os.path.join(proc, 'self'))
            put(101, 'WebKitWebProces', 'S', 42)
            put(102, 'python3', 'T', 42)
            put(103, 'WebKitWebProces', 'T', 7)
            put(104, 'WebKitNetworkPr', 'T', 42)
            wpp = self.ns['web_process_paused']
            self.assertFalse(wpp(parent=42, proc=proc))
            self.assertTrue(wpp(parent=7, proc=proc))
            put(105, 'WebKitWebProces', 't', 42)
            self.assertTrue(wpp(parent=42, proc=proc))
            self.assertFalse(wpp(parent=42, proc=os.path.join(proc, 'missing')))


# ---------- static checks on the installed files ----------

class KioskWiring(unittest.TestCase):
    def test_07_overlay_allow_lists_have_no_port_and_the_self_check_is_wired(self):
        src = KIOSK_PY.read_text(encoding='utf-8')
        main = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == 'main')
        lists, addons = {}, None
        for node in ast.walk(main):
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                if isinstance(node.value, ast.List):
                    lists[node.targets[0].id] = node.value
                elif node.targets[0].id == 'addon_scripts':
                    addons = node.value
        self.assertIsNotNone(addons, 'addon_scripts not found in main()')
        patterns = []
        for pair in addons.elts:
            allow = pair.elts[1]
            allow = lists[allow.id] if isinstance(allow, ast.Name) else allow
            patterns += [ast.literal_eval(e) for e in allow.elts]
        self.assertTrue(patterns)
        for p in patterns:
            # WebKitGTK 2.52 ignores ports in user-script patterns: with one the pattern matches nothing (12-05)
            self.assertRegex(p, r'^https?://[^/:*]+/\*$', p)
        for wire in ('selfcheck = HomeSelfCheck(view, url, state, reload)', 'selfcheck.load_changed(load_event)',
                     'selfcheck.touched()', 'return not event.touch.emulating_pointer',
                     "view.connect('touch-event', on_touch)", 'reload()\n    selfcheck.start()'):
            self.assertIn(wire, src)


# ---------- block-scope scan for the strict-mode overlay ----------

_RX_BEFORE = set('(,=:[!&|?{};+-*%<>~^')
_RX_WORDS = {'return', 'typeof', 'case', 'do', 'else', 'in', 'of', 'new', 'delete', 'void', 'throw', 'instanceof', 'yield', 'await'}


def js_code_only(src):
    """Same length and line breaks as src; comments, string/template text and regex literals become spaces.
    Code inside ${...} stays, so identifiers used there still count."""
    out, i, n = [], 0, len(src)
    tpl, depth = [], 0          # brace depth at each open ${, current brace depth
    last, word = '', ''

    def blank(s):
        return ''.join('\n' if ch == '\n' else ' ' for ch in s)

    def template_text(j):
        # src[j] is just past ` or the } closing a ${ }: copy blanks up to the closing ` or the next ${
        k = j
        while k < n:
            if src[k] == '\\':
                k += 2
                continue
            if src[k] == '`' or (src[k] == '$' and src[k + 1:k + 2] == '{'):
                break
            k += 1
        out.append(blank(src[j:k]))
        return k

    while i < n:
        c, nx = src[i], src[i + 1:i + 2]
        if c == '/' and nx == '/':
            j = src.find('\n', i)
            j = n if j < 0 else j
            out.append(blank(src[i:j])); i = j
            continue
        if c == '/' and nx == '*':
            j = src.find('*/', i + 2)
            j = n if j < 0 else j + 2
            out.append(blank(src[i:j])); i = j
            continue
        if c in '"\'':
            j = i + 1
            while j < n and src[j] != c and src[j] != '\n':
                j += 2 if src[j] == '\\' else 1
            j = min(j + 1, n)
            out.append(c + blank(src[i + 1:j - 1]) + (src[j - 1] if j - 1 > i else '')); i = j
            last, word = 's', ''
            continue
        if c == '`':
            out.append('`')
            k = template_text(i + 1)
            if k < n and src[k] == '$':
                out.append('${'); tpl.append(depth); depth += 1; i = k + 2
                last, word = '{', ''
            else:
                out.append('`' if k < n else ''); i = k + 1
                last, word = 's', ''
            continue
        if c == '/' and (last == '' or last in _RX_BEFORE or word in _RX_WORDS):
            j, cls = i + 1, False
            while j < n and src[j] != '\n':
                if src[j] == '\\':
                    j += 2
                    continue
                if src[j] == '[':
                    cls = True
                elif src[j] == ']':
                    cls = False
                elif src[j] == '/' and not cls:
                    break
                j += 1
            j += 1
            while j < n and src[j].isalpha():
                j += 1
            out.append(blank(src[i:j])); i = j
            last, word = 'r', ''
            continue
        if c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if tpl and depth == tpl[-1]:
                tpl.pop()
                out.append('}')
                k = template_text(i + 1)
                if k < n and src[k] == '$':
                    out.append('${'); tpl.append(depth); depth += 1; i = k + 2
                    last, word = '{', ''
                else:
                    out.append('`' if k < n else ''); i = k + 1
                    last, word = 's', ''
                continue
        if c.isalnum() or c in '_$':
            j = i
            while j < n and (src[j].isalnum() or src[j] in '_$'):
                j += 1
            out.append(src[i:j]); word = src[i:j]; last = 'w'; i = j
            continue
        out.append(c)
        if not c.isspace():
            last, word = c, ''
        i += 1
    res = ''.join(out)
    assert len(res) == len(src) and res.count('\n') == src.count('\n'), (len(res), len(src))
    return res


_BLOCK_WORDS = {'try', 'else', 'finally', 'do'}
_HEAD_WORDS = {'if', 'for', 'while', 'switch', 'catch', 'with'}
_DECL = re.compile(r'(?<![\w$.])(?:function(?![\w$])\s*\*?\s*|(?:const|let|class)\s+)([A-Za-z_$][\w$]*)')
_ANY_DECL = re.compile(r'(?<![\w$.])(?:function(?![\w$])\s*\*?\s*|(?:const|let|var|class)\s+)([A-Za-z_$][\w$]*)')
_TOKEN = re.compile(r'[{}()\[\]]')
_PARAMS = re.compile(r'\(([^()]*)\)\s*(?:=>|\{)')
_ARROW1 = re.compile(r'(?<![\w$.])([A-Za-z_$][\w$]*)\s*=>')
_IDENT = re.compile(r'(?<![\w$.])[A-Za-z_$][\w$]*(?![\w$])')
_HEAD_BEFORE = re.compile(r'(?:^|[^\w$.])(?:if|for|while|switch|catch|with)\s*$')

def _brace_kind(code, pos):
    """'block' when the { at pos opens a statement block (try/if/for/else/catch/bare), else 'other'
    (function or method body, arrow body, object literal, class body)."""
    j = pos - 1
    while j >= 0 and code[j].isspace():
        j -= 1
    if j < 0 or code[j] in ';{}':
        return 'block'
    if code[j] == ')':
        d, k = 0, j
        while k >= 0:
            if code[k] == ')':
                d += 1
            elif code[k] == '(':
                d -= 1
                if d == 0:
                    break
            k -= 1
        m = re.search(r'([A-Za-z_$][\w$]*)\s*$', code[max(0, k - 40):max(k, 0)])
        return 'block' if (m and m.group(1) in _HEAD_WORDS) else 'other'
    m = re.search(r'([A-Za-z_$][\w$]*)$', code[max(0, j - 40):j + 1])
    return 'block' if (m and m.group(1) in _BLOCK_WORDS) else 'other'


def strict_block_leaks(src):
    """Names declared directly in a statement block (try/if/else/for/bare { }) and used outside it. In strict
    mode (and for const/let/class always) such a use is a ReferenceError: the 12-05 bug where loadHome() threw on
    `syncVoiceCard` (declared inside the orientation try { }) and the screen stayed on 「主页正在打开…」.
    Names also declared outside, or used as a parameter somewhere outside, are left alone (a line scan cannot
    tell those scopes apart); a call guarded by `typeof name` on the same line is fine."""
    code = js_code_only(src)
    marks = [(m.start(), 0, m.group()) for m in _TOKEN.finditer(code)]
    marks += [(m.start(), 1, m.group(1)) for m in _DECL.finditer(code)]
    marks.sort(key=lambda x: (x[0], x[1]))
    stack, paren, found, blocks = [], 0, [], {}
    for pos, kind, val in marks:
        if kind == 1:
            if stack and stack[-1][1] == 'block' and paren == stack[-1][2]:
                found.append((val, stack[-1][0]))
        elif val in '([':
            paren += 1
        elif val in ')]':
            paren -= 1
        elif val == '{':
            stack.append((pos, _brace_kind(code, pos), paren))
        elif stack:
            s, k, _p0 = stack.pop()
            if k == 'block':
                blocks[s] = pos
    names = {n for n, _ in found}
    if not names:
        return []
    declared, params, uses = {}, {}, {}
    for m in _ANY_DECL.finditer(code):
        if m.group(1) in names:
            declared.setdefault(m.group(1), []).append(m.start(1))
    for m in _PARAMS.finditer(code):
        if _HEAD_BEFORE.search(code[max(0, m.start() - 12):m.start()]):
            continue
        for p in _IDENT.finditer(m.group(1)):
            if p.group() in names:
                params.setdefault(p.group(), []).append(m.start(1) + p.start())
    for m in _ARROW1.finditer(code):
        if m.group(1) in names:
            params.setdefault(m.group(1), []).append(m.start(1))
    for m in _IDENT.finditer(code):
        if m.group() in names:
            uses.setdefault(m.group(), []).append(m.start())
    leaks = set()
    for name, s in found:
        e = blocks.get(s)
        if e is None:
            continue
        if any(p < s or p > e for p in declared.get(name, []) + params.get(name, [])):
            continue
        for p in uses.get(name, ()):
            if s <= p <= e:
                continue
            before = code[max(0, p - 12):p]
            after = code[p + len(name):p + len(name) + 3]
            line_before = code[code.rfind('\n', 0, p) + 1:p]
            if re.search(r'\btypeof\s+$', before) or re.match(r'\s*:(?!:)', after) or \
                    re.search(r'\btypeof\s+' + re.escape(name) + r'(?![\w$])', line_before):
                continue
            leaks.add((name, code.count('\n', 0, p) + 1))
    return sorted(leaks, key=lambda x: (x[1], x[0]))


class OverlayBlockScope(unittest.TestCase):
    SAMPLE = """(function () {
  'use strict';
  const tick = () => { if (x === helper) return; };
  try {
  function helper() { return `a ${'{'} b ${ {k: 1}.k } }` + /[}{]/.test('}') + "{"; }
  const kept = 1;
  if (kept) { let inner = 2; }
  } catch (e) {}
  if (typeof helper === 'function') helper();
  const o = { helper: 1, inner: 2 };
  function f(inner) { return inner; }
})();
"""

    def test_08_no_block_declared_name_is_used_outside_its_block(self):
        self.assertEqual(strict_block_leaks(self.SAMPLE), [('helper', 3)])
        broken = self.SAMPLE.replace("if (x === helper) return;", "return 1;").replace(
            "const o = {", "vcSync = helper;\n  const o = {")
        self.assertEqual(strict_block_leaks(broken), [('helper', 10)])
        code = js_code_only(self.SAMPLE)
        self.assertEqual(len(code), len(self.SAMPLE))
        self.assertEqual(code.count('{'), code.count('}'))
        src = HOME_OVERLAY.read_text(encoding='utf-8')
        self.assertIn("'use strict'", src)
        self.assertEqual(strict_block_leaks(src), [],
                         'home_overlay.js 是严格模式：块里声明的函数/常量在块外用会 ReferenceError（12-05 主页打不开就是这样）')


# ---------- the live screen (device only) ----------

def _kiosk_alive(pid):
    try:
        with open('/proc/%d/cmdline' % pid, 'rb') as f:
            return b'thinksmart-kiosk.py' in f.read()
    except (OSError, TypeError):
        return False


class LiveScreen(unittest.TestCase):
    @unittest.skipUnless(os.path.exists('/usr/local/bin/thinksmart-kiosk.py') and shutil.which('systemctl'),
                         'device only')
    def test_09_the_screen_shows_the_home_page(self):
        r = subprocess.run(['systemctl', 'is-active', 'thinksmart-kiosk'], capture_output=True, text=True)
        if r.stdout.strip() != 'active':
            self.skipTest('kiosk not running')
        path = _status_path()
        if 'HomeSelfCheck' not in pathlib.Path('/usr/local/bin/thinksmart-kiosk.py').read_text(encoding='utf-8'):
            self.skipTest('the installed kiosk has no self-check yet')
        deadline = time.time() + 90
        while True:
            try:
                doc = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                doc = None
            alive = bool(doc) and _kiosk_alive(doc.get('pid'))
            age = time.time() - doc['started_ts'] if alive else 0
            fresh = alive and time.time() - doc['checked_ts'] <= 3 * doc.get('every', 20) + 15
            if (fresh and (doc['status'] in ('ok', 'paused', 'bad', 'other') or age >= 150)) or time.time() >= deadline:
                break
            time.sleep(5)
        self.assertTrue(alive, '%s 不是正在运行的 kiosk 写的（自检没启动？）' % path)
        if doc['status'] in ('start', 'wait') and age < 150:
            self.skipTest('kiosk 刚重启 %d 秒，主页还在打开' % age)
        self.assertTrue(fresh, '自检停了：%s 上次更新 %s' % (path, doc.get('checked')))
        if doc['status'] == 'paused':
            self.skipTest('屏幕黑着（网页进程被 idle-blanker 暂停）')
        j = subprocess.run(['journalctl', '-t', 'thinksmart-kiosk-session', '-g', '自检', '-n', '4', '--no-pager', '-o', 'cat'],
                           capture_output=True, text=True).stdout.strip()
        self.assertEqual(doc['status'], 'ok', '屏幕主页不正常：%s / %s（自 %s）\n%s' % (
            doc['status'], doc['reason'], doc.get('since'), j))
        self.assertTrue(doc['probe']['overlay'], 'home_overlay.js 没注入')
        self.assertTrue(doc['probe']['qq'], 'kiosk_overlay.js（QQ 音乐语音桥）没注入')


if __name__ == '__main__':
    unittest.main()
