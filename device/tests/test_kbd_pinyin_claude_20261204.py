#!/opt/thinksmart-addons/venv/bin/python
"""Claude 2026-12-04：屏幕键盘的中文拼音输入（任务：「给联想 ThinkSmart View 屏幕上的软键盘加中文拼音输入，
让需要打汉字的输入框能打汉字」）。

只读页面文件，JS 在内存里跑，不碰任何在跑的服务。
1. 英文、数字、符号三套键位和行为不变，旧测试钉住的几处原文都还在。
2. 中文模式：候选条 46px + 键高 48px，整块键盘和英文一样高（页面按这个高度让位）；新 CSS 字号 ≥15px、
   字重只用 400/700、整数 px，按下只变 transform/opacity，颜色只用键盘自己的颜色变量（跟深浅色走）。
3. 词库嵌在 keyboard.js 里，第一次打中文才解析；整个文件不超过 240 KB。
4. 用最小 DOM 替身在 JavaScriptCore 里跑整套按键流程：拼音→候选，空格选第一个、点选上屏、回车把字母原样
   上屏、退格先删拼音、分词、翻页、按 123 先上屏、中/英切换、输入框记住中/英、maxlength、收起时丢掉拼音，
   密码/数字/网址框和原来一模一样。
5. 常用词的首选（周末去公园、公园、去、西安、绿……）。
6. 要打汉字的输入框标了 data-kb-lang="zh"；小智打字框的提示不再叫人打拼音。
7. 工具箱英语词典自己的键盘：有「中/英」键（没有拼音词库就不出），候选条 44px，中文模式键变矮、整块和英文一样高，
   新 CSS 守工具箱的字号表（15/16/18/20/24/28/40）、只用 400/700、不写颜色值。
8. 把词典的拼音逻辑（dc-ime begin … end）单独拿出来接上真的 keyboard.js 跑：拼音→候选、空格/查词上第一个、
   退格先删拼音、清空、分词、只选一部分、拼到一半切英文、收起丢掉拼音、没有词库不切中文。
JS 引擎：设备上用系统 python3 的 gi JavaScriptCore（venv 里没有 gi），Mac 上用系统自带的 jsc；都没有就跳过 4、5。
KBD_ROOT 可以指向一份按仓库目录摆放的待装副本（kiosk/web/keyboard.js、home/web/study_tools.js 等）；设备文件不在时读仓库。"""
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ROOT = os.environ.get('KBD_ROOT')
HERE = pathlib.Path(__file__).resolve().parent.parent   # 仓库的 device/
LIVE = {
    'kb': '/usr/local/share/thinksmart-kiosk/keyboard.js',
    'idx': '/opt/thinksmart/client/current/web/v2/index.html',
    'home': '/usr/local/share/thinksmart-home/index.html',
    'tutor': '/usr/local/share/thinksmart-tutor/index.html',
    'tools_js': '/usr/local/share/thinksmart-home/study_tools.js',
    'tools_css': '/usr/local/share/thinksmart-home/study_tools.css',
}
REPO = {
    'kb': 'kiosk/web/keyboard.js', 'idx': 'xiaozhi-client/web/v2/index.html',
    'home': 'home/web/index.html', 'tutor': 'tutor/web/index.html',
    'tools_js': 'home/web/study_tools.js', 'tools_css': 'home/web/study_tools.css',
}
JSC_MAC = '/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc'


def path_of(key):
    if ROOT:
        return pathlib.Path(ROOT) / REPO[key]
    p = pathlib.Path(LIVE[key])
    return p if p.exists() else HERE / REPO[key]


def read(key):
    return path_of(key).read_text('utf-8')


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


def run_js(src):
    """src 的最后要给 __out 赋一个 JSON 字符串；返回解析后的对象。没有 JS 引擎才返回 None（跳过），
    引擎在而脚本出错一律算失败。"""
    with tempfile.TemporaryDirectory(prefix='kbd-pinyin-') as d:
        f = pathlib.Path(d) / 'run.js'
        f.write_text(src, 'utf-8')
        for py in dict.fromkeys((sys.executable, '/usr/bin/python3')):
            if not py or not os.path.exists(py):
                continue
            r = subprocess.run([py, '-I', '-c', GI_EVAL, str(f)], capture_output=True, text=True, timeout=180)
            out = r.stdout.strip()
            if out == 'NOENGINE':
                continue
            if r.returncode != 0 or not out.startswith(('{', '[')):
                raise AssertionError((out + '\n' + r.stderr)[-3000:])
            return json.loads(out)
        if os.path.exists(JSC_MAC):
            g = pathlib.Path(d) / 'mac.js'
            g.write_text(src + '\nprint(__out);\n', 'utf-8')
            r = subprocess.run([JSC_MAC, str(g)], capture_output=True, text=True, timeout=180)
            out = r.stdout.strip()
            if r.returncode != 0 or not out.startswith(('{', '[')):
                raise AssertionError((out + '\n' + r.stderr)[-3000:])
            return json.loads(out.splitlines()[-1])
    return None


