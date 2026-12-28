"""Optional webcam adapter for the headless gesture recognizer."""
import logging
import queue
import sys
import threading
import time
from contextlib import ExitStack
from pathlib import Path

if __package__:
    from .optical_flow import MotionTracker
    from .recognizer import GESTURE_OPTIONS, GestureRecognizer
else:
    from optical_flow import MotionTracker
    from recognizer import GESTURE_OPTIONS, GestureRecognizer

log = logging.getLogger(__name__)
HAND_MODEL = Path(__file__).resolve().parent / "models" / "hand_landmarker.task"
_camera_lock = threading.Lock()
_open_cameras = set()


class HandTracker:
    """Run one local MediaPipe tracker on consecutive RGB frames."""

    def __init__(self):
        import mediapipe as mp

        self._mp = mp
        self._last_ms = -1
        self._video = HAND_MODEL.is_file() and hasattr(mp, "tasks")
        if self._video:
            vision = mp.tasks.vision
            options = vision.HandLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_path=str(HAND_MODEL)),
                running_mode=vision.RunningMode.VIDEO,
                num_hands=1,
                min_hand_detection_confidence=.6,
                min_tracking_confidence=.6,
            )
            self._tracker = vision.HandLandmarker.create_from_options(options)
        elif hasattr(mp, "solutions"):
            # Older installations bundled their own graph and model weights.
            self._tracker = mp.solutions.hands.Hands(
                model_complexity=0, max_num_hands=1,
                min_detection_confidence=.6, min_tracking_confidence=.6)
        else:
            raise FileNotFoundError(f"Missing hand tracking model: {HAND_MODEL}")

    def process(self, rgb, *, timestamp=None):
        """Return 21 normalized (x, y) pairs or None if no hand was found."""
        if self._video:
            image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
            # Even consecutive in-memory test frames must have distinct times.
            clock_ms = time.monotonic_ns() // 1_000_000 if timestamp is None else round(timestamp * 1000)
            self._last_ms = max(self._last_ms + 1, clock_ms)
            found = self._tracker.detect_for_video(image, self._last_ms).hand_landmarks
            points = found[0] if found else None
        else:
            found = self._tracker.process(rgb).multi_hand_landmarks
            points = found[0].landmark if found else None
        return tuple((p.x, p.y) for p in points) if points else None

    def close(self):
        self._tracker.close()


def track_frame(cv2, tracker, bgr, *, mirror=True, timestamp=None, motion=None):
    """Same image preparation for webcam, file camera and offline scores."""
    height, width = bgr.shape[:2]
    rgb = cv2.cvtColor(cv2.flip(bgr, 1) if mirror else bgr, cv2.COLOR_BGR2RGB)
    points = tracker.process(rgb) if timestamp is None else tracker.process(rgb, timestamp=timestamp)
    if motion is not None:
        motion.update(cv2, bgr, mirror)
    return points, width / height


def _load_backend():
    # The server, voice and tilt controls can all run without camera packages.
    import cv2
    return cv2, HandTracker


class _Session:
    """Per-start state. Never clear a stop event a blocked driver may still use."""

    def __init__(self):
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.active = False
        self.finished = False
        self.frames = queue.Queue(maxsize=1)
        self.threads = []

    def publish(self, sample):
        while not self.stop.is_set():
            try:
                self.frames.put(sample, timeout=.05)
                return
            except queue.Full:
                continue


