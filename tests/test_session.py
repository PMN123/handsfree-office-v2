"""Exercise the actual loopback WebSocket endpoints. No display, camera or phone."""
import asyncio
import ssl
import sys
from pathlib import Path
from threading import Event
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from aiohttp import (
    ClientSession,
    Fingerprint,
    ServerFingerprintMismatch,
    WSMsgType,
    WSServerHandshakeError,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))

from identity import create_identity
from panel import panel_app
from session import Controller

from server import listen, phone_app


def gesture(kind, **extra):
    return {"type": "gesture", "kind": kind, **extra}


class Camera:
    def __init__(self, on_action, on_error, on_frame, camera_index, point_scroll, enabled, require_fist):
        self.require_fist = require_fist
        self.guard = "locked" if require_fist else "off"
        self.emit = on_action
        self.lose = on_error
        self.frame = on_frame
        self.index = camera_index
        self.point = point_scroll
        self.enabled = enabled
        self.started = Event()
        self.stopped = Event()
        self.blocked = False
        self.available = True
        self.early_finish = False

    def start(self):
        self.started.set()
        if self.early_finish:
            self.lose("playback_finished")
            self.lose("playback_finished")
        if self.blocked:
            self.stopped.wait(4)
        return self.available and not self.stopped.is_set()

    def interrupt(self):
        self.stopped.set()

    stop = interrupt


