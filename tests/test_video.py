"""Offline video, threaded camera and benchmark regression checks."""
import json
import os
import sys
from hashlib import sha256
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "scripts"), str(ROOT / "tests")]
from gesture_fixtures import hand
from playback import MockCamera
from replay_gestures import evaluate, realtime
from score_swipes import evaluate as score_all
from score_swipes import score
from session import Controller

DEMO = ROOT / "desktop/demo.mp4"
META = ROOT / "desktop/replay-data.js"
SWIPES = ROOT / "desktop/swipes.mp4"
SWIPE_META = ROOT / "desktop/swipe-data.js"
GUARD = ROOT / "desktop/guard.mp4"
GUARD_META = ROOT / "desktop/guard-data.js"


def recording(metadata=META):
    return json.loads(metadata.read_text().split(" = ", 1)[1].strip().removesuffix(";"))


def test_offline_replay_matches_the_bundled_media():
    data = recording()
    assert data["sha256"] == sha256(DEMO.read_bytes()).hexdigest()
    assert len(data["frames"]) == 294
    assert data["fps"] == 30
    assert [event for _, event in data["events"]] == ["scroll_up"] * 3 + ["click"] + ["scroll_down"] * 5
    for i, name in data["events"]:
        pose, joints = data["frames"][i]
        assert pose == {"click": "pinch", "scroll_down": "pinky", "scroll_up": "index"}[name]
        assert len(joints) == 21


def test_swipe_recording_matches_the_bundled_media():
    data = recording(SWIPE_META)
    assert data["sha256"] == sha256(SWIPES.read_bytes()).hexdigest()
    assert len(data["frames"]) == 300
    assert data["fps"] == 30
    assert [a for f, a in data["events"]] == ["history_back", "history_forward", "prev_tab", "next_tab"]
    for chapter, (frame, _) in enumerate(data["events"]):
        assert frame // 75 == chapter
        assert len(data["frames"][frame][1]) == 21


def test_fist_recording_has_one_deliberate_action():
    data = recording(GUARD_META)
    assert data["sha256"] == sha256(GUARD.read_bytes()).hexdigest()
    assert len(data["frames"]) == 180 and data["fps"] == 30
    assert data["events"] == [[98, "click"]]
    assert data["frames"][56][0] == "fist"
    assert data["frames"][98][0] == "pinch"
    assert data["frames"][161][0] == "index"


def test_replay_label_and_non_live_guard():
    with pytest.raises(ValueError, match="preview"):
        Controller(actions=type("Live", (), {"live": True})(), mock_camera=DEMO)
    controller = Controller(mock_camera=DEMO)
    ack = controller.pair(object(), {"type": "hello", "code": controller.code})
    assert ack["mock_camera"] and ack["preview"] and "path" not in ack


def test_mock_camera_uses_media_clock_and_not_the_system_webcam():
    def samples(*args, **kwargs):
        for i in range(24):
            yield i / 30, hand("pinch"), 1.

    events, reasons, frames = [], [], []
    finished = Event()

    def complete(reason):
        reasons.append(reason)
        finished.set()

    camera = MockCamera(on_error=complete, filename="synthetic.mp4",
                        on_action=lambda name: events.append((camera.position, name)),
                        on_frame=lambda *args: frames.append(args))
    with patch("playback.frames", samples), patch("gestures._load_backend") as physical:
        try:
            assert camera.start()
            assert finished.wait(2)
        finally:
            camera.stop()
        physical.assert_not_called()
        assert len(frames) == 24
        assert len(events) == 1 and events[0][1] == "click"
        assert .25 <= events[0][0] < .32
        assert reasons == ["playback_finished"]


def test_stalled_recording_stops_instead_of_reporting_success(caplog):
    done, release = Event(), Event()
    reasons, actions = [], []

    def stalled(*args, **kwargs):
        yield 0, hand("pinch"), 1.
        release.wait(3)

    def complete(reason):
        reasons.append(reason)
        done.set()

    camera = MockCamera(actions.append, filename="stalled.mp4", on_error=complete)
    camera.STALL_TIMEOUT = .15
    with patch("playback.frames", stalled), patch("gestures._load_backend") as physical:
        try:
            assert camera.start()
            assert done.wait(2)
        finally:
            release.set()
            camera.stop()
        physical.assert_not_called()
    assert reasons == ["camera_unavailable"]
    assert "without a fresh frame" in caplog.text
    assert not actions


def test_single_frame_ends_cleanly():
    complete = Event()
    camera = MockCamera(lambda name: pytest.fail(name), filename="frame.gif",
                        on_error=lambda reason: complete.set())
    with patch("playback.frames", return_value=[(0, None, 1)]):
        try:
            assert camera.start()
            assert complete.wait(1)
        finally:
            camera.stop()


def test_invalid_local_clip_does_not_fall_back_to_webcam(tmp_path):
    pytest.importorskip("cv2")
    with patch("cv2.VideoCapture") as camera:
        with pytest.raises(FileNotFoundError):
            evaluate(tmp_path / "absent.mp4")
        with pytest.raises(ValueError):
            evaluate(ROOT / "README.md")
    camera.assert_not_called()


LABEL = {"file": "clip.mp4", "fps": "30", "frames": "120", "class_id": "5",
         "start_frame": "30", "end_frame": "60", "split": "dev"}
SAMPLE = {"name": "clip.mp4", "mirrored": True, "point_scroll": False, "frames": 120}


@pytest.mark.parametrize(("actions", "verdict"), [
    ([], "miss"), ([(1., "prev_tab")], "pass"), ([(2.2, "prev_tab")], "pass"),
    ([(2.25, "prev_tab")], "timing"), ([(.8, "prev_tab")], "timing"),
    ([(1.5, "next_tab")], "wrong"), ([(1.5, "prev_tab"), (3., "next_tab")], "multiple"),
])
def test_one_correct_command_in_the_annotated_window(actions, verdict):
    result = score(dict(SAMPLE, events=actions), LABEL)
    assert result["verdict"] == verdict


def test_incomplete_or_duplicate_evaluation_fails_closed():
    clip = dict(SAMPLE, events=[(1., "prev_tab")])
    with pytest.raises(ValueError):
        list(score_all([LABEL, LABEL], [clip], "dev"))
    for samples in ([], [clip, clip], [dict(clip, mirrored=False)], [dict(clip, frames=119)],
                    [dict(clip, enabled=["tabs"])], [dict(clip, require_fist=True)], [dict(clip, frames=0, realtime=True)]):
        with pytest.raises(ValueError):
            list(score_all([LABEL], samples, "dev"))


@pytest.mark.skipif(os.environ.get("HANDSFREE_VIDEO_TESTS") != "1",
                    reason="opt in after full setup to run CPU hand tracking on the test video")
@pytest.mark.parametrize(("clip", "metadata"), [(DEMO, META), (SWIPES, SWIPE_META), (GUARD, GUARD_META)])
def test_full_model_and_recording(clip, metadata):
    run = evaluate(clip, require_fist=clip == GUARD)
    live = realtime(clip, require_fist=clip == GUARD)
    if clip == GUARD:
        assert run["guard"]["ready"] and live["guard"]["ready"]
    data = recording(metadata)
    expected = [name for _, name in data["events"]]
    assert run["frames"] == len(data["frames"])
    assert [name for _, name in run["events"]] == expected
    assert 0 < live["frames"] <= run["frames"]
    assert [name for _, name in live["events"]] == expected
