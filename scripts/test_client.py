"""Exercise a running *preview* desktop locally without OS input."""
import asyncio
from getpass import getpass

from aiohttp import ClientSession, Fingerprint, TraceConfig


async def reject_redirect(*_):
    raise SystemExit("The local controller must not redirect.")


async def main():
    try:
        digest = bytes.fromhex(input("Full SHA-256 from the local studio or server terminal: "))
        if len(digest) != 32:
            raise ValueError
    except ValueError:
        raise SystemExit("Copy all 64 hex digits of the fingerprint.") from None
    code = getpass("Desktop pairing code (hidden): ")
    trace = TraceConfig()
    trace.on_request_redirect.append(reject_redirect)
    async with ClientSession(trace_configs=[trace]) as client, client.ws_connect(
        "wss://127.0.0.1:8765", ssl=Fingerprint(digest)
    ) as ws:
        greeting = await ws.receive_json(timeout=5)
        if (greeting.get("type") != "hello" or greeting.get("protocol") != 2
                or greeting.get("preview") is not True):
            raise SystemExit("This check requires the local v2 Preview server.")
        await ws.send_json({"type": "hello", "code": code})
        reply = await ws.receive_json(timeout=5)
        if (reply.get("type") != "hello_ack" or reply.get("ok") is not True
                or reply.get("protocol") != 2 or reply.get("preview") is not True):
            raise SystemExit("Unable to pair. Check the code and disconnect any other controller.")
        for text in ("new tab", "type Hello judges", "open github", "next slide", "scroll down"):
            await ws.send_json({"type": "command", "text": text})
            response = await ws.receive_json(timeout=5)
            print(text, "→", response.get("result") or response.get("error"))


if __name__ == "__main__":
    asyncio.run(main())
