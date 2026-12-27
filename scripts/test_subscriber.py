"""Observe local dashboard activity without printing addresses, codes or speech."""
import asyncio

from aiohttp import ClientSession

ORIGIN = "http://127.0.0.1:8766"


async def main():
    previous = 0
    async with ClientSession() as client, client.ws_connect(ORIGIN + "/session", origin=ORIGIN) as ws:
        async for message in ws:
            snapshot = message.json()
            for entry in reversed(snapshot.get("activity", [])):
                if entry["id"] > previous:
                    print(entry["time"], entry["action"], flush=True)
                    previous = entry["id"]


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
