import asyncio
import os
from concurrent.futures import ThreadPoolExecutor

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")   # or numpy sets aside 160 MB for maths we never do

from discord_link import Discord
from mic import MicControl, WindowsMics
from phonemic import PhoneMic
from server import PORT, PanelServer
from stats import Stats
from usb import UsbLink
from webcam import PhoneCamera


def start_com():
    import comtypes
    comtypes.CoInitialize()


def show(text):
    print(text, flush=True)


async def run(say=show):
    """Runs until cancelled. Returns False if another copy is already running."""
    loop = asyncio.get_running_loop()
    # Audio gets its own thread: Windows audio objects must stay on the thread that made them.
    audio = ThreadPoolExecutor(1, initializer=start_com)
    load = ThreadPoolExecutor(1)
    phone = PhoneMic(log=say)
    mics, stats = MicControl(WindowsMics(), phone), await loop.run_in_executor(load, Stats)

    camera = PhoneCamera(log=say)
    discord = Discord(lambda msg: server.publish(msg), log=say)

    async def send_apps(_):
        server.send({"t": "apps", "list": stats.top.all})

    server = PanelServer(
        read_stats=lambda: loop.run_in_executor(load, stats.read),
        poll_mic=lambda: loop.run_in_executor(audio, mics.poll),
        set_mic=lambda mute: loop.run_in_executor(audio, mics.set_mute, mute),
        streams={"mic": phone.serve, "camera": camera.serve},
        actions={"clearDiscord": discord.clear, "apps": send_apps}, log=say)
    try:
        await server.start()
    except OSError:
        return False
    usb = UsbLink(PORT, say)
    usb.start()
    say("Phonidget is running.")
    try:
        await asyncio.gather(server.mic_loop(), server.stats_loop(), camera.black_loop(), discord.run())
    finally:
        usb.stopping.set()


if __name__ == "__main__":
    try:
        print("Close this window to stop Phonidget.", flush=True)
        if asyncio.run(run()) is False:
            print("Phonidget is already running. Look for its icon by the clock.")
    except KeyboardInterrupt:
        pass
