#!/opt/thinksmart-addons/venv/bin/python
"""Claude 2026-12-04 r24：全系统页面检查后的几处修正（用户：「深度帮我把所有主页面子页面，胶囊页面等等全部检查一遍…」）。

只读页面文件，不碰任何在跑的服务。
1. 设备字体 Noto Sans CJK 把间隔号「·」排成一个汉字宽，「A · B」比设计稿宽一倍，好几处说明被截断
   → 五个屏幕页面都只给 U+00B7 这一个字符换成 Noto Sans 的窄点（@font-face + unicode-range）。
2. 服务器卡片标题行让出 7px，六个字的名字不再被省略。
3. 横版服务器详情：联通延时统计分两行（均值 · 范围 / 丢包）；竖版集群总览：实时负载、续费账单各分两行。
   文字内容和原来一字不差（textContent 还是「CPU 0% · 内存 40%」这样）。
4. 小智页打字框的提示语（12-04 起屏幕键盘能打拼音出汉字，提示改成「中文、英文都行」）。
5. 「闹钟 / 留言板」页签和其他页面顶部页签一样大（横 24px，竖 22px）。
R24_ROOT 可以指向一份按仓库目录摆放的待装副本（home/web/index.html 等）。"""
import os
import pathlib
import re
import sys
import unittest

try:
    from .test_music_page import music_page
except ImportError:      # run as a single file
    from test_music_page import music_page


sys.dont_write_bytecode = True
ROOT = os.environ.get('R24_ROOT')
LIVE = {
    'home': '/usr/local/share/thinksmart-home/index.html',
    'monitor': '/usr/local/share/thinksmart-monitor/index.html',
    'music': '/usr/local/share/thinksmart-qqmusic/index.html',
    'tutor': '/usr/local/share/thinksmart-tutor/index.html',
    'css': '/opt/thinksmart/client/1.0.0-self/web/v2/app.css',
    'idx': '/opt/thinksmart/client/1.0.0-self/web/v2/index.html',
}
REPO = {
    'home': 'home/web/index.html', 'monitor': 'monitor/web/index.html', 'music': 'qqmusic/web/index.html',
    'tutor': 'tutor/web/index.html', 'css': 'xiaozhi-client/web/v2/app.css', 'idx': 'xiaozhi-client/web/v2/index.html',
}
MARK = '2026-12-04 Claude r24'
FACE = '@font-face { font-family: "TS Dot"; src: local("Noto Sans"), local("NotoSans-Regular"); unicode-range: U+00B7; }'


def read(key):
    p = pathlib.Path(ROOT) / REPO[key] if ROOT else pathlib.Path(LIVE[key])
    return music_page(p) if key == 'music' else p.read_text('utf-8')


def block(s):
    """r24 的样式：html 页面是 <style id="claude-r24"> 整块，app.css 是标记之后到文件尾。"""
    i = s.find('<style id="claude-r24">')
    if i >= 0:
        return s[i:s.index('</style>', i)]
    return s[s.index(MARK):]


