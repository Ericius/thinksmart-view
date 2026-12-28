#!/opt/thinksmart/client/current/.venv/bin/python
"""r67 (Antigravity, 2026-12-14): Muse Realtime Voice Call (phone icon + full-duplex AEC bridge)."""
from __future__ import annotations

import ast
import asyncio
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import stat
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.dont_write_bytecode = True

try:
    import fcntl  # noqa: F401
    HAS_FCNTL = True
except ImportError:
    HAS_FCNTL = False

try:
    import numpy as np  # noqa: F401
except ImportError:
    np = None

try:
    import aiohttp  # noqa: F401
    from aiohttp.test_utils import TestClient, TestServer
except ImportError:
    aiohttp = None
    TestClient = None
    TestServer = None

TESTS_DIR = Path(__file__).resolve().parent
DEV_DIR = TESTS_DIR.parent
IS_REPO = (DEV_DIR / 'home' / 'thinksmart-home.py').is_file()
SYS_BIN = (DEV_DIR / 'system' / 'bin') if IS_REPO else Path('/usr/local/bin')
SYS_SBIN = (DEV_DIR / 'system' / 'sbin') if IS_REPO else Path('/usr/local/sbin')
CLIENT_ROOT = (
    (DEV_DIR / 'xiaozhi-client')
    if IS_REPO
    else (
        Path('/opt/thinksmart/client/1.0.0-self')
        if Path('/opt/thinksmart/client/1.0.0-self').is_dir()
        else Path('/opt/thinksmart/client/current')
    )
)
HOME_HTML = (DEV_DIR / 'home' / 'web' / 'index.html') if IS_REPO else Path('/usr/local/share/thinksmart-home/index.html')
HOME_PY = (DEV_DIR / 'home' / 'thinksmart-home.py') if IS_REPO else Path('/usr/local/bin/thinksmart-home.py')

