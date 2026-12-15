"""Diseños de interfaz. El programa usa «fresco» (desde la 0.4.0); los demás quedan para comparar en desarrollo.

El instalado no muestra el selector. En desarrollo (`uv run gcc`, o GCC_DEV=1) aparece el menú «Diseño (dev)» para
cambiar en vivo, y `--diseno CLAVE` abre con uno (`clasico` es el aspecto nativo de Windows de hasta la 0.3.0).
Solo cambia el aspecto: estilo Qt, paleta, hoja de estilos (QSS) y cómo se navega entre pantallas. La lógica es la
misma en todos.
"""

from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from string import Template

from PySide6.QtCore import QDir, QPointF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPalette, QPen
from PySide6.QtWidgets import QApplication, QStyleFactory

DEFAULT = "fresco"  # el del programa instalado
CLASSIC = "clasico"  # sin estilo: lo que hay antes de aplicar un diseño


def dev_mode() -> bool:
    """Desde el código fuente, o con GCC_DEV=1 a propósito. Nunca en el instalado por defecto."""
    return os.environ.get("GCC_DEV") == "1" or not getattr(sys, "frozen", False)


@dataclass(frozen=True)
class Design:
    key: str
    name: str
    description: str
    style: str = ""  # "" = el nativo de Windows; "Fusion" = el propio de Qt (igual en todos los Windows)
    colors: dict[str, str] = field(default_factory=dict)  # paleta + variables del QSS
    qss: str = ""
    nav: str = "pestanas"  # pestanas | lateral | barra
    header: bool = False  # franja con negocio, sede y fecha
    font_pt: float = 0  # 0 = la del sistema
    alt_rows: bool = False
    columns: bool = False  # Facturar y Consultar en dos columnas (cobro a la derecha)
    page_title: bool = False  # título grande de la pantalla arriba y la marca en la barra lateral
    line_icons: bool = False  # iconos de línea propios (ui/icons.py) en vez de los de Windows
    nav_keys: bool = True  # mostrar la tecla (F2…) junto al nombre de cada pantalla
    grid: bool = True


# ----------------------------------------------------------------------------- colores
CUERO = {  # claro, acento color cuero
    "bg": "#F3F2F0", "card": "#FFFFFF", "input": "#FFFFFF", "border": "#D8D3CE", "text": "#1F1B18",
    "muted": "#6E6660", "accent": "#8A4B2A", "accent_hover": "#A35D36", "accent_soft": "#F3E6DC",
    "on_accent": "#FFFFFF", "alt": "#FAF8F6", "head": "#F7F4F1", "grid": "#EEE9E4", "danger": "#B3261E",
    "side": "#2B211B", "side_text": "#D9CFC7", "side_sel": "#3D2F26", "ok": "#2E7D32",
}
OSCURO = {
    "bg": "#1C1D20", "card": "#26282C", "input": "#1F2023", "border": "#3A3D43", "text": "#E7E5E2",
    "muted": "#A29C96", "accent": "#D58C5E", "accent_hover": "#E3A077", "accent_soft": "#4A3527",
    "on_accent": "#1C1D20", "alt": "#2B2D32", "head": "#2E3035", "grid": "#33363B", "danger": "#F2B8B5",
    "side": "#141517", "side_text": "#BDB7B1", "side_sel": "#2A2420", "ok": "#81C995",
}
CONTRASTE = {  # mostrador: letra grande, contraste alto
    "bg": "#FFFFFF", "card": "#FFFFFF", "input": "#FFFFFF", "border": "#5F5A55", "text": "#000000",
    "muted": "#3B3632", "accent": "#7A3E1D", "accent_hover": "#5E2E14", "accent_soft": "#F1DFD2",
    "on_accent": "#FFFFFF", "alt": "#F5F2EF", "head": "#EDE7E1", "grid": "#C9C2BB", "danger": "#9A1B14",
    "side": "#2B211B", "side_text": "#FFFFFF", "side_sel": "#7A3E1D", "ok": "#1B5E20",
}

# Lo mínimo para «fusion»: solo realza totales y el botón principal.
QSS_MINIMO = """
QLabel#granTotal, QLabel#granSaldo { font-size: 15pt; font-weight: 700; }
QLabel#granSaldo { color: $accent; }
QLabel#encabezadoFactura { font-size: 11pt; }
QPushButton[rol="primario"] { font-weight: 700; padding: 6px 18px; }
QPushButton[rol="peligro"] { color: $danger; }
"""

