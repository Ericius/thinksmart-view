#!/opt/thinksmart-addons/venv/bin/python
"""Claude 2026-12-06 r26：全机深度检查里找到的天气详情问题。

冬天露点是两位负数、云量 100% 时，天气详情横屏「露点 / 云量」一格显示「-11°/10…」，后面被省略号截掉
（设备 WebKit 里量出来：文字 91px，格子 87px）。现在超过 8 个字的统计数值加 wp-fit，横屏缩到 16px；
竖屏格子够宽，不变。

天气详情顶上的预警按钮：北京「北京市气象台2026年12月6日09时00分发布暴雪蓝色预警信号」原来只露出
「⚠ 北京市气象台2026年12月6日09时00分发布…」，看不到是什么预警；同时有几条时显示的是第一条，不是最严重的。
现在按红 > 橙 > 黄 > 蓝排，按钮去掉发布时间，还太长就写「暴雪蓝色预警」；点开的弹窗仍是完整标题。

竖屏逐时预报：温度曲线（top 70px）压在「降水 49%」/「阴」那一行上（设备里量的：那一行到 86px，数字从 70px 起）。
竖屏时间行高 20px、列内不留空隙，曲线从 76px 开始。只读页面文件。HOME_HTML 可以指向待装的副本。"""
import os
import pathlib
import re
import sys
import unittest

sys.dont_write_bytecode = True
HOME_HTML = pathlib.Path(os.environ.get('HOME_HTML', '/usr/local/share/thinksmart-home/index.html'))
MARK = '2026-12-06 Claude r26'


class WeatherStatFit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = HOME_HTML.read_text(encoding='utf-8')

    def test_01_long_values_get_the_fit_class(self):
        self.assertIn(MARK, self.h)
        line = next((ln for ln in self.h.splitlines() if "$('wpStats').innerHTML" in ln), '')
        self.assertIn("String(v).length > 8 ? ' class=\"wp-fit\"' : ''", line)
        self.assertIn('${esc(v)}</b>', line)
        # 露点/云量仍是紧凑写法（11-29 定的「-11°/100%」，中间没有空格）
        self.assertIn("n.dew + '°' : '--'}/${", self.h)

    def test_02_landscape_only_and_not_below_15px(self):
        m = re.search(r'<style id="claude-r26">(.*?)</style>', self.h, re.S)
        self.assertIsNotNone(m)
        css = m.group(1)
        rule = re.search(r'@media \(orientation: landscape\) \{ \.wp-st b\.wp-fit \{ font-size: (\d+)px; \} \}', css)
        self.assertIsNotNone(rule)
        self.assertGreaterEqual(int(rule.group(1)), 15)
        self.assertLess(int(rule.group(1)), 18)     # 比普通统计数值（18px）小
        self.assertEqual(css.count('wp-fit'), 1)    # 只在横屏规则里；竖屏格子够宽，不缩

    def test_03_eight_char_threshold_matches_the_measured_case(self):
        # 「-11°/100%」9 个字 → 缩小；「-1°/100%」「11°/100%」「1013 hPa」8 个字都放得下，不缩
        fits = lambda v: len(v) > 8  # noqa: E731
        self.assertTrue(fits('-11°/100%'))
        for v in ('-1°/100%', '11°/100%', '-11°/99%', '1013 hPa', '893 hPa', '1 · 最弱', '0.0 mm'):
            self.assertFalse(fits(v), v)



def _alert_block(h):
    i = h.index('const alLifted = a =>')
    return h[i:h.index("const alBtn = $('wpAlertBtn');", i)]


def _short(h, title, typ='', color=''):
    """Apply the page's own regexes (pulled out of the page source) the way alShort does."""
    blk = _alert_block(h)
    m = re.search(r"String\(\(a && a\.title\) \|\| ''\)\.replace\(/(.+?)/g, ''\)\.replace\(/(.+?)/, '(.+?)'\)\.trim\(\)", blk)
    t = re.sub(m.group(1), '', title)
    t = re.sub(m.group(2), m.group(3), t, count=1).strip()
    limit = int(re.search(r'\(!t \|\| t\.length > (\d+)\)', blk).group(1))
    cn = dict(re.findall(r"(\w+): '(.色)'", re.search(r'const AL_CN = \{(.*?)\};', blk).group(1)))
    if (not t or len(t) > limit) and typ and color in cn:
        t = ('解除' if '解除' in title else '') + typ + cn[color] + '预警'
    return t or '气象预警'


