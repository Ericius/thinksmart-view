#!/opt/thinksmart-addons/venv/bin/python
"""Claude 2026-11-29：全部页面的字体、按钮和用法复查（需求约定「着重调整字体，按钮，使用的合理性」）。

只读页面文件，不碰任何在跑的服务。
1. 天气页：逐时预报的风向和风力分两行（原来一串挤在一起），露点/云量数字放得下，空气建议放不下时只写建议。
2. 专注页：两个「学习陪伴」开关各管什么写清楚，已经开着就不再问「专注时一起开」；按钮上不用表情当图标。
3. 声景混音竖版：说明文字放得下。音乐页：进度条点按高度 ≥ 44px。服务器页：横版顶栏放得下时钟，13px 小字改 15px。
4. AI 讲题：按钮和标题里的表情换成页面自己的线条图标，工具条里重复的「自助听写」收起来（顶上标签就是它）。
HOME_HTML / QQ_HTML / MON_HTML / TUTOR_HTML 可以指向待装的副本。"""
import os
import pathlib
import re
import unittest

E = os.environ.get
HOME_HTML = pathlib.Path(E('HOME_HTML', '/usr/local/share/thinksmart-home/index.html'))
QQ_HTML = pathlib.Path(E('QQ_HTML', '/usr/local/share/thinksmart-qqmusic/index.html'))
MON_HTML = pathlib.Path(E('MON_HTML', '/usr/local/share/thinksmart-monitor/index.html'))
TUTOR_HTML = pathlib.Path(E('TUTOR_HTML', '/usr/local/share/thinksmart-tutor/index.html'))
EMOJI = re.compile('[\U0001F300-\U0001FAFF⌨⏰]')


def _layer(src, title):
    i = src.index(title)
    return src[i:src.index('</style>', i)]


class HomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = HOME_HTML.read_text('utf-8')
        cls.css = _layer(cls.h, '2026-11-29 Claude：字体、按钮和用法复查')

    def test_weather(self):
        hourly = self.h[self.h.index('function renderWpHourly('):self.h.index('tr.innerHTML = svgHtml + colsHtml;')]
        self.assertIn('String(h.wind_scale)', hourly)
        self.assertIn("hws === '0' || h.wind_dir === '无风'", hourly)
        self.assertIn("'<br>' + esc(hws) + '级'", hourly)
        self.assertIn('class="wp-hwind">${wnd}</span>', hourly)
        self.assertIn('.wp-hwind { white-space: normal; text-align: center; font-size: 15px; line-height: 17px;', self.css)
        self.assertIn(".wp-htrack { height: 168px; }", self.css)                     # room for two lines in portrait
        self.assertIn("n.dew + '°' : '--'}/${", self.h)
        self.assertIn('if (only && adv.scrollHeight > adv.clientHeight + 1) setText(adv, only);', self.h)
        self.assertIn('.wp-pol small { font-size: 15px; }', self.css)

    def test_focus_companion(self):
        bar = self.h[self.h.index('id="tpStudyLiveBar"'):self.h.index('id="tpFocusPane"')]
        self.assertIn('<b>学习陪伴</b>', bar)
        self.assertIsNone(EMOJI.search(bar), bar)
        self.assertIn('<b>开始专注时一起开学习陪伴</b>', self.h)
        self.assertIn("if (row) setDisp(row, on ? 'none' : '');", self.h)

    def test_portrait_sound_mix_and_sizes(self):
        self.assertIn('.amb-card small { font-size: 15px; white-space: normal; display: -webkit-box; -webkit-line-clamp: 2;', self.css)
        self.assertIn('.amb-rec small { grid-column: 2; margin-left: 0;', self.css)
        self.assertEqual(re.findall(r'\d+\.\d+px', self.css), [])
        self.assertLessEqual(set(re.findall(r'font-weight:\s*(\w+)', self.css)), {'400', '700'})
        self.assertGreaterEqual(min(int(v) for v in re.findall(r'font-size:\s*(\d+)px', self.css)), 15)


class MusicServerTests(unittest.TestCase):
    def test_music_seek_bar(self):
        q = QQ_HTML.read_text('utf-8')
        css = _layer(q, '2026-11-29 Claude')
        self.assertIn('.prog-track::before { content: ""; position: absolute; left: 0; right: 0; top: -8px; bottom: -8px; }', css)
        self.assertIn('.pl-cover .cnt { font-size: 15px; }', css)

    def test_server_header(self):
        m = MON_HTML.read_text('utf-8')
        css = _layer(m, '2026-11-29 Claude')
        for s in ('.carriers { flex-shrink: 1; min-width: 0; overflow: hidden; gap: 8px; }', '.hdr-clock { flex-shrink: 0; }', '.lamp, .transfer { font-size: 15px; }'):
            self.assertIn(s, css)
        self.assertIn('class="hdr-clock" id="hdrClock"', m)


class TutorTests(unittest.TestCase):
    def test_line_icons_instead_of_emoji(self):
        t = TUTOR_HTML.read_text('utf-8')
        self.assertIn('<symbol id="ti-keyboard"', t)
        for bid in ('btnToggleCustomQ', 'btnScratchCheck'):
            i = t.index(f'id="{bid}"')
            self.assertIsNone(EMOJI.search(t[i:t.index('</button>', i)]), bid)
        self.assertNotIn("'⌨️ 打字出题 ▾'", t)
        self.assertNotIn("'👀 请老师看手写'", t)
        self.assertNotIn('<div class="dc-title">🎧', t)

    def test_one_dictation_entry(self):
        t = TUTOR_HTML.read_text('utf-8')
        self.assertIn('#btnQuickDictation { display: none; }', t)
        self.assertIn("switchView('dictation')", t)                                   # the header tab still opens it


if __name__ == '__main__':
    unittest.main()
