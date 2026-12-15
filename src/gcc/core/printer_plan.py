"""Decide qué hacer con la impresora térmica a partir de lo que se ve en el equipo.

Puro (sin Windows ni Qt): `platform.scan_printers()` llena un `Scan` y aquí se decide:

- ``lista``          hay una impresora térmica instalada y conectada → configurarla e imprimir prueba.
- ``instalar``       hay una impresora USB conectada sin cola de impresión → crear la cola (driver del
                     fabricante si ya está en Windows; si no, "Generic / Text Only", que viene con Windows
                     y basta porque el recibo se envía en crudo ESC/POS). Si la impresora está en modo
                     «COM virtual» (Windows 10+ crea el puerto COM solo), la cola se crea sobre ese COM.
- ``desconectada``   la cola existe pero el cable/encendido no → pedir que la conecten y revisar de nuevo.
- ``sin-impresora``  no hay nada → instrucciones y la opción de seguir en modo archivo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

GENERIC_DRIVER = "Generic / Text Only"
DEFAULT_QUEUE = "POS-80 GCC"

# Nombres típicos de impresoras de recibos (POS-80C, XP-80, TM-T20, 3nStar RPT, "Printer-80"...).
THERMAL = re.compile(
    r"\bpos\b|pos[-_ ]?\d|\bxp[-_ ]?\d|\btm[-_ ]?[tmu]\d|thermal|t[eé]rmica|receipt|recibo|\brpt\d|"
    r"printer[-_ ]?(58|80)|\b(58|76|80)\s?mm|bixolon|srp[-_ ]?\d|3nstar|star tsp|citizen ct|epson tm|zjiang|"
    r"digital pos|gp[-_ ]?\d{2}",
    re.IGNORECASE,
)
# Impresoras de oficina: si aparecen sin driver no se instalan como impresora de recibos.
OFFICE = re.compile(r"canon|\bhp\b|hewlett|brother|epson (l|et|wf|xp)|samsung|lexmark|ricoh|kyocera|xerox|pixma|laserjet",
                    re.IGNORECASE)
# Chips USB de las impresoras POS-58/76/80 genéricas (manual del fabricante, "USB port and virtual COM switch"):
# NXP 1FC9 (USB 2016) y ST 0483 (USB 5743, COM virtual 5740). En modo COM aparecen como "Dispositivo serie USB".
PRINTER_USB_VIDS = {"1FC9", "0483"}
# Colas que nunca son una impresora de recibos.
VIRTUAL = re.compile(r"pdf|xps|onenote|fax|sharpdesk|send to|enviar a|anydesk|document writer|portprompt",
                     re.IGNORECASE)


@dataclass(frozen=True)
class PrinterInfo:
    name: str
    driver: str = ""
    port: str = ""
    offline: bool = False


@dataclass(frozen=True)
class UsbDevice:
    port: str  # USB001
    description: str = ""
    present: bool = True


@dataclass(frozen=True)
class SerialDevice:
    """Puerto COM de un equipo USB (p. ej. una impresora en modo «COM virtual»)."""
    port: str  # COM5
    description: str = ""
    vid: str = ""  # 1FC9, 0483… (en mayúsculas)
    pid: str = ""
    present: bool = True

    @property
    def printer_chip(self) -> bool:
        return self.vid.upper() in PRINTER_USB_VIDS


@dataclass(frozen=True)
class Scan:
    printers: tuple[PrinterInfo, ...] = ()
    usb: tuple[UsbDevice, ...] = ()
    drivers: tuple[str, ...] = ()
    admin: bool = False
    supported: bool = True  # False en Linux: no hay instalación automática
    serial: tuple[SerialDevice, ...] = ()


@dataclass(frozen=True)
class Plan:
    status: str
    title: str
    message: str
    printer: str = ""  # cola a usar (lista / desconectada)
    port: str = ""  # puerto donde instalar (instalar)
    driver: str = ""  # driver a usar al instalar
    queue_name: str = ""  # nombre de la cola nueva
    set_online: bool = False  # la cola existe y está conectada, pero Windows la marcó "sin conexión"
    create_port: bool = False  # instalar: el puerto (COM5:) puede no existir aún como puerto de impresora
    others: tuple[str, ...] = field(default_factory=tuple)  # otras impresoras que se vieron

    @property
    def needs_admin(self) -> bool:
        return self.status == "instalar"


def is_virtual(p: PrinterInfo) -> bool:
    return bool(VIRTUAL.search(p.name) or VIRTUAL.search(p.driver) or VIRTUAL.search(p.port))


def looks_thermal(*texts: str) -> bool:
    return any(t and THERMAL.search(t) for t in texts)


def port_key(port: str) -> str:
    """'COM5:' y 'com5' son el mismo puerto."""
    return port.strip().upper().rstrip(":")


def is_com(port: str) -> bool:
    return bool(re.fullmatch(r"COM\d+", port_key(port)))


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def choose_driver(description: str, drivers: tuple[str, ...]) -> str:
    """Driver del fabricante solo si su nombre coincide con el que reporta el equipo USB; si no, el genérico."""
    want = _norm(description)
    if want:
        for d in drivers:
            nd = _norm(d)
            if nd and (nd == want or (len(nd) >= 5 and (nd in want or want in nd))):
                return d
    return GENERIC_DRIVER


def queue_name_for(description: str, existing: set[str]) -> str:
    base = DEFAULT_QUEUE
    if description and looks_thermal(description):
        clean = re.sub(r"[^\w\- ]", "", description).strip()[:30]
        if clean:
            base = f"{clean} GCC"
    name, n = base, 2
    while name.lower() in existing:
        name, n = f"{base} {n}", n + 1
    return name


def plan(scan: Scan, configured: str = "") -> Plan:
    present = {port_key(d.port) for d in scan.usb if d.present}
    com_present = {port_key(d.port) for d in scan.serial if d.present}
    com_known = {port_key(d.port) for d in scan.serial}
    real = [p for p in scan.printers if not is_virtual(p)]

    def connected(p: PrinterInfo) -> bool:
        key = port_key(p.port)
        if key.startswith("USB"):
            return key in present
        if key in com_known:  # COM de un equipo USB: conectado solo si Windows lo tiene activo ahora
            return key in com_present
        return not p.offline

    def thermal(p: PrinterInfo) -> bool:
        key = port_key(p.port)
        desc = next((d.description for d in scan.usb if port_key(d.port) == key), "")
        chip = any(d.printer_chip for d in scan.serial if port_key(d.port) == key)
        return chip or looks_thermal(p.name, p.driver, desc)

    others = tuple(p.name for p in real if not thermal(p))
    by_name = {p.name: p for p in real}

    # 1. La configurada, si sigue conectada (aunque no tenga un nombre "térmico": la eligió alguien).
    chosen = by_name.get(configured)
    # Las copias que Windows crea al reconectar en otro puerto ("POS-80C (copy 1)") van después.
    candidates = sorted((p for p in real if thermal(p)), key=lambda p: bool(re.search(r"\((copy|copia)", p.name, re.I)))
    if chosen is None or not connected(chosen):
        ready = [p for p in candidates if connected(p)]
        chosen = ready[0] if ready else None
    if chosen is not None and connected(chosen):
        return Plan(
            "lista", f"Impresora lista: {chosen.name}",
            "Está instalada y conectada. Se configurará en modo imagen ESC/POS y se imprimirá un recibo de prueba.",
            printer=chosen.name, set_online=chosen.offline, others=others,
        )

    # 2. Un equipo USB conectado sin cola: se instala.
    used = {port_key(p.port) for p in scan.printers}
    loose = [d for d in scan.usb if d.present and port_key(d.port) not in used and not OFFICE.search(d.description)]
    loose.sort(key=lambda d: not looks_thermal(d.description))
    if loose:
        dev = loose[0]
        driver = choose_driver(dev.description, scan.drivers)
        name = queue_name_for(dev.description, {p.name.lower() for p in scan.printers})
        what = f"«{dev.description}»" if dev.description else "una impresora USB"
        return Plan(
            "instalar", "Hay una impresora conectada sin instalar",
            f"Se encontró {what} en {dev.port}. Se instalará como «{name}» con el driver «{driver}» "
            "(Windows pedirá permiso de administrador una sola vez).",
            port=dev.port, driver=driver, queue_name=name, others=others,
        )

    # 2b. La impresora en modo «COM virtual»: solo chips de impresora conocidos o nombres térmicos, para no
    # tomar por impresora un lector de códigos o una balanza que también usan un puerto COM.
    com = [d for d in scan.serial if d.present and port_key(d.port) not in used
           and (d.printer_chip or looks_thermal(d.description))]
    if com:
        dev = com[0]
        name = queue_name_for(dev.description, {p.name.lower() for p in scan.printers})
        port = f"{port_key(dev.port)}:"
        return Plan(
            "instalar", "Hay una impresora conectada en modo COM",
            f"Se encontró «{dev.description or 'Dispositivo serie USB'}» en {port_key(dev.port)} (impresora en modo "
            f"«COM virtual»). Se instalará como «{name}» con el driver «{GENERIC_DRIVER}» "
            "(Windows pedirá permiso de administrador una sola vez).",
            port=port, driver=GENERIC_DRIVER, queue_name=name, create_port=True, others=others,
        )

    # 3. Instalada pero no conectada.
    if candidates:
        p = next((c for c in candidates if c.name == configured), candidates[0])
        return Plan(
            "desconectada", f"«{p.name}» está instalada pero no responde",
            "Conecte el cable USB, encienda la impresora (luz verde) y pulse «Revisar de nuevo». "
            "Si usa otro puerto USB del computador, también sirve: se detecta solo.",
            printer=p.name, others=others,
        )

    msg = ("No se encontró ninguna impresora de recibos. Conecte la impresora térmica por USB, enciéndala, "
           "espere unos segundos y pulse «Revisar de nuevo». Mientras tanto puede trabajar en modo archivo.")
    if not scan.supported:
        msg = "La detección automática solo funciona en Windows. Use el modo archivo o elija la impresora a mano."
    elif others:
        msg += f"\n\nOtras impresoras vistas (no son de recibos): {', '.join(others)}."
    loose_com = [d for d in scan.serial if d.present and port_key(d.port) not in used]
    if scan.supported and loose_com:
        seen = ", ".join(f"{port_key(d.port)} ({d.description or 'serie USB'})" for d in loose_com)
        first = port_key(loose_com[0].port)
        msg += (f"\n\nPuertos COM de equipos USB que no se reconocen como impresora: {seen}. Si uno es la impresora "
                f"(modo «COM virtual»), soporte puede instalarla con: gcc-cli impresora instalar --puerto {first}")
    return Plan("sin-impresora", "No hay impresora de recibos", msg, others=others)
