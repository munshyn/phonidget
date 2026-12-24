# Phonidget

Turn an old Android phone into a USB panel for your Windows PC.

![The panel: clock, PC load, Discord, and the mic and webcam buttons](docs/panel.png)

- **PC load:** CPU, GPU, RAM, network and the busiest apps. Tap for the full list, like Task Manager.
- **Mute button:** mutes every microphone in Windows at once, so it works in Meet, Discord, Zoom or anything else.
- **Phone as microphone and webcam:** any app can pick them.
- **Discord:** who is in your voice channel, who is talking, and new messages.
- **Clock and date,** always on screen.

Everything travels over the USB cable. The phone needs no Wi-Fi, SIM or account.

## What you need

| | Needed for | Get it |
|---|---|---|
| Windows 10 or 11, 64-bit | everything | |
| Android 9 or newer, and a USB **data** cable | everything | |
| Python 3.10 or newer | everything | `winget install Python.Python.3.12` |
| adb (Android platform tools) | everything | `winget install Google.PlatformTools` |
| [VB-CABLE](https://vb-audio.com/Cable/) | phone as microphone | Installer on their site. Restart the PC afterwards |
| [OBS Studio](https://obsproject.com/) | phone as webcam | `winget install OBSProject.OBSStudio` |

VB-CABLE and OBS are optional: without them only that button stops working. OBS never has to be open,
because Phonidget only uses the virtual camera that comes with it.

Phonidget has been tested on one phone so far, a Sony Xperia XZ3 with Android 10, and on Windows 11.

## Set up

1. **Install the programs** from the table above. Open a new terminal afterwards so Windows finds them.
2. **Allow USB debugging on the phone.** In Settings > About phone, tap *Build number* seven times. Then turn on
   *USB debugging* in Developer options, plug the phone in, and accept the question on its screen.
3. **Put the app on the phone.** Download `Phonidget.apk` from this repository's Releases page, or
   [build it](#build-the-phone-app), then run:
   ```powershell
   adb install Phonidget.apk
   ```
4. **Start Phonidget with Windows.** In this folder, run:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install-shortcuts.ps1
   ```
   Then open **Phonidget** from the Start menu. The first run of the script downloads the Python packages, about a minute.
   To undo it, add `-Remove`.

The panel opens on the phone by itself. Android asks for permission the first time you tap **Phone mic** or **Webcam**.

To run it in a window instead, for example to see messages, use `start-phonidget.cmd`.

### Connect Discord (optional)

Run `setup-discord.cmd` and follow the steps. You register your own free application in Discord's Developer Portal,
because Discord limits this kind of access to an application's owner and its testers. It takes about 3 minutes, once.

## Use

- **Microphone:** tap **Phone mic**, then choose **CABLE Output** as the microphone in your app.
- **Webcam:** tap **Webcam**, then choose **OBS Virtual Camera**. It never turns on by itself.
- **Mute:** the big button. It unmutes only the microphones that were on before.
- **All apps:** tap the PC load. Tap **CPU** or **RAM** to sort. Go back with the phone's Back button or **‹ Apps**.
- **Tray icon:** right-click it to restart, open the log or quit.

## If something does not work

| Problem | Try |
|---|---|
| "Waiting for the PC" | Is the tray icon there? Does `adb devices` list the phone as `device`? Try another cable |
| "Install VB-CABLE on the PC" | Install it and restart the PC |
| "OBS camera is in use" | Stop *Virtual Camera* in OBS |
| Discord does not hear the phone | In Discord's Voice & Video settings, switch the input device away from CABLE Output and back |
| Your voice is muffled | The microphone is on the back of some phones, so use a stand |
| Anything else | Tray icon > *Open log* |

## Privacy

- The PC program only accepts connections from the PC itself (127.0.0.1). The phone reaches it through the USB cable.
- Sound and video are never saved, and Phonidget sends them nowhere except to the virtual microphone and camera.
- The only internet connection it makes is to Discord, to renew your sign-in if you set that up.
- Your Discord sign-in is encrypted for your Windows account in `pc/.discord`. Phonidget can read Discord, not post to it.

## For developers

```
pc/       the PC program (Python). tray.py runs it in the background, main.py in a window
phone/    the Android app (plain Java, no Gradle)
```

Run the tests, after Phonidget has been started once:

```powershell
cd pc
.venv\Scripts\python -m unittest discover -s tests
```

### Build the phone app

You need a JDK, and the Android SDK with build-tools 36.0.0 and platform 35.

```powershell
python phone\build.py
```

This makes `phone\build\Phonidget.apk`, signed with your own Android debug key (`~\.android\debug.keystore`).
Android only installs an update signed with the same key, so uninstall the app first when switching between
a downloaded build and your own. If you have no debug key yet, Android Studio makes one, or run:

```powershell
keytool -genkeypair -keystore "$HOME\.android\debug.keystore" -storepass android -keypass android -alias androiddebugkey -keyalg RSA -validity 10000 -dname "CN=Android Debug,O=Android,C=US"
```

## Credits

Phonidget uses [VB-CABLE](https://vb-audio.com/Cable/) by VB-Audio, which is donationware, and the virtual camera from
[OBS Studio](https://obsproject.com/). Neither is included here. It is not affiliated with Discord, VB-Audio or OBS.

## License

[MIT](LICENSE)