def css_of(kb):
    return kb.split('const CSS = `', 1)[1].split('`;', 1)[0]


def rule(css, selector):
    m = re.search(re.escape(selector) + r'\s*\{([^}]*)\}', css)
    assert m, selector
    return m.group(1)


def px(body, prop):
    m = re.search(r'(?:^|[;\s])' + re.escape(prop) + r':\s*(\d+)px', body)
    assert m, (prop, body)
    return int(m.group(1))


# 最小 DOM：元素、焦点、假计时器（jsc 和 gi JavaScriptCore 都能跑）
STUB_JS = r"""
// minimal DOM for keyboard.js: elements, focus, fake timers (works in the jsc shell and gi JavaScriptCore)
var window = this, R = { fails: [], n: 0 };
var __timers = [], __now = 0, __tid = 0;
function setTimeout(fn, ms) { __timers.push({ id: ++__tid, t: __now + (ms || 0), fn: fn }); return __tid; }
function clearTimeout(id) { __timers = __timers.filter(function (x) { return x.id !== id; }); }
function setInterval(fn, ms) { var o = { id: ++__tid, t: __now + ms, fn: fn, every: ms }; __timers.push(o); return o.id; }
function clearInterval(id) { clearTimeout(id); }
function tick(ms) {
  var end = __now + ms;
  for (;;) {
    __timers.sort(function (a, b) { return a.t - b.t; });
    var x = __timers[0];
    if (!x || x.t > end) break;
    __now = x.t;
    if (x.every) x.t += x.every; else __timers.shift();
    x.fn();
  }
  __now = end;
}
var __win = {};
function addEventListener(t, f) { (__win[t] = __win[t] || []).push(f); }
function getComputedStyle() { return { visibility: 'visible' }; }
var innerHeight = 800;
function CustomEvent(type, init) { this.type = type; this.detail = init && init.detail; }
function InputEvent(type, init) { this.type = type; this.inputType = init && init.inputType; }
function KeyboardEvent(type, init) { this.type = type; this.key = init && init.key; }
var __events = [];
window.dispatchEvent = function (e) { __events.push(e); return true; };
function El(tag) {
  this.tagName = tag.toUpperCase(); this.children = []; this._cls = []; this.dataset = {}; this.attrs = {}; this.handlers = {};
  this.parentNode = null; this._text = ''; this.disabled = false; this.style = { setProperty: function () {} };
  this.clientWidth = 0; this.offsetLeft = 0; this.offsetWidth = 0; this.offsetHeight = 306; this.isConnected = true;
  this.events = []; this.readOnly = false; this.maxLength = -1; this.form = null;
}
Object.defineProperty(El.prototype, 'className', {
  get: function () { return this._cls.join(' '); },
  set: function (v) { this._cls = String(v).split(/\s+/).filter(Boolean); } });
Object.defineProperty(El.prototype, 'classList', { get: function () {
  var el = this;
  return {
    add: function () { for (var i = 0; i < arguments.length; i++) if (el._cls.indexOf(arguments[i]) < 0) el._cls.push(arguments[i]); },
    remove: function () { var a = [].slice.call(arguments); el._cls = el._cls.filter(function (x) { return a.indexOf(x) < 0; }); },
    toggle: function (c, on) { if (on === undefined) on = el._cls.indexOf(c) < 0; if (on) this.add(c); else this.remove(c); return on; },
    contains: function (c) { return el._cls.indexOf(c) >= 0; },
  }; } });
Object.defineProperty(El.prototype, 'textContent', {
  get: function () { return this._text + this.children.map(function (c) { return c.textContent; }).join(''); },
  set: function (v) { this.children = []; this._text = String(v); } });
Object.defineProperty(El.prototype, 'innerHTML', {
  get: function () { return this._html || this._text; },
  set: function (v) { this.children = []; this._html = String(v); this._text = String(v).replace(/<[^>]+>/g, ''); } });
Object.defineProperty(El.prototype, 'lastChild', { get: function () { return this.children[this.children.length - 1] || null; } });
El.prototype.appendChild = function (c) { c.parentNode = this; this.children.push(c); return c; };
El.prototype.removeChild = function (c) { this.children = this.children.filter(function (x) { return x !== c; }); c.parentNode = null; return c; };
El.prototype.remove = function () { if (this.parentNode) this.parentNode.removeChild(this); };
El.prototype.addEventListener = function (t, f) { (this.handlers[t] = this.handlers[t] || []).push(f); };
El.prototype.fire = function (t, e) { (this.handlers[t] || []).forEach(function (f) { f(e); }); };
El.prototype.getAttribute = function (n) { return n in this.attrs ? this.attrs[n] : null; };
El.prototype.setAttribute = function (n, v) { this.attrs[n] = String(v); };
El.prototype.dispatchEvent = function (e) { this.events.push(e); return true; };
El.prototype.getClientRects = function () { return [1]; };
El.prototype.getBoundingClientRect = function () { return { top: 0, bottom: 10, left: 0, right: 10 }; };
El.prototype.scrollIntoView = function () {};
El.prototype.setRangeText = function (t, s, e) { this.value = this.value.slice(0, s) + t + this.value.slice(e); this.selectionStart = this.selectionEnd = s + t.length; };
El.prototype.focus = function () {
  var prev = document.activeElement;
  if (prev && prev !== this && prev !== document.body) { document.activeElement = document.body; __doc.focusout.forEach(function (f) { f({ target: prev }); }); }
  document.activeElement = this; __doc.focusin.forEach(function (f) { f({ target: this }); }, this); };
El.prototype.blur = function () {
  if (document.activeElement !== this) return;
  document.activeElement = document.body; var me = this; __doc.focusout.forEach(function (f) { f({ target: me }); }); };
var __doc = { focusin: [], focusout: [], keydown: [] };
var document = {
  head: new El('head'), body: new El('body'), documentElement: new El('html'), activeElement: null,
  getElementById: function () { return null; }, createElement: function (t) { return new El(t); },
  createTextNode: function (t) { var e = new El('#text'); e._text = t; return e; },
  addEventListener: function (t, f) { (__doc[t] = __doc[t] || []).push(f); },
};
document.activeElement = document.body;
function field(attrs) {
  var el = new El(attrs.tag || 'input');
  for (var k in attrs) if (k !== 'tag' && k !== 'maxLength') el.attrs[k] = attrs[k];
  if (attrs['data-kb-lang']) el.dataset.kbLang = attrs['data-kb-lang'];
  if (attrs['data-kb-enter']) el.dataset.kbEnter = attrs['data-kb-enter'];
  if (attrs.id) el.id = attrs.id;
  if (attrs.maxLength) el.maxLength = attrs.maxLength;
  el.value = ''; el.selectionStart = el.selectionEnd = 0; el.name = '';
  document.body.appendChild(el);
  return el;
}
function check(ok, msg) { R.n++; if (!ok) R.fails.push(msg); }
"""

