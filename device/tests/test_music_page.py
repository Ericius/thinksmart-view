"""音乐页的全部文字。r145 起这一页拆成 index.html 加几个小文件；老测试是照「页面里有没有这一句」来看的，读的应该是拼起来的这一份。

    from test_music_page import music_page
"""
from __future__ import annotations

from pathlib import Path
import re
import unittest


def music_page(index) -> str:
    """index.html with its own small style sheets and scripts put in place of the tags that load them."""
    index = Path(index)

    def local(tag: str):
        def put(m):
            f = index.with_name(m[1])
            return f'<{tag}>\n{f.read_text(encoding="utf-8")}\n</{tag}>' if f.is_file() else m[0]
        return put

    html = re.sub(r'<link rel="stylesheet" href="/([\w.-]+\.css)">', local('style'), index.read_text(encoding='utf-8'))
    return re.sub(r'<script src="/([\w.-]+\.js)"></script>', local('script'), html)


class WholePageTest(unittest.TestCase):
    def test_every_small_file_is_there_and_in_its_place(self):
        dev = Path(__file__).resolve().parent.parent
        web = dev / 'qqmusic/web' if (dev / 'qqmusic/web/index.html').is_file() else Path('/usr/local/share/thinksmart-qqmusic')
        page, whole = (web / 'index.html').read_text(encoding='utf-8'), music_page(web / 'index.html')
        names = re.findall(r'(?:href|src)="/([\w.-]+\.(?:css|js))"', page)
        self.assertIn('sources.js', names)
        self.assertEqual(re.findall(r'(?:href|src)="/([\w.-]+\.(?:css|js))"', whole), [], 'nothing left to load')
        for name in names:
            self.assertIn((web / name).read_text(encoding='utf-8'), whole, name)
        self.assertLess(whole.index('const SRC_OF = '), whole.index('async function pollStatus('), 'the small files come before the main script')


if __name__ == '__main__':
    unittest.main()
