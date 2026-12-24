"""Mute every microphone in Windows at once, so it works in any app."""

CABLE = "CABLE Output"      # where apps hear the phone's microphone


class MicControl:
    """Decides what to mute. `backend` does the Windows calls, so this part can be tested."""

    def __init__(self, backend, phone=None):
        self.backend = backend
        self.phone = phone      # its sound is silenced too: Discord can hear VB-CABLE through a Windows mute
        self.muting = False     # we muted, and nobody has unmuted since
        self.known = set()      # mics already handled while muting
        self.restore = set()    # mics that were live before we muted

    def set_mute(self, mute):
        if mute and self.phone:
            self.phone.muted = True     # first, so it is silent even if Windows then fails
        mics = self.backend.list()
        if mute:
            live = {m["id"] for m in mics if not m["muted"]}
            self.restore = (self.restore | live) if self.muting else live
            for mic_id in live:
                self.backend.set_mute(mic_id, True)
            self.known = {m["id"] for m in mics}
            self.muting = True
        else:
            present = {m["id"] for m in mics}
            # Only reopen mics that were live before, unless we have no record.
            for mic_id in (self.restore & present) or present:
                self.backend.set_mute(mic_id, False)
            self._forget()
        return self.poll()

    def poll(self):
        """Read the true state from Windows, and mute mics plugged in while muted."""
        mics = self.backend.list()
        if self.muting:
            if any(m["id"] in self.known and not m["muted"] for m in mics):
                self._forget()  # someone unmuted in Windows: respect it
            else:
                for m in mics:
                    if m["id"] not in self.known:
                        self.known.add(m["id"])
                        if not m["muted"]:
                            self.backend.set_mute(m["id"], True)
                            self.restore.add(m["id"])
                            m["muted"] = True
        if self.phone:
            self.phone.muted = any(m["muted"] for m in mics if m["name"].startswith(CABLE))
        if not mics:
            state = "none"
        elif all(m["muted"] for m in mics):
            state = "muted"
        else:
            state = "live"
        # While live, name only the mics that can really be heard.
        heard = [m["name"] for m in mics if state != "live" or not m["muted"]]
        return {"t": "mic", "state": state,
                "names": ["Phone" if n.startswith(CABLE) else n for n in heard]}

    def _forget(self):
        self.muting = False
        self.known = set()
        self.restore = set()


class WindowsMics:
    """Active recording devices, through Windows Core Audio. Use from one COM thread only."""

    CAPTURE, ACTIVE = 1, 1

    def __init__(self):
        self.seen = {}      # id -> (name, volume control); looking these up is slow, so do it once

    def _devices(self):
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        found = AudioUtilities.GetDeviceEnumerator().EnumAudioEndpoints(self.CAPTURE, self.ACTIVE)
        now = {}
        for i in range(found.GetCount()):
            device = found.Item(i)
            mic_id = device.GetId()
            now[mic_id] = self.seen.get(mic_id) or (
                AudioUtilities.CreateDevice(device).FriendlyName or "Microphone",
                device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume))
        self.seen = now     # unplugged mics are dropped, so replugging looks them up again
        return now

    def list(self):
        try:
            return [{"id": i, "name": name, "muted": bool(volume.GetMute())}
                    for i, (name, volume) in self._devices().items()]
        except OSError:
            self.seen = {}  # a stored control went stale; the next check starts fresh
            raise

    def set_mute(self, mic_id, mute):
        found = self._devices().get(mic_id)
        if found:
            found[1].SetMute(int(mute), None)
