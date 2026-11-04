"""Smoke-test the Phase 4 WebSocket protocol against a running QDoc client."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

import websockets
from websockets.exceptions import ConnectionClosed


async def expect_response(websocket, payload: str) -> dict:
    await websocket.send(payload)
    return json.loads(await websocket.recv())


async def expect_rejected(url: str, origin: str | None) -> None:
    headers = {"Origin": origin} if origin is not None else None
    try:
        async with websockets.connect(url, additional_headers=headers) as websocket:
            await websocket.recv()
    except ConnectionClosed:
        return
    raise AssertionError("Connection was not rejected")


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="ws://127.0.0.1:8765")
    parser.add_argument("--origin", default="http://localhost:3000")
    parser.add_argument("--token", required=True)
    args = parser.parse_args()

    async with websockets.connect(args.url, additional_headers={"Origin": args.origin}) as websocket:
        assert (await expect_response(websocket, json.dumps({"action": "ping"})))["status"] == "ok"
        assert (await expect_response(websocket, json.dumps({"action": "version"})))["status"] == "ok"
        assert (await expect_response(websocket, json.dumps({"action": "unknown"})))["code"] == "UNAUTHENTICATED"
        assert (await expect_response(websocket, "{"))["code"] == "BAD_REQUEST"
        assert (await expect_response(websocket, json.dumps({"action": "get_printers"})))["code"] == "UNAUTHENTICATED"

        for _ in range(2):
            assert (await expect_response(websocket, json.dumps({"action": "auth", "token": "wrong"})))["code"] == "AUTH_FAILED"
        await websocket.send(json.dumps({"action": "auth", "token": "wrong"}))
        try:
            await websocket.recv()
        except ConnectionClosed:
            pass

        async with websockets.connect(args.url, additional_headers={"Origin": args.origin}) as authenticated:
            assert (await expect_response(authenticated, json.dumps({"action": "auth", "token": args.token})))["authenticated"] is True
            printer_response = await expect_response(authenticated, json.dumps({"action": "get_printers"}))
            assert printer_response["status"] in {"ready", "error"}

        await expect_rejected(args.url, "http://wrong.example")
        await expect_rejected(args.url, None)

        try:
            await websocket.send("x" * (35 * 1024 * 1024 + 1))
            await websocket.recv()
        except ConnectionClosed:
            pass
    sys.stdout.write("WebSocket smoke checks passed\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
