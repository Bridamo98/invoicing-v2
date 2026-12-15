#!/usr/bin/env bash
# Ciclo diario en Linux: lint + pruebas (Qt sin pantalla).
set -euo pipefail
cd "$(dirname "$0")/.."
uv run ruff check src tests
QT_QPA_PLATFORM=offscreen uv run pytest "$@"
