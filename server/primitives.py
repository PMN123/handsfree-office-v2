"""Native input helpers. Imported only for explicitly enabled live input."""
import pyperclip
from platform_keys import primary_modifier


def focused_typing(text, gui):
    """Paste Unicode text and restore the previous plain-text clipboard.

    The paste hotkey includes PyAutoGUI's post-event pause. If an application
    replaces the clipboard during that interval, leave its new content alone.
    """
    if not text:
        return
    previous = pyperclip.paste()
    pyperclip.copy(text)
    try:
        gui.hotkey(primary_modifier(), "v")
    finally:
        if pyperclip.paste() == text:
            pyperclip.copy(previous)
