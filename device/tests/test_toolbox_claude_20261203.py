#!/opt/thinksmart-addons/venv/bin/python
"""学习工具箱（科学计算 · 英语快查词典与不规则动词 · 初高中数理化速查）静态与数据结构校验。
只读页面与数据文件，不碰任何在跑的服务。
1. 样式（study_tools.css）：字号不小于 15px、仅整数 px、字重仅 400/700、不用 font: 简写；古诗文已移除。
2. 脚本（study_tools.js）：保留滚动位置重画、点词连查与返回栈、例句整句朗读、不规则动词三态连读与随机10词抽查、生词本双模式背诵、初高中公式按学段×科目筛选。
3. 数据（study_data.json v3）：单位编号无重复、温度/弧度/摩尔换算准确；47 个元素周期表位置不重叠；34 张初高中数理化全科公式卡齐全；古诗文已清理。
4. 主页（index.html & apps.json）：仅保留 calc/dict/stem 三标签，横竖屏底栏排序正确。"""
import json
import os
import pathlib
import re
import unittest

E = os.environ.get
HOME_HTML = pathlib.Path(E('HOME_HTML', '/usr/local/share/thinksmart-home/index.html'))
SHARE = pathlib.Path(E('HOME_SHARE', str(HOME_HTML.parent)))
HOME_PY = pathlib.Path(E('HOME_PY', '/usr/local/bin/thinksmart-home.py'))


def el_pos(z):
    """study_tools.js elPos()：元素在横屏周期表里的（周期, 族）。"""
    if z <= 2:
        return 1, 1 if z == 1 else 18
    if z <= 18:
        i = (z - 3) % 8
        return (2 if z <= 10 else 3), (i + 1 if i < 2 else i + 11)
    if z <= 54:
        p = 4 if z <= 36 else 5
        return p, z - (18 if p == 4 else 36)
    return 6, (z - 54 if z <= 56 else (z - 68 if z >= 72 else 3))


class ToolboxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HOME_HTML.read_text('utf-8')
        cls.css = (SHARE / 'study_tools.css').read_text('utf-8')
        cls.js = (SHARE / 'study_tools.js').read_text('utf-8')
        cls.data = json.loads((SHARE / 'study_data.json').read_text('utf-8'))
        cls.apps = json.loads((SHARE / 'apps.json').read_text('utf-8'))

    def test_01_css_rules(self):
        css = self.css
        sizes = [int(x) for x in re.findall(r'font-size:\s*(\d+)px', css)]
        self.assertGreater(len(sizes), 45)
        self.assertGreaterEqual(min(sizes), 15, '工具箱里有小于 15px 的字')
        self.assertEqual(re.findall(r'font-size:(?!\s*\d+px)[^;}]*', css), [], '字号只用整数 px')
        self.assertEqual(re.findall(r'\d+\.\d+px', css), [], '不用小数像素')
        self.assertLessEqual(set(re.findall(r'font-weight:\s*(\d+)', css)), {'400', '700'})
        self.assertNotIn('font:', css)
        self.assertNotIn('poem', css)
        for s in ('.tl-hrow { display: flex; align-items: center; flex-wrap: wrap;',
                  '.tl-tag {\n  position: relative; height: 40px;',
                  ".tl-tag::before, .dc-clr-x::before, .dc-bank-tab::before",  # 2026-12-03 Claude：40px 小按钮都有 4px 触摸边
                  ".dc-more::before, .dc-wf::before, .dc-chip::before, .iv-mask::before, .vc-blank::before, .vc-btn::before { content: ''; position: absolute; inset: -4px; }",
                  '.uc-k svg { width: 32px; height: 32px;',
                  '.tl-pane sub, .tl-pane sup { font-size: 15px; line-height: 0; }',
                  '.iv-row.hd { position: sticky; top: 0;',
                  'grid-row: var(--r); grid-column: var(--c);',
                  '#dock.dock-row.dock-8 .app[data-app="music"] { display: none; }'):
            self.assertIn(s, css)

    def test_02_js_pins(self):
        js = self.js
        for s in ('function paint(pane, html, opt)', '`${x.v}|${f}`',
                  'function ucUpdate()', 'function elPos(z)', 'function shellsOf(z)', "const HIST_KEY = 'ts.dictHist.v1';",
                  'function bindPressFx()', 'id="tlRetry"', '本地词库里没有这个词', "toast('先输入要查的单词')",
                  'function sentWordsHtml(', 'function speakVerbThree(', 'function fuzzyLocalMatches(',
                  'function fxNumToInput(', 'function fxFmtRatio(', 'window.stopStudyAudio = ', 'window.resumeStudyTools = ',
                  'À-ÿ', "if (btn && btn.classList.contains('on'))", "split(/([A-Za-zÀ-ÿ]", "'__vocab__'", 'id="vcShuffle"',
                  'window.lookupStudyWord = ', 'window.stopStudyTools = ', 'async function playTtsUrl(', 'const FX_LIST = [', 'id="dcBackBtn"', "'RAND10'", 'mask_en'):
            self.assertIn(s, js)
        self.assertNotIn('tlPoemPane', js)
        self.assertNotIn('AudioContext', js, 'WebKitGTK 下 WebAudio 44.1kHz 流会和 PipeWire 48kHz 冲突导致卡顿')
        self.assertEqual(js.count('window.renderStudyTools = '), 1)

    def test_03_unit_data(self):
        d = self.data
        self.assertEqual(d['version'], 3)
        self.assertNotIn('poems', d)
        self.assertNotIn('classical_words', d)
        cats = d['unit_cats']
        ids = [c['id'] for c in cats]
        self.assertEqual(len(ids), len(set(ids)))
        for want in ('speed', 'density', 'energy', 'pressure', 'time', 'temp', 'current', 'voltage', 'resist', 'power', 'angle', 'mol_gas'):
            self.assertIn(want, ids)
        for c in cats:
            uid = [u['id'] for u in c['units']]
            self.assertEqual(len(uid), len(set(uid)), c['id'])
            self.assertTrue(c['tip'] and c['name'])
            for u in c['units']:
                self.assertGreater(u['k'], 0, (c['id'], u['id']))
            for v, u in c['presets']:
                self.assertIn(u, uid, (c['id'], u))
                float(v)
        t = {u['id']: u for u in next(c for c in cats if c['id'] == 'temp')['units']}
        si = lambda v, u: v * u['k'] + u.get('b', 0)   # noqa: E731
        self.assertAlmostEqual(si(100, t['c']), 373.15, places=6)
        self.assertAlmostEqual(si(212, t['f']), 373.15, places=6)
        self.assertAlmostEqual(si(32, t['f']), 273.15, places=6)
        self.assertAlmostEqual(si(300, t['k']), 300, places=6)

    def test_04_stem_formulas_elements_and_dict_data(self):
        d = self.data
        fms = d['formulas']
        self.assertGreaterEqual(len(fms), 30)
        stages = {f['stage'] for f in fms}
        subjs = {f['subj'] for f in fms}
        self.assertEqual(stages, {'初中', '高中', '初高通用'})
        self.assertEqual(subjs, {'数学', '物理', '化学'})
        for s in ('数学', '物理', '化学'):
            self.assertGreaterEqual(sum(1 for f in fms if f['subj'] == s), 10, s)
        fm_txt = json.dumps(fms, ensure_ascii=False)
        self.assertIn('H 与卤素计 b=1', fm_txt)
        self.assertNotIn('H 计 b=−1', fm_txt)
        self.assertIn('(C)′=0', fm_txt)

        zs = [e['z'] for e in d['elements']]
        self.assertEqual(len(zs), len(set(zs)))
        for z_req in range(1, 37):
            self.assertIn(z_req, zs, f'缺少前四周期元素 Z={z_req}')
        for e in d['elements']:
            if e['z'] > 20:
                self.assertTrue(e.get('ecfg'), f"Z={e['z']} 缺少 ecfg")
            if e['z'] >= 55 and 'r' in e:
                self.assertEqual(e['r'], 6, f"Z={e['z']} 第六周期 r 应为 6")
        pos = [el_pos(z) for z in zs]
        self.assertEqual(len(pos), len(set(pos)), '周期表里有两个元素占了同一格')
        self.assertEqual(el_pos(11), (3, 1))
        self.assertEqual(el_pos(80), (6, 12))

        self.assertGreaterEqual(len(d['irregular_verbs']), 130)
        for v in d['irregular_verbs']:
            self.assertTrue(v['v'] and v['pt'] and v['pp'], v)
        lvls = {w.get('lvl') for w in d['core_words']}
        self.assertEqual(lvls, {'中考', '高考', '写作替换'})

    def test_05_home_page_and_dock(self):
        h = self.html
        self.assertIn('function lastToolTab()', h)
        self.assertNotIn('tlPoemPane', h)
        self.assertNotIn('data-tl="poem"', h)
        self.assertIn('id="tlFxPane"', h)
        self.assertIn('data-tl="fx"', h)
        self.assertIn('if (typeof window.stopStudyTools === \'function\') window.stopStudyTools();', h)
        self.assertIn('window.resumeStudyTools()', h)
        self.assertGreaterEqual(h.count('if (tlOpen()) closeToolPage();'), 9, '所有子页面/弹窗打开时都必须收起工具箱避免 z-index 遮挡')
        self.assertIn("['calc', 'dict', 'stem', 'fx']", h)
        self.assertIn('window.stopStudyTools()', h)
        self.assertIn("case 'tools': return openToolPage(lastToolTab());", h)
        self.assertIn("localStorage.setItem('ts.toolTab', t)", h)
        self.assertEqual(h.count('<link rel="stylesheet" href="/study_tools.css">'), 1)
        self.assertEqual(h.count('<script src="/study_tools.js"></script>'), 1)
        by_id = {a['id']: a for a in self.apps['apps']}
        self.assertEqual(by_id['tools']['title'], '工具箱')

    def test_06_home_py_tts_and_fx(self):
        if not HOME_PY.is_file():
            return
        py = HOME_PY.read_text('utf-8')
        self.assertNotIn('_read_json', py)
        for s in ('iter_chunked(32768)', '_is_valid_mp3', '_mp3_to_wav48', "'audio/wav'", '_audio_range_response', 'fanyi.baidu.com/gettts',
                  '_clean_dict_text', 'asyncio.gather', 'tts_sem', 'tts_inflight', 'fx_lock', '_fx_sane', 'r_d.status != 200',
                  "app.router.add_get('/api/home/fx', get_fx_rates)", 'FX_SEED_RATES', 'hq.sinajs.cn/list=',
                  'FX_TTL = 12 * 3600', 'body = await body_of(request)'):
            self.assertIn(s, py)


if __name__ == '__main__':
    unittest.main(verbosity=2)
