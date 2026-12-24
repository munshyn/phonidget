"""Talks to the phone, on this PC only: one JSON message per line, and phone sound and video on connections of their own."""
import asyncio
import json
import os

PORT = int(os.environ.get("PHONIDGET_PORT", 8777))     # changed only for testing beside a running copy


class PanelServer:
    def __init__(self, read_stats, poll_mic, set_mic, streams=None, actions=None, log=print):
        """These are async functions, so slow Windows calls never block the button."""
        self.read_stats, self.poll_mic, self.set_mic, self.log = read_stats, poll_mic, set_mic, log
        self.streams = streams or {}    # name -> handler for connections that carry sound or video
        self.actions = actions or {}    # message type -> what to do when the phone sends it
        self.latest = {}                # what a phone needs to see as soon as it connects
        self.clients = set()
        self.mic = None

    async def start(self, port=PORT):
        # reuse_address off: a second copy must fail instead of silently sharing the port
        self.server = await asyncio.start_server(self._client, "127.0.0.1", port, limit=4096, reuse_address=False)
        return self.server.sockets[0].getsockname()[1]

    async def _client(self, reader, writer):
        try:
            # The first line must be our hello. This also turns away web pages poking at local ports.
            hello = self._parse(await asyncio.wait_for(reader.readline(), 5))
            if hello.get("t") != "hello" or hello.get("app") != "phonidget":
                return
            if "stream" in hello:
                handler = self.streams.get(str(hello["stream"]))
                if handler:
                    await handler(reader, writer)
                return
            self.clients.add(writer)
            if self.mic:
                self._send(writer, self.mic)
            for msg in self.latest.values():
                self._send(writer, msg)
            while line := await reader.readline():
                msg = self._parse(line)
                if msg.get("t") == "mic" and isinstance(msg.get("mute"), bool):
                    try:
                        self._publish_mic(await self.set_mic(msg["mute"]), force=True)
                    except Exception as e:
                        self.log(f"Could not change the microphone: {e}")
                        self.mic = None     # so the next check re-sends the true state
                elif msg.get("t") in self.actions:
                    await self.actions[msg["t"]](msg)
        except (asyncio.TimeoutError, ConnectionError, ValueError):
            pass
        finally:
            self.clients.discard(writer)
            writer.close()

    @staticmethod
    def _parse(line):
        try:
            msg = json.loads(line)
        except ValueError:
            return {}
        return msg if isinstance(msg, dict) else {}

    @staticmethod
    def _send(writer, msg):
        writer.write(json.dumps(msg, separators=(",", ":")).encode() + b"\n")

    def send(self, msg):
        """To every connected phone, once."""
        for w in list(self.clients):
            if w.transport.get_write_buffer_size() > 65536:     # phone stopped reading
                self.clients.discard(w)
                w.transport.abort()
            else:
                self._send(w, msg)

    def publish(self, msg):
        self.latest[msg["t"]] = msg
        self.send(msg)

    def _publish_mic(self, state, force=False):
        if force or state != self.mic:
            self.mic = state
            self.send(state)

    async def mic_loop(self, every=0.5):
        while True:
            try:
                self._publish_mic(await self.poll_mic())
            except Exception as e:
                self.log(f"Could not read the microphones: {e}")
            await asyncio.sleep(every)

    async def stats_loop(self, every=1):
        while True:
            if self.clients:
                try:
                    self.send(await self.read_stats())
                except Exception as e:
                    self.log(f"Could not read PC load: {e}")
            await asyncio.sleep(every)
