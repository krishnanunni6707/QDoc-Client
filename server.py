"""Hardened local WebSocket server for the QDoc client."""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import time
from time import perf_counter
from collections import deque
from urllib.parse import urlsplit
from typing import Any, Callable

import websockets
import pywintypes
import win32print
from websockets.exceptions import ConnectionClosed, ConnectionClosedError

from config import AppState
from printing import PrintingEngine
from version import VERSION
from logging_setup import install_exception_hooks


LOGGER = logging.getLogger(__name__)
LOCAL_HOST = "127.0.0.1"
LOCAL_PORT = 8765
AUTH_FAILURE_WINDOW_SECONDS = 5 * 60
AUTH_LOCKOUT_SECONDS = 60
MAX_AUTH_ATTEMPTS_PER_CONNECTION = 3


def _normalized_origin(origin: str) -> tuple[str, str, int] | None:
    parsed = urlsplit(origin.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    default_port = 443 if parsed.scheme == "https" else 80
    try:
        port = parsed.port or default_port
    except ValueError:
        return None
    return parsed.scheme.lower(), parsed.hostname.lower(), port


def _origin_allowed(request_origin: Any, configured_origin: str) -> bool:
    if not isinstance(request_origin, str) or not request_origin.strip():
        return False
    requested = _normalized_origin(request_origin)
    configured = _normalized_origin(configured_origin)
    return requested is not None and configured is not None and requested == configured


class QDocServer:
    def __init__(self, state: AppState, printing_engine: PrintingEngine) -> None:
        self.state = state
        self.printing_engine = printing_engine
        self._queue_lock = asyncio.Lock()
        self._queued_jobs = 0
        self._auth_lock = asyncio.Lock()
        self._auth_failures: deque[float] = deque()
        self._auth_locked_until = 0.0
        self._loop: asyncio.AbstractEventLoop | None = None
        self.state.set_connection_closer(self.close_all_connections)

    async def close_all_connections_async(self) -> None:
        connections = self.state.active_connections()
        await asyncio.gather(
            *(connection.close(1008, "Pairing token regenerated") for connection in connections),
            return_exceptions=True,
        )

    def close_all_connections(self) -> None:
        loop = getattr(self, "_loop", None)
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(
                lambda: asyncio.create_task(self.close_all_connections_async())
            )

    async def _queue_slot_available(self) -> bool:
        async with self._queue_lock:
            if self._queued_jobs >= self.state.max_queued_print_jobs:
                return False
            self._queued_jobs += 1
            return True

    async def _release_queue_slot(self) -> None:
        async with self._queue_lock:
            self._queued_jobs = max(0, self._queued_jobs - 1)

    @staticmethod
    def _error(message: str, code: str) -> dict[str, str]:
        return {"status": "error", "message": message, "code": code}

    async def handler(self, websocket: Any) -> None:
        request_origin = websocket.request.headers.get("Origin")
        if not _origin_allowed(request_origin, self.state.allowed_origin):
            parsed_origin = _normalized_origin(request_origin) if isinstance(request_origin, str) else None
            rejected_host = parsed_origin[1] if parsed_origin else "missing"
            LOGGER.warning("Rejected WebSocket origin host: %s", rejected_host)
            await websocket.close(1008, "Unauthorized Origin Request Blocked")
            return

        self.state.add_connection(websocket)
        print_timestamps: deque[float] = deque()
        authenticated = not self.state.require_pairing
        if authenticated:
            self.state.mark_authenticated(websocket)
        auth_attempts = 0
        try:
            async for message in websocket:
                try:
                    payload = json.loads(message)
                except (json.JSONDecodeError, TypeError):
                    await websocket.send(json.dumps(self._error("Malformed JSON.", "BAD_REQUEST")))
                    continue
                if not isinstance(payload, dict):
                    await websocket.send(json.dumps(self._error("Request must be a JSON object.", "BAD_REQUEST")))
                    continue

                action = payload.get("action")
                if action == "ping" or action == "version":
                    await websocket.send(json.dumps({"status": "ok", "version": VERSION}))
                    continue
                if self.state.require_pairing and not authenticated:
                    if action == "auth":
                        token = payload.get("token")
                        async with self._auth_lock:
                            now = time.monotonic()
                            while self._auth_failures and self._auth_failures[0] <= now - AUTH_FAILURE_WINDOW_SECONDS:
                                self._auth_failures.popleft()
                            if now < self._auth_locked_until:
                                locked = True
                            else:
                                locked = False
                            valid = (
                                not locked
                                and isinstance(token, str)
                                and hmac.compare_digest(token, self.state.pairing_token)
                            )
                            if valid:
                                authenticated = True
                                self.state.mark_authenticated(websocket)
                            else:
                                auth_attempts += 1
                                self._auth_failures.append(now)
                                if len(self._auth_failures) >= 10:
                                    self._auth_locked_until = now + AUTH_LOCKOUT_SECONDS
                                failure_count = len(self._auth_failures)
                        if valid:
                            await websocket.send(json.dumps({"status": "ok", "authenticated": True}))
                        elif locked:
                            LOGGER.warning("Pairing authentication blocked; attempt count=%d", failure_count)
                            await websocket.send(json.dumps(self._error("Authentication temporarily locked.", "AUTH_LOCKED_OUT")))
                        else:
                            LOGGER.warning("Pairing authentication failure; attempt count=%d", failure_count)
                            await asyncio.sleep(1)
                            if auth_attempts >= MAX_AUTH_ATTEMPTS_PER_CONNECTION:
                                await websocket.close(1008, "Too many authentication failures")
                                break
                            await websocket.send(json.dumps(self._error("Invalid pairing token.", "AUTH_FAILED")))
                        continue
                    await websocket.send(json.dumps(self._error("Authentication required.", "UNAUTHENTICATED")))
                    continue
                if action == "get_printers":
                    try:
                        raw_printers = win32print.EnumPrinters(
                            win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
                        )
                        names = [printer[2] for printer in raw_printers]
                        default = self.state.preferred_printer or win32print.GetDefaultPrinter()
                        await websocket.send(json.dumps({
                            "status": "ready",
                            "printers": names,
                            "default": default,
                        }))
                    except (OSError, RuntimeError, pywintypes.error) as error:
                        LOGGER.exception("Printer enumeration failed")
                        await websocket.send(json.dumps(self._error(str(error), "PRINTER_LIST_FAILED")))
                    continue
                if action == "print_file":
                    started = perf_counter()
                    now = time.monotonic()
                    window_start = now - self.state.print_rate_window_seconds
                    while print_timestamps and print_timestamps[0] < window_start:
                        print_timestamps.popleft()
                    if len(print_timestamps) >= self.state.print_rate_limit:
                        await websocket.send(json.dumps(self._error("Print rate limit exceeded.", "RATE_LIMITED")))
                        continue
                    if not await self._queue_slot_available():
                        await websocket.send(json.dumps(self._error("Print queue is full.", "QUEUE_FULL")))
                        continue
                    print_timestamps.append(now)
                    try:
                        self.printing_engine.preferred_printer = self.state.preferred_printer
                        response = await self.printing_engine.print_base64(
                            payload.get("base64_data"),
                            payload.get("target_printer"),
                            payload.get("options", {"copies": 1, "duplex": "single"}),
                            target_provided="target_printer" in payload,
                        )
                        options = payload.get("options", {})
                        encoded_data = payload.get("base64_data")
                        size_bytes = (
                            (len(encoded_data.rstrip("=")) * 3) // 4
                            if isinstance(encoded_data, str)
                            else 0
                        )
                        duration_ms = round((perf_counter() - started) * 1000)
                        self.state.add_print_job({
                            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "printer": payload.get("target_printer") or self.state.preferred_printer or "",
                            "copies": payload.get("options", {}).get("copies", 1) if isinstance(payload.get("options", {}), dict) else 1,
                            "status": response.get("status", "error"),
                            "job_id": response.get("job_id", ""),
                            "size_bytes": size_bytes,
                            "duration_ms": duration_ms,
                        })
                        LOGGER.info(
                            "print job_id=%s printer=%s copies=%s duplex=%s size_bytes=%s result=%s duration_ms=%s",
                            response.get("job_id", ""),
                            payload.get("target_printer") or self.state.preferred_printer or "",
                            options.get("copies", 1) if isinstance(options, dict) else 1,
                            options.get("duplex", "single") if isinstance(options, dict) else "single",
                            size_bytes,
                            response.get("status", "error"),
                            duration_ms,
                        )
                        await websocket.send(json.dumps(response))
                    except (OSError, ValueError, TypeError, RuntimeError) as error:
                        LOGGER.exception("Print request failed")
                        await websocket.send(json.dumps(self._error(str(error), "PRINT_FAILED")))
                    finally:
                        await self._release_queue_slot()
                    continue

                await websocket.send(json.dumps(self._error("Unknown action.", "UNKNOWN_ACTION")))
        except ConnectionClosedError as error:
            LOGGER.info("WebSocket connection closed with code %s", error.code)
        except ConnectionClosed:
            LOGGER.info("WebSocket connection closed")
        except (OSError, RuntimeError) as error:
            LOGGER.exception("WebSocket connection failed")
        finally:
            self.state.remove_connection(websocket)


async def serve(state: AppState, printing_engine: PrintingEngine) -> None:
    install_exception_hooks()
    server = QDocServer(state, printing_engine)
    server._loop = asyncio.get_running_loop()
    async with websockets.serve(
        server.handler,
        LOCAL_HOST,
        LOCAL_PORT,
        max_size=state.max_payload_size_bytes,
        ping_interval=20,
        ping_timeout=20,
    ):
        while state.running:
            await asyncio.sleep(1)


def start_websocket_server(
    state: AppState,
    printing_engine: PrintingEngine,
    on_bind_error: Callable[[], None] | None = None,
) -> None:
    try:
        asyncio.run(serve(state, printing_engine))
    except OSError:
        LOGGER.exception("Unable to bind WebSocket server on %s:%s", LOCAL_HOST, LOCAL_PORT)
        if on_bind_error is not None:
            on_bind_error()
