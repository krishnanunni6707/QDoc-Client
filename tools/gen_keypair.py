"""Generate an Ed25519 license key pair without writing secrets to the repo."""

from __future__ import annotations

import argparse
import base64
import sys
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def main() -> int:
    """Generate a private key at the configured external path and print the public key."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-key-path", default=os.environ.get("QDOC_PRIVATE_KEY_PATH"))
    args = parser.parse_args()
    if not args.private_key_path:
        parser.error("--private-key-path or QDOC_PRIVATE_KEY_PATH is required")

    private_path = Path(args.private_key_path).expanduser().resolve()
    private_path.parent.mkdir(parents=True, exist_ok=True)
    private_key = Ed25519PrivateKey.generate()
    private_path.write_bytes(
        private_key.private_bytes(
            serialization.Encoding.Raw,
            serialization.PrivateFormat.Raw,
            serialization.NoEncryption(),
        )
    )
    public_key = private_key.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    )
    sys.stdout.write(f"{base64.urlsafe_b64encode(public_key).decode('ascii').rstrip('=')}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
