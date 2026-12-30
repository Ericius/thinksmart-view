#!/opt/thinksmart-addons/venv/bin/python
"""2026-12-30 Claude（r150）：音乐页的流畅度。这几件事都在真屏上量过，别改回去。

大屏用 CPU 画网页（WebKitGTK），和电脑上快慢不一样：
- 列表先画一屏，人看见了再补后面的：停着没动时一次十行，手在滑就不补；播放列表打开时只画到正在放的那一首下面；
- 滚动的行和封面不加 content-visibility：滚一步整片重画一次，130 首的列表一秒只剩 14 张，去掉以后 22～30 张；
- 歌单封面要小图；有图片时底下不再垫一张画好的字；
- 播放页的天和倒影趁没点开时先画好，封面、屏幕、深浅没变就不重画；倒影不读像素（别家网站的封面读了会出错）；
- 每秒问一次状态：字没变就不重写，不然整条底栏跟着重排重画。

不连网、不出声、不碰在跑的服务。
"""
from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_r145_music_page_claude_20261230 as page  # noqa: E402
from test_r101_photo_frame_claude_20261222 import fn, run_js  # noqa: E402

ROWS = r"""
let T = 0, tid = 0; const timers = new Map(), setTimeout = (f, ms) => { timers.set(++tid, [T + ms, f]); return tid; }, clearTimeout = id => { timers.delete(id); };
const run = ms => { const end = T + ms; for (;;) { let b = null; for (const [id, [at, f]] of timers) if (at <= end && (!b || at < b[1])) b = [id, at, f]; if (!b) break; timers.delete(b[0]); T = b[1]; b[2](); } T = end; };
let watch = null; class IntersectionObserver { constructor(f) { watch = { f, on: null }; this.w = watch; } observe(e) { this.w.on = e; } unobserve() { this.w.on = null; } disconnect() { this.w.on = null; } }
const window = { IntersectionObserver }, near = () => { const w = watch, e = w && w.on; if (e) w.f([{ isIntersecting: true, target: e }]); };
class Box {
  constructor(id) { this.id = id; this.html = ''; this.wrote = 0; this.cls = new Set(); this.seen = null; this.offsetParent = {}; this.clientHeight = 500; this.scrollTop = 0; }
  get scrollHeight() { return 68 * (this.html.match(/<row\b/g) || []).length; }
  get classList() { const c = this.cls; return { toggle: (x, f) => { if (f) c.add(x); else c.delete(x); } }; }
  get innerHTML() { return this.html; } set innerHTML(h) { this.html = h; this.wrote++; }
  get children() { return this.html.match(/<(?:row|button)\b/g) || []; }
  querySelector(s) {
    const box = this;
    if (s.endsWith('.list-more')) return !this.html.includes('<button') ? null : this.btn || (this.btn = {
      parentElement: box, insertAdjacentHTML(_, h) { box.html = box.html.replace(/<button/, h + '<button'); }, remove() { box.html = box.html.slice(0, box.html.lastIndexOf('<button')); box.btn = null; }      // the old one is the last thing in the box
    });
    const m = /<row n=(\d+) on>/.exec(this.html); return m ? { scrollIntoView: () => { this.seen = +m[1]; } } : null;
  }
}
const ids = {}, $id = id => ids[id] || (ids[id] = new Box(id)), document = { getElementById: $id, querySelector: s => $id('queueList').querySelector(s), querySelectorAll: s => s === '.tab-view.active .song-list' ? [$id('queueList')] : [] };
let state = { index: 0, queue: [] }, currentTab = 'mine'; const SRC_VIEWS = { mine: 'viewMine', queue: 'viewQueue' }, order = [], fullPlayer = { close() {}, tab: () => order.push('place') };
const esc = s => String(s), syncEqState = () => {}, kbLearn = () => {}, cancelSuggestWork = () => {}, srcSync = () => {}, srcMarks = () => {};
const songRowHtml = (t, i, v) => `<row n=${i}${v === null && i === state.index ? ' on' : ''}>`, tracks = (n, p = 'm') => Array.from({ length: n }, (_, i) => ({ mid: p + i, title: p + i }));
const rows = id => ($id(id).html.match(/<row\b/g) || []).length, more = id => /<button/.test($id(id).html), nums = id => [...$id(id).html.matchAll(/<row n=(\d+)/g)].map(m => +m[1]), inOrder = id => nums(id).every((n, i) => n === i);
"""


