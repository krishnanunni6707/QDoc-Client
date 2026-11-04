from __future__ import annotations

import asyncio
import base64
import subprocess

import pytest

import printing


PDF = b"%PDF-1.4\n%%EOF"


def test_option_validation():
    engine = printing.PrintingEngine()
    assert engine._validate_options({"copies": 1, "duplex": "single"}) == (1, "single")
    for copies in (0, 100, True, "1"):
        assert engine._validate_options({"copies": copies})["code"] == "INVALID_OPTIONS"
    assert engine._validate_options({"duplex": "fold"})["code"] == "INVALID_OPTIONS"


@pytest.mark.asyncio
async def test_base64_pdf_validation():
    engine = printing.PrintingEngine(preferred_printer="Test Printer")
    assert (await engine.print_base64("%%%", "Test Printer", {}, target_provided=True))["code"] == "INVALID_DATA"
    invalid_pdf = base64.b64encode(b"not pdf").decode()
    assert (await engine.print_base64(invalid_pdf, "Test Printer", {}, target_provided=True))["code"] == "INVALID_PDF"
    oversized = base64.b64encode(PDF + b"x" * 20).decode()
    small = printing.PrintingEngine(preferred_printer="Test Printer", max_size_bytes=10)
    assert (await small.print_base64(oversized, "Test Printer", {}, target_provided=True))["code"] == "PAYLOAD_TOO_LARGE"


@pytest.mark.asyncio
async def test_printer_and_subprocess_results(tmp_path, monkeypatch):
    monkeypatch.setattr(printing, "app_data_dir", lambda: str(tmp_path))
    engine = printing.PrintingEngine(preferred_printer="Test Printer")
    monkeypatch.setattr(printing.win32print, "OpenPrinter", lambda *args: object())
    monkeypatch.setattr(printing.subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args, 0, "", ""))
    result = await engine.print_base64(base64.b64encode(PDF).decode(), None, {}, target_provided=False)
    assert result["status"] == "success"
    assert not list((tmp_path / "tmp").glob("*.pdf"))
    monkeypatch.setattr(printing.win32print, "OpenPrinter", lambda *args: (_ for _ in ()).throw(OSError("missing")))
    result = await engine.print_base64(base64.b64encode(PDF).decode(), "Missing", {}, target_provided=True)
    assert result["code"] == "PRINTER_NOT_FOUND"


@pytest.mark.asyncio
async def test_subprocess_failure_and_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(printing, "app_data_dir", lambda: str(tmp_path))
    engine = printing.PrintingEngine(preferred_printer="Test Printer")
    monkeypatch.setattr(printing.subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args, 2, "", "failed"))
    result = await engine.print_base64(base64.b64encode(PDF).decode(), None, {}, target_provided=False)
    assert result["code"] == "PRINT_FAILED"
    monkeypatch.setattr(printing.subprocess, "run", lambda *args, **kwargs: (_ for _ in ()).throw(subprocess.TimeoutExpired(args[0], 60)))
    result = await engine.print_base64(base64.b64encode(PDF).decode(), None, {}, target_provided=False)
    assert result["code"] == "PRINT_TIMEOUT"
    assert not list((tmp_path / "tmp").glob("*.pdf"))
