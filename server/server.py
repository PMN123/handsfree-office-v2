"""HandsFree desktop. Defaults to preview on this computer only."""
import argparse
import asyncio
import ipaddress
import json
import logging
import os
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic

import psutil
from aiohttp import WSMsgType, web
from executor import detect_platform, is_wsl
from identity import create_identity
from recognizer import GESTURE_OPTIONS, gesture_selection
from session import Controller, error

NETWORKS = tuple(map(ipaddress.ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8",
)))


def local_ipv4(address):
    try:
        ip = ipaddress.ip_address(address)
        return any(ip in network for network in NETWORKS)
    except ValueError:
        return False


def addresses(lan):
    if not lan:
        return ["127.0.0.1"]
    return sorted({
        item.address for items in psutil.net_if_addrs().values() for item in items
        if item.family == socket.AF_INET and local_ipv4(item.address)
        and not item.address.startswith("127.")
    })


def decode(message):
    if message.type != WSMsgType.TEXT:
        return None
    try:
        return json.loads(message.data)
    except (ValueError, RecursionError):
        return None


async def serve_inputs(ws, controller):
    """Keep reading during camera startup or a slow OS command.

    Commands run in order. Stop all bypasses the backlog, a dropped connection
    invalidates queued work and the desktop never catches up on old tilt data.
    """
    queue = asyncio.Queue(maxsize=16)

    def dropped_tilt(data):
        if data.get("type") == "gesture" and data.get("kind") in ("tilt_angles", "tilt_vector"):
            result = "tilt_angles_ok" if data["kind"] == "tilt_angles" else "tilt_ok"
            return {"ok": True, "result": result, "dropped": True}
        return None

    def discard():
        while not queue.empty():
            queue.get_nowait()

    async def consume():
        try:
            while True:
                item = await queue.get()
                if item is None or ws.closed:
                    return
                received, data = item
                reply = dropped_tilt(data) if monotonic() - received > .2 else None
                if reply is None:
                    reply = await controller.dispatch(ws, data)
                if not ws.closed:
                    await ws.send_json(reply)
        except ConnectionError:
            await ws.close()

    worker = asyncio.create_task(consume())
    try:
        async for message in ws:
            data = decode(message)
            if not isinstance(data, dict):
                await ws.send_json(error("bad_json"))
                continue
            if data.get("type") == "gesture" and data.get("kind") == "stop_all":
                discard()
                controller.interrupt(ws)
            elif queue.full():
                await ws.send_json(dropped_tilt(data) or error("input_busy"))
                continue
            queue.put_nowait((monotonic(), data))
    finally:
        controller.interrupt(ws)
        discard()
        queue.put_nowait(None)
        await worker


def phone_app(controller):
    async def connect(request):
        # Native phones do not supply browser Origin headers. Reject browser
        # scripts and non-local peers before they get a WebSocket.
        if not request.secure or "Origin" in request.headers or not local_ipv4(request.remote):
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(heartbeat=6, max_msg_size=16384, compress=False)
        await ws.prepare(request)
        try:
            await ws.send_json({"type": "hello", "from": "server", "ok": True,
                                "protocol": 2, "pairing_required": True,
                                "preview": controller.preview})
            message = await asyncio.wait_for(ws.receive(), timeout=10)
            reply = controller.pair(ws, decode(message))
            await ws.send_json(reply)
            if not reply["ok"]:
                await ws.close(code=1008)
                return ws
            await serve_inputs(ws, controller)
        except (TimeoutError, ConnectionError):
            pass
        finally:
            await controller.detach(ws)
        return ws

    async def shutdown(app):
        await controller.end_session()

    app = web.Application()
    app.router.add_get("/", connect)
    app.on_shutdown.append(shutdown)
    return app


@asynccontextmanager
async def listen(app, host, port, *, tls=None):
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=2)
    await runner.setup()
    try:
        site = web.TCPSite(runner, host, port, ssl_context=tls)
        await site.start()
        yield runner.addresses[0][1]
    finally:
        await runner.cleanup()


def options(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lan", action="store_true", help="allow phones on a trusted private IPv4 network")
    parser.add_argument("--live", action="store_true", help="actually control this desktop (default simulates input)")
    parser.add_argument("--open-panel", action="store_true", help="open the local studio in a browser")
    parser.add_argument("--no-panel", action="store_true", help="run without the local dashboard")
    parser.add_argument("--mock-camera", type=Path, metavar="VIDEO",
                        help="play a local recording instead of opening a webcam (preview only)")
    parser.add_argument("--only", type=gesture_selection, default=GESTURE_OPTIONS, metavar="GESTURES",
                        help="initial camera selection, comma-separated from " + ", ".join(sorted(GESTURE_OPTIONS)))
    parser.add_argument("--point-scroll", action="store_true", help="scroll both ways with one finger")
    parser.add_argument("--require-fist", action="store_true", help="hold a still fist to unlock one camera action")
    parser.add_argument("--camera-index", type=int, default=0, help="OpenCV camera index")
    parser.add_argument("--ollama", action="store_true", help="allow the optional local language model fallback")
    args = parser.parse_args(argv)
    if args.mock_camera and (args.live or not args.mock_camera.is_file()):
        parser.error("--mock-camera requires an existing video file and preview mode")
    if args.no_panel and args.open_panel:
        parser.error("Choose either --no-panel or --open-panel")
    if args.camera_index < 0:
        parser.error("Specify a nonnegative camera index")
    return args


async def main(args):
    if (args.live and detect_platform() == "linux"
            and (os.environ.get("XDG_SESSION_TYPE") == "wayland" or is_wsl())):
        print("Warning: live desktop input requires X11 on Linux. Wayland and WSL are unsupported.")
    if args.ollama:
        from nlu import probe_ollama
        if not probe_ollama():
            print("Local Ollama unavailable. Standard voice commands still work.")
    controller = Controller(live=args.live, camera_index=args.camera_index, ollama=args.ollama,
                            mock_camera=args.mock_camera, point_scroll=args.point_scroll)
    controller.enabled = args.only
    controller.require_fist = args.require_fist
    hosts = addresses(args.lan)
    identity = create_identity(hosts)
    interface = "0.0.0.0" if args.lan else "127.0.0.1"
    async with listen(phone_app(controller), interface, 8765, tls=identity.context):
        print("\nHandsFree  ·  " + ("LIVE desktop control" if args.live else "PREVIEW · desktop input disabled"))
        if args.lan:
            print("Computer address   " + (", ".join(hosts) or "No private network found"))
        else:
            print("Android Emulator   10.0.2.2")
            print("iPhone Simulator   127.0.0.1")
        print("Pairing code       " + controller.code)
        print("Computer ID        " + identity.computer_id)
        print("Full SHA-256       " + identity.fingerprint)
        print("Check the ID on your phone before confirming. Restart after 24 hours for a new ID.")
        if not args.lan:
            print("Local only. Restart with --lan to pair a phone on trusted Wi-Fi.")
        if args.no_panel:
            print("Press Ctrl+C to quit.", flush=True)
            await asyncio.Future()
        else:
            from panel import panel_app
            async with listen(panel_app(controller, hosts, args.lan, identity.fingerprint), "127.0.0.1", 8766):
                print("Open http://127.0.0.1:8766 to practice or stop the session. Ctrl+C quits.", flush=True)
                if args.open_panel:
                    import webbrowser
                    await asyncio.to_thread(webbrowser.open, "http://127.0.0.1:8766/")
                await asyncio.Future()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    try:
        asyncio.run(main(options()))
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        raise SystemExit(f"Could not start HandsFree: {exc}") from None