QSS_TARJETAS = """
QMainWindow, QDialog, QWizard, QWizardPage { background: $bg; }
QTabWidget::pane { border: none; background: $bg; top: -1px; }
QTabBar { qproperty-drawBase: 0; }
QTabBar::tab { background: transparent; color: $muted; padding: ${tab_pad}; margin-right: 4px;
    border: none; border-bottom: 3px solid transparent; }
QTabBar::tab:hover { color: $text; }
QTabBar::tab:selected { color: $accent; border-bottom: 3px solid $accent; font-weight: 600; }
QGroupBox { background: $card; border: 1px solid $border; border-radius: 10px; margin-top: 1.4em;
    padding: 12px 10px 10px 10px; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 10px; padding: 0 4px;
    color: $muted; font-weight: 600; }
QLabel { background: transparent; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }
QLineEdit, QSpinBox, QComboBox, QDateEdit, QPlainTextEdit, QTextEdit {
    background: $input; color: $text; border: 1px solid $border; border-radius: 6px; padding: 4px 8px;
    min-height: ${field_h}px; selection-background-color: $accent; selection-color: $on_accent; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QDateEdit:focus, QPlainTextEdit:focus {
    border: 2px solid $accent; padding: 3px 7px; }
QLineEdit:read-only { background: $alt; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled { color: $muted; background: $alt; }
QComboBox::drop-down, QDateEdit::drop-down { subcontrol-origin: padding; subcontrol-position: center right;
    width: 24px; border: none; }
QComboBox::down-arrow, QDateEdit::down-arrow { image: url(${icons}abajo.png); width: ${arrow}px; height: ${arrow}px; }
QSpinBox::up-button, QDateEdit::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 24px;
    border: none; background: transparent; }
QSpinBox::down-button, QDateEdit::down-button { subcontrol-origin: border; subcontrol-position: bottom right;
    width: 24px; border: none; background: transparent; }
QSpinBox::up-arrow, QDateEdit::up-arrow { image: url(${icons}arriba.png); width: ${arrow}px; height: ${arrow}px; }
QSpinBox::down-arrow, QDateEdit::down-arrow { image: url(${icons}abajo.png); width: ${arrow}px; height: ${arrow}px; }
QComboBox QAbstractItemView { background: $card; color: $text; border: 1px solid $border;
    selection-background-color: $accent_soft; selection-color: $text; outline: 0; }
QPushButton { background: $card; color: $text; border: 1px solid $border; border-radius: 6px;
    padding: 4px 14px; min-height: ${btn_h}px; }
QPushButton:hover { border-color: $accent; color: $accent; }
QPushButton:pressed { background: $accent_soft; }
QPushButton:disabled { color: $muted; background: $alt; border-color: $grid; }
QPushButton[rol="primario"] { background: $accent; color: $on_accent; border: 1px solid $accent;
    font-weight: 700; padding: 4px 22px; }
QPushButton[rol="primario"]:hover { background: $accent_hover; border-color: $accent_hover; color: $on_accent; }
QPushButton[rol="primario"]:disabled { background: $grid; border-color: $grid; color: $muted; }
QPushButton[rol="peligro"] { color: $danger; }
QPushButton[rol="peligro"]:hover { border-color: $danger; }
QTableWidget, QTableView { background: $card; color: $text; alternate-background-color: $alt;
    border: 1px solid $border; border-radius: 8px; gridline-color: $grid;
    selection-background-color: $accent_soft; selection-color: $text; outline: 0; }
QTableWidget::item { padding: 2px 6px; }
QHeaderView { background: transparent; }
QHeaderView::section { background: $head; color: $muted; border: none; border-bottom: 1px solid $border;
    padding: 6px 8px; font-weight: 600; }
QTableCornerButton::section { background: $head; border: none; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator, QTableWidget::indicator { width: ${check}px; height: ${check}px; border-radius: 4px;
    border: 2px solid $muted; background: $input; }
QCheckBox::indicator:checked, QTableWidget::indicator:checked { background: $accent; border-color: $accent;
    image: url(${icons}marca.png); }
QCheckBox::indicator:disabled, QTableWidget::indicator:disabled { border-color: $grid; background: $alt; }
QRadioButton { spacing: 8px; }
QRadioButton::indicator { width: ${check}px; height: ${check}px; border-radius: ${radio_r}px; border: 2px solid $muted;
    background: $input; }
QRadioButton::indicator:checked { border-color: $accent; background: qradialgradient(cx:0.5, cy:0.5, radius:0.5,
    fx:0.5, fy:0.5, stop:0 $accent, stop:0.45 $accent, stop:0.55 $input, stop:1 $input); }
QLabel#granTotal { font-size: ${big}pt; font-weight: 700; color: $text; }
QLabel#granSaldo { font-size: ${big}pt; font-weight: 700; color: $accent; }
QLabel#estadoCliente { color: $muted; font-style: italic; }
QLabel#encabezadoFactura { background: $card; border: 1px solid $border; border-left: 5px solid $accent;
    border-radius: 6px; padding: 8px 12px; font-size: ${head_pt}pt; }
QWidget#panelCobro[columnas="true"] { background: $card; border: 1px solid $border; border-radius: 10px; }
QLabel#cabecera { background: $card; color: $text; border-bottom: 1px solid $border; padding: 10px 18px; }
QStatusBar { background: $card; color: $muted; border-top: 1px solid $border; }
QMenuBar { background: $card; color: $text; border-bottom: 1px solid $border; }
QMenuBar::item:selected { background: $accent_soft; }
QMenu { background: $card; color: $text; border: 1px solid $border; }
QMenu::item:selected { background: $accent_soft; color: $text; }
QListWidget#navegacion { background: $side; color: $side_text; border: none; outline: 0; padding-top: 10px; }
QListWidget#navegacion::item { padding: ${nav_pad}; border-left: 4px solid transparent; }
QListWidget#navegacion::item:hover { background: $side_sel; }
QListWidget#navegacion::item:selected { background: $side_sel; color: #FFFFFF; border-left: 4px solid $accent;
    font-weight: 600; }
QToolBar#barraNav { background: $card; border: none; border-bottom: 1px solid $border; spacing: 6px;
    padding: 6px 10px; }
QToolBar#barraNav QToolButton { color: $text; padding: ${bar_pad}; border-radius: 8px; font-weight: 600; }
QToolBar#barraNav QToolButton:hover { background: $accent_soft; }
QToolBar#barraNav QToolButton:checked { background: $accent; color: $on_accent; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical { background: $border; border-radius: 4px; min-height: 30px; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; }
QScrollBar::handle:horizontal { background: $border; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QToolTip { background: $card; color: $text; border: 1px solid $border; padding: 4px; }
"""