# 键盘的整套中文流程（真实的 keyboard.js）
CASES_JS = r"""
// the IME flows on the real keyboard.js
function dockEl() { return document.body.children.filter(function (c) { return c.classList.contains('tskb-dock'); })[0]; }
function kbRoot() { return dockEl().children[0]; }
function rowsOf() { return kbRoot().children.filter(function (c) { return c.classList.contains('tskb-row'); }); }
function stripOf() { return kbRoot().children.filter(function (c) { return c.classList.contains('tskb-cands'); })[0] || null; }
function keyBtn(k) {
  var all = [].concat.apply([], rowsOf().map(function (r) { return r.children; }));
  return all.filter(function (b) { return b.dataset.key === k; })[0] || null;
}
function up() { (__win.pointerup || []).forEach(function (f) { f({}); }); }
function press(k) { var b = keyBtn(k); if (!b) throw new Error('no key ' + k); b.fire('pointerdown', { preventDefault: function () {} }); up(); }
function typeKeys(s) { for (var i = 0; i < s.length; i++) press(s[i]); }
function cands() { var s = stripOf(); return s ? s.children[1].children.map(function (b) { return b.textContent; }) : []; }
function tapCand(text) {
  var b = stripOf().children[1].children.filter(function (x) { return x.textContent === text; })[0];
  if (!b) throw new Error('no candidate ' + text + ' in ' + cands().join(','));
  b.fire('pointerdown', { preventDefault: function () {} }); up();
}
function spell() { return stripOf().children[0].textContent; }
function pager(i) { return stripOf().children[2 + i]; }
function zh() { return kbRoot().classList.contains('zh'); }
function rowKeys() { return rowsOf().map(function (r) { return r.children.map(function (b) { return b.dataset.key; }).join(' '); }); }

// 1. a 中 field: whole phrase, space types the first candidate
var chat = field({ id: 'chatInp', type: 'text', maxLength: 200, 'data-kb-lang': 'zh', 'data-kb-enter': '发送' });
chat.focus();
check(dockEl() && dockEl().classList.contains('open'), 'keyboard opens');
check(zh(), 'chat starts in 中');
check(rowKeys()[3] === '{123} {lang} {space} {hide} {enter}', 'bottom row has 中/英: ' + rowKeys()[3]);
check(keyBtn('{lang}').innerHTML === '<span><span class="on">中</span>/英</span>', '中 lit, one line');
check(cands()[0] === '，' && stripOf().classList.contains('idle'), 'idle strip = punctuation');
typeKeys('zhoumoqugongyuan');
check(spell() === "zhou'mo'qu'gong'yuan", 'spell ' + spell());
check(cands()[0] === '周末去公园', 'first ' + cands()[0]);
check(keyBtn('{space}').textContent === '选定' && keyBtn('{enter}').textContent === '确认' && keyBtn('{shift}').textContent === '分词', 'composing labels');
check(chat.value === '', 'nothing typed while composing');
press('{space}');
check(chat.value === '周末去公园', 'space → ' + chat.value);
check(keyBtn('{space}').textContent === '空格' && keyBtn('{enter}').textContent === '发送' && keyBtn('{shift}').textContent === '⇧', 'labels back');
check(chat.events.filter(function (e) { return e.type === 'input'; }).length === 1, 'one input event');

// 2. part of the string, then the rest
typeKeys('zhoumoqu');
tapCand('周末');
check(chat.value === '周末去公园周末' && spell() === 'qu', 'partial pick, rest stays: ' + spell());
press('{space}');
check(chat.value === '周末去公园周末去', 'rest → ' + chat.value);

// 3. backspace takes letters off first
typeKeys('nih');
press('{bksp}');
check(spell().replace(/'/g, '') === 'ni' && chat.value === '周末去公园周末去', 'bksp in pinyin');
press('{bksp}'); press('{bksp}');
check(stripOf().classList.contains('idle'), 'pinyin gone');
press('{bksp}');
check(chat.value === '周末去公园周末', 'then the text');

// 4. enter types the letters as they are, a second enter is the real enter
typeKeys('hello');
press('{enter}');
check(chat.value === '周末去公园周末hello', 'enter → letters: ' + chat.value);
check(chat.events.filter(function (e) { return e.type === 'keydown'; }).length === 0, 'no Enter yet');
press('{enter}');
check(chat.events.filter(function (e) { return e.type === 'keydown' && e.key === 'Enter'; }).length === 1, 'real Enter');
tick(10);

// 5. 分词: xi'an
chat.value = ''; chat.selectionStart = chat.selectionEnd = 0;
if (document.activeElement !== chat) chat.focus();
typeKeys('xi'); press('{shift}'); typeKeys('an');
check(spell() === "xi'an" && cands()[0] === '西安', "xi'an → " + cands()[0]);
press('{space}');
check(chat.value === '西安', 'xi\'an typed ' + chat.value);
typeKeys('lv');
check(cands()[0] === '绿', 'lv → ' + cands()[0]);
press('{bksp}'); press('{bksp}');

// 6. shift in 中 with no letters: a capital as it is
press('{shift}'); press('a');
check(chat.value === '西安A' && stripOf().classList.contains('idle'), 'capital in 中');

// 7. punctuation
tapCand('，');
check(chat.value === '西安A，', 'punctuation');

// 8. paging
typeKeys('yi');
var p1 = cands().slice();
check(p1.length > 3 && pager(0).disabled && !pager(1).disabled, 'page 1, more to come');
pager(1).fire('pointerdown', { preventDefault: function () {} });
var p2 = cands().slice();
check(p2.length > 0 && p2[0] !== p1[0] && !pager(0).disabled, 'page 2');
pager(0).fire('pointerdown', { preventDefault: function () {} });
check(cands()[0] === p1[0], 'back to page 1');

// 9. 123 while composing types the candidates first; the num layout is the old one
press('{123}');
check(chat.value === '西安A，一' && rowKeys()[0] === '1 2 3 4 5 6 7 8 9 0', '123 commits: ' + chat.value);
check(keyBtn('{abc}').textContent === '拼音', 'num: 拼音 key');
press('5');
check(chat.value === '西安A，一5', 'digit');
press('{abc}');
check(zh() && rowKeys()[3] === '{123} {lang} {space} {hide} {enter}', 'back to 中 letters');

// 10. 中/英: letters while composing go in as they are, then English
typeKeys('ok');
press('{lang}');
check(chat.value === '西安A，一5ok' && !zh(), 'lang → letters, English');
check(keyBtn('{lang}').innerHTML === '<span>中/<span class="on">英</span></span>', '英 lit, one line');
typeKeys('hi');
check(chat.value === '西安A，一5okhi', 'English letters go straight in');

// 11. the field remembers 英 while the page lives; data-kb-lang starts others in 中
chat.blur(); tick(100);
check(!dockEl().classList.contains('open'), 'hidden after blur');
var cde = field({ id: 'cdeTitle', type: 'text', maxLength: 24, 'data-kb-lang': 'zh' });
cde.focus();
check(zh(), 'countdown title in 中');
typeKeys('zhoumoqugongyuan'); press('{space}');
check(cde.value === '周末去公园', 'countdown → ' + cde.value);
chat.focus(); tick(100);
check(!zh() && rowKeys()[3] === '{123} {lang} {space} {hide} {enter}', 'chat remembered 英');
press('{lang}'); chat.blur(); tick(100); chat.focus(); tick(100);
check(zh(), 'chat back in 中');

// 12. maxlength: only what fits
var short = field({ id: 'shortInp', type: 'text', maxLength: 3, 'data-kb-lang': 'zh' });
short.focus(); tick(100);
typeKeys('zhoumoqugongyuan'); press('{space}');
check(short.value === '周末去', 'clipped to maxlength: ' + short.value);

// 13. pinyin is dropped when the keyboard hides
typeKeys('nihao');
short.blur(); tick(100);
short.focus(); tick(100);
check(stripOf().classList.contains('idle') && short.value === '周末去', 'pinyin dropped on hide');

// 14. English-only fields keep the old keyboard exactly
var pw = field({ id: 'pw', type: 'password' });
pw.focus(); tick(100);
check(!zh() && !stripOf() && rowKeys()[3] === '{123} {space} {hide} {enter}', 'password: no 中/英, old rows');
check(rowKeys()[2] === '{shift} z x c v b n m {bksp}', 'old third row');
typeKeys('ab'); press('{shift}'); press('c');
check(pw.value === 'abC', 'password letters: ' + pw.value);
var num = field({ id: 'n1', type: 'number' });
num.focus(); tick(100);
check(rowKeys()[0] === '1 2 3 4 5 6 7 8 9 0' && !stripOf() && keyBtn('{abc}').textContent === 'ABC', 'number: old num layout');
var plain = field({ id: 'ssid', type: 'text' });
plain.focus(); tick(100);
check(!zh() && keyBtn('{lang}') !== null, 'plain text: English with 中/英 key');
typeKeys('wifi');
check(plain.value === 'wifi', 'plain letters straight in');
var url = field({ id: 'u1', type: 'url' });
url.focus(); tick(100);
check(keyBtn('{lang}') === null, 'url: no 中/英');

// 15. holding backspace clears the pinyin and stops there
chat.focus(); tick(100);
var before = chat.value;
typeKeys('zhongguo');
keyBtn('{bksp}').fire('pointerdown', { preventDefault: function () {} });
tick(2000); up();
check(stripOf().classList.contains('idle') && chat.value === before, 'hold bksp stops at the text: ' + chat.value);

// 16. the page API
var api = window.ThinkSmartKeyboard.pinyin.candidates('gongyuan');
check(api[0].text === '公园' && api[0].len === 8, 'api');
var __out = JSON.stringify({ n: R.n, fails: R.fails });
"""

