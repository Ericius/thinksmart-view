"""Tests use disposable workspaces. Never connect to a user's NAS."""
from __future__ import annotations

import base64
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

DEVICE = Path(__file__).resolve().parents[1]
REPO = (DEVICE / 'system/bin/thinksmart_muse_storage.py').is_file()
BIN = DEVICE / 'system/bin' if REPO else Path('/usr/local/bin')
CLIENT = DEVICE / 'xiaozhi-client' if REPO else Path('/opt/thinksmart/client/current')
sys.path[:0] = [str(BIN), str(CLIENT)]
import thinksmart_muse_storage as ws

try:
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
except ImportError:
    web = None


class CardDownloads(unittest.TestCase):
    def test_https_only_no_userinfo_or_local_addresses(self):
        with mock.patch('http.client.HTTPSConnection') as conn:
            for url in ('http://example.org/doc', 'https://example.org:8080/a', 'https://a@example.org/b',
                        'file:///etc/hosts', 'https://nas.local/photo', 'https://example.org/\nsecret'):
                self.assertRaises(ws.StorageError, ws._download_card, url, None)
            conn.assert_not_called()
        with mock.patch('socket.getaddrinfo') as dns, mock.patch('socket.socket') as sock:
            public = (2, 1, 6, '', ('8.8.8.8', 443))
            for addr in ('127.0.0.1', '10.0.0.1', '169.254.1.1', '::1', 'fc00::1', '::ffff:127.0.0.1'):
                dns.return_value = [public, (2, 1, 6, '', (addr, 443))]
                self.assertRaises(ws.StorageError, ws._card_socket, ('example.org', 443), 4)
            sock.assert_not_called()
            dns.return_value = [public]
            ws._card_socket(('example.org', 443), 4)
            sock.return_value.connect.assert_called_once_with(public[-1])

    @staticmethod
    def response(status=200, body=b'hello', headers=None):
        import io
        from http.client import HTTPResponse
        headers = headers if headers is not None else 'Content-Length: 5'
        wire = ('HTTP/1.1 %d Test\r\n%s\r\n\r\n' % (status, headers)).encode() + body
        sock = mock.Mock()
        sock.makefile.return_value = io.BytesIO(wire)
        resp = HTTPResponse(sock)
        resp.begin()
        return resp

    def test_inbox_stream_stops_at_its_smaller_limit(self):
        url = 'https://example.org/notice'
        with mock.patch('http.client.HTTPSConnection') as conn:
            get = conn.return_value.getresponse
            resp = self.response()
            get.return_value = resp
            with mock.patch.object(resp, 'read1', wraps=resp.read1) as read:
                with self.assertRaises(ws.StorageError):
                    ws._download_card(url, None, limit=4)
                read.assert_not_called()
            get.return_value = self.response(headers='Transfer-Encoding: chunked',
                                             body=b'5\r\nhello\r\n0\r\n\r\n')
            with self.assertRaises(ws.StorageError):
                ws._download_card(url, None, limit=4)
            get.return_value = self.response()
            self.assertEqual(ws._download_card(url, None, limit=5), b'hello')

    def test_redirect_lengths_and_errors_never_expose_url(self):
        link = 'https://example.org/get?token=private123'
        with mock.patch('http.client.HTTPSConnection') as conn:
            get = conn.return_value.getresponse
            get.side_effect = [self.response(302, headers='Location: https://cdn.example.org/file'),
                               self.response()]
            self.assertEqual(ws._download_card(link, 5), b'hello')
            self.assertEqual(conn.call_args.args, ('cdn.example.org', 443))
            self.assertNotIn('private123', str(conn.return_value.request.call_args))
            get.side_effect = None
            for resp in (self.response(302, headers='Location: http://example.org/a'), self.response(403),
                         self.response(206), self.response(body=b'hi'), self.response(headers='Content-Length: 16777217'),
                         self.response(headers='Content-Type: text/html'), self.response(body=b'<html'),
                         self.response(headers='Content-Encoding: gzip')):
                get.return_value = resp
                with self.assertRaises(ws.StorageError) as err:
                    ws._download_card(link, None)
                self.assertNotIn('private123', str(err.exception))
                resp.close()
            get.return_value = self.response()
            self.assertRaises(ws.StorageError, ws._download_card, link, 6)
            get.return_value = self.response(headers='Transfer-Encoding: chunked',
                                             body=b'5\r\nhello\r\n0\r\n\r\n')
            self.assertEqual(ws._download_card(link, None), b'hello')



