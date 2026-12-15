#!/usr/bin/env bash
# Ejecuta en Windows (desde WSL) sobre una copia en C:\dev\gcc-win. Nunca se compila desde \\wsl.localhost.
#   scripts/win.sh test      pruebas con el Python de Windows
#   scripts/win.sh run       abre la app en Windows
#   scripts/win.sh build     exe + instalador (build\instalador\gcc-setup-X.exe)
#   scripts/win.sh cli ...   gcc-cli con el Python de Windows
#   scripts/win.sh py ...    python con el entorno de Windows (p. ej. scripts/capturas_ui.py)
set -euo pipefail
cd "$(dirname "$0")/.."
DEST=/mnt/c/dev/gcc-win
mkdir -p "$DEST"
rsync -a --delete --exclude .venv --exclude .git --exclude out --exclude build --exclude '__pycache__' \
    --exclude .pytest_cache --exclude .ruff_cache ./ "$DEST/"

UV='$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source; if (-not $uv) { $uv = "$env:USERPROFILE\.local\bin\uv.exe" }'
ps() { powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "Set-Location C:\\dev\\gcc-win; $UV; $1"; }

cmd="${1:-test}"
shift || true
case "$cmd" in
    test)  ps "& \$uv sync --frozen; & \$uv run pytest $*" ;;
    run)   ps "& \$uv sync --frozen; & \$uv run gcc $*" ;;
    cli)   ps "& \$uv sync --frozen; & \$uv run gcc-cli $*" ;;
    py)    ps "& \$uv sync --frozen; & \$uv run python $*" ;;
    build) powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\dev\gcc-win\packaging\windows\build.ps1' "$@" ;;
    *) echo "uso: $0 test|run|build|cli|py" >&2; exit 2 ;;
esac
