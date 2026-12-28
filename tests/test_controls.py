"""Desktop input invariants. Every GUI call here uses a test double."""
import sys
from math import inf, nan
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))

import executor
import nlu
from actions import DesktopActions, destination
from motion import Motion, swipe_direction
from primitives import focused_typing

from server import local_ipv4, options


def live_stub():
    gui = Mock()
    gui.FailSafeException = type("FailSafeException", (Exception,), {})
    return DesktopActions(live=True, gui=gui, executor=Mock())


def test_all_configured_examples_have_an_executable_preview():
    for expected, spec in nlu.INTENTS.items():
        for phrase in spec.get("examples", []):
            intent, slots, route = nlu.local_route(phrase)
            assert route in ("keyword", "regex"), phrase
            if expected in ("open_app", "open_url"):
                result = DesktopActions().command(intent, slots)
                assert result == expected, phrase
            else:
                assert intent == expected, phrase
                assert DesktopActions().command(intent, slots) != "unknown_intent"


def test_preserves_dictation_and_respects_negations():
    assert nlu.local_route("Type Don’t Send That, Alex!")[1]["text"] == "Don’t Send That, Alex!"
    assert nlu.local_route("next slide")[0] == "next_slide"
    assert nlu.local_route("shift tab")[0] == "shift_tab_key"
    assert nlu.local_route("go to top")[0] == "scroll_top"
    for text in ("do not send", "please don't close window", "stop typing",
                 "avoid closing this tab", "never scroll down", "no thanks"):
        assert nlu.local_route(text) == (None, {}, "cancelled")


@pytest.mark.parametrize("address", ["file:///tmp/file", "a/.app", "https://user@a.example/",
                                     "https://example.com/file name", "file", "data:text/html,abc",
                                     "ftp://a.example/file", "/bin/sh", "bad\\host.example"])
def test_network_cannot_launch_arbitrary_paths(address):
    with pytest.raises(ValueError):
        destination(address)


def test_platform_app_aliases_and_case_sensitive_url():
    with patch.object(executor, "detect_platform", return_value="win32"):
        assert destination("Google Chrome") == ("app", "chrome")
    assert destination("GitHub") == ("url", "https://github.com")
    assert destination("example.com/Upper?User=Ana") == ("url", "https://example.com/Upper?User=Ana")


def test_optional_speech_model_cannot_send_text_to_a_remote_url():
    with patch.object(nlu, "OLLAMA_URL", "https://example.org/api/generate"), patch.object(nlu.httpx, "Client") as client:
        assert not nlu.probe_ollama()
        with pytest.raises(nlu.OllamaUnavailable):
            nlu.ollama_route("private")
        client.assert_not_called()


@pytest.mark.parametrize("platform,modifier,keys", [
    ("darwin", "command", ("command", "[")),
    ("win32", "alt", ("alt", "left")),
    ("linux", "alt", ("alt", "left")),
])
def test_switcher_exclusivity_keyboard_release_and_history(platform, modifier, keys):
    with patch.object(executor, "detect_platform", return_value=platform):
        actions = live_stub()
        gui = actions.gui
        actions.gesture("app_switcher_start")
        assert actions.command("new_tab", {}) == "switcher_active"
        assert actions.gesture("click") == "switcher_active"
        actions.move(30, 20)
        gui.moveRel.assert_not_called()
        gui.click.assert_not_called()
        actions.gesture("app_switcher_prev")
        actions.reset()
        actions.reset()
        gui.keyDown.assert_called_once_with(modifier, _pause=False)
        gui.keyUp.assert_called_once_with(modifier, _pause=False)
        gui.press.assert_has_calls([call("tab", _pause=False), call("esc", _pause=False)])
        gui.hotkey.assert_called_once_with("shift", "tab", _pause=False)
        actions.gesture("history_back")
        assert gui.hotkey.call_args.args == keys


def test_switcher_never_leaves_a_modifier_at_a_fail_safe_corner():
    actions = live_stub()
    gui = actions.gui
    actions.gesture("app_switcher_start")
    gui.press.side_effect = gui.FailSafeException()
    gui.keyUp.side_effect = gui.FailSafeException()
    gui.keyUp.__wrapped__ = Mock()
    actions.reset()
    gui.keyUp.__wrapped__.assert_called_once()
    assert not actions.switching


def test_mail_shows_a_draft_and_requires_one_confirmation_in_browser():
    actions = live_stub()
    slots = {"to": "nobody@example.org", "body": "example"}
    actions.executor.compose_email.return_value = "gmail_compose_opened"
    assert actions.command("send_email", slots) == "say_confirm_send"
    actions.executor.compose_email.assert_called_once_with(**slots, send=False)
    actions.gui.hotkey.assert_not_called()
    assert actions.command("confirm_send", {}) == "send_shortcut"
    assert actions.command("confirm_send", {}) == "nothing_to_confirm"
    actions.gui.hotkey.assert_called_once()
    actions.executor.frontmost_is_browser.return_value = False
    actions.command("send_email", {})
    assert actions.command("confirm_send", {}) == "focus_email_draft"
    actions.gui.hotkey.assert_called_once()


