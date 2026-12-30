#!/opt/thinksmart-addons/venv/bin/python
"""2026-12-30 Claude（r150）：音乐页左边的「账号」，QQ音乐和网易云的登录都在这一页。

在 node 里跑真的 sources.js、netease_ui.js、account_ui.js，界面、网络、时钟都是假的：
- 同一时间只有一张二维码；换一家、离开、被盖住就不再问，也不再拦着屏保；
- 还不知道有没有登录时不去要码；没生成出来过 10 秒自己再试，过期了等人点「换一张」；
- 从「去登录」来的，登录好了回到那一页；从左边点进来的就留在这里；
- QQ 过期了先摆二维码，说了「先不扫」就让开；快到期时左边有个小点；
- 退出要按两下，一下子连点两次不算；没存成的音质退回原来那一个。

不连网、不出声、不碰在跑的服务，也不碰真的账号。
"""
from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_music_page import music_page  # noqa: E402
from test_r101_photo_frame_claude_20261222 import fn, run_js  # noqa: E402

DEV = HERE.parent
WEB = (DEV / 'qqmusic/web') if (DEV / 'qqmusic/thinksmart-qqmusic.py').is_file() else Path('/usr/local/share/thinksmart-qqmusic')
PAGE = music_page(WEB / 'index.html')
FILES = '\n'.join((WEB / n).read_text(encoding='utf-8') for n in ('sources.js', 'netease_ui.js', 'account_ui.js'))

