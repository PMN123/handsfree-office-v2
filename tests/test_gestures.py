"""Headless gesture replay and camera lifecycle tests. No webcam or OS input."""
import queue
import random
import sys
import threading
import unittest
from math import sin
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "tests"))

import gestures
from gesture_fixtures import hand
from recognizer import GESTURE_OPTIONS, GestureRecognizer


class Replay:
    """Drive the production recognizer at a controlled frame rate."""

    def __init__(self, fps=30, size=.16, aspect=1, point_scroll=False,
                 enabled=GESTURE_OPTIONS, require_fist=False, **geometry):
        self.fps, self.size, self.aspect = fps, size, aspect
        self.geometry = geometry
        self.x = self.y = .5
        self.frame = 0
        self.actions = []
        self.recognizer = GestureRecognizer(point_scroll=point_scroll, enabled=enabled, require_fist=require_fist)

    def play(self, pose, seconds, dx=0, dy=0, **options):
        # dx/dy are in palm lengths, like the recognition thresholds.
        count = max(1, round(seconds * self.fps))
        for _ in range(count):
            self.x += dx * self.size / (self.aspect * count)
            self.y += dy * self.size / count
            points = hand(pose, self.x, self.y, self.size, aspect_ratio=self.aspect,
                          **self.geometry, **options)
            self.actions += self.recognizer.update(points, self.frame / self.fps,
                                                   aspect_ratio=self.aspect)
            self.frame += 1