class R24Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = {k: read(k) for k in REPO}

    def test_01_narrow_dot_on_every_screen_page(self):
        for key, first in (('home', '"Noto Sans CJK SC"'), ('monitor', '"Noto Sans CJK SC"'), ('music', '"Noto Sans CJK SC"'),
                           ('tutor', '"Noto Sans CJK SC"'), ('css', '"Noto Sans CJK SC"')):
            b = block(self.src[key])
            self.assertIn(FACE, b, key)
            # 只换「·」一个字符，不碰别的字
            self.assertEqual(re.findall(r'unicode-range:\s*([^;]+);', b), ['U+00B7'], key)
            m = re.search(r'^(?:html, )?body \{ font-family: "TS Dot", ([^;]+); \}', b, re.M)
            self.assertIsNotNone(m, key)
            self.assertTrue(m.group(1).startswith(first), key)
            self.assertTrue(m.group(1).rstrip().endswith('sans-serif'), key)
        # 规则在原来的字体声明之后（同样的选择器，后写的生效）
        for key in ('home', 'monitor', 'music', 'tutor'):
            s = self.src[key]
            self.assertLess(s.rfind('font-family: "Noto Sans CJK SC"') if 'font-family: "Noto Sans CJK SC"' in s else s.rfind('font-family:"Noto Sans CJK SC"'),
                            s.index('<style id="claude-r24">'), key)

    def test_02_server_card_head(self):
        b = block(self.src['monitor'])
        self.assertIn('.head { gap: 4px; }', b)
        self.assertIn('.lamp { padding: 0 8px; gap: 4px; }', b)

    def test_03_detail_stats_two_lines_in_landscape(self):
        s, b = self.src['monitor'], block(self.src['monitor'])
        self.assertIn("function setTwoPart(el,a,b,ca,cb){", s)
        self.assertIn("const full=b?a+' · '+b:a", s)          # 文字内容不变
        self.assertIn("setTwoPart(stTxt,`均 ${Math.round(avg)}ms · ${Math.round(mn)}~${Math.round(mx)}ms`,`丢包 ${Number(loss).toFixed(1)}%`", s)
        self.assertIn("else text(stTxt,'暂无有效探测样本');", s)
        land = b[b.index('@media (orientation: landscape) {'):]
        land = land[:land.index('\n}\n')]
        self.assertIn('#dmUniStats > .us-a, #dmUniStats > .us-b { display: block;', land)
        self.assertIn('#dmUniStats > .us-sep { display: none; }', land)

    def test_04_fleet_two_lines_in_portrait(self):
        s, b = self.src['monitor'], block(self.src['monitor'])
        self.assertIn("setTwoPart(r.querySelector('.fl-ld'),`CPU ${cpuP}`,`内存 ${memP}${loadExtra}`);", s)
        self.assertIn("setTwoPart(r.querySelector('.fl-pr'),prA,prB);", s)
        self.assertIn("prB=(s.price&&s.auto_renewal)?'自动':''", s)
        self.assertNotIn("text(r.querySelector('.fl-ld')", s)
        port = b[b.index('@media (orientation: portrait) {'):]
        self.assertIn('.fl-ld > span, .fl-pr > span { display: block;', port)
        self.assertIn('.fl-ld > .fl-sep, .fl-pr > .fl-sep { display: none; }', port)
        self.assertNotIn('landscape', port)

    def test_05_chat_placeholder(self):
        idx = self.src['idx']
        m = re.search(r'<input id="chatInp"[^>]*placeholder="([^"]+)"', idx)
        self.assertIsNotNone(m)
        self.assertIn('中文', m.group(1))
        self.assertIn('英文', m.group(1))
        self.assertNotIn('拼音', m.group(1))   # 12-04 起屏幕键盘有中文，不再叫人打拼音

    def test_06_header_tabs_same_size(self):
        b = block(self.src['home'])
        self.assertIn('.mp-tab { font-size: 24px; line-height: 30px; }', b)
        self.assertIn('.mp-tab { font-size: 22px;', b)
        h = self.src['home']
        self.assertIn('.tp-md { height: 48px; padding: 0 28px; border-radius: 14px; font-size: 24px;', h)   # 对照的页签
        self.assertIn('.tp-md { padding: 0 22px; font-size: 22px; }', h)

    def test_07_sizes_rule(self):
        for key in REPO:
            if key == 'idx':
                continue
            b = block(self.src[key])
            self.assertEqual(re.findall(r'\d+\.\d+px', b), [], key)
            for v in re.findall(r'font-size:\s*(\d+)px', b):
                self.assertGreaterEqual(int(v), 15, key)
            for v in re.findall(r'font-weight:\s*(\d+)', b):
                self.assertIn(v, ('400', '700'), key)


if __name__ == '__main__':
    unittest.main()