def test_expired_or_superseded_send_request_cannot_be_repeated():
    actions = live_stub()
    with patch("actions.monotonic", side_effect=[1., 13.01]):
        actions.command("send_email", {})
        assert actions.command("confirm_send", {}) == "nothing_to_confirm"
    actions.command("send_email", {})
    actions.gesture("click")
    assert actions.command("confirm_send", {}) == "nothing_to_confirm"
    assert actions.command("repeat_last", {}) == "no_last_action"
    actions.gui.hotkey.assert_not_called()


def test_focused_typing_restores_plain_text_if_unchanged():
    clipboard = ["original"]
    gui = Mock()
    with patch("primitives.pyperclip.paste", side_effect=lambda: clipboard[-1]), \
         patch("primitives.pyperclip.copy", side_effect=clipboard.append):
        focused_typing("Hello 👋", gui)
        assert clipboard == ["original", "Hello 👋", "original"]
        gui.hotkey.side_effect = lambda *_: clipboard.append("another app")
        focused_typing("Next", gui)
        assert clipboard[-1] == "another app"


def test_command_never_closes_an_editor_by_mistaking_it_for_a_browser():
    actions = live_stub()
    actions.executor.frontmost_is_browser.return_value = False
    assert actions.command("close_tab", {}) == "focus_browser"
    assert actions.command("next_tab", {}) == "opened_browser"
    actions.gui.hotkey.assert_not_called()
    actions.executor.open_default_browser.assert_called_once()
    ex = executor.MacExecutor()
    ex.get_frontmost_app = lambda: "Research"
    assert not ex.frontmost_is_browser()


def test_x64_windows_handle_is_not_truncated():
    import ctypes

    kernel, user = Mock(), Mock()
    handles = SimpleNamespace(kernel32=kernel, user32=user)
    user.GetForegroundWindow.return_value = 2**40
    kernel.OpenProcess.return_value = 2**39

    def query(handle, _, out, length):
        out.value = "C:/Program Files/Chrome/chrome.exe"
        return True

    kernel.QueryFullProcessImageNameW.side_effect = query
    with patch.object(ctypes, "windll", handles, create=True):
        assert executor.WinExecutor().get_frontmost_app() == "chrome.exe"
        kernel.CloseHandle.assert_called_once_with(2**39)
        assert user.GetForegroundWindow.restype is ctypes.c_void_p
        assert kernel.OpenProcess.restype is ctypes.c_void_p


@pytest.mark.parametrize("value", [None, nan, inf, True, 181, 10**50, "14", [], {}])
def test_motion_rejects_invalid_readings_without_poisoning_state(value):
    motion = Motion()
    with pytest.raises(ValueError):
        motion.step({"kind": "tilt_angles", "roll_deg": value, "pitch_deg": 0}, 0)
    assert motion == Motion()


def test_motion_rate_and_gap_reset():
    totals = []
    for hz in (30, 60, 120):
        m = Motion()
        data = {"kind": "tilt_angles", "roll_deg": -21, "pitch_deg": 13, "dt": 1 / hz}
        samples = [m.step(data, frame / hz) for frame in range(hz)]
        assert all(x <= 0 and y == 0 for x, y, *_ in samples)
        totals.append(sum(-x for x, *_ in samples))
        assert m.step(dict(data, roll_deg=9, pitch_deg=3), 2)[:2] == (0, 0)
    assert max(totals) - min(totals) <= 10


def test_swipe_fallback_legacy_vector_and_click_debounce():
    assert swipe_direction({"dx": 2, "dy": -10}) == "up"
    assert swipe_direction({"direction": "left"}) == "left"
    motion = Motion()
    assert motion.step({"kind": "tilt_vector", "vx": 0, "vy": 1}, 1)[1] < 0
    assert [motion.tap(t) for t in (1, 1.03, 1.11, 1.12)] == [True, False, True, False]


def test_private_network_and_cli_safety():
    for address in ("10.0.2.2", "127.0.0.1", "192.168.1.2", "172.31.0.2"):
        assert local_ipv4(address)
    for address in ("172.32.0.2", "0.0.0.0", "8.8.8.8", "localhost", "::1"):
        assert not local_ipv4(address)
    config = options([])
    assert not (config.live or config.lan or config.ollama)
    assert len(config.only) == 7
    assert options(["--only", "pinch,tabs"]).only == {"pinch", "tabs"}
    with pytest.raises(SystemExit):
        options(["--only", "not_known"])
    with pytest.raises(SystemExit):
        options(["--live", "--mock-camera", __file__])
