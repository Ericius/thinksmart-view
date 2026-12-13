#!/opt/thinksmart-addons/venv/bin/python
"""Regression tests for R45: Unified /admin/ login across LAN/WAN/IPv6 proxies, no standalone sub-pages, first-visit nav 403 fix."""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import re
import sys
import tempfile
import textwrap
import types
import unittest
from http.cookies import SimpleCookie
from unittest import mock

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
IS_REPO = (HERE.parent / "home" / "thinksmart-home.py").is_file()
DEV_DIR = HERE.parent if IS_REPO else None

try:
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    HAS_AIOHTTP = True
except ImportError:
    HAS_AIOHTTP = False


def _resolve(installed: str, repo_rel: str) -> pathlib.Path:
    if IS_REPO and DEV_DIR is not None:
        p = DEV_DIR / repo_rel
        if p.exists():
            return p
    return pathlib.Path(installed)


def _load_mod(name: str, path: pathlib.Path):
    for d in (_resolve("/usr/local/bin", "kiosk"), _resolve("/usr/local/bin", "system/bin")):
        ds = str(d)
        if ds not in sys.path:
            sys.path.insert(0, ds)
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _dummy_req(remote: str, headers: dict[str, str]):
    return types.SimpleNamespace(remote=remote, headers=headers)