class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.nas = self.root / 'shared'
        self.nas.mkdir()
        self.target = dict(host='nas.local', share='space', folder='助手',
                           username='demo-user', password='fake-only')
        patch = mock.patch.multiple(ws, CONFIG=self.root / 'private' / 'storage.json',
                                    LOCAL_ROOT=self.root / 'local')
        patch.start()
        self.addCleanup(patch.stop)

    @staticmethod
    def request(action, path='', **kwargs):
        req = dict(action=action, path=path, **kwargs)
        res = ws.dispatch(req)
        return ws.local(req, res) if res['location'] == 'local' else res

    def fake_server(self, target, d, *, test=False):
        files = ws.Files(self.nas)
        return ws._probe(files, 'testdir') if test else files.run(d)

    def grant(self):
        rev = ws.manage({'action': 'status'})['revision']
        test = ws.manage(dict(action='test', target=self.target, revision=rev))
        self.assertFalse((self.nas / 'testdir').exists())
        return ws.manage(dict(action='grant', target=self.target, confirmed=True,
                              tested=test['tested'], revision=rev))

    def test_no_nas_no_probe_no_migration(self):
        with mock.patch.object(ws, '_remote') as remote, mock.patch('socket.gethostbyname') as resolve:
            self.assertFalse(ws.manage(dict(action='status'))['configured'])
            self.assertEqual(self.request('status')['default'], 'local')
            self.assertFalse(ws.LOCAL_ROOT.exists())
            self.request('write', '原件.txt', content='保留')
            self.assertEqual(self.request('read', '原件.txt')['content'], '保留')
            self.assertRaises(ws.StorageError, self.request, 'list', location='nas')
            remote.assert_not_called()
            resolve.assert_not_called()
            self.assertFalse(ws.CONFIG.parent.exists())

    def test_text_chunks_binary_staging_and_overwrite(self):
        do = self.request
        do('write', 'a', content='a周报')
        page = do('read', 'a', limit=3)
        self.assertEqual((page['content'], page['next_offset']), ('a', 1))
        self.assertEqual(do('read', 'a', offset=1)['content'], '周报')
        self.assertRaises(ws.StorageError, do, 'write', 'a', content='新')
        data = base64.b64encode(b'\x00\xff').decode()
        do('write', 'tmp.part', content=data, encoding='base64')
        self.assertRaises(ws.StorageError, do, 'append', 'tmp.part', content='!', offset=0)
        do('append', 'tmp.part', content='!', offset=2)
        self.assertRaises(ws.StorageError, do, 'move', 'tmp.part', destination='a', overwrite=True, expected_size=4)
        self.assertEqual(do('read', 'a')['content'], 'a周报')
        do('move', 'tmp.part', destination='a', overwrite=True, expected_size=3)
        self.assertEqual(do('read', 'a', encoding='base64')['content'], 'AP8h')
        self.assertRaises(ws.StorageError, do, 'write', 'b', content='a' * (ws.CHUNK + 1))

    def test_recursive_operations_and_pagination(self):
        do = self.request
        do('mkdir', '笔记')
        do('mkdir', '笔记/每天')
        do('write', '笔记/每天/家.md', content='周报')
        do('copy', '笔记', destination='副本', recursive=True)
        self.assertEqual(len(do('search', query='家')['items']), 2)
        self.assertEqual(do('list', limit=1)['next_offset'], 1)
        self.assertRaises(ws.StorageError, do, 'delete', '副本')
        self.assertRaises(ws.StorageError, do, 'move', '笔记', destination='笔记/每天/副本')
        do('delete', '副本', recursive=True)
        do('rename', '笔记', destination='整理')
        self.assertEqual(do('read', '整理/每天/家.md')['content'], '周报')

    def test_boundary(self):
        do = self.request
        outside = self.root / 'outside'
        outside.write_text('safe')
        do('mkdir', 'docs')
        (ws.LOCAL_ROOT / 'docs/link').symlink_to(self.root)
        os.link(outside, ws.LOCAL_ROOT / 'hard')
        for name in ('', '/', '..', '../outside', 'docs//x', 'C:/x', r'..\other', './foo', 'docs/link/outside',
                     'docs/link', 'hard', 'x:stream', 'bad.', 'x\x00', 'a/.. /b'):
            with self.subTest(name=name):
                self.assertRaises(ws.StorageError, do, 'delete', name, recursive=True)
        self.assertRaises(ws.StorageError, do, 'write', 'docs/link/outside', overwrite=True, content='no')
        self.assertRaises(ws.StorageError, do, 'move', 'docs', destination='../new')
        self.assertRaises(ws.StorageError, do, 'delete', 'docs', recursive=True)
        self.assertRaises(ws.StorageError, do, 'move', '', destination='new')
        self.assertEqual(outside.read_text(), 'safe')
        self.assertRaises(ws.StorageError, ws.Files._check, types.SimpleNamespace(st_file_attributes=0x400))

    @unittest.skipUnless(REPO and (DEVICE / 'install.sh').exists(), 'installer check uses the source tree')
    def test_muse_upgrade_manifest_and_installer(self):
        import thinksmart_ota as ota
        ctl = (DEVICE/'system/sbin/thinksmart-ota-ctl').read_text()
        install = (DEVICE/'install.sh').read_text()
        names = ('thinksmart_muse_family.py', 'thinksmart_muse_inbox.py',
                 'thinksmart_muse_library.py', 'thinksmart_pdf_vendor.zip')
        for profile in ('sd-x501f', 'cd-18781y'):
            files = {r['remote_path']: r for r in ota.collect_device_manifest(DEVICE, hardware_model=profile)}
            for name in names:
                path = '/usr/local/bin/' + name
                self.assertEqual(files[path]['mode'], 0o644, path)
                self.assertEqual(install.count(name), 2)
                self.assertIn(repr(path) + ': {', ctl)

    def test_no_credentials_or_admin_controls_in_commands(self):
        for bad in (dict(action='grant'), dict(action='revoke'), dict(action='status', target=self.target),
                    dict(action='read', path='x', host='nas'), dict(action=[])):
            self.assertRaises(ws.StorageError, ws.dispatch, bad)
        for host in ('127.0.0.1', '169.254.1.2', '203.0.113.1'):
            self.assertRaises(ws.StorageError, ws._address, host)
        for overrides in (dict(share='IPC$'), dict(share='a/b'), dict(folder='../x'), dict(port=True)):
            self.assertRaises(ws.StorageError, ws._target, dict(self.target, **overrides))
        with mock.patch('subprocess.run', side_effect=subprocess.TimeoutExpired('worker', 1)) as worker:
            with self.assertRaisesRegex(ws.StorageError, '待核对'):
                ws._remote(self.target, {'action': 'write'})
            self.assertNotIn(self.target['password'], str(worker.call_args.args))

    def test_isolation_revoke_stale_requests_and_redaction(self):
        do = self.request
        do('write', 'same', content='local')
        with mock.patch.object(ws, '_remote', self.fake_server):
            first = self.grant()
            self.assertEqual(stat.S_IMODE(ws.CONFIG.stat().st_mode), 0o600)
            for key in ('username', 'password'):
                self.assertNotIn(self.target[key], str(first))
            rev = first['revision']
            do('write', 'same', content='remote', revision=rev)
            self.assertEqual(do('read', 'same', location='local')['content'], 'local')
            self.assertEqual(do('read', 'same', revision=rev)['content'], 'remote')
            with mock.patch.object(ws, 'CONFIG', self.root / 'other' / 'storage.json'):
                self.assertFalse(do('status')['nas_configured'])
            new = self.grant()
            self.assertNotEqual(new['revision'], rev)
            self.assertRaises(ws.StorageError, do, 'delete', 'same', revision=rev)
            self.assertRaises(ws.StorageError, do, 'delete', 'same')
            ws.manage(dict(action='revoke', revision=new['revision']))
            self.assertFalse(ws.CONFIG.exists())
            self.assertRaises(ws.StorageError, do, 'delete', 'same', revision=new['revision'])
            self.assertEqual((self.nas / 'same').read_text(), 'remote')
            self.assertEqual(do('read', 'same')['content'], 'local')

    def test_failed_change_and_offline_do_not_fall_back(self):
        with mock.patch.object(ws, '_remote', self.fake_server):
            first = self.grant()
        before = ws.CONFIG.read_bytes()
        with mock.patch.object(ws, '_remote', side_effect=ws.StorageError('offline')):
            self.assertRaises(ws.StorageError, self.grant)
            self.assertEqual(before, ws.CONFIG.read_bytes())
            self.assertFalse(self.request('status')['available'])
            self.assertRaises(ws.StorageError, self.request, 'write', 'x', content='x', revision=first['revision'])
            self.assertFalse(ws.LOCAL_ROOT.exists())
            ws.manage(dict(action='default', default='local', revision=first['revision']))
            self.request('write', 'x', content='explicit')
            self.assertEqual((ws.LOCAL_ROOT / 'x').read_text(), 'explicit')

    def test_interruption_full_disk_and_corruption(self):
        self.request('write', 'a', content='old')
        with mock.patch.object(ws.Files, '_move', side_effect=OSError('interrupted')):
            self.assertRaises(ws.StorageError, self.request, 'write', 'a', overwrite=True, content='new')
        self.assertEqual(list(ws.LOCAL_ROOT.iterdir()), [ws.LOCAL_ROOT / 'a'])
        with mock.patch.object(ws, 'RESERVE', 2**63):
            self.assertRaises(ws.StorageError, self.request, 'write', 'a', overwrite=True, content='new')
        self.assertEqual(self.request('read', 'a')['content'], 'old')
        ws.CONFIG.parent.mkdir()
        ws.CONFIG.write_text('{invalid')
        self.assertRaises(ws.StorageError, self.request, 'write', 'a', overwrite=True, content='wrong target')
        ws.manage(dict(action='revoke', revision='invalid'))
        self.assertEqual(self.request('read', 'a')['content'], 'old')


