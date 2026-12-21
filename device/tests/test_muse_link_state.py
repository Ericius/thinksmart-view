"""Why the Muse cloud is away: what the client works out from the service and the root helper. No live service."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import socketserver
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

CLIENT = Path(__file__).resolve().parents[1] / 'xiaozhi-client'
sys.path.insert(0, str(CLIENT if CLIENT.is_dir() else '/opt/thinksmart/client/current'))
from thinksmart_client import muse_api, muse_voice

AWAY = {'ok': False, 'error': 'not connected to the Muse'}


class Fake:
    """A control socket that answers every request with the same JSON line."""

    def __init__(self, test, path, reply):
        self.reply, self.seen = reply, seen = reply, []
        fake = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                seen.append(json.loads(self.rfile.readline()))
                if fake.reply is not None:
                    self.wfile.write(json.dumps(fake.reply).encode() + b'\n')

        self.server = socketserver.ThreadingUnixStreamServer(str(path), Handler)
        threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True).start()
        test.addCleanup(self.server.server_close)
        test.addCleanup(self.server.shutdown)


class Probe(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.gadget, self.ctl = self.root / 'gadget.sock', self.root / 'ctl.sock'
        self.note = self.root / 'connection.json'
        env = patch.dict(os.environ, {
            'THINKSMART_MUSE_SOCK': str(self.gadget), 'THINKSMART_MUSE_CTL_SOCK': str(self.ctl),
            'THINKSMART_MUSE_STATE': str(self.root / 'private/device_state.json')})
        env.start()
        self.addCleanup(env.stop)
        fresh = patch.object(muse_api, 'PROBE_TTL_S', 0)
        fresh.start()
        self.addCleanup(fresh.stop)
        muse_api.invalidate_probe_cache()
        self.addCleanup(muse_api.invalidate_probe_cache)
        self.since = int(time.time()) - 900

    def write(self, **more):
        self.note.write_text(json.dumps({
            'events': [{'kind': 'unreachable', 'status': 502, 'at': self.since, 'count': 3}], 'wake': '',
            'last_online': self.since - 60, 'retry_at': int(time.time()) + 30, 'down_since': self.since, **more}))

    def test_sleeping_cloud_is_paired_and_needs_no_root_helper(self):
        Fake(self, self.gadget, AWAY)
        ctl = Fake(self, self.ctl, {'ok': True, 'paired': False})
        for wake, state in (('', 'unreachable'), ('wake_refused', 'wake_refused')):
            self.write(paired=True, wake=wake)
            got = muse_api.probe_muse()
            self.assertEqual((got['connected'], got['paired']), (False, True))
            self.assertEqual((got['connection']['state'], got['connection']['down_since']), (state, self.since))
            self.assertTrue(0 < got['connection']['retry_in'] <= 30)
        self.write(paired=False)
        self.assertFalse(muse_api.probe_muse()['paired'])
        self.assertFalse(ctl.seen)

    def test_service_that_cannot_tell_asks_once_and_keeps_the_answer(self):
        Fake(self, self.gadget, AWAY)
        ctl = Fake(self, self.ctl, {'ok': True, 'paired': True, 'connection': {'state': 'unreachable', 'down_since': 7}})
        self.write(paired=None)
        for _ in range(3):
            got = muse_api.probe_muse()
            self.assertTrue(got['paired'])
            self.assertEqual(got['connection']['down_since'], self.since, 'the running service knows better')
        self.assertEqual(ctl.seen, [{'cmd': 'status', 'body': {'brief': True}}])
        # A busy or restarting helper does not turn a paired screen into an unpaired one.
        for ctl.reply in (None, {'ok': False, 'error': 'busy'}):
            self.assertTrue(muse_api.probe_muse(force=True)['paired'])
        self.assertEqual(len(ctl.seen), 3)

    def test_stopped_service_never_believes_its_last_note(self):
        self.write(paired=True, wake='wake_refused')
        ctl = Fake(self, self.ctl, {'ok': True, 'paired': True, 'connection': {'state': 'inactive', 'last_online': 5}})
        got = muse_api.probe_muse()
        self.assertEqual((got['paired'], got['connection']['state']), (True, 'inactive'))
        ctl.reply = {'ok': True, 'paired': False, 'connection': {'state': 'unpaired'}}
        got = muse_api.probe_muse(force=True)
        self.assertEqual((got['paired'], got['connection']['state']), (False, 'unpaired'))

    def test_odd_notes_fall_back_to_the_helper(self):
        Fake(self, self.gadget, AWAY)
        ctl = Fake(self, self.ctl, {'ok': True, 'paired': True, 'connection': {'state': 'refreshing'}})
        other = self.root / 'other'
        other.write_text(json.dumps({'paired': False}))
        for make in (lambda: self.note.write_text('{"paired"'), lambda: self.note.write_text('[]'),
                     lambda: self.note.write_text(json.dumps({'paired': False, 'x': 'x' * 9000})),
                     lambda: self.note.symlink_to(other), lambda: os.mkfifo(self.note), lambda: None):
            self.note.unlink(missing_ok=True)
            make()
            got = muse_api.probe_muse(force=True)
            self.assertEqual((got['paired'], got['connection']['state']), (True, 'refreshing'))
        self.assertEqual(len(ctl.seen), 6)
        # Unknown kinds and wrong types never reach the page.
        self.note.write_text(json.dumps({'paired': True, 'wake': 'secret', 'down_since': 'x', 'retry_at': True,
                                         'events': [{'kind': 'private'}]}))
        self.assertEqual(muse_api.probe_muse()['connection'],
                         {'state': 'connecting', 'last_online': 0, 'down_since': 0, 'retry_in': 0})

    def test_status_carries_the_reason_to_the_page(self):
        gadget = Fake(self, self.gadget, AWAY)
        self.write(paired=True, wake='wake_limited')
        with patch.object(muse_api.plugins, 'is_plugin_enabled', return_value=True), \
                patch.dict(os.environ, {'THINKSMART_MUSE_INBOX': str(self.root / 'inbox.json')}):
            got = asyncio.run(muse_api.build_status(SimpleNamespace()))
            self.assertEqual((got['paired'], got['connection']['state']), (True, 'wake_limited'))
            gadget.reply = {'ok': True, 'muse_name': 'Muse'}
            got = asyncio.run(muse_api.build_status(SimpleNamespace()))
            self.assertEqual((got['connected'], got['connection']), (True, {'state': 'online'}))


class Words(unittest.TestCase):
    def test_messages_reach_the_screen_in_chinese(self):
        for raw, want in (
                ('not connected to the Muse', '休眠'), ('another request is in progress', '仍在处理'),
                ('the Muse did not acknowledge the message', '没有确认收到'),
                ('noise decode failed at frame 3', '暂时没能处理'), ('NAS 空间不足', 'NAS 空间不足')):
            got = muse_api._friendly_muse_error(raw)
            self.assertIn(want, got)
            self.assertRegex(got, '[\u4e00-\u9fff]')
        self.assertEqual(muse_voice._zh_call_error('transport closed before ready'), muse_api.CLOUD_AWAY_TEXT)


if __name__ == '__main__':
    unittest.main()
