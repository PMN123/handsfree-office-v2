"""Evidence for a broad open-palm swipe when the standard pose track is short."""
from collections import deque
from dataclasses import dataclass
from math import dist, hypot, isfinite

_KNUCKLES = (5, 9, 13, 17)


def finger_extended(points, mcp):
    """Three-way vote: straight, folded, or uncertain. No global 'up' axis."""
    base, joint, _, tip = points[mcp:mcp + 4]
    a = (joint[0] - base[0], joint[1] - base[1])
    b = (tip[0] - joint[0], tip[1] - joint[1])
    first, second = hypot(*a), hypot(*b)
    if min(first, second) < .05:
        return None
    alignment = (a[0] * b[0] + a[1] * b[1]) / (first * second)
    reach = dist(points[0], tip) - dist(points[0], joint)
    if alignment >= .82 and reach > .10:
        return True
    if alignment < .25 or reach < .02:
        return False
    return None


@dataclass(frozen=True, slots=True)
class _Palm:
    time: float
    x: float
    y: float
    size: float
    facing: bool
    knuckles: tuple
    upright: float
    clear: bool


def _palm(xy, now, aspect):
    if xy is None:
        return None
    # Allow clipped fingertips near the edge. A stable, visible knuckle
    # center matters here more than a perfect outline of all five digits.
    visible = sum(0 <= x <= 1 and 0 <= y <= 1 for x, y in xy)
    if visible < 15:
        return None
    points = [(x, y / aspect) for x, y in xy]
    bases = [points[i] for i in _KNUCKLES]
    x, y = (sum(axis) / 4 for axis in zip(*bases))
    width = dist(bases[0], bases[-1])
    length = dist(points[0], points[9])
    size = max(width, length)
    if not 0 <= x <= 1 or size * aspect < .075 or length < .45 * size:
        return None
    upright = (points[0][1] - y) / size
    if upright < .35 or points[12][1] >= points[0][1] or dist(points[4], points[8]) < .32 * size:
        return None
    shape = [((a - x) / size, (b - y) / size) for a, b in points]
    fingers = [finger_extended(shape, i) for i in _KNUCKLES]
    if False in fingers or fingers.count(True) < 3:
        return None
    return _Palm(now, x, y, size, width >= .25 * size, tuple(a for a, _ in bases),
                 upright, all(fingers) and visible >= 18)


