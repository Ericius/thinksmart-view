"""音乐页的全部文字。r145 起这一页拆成 index.html 加几个小文件；老测试是照「页面里有没有这一句」来看的，读的应该是拼起来的这一份。"""
from __future__ import annotations

import re
from pathlib import Path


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
