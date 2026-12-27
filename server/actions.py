"""The only bridge from paired controller events to desktop input."""
from threading import Event
from time import monotonic
from urllib.parse import urlsplit

import executor as platform_executor
from executor import create_executor
from nlu import KEYMAP, SLOTS, slot_app, slot_site
from platform_keys import app_switch_modifier, primary_modifier, remap_intent_keys

BROWSER_KEYS = {
    "history_back": (["command", "["], ["alt", "left"]),
    "history_forward": (["command", "]"], ["alt", "right"]),
    "next_tab": (["ctrl", "tab"], ["ctrl", "tab"]),
    "prev_tab": (["ctrl", "shift", "tab"], ["ctrl", "shift", "tab"]),
    "zoom_in": (["command", "="], ["ctrl", "="]),
    "zoom_out": (["command", "-"], ["ctrl", "-"]),
}
REPEATABLE = {
    "arrow_up", "arrow_down", "arrow_left", "arrow_right", "next_tab",
    "previous_tab", "zoom_in", "zoom_out", "scroll_up", "scroll_down",
    "next_slide", "previous_slide", "word_left", "word_right", "find_next",
    "find_previous", "tab_next_field", "tab_key", "shift_tab_key",
}


def destination(raw):
    """Separate known app aliases from sites. Never launch paths or programs
    supplied directly by a network message or language model.
    """
    raw = raw.strip().rstrip(".,!?")
    alias = raw.casefold()
    if alias in SLOTS["apps"]:
        return "app", slot_app(alias)
    if alias in SLOTS["sites"]:
        return "url", slot_site(alias)
    if any(c.isspace() or ord(c) < 32 for c in raw) or "\\" in raw:
        raise ValueError("unsupported destination")
    url = raw if "://" in raw else "https://" + raw
    parts = urlsplit(url)
    if (parts.scheme not in ("https", "http") or not parts.hostname
            or "." not in parts.hostname or parts.username is not None):
        raise ValueError("unsupported destination")
    return "url", url


class DesktopActions:
    def __init__(self, *, live=False, gui=None, executor=None):
        self.live = live
        self.switching = False
        self.last = None
        self.pending_send = None
        self.cancelled = Event()
        if live:
            if gui is None:
                import pyautogui as gui
            self.gui = gui
            self.executor = executor or create_executor()
            self.executor.cancelled = self.cancelled

    def move(self, dx, dy):
        if self.live and not self.cancelled.is_set() and not self.switching and (dx or dy):
            # Skip PyAutoGUI's 100 ms default post-call sleep for cursor frames.
            self.gui.moveRel(dx, dy, duration=0, _pause=False)

    def _release(self, cancel):
        if not self.switching:
            return
        self.switching = False
        if self.live:
            try:
                if cancel:
                    self.gui.press("esc", _pause=False)
            except self.gui.FailSafeException:
                # Skip the cancel keystroke at a fail-safe corner, but always
                # release the modifier that HandsFree put down.
                pass
            finally:
                try:
                    self.gui.keyUp(app_switch_modifier(), _pause=False)
                except self.gui.FailSafeException:
                    # At a fail-safe corner, releasing the already held key is
                    # still essential. Never turn off the global fail-safe.
                    self.gui.keyUp.__wrapped__(app_switch_modifier(), _pause=False)

    def reset(self):
        self.last = self.pending_send = None
        self._release(cancel=True)

    def gesture(self, action):
        self.pending_send = None
        if action in ("app_switcher_commit", "app_switcher_cancel"):
            self._release(cancel=action == "app_switcher_cancel")
        elif self.live and self.cancelled.is_set():
            return "interrupted"
        elif self.switching:
            if action not in ("app_switcher_next", "app_switcher_prev"):
                return "switcher_active"
            if self.live:
                if action == "app_switcher_next":
                    self.gui.press("tab", _pause=False)
                else:
                    self.gui.hotkey("shift", "tab", _pause=False)
        elif action == "app_switcher_start":
            self.switching = True
            if self.live:
                try:
                    self.gui.keyDown(app_switch_modifier(), _pause=False)
                    self.gui.press("tab", _pause=False)
                except Exception:
                    self._release(cancel=True)
                    raise
        elif action in BROWSER_KEYS:
            if self.live:
                browser = self.executor.frontmost_is_browser()
                if self.cancelled.is_set():
                    return "interrupted"
                if not browser:
                    self.executor.open_default_browser()
                    return "opened_browser"
                mac, other = BROWSER_KEYS[action]
                keys = mac if platform_executor.detect_platform() == "darwin" else other
                self.gui.hotkey(*keys)
        elif action in ("scroll_up", "scroll_down"):
            if self.live:
                self.gui.scroll(3 if action == "scroll_up" else -3, _pause=False)
        elif action == "click":
            if self.live:
                self.gui.click(_pause=False)
        else:
            return "gesture_ignored"
        return action

    def command(self, intent, slots):
        if self.live and self.cancelled.is_set():
            return "interrupted"
        if self.switching:
            return "switcher_active"
        pending, self.pending_send = self.pending_send, None
        if intent == "repeat_last":
            if self.last is None:
                return "no_last_action"
            intent = self.last
        if intent == "send_email":
            # Show the actual draft before confirmation. Never open a URL and
            # fire a send shortcut after guessing how long it took to load.
            if self.live and slots:
                status = self.executor.compose_email(**slots, send=False)
                if status != "gmail_compose_opened":
                    return status
            self.pending_send = monotonic()
            return "say_confirm_send"
        if intent == "confirm_send":
            if pending is None or monotonic() - pending > 12:
                return "nothing_to_confirm"
            if not self.live:
                return "send_email"
            if not self.executor.frontmost_is_browser():
                return "focus_email_draft"
            if self.cancelled.is_set() or monotonic() - pending > 12:
                return "nothing_to_confirm"
            self.gui.hotkey(primary_modifier(), "enter")
            return "send_shortcut"

        if intent in ("open_app", "open_url"):
            kind, value = destination(slots.get("app") or slots.get("url", ""))
            if not self.live:
                return "open_" + kind
            if kind == "app":
                return "opened_app" if self.executor.open_app(value) == 0 else "open_app_failed"
            return self.executor.open_url(value)

        if intent in ("open_gmail", "compose_email", "mailto_compose"):
            if self.live:
                return self.executor.compose_email(
                    slots.get("to", ""), slots.get("subject", ""),
                    slots.get("body", ""), send=False,
                )
            return intent

        if intent == "set_browser":
            return "browser_uses_frontmost"
        if intent not in KEYMAP:
            return "unknown_intent"
        if intent in REPEATABLE:
            self.last = intent
        if not self.live:
            return intent
        if intent == "start_presentation":
            return self.executor.start_presentation()
        if intent == "type_text":
            from primitives import focused_typing
            focused_typing(slots["text"], self.gui)
            return "typed"
        if intent in ("new_tab", "next_tab", "previous_tab", "reload_tab", "close_tab"):
            if not self.executor.frontmost_is_browser():
                if intent == "close_tab":
                    return "focus_browser"
                if self.cancelled.is_set():
                    return "interrupted"
                self.executor.open_default_browser()
                return "opened_browser"
            if self.cancelled.is_set():
                return "interrupted"
        plan = KEYMAP[intent]
        if plan["type"] == "hotkey":
            self.gui.hotkey(*remap_intent_keys(intent, plan["keys"]))
        elif plan["type"] == "key":
            self.gui.press(plan["key"])
        elif plan["type"] == "scroll":
            self.gesture(intent)
        else:
            return "unknown_intent"
        return intent