NORMAL = {"radio_r": "9", "arrow": "10", "tab_pad": "8px 16px", "field_h": "22", "btn_h": "22", "check": "16", "big": "17", "head_pt": "11",
          "nav_pad": "12px 18px", "bar_pad": "6px 14px"}
GRANDE = {"radio_r": "12", "arrow": "14", "tab_pad": "10px 20px", "field_h": "30", "btn_h": "32", "check": "22", "big": "22", "head_pt": "13",
          "nav_pad": "16px 20px", "bar_pad": "10px 20px"}

# ----------------------------------------------------------------------------- diseños «modernos»
# Una sola plantilla; cada diseño cambia colores, radios y densidad.
QSS_MODERNO = """
QMainWindow, QDialog, QWizard, QWizardPage { background: $bg; }
QTabWidget::pane { border: none; }
QLabel { background: transparent; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }
QGroupBox { background: $group_bg; border: 1px solid $group_border; border-radius: ${radius}px; margin-top: 1.8em;
    padding: ${group_pad}; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: ${title_left}px; padding: 0 2px;
    color: $text; font-weight: 600; }
QLineEdit, QSpinBox, QComboBox, QDateEdit, QPlainTextEdit, QTextEdit {
    background: $input; color: $text; border: 1px solid $input_border; border-radius: ${field_r}px;
    padding: 4px 10px; min-height: ${field_h}px; selection-background-color: $accent_soft; selection-color: $text; }
QLineEdit:hover, QSpinBox:hover, QComboBox:hover, QDateEdit:hover, QPlainTextEdit:hover { border-color: $border_strong; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QDateEdit:focus, QPlainTextEdit:focus {
    background: $input_focus; border: 2px solid $accent; padding: 3px 9px; }
QLineEdit:read-only { color: $muted; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QPlainTextEdit:disabled { color: $muted; background: $alt;
    border-color: $grid; }
QComboBox::drop-down, QDateEdit::drop-down { subcontrol-origin: padding; subcontrol-position: center right;
    width: 26px; border: none; }
QComboBox::down-arrow, QDateEdit::down-arrow { image: url(${icons}abajo.png); width: ${arrow}px; height: ${arrow}px; }
QSpinBox::up-button, QDateEdit::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 24px;
    border: none; background: transparent; }
QSpinBox::down-button, QDateEdit::down-button { subcontrol-origin: border; subcontrol-position: bottom right;
    width: 24px; border: none; background: transparent; }
QSpinBox::up-arrow, QDateEdit::up-arrow { image: url(${icons}arriba.png); width: ${arrow}px; height: ${arrow}px; }
QSpinBox::down-arrow, QDateEdit::down-arrow { image: url(${icons}abajo.png); width: ${arrow}px; height: ${arrow}px; }
QComboBox QAbstractItemView { background: $card; color: $text; border: 1px solid $border; padding: 4px;
    selection-background-color: $hover; selection-color: $text; outline: 0; }
QPushButton { background: $btn_bg; color: $text; border: 1px solid $btn_border; border-radius: ${btn_r}px;
    padding: 4px 16px; min-height: ${btn_h}px; font-weight: 500; }
QPushButton:hover { background: $hover; border-color: $border_strong; }
QPushButton:pressed { background: $pressed; }
QPushButton:focus { border-color: $accent; }
QPushButton:disabled { color: $muted; background: $alt; border-color: $grid; }
QPushButton[rol="primario"] { background: $primary; color: $on_primary; border: 1px solid $primary; font-weight: 600;
    padding: 4px 22px; }
QPushButton[rol="primario"]:hover { background: $primary_hover; border-color: $primary_hover; }
QPushButton[rol="primario"]:disabled { background: $grid; border-color: $grid; color: $muted; }
QPushButton[rol="peligro"] { color: $danger; }
QPushButton[rol="peligro"]:hover { background: $danger_soft; border-color: $danger; }
QTableWidget, QTableView { background: $card; color: $text; alternate-background-color: $alt;
    border: 1px solid $table_border; border-radius: ${radius}px; gridline-color: $grid;
    selection-background-color: $accent_soft; selection-color: $text; outline: 0; }
QTableWidget::item { padding: 0 8px; border-bottom: 1px solid $grid; }
QTableWidget::item:hover { background: $hover; }
QTableWidget::item:selected { background: $accent_soft; color: $text; }
QHeaderView { background: transparent; }
QHeaderView::section { background: $card; color: $muted; border: none; border-bottom: 1px solid $border;
    padding: 8px; font-weight: 600; }
QTableCornerButton::section { background: $card; border: none; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator, QTableWidget::indicator { width: ${check}px; height: ${check}px; border-radius: 5px;
    border: 1.5px solid $border_strong; background: $input_focus; }
QCheckBox::indicator:checked, QTableWidget::indicator:checked { background: $accent; border-color: $accent;
    image: url(${icons}marca.png); }
QCheckBox::indicator:disabled, QTableWidget::indicator:disabled { border-color: $grid; background: $alt; }
QRadioButton { spacing: 8px; }
QRadioButton::indicator { width: ${check}px; height: ${check}px; border-radius: ${radio_r}px;
    border: 1.5px solid $border_strong; background: $input_focus; }
QRadioButton::indicator:checked { border-color: $accent; background: qradialgradient(cx:0.5, cy:0.5, radius:0.5,
    fx:0.5, fy:0.5, stop:0 $accent, stop:0.45 $accent, stop:0.55 $input_focus, stop:1 $input_focus); }
QLabel#granTotal { font-size: ${big}pt; font-weight: 700; color: $text; }
QLabel#granSaldo { font-size: ${big}pt; font-weight: 700; color: $accent; }
QLabel#estadoCliente { color: $muted; }
QLabel#encabezadoFactura { background: $card; border: 1px solid $border; border-radius: ${radius}px;
    padding: 10px 14px; font-size: ${head_pt}pt; }
QWidget#panelCobro[columnas="true"] { background: $card; border: 1px solid $border; border-radius: ${radius}px; }
QWidget#cabecera { background: $header_bg; border-bottom: 1px solid $header_border; }
QLabel#tituloPagina { font-size: ${title_pt}pt; font-weight: 600; color: $text; padding: 12px 20px; }
QLabel#infoSede { color: $muted; padding: 12px 20px; }
QWidget#lateral { background: $side; border-right: 1px solid $side_border; }
QLabel#marca { color: $side_strong; padding: 20px 20px 16px 20px; }
QListWidget#navegacion { background: transparent; color: $side_text; border: none; outline: 0; padding: 0 10px; }
QListWidget#navegacion::item { padding: ${nav_pad}; border-radius: ${nav_r}px; margin: 1px 0; }
QListWidget#navegacion::item:hover { background: $side_hover; }
QListWidget#navegacion::item:selected { background: $side_sel; color: $side_sel_text; font-weight: 600; }
QToolBar#barraNav { background: $header_bg; border: none; border-bottom: 1px solid $header_border; spacing: 4px;
    padding: 8px 14px; }
QToolBar#barraNav QToolButton { color: $side_text; padding: 7px 16px; border-radius: ${nav_r}px; font-weight: 600; }
QToolBar#barraNav QToolButton:hover { background: $side_hover; }
QToolBar#barraNav QToolButton:checked { background: $side_sel; color: $side_sel_text; }
QStatusBar { background: $bg; color: $muted; border-top: 1px solid $header_border; }
QMenuBar { background: $header_bg; color: $text; border-bottom: 1px solid $header_border; }
QMenuBar::item:selected, QMenu::item:selected { background: $hover; color: $text; }
QMenu { background: $card; color: $text; border: 1px solid $border; padding: 4px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $border_strong; border-radius: 3px; min-height: 30px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $border_strong; border-radius: 3px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QToolTip { background: $text; color: $bg; border: none; padding: 5px 8px; border-radius: 4px; }
"""

