#!/opt/thinksmart-addons/venv/bin/python
"""Claude 2026-12-03 r23：竖屏天气页底部两张卡片放得下（用户反馈「竖屏时天气页面显示好像有问题」）。

只读页面文件，不碰任何在跑的服务。竖屏时天气页底部那一行只有约 262px 高：
1. 右边「日出日落 + 月相」两行原来被压成 40px 高，第二行掉出框、压到下面的指数格上
   → 这个框不再被压（flex: none），行高写死 22px，指数格 48px（仍 ≥ 44 好点）。
2. 左边污染物小格 66px 放不下名称、数值、单位三行 → 三行行高写死（18 + 24 + 18）。
设备字体 Noto Sans CJK 比 Mac 上的字高，所以行高都写死，不跟着字体变。
HOME_HTML 可以指向待装的副本。"""
import os
import pathlib
import re
import sys
import unittest

sys.dont_write_bytecode = True
HOME_HTML = pathlib.Path(os.environ.get('HOME_HTML', '/usr/local/share/thinksmart-home/index.html'))
MARK = '2026-12-03 Claude r23：竖屏天气页底部两张卡片放得下'


class WxPortraitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = HOME_HTML.read_text('utf-8')
        i = cls.h.index(MARK)
        cls.block = cls.h[i:cls.h.index('</style>', i)]

    def rule(self, sel):
        m = re.search(r'^\s*' + re.escape(sel) + r' \{([^}]*)\}', self.block, re.M)
        self.assertIsNotNone(m, sel)
        return m.group(1)

    def test_01_portrait_only(self):
        self.assertIn('@media (orientation: portrait) {', self.block)
        self.assertNotIn('landscape', self.block)
        # 竖屏网格的行高不动（别的测试也钉着）
        self.assertIn('.wp-grid { grid-template-rows: 240px 226px 354px minmax(250px, 1fr); }', self.h)

    def test_02_astro_box_keeps_both_lines(self):
        a = self.rule('.wp-astro')
        self.assertIn('flex: none', a)            # 卡片放不下时不再把这个框压扁
        self.assertIn('min-height: 0', a)
        self.assertIn('line-height: 22px', a)
        pad = int(re.search(r'padding: (\d+)px', a).group(1))
        gap = int(re.search(r'gap: (\d+)px', self.rule('.wp-life')).group(1))
        idx = int(re.search(r'height: (\d+)px', self.rule('.wp-idx')).group(1))
        self.assertGreaterEqual(idx, 44)          # 指数格还是好点
        # 两行 22px + 上下内边距 + 间距 + 三排指数格（格间 8px），放得进 262px 高、上下内边距 16px 的卡片
        self.assertLessEqual(2 * 22 + 2 * pad + gap + 3 * idx + 2 * 8, 262 - 2 * 16)

    def test_03_pollutant_tiles_fit(self):
        self.assertIn('.wp-pol span, .wp-pol small { line-height: 18px; }', self.block)
        self.assertIn('.wp-pol b { line-height: 24px; }', self.block)
        gap = int(re.search(r'gap: (\d+)px', self.rule('.wp-pol')).group(1))
        self.assertIn('  .wp-pol { height: 66px; }', self.h)                  # 竖屏小格高度不变
        self.assertLessEqual(18 + 24 + 18 + 2 * gap, 66)
        self.assertIn('.wp-pol small { font-size: 15px; }', self.h)           # 字号不变（11-29 定的 15px）

    def test_04_sizes_rule(self):
        self.assertEqual(re.findall(r'\d+\.\d+px', self.block), [])
        self.assertNotIn('font-size', self.block)
        self.assertNotIn('font-weight', self.block)


if __name__ == '__main__':
    unittest.main()
