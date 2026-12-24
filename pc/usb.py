"""Give the phone a path to this PC over the USB cable, and open the panel when it is plugged in."""
import os
import shutil
import subprocess
import threading

PACKAGE = "com.phonidget"


def find_adb():
    sdk = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk", "platform-tools", "adb.exe")
    return sdk if os.path.exists(sdk) else shutil.which("adb")


class UsbLink(threading.Thread):
    def __init__(self, port, log=print):
        super().__init__(daemon=True)
        self.port, self.log, self.adb = port, log, find_adb()
        self.ready = set()
        self.stopping = threading.Event()

    def _run(self, *args):
        try:
            r = subprocess.run([self.adb, *args], capture_output=True, text=True, timeout=15,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return r.returncode == 0, r.stdout
        except (subprocess.TimeoutExpired, OSError):
            return False, ""

    def run(self):
        if not self.adb:
            self.log("adb was not found, so the phone cannot connect over USB.")
            return
        while True:
            self.check()
            if self.stopping.wait(4):
                return

    def check(self):
        _, out = self._run("devices")
        here = {line.split("\t")[0] for line in out.splitlines()[1:] if line.endswith("\tdevice")}
        self.ready &= here
        for serial in here - self.ready:
            if PACKAGE not in self._run("-s", serial, "shell", "pm", "path", PACKAGE)[1]:
                continue
            port = f"tcp:{self.port}"
            if self._run("-s", serial, "reverse", port, port)[0]:
                # Only when the phone is plugged in, so closing the panel on purpose stays closed.
                self._run("-s", serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP")
                self._run("-s", serial, "shell", "am", "start", "-n", f"{PACKAGE}/.MainActivity")
                self.ready.add(serial)
                self.log("Phone connected over USB.")
