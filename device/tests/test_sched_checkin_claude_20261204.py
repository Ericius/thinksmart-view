#!/opt/thinksmart-addons/venv/bin/python
"""Claude 2026-12-04：课程表、吃药提醒再完善（任务：「我新制作了2个功能课程表和吃药打卡。帮我继续完善优化这2个功能。
包括页面的优化。」；吃药打卡后来由 Antigravity 改成了到点响铃的「吃药提醒」，这里测的是在它上面做的页面整理）。

只读页面文件，JS 在内存里跑，不碰 /var/lib/thinksmart-* 的真实数据。
1. 课程表格子按课名字数换字号：4 个字加 sc-l4（20px），5～8 个字加 sc-l5（18px 排两行，行高 20px，最矮的格子也放得下）；
   规则在 study_tools.css 最后（横竖屏都盖得住），守工具箱字号表。
2. 排课：自定义课名框挪到画笔上面（屏幕键盘弹出来也看得见），提示不再说「左侧」（竖屏课表在下面）；
   两个孩子课表里用过、又不在常用画笔里的课留作画笔（当前孩子的在前，最多 5 个，没开周六就不算周六的），
   有这些画笔时橡皮只占一格；称呼框、课名框按屏幕键盘的回车 = 保存 / 用作画笔；自定义课名记进拼音词库。
3. 吃药提醒列表：打开时按「到点待吃（越早该吃的越前）→ 今天稍后要响 → 今天吃完 → 今天不用吃 → 暂停」排一次，
   点「到点待吃」「撤销」以后卡片不挪位置，新加的排最上面，重新打开（或从别的标签切回来）才重排；凌晨 4 点前的钟点
   算前一天深夜；一天 4 次排成 2×2（two-col）；标签里饭前饭后放最前，疗程只写「第1/3天」，「每天」不和「每日N次」重复；
   竖屏药名最宽 240px；家里设过的药名（2～8 个汉字的一段）记进拼音词库，每个只加一次。
4. 主页留言板的吃药提示条：好几次到点时先说「待吃几次」再说第一项（不带钟点），只有一次时照旧；
   「全部完成」也分宽窄两种字（竖屏用短的，不再被截断）。
JS 引擎：设备上用系统 python3 的 gi JavaScriptCore（venv 里没有 gi），Mac 上用系统自带的 jsc；都没有就跳过 JS 那几项。
KBD_ROOT 可以指向一份按仓库目录摆放的待装副本（home/web/…）；设备文件不在时读仓库。"""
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
    'home': '/usr/local/share/thinksmart-home/index.html',
    'tools_js': '/usr/local/share/thinksmart-home/study_tools.js',
    'tools_css': '/usr/local/share/thinksmart-home/study_tools.css',
}
REPO = {
    'home': 'home/web/index.html', 'tools_js': 'home/web/study_tools.js', 'tools_css': 'home/web/study_tools.css',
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
    with tempfile.TemporaryDirectory(prefix='sched-ck-') as d:
        f = pathlib.Path(d) / 'run.js'
        f.write_text(src, 'utf-8')
        for py in dict.fromkeys((sys.executable, '/usr/bin/python3')):
            if not py or not os.path.exists(py):
                continue
            r = subprocess.run([py, '-I', '-c', GI_EVAL, str(f)], capture_output=True, text=True, timeout=120)
            out = r.stdout.strip()
            if out == 'NOENGINE':
                continue
            if r.returncode != 0 or not out.startswith(('{', '[')):
                raise AssertionError((out + '\n' + r.stderr)[-3000:])
            return json.loads(out)
        if os.path.exists(JSC_MAC):
            g = pathlib.Path(d) / 'mac.js'
            g.write_text(src + '\nprint(__out);\n', 'utf-8')
            r = subprocess.run([JSC_MAC, str(g)], capture_output=True, text=True, timeout=120)
            out = r.stdout.strip()
            if r.returncode != 0 or not out.startswith(('{', '[')):
                raise AssertionError((out + '\n' + r.stderr)[-3000:])
            return json.loads(out.splitlines()[-1])
    return None


def between(src, start, end):
    i = src.index(start)
    return src[i:src.index(end, i)]


STUB_JS = r"""
var window = this, R = { fails: [], n: 0 };
function check(ok, msg) { R.n++; if (!ok) R.fails.push(msg); }
var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
  return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
var learned = [];
window.ThinkSmartKeyboard = { pinyin: { addWords: function (l) { learned.push(l.slice()); return l.length; } } };
var stTool = {}, toast = function () {}, renderSchedPane = function () {}, tlOpen = function () { return false; };
var $ = function () { return null; }, api = function () { return { then: function () {} }; };
"""

SCHED_CASES = r"""
function col(a) { a = a.slice(); while (a.length < 9) a.push(''); return a; }
var kid1 = { id: 'kid1', name: '大宝', periods: 6, am_periods: 4, has_sat: false, grid: {
  '1': col(['语文', '机器人社团', '数学思维', '托管', '', '舞蹈']), '2': col(['数学', '', '', '', '', '', '游泳']),
  '3': col([]), '4': col(['托管']), '5': col([]), '6': col(['围棋']) } };
var kid2 = { id: 'kid2', name: '二宝', periods: 6, am_periods: 4, has_sat: true, grid: {
  '1': col(['语文', '托管', '书法社团']), '2': col([]), '3': col([]), '4': col([]), '5': col([]), '6': col(['围棋']) } };
var html = buildKidTableHtml(kid1, { todayDow: 5, tmrDow: 1, tmrLabel: '下周一' }, true), cells = {};
html.replace(/<button type="button" class="sc-cell([^"]*)" data-sccell="(\d),(\d)">([^<]*)<\/button>/g, function (m, cls, d, p, t) { cells[d + ',' + p] = { cls: cls, t: t }; return m; });
check(Object.keys(cells).length === 30, 'cells ' + Object.keys(cells).length);
check(/ sc-l5\b/.test(cells['1,1'].cls) && cells['1,1'].t === '机器人社团', '5 字 → sc-l5: ' + cells['1,1'].cls);
check(/ sc-l4\b/.test(cells['1,2'].cls) && !/ sc-l5/.test(cells['1,2'].cls), '4 字 → sc-l4: ' + cells['1,2'].cls);
check(!/sc-l/.test(cells['1,0'].cls) && !/sc-l/.test(cells['1,3'].cls), '2 字不变: ' + cells['1,0'].cls + '|' + cells['1,3'].cls);
check(!/sc-l/.test(cells['1,4'].cls) && cells['1,4'].t === '+ 点填', '空格不变: ' + cells['1,4'].cls);
check(/ s-self/.test(cells['1,3'].cls), '托管 still 自习色');
var cs = schedCustomSubjects(kid1, [kid1, kid2]);
check(cs.join() === '机器人社团,数学思维,托管,舞蹈,书法社团,围棋', 'custom ' + cs.join());
check(schedCustomSubjects(kid2, [kid1, kid2]).join() === '托管,书法社团,围棋,机器人社团,数学思维,舞蹈', 'kid2 first ' + schedCustomSubjects(kid2, [kid1, kid2]).join());
check(cs.indexOf('游泳') < 0, '第 7 节以外的不算');
check(schedLenCls('') === '' && schedLenCls('语文') === '' && schedLenCls('数学思维') === ' sc-l4' &&
  schedLenCls('机器人社团') === ' sc-l5' && schedLenCls(null) === '', 'schedLenCls');
kbLearnWords(['托管', '舞蹈']); kbLearnWords([]);
check(learned.length === 1 && learned[0].join() === '托管,舞蹈', 'learn ' + JSON.stringify(learned));
var __out = JSON.stringify({ n: R.n, fails: R.fails });
"""

CK_CASES = r"""
function itm(id, title, who, times, o) { var x = { id: id, title: title, who: who, times: times, meal: '不限', cyc: 'daily', days: 0,
  day_badge: '每天', active_today: true, enabled: true }; for (var k in o || {}) x[k] = o[k]; return x; }
var data = { items: [
  itm('a', '感冒药', '大宝', ['08:00', '12:30', '19:00'], { meal: '饭后', cyc: 'course', days: 3, day_badge: '连吃3天·第1/3天' }),
  itm('b', '布地奈德混悬液雾化', '二宝', ['08:00', '19:00']),
  itm('c', '维生素D', '二宝', ['08:00'], { meal: '饭后' }),
  itm('d', '降压药', '爸爸', ['07:10', '18:00'], { meal: '饭前' }),
  itm('e', '滴眼药水', '妈妈', ['08:00', '12:30', '18:30', '21:30']),
  itm('f', '驱虫药', '二宝', ['08:00'], { meal: '饭前', cyc: 'every', days: 15, day_badge: '15天1次·今日' }),
  itm('g', '钙片', '妈妈', ['21:00'], { meal: '睡前', enabled: false }),
  itm('h', '益生菌', '大宝', ['08:00'], { cyc: 'every', days: 15, day_badge: '15天1次·明天', active_today: false }) ],
  today_log: { 'a|08:00': '08:20', 'c|08:00': '08:10', 'd|07:10': '07:15', 'e|08:00': '08:05' },
  due_map: { 'a|08:00': true, 'a|12:30': true, 'a|19:00': false, 'b|08:00': true, 'b|19:00': false, 'c|08:00': true,
    'd|07:10': true, 'd|18:00': false, 'e|08:00': true, 'e|12:30': true, 'e|18:30': false, 'e|21:30': false, 'f|08:00': true } };
function order(h) { return (h.match(/data-ckedit="[^"]+"/g) || []).map(function (x) { return x.slice(13, -1); }).join(); }
function card(h, id) { var i = h.indexOf('data-ckedit="' + id + '"'), s = h.lastIndexOf('<div class="ck-card', i), e = h.indexOf('<div class="ck-card', i);
  return h.slice(s, e < 0 ? h.length : e); }
function pill(h, id) { var m = /<span class="ck-note-pill">([^<]*)<\/span>/.exec(card(h, id)); return m ? m[1] : null; }
check(ckOrder === null, 'starts unsorted');
// 打开页面：到点待吃（b、f 08:00，a、e 12:30）→ 稍后（d 18:00）→ 吃完（c）→ 今天不用（h）→ 暂停（g）
var h1 = renderCheckinListHtml(data);
check(order(h1) === 'b,f,a,e,d,c,h,g', 'rank ' + order(h1));
ckOrder = ckRankSort(data).map(function (x) { return x.id; });   // paintCheckinModal 拿到最新数据时就这样定住
data.today_log['b|08:00'] = '13:05';
check(order(renderCheckinListHtml(data)) === 'b,f,a,e,d,c,h,g', '点了到点待吃，卡片不挪');
ckFilterWho = '二宝';
check(order(renderCheckinListHtml(data)) === 'b,f,c', '只看二宝 ' + order(renderCheckinListHtml(data)));
ckFilterWho = '';
data.items.push(itm('i', '止咳糖浆', '大宝', ['08:00'])); data.due_map['i|08:00'] = true;
check(order(renderCheckinListHtml(data)) === 'i,b,f,a,e,d,c,h,g', '新加的排最上面 ' + order(renderCheckinListHtml(data)));
ckOrder = null;   // 重新打开
var h2 = renderCheckinListHtml(data);
check(order(h2) === 'f,i,a,e,d,b,c,h,g', '重新打开才重排 ' + order(h2));
// 凌晨 4 点前算前一天的深夜
check(ckMinOf('00:30') > ckMinOf('23:00') && ckMinOf('03:59') > ckMinOf('23:59') && ckMinOf('04:00') < ckMinOf('08:00') &&
  ckMinOf('8:05') === 485 && ckMinOf('x') === 9999 && ckMinOf(null) === 9999, 'ckMinOf');
var late = { items: [itm('p', '甲', '大宝', ['00:30']), itm('q', '乙', '大宝', ['22:00'])], today_log: {}, due_map: {} };
check(ckRankSort(late).map(function (x) { return x.id; }).join() === 'q,p', 'late night after evening');
// 服务器说「到点」的排在前面，哪怕别的项钟点更早（比如今天才加、那一次不算到点）
var dz = { items: [itm('x', '甲', '大宝', ['07:00']), itm('y', '乙', '二宝', ['12:30'])], today_log: {}, due_map: { 'y|12:30': true } };
check(ckRankSort(dz).map(function (x) { return x.id; }).join() === 'y,x', 'due before an earlier not-due');
// 一天 4 次两列，别的不加
check(/class="ck-slots two-col"/.test(card(h2, 'e')) && /class="ck-slots"/.test(card(h2, 'a')) &&
  /class="ck-slots"/.test(card(h2, 'c')), 'two-col only for 4 doses');
// 标签：饭前饭后在前；疗程「第1/3天」；「每天」不重复
check(pill(h2, 'a') === '饭后 · 第1/3天 · 每日3次', 'a ' + pill(h2, 'a'));
check(pill(h2, 'b') === '每日2次', 'b ' + pill(h2, 'b'));
check(pill(h2, 'c') === '饭后 · 每日1次', 'c ' + pill(h2, 'c'));
check(pill(h2, 'f') === '饭前 · 15天1次·今日', 'f ' + pill(h2, 'f'));
var c2 = { items: [itm('m', '消炎药', '大宝', ['08:00', '19:00'], { meal: '饭后', cyc: 'course', days: 3, day_badge: '连吃3天·明日开始', active_today: false }),
  itm('n', '消炎药', '二宝', ['08:00'], { cyc: 'course', days: 3, day_badge: '已满3天', enabled: false, course_done: true }),
  itm('o', '驱虫药', '妈妈', ['08:00', '20:00'], { cyc: 'every', days: 30, day_badge: '30天1次·下次12-19', active_today: false })],
  today_log: {}, due_map: {} };
var h3 = renderCheckinListHtml(c2);
check(pill(h3, 'm') === '饭后 · 每日2次 · 连吃3天·明日开始', 'm ' + pill(h3, 'm'));
check(pill(h3, 'n') === '每日1次 · 已满3天', 'n ' + pill(h3, 'n'));
check(pill(h3, 'o') === '30天1次·下次12-19 · 当日2次', 'o ' + pill(h3, 'o'));
check(renderCheckinListHtml({ items: [] }).indexOf('还没有吃药提醒') >= 0, 'empty');
// 药名记进拼音词库：2～8 个汉字的一段，每个一次
ckLearnTitles(data.items);
check(learned.length === 1, 'learned once ' + learned.length);
var w = learned[0] || [];
check(w.indexOf('感冒药') >= 0 && w.indexOf('维生素') >= 0 && w.indexOf('止咳糖浆') >= 0 && w.indexOf('布地奈德混悬液雾化') < 0 &&
  w.indexOf('维生素D') < 0, 'words ' + w.join());
check(w.length === new Set(w).size, 'no duplicates');
ckLearnTitles(data.items);
check(learned.length === 1, 'nothing new → no call');
ckLearnTitles([{ title: '鼻炎喷雾（成人）' }, null, { title: '' }]);
check(learned.length === 2 && learned[1].join() === '鼻炎喷雾,成人', 'only the new ones ' + JSON.stringify(learned[1]));
var __out = JSON.stringify({ n: R.n, fails: R.fails });
"""

MEDBAR_CASES = r"""
check(sMedNoTime('08:00 二宝 布地奈德混悬液雾化') === '二宝 布地奈德混悬液雾化', 'strip time');
check(sMedNoTime('7:10 爸爸 降压药') === '爸爸 降压药', 'strip h:mm');
check(sMedNoTime('二宝 感冒药') === '二宝 感冒药' && sMedNoTime('') === '', 'no time → unchanged');
var __out = JSON.stringify({ n: R.n, fails: R.fails });
"""


class SchedCheckinPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = read('tools_js')
        cls.css = read('tools_css')
        cls.home = read('home')

    def test_01_sched_cells_and_brushes(self):
        block = between(self.js, '  const DOW_ZH = [', '  function renderSchedPane(opt) {')
        res = run_js(STUB_JS + block + SCHED_CASES)
        if res is None:
            self.skipTest('没有可用的 JavaScriptCore')
        self.assertEqual(res['fails'], [])
        self.assertGreaterEqual(res['n'], 10)

    def test_02_sched_edit_pane(self):
        pane = between(self.js, '  function renderSchedPane(opt) {', '/* ==================== 3.')
        self.assertLess(pane.index('id="scCustomInp"'), pane.index('id="scBrushes"'), '自定义课名框在画笔上面')
        self.assertNotIn('左侧', pane)
        self.assertIn('点选科目画笔，再点课表格子填入', pane)
        for s in ("enterTo('scNameInp', 'scSaveName');", "enterTo('scCustomInp', 'scCustomBtn');",
                  "const extraBrushes = schedCustomSubjects(kid, kids);", 'const extras = extraBrushes.slice(0, 5);',
                  'kbLearnWords(extras);', "class=\"sc-brush clr${extras.length ? ' one' : ''}"):
            self.assertIn(s, pane)
        self.assertEqual(len(re.findall(r'id="sc(?:Name|Custom)Inp"[^>]*enterkeyhint="done"', pane)), 2)
        # 点格子就地更新（不整块重画）也带上字数的字号
        # 2026-12-08 Claude：就地更新收进 paintCell(val)（重画这一格用同一段），断言跟着改
        self.assertIn("cell.className = `sc-cell${subjCatCls(val)}${schedLenCls(val)}${isTmr ? ' tmr' : ''} editable`;", pane)
        self.assertIn('paintCell(nextVal);', pane)
        self.assertIn('class="sc-cell${catCls}${schedLenCls(val)}', self.js)
        self.assertEqual(len(re.findall(r'data-kb-lang="zh"', pane)), 2)

    def test_03_sched_css(self):
        css = self.css
        tail = css[css.rindex('@media (orientation: portrait)'):]
        self.assertIn('.sc-cell.sc-l4 { font-size: 20px; }', tail, '放在竖屏规则后面，横竖屏都盖得住')
        l5 = re.search(r'\.sc-cell\.sc-l5 \{([^}]*)\}', tail)
        self.assertIsNotNone(l5)
        fs = int(re.search(r'font-size: (\d+)px', l5.group(1)).group(1))
        lh = int(re.search(r'line-height: (\d+)px', l5.group(1)).group(1))
        pad = int(re.search(r'padding: (\d+)px', l5.group(1)).group(1))
        self.assertEqual(fs, 18)
        # 两行字 + 上下内边距要放进最矮的格子（横屏 min-height 44，竖屏 46）
        mins = [int(x) for x in re.findall(r'\.sc-row \{[^}]*?min-height: (\d+)px', css)]
        self.assertTrue(mins)
        self.assertLessEqual(2 * lh + 2 * pad, min(mins))
        for s in ('.sc-brush.clr.one { grid-column: span 1; }', '.sc-brush.mine {'):
            self.assertIn(s, css)
        new = css.split('2026-12-04 Claude：课程表格子按课名字数换字号', 1)[1]
        self.assertLessEqual({int(x) for x in re.findall(r'font-size:\s*(\d+)px', new)}, {15, 16, 18, 20, 24, 28, 40})
        self.assertIsNone(re.search(r'font:|\d\.\d+px|font-weight:\s*(?!400|700)\d', new))

    def test_04_checkin_list(self):
        block = between(self.home, 'const CK_PRESETS = [', 'async function openMessages(')
        res = run_js(STUB_JS + block + CK_CASES)
        if res is None:
            self.skipTest('没有可用的 JavaScriptCore')
        self.assertEqual(res['fails'], [])
        self.assertGreaterEqual(res['n'], 20)

    def test_05_checkin_wiring_css_and_home_bar(self):
        h = self.home
        om = between(h, 'async function openMessages(initTab) {', '    const switchMpTab = tab => {')
        # 2026-12-08 Claude：中间可以多一行 startTab（没有的分页退回第一个），断言跟着改
        self.assertRegex(om, r"\? initTab : 'alarms';\n(?:  const startTab = [^\n]*\n)?  ckOrder = null;", '每次打开重新排')
        paint = between(om, '    const paintCheckinModal = d => {', '    const loadCheckinsFresh = async (force = false) => {')
        for s in ('if (!ckOrder && Array.isArray(d.items)) ckOrder = ckRankSort(d).map(x => x.id);', 'ckLearnTitles(d.items);'):
            self.assertIn(s, paint)
        self.assertLess(paint.index('ckOrder = ckRankSort'), paint.index("$('mpChkList').innerHTML = renderCheckinListHtml(d)"))
        self.assertIn('else if (isChk) { ckOrder = null; loadCheckinsFresh(); }', h)
        self.assertEqual(h.count('ckOrder = ckRankSort('), 1, '只在拿到数据重画时定顺序')
        self.assertIn('.ck-slots.two-col { grid-template-columns: repeat(2, minmax(0, 1fr)); }', h)
        portrait = between(h, '@media (orientation: portrait) {\n  #mpCheckinPane .al-grid', '\n}\n')
        self.assertIn('.ck-title { max-width: 240px; }', portrait)
        # 主页提示条
        side = between(h, 'const sMedRaw = String(', "if ($('sMedBar')) $('sMedBar').onclick")
        for s in ('<span class="s-med-w">吃药提醒：${chkDue > 1 ? `待吃${chkDue}次 · ${esc(sMedNoTime(sMedRaw))}` : esc(sMedRaw)}</span>',
                  '<span class="s-med-n">${chkDue > 1 ? `待吃${chkDue}次：${esc(sMedNoTime(sMedCompact))}` : `吃药 ${esc(sMedCompact)}`}</span>',
                  '<span class="s-med-w">✓ 今日吃药提醒已全部完成（${chkDone}/${chkTot}）</span>',
                  '<span class="s-med-n">✓ 今日吃药已全部完成 ${chkDone}/${chkTot}</span>'):
            self.assertIn(s, side)
        self.assertNotIn(' 等${chkDue}次', side)
        line = re.search(r"\n  const sMedNoTime = s => [^\n]*\n", side).group(0)
        res = run_js(STUB_JS + line + MEDBAR_CASES)
        if res is not None:
            self.assertEqual(res['fails'], [])
        # 竖屏留言板卡片里只显示短的那种字
        self.assertIn('  .s-med-w { display: none; }\n  .s-med-n { display: inline; }', h)


if __name__ == '__main__':
    unittest.main(verbosity=2)
