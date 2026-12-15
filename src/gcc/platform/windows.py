"""Impresión cruda (RAW) por la cola de Windows: sirve para USB, COM virtual o red con el driver del fabricante
o con el driver integrado "Generic / Text Only"."""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import winreg
from ctypes import wintypes
from pathlib import Path

import win32print

from gcc.core.printer_plan import PrinterInfo, Scan, SerialDevice, UsbDevice, port_key

# Interfaz de dispositivo "USB Printing Support" (usbprint.sys): existe aunque la impresora no tenga driver.
USBPRINT_IFACE = r"SYSTEM\CurrentControlSet\Control\DeviceClasses\{28d78fad-5a12-11d1-ae5b-0000f803a8c2}"
# Puertos COM activos ahora mismo (valor = "COM5") y equipos USB conocidos (su COM en "Device Parameters\PortName").
SERIALCOMM = r"HARDWARE\DEVICEMAP\SERIALCOMM"
USB_ENUM = r"SYSTEM\CurrentControlSet\Enum\USB"
WORK_OFFLINE = 0x400
STATUS_OFFLINE = 0x80


def list_printers() -> list[str]:
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    return sorted({p[2] for p in win32print.EnumPrinters(flags)})


def default_printer() -> str:
    try:
        return win32print.GetDefaultPrinter()
    except Exception:
        return ""


def send_raw(printer: str, data: bytes, job: str = "GCC") -> None:
    if not printer:
        raise RuntimeError("No hay impresora configurada")
    handle = win32print.OpenPrinter(printer)
    try:
        win32print.StartDocPrinter(handle, 1, (job, None, "RAW"))
        try:
            win32print.StartPagePrinter(handle)
            win32print.WritePrinter(handle, data)
            win32print.EndPagePrinter(handle)
        finally:
            win32print.EndDocPrinter(handle)
    finally:
        win32print.ClosePrinter(handle)


def open_folder(path: Path) -> None:
    os.startfile(str(path))  # type: ignore[attr-defined]


# --- revisión e instalación de la impresora térmica ---

def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _values(key) -> dict:
    out, i = {}, 0
    while True:
        try:
            name, value, _ = winreg.EnumValue(key, i)
        except OSError:
            return out
        out[name] = value
        i += 1


def usb_devices() -> list[UsbDevice]:
    """Impresoras USB que Windows conoce. present=True si están conectadas ahora mismo."""
    found: dict[str, UsbDevice] = {}
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, USBPRINT_IFACE)
    except OSError:
        return []
    i = 0
    while True:
        try:
            sub = winreg.EnumKey(root, i)
        except OSError:
            break
        i += 1
        try:
            params = _values(winreg.OpenKey(root, sub + r"\#\Device Parameters"))
        except OSError:
            continue
        number = params.get("Port Number")
        if not isinstance(number, int):
            continue
        port = f"{params.get('Base Name') or 'USB'}{number:03d}"
        try:
            linked = winreg.QueryValueEx(winreg.OpenKey(root, sub + r"\#\Control"), "Linked")[0] == 1
        except OSError:
            linked = False
        dev = UsbDevice(port, str(params.get("Port Description") or ""), linked)
        if port not in found or (linked and not found[port].present):
            found[port] = dev
    return sorted(found.values(), key=lambda d: d.port)


def _desc(raw) -> str:
    """'@usbser.inf,%usbserial.devicedesc%;Dispositivo serie USB' → 'Dispositivo serie USB'."""
    return str(raw or "").rsplit(";", 1)[-1].strip()


def serial_devices() -> list[SerialDevice]:
    """Puertos COM de equipos USB (impresoras en modo «COM virtual», lectores, balanzas…).
    present=True si Windows tiene el puerto activo ahora mismo (el equipo está conectado)."""
    try:
        active = {str(v).upper() for v in _values(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SERIALCOMM)).values()}
    except OSError:
        active = set()
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, USB_ENUM)
    except OSError:
        return []
    found: dict[str, SerialDevice] = {}
    i = 0
    while True:
        try:
            hwid = winreg.EnumKey(root, i)  # VID_0483&PID_5740 (o …&MI_00 en equipos compuestos)
        except OSError:
            break
        i += 1
        ids = dict(part.split("_", 1) for part in hwid.upper().split("&") if "_" in part)
        try:
            dev_key = winreg.OpenKey(root, hwid)
        except OSError:
            continue
        j = 0
        while True:
            try:
                inst = winreg.EnumKey(dev_key, j)
            except OSError:
                break
            j += 1
            try:
                port = winreg.QueryValueEx(winreg.OpenKey(dev_key, inst + r"\Device Parameters"), "PortName")[0]
            except OSError:
                continue
            port = port_key(str(port))
            if not port.startswith("COM"):
                continue
            try:
                info = _values(winreg.OpenKey(dev_key, inst))
            except OSError:
                info = {}
            desc = _desc(info.get("FriendlyName") or info.get("DeviceDesc"))
            desc = desc.replace(f"({port})", "").strip()  # "Dispositivo serie USB (COM5)" → sin el puerto
            dev = SerialDevice(port, desc, ids.get("VID", ""), ids.get("PID", ""), port in active)
            if port not in found or (dev.present and not found[port].present):
                found[port] = dev
    return sorted(found.values(), key=lambda d: (len(d.port), d.port))