class RecognitionTests(unittest.TestCase):
    def test_tracking_only_keeps_poses_and_blocks_every_action(self):
        for pose in ("pinch", "pinky", "index", "tabs", "open", "zoom"):
            t = Replay(enabled=[])
            t.play(pose, .5)
            self.assertEqual(t.recognizer.pose, pose)
            t.play(pose, .12, dx=2.2 if pose != "zoom" else 0, dy=1 if pose == "zoom" else 0)
            t.play(pose, 2.5)
            self.assertEqual(t.actions + t.recognizer.reset(), [])
        with self.assertRaises(ValueError):
            GestureRecognizer(enabled=["unknown"])

    def test_open_palm_can_navigate_without_holding_a_modifier(self):
        t = Replay(enabled=["open"])
        t.play("open", 2.5)
        self.assertEqual(t.actions, [])
        t.play("open", .25, dx=-1)
        t.play("tabs", .8)
        t.play("tabs", .12, dx=2.5)
        self.assertEqual(t.actions, ["history_back"])

    def test_point_scroll_respects_each_direction(self):
        for movement, action in ((.5, "scroll_down"), (-.5, "scroll_up")):
            for selection in ("index", "pinky"):
                t = Replay(point_scroll=True, enabled=[selection])
                t.play("index", .4)
                t.play("index", .2, dy=movement)
                t.play("index", .5)
                expected = ("index" if movement < 0 else "pinky") == selection
                self.assertEqual(set(t.actions), {action} if expected else set())

    def test_pose_rotation_handedness_and_scale(self):
        for pose in ("neutral", "index", "pinky", "tabs", "zoom", "open", "pinch", "fist"):
            for angle, size in ((0, .06), (45, .23), (135, .1), (180, .2)):
                for mirror in (True, False):
                    with self.subTest(pose=pose, angle=angle, mirror=mirror):
                        trace = Replay(angle=angle, size=size, mirror=mirror, aspect=16/9)
                        trace.play(pose, .1)
                        self.assertEqual(trace.recognizer.pose, pose)
                        self.assertEqual(trace.actions, [])

    def test_swipes_across_frame_rates_and_camera_distances(self):
        for fps in (12, 15, 24, 30, 60):
            for size in (.08, .18):
                for pose, axis, negative, positive in (
                    ("open", "dx", "history_back", "history_forward"),
                    ("tabs", "dx", "prev_tab", "next_tab"),
                    ("zoom", "dy", "zoom_in", "zoom_out"),
                ):
                    for sign, expected in ((-1, negative), (1, positive)):
                        with self.subTest(fps=fps, size=size, expected=expected):
                            trace = Replay(fps, size, aspect=16/9, mirror=True, angle=25)
                            trace.play(pose, .3)
                            trace.play(pose, .25, **{axis: sign})
                            trace.play(pose, .1)
                            self.assertEqual(trace.actions, [expected])

    def test_no_swipe_on_jitter_drift_diagonal_jump_or_pose_transition(self):
        t = Replay()
        for _ in range(15):
            t.play("tabs", .04, dx=.10)
            t.play("tabs", .04, dx=-.10)
        t.play("tabs", 1, dx=-.85)
        t.play("tabs", .3, dx=.85, dy=.85)
        t.play("tabs", .4)
        t.play("tabs", .03, dx=1)  # a single noisy frame
        t.play("tabs", .03, dx=-1)
        t.play("tabs", .3)
        t.play("open", .08, dx=-1)
        t.play("open", .3)
        self.assertEqual(t.actions, [])

    def test_showing_a_palm_in_motion_or_waving_in_background_is_not_navigation(self):
        entering = Replay(size=.16)
        entering.play("open", .31, dx=-1.0)
        entering.play("open", .10)
        entering.play("open", .25, dx=1.0, dy=-.35)
        entering.play("open", .4)
        self.assertEqual(entering.actions, [])

        distant = Replay(size=.05)
        distant.play("open", .4)
        distant.play("open", .3, dx=-1)
        self.assertEqual(distant.actions, [])
        self.assertEqual(distant.recognizer.pose, "open")

    def test_return_stroke_and_continuous_motion_need_a_pause(self):
        t = Replay()
        t.play("tabs", .3)
        t.play("tabs", .55, dx=2)
        t.play("tabs", .4, dx=-2)
        self.assertEqual(t.actions, ["next_tab"])
        t.play("tabs", .35)
        t.play("tabs", .24, dx=-1)
        self.assertEqual(t.actions, ["next_tab", "prev_tab"])

    def test_two_finger_pivot_in_both_directions(self):
        # Rotate through the wrist with less than the .65-palm travel needed
        # for translation. Keep y bounded so this is a horizontal gesture.
        for fps in (15, 24, 30, 60):
            for sign in (1, -1):
                detector = GestureRecognizer()
                actions = []
                for frame in range(fps):
                    time = frame / fps
                    progress = min(1, max(0, (time - .3) / .12))
                    points = hand("tabs", x=.5 + sign * .16 * .5 * (progress-.5),
                                  angle=sign * (progress-.5) * 100, aspect_ratio=1.6)
                    actions += detector.update(points, time, aspect_ratio=1.6)
                self.assertEqual(actions, ["next_tab" if sign > 0 else "prev_tab"])

    def test_projected_wind_up_does_not_reverse_a_wrist_flick(self):
        # A compact two-finger pose moves sideways before a larger
        # opposite swing. Project the fingertips toward the camera.
        for fps in (24, 30, 60):
            for sign in (1, -1):
                recognizer = GestureRecognizer()
                actions = []
                for i in range(fps):
                    t = i / fps
                    prep = min(1, max(0, (t - .3) / .2))
                    swing = min(1, max(0, (t - .72) / .14))
                    points = list(hand("tabs", x=.5 + sign * (prep * .08 - swing * .25),
                                       angle=13 - prep * 48 + swing * 90, mirror=sign == 1,
                                       aspect_ratio=1.77))
                    for knuckle in (5, 9):
                        x, y = points[knuckle]
                        for j in range(knuckle + 1, knuckle + 4):
                            px, py = points[j]
                            points[j] = x + .6 * (px - x), y + .6 * (py - y)
                    actions += recognizer.update(points, t, aspect_ratio=1.77)
                    if not swing:
                        self.assertEqual(actions, [])
                self.assertEqual(actions, ["prev_tab" if sign == 1 else "next_tab"])

    def test_incomplete_history_swipe_then_loss_ignores_return(self):
        t = Replay()
        t.play("open", .4)
        t.play("open", .2, dx=-.55)
        t.play("none", .07)
        t.play("open", .2)
        t.play("open", .2, dx=1)
        self.assertEqual(t.actions, [])
        t.play("open", .6)
        t.play("open", .2, dx=1)
        self.assertEqual(t.actions, ["history_forward"])

    def test_no_flick_for_hand_arrival_or_moving_fist(self):
        for pose in ("tabs", "fist", "index"):
            t = Replay(aspect=16/9)
            if pose != "tabs":
                t.play(pose, .5)
                t.actions.clear()  # ignore expected scrolling during the index hold
            t.play(pose, .16, dx=2.3)
            t.play("tabs", .4)
            self.assertEqual(t.actions, [])

    def test_tab_flick_cannot_span_a_lost_hand_or_move_only_the_tips(self):
        t = Replay(aspect=16/9)
        t.play("tabs", .3)
        t.play("tabs", .065, dx=.54)
        t.play("none", .04)
        t.play("tabs", .065, dx=1.6)
        t.play("tabs", .3)
        self.assertEqual(t.actions, [])
        # A rotation about a fixed palm must not click or switch tabs.
        for i in range(45):
            angle = -60 + 120 * min(1, max(0, (i-10)/4))
            actions = t.recognizer.update(hand("tabs", angle=angle), (t.frame+i)/30)
            self.assertFalse(actions)

    def test_brief_tracking_loss_does_not_rearm_a_return_stroke(self):
        t = Replay()
        t.play("open", .3)
        t.play("open", .2, dx=1)
        t.play("none", .06)
        t.play("open", .22)
        t.play("open", .2, dx=-1)
        self.assertEqual(t.actions, ["history_forward"])

    def test_return_pose_needs_fresh_hold_after_cooldown(self):
        for pose, action in [("index", "scroll_up"), ("pinch", "click")]:
            t = Replay()
            t.play("tabs", .3)
            t.play("tabs", .2, dx=1)
            t.play(pose, .98)
            self.assertEqual(t.actions, ["next_tab"])
            t.play(pose, .28)
            self.assertIn(action, t.actions)

    def test_scroll_requires_a_hold_and_is_rate_limited(self):
        for pose, action in (("index", "scroll_up"), ("pinky", "scroll_down")):
            for fps in (15, 30, 60):
                t = Replay(fps)
                t.play(pose, .2)
                self.assertEqual(t.actions, [])
                t.play(pose, .8)
                self.assertIn(len(t.actions), (4, 5))
                self.assertEqual(set(t.actions), {action})
                count = len(t.actions)
                t.play("none", .1)
                t.play("neutral", 1)
                self.assertEqual(len(t.actions), count)

    def test_point_scroll_drifts_and_pinky_are_neutral(self):
        t = Replay(point_scroll=True)
        t.play("index", .5)
        t.play("index", .6, dy=-.25)
        t.play("index", .5)
        t.play("index", .6, dy=.5)
        t.play("index", .5)
        t.play("pinky", 1)
        t.play("pinky", .2, dy=.5)
        t.play("pinky", .5)
        self.assertEqual(t.actions, [])

    def test_point_scroll_dwell_hold_and_return_to_neutral(self):
        for fps, size in ((15, .08), (30, .16), (60, .2)):
            t = Replay(fps, size, aspect=16/9, point_scroll=True)
            t.play("index", .4)
            t.play("index", .15, dy=-.45)
            self.assertEqual(t.actions, [])
            t.play("index", .55)
            self.assertIn(len(t.actions), (2, 3))
            self.assertEqual(set(t.actions), {"scroll_up"})
            t.play("index", .3, dy=.45)
            t.actions.clear()
            t.play("index", .4)
            self.assertEqual(t.actions, [])
            t.play("index", .2, dy=.45)
            t.play("index", .4)
            self.assertEqual(set(t.actions), {"scroll_down"})

    def test_point_scroll_does_not_reverse_on_overshoot(self):
        t = Replay(point_scroll=True)
        t.play("index", .5)
        t.play("index", .15, dy=-.55)
        t.play("index", .45)
        t.play("index", .15, dy=1.1)
        t.play("index", .8)
        self.assertEqual(set(t.actions), {"scroll_up"})
        t.play("index", .15, dy=-.55)
        t.play("index", .3)
        t.play("index", .15, dy=.55)
        t.play("index", .45)
        self.assertEqual(t.actions[-1], "scroll_down")

    def test_point_scroll_reanchors_after_pose_loss_or_stream_pause(self):
        for release in ("neutral", "none", "pause"):
            t = Replay(point_scroll=True)
            t.play("index", .5)
            t.play("index", .2, dy=.5)
            t.play("index", .5)
            self.assertEqual(set(t.actions), {"scroll_down"})
            t.actions.clear()
            if release == "pause":
                t.frame += t.fps
            else:
                t.play(release, .3)
            t.play("index", .6)
            self.assertEqual(t.actions, [])
            t.play("index", .15, dy=-.5)
            t.play("index", .4)
            self.assertEqual(set(t.actions), {"scroll_up"})

    def test_pinch_hysteresis_and_rearm_only_after_visible_release(self):
        t = Replay()
        t.play("pinch", .15)
        t.play("pinch", .25, pinch=.28)
        t.play("pinch", 1)
        t.play("none", .5)
        t.play("pinch", .6)
        t.play("open", .05)
        t.play("pinch", .5)
        self.assertEqual(t.actions, ["click"])
        t.play("open", .3)
        t.play("pinch", .5)
        self.assertEqual(t.actions, ["click", "click"])

    def test_compressed_video_tip_jitter_needs_contact_to_click(self):
        t = Replay()
        t.play("pinch", .1, pinch=.18)
        # Reproduce the dip in a compressed F handshape. Require contact
        # again even if the apparent hold reaches the duration threshold.
        t.play("pinch", .18, pinch=.37)
        self.assertEqual(t.actions, [])
        t.play("pinch", .04, pinch=.19)
        self.assertEqual(t.actions, ["click"])
        t.play("pinch", .4, pinch=.36)
        t.play("pinch", .3, pinch=.16)
        self.assertEqual(t.actions, ["click"])

    def test_one_frame_of_tip_jitter_at_click_time(self):
        # A still pinch in the same recording measured .205 palm lengths
        # on arm64 but .259 on x86 at the instant the hold was complete.
        for gap, expected in ((.205, ["click"]), (.259, ["click"]), (.32, [])):
            with self.subTest(gap=gap):
                t = Replay()
                t.play("pinch", 8 / 30, pinch=.175)
                self.assertEqual(t.actions, [])
                t.play("pinch", 1 / 30, pinch=gap)
                self.assertEqual(t.actions, expected)

        # A sustained gap must not be mistaken for measurement noise.
        t = Replay()
        t.play("pinch", .1, pinch=.18)
        t.play("pinch", .5, pinch=.26)
        self.assertEqual(t.actions, [])

    def test_loose_pinch_cannot_initiate_or_finish_click(self):
        t = Replay()
        t.play("pinch", .5, pinch=.35)
        t.play("pinch", .08, pinch=.15)
        t.play("pinch", .5, pinch=.33)
        self.assertEqual(t.actions, [])

    def test_moving_pinch_and_curled_fist_do_not_click(self):
        t = Replay()
        t.play("pinch", .6, dx=1.2)
        t.play("fist", 1, pinch=.05)
        self.assertEqual(t.actions, [])

    def test_distant_holds_and_thumb_contact_cannot_scroll_or_click(self):
        for pose in ("index", "pinky", "pinch"):
            t = Replay(size=.06)
            t.play(pose, .8)
            self.assertEqual(t.recognizer.pose, pose)
            self.assertEqual(t.actions, [])
            t.size = .085
            t.play(pose, .1)
            self.assertEqual(t.actions, [])
            t.play(pose, .6)
            self.assertTrue(t.actions)
        t = Replay()
        t.play("index", .8, pinch=.17)
        self.assertEqual(t.actions, [])
        self.assertNotEqual(t.recognizer.pose, "index")

    def test_pinch_needs_steady_extended_fingers(self):
        t = Replay()
        for _ in range(4):
            t.play("pinch", .12, angle=-12)
            t.play("pinch", .12, angle=12)
        self.assertEqual(t.actions, [])
        self.assertEqual(t.recognizer.pose, "pinch")
        t.play("pinch", .5, angle=12)
        self.assertEqual(t.actions, ["click"])

    def test_broad_sweep_cannot_stop_in_the_middle(self):
        # Moving to the starting position before swiping back.
        for direction in (-1, 1):
            t = Replay()
            t.x = .5 - .26 * direction
            t.play("open", .38, dx=2.25 * direction)
            self.assertEqual(t.actions, [])
            t.play("open", .3)
            t.play("open", .26, dx=-1.5 * direction)
            self.assertEqual(t.actions, ["history_back" if direction == 1 else "history_forward"])

    def test_sweep_across_the_view_does_not_need_a_stationary_origin(self):
        for fps in [15, 30, 60]:
            for direction, name in ((1, "history_forward"), (-1, "history_back")):
                t = Replay(fps=fps)
                t.x = .5 - .26 * direction
                t.play("open", .7, dx=3.25 * direction)
                t.play("open", .7, dx=-3.25 * direction)
                self.assertEqual(t.actions, [name])

    def test_sweep_can_span_a_turn_but_needs_visible_open_palms(self):
        for side_only in (False, True):
            r = GestureRecognizer()
            actions = []
            for i in range(16):
                x = .18 + i * .04
                points = hand("open", x=x)
                if side_only or 3 <= i <= 10:
                    points = [(x + (a-x)*.18, b) for a, b in points]
                actions += r.update(points, i / 20)
            self.assertEqual(actions, [] if side_only else ["history_forward"])

    def test_sweep_rejects_gaps_diagonals_and_brief_entries(self):
        t = Replay()
        t.x = .25
        t.play("open", .28, dx=1.4)
        t.play("none", .05)
        t.play("open", .28, dx=1.4)
        self.assertEqual(t.actions, [])
        for dy, duration in ((1.4, .58), (0, .12)):
            t = Replay()
            t.x = .25
            t.play("open", duration, dx=3, dy=dy)
            self.assertEqual(t.actions, [])
        t = Replay(enabled={"tabs"})
        t.x = .25
        t.play("open", .65, dx=3)
        self.assertEqual(t.actions, [])

    def test_locked_camera_ignores_otherwise_valid_input(self):
        t = Replay(require_fist=True)
        t.play("fist", .55)
        t.play("pinch", .8)
        t.play("index", .8)
        t.play("open", 2.6)
        t.play("open", .4, dx=1.2)
        self.assertEqual(t.recognizer.guard, "locked")
        self.assertEqual(t.actions, [])

    def test_unlock_one_gesture_and_rearm(self):
        t = Replay(require_fist=True)
        for i in range(2):
            t.play("fist", .75)
            self.assertEqual(t.recognizer.guard, "ready")
            t.play("pinch", .6)
            t.play("neutral", .4)
            t.play("pinch", .6)
            self.assertEqual(t.actions, ["click"] * (i + 1))
            self.assertEqual(t.recognizer.guard, "locked")

    def test_tracking_loss_timeout_and_restart_lock_again(self):
        for reason in ("lost", "timeout", "restart"):
            t = Replay(require_fist=True)
            t.play("fist", .72)
            if reason == "lost":
                t.play("none", .04)
            elif reason == "timeout":
                t.play("fist", 6)
                self.assertEqual(t.recognizer.guard, "release")
            else:
                t.recognizer.reset()
            t.play("pinch", .7)
            self.assertEqual(t.actions, [])

    def test_losing_sight_of_a_held_fist_does_not_unlock_another_action(self):
        for reason in ("timeout", "commit"):
            with self.subTest(reason=reason):
                t = Replay(require_fist=True)
                if reason == "timeout":
                    t.play("fist", 6)
                    expected = []
                else:
                    t.play("fist", .8)
                    t.play("open", 2.2)
                    t.play("fist", .3)
                    expected = ["app_switcher_start", "app_switcher_commit"]
                self.assertEqual(t.recognizer.guard, "release")
                t.play("none", 1 / t.fps)
                t.play("fist", .9)
                t.play("pinch", .4)
                self.assertEqual(t.actions, expected)

                # The visible pinch released the fist. A new hold can now unlock.
                t.play("fist", .8)
                t.play("pinch", .4)
                self.assertEqual(t.actions, expected + ["click"])

    def test_new_stream_does_not_inherit_a_held_fist(self):
        t = Replay(require_fist=True)
        t.play("fist", 6)
        self.assertEqual(t.recognizer.guard, "release")
        t.recognizer.reset()
        t.play("fist", .8)
        self.assertEqual(t.recognizer.guard, "ready")

    def test_unlock_gives_one_scroll_hold_in_one_direction(self):
        t = Replay(require_fist=True)
        t.play("fist", .8)
        t.play("index", 1)
        self.assertEqual(t.recognizer.guard, "scrolling")
        count = len(t.actions)
        self.assertGreater(count, 1)
        t.play("pinky", .8)
        t.play("index", .6)
        self.assertEqual(t.actions, ["scroll_up"] * count)
        self.assertEqual(t.recognizer.guard, "locked")

    def test_switcher_can_finish_or_cancel_after_unlock_window(self):
        for confirm in (True, False):
            t = Replay(require_fist=True)
            t.play("fist", .8)
            t.play("open", 5.2)
            self.assertEqual(t.recognizer.guard, "switching")
            t.play("fist" if confirm else "none", 1.2)
            t.play("pinch", .6)
            self.assertEqual(t.actions, ["app_switcher_start",
                                         "app_switcher_commit" if confirm else "app_switcher_cancel"])
            self.assertEqual(t.recognizer.guard, "locked")

    def test_open_hold_requires_stillness(self):
        t = Replay()
        t.play("open", 1.5)
        t.play("open", .4, dx=.4)
        t.play("open", 1.4)
        self.assertEqual(t.actions, [])
        t.play("open", 1)
        self.assertEqual(t.actions, ["app_switcher_start"])

    def test_history_swipe_does_not_arm_switcher_on_parked_palm(self):
        t = Replay()
        t.play("open", .3)
        t.play("open", .25, dx=1)
        t.play("open", 3)
        t.play("neutral", .06)  # a flicker isn't a release
        t.play("open", 2.2)
        self.assertEqual(t.actions, ["history_forward"])
        t.play("neutral", .3)
        t.play("open", 2.2)
        self.assertEqual(t.actions, ["history_forward", "app_switcher_start"])

    def test_thumbs_up_cannot_commit_a_switch(self):
        for angle in (0, 90, 180):
            t = Replay(angle=angle)
            t.play("open", 2.2)
            t.play("thumb_up", 1)
            self.assertEqual(t.recognizer.pose, "neutral")
            self.assertEqual(t.actions, ["app_switcher_start"])
            t.play("fist", .3)
            self.assertEqual(t.actions, ["app_switcher_start", "app_switcher_commit"])

    def test_noisy_palm_holds(self):
        # Independent joint noise of 4% of a palm length, plus a small tremor.
        # These are synthetic stress cases, not an accuracy estimate on people.
        accepted = 0
        for seed in range(1093, 1193):
            rng = random.Random(seed)
            recognizer = GestureRecognizer()
            actions = []
            for i in range(90):
                points = hand("open", x=.5 + .16 * .04 * sin(i * .68))
                noisy = [(x + rng.gauss(0, .04 * .16), y + rng.gauss(0, .04 * .16))
                         for x, y in points]
                actions += recognizer.update(noisy, i / 30)
            self.assertIn(actions, ([], ["app_switcher_start"]))
            accepted += bool(actions)
        self.assertGreaterEqual(accepted, 95)

    def test_switcher_is_exclusive_until_stable_fist(self):
        t = Replay()
        t.play("open", 2.2)
        t.play("open", .25, dx=1)
        t.play("open", .5)
        t.play("open", .25, dx=-1)
        t.play("fist", .1)
        t.play("index", .5)
        t.play("pinch", .5)
        t.play("tabs", .25)
        t.play("tabs", .25, dx=1)
        self.assertTrue(t.recognizer.switching)
        t.play("fist", .4)
        self.assertFalse(t.recognizer.switching)
        self.assertEqual(t.actions, ["app_switcher_start", "app_switcher_next",
                                     "app_switcher_prev", "app_switcher_commit"])
        self.assertEqual(t.recognizer.reset(), [])

    def test_switcher_timeout_and_reset_do_not_repeat(self):
        t = Replay()
        t.play("open", 14)
        self.assertEqual(t.actions, ["app_switcher_start", "app_switcher_cancel"])
        t.play("none", .3)
        t.play("open", 2.2)
        self.assertEqual(t.recognizer.reset(), ["app_switcher_cancel"])
        self.assertEqual(t.recognizer.reset(), [])

    def test_tracking_loss_bad_frame_or_time_jump_cancels_once(self):
        bad_point = [(float("nan"), .1)] + list(hand("open")[1:])
        for points, now in [(None, 2.2), (hand("open")[:19], 2.2), (bad_point, 2.2),
                            ([(0, 0)] * 21, 2.2), (hand("open", size=.02), 2.2),
                            (hand("open"), 1.0), (hand("open"), 3.0),
                            (hand("open", x=.85), 2.2), (hand("open"), float("inf"))]:
            t = Replay()
            t.play("open", 2.2)
            self.assertEqual(t.recognizer.update(points, now), ["app_switcher_cancel"])
            self.assertEqual(t.recognizer.pose, "none")
            self.assertEqual(t.recognizer.reset(), [])


