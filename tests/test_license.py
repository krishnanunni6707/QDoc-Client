from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import license as license_module


def _license_file(tmp_path, private_key, payload, signature_payload=None):
    payload_bytes = json.dumps(payload, separators=(",", ":")).encode()
    signed_bytes = signature_payload if signature_payload is not None else payload_bytes
    signature = private_key.sign(signed_bytes)
    encoded = ".".join(
        base64.urlsafe_b64encode(value).decode().rstrip("=")
        for value in (payload_bytes, signature)
    )
    path = tmp_path / "license.key"
    path.write_text(encoded, encoding="ascii")
    return path


@pytest.fixture
def license_material(monkeypatch):
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    monkeypatch.setattr(
        license_module,
        "PUBLIC_KEY_B64",
        base64.urlsafe_b64encode(public_key).decode().rstrip("="),
    )
    payload = {
        "customer": "Test Customer",
        "machine_id": "machine-1",
        "issued_at": datetime.now(timezone.utc).isoformat(),
        "expires_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        "features": ["print"],
    }
    return private_key, payload


def test_valid_license(tmp_path, license_material):
    private_key, payload = license_material
    assert license_module.verify_license(str(_license_file(tmp_path, private_key, payload)), "machine-1") == payload


def test_expired_license(tmp_path, license_material):
    private_key, payload = license_material
    payload["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    with pytest.raises(ValueError, match="expired"):
        license_module.verify_license(str(_license_file(tmp_path, private_key, payload)), "machine-1")


def test_wrong_machine_id(tmp_path, license_material):
    private_key, payload = license_material
    with pytest.raises(ValueError, match="machine"):
        license_module.verify_license(str(_license_file(tmp_path, private_key, payload)), "machine-2")


def test_tampered_payload(tmp_path, license_material):
    private_key, payload = license_material
    path = _license_file(tmp_path, private_key, payload)
    text = path.read_text().split(".")
    tampered = base64.urlsafe_b64encode(b"{}").decode().rstrip("=")
    path.write_text(f"{tampered}.{text[1]}", encoding="ascii")
    with pytest.raises(Exception):
        license_module.verify_license(str(path), "machine-1")


def test_tampered_signature(tmp_path, license_material):
    private_key, payload = license_material
    path = _license_file(tmp_path, private_key, payload)
    encoded_payload, encoded_signature = path.read_text().split(".")
    replacement = ("A" if encoded_signature[0] != "A" else "B") + encoded_signature[1:]
    path.write_text(f"{encoded_payload}.{replacement}", encoding="ascii")
    with pytest.raises(Exception):
        license_module.verify_license(str(path), "machine-1")


@pytest.mark.parametrize("contents", ["", "not-a-license", "one.two.three"])
def test_malformed_license(tmp_path, contents):
    path = tmp_path / "bad.key"
    path.write_text(contents, encoding="ascii")
    with pytest.raises(Exception):
        license_module.verify_license(str(path), "machine-1")


def test_missing_license(tmp_path):
    with pytest.raises(FileNotFoundError):
        license_module.verify_license(str(tmp_path / "missing.key"), "machine-1")
