"""Runs Phonidget in the background with an icon by the clock. start-phonidget.cmd shows a window instead."""
import asyncio
import os
import subprocess
import sys
import threading
import time
import traceback

import pystray
from PIL import Image

import main

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "phonidget.log")
RESTARTED = "--restarted"


def open_log(path=LOG, most=500_000):
    """There is no window to print to, so everything goes to a file. Keeps one older file."""
    if os.path.exists(path) and os.path.getsize(path) > most:
        os.replace(path, path + ".old")
    return open(path, "a", encoding="utf-8", buffering=1)


class Worker(threading.Thread):
    """Runs the panel, and starts it again if it ever fails."""

    def __init__(self, run, say, on_taken, patience=0, pause=10):
        super().__init__(daemon=True)
        self.job, self.say, self.on_taken = run, say, on_taken
        self.patience, self.pause = patience, pause     # tries while an old copy closes; seconds after a failure
        self.loop = self.task = None
        self.stopping = threading.Event()
        self.lock = threading.Lock()

    async def _main(self):
        with self.lock:
            self.loop, self.task = asyncio.get_running_loop(), asyncio.current_task()
            if self.stopping.is_set():
                return True
        return await self.job()

    def run(self):
        while not self.stopping.is_set():
            wait = self.pause
            try:
                if asyncio.run(self._main()) is False:
                    if self.patience <= 0:
                        self.on_taken()
                        return
                    self.patience, wait = self.patience - 1, 1
            except asyncio.CancelledError:
                pass
            except Exception:
                self.say(traceback.format_exc())
            self.stopping.wait(wait)

    def stop(self):
        with self.lock:
            self.stopping.set()
            if self.task and not self.loop.is_closed():
                self.loop.call_soon_threadsafe(self.task.cancel)
        self.join(5)


def start():
    os.chdir(HERE)
    sys.stdout = sys.stderr = open_log()

    def say(text):
        print(time.strftime("%Y-%m-%d %H:%M:%S"), text, flush=True)

    again = []

    def taken():
        say("Phonidget is already running, so this copy closed.")
        icon.stop()

    def restart():
        again.append(True)
        icon.stop()

    icon = pystray.Icon("phonidget", Image.open(os.path.join(HERE, "phonidget.ico")), "Phonidget", pystray.Menu(
        pystray.MenuItem("Phonidget is running", None, enabled=False),
        pystray.MenuItem("Restart", restart),
        pystray.MenuItem("Open log", lambda: os.startfile(LOG)),
        pystray.MenuItem("Quit", lambda: icon.stop())))
    worker = Worker(lambda: main.run(say), say, taken, patience=15 if RESTARTED in sys.argv else 0)

    def ready(shown):
        shown.visible = True
        worker.start()

    icon.run(ready)
    worker.stop()
    say("Restarting." if again else "Closed.")
    if again:
        subprocess.Popen([sys.executable, os.path.abspath(__file__), RESTARTED], cwd=HERE)
    os._exit(0)     # helper threads may be waiting on Windows or adb; nothing is left to save


if __name__ == "__main__":
    start()