MODERNO_TAM = {"radius": "10", "field_r": "8", "btn_r": "8", "nav_r": "8", "group_pad": "10px", "title_left": "10",
               "field_h": "26", "btn_h": "26", "check": "16", "radio_r": "9", "arrow": "10", "big": "20",
               "head_pt": "11", "title_pt": "17", "nav_pad": "9px 12px"}

MINIMAL = {**MODERNO_TAM, "group_pad": "6px 0 0 0", "title_left": "0",
    "bg": "#FFFFFF", "card": "#FFFFFF", "input": "#F4F4F5", "input_border": "#F4F4F5", "input_focus": "#FFFFFF",
    "border": "#E4E4E7", "border_strong": "#D4D4D8", "table_border": "#FFFFFF", "text": "#18181B",
    "muted": "#71717A", "accent": "#8A4B2A", "accent_soft": "#F6EEE8", "on_accent": "#FFFFFF",
    "primary": "#18181B", "primary_hover": "#3F3F46", "on_primary": "#FFFFFF", "btn_bg": "#FFFFFF",
    "btn_border": "#E4E4E7", "hover": "#F4F4F5", "pressed": "#E4E4E7", "alt": "#FFFFFF", "grid": "#F0F0F1",
    "danger": "#B91C1C", "danger_soft": "#FEF2F2", "group_bg": "transparent", "group_border": "transparent",
    "header_bg": "#FFFFFF", "header_border": "#F0F0F1", "side": "#FAFAFA", "side_border": "#EFEFF1",
    "side_text": "#52525B", "side_strong": "#18181B", "side_hover": "#F0F0F1", "side_sel": "#ECECEE",
    "side_sel_text": "#18181B"}