STAGE = r"""
let T = 100000, tid = 0; const timers = new Map(), idle = async () => { for (let i = 0; i < 60; i++) await 0; };
const setTimeout = (f, ms) => { timers.set(++tid, [T + (ms || 0), f, 0]); return tid; }, setInterval = (f, ms) => { timers.set(++tid, [T + ms, f, ms]); return tid; };
const clearTimeout = id => { timers.delete(id); }, clearInterval = clearTimeout;
const run = async ms => { await idle(); const end = T + ms; for (;;) { let b = null; for (const [id, t] of timers) if (t[0] <= end && (!b || t[0] < b[1][0])) b = [id, t]; if (!b) break; T = b[1][0]; if (b[1][2]) b[1][0] += b[1][2]; else timers.delete(b[0]); b[1][1](); await idle(); } T = end; };
const PNG = 'data:image/png;base64,AAAA', ids = {}, INNER = ['accCode', 'accSt', 'uinInput', 'loginWarn'];
const mk = id => ids[id] = {
  id, cls: new Set(), html: '', textContent: '', value: '', dataset: {}, on: {}, style: {}, scrollTop: 0, hidden: false,
  get classList() { const c = this.cls; return { add: x => c.add(x), remove: x => c.delete(x), contains: x => c.has(x), toggle: (x, f) => { if (f === undefined ? !c.has(x) : f) c.add(x); else c.delete(x); } }; },
  get innerHTML() { return this.html; },
  set innerHTML(h) { this.html = h; if (id === 'accBody') for (const k of INNER.slice(0, 3)) { delete ids[k]; if (h.includes(`id="${k}"`)) mk(k); } },
  addEventListener(t, f) { (this.on[t] = this.on[t] || []).push(f); }, fire(t, e) { (this.on[t] || []).forEach(f => f(e)); },
  querySelector: () => null, querySelectorAll: () => [], setAttribute() {}
};
const $id = id => ids[id] || (INNER.includes(id) ? null : mk(id)), pane = mk('pane');
const document = { getElementById: $id, querySelector: s => s === '.right-pane' ? pane : null, querySelectorAll: () => [], createElement: () => Object.assign(mk('made'), { querySelector: s => ids['made' + s] || mk('made' + s) }), body: { appendChild(e) { ids[e.id] = e; } } };
const localStorage = { getItem: () => null, setItem() {}, removeItem() {} }, holds = [], window = { parent: { postMessage: m => holds.push(m.on) } }, parentOrigin = () => 'http://127.0.0.1:8095';

/* ---- the page's own variables, and a make-believe server ---- */
let currentTab = 'mine', visible = true, accountStatusReady = true, state = { user_profile: null, login_health: { state: 'none' }, quality_level: 'lossless' }, lastBootId = 'b', clientQSeq = 1;
let myPlaylists = [], myPlaylistSongs = [], selectedPlId = '', toplistTracks = [], selectedTopId = 26, loadingMine = false, mineReqSeq = 0, mineLoadedForAcc = '', mineRetryAfter = 0, qrRetryAfter = 0, stateMutSeq = 0, mutInFlight = 0, favMid = 'm', favLiked = true, ackedOpenCmdTab = '';
const plTracksCache = new Map(), topTracksCache = new Map(), monoNow = () => T, isPageActive = () => visible, said = [], favHud = t => said.push(t), syncFav = () => {}, renderFav = () => {}, togglePlay = () => {};
const qq = { in: false, health: 'ok', type: 'qq', code: 66, fail: false, quality: 'lossless' }, ne = { in: false, code: 801, status: true, fail: false }, asked = [];
const answer = (path, body) => {
  asked.push([path.replace('/api/music/', ''), body]);
  if (path.endsWith('/qr/create')) return (path.includes('netease') ? ne : qq).fail ? { ok: false, error: '连不上' } : { ok: true, key: 'k', qrsig: 'k', qr_img: PNG, qr_data_url: PNG };
  if (path === '/api/music/qr/check') { if (qq.code === 0) qq.in = true; return { ok: true, code: qq.code, message: '说明' }; }
  if (path === '/api/music/netease/qr/check') { if (ne.code === 803) ne.in = true; return { ok: true, code: ne.code, logged_in: ne.in }; }
  if (path === '/api/music/netease/status') return ne.status ? { ok: true, logged_in: ne.in, user: ne.in ? { nickname: '乙', vip_type: 11 } : null, quality: 'exhigh', skip_trial: false } : { ok: false, error: '没有回应' };
  if (path.startsWith('/api/music/netease/playlists')) return { ok: true, playlists: [{ id: 1, name: '甲喜欢的音乐' }, { id: 2, name: '晨跑' }] };
  if (path === '/api/music/bind') { qq.in = true; return { ok: true }; }
  if (path === '/api/music/logout') { qq.in = false; return { ok: true }; }
  if (path === '/api/music/netease/logout') { ne.in = false; return { ok: true }; }
  if (path === '/api/music/quality') { if (qq.fail) throw new Error('HTTP 502'); qq.quality = body.quality_level; return { ok: true }; }
  return { ok: true };
};
const api = async (p, b = null) => answer(p, b), fetch = async (p, o) => ({ json: async () => answer(p, o && o.body ? JSON.parse(o.body) : null) });
const pollStatus = async () => { state = { user_profile: qq.in ? { userId: 1, nickname: '甲', loginType: qq.type } : null, login_health: qq.in ? { state: qq.health, days_left: 3, deadline_text: '1月2日' } : { state: 'none' }, quality_level: qq.quality }; updateAccountUi(state.user_profile); };
const loadMine = async () => { myPlaylists = qq.in ? [{ id: 'dir_201', name: '我喜欢' }, { id: '7', name: '长歌单' }] : []; mineLoadedForAcc = accSigOf(state.user_profile); renderMineWall(); updateAccountUi(state.user_profile); return true; };
const switchTab = t => { const was = currentTab; currentTab = t; if (t === 'account') accEnter(); else if (was === 'account') accLeave(); if (t === 'netease') neEnter(); srcSync(); };      // the same line as in the page (test_the_page)
const body = () => $id('accBody').html, look = () => /class="numpad"/.test(body()) ? 'pad' : /id="accCode"/.test(body()) ? 'scan' : /退出/.test(body()) ? 'card' : 'wait', title = () => (/<b>([^<]*)<\/b>/.exec(body()) || [])[1] || '';
const pic = () => /<img/.test(($id('accCode') || {}).html || ''), st = () => ($id('accSt') || {}).textContent, calls = () => { const n = {}; for (const [p] of asked.splice(0)) if (/qr\//.test(p)) n[p] = (n[p] || 0) + 1; return n; };
"""


