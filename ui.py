"""Tkinter dashboard and UI-thread command dispatcher."""

from __future__ import annotations

import os
import queue
import shutil
import sys
import tkinter as tk
import winreg
import platform
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any
from urllib.parse import urlsplit

from config import AppState, LICENSE_PATH
from license import get_machine_id, verify_license
from paths import app_data_dir, resource_path
from server import LOCAL_PORT
import win32print
from logging_setup import recent_log_lines
from version import VERSION


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _validate_origin(value: str) -> tuple[bool, str]:
    parsed = urlsplit(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False, "Origin must use http or https and include a valid host."
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment or parsed.username:
        return False, "Origin must not contain a path, query, fragment, or credentials."
    try:
        parsed.port
    except ValueError:
        return False, "Origin contains an invalid port."
    return True, f"{parsed.scheme}://{parsed.netloc}"


def _startup_enabled() -> bool:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        try:
            winreg.QueryValueEx(key, "QDoc")
            return True
        except FileNotFoundError:
            return False


def _set_startup(enabled: bool) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled and getattr(sys, "frozen", False):
            winreg.SetValueEx(key, "QDoc", 0, winreg.REG_SZ, f'"{sys.executable}"')
        else:
            try:
                winreg.DeleteValue(key, "QDoc")
            except FileNotFoundError:
                pass


class QDocUI:
    def __init__(
        self,
        root: tk.Tk,
        state: AppState,
        commands: Any,
        on_quit: Any,
        on_license_ready: Any = None,
    ) -> None:
        self.root = root
        self.state = state
        self.commands = commands
        self.on_quit = on_quit
        self.on_license_ready = on_license_ready
        self.root.title("QDoc Control Engine")
        self.root.geometry("760x560")
        self.root.resizable(False, False)
        self.root.configure(bg="#FBFBFC")
        self.root.protocol("WM_DELETE_WINDOW", self.on_quit)
        self._build()
        self.poll_commands()

    def _build(self) -> None:
        self.header = tk.Frame(self.root, bg="#1A1C23", height=65)
        self.header.pack(fill="x")
        self.header.pack_propagate(False)
        tk.Label(self.header, text="QDoc Local Service Manager", fg="white", bg="#1A1C23", font=("Segoe UI", 14, "bold")).pack(side="left", padx=20)
        self.badge = tk.Label(self.header, text="STANDBY", fg="white", bg="#D97706", padx=12, pady=4)
        self.badge.pack(side="right", padx=20, pady=16)
        body = tk.Frame(self.root, bg="#FBFBFC")
        body.pack(fill="both", expand=True)
        sidebar = tk.Frame(body, bg="#2D3142", width=200)
        sidebar.pack(fill="y", side="left")
        sidebar.pack_propagate(False)
        opts = {"font": ("Segoe UI", 10, "bold"), "fg": "white", "bg": "#3F445B", "relief": "flat", "pady": 8}
        tk.Button(sidebar, text="Server Status", command=self.show_overview, **opts).pack(fill="x", padx=10, pady=3)
        tk.Button(sidebar, text="Link Account", command=self.show_link, **opts).pack(fill="x", padx=10, pady=3)
        tk.Button(sidebar, text="Printer Profiles", command=self.show_printers, **opts).pack(fill="x", padx=10, pady=3)
        tk.Button(sidebar, text="Hide Dashboard", command=self.hide, fg="#9CA3AF", bg="#232733", relief="flat").pack(fill="x", side="bottom", padx=10, pady=15)
        self.content = tk.Frame(body, bg="#FBFBFC", padx=25, pady=20)
        self.content.pack(fill="both", expand=True)
        self.show_overview()

    def _available_printers(self) -> tuple[list[str], str | None]:
        try:
            printers = [
                printer[2]
                for printer in win32print.EnumPrinters(
                    win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
                )
                if len(printer) > 2 and printer[2]
            ]
            return printers, None
        except (OSError, RuntimeError) as error:
            return [], str(error)

    def _render_printers(self) -> None:
        printers, error = self._available_printers()
        section = tk.LabelFrame(
            self.content,
            text="Available printers",
            bg="#FBFBFC",
            padx=10,
            pady=8,
        )
        section.pack(fill="x", pady=(0, 10))
        if error:
            tk.Label(
                section,
                text=f"Unable to enumerate printers: {error}",
                fg="#B91C1C",
                bg="#FBFBFC",
                anchor="w",
            ).pack(fill="x")
        elif printers:
            for printer in printers:
                tk.Label(section, text=printer, bg="#FBFBFC", anchor="w").pack(fill="x")
        else:
            tk.Label(
                section,
                text="No Windows printers were found.",
                fg="#4B5563",
                bg="#FBFBFC",
                anchor="w",
            ).pack(fill="x")

    def show_license_setup(self) -> None:
        self.clear()
        machine_id = get_machine_id()
        tk.Label(
            self.content,
            text="License required",
            font=("Segoe UI", 14, "bold"),
            bg="#FBFBFC",
        ).pack(anchor="w")
        tk.Label(
            self.content,
            text="Send this Device ID to the license issuer. Then import the issued .key file.",
            bg="#FBFBFC",
            justify="left",
        ).pack(anchor="w", pady=(14, 8))
        device_id = tk.Entry(self.content, width=70, readonlybackground="white")
        device_id.insert(0, machine_id)
        device_id.configure(state="readonly")
        device_id.pack(anchor="w", pady=(0, 8))
        buttons = tk.Frame(self.content, bg="#FBFBFC")
        buttons.pack(anchor="w")

        def copy_device_id() -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append(machine_id)
            self.root.update()
            messagebox.showinfo("Device ID", "Device ID copied to the clipboard.")

        tk.Button(buttons, text="Copy Device ID", command=copy_device_id).pack(side="left", padx=(0, 8))
        tk.Button(buttons, text="Import License", command=self.import_license).pack(side="left")
        tk.Label(
            self.content,
            text="QDoc will start printing only after a valid license is imported.",
            fg="#B45309",
            bg="#FBFBFC",
        ).pack(anchor="w", pady=16)
        self._render_printers()

    def clear(self) -> None:
        for child in self.content.winfo_children():
            child.destroy()

    def show_overview(self) -> None:
        self.clear()
        tk.Label(self.content, text="System Service Status", font=("Segoe UI", 14, "bold"), bg="#FBFBFC").pack(anchor="w")
        payload = self.state.license_payload
        expiry = payload.get("expires_at", "Unknown")
        tk.Label(self.content, text=f"License customer: {payload.get('customer', 'Unknown')}\nLicense expiry: {expiry}\nConnections: {self.state.connection_count}\nAuthenticated connections: {self.state.authenticated_count}\nPairing required: {self.state.require_pairing}", justify="left", bg="#FBFBFC").pack(anchor="w", pady=12)
        self._render_printers()
        tk.Button(self.content, text="Copy diagnostics", command=self.copy_diagnostics).pack(anchor="w", pady=(0, 8))
        jobs = tk.LabelFrame(self.content, text="Last 20 print jobs", bg="#FBFBFC")
        jobs.pack(fill="both", expand=True)
        tree = ttk.Treeview(jobs, columns=("time", "printer", "copies", "status", "job_id"), show="headings", height=12)
        for column in tree["columns"]:
            tree.heading(column, text=column.title())
        tree.pack(fill="both", expand=True)
        for job in self.state.print_jobs():
            tree.insert("", "end", values=tuple(job.get(column, "") for column in tree["columns"]))

    def copy_diagnostics(self) -> None:
        try:
            printers = [
                printer[2]
                for printer in win32print.EnumPrinters(
                    win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
                )
            ]
        except (OSError, RuntimeError):
            printers = []
        payload = self.state.license_payload
        diagnostics = "\n".join([
            f"QDoc version: {VERSION}",
            f"Windows: {platform.platform()}",
            f"Machine ID: {get_machine_id()}",
            f"License expiry: {payload.get('expires_at', 'Unknown')}",
            f"Allowed origin: {self.state.allowed_origin}",
            f"Printers: {', '.join(printers) or 'None'}",
            "Last 20 log lines:",
            "".join(recent_log_lines(20)).rstrip(),
        ])
        self.root.clipboard_clear()
        self.root.clipboard_append(diagnostics)
        self.root.update()
        messagebox.showinfo("Diagnostics", "Diagnostics copied to the clipboard.")

    def show_link(self) -> None:
        self.clear()
        tk.Label(self.content, text="Link Web Account Application", font=("Segoe UI", 14, "bold"), bg="#FBFBFC").pack(anchor="w")
        origin = tk.StringVar(value=self.state.allowed_origin)
        tk.Label(self.content, text="Application origin", bg="#FBFBFC").pack(anchor="w", pady=(15, 2))
        ttk.Entry(self.content, textvariable=origin, width=58).pack(anchor="w")
        token = tk.StringVar(value=self.state.pairing_token)
        token_entry = ttk.Entry(self.content, textvariable=token, show="*", width=58)
        token_entry.pack(anchor="w", pady=(18, 4))
        show = {"visible": False}
        def toggle() -> None:
            show["visible"] = not show["visible"]
            token_entry.configure(show="" if show["visible"] else "*")
        def copy() -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.state.pairing_token)
        def regenerate() -> None:
            if self.state.regenerate_pairing_token():
                token.set(self.state.pairing_token)
                messagebox.showinfo("Token Updated", "Pairing token regenerated; active connections were closed.")
        buttons = tk.Frame(self.content, bg="#FBFBFC")
        buttons.pack(anchor="w")
        tk.Button(buttons, text="Show", command=toggle).pack(side="left")
        tk.Button(buttons, text="Copy", command=copy).pack(side="left")
        tk.Button(buttons, text="Regenerate", command=regenerate).pack(side="left")
        if not self.state.require_pairing:
            tk.Label(self.content, text="WARNING: Pairing authentication is disabled.", fg="#C62828", bg="#FBFBFC", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=8)
        start = tk.BooleanVar(value=_startup_enabled())
        tk.Checkbutton(self.content, text="Start with Windows", variable=start, command=lambda: _set_startup(start.get()), bg="#FBFBFC").pack(anchor="w", pady=8)
        def save() -> None:
            valid, normalized = _validate_origin(origin.get())
            if not valid:
                messagebox.showerror("Invalid Origin", normalized)
                return
            if normalized.startswith("http://") and not urlsplit(normalized).hostname in {"localhost", "127.0.0.1", "::1"}:
                if not messagebox.askyesno("Insecure Origin", "Plain HTTP is not recommended for a non-localhost host. Continue?"):
                    return
            if self.state.set_allowed_origin(normalized):
                messagebox.showinfo("Saved", "Origin saved.")
        tk.Button(self.content, text="Save Origin", command=save, bg="#6E44FF", fg="white").pack(anchor="e", pady=10)
        tk.Button(self.content, text="Import License", command=self.import_license).pack(anchor="w")

    def import_license(self) -> None:
        selected = filedialog.askopenfilename(
            filetypes=[("License files", "*.key"), ("All files", "*.*")]
        )
        if not selected:
            return
        machine_id = get_machine_id()
        try:
            payload = verify_license(selected, machine_id)
            Path(LICENSE_PATH).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(selected, LICENSE_PATH)
            self.state.set_license_payload(payload)
            messagebox.showinfo("License Imported", "License imported successfully.")
            self.show_overview()
            if self.on_license_ready is not None:
                self.on_license_ready()
        except Exception as error:
            messagebox.showerror(
                "License Import Failed",
                f"{error}\n\nDevice ID: {machine_id}",
            )

    def show_printers(self) -> None:
        self.clear()
        tk.Label(self.content, text="Printer Profiles", font=("Segoe UI", 14, "bold"), bg="#FBFBFC").pack(anchor="w")
        printers, error = self._available_printers()
        if error:
            tk.Label(
                self.content,
                text=f"Unable to enumerate Windows printers: {error}",
                fg="#B91C1C",
                bg="#FBFBFC",
                wraplength=480,
                justify="left",
            ).pack(anchor="w", pady=15)
            return

        if not printers:
            tk.Label(
                self.content,
                text="No Windows printers were found. Install or connect a printer, then reopen this pane.",
                fg="#4B5563",
                bg="#FBFBFC",
                wraplength=480,
                justify="left",
            ).pack(anchor="w", pady=15)
            return

        try:
            default_printer = win32print.GetDefaultPrinter()
        except (OSError, RuntimeError):
            default_printer = "Unknown"
        tk.Label(
            self.content,
            text=f"Default printer: {default_printer}",
            bg="#FBFBFC",
            fg="#4B5563",
        ).pack(anchor="w", pady=(15, 8))
        printer_list = tk.Listbox(self.content, height=min(12, len(printers)), width=65)
        printer_list.pack(anchor="w", fill="x")
        for printer in printers:
            printer_list.insert(tk.END, printer)

    def hide(self) -> None:
        self.root.withdraw()

    def show(self) -> None:
        self.root.deiconify()
        self.root.lift()

    def poll_commands(self) -> None:
        try:
            while True:
                command, value = self.commands.get_nowait()
                if command == "show_dashboard":
                    self.show()
                elif command == "show_link_tab":
                    self.show()
                    self.show_link()
                elif command == "refresh":
                    self.show_overview()
                elif command == "quit":
                    self.on_quit()
                elif command == "port_error":
                    messagebox.showerror("QDoc Startup Error", f"Port {LOCAL_PORT} is already in use")
                    self.on_quit()
                elif command == "open_logs":
                    logs = Path(app_data_dir()) / "logs"
                    logs.mkdir(parents=True, exist_ok=True)
                    os.startfile(logs)
        except queue.Empty:
            pass
        self.root.after(100, self.poll_commands)
