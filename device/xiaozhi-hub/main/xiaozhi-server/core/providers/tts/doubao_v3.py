"""Seed TTS 3.0 through the hub's PCM, interruption, cache and backup paths."""
from __future__ import annotations

import asyncio
import threading
from pathlib import Path

from core.utils.seed_voice import seed
from core.providers.tts.base import TTSProviderBase
from core.utils import tts_phrase_cache, pcm_gain
from core.utils.tts import MarkdownCleaner
from core.utils.util import _resample_pcm16_mono, pcm_to_data_stream


class TTSProvider(TTSProviderBase):
    SYNTH_TRIES = 1  # Never replay a paid request after an ambiguous timeout.
    model = seed.MODEL

    def __init__(self, config, delete_audio_file=True):
        # The gateway consumes PCM in memory. Explicit file exports use text_to_speak.
        super().__init__(config, True)
        params = seed.settings(config)
        self.voice, self.speed, self.volume = (params[k] for k in ('voice', 'speed', 'volume'))
        self._http = None
        self._outcome = threading.local()

    async def _receive(self, text, rate):
        loop = asyncio.get_running_loop()
        if loop is not self._tts_thread_loop:
            return await seed.synthesize(self.config, text, rate, self.tts_timeout)
        if self._http is None:
            self._http = seed.session()
        sid = getattr(self, 'current_sentence_id', None)
        task = asyncio.create_task(seed.synthesize(self.config, text, rate, self.tts_timeout, self._http))
        try:
            while not task.done():
                if self._is_stopped(sid):
                    return None
                await asyncio.wait((task,), timeout=.08)
            return task.result()
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    def _close_tts_thread_loop(self):
        try:
            if self._http is not None:
                self._tts_thread_loop.run_until_complete(self._http.close())
        finally:
            self._http = None
            super()._close_tts_thread_loop()

    def _synthesize_pcm(self, text, sample_rate):
        k = tts_phrase_cache.key(self, text, sample_rate)
        cached = tts_phrase_cache.get(k)
        if cached:
            return cached
        rate = sample_rate if sample_rate in seed.RATES else 24000
        pcm = self._run_sync(self._receive(text, rate))
        if not pcm:
            return None
        if rate != sample_rate:
            pcm = _resample_pcm16_mono(pcm, rate, sample_rate)
        pcm = pcm_gain.apply_gain(pcm, self.post_gain, sample_rate)
        tts_phrase_cache.put(k, pcm)
        return pcm

    async def text_to_speak(self, text, output_file=None):
        pcm = await self._receive(text, 24000)
        if pcm:
            if not output_file:
                return seed.wav(pcm)
            path = Path(output_file)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(seed.wav(pcm))

    def _backup_pcm(self, text, sample_rate):
        pcm = super()._backup_pcm(text, sample_rate)
        if pcm:
            self._outcome.backup = True
        return pcm

    def last_to_tts_used_backup(self):
        return getattr(self._outcome, 'backup', False)

    def to_tts(self, text):
        # Unlike generic file providers, fixed prompts use the same single
        # attempt as conversation. Never pin a fallback voice in the name cache.
        self._outcome.backup = False
        text = MarkdownCleaner.clean_markdown(text)
        if self._correct_words_pattern:
            text = self._correct_words_pattern.sub(lambda m: self.correct_words[m.group(0)], text)
        packets = []
        if self._has_speakable_text(text):
            rate = getattr(self.conn, 'sample_rate', 24000)
            pcm = self._pcm_or_backup(text, rate, None, text)
            if pcm and not self._is_stopped():
                pcm_to_data_stream(pcm, True, packets.append, rate)
        return packets
