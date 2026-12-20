"""File receipt tests use private, temporary workspaces and a fixed clock."""

from __future__ import annotations
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from datetime import timedelta
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_muse_family as fixture
import thinksmart_muse_inbox as inbox
import thinksmart_muse_family as f
import thinksmart_muse_storage as ws
import thinksmart_muse_library as library

NOW = fixture.NOW
NOTICE = dict(
    title='研学通知', body='集合时间：明天上午 09:35\n集合地点：学校东门\n请携带：水壶、雨衣、学生证'
)


class FileTests(fixture.Base, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.st.configure(dict(library=True), library.binding())
        ws.LOCAL_ROOT.mkdir()
        self.fs = ws.Files(ws.LOCAL_ROOT)

    def receive(self, **kw):
        return inbox.receive(
            self.st, dict(NOTICE, **kw), NOW, processor=lambda s, r: inbox.archive(self.fs, r)
        )

    def test_text_save_only(self):
        row, card, dup = self.receive()
        self.assertFalse(dup)
        self.assertEqual(row['due'], '2026-12-25 09:35')
        self.assertEqual(row['place'], '学校东门')
        self.assertIn('知识库/收件箱/学校/', row['path'])
        self.assertIn('水壶', card['body'])
        inbox.confirm(self.st, dict(id=row['id'], mode='save'), NOW)
        self.assertFalse(self.st.tasks())
        self.assertEqual(inbox.listing(self.st)[0]['state'], 'save')
        self.st.revoke()
        self.assertFalse(inbox.listing(self.st))
        self.assertTrue((ws.LOCAL_ROOT / row['path']).exists())

    def test_reminder_time_and_once(self):
        row, _, _ = self.receive()
        req = dict(id=row['id'], mode='remind', title='东门集合')
        for due in ('', '2026-10-10 12:30', 'bad', '2026-12-24T07:00'):
            self.assertRaises(f.FamilyError, inbox.confirm, self.st, dict(req, due=due), NOW)
        self.assertFalse(self.st.tasks())
        req.update(due=row['due'])
        for _ in range(2):
            inbox.confirm(self.st, req, NOW)
        moment = NOW + timedelta(days=1, hours=1, minutes=35)
        self.assertFalse(self.st.reminders(moment - timedelta(minutes=1)))
        self.assertEqual(len(self.st.reminders(moment)), 1)
        self.assertFalse(self.st.reminders(moment))
        self.assertFalse(self.st.tasks()[0]['pinned'])

    def test_inbox_retry_after_confirmation_without_card(self):
        row, _, _ = self.receive()
        inbox.confirm(self.st, dict(id=row['id'], mode='save'), NOW)
        again, _, duplicate = self.receive()
        self.assertEqual(again['state'], 'save')
        self.assertTrue(duplicate)

    def test_no_confusing_dates_or_wrong_hour(self):
        self.assertEqual(inbox.suggested_time('今天发出通知，明天上午9点集合', NOW), '2026-12-25 09:00')
        self.assertEqual(inbox.suggested_time('明天上午8点，后天下午3点', NOW), '2026-12-25 08:00')
        self.assertEqual(inbox.suggested_time('明天中午11点半', NOW), '2026-12-25 11:30')
        self.assertEqual(inbox.suggested_time('明天上午 9:358', NOW), '')
        self.assertEqual(inbox.suggested_time('明天 8点65分', NOW), '')
        self.assertEqual(inbox.suggested_time('明天 25:00', NOW), '')

    def test_inbox_binding_when_index_disabled(self):
        self.st.configure({'library':False}, library.binding())
        row, _, _ = self.receive()
        with mock.patch.object(library, 'binding', return_value=('nas','new')):
            self.assertEqual(inbox.listing(self.st), [])
            with self.assertRaises(f.FamilyError):
                inbox.confirm(self.st, dict(id=row['id'],mode='save'), NOW)
        self.assertTrue((ws.LOCAL_ROOT / row['path']).exists())

    def test_receipt_displays_confirmed_values(self):
        row, _, _ = self.receive()
        inbox.confirm(self.st, dict(id=row['id'], mode='remind', title='东门集合',
                                    due='2026-12-25T12:00', items=['学生证']), NOW)
        saved = inbox.listing(self.st)[0]
        self.assertEqual(saved['title'], '东门集合')
        self.assertEqual(saved['due'], '2026-12-25 12:00')
        self.assertEqual(saved['items'], ['学生证'])
        self.assertEqual(saved['excerpt'],row['excerpt'])

    def test_date_validation(self):
        for t in ('9:00', '13月32日 19:00', '昨天 21:00', '今天 07:00', '12月25日'):
            self.assertEqual(inbox.suggested_time(t, NOW), '')
        self.assertEqual(inbox.suggested_time('12月25日 下午三点', NOW), '')
        self.assertEqual(inbox.suggested_time('12月25日 下午3点半', NOW), '2026-12-25 15:30')

    def test_existing_file_and_link(self):
        src = ws.LOCAL_ROOT / '文件.md'
        src.write_text('发票报销')
        row, _, _ = self.receive(attachment=src.name, title='归档')
        self.assertEqual(row['category'], '票据')
        self.assertEqual(src.read_bytes(), (ws.LOCAL_ROOT / row['path']).read_bytes())
        with mock.patch.object(ws, '_download_card', return_value=b'fresh'):
            r, _, _ = self.receive(attachment='doc.txt', attachment_url='https://example.org/private')
            self.assertNotIn('https://', str(r))
            self.assertRaises(
                f.FamilyError, self.receive, attachment_url='https://example.org/doc', attachment_sha256='bad'
            )
        self.assertRaises(ws.StorageError, self.receive, attachment='../a.txt')
        (ws.LOCAL_ROOT / 'link.md').symlink_to(src)
        self.assertRaises(ws.StorageError, self.receive, attachment='link.md')
        self.assertRaises(f.FamilyError, self.receive, attachment=src.name, location='nas')

    def test_inbox_link_respects_target_and_size_before_download(self):
        args = dict(attachment='notice.txt', attachment_url='https://example.org/file')
        with mock.patch.object(ws, '_download_card', return_value=b'notice') as download:
            with self.assertRaises(f.FamilyError):
                self.receive(**args, location='nas')
            with mock.patch.object(library, 'binding', return_value=('nas','new')):
                with self.assertRaises(f.FamilyError):
                    self.receive(**args, revision='old')
            download.assert_not_called()
            self.receive(**args)
            download.assert_called_once_with(args['attachment_url'], None, limit=inbox.LIMIT)

    def test_ocr_archive_and_search(self):
        import io
        from PIL import Image

        out = io.BytesIO()
        Image.new('RGB', (200, 100), 'white').save(out, 'PNG')
        src = ws.LOCAL_ROOT / 'notice.png'
        src.write_bytes(out.getvalue())
        with mock.patch.object(inbox, '_tool', return_value=NOTICE['body'].encode()):
            row, card, _ = self.receive(attachment=src.name)
        self.assertTrue(card['preview_jpeg'])
        self.assertEqual((ws.LOCAL_ROOT / row['path']).read_bytes(), out.getvalue())
        library.refresh(self.st, reader=lambda cfg, known: library.scan_files(self.fs, cfg['folder'], known))
        self.assertTrue(library.search(self.st, '学生证'))
        self.assertFalse(self.st.tasks())

    def test_local_without_library_and_failed_ocr(self):
        self.st.revoke()
        src = ws.LOCAL_ROOT / 'notice.pdf'
        src.write_bytes(fixture.pdf())
        with mock.patch.object(inbox, '_tool', side_effect=OSError()):
            row, _, _ = self.receive(attachment=src.name)
        self.assertTrue(row['path'].startswith('收件箱/'))
        self.assertFalse(row['items'])
        self.assertFalse(row['excerpt'])
        self.assertFalse(self.st.settings()['library'])
        self.assertFalse(self.st.tasks())
