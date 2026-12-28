#!/usr/bin/env bash
# End-to-end native input smoke test, confined to a fresh Linux virtual display.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ "$(uname -s)" == Linux ]] || { echo 'Run this check on Linux.' >&2; exit 1; }
# No user X11, Wayland or desktop session is shared with the target application.
unset DISPLAY XAUTHORITY WAYLAND_DISPLAY DBUS_SESSION_BUS_ADDRESS
export PYTHONPATH="$PWD/server"
export XDG_SESSION_TYPE=x11
exec xvfb-run -a -s "-screen 0 1024x768x24 -nolisten tcp" .handsfree/bin/python - <<'PY'
import asyncio
import tkinter as tk

import pyautogui
from aiohttp import ClientSession, Fingerprint

from identity import create_identity
from server import listen, phone_app
from session import Controller


async def main():
    window = tk.Tk()
    window.geometry("960x700+20+20")
    keys, clicks = [], []
    window.bind("<KeyPress>", lambda e: keys.append(e.keysym))
    window.bind("<ButtonPress>", lambda e: clicks.append(e.num))
    window.update()
    window.focus_force()
    window.update()
    try:
        assert pyautogui.size() == (1024, 768)
        ctl = Controller(live=True)
        identity = create_identity([])
        pin = Fingerprint(bytes.fromhex(identity.fingerprint))
        async with listen(phone_app(ctl), "127.0.0.1", 0, tls=identity.context) as port, ClientSession() as client:
            async with client.ws_connect(f"wss://127.0.0.1:{port}", ssl=pin) as ws:
                async def send(**data):
                    await ws.send_json(data)
                    reply = await ws.receive_json(timeout=3)
                    assert reply["ok"], reply
                    await asyncio.sleep(.015)
                    window.update()
                    return reply

                hello = await ws.receive_json(timeout=3)
                assert hello["preview"] is False
                ack = await send(type="hello", code=ctl.code)
                assert ack["type"] == "hello_ack"
                await send(type="gesture", kind="motion_started")
                x, y = pyautogui.position()
                for _ in range(9):
                    await send(type="gesture", kind="tilt_angles", roll_deg=22, pitch_deg=1, dt=.017)
                moved = pyautogui.position()
                assert moved.x > x and moved.y == y, (x, y, moved)
                await send(type="gesture", kind="tap")
                await send(type="gesture", kind="swipe", direction="down")
                await send(type="command", text="next slide")
                await send(type="command", text="word left")
                stopped = await send(type="gesture", kind="stop_all")
                assert stopped["result"] == "inputs_stopped"
                assert 1 in clicks and 5 in clicks, clicks
                assert "Right" in keys and "Control_L" in keys and "Left" in keys, keys
                print("Verified virtual X11 input", moved.x - x, "pixels right", clicks, keys)
    finally:
        window.destroy()


asyncio.run(main())
PY
