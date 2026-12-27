"""Gesture recognition from mirrored MediaPipe landmarks. No camera or OS I/O."""
from collections import deque
from dataclasses import dataclass
from math import dist, exp, hypot, isfinite

if __package__:
    from .sweeps import PalmTrail, finger_extended
else:
    from sweeps import PalmTrail, finger_extended

GESTURE_OPTIONS = frozenset(("tabs", "index", "pinky", "pinch", "zoom", "open", "switch"))

def gesture_selection(names):
    """Parse the same comma-separated gesture IDs in the studio and CLI."""
    result = frozenset(names.split(",")) if names else frozenset()
    if not result <= GESTURE_OPTIONS:
        raise ValueError("Unknown gesture")
    return result


# The thumb is free in ordinary poses. Mixing it into a finger count makes a
# two-finger swipe and a scroll with an extended thumb indistinguishable.
_POSES = {
    (True, False, False, False): "index",
    (False, False, False, True): "pinky",
    (True, True, False, False): "tabs",
    (True, True, True, False): "zoom",
    (True, True, True, True): "open",
    (False, False, False, False): "fist",
}
_SWIPES = {
    "tabs": ("prev_tab", "next_tab"),
    "open": ("history_back", "history_forward"),
    "zoom": ("zoom_in", "zoom_out"),
    "switch": ("app_switcher_prev", "app_switcher_next"),
}


@dataclass(frozen=True)
class _Hand:
    pose: str
    palm: tuple[float, float]
    size: float
    pinch: float
    shape: tuple[tuple[float, float], ...]

    tip: tuple[float, float]  # midpoint of index and middle fingertips


@dataclass
class _PointScroll:
    """One-finger alternative, with a fixed neutral point for each hold."""

    origin: tuple[float, float]
    size: float
    direction: int = 0
    returning: bool = False
    since: float | None = None

    def update(self, hand, now, still):
        dx = (hand.palm[0] - self.origin[0]) / self.size
        dy = (hand.palm[1] - self.origin[1]) / self.size
        in_range = abs(dx) < .75 and abs(dy) < 1.5
        if self.direction:
            if in_range and self.direction * dy > .20:
                return self.direction
            self.direction = 0
            self.returning = True
            self.since = None

        # Require a brief central rest after a pulse. Passing straight
        # through center on the return stroke must not reverse the scroll.
        if self.returning:
            if not in_range or abs(dy) > .20:
                self.since = None
            elif self.since is None:
                self.since = now
            elif now - self.since >= .15 and still >= .15:
                self.returning = False
                self.since = None
        elif not in_range or abs(dy) < .34:
            self.since = None
        elif self.since is None:
            self.since = now
        elif now - self.since >= .12 and still >= .12:
            self.direction = -1 if dy < 0 else 1
        return self.direction


def _coordinates(landmarks, aspect_ratio):
    """Read either MediaPipe points or xy pairs once, including clipped tips."""
    if landmarks is None or not isfinite(aspect_ratio) or aspect_ratio <= 0:
        return None
    try:
        if len(landmarks) != 21:
            return None
        xy = [(p.x, p.y) if hasattr(p, "x") else (p[0], p[1]) for p in landmarks]
        if all(-.18 <= x <= 1.18 and -.18 <= y <= 1.18 for x, y in xy):
            return xy
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        pass
    return None


