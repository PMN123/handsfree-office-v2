"""Synthetic MediaPipe-format hands for headless gesture playback and tests."""
import math

# Finger order is index, middle, ring, little. A neutral pose is intentionally
# unassigned so it can safely separate two actions in a replay.
_EXTENDED = {
    "neutral": "0100",
    "index": "1000",
    "pinky": "0001",
    "tabs": "1100",
    "zoom": "1110",
    "open": "1111",
    "fist": "0000",
    "thumb_up": "0000",
    "pinch": "0111",
}


def hand(pose, x=0.5, y=0.5, size=0.16, *, aspect_ratio=1.0, angle=0,
         mirror=False, pinch=None):
    """Return 21 normalized (x, y) pairs, or None for no hand.

    x/y position the palm. Size is wrist-to-middle-knuckle length relative to
    frame height, angle is in degrees, and pinch is measured in palm lengths.
    """
    if pose == "none":
        return None
    points = [(0, .55), (-.32, .36), (-.55, .15), (-.75, -.04), (-.92, -.22)]
    knuckles = [(-.32, -.32, .88), (-.09, -.45, 1), (.15, -.41, .92), (.38, -.29, .71)]
    for extended, (bx, by, length) in zip(_EXTENDED[pose], knuckles):
        points.append((bx, by))
        if extended == "1":
            for fraction in (.45, .75, 1.0):
                points.append((bx * (1 + .45 * fraction), by - length * fraction))
        else:
            points.extend([(bx, by - .23), (bx - .04, by), (bx - .05, by + .22)])
    if pose == "fist":
        points[2:5] = [(-.47, .16), (-.32, .05), (-.07, -.04)]
    if pose == "thumb_up":
        points[2:5] = [(-.52, -.11), (-.63, -.60), (-.66, -1)]
    if pose == "pinch":
        points[6:9] = [(-.55, -.64), (-.75, -.55), (-.77, -.34)]
        points[3] = (-.72, -.03)
        if pinch is None:
            pinch = .06
    if pinch is not None:
        points[4] = (points[8][0], points[8][1] + pinch)
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    flip = -1 if mirror else 1
    return tuple((x + flip * size * (c * px - s * py) / aspect_ratio,
                  y + size * (s * px + c * py)) for px, py in points)
