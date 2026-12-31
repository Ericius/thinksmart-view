"""HA media relay regression tests use synthetic fragments, never live credentials."""
from __future__ import annotations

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
