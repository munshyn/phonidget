"""PC load: CPU, GPU, memory, network and the busiest apps."""
import time

import psutil

from gpu import Gpu
from procs import TopApps


class Stats:
    def __init__(self):
        self.top = TopApps(psutil.cpu_count() or 1)
        self.top.read()
        self.net = None
        self.apps = []
        self.apps_at = 0.0
        psutil.cpu_percent()
        try:
            self.gpu = Gpu()
        except OSError:
            self.gpu = None

    def read(self):
        mem = psutil.virtual_memory()
        down, up = self._network()
        if time.monotonic() - self.apps_at >= 2:
            self.apps, self.apps_at = self.top.read(), time.monotonic()
        now = time.time()
        return {"t": "stats",
                "time": int(now * 1000),
                "zone": time.localtime(now).tm_gmtoff * 1000,
                "cpu": round(psutil.cpu_percent()),
                "gpu": self._gpu(),
                "mem": {"pct": round(mem.percent), "used": mem.total - mem.available, "total": mem.total},
                "net": {"down": down, "up": up},
                "apps": self.apps}

    def _gpu(self):
        if not self.gpu:
            return None
        try:
            return self.gpu.read()
        except OSError:
            return None

    def _network(self):
        """Bytes per second on the busiest adapter, so VPN traffic is not counted twice."""
        now = time.monotonic()
        nics = {n: (c.bytes_recv, c.bytes_sent) for n, c in psutil.net_io_counters(pernic=True).items()
                if "loopback" not in n.lower()}
        before, self.net = self.net, (now, nics)
        if not before or now <= before[0]:
            return 0, 0
        gap = now - before[0]
        rates = [(max(0, r - before[1][n][0]) / gap, max(0, s - before[1][n][1]) / gap)
                 for n, (r, s) in nics.items() if n in before[1]]
        down, up = max(rates, key=sum, default=(0, 0))
        return int(down), int(up)
