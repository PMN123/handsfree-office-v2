"""Create an isolated desktop install. No OS permissions or background services."""
import argparse
import subprocess
import sys
import urllib.request
import venv
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".handsfree"
MODEL = ROOT / "server/models/hand_landmarker.task"
URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
DIGEST = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"


def install_model():
    if MODEL.exists() and sha256(MODEL.read_bytes()).hexdigest() == DIGEST:
        return
    print("Downloading the MediaPipe hand model (about 8 MB).", flush=True)
    MODEL.parent.mkdir(exist_ok=True)
    with urllib.request.urlopen(URL, timeout=60) as request:
        data = request.read(9_000_000)
    if sha256(data).hexdigest() != DIGEST:
        raise SystemExit("Unexpected hand model checksum. No model was installed.")
    with NamedTemporaryFile(dir=MODEL.parent, delete=False) as tmp:
        tmp.write(data)
    Path(tmp.name).replace(MODEL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", action="store_true", help="skip the optional camera stack")
    parser.add_argument("--test", action="store_true", help="include pytest")
    args = parser.parse_args()
    if sys.version_info < (3, 11):  # noqa: UP036 - bootstrap may run with an older system Python
        raise SystemExit("Use Python 3.11 or later. Python 3.11 is the tested version.")
    exe = ENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if not exe.exists():
        venv.create(ENV, with_pip=True)
    command = [str(exe), "-m", "pip", "install", "--disable-pip-version-check"]
    requirements = "requirements-core.txt" if args.core else "requirements.txt"
    command += ["-r", str(ROOT / "server" / requirements)]
    if args.test:
        command += ["pytest>=8,<10"]
    subprocess.run(command, check=True)
    if not args.core:
        install_model()
        # Populate native library caches once. This never opens a webcam.
        print("Preparing the hand tracker. A first run can take a few minutes.", flush=True)
        subprocess.run(
            [str(exe), "-c", "from gestures import HandTracker; HandTracker().close()"],
            cwd=ROOT / "server", check=True,
        )
    print(f'\nStart local preview with\n  "{exe}" "{ROOT / "server/server.py"}"')
    print("For a phone on trusted private Wi-Fi add --lan. Add --live for desktop control.")


if __name__ == "__main__":
    main()
