import json
import sys

import pytest

from gcc import cli
from gcc.core.printer_plan import (
    GENERIC_DRIVER,
    PrinterInfo,
    Scan,
    SerialDevice,
    UsbDevice,
    choose_driver,
    plan,
)
from gcc.printing import assistant
from gcc.printing.printer import ReceiptPrinter


@pytest.fixture(autouse=True)
def no_modal_errors(monkeypatch):
    """Un error en la ventana abriría un diálogo modal y colgaría la prueba: mejor que falle."""
    from PySide6.QtWidgets import QMessageBox

    def boom(*a, **k):
        raise AssertionError(f"diálogo de error: {a[2] if len(a) > 2 else a}")

    monkeypatch.setattr(QMessageBox, "warning", boom)
    monkeypatch.setattr(QMessageBox, "critical", boom)

PDF = PrinterInfo("Microsoft Print to PDF", "Microsoft Print To PDF", "PORTPROMPT:")
CANON = PrinterInfo("Canon G2000 series Printer", "Canon G2000 series Printer", "USB001")
POS = PrinterInfo("POS-80C", "POS-80C", "USB005", offline=True)
VENDOR_DRIVERS = ("POS-80C", "POS-58", "Canon G2000 series Printer", "Microsoft Print To PDF")


def test_this_dev_pc_today_pos_installed_but_unplugged():
    """Lo que se vio en la PC de desarrollo: POS-80C instalada en USB005 pero sin el equipo conectado."""
    scan = Scan((PDF, CANON, POS), (UsbDevice("USB001", "CanonG2000 series", False),), VENDOR_DRIVERS)
    p = plan(scan)
    assert p.status == "desconectada" and p.printer == "POS-80C"
    assert "Conecte el cable USB" in p.message


def test_plugged_in_pos_is_ready_and_marked_back_online():
    scan = Scan((PDF, CANON, POS), (UsbDevice("USB005", "POS80 Printer", True),), VENDOR_DRIVERS)
    p = plan(scan)
    assert p.status == "lista" and p.printer == "POS-80C" and p.set_online
    assert not p.needs_admin


def test_new_usb_printer_without_driver_is_installed_with_vendor_driver_if_present():
    scan = Scan((PDF, CANON), (UsbDevice("USB003", "POS-80C", True),), VENDOR_DRIVERS)
    p = plan(scan)
    assert p.status == "instalar" and p.port == "USB003" and p.driver == "POS-80C"
    assert p.queue_name == "POS-80C GCC" and p.needs_admin


def test_unknown_usb_printer_gets_generic_text_only():
    scan = Scan((PDF,), (UsbDevice("USB001", "Printer", True),), ("Microsoft Print To PDF",))
    p = plan(scan)
    assert p.status == "instalar" and p.driver == GENERIC_DRIVER and p.queue_name == "POS-80 GCC"


def test_office_printer_without_driver_is_not_installed_as_receipt_printer():
    scan = Scan((PDF,), (UsbDevice("USB001", "Canon G2000 series", True),))
    assert plan(scan).status == "sin-impresora"


def test_nothing_connected_lists_other_printers():
    p = plan(Scan((PDF, CANON), ()))
    assert p.status == "sin-impresora" and "Canon" in p.message and PDF.name not in p.others


def test_configured_printer_wins_even_without_thermal_name():
    q = PrinterInfo("Caja", "Generic / Text Only", "USB002")
    scan = Scan((POS, q), (UsbDevice("USB002", "", True), UsbDevice("USB005", "POS80", True)))
    assert plan(scan, configured="Caja").printer == "Caja"
    assert plan(scan).printer == "POS-80C"


def test_network_and_file_ports_count_as_connected_unless_offline():
    net = PrinterInfo("Termica red", "Generic / Text Only", "IP_192.168.1.50")
    assert plan(Scan((net,))).status == "lista"
    assert plan(Scan((PrinterInfo("Termica red", "", "IP_192.168.1.50", offline=True),))).status == "desconectada"


def test_original_queue_preferred_over_windows_copy():
    copy = PrinterInfo("POS-80C (copy 1)", "POS-80C", "USB002", offline=True)
    assert plan(Scan((copy, POS), ())).printer == "POS-80C"
    assert plan(Scan((copy, POS), (UsbDevice("USB002", "POS80", True),))).printer == "POS-80C (copy 1)"


def test_queue_name_never_collides():
    scan = Scan((PrinterInfo("POS-80 GCC", "x", "USB009"),), (UsbDevice("USB001", "", True),))
    assert plan(scan).queue_name == "POS-80 GCC 2"


# --- impresora en modo «COM virtual» (chips NXP 1FC9 / ST 0483 del manual del fabricante) ---
POS_COM = SerialDevice("COM5", "Dispositivo serie USB", "0483", "5740", True)
SCANNER_COM = SerialDevice("COM7", "USB-SERIAL CH340", "1A86", "7523", True)


