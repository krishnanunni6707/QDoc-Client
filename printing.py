"""Serialized, validated PDF printing through the bundled SumatraPDF binary."""

from __future__ import annotations

import asyncio
import base64
import binascii
import os
import subprocess
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import win32print

from paths import app_data_dir, resource_path


DEFAULT_MAX_PAYLOAD_SIZE_BYTES = 35 * 1024 * 1024
PRINT_TIMEOUT_SECONDS = 60

# TODO(Phase 8): Bundle vendor\SumatraPDF.exe in the PyInstaller build.
SUMATRA_PATH = resource_path(os.path.join("vendor", "SumatraPDF.exe"))


class PrintingEngine:
    """Validate and print PDF jobs without blocking the asyncio event loop."""

    def __init__(
        self,
        preferred_printer: str | None = None,
        max_size_bytes: int = DEFAULT_MAX_PAYLOAD_SIZE_BYTES,
    ) -> None:
        self.preferred_printer = preferred_printer
        self.max_size_bytes = max_size_bytes
        self.temp_dir = Path(app_data_dir()) / "tmp"
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self._lock = asyncio.Lock()

    def cleanup_stale_temp_files(self) -> None:
        """Delete temporary PDF files older than one hour."""
        cutoff = datetime.now().timestamp() - timedelta(hours=1).total_seconds()
        for path in self.temp_dir.glob("qdoc_*.pdf"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
            except OSError:
                continue

    @staticmethod
    def _response(
        job_id: str,
        status: str,
        message: str,
        code: str | None = None,
    ) -> dict[str, Any]:
        response: dict[str, Any] = {
            "status": status,
            "message": message,
            "job_id": job_id,
        }
        if code:
            response["code"] = code
        return response

    def _validate_options(self, options: Any) -> tuple[int, str] | dict[str, Any]:
        if not isinstance(options, dict):
            return self._response("", "error", "Print options must be an object.", "INVALID_OPTIONS")

        copies = options.get("copies", 1)
        duplex = options.get("duplex", "single")
        if isinstance(copies, bool) or not isinstance(copies, int) or not 1 <= copies <= 99:
            return self._response("", "error", "Copies must be an integer from 1 to 99.", "INVALID_OPTIONS")
        if duplex not in {"single", "duplex", "duplexshort"}:
            return self._response(
                "",
                "error",
                "Duplex must be single, duplex, or duplexshort.",
                "INVALID_OPTIONS",
            )
        return copies, duplex

    def _validate_printer(self, printer_name: Any) -> tuple[str, Any] | dict[str, Any]:
        if not isinstance(printer_name, str) or not printer_name.strip():
            return self._response(
                "",
                "error",
                "No printer was selected or configured.",
                "PRINTER_NOT_FOUND",
            )

        normalized_name = printer_name.strip()
        handle = None
        try:
            handle = win32print.OpenPrinter(
                normalized_name,
                {"DesiredAccess": win32print.PRINTER_ACCESS_USE},
            )
            return normalized_name, handle
        except Exception as error:
            return self._response(
                "",
                "error",
                f"Printer '{normalized_name}' was not found: {error}",
                "PRINTER_NOT_FOUND",
            )

    def _run_print(
        self,
        pdf_bytes: bytes,
        printer_name: str,
        copies: int,
        duplex: str,
    ) -> tuple[str | None, str | None]:
        temp_path = self.temp_dir / f"qdoc_{uuid.uuid4().hex}.pdf"
        handle = None
        try:
            validated_printer = self._validate_printer(printer_name)
            if isinstance(validated_printer, dict):
                return validated_printer["message"], validated_printer.get("code")
            _, handle = validated_printer

            temp_path.write_bytes(pdf_bytes)
            command = [
                SUMATRA_PATH,
                "-print-to",
                printer_name,
                "-print-settings",
                f"{copies}x,{ {'single': 'simplex', 'duplex': 'duplex', 'duplexshort': 'duplexshort'}[duplex] }",
                "-silent",
                str(temp_path),
            ]
            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=PRINT_TIMEOUT_SECONDS,
            )
            if result.returncode == 0:
                return None, None
            details = (result.stderr or result.stdout or "").strip()
            return (
                f"SumatraPDF exited with code {result.returncode}" + (f": {details}" if details else "."),
                "PRINT_FAILED",
            )
        except subprocess.TimeoutExpired:
            return f"Printing timed out after {PRINT_TIMEOUT_SECONDS} seconds.", "PRINT_TIMEOUT"
        except (OSError, ValueError) as error:
            return str(error), "PRINT_FAILED"
        finally:
            if handle is not None:
                try:
                    win32print.ClosePrinter(handle)
                except Exception:
                    pass
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass

    async def print_base64(
        self,
        encoded_pdf: Any,
        target_printer: Any,
        options: Any,
        *,
        target_provided: bool,
    ) -> dict[str, Any]:
        """Validate and print a base64-encoded PDF, returning a wire-compatible response."""
        job_id = uuid.uuid4().hex
        if not isinstance(encoded_pdf, str) or not encoded_pdf:
            return self._response(job_id, "error", "Missing base64 data attributes", "INVALID_DATA")

        selected_printer = target_printer if target_provided else self.preferred_printer
        if target_provided and not isinstance(selected_printer, str):
            return self._response(job_id, "error", "Printer name must be a string.", "PRINTER_NOT_FOUND")

        validated_options = self._validate_options(options)
        if isinstance(validated_options, dict):
            validated_options["job_id"] = job_id
            return validated_options
        copies, duplex = validated_options

        try:
            pdf_bytes = base64.b64decode(encoded_pdf, validate=True)
        except (binascii.Error, ValueError):
            return self._response(job_id, "error", "Invalid base64 PDF data.", "INVALID_DATA")
        if len(pdf_bytes) > self.max_size_bytes:
            return self._response(job_id, "error", "Decoded PDF exceeds the size limit.", "PAYLOAD_TOO_LARGE")
        if not pdf_bytes.startswith(b"%PDF-"):
            return self._response(job_id, "error", "Decoded data is not a valid PDF.", "INVALID_PDF")

        if not isinstance(selected_printer, str) or not selected_printer.strip():
            return self._response(job_id, "error", "No printer was selected or configured.", "PRINTER_NOT_FOUND")

        async with self._lock:
            loop = asyncio.get_running_loop()
            error, code = await loop.run_in_executor(
                None,
                self._run_print,
                pdf_bytes,
                selected_printer.strip(),
                copies,
                duplex,
            )
        if error:
            return self._response(job_id, "error", error, code)
        return self._response(job_id, "success", "Document submitted to printer stack")
