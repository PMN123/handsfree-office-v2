"""Keep the Mac demo isolated from live input and the user's physical devices."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import phone_preview as preview


def test_choose_available_iphone_runtime():
    def runtime(version, available, *devices):
        return {"identifier": "test.iOS-" + version, "version": version, "isAvailable": available,
                "supportedDeviceTypes": [{"name": name, "identifier": name} for name in devices]}

    unsupported = [runtime("16.3", True, "iPhone 13"), runtime("27", False, "iPhone 18"),
                   runtime("26.5", True, "iPad Air")]
    with pytest.raises(RuntimeError, match="iOS 17"):
        preview.iphone_target(unsupported)
    options = unsupported + [runtime("26.4", True, "iPhone 17"), runtime("26.5", True, "iPhone 16")]
    assert preview.iphone_target(options) == ("iPhone 16", "test.iOS-26.5")


def test_android_image_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(preview.platform, "machine", lambda: "arm64")
    with pytest.raises(RuntimeError, match="arm64-v8a"):
        preview.system_image(tmp_path)
    for version in ("35", "37.0"):
        image = tmp_path / "system-images" / f"android-{version}" / "default/arm64-v8a/system.img"
        image.parent.mkdir(parents=True)
        image.touch()
        assert preview.system_image(tmp_path) == f"system-images;android-{version};default;arm64-v8a"


@pytest.mark.parametrize("clip", ["swipes", "demo", "guard"])
def test_launcher_always_uses_local_preview_and_a_recording(clip):
    command = preview.preview_command(clip, True)
    assert command[1:3] == ["server/server.py", "--mock-camera"]
    assert command[3] == ROOT / "desktop" / (clip + ".mp4")
    assert command[3].is_file()
    assert command[4:] == (["--require-fist"] if clip == "guard" else [])
    assert preview.preview_command(clip, False) == [*command, "--open-panel"]