class TrackerTests(unittest.TestCase):
    def test_video_tasks_accepts_one_rgb_hand_and_monotonic_times(self):
        mp = Mock()
        vision = mp.tasks.vision
        tracker = vision.HandLandmarker.create_from_options.return_value
        points = [SimpleNamespace(x=x, y=y) for x, y in hand("tabs")]
        tracker.detect_for_video.side_effect = [
            SimpleNamespace(hand_landmarks=[points]), SimpleNamespace(hand_landmarks=[])]
        rgb = object()
        with (patch.dict(sys.modules, mediapipe=mp),
              patch.object(gestures, "HAND_MODEL", Path(__file__)),
              patch.object(gestures.time, "monotonic_ns", return_value=123_000_000)):
            detector = gestures.HandTracker()
            self.assertEqual(detector.process(rgb), hand("tabs"))
            self.assertIsNone(detector.process(rgb))
            detector.close()
        options = vision.HandLandmarkerOptions.call_args.kwargs
        self.assertEqual(options["running_mode"], vision.RunningMode.VIDEO)
        self.assertEqual(options["num_hands"], 1)
        mp.Image.assert_called_with(image_format=mp.ImageFormat.SRGB, data=rgb)
        self.assertEqual([c.args[1] for c in tracker.detect_for_video.call_args_list], [123, 124])
        tracker.close.assert_called_once()

    def test_missing_model_legacy_fallback_or_clear_failure(self):
        mp = SimpleNamespace(solutions=Mock())
        tracker = mp.solutions.hands.Hands.return_value
        points = [SimpleNamespace(x=x, y=y) for x, y in hand("pinch")]
        tracker.process.return_value.multi_hand_landmarks = [SimpleNamespace(landmark=points)]
        with (patch.dict(sys.modules, mediapipe=mp),
              patch.object(gestures, "HAND_MODEL", Path(__file__).with_suffix(".missing"))):
            detector = gestures.HandTracker()
            self.assertEqual(detector.process(object()), hand("pinch"))
            detector.close()
            tracker.close.assert_called_once()
            del mp.solutions
            with self.assertRaises(FileNotFoundError):
                gestures.HandTracker()


