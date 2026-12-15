"""Adaptadores del sistema operativo. Windows en producción; Linux solo para desarrollo y pruebas."""

from __future__ import annotations

import sys

if sys.platform == "win32":
    from gcc.platform import windows as current
else:
    from gcc.platform import linux as current

__all__ = ["current"]
