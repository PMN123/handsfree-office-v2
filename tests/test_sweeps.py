"""Open-palm recovery tests. No webcam, keyboard or MediaPipe model required."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "tests")]
from gesture_fixtures import hand
from optical_flow import FlowSample, MotionTracker
from recognizer import GestureRecognizer


def run(detector, samples, *, aspect=1.):
    actions = []
    for time, points, flow in samples:
        actions.extend(detector.update(points, time, aspect_ratio=aspect, motion=flow))
    return actions


def crossing(sign=1, *, seen=(1, 3, 6, 9), start=0., aspect=1.):
    """A moving region with intermittent tracking and no stationary start."""
    for i in range(10):
        x = .5 + sign * (i - 4.5) * .044
        points = hand("open", x=x, aspect_ratio=aspect) if i in seen else None
        flow = FlowSample(x, .44 / aspect, sign * .044, 0., .044, 0.) if i else None
        yield start + i / 20, points, flow


@pytest.mark.parametrize("sign,action", [(1, "history_forward"), (-1, "history_back")])
@pytest.mark.parametrize("aspect", [1., 16 / 9, 3 / 4])
def test_flow_confirms_interrupted_palm_with_a_visible_finish(sign, action, aspect):
    detector = GestureRecognizer()
    assert run(detector, crossing(sign, aspect=aspect), aspect=aspect) == [action]
    # A hand returning immediately must not undo the navigation.
    assert run(detector, crossing(-sign, start=.5, aspect=aspect), aspect=aspect) == []


@pytest.mark.parametrize("seen", [(), (1, 3, 9), (1, 3, 6, 7)])
def test_pixels_alone_or_too_few_confirmations_cannot_navigate(seen):
    assert run(GestureRecognizer(), crossing(seen=seen)) == []


@pytest.mark.parametrize("change", [
    {"dx": -.044}, {"dy": .05}, {"speed": .12}, {"x": .9}, {"background_dx": .03},
    {"dx": float("nan")}, {"dy": float("inf")},
])
def test_disagreement_pan_or_invalid_flow_cannot_bridge_a_gap(change):
    samples = ((t, points, v._replace(**change) if v else None) for t, points, v in crossing())
    assert run(GestureRecognizer(), samples) == []


def test_reject_stalls_resets_and_unrelated_poses():
    for replacement in ("delay", "backward", "reset", "fist", "no_pixels"):
        detector = GestureRecognizer()
        samples = list(crossing())
        assert run(detector, samples[:5]) == []
        if replacement == "reset":
            assert detector.reset() == []
        elif replacement in ("fist", "no_pixels"):
            t, _, v = samples[5]
            samples[5] = (t, hand("fist"), v) if replacement == "fist" else (t, None, None)
        else:
            shift = .5 if replacement == "delay" else -.15
            samples[5:] = [(t + shift, p, v) for t, p, v in samples[5:]]
        assert run(detector, samples[5:]) == [], replacement


def test_flow_obeys_disabled_history_locked_and_modal_states():
    for options in ({"enabled": {"tabs", "switch"}}, {"require_fist": True}):
        assert run(GestureRecognizer(**options), crossing()) == []
    detector = GestureRecognizer()
    assert run(detector, ((i / 20, hand("open"), None) for i in range(42))) == ["app_switcher_start"]
    assert run(detector, crossing(start=2.1, seen=range(10))) == ["app_switcher_next"]
    assert detector.switching
    assert detector.update(None, 2.61) == ["app_switcher_cancel"]


def test_fist_unlock_is_lost_during_occlusion():
    detector = GestureRecognizer(require_fist=True)
    assert run(detector, ((i / 20, hand("fist"), None) for i in range(16))) == []
    assert detector.guard == "ready"
    assert run(detector, crossing(start=.8)) == []
    assert detector.guard == "locked"


@pytest.mark.parametrize("clipped", [True, False])
@pytest.mark.parametrize("sign,action", [(-1, "history_back"), (1, "history_forward")])
def test_continuous_knuckles_recover_compact_sweep_without_flow(clipped, sign, action):
    # 26% travel, too short for the original 30% broad-sweep path. The
    # upper fingertips can leave the image while the knuckles stay visible.
    y = .20 if clipped else .5
    samples = [(i / 20, hand("open", x=.5 + sign * (.0325 * i - .05), y=y), None)
               for i in range(9)]
    assert run(GestureRecognizer(), samples) == [action]
    samples[4] = (.2, None, None)
    assert run(GestureRecognizer(), samples) == []


@pytest.mark.parametrize("angle", [125, 180, 235])
def test_downward_typing_motion_cannot_trigger_history_or_a_parked_hold(angle):
    samples = [(i / 30, hand("open", x=.35 + min(1., max(0., (i - 12) / 9)) * .20, angle=angle), None)
               for i in range(110)]
    assert run(GestureRecognizer(), samples) == []


def test_coarse_flow_summary_separates_foreground_motion_and_pan():
    np = pytest.importorskip("numpy")
    grid = np.zeros((24, 32, 2), np.float32)
    grid[:, :, 0] = .001
    grid[4:8, 20:28] = (.03, -.04)
    assert MotionTracker.summarize(grid, .75) == pytest.approx((.75, .1875, .03, -.04, .05, .001))


def test_backend_failure_is_isolated_to_supplemental_motion():
    def unsupported(preset):
        raise RuntimeError("no DIS")
    cv = SimpleNamespace(DISOpticalFlow_create=unsupported, DISOPTICAL_FLOW_PRESET_ULTRAFAST=0, error=RuntimeError)
    tracker = MotionTracker()
    tracker.update(cv, None, False)
    assert tracker.sample is None


def test_mirrored_translation_and_resolution_change():
    cv = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    rng = np.random.default_rng(12)
    # A static textured background disambiguates object motion from a pan.
    background = rng.integers(0, 120, (144, 192, 3), dtype=np.uint8)
    patch = rng.integers(0, 256, (60, 60, 3), dtype=np.uint8)
    image, moved = background.copy(), background.copy()
    image[42:102, 60:120] = moved[42:102, 66:126] = patch
    for mirror in (True, False):
        tracker = MotionTracker()
        tracker.update(cv, image, mirror)
        assert tracker.sample is None
        tracker.update(cv, moved, mirror)
        assert tracker.sample.dx == pytest.approx((-6 if mirror else 6) / 192, abs=.008)
        assert abs(tracker.sample.background_dx) < .01
        tracker.update(cv, image[:120], mirror)
        assert tracker.sample is None
