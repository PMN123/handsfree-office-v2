"""Phone-independent tilt, tap and swipe decoding. No GUI dependency."""
from dataclasses import dataclass
from math import copysign


def number(value, maximum):
    if type(value) not in (float, int) or not -maximum <= value <= maximum:
        raise ValueError("invalid number")
    return float(value)


def frame_seconds(data):
    dt = data.get("dt")
    return dt if type(dt) in (float, int) and .0005 <= dt <= .2 else 1 / 30


def swipe_direction(data):
    if "direction" in data:
        direction = data["direction"]
        if direction not in ("right", "left", "up", "down"):
            raise ValueError("invalid direction")
        return direction
    dx, dy = (number(data.get(k, 0), 1e6) for k in ("dx", "dy"))
    if dx == dy == 0:
        raise ValueError("missing direction")
    if abs(dx) >= abs(dy):
        return "right" if dx > 0 else "left"
    return "down" if dy > 0 else "up"


@dataclass
class Motion:
    """Keep filtering, relative movement and click debounce per connection."""

    x: float = 0.
    y: float = 0.
    remainder_x: float = 0.
    remainder_y: float = 0.
    last_click: float = -float("inf")
    last_frame: float = -float("inf")
    mode: str = ""

    def tap(self, now):
        if now - self.last_click < .1:
            return False
        self.last_click = now
        return True

    def step(self, data, now):
        """Return integer pixels and input readings, retaining fractional pixels."""
        mode = data["kind"]
        dt = frame_seconds(data)
        if mode == "tilt_angles":
            raw_x = number(data.get("roll_deg", data.get("roll")), 180)
            raw_y = number(data.get("pitch_deg", data.get("pitch")), 180)
            alpha, dead_zone, limit = .2, 10, 16
        else:  # Legacy normalized velocity uses an upward-positive Y axis.
            raw_x = number(data.get("vx"), 1)
            raw_y = -number(data.get("vy"), 1)
            dt = max(.005, min(.05, dt))
            alpha, dead_zone, limit = .35, .03, 24

        if mode != self.mode or now - self.last_frame > .2:
            self.x = self.y = self.remainder_x = self.remainder_y = 0.
        self.last_frame, self.mode = now, mode
        # Approximately equal settling time at 30 Hz and 60 Hz.
        alpha = 1 - (1 - alpha) ** (dt * 60)
        self.x += alpha * (raw_x - self.x)
        self.y += alpha * (raw_y - self.y)

        def delta(filtered, remainder):
            if abs(filtered) <= dead_zone:
                return 0, 0.
            if mode == "tilt_angles":
                scale = min(1, (abs(filtered) - dead_zone) / (25 - dead_zone))
                speed = copysign(120 + 400 * scale**2, filtered)
            else:
                speed = filtered * 1800
            pixels = min(limit, max(-limit, speed * dt + remainder))
            return int(pixels), pixels - int(pixels)

        x, y = self.x, self.y
        if mode == "tilt_angles":
            if abs(x) >= abs(y):
                y = 0.
            else:
                x = 0.
        dx, self.remainder_x = delta(x, self.remainder_x)
        dy, self.remainder_y = delta(y, self.remainder_y)
        return dx, dy, raw_x, raw_y