COMMON = [
    ('zhoumoqugongyuan', '周末去公园'), ('gongyuan', '公园'), ('qu', '去'), ("xi'an", '西安'), ('lv', '绿'),
    ('nihao', '你好'), ('xiexie', '谢谢'), ('mingtian', '明天'), ('zuoye', '作业'), ('laoshi', '老师'),
    ('mama', '妈妈'), ('shengrikuaile', '生日快乐'), ('daojishi', '倒计时'), ('xiaozhi', '小智'),
    ('mingtianqudongwuyuan', '明天去动物园'), ('shi', '是'), ('de', '的'), ('ni', '你'), ('sh', '是'),
    ('zh', '这'), ('nh', '你好'), ('lvse', '绿色'), ('nv', '女'), ('shuijiao', '睡觉'),
]


DICT_CASES = r"""
// the dictionary keypad's pinyin logic (study_tools.js, dc-ime block) on the real keyboard.js
function keys(s) { for (var i = 0; i < s.length; i++) applyDictKey(s[i]); }
function first() { return dcIme.cands.length ? dcIme.cands[0].text : ''; }
function lastCore() { return __core[__core.length - 1]; }
check(typeof dcPinyin() === 'object' && dcPinyin(), 'engine found');
applyDictKey('LANG');
check(dcIme.zh === true, 'LANG -> 中');
keys('pingguo');
check(dcIme.py === 'pingguo' && first() === '苹果', 'pingguo -> 苹果 first: ' + first());
applyDictKey(' ');
check(stTool.q === '苹果' && dcIme.py === '', 'space types the first candidate: ' + stTool.q);
applyDictKey('BS');
check(stTool.q === '苹', 'BS with no pinyin deletes a character: ' + stTool.q);
applyDictKey('CLR');
check(stTool.q === '', 'CLR');
keys('shu'); applyDictKey('BS');
check(dcIme.py === 'sh' && stTool.q === '', 'BS takes pinyin letters first: ' + dcIme.py);
applyDictKey('CLR');
check(dcIme.py === '' && stTool.q === '' && lastCore() === 'CLR', 'CLR drops the pinyin and the query');
keys('zhoumo'); applyDictKey('GO');
check(stTool.q === '周末' && lastCore() === 'GO', 'GO types the first candidate, then looks it up: ' + stTool.q);
applyDictKey('CLR');
keys("xi'");
applyDictKey("'");
check(dcIme.py === "xi'", 'no double break: ' + dcIme.py);
keys('an');
check(dcIme.py === "xi'an" && first() === '西安', "xi'an -> 西安: " + first());
applyDictKey(' ');
check(stTool.q === '西安', '西安 typed');
applyDictKey('CLR');
keys('woaini');
var wo = -1;
for (var i = 0; i < dcIme.cands.length; i++) if (dcIme.cands[i].text === '我') { wo = i; break; }
check(wo > 0, '我 is a candidate of woaini');
pickDictCand(wo);
check(stTool.q === '我' && dcIme.py === 'aini' && dcIme.cands.length > 0, 'a partial pick keeps the rest: ' + stTool.q + '|' + dcIme.py);
applyDictKey(' ');
check(stTool.q.length >= 2 && stTool.q.charAt(0) === '我' && dcIme.py === '', 'the rest goes in too: ' + stTool.q);
applyDictKey('CLR');
keys('zhoumoqugongyuan');
check(first() === '周末去公园', 'whole phrase: ' + first());
applyDictKey('GO');
check(stTool.q === '周末去公园', 'GO with a phrase: ' + stTool.q);
applyDictKey('CLR');
keys('ok'); applyDictKey('LANG');
check(dcIme.zh === false && stTool.q === 'ok' && dcIme.py === '', '中->英 while composing keeps the letters: ' + stTool.q);
keys('a');
check(stTool.q === 'oka', 'English letters go straight in');
applyDictKey('LANG'); applyDictKey('CLR');
keys('ni'); applyDictKey('HIDE');
check(dcIme.py === '' && lastCore() === 'HIDE', 'HIDE drops the pinyin');
applyDictKey("'");
check(dcIme.py === '' && stTool.q === '', 'a lone break does nothing');
keys('ni'); applyDictKey('ing');
check(dcIme.py === 'ni' && stTool.q === '', 'suffix keys do nothing while composing');
applyDictKey('CLR');
keys('aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa');
check(dcIme.py.length === 30, 'pinyin capped at 30 letters');
applyDictKey('CLR');
applyDictKey(' ');
check(stTool.q === '', 'space with nothing typed does nothing');
var __kb = window.ThinkSmartKeyboard;
window.ThinkSmartKeyboard = null; dcIme.zh = false;
applyDictKey('LANG');
check(dcIme.zh === false, 'no pinyin dictionary: LANG does nothing');
window.ThinkSmartKeyboard = __kb;
tick(2000);
check(__draws > 10, 'strip redrawn');
var __out = JSON.stringify({ n: R.n, fails: R.fails });
"""


