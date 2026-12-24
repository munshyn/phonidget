"""Builds Phonidget.apk with the installed Android SDK. No Gradle and nothing to download."""
import glob
import os
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SDK = os.environ.get("ANDROID_HOME") or os.path.join(os.environ["LOCALAPPDATA"], "Android", "Sdk")
TOOLS = os.path.join(SDK, "build-tools", "36.0.0")
ANDROID = os.path.join(SDK, "platforms", "android-35", "android.jar")
KEY = os.path.join(os.path.expanduser("~"), ".android", "debug.keystore")


def run(*cmd):
    if subprocess.run(cmd, cwd=HERE).returncode:
        sys.exit("Build failed.")


os.chdir(HERE)
shutil.rmtree("build", ignore_errors=True)
os.makedirs("build/classes")
aapt = os.path.join(TOOLS, "aapt2")
run(aapt, "compile", "--dir", "res", "-o", "build/res.zip")
run(aapt, "link", "-I", ANDROID, "--manifest", "AndroidManifest.xml", "--min-sdk-version", "28",
    "--target-sdk-version", "34", "--version-code", "7", "--version-name", "0.7", "--java", "build/gen", "-o", "build/raw.apk", "build/res.zip")
run("javac", "--release", "11", "-encoding", "UTF-8", "-Xlint:-options", "-cp", ANDROID, "-d", "build/classes",
    *glob.glob("src/**/*.java", recursive=True), *glob.glob("build/gen/**/*.java", recursive=True))
run("java", "-cp", os.path.join(TOOLS, "lib", "d8.jar"), "com.android.tools.r8.D8", "--release", "--min-api", "28",
    "--lib", ANDROID, "--output", "build", *glob.glob("build/classes/**/*.class", recursive=True))
with zipfile.ZipFile("build/raw.apk", "a", zipfile.ZIP_DEFLATED) as apk:
    apk.write("build/classes.dex", "classes.dex")
run(os.path.join(TOOLS, "zipalign"), "-f", "4", "build/raw.apk", "build/aligned.apk")
run("java", "-jar", os.path.join(TOOLS, "lib", "apksigner.jar"), "sign", "--ks", KEY, "--ks-pass", "pass:android",
    "--out", "build/Phonidget.apk", "build/aligned.apk")
print("Built build/Phonidget.apk,", os.path.getsize("build/Phonidget.apk") // 1024, "KB")
