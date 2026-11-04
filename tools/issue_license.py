"""Issue an Ed25519-signed QDoc license using an external private key."""

from __future__ import annotations

import argparse
import base64
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def main() -> int:
    """Create a signed license file from command-line arguments."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--customer", required=True)
    parser.add_argument("--machine-id", required=True)
    parser.add_argument("--expires-at", required=True, help="ISO-8601 timestamp")
    parser.add_argument("--output", required=True)
    parser.add_argument("--feature", dest="features", action="append", default=[])
    parser.add_argument("--private-key-path", default=os.environ.get("QDOC_PRIVATE_KEY_PATH"))
    args = parser.parse_args()
    if not args.private_key_path:
        parser.error("--private-key-path or QDOC_PRIVATE_KEY_PATH is required")

    expires_at = datetime.fromisoformat(args.expires_at.replace("Z", "+00:00"))
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    payload = {
        "customer": args.customer,
        "machine_id": args.machine_id,
        "issued_at": datetime.now(timezone.utc).isoformat(),
        "expires_at": expires_at.astimezone(timezone.utc).isoformat(),
        "features": args.features,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    private_key = Ed25519PrivateKey.from_private_bytes(Path(args.private_key_path).read_bytes())
    Path(args.output).write_text(
        f"{_encode(payload_bytes)}.{_encode(private_key.sign(payload_bytes))}\n",
        encoding="ascii",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