class PalmTrail:
    """Return signed horizontal travel only. Authorization stays in the recognizer."""

    def __init__(self):
        self._palms = deque(maxlen=96)
        self._motion = deque(maxlen=96)
        self._aspect = None

    def clear(self):
        self._palms.clear()
        self._motion.clear()

    def update(self, xy, now, aspect, pose, motion):
        if not isfinite(now) or not isfinite(aspect) or aspect <= 0:
            self.clear()
            return None
        if motion is not None and (not all(map(isfinite, motion)) or abs(motion.background_dx) > .013):
            self.clear()
            return None  # The whole scene moved, e.g. a camera pan.
        if aspect != self._aspect:
            self.clear()
            self._aspect = aspect
        palm = _palm(xy, now, aspect)
        return self._continuous(palm) or self._with_motion(palm, now, pose, motion)

    def _continuous(self, palm):
        """All four knuckles translate together on a nearly level path."""
        path = self._palms
        if palm is None:
            path.clear()
            return None
        if path:
            last = path[-1]
            if (not 0 < palm.time - last.time <= .215 or not .6 <= palm.size / last.size <= 1.7
                    or abs(palm.x - last.x) > .25 or abs(palm.y - last.y) > .11):
                path.clear()
        path.append(palm)
        while palm.time - path[0].time > 1.35:
            path.popleft()
        origin = path[0]
        dx = palm.x - origin.x
        distance = abs(dx)
        if (len(path) < 5 or palm.time - origin.time < .18
                or distance < max(.18, .65 * max(origin.size, palm.size))
                or abs(palm.y - origin.y) > .30 * distance):
            return None

        still, settled = True, False
        total = facing = clear = 0
        last = origin
        for point in path:
            step = abs(point.x - last.x)
            if step > .48 * distance or abs(point.y - origin.y) > .33 * distance:
                return None
            total += step
            facing += point.facing
            clear += point.clear
            still &= abs(point.x - origin.x) <= .13 * origin.size
            settled |= still and point.time - origin.time >= .14
            last = point
        if total > 1.18 * distance or facing < 2 or clear < .65 * len(path):
            return None
        if not settled:
            # A moving start needs a long sweep to or from the outer frame.
            # Mirror leftward travel so both directions share the same test.
            start = origin.x if dx > 0 else 1 - origin.x
            end = start + distance
            if distance < .24 or (end < .66 and (start > .22 or end < .42)):
                return None
        if not all(.54 < (b - a) / dx < 1.46 for a, b in zip(origin.knuckles, palm.knuckles)):
            return None
        return dx

    def _with_motion(self, palm, now, pose, motion):
        """Use pixels to support travel across blur, never to infer an open hand."""
        path = self._motion
        if motion is None or motion.speed > .18 or pose not in ("open", "edge", "neutral", "none"):
            path.clear()
            return None
        if path and not 0 < now - path[-1][0] <= .145:
            path.clear()
        if pose not in ("open", "edge"):
            palm = None
        path.append((now, palm, motion))
        while now - path[0][0] > 1.15:
            path.popleft()
        if (palm is None or palm.upright < .64 or not (palm.clear or palm.facing)
                or abs(motion.dx) < .006 or abs(motion.x - palm.x) >= max(.15, palm.size)
                or abs(motion.y - palm.y) > .28):
            return None

        # Walk back only through this stroke. Stop at a reversal, extended
        # pause, sudden jump to another object, or vertical movement.
        sign = 1 if motion.dx > 0 else -1
        if (palm.x - .5) * sign < .13 and not self._settled(palm, sign):
            return None
        previous_x = motion.x
        observed = forward = vertical = length = 0
        matches = clear = moving = pauses = 0
        for i, (time, hand, vector) in enumerate(reversed(path)):
            step = sign * vector.dx
            if step < -.012 or abs(vector.dy) > .055:
                break
            if step < .005:
                pauses += 1
                if pauses > 3:
                    break
            else:
                if abs(vector.x - previous_x) > .32 or abs(vector.y - motion.y) > .23:
                    break
                previous_x = vector.x
                moving += 1
            forward += step
            vertical += abs(vector.dy)
            length += vector.speed
            if hand and hand.upright > .64 and .65 < hand.size / palm.size < 1.55:
                travel = sign * (palm.x - hand.x)
                if travel < -.06:
                    break
                if (abs(palm.y - hand.y) < .09 and abs(hand.x - vector.x) < max(.14, hand.size)
                        and abs(hand.y - vector.y) < .25):
                    observed = max(observed, travel)
                    matches += 1
                    clear += hand.facing or hand.clear
            # Require four independent pose confirmations and agreement
            # between hand displacement, flow direction and object location.
            if (i >= 4 and now - time >= .18 and matches >= 4 and clear >= 2 and moving >= 4
                    and observed >= .11 and forward >= .20 and vertical <= .43 * forward
                    and forward >= .78 * length and step >= .005
                    and sign * (motion.x - vector.x) >= .21
                    and sign * (motion.x - .5) >= -.04 and sign * (vector.x - .5) <= .04):
                return sign * forward
        return None

    def _settled(self, palm, sign):
        # A hand just moving into the middle may be preparing to swipe
        # the other way. Look for a stationary starting pose first.
        start = None
        for time, hand, _ in self._motion:
            if not hand or hand.upright < .50 or (palm.x - hand.x) * sign < .14:
                start = None
            elif start is None or abs(start.x - hand.x) > .18 * hand.size:
                start = hand
            elif time - start.time >= .12:
                return True
        return False