class Case(unittest.TestCase):
    maxDiff = None

    def js(self, body: str):
        page = '\n'.join([fn(PAGE, n) for n in ('icon', 'esc', 'safeImg', 'safeQrImg', 'cleanName', 'accSigOf')] + [re.search(r'^const errText = .*$', PAGE, re.M).group(0)])
        code = '(async () => {' + STAGE + page + '\n' + FILES + '\nconst r = {};\n' + body + '\nglobalThis.out = r;\n})().catch(e => { globalThis.out = { error: String(e && e.stack || e).slice(0, 700) }; });'
        got = run_js(self, code)
        self.assertNotIn('error', got)
        return got


class CodeTest(Case):
    def test_one_code_and_only_while_it_is_seen(self):
        got = self.js("""
accountStatusReady = false; openAccount('qq'); await run(3000); r.unknown = [look(), calls()];
accountStatusReady = true; await pollStatus(); await idle(); r.first = [look(), title(), st(), pic()]; await run(5000); r.qq = calls();
accPick('ne'); await idle(); r.other = [title(), st(), pic()]; await run(6000); r.ne = calls();
visible = false; accVisible(); await run(9000); r.covered = calls();
visible = true; accVisible(); await idle(); r.back = [calls(), pic()];
switchTab('radio'); await run(9000); r.left = [calls(), holds.slice(), timers.size];""")
        self.assertEqual(got['unknown'], ['wait', {}], '还不知道有没有登录：不去要码')
        self.assertEqual(got['first'], ['scan', '扫码登录 QQ音乐', '打开手机 QQ，扫一扫', True])
        self.assertEqual(got['qq'], {'qr/create': 1, 'qr/check': 2})
        self.assertEqual(got['other'], ['扫码登录网易云', '打开网易云音乐，扫一扫', True])
        self.assertEqual(got['ne'], {'netease/qr/create': 1, 'netease/qr/check': 2}, '另一家的那张不再问')
        self.assertEqual(got['covered'], {})
        self.assertEqual(got['back'], [{'netease/qr/create': 1}, True])
        self.assertEqual(got['left'], [{}, [True, False, True, False, True, False], 0], '等着扫码时先不进屏保，离开就放开')

    def test_a_late_answer_does_not_put_its_code_under_the_other_name(self):
        got = self.js("""
await pollStatus(); let give; const real = ACC_SCAN.qq.make; ACC_SCAN.qq.make = () => new Promise(ok => { give = () => ok({ ok: true, key: 'late', pic: PNG }); });
openAccount('qq'); await idle(); accPick('ne'); await idle(); give(); await idle(); r.on = [title(), accQr.of, accQr.key]; await run(6000); r.asked = calls();""")
        self.assertEqual(got['on'], ['扫码登录网易云', 'ne', 'k'])
        self.assertEqual(got['asked'], {'netease/qr/create': 1, 'netease/qr/check': 2})

    def test_when_there_is_no_code(self):
        got = self.js("""
await pollStatus(); qq.fail = true; openAccount('qq'); await idle(); r.failed = [st(), /换一张/.test($id('accCode').html), calls()];
await run(5000); updateAccountUi(null); await idle(); r.early = calls();
qq.fail = false; await run(5000); updateAccountUi(null); await idle(); r.again = [calls(), pic()];
await run(302000); r.old = [st(), /换一张/.test($id('accCode').html), holds.slice(-1)]; calls(); updateAccountUi(null); await run(20000); r.quiet = calls();
accQrStart(true); await idle(); r.mine = [calls(), pic()];
qq.code = 65; await run(2100); r.said = st(); accQrStart(true); qq.code = 67; await run(2100); r.seen = st(); qq.code = 5; await run(2100); r.odd = st();""")
        self.assertEqual(got['failed'], ['连不上', True, {'qr/create': 1}])
        self.assertEqual(got['early'], {}, '刚失败，不马上再要')
        self.assertEqual(got['again'], [{'qr/create': 1}, True])
        self.assertEqual(got['old'], ['二维码过期了', True, [False]])
        self.assertEqual(got['quiet'], {}, '过期的等人点，不自己一张接一张')
        self.assertEqual(got['mine'], [{'qr/create': 1}, True])
        self.assertEqual((got['said'], got['seen'], got['odd']), ('二维码过期了', '扫到了，请在手机上点确认', '说明'))

    def test_wechat_or_qq(self):
        got = self.js("""
await pollStatus(); openAccount('qq'); await idle(); asked.length = 0; accSetMode('wx'); await idle(); r.wx = [asked.map(x => x[1]), st()]; accSetMode('wx'); await idle(); r.same = asked.length;
qq.in = true; qq.type = 'wx'; qq.health = 'expired'; await pollStatus(); switchTab('radio'); accMode = 'qq'; openAccount(); await idle(); r.last = [accPart, st()];
r.words = ['微信登录授权失败，请点击刷新二维码重试', '二维码连接波动，请点击刷新重试', '等一下'].map(accSay);""")
        self.assertEqual(got['wx'], [[{'mode': 'wx'}], '打开微信，扫一扫'])
        self.assertEqual(got['same'], 1)
        self.assertEqual(got['last'], ['qq', '打开微信，扫一扫'], '上次是微信扫的，过期了先摆微信的码')
        self.assertEqual(got['words'], ['微信登录授权失败', '二维码连接波动', '等一下'])


