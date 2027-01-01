"""Keep the pre-roll of a real wake, but never replay an earlier turn on automatic listen."""
import numpy as np

_SCALE = np.float32(32768.0) if callable(getattr(np, 'float32', None)) else 32768.0


class UploadWindow:
    def __init__(self, client=None):
        self.played_until = 0.0
        # A slow listen acknowledgement must not drain a newer turn's queue.
        self._generation = self._turn(client) if client is not None else None

    @staticmethod
    def _turn(client):
        return client._reply_gen, getattr(client, '_user_gen', 0)

    def follow_reply(self, client, message, now):
        if message['route'] != 'default' or client.mute_audio or not client.reply_samples:
            return
        played = client.audio.player.last_sound
        if played and 0 <= now - played < 1.0:
            self.played_until = played
            message['after_reply'] = True

    def still_current(self, client):
        if self._generation is None:
            return True
        return (self._generation == self._turn(client)
                and client.keys.mic_on and not getattr(client, 'ring', None))

    def submit(self, client, backlog, block):
        # Runs after the wake detector. Its intentional pre-roll is independent of the mic queue.
        if self.played_until and getattr(client.audio, 'captured_at', self.played_until) < self.played_until:
            return
        frames = list(backlog) + [block] if backlog and not self.played_until else (block,)
        packets = []
        for frame in frames:
            tmp = frame * _SCALE
            np.clip(tmp, -32768.0, 32767.0, out=tmp)
            packets.append(client.encoder.encode(tmp.astype(np.int16)))
        client.loop.call_soon_threadsafe(self._enqueue, client, packets)

    def _enqueue(self, client, packets):
        # A scheduled callback may outlive the drain of the previous send queue.
        if client._upload_window is not self or not client.uploading:
            return
        q = client._send_q
        for packet in packets:
            if q.full():
                break
            q.put_nowait(packet)
