"""One desktop, one paired phone, one owner of the optional webcam."""
import asyncio
import logging
import secrets
from collections import Counter, deque
from datetime import datetime
from functools import partial
from time import monotonic

from actions import DesktopActions
from gestures import CameraGestureEngine
from motion import Motion, swipe_direction
from nlu import (
    EXPLICIT_ONLY,
    OllamaUnavailable,
    local_route,
    ollama_route,
    validate_and_normalize_plan,
)
from recognizer import GESTURE_OPTIONS

log = logging.getLogger(__name__)


def success(result, **extra):
    return {"ok": True, "result": result, **extra}


def error(reason):
    return {"ok": False, "error": reason}


def pairing_code():
    return f"{secrets.randbelow(1_000_000):06d}"


class Controller:
    def __init__(self, *, live=False, camera_index=0, ollama=False,
                 camera_factory=CameraGestureEngine, actions=None, mock_camera=None,
                 point_scroll=False):
        self.actions = actions or DesktopActions(live=live)
        self.preview = not self.actions.live
        self.use_ollama = ollama
        if mock_camera:
            if not self.preview:
                raise ValueError("Video playback requires preview mode")
            from playback import MockCamera
            camera_factory = partial(MockCamera, filename=mock_camera)
        self.mock_camera = mock_camera
        self.point_scroll = point_scroll
        self.enabled = GESTURE_OPTIONS
        self.camera_counts = Counter()
        self.camera_factory = camera_factory
        self.camera_index = camera_index
        self.require_fist = False
        self.code = pairing_code()
        self.failed = deque()
        self.phone = self.camera_owner = self.engine = None
        self.camera = "off"
        self.frame = None
        self.frame_at = -float("inf")
        self.sample_times = deque(maxlen=120)
        self.camera_lock = asyncio.Lock()
        self.action_lock = asyncio.Lock()
        self.activity = deque(maxlen=6)
        self.motion = Motion()
        self.tilt = None
        self.pointer = [.5, .5]
        self.sequence = 0
        self.tasks = set()
        self.routing = None
        self.stopping = False

    def record(self, name):
        # Only known status identifiers go to the display, never speech payloads.
        self.sequence += 1
        self.activity.appendleft({"id": self.sequence, "action": name,
                                  "time": datetime.now().strftime("%H:%M:%S")})

    def pair(self, owner, data):
        now = monotonic()
        while self.failed and now - self.failed[0] >= 30:
            self.failed.popleft()
        if len(self.failed) >= 5:
            return error("pairing_limited")
        code = data.get("code") if isinstance(data, dict) else None
        if (not isinstance(code, str) or not code.isascii() or data.get("type") != "hello"
                or not secrets.compare_digest(code, self.code)):
            self.failed.append(now)
            return error("pairing_failed")
        if self.phone is not None or self.camera_owner is not None:
            return error("controller_busy")
        self.phone = owner
        self.stopping = False
        self.actions.cancelled.clear()
        self.failed.clear()
        self.motion = Motion()
        self.pointer = [.5, .5]
        self.record("connected")
        ack = {"ok": True, "type": "hello_ack", "protocol": 2, "preview": self.preview}
        if self.mock_camera:
            ack["mock_camera"] = True
        return ack

    async def _invoke(self, method, *args):
        if self.preview:
            return method(*args)
        return await asyncio.to_thread(method, *args)

    def interrupt(self, owner):
        """Stop a pending operation without waiting for the dispatch lock."""
        if owner is self.camera_owner and self.engine:
            self.camera = "stopping"
            self.engine.interrupt()
        if owner is self.phone:
            self.stopping = True
            self.actions.cancelled.set()
            if self.routing:
                self.routing.cancel()

    async def detach(self, owner):
        self.interrupt(owner)
        if owner is self.camera_owner:
            await self.stop_camera()
        if owner is self.phone:
            async with self.action_lock:
                if owner is not self.phone:
                    return
                try:
                    await self._invoke(self.actions.reset)
                finally:
                    self.phone = self.tilt = None
                    self.record("disconnected")

    def _spawn(self, coro):
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def _frame(self, engine, points, aspect, pose, guard="off"):
        if self.engine is engine and self.camera == "on":
            # Measure the local observation rate, including frames without a
            # hand. Browser refresh rate and a camera's advertised FPS can differ.
            self.frame_at = monotonic()
            self.sample_times.append(self.frame_at)
            while self.sample_times[0] < self.frame_at - 1.5:
                self.sample_times.popleft()
            duration = self.frame_at - self.sample_times[0]
            fps = round((len(self.sample_times) - 1) / duration) if duration >= .75 else None
            self.frame = {"points": points, "aspect": aspect, "pose": pose, "fps": fps, "guard": guard}

    async def _notify(self, owner, result):
        if owner is self.phone and not owner.closed:
            try:
                await owner.send_json(result)
            except (ConnectionError, RuntimeError):
                pass

    async def _lost(self, engine, reason="camera_unavailable"):
        # Wait for the first-frame handshake before reporting a short file's
        # end. Only the task that retires this exact engine may notify the phone.
        async with self.camera_lock:
            if self.engine is not engine:
                return
            owner = self.camera_owner
            await self._stop()
            self.record("gestures_off")
        if reason == "playback_finished":
            self.record(reason)
            await self._notify(owner, success("gestures_off"))
            return
        self.record("gestures_unavailable")
        await self._notify(owner, {**error("camera_unavailable"), "result": "gestures_unavailable"})

    async def _camera_action(self, engine, action, observed):
        async with self.action_lock:
            if self.engine is not engine or self.camera != "on" or self.camera_owner.closed:
                return
            owner = self.camera_owner
            # Slow app launches can hold the input lock for seconds. A delayed
            # click would hit a different window. Never replay that backlog.
            if monotonic() - observed > .25:
                if self.actions.switching:
                    action = "app_switcher_cancel"
                else:
                    return
            try:
                if action == "click" and not self.motion.tap(monotonic()):
                    return
                result = await self._invoke(self.actions.gesture, action)
            except Exception as exc:  # noqa: BLE001 - release native input on any driver failure
                log.warning("Camera input stopped (%s)", type(exc).__name__)
                self._spawn(self._lost(engine))
                return
            if action == result or result == "opened_browser":
                self.camera_counts[action] += 1
            self.record(result)
        await self._notify(owner, success(result, type="camera_action"))

    async def start_camera(self, owner):
        async with self.camera_lock:
            if owner.closed or (self.phone is not None and owner is not self.phone):
                return "controller_busy"
            if owner is not self.phone and not self.preview:
                return "preview_only"
            if self.camera_owner is not None:
                return "gestures_on" if owner is self.camera_owner else "controller_busy"
            loop = asyncio.get_running_loop()

            def callback(fn, *args):
                if not loop.is_closed():
                    loop.call_soon_threadsafe(lambda: self._spawn(fn(engine, *args)))

            self.camera_counts.clear()
            engine = self.camera_factory(
                enabled=self.enabled, require_fist=self.require_fist,
                on_action=lambda action: callback(self._camera_action, action, monotonic()),
                camera_index=self.camera_index,
                on_error=lambda reason: callback(self._lost, reason),
                point_scroll=self.point_scroll,
                on_frame=lambda *frame: loop.call_soon_threadsafe(self._frame, engine, *frame, engine.guard),
            )
            self.camera_owner, self.engine, self.camera = owner, engine, "starting"
            try:
                started = await asyncio.to_thread(engine.start)
            except Exception as exc:  # noqa: BLE001 - a native camera is optional
                log.warning("Camera startup failed (%s)", type(exc).__name__)
                started = False
            if self.camera == "stopping" or owner.closed:
                await self._stop()
                return "gestures_off"
            if started:
                self.camera = "on"
                self.record("gestures_on")
                return "gestures_on"
            await self._stop()
            self.record("gestures_unavailable")
            return "gestures_unavailable"

    async def _stop(self):
        engine, self.engine = self.engine, None
        self.frame, self.camera = None, "off"
        self.sample_times.clear()
        try:
            async with self.action_lock:
                if self.actions.switching:
                    await self._invoke(self.actions.gesture, "app_switcher_cancel")
        finally:
            try:
                if engine:
                    await asyncio.to_thread(engine.stop)
            finally:
                self.camera_owner = None

    async def stop_camera(self):
        if self.camera == "starting":
            self.camera = "stopping"
            self.engine.interrupt()
        async with self.camera_lock:
            if self.engine:
                await self._stop()
                self.record("gestures_off")
            return "gestures_off"

    async def end_session(self):
        # Local emergency stop also invalidates any phone's backoff credentials.
        old = self.code
        while self.code == old:
            self.code = pairing_code()
        self.failed.clear()
        phone = self.phone
        if phone is not None:
            self.interrupt(phone)
        await self.stop_camera()
        if phone is not None:
            await self.detach(phone)
            await phone.close(code=1000, message=b"session_ended")
        self.camera_counts.clear()
        self.record("session_ended")

    async def _command(self, owner, text):
        if not isinstance(text, str) or not 0 < len(text.strip()) <= 2048:
            self.actions.pending_send = None
            return error("invalid_command")
        if text.lower().strip(" .!?") == "confirm send":
            intent, slots, via = "confirm_send", {}, "regex"
        else:
            intent, slots, via = local_route(text)
        if not intent:
            self.actions.pending_send = None
            if not self.use_ollama or via == "cancelled":
                return error("command_not_recognized")
            try:
                self.routing = asyncio.create_task(asyncio.to_thread(ollama_route, text))
                proposed = await self.routing
                plan, reason = validate_and_normalize_plan(proposed)
                if reason or not plan or plan[0] in EXPLICIT_ONLY:
                    return error("command_not_recognized")
                (intent, slots), via = plan, "llm"
            except asyncio.CancelledError:
                if self.stopping:
                    return error("interrupted")
                raise
            except OllamaUnavailable:
                return error("nlu_failed:llm_unavailable")
            except (ValueError, TypeError, KeyError, AttributeError, RuntimeError):
                return error("nlu_failed:llm_error")
            finally:
                self.routing = None
        async with self.action_lock:
            if owner is not self.phone or owner.closed or self.stopping:
                return error("interrupted" if self.stopping else "disconnected")
            result = await self._invoke(self.actions.command, intent, slots)
            self.record(result)
            return success(result, via=via)

    async def dispatch(self, owner, data):
        if owner is not self.phone or owner.closed:
            return error("pairing_failed")
        if not isinstance(data, dict):
            return error("bad_json")
        if self.stopping and not (data.get("type") == "gesture" and data.get("kind") == "stop_all"):
            return error("interrupted")
        try:
            if data.get("type") == "command":
                return await self._command(owner, data.get("text"))
            if data.get("type") != "gesture":
                return error("unknown_type")
            kind = data.get("kind")
            if kind == "stop_all":
                await self.stop_camera()
                async with self.action_lock:
                    if owner is not self.phone:
                        return error("disconnected")
                    await self._invoke(self.actions.reset)
                    self.motion, self.tilt, self.pointer = Motion(), None, [.5, .5]
                    self.actions.cancelled.clear()
                    self.stopping = False
                    self.record("inputs_stopped")
                    return success("inputs_stopped")
            if kind == "gestures_toggle":
                if type(data.get("enabled")) is not bool:
                    return error("invalid_gesture")
                status = await (self.start_camera(owner) if data["enabled"] else self.stop_camera())
                # The studio can change options between starts, including while
                # paired. Report them with the successful start, never per frame.
                if status == "gestures_on" and (self.require_fist or self.point_scroll or self.enabled != GESTURE_OPTIONS):
                    return success(status, require_fist=self.require_fist, point_scroll=self.point_scroll,
                                   enabled_count=len(self.enabled))
                return success(status)
            async with self.action_lock:
                if owner is not self.phone or owner.closed or self.stopping:
                    return error("interrupted" if self.stopping else "disconnected")
                if kind == "motion_started":
                    self.motion = Motion()
                    self.pointer, self.tilt = [.5, .5], None
                    result = "motion_started"
                elif kind in ("tilt_angles", "tilt_vector"):
                    now = monotonic()
                    dx, dy, roll, pitch = self.motion.step(data, now)
                    await self._invoke(self.actions.move, dx, dy)
                    self.tilt = [round(roll, 1), round(pitch, 1)]
                    self.pointer = [min(.985, max(.015, c + d / size))
                                    for c, d, size in zip(self.pointer, (dx, dy), (900, 540))]
                    return success("tilt_angles_ok" if kind == "tilt_angles" else "tilt_ok")
                elif kind == "tap":
                    if not self.motion.tap(monotonic()):
                        return success("click_ignored")
                    action = await self._invoke(self.actions.gesture, "click")
                    result = "click_ok" if action == "click" else action
                elif kind == "swipe":
                    action = {"left": "history_back", "right": "history_forward",
                              "up": "scroll_up", "down": "scroll_down"}[swipe_direction(data)]
                    result = await self._invoke(self.actions.gesture, action)
                else:
                    return error("invalid_gesture")
                self.record(result)
                return success(result)
        except ValueError:
            return error("invalid_command" if data.get("type") == "command" else "invalid_gesture")
        except Exception as exc:  # noqa: BLE001 - shield the socket from OS adapter errors
            log.warning("Desktop action failed (%s)", type(exc).__name__)
            return error("action_failed")
