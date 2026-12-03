#!/opt/thinksmart-addons/venv/bin/python
"""Claude 2026-12-03：科学计算器与悬浮计算器回归复查。只读页面文件，不碰任何在跑的服务。
主页「科学计算」和 AI 讲题悬浮计算器共用同一份 tsSciCalcCore()（两个 index.html 各放一份）：
1. 两份核心必须一字不差（改一处要两处一起改）。
2. 计算器样式：字不小于 15px，粗细只用 400/700，不用小数像素；显示屏上的按钮 40px（竖版 44px），讲题的 × 44px。
3. 清空记录要点两次；转屏后结果重新缩字；每个键自己计时松开（不会一直亮着）；专注页「计算器」那一行厨房倒计时不显示。
HOME_HTML / TUTOR_HTML（或 TUTOR_SHARE）可以指向待装的副本。"""
import os
import pathlib
import re
import unittest

E = os.environ.get
HOME_HTML = pathlib.Path(E('HOME_HTML', '/usr/local/share/thinksmart-home/index.html'))
TUTOR_HTML = pathlib.Path(E('TUTOR_HTML', str(pathlib.Path(E('TUTOR_SHARE', '/usr/local/share/thinksmart-tutor')) / 'index.html')))


def core(src, indent):
    head = indent + 'function tsSciCalcCore() {\n'
    i = src.index(head)
    j = src.index('\n' + indent + '}\n', i)
    body = src[i:j + len(indent) + 2]
    return '\n'.join(ln[len(indent):] if ln.startswith(indent) else ln for ln in body.split('\n'))


def block(src, start, end):
    i = src.index(start)
    return src[i:src.index(end, i)]


class CalculatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = HOME_HTML.read_text('utf-8')
        cls.tutor = TUTOR_HTML.read_text('utf-8')

    def test_01_same_core_in_both_pages(self):
        a, b = core(self.home, ''), core(self.tutor, '  ')
        self.assertGreater(len(a), 8000)
        self.assertEqual(a, b, '主页和讲题的 tsSciCalcCore 不一样了：改一处要两处一起改')
        self.assertEqual(self.home.count('function tsSciCalcCore()'), 1)
        self.assertEqual(self.tutor.count('function tsSciCalcCore()'), 1)
        self.assertIn('const SC = tsSciCalcCore();', self.home)
        self.assertIn('const TSC = tsSciCalcCore();', self.tutor)
        for s in ("if (k === '=')", 'repeatTail', 'toggleSign', 'insertValue', "'一个数最多 15 位'", "'sin⁻¹('"):
            self.assertIn(s, a)

    def test_02_css_rules(self):
        blocks = [
            block(self.home, '/* ----- 科学计算 (Theme-Aware', '.sp-left {'),
            block(self.home, '  /* iPhone iOS 18 竖版计算器', '  .tp-run {'),
            block(self.tutor, '/* ---------- AI 讲题悬浮科学计算器', '/* ---------- 设置面板'),
        ]
        for css in blocks:
            sizes = [int(x) for x in re.findall(r'font-size:\s*(\d+)px', css)]
            self.assertTrue(sizes and min(sizes) >= 15, sizes)
            self.assertEqual(re.findall(r'\d+\.\d+px', css), [])
            self.assertLessEqual(set(re.findall(r'font-weight:\s*(\d+)', css)), {'400', '700'})
        self.assertIn('.calc-chip { position: relative; height: 40px;', blocks[0])
        self.assertIn('.calc-chip { height: 44px;', blocks[1])
        self.assertIn('.tcalc-x { width: 44px; height: 44px;', blocks[2])

    def test_03_usage(self):
        h, t = self.home, self.tutor
        self.assertIn("'再点一下清空'", h)
        self.assertIn("setDisp($('trRowCalc'), fx || tx.isSw ? '' : 'none');", h)
        self.assertIn('<span>计算器</span>', h)
        self.assertIn('function fitCalcRes(', h)
        self.assertIn("addEventListener('resize', () => {\n  if (!calcDom) return;", h)
        self.assertIn('el._ckT = setTimeout', h)
        self.assertIn('new MutationObserver(() => {', t)
        self.assertIn('id="tcSym" type="button"', t)
        self.assertNotIn('🧮', t)


if __name__ == '__main__':
    unittest.main(verbosity=2)