def _observe(xy, aspect_ratio, previous, dt):
    if xy is None or any(not (-.03 <= x <= 1.03 and -.03 <= y <= 1.03) for x, y in xy):
        return None
    # MediaPipe normalizes x and y independently. Restore square units so
    # aspect ratio doesn't change angles or make horizontal swipes harder.
    points = [(x * aspect_ratio, y) for x, y in xy]

    length, width = dist(points[0], points[9]), dist(points[5], points[17])
    size = max(length, width)
    if size < .045 or length < .25 * size:
        return None  # too small or wrist foreshortened
    edge = width < .25 * size
    # Use knuckles and wrist only: curling fingertips must not move the palm.
    palm = tuple(sum(points[i][axis] for i in (0, 5, 9, 13, 17)) / 5 for axis in (0, 1))
    # Filter small landmark jitter in palm space, leaving swipe travel and
    # intentional changes (a finger folding or extending) undelayed.
    shape = tuple(((x - palm[0]) / size, (y - palm[1]) / size) for x, y in points)
    if previous is not None:
        weight = exp(-dt / .045)
        shape = tuple(
            (x + weight * (px - x), y + weight * (py - y))
            if hypot(x - px, y - py) < .30 else (x, y)
            for (x, y), (px, py) in zip(shape, previous.shape)
        )
    fingers = tuple(finger_extended(shape, i) for i in (5, 9, 13, 17))
    pinch = dist(points[4], points[8]) / size
    pose = _POSES.get(fingers, "neutral")
    if edge:
        if pose != "open" or width < .03 * size:
            return None
        pose = "edge"
    if pose == "index" and pinch < .35:
        # When the thumb is touching or hiding the index fingertip a snap,
        # closed pinch or thumb-only sign can look like pointing.
        pose = "neutral"
    # Held together at an angle, one of the two pointing fingers can be
    # foreshortened. An uncertain joint is acceptable only if both tips
    # still extend well beyond their knuckles and stay close together.
    if (fingers in ((True, None, False, False), (None, True, False, False))
            and dist(shape[8], shape[12]) < .30
            and min(dist(shape[5], shape[8]), dist(shape[9], shape[12])) > .4):
        pose = "tabs"
    # Committing an app switch requires a tucked thumb. Thumbs-up and other
    # thumb-only signs otherwise look like a fist in all four finger joints.
    if pose == "fist" and (hypot(*shape[4]) > .80
                           or min(dist(shape[4], p) for p in shape[5:]) > .38):
        pose = "neutral"
    was_pinching = previous is not None and previous.pose == "pinch"
    # Compression can move an occluded fingertip several pixels away from
    # its neighbor. Keep an established pinch through that uncertainty, but
    # require renewed contact before actually clicking.
    if not edge and fingers[1:] == (True, True, True) and pinch < (.38 if was_pinching else .22):
        pose = "pinch"
    tip = tuple(p + size * .5 * (a + b) for p, a, b in zip(palm, shape[8], shape[12]))
    return _Hand(pose, palm, size, pinch, shape, tip)


