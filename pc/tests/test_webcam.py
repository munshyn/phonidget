import asyncio
import os
import sys
import unittest

import av
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from server import PanelServer
from webcam import HEADER, HEIGHT, PIXELS, WIDTH, PhoneCamera, black


def video(count):
    """H.264 with a white top left corner, encoded the way the phone does it."""
    c = av.CodecContext.create("libx264", "w")
    c.width, c.height, c.pix_fmt, c.framerate = WIDTH, HEIGHT, "yuv420p", 30
    c.options = {"preset": "ultrafast", "tune": "zerolatency", "profile": "baseline"}
    picture = np.full((HEIGHT * 3 // 2, WIDTH), 128, np.uint8)
    picture[:HEIGHT] = 60
    picture[:200, :300] = 230
    packets = []
    for i in range(count):
        frame = av.VideoFrame.from_ndarray(picture, "yuv420p")
        frame.pts = i
        packets += [bytes(p) for p in c.encode(frame)]
    return packets


class FakeOutput:
    def __init__(self):
        self.shown = []

    def send(self, picture):
        self.shown.append(picture.copy())


class CameraTests(unittest.IsolatedAsyncioTestCase):
    async def start(self, open_output):
        self.cam = PhoneCamera(open_output, log=lambda *_: None)
        s = PanelServer(None, None, None, streams={"camera": self.cam.serve}, log=lambda *_: None)
        self.port = await s.start(0)
        self.addCleanup(s.server.close)
        loop = asyncio.create_task(self.cam.black_loop(0.05))
        self.addCleanup(loop.cancel)

    async def connect(self):
        r, w = await asyncio.open_connection("127.0.0.1", self.port)
        self.addCleanup(w.close)
        w.write(b'{"t":"hello","app":"phonidget","stream":"camera"}\n')
        return r, w, await asyncio.wait_for(r.readline(), 3)

    async def until(self, test):
        for _ in range(100):
            if test():
                return
            await asyncio.sleep(0.03)
        self.fail("timed out")

    async def test_every_picture_shows_at_once_then_black_when_off(self):
        out = FakeOutput()
        await self.start(lambda: out)
        _, w, reply = await self.connect()
        self.assertEqual(reply, b'{"ok":true}\n')
        packets = video(5)
        for i, p in enumerate(packets[:4]):
            w.write(HEADER.pack(len(p), 0, 30) + p)
            await self.until(lambda: len(out.shown) == i + 1)       # nothing is held back
        luma = out.shown[-1][:PIXELS].reshape(HEIGHT, WIDTH)
        self.assertGreater(luma[100, 150], 200)
        self.assertLess(luma[-100, -150], 90)
        w.write(HEADER.pack(len(packets[4]), 1, 30) + packets[4])   # phone turned around
        await self.until(lambda: len(out.shown) == 5)
        luma = out.shown[-1][:PIXELS].reshape(HEIGHT, WIDTH)
        self.assertGreater(luma[-100, -150], 200)
        self.assertLess(luma[100, 150], 90)
        w.close()
        await self.until(lambda: np.array_equal(out.shown[-1], black()))
        seen = len(out.shown)
        await self.until(lambda: len(out.shown) > seen + 2)         # and black keeps coming

    async def test_damaged_video_does_not_stop_the_stream(self):
        out = FakeOutput()
        await self.start(lambda: out)
        _, w, _ = await self.connect()
        w.write(HEADER.pack(50, 0, 0) + os.urandom(50))
        p = video(1)[0]
        w.write(HEADER.pack(len(p), 0, 0) + p)
        await self.until(lambda: len(out.shown) == 1)

    async def test_missing_obs_is_explained(self):
        def fail():
            raise RuntimeError("OBS Virtual Camera device not found!")
        await self.start(fail)
        r, _, reply = await self.connect()
        self.assertIn(b"Install OBS", reply)
        self.assertEqual(await asyncio.wait_for(r.read(), 2), b"")


if __name__ == "__main__":
    unittest.main()
