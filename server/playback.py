"""Recorded RGB video as camera input. File paths are local CLI arguments only."""
import logging
from contextlib import closing
from math import isfinite
from pathlib import Path
from time import monotonic

from gestures import CameraGestureEngine, HandTracker, MotionTracker, track_frame

log = logging.getLogger(__name__)


def frames(filename, *, mirror=True, stop=None, motion=None):
    """Decode once, without audio. A stop event also enables real-time pacing.

    Use presentation times, not inference speed, for holds and velocity. Fall
    back to nominal FPS when a decoder doesn't provide increasing timestamps.
    """
    import cv2

    path = Path(filename).expanduser().resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in {
        ".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".gif", ".ogv",
    }:
        raise ValueError("Expected a local video file")
    camera = cv2.VideoCapture(str(path))
    try:
        if not camera.isOpened():
            raise ValueError(f"Could not open {path.name}")
        fps = camera.get(cv2.CAP_PROP_FPS)
        if not isfinite(fps) or not 0 < fps <= 500:
            fps = 30.
        with closing(HandTracker()) as tracker:
            first = previous = None
            while stop is None or not stop.is_set():
                ok, bgr = camera.read()
                if not ok:
                    if previous is None:
                        raise ValueError(f"No decodable frames in {path.name}")
                    break
                pts = camera.get(cv2.CAP_PROP_POS_MSEC) / 1000
                if previous is None:
                    first = pts if isfinite(pts) else 0
                    start = monotonic()
                    seconds = 0.
                else:
                    seconds = pts - first
                    if not isfinite(seconds) or seconds <= previous:
                        seconds = previous + 1 / fps
                previous = seconds
                if stop is not None:
                    delay = start + seconds - monotonic()
                    if delay < -max(.05, 1 / fps):
                        # Drop late frames before inference in real-time mode.
                        # Never let an overloaded decoder replay a backlog.
                        continue
                    if stop.wait(max(0., delay)):
                        break
                points, aspect = track_frame(cv2, tracker, bgr, mirror=mirror,
                                             timestamp=seconds, motion=motion)
                yield seconds, points, aspect
    finally:
        camera.release()


class MockCamera(CameraGestureEngine):
    """Feed a recording through the same threaded observer used by the webcam."""

    def __init__(self, *args, filename, **kwargs):
        super().__init__(*args, **kwargs)
        self.filename = filename
        self._clip_start = None

    @property
    def position(self):
        """Most recent observed media time, independent of model startup cost."""
        if self._clip_start is None or self._observation_time is None:
            return 0.
        return self._observation_time - self._clip_start

    def _capture(self, run):
        try:
            start = None
            motion = MotionTracker() if "open" in self.enabled else None
            for seconds, points, aspect in frames(self.filename, stop=run.stop, motion=motion):
                if run.stop.is_set():
                    return
                if start is None:
                    start = self._clip_start = monotonic() - seconds
                run.publish((start + seconds, points, aspect, motion.sample if motion else None))
            run.finished = True
        except Exception as exc:  # noqa: BLE001 - retire the worker even on native decoder errors
            log.warning("Video input unavailable (%s)", type(exc).__name__)
        finally:
            run.publish(None)