def scan_printers() -> Scan:
    printers = []
    for p in win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL, None, 2):
        offline = bool(p["Attributes"] & WORK_OFFLINE or p["Status"] & STATUS_OFFLINE)
        printers.append(PrinterInfo(p["pPrinterName"], p["pDriverName"] or "", p["pPortName"] or "", offline))
    try:
        drivers = tuple(d["Name"] for d in win32print.EnumPrinterDrivers(None, None, 2))
    except Exception:
        drivers = ()
    try:
        serial = tuple(serial_devices())
    except Exception:  # un registro raro no debe impedir revisar las impresoras USB
        logging.getLogger(__name__).exception("No se pudieron leer los puertos COM")
        serial = ()
    return Scan(tuple(printers), tuple(usb_devices()), drivers, is_admin(), True, serial)


INSTALL_PS = r"""
$ErrorActionPreference = 'Stop'
$d = $env:GCC_DRIVER; $n = $env:GCC_QUEUE; $p = $env:GCC_PORT
if ($env:GCC_CREATE_PORT -eq '1' -and -not (Get-PrinterPort -Name $p -ErrorAction SilentlyContinue)) {
    Add-PrinterPort -Name $p
}
if (-not (Get-PrinterDriver -Name $d -ErrorAction SilentlyContinue)) {
    try { Add-PrinterDriver -Name $d }
    catch {
        # Respaldo: instalar el driver desde ntprint.inf (incluido en Windows).
        & rundll32.exe printui.dll,PrintUIEntry /ia /m "$d" /f "$env:windir\inf\ntprint.inf"
        Start-Sleep -Seconds 3
        if (-not (Get-PrinterDriver -Name $d -ErrorAction SilentlyContinue)) { throw }
    }
}
if (-not (Get-Printer -Name $n -ErrorAction SilentlyContinue)) {
    Add-Printer -Name $n -DriverName $d -PortName $p
}
"""


def install_printer(queue: str, driver: str, port: str, create_port: bool = False) -> None:
    """Crea la cola de impresión. Requiere administrador."""
    env = {**os.environ, "GCC_DRIVER": driver, "GCC_QUEUE": queue, "GCC_PORT": port,
           "GCC_CREATE_PORT": "1" if create_port else "0"}
    out = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", INSTALL_PS],
        env=env, capture_output=True, text=True, timeout=180,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if out.returncode != 0:
        raise RuntimeError((out.stderr or out.stdout).strip()[-800:] or f"PowerShell terminó con {out.returncode}")


def set_online(name: str) -> None:
    """Quita la marca "Usar impresora sin conexión" que Windows deja al desconectar una impresora USB."""
    handle = win32print.OpenPrinter(name, {"DesiredAccess": win32print.PRINTER_ALL_ACCESS})
    try:
        info = win32print.GetPrinter(handle, 2)
        if info["Attributes"] & WORK_OFFLINE:
            info["Attributes"] &= ~WORK_OFFLINE
            win32print.SetPrinter(handle, 2, info, 0)
    finally:
        win32print.ClosePrinter(handle)


class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE),
    ]


def cli_command() -> list[str]:
    """gcc-cli.exe junto a gcc.exe (instalado) o el intérprete actual (desarrollo)."""
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).with_name("gcc-cli.exe"))]
    return [sys.executable, "-m", "gcc.cli"]


def run_elevated(args: list[str], timeout_s: int = 300) -> int:
    """Ejecuta gcc-cli con permiso de administrador (ventana UAC) y espera su código de salida."""
    cmd = cli_command() + args
    sei = _ShellExecuteInfo()
    sei.cbSize = ctypes.sizeof(sei)
    sei.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
    sei.lpVerb = "runas"
    sei.lpFile = cmd[0]
    sei.lpParameters = subprocess.list2cmdline(cmd[1:])
    sei.nShow = 0  # SW_HIDE
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)):
        err = ctypes.GetLastError()
        if err == 1223:
            raise RuntimeError("Se canceló el permiso de administrador; la impresora no se instaló")
        raise ctypes.WinError(err)
    kernel = ctypes.windll.kernel32
    try:
        if kernel.WaitForSingleObject(sei.hProcess, timeout_s * 1000) != 0:
            raise RuntimeError("La instalación de la impresora tardó demasiado")
        code = wintypes.DWORD()
        kernel.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
        return int(code.value)
    finally:
        kernel.CloseHandle(sei.hProcess)