class WeatherAlertButton(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = HOME_HTML.read_text(encoding='utf-8')
        cls.blk = _alert_block(cls.h)

    def test_04_most_severe_first_lifted_last(self):
        self.assertIn(MARK, self.blk)
        rank = dict((k, int(v)) for k, v in re.findall(r'(\w+): (\d)', re.search(r'const AL_RANK = \{(.*?)\};', self.blk).group(1)))
        self.assertGreater(rank['red'], rank['orange'])
        self.assertGreater(rank['orange'], rank['yellow'])
        self.assertGreater(rank['yellow'], rank['blue'])
        self.assertIn('(x[1] - y[1])', self.blk)            # 同级保持原来顺序
        self.assertIn('const alerts = alActive.concat(alertsRaw.filter(alLifted));', self.blk)

    def test_05_button_short_text_modal_full_title(self):
        line = next(ln for ln in self.h.splitlines() if 'setText(alBtn,' in ln)
        self.assertIn('alShort(a0)', line)
        self.assertNotIn('a0.title', line)
        modal = next(ln for ln in self.h.splitlines() if 'alBtn.onclick = () => openModal(' in ln)
        self.assertIn("<b>${esc(a.title || '')}</b>", modal)   # 弹窗里是完整标题

    def test_06_real_titles_on_the_button(self):
        cases = [
            ('北京市气象台2026年12月6日09时00分发布暴雪蓝色预警信号', '暴雪', 'blue', '北京市气象台发布暴雪蓝色预警'),
            ('新城区气象台发布暴雪黄色预警', '暴雪', 'yellow', '新城区气象台发布暴雪黄色预警'),
            ('内蒙古自治区气象台解除道路结冰黄色预警', '道路结冰', 'yellow', '解除道路结冰黄色预警'),
            ('新疆维吾尔自治区巴音郭楞蒙古自治州气象台发布大风橙色预警信号', '大风', 'orange', '大风橙色预警'),
            ('某县气象台12月6日发布大雾红色预警信号', '大雾', 'red', '某县气象台发布大雾红色预警'),
            ('大风蓝色预警', '大风', 'blue', '大风蓝色预警'),
            ('', '', 'blue', '气象预警'),
        ]
        for title, typ, color, want in cases:
            got = _short(self.h, title, typ, color)
            self.assertEqual(got, want, title)
            self.assertLessEqual(len(got), 16, title)



class PortraitHourlyCurve(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = HOME_HTML.read_text(encoding='utf-8')
        cls.css = re.search(r'<style id="claude-r26">(.*?)</style>', cls.h, re.S).group(1)

    def test_07_portrait_curve_below_the_rain_line(self):
        m = re.search(r'@media \(orientation: portrait\) \{ \.wp-hhm \{ line-height: (\d+)px; \} \.wp-htop \{ gap: (\d+); \} \.wp-hsvg \{ top: (\d+)px; \} \}', self.css)
        self.assertIsNotNone(m)
        lh, gap, top = (int(x) for x in m.groups())
        # 列顶 2px + 时间行 + 图标 36px + 降水/天气那行 18px（每两项之间 gap）= 曲线上的数字最高能到的位置
        rain_bottom = 2 + lh + gap + 36 + gap + 18
        self.assertGreaterEqual(top, rain_bottom)
        # 圆点最低到 top+55，风向两行在 168px 高的轨道底部（2px 内边距 + 34px）
        self.assertLessEqual(top + 55, 168 - 2 - 34 + 1)
        self.assertGreaterEqual(lh, 20)                     # 16px 的时间字不挤
        # 原来的竖屏规则还在，r26 的规则写在它后面（同优先级，后写的生效）
        self.assertIn('.wp-hsvg { top: 70px; }', self.h)
        self.assertGreater(self.h.index('<style id="claude-r26">'), self.h.index('.wp-hsvg { top: 70px; }'))
        self.assertIn('.wp-htrack { height: 168px; }', self.h)
        self.assertIn('.wp-hcol svg { width: 36px; height: 36px; display: block; }', self.h)
        self.assertIn('.wp-hpop { height: 18px; line-height: 18px; }', self.h)


if __name__ == '__main__':
    unittest.main(verbosity=2)
