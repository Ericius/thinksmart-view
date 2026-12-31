"""HA media relay regression tests use synthetic fragments, never live credentials."""
from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'system/bin'))
import thinksmart_ha_video as video


class Video(unittest.IsolatedAsyncioTestCase):
    def test_selected_and_online(self):
        client = Mock()
        row = dict(entity_id='camera.gate', domain='camera', state='idle')
        status = dict(connected=True, entities=[row])
        client.get_cached_status.return_value = status
        cfg = {'entities': ['camera.gate', 'switch.light']}
        for bad in ('camera.other', 'camera.gate?', 'switch.light', None, []):
            self.assertFalse(video.allowed(client, cfg, bad))
        self.assertTrue(video.allowed(client, cfg, 'camera.gate'))
        for field in ('missing', 'stale', 'off', 'unavailable'):
            status['stale'] = field == 'stale'
            row.update(missing=field == 'missing', state=field)
            self.assertFalse(video.allowed(client, cfg, 'camera.gate'))

    def test_only_ha_paths(self):
        for bad in ('https://other/segment/8.m4s','../segment/8.m4s','segment/8.m4s?url=x',
                    '#EXT-X-PART:DURATION=1,URI="https://other/secret"',
                    '#EXT-X-PART:DURATION=1,URI="./segment/8.1.m4s"'):
            with self.assertRaises(ValueError):
                video._segments('#EXTM3U\n'+bad)
        for url in ('//other/feed', '/api/hls/'+'a'*64+'/../master_playlist.m3u8',
                    '/api/hls/'+'a'*64+'/master_playlist.m3u8?next=x'):
            self.assertIsNone(video._PLAYLIST.fullmatch(url))

    async def test_low_latency_no_duplicate_on_boundary(self):
        first = '#EXTM3U\n./segment/6.m4s\n#EXT-X-PART:DURATION=0.5,URI="./segment/7.0.m4s",INDEPENDENT=YES\n'
        last = first+'#EXT-X-PART:DURATION=0.5,URI="./segment/7.1.m4s"\n./segment/7.m4s\n./segment/8.m4s\n'
        source = [b'#EXTM3U\n#EXT-X-STREAM-INF:CODECS="avc1.42e01e"\nplaylist.m3u8',
                  b'0000ftyp0000moov',first.encode(),b'first',last.encode(),b'last',b'next']
        with patch.object(video, '_playlist', return_value='local/'), patch.object(
                video, '_get', side_effect=source) as read:
            feed = video._hls(None, {}, 'camera.entry')
            self.assertEqual([(await anext(feed))[1] for _ in range(4)],
                             [source[1],b'first',b'last',b'next'])
            await feed.aclose()
            segments = [c.args[1] for c in read.call_args_list if c.args[1].endswith('.m4s')]
            self.assertEqual(segments, ['local/segment/7.0.m4s','local/segment/7.1.m4s','local/segment/8.m4s'])

    async def test_disconnect_and_revocation(self):
        cfg = {'url':'https://ha.invalid','token':'never-send'}
        for gone, current in [(True,True),(False,False)]:
            request = Mock()
            request.transport.is_closing.return_value = gone
            resolve = Mock()
            with patch.object(video, '_playlist', new_callable=AsyncMock) as start:
                response = await video.relay(request, cfg, 'camera.entry', 'video', resolve, lambda:current)
                start.assert_not_called()
                self.assertEqual(response.status,502)
                self.assertIn('no-store',response.headers['Cache-Control'])
                self.assertNotIn(cfg['token'],response.text)

    async def test_active_request_cancelled_during_stalled_upstream(self):
        opened, stop, closed = asyncio.Event(), asyncio.Event(), asyncio.Event()
        async def stalled(*args):
            try:
                opened.set()
                await asyncio.Event().wait()
                yield 'video/mp4', b''
            finally:
                closed.set()

        request = Mock()
        request.transport.is_closing.return_value = False
        with patch.object(video, '_hls', stalled):
            task = asyncio.create_task(video.relay(request, {'url':'http://ha.invalid'},
                'camera.test', 'video', lambda _: ('ha.invalid', 80, '127.0.0.1'), lambda: True, stop))
            await asyncio.wait_for(opened.wait(), 2)
            stop.set()
            await asyncio.wait_for(task, 1)
            self.assertTrue(closed.is_set())

    async def test_new_stream_supersedes_old_late_stop_ignored(self):
        import thinksmart_ha_features as features
        cfg = {'entities':['camera.a','camera.b']}
        client = Mock()
        client.get_cached_status.return_value = dict(connected=True,entities=[
            dict(entity_id=e,domain='camera',state='idle') for e in cfg['entities']])
        app = Mock()
        async def body(request, limit):
            return request.payload
        features.register(app,client,lambda:cfg,lambda:True,lambda:'1',None,None,body)
        handler = app.router.add_post.call_args.args[1]

        def request(sid, kind='video'):
            return Mock(host='localhost:8095',headers={'Origin':'http://localhost:8095','X-TS-HA-View':'1'},
                        payload=dict(kind=kind,entity_id='camera.'+sid,preview=sid*32))

        running, opened = set(), asyncio.Queue()
        async def stream(request, cfg, eid, mode, resolve, current, stop):
            self.assertFalse(running)
            running.add(eid)
            await opened.put(eid)
            try:
                await asyncio.wait_for(stop.wait(), 2)
            finally:
                running.remove(eid)
        with patch.object(video,'relay',stream):
            a = asyncio.create_task(handler(request('a')))
            self.assertEqual(await asyncio.wait_for(opened.get(),1),'camera.a')
            self.assertEqual((await handler(request('x'))).status,403)
            b = asyncio.create_task(handler(request('b','mjpeg')))
            self.assertEqual(await asyncio.wait_for(opened.get(),1),'camera.b')
            await a
            await handler(request('a','stop_video'))
            self.assertEqual(running,{'camera.b'})
            await handler(request('b','stop_video'))
            await b
            self.assertFalse(running)

    async def test_retry_transient_once_and_no_retry_on_validation_error(self):
        lost = video.aiohttp.ClientPayloadError()
        for errors in ([lost, b'ok'], [lost, lost], [ValueError()]):
            with patch.object(video, '_read', side_effect=errors) as read:
                if errors[-1] == b'ok':
                    self.assertEqual(await video._get(None, 'local'), b'ok')
                else:
                    with self.assertRaises(type(errors[-1])):
                        await video._get(None, 'local')
                self.assertEqual(read.call_count, len(errors))

    async def test_blanked_screen_stops_stream_even_if_browser_is_suspended(self):
        with patch.object(video, '_PHASE') as phase:
            phase.read_bytes.return_value = b'{"phase":"awake"}'
            self.assertTrue(video.screen_visible())
            for state in [b'{"phase":"saver"}',b'{"phase":"blank"}',b'bad']:
                phase.read_bytes.return_value = state
                self.assertFalse(video.screen_visible())
            request = Mock()
            request.transport.is_closing.return_value = False
            resolve = Mock()
            await video.relay(request, {'url':'mock'}, 'camera.test','video',resolve,lambda:True)
            resolve.assert_not_called()
