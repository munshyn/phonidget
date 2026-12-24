"""Graphics card load and temperature straight from Windows, as Task Manager reads them. Works for any make.

NVIDIA's own library gives the same numbers but takes 20 MB of memory.
"""
import ctypes
import struct
import time

_gdi = ctypes.WinDLL("gdi32")


class _Adapter(ctypes.Structure):
    _fields_ = [("handle", ctypes.c_uint32), ("luid", ctypes.c_byte * 8),
                ("sources", ctypes.c_uint32), ("precise", ctypes.c_uint32)]


class _Adapters(ctypes.Structure):
    _fields_ = [("count", ctypes.c_uint32), ("list", ctypes.POINTER(_Adapter))]


class _Info(ctypes.Structure):
    _fields_ = [("handle", ctypes.c_uint32), ("type", ctypes.c_int), ("data", ctypes.c_void_p), ("size", ctypes.c_uint32)]


_MEMORY, _PERFORMANCE = 3, 62       # KMTQAITYPE_GETSEGMENTSIZE, KMTQAITYPE_ADAPTERPERFDATA
_ADAPTER, _ENGINE = 0, 5            # D3DKMT_QUERYSTATISTICS_TYPE


class Gpu:
    """The card with the most memory of its own."""

    def __init__(self):
        found = (_Adapter * 32)()
        ask = _Adapters(32, found)
        if _gdi.D3DKMTEnumAdapters2(ctypes.byref(ask)):
            raise OSError("Windows did not list the graphics cards")
        self.card, most = None, 0
        for card in found[:ask.count]:
            try:
                memory, = struct.unpack_from("<Q", self._info(card, _MEMORY, 24))
            except OSError:
                continue
            if memory > most:
                self.card, most = card, memory
        if self.card is None:
            raise OSError("No graphics card found")
        _, self.engines = struct.unpack_from("<II", self._statistics(_ADAPTER))
        self.before = self._busy()

    def _info(self, card, kind, size, start=b""):
        data = ctypes.create_string_buffer(start, size)
        ask = _Info(card.handle, kind, ctypes.addressof(data), size)
        if _gdi.D3DKMTQueryAdapterInfo(ctypes.byref(ask)):
            raise OSError("Windows did not describe the graphics card")
        return data.raw

    def _statistics(self, kind, engine=0):
        # D3DKMT_QUERYSTATISTICS, x64: type, card, process, 776 bytes of results, engine number
        data = ctypes.create_string_buffer(808)
        struct.pack_into("<I8s", data, 0, kind, bytes(self.card.luid))
        struct.pack_into("<I", data, 800, engine)
        if _gdi.D3DKMTQueryStatistics(data):
            raise OSError("Windows did not report graphics card use")
        return data.raw[24:800]

    def _busy(self):
        """When, and how long each engine (3D, video, copy...) has worked so far, in seconds."""
        return time.perf_counter(), [struct.unpack_from("<q", self._statistics(_ENGINE, i))[0] / 1e7
                                     for i in range(self.engines)]

    def read(self):
        """Load of the busiest engine since the last read, and the temperature if the card reports one."""
        (was, old), (now, new) = self.before, self._busy()
        self.before = now, new
        load = max((b - a for a, b in zip(old, new)), default=0) / max(now - was, 0.001)
        try:
            tenths, = struct.unpack_from("<I", self._info(self.card, _PERFORMANCE, 64), 56)
        except OSError:
            tenths = 0
        return {"pct": round(100 * min(1, max(0, load))), "temp": round(tenths / 10) or None}