def dict_ime_js(tools_js):
    """词典的拼音逻辑：状态两行 + dc-ime 段 + applyDictKey，外面的 dictKeyCore / 画候选条换成替身"""
    state = re.search(r'\n  (const dcIme = .*?;)\n  (const dcPinyin = .*?;)\n', tools_js)
    assert state, 'dcIme / dcPinyin'
    block = tools_js.split('// dc-ime begin', 1)[1].split('// dc-ime end', 1)[0]
    apply = re.search(r'\n  (function applyDictKey\(k\) \{.*?\n  \})\n', tools_js, re.S)
    assert apply, 'applyDictKey'
    stubs = ("var stTool = { q: '' }, __core = [], __draws = 0;\n"
             "function dictKeyCore(k) {\n"
             "  __core.push(k);\n"
             "  if (k === 'CLR') stTool.q = '';\n"
             "  else if (k === 'BS') stTool.q = stTool.q.slice(0, -1);\n"
             "  else if (k === 'GO' || k === 'HIDE') {}\n"
             "  else if (k === ' ' && (!stTool.q || stTool.q.endsWith(' '))) {}\n"
             "  else if (stTool.q.length + k.length <= 36) stTool.q += k;\n"
             "}\n"
             "function drawDictPyc() { __draws++; }\nfunction syncDictLang() { drawDictPyc(); }\n")
    return stubs + state.group(1) + '\n' + state.group(2) + '\n' + block + '\n' + apply.group(1) + '\n'