class CameraGestureEngine:
    """Own a camera only while enabled. All callbacks run on a worker thread.

    start() waits for the first processed frame, not a detected hand. Optional
    on_frame receives (normalized_pairs_or_None, aspect_ratio, pose), never an
    image. The observer can cancel a held switcher even if a driver blocks.
    """

    START_TIMEOUT = 8.0
    STOP_TIMEOUT = .6
    STALL_TIMEOUT = 1.25

    def __init__(self, on_action, camera_index=0, on_error=None, on_frame=None,
                 *, point_scroll=False, enabled=GESTURE_OPTIONS, require_fist=False):
        self.on_action = on_action
        self.camera_index = camera_index
        self.on_error = on_error
        self.on_frame = on_frame
        self.point_scroll = point_scroll
        self.enabled = enabled
        self.require_fist = require_fist
        self.guard = "locked" if require_fist else "off"
        self._lock = threading.Lock()
        self._session = None
        self._aborted = False
        self._observation_time = None

    def interrupt(self):
        """Retire this engine immediately, even if start is still queued."""
        with self._lock:
            self._aborted = True
            if self._session:
                self._session.stop.set()
                self._session.ready.set()

    def start(self):
        with self._lock:
            if self._aborted:
                return False
            run = self._session
            if run is None or not any(t.is_alive() for t in run.threads):
                self._session = run = _Session()
                for task in (self._observe, self._capture):
                    thread = threading.Thread(target=task, args=(run,), daemon=True,
                                              name=f"HandsFree{task.__name__}")
                    run.threads.append(thread)
                    thread.start()
            elif run.stop.is_set():
                return False  # old driver hasn't released the camera yet
        if not run.ready.wait(self.START_TIMEOUT):
            run.stop.set()
            return False
        # A single-frame recording may have ended before this waiter woke.
        return run.active and (run.finished or not run.stop.is_set())

    def stop(self):
        with self._lock:
            run = self._session
            if run is None:
                return
            run.stop.set()
            run.ready.set()
        deadline = time.monotonic() + self.STOP_TIMEOUT
        for thread in run.threads:
            if thread is not threading.current_thread():
                thread.join(timeout=max(0, deadline - time.monotonic()))

    def _capture(self, run):
        # The server creates a new engine on every toggle. A previous native
        # read may still be unwinding after stop() returned.
        index = self.camera_index
        with _camera_lock:
            if index in _open_cameras:
                run.publish(None)
                return
            _open_cameras.add(index)
        try:
            cv2, tracker = _load_backend()
            if run.stop.is_set():
                return
            with ExitStack() as cleanup:
                hands = tracker()
                cleanup.callback(hands.close)
                if run.stop.is_set():
                    return
                # On Windows use DirectShow for faster single-camera startup.
                backend = (cv2.CAP_DSHOW,) if sys.platform == "win32" else ()
                cap = cv2.VideoCapture(index, *backend)
                cleanup.callback(cap.release)
                if not cap.isOpened():
                    return
                cap.set(cv2.CAP_PROP_FPS, 30)
                motion = MotionTracker() if "open" in self.enabled else None
                failures = 0
                while not run.stop.is_set():
                    ok, frame = cap.read()
                    if run.stop.is_set():
                        return
                    if not ok or frame is None:
                        failures += 1
                        if failures >= 15:
                            return
                        run.stop.wait(.03)
                        continue
                    failures = 0
                    captured = time.monotonic()
                    points, aspect = track_frame(cv2, hands, frame, motion=motion)
                    run.publish((captured, points, aspect, motion.sample if motion else None))
        except Exception as exc:  # noqa: BLE001 - a native driver must always release its device
            log.warning("Camera pipeline unavailable (%s)", type(exc).__name__)
        finally:
            with _camera_lock:
                _open_cameras.discard(index)
            run.publish(None)

    def _observe(self, run):
        recognizer = GestureRecognizer(point_scroll=self.point_scroll, enabled=self.enabled,
                                       require_fist=self.require_fist)
        last_frame = None
        try:
            while not run.stop.is_set():
                try:
                    frame = run.frames.get(timeout=.05)
                except queue.Empty:
                    frame = ()
                if frame is None or run.stop.is_set():
                    break
                now = time.monotonic()
                if not frame or now - frame[0] > .25:
                    # Empty reads and stale inference both count as a stall.
                    # Never synthesize webcam samples for display resets.
                    if last_frame is not None:
                        if now - last_frame > .25 and recognizer.pose != "none":
                            for action in recognizer.update(None, now):
                                self.on_action(action)
                        if now - last_frame > self.STALL_TIMEOUT:
                            log.warning("Tracking stopped after %.2f s without a fresh frame", now - last_frame)
                            break
                    continue
                captured, points, aspect, motion = frame
                last_frame = self._observation_time = captured
                actions = recognizer.update(points, last_frame, aspect_ratio=aspect, motion=motion)
                self.guard = recognizer.guard
                if not run.active:
                    run.active = True
                    run.ready.set()
                for action in actions:
                    self.on_action(action)
                if self.on_frame is not None:
                    self.on_frame(points, aspect, recognizer.pose)
        except Exception as exc:  # noqa: BLE001 - callback failures must release the switcher
            log.warning("Camera observer unavailable (%s)", type(exc).__name__)
        finally:
            failed = run.active and not run.stop.is_set()
            run.stop.set()
            run.ready.set()
            try:
                for action in recognizer.reset():
                    self.on_action(action)
            finally:
                if failed and self.on_error is not None:
                    self.on_error("playback_finished" if run.finished else "camera_unavailable")
