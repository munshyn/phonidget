import asyncio
import os
import struct
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from phonemic import FRAMES, RATE, JitterBuffer, PhoneMic
from server import PanelServer


def run(speed, seconds, jitter):
    """A phone clock running at `speed`, against a PC that pulls 10 ms blocks."""
    b, sent, fills, out = JitterBuffer(), 0, [], []
    delays = np.random.default_rng(1).random(int(seconds * 210) + 10) * jitter
    for block in range(int(seconds * 100)):
        while (sent + 1) * FRAMES / (RATE * speed) + delays[sent] <= block * 0.01:
            t = (np.arange(FRAMES) + sent * FRAMES) / RATE
            b.push(np.sin(2 * np.pi * 440 * t).astype(np.float32))
            sent += 1
        fills.append(len(b.buf))
        out.append(b.pull(480))
    return b, np.array(fills), np.concatenate(out)


class JitterTests(unittest.TestCase):
    def test_clock_drift_never_gaps_or_lags(self):
        for speed in (0.9995, 1.0005):
            b, fills, out = run(speed, 120, 0.004)
            self.assertLessEqual(b.gaps, 1, speed)
            self.assertLess(fills[1000:].max() / RATE, 0.060, speed)
            # A clean sine never jumps more than its own slope between samples.
            self.assertLess(np.abs(np.diff(out[RATE * 5:])).max(), 0.065, speed)

    def test_stall_skips_ahead(self):
        b = JitterBuffer()
        for _ in range(200):
            b.push(np.zeros(FRAMES, np.float32))
        self.assertLessEqual(len(b.buf), b.target + 4800)

    def test_running_dry_is_silent_then_recovers(self):
        b = JitterBuffer(target=960)
        for _ in range(5):
            b.push(np.ones(FRAMES, np.float32))
        blocks = [b.pull(480) for _ in range(4)]
        self.assertEqual(b.gaps, 1)
        self.assertTrue((blocks[3] == 0).all())
        for _ in range(8):
            b.push(np.ones(FRAMES, np.float32))
        b.pull(480)
        self.assertAlmostEqual(float(b.pull(480).mean()), 1, places=3)


class MuteTests(unittest.TestCase):
    def test_muted_phone_plays_pure_silence_then_comes_back(self):
        mic, buffer = PhoneMic(lambda pull: None), JitterBuffer()
        def play():
            buffer.push(np.full(480, 0.5, np.float32))
            return mic._play(buffer, 480)
        for _ in range(20): play()
        self.assertAlmostEqual(float(play().max()), 0.5, 3)
        mic.muted = True
        play()                                      # fades within one block
        self.assertEqual(float(np.abs(play()).max()), 0.0)
        mic.muted = False
        play()
        self.assertAlmostEqual(float(play().min()), 0.5, 3)


class FakeStream:
    active, closed = True, False

    def close(self):
        self.closed = True


class StreamTests(unittest.IsolatedAsyncioTestCase):
    async def open(self, stream):
        self.mic = PhoneMic(lambda pull: stream, log=lambda *_: None)
        s = PanelServer(None, None, None, streams={"mic": self.mic.serve}, log=lambda *_: None)
        port = await s.start(0)
        self.addCleanup(s.server.close)
        return await self.connect(port), port

    async def connect(self, port):
        r, w = await asyncio.open_connection("127.0.0.1", port)
        self.addCleanup(w.close)
        w.write(b'{"t":"hello","app":"phonidget","stream":"mic"}\n')
        return r, w, await asyncio.wait_for(r.readline(), 2)

    async def test_sound_arrives_and_a_new_stream_replaces_the_old(self):
        stream = FakeStream()
        (r, w, reply), port = await self.open(stream)
        self.assertEqual(reply, b'{"ok":true}\n')
        w.write(struct.pack("<H", 100) + np.full(FRAMES, 16384, "<i2").tobytes())
        await asyncio.sleep(0.1)
        self.assertEqual(self.mic.buffer.buf.tolist(), [0.5] * FRAMES)
        _, _, again = await self.connect(port)
        self.assertEqual(again, b'{"ok":true}\n')
        self.assertTrue(stream.closed)

    async def test_missing_cable_is_reported(self):
        (r, _, reply), _ = await self.open(None)
        self.assertIn(b'"ok":false', reply)
        self.assertEqual(await asyncio.wait_for(r.read(), 2), b"")


if __name__ == "__main__":
    unittest.main()
