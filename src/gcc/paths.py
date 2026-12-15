"""Dónde viven los datos. Nunca dentro de la carpeta del programa: las actualizaciones la reemplazan."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent


def default_data_dir() -> Path:
    """GCC_DATOS manda; instalado: C:\\GCC\\app\\gcc.exe -> C:\\GCC\\datos; en desarrollo, carpeta de usuario."""
    env = os.environ.get("GCC_DATOS")
    if env:
        return Path(env)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent.parent / "datos"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "gcc-dev" / "datos"
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "gcc-dev"


@dataclass(frozen=True)
class DataPaths:
    root: Path

    @property
    def db(self) -> Path:
        return self.root / "gcc.db"

    @property
    def backups(self) -> Path:
        return self.root / "respaldos"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def incoming_config(self) -> Path:
        return self.root / "config" / "entrante"

    @property
    def applied_config(self) -> Path:
        return self.root / "config" / "aplicada"

    @property
    def prints(self) -> Path:
        return self.root / "impresiones"

    @property
    def updates(self) -> Path:
        return self.root / "actualizaciones"

    def ensure(self) -> DataPaths:
        for p in (self.root, self.backups, self.logs, self.incoming_config, self.applied_config):
            p.mkdir(parents=True, exist_ok=True)
        return self
