"""Persistent, thread-safe application state for QDoc."""

from __future__ import annotations

import json
import os
import secrets
import tempfile
import threading
from collections import deque
from pathlib import Path
from typing import Any

from paths import app_data_dir


CONFIG_PATH = Path(app_data_dir()) / "qdoc_config.json"
LICENSE_PATH = Path(app_data_dir()) / "license.key"

DEFAULT_CONFIG: dict[str, Any] = {
    "ALLOWED_ORIGIN": "",
    "USER_PREFERRED_PRINTER": None,
    "pairing_token": None,
    "require_pairing": True,
    "MAX_PAYLOAD_SIZE_BYTES": 35 * 1024 * 1024,
    "PRINT_RATE_LIMIT": 10,
    "PRINT_RATE_WINDOW_SECONDS": 60,
    "MAX_QUEUED_PRINT_JOBS": 20,
    "log_level": "INFO",
}


def _validated_config(raw: Any) -> dict[str, Any]:
    """Validate persisted settings and return safe defaults for invalid values."""
    if not isinstance(raw, dict):
        return DEFAULT_CONFIG.copy()

    allowed_origin = raw.get("ALLOWED_ORIGIN", "")
    preferred_printer = raw.get("USER_PREFERRED_PRINTER")
    pairing_token = raw.get("pairing_token")
    require_pairing = raw.get("require_pairing", DEFAULT_CONFIG["require_pairing"])
    max_payload_size = raw.get("MAX_PAYLOAD_SIZE_BYTES", DEFAULT_CONFIG["MAX_PAYLOAD_SIZE_BYTES"])
    print_rate_limit = raw.get("PRINT_RATE_LIMIT", DEFAULT_CONFIG["PRINT_RATE_LIMIT"])
    print_rate_window = raw.get("PRINT_RATE_WINDOW_SECONDS", DEFAULT_CONFIG["PRINT_RATE_WINDOW_SECONDS"])
    max_queued_jobs = raw.get("MAX_QUEUED_PRINT_JOBS", DEFAULT_CONFIG["MAX_QUEUED_PRINT_JOBS"])
    log_level = raw.get("log_level", DEFAULT_CONFIG["log_level"])
    return {
        "ALLOWED_ORIGIN": allowed_origin if isinstance(allowed_origin, str) else "",
        "USER_PREFERRED_PRINTER": preferred_printer if isinstance(preferred_printer, str) else None,
        "pairing_token": pairing_token if isinstance(pairing_token, str) else None,
        "require_pairing": require_pairing if isinstance(require_pairing, bool) else DEFAULT_CONFIG["require_pairing"],
        "MAX_PAYLOAD_SIZE_BYTES": max_payload_size if isinstance(max_payload_size, int) and max_payload_size > 0 else DEFAULT_CONFIG["MAX_PAYLOAD_SIZE_BYTES"],
        "PRINT_RATE_LIMIT": print_rate_limit if isinstance(print_rate_limit, int) and print_rate_limit > 0 else DEFAULT_CONFIG["PRINT_RATE_LIMIT"],
        "PRINT_RATE_WINDOW_SECONDS": print_rate_window if isinstance(print_rate_window, int) and print_rate_window > 0 else DEFAULT_CONFIG["PRINT_RATE_WINDOW_SECONDS"],
        "MAX_QUEUED_PRINT_JOBS": max_queued_jobs if isinstance(max_queued_jobs, int) and max_queued_jobs > 0 else DEFAULT_CONFIG["MAX_QUEUED_PRINT_JOBS"],
        "log_level": log_level.upper() if isinstance(log_level, str) and log_level.upper() in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"} else DEFAULT_CONFIG["log_level"],
    }


def load_config() -> dict[str, Any]:
    """Load persisted settings, falling back safely when JSON is corrupt."""
    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as config_file:
            return _validated_config(json.load(config_file))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return DEFAULT_CONFIG.copy()


def save_config(config: dict[str, Any]) -> bool:
    """Atomically persist validated settings to the QDoc data directory."""
    validated = _validated_config(config)
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=CONFIG_PATH.parent,
            prefix=f"{CONFIG_PATH.name}.",
            suffix=".tmp",
            delete=False,
        ) as temp_file:
            json.dump(validated, temp_file, indent=2)
            temp_file.flush()
            os.fsync(temp_file.fileno())
            temp_path = temp_file.name
        os.replace(temp_path, CONFIG_PATH)
        return True
    except OSError:
        if temp_path:
            try:
                os.unlink(temp_path)
            except OSError:
                pass
        return False