class SignInTest(Case):
    def test_back_to_where_it_was_asked_for(self):
        got = self.js("""
await pollStatus(); renderMineWall(); r.wall = $id('mineWall').html.includes("openAccount('qq', 'mine')"); openAccount('qq', 'mine'); await idle(); qq.code = 0; await run(2100); r.qq = [currentTab, said.splice(0), myPlaylists.length, $id('mineWall').html.includes('去登录')];
switchTab('netease'); await idle(); r.neWall = $id('neWall').html.includes("openAccount('ne', 'netease')"); openAccount('ne', 'netease'); await idle(); ne.code = 803; await run(2600); await idle(); r.ne = [currentTab, said.splice(0), (neLists.mine || []).length, $id('neWall').html.includes('去登录')];
qq.in = ne.in = false; await pollStatus(); await neAsk(true); switchTab('radio'); openAccount(); await idle(); r.part = accPart; await run(2100); r.stays = [currentTab, look(), said.splice(0), timers.size];""")
        self.assertTrue(got['wall'] and got['neWall'])
        self.assertEqual(got['qq'], ['mine', ['QQ音乐登录好了'], 2, False])
        self.assertEqual(got['ne'], ['netease', ['网易云登录好了'], 2, False])
        self.assertEqual(got['part'], 'ne', '从别处进来：还是上次看的那一家')
        self.assertEqual(got['stays'][:3], ['account', 'scan', []])

    def test_signed_in_but_the_page_does_not_know_yet(self):
        got = self.js("""
await pollStatus(); openAccount('qq'); await idle(); calls(); const real = qq.in; qq.code = 0; const late = Object.defineProperty(qq, 'in', { get: () => false, set() {}, configurable: true });
await run(2100); r.wait = [st(), calls()]; await run(5000); updateAccountUi(null); await idle(); r.quiet = calls(); await run(5100); updateAccountUi(null); await idle(); r.again = calls();""")
        self.assertEqual(got['wait'], ['登录好了，正在读取歌单…', {'qr/check': 1}])
        self.assertEqual((got['quiet'], got['again']), ({}, {'qr/create': 1}), '状态一直没有回来：不停在那句话上')

    def test_from_the_left_it_stays_here(self):
        got = self.js("""
await pollStatus(); currentTab = 'toplist'; openAccount(); await idle(); r.part = accPart; qq.code = 0; await run(2100); r.now = [currentTab, look(), /甲/.test($id('accTabs').html), timers.size, holds.slice(-1)];
currentTab = 'netease'; openAccount(); r.ne = accPart;""")
        self.assertEqual((got['part'], got['ne']), ('qq', 'ne'), '从哪个来源进来就先看哪一家')
        self.assertEqual(got['now'], ['account', 'card', True, 0, [False]])

    def test_change_the_account_or_not(self):
        got = self.js("""
qq.in = ne.in = true; await pollStatus(); await loadMine(); openAccount('qq'); await idle(); r.card = [look(), calls()];
accSwitch('qq'); await idle(); r.swap = [title(), calls()]; accCancel(); await run(5000); r.no = [look(), calls()];
accSwitch('qq'); accPick('ne'); await idle(); r.ne = [look(), calls()]; accSwitch('ne'); await idle(); r.neSwap = [title(), calls()]; accPick('qq'); await idle(); r.gone = look();
selectedPlId = '7'; myPlaylistSongs = [1]; $id('viewMine').dataset.page = 'list'; accSwitch('qq'); await idle(); qq.code = 0; await run(2100); r.fresh = [selectedPlId, myPlaylistSongs, $id('viewMine').dataset.page || ''];""")
        self.assertEqual(got['card'], ['card', {}])
        self.assertEqual(got['swap'], ['换个账号', {'qr/create': 1}])
        self.assertEqual(got['no'], ['card', {}])
        self.assertEqual((got['ne'], got['neSwap']), (['card', {'qr/create': 1}], ['换个账号', {'netease/qr/create': 1}]))
        self.assertEqual(got['gone'], 'card')
        self.assertEqual(got['fresh'], ['', [], ''], '换了人：上一个人开着的歌单不留着')

    def test_a_login_that_ends(self):
        got = self.js("""
qq.in = true; await pollStatus(); r.fine = $id('tabBtnAcc').cls.has('need');
qq.health = 'soon'; await pollStatus(); r.soon = $id('tabBtnAcc').cls.has('need'); openAccount(); await idle(); r.card = [look(), /还有 3 天到期/.test(body()), /重新扫码/.test(body())]; accSwitch('qq'); await idle(); r.renew = [title(), pic()];
switchTab('radio'); r.warn = [$id('loginWarn').cls.has('show'), ids['made.lw-go'].textContent]; ids['made.lw-go'].fire('click'); await idle(); r.go = [currentTab, title(), $id('loginWarn').cls.has('show')];
switchTab('radio'); qq.health = 'expired'; await pollStatus(); currentTab = 'netease'; openAccount(); await idle(); r.old = [accPart, look(), title()];
accCancel(); await pollStatus(); await idle(); r.rest = [look(), /登录过期了/.test(body())]; accPick('ne'); accPick('qq'); await idle(); r.still = look(); switchTab('radio'); openAccount('qq'); await idle(); r.next = look();""")
        self.assertEqual((got['fine'], got['soon']), (False, True))
        self.assertEqual((got['card'], got['renew']), (['card', True, True], ['重新扫码登录', True]))
        self.assertEqual(got['warn'], [True, 'QQ 音乐登录还有 3 天到期（1月2日），点这里重新扫码'])
        self.assertEqual(got['go'], ['account', '重新扫码登录', False], '横幅点一下就是二维码')
        self.assertEqual(got['old'], ['qq', 'scan', '重新扫码登录'], '过期的那一家先看')
        self.assertEqual((got['rest'], got['still'], got['next']), (['card', True], 'card', 'scan'))

    def test_by_number(self):
        got = self.js("""
await pollStatus(); openAccount('qq', 'mine'); await idle(); accShowPad(true); r.pad = [look(), accQr.timer, holds.slice(-1)];
const key = (n, t = 'click') => $id('accBody').fire(t, { target: { closest: s => s === '.num-key' || s === `.num-key[data-n="${n}"]` ? { dataset: { n } } : null } });
for (const n of '01234567890123') key(n); r.most = $id('uinInput').value; key('<'); r.less = $id('uinInput').value; key('x'); r.none = $id('uinInput').value;
for (const n of '123456789') key(n); key('<', 'pointerdown'); await run(640); key('<', 'pointerup'); key('<'); r.held = $id('uinInput').value;
key('x'); for (const n of '123') key(n); await bindUin(); r.short = [st(), asked.filter(x => x[0] === 'bind').length]; for (const n of '45678') key(n); await bindUin(); r.done = [asked.filter(x => x[0] === 'bind').map(x => x[1]), currentTab, said, accPad];""")
        self.assertEqual(got['pad'], ['pad', 0, [False]], '在按号码：二维码收起来，不再问')
        self.assertEqual((got['most'], got['less'], got['none']), ('012345678901', '01234567890', ''))
        self.assertEqual(got['held'], '12345', '按住 ⌫ 连着删，松手那一下不再多删')
        self.assertEqual(got['short'], ['请输入 5～12 位的 QQ 号', 0])
        self.assertEqual(got['done'], [[{'input': '12345678'}], 'mine', ['QQ音乐登录好了'], False])


