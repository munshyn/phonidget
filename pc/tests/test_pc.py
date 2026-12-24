import asyncio
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mic import MicControl
from server import PanelServer


class FakeMics:
    def __init__(self, **mics):
        self.mics = mics            # name -> muted

    def list(self):
        return [{"id": n, "name": n, "muted": m} for n, m in self.mics.items()]

    def set_mute(self, mic_id, mute):
        self.mics[mic_id] = mute


class MicTests(unittest.TestCase):
    def test_mutes_all_and_restores_only_what_was_live(self):
        b = FakeMics(headset=False, webcam=True)
        c = MicControl(b)
        self.assertEqual(c.set_mute(True)["state"], "muted")
        self.assertEqual(b.mics, {"headset": True, "webcam": True})
        after = c.set_mute(False)
        self.assertEqual((after["state"], after["names"]), ("live", ["headset"]))   # not the one still muted
        self.assertEqual(b.mics, {"headset": False, "webcam": True})

    def test_repeated_mute_keeps_the_restore_list(self):
        b = FakeMics(headset=False, webcam=True)
        c = MicControl(b)
        c.set_mute(True); c.set_mute(True); c.set_mute(False)
        self.assertEqual(b.mics, {"headset": False, "webcam": True})

    def test_mic_plugged_in_while_muted_is_muted(self):
        b = FakeMics(headset=False)
        c = MicControl(b)
        c.set_mute(True)
        b.mics["usb"] = False
        self.assertEqual(c.poll()["state"], "muted")
        self.assertTrue(b.mics["usb"])
        c.set_mute(False)
        self.assertFalse(b.mics["usb"])

    def test_unmuting_in_windows_is_respected_and_shown(self):
        b = FakeMics(headset=False)
        c = MicControl(b)
        c.set_mute(True)
        b.mics["headset"] = False
        self.assertEqual(c.poll()["state"], "live")
        self.assertFalse(b.mics["headset"])

    def test_phone_sound_follows_the_mute(self):
        class Phone: muted = False
        phone, b = Phone(), FakeMics(**{"CABLE Output (VB-Audio)": False, "headset": False})
        c = MicControl(b, phone)
        c.set_mute(True)
        self.assertTrue(phone.muted)
        c.set_mute(False)
        self.assertFalse(phone.muted)
        b.mics["headset"] = True                    # muting another mic leaves the phone alone
        c.poll()
        self.assertFalse(phone.muted)
        b.mics["CABLE Output (VB-Audio)"] = True    # muted in Windows, not by us
        c.poll()
        self.assertTrue(phone.muted)

        def broken(): raise OSError
        phone.muted, b.list = False, broken
        with self.assertRaises(OSError):
            c.set_mute(True)
        self.assertTrue(phone.muted)                # still silent when Windows fails

    def test_unmute_after_restart_and_no_mics(self):
        b = FakeMics(headset=True)
        self.assertEqual(MicControl(b).set_mute(False)["state"], "live")
        self.assertEqual(MicControl(FakeMics()).poll()["state"], "none")


class ServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.asked = []

        async def poll():
            return {"t": "mic", "state": "live", "names": []}

        async def set_mic(mute):
            self.asked.append(mute)
            return {"t": "mic", "state": "muted" if mute else "live", "names": []}

        async def stats():
            return {"t": "stats", "cpu": 5}

        self.s = PanelServer(stats, poll, set_mic, log=lambda *_: None)
        self.port = await self.s.start(0)
        self.loops = [asyncio.create_task(self.s.mic_loop(0.05)), asyncio.create_task(self.s.stats_loop(0.05))]
        await asyncio.sleep(0.1)

    async def asyncTearDown(self):
        for t in self.loops:
            t.cancel()
        self.s.server.close()

    async def connect(self, first):
        r, w = await asyncio.open_connection("127.0.0.1", self.port)
        w.write(first)
        self.addCleanup(w.close)
        return r, w

    async def test_button_and_stats(self):
        r, w = await self.connect(b'{"t":"hello","app":"phonidget"}\n')
        self.assertEqual(json.loads(await asyncio.wait_for(r.readline(), 2))["state"], "live")
        w.write(b'not json\n{"t":"mic","mute":"yes"}\n{"t":"mic","mute":true}\n')
        seen = [json.loads(await asyncio.wait_for(r.readline(), 2)) for _ in range(4)]
        self.assertEqual(self.asked, [True])
        self.assertIn("stats", [m["t"] for m in seen])
        self.assertIn("muted", [m.get("state") for m in seen])

    async def test_web_page_is_turned_away(self):
        r, _ = await self.connect(b'POST / HTTP/1.1\r\n\r\n{"t":"hello","app":"phonidget"}\n{"t":"mic","mute":true}\n')
        try:
            self.assertEqual(await asyncio.wait_for(r.read(), 2), b"")
        except ConnectionError:
            pass
        self.assertEqual(self.asked, [])


if __name__ == "__main__":
    unittest.main()
