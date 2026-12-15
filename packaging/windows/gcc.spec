# PyInstaller: carpeta única con dos ejecutables que comparten librerías.
#   gcc.exe      ventana (sin consola)
#   gcc-cli.exe  soporte técnico y autoprueba (con consola)
# Uso: uv run pyinstaller --noconfirm packaging/windows/gcc.spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

HERE = Path(SPECPATH)
ROOT = HERE.parent.parent
datas = collect_data_files("gcc", includes=["**/*.sql", "**/*.html", "**/*.ttf", "**/*.txt"])
excludes = [
    "tkinter", "unittest", "pydoc", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtNetwork",
    "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDBus",
    "PySide6.QtConcurrent", "PySide6.QtXml",
]
# build.ps1 lo genera desde gcc.ui.app_icon antes de compilar (no se guarda en el repo).
ICON = ROOT / "build" / "gcc.ico"
icon = [str(ICON)] if ICON.exists() else None
common = dict(pathex=[str(ROOT / "src")], datas=datas, excludes=excludes, hiddenimports=["win32timezone"])

a_gui = Analysis([str(HERE / "gcc_gui.py")], **common)
a_cli = Analysis([str(HERE / "gcc_cli.py")], **common)

exe_gui = EXE(PYZ(a_gui.pure), a_gui.scripts, [], exclude_binaries=True, name="gcc", console=False,
              upx=False, icon=icon, version=str(HERE / "version.txt") if (HERE / "version.txt").exists() else None)
exe_cli = EXE(PYZ(a_cli.pure), a_cli.scripts, [], exclude_binaries=True, name="gcc-cli", console=True, upx=False,
              icon=icon)

coll = COLLECT(exe_gui, a_gui.binaries, a_gui.datas, exe_cli, a_cli.binaries, a_cli.datas,
               upx=False, name="gcc")
