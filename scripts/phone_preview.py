"""Build a native controller on a disposable Mac simulator and replay a local clip."""
import argparse
import json
import os
import platform
import signal
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def run(*args, cwd=ROOT, env=None, stdin=None, timeout=180, check=True):
    result = subprocess.run(args, check=False, cwd=cwd, env=env, input=stdin, text=True,
                            capture_output=True, timeout=timeout)
    if check and result.returncode:
        details = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"{Path(args[0]).name} failed.\n{details[-1200:]}")
    return result.stdout.strip() if not result.returncode else ""


def free(port):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def iphone_target(runtimes):
    choices = []
    for runtime in runtimes:
        if not runtime["isAvailable"] or ".iOS-" not in runtime["identifier"]:
            continue
        version = tuple(map(int, runtime["version"].split(".")))
        if version < (17,):
            continue
        for device in runtime.get("supportedDeviceTypes", []):
            if device["name"].startswith("iPhone"):
                choices.append((version, device["name"] == "iPhone 17", device["identifier"],
                                runtime["identifier"]))
    if not choices:
        raise RuntimeError("Install an iOS 17 or later simulator runtime in Xcode settings.")
    return max(choices)[2:]


@contextmanager
def iphone(work, headless):
    sim = ("xcrun", "simctl")
    target = iphone_target(json.loads(run(*sim, "list", "-j", "runtimes"))["runtimes"])
    device = run(*sim, "create", f"HandsFree Preview {work.name[-8:]}", *target)
    try:
        print("Starting a temporary iPhone and building in Xcode…", flush=True)
        run(*sim, "bootstatus", device, "-b")
        build = work / "build"
        run("xcodebuild", "-project", "ios/HandsFreeOffice.xcodeproj", "-scheme", "HandsFreeOffice",
            "-destination", f"platform=iOS Simulator,id={device}", "-derivedDataPath", build,
            "CODE_SIGNING_ALLOWED=NO", "-quiet", "build", timeout=600)
        run(*sim, "install", device, build / "Build/Products/Debug-iphonesimulator/HandsFreeOffice.app")
        if not headless:
            run("open", "-a", "Simulator", "--args", "-CurrentDeviceUDID", device)
        run(*sim, "launch", device, "com.praniil.HandsFreeOffice")
        yield "127.0.0.1"
    finally:
        run(*sim, "shutdown", device, check=False)
        run(*sim, "delete", device)


def system_image(sdk):
    abi = "arm64-v8a" if platform.machine() == "arm64" else "x86_64"
    for api in ("37.0", "35"):
        if (sdk / "system-images" / f"android-{api}" / "default" / abi / "system.img").is_file():
            return f"system-images;android-{api};default;{abi}"
    raise RuntimeError(f"Install system-images;android-37.0;default;{abi} in the Android SDK.")


