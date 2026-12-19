#!/opt/thinksmart-addons/venv/bin/python
"""Claude 2026-11-30：第四轮全部页面和子页面美观优化。只读页面文件，不碰任何在跑的服务。
1. 手机管理后台：窄屏（≤480px）不显示标题旁放不下的副标题（原来「大屏和小智都…」被省略号截掉）；
   电脑上侧栏底部不再重复右上角的「外网 / 深浅色 / 账号」三个按钮。
2. 手机对讲页：「闹钟音量与铃声」「快捷回复」两个折叠面板用细箭头（收起朝右、展开朝下），不用浏览器默认的黑三角。
3. AI 讲题：自助听写开始页的内容在卡片里上下居中（原来全挤在上面，下面一大块空卡片）。
4. 音乐：电台「直播」小标签 13 → 14px。
ADMIN_HTML / INTERCOM_PY / TUTOR_HTML / QQ_HTML 可以指向待装的副本。"""
import os
import pathlib
import unittest

E = os.environ.get
ADMIN_HTML = pathlib.Path(E('ADMIN_HTML', '/usr/local/share/thinksmart-admin/index.html'))
INTERCOM_PY = pathlib.Path(E('INTERCOM_PY', '/usr/local/bin/thinksmart-intercom.py'))
TUTOR_HTML = pathlib.Path(E('TUTOR_HTML', '/usr/local/share/thinksmart-tutor/index.html'))
QQ_HTML = pathlib.Path(E('QQ_HTML', '/usr/local/share/thinksmart-qqmusic/index.html'))


class AdminTests(unittest.TestCase):
    def test_narrow_title_and_single_button_group(self):
        a = ADMIN_HTML.read_text('utf-8')
        i = a.index('2026-11-30 Claude 第四轮')
        # Only the responsive header rules belong to this change. Later
        # settings panels in the same stylesheet set their own font sizes.
        css = a[i:a.index('</style>', i)].split('/*', 1)[0]
        self.assertIn('@media (max-width: 480px) { #viewSub { display: none; } }', css)
        self.assertIn('@media (min-width: 980px) { .side-foot { display: none; } }', css)
        self.assertIn('<span id="viewSub">', a)                       # still there for wide screens
        self.assertIn('id="wanBtn"', a)                               # the top-right group stays
        self.assertIn('<div class="side-foot">', a)
        self.assertNotIn('font-size', css)


class IntercomTests(unittest.TestCase):
    def test_folded_panels_use_a_thin_chevron(self):
        s = INTERCOM_PY.read_text('utf-8')
        self.assertIn('.msg-quick summary { list-style: none; display: flex; align-items: center; gap: 10px; }', s)
        self.assertIn('.msg-quick summary::-webkit-details-marker { display: none; }', s)
        self.assertIn('border-right: 2px solid var(--muted); border-bottom: 2px solid var(--muted); transform: rotate(-45deg);', s)
        self.assertIn('.msg-quick[open] > summary::before { transform: rotate(45deg); }', s)
        self.assertIn('<details class="msg-quick" id="alarmSoundBox">', s)
        self.assertIn('<details class="msg-quick" id="msgQuickBox">', s)


class TutorTests(unittest.TestCase):
    def test_dictation_start_card_is_centred(self):
        t = TUTOR_HTML.read_text('utf-8')
        i = t.index('2026-11-30 Claude 第四轮：自助听写开始页')
        css = t[i:i + 600]
        self.assertIn('.dc-wrap.setup-only > .dc-card > :first-child { margin-top: auto; }', css)
        self.assertIn('.dc-wrap.setup-only > .dc-card > :last-child { margin-bottom: auto; }', css)
        self.assertIn('<div class="dc-wrap setup-only">', t)
        self.assertNotIn('font-size', css)


class MusicTests(unittest.TestCase):
    def test_live_tag_14px(self):
        q = QQ_HTML.read_text('utf-8')
        self.assertIn('.rc-pill { height: 22px; padding: 0 7px; font-size: 14px; line-height: 22px; }', q)
        self.assertNotIn('.rc-pill { height: 22px; padding: 0 6px; font-size: 13px;', q)


if __name__ == '__main__':
    unittest.main(verbosity=2)