class Loopback(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.slow = self.broken = self.early_finish = False

        def create(**kwargs):
            self.camera = Camera(**kwargs)
            self.camera.blocked = self.slow
            self.camera.early_finish = self.early_finish
            self.camera.available = not self.broken
            return self.camera

        self.controller = ctrl = Controller(camera_factory=create, camera_index=2)
        ctrl.code = "000123"
        self.client = await self.enterAsyncContext(ClientSession())
        self.identity = create_identity([])
        self.pin = Fingerprint(bytes.fromhex(self.identity.fingerprint))
        port = await self.enterAsyncContext(listen(phone_app(ctrl), "127.0.0.1", 0, tls=self.identity.context))
        self.url = f"wss://127.0.0.1:{port}"
        panel = panel_app(ctrl, [], False, self.identity.fingerprint)
        port = await self.enterAsyncContext(listen(panel, "127.0.0.1", 0))
        self.origin = f"http://127.0.0.1:{port}"

    async def connect(self):
        phone = await self.enterAsyncContext(self.client.ws_connect(self.url, ssl=self.pin))
        self.assertEqual(await phone.receive_json(timeout=2), {
            "type": "hello", "from": "server", "ok": True, "protocol": 2,
            "preview": True, "pairing_required": True,
        })
        return phone

    async def paired(self):
        self.phone = await self.connect()
        self.assertEqual(await self.send({"type": "hello", "code": self.controller.code}),
                         {"type": "hello_ack", "protocol": 2, "ok": True, "preview": True})
        return self.phone

    async def send(self, data):
        await self.phone.send_json(data)
        return await self.phone.receive_json(timeout=2)

    async def command(self, text):
        return await self.send({"type": "command", "text": text})

    async def result(self, kind, **extra):
        response = await self.send(gesture(kind, **extra))
        self.assertTrue(response["ok"], response)
        return response["result"]

    async def panel(self):
        return await self.enterAsyncContext(self.client.ws_connect(
            self.origin + "/session", origin=self.origin))

    async def until(self, condition):
        async with asyncio.timeout(1.5):
            while not condition():
                await asyncio.sleep(.005)

    async def test_connection_requires_a_string_code_and_limits_bad_attempts(self):
        for data in [gesture("tap"), {"type": "hello", "code": 123},
                     {"code": self.controller.code}, None, {"type": "hello", "code": "０00123"}]:
            self.phone = await self.connect()
            self.assertEqual((await self.send(data))["error"], "pairing_failed")
            self.assertEqual((await self.phone.receive(timeout=1)).data, 1008)
        self.phone = await self.connect()
        self.assertEqual((await self.send({"type": "hello", "code": "000123"}))["error"], "pairing_limited")
        self.assertFalse(self.controller.activity)
        self.controller.failed = type(self.controller.failed)(t-31 for t in self.controller.failed)
        await self.paired()

    async def test_only_one_controller_no_code_while_paired(self):
        await self.paired()
        second = await self.connect()
        await second.send_json({"type": "hello", "code": "000123"})
        self.assertEqual((await second.receive_json(timeout=1))["error"], "controller_busy")
        panel = await self.panel()
        view = await panel.receive_json(timeout=1)
        self.assertTrue(view["paired"])
        self.assertIsNone(view["code"])
        self.assertEqual(await self.result("tap"), "click_ok")

    async def test_studio_and_tls_agree_and_a_changed_identity_is_rejected(self):
        panel = await self.panel()
        actual = (await panel.receive_json(timeout=2))["fingerprint"]
        self.assertEqual(actual, self.identity.fingerprint)
        self.assertRegex(actual, r"^[0-9A-F]{64}$")
        self.assertEqual(self.identity.computer_id.replace(" ", ""), actual[:16])
        other = create_identity([])
        self.assertNotEqual(other.fingerprint, actual)
        with self.assertRaises(ServerFingerprintMismatch):
            await self.client.ws_connect(self.url, ssl=Fingerprint(bytes.fromhex(other.fingerprint)))
        self.assertIsNone(self.controller.phone)
        await self.paired()

    async def test_certificate_covers_simulators_and_configured_ips_only(self):
        identity = create_identity(["192.168.1.40"])
        async with listen(phone_app(self.controller), "127.0.0.1", 0, tls=identity.context) as port:
            pem = await asyncio.to_thread(ssl.get_server_certificate, ("127.0.0.1", port))
            context = ssl.create_default_context(cadata=pem)
            for ip in ["127.0.0.1", "10.0.2.2", "192.168.1.40"]:
                _, writer = await asyncio.open_connection("127.0.0.1", port, ssl=context, server_hostname=ip)
                self.assertIn(writer.get_extra_info("ssl_object").version(), ["TLSv1.2", "TLSv1.3"])
                writer.close()
                await writer.wait_closed()
            with self.assertRaises(ssl.SSLCertVerificationError):
                await asyncio.open_connection("127.0.0.1", port, ssl=context, server_hostname="192.168.1.41")

    async def test_unencrypted_controller_listener_refuses_connections(self):
        port = await self.enterAsyncContext(listen(phone_app(self.controller), "127.0.0.1", 0))
        with self.assertRaises(WSServerHandshakeError) as error:
            await self.client.ws_connect(f"ws://127.0.0.1:{port}")
        self.assertEqual(error.exception.status, 403)
        self.assertIsNone(self.controller.phone)

    async def test_origin_host_and_static_routes(self):
        for url, origin in ((self.url, self.origin), (self.origin+"/session", None),
                            (self.origin+"/session", "https://example.org")):
            with self.assertRaises(WSServerHandshakeError) as e:
                await self.client.ws_connect(url, origin=origin, ssl=self.pin if url == self.url else True)
            self.assertEqual(e.exception.status, 403)
        async with self.client.get(self.origin, headers={"Host": "example.org"}) as r:
            self.assertEqual(r.status, 403)
        async with self.client.get(self.origin+"/server.py") as r:
            self.assertEqual(r.status, 404)
        for asset in ("/demo.mp4", "/swipes.mp4"):
            async with self.client.get(self.origin+asset, headers={"Range": "bytes=0-35"}) as r:
                self.assertEqual(r.status, 206)
                self.assertEqual(len(await r.read()), 36)
                self.assertEqual(r.headers["Content-Type"], "video/mp4")

    async def test_bad_messages_leave_session_usable(self):
        p = await self.paired()
        await p.send_str("{")
        self.assertEqual((await p.receive_json(timeout=1))["error"], "bad_json")
        await p.send_bytes(b"abc")
        self.assertEqual((await p.receive_json(timeout=1))["error"], "bad_json")
        for data in ([], {}, gesture("unknown"), gesture("gestures_toggle", enabled=1),
                     gesture("tilt_angles", roll_deg=1, pitch_deg=None),
                     gesture("swipe", direction="diagonal"), {"type": "command", "text": " "},
                     {"type": "command", "text": ["invalid"]}):
            self.assertFalse((await self.send(data))["ok"])
        self.assertEqual(await self.result("motion_started"), "motion_started")
        self.assertEqual(await self.result("swipe", dx=5, dy=2), "history_forward")

    async def test_disconnect_resets_debounce_tilt_history_and_confirmation(self):
        p = await self.paired()
        for _ in range(4):
            await self.result("tilt_angles", roll_deg=24, pitch_deg=5, dt=.02)
        self.assertGreater(self.controller.pointer[0], .5)
        self.assertEqual(self.controller.pointer[1], .5)
        self.assertEqual((await self.command("next slide"))["result"], "next_slide")
        self.assertEqual((await self.command("send email"))["result"], "say_confirm_send")
        await p.close()
        await self.until(lambda: self.controller.phone is None)
        await self.paired()
        self.assertEqual(self.controller.pointer, [.5, .5])
        self.assertIsNone(self.controller.tilt)
        self.assertEqual((await self.command("confirm send"))["result"], "nothing_to_confirm")
        self.assertIsNone(self.controller.actions.last)
        self.assertEqual(await self.result("tap"), "click_ok")

    async def test_voice_privacy_and_explicit_confirmation(self):
        await self.paired()
        for text, expected in (("type Private Note 42", "type_text"),
                               ("open github", "open_url"), ("send email", "say_confirm_send"),
                               ("confirm send", "send_email"), ("confirm send", "nothing_to_confirm")):
            self.assertEqual((await self.command(text))["result"], expected)
        self.assertNotIn("Private", str(self.controller.activity))
        await self.command("send")
        self.assertFalse((await self.command("don't send email"))["ok"])
        self.assertEqual((await self.command("confirm send"))["result"], "nothing_to_confirm")
        await self.command("send")
        await self.result("stop_all")
        self.assertEqual((await self.command("confirm send"))["result"], "nothing_to_confirm")

    async def test_invalid_command_retires_send_confirmation(self):
        await self.paired()
        self.assertEqual((await self.command("send"))["result"], "say_confirm_send")
        self.assertFalse((await self.command(" "))["ok"])
        self.assertEqual((await self.command("confirm send"))["result"], "nothing_to_confirm")

    async def test_immediate_eof_sends_one_off_after_startup_then_allows_replay(self):
        self.early_finish = True
        p = await self.paired()
        for _ in range(2):
            self.assertEqual(await self.result("gestures_toggle", enabled=True), "gestures_on")
            self.assertEqual((await p.receive_json(timeout=1))["result"], "gestures_off")
            self.assertIsNone(self.controller.camera_owner)
            self.assertEqual(await self.result("motion_started"), "motion_started")

    async def test_phone_receives_current_gesture_settings_on_each_successful_start(self):
        panel = await self.panel()
        await self.paired()
        start = gesture("gestures_toggle", enabled=True)
        stop = gesture("gestures_toggle", enabled=False)
        self.assertEqual(await self.send(start), {"ok": True, "result": "gestures_on"})
        self.assertEqual(await self.send(stop), {"ok": True, "result": "gestures_off"})
        await panel.send_str("point")
        await panel.send_str("guarded:pinch,tabs")
        await self.until(lambda: self.controller.require_fist)
        self.assertEqual(await self.send(start), {"ok": True, "result": "gestures_on",
                                                 "require_fist": True, "point_scroll": True, "enabled_count": 2})
        await self.send(stop)
        await panel.send_str("standard")
        await panel.send_str("allow:")
        await self.until(lambda: not self.controller.enabled)
        self.assertEqual(await self.send(start), {"ok": True, "result": "gestures_on",
                                                 "require_fist": False, "point_scroll": False, "enabled_count": 0})
        await self.send(stop)
        self.broken = True
        self.assertNotIn("enabled_count", await self.send(start))

    async def test_camera_feedback_loss_and_stale_events(self):
        p = await self.paired()
        self.assertEqual(await self.result("gestures_toggle", enabled=True), "gestures_on")
        old = self.camera
        self.assertEqual(old.index, 2)
        old.frame([(0, 0)] * 21, 1, "open")
        old.emit("app_switcher_start")
        self.assertEqual(await p.receive_json(timeout=1),
                         {"type": "camera_action", "ok": True, "result": "app_switcher_start"})
        self.assertTrue(self.controller.actions.switching)
        self.assertEqual(self.controller.frame["pose"], "open")
        old.lose("camera_unavailable")
        self.assertEqual((await p.receive_json(timeout=1))["error"], "camera_unavailable")
        self.assertIsNone(self.controller.engine)
        self.assertFalse(self.controller.actions.switching)
        self.assertIsNone(self.controller.frame)
        await self.result("gestures_toggle", enabled=True)
        old.emit("click")
        old.lose("camera_unavailable")
        self.assertEqual(await self.result("tap"), "click_ok")
        self.assertIs(self.camera, self.controller.engine)
        await p.close()
        await self.until(self.camera.stopped.is_set)

    async def test_delayed_camera_commands_are_dropped_and_held_keys_released(self):
        p = await self.paired()
        await self.result("gestures_toggle", enabled=True)
        with patch("session.monotonic", return_value=10):
            await self.controller._camera_action(self.camera, "click", 9.6)
            self.assertFalse(self.controller.camera_counts)
            await self.controller._camera_action(self.camera, "app_switcher_start", 9.98)
            await self.controller._camera_action(self.camera, "app_switcher_commit", 9.4)
        for action in ["app_switcher_start", "app_switcher_cancel"]:
            self.assertEqual((await p.receive_json(timeout=1))["result"], action)
        self.assertFalse(self.controller.actions.switching)

    async def test_observed_frame_rate_resets_between_sessions(self):
        await self.paired()
        await self.result("gestures_toggle", enabled=True)
        for hz in (15, 30):
            for n in range(2 * hz):
                with patch("session.monotonic", return_value=n / hz):
                    self.controller._frame(self.camera, None, 1.5, "none")
                rate = self.controller.frame["fps"]
                self.assertEqual(rate, None if n / hz < .75 else hz)
            await self.result("gestures_toggle", enabled=False)
            self.assertFalse(self.controller.sample_times)
            await self.result("gestures_toggle", enabled=True)

    async def test_camera_failure_never_says_on(self):
        self.broken = True
        await self.paired()
        self.assertEqual(await self.result("gestures_toggle", enabled=True), "gestures_unavailable")
        self.assertIsNone(self.controller.camera_owner)
        self.assertEqual(self.controller.camera, "off")
        self.assertTrue(self.camera.stopped.is_set())
        self.assertEqual(await self.result("tap"), "click_ok")

    async def test_stop_bypasses_backlog_during_camera_start(self):
        self.slow = True
        p = await self.paired()
        await p.send_json(gesture("gestures_toggle", enabled=True))
        await self.until(lambda: self.controller.engine and self.camera.started.is_set())
        await p.send_json(gesture("tap"))
        await p.send_json(gesture("stop_all"))
        async with asyncio.timeout(1.5):
            while (await p.receive_json()).get("result") != "inputs_stopped":
                pass
        self.assertTrue(self.camera.stopped.is_set())
        self.assertFalse(any(e["action"] in ("click_ok", "gestures_on") for e in self.controller.activity))
        self.assertEqual(await self.result("tap"), "click_ok")

    async def test_disconnect_during_camera_start(self):
        self.slow = True
        p = await self.paired()
        await p.send_json(gesture("gestures_toggle", enabled=True))
        await self.until(lambda: self.controller.engine and self.camera.started.is_set())
        await p.close()
        await self.until(lambda: self.controller.phone is None)
        self.assertTrue(self.camera.stopped.is_set())
        self.assertEqual(self.controller.camera, "off")

    async def test_stop_during_optional_speech_route(self):
        p = await self.paired()
        self.controller.use_ollama = True
        pending, release = Event(), Event()

        def route(text):
            pending.set()
            release.wait(3)
            return {"action": "scroll_up"}

        with patch("session.ollama_route", side_effect=route):
            try:
                await p.send_json({"type": "command", "text": "xyzzyq"})
                await self.until(pending.is_set)
                await p.send_json(gesture("stop_all"))
                self.assertEqual((await p.receive_json(timeout=1))["error"], "interrupted")
                self.assertEqual((await p.receive_json(timeout=1))["result"], "inputs_stopped")
            finally:
                release.set()
        self.assertEqual(await self.result("tap"), "click_ok")
        self.assertNotIn("scroll_up", str(self.controller.activity))

    async def test_panel_exclusive_practice_and_cleanup(self):
        panel = await self.panel()
        self.assertEqual((await panel.receive_json(timeout=1))["code"], "000123")
        await panel.send_str("point")
        await panel.send_str("start")
        await self.until(lambda: self.controller.camera == "on")
        self.assertTrue(self.camera.point)
        self.phone = await self.connect()
        self.assertEqual((await self.send({"type": "hello", "code": "000123"}))["error"], "controller_busy")
        await panel.close()
        await self.until(lambda: self.controller.camera_owner is None)
        self.assertTrue(self.camera.stopped.is_set())
        await self.paired()

    async def test_custom_gestures_apply_to_camera_and_counts_are_per_run(self):
        panel = await self.panel()
        self.assertEqual(len((await panel.receive_json(timeout=1))["enabled"]), 7)

        async def reject(message, reason):
            await panel.send_str(message)
            async with asyncio.timeout(1):
                while True:
                    data = await panel.receive_json()
                    if "error" in data:
                        self.assertEqual(data["error"], reason)
                        break

        await panel.send_str("allow:tabs,pinch")
        await reject("allow:pinch,invalid", "invalid_selection")
        self.assertEqual(self.controller.enabled, {"tabs", "pinch"})
        self.slow = True
        await panel.send_str("start")
        await self.until(lambda: self.controller.camera_owner is not None)
        await reject("allow:", "unavailable")
        await panel.send_str("stop")
        await self.until(lambda: self.controller.camera_owner is None)
        self.slow = False
        await panel.send_str("start")
        await self.until(lambda: self.controller.camera == "on")
        self.assertEqual(self.camera.enabled, {"tabs", "pinch"})
        await reject("allow:", "unavailable")
        self.camera.emit("click")
        await self.until(lambda: self.controller.camera_counts == {"click": 1})
        await panel.send_str("stop")
        await self.until(lambda: self.controller.camera_owner is None)
        self.assertEqual(self.controller.camera_counts, {"click": 1})
        await panel.send_str("allow:")
        await self.until(lambda: not self.controller.enabled)
        self.assertEqual(self.controller.camera_counts, {})
        await panel.send_str("start")
        await self.until(lambda: self.controller.camera == "on")
        self.assertEqual(self.camera.enabled, set())

    async def test_fist_guard_saved_atomically_and_locked_during_tracking(self):
        panel = await self.panel()
        self.assertFalse((await panel.receive_json(timeout=1))["require_fist"])
        await panel.send_str("guarded:pinch")
        snapshot = await panel.receive_json(timeout=1)
        self.assertTrue(snapshot["require_fist"])
        self.assertEqual(snapshot["enabled"], ["pinch"])
        await panel.send_str("allow:bad-option")
        self.assertEqual((await panel.receive_json(timeout=1))["error"], "invalid_selection")
        await self.paired()
        await self.result("gestures_toggle", enabled=True)
        self.assertTrue(self.camera.require_fist)
        await panel.send_str("allow:pinch")
        await self.until(lambda: self.controller.camera == "on")
        self.assertTrue(self.controller.require_fist)
        await self.result("gestures_toggle", enabled=False)
        await panel.send_str("allow:pinch")
        await self.until(lambda: not self.controller.require_fist)

    async def test_panel_end_session_rotates_code_and_closes_phone(self):
        p = await self.paired()
        await self.result("gestures_toggle", enabled=True)
        panel = await self.panel()
        await panel.send_str("end")
        reply = await p.receive(timeout=2)
        self.assertEqual((reply.type, reply.data, reply.extra), (WSMsgType.CLOSE, 1000, "session_ended"))
        self.assertNotEqual(self.controller.code, "000123")
        self.assertTrue(self.camera.stopped.is_set())
        await self.paired()
