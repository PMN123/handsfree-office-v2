"""Loopback-only monitor and camera practice. No desktop input endpoints."""
import asyncio
from contextlib import suppress
from pathlib import Path
from time import monotonic

from aiohttp import WSMsgType, web
from recognizer import gesture_selection

ASSETS = Path(__file__).resolve().parents[1] / "desktop"
FILES = ("/", "/index.html", "/desk.css", "/desk.js", "/hand.js", "/mark.svg",
         "/replay.html", "/replay.css", "/replay.js", "/replay-data.js", "/demo.mp4",
         "/swipe-data.js", "/swipes.mp4",
         "/results.html", "/results.css", "/results.js", "/results-data.js",
         "/guard.mp4", "/guard-data.js")


def state(controller, viewer, hosts, lan, fingerprint):
    return {
        "preview": controller.preview, "paired": controller.phone is not None,
        "lan": lan, "hosts": hosts, "fingerprint": fingerprint,
        "code": controller.code if controller.phone is None else None,
        "camera": controller.camera, "point": controller.point_scroll, "require_fist": controller.require_fist,
        "mine": controller.camera_owner is viewer,
        "enabled": sorted(controller.enabled), "counts": dict(controller.camera_counts),
        "clip": controller.mock_camera.name if controller.mock_camera else None,
        "frame": controller.frame if monotonic() - controller.frame_at <= .25 else None,
        "activity": list(controller.activity),
        "tilt": controller.tilt if monotonic() - controller.motion.last_frame < .35 else None,
        "pointer": controller.pointer,
    }


async def monitor(ws, controller, hosts, lan, fingerprint):
    previous = None
    while not ws.closed:
        snapshot = state(controller, ws, hosts, lan, fingerprint)
        if snapshot != previous:
            await ws.send_json(snapshot)
            previous = snapshot
        await asyncio.sleep(.05 if snapshot["camera"] == "on" or snapshot["paired"] else .2)


def panel_app(controller, hosts, lan, fingerprint):
    viewers = set()

    @web.middleware
    async def local(request, handler):
        port = request.transport.get_extra_info("sockname")[1]
        host = f"127.0.0.1:{port}"
        if request.host != host:
            raise web.HTTPForbidden()
        if request.path == "/session" and request.headers.get("Origin") != "http://" + host:
            raise web.HTTPForbidden()
        return await handler(request)

    async def asset(request):
        name = request.path[1:] or "index.html"
        return web.FileResponse(ASSETS / name, headers={
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self'; connect-src 'self' ws://"
                + request.host + "; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        })

    async def session(request):
        ws = web.WebSocketResponse(heartbeat=8, max_msg_size=128, compress=False)
        await ws.prepare(request)
        viewers.add(ws)
        sender = asyncio.create_task(monitor(ws, controller, hosts, lan, fingerprint))

        async def start():
            status = await controller.start_camera(ws)
            if not ws.closed and status not in ("gestures_on", "gestures_off"):
                await ws.send_json({"error": status})

        starting = None
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    break
                command = msg.data
                if command == "start":
                    if starting is None or starting.done():
                        starting = asyncio.create_task(start())
                        await asyncio.sleep(0)  # establish ownership before the next stop
                elif command == "stop" and ws is controller.camera_owner:
                    await controller.stop_camera()
                elif command == "end":
                    await controller.end_session()
                elif command in ("point", "standard") and controller.camera_owner is None:
                    controller.point_scroll = command == "point"
                elif command.startswith(("allow:", "guarded:")) and controller.camera_owner is None:
                    try:
                        mode, _, selected = command.partition(":")
                        controller.enabled = gesture_selection(selected)
                        controller.require_fist = mode == "guarded"
                        controller.camera_counts.clear()
                    except ValueError:
                        await ws.send_json({"error": "invalid_selection"})
                else:
                    await ws.send_json({"error": "unavailable"})
        except ConnectionError:
            pass
        finally:
            sender.cancel()
            viewers.discard(ws)
            try:
                await controller.detach(ws)
                if starting is not None:
                    with suppress(ConnectionError, RuntimeError):
                        await starting
            finally:
                with suppress(asyncio.CancelledError, ConnectionError, RuntimeError):
                    await sender
        return ws

    async def shutdown(app):
        for ws in list(viewers):
            await ws.close(code=1001)

    app = web.Application(middlewares=[local])
    for route in FILES:
        app.router.add_get(route, asset)
    app.router.add_get("/session", session)
    app.on_shutdown.append(shutdown)
    return app
