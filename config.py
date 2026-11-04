"""Persistent, thread-safe application state for QDoc."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from paths import app_data_dir


CONFIG_PATH = Path(app_data_dir()) / "qdoc_config.json"
LICENSE_PATH = Path(app_data_dir()) / "license.key"

DEFAULT_CONFIG: dict[str, Any] = {
    "ALLOWED_ORIGIN": "",
    "USER_PREFERRED_PRINTER": None,
    "pairing_token": None,
}


def _validated_config(raw: Any) -> dict[str, Any]:
    """Validate persisted settings and return safe defaults for invalid values."""
    if not isinstance(raw, dict):
        return DEFAULT_CONFIG.copy()

    allowed_origin = raw.get("ALLOWED_ORIGIN", "")
    preferred_printer = raw.get("USER_PREFERRED_PRINTER")
    pairing_token = raw.get("pairing_token")
    return {
        "ALLOWED_ORIGIN": allowed_origin if isinstance(allowed_origin, str) else "",
        "USER_PREFERRED_PRINTER": preferred_printer if isinstance(preferred_printer, str) else None,
        "pairing_token": pairing_token if isinstance(pairing_token, str) else None,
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
        self._running = True
        self._client_connected = False
        self._root_window: Any = None
        self._dashboard_app: Any = None
        self._tray_icon: Any = None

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

    @property
    def client_connected(self) -> bool:
        with self._lock:
            return self._client_connected

    @client_connected.setter
    def client_connected(self, value: bool) -> None:
        with self._lock:
            self._client_connected = value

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
