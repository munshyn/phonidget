import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import procs
from gpu import Gpu
from stats import Stats


class AppTests(unittest.TestCase):
    def test_same_names_are_one_app_and_all_are_kept(self):
        real, shots = procs.snapshot, [
            {(1, 0): ("a.exe", 0, 10), (2, 0): ("a.exe", 0, 20), (3, 0): ("b.exe", 0, 5)},
            {(1, 0): ("a.exe", 0, 10), (2, 0): ("a.exe", 0, 20), (3, 0): ("b.exe", 1, 5)}]
        procs.snapshot = lambda: shots.pop(0)
        self.addCleanup(setattr, procs, "snapshot", real)
        top = procs.TopApps(1)
        top.read()
        self.assertEqual([a["name"] for a in top.read(1)], ["b"])
        self.assertEqual([(a["name"], a["mem"], a["n"]) for a in top.all], [("b", 5, 1), ("a", 30, 2)])


class GpuTests(unittest.TestCase):
    def test_load_is_the_busiest_engine_since_the_last_read(self):
        g = Gpu.__new__(Gpu)
        g.card, g.before = None, (10.0, [1.0, 5.0])
        g._busy = lambda: (12.0, [1.2, 6.0])
        g._info = lambda *_: bytes(56) + (374).to_bytes(4, "little") + bytes(4)
        self.assertEqual(g.read(), {"pct": 50, "temp": 37})

    def test_real_readings_make_sense(self):
        s = Stats()
        time.sleep(0.3)
        r = s.read()
        self.assertTrue(0 <= r["cpu"] <= 100 and 0 < r["mem"]["pct"] <= 100)
        if s.gpu:
            self.assertTrue(0 <= r["gpu"]["pct"] <= 100)