FRESCO = {**MODERNO_TAM, "radius": "14", "field_r": "10", "btn_r": "16", "nav_r": "16", "group_pad": "8px 12px",
    "title_left": "12", "field_h": "25", "btn_h": "25",
    "bg": "#F2F7F5", "card": "#FFFFFF", "input": "#FFFFFF", "input_border": "#D3E0DB", "input_focus": "#FFFFFF",
    "border": "#E0EAE6", "border_strong": "#BFD0CA", "table_border": "#E0EAE6", "text": "#10231E",
    "muted": "#5B6E68", "accent": "#0E7C66", "accent_soft": "#DDF2EC", "on_accent": "#FFFFFF",
    "primary": "#0E7C66", "primary_hover": "#0A6654", "on_primary": "#FFFFFF", "btn_bg": "#FFFFFF",
    "btn_border": "#D3E0DB", "hover": "#EDF5F2", "pressed": "#DCEAE5", "alt": "#F8FBFA", "grid": "#EDF2F0",
    "danger": "#C0392B", "danger_soft": "#FDECEA", "group_bg": "#FFFFFF", "group_border": "#E0EAE6",
    "header_bg": "#FFFFFF", "header_border": "#E0EAE6", "side": "#FFFFFF", "side_border": "#E0EAE6",
    "side_text": "#3C4F49", "side_strong": "#10231E", "side_hover": "#EDF5F2", "side_sel": "#DDF2EC",
    "side_sel_text": "#0E7C66"}
