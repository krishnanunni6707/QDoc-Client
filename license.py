"""Ed25519 license verification and machine identity helpers."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from datetime import datetime, timezone
from typing import Any

import wmi
import winreg
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


PUBLIC_KEY_B64 = "8vcAe9JEULm-mJRUrUI1hiBmqjl3JhlX-lQVG8MC5Kc"
PLACEHOLDER_VALUES = {
    "",
    "none",
    "null",
    "to be filled by o.e.m.",
    "default string",
    "system serial number",
    "unknown",
}


def _usable_identity(value: object) -> str | None:
    """Return a normalized hardware identity unless it is a known placeholder."""
    normalized = str(value).strip()
    if not normalized or normalized.lower() in PLACEHOLDER_VALUES:
        return None
    return normalized


def _motherboard_serial() -> str | None:
    """Read the motherboard serial number when Windows exposes one."""
    try:
        for board in wmi.WMI().Win32_BaseBoard():
            serial = _usable_identity(getattr(board, "SerialNumber", ""))
            if serial:
                return serial
    except Exception:
        return None
    return None


def _machine_guid() -> str | None:
    """Read the Windows MachineGuid fallback identity."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "MachineGuid")
            return _usable_identity(value)
    except (OSError, FileNotFoundError):
        return None


def get_machine_id() -> str:
    """Return a stable SHA-256 machine ID suitable for license issuance."""
    identities = [value for value in (_motherboard_serial(), _machine_guid()) if value]
    if not identities:
        identities.append(_usable_identity(os.environ.get("COMPUTERNAME", "")) or "unknown-machine")
    material = "|".join(identities).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def _decode_b64(value: str) -> bytes:
    """Decode standard or URL-safe base64, accepting omitted padding."""
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _parse_expiry(value: Any) -> datetime:
    """Parse an ISO-8601 expiry timestamp."""
    if not isinstance(value, str):
        raise ValueError("License expiry is missing or invalid.")
    normalized = value.replace("Z", "+00:00")
    expiry = datetime.fromisoformat(normalized)
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    return expiry.astimezone(timezone.utc)


def verify_license(path: str, machine_id: str | None = None) -> dict[str, Any]:
    """Verify license signature, payload, machine binding, and expiry."""
    with open(path, "r", encoding="ascii") as license_file:
        encoded_payload, encoded_signature = license_file.read().strip().split(".", 1)

    payload_bytes = _decode_b64(encoded_payload)
    signature = _decode_b64(encoded_signature)
    Ed25519PublicKey.from_public_bytes(_decode_b64(PUBLIC_KEY_B64)).verify(
        signature,
        payload_bytes,
    )

    payload = json.loads(payload_bytes.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("License payload is invalid.")
    expected_machine_id = machine_id or get_machine_id()
    if payload.get("machine_id") != expected_machine_id:
        raise ValueError("License is not issued for this machine.")
    if _parse_expiry(payload.get("expires_at")) <= datetime.now(timezone.utc):
        raise ValueError("License has expired.")
    if not isinstance(payload.get("customer"), str) or not payload["customer"].strip():
        raise ValueError("License customer is missing.")
    if not isinstance(payload.get("features"), list):
        raise ValueError("License features are invalid.")
    return payload