@unittest.skipIf(web is None, 'aiohttp required')
class StorageRoutes(unittest.IsolatedAsyncioTestCase):
    async def test_hook_permissions(self):
        from thinksmart_client.muse_hook_handlers import register_hook_routes
        app = web.Application()
        enabled = set()
        pol = types.SimpleNamespace(is_allowed=enabled.__contains__)
        register_hook_routes(app, object(), get_plugins=lambda: None, get_policy=lambda: pol,
                             create_alarm_fn=None)
        with tempfile.TemporaryDirectory() as td, mock.patch.object(ws, 'CONFIG', Path(td) / 'cfg'):
            async with TestClient(TestServer(app)) as cli:
                self.assertEqual((await cli.post('/storage', json={})).status, 403)
                enabled.add('storage_read')
                self.assertEqual((await (await cli.post('/storage', json={})).json())['location'], 'local')
                self.assertEqual((await cli.post('/storage', json={'action': 'delete'})).status, 403)
                enabled.add('storage_write')
                self.assertEqual((await cli.post('/storage', json={'action': 'grant'})).status, 400)
                self.assertEqual((await cli.post('/storage', json={'action': 'mkdir', 'path': 'x'})).status, 200)

    async def test_admin_settings(self):
        path = DEVICE / 'admin/thinksmart-admin.py' if REPO else BIN / 'thinksmart-admin.py'
        spec = importlib.util.spec_from_file_location('admin_for_storage_tests', path)
        admin = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = admin
        self.addCleanup(sys.modules.pop, spec.name)
        spec.loader.exec_module(admin)
        with tempfile.TemporaryDirectory() as td:
            admin.STATE_DIR = Path(td) / 'admin'
            admin.CLIENT_CFG = Path(td) / 'client.json'
            admin.CLIENT_CFG.write_text('{}')
            import thinksmart_muse_family as family
            with mock.patch.object(family, 'ROOT', Path(td) / 'family'), mock.patch.object(ws, 'CONFIG', Path(td) / 'cfg'), mock.patch.object(admin, '_muse_plugin_enabled', return_value=True):
                app = admin.make_app(admin.Admin())
                async with TestClient(TestServer(app)) as cli:
                    url = '/admin/api/muse/storage'
                    headers = {'Origin': f'http://127.0.0.1:{cli.server.port}'}
                    res = await cli.get(url)
                    self.assertEqual((await res.json())['default'], 'local')
                    family_url = '/admin/api/muse/family'
                    status = await (await cli.get(family_url)).json()
                    self.assertEqual(status['source'], 'local')
                    self.assertFalse(status['settings']['library'])
                    params = dict(action='save', settings=dict(morning_on=True, evening_on=True))
                    result = await (await cli.post(family_url, json=params, headers=headers)).json()
                    self.assertTrue(result['settings']['morning_on'])
                    self.assertEqual(result['settings']['evening'], '21:00')
                    params.update(settings=dict(library=True), source='nas', revision='stale')
                    self.assertEqual((await cli.post(family_url, json=params, headers=headers)).status, 400)
                    d = dict(host='nas', share='files', folder='mine', username='demo', password='fake-only')
                    data = dict(action='test', target=d, revision='local')
                    with mock.patch.object(ws, '_remote', return_value={'avail_bytes': 42}):
                        result = await (await cli.post(url, json=data, headers=headers)).json()
                        data.update(action='grant', tested=result['tested'])
                        self.assertEqual((await cli.post(url, json=data, headers=headers)).status, 400)
                        data.update(confirmed=True)
                        res = await cli.post(url, json=data, headers=headers)
                        self.assertEqual((await res.json())['default'], 'nas')
                    snap = await (await cli.get(url)).json()
                    self.assertNotIn('fake-only', json.dumps(snap))
                    self.assertNotIn('demo', json.dumps(snap))
                    self.assertEqual(status['settings']['library_mode'], 'auto')
                    with mock.patch.object(admin._ts_muse_policy, 'is_allowed', return_value=True):
                        async def select(mode, source, revision):
                            params = dict(action='save', settings=dict(library=True, library_mode=mode),
                                          source=source, revision=revision)
                            reply = await cli.post(family_url, json=params, headers=headers)
                            self.assertEqual(reply.status, 200)
                            return await reply.json()
                        self.assertEqual((await select('local','local','local'))['source'], 'local')
                        state = await select('nas','nas',snap['revision'])
                        self.assertEqual(state['settings']['library_mode'], 'nas')
                        state = await select('auto','nas',snap['revision'])
                        self.assertEqual(state['source'], 'nas')
                        change = dict(action='default',default='local',revision=snap['revision'])
                        snap = await (await cli.post(url, json=change, headers=headers)).json()
                        state = await (await cli.get(family_url)).json()
                        self.assertEqual(state['source'], 'nas')
                        self.assertEqual(state['revision'], snap['revision'])
                    res = await cli.post(url, json=dict(action='revoke', revision=snap['revision']), headers=headers)
                    state = await (await cli.get(family_url)).json()
                    self.assertEqual(state['source'], 'local')
                    self.assertTrue(state['settings']['library'])
                    self.assertFalse((await res.json())['configured'])