PROFESIONAL = {**MODERNO_TAM, "radius": "8", "field_r": "6", "btn_r": "6", "nav_r": "6", "field_h": "24",
    "btn_h": "24", "big": "19",
    "bg": "#F5F6F8", "card": "#FFFFFF", "input": "#FFFFFF", "input_border": "#D0D5DD", "input_focus": "#FFFFFF",
    "border": "#E4E7EC", "border_strong": "#98A2B3", "table_border": "#E4E7EC", "text": "#101828",
    "muted": "#667085", "accent": "#2F55D4", "accent_soft": "#EAF0FF", "on_accent": "#FFFFFF",
    "primary": "#2F55D4", "primary_hover": "#2546B5", "on_primary": "#FFFFFF", "btn_bg": "#FFFFFF",
    "btn_border": "#D0D5DD", "hover": "#F2F4F7", "pressed": "#E4E7EC", "alt": "#FAFBFC", "grid": "#EEF0F3",
    "danger": "#B42318", "danger_soft": "#FEF3F2", "group_bg": "#FFFFFF", "group_border": "#E4E7EC",
    "header_bg": "#FFFFFF", "header_border": "#E4E7EC", "side": "#101828", "side_border": "#101828",
    "side_text": "#C3CAD5", "side_strong": "#FFFFFF", "side_hover": "#1D2939", "side_sel": "#243045",
    "side_sel_text": "#FFFFFF"}

DESIGNS: dict[str, Design] = {d.key: d for d in (
    Design("clasico", "Clásico (hasta 0.3.0)", "Controles nativos de Windows, sin estilo propio."),
    Design("fusion", "Fusion + paleta cuero",
           "Cambio mínimo: estilo Fusion de Qt (se ve igual en Windows 10 y 11), color de la marca, totales "
           "grandes y botón principal resaltado.",
           style="Fusion", colors=CUERO, qss=QSS_MINIMO, alt_rows=True),
    Design("tarjetas", "Tarjetas",
           "Fondo gris claro, cada bloque como tarjeta blanca con bordes redondeados, campos y botones más "
           "aireados, pestañas subrayadas y tablas sin cuadrícula.",
           style="Fusion", colors={**CUERO, **NORMAL}, qss=QSS_TARJETAS, alt_rows=True, grid=False),
    Design("lateral", "Menú lateral + dos columnas",
           "Como «Tarjetas», pero las pantallas se eligen en una barra lateral oscura (con su tecla), arriba "
           "queda una franja con negocio, sede y fecha, y en Facturar y Consultar el cobro va en una columna a "
           "la derecha (las prendas tienen toda la altura).",
           style="Fusion", colors={**CUERO, **NORMAL}, qss=QSS_TARJETAS, nav="lateral", header=True,
           alt_rows=True, grid=False, columns=True),
    Design("oscuro", "Oscuro",
           "Igual a «Menú lateral + dos columnas», en modo oscuro con acento cobre.",
           style="Fusion", colors={**OSCURO, **NORMAL}, qss=QSS_TARJETAS, nav="lateral", header=True,
           alt_rows=True, grid=False, columns=True),
    Design("mostrador", "Mostrador (letra grande)",
           "Para pantallas táctiles o personas que ven poco: letra de 12 pt, botones y casillas grandes, "
           "contraste alto, botones de pantalla arriba y cobro en columna a la derecha.",
           style="Fusion", colors={**CONTRASTE, **GRANDE}, qss=QSS_TARJETAS, nav="barra",
           font_pt=12, alt_rows=True, grid=False, columns=True),
    Design("minimal", "Minimalista",
           "Blanco, sin cajas: las secciones se separan con aire y títulos. Campos rellenos en gris muy claro, "
           "botón principal negro, un solo acento (cuero) para el saldo. Barra lateral clara con iconos de línea "
           "y el nombre de la pantalla como título.",
           style="Fusion", colors=MINIMAL, qss=QSS_MODERNO, nav="lateral", header=True, page_title=True,
           line_icons=True, nav_keys=False, font_pt=10, grid=False, columns=True),
    Design("fresco", "Fresco (predeterminado)",
           "Fondo verde agua muy suave, tarjetas blancas con esquinas amplias, botones en forma de píldora y acento "
           "verde azulado. Pantallas en una barra superior con iconos de línea; negocio, sede y fecha a la derecha.",
           style="Fusion", colors=FRESCO, qss=QSS_MODERNO, nav="barra",
           line_icons=True, nav_keys=False, font_pt=10, alt_rows=True, grid=False, columns=True),
    Design("profesional", "Profesional",
           "Sobrio y denso, como una aplicación de gestión: barra lateral grafito, fondo gris claro, tarjetas con "
           "borde fino, esquinas pequeñas y acento azul. Título de pantalla y sede arriba.",
           style="Fusion", colors=PROFESIONAL, qss=QSS_MODERNO, nav="lateral", header=True, page_title=True,
           line_icons=True, nav_keys=False, font_pt=10, alt_rows=True, grid=False, columns=True),
)}