def test_printer_in_com_mode_is_installed_on_its_com_port():
    p = plan(Scan((PDF,), (), ("Microsoft Print To PDF",), serial=(POS_COM,)))
    assert p.status == "instalar" and p.port == "COM5:" and p.driver == GENERIC_DRIVER
    assert p.create_port and p.queue_name == "POS-80 GCC" and p.needs_admin
    assert "COM virtual" in p.message


def test_usb_printer_mode_is_preferred_over_com():
    p = plan(Scan((), (UsbDevice("USB001", "POS-80C", True),), serial=(POS_COM,)))
    assert p.port == "USB001" and not p.create_port


def test_unknown_com_device_is_not_taken_for_a_printer_but_is_mentioned():
    p = plan(Scan((PDF,), (), serial=(SCANNER_COM,)))
    assert p.status == "sin-impresora"
    assert "COM7 (USB-SERIAL CH340)" in p.message and "--puerto COM7" in p.message


def test_com_queue_follows_the_device_connection():
    queue = PrinterInfo("POS-80 GCC", GENERIC_DRIVER, "COM5:")
    assert plan(Scan((queue,), serial=(POS_COM,))).status == "lista"  # COM activo: lista
    unplugged = SerialDevice("COM5", "Dispositivo serie USB", "0483", "5740", False)
    p = plan(Scan((queue,), serial=(unplugged,)))
    assert p.status == "desconectada" and p.printer == "POS-80 GCC"
    # Conectada en otro USB: Windows le da otro COM → se instala una cola nueva en ese puerto.
    moved = SerialDevice("COM6", "Dispositivo serie USB", "0483", "5740", True)
    p = plan(Scan((queue,), serial=(unplugged, moved)))
    assert p.status == "instalar" and p.port == "COM6:" and p.queue_name == "POS-80 GCC 2"


def test_com_install_runs_elevated_with_create_port(monkeypatch):
    from gcc.platform import current as platform

    calls = []
    monkeypatch.setattr(platform, "is_admin", lambda: False)
    monkeypatch.setattr(platform, "run_elevated", lambda args: calls.append(args) or 0)
    assistant.install(plan(Scan(serial=(POS_COM,))))
    args = calls[0]
    assert args[args.index("--puerto") + 1] == "COM5:" and "--crear-puerto" in args


def test_cli_instalar_normalizes_com_port(capsys, monkeypatch):
    from gcc.platform import current as platform

    calls = []
    monkeypatch.setattr(platform, "is_admin", lambda: True)
    monkeypatch.setattr(platform, "install_printer", lambda *a, **k: calls.append((a, k)))
    assert cli.main(["impresora", "instalar", "--puerto", "com5"]) == 0
    assert calls == [(("POS-80 GCC", GENERIC_DRIVER, "COM5:"), {"create_port": True})]
    assert json.loads(capsys.readouterr().out)["puerto"] == "COM5:"


@pytest.mark.skipif(sys.platform != "win32", reason="Lee el registro de Windows")
def test_windows_scan_reads_com_ports_without_errors():
    from gcc.platform import windows

    devices = windows.serial_devices()
    assert all(d.port.startswith("COM") and ":" not in d.port for d in devices)
    assert isinstance(windows.scan_printers().serial, tuple)


@pytest.mark.parametrize("desc,expected", [
    ("POS-80C", "POS-80C"), ("POS80C", "POS-80C"), ("POS-58", "POS-58"), ("XP-80", GENERIC_DRIVER), ("", GENERIC_DRIVER)])
def test_choose_driver(desc, expected):
    assert choose_driver(desc, VENDOR_DRIVERS) == expected


def test_apply_sets_mode_name_and_width(ready):
    assistant.apply(ready.settings, "POS-80C", "image", "384")
    s = ready.settings
    assert (s.get("printer.mode"), s.get("printer.name"), s.get("printer.width_dots"), s.get("printer.columns")) == (
        "image", "POS-80C", "384", "32")


def test_install_is_skipped_when_not_needed_and_refuses_without_admin(monkeypatch):
    from gcc.platform import current as platform

    assistant.install(plan(Scan((POS,), (UsbDevice("USB005", "", True),))))  # lista: no hace nada
    monkeypatch.setattr(platform, "is_admin", lambda: False)
    with pytest.raises(assistant.AssistantError, match="administrador"):
        assistant.install(plan(Scan((), (UsbDevice("USB001", "POS80", True),))), elevate=False)


