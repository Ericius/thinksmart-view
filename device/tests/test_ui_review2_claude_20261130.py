#!/opt/thinksmart-addons/venv/bin/python
"""Claude 2026-11-30：第二轮全部页面和子页面美观优化。只读页面文件，不碰任何在跑的服务。
1. 主页：音乐卡当前歌词一行放不下时缩小字号（最小 18px）而不是省略号截断；日历农历 14px；天气竖版「首要」放得下；
   竖版新建倒数日的「家人 / 事项」词卡换行，不再切掉最后一个。
2. 音乐：歌词折行均衡；电台卡心形按钮有 44px 点按区。服务器：集群总览弹窗小字 15px，「历史 N 条」好按。
3. AI 讲题：题目标题折行均衡。手机拍题页：「家里大屏现在」里长按钮占满一行（原来半格放不下、图标跑到底色外），
   按钮和标题里的表情换成页面自己的线条图标。
HOME_HTML / QQ_HTML / MON_HTML / TUTOR_HTML / TUTOR_MOBILE 可以指向待装的副本。"""
import os
import pathlib
import re
import unittest

E = os.environ.get
HOME_HTML = pathlib.Path(E('HOME_HTML', '/usr/local/share/thinksmart-home/index.html'))
QQ_HTML = pathlib.Path(E('QQ_HTML', '/usr/local/share/thinksmart-qqmusic/index.html'))
MON_HTML = pathlib.Path(E('MON_HTML', '/usr/local/share/thinksmart-monitor/index.html'))
TUTOR_HTML = pathlib.Path(E('TUTOR_HTML', '/usr/local/share/thinksmart-tutor/index.html'))
TUTOR_MOBILE = pathlib.Path(E('TUTOR_MOBILE', '/usr/local/share/thinksmart-tutor/mobile.html'))
EMOJI = re.compile('[\U0001F300-\U0001FAFF⌨]')


class HomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = HOME_HTML.read_text('utf-8')

    def test_lyric_fits_instead_of_ellipsis(self):
        self.assertIn('function fitLyric(el) {', self.h)
        self.assertIn("el.style.fontSize = Math.max(18, Math.floor(base * el.clientWidth / el.scrollWidth)) + 'px';", self.h)
        self.assertIn("el.textContent = line;\n    fitLyric(el);", self.h)
        self.assertIn('id="mLyric2"', self.h)

    def test_calendar_weather_and_editor(self):
        self.assertIn('.cd small { font-size: 14px; line-height: 16px;', self.h)
        # 2026-12-08 Claude：竖屏判断改成共用的 orientPortraitMql，断言跟着改
        self.assertIn("const orientPortraitMql = matchMedia('(orientation: portrait)');", self.h)
        self.assertIn("orientPortraitMql.matches ? '首要' : '首要污染物'", self.h)
        i = self.h.index('竖版新建倒数日里「家人 / 事项」词卡换行显示')
        css = self.h[i:self.h.index('</style>', i)]
        self.assertIn('.cde-qline { height: auto; flex-wrap: wrap; overflow: visible;', css)
        self.assertIn('.cde-qline > span { position: absolute; left: 0; top: 9px; }', css)


class MusicServerTutorTests(unittest.TestCase):
    def test_music(self):
        q = QQ_HTML.read_text('utf-8')
        css = q[q.index('2026-11-30 Claude'):]
        css = css[:css.index('</style>')]
        for s in ('.lrc-line { text-wrap: balance; }', '.rc-fav::before { content: ""; position: absolute; inset: -6px; }'):
            self.assertIn(s, css)

    def test_server_fleet_popup(self):
        m = MON_HTML.read_text('utf-8')
        css = m[m.index('2026-11-30 Claude'):]
        css = css[:css.index('</style>')]
        self.assertIn('.fl-row.hd, .fl-link, .fl-kpi small, .fl-events, .fl-ev-pill, .fl-ev-more { font-size: 15px; }', css)
        self.assertIn('.fl-ev-more::before { content: ""; position: absolute; inset: -6px -4px; }', css)
        self.assertGreaterEqual(min(int(v) for v in re.findall(r'font-size:\s*(\d+)px', css)), 15)

    def test_tutor_titles(self):
        self.assertIn('.sp-title { text-wrap: balance; }', TUTOR_HTML.read_text('utf-8'))


class PhoneTutorTests(unittest.TestCase):
    def test_long_buttons_take_the_whole_row(self):
        t = TUTOR_MOBILE.read_text('utf-8')
        self.assertIn('#liveStageActs #btnRemoteCwEnroll, #liveStageActs #btnRemoteCwPrint, #liveStageActs #btnPrintSheet { grid-column: 1 / -1; }', t)
        for tok in ('id="btnRemoteCwPrint"', 'openCwPrintSheet'):                      # what test_cowrite_r92 relies on
            self.assertIn(tok, t)

    def test_no_emoji_on_buttons_and_titles(self):
        t = TUTOR_MOBILE.read_text('utf-8')
        for tag in re.findall(r'<button[^>]*>.*?</button>', t, re.S):
            if 'toast(' in tag:
                continue
            self.assertIsNone(EMOJI.search(tag), tag[:80])
        self.assertNotIn('<b>🎧 自助听写', t)
        self.assertNotIn('🎧 大屏当前词表', t)


if __name__ == '__main__':
    unittest.main()