def get(key: str | None) -> Design:
    return DESIGNS.get((key or "").strip().lower(), DESIGNS[DEFAULT])


_original: dict[str, object] = {}


def apply(app: QApplication, design: Design) -> None:
    """Aplica estilo, paleta, fuente y QSS a toda la aplicación. «clasico» deja todo como Windows lo da."""
    if not _original:
        _original.update(style=app.style().name(), font=QFont(app.font()))
    app.setStyleSheet("")
    app.setStyle(QStyleFactory.create(design.style or str(_original["style"])))
    app.setPalette(palette(design) if design.colors else app.style().standardPalette())
    font = QFont(_original["font"])
    if design.font_pt:
        font.setPointSizeF(design.font_pt)
    app.setFont(font)
    if design.qss:
        values = dict(design.colors)
        if "${icons}" in design.qss:
            # prefijo de Qt en vez de la ruta: una carpeta con espacios (C:\Users\Juan Perez) rompería url() del QSS
            QDir.setSearchPaths("gccui", [icons(design.colors["muted"], design.colors["on_accent"])])
            values["icons"] = "gccui:"
        qss = Template(design.qss).safe_substitute(values)
        if design.font_pt:  # con QSS activo, app.setFont no llega a todos los widgets: se fija aquí
            qss = f"QWidget {{ font-size: {design.font_pt:g}pt; }}\n" + qss
        app.setStyleSheet(qss)


def icons(color: str, mark: str) -> str:
    """Flechas y marca de casilla (PNG) en los colores del diseño: con QSS, Qt no dibuja las suyas."""
    folder = Path(tempfile.gettempdir()) / "gcc-ui" / f"{color.lstrip('#')}-{mark.lstrip('#')}"
    shapes = {"abajo": (color, ((3, 6), (8, 11), (13, 6))), "arriba": (color, ((3, 10), (8, 5), (13, 10))),
              "marca": (mark, ((3, 8), (6.5, 11.5), (13, 4.5)))}
    for name, (color, pts) in shapes.items():
        target = folder / f"{name}.png"
        if target.exists():
            continue
        folder.mkdir(parents=True, exist_ok=True)
        img = QImage(32, 32, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(color), 3.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPolyline([QPointF(x * 2, y * 2) for x, y in pts])
        painter.end()
        img.save(str(target))
    return folder.as_posix()


def palette(design: Design) -> QPalette:
    c = {k: QColor(v) for k, v in design.colors.items() if v.startswith("#")}
    p = QPalette()
    role = QPalette.ColorRole
    for r, key in ((role.Window, "bg"), (role.WindowText, "text"), (role.Base, "input"),
                   (role.AlternateBase, "alt"), (role.Text, "text"), (role.Button, "card"),
                   (role.ButtonText, "text"), (role.Highlight, "accent"), (role.HighlightedText, "on_accent"),
                   (role.ToolTipBase, "card"), (role.ToolTipText, "text"), (role.PlaceholderText, "muted"),
                   (role.Link, "accent"), (role.Mid, "border"), (role.Midlight, "grid")):
        p.setColor(r, c[key])
    for r in (role.WindowText, role.Text, role.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, r, c["muted"])
    return p
