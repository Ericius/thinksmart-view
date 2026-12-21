"""Synthetic fnOS albums. Check each displayed title and its actual seek point."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BIN = Path(__file__).resolve().parents[1] / "system/bin"
if not BIN.is_dir():
    BIN = Path("/usr/local/bin")
spec = importlib.util.spec_from_file_location(
    "album_order_test", BIN / "thinksmart_fnmusic.py"
)
music = importlib.util.module_from_spec(spec)
spec.loader.exec_module(music)


def song(key, number, disc, seconds, image="one"):
    return {
        "guid": key,
        "title": key,
        "trackNo": number,
        "discNo": disc,
        "duration": seconds * 1000,
        "isCue": True,
        "audioSpec": {"path": image + ".flac", "size": 102400},
    }


class AlbumOrder(unittest.TestCase):
    def setUp(self):
        music.clear_caches()
        for item in (
            patch.object(sys, "path", [str(BIN), *sys.path]),
            patch.object(music.threading.Thread, "start"),
            patch.object(music, "_resolve_image_duration", return_value=0.0),
            patch.object(music, "_api"),
        ):
            self.api = item.start()
            self.addCleanup(item.stop)
        self.config = {"url": "https://example.invalid"}

    def sequence(self):
        tracks, error = music.get_playlist_tracks_checked(self.config, "album:demo")
        self.assertIsNone(error)
        return [t["title"] for t in tracks]

    def start(self, title):
        return music.get_cue_range(self.config, title, "demo")["start"]

    def test_refresh_replaces_old_seek_points_when_track_numbers_change(self):
        self.api.return_value = [song("a", 1, 1, 61), song("b", 2, 1, 77)]
        with patch.object(music, "_resolve_image_duration", return_value=138.0):
            self.assertEqual(self.start("b"), 61)
            self.api.return_value = [song("a", 2, 1, 61), song("b", 1, 1, 77)]
            self.assertEqual(self.sequence(), ["b", "a"])
            self.assertEqual(self.start("b"), 0)
            self.assertEqual(self.start("a"), 77)

    def test_partially_missing_size_on_same_audio_path(self):
        second = song("b", 2, None, 77, "second")
        del second["audioSpec"]["size"]
        self.api.return_value = [
            song("a", 1, 2, 61, "second"),
            song("c", 3, 2, 99, "second"),
            second,
        ]
        self.assertEqual(self.sequence(), ["a", "b", "c"])
        self.assertEqual(self.start("b"), 61)
        self.assertEqual(self.start("c"), 138)
        self.assertNotIn("size", second["audioSpec"])

    def test_mixed_album_keeps_non_cue_slots(self):
        self.api.return_value = [
            song("b", 2, 1, 77),
            dict(song("bonus", 5, 1, 44), isCue=False),
            song("a", 1, 1, 61),
        ]
        self.assertEqual(self.sequence(), ["a", "bonus", "b"])
        self.assertEqual(self.start("b"), 61)

    def test_old_background_probe_cannot_restore_replaced_ranges(self):
        self.api.return_value = [song("a", 1, 1, 61), song("b", 2, 1, 77)]

        def refresh(*args, **kwargs):
            self.api.return_value = [song("a", 2, 1, 61), song("b", 1, 1, 77)]
            self.sequence()
            return 138.0

        with patch.object(music, "_resolve_image_duration", side_effect=refresh):
            music._warm_album_cue(self.config, "demo")
        self.assertEqual(self.start("a"), 77)
        self.api.return_value = [dict(row, isCue=False) for row in self.api.return_value]
        self.sequence()
        self.assertIsNone(music.get_cue_range(self.config, "a", "demo"))

    def test_unchanged_refresh_reuses_image_offsets(self):
        self.api.return_value = [song("a", 1, 1, 61), song("b", 2, 1, 77)]
        with patch.object(music, "_resolve_image_duration", return_value=138.0) as probe:
            self.assertEqual(self.start("b"), 61)
            self.sequence()
            self.assertEqual(self.start("b"), 61)
            probe.assert_called_once()

    def test_partial_disc_numbers_and_cached_offsets(self):
        self.api.return_value = [
            song("a", 1, 1, 61),
            song("c", 3, 1, 99),
            song("d", 4, 1, 143),
            song("e", 5, 1, 132),
            song("b", 2, None, 77),
        ]
        order = self.sequence()
        with self.subTest("playback"):
            self.assertEqual(
                [self.start(key) for key in "abcde"], [0, 61, 138, 237, 380]
            )
        self.assertEqual(order, list("abcde"))
        self.api.assert_called_once()

    def test_second_disc_inferred_from_image_even_when_played_before_browsing(self):
        self.api.return_value = [
            song("a", 1, 1, 120),
            song("b", 2, 1, 110),
            song("x", 1, 2, 87, "two"),
            song("z", 3, 2, 101, "two"),
            song("y", "2", "", 73, "two"),
        ]
        self.assertEqual(self.start("y"), 87)
        self.assertEqual(self.start("z"), 160)
        self.assertEqual(self.sequence(), list("abxyz"))

    def test_empty_disc_and_ties_and_missing_track(self):
        self.api.return_value = [
            song("b", 2, None, 84),
            song("?", None, None, 33),
            song("a", 1, None, 90),
            song("c", 2, None, 75),
        ]
        self.assertEqual(self.sequence(), ["a", "?", "b", "c"])
        self.assertEqual(self.start("c"), 207)

    def test_no_change_to_non_cue_album_or_user_playlist(self):
        records = [song("b", 2, 1, 60), song("a", 1, 1, 60)]
        self.api.return_value = [dict(r, isCue=False) for r in records]
        self.assertEqual(self.sequence(), ["b", "a"])
        self.api.return_value = records
        tracks, error = music.get_playlist_tracks_checked(self.config, "pl:list1")
        self.assertIsNone(error)
        self.assertEqual([t["title"] for t in tracks], ["b", "a"])