def media(css, orient):
    return '\n'.join(re.findall(r'@media \(orientation: ' + orient + r'\) \{(.*?)\n\}', css, re.S))


class KeyboardPinyinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kb = read('kb')
        cls.css = css_of(cls.kb)

    def test_01_old_layouts_and_pins(self):
        k = self.kb
        for s in ("'qwertyuiop'.split('')", "'asdfghjkl'.split('')", "['{shift}', ...'zxcvbnm'.split(''), '{bksp}']",
                  "['{123}', '{space}', '{hide}', '{enter}']", "'1234567890'.split('')",
                  """['-', '/', ':', ';', '(', ')', '$', '&', '@', '"']""", """['{sym}', '.', ',', '?', '!', "'", '_', '{bksp}']""",
                  "['{abc}', '{space}', '{hide}', '{enter}']", "['[', ']', '{', '}', '#', '%', '^', '*', '+', '=']",
                  "['\\\\', '|', '~', '<', '>', '€', '£', '¥', '`', '·']", """['{123}', '.', ',', '?', '!', "'", '_', '{bksp}']""",
                  "const LABEL = { '{shift}': '⇧', '{bksp}': '⌫', '{123}': '123', '{sym}': '#+=', '{abc}': 'ABC', '{space}': '空格', '{hide}': '收起' };"):
            self.assertIn(s, k)
        for s in ('function restoreNumType(el)', "if (wantNum) kb.setLayout('num'); else kb.reset();", 'setLayout(next)',
                  'visibility: hidden', "classList.contains('portrait-ui')", 'document.activeElement.isConnected',
                  'html.ts-light .tskb, html[data-theme="light"] .tskb {', ".replace(/^\\+(?=\\d|\\.)/, '')",
                  ".replace(/^(-?)\\.(\\d)/, '$10.$2')"):
            self.assertIn(s, k)
        self.assertIn('restoreNumType(el);', k.split('function enter()', 1)[1].split('function enterLabel', 1)[0])
        self.assertNotIn('linear-gradient', k)

    def test_02_css_rules(self):
        css = self.css
        for v in re.findall(r'font-size:\s*([\d.]+)px', css):
            self.assertTrue(v.isdigit() and int(v) >= 15, v)
        self.assertEqual(set(re.findall(r'font-weight:\s*(\w+)', css)) - {'400', '700'}, set())
        self.assertIsNone(re.search(r'\d\.\d+px', css))
        new = css.split('拼音候选条', 1)[1]
        self.assertIsNone(re.search(r'#[0-9a-fA-F]{3,6}\b', new), '新规则的颜色只用 --k-* 变量')
        self.assertIn('var(--k-on)', new)
        for sel in ('.tskb-cand:active, .tskb-pg:active',):
            props = {p.split(':')[0].strip() for p in rule(css, sel).split(';') if p.strip()}
            self.assertEqual(props, {'transform', 'opacity'})
        # 中文模式整块和英文一样高：padding*2 + 4 行键 + 3 个间隔 == padding*2 + 候选条 + 4 行矮键 + 4 个间隔
        tskb = rule(css, '.tskb')
        pad, gap = px(tskb, 'padding'), px(tskb, 'gap')
        key = px(rule(css, '.tskb-key'), 'height')
        strip = px(rule(css, '.tskb-cands'), 'height')
        zkey = px(rule(css, 'html .tskb-dock .tskb.zh .tskb-key, .tskb.zh .tskb-key'), 'height')
        self.assertEqual(2 * pad + 4 * key + 3 * gap, 2 * pad + strip + 4 * zkey + 4 * gap)
        self.assertGreaterEqual(zkey, 44)
        self.assertIn('.tskb.zh .tskb-cands { display: flex; }', css)
        self.assertIn('.tskb-cands { display: none;', css)

    def test_03_lazy_dictionary_and_size(self):
        size = path_of('kb').stat().st_size
        self.assertLess(size, 240_000, size)
        k = self.kb
        self.assertIn('pyEngine = pinyinEngine(pinyinText())', k)
        self.assertEqual(k.count('pinyinText()'), 2)   # 定义一次、engine() 里用一次：页面加载时不解析
        data = k.split('function pinyinText() {\n    return `', 1)[1].split('`;', 1)[0]
        lines = data.split('\n')
        self.assertTrue(380 <= len(lines) <= 420, len(lines))
        self.assertTrue(all(re.fullmatch(r'[a-z]+', ln.split(' ')[0]) for ln in lines))
        for w in ('周末', '公园', '作业', '倒计时'):
            self.assertIn(w, data)

    def test_04_ime_flows(self):
        res = run_js(STUB_JS + '\n' + self.kb + '\n' + CASES_JS)
        if res is None:
            self.skipTest('没有可用的 JavaScriptCore')
        self.assertEqual(res['fails'], [])
        self.assertGreaterEqual(res['n'], 50)

    def test_05_common_words_first(self):
        js = (STUB_JS + '\n' + self.kb + '\nvar __q = ' + json.dumps([a for a, _ in COMMON]) +
              ';\nvar __out = JSON.stringify(__q.map(function (b) { var c = window.ThinkSmartKeyboard.pinyin.candidates(b);'
              ' return c.length ? c[0].text : ""; }));')
        res = run_js(js)
        if res is None:
            self.skipTest('没有可用的 JavaScriptCore')
        self.assertEqual(dict(zip([a for a, _ in COMMON], res)), dict(COMMON))

    def test_06_fields_marked(self):
        idx = read('idx')
        m = re.search(r'<input id="chatInp"[^>]*>', idx)
        self.assertIsNotNone(m)
        self.assertIn('data-kb-lang="zh"', m.group(0))
        ph = re.search(r'placeholder="([^"]+)"', m.group(0)).group(1)
        self.assertIn('中文', ph)
        self.assertNotIn('拼音', ph)
        home, tutor = read('home'), read('tutor')
        for src, pat in ((home, r'<input class="cde-inp" id="cdeTitle"[^>]*>'),
                         (tutor, r'<input class="feyn-inp" id="feynmanTxtInp"[^>]*>'),
                         (tutor, r'<textarea class="dc-textarea" id="dcCustomWordsInput"[^>]*>')):
            t = re.search(pat, src)
            self.assertIsNotNone(t, pat)
            self.assertIn('data-kb-lang="zh"', t.group(0))


    def test_07_dict_keypad(self):
        js, css = read('tools_js'), read('tools_css')
        for s in ('data-dk="LANG"', "(dcPinyin() ? `<button type=\"button\" class=\"dc-k wide lang\"", 'window.ThinkSmartKeyboard',
                  "if (k === 'LANG') { toggleDictLang(); return; }", 'if (dcIme.zh && dictImeKey(k)) return;',
                  'function dictKeyCore(k) {', "fastTap($('dcPyc'), '[data-dpc],[data-dpg]'", 'id="dcPyc"',
                  "${dcIme.zh ? '分词' : '&#39;'}", '// dc-ime begin', '// dc-ime end'):
            self.assertIn(s, js)
        self.assertEqual(js.count('stTool.q || dcPh()'), 3, '三处提示文字跟着中/英走')
        self.assertEqual(js.count("'点字母输入单词（或让小智查中英文）…'"), 1)
        new = css.split('词典键盘的「中/英」键和拼音候选条', 1)[1].split('/* 词典右侧详解区 */', 1)[0]
        self.assertLessEqual({int(x) for x in re.findall(r'font-size:\s*(\d+)px', new)}, {15, 16, 18, 20, 24, 28, 40})
        self.assertLessEqual(set(re.findall(r'font-weight:\s*(\d+)', new)), {'400', '700'})
        self.assertIsNone(re.search(r'#[0-9a-fA-F]{3,6}\b|\d\.\d+px|font:', new), '颜色只用变量，整数 px')
        for s in ('.dc-pyc { display: none; height: 44px;', '.dc-kb-card.zh .dc-pyc { display: flex; }',
                  '.dc-split.kb-hide .dc-pyc { display: none; }', '.dc-pyc.idle .dc-py, .dc-pyc.idle .dc-pg { display: none; }',
                  '.dc-kb-card.zh .dc-k[data-dk="-"], .dc-kb-card.zh .dc-k.sfx { display: none; }'):
            self.assertIn(s, new)
        self.assertLess(new.index('.dc-kb-card.zh .dc-pyc { display: flex; }'), new.index('.dc-split.kb-hide .dc-pyc { display: none; }'))
        strip = px(rule(new, '.dc-pyc'), 'height')
        self.assertEqual(strip, 44)
        # 中文模式整块和英文一样高：4 行键 + 3 个间隔 == 候选条 + 下边距 + 4 行矮键 + 3 个间隔（横竖各算一次）
        for orient in ('landscape', 'portrait'):
            m = media(css, orient)
            key = int(re.search(r'(?m)^\s*\.dc-k \{[^}]*?(?<!-)height: (\d+)px', m).group(1))
            gap = int(re.search(r'(?m)^\s*\.dc-kb \{ gap: (\d+)px; \}', m).group(1))
            zkey = int(re.search(r'\.dc-kb-card\.zh \.dc-k \{ height: (\d+)px; \}', m).group(1))
            zgap = int(re.search(r'\.dc-kb-card\.zh \.dc-kb \{ gap: (\d+)px; \}', m).group(1))
            mb = int(re.search(r'\.dc-kb-card\.zh \.dc-pyc \{ margin-bottom: (\d+)px; \}', m).group(1))
            self.assertEqual(4 * key + 3 * gap, strip + mb + 4 * zkey + 3 * zgap, orient)
            self.assertGreaterEqual(zkey, 44, orient)

    def test_08_dict_pinyin_flows(self):
        src = STUB_JS + '\n' + self.kb + '\n' + dict_ime_js(read('tools_js')) + '\n' + DICT_CASES
        res = run_js(src)
        if res is None:
            self.skipTest('没有可用的 JavaScriptCore')
        self.assertEqual(res['fails'], [])
        self.assertGreaterEqual(res['n'], 25)


if __name__ == '__main__':
    unittest.main(verbosity=2)