def test_install_runs_elevated_cli_with_plan_values(monkeypatch):
    from gcc.platform import current as platform

    calls = []
    monkeypatch.setattr(platform, "is_admin", lambda: False)
    monkeypatch.setattr(platform, "run_elevated", lambda args: calls.append(args) or 0)
    assistant.install(plan(Scan((), (UsbDevice("USB004", "POS-80C", True),), VENDOR_DRIVERS)))
    args = calls[0]
    assert args[:2] == ["impresora", "instalar"]
    assert args[args.index("--puerto") + 1] == "USB004" and args[args.index("--driver") + 1] == "POS-80C"


@pytest.mark.skipif(sys.platform == "win32", reason="En Windows revisa las impresoras reales")
def test_cli_revisar_and_configurar_on_linux(tmp_path, capsys):
    datos = str(tmp_path / "d")
    assert cli.main(["--datos", datos, "impresora", "revisar"]) == 3
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "sin-impresora" and "solo funciona en Windows" in out["message"]
    assert cli.main(["--datos", datos, "impresora", "configurar", "--instalar"]) == 3


def test_cli_configurar_with_detected_printer(tmp_path, capsys, monkeypatch):
    from gcc.platform import current as platform

    monkeypatch.setattr(platform, "scan_printers", lambda: Scan((POS,), (UsbDevice("USB005", "POS80", True),)))
    monkeypatch.setattr(platform, "set_online", lambda name: None)
    datos = str(tmp_path / "d")
    assert cli.main(["--datos", datos, "impresora", "configurar", "--sin-prueba", "--modo", "text"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["configurada"] and out["printer"] == "POS-80C"
    assert cli.main(["--datos", datos, "info"]) == 0
    assert json.loads(capsys.readouterr().out)["impresora"] == "text POS-80C"


def test_cli_instalar_requires_admin(capsys, monkeypatch):
    from gcc.platform import current as platform

    monkeypatch.setattr(platform, "is_admin", lambda: False)
    assert cli.main(["impresora", "instalar", "--puerto", "USB001"]) == 2
    assert "administrador" in json.loads(capsys.readouterr().out)["error"]


def test_assistant_window_one_click_flow(qtbot, ready, monkeypatch):
    from gcc.platform import current as platform
    from gcc.ui.printer_assistant import PrinterAssistant

    scans = iter([
        Scan((PDF,), (UsbDevice("USB003", "POS-80C", True),), VENDOR_DRIVERS),  # al abrir: sin instalar
        Scan((PDF, PrinterInfo("POS-80C GCC", "POS-80C", "USB003")), (UsbDevice("USB003", "POS-80C", True),)),
    ])
    monkeypatch.setattr(platform, "scan_printers", lambda: next(scans))
    monkeypatch.setattr(platform, "is_admin", lambda: True)
    installed = []
    monkeypatch.setattr(platform, "install_printer", lambda *a, **k: installed.append(a))
    monkeypatch.setattr(ReceiptPrinter, "print_test", lambda self: "Impreso en POS-80C GCC")
    monkeypatch.setattr(PrinterAssistant, "ask_result", lambda self, msg, mode: "ok")
    monkeypatch.setattr("gcc.ui.printer_assistant.QMessageBox.information", lambda *a: None)

    dlg = PrinterAssistant(ready)
    qtbot.addWidget(dlg)
    assert dlg.plan.status == "instalar" and dlg.primary_btn.text() == "Instalar impresora"
    dlg.primary_btn.click()
    assert installed == [("POS-80C GCC", "POS-80C", "USB003")]
    assert dlg.done_ok and ready.settings.get("printer.name") == "POS-80C GCC"
    assert ready.settings.get("printer.mode") == "image"


def test_assistant_falls_back_to_text_mode_and_file_mode(qtbot, ready, monkeypatch):
    from gcc.platform import current as platform
    from gcc.ui.printer_assistant import PrinterAssistant

    monkeypatch.setattr(platform, "scan_printers", lambda: Scan((POS,), (UsbDevice("USB005", "POS80", True),)))
    monkeypatch.setattr(platform, "set_online", lambda name: None)
    monkeypatch.setattr(ReceiptPrinter, "print_test", lambda self: "ok")
    answers = iter(["mal", "ok"])
    monkeypatch.setattr(PrinterAssistant, "ask_result", lambda self, msg, mode: next(answers))
    monkeypatch.setattr("gcc.ui.printer_assistant.QMessageBox.information", lambda *a: None)
    dlg = PrinterAssistant(ready)
    qtbot.addWidget(dlg)
    dlg.primary_btn.click()
    assert dlg.done_ok and ready.settings.get("printer.mode") == "text"

    monkeypatch.setattr(platform, "scan_printers", lambda: Scan((PDF,), ()))
    dlg2 = PrinterAssistant(ready)
    qtbot.addWidget(dlg2)
    assert dlg2.plan.status == "sin-impresora" and dlg2.file_btn.isVisibleTo(dlg2)
    dlg2.file_btn.click()
    assert ready.settings.get("printer.mode") == "file"
