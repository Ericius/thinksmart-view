#!/opt/thinksmart-addons/venv/bin/python
"""学习工具箱的字号、按钮和布局统一校验（科学计算 / 英语词典 / 汇率换算）。
只读页面文件，不碰任何在跑的服务；数据和功能的检查在 test_toolbox_claude_20261203.py 里。
1. 字号只用 7 档 15/16/18/20/24/28/40（世界时钟的时间和气温另有一组大字号），粗细只用 400/700，不用小数像素；文件开头写着这张表。
2. 按钮高度 3 档：40（加 4px 看不见的触摸边）/ 44 / 50。
3. 布局：单词下面一行放发音和加入生词；竖屏动词表两行；竖屏子标签铺满；竖屏查词上下两张卡片固定比例（点标签不再误点）；
   竖屏汇率键盘加高。
4. 每个工具第二行都是同样的子标签；几选一的一组连成一段；候选词排成整齐的列；
   竖屏顶栏 3 个标签平分宽度；汇率金额写满小数位、互换键写字；
   查词时拼写完全一样的词排第一（打字时详情区显示的就是它）。
HOME_HTML（或 HOME_SHARE）可以指向待装的副本。"""
import json
import os
import pathlib
import re
import unittest

E = os.environ.get
HOME_HTML = pathlib.Path(E('HOME_HTML', '/usr/local/share/thinksmart-home/index.html'))
SHARE = pathlib.Path(E('HOME_SHARE', str(HOME_HTML.parent)))
SCALE = {15, 16, 18, 20, 24, 28, 40}
WC_BIG = {56, 72, 80, 96, 120, 160, 200, 240}      # 2026-12-11 Claude：世界时钟重做，时间数字和气温另用一组大字号，别处不许用


class ToolboxUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HOME_HTML.read_text('utf-8')
        cls.css = (SHARE / 'study_tools.css').read_text('utf-8')
        cls.js = (SHARE / 'study_tools.js').read_text('utf-8')
        cls.data = json.loads((SHARE / 'study_data.json').read_text('utf-8'))
        cls.tool_css = re.sub(r'/\*.*?\*/', '', cls.css.split('/* ===== 2.', 1)[1], flags=re.S)

    def rule(self, sel):
        """第一条以 sel 开头的规则里的声明"""
        m = re.search(r'(?m)^\s*' + re.escape(sel) + r'\s*\{([^}]*)\}', self.tool_css)
        self.assertIsNotNone(m, sel)
        return m.group(1)

    def test_01_type_scale(self):
        css = self.tool_css
        sizes = [int(x) for x in re.findall(r'font-size:\s*(\d+)px', css)]
        self.assertGreater(len(sizes), 35)
        for sel, body in re.findall(r'([^{}]+)\{([^{}]*)\}', css):
            for px in map(int, re.findall(r'font-size:\s*(\d+)px', body)):
                big = all(re.search(r'\.wc-(hm|wx-t)$', one.strip()) for one in sel.split(','))
                self.assertIn(px, SCALE | WC_BIG if big else SCALE, f'工具箱字号只用 {sorted(SCALE)}：{sel.strip()[:80]}')
        self.assertEqual(re.findall(r'font-size:(?!\s*\d+px)[^;}]*', css), [], '字号只用整数 px')
        self.assertEqual(re.findall(r'\d+\.\d+px', self.css), [], '不用小数像素')
        self.assertLessEqual(set(re.findall(r'font-weight:\s*(\d+)', self.css)), {'400', '700'})
        self.assertNotIn('font:', self.css)
        self.assertIn('字号 7 档：15', self.css, '文件开头写着字号表，改样式的人照着用')

    def test_02_buttons(self):
        for sel in ('.tl-tag', '.dc-bank-tab', '.dc-bank-clr', '.dc-back-btn', '.dc-tts-btn, .dc-star-btn', '.dc-more', '.iv-mask', '.vc-btn'):
            r = self.rule(sel)
            self.assertRegex(r, r'(?<!-)height: 40px', sel)
            self.assertIn('position: relative', r, sel)
        for sel in ('.dc-wf', '.dc-chip', '.vc-blank'):
            self.assertIn('min-height: 40px', self.rule(sel), sel)
        pad = re.search(r'([^{}]*)\{ content: \'\'; position: absolute; inset: -4px; \}', self.tool_css)
        self.assertIsNotNone(pad)
        for sel in ('.tl-tag', '.dc-clr-x', '.dc-bank-tab', '.dc-bank-clr', '.dc-back-btn', '.dc-tts-btn', '.dc-star-btn',
                    '.dc-more', '.dc-wf', '.dc-chip', '.iv-mask', '.vc-blank', '.vc-btn',
                    '.ipa-wbtn', '.sc-brush', '.sc-step-b'):
            self.assertIn(sel + '::before', pad.group(1), f'{sel} 少了 4px 触摸边')
        for sel in ('.tl-subpill', '.dc-sug'):
            self.assertRegex(self.rule(sel), r'(?<!-)height: 44px', sel)
        for sel in ('.iv-spk', '.dc-sent-spk'):
            r = self.rule(sel)
            self.assertIn('width: 44px; height: 44px', r, sel)
        self.assertIn('min-height: 44px', self.rule('.iv-v'))
        for sel in ('.dc-inp-box', '.dc-go-btn', '.dc-k', '.tl-retry'):
            self.assertRegex(self.rule(sel), r'(?<!-)height: 50px', sel)
        self.assertIn('width: 40px; height: 40px', self.rule('.dc-clr-x'))

    def test_03_layout_pins(self):
        css = self.css
        for s in ('.tl-hrow { display: flex; align-items: center; flex-wrap: wrap;',
                  '.dc-hw-acts { flex: 1 0 100%;',
                  '.dc-kb-card { grid-column: 1 / -1; grid-row: 2; padding: 10px 14px; }',
                  '.dc-split { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1.15fr) minmax(0, 0.7fr) auto; }',
                  '#dcSubBar { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }',
                  '#scSubBar { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); }',
                  '.iv-row.hd > span:nth-child(4) { display: none; }',
                  '.iv-row > .iv-zh { grid-column: 1 / 4; grid-row: 2; }',
                  '.iv-row > .iv-spk { grid-column: 4; grid-row: 1 / 3; }',
                  '.uc-pad { height: 336px; flex: none; }',
                  '.uc-k svg { width: 32px; height: 32px;',
                  '.tl-pane sub, .tl-pane sup { font-size: 15px; line-height: 0; }',
                  '.iv-row.hd { position: sticky; top: 0;',
                  'font-size: 24px; font-weight: 700; color: var(--t1);',
                  '.sc-card-fit { flex: 0 1 auto; max-height: 100%; }'):
            self.assertIn(s, css)
        port = css[css.index('/* ===== 5.'):]
        for s in ('.dc-split {', '#dcSubBar {', '.iv-row > .iv-zh', '.uc-pad { height: 336px'):
            self.assertIn(s, port, f'{s} 只在竖屏里')

    def test_04_js_pins(self):
        js = self.js
        for s in ('function paint(pane, html, opt)', 'data-sk="iv"', '`${x.v}|${f}`',
                  "const HIST_KEY = 'ts.dictHist.v1';", 'function bindPressFx()', 'id="tlRetry"',
                  '本地词库里没有这个词', "toast('先输入要查的单词')", '<span>连读</span>', 'aria-label="三态连读"',
                  '<div class="dc-hw-acts">${ttsBtns}', 'id="dcStarBtn"'):
            self.assertIn(s, js)
        self.assertNotIn('<span>三态连读</span>', js, '表头最后一列只有 48px，四个字会折成两行')
        self.assertEqual(js.count('window.renderStudyTools = '), 1)
        self.assertEqual(js.count('window.lookupStudyWord = '), 1)

    def test_05_round3_layout(self):
        css, js = self.css, self.js
        port = css[css.index('/* ===== 5.'):]
        self.assertRegex(self.rule('.tl-seg-b'), r'(?<!-)height: 40px')
        self.assertIn(".tl-seg-b::before { content: ''; position: absolute; inset: -4px 0; }", css)
        self.assertIn('<span class="tl-seg" role="group" aria-label="背诵方式">', js)
        self.assertNotIn('class="tl-tag${stTool.vcMode', js)
        self.assertIn("class=\"tl-subpill${stTool.fxGrp === id ? ' fx-on' : ''}\" data-fxg=", js)
        self.assertIn('.tl-subpill.fx-on {', css)
        right = js[js.index('<section class="tl-card fx-right">'):]
        self.assertLess(right.index('id="fxStatTxt"'), right.index('id="fxTipTxt"'))
        self.assertLess(right.index('id="fxRefreshBtn"'), right.index('id="fxGrid"'))
        self.assertIn('#fxTopBar { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); }', port)
        self.assertIn("(k === 'SWAP' ? '⇄ 互换' : k)", js)
        self.assertIn('if (v < 1) s = s.replace(', js, '1 以上的金额按币种小数位写满')
        self.assertIn('.dc-sugs { display: grid; grid-template-columns: minmax(0, 1fr);', css)
        self.assertIn('.dc-sugs { grid-template-columns: repeat(2, minmax(0, 1fr)); }', port)
        self.assertNotIn('max-width: 196px', css)
        self.assertIn('margin: 0 -2px', self.rule('.dc-sw'))
        self.assertIn('.tl-tabs .tp-md { flex: none; padding: 0 14px; }', port)
        self.assertIn('overflow-x: auto; overflow-y: hidden; scrollbar-width: none;', css)
        self.assertNotRegex(port, r'\.tl-tabs \.tp-md \{[^}]*font-size')

    def test_06_dict_exact_first(self):
        js = self.js
        fn = js[js.index('function offlineMatches(q)'):js.index('function mergeLocal(entry)')]
        self.assertIn("const rank = (wl, forms) => (wl === ql ? 0 : forms.includes(ql) ? 1 : wl.startsWith(ql) ? 2 : forms.some(p => p.startsWith(ql)) ? 3 : 4);", fn)
        self.assertIn('return out.sort((a, b) => a.r - b.r).slice(0, 12);', fn)
        sugs = js[js.index('function renderDictSugs()'):js.index('function sentWordsHtml(')]
        self.assertIn('if (ex > 0) merged.unshift(merged.splice(ex, 1)[0]);', sugs)
        self.assertLess(sugs.index('merged.unshift('), sugs.index('merged.slice(0, 12)'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
