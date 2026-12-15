"""Selector de diseños (solo desarrollo): cambia el aspecto sin tocar la lógica, y no existe en el instalado."""

from __future__ import annotations

import sys

import pytest
from PySide6.QtWidgets import QApplication, QBoxLayout

from gcc.ui import designs
from gcc.ui.main_window import MainWindow


@pytest.fixture
def win(qtbot, ready):
    w = MainWindow(ready)
    qtbot.addWidget(w)
    yield w
    designs.apply(QApplication.instance(), designs.get(designs.DEFAULT))  # no contaminar otras pruebas


def test_dev_mode_only_from_source_or_explicit(monkeypatch):
    monkeypatch.delenv("GCC_DEV", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert not designs.dev_mode()
    monkeypatch.setenv("GCC_DEV", "1")
    assert designs.dev_mode()
    monkeypatch.delenv("GCC_DEV")
    monkeypatch.delattr(sys, "frozen")
    assert designs.dev_mode()


def test_installed_program_has_no_design_menu(monkeypatch, qtbot, ready):
    monkeypatch.delenv("GCC_DEV", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    w = MainWindow(ready)
    qtbot.addWidget(w)
    assert w.menuBar().actions() == []
    assert designs.DEFAULT == "fresco"  # el programa instalado usa «Fresco»


def test_qt_buttons_in_spanish(qapp):
    from PySide6.QtCore import QCoreApplication

    from gcc.app import spanish_qt

    assert spanish_qt(qapp)
    assert QCoreApplication.translate("QPlatformTheme", "Cancel") == "Cancelar"


def test_unknown_design_falls_back_to_default():
    assert designs.get("no-existe").key == designs.DEFAULT
    assert designs.get(" LATERAL ").key == "lateral"


@pytest.mark.parametrize("key", list(designs.DESIGNS))
def test_every_design_applies_and_reverts(win, key):
    d = designs.get(key)
    win.set_design(d)
    assert win.side_panel.isHidden() == (d.nav != "lateral")
    assert win.page_title.isHidden() == (not d.page_title)
    assert win.nav_bar.isHidden() == (d.nav != "barra")
    assert win.tabs.tabBar().isHidden() == (d.nav != "pestanas")
    assert win.header_band.isHidden() == (not d.header)
    expected = QBoxLayout.Direction.LeftToRight if d.columns else QBoxLayout.Direction.TopToBottom
    assert win.invoice.body.direction() == expected
    assert win.consult.body.direction() == expected
    if d.qss:
        assert "$" not in QApplication.instance().styleSheet()  # todas las variables reemplazadas
    win.set_design(designs.get("clasico"))
    assert QApplication.instance().styleSheet() == ""
    assert win.invoice.body.direction() == QBoxLayout.Direction.TopToBottom
    assert not win.tabs.tabBar().isHidden()


def test_side_navigation_and_toolbar_follow_tabs(win):
    win.set_design(designs.get("lateral"))
    win.side_nav.setCurrentRow(3)
    assert win.tabs.currentIndex() == 3
    win.go(1, None)
    assert win.side_nav.currentRow() == 1
    win.set_design(designs.get("mostrador"))
    win.nav_bar.actions()[2].trigger()
    assert win.tabs.currentIndex() == 2
    assert win.nav_bar.actions()[2].isChecked()


def test_open_bill_still_goes_to_consult(win, ready):
    from gcc.core.rules import ItemInput

    bill = ready.billing.create_bill("3001112233", "ANA", [ItemInput(1, "Lavado", "Chaqueta", 20000)])
    win.set_design(designs.get("lateral"))
    win.open_bill(bill)
    assert win.tabs.currentIndex() == 1
    assert win.consult.bill is not None and win.consult.bill.id == bill


def test_line_icons_are_drawn():
    from gcc.ui import icons

    for name in icons.NAMES:
        img = icons.pixmap(name, "#101828").toImage()
        inked = sum(img.pixelColor(x, y).alpha() > 128 for x in range(img.width()) for y in range(img.height()))
        assert 60 < inked < img.width() * img.height() // 3, name  # hay trazo, y no es un bloque relleno


def test_app_icon_sizes_and_ico():
    import struct

    from gcc.ui import app_icon

    for s in app_icon.SIZES:
        img = app_icon.image(s)
        assert img.width() == img.height() == s
        assert img.pixelColor(s // 2, s - 1 - s // 6).alpha() == 255  # placa opaca
        assert img.pixelColor(0, 0).alpha() == 0  # esquinas redondeadas transparentes
    data = app_icon.ico_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    assert (reserved, kind, count) == (0, 1, len(app_icon.SIZES))
    for i, s in enumerate(app_icon.SIZES):
        w, h, _, _, _, bpp, length, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        assert (w, h, bpp) == (s % 256, s % 256, 32)
        assert data[offset:offset + 8] == b"\x89PNG\r\n\x1a\n" and offset + length <= len(data)


def test_page_title_follows_screen(win):
    win.set_design(designs.get("profesional"))
    win.go(3, None)
    assert win.page_title.text() == "Reportes"
    assert win.side_nav.item(0).text() == "Facturar"  # sin la tecla en los diseños modernos
    win.set_design(designs.get("lateral"))
    assert win.side_nav.item(0).text() == "Facturar\nF2"


def test_arrows_load_from_a_temp_folder_with_spaces(tmp_path, monkeypatch, qtbot, qapp):
    import tempfile

    from PySide6.QtWidgets import QComboBox

    spaced = tmp_path / "Juan Perez" / "Temp"
    spaced.mkdir(parents=True)
    monkeypatch.setattr(tempfile, "tempdir", str(spaced))
    try:
        designs.apply(qapp, designs.get("fresco"))
        combo = QComboBox()
        combo.addItem("Lavado")
        combo.resize(160, 34)
        qtbot.addWidget(combo)
        combo.show()
        img = combo.grab().toImage()
        arrow = [img.pixelColor(x, y).lightness() for x in range(img.width() - 24, img.width() - 6)
                 for y in range(8, img.height() - 8)]
        assert min(arrow) < 170  # la flecha (gris oscuro) se dibujó sobre el fondo blanco
        assert list(spaced.glob("gcc-ui/*/abajo.png"))
    finally:
        designs.apply(qapp, designs.get(designs.CLASSIC))