for _p in (str(SYS_BIN), str(CLIENT_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_mod(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class StaticSyntaxAndPolicyTests(unittest.TestCase):
    def test_files_ast_and_future_annotations(self):
        targets = [
            SYS_SBIN / 'thinksmart-muse-voice',
            SYS_SBIN / 'thinksmart-muse-ctl',
            CLIENT_ROOT / 'thinksmart_client' / 'muse_voice.py',
            CLIENT_ROOT / 'thinksmart_client' / 'muse_api.py',
            CLIENT_ROOT / 'thinksmart_client' / 'web.py',
            CLIENT_ROOT / 'thinksmart_client' / 'app.py',
        ]
        for p in targets:
            if not p.is_file():
                continue
            src = p.read_text(encoding='utf-8')
            ast.parse(src, filename=str(p))
            self.assertIn('from __future__ import annotations', src, str(p))

        ctl_src = (SYS_SBIN / 'thinksmart-muse-ctl').read_text(encoding='utf-8')
        self.assertIn('"voice-start"', ctl_src)
        self.assertIn('"voice-stop"', ctl_src)
        self.assertIn('thinksmart-muse-voice', ctl_src)
        if IS_REPO:
            inst = (DEV_DIR / 'install.sh').read_text(encoding='utf-8')
            self.assertIn('system/sbin/thinksmart-muse-voice', inst)
            bridge_src = (CLIENT_ROOT / 'thinksmart_client' / 'bridge.py').read_text(encoding='utf-8')
            self.assertIn('duck_target', bridge_src)
            self.assertIn('call_gain', bridge_src)
            overlay_src = (DEV_DIR / 'monitor' / 'web' / 'home_overlay.js').read_text(encoding='utf-8')
            for marker in ('isMuseCall', 'isMuseMuted', '/api/muse/call/stop', 'window.__tsOpenHomeMuse'):
                self.assertIn(marker, overlay_src)
            v2_src = (DEV_DIR / 'xiaozhi-client' / 'web' / 'v2' / 'app.js').read_text(encoding='utf-8')
            self.assertIn('__tsOpenHomeMuse', v2_src)
            adm_html = (DEV_DIR / 'admin' / 'web' / 'index.html').read_text(encoding='utf-8')
            self.assertIn("status || '').toLowerCase() === 'control'", adm_html)

        voice_src = (SYS_SBIN / 'thinksmart-muse-voice').read_text(encoding='utf-8')
        for marker in ('--mic-threshold', 'DEFAULT_MIC_THRESHOLD = 150', '_load_vm_lease', '"barge_in"', 'Muse 语音通道刚关闭或正忙'):
            self.assertIn(marker, voice_src)

    def test_worker_distinguishes_voice_gate_from_busy_and_unavailable(self):
        vm = _load_mod('thinksmart_muse_voice_gate', SYS_SBIN / 'thinksmart-muse-voice')
        denied = b'{"error":{"code":"not_found","reason":"voice_gate_denied","message":"private"}}'
        for status in (403, 404):
            exc = ConnectionError(f'request refused: HTTP {status}')
            exc.status = status
            exc.body = denied
            self.assertTrue(vm._voice_gate_denied(exc))
            self.assertIn('未允许本次实时通话', vm._friendly_error(exc))
            self.assertNotIn('private', vm._friendly_error(exc))
            for data in (None, b'\xff', b'[]', b'{"error":null}', b'{"error":{"message":"voice_gate_denied"}}',
                         b' ' * 4096 + denied):
                exc.body = data
                self.assertFalse(vm._voice_gate_denied(exc))
                self.assertIn('暂不可用', vm._friendly_error(exc))
        for status, expected in ((400, '正忙'), (409, '正忙'), (502, '暂时繁忙'), (503, '暂时繁忙')):
            exc = ConnectionError(f'request refused: HTTP {status}')
            exc.status, exc.body = status, denied
            self.assertFalse(vm._voice_gate_denied(exc))
            self.assertIn(expected, vm._friendly_error(exc))

    def test_worker_uses_sdk_preference_and_never_borrows_another_lease(self):
        vm = _load_mod('thinksmart_muse_voice_r67', SYS_SBIN / 'thinksmart-muse-voice')
        default = dict(vm_id='a', vm_auth_token='token-a')
        chosen = dict(vm_id='b', vm_auth_token='token-b')
        service = types.SimpleNamespace(select_vm=mock.Mock(return_value=chosen))
        api = types.SimpleNamespace(vm_session_id=lambda v: v.get('vm_id'))
        pairing = dict(vm_id='a', preferred_vm_id='b')
        self.assertEqual(vm._select_voice_vm(service, api, [default, chosen], pairing), ('b', 'token-b'))
        service.select_vm.assert_called_once_with([default, chosen], preferred_vm_id='b')
        for key in ('vm_auth_token', 'vm_id'):
            with mock.patch.dict(chosen, {key: ''}):
                with self.assertRaises(ConnectionError):
                    vm._select_voice_vm(service, api, [default, chosen], pairing)

    def test_refresh_never_adopts_replacement_pairing(self):
        vm = _load_mod('thinksmart_muse_voice_r67', SYS_SBIN / 'thinksmart-muse-voice')
        original = dict(pairing_id='a', access_token='old', refresh_token='r')
        rotated = dict(original, access_token='new')
        config = mock.Mock(VALID='valid', pairing_owner=lambda x: x['pairing_id'])
        service, api = mock.Mock(), mock.Mock()
        def refresh():
            return vm._refresh_pairing(config, service, api, original, 'node', 'root')
        config.pairing_state.return_value = ('valid', rotated)
        self.assertEqual(refresh(), rotated)
        for state, record in [('valid', dict(rotated, pairing_id='b')), ('rejected', original), ('gone', None)]:
            config.pairing_state.return_value = (state, record)
            with self.assertRaises(ConnectionError):
                refresh()
        api.refresh_device_token.assert_not_called()
        config.save_json.assert_not_called()

    def test_worker_lease_cache_and_friendly_errors(self):
        vm = _load_mod('thinksmart_muse_voice_r67', SYS_SBIN / 'thinksmart-muse-voice')
        self.assertIn('刚关闭或正忙', vm._friendly_error(RuntimeError('request refused: HTTP 400')))
        self.assertIn('暂时繁忙', vm._friendly_error(RuntimeError('HTTP 502 Bad Gateway')))
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / 'vm-lease.json'
            vm._save_vm_lease(lp, {'owner': 'own1', 'saved_at': 10**12, 'vm_id': 'vm1', 'vm_auth_token': 'tok1'})
            # Future timestamp > VM_LEASE_TTL_S or old timestamp rejected; use time.time() for valid
            import time as _t
            vm._save_vm_lease(lp, {'owner': 'own1', 'saved_at': _t.time(), 'vm_id': 'vm1', 'vm_auth_token': 'tok1'})
            if os.name == 'posix':
                self.assertEqual(stat.S_IMODE(lp.stat().st_mode), 0o600)
            self.assertIsNotNone(vm._load_vm_lease(lp, 'own1'))
            self.assertIsNone(vm._load_vm_lease(lp, 'other'))
            self.assertIsNone(vm._load_vm_lease(lp, 'own1', 'vm2'))
            data = dict(owner='own1', vm_id='vm1', vm_auth_token='tok1', preferred_vm_id='vm1')
            vm._save_vm_lease(lp, dict(data, saved_at=_t.time()))
            self.assertIsNotNone(vm._load_vm_lease(lp, 'own1', 'vm1'))
            self.assertIsNone(vm._load_vm_lease(lp, 'own1'))
            vm._save_vm_lease(lp, dict(data, saved_at='nan'))
            self.assertIsNone(vm._load_vm_lease(lp, 'own1', 'vm1'))
            vm._clear_vm_lease(lp)
            self.assertFalse(lp.exists())


@unittest.skipUnless(HAS_FCNTL, 'POSIX fcntl required')
class FramingAndAudioConverterTests(unittest.TestCase):
    def test_pack_read_roundtrip_and_bounds(self):
        from thinksmart_client import muse_voice

        blob = muse_voice.pack_frame(muse_voice.FRAME_CTRL, b'{"type":"auth","token":"abc"}')

        async def _run():
            rd = asyncio.StreamReader()
            rd.feed_data(blob)
            rd.feed_eof()
            frame = await muse_voice.read_frame(rd)
            self.assertIsNotNone(frame)
            assert frame is not None
            self.assertEqual(frame[0], muse_voice.FRAME_CTRL)
            self.assertEqual(json.loads(frame[1].decode()), {'type': 'auth', 'token': 'abc'})
            self.assertIsNone(await muse_voice.read_frame(rd))

            bad = asyncio.StreamReader()
            bad.feed_data(muse_voice.FRAME_HDR.pack(muse_voice.FRAME_MIC, muse_voice.MAX_FRAME_BYTES + 1))
            with self.assertRaises(ValueError):
                await muse_voice.read_frame(bad)

        asyncio.run(_run())

    def test_converter_uplink_and_downlink_sizes(self):
        from thinksmart_client import muse_voice

        conv = muse_voice._AudioConverter()
        block_16k = [0.25 if (i % 4 == 0) else -0.25 for i in range(320)]  # 20 ms
        frames = []
        for _ in range(10):  # 200 ms -> expect ~5 frames of 1920 bytes (40 ms each)
            frames.extend(conv.feed_mic_16k(block_16k))
        self.assertGreaterEqual(len(frames), 4)
        for f in frames:
            self.assertEqual(len(f), muse_voice.VOICE_FRAME_BYTES)

        pcm24 = b'\x00\x10' * muse_voice.VOICE_FRAME_SAMPLES
        stereo48 = conv.decode_spk_24k_to_48k_stereo(pcm24)
        self.assertIsNotNone(stereo48)
        assert stereo48 is not None
        self.assertGreater(len(stereo48), 960)
        conv.reset_downlink()


@unittest.skipUnless(HAS_FCNTL, 'POSIX fcntl required')
class MuseCtlVoiceTests(unittest.TestCase):
    def test_voice_ctl_validation_and_auth_file(self):
        ctl = _load_mod('thinksmart_muse_ctl_r67', SYS_SBIN / 'thinksmart-muse-ctl')
        self.assertIn('voice-start', ctl.ALLOWED_SOCK_CMDS)
        self.assertIn('voice-stop', ctl.ALLOWED_SOCK_CMDS)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            run_dir = td_p / 'ctl_run'
            state_dir = td_p / 'state'
            venv_dir = td_p / 'venv'
            (venv_dir / 'bin').mkdir(parents=True)
            fake_vpy = venv_dir / 'bin' / 'python'
            fake_vpy.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
            os.chmod(fake_vpy, 0o755)
            worker = td_p / 'worker.py'
            worker.write_text('#!/usr/bin/env python3\nimport time\ntime.sleep(5)\n', encoding='utf-8')
            state_dir.mkdir(mode=0o700)
            (state_dir / 'sdk_token').write_text('mgst_' + ('a' * 42) + 'A\n', encoding='utf-8')
            (state_dir / 'pairing.json').write_text(json.dumps({'access_token': 'acc', 'refresh_token': 'ref'}), encoding='utf-8')

            fake_sock = td_p / 'voice.sock'
            if hasattr(socket, 'AF_UNIX'):
                srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                srv.bind(str(fake_sock))
            else:
                srv = None
                fake_sock.write_text('not-a-sock', encoding='utf-8')

            try:
                env_patch = {
                    'THINKSMART_MUSE_STATE_DIR': str(state_dir),
                    'THINKSMART_MUSE_RUN_DIR': str(run_dir),
                    'THINKSMART_MUSE_VENV': str(venv_dir),
                    'THINKSMART_MUSE_VOICE_WORKER': str(worker),
                    'THINKSMART_MUSE_VOICE_SOCK': str(fake_sock),
                }
                with mock.patch.dict(os.environ, env_patch, clear=False), \
                     mock.patch.object(ctl, '_muse_plugin_enabled', return_value=True):
                    bad = ctl.handle_sock_request({'cmd': 'voice-start', 'body': {'token': 'short', 'sock': str(fake_sock)}})
                    self.assertFalse(bad['ok'])
                    self.assertTrue(bad.get('bad_request'))

                    bad2 = ctl.handle_sock_request({'cmd': 'voice-start', 'body': {'token': '0123456789abcdef' * 2, 'sock': 'relative.sock'}})
                    self.assertFalse(bad2['ok'])

                    if srv is not None:
                        fake_proc = mock.Mock(pid=999999)
                        with mock.patch.object(ctl.subprocess, 'Popen', return_value=fake_proc) as popen_m:
                            ok_resp = ctl.handle_sock_request({
                                'cmd': 'voice-start',
                                'body': {'token': '0123456789abcdef' * 2, 'sock': str(fake_sock)},
                            })
                        self.assertTrue(ok_resp['ok'], ok_resp)
                        self.assertEqual(ok_resp['unit'], ctl.VOICE_UNIT_NAME)
                        popen_m.assert_called_once()
                        auth_p = run_dir / 'voice-auth.json'
                        self.assertTrue(auth_p.is_file())
                        self.assertEqual(json.loads(auth_p.read_text(encoding='utf-8'))['token'], '0123456789abcdef' * 2)
                        if os.name == 'posix':
                            self.assertEqual(stat.S_IMODE(auth_p.stat().st_mode), 0o600)

                        stop_resp = ctl.handle_sock_request({'cmd': 'voice-stop', 'body': {}})
                        self.assertTrue(stop_resp['ok'])
                        self.assertTrue(stop_resp['stopped'])
                        self.assertFalse(auth_p.exists())

                        lease_p = run_dir / 'vm-lease.json'
                        lease_p.write_text('{"vm_id":"v1"}', encoding='utf-8')
                        ctl._clear_voice_lease_cache()
                        self.assertFalse(lease_p.exists())
            finally:
                if srv is not None:
                    srv.close()


@unittest.skipUnless(hasattr(socket, 'AF_UNIX') and hasattr(asyncio, 'start_unix_server'), 'AF_UNIX required')
class MuseVoiceManagerUnixTests(unittest.TestCase):
    def test_full_duplex_call_lifecycle_barge_in_transcript_and_hangup(self):
        from thinksmart_client import muse_api, muse_voice, plugins

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            inbox_p = td_p / 'inbox.json'
            voice_sock = td_p / 'voice.sock'
            ctl_sock = td_p / 'ctl.sock'
            ctl_sock.write_text('', encoding='utf-8')  # only path placeholder; _unix_ndjson_request mocked

            class FakePlayer:
                def __init__(self):
                    self.pushed = []
                    self.trimmed = []

                def push(self, arr):
                    self.pushed.append(arr)

                def trim(self, sec):
                    self.trimmed.append(sec)

                def buffered(self):
                    return 0.0

            class FakeBackground:
                target = 1.0

            class FakeClient:
                def __init__(self):
                    self.state = 'idle'
                    self._active_route = 'default'
                    self.keys = types.SimpleNamespace(mic_on=True)
                    self.ptt_held = False
                    self.uploading = False
                    self.vad_ended = False
                    self.recognising = False
                    self.awaiting_text = False
                    self.hub_pending = False
                    self.deadline = None
                    self.backlog = None
                    self.ring = None
                    self.preview = None
                    self.sounds_played = []
                    self.toasts = []
                    self.states_published = []
                    self.audio = types.SimpleNamespace(
                        player=FakePlayer(),
                        background=FakeBackground(),
                        aec_hold=False,
                        want_mic_level=False,
                    )
                    self.events = types.SimpleNamespace(
                        publish=lambda ev, data: (
                            self.toasts.append(data) if ev == 'toast' else self.states_published.append((ev, data))
                        )
                    )

                def _intercom_active(self):
                    return False

                def _muse_call_active(self):
                    return bool(getattr(self, 'muse_voice', None) and self.muse_voice.active)

                def background_target(self):
                    return 0.0 if self._muse_call_active() else 1.0

                def set_state(self, st):
                    self.state = st
                    mc = self._muse_call_active()
                    self.audio.aec_hold = (st != 'idle') or mc
                    self.audio.want_mic_level = (st != 'idle') or mc
                    self.states_published.append(('state', {'state': st, 'active_route': self._active_route}))

                def play(self, name):
                    self.sounds_played.append(name)

                def cancel_internal_say(self, _tag):
                    return 0

                def mic_off_toast(self):
                    return False

            async def _run():
                client = FakeClient()
                mgr = muse_voice.MuseVoiceManager(client, sock_path=voice_sock, ctl_sock=str(ctl_sock), allow_self_uid=True)
                client.muse_voice = mgr
                worker_task_holder = []

                async def _mock_worker(tok: str, sp: Path):
                    rd, wr = await asyncio.open_unix_connection(str(sp))
                    try:
                        wr.write(muse_voice.pack_frame(muse_voice.FRAME_CTRL, json.dumps({'type': 'auth', 'token': tok}).encode()))
                        wr.write(muse_voice.pack_frame(muse_voice.FRAME_CTRL, json.dumps({'type': 'state', 'state': 'listening'}).encode()))
                        wr.write(muse_voice.pack_frame(muse_voice.FRAME_CTRL, json.dumps({'type': 'state', 'state': 'speaking'}).encode()))
                        wr.write(muse_voice.pack_frame(muse_voice.FRAME_CTRL, json.dumps({'type': 'transcript_delta', 'response_id': 'r1', 'text': '你好，'}).encode()))
                        wr.write(muse_voice.pack_frame(muse_voice.FRAME_SPK, b'\x00\x04' * 960))
                        wr.write(muse_voice.pack_frame(muse_voice.FRAME_FLUSH, b''))
                        wr.write(muse_voice.pack_frame(muse_voice.FRAME_CTRL, json.dumps({'type': 'transcript_delta', 'response_id': 'r2', 'text': '已查好'}).encode()))
                        wr.write(muse_voice.pack_frame(muse_voice.FRAME_CTRL, json.dumps({'type': 'transcript_done', 'response_id': 'r2', 'text': '已查好，明天晴转多云。'}).encode()))
                        await wr.drain()

                        # Wait for a mic frame from client and hangup
                        got_mic = False
                        while True:
                            fr = await asyncio.wait_for(muse_voice.read_frame(rd), timeout=3.0)
                            if fr is None:
                                break
                            if fr[0] == muse_voice.FRAME_MIC:
                                got_mic = len(fr[1]) == muse_voice.VOICE_FRAME_BYTES
                            elif fr[0] == muse_voice.FRAME_CTRL:
                                msg = json.loads(fr[1].decode())
                                if msg.get('type') == 'hangup':
                                    self.assertTrue(got_mic)
                                    wr.write(muse_voice.pack_frame(muse_voice.FRAME_CTRL, json.dumps({'type': 'state', 'state': 'ended', 'reason': 'user'}).encode()))
                                    await wr.drain()
                                    break
                    finally:
                        wr.close()

                ctl_calls = []

                def fake_unix_ctl(_sock, payload, timeout=12.0):
                    ctl_calls.append(payload['cmd'])
                    if payload['cmd'] == 'voice-start':
                        tok = payload['body']['token']
                        sp = Path(payload['body']['sock'])
                        loop = client.muse_voice._loop
                        assert loop is not None
                        loop.call_soon_threadsafe(lambda: worker_task_holder.append(asyncio.create_task(_mock_worker(tok, sp))))
                        return {'ok': True}
                    if payload['cmd'] == 'voice-stop':
                        return {'ok': True, 'stopped': True}
                    return {'ok': False}

                with mock.patch.dict(os.environ, {'THINKSMART_MUSE_INBOX': str(inbox_p)}, clear=False), \
                     mock.patch.object(plugins, 'is_plugin_enabled', return_value=True), \
                     mock.patch.object(muse_api, '_unix_ndjson_request', side_effect=fake_unix_ctl):
                    st, data = await mgr.start()
                    self.assertEqual(st, 200, data)
                    self.assertTrue(mgr.active)
                    self.assertEqual(client._active_route, 'muse')
                    self.assertTrue(client.audio.aec_hold)
                    self.assertEqual(client.background_target(), 0.0)

                    # Pump 5 * 20 ms 16 kHz blocks -> produces >= 2 frames of 40 ms 24 kHz PCM16LE
                    blk = [0.1] * 320
                    for _ in range(5):
                        mgr.on_mic_block(blk)
                    for _ in range(60):
                        if muse_api.read_inbox(inbox_p):
                            break
                        await asyncio.sleep(0.05)

                    snap = mgr.snapshot()
                    self.assertTrue(snap['active'])
                    self.assertGreater(len(client.audio.player.pushed), 0)
                    self.assertGreaterEqual(len(client.audio.player.trimmed), 2)
                    saved = muse_api.read_inbox(inbox_p)
                    self.assertEqual(len(saved), 1)
                    self.assertEqual(saved[0]['status'], 'call')
                    self.assertIn('明天晴转多云', saved[0]['text'])

                    st2, stop_data = await mgr.stop(reason='user')
                    self.assertEqual(st2, 200)
                    self.assertTrue(stop_data['stopped'])
                    self.assertFalse(mgr.active)
                    self.assertEqual(client.state, 'idle')
                    self.assertEqual(client._active_route, 'default')
                    self.assertFalse(client.audio.aec_hold)
                    self.assertEqual(client.background_target(), 1.0)
                    self.assertIn('wake_plain', client.sounds_played)
                    self.assertIn('bye', client.sounds_played)
                    self.assertEqual(ctl_calls, ['voice-start', 'voice-stop'])
                    self.assertFalse(voice_sock.exists())
                    if worker_task_holder:
                        await asyncio.gather(*worker_task_holder, return_exceptions=True)

            asyncio.run(_run())

    def test_pre_connect_drop_mute_barge_in_drain_and_graceful_stop(self):
        from thinksmart_client import muse_api, muse_voice, plugins

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            inbox_p = td_p / 'inbox.json'
            voice_sock = td_p / 'voice2.sock'
            ctl_sock = td_p / 'ctl2.sock'
            ctl_sock.write_text('', encoding='utf-8')

            class FakePlayer:
                def __init__(self):
                    self.buf_s = 0.0
                    self.pushed = []
                    self.trimmed = []

                def push(self, arr):
                    self.pushed.append(arr)

                def trim(self, sec):
                    self.buf_s = 0.0
                    self.trimmed.append(sec)

                def buffered(self):
                    return self.buf_s

            class FakeClient:
                def __init__(self):
                    self.state = 'idle'
                    self._active_route = 'default'
                    self.keys = types.SimpleNamespace(mic_on=True)
                    self.ptt_held = False
                    self.uploading = False
                    self.vad_ended = False
                    self.recognising = False
                    self.awaiting_text = False
                    self.hub_pending = False
                    self.deadline = None
                    self.backlog = None
                    self.ring = None
                    self.preview = None
                    self.audio = types.SimpleNamespace(
                        player=FakePlayer(),
                        background=types.SimpleNamespace(target=1.0),
                        aec_hold=False,
                        want_mic_level=False,
                    )
                    self.events = types.SimpleNamespace(publish=lambda *_a: None)

                def _intercom_active(self):
                    return False

                def _muse_call_active(self):
                    return bool(getattr(self, 'muse_voice', None) and self.muse_voice.active)

                def background_target(self):
                    return 0.0 if self._muse_call_active() else 1.0

                def set_state(self, st):
                    self.state = st

                def play(self, _name):
                    pass

                def cancel_internal_say(self, _tag):
                    return 0

                def mic_off_toast(self):
                    return False

            async def _run():
                client = FakeClient()
                mgr = muse_voice.MuseVoiceManager(client, sock_path=voice_sock, ctl_sock=str(ctl_sock), allow_self_uid=True)
                client.muse_voice = mgr
                worker_holder = []
                rx_mics = []
                rx_ctrls = []
                stop_gate = asyncio.Event()

                async def _mock_worker(tok: str, sp: Path):
                    rd, wr = await asyncio.open_unix_connection(str(sp))
                    try:
                        wr.write(muse_voice.pack_frame(muse_voice.FRAME_CTRL, json.dumps({'type': 'auth', 'token': tok}).encode()))
                        await wr.drain()
                        await asyncio.sleep(0.05)
                        wr.write(muse_voice.pack_frame(muse_voice.FRAME_CTRL, json.dumps({'type': 'state', 'state': 'listening'}).encode()))
                        await wr.drain()

                        # Wait for first mic frame (muted zero frame) then send SPK + response_done
                        async def _read_loop():
                            while True:
                                fr = await muse_voice.read_frame(rd)
                                if fr is None:
                                    break
                                if fr[0] == muse_voice.FRAME_MIC:
                                    rx_mics.append(fr[1])
                                elif fr[0] == muse_voice.FRAME_CTRL:
                                    m = json.loads(fr[1].decode())
                                    rx_ctrls.append(m)
                                    if m.get('type') == 'hangup':
                                        await asyncio.sleep(0.08)
                                        wr.write(muse_voice.pack_frame(muse_voice.FRAME_CTRL, json.dumps({'type': 'state', 'state': 'ended', 'reason': 'user'}).encode()))
                                        await wr.drain()
                                        stop_gate.set()
                                        break

                        rt = asyncio.create_task(_read_loop())
                        for _ in range(40):
                            if rx_mics:
                                break
                            await asyncio.sleep(0.02)

                        client.audio.player.buf_s = 0.15
                        wr.write(muse_voice.pack_frame(muse_voice.FRAME_SPK, b'\x00\x02' * 960))
                        wr.write(muse_voice.pack_frame(muse_voice.FRAME_CTRL, json.dumps({'type': 'response_done', 'response_id': 'r1', 'status': 'completed'}).encode()))
                        await wr.drain()
                        await rt
                    finally:
                        wr.close()

                ctl_calls = []

                def fake_ctl(_sock, payload, timeout=12.0):
                    ctl_calls.append(payload['cmd'])
                    if payload['cmd'] == 'voice-start':
                        tok = payload['body']['token']
                        sp = Path(payload['body']['sock'])
                        assert mgr._loop is not None
                        mgr._loop.call_soon_threadsafe(lambda: worker_holder.append(asyncio.create_task(_mock_worker(tok, sp))))
                        return {'ok': True}
                    return {'ok': True, 'stopped': True}

                with mock.patch.dict(os.environ, {'THINKSMART_MUSE_INBOX': str(inbox_p)}, clear=False), \
                     mock.patch.object(plugins, 'is_plugin_enabled', return_value=True), \
                     mock.patch.object(muse_api, '_unix_ndjson_request', side_effect=fake_ctl):
                    await mgr.start()
                    # Pre-connect blocks must be dropped cleanly
                    mgr.on_mic_block([0.3] * 320)
                    await asyncio.sleep(0.01)
                    assert mgr._mic_q is not None
                    self.assertTrue(mgr._mic_q.empty())

                    # Wait for listening then mute
                    for _ in range(40):
                        if client.state == 'listening':
                            break
                        await asyncio.sleep(0.02)
                    self.assertEqual(client.state, 'listening')

                    ms_st, ms_j = await mgr.set_muted(True)
                    self.assertEqual(ms_st, 200)
                    self.assertTrue(ms_j['muted'])
                    for _ in range(4):
                        mgr.on_mic_block([0.5] * 320)
                    for _ in range(40):
                        if rx_mics:
                            break
                        await asyncio.sleep(0.02)
                    self.assertTrue(rx_mics)
                    self.assertEqual(rx_mics[0], b'\x00' * muse_voice.VOICE_FRAME_BYTES)

                    # Worker sent SPK -> speaking; once buffer drains -> listening
                    for _ in range(40):
                        if client.state == 'speaking':
                            break
                        await asyncio.sleep(0.02)
                    self.assertEqual(client.state, 'speaking')
                    client.audio.player.buf_s = 0.0
                    for _ in range(40):
                        if client.state == 'listening':
                            break
                        await asyncio.sleep(0.03)
                    self.assertEqual(client.state, 'listening')

                    # Unmute + barge-in sends ctrl barge_in & trims player
                    await mgr.set_muted(False)
                    bg_st, _ = await mgr.barge_in()
                    self.assertEqual(bg_st, 200)
                    await asyncio.sleep(0.03)
                    self.assertTrue(any(m.get('type') == 'barge_in' for m in rx_ctrls))

                    # Stop waits for ended before voice-stop
                    st_stop, _ = await mgr.stop(reason='user')
                    self.assertEqual(st_stop, 200)
                    self.assertTrue(stop_gate.is_set())
                    self.assertEqual(mgr._reason, 'user')
                    if worker_holder:
                        await asyncio.gather(*worker_holder, return_exceptions=True)

            asyncio.run(_run())


class AppAndWebRouteTests(unittest.TestCase):
    def test_app_guards_in_source(self):
        app_src = (CLIENT_ROOT / 'thinksmart_client' / 'app.py').read_text(encoding='utf-8')
        for marker in (
            'def _muse_call_active(self) -> bool:',
            'self.muse_voice = muse_voice.MuseVoiceManager(self)',
            'self.muse_voice.on_mic_block(block)',
            "self.muse_voice.stop(reason='mic_off')",
            "self.muse_voice.stop(reason='plugin_disabled')",
            "self.muse_voice.stop(reason='alarm_ringing')",
            "self.muse_voice.stop(reason='intercom')",
            'await self.muse_voice.barge_in()',
            "'muse_call_muted':",
            'and not self._muse_call_active()',
            'or self._muse_call_active()',
        ):
            self.assertIn(marker, app_src)

    @unittest.skipUnless(np is not None, 'numpy required')
    def test_music_bridge_ducks_during_active_muse_call(self):
        from thinksmart_client import bridge

        class _DummyPlayer:
            level = 0.0
            _sounding = False

        saved_meta = dict(bridge._hold_meta)
        saved_disabled = bridge._disabled.is_set()
        saved_held = bridge._speaker_held.is_set()
        bridge._disabled.clear()
        bridge._speaker_held.clear()
        try:
            pcm_block = np.full((960, 2), 0.5, dtype=np.float32)
            bridge._hold_meta['client'] = types.SimpleNamespace(_muse_call_active=lambda: True)
            bridge._pcm_q.put_nowait(pcm_block.copy())
            out_duck = np.zeros((960, 2), dtype=np.float32)
            st_duck = {'rem': np.zeros((0, 2), dtype=np.float32), 'last_flush': bridge._flush_seq, 'call_gain': 0.15}
            bridge.mix_music_into_player(_DummyPlayer(), out_duck, 960, st_duck)
            self.assertLess(float(np.max(np.abs(out_duck))), 0.1)

            bridge._hold_meta['client'] = types.SimpleNamespace(_muse_call_active=lambda: False)
            bridge._pcm_q.put_nowait(pcm_block.copy())
            out_full = np.zeros((960, 2), dtype=np.float32)
            st_full = {'rem': np.zeros((0, 2), dtype=np.float32), 'last_flush': bridge._flush_seq, 'call_gain': 1.0}
            bridge.mix_music_into_player(_DummyPlayer(), out_full, 960, st_full)
            self.assertGreater(float(np.max(np.abs(out_full))), 0.4)
        finally:
            while not bridge._pcm_q.empty():
                try:
                    bridge._pcm_q.get_nowait()
                except Exception:
                    break
            bridge._hold_meta.update(saved_meta)
            if saved_disabled:
                bridge._disabled.set()
            if saved_held:
                bridge._speaker_held.set()

    @unittest.skipUnless(aiohttp is not None, 'aiohttp required')
    def test_client_web_and_home_proxy_routes(self):
        try:
            from thinksmart_client import muse_api, plugins, web as client_web
        except (ImportError, OSError) as exc:
            self.skipTest(f'thinksmart_client runtime unavailable: {exc}')

        class _FakeWebClient:
            state = 'idle'
            _active_route = 'default'
            ptt_held = False
            cfg = {'muse_wake_enabled': False, 'muse_wake_word': '你好缪斯'}
            keys = types.SimpleNamespace(mic_on=True)
            events = types.SimpleNamespace(queues=set(), no_level_queues=set(), publish=lambda *_a, **_kw: None)
            models = {'current': None, 'options': []}
            audio = types.SimpleNamespace(mic_level=0.0, player=types.SimpleNamespace(level=0.0, buffered=lambda: 0.0))

            def snapshot(self, brief=False):
                return {'status': {'state': 'idle'}}

            def _muse_call_active(self):
                return True

            def _intercom_active(self):
                return False

            def _close_phase_socket(self):
                return None

            def __getattr__(self, _name):
                return mock.AsyncMock(return_value=None)

        fake_client = _FakeWebClient()
        fake_mv = types.SimpleNamespace(
            active=True,
            snapshot=lambda: {'active': True, 'state': 'listening', 'muted': False, 'started_at': 100, 'connected_at': 101, 'duration_s': 4, 'live_text': '测试字幕', 'error': '', 'reason': ''},
            start=mock.AsyncMock(return_value=(200, {'ok': True, 'voice_call': {'active': True, 'state': 'connecting', 'muted': False}})),
            stop=mock.AsyncMock(return_value=(200, {'ok': True, 'stopped': True, 'voice_call': {'active': False, 'state': 'idle', 'muted': False}})),
            set_muted=mock.AsyncMock(return_value=(200, {'ok': True, 'muted': True, 'voice_call': {'active': True, 'state': 'listening', 'muted': True}})),
            barge_in=mock.AsyncMock(return_value=(200, {'ok': True, 'voice_call': {'active': True, 'state': 'listening', 'muted': False}})),
            shutdown=mock.AsyncMock(return_value=None),
        )
        fake_client.muse_voice = fake_mv

        async def _run():
            dirty_items = [
                {'id': 'c1', 'at': 1, 'role': 'muse', 'status': 'control', 'source': 'cloud', 'text': '音乐控制：{"ok": true}'},
                {'id': 'd1', 'at': 2, 'role': 'muse', 'status': 'done', 'source': 'voice_call', 'text': '你好，我在听'},
            ]
            with mock.patch.object(plugins, 'is_plugin_enabled', return_value=True), \
                 mock.patch.object(muse_api, 'probe_muse', return_value={'connected': True, 'paired': True, 'muse_name': 'Muse'}), \
                 mock.patch.object(muse_api, 'read_inbox', return_value=dirty_items):
                app = client_web.make_app(fake_client, display_ctl=object())
                srv = TestServer(app)
                cli = TestClient(srv)
                await cli.start_server()
                try:
                    r_st = await cli.get('/api/muse/call/status')
                    self.assertEqual(r_st.status, 200)
                    j_st = await r_st.json()
                    self.assertTrue(j_st['voice_call']['active'])
                    self.assertEqual(j_st['voice_call']['live_text'], '测试字幕')

                    r_ms = await cli.get('/api/muse/status')
                    self.assertEqual(r_ms.status, 200)
                    j_ms = await r_ms.json()
                    self.assertTrue(j_ms['voice_call']['active'])
                    self.assertEqual([x['id'] for x in j_ms['inbox']], ['d1'])

                    r_ptt = await cli.post('/api/muse/ptt/start', json={'seq': 1})
                    self.assertEqual(r_ptt.status, 409)

                    r_go = await cli.post('/api/muse/call/start', json={})
                    self.assertEqual(r_go.status, 200)
                    fake_mv.start.assert_awaited_once()

                    r_mute_bad = await cli.post('/api/muse/call/mute', json={'muted': 'yes'})
                    self.assertEqual(r_mute_bad.status, 400)
                    r_mute = await cli.post('/api/muse/call/mute', json={'muted': True})
                    self.assertEqual(r_mute.status, 200)
                    fake_mv.set_muted.assert_awaited_once_with(True)

                    r_barge = await cli.post('/api/muse/call/barge-in', json={})
                    self.assertEqual(r_barge.status, 200)
                    fake_mv.barge_in.assert_awaited_once()

                    r_end = await cli.post('/api/muse/call/stop', json={})
                    self.assertEqual(r_end.status, 200)
                    fake_mv.stop.assert_awaited_once()
                finally:
                    await cli.close()

            # Verify hook_device_music summarizes cleanly without JSON code or control inbox pollution
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                pol = client_web._muse_policy
                assert pol is not None
                pol_p = td_p / 'policy.json'
                inb_p = td_p / 'inbox.json'
                pol.save_policy({'permissions': {k: True for k in pol.PERMISSION_IDS}}, path=pol_p)
                raw_json_res = json.dumps({
                    'ok': True, 'state': 'playing',
                    'track': {'title': '舍得', 'artist': '阿黛鹅', 'cover': 'https://y.gtimg.cn/music/photo_new/T002R300x300M000123.jpg'},
                }, ensure_ascii=False)
                with mock.patch.dict(os.environ, {'THINKSMART_MUSE_POLICY_FILE': str(pol_p), 'THINKSMART_MUSE_INBOX': str(inb_p)}), \
                     mock.patch.object(client_web._plugins, 'is_plugin_enabled', return_value=True), \
                     mock.patch.object(client_web.muse_hook_handlers._bridge, 'dispatch_ecosystem_tool', new=mock.AsyncMock(return_value=raw_json_res)):
                    pol.invalidate_cache()
                    h_app = client_web.make_muse_hook_app(fake_client)
                    async with TestClient(TestServer(h_app)) as h_cli:
                        mr = await h_cli.post('/device/music', json={'action': 'play', 'query': '舍得'})
                        self.assertEqual(mr.status, 200)
                        mj = await mr.json()
                        self.assertIn('舍得', mj['message'])
                        self.assertNotIn('{', mj['message'])
                        self.assertNotIn('https://', mj['message'])
                        self.assertEqual(muse_api.read_inbox(inb_p), [])

        asyncio.run(_run())

        home_src = HOME_PY.read_text(encoding='utf-8')
        for marker in (
            "add_post('/api/home/muse/call/start', muse_call_start_api)",
            "add_post('/api/home/muse/call/stop', muse_call_stop_api)",
            "add_post('/api/home/muse/call/mute', muse_call_mute_api)",
            "add_post('/api/home/muse/call/barge-in', muse_call_barge_in_api)",
            "'/api/muse/call/start'",
            "'/api/muse/call/stop'",
            "'/api/muse/call/mute'",
            "'/api/muse/call/barge-in'",
        ):
            self.assertIn(marker, home_src)


class MusePagePhoneUiTests(unittest.TestCase):
    def test_phone_button_css_html_js_contracts(self):
        html = HOME_HTML.read_text(encoding='utf-8')
        css = html[html.index('<style id="muse-page-css">'):html.index('</head>')]
        self.assertEqual(re.findall(r'\d+\.\d+px', css), [])
        sizes = [int(x) for x in re.findall(r'font-size:\s*(\d+)px', css)]
        self.assertTrue(sizes and min(sizes) >= 15, sizes)
        weights = {int(x) for x in re.findall(r'font-weight:\s*(\d+)', css)}
        self.assertTrue(weights <= {400, 700}, weights)

        for marker in (
            'id="museCallBtn"',
            'id="museCallTm"',
            'id="museCallActs"',
            'id="museMuteBtn"',
            'id="museBargeBtn"',
            'class="ms-orb-img"',
            'src="/muse-avatar.jpg"',
            '.ms-call',
            '.ms-call.conn, .ms-call.active',
            '.ms-call-act',
            '#ef4444',
            '#dc2626',
            '/api/home/muse/call/start',
            '/api/home/muse/call/stop',
            '/api/home/muse/call/mute',
            '/api/home/muse/call/barge-in',
            'isMuseCallActive',
            'syncMuseCallUi',
            'isMuseNoiseEntry',
            'y.gtimg.cn/music/photo_new/',
            'd.openMuse',
            'call: \'语音通话\'',
        ):
            self.assertIn(marker, html)

        # Phone button must sit right inside .ms-head-r before #museRefBtn
        head_r = html[html.index('<div class="ms-head-r">'):html.index('<div class="ms-body">')]
        self.assertIn('id="museCallBtn"', head_r)
        self.assertLess(head_r.index('id="museCallBtn"'), head_r.index('id="museRefBtn"'))

        avatar = HOME_HTML.parent / 'muse-avatar.jpg'
        self.assertTrue(avatar.is_file(), f'missing {avatar}')
        raw = avatar.read_bytes()
        self.assertTrue(raw.startswith(b'\xff\xd8\xff'))
        self.assertLessEqual(len(raw), 65536)

        home_src = HOME_PY.read_text(encoding='utf-8')
        self.assertIn("add_get('/muse-avatar.jpg', static_file('muse-avatar.jpg', 'image/jpeg'))", home_src)
        self.assertIn("if is_text:", home_src)
        for marker in ('user_live_text', 'live_user_text', 'liveUserBubbleHtml'):
            self.assertIn(marker, html)
        self.assertLess(html.index('liveUserBubbleHtml + liveBubbleHtml'), len(html))


class UserTranscriptTrackerAndStreamTapTests(unittest.TestCase):
    def test_tracker_delta_completed_suppressed_fallback_and_flush(self):
        vm = _load_mod('thinksmart_muse_voice_utr', SYS_SBIN / 'thinksmart-muse-voice')

        class _FakeTx:
            def __init__(self):
                self.events = []

            def enqueue_json(self, obj):
                self.events.append(obj)

        tx = _FakeTx()
        tr = vm._UserTranscriptTracker(tx)

        # 1. Normal delta -> completed
        tr.feed({'type': 'input_audio_buffer.speech_started', 'item_id': 'u1'})
        tr.feed({'type': 'conversation.item.input_audio_transcription.delta', 'item_id': 'u1', 'delta': '明天'})
        tr.feed({'type': 'conversation.item.input_audio_transcription.delta', 'item_id': 'u1', 'delta': '天气'})
        tr.feed({'type': 'conversation.item.input_audio_transcription.completed', 'item_id': 'u1', 'transcript': '明天北京天气怎么样'})
        # Exact duplicate ignored
        tr.feed({'type': 'conversation.item.input_audio_transcription.completed', 'item_id': 'u1', 'transcript': '明天北京天气怎么样'})
        self.assertEqual(
            tx.events,
            [
                {'type': 'user_transcript_delta', 'item_id': 'u1', 'text': '明天'},
                {'type': 'user_transcript_delta', 'item_id': 'u1', 'text': '天气'},
                {'type': 'user_transcript_done', 'item_id': 'u1', 'text': '明天北京天气怎么样'},
            ],
        )

        # 2. Suppressed turn clears live text and blocks late completed
        tx.events.clear()
        tr.feed({'type': 'input_audio_buffer.speech_started', 'item_id': 'u2'})
        tr.feed({'type': 'conversation.item.input_audio_transcription.delta', 'item_id': 'u2', 'delta': '嗯'})
        tr.feed({'type': 'hatch.voice.input_suppressed', 'item_id': 'u2'})
        tr.feed({'type': 'conversation.item.input_audio_transcription.completed', 'item_id': 'u2', 'transcript': '嗯'})
        self.assertEqual(
            tx.events,
            [
                {'type': 'user_transcript_delta', 'item_id': 'u2', 'text': '嗯'},
                {'type': 'user_transcript_clear', 'item_id': 'u2'},
            ],
        )

        # 3. Fallback conversation.item.added (user)
        tx.events.clear()
        tr.feed({
            'type': 'conversation.item.added',
            'item': {
                'id': 'u3',
                'role': 'user',
                'content': [{'type': 'input_audio', 'transcript': '帮我定明天八点闹钟'}],
            },
        })
        self.assertEqual(
            tx.events,
            [{'type': 'user_transcript_done', 'item_id': 'u3', 'text': '帮我定明天八点闹钟'}],
        )

        # 4. Flush pending before Muse reply, then upgrade on late fuller completed
        tx.events.clear()
        tr.feed({'type': 'conversation.item.input_audio_transcription.delta', 'item_id': 'u4', 'delta': '打开客厅'})
        tr.flush_pending()
        tr.feed({'type': 'conversation.item.input_audio_transcription.completed', 'item_id': 'u4', 'transcript': '打开客厅空调'})
        self.assertEqual(
            tx.events,
            [
                {'type': 'user_transcript_delta', 'item_id': 'u4', 'text': '打开客厅'},
                {'type': 'user_transcript_done', 'item_id': 'u4', 'text': '打开客厅'},
                {'type': 'user_transcript_done', 'item_id': 'u4', 'text': '打开客厅空调'},
            ],
        )

    def test_tap_ndjson_stream_fragmentation_and_isolation(self):
        vm = _load_mod('thinksmart_muse_voice_tap', SYS_SBIN / 'thinksmart-muse-voice')

        class _FakeStream:
            def __init__(self, chunks):
                self._chunks = list(chunks)
                self.extra_flag = 'ok'

            async def read(self):
                return self._chunks.pop(0) if self._chunks else None

        rec1 = json.dumps({'type': 'conversation.item.input_audio_transcription.delta', 'item_id': 'x1', 'delta': '你好'}, ensure_ascii=False).encode()
        rec2 = json.dumps({'type': 'response.created', 'response': {'id': 'r1'}}, ensure_ascii=False).encode()
        wire = rec1 + b'\n' + rec2 + b'\n'
        # Split right in the middle of UTF-8 bytes and newline boundary
        chunks = [wire[:15], wire[15:len(rec1) + 5], wire[len(rec1) + 5:]]

        seen = []

        def _on_rec(obj):
            seen.append(obj)
            if obj.get('type') == 'response.created':
                raise RuntimeError('observer boom must not break stream')

        async def _run():
            tap = vm._TapNdjsonStream(_FakeStream(chunks), _on_rec)
            self.assertEqual(tap.extra_flag, 'ok')
            out = bytearray()
            async for ch in tap:
                out.extend(ch)
            self.assertEqual(bytes(out), wire)
            self.assertEqual(len(seen), 2)
            self.assertEqual(seen[0]['delta'], '你好')
            self.assertEqual(seen[1]['type'], 'response.created')

        asyncio.run(_run())


@unittest.skipUnless(hasattr(socket, 'AF_UNIX') and hasattr(asyncio, 'start_unix_server') and HAS_FCNTL, 'AF_UNIX + fcntl required')
class MuseUserTranscriptOrderingTests(unittest.TestCase):
    def test_voice_call_user_transcript_order_and_ptt_live_stt(self):
        import time as _t
        from thinksmart_client import muse_api, muse_voice, plugins

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            inbox_p = td_p / 'inbox.json'
            voice_sock = td_p / 'voice.sock'
            ctl_sock = td_p / 'ctl.sock'
            ctl_sock.write_text('', encoding='utf-8')

            class _FakeClient:
                def __init__(self):
                    self.state = 'idle'
                    self._active_route = 'default'
                    self._muse_live_stt = ''
                    self._muse_live_stt_at = 0.0
                    self.cfg = {}
                    self.keys = types.SimpleNamespace(mic_on=True)
                    self.ptt_held = False
                    self.uploading = False
                    self.vad_ended = False
                    self.recognising = False
                    self.awaiting_text = False
                    self.hub_pending = False
                    self.deadline = None
                    self.backlog = None
                    self.ring = None
                    self.preview = None
                    self.audio = types.SimpleNamespace(
                        player=types.SimpleNamespace(push=lambda _a: None, trim=lambda _s: None, buffered=lambda: 0.0),
                        background=types.SimpleNamespace(target=1.0),
                        aec_hold=False,
                        want_mic_level=False,
                    )
                    self.events = types.SimpleNamespace(publish=lambda *_a: None)

                def _intercom_active(self):
                    return False

                def _muse_call_active(self):
                    return bool(getattr(self, 'muse_voice', None) and self.muse_voice.active)

                def background_target(self):
                    return 0.0 if self._muse_call_active() else 1.0

                def set_state(self, st):
                    self.state = st

                def play(self, _name):
                    pass

                def cancel_internal_say(self, _tag):
                    return 0

                def mic_off_toast(self):
                    return False

            async def _run():
                client = _FakeClient()
                mgr = muse_voice.MuseVoiceManager(client, sock_path=voice_sock, ctl_sock=str(ctl_sock), allow_self_uid=True)
                client.muse_voice = mgr

                with mock.patch.dict(os.environ, {'THINKSMART_MUSE_INBOX': str(inbox_p)}, clear=False), \
                     mock.patch.object(plugins, 'is_plugin_enabled', return_value=True), \
                     mock.patch.object(muse_api, 'probe_muse', return_value={'connected': True, 'paired': True, 'muse_name': 'Muse'}):
                    # 1. PTT live_user_text exposed when fresh & not yet in inbox, hidden once committed
                    client._muse_live_stt = '帮我查一下明天天气'
                    client._muse_live_stt_at = _t.monotonic()
                    st_ptt = await muse_api.build_status(client)
                    self.assertEqual(st_ptt['live_user_text'], '帮我查一下明天天气')
                    muse_api.append_inbox({'role': 'user', 'text': '帮我查一下明天天气', 'source': 'voice', 'status': 'sent'}, path=inbox_p)
                    st_ptt2 = await muse_api.build_status(client)
                    self.assertEqual(st_ptt2['live_user_text'], '')

                    # 2. VoiceCall user_transcript_delta -> user_transcript_done -> transcript_done -> late upsert
                    mgr._state = 'listening'
                    mgr._call_gen = 1
                    await mgr._handle_ctrl_event({'type': 'user_transcript_delta', 'item_id': 'u1', 'text': '明天北京'}, 1)
                    self.assertEqual(mgr.snapshot()['user_live_text'], '明天北京')
                    await mgr._handle_ctrl_event({'type': 'user_transcript_delta', 'item_id': 'u1', 'text': '冷吗'}, 1)
                    self.assertEqual(mgr.snapshot()['user_live_text'], '明天北京冷吗')
                    await mgr._handle_ctrl_event({'type': 'user_transcript_done', 'item_id': 'u1', 'text': '明天北京冷吗'}, 1)
                    self.assertEqual(mgr.snapshot()['user_live_text'], '')
                    await mgr._handle_ctrl_event({'type': 'transcript_done', 'response_id': 'r1', 'text': '明天北京最高 8 度，记得穿外套。'}, 1)
                    # Late fuller transcript for u1 updates in-place instead of duplicating
                    await mgr._handle_ctrl_event({'type': 'user_transcript_done', 'item_id': 'u1', 'text': '明天北京冷吗？'}, 1)
                    if mgr._inbox_tasks:
                        await asyncio.gather(*list(mgr._inbox_tasks))

                    items = muse_api.read_inbox(inbox_p)
                    call_items = [x for x in items if x.get('source') == 'voice_call']
                    self.assertEqual(len(call_items), 2, call_items)
                    self.assertEqual(call_items[0]['role'], 'user')
                    self.assertEqual(call_items[0]['status'], 'call')
                    self.assertEqual(call_items[0]['text'], '明天北京冷吗？')
                    self.assertEqual(call_items[1]['role'], 'muse')
                    self.assertEqual(call_items[1]['status'], 'call')
                    self.assertIn('记得穿外套', call_items[1]['text'])

            asyncio.run(_run())


if __name__ == '__main__':
    unittest.main()
