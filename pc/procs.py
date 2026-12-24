"""All processes in one Windows call, the way Task Manager does it (64-bit Windows)."""
import ctypes
import struct
import time

_query = ctypes.WinDLL("ntdll").NtQuerySystemInformation
_PROCESSES, _TOO_SMALL = 5, 0xC0000004


def snapshot():
    """{(pid, start time): (name, cpu seconds, private memory in use)}"""
    size = ctypes.c_ulong(1 << 20)
    while True:
        buf = ctypes.create_string_buffer(size.value + 65536)
        status = _query(_PROCESSES, buf, len(buf), ctypes.byref(size)) & 0xFFFFFFFF
        if status != _TOO_SMALL:
            break
    if status:
        raise OSError(f"NtQuerySystemInformation failed: {status:#x}")
    raw, base, at, found = buf.raw, ctypes.addressof(buf), 0, {}
    while True:
        # SYSTEM_PROCESS_INFORMATION, x64
        step, = struct.unpack_from("<I", raw, at)
        memory, = struct.unpack_from("<q", raw, at + 8)
        started, user, kernel = struct.unpack_from("<qqq", raw, at + 32)
        length, = struct.unpack_from("<H", raw, at + 56)
        name_at, = struct.unpack_from("<Q", raw, at + 64)
        pid, = struct.unpack_from("<Q", raw, at + 80)
        if pid:
            start = name_at - base
            name = raw[start:start + length].decode("utf-16-le", "replace") if name_at else "System"
            found[pid, started] = (name, (user + kernel) / 1e7, memory)
        if not step:
            return found
        at += step


class TopApps:
    def __init__(self, cores):
        self.cores, self.before, self.at = cores, {}, 0.0
        self.all = []       # every app from the last read, busiest first

    def read(self, count=4):
        """Processes with the same name count as one app. Returns the busiest."""
        now, procs = time.monotonic(), snapshot()
        gap, total = max(now - self.at, 0.001), {}
        for key, (name, cpu, memory) in procs.items():
            name = name[:-4] if name.lower().endswith(".exe") else name
            used = cpu - self.before[key][1] if key in self.before else 0
            old = total.get(name, (0, 0, 0))
            total[name] = (old[0] + 100 * used / gap / self.cores, old[1] + memory, old[2] + 1)
        self.before, self.at = procs, now
        top = sorted(total.items(), key=lambda a: a[1], reverse=True)
        self.all = [{"name": n, "cpu": round(c, 1), "mem": m, "n": copies} for n, (c, m, copies) in top]
        return self.all[:count]