@contextmanager
def android(work, headless):
    home = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    sdk = Path(home).expanduser() if home else Path.home() / "Library/Android/sdk"
    avds = work / "avds"
    avds.mkdir()
    env = dict(os.environ, ANDROID_HOME=str(sdk), ANDROID_SDK_ROOT=str(sdk),
               ANDROID_AVD_HOME=str(avds), JAVA_HOME=run("/usr/libexec/java_home", "-v", "17"))
    manager = sdk / "cmdline-tools/latest/bin/avdmanager"
    adb = sdk / "platform-tools/adb"
    emulator = sdk / "emulator/emulator"
    if not all(p.is_file() for p in (manager, adb, emulator)):
        raise RuntimeError("Install the Android SDK, latest command-line tools, platform tools and emulator.")
    image = system_image(sdk)
    print("Building the Android debug app…", flush=True)
    run("./gradlew", "--quiet", ":app:assembleDebug", cwd=ROOT / "android", env=env, timeout=900)
    name = "HandsFree_" + work.name[-8:]
    run(manager, "create", "avd", "--name", name, "--package", image,
        "--device", "pixel_7", stdin="no\n", env=env)
    run(adb, "start-server", env=env)
    port = next((n for n in range(5582, 5682, 2) if free(n) and free(n + 1)), None)
    if not port:
        raise RuntimeError("No free port for a temporary Android emulator.")
    serial = (adb, "-s", f"emulator-{port}")
    cmd = [emulator, "-avd", name, "-no-snapshot", "-gpu", "swiftshader", "-camera-back", "none",
           "-camera-front", "none", "-no-audio", "-no-boot-anim", "-port", str(port), "-no-metrics"]
    if headless:
        cmd.append("-no-window")
    print("Starting a temporary Android phone…", flush=True)
    log = work / "emulator.log"
    with log.open("w") as output:
        phone = subprocess.Popen(cmd, env=env, stdout=output, stderr=subprocess.STDOUT,
                                 start_new_session=True)
    try:
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            if phone.poll() is not None:
                raise RuntimeError("Emulator failed to start.\n" + log.read_text(errors="replace")[-800:])
            if run(*serial, "shell", "getprop", "sys.boot_completed", check=False, env=env, timeout=15) == "1":
                break
            time.sleep(1)
        else:
            raise RuntimeError("Timed out starting the Android emulator.")
        if name not in run(*serial, "emu", "avd", "name", env=env).splitlines():
            raise RuntimeError("The emulator identity changed. Stopping before installation.")
        run(*serial, "install", "-r", ROOT / "android/app/build/outputs/apk/debug/app-debug.apk", env=env)
        run(*serial, "shell", "am", "start", "-W", "-n", "dev.handsfree.controller/.MainActivity", env=env)
        yield "10.0.2.2"
    finally:
        if phone.poll() is None:
            phone.terminate()
            try:
                phone.wait(timeout=15)
            except subprocess.TimeoutExpired:
                phone.kill()
                phone.wait()


def preview_command(clip, headless):
    command = [sys.executable, "server/server.py", "--mock-camera", ROOT / f"desktop/{clip}.mp4"]
    if clip == "guard":
        command.append("--require-fist")
    if not headless:
        command.append("--open-panel")
    return command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phone", nargs="?", choices=("iphone", "android"))
    parser.add_argument("--clip", choices=("swipes", "guard", "demo"), default="swipes")
    parser.add_argument("--headless", action="store_true", help="leave the browser and simulator windows closed")
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("Use this launcher on a Mac. See docs/COMPATIBILITY.md for manual setup.")
    if not free(8765) or not free(8766):
        parser.error("Stop the existing server on port 8765 or 8766 before starting a phone.")
    if not args.phone:
        choice = input("Choose a phone for Preview (1 Android, 2 iPhone) > ").strip().lower()
        args.phone = {"1": "android", "2": "iphone"}.get(choice, choice)
        if args.phone not in ("android", "iphone"):
            parser.error("Choose 1 for Android or 2 for iPhone.")
    start = android if args.phone == "android" else iphone
    with TemporaryDirectory(prefix="handsfree-phone-") as directory, start(Path(directory), args.headless) as address:
        print(f"\nUse {address} on the phone. Open Phone in the studio and enter its code.")
        print("Compare all four Computer ID groups before confirming. Enable Video replay.")
        print("Press Ctrl+C here to stop Preview and remove the temporary phone.", flush=True)
        subprocess.run(preview_command(args.clip, args.headless), cwd=ROOT, check=True)


def interrupt(*_):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGHUP, interrupt)
    signal.signal(signal.SIGTERM, interrupt)
    try:
        main()
    except KeyboardInterrupt:
        print("\nPreview closed.")
    except (RuntimeError, OSError, EOFError, subprocess.SubprocessError) as exc:
        sys.exit(f"Preview could not run. {exc}\nSee docs/COMPATIBILITY.md for prerequisites.")
