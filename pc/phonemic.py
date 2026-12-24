"""Plays the phone's microphone into VB-CABLE, so any app can pick "CABLE Output" as its mic."""
import asyncio
import struct
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

RATE = 48000
FRAMES = 240                    # 5 ms per packet
PACKET = 2 + FRAMES * 2         # sound age in 0.1 ms, then 16-bit mono samples


class JitterBuffer:
    """Holds a few milliseconds of sound so uneven USB delivery is not heard.

    The phone and PC clocks never run at exactly the same speed. Playing up to 0.4%
    faster or slower keeps the delay steady, which is far too little to hear.
    """

    def __init__(self, target=2160, limit=4800):
        self.lock = threading.Lock()
        self.target, self.limit = target, limit
        self.buf = np.zeros(0, np.float32)
        self.average = float(target)
        self.offset = 0.0
        self.filling = True
        self.gaps = 0

    def push(self, samples):
        with self.lock:
            self.buf = np.concatenate((self.buf, samples))
            if len(self.buf) > self.target + 4800:      # after a stall, skip ahead instead of lagging
                self.buf = self.buf[-self.target:]
                self.average = float(self.target)

    def pull(self, n):
        with self.lock:
            fade_in = self.filling
            if self.filling:
                if len(self.buf) < max(self.target, n + 2):
                    return np.zeros(n, np.float32)
                self.filling, self.offset, self.average = False, 0.0, float(len(self.buf))
            self.average += 0.02 * (len(self.buf) - self.average)
            rate = 1 + 0.004 * max(-1.0, min(1.0, (self.average - self.target) / self.target))
            at = self.offset + rate * np.arange(n)
            if len(self.buf) < int(at[-1]) + 2:
                return self._run_dry(n)
            i = at.astype(np.int64)
            part = (at - i).astype(np.float32)
            out = self.buf[i] * (1 - part) + self.buf[i + 1] * part
            end = self.offset + rate * n
            self.offset = end - int(end)
            self.buf = self.buf[int(end):]
            if fade_in:
                out *= np.linspace(0, 1, n, dtype=np.float32)
            return out

    def _run_dry(self, n):
        """Fade out what is left, then collect a little more than before."""
        out = np.zeros(n, np.float32)
        left = self.buf[:n]
        out[:len(left)] = left * np.linspace(1, 0, len(left), dtype=np.float32)
        self.buf = self.buf[:0]
        self.filling = True
        self.gaps += 1
        self.target = min(self.target + FRAMES, self.limit)
        return out


def open_cable(pull):
    """Start playing into VB-CABLE. Returns None when it is not installed."""
    import sounddevice as sd
    sd._terminate()     # look again, so a cable installed while we run is found
    sd._initialize()
    for i, d in enumerate(sd.query_devices()):
        if (d["max_output_channels"] and "CABLE Input" in d["name"]
                and sd.query_hostapis(d["hostapi"])["name"] == "Windows WASAPI"):
            return open_output(i, pull)
    return None


def open_output(device, pull):
    import sounddevice as sd

    def play(out, frames, _time, _status):
        out[:] = pull(frames)[:, None]

    stream = sd.OutputStream(device=device, samplerate=RATE, channels=2, dtype="float32", latency="low",
                             callback=play, extra_settings=sd.WasapiSettings(auto_convert=True))
    stream.start()
    return stream


class PhoneMic:
    def __init__(self, open_stream=open_cable, log=print):
        self.open_stream, self.log = open_stream, log
        self.thread = ThreadPoolExecutor(1)     # keeps all audio device calls on one thread
        self.busy = asyncio.Lock()
        self.muted = False
        self.volume = 1.0
        self.current = None
        self.buffer = None
        self.age = 0.0                          # ms between sound reaching the phone and leaving it

    def _play(self, buffer, n):
        """The next sound for the cable, or silence while muted, with a short fade between them."""
        goal = 0.0 if self.muted else 1.0
        out = buffer.pull(n) * np.linspace(self.volume, goal, n, dtype=np.float32)
        self.volume = goal
        return out

    async def serve(self, reader, writer):
        """One phone stream. A newer one replaces an older one that was left hanging."""
        if self.current:
            self.current.transport.abort()
        self.current = writer
        loop = asyncio.get_running_loop()
        async with self.busy:
            buffer = self.buffer = JitterBuffer()
            try:
                stream = await loop.run_in_executor(self.thread, self.open_stream, lambda n: self._play(buffer, n))
            except Exception as e:
                self.log(f"Could not open VB-CABLE: {e}")
                stream = None
            try:
                writer.write(b'{"ok":true}\n' if stream else b'{"ok":false,"why":"Install VB-CABLE on the PC"}\n')
                await writer.drain()
                if not stream:
                    return
                self.log("Phone microphone is on.")
                count = 0
                while True:
                    packet = await reader.readexactly(PACKET)
                    age, = struct.unpack_from("<H", packet)
                    self.age += 0.05 * (age / 10 - self.age)
                    buffer.push(np.frombuffer(packet, "<i2", offset=2).astype(np.float32) / 32768)
                    count += 1
                    if count % 200 == 0 and not stream.active:
                        self.log("VB-CABLE stopped. Trying again.")
                        return
            except (asyncio.IncompleteReadError, ConnectionError):
                pass
            finally:
                if self.current is writer:
                    self.current = None
                if stream:
                    await loop.run_in_executor(self.thread, stream.close)
                    self.log("Phone microphone is off.")
