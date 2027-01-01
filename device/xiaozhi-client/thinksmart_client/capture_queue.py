"""Keep live microphone frames current without blocking the capture callback."""
import logging
import queue
import time

# One frame per 20 ms. Tolerate scheduling jitter, never catch up by sending seconds of old speech.
MAX_FRAMES = 12
MAX_AGE = MAX_FRAMES * 0.020
log = logging.getLogger(__name__)


class CaptureQueue:
    """Single producer, single worker. Only the worker logs or waits."""
    def __init__(self):
        self._pending = queue.SimpleQueue()
        self.floor = self.captured_at = 0.0
        self._overruns = self._expired = self._reported = 0
        self._report_after = 0.0

    def put(self, data, captured_at=None):
        if self._pending.qsize() >= MAX_FRAMES:
            try:
                self._pending.get_nowait()
            except queue.Empty:  # worker just caught up
                pass
            else:
                self._overruns += 1
        self._pending.put_nowait((time.monotonic() if captured_at is None else captured_at, data))

    def get(self):
        while True:
            at, data = self._pending.get()
            now = time.monotonic()
            if at < self.floor or now - at > MAX_AGE:
                self._expired += 1
                continue
            dropped = self._overruns + self._expired
            if dropped > self._reported and now >= self._report_after:
                log.warning('mic: skipped %d stale blocks', dropped - self._reported)
                self._reported = dropped
                self._report_after = now + 30.0
            self.captured_at = at
            return data

    def qsize(self):
        return self._pending.qsize()
