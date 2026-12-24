import asyncio
import os
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tray import Worker, open_log


class WorkerTests(unittest.TestCase):
    def make(self, job, **more):
        self.said, self.taken = [], threading.Event()
        w = Worker(job, self.said.append, self.taken.set, pause=0.01, **more)
        w.start()
        return w

    def test_starts_again_after_a_failure_and_stops_cleanly(self):
        runs, up, closed = [], threading.Event(), threading.Event()
        async def job():
            runs.append(1)
            if len(runs) == 1:
                raise RuntimeError("broken")
            up.set()
            try:
                await asyncio.sleep(60)
            finally:
                closed.set()
        w = self.make(job)
        self.assertTrue(up.wait(5))
        self.assertIn("broken", self.said[0])
        w.stop()
        self.assertTrue(closed.is_set())
        self.assertFalse(w.is_alive())
        self.assertEqual(len(runs), 2)

    def test_second_copy_gives_up_but_a_restart_waits(self):
        async def busy(): return False
        self.make(busy)
        self.assertTrue(self.taken.wait(5))
        tries = []
        up = threading.Event()
        async def soon():
            tries.append(1)
            if len(tries) < 2: return False
            up.set()
            await asyncio.sleep(60)
        w = self.make(soon, patience=3)
        self.assertTrue(up.wait(5))
        self.assertFalse(self.taken.is_set())
        w.stop()

    def test_log_does_not_grow_forever(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x.log")
            with open(path, "w") as f: f.write("a" * 100)
            open_log(path, most=50).close()
            self.assertEqual((os.path.getsize(path), os.path.getsize(path + ".old")), (0, 100))