class GestureRecognizer:
    """One hand, one ordered timeline. All intervals are in monotonic seconds.

    Feed update() once per mirrored frame, including None when tracking is lost.
    Dispatch actions returned by reset() when terminating a stream.
    """

    def __init__(self, *, point_scroll=False, enabled=GESTURE_OPTIONS, require_fist=False):
        self.require_fist = require_fist
        self.point_scroll = point_scroll
        self.enabled = frozenset(enabled)
        if not self.enabled <= GESTURE_OPTIONS:
            raise ValueError("Unknown gesture option")
        self._switch_started = None
        self._path = deque(maxlen=64)
        self._flick = deque(maxlen=48)
        self._sweep = deque(maxlen=90)
        self._trail = PalmTrail()
        self.reset()

    @property
    def switching(self):
        return self._switch_started is not None

    def reset(self):
        self._trail.clear()
        return self._reset_pose()

    def _reset_pose(self):
        actions = ["app_switcher_cancel"] if self.switching else []
        self._switch_started = None
        self._switch_armed = True
        self._wait_for_release = False
        self._last = None
        self._last_time = None
        self._unlock_until = None
        self._scrolling = None
        self._release_fist = False
        self._last_scroll = -float("inf")
        self._last_swipe = None
        self._swipe_ready = False
        self._point = None
        self._release_since = None
        self._clicked = False
        self._path.clear()
        self._flick.clear()
        self._sweep.clear()
        self.pose = "none"
        return actions

    def _lost(self):
        # Occlusion isn't a pinch release. Don't click again when the same
        # closed pinch reappears, or allow a jump across missing samples.
        clicked, swipe = self._clicked, self._last_swipe
        # Tracking lost mid-swipe. Suppress the returning hand as it
        # reenters the frame, even when the first movement was incomplete.
        if (self.pose == "open" and self._path and self._last and swipe is None
                and abs(self._path[0][1] - self._last.palm[0]) > .45 * self._last.size):
            swipe = self._last_time
        # The separate palm trail validates partial observations and clears
        # its landmark history immediately on a genuinely missing frame.
        actions = self._reset_pose()
        self._last_swipe = swipe
        self._clicked = clicked
        return actions

    @property
    def guard(self):
        if not self.require_fist:
            return "off"
        if self.switching:
            return "switching"
        if self._scrolling:
            return "scrolling"
        if self._unlock_until is not None:
            return "ready"
        if self._release_fist:
            return "release"
        return "holding" if self.pose == "fist" and self._last and self._last.size >= .08 else "locked"

    def _lock(self):
        # Called only outside the switcher. A fist used to choose an app or
        # held through expiry must be released before it can authorize input.
        pose = self.pose
        self.reset()
        self.pose = pose  # Keep the actual pose on the action frame for the guide.
        self._release_fist = pose == "fist"

    def update(self, landmarks, now, *, aspect_ratio=1.0, motion=None):
        """Accept 21 normalized (x, y) pairs or MediaPipe points, or None."""
        if self._unlock_until is not None and now >= self._unlock_until and not self.switching:
            self._lock()
        xy = _coordinates(landmarks, aspect_ratio)
        eligible = self._can_sweep()
        actions = self._recognize(xy, now, aspect_ratio)
        # A pose decision has priority. Never carry a trail across a lock,
        # modal switch, scroll, cooldown, or other accepted action.
        if actions or not eligible or not self._can_sweep():
            self._trail.clear()
        else:
            travel = self._trail.update(xy, now, aspect_ratio, self.pose, motion)
            if travel:
                actions = self._commit_swipe("open", travel, self._last, now)

        if self._unlock_until is None or self.switching:
            return actions
        # A scroll hold is one action. Changing pose or direction consumes
        # that permission. App selection runs to completion or cancellation.
        if self._scrolling and (self.pose != self._scrolling[0] or (actions and actions[0] != self._scrolling[1])):
            self._lock()
            return []
        if actions:
            if actions[0] in ("scroll_up", "scroll_down"):
                self._scrolling = self.pose, actions[0]
            else:
                self._lock()
        return actions

    def _can_sweep(self):
        return ("open" in self.enabled and self._last_swipe is None and not self.switching
                and not self._wait_for_release and not self._scrolling
                and (not self.require_fist or self._unlock_until is not None))

    def _recognize(self, xy, now, aspect_ratio):
        dt = 0 if self._last_time is None else now - self._last_time
        if not isfinite(now) or (self._last_time is not None and not 0 < dt <= .25):
            return self._lost()
        hand = _observe(xy, aspect_ratio, self._last, dt)
        if hand is None or (hand.pose == "edge" and (self.switching or "open" not in self.enabled)):
            return self._lost()
        if self._last is not None:
            size_ratio = hand.size / self._last.size
            if (not .65 < size_ratio < 1.55
                    or dist(hand.palm, self._last.palm) > 1.25 * self._last.size):
                return self._lost()
        if self._last_swipe is not None and now < self._last_swipe:
            self._last_swipe = None
        self._last_time, self._last = now, hand

        if hand.pose != self.pose or dt == 0:
            self.pose = hand.pose
            self._swipe_ready = False
            self._point = None
            self._still_since = now
            self._anchor = hand.palm
            self._finger_anchor = hand.shape[12]
            self._path.clear()
        elif (dist(self._anchor, hand.palm) > .17 * hand.size
              or (self.pose == "pinch" and dist(self._finger_anchor, hand.shape[12]) > .25)):
            # A typing hand can keep its palm still while the extended
            # fingers move. Require a stable middle fingertip for a click.
            self._anchor = hand.palm
            self._finger_anchor = hand.shape[12]
            self._still_since = now
        still = now - self._still_since

        if self.require_fist and self._unlock_until is None:
            if self.pose != "fist":
                self._release_fist = False
            elif not self._release_fist and hand.size >= .08 and still >= .65:
                self._unlock_until = now + 5
            return []

        if self._clicked:
            if hand.pinch < .45:
                self._release_since = None
            elif self._release_since is None:
                self._release_since = now
            elif now - self._release_since >= .12:
                self._clicked = False
                self._release_since = None

        if self._wait_for_release:
            if self.pose in ("neutral", "fist") and still >= .15:
                self._wait_for_release = False
            return []
        if self.switching:
            # App switching is modal. Never navigate a browser or click while
            # a keyboard modifier is held. Time out even if the hand freezes.
            if now - self._switch_started >= 8.0:
                self._switch_started = None
                self._wait_for_release = True
                return ["app_switcher_cancel"]
            if self.pose == "fist" and still >= .20:
                self._switch_started = None
                return ["app_switcher_commit"]
            if self.pose != "open":
                return []
            return self._swipe("switch", hand, now)

        if self.pose == "edge":
            self._flick.clear()
            return self._sweep_palm(hand, now, aspect_ratio) if self._last_swipe is None else []
        if self.pose != "open" and still >= .15:
            self._switch_armed = True
        if ("switch" in self.enabled and self._switch_armed
                and self.pose == "open" and still >= 2.0):
            self._switch_started = now
            self._path.clear()
            return ["app_switcher_start"]
        # Allow time to put the hand down. A return stroke may briefly
        # look like a different gesture, even after a few lost frames.
        if self._last_swipe is None or now - self._last_swipe > .9:
            if "tabs" in self.enabled:
                result = self._flick_tabs(hand, now)
                if result:
                    return result
        elif self.pose not in _SWIPES:
            return []
        if self._last_swipe is not None:
            # An index or pinch seen while putting the hand down must not
            # contribute to a new hold until the entire cooldown has elapsed.
            still = min(still, now - self._last_swipe - .9)
        if ("open" in self.enabled and self._last_swipe is None
                and (action := self._sweep_palm(hand, now, aspect_ratio))):
            return action
        if self.pose in ("index", "pinky", "pinch") and hand.size < .075:
            self._still_since = now
            self._point = None
            return []
        if self.pose in ("index", "pinky"):
            return self._scroll(hand, now, still)
        if self.pose not in self.enabled:
            return []
        # An isolated noisy sample can separate two touching tips. A small
        # overshoot counts only if the smoothed tips are still close.
        if (self.pose == "pinch" and not self._clicked and still >= .25
                and (hand.pinch < .25 or (hand.pinch < .28 and dist(hand.shape[4], hand.shape[8]) < .23))):
            self._clicked = True
            return ["click"]
        if self.pose in _SWIPES:
            return self._swipe(self.pose, hand, now)
        return []

    def _sweep_palm(self, hand, now, aspect):
        # A hand sweeping all the way across the view may never pause.
        # Demand extended, nearly level travel and several distinct open
        # palm observations. Short swipes still require a stationary start.
        if hand.pose not in ("open", "edge", "neutral") or hand.size < .07:
            self._sweep.clear()
            return []
        self._sweep.append((now, hand))
        while self._sweep[0][0] < now - 1.3:
            self._sweep.popleft()
        if hand.pose != "open" or len(self._sweep) < 5:
            return []
        start, first = self._sweep[0]
        x, y = first.palm
        dx = hand.palm[0] - x
        if now - start < .25 or abs(dx) < max(.30 * aspect, first.size, hand.size):
            return []
        # Finish in the outer third. Crossing the center to prepare a
        # deliberate swipe in the opposite direction is not a command.
        if (dx > 0 and hand.palm[0] < 2 * aspect / 3) or (dx < 0 and hand.palm[0] > aspect / 3):
            return []
        votes, edges, steps, travel = 0, 0, set(), 0
        previous = x
        for _, sample in self._sweep:
            a, b = sample.palm
            if abs(b - y) > .36 * abs(dx) or not .65 <= sample.size / first.size <= 1.55:
                return []
            travel += abs(a - previous)
            previous = a
            if sample.pose in ("open", "edge"):
                votes += 1
                edges += sample.pose == "edge"
                steps.add(min(3, max(0, int(4 * (a - x) / dx))))
        if (votes < max(5, .7 * len(self._sweep)) or votes - edges < 3
                or len(steps) < 4 or travel > abs(dx) * 1.12):
            return []
        return self._commit_swipe("open", dx, hand, now)

    def _flick_tabs(self, hand, now):
        # A quick wrist flick can briefly obscure the two fingertips. Track
        # the same hand through motion blur, requiring evidence of the pose
        # around the movement, with no missing frames.
        if hand.size < .07:
            self._flick.clear()
            return []
        self._flick.append((now, hand))
        while self._flick[0][0] < now - .5:
            self._flick.popleft()
        votes = [t for t, h in self._flick if h.pose == "tabs" and now - t <= .35]
        if (len(votes) < 3 or votes[-1] - votes[0] < .05
                or hand.pose not in ("tabs", "neutral") or now - votes[-1] > .15):
            return []
        # Allow up to 100 ms for the two fingers to become distinct again.
        for end, target in reversed(self._flick):
            if now - end > .10:
                break
            if result := self._impulse(target, end):
                return self._commit_swipe("tabs", result, hand, now)
        return []

    def _impulse(self, hand, end):
        x, y = hand.tip
        for t, origin in self._flick:
            if not .08 <= end - t <= .20:
                continue
            ox, oy = origin.tip
            dx = x - ox
            size = max(hand.size, origin.size)
            # A slow pivot is ambiguous during the wind-up. Accept it only
            # when the fingers start upright or on the far side of the palm.
            if abs(dx) < 1.25 * size or abs(y - oy) > .48 * abs(dx):
                continue
            if (x - hand.palm[0]) * dx <= 0:  # still pointing against the stroke
                continue
            lean = (ox - origin.palm[0]) / origin.size * (1 if dx > 0 else -1)
            raised = (origin.palm[1] - oy) / origin.size
            if abs(dx) < 2.25 * size and not (lean < -.2 or (raised > 1 and lean < 0)):
                continue
            palm = hand.palm[0] - origin.palm[0]
            if palm * dx <= 0 or abs(palm) < .35 * size:
                continue
            # A fast swing can obscure the fingers on the middle frame.
            # Still require a measured intermediate position and pose votes.
            if not any((h.pose in ("tabs", "neutral") or abs(dx) > 2.25 * size)
                       and .15 < (h.tip[0] - ox) / dx < .85
                       for tm, h in self._flick if t < tm < end):
                continue
            # Distinguish a real flick from a fast arrival in frame. Require
            # a brief still palm before the motion, including when the tips
            # point toward the camera and their exact pose is uncertain.
            if self._settled_before(t):
                return dx
        return 0

    def _settled_before(self, start):
        anchor = None
        for t, hand in self._flick:
            if t < start - .32:
                continue
            if t > start + .035:
                break
            if anchor is None or dist(hand.palm, anchor) > .22 * hand.size:
                anchor, since = hand.palm, t
            elif t - since >= .08:
                return True
        return False

    def _scroll(self, hand, now, still):
        if self.point_scroll:
            if self.pose != "index":
                return []
            if self._point is None:
                if still >= .25:
                    self._point = _PointScroll(hand.palm, hand.size)
                return []
            direction = self._point.update(hand, now, still)
        else:
            if still < .25:
                return []
            direction = -1 if self.pose == "index" else 1
        # The one-finger option changes the pose used for each direction.
        # The independent up/down preferences still apply to the actions.
        if (direction and ("index" if direction < 0 else "pinky") in self.enabled
                and now - self._last_scroll >= .16):
            self._last_scroll = now
            return ["scroll_up" if direction < 0 else "scroll_down"]
        return []

    def _swipe(self, mode, hand, now):
        # A hand entering the frame or coming towards the camera often
        # already shows four fingers. Require a quiet origin before moving.
        # Distant background hands can be classified but cannot navigate.
        if hand.size < .06:
            self._swipe_ready = False
            self._path.clear()
            return []
        if not self._swipe_ready:
            if now - self._still_since < .16:
                return []
            self._swipe_ready = True
        if self._last_swipe is not None:
            cooldown, pause = (.30, .20) if mode == "switch" else (.75, .30)
            if now - self._last_swipe < cooldown or now - self._still_since < pause:
                return []
            self._last_swipe = None

        axis = 1 if mode == "zoom" else 0
        offset = (hand.tip[0] - hand.palm[0]) / hand.size
        self._path.append((now, hand.palm[axis], hand.palm[1 - axis], offset))
        while self._path[0][0] < now - .38:
            self._path.popleft()
        start, origin, cross, orientation = self._path[0]
        # A large change in pointing direction is a pivot. Let the faster
        # fingertip detector handle it so the wind-up cannot switch tabs.
        limit = .4 if hand.palm[1] - hand.tip[1] > hand.size else .25
        if mode == "tabs" and abs(orientation - offset) > limit:
            return []
        travel = self._path[-1][1] - origin
        if now - start < .08 or abs(travel) < .65 * hand.size:
            return []
        if any(abs(y - cross) > abs(travel) * .55 for _, _, y, _ in self._path):
            return []
        # Demand an intermediate sample: a single mistracked endpoint or a
        # sudden switch to another hand is not a swipe.
        if not any(.15 < (x - origin) / travel < .85 for _, x, _, _ in self._path):
            return []
        return self._commit_swipe(mode, travel, hand, now)

    def _commit_swipe(self, mode, travel, hand, now):
        self._path.clear()
        self._flick.clear()
        self._sweep.clear()
        self._trail.clear()
        self._last_swipe = self._still_since = now
        if hand is not None:
            self._anchor = hand.palm
        if mode == "open":
            # A palm parked at the end of a history swipe is not a request
            # to hold a keyboard modifier. Wait for a deliberate release.
            self._switch_armed = False
            # A downward-pointing hand on a keyboard also makes long, level
            # sweeps. Suppress it, including its return stroke and end hold.
            if hand is not None and hand.shape[12][1] >= hand.shape[0][1]:
                return []
        return [_SWIPES[mode][1 if travel > 0 else 0]]
