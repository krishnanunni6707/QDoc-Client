from __future__ import annotations

import asyncio
import json

import pytest
import websockets

import server
from config import AppState
from printing import PrintingEngine


class FakeRequest:
    def __init__(self, origin="http://example.test"):
        self.headers = {}
        if origin is not None:
            self.headers["Origin"] = origin


class FakeWebSocket:
    def __init__(self, messages, origin="http://example.test"):
        self.request = FakeRequest(origin)
        self.messages = iter(messages)
        self.sent = []
        self.closed = None

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self.messages)
        except StopIteration:
            raise StopAsyncIteration

    async def send(self, value):
        self.sent.append(json.loads(value))

    async def close(self, code, reason):
        self.closed = (code, reason)


class FakeEngine:
    async def print_base64(self, *args, **kwargs):
        return {"status": "success", "message": "ok", "job_id": "job-1"}


def make_server(monkeypatch, **settings):
    state = AppState()
    state._settings.update({"ALLOWED_ORIGIN": "http://example.test", **settings})
    monkeypatch.setattr(server.asyncio, "sleep", _no_sleep)
    return server.QDocServer(state, FakeEngine()), state


async def _no_sleep(_seconds):
    return None


def test_origin_normalization():
    assert server._origin_allowed("HTTP://Example.Test", "http://example.test:80")
    assert server._origin_allowed("https://EXAMPLE.TEST", "https://example.test:443")
    assert not server._origin_allowed(None, "http://example.test")
    assert not server._origin_allowed("http://other.test", "http://example.test")
    assert not server._origin_allowed("http://example.test:81", "http://example.test")


@pytest.mark.asyncio
async def test_pairing_auth_flow_and_three_failures(monkeypatch):
    qdoc_server, state = make_server(monkeypatch)
    websocket = FakeWebSocket(
        [
            json.dumps({"action": "ping"}),
            json.dumps({"action": "get_printers"}),
            json.dumps({"action": "auth", "token": "wrong"}),
            json.dumps({"action": "auth", "token": "wrong"}),
            json.dumps({"action": "auth", "token": "wrong"}),
        ]
    )
    await qdoc_server.handler(websocket)
    assert websocket.sent[0]["status"] == "ok"
    assert websocket.sent[1]["code"] == "UNAUTHENTICATED"
    assert websocket.closed[0] == 1008
    assert state.connection_count == 0


@pytest.mark.asyncio
async def test_auth_success_allows_print_and_rate_limit(monkeypatch):
    qdoc_server, state = make_server(monkeypatch, PRINT_RATE_LIMIT=1)
    websocket = FakeWebSocket(
        [
            json.dumps({"action": "auth", "token": state.pairing_token}),
            json.dumps({"action": "print_file", "base64_data": "bad"}),
            json.dumps({"action": "print_file", "base64_data": "bad"}),
        ]
    )
    await qdoc_server.handler(websocket)
    assert websocket.sent[0]["authenticated"] is True
    assert websocket.sent[-1]["code"] == "RATE_LIMITED"


@pytest.mark.asyncio
async def test_lockout_and_queue_full(monkeypatch):
    qdoc_server, state = make_server(monkeypatch, MAX_QUEUED_PRINT_JOBS=1)
    qdoc_server._queued_jobs = 1
    websocket = FakeWebSocket(
        [json.dumps({"action": "auth", "token": state.pairing_token}), json.dumps({"action": "print_file", "base64_data": "bad"})]
    )
    await qdoc_server.handler(websocket)
    assert websocket.sent[-1]["code"] == "QUEUE_FULL"

    qdoc_server, state = make_server(monkeypatch)
    for _ in range(10):
        websocket = FakeWebSocket([json.dumps({"action": "auth", "token": "bad"})])
        await qdoc_server.handler(websocket)
    assert qdoc_server._auth_locked_until > 0


@pytest.mark.asyncio
async def test_malformed_and_unknown_actions(monkeypatch):
    qdoc_server, state = make_server(monkeypatch)
    websocket = FakeWebSocket(
        ["{", json.dumps({"action": "auth", "token": state.pairing_token}), json.dumps({"action": "nope"})]
    )
    await qdoc_server.handler(websocket)
    assert websocket.sent[0]["code"] == "BAD_REQUEST"
    assert websocket.sent[2]["code"] == "UNKNOWN_ACTION"


@pytest.mark.asyncio
async def test_max_size_enforcement(monkeypatch):
    state = AppState()
    state._settings.update({"ALLOWED_ORIGIN": "http://example.test", "MAX_PAYLOAD_SIZE_BYTES": 10})
    qdoc_server = server.QDocServer(state, FakeEngine())
    captured = {}

    class FakeServerContext:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    def fake_serve(*args, **kwargs):
        captured.update(kwargs)
        return FakeServerContext()

    async def stop_after_tick(_seconds):
        state.running = False

    monkeypatch.setattr(server.websockets, "serve", fake_serve)
    monkeypatch.setattr(server.asyncio, "sleep", stop_after_tick)
    await server.serve(state, qdoc_server.printing_engine)
    assert captured["max_size"] == 10
    assert captured["ping_interval"] == 20
    assert captured["ping_timeout"] == 20


@pytest.mark.asyncio
async def test_websocket_integration(monkeypatch):
    state = AppState()
    state._settings.update({"ALLOWED_ORIGIN": "http://example.test"})
    qdoc_server = server.QDocServer(state, FakeEngine())
    monkeypatch.setattr(server.win32print, "EnumPrinters", lambda flags: [(0, 0, "Test Printer")])
    monkeypatch.setattr(server.win32print, "GetDefaultPrinter", lambda: "Test Printer")
    async with websockets.serve(qdoc_server.handler, "127.0.0.1", 0) as listener:
        port = listener.sockets[0].getsockname()[1]
        async with websockets.connect(
            f"ws://127.0.0.1:{port}",
            origin="http://example.test",
        ) as websocket:
            await websocket.send(json.dumps({"action": "auth", "token": state.pairing_token}))
            auth_response = json.loads(await websocket.recv())
            assert auth_response == {"status": "ok", "authenticated": True}
            await websocket.send(json.dumps({"action": "get_printers"}))
            printers_response = json.loads(await websocket.recv())
            assert printers_response["printers"] == ["Test Printer"]
            await websocket.send(json.dumps({
                "action": "print_file",
                "base64_data": "JVBERi0xLjQKJSVFT0Y=",
                "target_printer": "Test Printer",
                "options": {"copies": 1, "duplex": "single"},
            }))
            print_response = json.loads(await websocket.recv())
            assert print_response["status"] == "success"
            assert print_response["job_id"] == "job-1"


@pytest.mark.asyncio
async def test_open_mode_tracks_connected_site_count(monkeypatch):
    state = AppState()
    state._settings.update({"ALLOWED_ORIGIN": "http://example.test", "require_pairing": False})
    qdoc_server = server.QDocServer(state, FakeEngine())
    seen_authenticated = []

    class ConnectedCheckSocket(FakeWebSocket):
        async def __anext__(self):
            seen_authenticated.append(state.authenticated_count)
            return await super().__anext__()

    websocket = ConnectedCheckSocket([json.dumps({"action": "ping"})])
    await qdoc_server.handler(websocket)
    assert seen_authenticated[0] == 1
    assert state.authenticated_count == 0
