from __future__ import annotations

import sys
import types


def _install_windows_stubs() -> None:
    win32print = types.ModuleType("win32print")
    win32print.PRINTER_ACCESS_USE = 0x00000008
    win32print.PRINTER_ENUM_LOCAL = 2
    win32print.PRINTER_ENUM_CONNECTIONS = 4
    win32print.OpenPrinter = lambda name, defaults=None: object()
    win32print.ClosePrinter = lambda handle: None
    win32print.EnumPrinters = lambda flags: [(0, 0, "Test Printer")]
    win32print.GetDefaultPrinter = lambda: "Test Printer"
    sys.modules["win32print"] = win32print

    win32api = types.ModuleType("win32api")
    win32api.GetLastError = lambda: 0
    win32api.MessageBox = lambda *args: None
    sys.modules["win32api"] = win32api

    win32event = types.ModuleType("win32event")
    win32event.CreateMutex = lambda *args: object()
    sys.modules["win32event"] = win32event

    winerror = types.ModuleType("winerror")
    winerror.ERROR_ALREADY_EXISTS = 183
    sys.modules["winerror"] = winerror

    winreg = types.ModuleType("winreg")
    winreg.HKEY_LOCAL_MACHINE = object()
    winreg.HKEY_CURRENT_USER = object()
    winreg.REG_SZ = 1
    winreg.OpenKey = lambda *args: _RegistryContext()
    winreg.CreateKey = lambda *args: _RegistryContext()
    winreg.QueryValueEx = lambda key, name: (0, 1) if name == "ProxyEnable" else ("", 1)
    winreg.SetValueEx = lambda *args: None
    winreg.DeleteValue = lambda *args: None
    sys.modules["winreg"] = winreg

    wmi = types.ModuleType("wmi")
    wmi.WMI = lambda: types.SimpleNamespace(
        Win32_BaseBoard=lambda: [types.SimpleNamespace(SerialNumber="TEST-BOARD")]
    )
    sys.modules["wmi"] = wmi

    pywintypes = types.ModuleType("pywintypes")
    pywintypes.error = OSError
    sys.modules["pywintypes"] = pywintypes


class _RegistryContext:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def Close(self):
        return None


_install_windows_stubs()