class RowsTest(unittest.TestCase):
    def js(self, body: str):
        names = ('listMoreHtml', 'listMore', 'watchListMore', 'moreRows', 'setListEmpty', 'renderSongRows', 'switchTab')
        code = '(async () => {' + ROWS + '\n'.join([page.line('const ROWS_STEP = '), page.line('const rowsUpTo = ')] + [fn(page.PAGE, n) for n in names]) + '\nconst r = {}, idle = async () => { for (let i = 0; i < 20; i++) await 0; };\n' + body + '\nglobalThis.out = r;\n})().catch(e => { globalThis.out = { error: String(e && e.stack || e).slice(0, 600) }; });'
        got = run_js(self, code)
        self.assertNotIn('error', got)
        return got

    def test_a_screenful_first_and_then_ten_at_a_time(self):
        got = self.js("""
renderSongRows(tracks(130), 'list', 'x'); r.first = [rows('list'), more('list')]; const seen = [];
for (let i = 0; i < 9; i++) { run(80); if (seen[seen.length - 1] !== rows('list')) seen.push(rows('list')); } r.steps = seen; run(9000); r.rest = [rows('list'), timers.size];
const b = $id('list'); for (let i = 0; i < 60; i++) { b.scrollTop = 40 * i; b.onscroll(); run(16); } r.moving = rows('list'); run(270); r.waits = rows('list'); run(3000); r.after = [rows('list'), inOrder('list')];
b.offsetParent = null; b.scrollTop = 9e4; b.onscroll(); run(3000); r.hidden = rows('list'); b.offsetParent = {}; b._quiet(150); run(3000); r.all = [rows('list'), more('list'), inOrder('list'), timers.size];
renderSongRows(tracks(130), 'list', 'x'); r.same = b.wrote; b.scrollTop = 0; renderSongRows(tracks(9), 'list', 'x'); run(3000); r.short = [rows('list'), more('list'), timers.size];
renderSongRows(tracks(130, 'a'), 'list', 'x'); run(100); renderSongRows(tracks(40, 'b'), 'list', 'x'); run(9000); r.other = [rows('list'), more('list'), inOrder('list')];""")
        self.assertEqual(got['first'], [14, True], '先画一屏就让人看见')
        self.assertEqual(got['steps'][:4], [14, 24, 34, 44], '停着没动：一次补十行')
        self.assertEqual(got['rest'], [64, 0], '往下备够几屏就停')
        self.assertEqual((got['moving'], got['waits']), (64, 64), '手在滑：不补')
        self.assertEqual(got['after'], [94, True])
        self.assertEqual(got['hidden'], 94, '没露面：不补')
        self.assertEqual(got['all'], [130, False, True, 0])
        self.assertEqual(got['same'], 1, '列表没换：不重画')
        self.assertEqual((got['short'], got['other']), ([9, False, 0], [40, False, True]))

    def test_faster_than_the_rows_kept_ready(self):
        got = self.js("""
renderSongRows(tracks(200), 'list', 'x'); near(); await idle(); r.near = [rows('list'), more('list'), inOrder('list')]; near(); await idle(); r.again = rows('list');
$id('list').scrollTop = 11000; run(3000); r.quiet = [rows('list'), inOrder('list')]; near(); await idle(); r.end = [rows('list'), more('list'), inOrder('list')];""")
        self.assertEqual(got['near'], [94, True, True], '快到底了：一次多补一些')
        self.assertEqual((got['again'], got['quiet'], got['end']), (174, [200, True], [200, False, True]))

    def test_the_queue_opens_at_the_song_that_plays(self):
        got = self.js("""
state = { index: 60, queue: tracks(130) }; renderSongRows(state.queue, 'queueList', null, true); r.drawn = rows('queueList');
switchTab('queue'); r.open = [rows('queueList'), $id('queueList').seen, order.length]; near(); await idle(); r.scrolled = rows('queueList'); run(3000);
currentTab = 'mine'; switchTab('queue'); r.again = [rows('queueList'), $id('queueList').seen];
currentTab = 'mine'; state.index = 100; $id('queueList').html = $id('queueList').html.replace(' on>', '>'); switchTab('queue'); r.later = [rows('queueList'), $id('queueList').seen];
currentTab = 'mine'; state = { index: 2, queue: tracks(12, 'k') }; renderSongRows(state.queue, 'queueList', null, true); const n = $id('queueList').wrote; switchTab('queue'); r.short = [rows('queueList'), $id('queueList').seen, $id('queueList').wrote - n];""")
        self.assertEqual(got['drawn'], 72)
        self.assertEqual(got['open'], [72, 60, 1])
        self.assertEqual(got['scrolled'], 130)
        self.assertEqual(got['again'], [72, 60], '上回往下补过的先收起来，再打开才快')
        self.assertEqual(got['later'], [112, 100], '放到后面去了：画到那一首，不会找不着')
        self.assertEqual(got['short'], [12, 2, 0])

    def test_places_first_then_scrolls(self):
        body = fn(page.PAGE, 'switchTab')
        self.assertLess(body.index('fullPlayer.tab();'), body.index('scrollIntoView'), '播放页里的列表要先摆好位置，才滚得到正在放的那一首')

    def test_long_rows_are_not_left_out_while_scrolling(self):
        for name in ('index.html', 'sources.css'):
            css = re.sub(r'/\*.*?\*/', '', (page.WEB / name).read_text(encoding='utf-8'), flags=re.S)
            self.assertNotIn('content-visibility', css, name)