class CameraTests(unittest.TestCase):
    """Fake a webcam and MediaPipe. Threads, timeout handling and dispatch are real."""

    def setUp(self):
        self.cv, self.detector = Mock(), Mock()
        del self.cv.DISOpticalFlow_create  # exercise the landmark-only camera fallback
        self.cap = self.cv.VideoCapture.return_value
        self.hands = self.detector.return_value
        self.inputs, self.outputs = queue.Queue(), queue.Queue()
        self.errors, self.actions = [], []
        self.failed = threading.Event()
        self.loader = patch.object(gestures, "_load_backend", return_value=(self.cv, self.detector))
        self.loader.start()
        self.addCleanup(self.loader.stop)
        self.cap.isOpened.return_value = True
        self.cap.read.side_effect = self.read
        self.cv.flip.side_effect = self.cv.cvtColor.side_effect = lambda frame, *_: frame
        self.hands.process.side_effect = lambda frame: frame.points

        def failed(message):
            self.errors.append(message)
            self.failed.set()

        self.camera = gestures.CameraGestureEngine(
            self.actions.append, camera_index=3, on_error=failed,
            on_frame=lambda *args: self.outputs.put(args))
        self.camera.START_TIMEOUT = 1
        self.addCleanup(self.shutdown)

    def shutdown(self):
        self.inputs.put(None)
        self.camera.stop()

    def read(self):
        pose = self.inputs.get(timeout=2)
        if pose is None:
            return False, None
        points = hand(pose, aspect_ratio=4/3)
        return True, SimpleNamespace(shape=(480, 640, 3), points=points)

    def test_first_processed_frame_start_restart_and_preview(self):
        with patch.object(gestures.sys, "platform", "win32"):
            self.inputs.put("none")
            self.assertTrue(self.camera.start())
            self.assertEqual(self.outputs.get(timeout=1), (None, 4/3, "none"))
            self.assertTrue(self.camera.start())
            self.cv.VideoCapture.assert_called_once_with(3, self.cv.CAP_DSHOW)
            self.inputs.put("tabs")
            self.assertEqual(self.outputs.get(timeout=1), (hand("tabs", aspect_ratio=4/3), 4/3, "tabs"))
            self.shutdown()
            self.camera.stop()
            self.cap.release.assert_called_once()
            self.hands.close.assert_called_once()
        with patch.object(gestures.sys, "platform", "darwin"):
            self.inputs.put("none")
            self.assertTrue(self.camera.start())
            self.cv.VideoCapture.assert_called_with(3)
            self.shutdown()
            self.assertEqual(self.errors, [])

    def test_missing_dependencies_never_open_camera(self):
        with (patch.object(gestures, "_load_backend", side_effect=ImportError),
              self.assertLogs("gestures", "WARNING")):
            self.assertFalse(self.camera.start())
        self.cv.VideoCapture.assert_not_called()
        self.assertEqual(self.errors, [])

    def test_camera_forwards_point_scroll_and_ignores_stale_inference(self):
        clock = Mock()
        clock.monotonic.return_value = 0
        self.camera = gestures.CameraGestureEngine(
            self.actions.append, point_scroll=True,
            on_frame=lambda *args: self.outputs.put(args))

        def process(frame):
            if frame.points is None:
                # Simulate a delayed detector response before the first frame.
                clock.monotonic.return_value = .5
                return hand("fist", aspect_ratio=4/3)
            return frame.points

        self.hands.process.side_effect = process
        with patch.object(gestures, "time", clock):
            self.inputs.put("none")
            self.inputs.put("index")
            self.assertTrue(self.camera.start())
            self.assertEqual(self.outputs.get(timeout=1)[2], "index")
            for i in range(1, 11):
                clock.monotonic.return_value = .5 + i / 10
                self.inputs.put("index")
                self.outputs.get(timeout=1)
            self.assertEqual(self.actions, [])
            self.shutdown()

    def test_unavailable_camera_and_first_inference_error_are_not_success(self):
        self.cap.isOpened.return_value = False
        self.assertFalse(self.camera.start())
        self.camera.stop()
        self.cap.isOpened.return_value = True
        self.inputs.put("open")
        self.hands.process.side_effect = RuntimeError("unavailable")
        with self.assertLogs("gestures", "WARNING"):
            self.assertFalse(self.camera.start())
        self.camera.stop()
        self.assertEqual(self.cap.release.call_count, 2)
        self.assertEqual(self.hands.close.call_count, 2)
        self.assertEqual(self.errors, [])

    def test_stop_during_start_unblocks_and_prevents_duplicate_driver(self):
        entered = threading.Event()

        def blocked_read():
            entered.set()
            return self.read()

        self.cap.read.side_effect = blocked_read
        self.camera.STOP_TIMEOUT = .1
        result = []
        starter = threading.Thread(target=lambda: result.append(self.camera.start()))
        starter.start()
        self.assertTrue(entered.wait(1))
        self.camera.stop()
        starter.join(timeout=1)
        self.assertEqual(result, [False])
        self.assertFalse(self.camera.start())
        replacement = gestures.CameraGestureEngine(self.actions.append, camera_index=3)
        self.addCleanup(replacement.stop)
        self.assertFalse(replacement.start())
        self.assertEqual(self.cv.VideoCapture.call_count, 1)
        self.shutdown()
        self.assertTrue(self.outputs.empty())

    def test_startup_timeout_cannot_later_activate(self):
        self.camera.START_TIMEOUT = .1
        self.assertFalse(self.camera.start())
        self.inputs.put("open")
        self.camera.stop()
        self.assertTrue(self.outputs.empty())
        self.assertEqual(self.actions, [])

    def test_lost_frames_report_failure_and_release_device(self):
        self.inputs.put("none")
        self.assertTrue(self.camera.start())
        for _ in range(15):
            self.inputs.put(None)
        self.assertTrue(self.failed.wait(1.5))
        self.assertEqual(self.errors, ["camera_unavailable"])
        self.cap.release.assert_called_once()
        self.hands.close.assert_called_once()

    def enter_switcher(self, clock):
        for i in range(24):
            clock.monotonic.return_value = i / 10
            self.inputs.put("open")
            if i == 0:
                self.assertTrue(self.camera.start())
            self.outputs.get(timeout=1)
        self.assertEqual(self.actions, ["app_switcher_start"])

    def test_manual_stop_releases_switcher_without_failure_signal(self):
        clock = Mock()
        with patch.object(gestures, "time", clock):
            self.enter_switcher(clock)
            self.shutdown()
            self.assertEqual(self.actions, ["app_switcher_start", "app_switcher_cancel"])
            self.assertEqual(self.errors, [])

    def test_display_timeout_never_emits_a_synthetic_frame(self):
        clock = Mock()
        clock.monotonic.return_value = 0
        with patch.object(gestures, "time", clock):
            self.inputs.put("open")
            self.assertTrue(self.camera.start())
            self.assertEqual(self.outputs.get(timeout=1)[2], "open")
            clock.monotonic.return_value = .4
            with self.assertRaises(queue.Empty):
                self.outputs.get(timeout=.15)
            self.inputs.put("tabs")
            self.assertEqual(self.outputs.get(timeout=1)[2], "tabs")
            self.shutdown()

    def test_interrupt_before_start_never_opens_webcam(self):
        self.camera.interrupt()
        self.assertFalse(self.camera.start())
        self.cv.VideoCapture.assert_not_called()

    def test_stuck_driver_cancels_switcher_and_reports_failure(self):
        clock = Mock()
        with patch.object(gestures, "time", clock):
            self.enter_switcher(clock)
            clock.monotonic.return_value = 4
            self.assertTrue(self.failed.wait(1))
            self.assertEqual(self.actions, ["app_switcher_start", "app_switcher_cancel"])
            self.assertEqual(self.errors, ["camera_unavailable"])


if __name__ == "__main__":
    unittest.main()