class TestUnifiedAuthUnit(unittest.TestCase):
    @unittest.skipUnless(HAS_AIOHTTP, "aiohttp required")
    def test_01_host_is_wan_and_first_visit_nav_origin_rules(self):
        ic_p = _resolve("/usr/local/bin/thinksmart-intercom.py", "intercom/thinksmart-intercom.py")
        ic = _load_mod("ts_r45_ic_unit", ic_p)

        # LAN reverse proxy exposing public domain or public IPv6/IPv4 (even with Host rewritten + X-Forwarded-Host)
        # AND local loopback FRP / unauthorized proxy are classified as WAN
        self.assertTrue(ic._host_is_wan({"Host": "lucky.example.com:8443"}, peer="192.168.1.1"))
        self.assertTrue(ic._host_is_wan({"Host": "[240e:1234::1]:8443"}, peer="192.168.1.1"))
        self.assertTrue(ic._host_is_wan({"Host": "8.8.8.8:8443"}, peer="192.168.1.1"))
        self.assertTrue(ic._host_is_wan({"Host": "192.168.1.88:18091", "X-Forwarded-Host": "lucky.example.com"}, peer="192.168.1.1"))
        self.assertTrue(ic._host_is_wan({"Host": "frp.example.com"}, peer="127.0.0.1", is_trusted_vpn=False))
        self.assertTrue(ic._host_is_wan({"Host": "127.0.0.1:18091", "X-Real-IP": "8.8.8.8"}, peer="127.0.0.1", is_trusted_vpn=False))
        self.assertFalse(ic._host_is_wan({"Host": "192.168.1.88:18091"}, peer="192.168.1.1"))
        self.assertFalse(ic._host_is_wan({"Host": "thinksmart.local:18091"}, peer="192.168.1.1"))
        self.assertFalse(ic._host_is_wan({"Host": "127.0.0.1:18091"}, peer="127.0.0.1"))
        self.assertFalse(ic._host_is_wan({"Host": "203.0.113.10:18443", "X-Real-IP": "203.0.113.10"}, peer="127.0.0.1", is_trusted_vpn=True))

        # Forwarded headers tag LAN/loopback proxy as X-TS-WAN=1, preserve HTTPS proto for LAN WAN proxy (strip client IPs), keep local LAN untagged
        fwd_lucky = ic._admin_fwd_headers({"Host": "[240e:1234::1]:8443", "X-Forwarded-Proto": "https", "X-Real-IP": "8.8.8.8"}, "192.168.1.1")
        self.assertEqual(fwd_lucky.get("X-TS-WAN"), "1")
        self.assertEqual(fwd_lucky.get("X-Forwarded-Proto"), "https")
        self.assertNotIn("X-Real-IP", fwd_lucky)
        fwd_lan = ic._admin_fwd_headers({"Host": "192.168.1.88:18091", "X-Forwarded-Proto": "https", "X-Real-IP": "192.168.1.99"}, "192.168.1.23")
        self.assertNotIn("X-TS-WAN", fwd_lan)
        self.assertNotIn("X-Forwarded-Proto", fwd_lan)
        self.assertNotIn("X-Real-IP", fwd_lan)
        fwd_lan_proxy = ic._admin_fwd_headers({"Host": "192.168.1.88:18091", "X-Forwarded-Proto": "https", "X-Real-IP": "1.2.3.4"}, "192.168.1.1")
        self.assertEqual(fwd_lan_proxy.get("X-TS-WAN"), "1")
        self.assertEqual(fwd_lan_proxy.get("X-Forwarded-Proto"), "https")
        self.assertNotIn("X-Real-IP", fwd_lan_proxy)

        # Cross-site top-level navigation (first click from external link) is allowed ONLY with is_top_nav=True and no Origin
        self.assertTrue(ic._msg_origin_ok(
            {"host": "192.168.1.88:18091", "sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"},
            peer="192.168.1.23",
            is_top_nav=True,
        ))
        self.assertTrue(ic._msg_origin_ok(
            {"host": "lucky.example.com:8443", "sec-fetch-site": "same-site", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"},
            peer="192.168.1.1",
            allow_wan_dir=True,
            is_top_nav=True,
        ))
        # Iframe/API/WS or requests carrying cross-site Origin MUST still be refused (403)
        self.assertFalse(ic._msg_origin_ok(
            {"host": "192.168.1.88:18091", "sec-fetch-site": "cross-site"},
            peer="192.168.1.23",
            is_top_nav=False,
        ))
        self.assertFalse(ic._msg_origin_ok(
            {"host": "192.168.1.88:18091", "sec-fetch-site": "cross-site", "origin": "https://evil.example"},
            peer="192.168.1.23",
            is_top_nav=True,
        ))

    def test_02_top_frame_guards_present_in_all_embedded_pages(self):
        ic_src = _resolve("/usr/local/bin/thinksmart-intercom.py", "intercom/thinksmart-intercom.py").read_text(encoding="utf-8")
        self.assertIn("if (window.top === window.self) { location.replace('/admin/#'", ic_src)
        self.assertIn('is_priv_ws = bool(request.get("ts_is_privileged"))', ic_src)
        self.assertIn('if not is_priv_ws:', ic_src)
        self.assertIn('(now_g - call_started_mono) > 1800.0', ic_src)

        study_src = _resolve("/usr/local/bin/thinksmart-study.py", "study/thinksmart-study.py").read_text(encoding="utf-8")
        self.assertIn("lan.bind(('127.0.0.1', PARENT_PORT))", study_src)
        self.assertNotIn("lan.bind(('0.0.0.0', PARENT_PORT))", study_src)

        study_html = _resolve("/usr/local/share/thinksmart-study/parent.html", "study/web/parent.html").read_text(encoding="utf-8")
        self.assertIn("if (window.top === window.self) { location.replace('/admin/#study'); }", study_html)

        tutor_html = _resolve("/usr/local/share/thinksmart-tutor/mobile.html", "tutor/web/mobile.html").read_text(encoding="utf-8")
        self.assertIn("if (window.top === window.self) { location.replace('/admin/#tutor'); }", tutor_html)

        adm_html = _resolve("/usr/local/share/thinksmart-admin/index.html", "admin/web/index.html").read_text(encoding="utf-8")
        for req_tok in ("访问安全与后台账号", "访问方式与账号安全", "vpnConfigured"):
            self.assertIn(req_tok, adm_html)
        for bad_tok in ("美国优化", "美国小鸡", "日本绿云", "法国", "取消后台密码", "取消登录密码", "panel.example.com"):
            self.assertNotIn(bad_tok, adm_html)


@unittest.skipUnless(HAS_AIOHTTP, "aiohttp required")
class TestUnifiedAuthHttp(unittest.IsolatedAsyncioTestCase):
    async def test_03_lucky_ipv6_lan_and_tunnel_auth_flow(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = pathlib.Path(td)
            adm_dir = tdp / "admin_state"
            adm_dir.mkdir(parents=True)
            sec_f = tdp / "proxy.secret"
            sec_f.write_text("unit-test-proxy-secret\n", encoding="utf-8")

            adm_p = _resolve("/usr/local/bin/thinksmart-admin.py", "admin/thinksmart-admin.py")
            adm_mod = _load_mod("ts_r45_adm_http", adm_p)
            ic_p = _resolve("/usr/local/bin/thinksmart-intercom.py", "intercom/thinksmart-intercom.py")
            ic_mod = _load_mod("ts_r45_ic_http", ic_p)

            orig_state_dir = adm_mod.STATE_DIR
            adm_mod.STATE_DIR = adm_dir
            adm_mod._PROXY_SECRET_CACHE = {"path": "", "sig": None, "val": ""}

            admin_obj = adm_mod.Admin()
            rec = adm_mod.hash_password("Secret#1234", "admin")
            admin_obj.auth.set_password_record(rec)
            adm_app = adm_mod.make_app(admin_obj)

            # Compile intercom_guard with isolated state dir & secret path
            ic_src = ic_p.read_text(encoding="utf-8")
            m = re.search(
                r"(    @web\.middleware\n    async def intercom_guard\(request, handler\):.*?\n        return await handler\(request\))",
                ic_src,
                re.S,
            )
            self.assertIsNotNone(m)
            guard_src = textwrap.dedent(m.group(1))
            orig_ic = (ic_mod.ADMIN_STATE_DIR, ic_mod._ADMIN_PROXY_SECRET_PATH, ic_mod._WAN_CFG_CACHE, ic_mod._WAN_SESS_CACHE, ic_mod._WAN_AUTH_CACHE)
            ic_mod.ADMIN_STATE_DIR = adm_dir
            ic_mod._ADMIN_PROXY_SECRET_PATH = sec_f
            ic_mod._WAN_CFG_CACHE = {"sig": "unset", "data": {}}
            ic_mod._WAN_SESS_CACHE = {"sig": "unset", "data": {}}
            ic_mod._WAN_AUTH_CACHE = {"sig": "unset", "data": {}}
            ic_mod._ADMIN_PROXY_SECRET_CACHE = {"sig": "unset", "val": ""}

            ns = dict(ic_mod.__dict__)
            ns["shutting_down"] = [False]
            exec(compile(guard_src, "<intercom_guard_r45>", "exec"), ns)
            intercom_guard = ns["intercom_guard"]

            try:
                async def _ok(txt):
                    async def _h(_req):
                        return web.Response(text=txt)
                    return _h

                async def _ws_h(req):
                    return web.Response(text="ws-ok")

                ic_app = web.Application(middlewares=[intercom_guard])
                ic_app.router.add_get("/", await _ok("video-call"))
                ic_app.router.add_get("/ws", _ws_h)
                ic_app.router.add_get("/study/", await _ok("study-ok"))
                ic_app.router.add_get("/tutor/", await _ok("tutor-ok"))
                ic_app.router.add_get("/api/messages", lambda _r: web.json_response({"ok": True}))
                ic_app.router.add_get("/admin/", lambda _r: web.Response(text="admin-page"))
                ic_app.router.add_get("/admin/api/session", lambda _r: web.json_response({"ok": True}))
                ic_app.router.add_get("/admin/api/songs", lambda _r: web.json_response({"ok": True}))
                ic_app.router.add_get("/admin/clash-ui/", lambda _r: web.Response(text="clash-ui"))

                # Helper to inject chosen remote peer into requests
                peer_box = ["192.168.1.23"]

                @web.middleware
                async def _set_peer(req, handler):
                    req = req.clone(remote=peer_box[0])
                    return await handler(req)

                wrapped_ic = web.Application(middlewares=[_set_peer, intercom_guard])
                for route in ic_app.router.routes():
                    wrapped_ic.router.add_route(route.method, route.resource.canonical, route.handler)

                with mock.patch.dict(os.environ, {"CREDENTIALS_DIRECTORY": str(tdp)}):
                    adm_mod._PROXY_SECRET_CACHE = {"path": "", "sig": None, "val": ""}
                    cli_ic = TestClient(TestServer(wrapped_ic))
                    cli_adm = TestClient(TestServer(adm_app))
                    await cli_ic.start_server()
                    await cli_adm.start_server()
                    try:
                        # 1. Lucky / IPv6 LAN proxy while wan_access=False -> all blocked 403
                        for host in ("lucky.example.com:8443", "[240e:1234::1]:8443"):
                            peer_box[0] = "192.168.1.1"
                            self.assertEqual((await cli_ic.get("/admin/", headers={"Host": host}, allow_redirects=False)).status, 403)
                            self.assertEqual((await cli_ic.get("/", headers={"Host": host}, allow_redirects=False)).status, 403)
                            self.assertEqual((await cli_ic.get("/tutor/", headers={"Host": host}, allow_redirects=False)).status, 403)
                            # admin.py must also treat _admin_fwd_headers(Host=lucky, peer=192.168.1.1) as WAN
                            fwd_h = ic_mod._admin_fwd_headers({"Host": host}, "192.168.1.1")
                            adm_r = await cli_adm.get("/admin/", headers=fwd_h)
                            self.assertEqual(adm_r.status, 403)

                        # 1b. Local loopback FRP / Cloudflared proxy while wan_access=False -> blocked 403
                        peer_box[0] = "127.0.0.1"
                        self.assertEqual((await cli_ic.get("/admin/", headers={"Host": "frp.example.com"}, allow_redirects=False)).status, 403)
                        self.assertEqual((await cli_ic.get("/?embed=call", headers={"Host": "frp.example.com"})).status, 403)
                        self.assertEqual((await cli_ic.get("/?embed=call", headers={"Host": "127.0.0.1:18091", "X-Real-IP": "8.8.8.8"})).status, 403)

                        # 2. Direct external IPv6 client when wan_access=False -> 403
                        peer_box[0] = "240e:1234::99"
                        self.assertEqual((await cli_ic.get("/admin/", headers={"Host": "[240e:1234::1]:18091"})).status, 403)
                        self.assertEqual((await cli_ic.get("/", headers={"Host": "[240e:1234::1]:18091"})).status, 403)

                        # 3. Direct LAN client with password configured:
                        #    - First-visit cross-site navigation to /admin/ gets 200 (NO 403 bug!)
                        #    - Standalone /, /tutor/, /study/ redirect 302 to /admin/#call / #tutor / #study
                        #    - Direct /?embed=call, /tutor/?embed=1, /study/?embed=1, /ws, /api/messages unauthenticated get 403!
                        peer_box[0] = "192.168.1.23"
                        lan_h = {"Host": "192.168.1.88:18091"}
                        first_nav = {**lan_h, "Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}
                        self.assertEqual((await cli_ic.get("/admin/", headers=first_nav)).status, 200)

                        r_root = await cli_ic.get("/", headers=first_nav, allow_redirects=False)
                        self.assertEqual(r_root.status, 302)
                        self.assertEqual(r_root.headers.get("Location"), "/admin/#call")

                        r_tut = await cli_ic.get("/tutor/", headers=first_nav, allow_redirects=False)
                        self.assertEqual(r_tut.status, 302)
                        self.assertEqual(r_tut.headers.get("Location"), "/admin/#tutor")

                        r_std = await cli_ic.get("/study/", headers=first_nav, allow_redirects=False)
                        self.assertEqual(r_std.status, 302)
                        self.assertEqual(r_std.headers.get("Location"), "/admin/#study")

                        # Typing /tutor/?embed=1 in browser address bar (document) redirects rather than opening standalone
                        r_doc_em = await cli_ic.get("/tutor/?embed=1", headers=first_nav, allow_redirects=False)
                        self.assertEqual(r_doc_em.status, 302)
                        self.assertEqual(r_doc_em.headers.get("Location"), "/admin/#tutor")

                        # Unauthenticated iframe / WS / API on LAN blocked 403; unauthenticated LAN /admin/* (including // & case-variants) rejected BEFORE waking upstream
                        for p_blk in ("/?embed=call", "/tutor/?embed=1", "/study/?embed=1", "/ws", "/api/messages"):
                            r_blk = await cli_ic.get(p_blk, headers={**lan_h, "Sec-Fetch-Site": "same-origin", "Sec-Fetch-Dest": "iframe"})
                            self.assertEqual(r_blk.status, 403, f"{p_blk} should be 403 without login on LAN")
                        self.assertEqual((await cli_ic.get("/admin/api/songs", headers=lan_h)).status, 401)
                        self.assertEqual((await cli_ic.get("/admin/API/songs", headers=lan_h)).status, 401)
                        self.assertEqual((await cli_ic.get("/admin/api/login", headers=lan_h)).status, 401)
                        self.assertEqual((await cli_ic.get("/admin//api/songs", headers=lan_h)).status, 404)
                        self.assertEqual((await cli_ic.get("/admin/wp-admin", headers=lan_h)).status, 404)
                        r_lan_cui = await cli_ic.get("/admin/clash-ui/", headers=lan_h, allow_redirects=False)
                        self.assertEqual(r_lan_cui.status, 302)
                        self.assertEqual(r_lan_cui.headers.get("Location"), "/admin/#clash")

                        # 4. LAN HTTP login sets BOTH ts_admin AND ts_wan cookies and returns full session metadata
                        fwd_login_get = ic_mod._admin_fwd_headers(lan_h, "192.168.1.23")
                        r_adm_login = await cli_adm.post(
                            "/admin/api/login",
                            json={"username": "admin", "password": "Secret#1234", "remember": True},
                            headers={**fwd_login_get, "Origin": "http://192.168.1.88:18091", "Sec-Fetch-Site": "same-origin"},
                        )
                        self.assertEqual(r_adm_login.status, 200)
                        login_j = await r_adm_login.json()
                        self.assertIn("lan_url", login_j)
                        self.assertIn("vpn_configured", login_j)
                        self.assertEqual(login_j.get("entry"), "lan")
                        self.assertGreaterEqual(int(login_j.get("sessions") or 0), 1)
                        sc = r_adm_login.headers.getall("Set-Cookie", [])
                        jar = SimpleCookie()
                        for c in sc:
                            jar.load(c)
                        self.assertIn("ts_admin", jar)
                        self.assertIn("ts_wan", jar)
                        tok = jar["ts_wan"].value

                        iframe_auth = {**lan_h, "Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "iframe", "Cookie": f"ts_wan={tok}"}
                        for p_ok in ("/?embed=call", "/tutor/?embed=1", "/study/?embed=1", "/admin/api/songs", "/admin/clash-ui/"):
                            self.assertEqual((await cli_ic.get(p_ok, headers=iframe_auth)).status, 200, p_ok)

                        # 5. Lucky reverse proxy WITH wan_access=True: first-visit /admin/ is 200, embedded subpages require login, logged in works
                        (adm_dir / "wan_access.json").write_text(json.dumps({"enabled": True}), encoding="utf-8")
                        peer_box[0] = "192.168.1.1"
                        lucky_first = {"Host": "[240e:1234::1]:8443", "Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}
                        self.assertEqual((await cli_ic.get("/admin/", headers=lucky_first)).status, 200)
                        r_lucky_root = await cli_ic.get("/", headers=lucky_first, allow_redirects=False)
                        self.assertEqual(r_lucky_root.status, 302)
                        self.assertEqual(r_lucky_root.headers.get("Location"), "/admin/#call")
                        # Unauthenticated iframe through Lucky still 403
                        self.assertEqual((await cli_ic.get("/?embed=call", headers={"Host": "[240e:1234::1]:8443", "Sec-Fetch-Site": "same-origin", "Sec-Fetch-Dest": "iframe"})).status, 403)
                        # Unauthenticated WAN clash-ui redirects to /admin/#clash before hitting upstream
                        r_cui_unauth = await cli_ic.get("/admin/clash-ui/", headers={"Host": "[240e:1234::1]:8443"}, allow_redirects=False)
                        self.assertEqual(r_cui_unauth.status, 302)
                        self.assertEqual(r_cui_unauth.headers.get("Location"), "/admin/#clash")
                        # Lucky HTTPS proxy preserves Secure flag when syncing ts_wan cookie (clear jar so ts_wan isn't auto-sent)
                        cli_adm.session.cookie_jar.clear()
                        lucky_https_fwd = ic_mod._admin_fwd_headers({"Host": "lucky.example.com", "X-Forwarded-Proto": "https", "Cookie": f"ts_admin={jar['ts_admin'].value}"}, "192.168.1.1")
                        r_https_sess = await cli_adm.get("/admin/api/session", headers=lucky_https_fwd)
                        self.assertEqual(r_https_sess.status, 200)
                        self.assertTrue(any("ts_wan=" in c and "Secure" in c for c in r_https_sess.headers.getall("Set-Cookie", [])))
                        # Authenticated iframe through Lucky with ts_wan succeeds 200
                        self.assertEqual((await cli_ic.get("/?embed=call", headers={"Host": "[240e:1234::1]:8443", "Sec-Fetch-Site": "same-origin", "Sec-Fetch-Dest": "iframe", "Cookie": f"ts_wan={tok}"})).status, 200)

                        # 6a. Web UI password removal is forbidden (must retain mandatory password auth)
                        r_rm_pw = await cli_adm.post(
                            "/admin/api/password",
                            json={"old": "Secret#1234", "remove": True},
                            headers={**fwd_login_get, "Origin": "http://192.168.1.88:18091", "Sec-Fetch-Site": "same-origin", "X-TS-Admin": "1", "Cookie": f"ts_admin={jar['ts_admin'].value}"},
                        )
                        self.assertEqual(r_rm_pw.status, 400)
                        cli_adm.session.cookie_jar.clear()

                        # 6b. Owner-only VPN tunnel: default GitHub config (ADMIN_VPN_TUNNEL_NETS="") refuses passwordless tunnel;
                        #     only when ADMIN_VPN_TUNNEL_NETS explicitly includes peer's X-Real-IP does :18443 bypass login
                        peer_box[0] = "127.0.0.1"
                        cgnat_h = {"Host": "100.64.0.1:18443", "X-Forwarded-Proto": "https", "X-Real-IP": "100.64.0.1"}
                        vpn_h = {"Host": "203.0.113.10:18443", "X-Forwarded-Proto": "https", "X-Real-IP": "203.0.113.10"}
                        with mock.patch.dict(os.environ, {"ADMIN_VPN_TUNNEL_NETS": ""}, clear=False):
                            self.assertEqual((await cli_ic.get("/?embed=call", headers=cgnat_h)).status, 403)
                            self.assertEqual((await cli_ic.get("/?embed=call", headers=vpn_h)).status, 403)
                            adm_no_vpn = await cli_adm.get("/admin/api/session", headers={**vpn_h, "X-TS-Peer": "127.0.0.1", "X-TS-Orig-Host": "203.0.113.10:18443", "X-TS-Proxy-Secret": "unit-test-proxy-secret"})
                            adm_no_vpn_j = await adm_no_vpn.json()
                            self.assertFalse(adm_no_vpn_j["logged_in"])
                            self.assertFalse(adm_no_vpn_j["vpn_configured"])

                        with mock.patch.dict(os.environ, {"ADMIN_VPN_TUNNEL_NETS": "203.0.113.10/32"}, clear=False):
                            self.assertEqual((await cli_ic.get("/?embed=call", headers=vpn_h)).status, 200)
                            self.assertEqual((await cli_ic.get("/?embed=call", headers=cgnat_h)).status, 403)
                            adm_ok_vpn = await cli_adm.get("/admin/api/session", headers={**vpn_h, "X-TS-Peer": "127.0.0.1", "X-TS-Orig-Host": "203.0.113.10:18443", "X-TS-Proxy-Secret": "unit-test-proxy-secret"})
                            adm_ok_vpn_j = await adm_ok_vpn.json()
                            self.assertTrue(adm_ok_vpn_j["logged_in"])
                            self.assertTrue(adm_ok_vpn_j["vpn_configured"])

                        # 7. Direct internal loopback (thinksmart-tutor capturing built-in camera on 127.0.0.1:18091) works without login
                        self.assertEqual((await cli_ic.get("/ws", headers={"Host": "127.0.0.1:18091"})).status, 200)
                    finally:
                        await cli_ic.close()
                        await cli_adm.close()
            finally:
                adm_mod.STATE_DIR = orig_state_dir
                adm_mod._PROXY_SECRET_CACHE = {"path": "", "sig": None, "val": ""}
                ic_mod.ADMIN_STATE_DIR, ic_mod._ADMIN_PROXY_SECRET_PATH, ic_mod._WAN_CFG_CACHE, ic_mod._WAN_SESS_CACHE, ic_mod._WAN_AUTH_CACHE = orig_ic

            # 8. Fresh GitHub flash seeding: _ensure_production_default_auth initializes admin/admin when auth.json is absent
            with tempfile.TemporaryDirectory() as td_seed:
                orig_seed_dir = adm_mod.STATE_DIR
                adm_mod.STATE_DIR = pathlib.Path(td_seed)
                try:
                    fresh_adm = adm_mod.Admin()
                    self.assertIsNone(fresh_adm.auth.record())
                    self.assertTrue(adm_mod._ensure_production_default_auth(fresh_adm))
                    self.assertFalse(adm_mod._ensure_production_default_auth(fresh_adm))
                    rec_seed = fresh_adm.auth.record()
                    self.assertIsNotNone(rec_seed)
                    self.assertEqual(fresh_adm.auth.username(), "admin")
                    self.assertTrue(adm_mod.verify_password("admin", rec_seed))
                finally:
                    adm_mod.STATE_DIR = orig_seed_dir


if __name__ == "__main__":
    unittest.main()
