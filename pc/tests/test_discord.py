import asyncio
import hashlib
import base64
import json
import os
import struct
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import discord_link as d


def state(i, name, muted=False):
    return {"user": {"id": i, "username": name.lower()}, "nick": name, "voice_state": {"self_mute": muted}}


class FakeDiscord:
    """Speaks Discord's protocol on a private pipe, so no real account is touched."""

    def __init__(self):
        self.pipe = r"\\.\pipe\phonidget-test-" + os.urandom(4).hex() + "-{}"
        self.channel, self.asked, self.subs, self.writer = None, [], set(), None

    async def start(self):
        loop = asyncio.get_running_loop()

        def protocol():
            reader = asyncio.StreamReader()
            return asyncio.StreamReaderProtocol(reader, self.talk)
        self.server, = await loop.start_serving_pipe(protocol, self.pipe.format(0))

    def send(self, message, op=1):
        data = json.dumps(message).encode()
        self.writer.write(struct.pack("<II", op, len(data)) + data)

    def event(self, evt, data):
        self.send({"cmd": "DISPATCH", "evt": evt, "data": data})

    async def talk(self, reader, writer):
        self.writer = writer
        try:
            while True:
                op, size = struct.unpack("<II", await reader.readexactly(8))
                m = json.loads(await reader.readexactly(size))
                if op == 0:
                    self.event("READY", {"v": 1})
                    continue
                self.asked.append(m)
                data, evt = {}, None
                if m["cmd"] == "AUTHORIZE":
                    data = {"code": "the-code"}
                elif m["cmd"] == "AUTHENTICATE" and m["args"]["access_token"] != "good":
                    data, evt = {"code": 4009, "message": "Invalid token"}, "ERROR"
                elif m["cmd"] == "GET_SELECTED_VOICE_CHANNEL":
                    data = self.channel
                elif m["cmd"] == "SUBSCRIBE":
                    self.subs.add((m["evt"], m["args"].get("channel_id")))
                elif m["cmd"] == "UNSUBSCRIBE":
                    self.subs.discard((m["evt"], m["args"].get("channel_id")))
                self.send({"cmd": m["cmd"], "nonce": m["nonce"], "evt": evt, "data": data})
        except (asyncio.IncompleteReadError, OSError):
            pass
        finally:
            writer.close()


class DiscordTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fake, self.seen, self.logs = FakeDiscord(), [], []
        await self.fake.start()
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "login")

    async def asyncTearDown(self):
        if hasattr(self, "task"):
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        self.fake.server.close()
        await asyncio.sleep(0.05)       # let both ends of the pipe finish closing
        self.dir.cleanup()

    def run_link(self, access="good", days=6, **more):
        if access:
            d.save({"client_id": "1", "access": access, "refresh": "r", "until": time.time() + days * 86400}, self.path)
        self.link = d.Discord(self.seen.append, self.logs.append, self.fake.pipe, self.path, retry=0.05, **more)
        self.task = asyncio.create_task(self.link.run())

    async def until(self, test):
        for _ in range(150):
            if self.seen and test(self.seen[-1]):
                return self.seen[-1]
            await asyncio.sleep(0.02)
        self.fail(f"last seen: {self.seen[-1:]} {self.logs}")

    async def test_voice_channel_people_and_talking(self):
        self.fake.channel = {"id": "7", "name": "General", "voice_states": [state("1", "Ana"), state("2", "Ben", True)]}
        self.run_link()
        m = await self.until(lambda m: m["state"] == "on")
        self.assertEqual((m["channel"], [(p["name"], p["muted"]) for p in m["people"]]),
                         ("General", [("Ana", False), ("Ben", True)]))
        self.fake.event("SPEAKING_START", {"user_id": "1"})
        await self.until(lambda m: m["people"][0]["talking"])
        self.fake.event("SPEAKING_STOP", {"user_id": "1"})
        await self.until(lambda m: not m["people"][0]["talking"])
        self.fake.event("VOICE_STATE_CREATE", state("3", "Cy"))
        await self.until(lambda m: len(m["people"]) == 3)
        self.fake.event("VOICE_STATE_DELETE", state("1", "Ana"))
        await self.until(lambda m: [p["name"] for p in m["people"]] == ["Ben", "Cy"])

    async def test_moving_and_leaving_channels(self):
        self.fake.channel = {"id": "7", "name": "General", "voice_states": []}
        self.run_link()
        await self.until(lambda m: m["channel"] == "General")
        self.fake.channel = {"id": "8", "name": "Games", "voice_states": [state("1", "Ana")]}
        self.fake.event("VOICE_CHANNEL_SELECT", {"channel_id": "8"})
        await self.until(lambda m: m["channel"] == "Games")
        self.assertEqual({c for _, c in self.fake.subs if c}, {"8"})
        self.fake.channel = None
        self.fake.event("VOICE_CHANNEL_SELECT", {"channel_id": None})
        await self.until(lambda m: m["channel"] is None and not m["people"])
        self.assertEqual({c for _, c in self.fake.subs if c}, set())

    async def test_messages_newest_first_and_clear(self):
        self.run_link()
        await self.until(lambda m: m["state"] == "on")
        for i in range(5):
            self.fake.event("NOTIFICATION_CREATE", {"title": f"Ana {i}", "body": "hi\n there " + "x" * 500})
        m = await self.until(lambda m: m["messages"] and m["messages"][0]["from"] == "Ana 4")
        self.assertEqual([x["from"] for x in m["messages"]], ["Ana 4", "Ana 3", "Ana 2"])
        self.assertTrue(m["messages"][0]["text"].startswith("hi there x"))
        self.assertEqual(len(m["messages"][0]["text"]), 200)
        await self.link.clear()
        self.assertEqual(self.seen[-1]["messages"], [])

    async def test_states_when_not_ready(self):
        self.run_link(access=None)
        await self.until(lambda m: m["state"] == "setup")
        d.save({"client_id": "1", "access": "good", "refresh": "r", "until": time.time() + 9e5}, self.path)
        await self.until(lambda m: m["state"] == "on")          # picks up a finished setup by itself
        self.fake.server.close()
        self.fake.writer.close()
        await self.until(lambda m: m["state"] == "closed")

    async def test_rejected_login_is_an_error(self):
        self.run_link(access="bad")
        await self.until(lambda m: m["state"] == "error")
        self.assertIn("Invalid token", self.logs[0])

    async def test_old_login_is_renewed_and_saved(self):
        self.run_link(access="old", days=0, refresh_login=lambda old: dict(old, access="good", until=time.time() + 6e5))
        await self.until(lambda m: m["state"] == "on")
        self.assertEqual(d.load(self.path)["access"], "good")

    async def test_sign_in_uses_pkce_and_no_secret(self):
        rpc = await d.Rpc.connect("1", pipe=self.fake.pipe)
        sent = {}
        await d.sign_in(rpc, "1", post=lambda fields: sent.update(fields) or {})
        rpc.close()
        args = self.fake.asked[0]["args"]
        digest = hashlib.sha256(sent["code_verifier"].encode()).digest()
        self.assertEqual(args["code_challenge"], base64.urlsafe_b64encode(digest).rstrip(b"=").decode())
        self.assertEqual(sent["code"], "the-code")
        self.assertNotIn("client_secret", sent)

    async def test_saved_login_is_not_readable_text(self):
        d.save({"access": "very-private"}, self.path)
        with open(self.path, "rb") as f:
            self.assertNotIn(b"very-private", f.read())


if __name__ == "__main__":
    unittest.main()
