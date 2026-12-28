# server/executor.py
"""
Platform executor — Strategy pattern abstracting every OS-specific operation
behind a single contract (PRD §8.1).

`create_executor()` returns the right concrete executor for the host OS. All
OS-touching code in the server goes through `EXEC.*` so the rest of the
codebase stays platform-neutral.

Design notes:
- `detect_platform()` is read *live* (not cached into other modules) so tests
  can monkeypatch `executor.detect_platform` without import-order surprises
  (PRD §8.5).
- WSL2 is detected but mapped to "linux" (best-effort, non-goal — PRD §10 L-4).
- D1: browser hotkeys act on whatever is frontmost; `frontmost_is_browser()` /
  `open_default_browser()` implement the uniform OS-neutral rule.
- D2: `start_presentation()` uses Google Slides as the cross-platform path.
"""
import os
import re
import subprocess
import sys
import time
from abc import ABC, abstractmethod
from urllib.parse import urlencode

# --- shared constants --------------------------------------------------------

# Match individual words, so e.g. an editor called Research is not Arc,
# to decide whether the focused app is a browser (PRD §8.1, D1).
BROWSER_TOKENS = frozenset({
    "safari", "chrome", "chromium", "edge", "msedge", "brave",
    "firefox", "vivaldi", "arc", "opera",
})

# D2 — Google Slides is the primary, OS-neutral presentation path.
GOOGLE_SLIDES_PRESENT_URL = "https://docs.google.com/presentation/u/0/"

# D1 — when no browser is focused, "new tab" opens the default browser to a
# fresh page. A real URL is used because `about:blank` is unreliable through
# `open` / `os.startfile` / `xdg-open`.
NEW_TAB_URL = "https://www.google.com"


def detect_platform() -> str:
    """Return "darwin" | "win32" | "linux" for the host OS.

    WSL2 is detected (sys.platform == "linux" but running under the Windows
    kernel) and reported as "linux" — best-effort, not a first-class target.
    """
    if sys.platform == "darwin":
        return "darwin"
    if sys.platform == "win32":
        return "win32"
    return "linux"


def is_wsl() -> bool:
    """True if running inside WSL2 (Windows Subsystem for Linux)."""
    if sys.platform != "linux":
        return False
    try:
        with open("/proc/version", "r") as f:
            return "microsoft" in f.read().lower()
    except (FileNotFoundError, PermissionError, OSError):
        return False


def gmail_compose_url(to: str = "", subject: str = "", body: str = "") -> str:
    """Build a Gmail web compose URL. Identical across platforms (PRD §8.1)."""
    params = {
        "view": "cm",
        "fs": "1",
        "to": to or "",
        "su": subject or "",
        "body": body or "",
    }
    return "https://mail.google.com/mail/?" + urlencode(params)


# --- contract ----------------------------------------------------------------

class SystemExecutor(ABC):
    """OS-specific operations contract.

    Three operations are genuinely per-platform and abstract:
    `open_app`, `open_url`, `get_frontmost_app`. Everything else is shared
    behaviour expressed in terms of those, plus a per-class modifier constant.
    """

    # Primary command modifier for this platform's *internal* hotkeys
    # (Gmail send, Slides present). macOS overrides to "command".
    SEND_MODIFIER = "ctrl"
    PRESENT_MODIFIER = "ctrl"

    # -- abstract per-platform primitives --
    @abstractmethod
    def open_app(self, app_name: str) -> int:
        """Launch an application by display name / exec name. 0 on success."""
        ...

    @abstractmethod
    def open_url(self, url: str) -> str:
        """Open a URL in the default browser. Returns a status string."""
        ...

    @abstractmethod
    def get_frontmost_app(self) -> str:
        """Return the foreground application's name (form varies per OS)."""
        ...

    # -- shared concrete behaviour --
    cancelled = None

    def _interrupted(self, delay):
        if self.cancelled is not None:
            return self.cancelled.wait(delay)
        time.sleep(delay)
        return False

    def open_default_browser(self) -> str:
        """D1: open the default browser to a fresh tab/window."""
        return self.open_url(NEW_TAB_URL)

    def frontmost_is_browser(self) -> bool:
        """D1: True when the focused app is a known browser."""
        name = (self.get_frontmost_app() or "").lower().strip()
        return not BROWSER_TOKENS.isdisjoint(re.findall(r"[a-z0-9]+", name))

    def start_presentation(self) -> str:
        """D2: open Google Slides and enter present mode (Ctrl/Cmd+F5)."""
        if self.open_url(GOOGLE_SLIDES_PRESENT_URL) == "open_url_failed":
            return "open_url_failed"
        if self._interrupted(1.2):
            return "interrupted"
        import pyautogui
        pyautogui.hotkey(self.PRESENT_MODIFIER, "f5")
        return "presentation_started"

    def compose_email(self, to: str = "", subject: str = "",
                      body: str = "", send: bool = False) -> str:
        """Open a Gmail web compose window; optionally send (Ctrl/Cmd+Enter)."""
        if self.open_url(gmail_compose_url(to, subject, body)) == "open_url_failed":
            return "open_url_failed"
        if send:
            if self._interrupted(.8):
                return "interrupted"
            import pyautogui
            pyautogui.hotkey(self.SEND_MODIFIER, "enter")
        return "gmail_compose_opened"


