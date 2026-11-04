"""Print a small sample PDF through the Phase 3 printing engine."""

from __future__ import annotations

import argparse
import asyncio
import base64
import sys

from printing import PrintingEngine


SAMPLE_PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


async def main() -> int:
    """Print the sample PDF using the requested printer options."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--printer", required=True)
    parser.add_argument("--copies", type=int, default=1)
    parser.add_argument("--duplex", choices=("single", "duplex", "duplexshort"), default="single")
    args = parser.parse_args()

    result = await PrintingEngine().print_base64(
        base64.b64encode(SAMPLE_PDF).decode("ascii"),
        args.printer,
        {"copies": args.copies, "duplex": args.duplex},
        target_provided=True,
    )
    sys.stdout.write(f"{result}\n")
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
