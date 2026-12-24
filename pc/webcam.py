"""Shows the phone's camera in OBS Virtual Camera, so any app can pick it as a webcam."""
import asyncio
import struct
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import numpy as np

WIDTH, HEIGHT, FPS = 1280, 720, 30
HEADER = struct.Struct("<IBH")      # bytes of video, upside down (0 or 1), picture age in ms
LARGEST = 4_000_000
PIXELS = WIDTH * HEIGHT


@lru_cache
def black():
    """Made when the webcam is first used, to save memory until then."""
    return np.concatenate((np.full(PIXELS, 16, np.uint8), np.full(PIXELS // 2, 128, np.uint8)))


def open_camera():
    import pyvirtualcam
    return pyvirtualcam.Camera(WIDTH, HEIGHT, FPS, fmt=pyvirtualcam.PixelFormat.I420, backend="obs")


class Decoder:
    def __init__(self):
        import av
        self.av = av
        self.codec = av.CodecContext.create("h264", "r")
        self.codec.thread_type = "NONE"     # frame threads would each hold back a picture
        self.codec.flags |= av.codec.context.Flags.low_delay

    def decode(self, data, upside_down):
        """The newest picture in `data` as flat I420, or None."""
        picture = None
        for frame in self.codec.decode(self.av.Packet(data)):
            picture = frame
        if picture is None:
            return None
        flat = picture.reformat(WIDTH, HEIGHT, "yuv420p").to_ndarray().reshape(-1)
        if upside_down:
            u = PIXELS + PIXELS // 4
            flat = np.concatenate((flat[:PIXELS][::-1], flat[PIXELS:u][::-1], flat[u:][::-1]))
        return flat


class PhoneCamera:
    """Once used, the virtual camera stays open and shows black, so apps do not lose their webcam."""

    def __init__(self, open_output=open_camera, log=print):
        self.open_output, self.log = open_output, log
        self.thread = ThreadPoolExecutor(1)     # decoding and output stay on one thread
        self.busy = asyncio.Lock()
        self.output = None
        self.current = None
        self.age = 0.0

    def _open(self):
        if self.output is None:
            self.output = self.open_output()
        return Decoder()

    def _show(self, decoder, data, upside_down):
        try:
            picture = decoder.decode(data, upside_down)
        except decoder.av.error.InvalidDataError:
            return      # a damaged picture: the next complete one repairs it
        if picture is not None:
            self.output.send(picture)

    def _black(self):
        if self.output is not None:
            self.output.send(black())

    async def black_loop(self, every=0.2):
        """Keep the black picture alive while the camera is off."""
        loop = asyncio.get_running_loop()
        while True:
            if self.output is not None and self.current is None:
                await loop.run_in_executor(self.thread, self._black)
            await asyncio.sleep(every)

    async def serve(self, reader, writer):
        """One phone stream. A newer one replaces an older one that was left hanging."""
        if self.current:
            self.current.transport.abort()
        self.current = writer
        loop = asyncio.get_running_loop()
        async with self.busy:
            started = False
            try:
                try:
                    decoder = await loop.run_in_executor(self.thread, self._open)
                except Exception as e:
                    self.log(f"Could not open OBS Virtual Camera: {e}")
                    why = "OBS camera is in use" if "already" in str(e).lower() else "Install OBS on the PC"
                    writer.write(b'{"ok":false,"why":"%s"}\n' % why.encode())
                    await writer.drain()
                    return
                writer.write(b'{"ok":true}\n')
                started = True
                self.log("Phone camera is on.")
                while True:
                    size, upside_down, age = HEADER.unpack(await reader.readexactly(HEADER.size))
                    if size > LARGEST:
                        return
                    data = await reader.readexactly(size)
                    self.age += 0.1 * (age - self.age)
                    await loop.run_in_executor(self.thread, self._show, decoder, data, upside_down)
            except (asyncio.IncompleteReadError, ConnectionError):
                pass
            finally:
                if self.current is writer:
                    self.current = None
                if started:
                    await loop.run_in_executor(self.thread, self._black)
                    self.log("Phone camera is off.")