class CardTest(Case):
    def test_out_only_after_two_presses(self):
        got = self.js("""
const outs = () => asked.filter(x => /logout/.test(x[0])).length;
qq.in = ne.in = true; await pollStatus(); await loadMine(); openAccount('qq'); await idle();
accLogout('qq'); await run(100); accLogout('qq'); await idle(); r.twice = [outs(), /再按一下退出/.test(body())]; await run(5100); r.forgot = /再按一下退出/.test(body());
accLogout('qq'); accPick('ne'); r.other = /再按一下退出/.test(body()); accPick('qq'); await run(600); accLogout('qq'); await idle(); r.fresh = outs();
await run(600); accLogout('qq'); await idle(); r.out = [outs(), look(), title(), myPlaylists.length, currentTab];
accPick('ne'); accLogout('ne'); await run(600); accLogout('ne'); await idle(); r.ne = [outs(), look(), title()];""")
        self.assertEqual(got['twice'], [0, True], '连点两下只算一下')
        self.assertEqual((got['forgot'], got['other'], got['fresh']), (False, False, 0))
        self.assertEqual(got['out'], [1, 'scan', '扫码登录 QQ音乐', 0, 'account'])
        self.assertEqual(got['ne'], [2, 'scan', '扫码登录网易云'])

    def test_quality_and_refresh(self):
        got = self.js("""
const on = () => (/qual-btn active" onclick="accSetQuality\\('\\w+', '(\\w+)'/.exec(body()) || [])[1];
qq.in = ne.in = true; await pollStatus(); await loadMine(); openAccount('qq'); await idle(); r.was = on();
const p = accSetQuality('qq', 'hq'); r.now = on(); await p; r.kept = [on(), said.splice(0), mutInFlight]; qq.fail = true; await accSetQuality('qq', 'standard'); r.failed = [on(), said.splice(0), mutInFlight]; qq.fail = false;
await accRefresh('qq'); r.lists = said.splice(0); accPick('ne'); await accRefresh('ne'); r.neLists = said.splice(0); await accSetQuality('ne', 'lossless'); r.ne = [on(), asked.slice(-1)]; await neSet({ skip_trial: true }); r.skip = /aria-checked="true"/.test(body());""")
        self.assertEqual((got['was'], got['now']), ('lossless', 'hq'))
        self.assertEqual(got['kept'], ['hq', ['已保存，下一首开始生效'], 0])
        self.assertEqual(got['failed'], ['hq', ['没有保存成功，请再试一次'], 0])
        self.assertEqual((got['lists'], got['neLists']), (['歌单刷新好了，共 2 个'], ['歌单刷新好了，共 2 个']))
        self.assertEqual(got['ne'], ['lossless', [['netease/settings', {'quality': 'lossless'}]]])
        self.assertTrue(got['skip'])

    def test_netease_does_not_answer(self):
        got = self.js("""
qq.in = true; await pollStatus(); ne.status = false; openAccount('ne'); await idle(); r.none = [body().includes('没有连上'), body().includes('没有回应'), body().includes('neAsk(true)'), calls()];
ne.status = true; ne.in = true; await neAsk(true); r.now = look();""")
        self.assertEqual(got['none'], [True, True, True, {}], '不知道有没有登录：不摆二维码')
        self.assertEqual(got['now'], 'card')


class PageTest(unittest.TestCase):
    def test_the_page(self):
        rail = PAGE[PAGE.index('<nav class="rail">'):PAGE.index('</nav>', PAGE.index('<nav class="rail">'))]
        self.assertIn('data-src="account" onclick="openAccount()"', rail)
        self.assertNotIn('openMusicSettings', rail)
        self.assertNotIn('设置</button>', rail)
        self.assertIn("if (tab === 'account') accEnter(); else if (was === 'account') accLeave();", fn(PAGE, 'switchTab'))
        self.assertIn('accVisible();', fn(PAGE, 'syncMusicVisibility'))
        self.assertIn("else if (st.open_ui_tab === 'account') openAccount('qq');", fn(PAGE, 'pollStatus'))
        self.assertRegex(PAGE, r"e\.data\.cmd === 'openAccount'\) \{[^}]*openAccount\('qq'\);")
        for gone in ('neQrStart', 'startQr(', 'showLoginPanel', 'loginPanelContainer', 'neOwn'):
            self.assertNotIn(gone, PAGE)


if __name__ == '__main__':
    unittest.main()