# --- macOS -------------------------------------------------------------------

class MacExecutor(SystemExecutor):
    """macOS: AppleScript + the `open` command."""

    SEND_MODIFIER = "command"
    PRESENT_MODIFIER = "command"

    def _run_applescript(self, script: str):
        try:
            proc = subprocess.run(
                ["osascript", "-e", script],
                check=False, capture_output=True, text=True, timeout=3,
            )
            if proc.returncode != 0:
                print("AppleScript error:", proc.stderr.strip())
            return (proc.stdout or "").strip()
        except (OSError, subprocess.SubprocessError):
            return None

    def open_app(self, app_name: str) -> int:
        app = (app_name or "").strip()
        if not app:
            return 1
        # Keep app names out of scripting languages, even for configured aliases.
        try:
            subprocess.run(["open", "-a", app], check=True, timeout=4)
            return 0
        except (OSError, subprocess.SubprocessError):
            return 1

    def open_url(self, url: str) -> str:
        # D1: open in the default browser (drops the old AppleScript
        # active/preferred-browser tab API — frontmost rule supersedes it).
        try:
            subprocess.run(["open", url], check=True, timeout=4, stderr=subprocess.DEVNULL)
            return "opened_url_default"
        except (OSError, subprocess.SubprocessError):
            return "open_url_failed"

    def get_frontmost_app(self) -> str:
        script = '''
        tell application "System Events"
            set frontApp to name of first application process whose frontmost is true
        end tell
        return frontApp
        '''
        return str(self._run_applescript(script) or "").strip()


# --- Windows -----------------------------------------------------------------

class WinExecutor(SystemExecutor):
    """Windows: os.startfile / Win32 ctypes."""

    def open_app(self, app_name: str) -> int:
        app = (app_name or "").strip()
        if not app:
            return 1
        try:
            os.startfile(app)  # type: ignore[attr-defined]
            return 0
        except OSError:
            return 1

    def open_url(self, url: str) -> str:
        try:
            os.startfile(url)  # type: ignore[attr-defined]
            return "opened_url_default"
        except OSError:
            return "open_url_failed"

    def get_frontmost_app(self) -> str:
        """Foreground process name via Win32 API (no subprocess spawn)."""
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32       # type: ignore[attr-defined]
            kernel32 = ctypes.windll.kernel32   # type: ignore[attr-defined]
            # ctypes assumes a 32-bit integer return type without these. HWND
            # and HANDLE are pointer-sized, including on 64-bit Windows.
            user32.GetForegroundWindow.restype = wintypes.HWND
            user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            query = kernel32.QueryFullProcessImageNameW
            query.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]

            hwnd = user32.GetForegroundWindow()
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            handle = kernel32.OpenProcess(
                PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if not handle:
                return ""
            try:
                buf = ctypes.create_unicode_buffer(32768)
                capacity = wintypes.DWORD(len(buf))
                if query(handle, 0, buf, ctypes.byref(capacity)):
                    return os.path.basename(buf.value)
                return ""
            finally:
                kernel32.CloseHandle(handle)
        except (AttributeError, OSError):
            return ""


# --- Linux (X11) -------------------------------------------------------------

class LinuxExecutor(SystemExecutor):
    """Linux/X11: xdg-open / gtk-launch / exec by name; xdotool for frontmost."""

    def open_app(self, app_name: str) -> int:
        app = (app_name or "").strip()
        if not app:
            return 1
        # Try the raw name, then a slug, as a direct executable.
        slug = app.lower().replace(" ", "-")
        for cmd in (app, slug):
            try:
                subprocess.Popen([cmd], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
                return 0
            except OSError:
                continue
        # Fallback: gtk-launch against a .desktop id.
        try:
            subprocess.check_call(["gtk-launch", slug], timeout=4)
            return 0
        except (OSError, subprocess.SubprocessError):
            return 1

    def open_url(self, url: str) -> str:
        try:
            subprocess.run(["xdg-open", url], check=True, timeout=4, stderr=subprocess.DEVNULL)
            return "opened_url_default"
        except (OSError, subprocess.SubprocessError):
            return "open_url_failed"

    def get_frontmost_app(self) -> str:
        try:
            wid = subprocess.run(
                ["xdotool", "getactivewindow", "getwindowpid"],
                capture_output=True, text=True, timeout=2, check=True,
            )
            pid = (wid.stdout or "").strip()
            if not pid:
                return ""
            ps = subprocess.run(
                ["ps", "-p", pid, "-o", "comm="],
                capture_output=True, text=True, timeout=2, check=True,
            )
            return (ps.stdout or "").strip()
        except (OSError, subprocess.SubprocessError):
            return ""


# --- factory -----------------------------------------------------------------

def create_executor() -> SystemExecutor:
    """Return the executor for the host platform (read live for testability)."""
    plat = detect_platform()
    if plat == "darwin":
        return MacExecutor()
    if plat == "win32":
        return WinExecutor()
    return LinuxExecutor()


# Informational constant for logging; prefer detect_platform() in hot paths.
PLATFORM = detect_platform()