class AppState:
    """Thread-safe mutable state shared by the server, tray, and dashboard."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        settings = load_config()
        self._settings = settings
        if self._settings["pairing_token"] is None:
            self._settings["pairing_token"] = secrets.token_urlsafe(32)
            save_config(self._settings)
        self._running = True
        self._active_connections: set[Any] = set()
        self._authenticated_connections: set[Any] = set()
        self._root_window: Any = None
        self._dashboard_app: Any = None
        self._tray_icon: Any = None
        self._connection_closer: Any = None
        self._print_jobs: deque[dict[str, Any]] = deque(maxlen=20)
        self._license_payload: dict[str, Any] = {}

    def _set_setting(self, key: str, value: Any) -> bool:
        with self._lock:
            self._settings[key] = value
            return save_config(self._settings)

    @property
    def running(self) -> bool:
        with self._lock:
            return self._running

    @running.setter
    def running(self, value: bool) -> None:
        with self._lock:
            self._running = value

    def add_connection(self, connection: Any) -> None:
        with self._lock:
            self._active_connections.add(connection)

    def remove_connection(self, connection: Any) -> None:
        with self._lock:
            self._active_connections.discard(connection)
            self._authenticated_connections.discard(connection)

    def mark_authenticated(self, connection: Any) -> None:
        with self._lock:
            self._authenticated_connections.add(connection)

    @property
    def authenticated_count(self) -> int:
        with self._lock:
            return len(self._authenticated_connections)

    def set_connection_closer(self, closer: Any) -> None:
        with self._lock:
            self._connection_closer = closer

    def close_connections(self) -> None:
        with self._lock:
            closer = self._connection_closer
        if closer is not None:
            closer()

    @property
    def connection_count(self) -> int:
        with self._lock:
            return len(self._active_connections)

    def active_connections(self) -> list[Any]:
        with self._lock:
            return list(self._active_connections)

    def add_print_job(self, job: dict[str, Any]) -> None:
        with self._lock:
            self._print_jobs.append(dict(job))

    def print_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._print_jobs)

    def set_license_payload(self, payload: dict[str, Any]) -> None:
        with self._lock:
            self._license_payload = dict(payload)

    @property
    def license_payload(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._license_payload)

    @property
    def max_payload_size_bytes(self) -> int:
        with self._lock:
            return int(self._settings["MAX_PAYLOAD_SIZE_BYTES"])

    @property
    def require_pairing(self) -> bool:
        with self._lock:
            return bool(self._settings["require_pairing"])

    @property
    def pairing_token(self) -> str:
        with self._lock:
            return str(self._settings["pairing_token"])

    def regenerate_pairing_token(self) -> bool:
        with self._lock:
            self._settings["pairing_token"] = secrets.token_urlsafe(32)
            saved = save_config(self._settings)
        if saved:
            self.close_connections()
        return saved

    @property
    def print_rate_limit(self) -> int:
        with self._lock:
            return int(self._settings["PRINT_RATE_LIMIT"])

    @property
    def print_rate_window_seconds(self) -> int:
        with self._lock:
            return int(self._settings["PRINT_RATE_WINDOW_SECONDS"])

    @property
    def max_queued_print_jobs(self) -> int:
        with self._lock:
            return int(self._settings["MAX_QUEUED_PRINT_JOBS"])

    @property
    def log_level(self) -> str:
        with self._lock:
            return str(self._settings["log_level"])

    @property
    def allowed_origin(self) -> str:
        with self._lock:
            return str(self._settings["ALLOWED_ORIGIN"])

    def set_allowed_origin(self, value: str) -> bool:
        return self._set_setting("ALLOWED_ORIGIN", value)

    @property
    def preferred_printer(self) -> str | None:
        with self._lock:
            return self._settings["USER_PREFERRED_PRINTER"]

    def set_preferred_printer(self, value: str | None) -> bool:
        return self._set_setting("USER_PREFERRED_PRINTER", value)

    @property
    def root_window(self) -> Any:
        with self._lock:
            return self._root_window

    @root_window.setter
    def root_window(self, value: Any) -> None:
        with self._lock:
            self._root_window = value

    @property
    def dashboard_app(self) -> Any:
        with self._lock:
            return self._dashboard_app

    @dashboard_app.setter
    def dashboard_app(self, value: Any) -> None:
        with self._lock:
            self._dashboard_app = value

    @property
    def tray_icon(self) -> Any:
        with self._lock:
            return self._tray_icon

    @tray_icon.setter
    def tray_icon(self, value: Any) -> None:
        with self._lock:
            self._tray_icon = value
