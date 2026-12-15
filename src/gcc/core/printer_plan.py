"""Decide qué hacer con la impresora térmica a partir de lo que se ve en el equipo.

Puro (sin Windows ni Qt): `platform.scan_printers()` llena un `Scan` y aquí se decide:

- ``lista``          hay una impresora térmica instalada y conectada → configurarla e imprimir prueba.
- ``instalar``       hay una impresora USB conectada sin cola de impresión → crear la cola (driver del
                     fabricante si ya está en Windows; si no, "Generic / Text Only", que viene con Windows
                     y basta porque el recibo se envía en crudo ESC/POS).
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
class Scan:
    printers: tuple[PrinterInfo, ...] = ()
    usb: tuple[UsbDevice, ...] = ()
    drivers: tuple[str, ...] = ()
    admin: bool = False
    supported: bool = True  # False en Linux: no hay instalación automática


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
    others: tuple[str, ...] = field(default_factory=tuple)  # otras impresoras que se vieron

    @property
    def needs_admin(self) -> bool:
        return self.status == "instalar"


def is_virtual(p: PrinterInfo) -> bool:
    return bool(VIRTUAL.search(p.name) or VIRTUAL.search(p.driver) or VIRTUAL.search(p.port))


def looks_thermal(*texts: str) -> bool:
    return any(t and THERMAL.search(t) for t in texts)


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
    present = {d.port.upper() for d in scan.usb if d.present}
    real = [p for p in scan.printers if not is_virtual(p)]

    def connected(p: PrinterInfo) -> bool:
        if p.port.upper().startswith("USB"):
            return p.port.upper() in present
        return not p.offline

    def thermal(p: PrinterInfo) -> bool:
        desc = next((d.description for d in scan.usb if d.port.upper() == p.port.upper()), "")
        return looks_thermal(p.name, p.driver, desc)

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
    used = {p.port.upper() for p in scan.printers}
    loose = [d for d in scan.usb if d.present and d.port.upper() not in used and not OFFICE.search(d.description)]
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
    return Plan("sin-impresora", "No hay impresora de recibos", msg, others=others)