class CoversTest(page.Case):
    def test_small_pictures_and_one_thing_under_the_other(self):
        got = self.js("""
const big = 'https://music-file.y.qq.com/songlist/u/a.jpg'; r.small = [big, big + '?x=1', 'https://y.gtimg.cn/music/photo_new/T002R300x300M000a.jpg', 'http://p1.music.126.net/a/1.jpg?param=300y300'].map(srcSmall);
const pic = srcCover({ name: '夜里听', cover: big }), none = srcCover({ name: '夜里听', cover: '' }), drawn = srcCover({ name: '我喜欢', art: '<svg id="heart"></svg>', cover: big });
r.pic = [/^<img [^>]*>$/.test(pic), pic.includes('imageView2/2/w/300'), pic.includes('onerror="this.outerHTML = srcNameArt(this.dataset.name)"'), pic.includes('data-name="夜里听"')];
r.none = [none.includes('<img'), none.includes('夜里'), none === srcNameArt('夜里听')]; r.drawn = drawn;
r.quote = srcCover({ name: '"><script>', cover: big }).includes('<script>');""")
        self.assertEqual(got['small'], ['https://music-file.y.qq.com/songlist/u/a.jpg?imageView2/2/w/300'] * 2 + ['https://y.gtimg.cn/music/photo_new/T002R300x300M000a.jpg', 'http://p1.music.126.net/a/1.jpg?param=300y300'], '只有这一家不给小图就给原图')
        self.assertEqual(got['pic'], [True] * 4, '图片打不开时才换成画好的字')
        self.assertEqual((got['none'], got['drawn'], got['quote']), ([False, True, True], '<svg id="heart"></svg>', False))


class PlayerTest(page.Case):
    def test_painted_ahead_and_only_when_something_changed(self):
        got = self.js(page.PLAYING + """
let n = 0; Object.defineProperty($id('fpSky'), 'width', { get: () => 1, set: () => { n++; } }); const img = $id('coverImg'), cover = (src, ok) => { img.src = src; img.complete = ok; if (ok) img.fire('load'); };
P.sync(); run(1000); r.early = n; run(1000); r.ahead = n; for (let i = 0; i < 9; i++) { P.sync(); run(1000); } r.rest = n;
P.open(); run(500); r.open = n; P.close(); run(3000); P.open(); run(500); r.again = n;
cover('/d.jpg', true); r.song = n; P.close(); cover('/e.jpg', false); for (let i = 0; i < 9; i++) { P.sync(); run(1000); } r.loading = n; cover('/e.jpg', true); run(2000); r.loaded = n;
cover('/f.jpg', true); visible = false; run(5000); r.covered = n; state.track = null; visible = true; P.sync(); run(5000); r.nothing = [n, timers.size];""", True)
        self.assertEqual((got['early'], got['ahead'], got['rest']), (0, 1, 1), '没点开时先画好，只画一次')
        self.assertEqual((got['open'], got['again']), (1, 1), '点开、关上、再点开：封面没变就不重画')
        self.assertEqual(got['song'], 2, '开着时换了歌马上画')
        self.assertEqual((got['loading'], got['loaded']), (2, 3), '封面还在下载时不白画')
        self.assertEqual((got['covered'], got['nothing']), (3, [3, 0]), '没人看、没有歌：不画')

    def test_other_sites_covers_are_never_read(self):
        code = re.sub(r'/\*.*?\*/|//[^\n]*', '', page.PLAYER, flags=re.S)
        for call in ('getImageData', 'putImageData', 'toDataURL', 'toBlob', 'createImageBitmap'):
            self.assertNotIn(call, code)


class HeartTest(unittest.TestCase):
    def test_the_same_word_is_not_written_again(self):
        got = run_js(self, """
let wrote = 0; const mk = () => { let s = ''; return { classList: { toggle() {}, remove() {} }, get textContent() { return s; }, set textContent(x) { s = x; wrote++; } }; }, ids = {}, document = { getElementById: id => ids[id] || (ids[id] = mk()) };
let state = { track: { mid: 'a' } }, favLiked = false, favBusy = false; const radioFavSet = new Set(['r1']), isSmbTrack = () => false;
""" + page.line('const favSay = ') + '\n' + fn(page.PAGE, 'renderFav') + """
const r = [], look = () => r.push([ids.favLbl.textContent, wrote]);
for (let i = 0; i < 5; i++) renderFav(); look(); favLiked = true; for (let i = 0; i < 5; i++) renderFav(); look(); state.track = { radio_id: 'r1' }; for (let i = 0; i < 5; i++) renderFav(); look(); globalThis.out = r;""")
        self.assertEqual(got, [['喜欢', 1], ['已喜欢', 2], ['已收藏', 3]])


if __name__ == '__main__':
    unittest.main()
