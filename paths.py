"""Path helpers for bundled resources and QDoc application data."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def resource_path(name: str) -> str:
    """Return the absolute path to a bundled resource."""
    bundle_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return str(bundle_dir / name)


def app_data_dir() -> str:
    """Return and create the per-user QDoc application data directory."""
    appdata = os.environ.get("APPDATA")
    base_dir = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    data_dir = base_dir / "QDoc"
    data_dir.mkdir(parents=True, exist_ok=True)
    return str(data_dir)
