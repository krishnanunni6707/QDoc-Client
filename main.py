"""QDoc application startup and background-thread orchestration."""

from __future__ import annotations

import argparse
import logging
import os
import queue
import sys
import threading
import tkinter as tk

import pystray
import win32api
import win32con
import win32event
import winerror
from PIL import Image, ImageDraw

from config import AppState, LICENSE_PATH
from license import get_machine_id, verify_license
from logging_setup import configure_logging, install_exception_hooks
from paths import resource_path
from printing import PrintingEngine
from server import LOCAL_PORT, start_websocket_server
from ui import QDocUI


LOGGER = logging.getLogger(__name__)
MUTEX_NAME = "QDocLocalPrinterEngineMutex"


def load_logo(size: tuple[int, int] = (64, 64)) -> Image.Image:
    path = resource_path("logo.png")
    if os.path.exists(path):
        try:
            return Image.open(path).resize(size)
        except OSError:
            pass
    image = Image.new("RGB", size, (110, 68, 255))
    ImageDraw.Draw(image).text((size[0] // 4, size[1] // 3), "QDoc", fill="white")
    return image


def check_license(state: AppState) -> bool:
    machine_id = get_machine_id()
    if not os.path.exists(LICENSE_PATH):
        return False
    try:
        state.set_license_payload(verify_license(str(LICENSE_PATH), machine_id))
        return True
    except Exception:
        return False


def acquire_mutex() -> object | None:
    mutex = win32event.CreateMutex(None, False, MUTEX_NAME)
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        win32api.MessageBox(0, "QDoc is already running", "QDoc", win32con.MB_OK | win32con.MB_ICONWARNING)
        return None
    return mutex


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--show-machine-id", action="store_true")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    if args.show_machine_id:
        output = getattr(sys, "stdout", None)
        if output is not None:
            output.write(f"{get_machine_id()}\n")
        return
    mutex = acquire_mutex()
    if mutex is None:
        return

    state = AppState()
    log_path = configure_logging(state.log_level, debug=args.debug)

    def fatal_error(path: str) -> None:
        win32api.MessageBox(0, f"QDoc encountered a fatal error.\n\nLog file: {path}", "QDoc Error", win32con.MB_OK | win32con.MB_ICONERROR)

    install_exception_hooks(fatal_callback=fatal_error)
    LOGGER.info("Starting QDoc client")
    commands: queue.Queue[tuple[str, object | None]] = queue.Queue()
    root = tk.Tk()

    def quit_app() -> None:
        state.running = False
        if state.tray_icon is not None:
            state.tray_icon.stop()
        root.destroy()

    services_started = False

    def start_services() -> None:
        nonlocal services_started
        if services_started:
            return
        services_started = True
        state.running = True
        printing_engine = PrintingEngine(
            preferred_printer=state.preferred_printer,
            max_size_bytes=state.max_payload_size_bytes,
        )

        def server_bind_error() -> None:
            commands.put(("port_error", None))

        server_thread = threading.Thread(
            target=start_websocket_server,
            args=(state, printing_engine, server_bind_error),
            daemon=True,
        )
        server_thread.start()

        def tray_open(_: object, __: object) -> None:
            commands.put(("show_dashboard", None))

        def tray_link(_: object, __: object) -> None:
            commands.put(("show_link_tab", None))

        def tray_logs(_: object, __: object) -> None:
            commands.put(("open_logs", None))

        def tray_quit(_: object, __: object) -> None:
            commands.put(("quit", None))

        state.tray_icon = pystray.Icon(
            "QDoc",
            load_logo(),
            title="QDoc Local Printer Engine",
            menu=pystray.Menu(
                pystray.MenuItem("Open Control Dashboard", tray_open),
                pystray.MenuItem("Link Web Account", tray_link),
                pystray.MenuItem("Open Log Folder", tray_logs),
                pystray.MenuItem("Exit Application", tray_quit),
            ),
        )
        threading.Thread(target=state.tray_icon.run, daemon=True).start()

    ui = QDocUI(root, state, commands, quit_app, on_license_ready=start_services)
    state.root_window = root
    state.dashboard_app = ui
    if check_license(state):
        ui.show_overview()
        start_services()
    else:
        ui.show_license_setup()
    root.mainloop()


if __name__ == "__main__":
    main()
