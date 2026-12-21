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
