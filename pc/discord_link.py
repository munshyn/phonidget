"""Reads voice channel activity and message notifications from the Discord app on this PC.

Read-only on purpose: Discord undoes voice changes when the app that made them disconnects,
and the panel's mute button already covers Discord.
"""
import asyncio
import base64
import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import secrets
import struct
import time

SCOPES = ["identify", "rpc", "rpc.voice.read", "rpc.notifications.read"]
REDIRECT = "http://127.0.0.1"
TOKEN_URL = "https://discord.com/api/oauth2/token"
SAVED = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".discord")
PIPE = r"\\.\pipe\discord-ipc-{}"
CHANNEL_EVENTS = ("VOICE_STATE_CREATE", "VOICE_STATE_UPDATE", "VOICE_STATE_DELETE", "SPEAKING_START", "SPEAKING_STOP")
HANDSHAKE, FRAME, CLOSE, PING, PONG = range(5)


class DiscordError(Exception):
    pass


# --- Saved sign-in, encrypted so that only this Windows account can read it ---

class _Blob(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _protect(data, undo=False):
    source = _Blob(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
    result = _Blob()
    call = ctypes.windll.crypt32.CryptUnprotectData if undo else ctypes.windll.crypt32.CryptProtectData
    if not call(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(result)):
        raise OSError("Windows could not read the saved Discord sign-in")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(result.data, ctypes.c_void_p))


def save(login, path=SAVED):
    with open(path + ".new", "wb") as f:
        f.write(_protect(json.dumps(login).encode()))
    os.replace(path + ".new", path)


def load(path=SAVED):
    try:
        with open(path, "rb") as f:
            return json.loads(_protect(f.read(), undo=True))
    except (OSError, ValueError):
        return None


# --- Sign-in. PKCE with a public client, so there is no secret to store. ---

def _post_token(fields):
    import urllib.error, urllib.parse, urllib.request    # only needed every few days, so not kept in memory
    request = urllib.request.Request(TOKEN_URL, urllib.parse.urlencode(fields).encode(),
                                     {"User-Agent": "Phonidget/1.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=15) as r:
            reply = json.load(r)
    except urllib.error.HTTPError as e:
        raise DiscordError(f"Discord refused the sign-in ({e.code}): {e.read(300).decode(errors='replace')}")
    return {"client_id": fields["client_id"], "access": reply["access_token"], "refresh": reply["refresh_token"],
            "until": time.time() + reply["expires_in"]}


def refresh(login):
    return _post_token({"client_id": login["client_id"], "grant_type": "refresh_token", "refresh_token": login["refresh"]})


async def sign_in(rpc, client_id, post=_post_token):
    """Ask in the Discord app, then trade the answer for a token."""
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    reply = await rpc.ask("AUTHORIZE", {"client_id": client_id, "scopes": SCOPES, "code_challenge": challenge,
                                        "code_challenge_method": "S256"}, timeout=180)
    return await asyncio.to_thread(post, {"client_id": client_id, "grant_type": "authorization_code",
                                          "code": reply["code"], "redirect_uri": REDIRECT, "code_verifier": verifier})


class Rpc:
    """One connection to the Discord app."""

    def __init__(self, reader, writer, on_event):
        self.reader, self.writer, self.on_event = reader, writer, on_event
        self.waiting = {}
        self.ready = asyncio.get_running_loop().create_future()
        self.task = asyncio.create_task(self._read())

    @classmethod
    async def connect(cls, client_id, on_event=lambda evt, data: None, pipe=PIPE):
        """None when Discord is not running."""
        loop = asyncio.get_running_loop()
        for n in range(10):
            reader = asyncio.StreamReader()
            protocol = asyncio.StreamReaderProtocol(reader)
            try:
                transport, _ = await loop.create_pipe_connection(lambda: protocol, pipe.format(n))
            except OSError:
                continue
            rpc = cls(reader, asyncio.StreamWriter(transport, protocol, reader, loop), on_event)
            try:
                rpc._send(HANDSHAKE, {"v": 1, "client_id": client_id})
                await asyncio.wait_for(asyncio.shield(rpc.ready), 10)
                return rpc
            except BaseException:
                rpc.close()
                raise
        return None

    def _send(self, op, message):
        data = json.dumps(message).encode()
        self.writer.write(struct.pack("<II", op, len(data)) + data)

    async def ask(self, cmd, args=None, evt=None, timeout=10):
        if self.task.done():
            raise DiscordError("Discord closed the connection")
        nonce = secrets.token_hex(8)
        message = {"cmd": cmd, "args": args or {}, "nonce": nonce}
        if evt:
            message["evt"] = evt
        answer = self.waiting[nonce] = asyncio.get_running_loop().create_future()
        try:
            self._send(FRAME, message)
            return await asyncio.wait_for(answer, timeout)
        except asyncio.TimeoutError:
            raise DiscordError(f"Discord did not answer {cmd}")
        finally:
            self.waiting.pop(nonce, None)

    async def _read(self):
        problem = "Discord closed the connection"
        try:
            while True:
                op, size = struct.unpack("<II", await self.reader.readexactly(8))
                if size > 16_000_000:
                    break
                message = json.loads(await self.reader.readexactly(size))
                if op == PING:
                    self._send(PONG, message)
                elif op == CLOSE:
                    problem = message.get("message") or problem
                    break
                elif op == FRAME:
                    self._handle(message)
        except (asyncio.IncompleteReadError, OSError, ValueError):
            pass
        finally:
            for f in [self.ready, *self.waiting.values()]:
                if not f.done():
                    f.set_exception(DiscordError(problem))
                    f.exception()       # it may have no listener left
            self.writer.close()

    def _handle(self, message):
        data = message.get("data") or {}
        answer = self.waiting.get(message.get("nonce"))
        if answer is not None:
            if not answer.done():
                if message.get("evt") == "ERROR":
                    answer.set_exception(DiscordError(data.get("message") or "Discord reported an error"))
                else:
                    answer.set_result(data)
        elif message.get("evt") == "READY":
            if not self.ready.done():
                self.ready.set_result(data)
        elif message.get("cmd") == "DISPATCH":
            self.on_event(message.get("evt"), data)

    def close(self):
        self.task.cancel()
        self.writer.close()


class Discord:
    """Keeps the panel's Discord box up to date."""

    def __init__(self, publish, log=print, pipe=PIPE, path=SAVED, refresh_login=refresh, retry=5):
        self.publish, self.log, self.pipe, self.path = publish, log, pipe, path
        self.refresh_login, self.retry = refresh_login, retry
        self.messages = []          # newest first
        self.state = None
        self._leave()

    def _leave(self):
        self.channel, self.channel_id = None, None
        self.people, self.talking = {}, set()

    def _show(self, state=None):
        self.state = state or self.state
        self.publish({"t": "discord", "state": self.state, "channel": self.channel,
                      "people": [{"name": p["name"], "muted": p["muted"], "talking": i in self.talking}
                                 for i, p in self.people.items()],
                      "messages": self.messages})

    async def clear(self, _message=None):
        self.messages = []
        self._show()

    async def run(self):
        while True:
            rpc, state = None, "closed"
            try:
                login = load(self.path)
                if not login:
                    state = "setup"
                else:
                    rpc = await self._start(login)
                    if rpc:
                        await rpc.task      # until Discord closes
            except (DiscordError, OSError, KeyError, asyncio.TimeoutError) as e:
                self.log(f"Discord: {e or 'no answer'}")
                state = "error"
            finally:
                if rpc:
                    rpc.close()
            self._leave()
            if state != self.state:
                self._show(state)
            await asyncio.sleep(self.retry if state != "error" else self.retry * 6)

    async def _start(self, login):
        if login["until"] - time.time() < 86400:
            login = await asyncio.to_thread(self.refresh_login, login)
            save(login, self.path)
        events = asyncio.Queue()
        rpc = await Rpc.connect(login["client_id"], lambda evt, data: events.put_nowait((evt, data)), self.pipe)
        if not rpc:
            return None
        try:
            await rpc.ask("AUTHENTICATE", {"access_token": login["access"]})
            await rpc.ask("SUBSCRIBE", evt="VOICE_CHANNEL_SELECT")
            await rpc.ask("SUBSCRIBE", evt="NOTIFICATION_CREATE")
            await self._join(rpc)
        except BaseException:
            rpc.close()
            raise
        self._show("on")
        worker = asyncio.create_task(self._follow(rpc, events))
        rpc.task.add_done_callback(lambda _: worker.cancel())
        return rpc

    async def _follow(self, rpc, events):
        while True:
            evt, data = await events.get()
            try:
                if evt == "VOICE_CHANNEL_SELECT":
                    await self._join(rpc)
                elif not self._apply(evt, data):
                    continue
                self._show()
            except (DiscordError, KeyError, TypeError) as e:
                self.log(f"Discord: {e}")

    async def _join(self, rpc):
        """Follow whichever voice channel the user is in now, if any."""
        old = self.channel_id
        now = await rpc.ask("GET_SELECTED_VOICE_CHANNEL")
        new = now.get("id")
        if old and old != new:
            for evt in CHANNEL_EVENTS:
                await rpc.ask("UNSUBSCRIBE", {"channel_id": old}, evt)
        if old != new:
            self._leave()
        if not new:
            return
        if old != new:
            for evt in CHANNEL_EVENTS:
                await rpc.ask("SUBSCRIBE", {"channel_id": new}, evt)
            now = await rpc.ask("GET_SELECTED_VOICE_CHANNEL")    # someone may have joined meanwhile
            if now.get("id") != new:
                return      # moved again: another event is already on its way
        self.channel_id, self.channel = new, now.get("name") or "Call"
        self.people = {s["user"]["id"]: self._person(s) for s in now.get("voice_states") or []}

    @staticmethod
    def _person(s):
        user, voice = s["user"], s.get("voice_state") or {}
        return {"name": s.get("nick") or user.get("global_name") or user.get("username") or "Someone",
                "muted": any(voice.get(k) for k in ("mute", "self_mute", "deaf", "self_deaf"))}

    def _apply(self, evt, data):
        """Returns whether the panel needs a new picture."""
        if evt in ("VOICE_STATE_CREATE", "VOICE_STATE_UPDATE"):
            person = self._person(data)
            if self.people.get(data["user"]["id"]) == person:
                return False
            self.people[data["user"]["id"]] = person
        elif evt == "VOICE_STATE_DELETE":
            self.people.pop(data["user"]["id"], None)
            self.talking.discard(data["user"]["id"])
        elif evt == "SPEAKING_START":
            self.talking.add(data["user_id"])
        elif evt == "SPEAKING_STOP":
            self.talking.discard(data["user_id"])
        elif evt == "NOTIFICATION_CREATE":
            tidy = lambda text, most: " ".join(str(text or "").split())[:most]
            self.messages = [{"from": tidy(data.get("title"), 60), "text": tidy(data.get("body"), 200),
                              "at": int(time.time() * 1000)}] + self.messages[:2]
        else:
            return False
        return True
