#!/usr/bin/env bash
# Windows 10 limpio dentro de Docker (dockur/windows) para probar la instalación de GCC de punta a punta.
#
#   deploy/windows-docker/levantar.sh subir    # prepara la carpeta OEM con el último instalador y arranca
#   deploy/windows-docker/levantar.sh estado   # progreso de la instalación y resultado de la prueba
#   deploy/windows-docker/levantar.sh bajar    # apaga la VM (se conserva el disco)
#   deploy/windows-docker/levantar.sh borrar   # borra contenedor y disco (vuelve a instalar desde cero)
#
# Pantalla de Windows en el navegador: http://localhost:8006  (o Escritorio remoto a localhost:3389)
# Usuario/clave de la VM de prueba: gcc / gcc (solo existe dentro de esta VM local).
# Por defecto Windows 10 LTSC de evaluación (gratis, liviano, solo en inglés; región y teclado en español).
# Para probar un Windows en español: VERSION=10 LANGUAGE=Spanish levantar.sh subir  (Windows 10 Pro sin activar).
#
# Requiere KVM para ir a velocidad normal (Linux, o Windows 11 con virtualización anidada en WSL 2).
# Sin /dev/kvm (Windows 10 + WSL 2, como la PC de desarrollo) arranca con KVM=N: funciona pero ~10x más lento
# (la instalación de Windows tarda horas). Para pruebas rápidas está el job "instalacion" del CI.
set -euo pipefail
cd "$(dirname "$0")"
ROOT=$(cd ../.. && pwd)
NAME=gcc-windows
VOLUME=gcc-windows-disco

# En WSL sin la integración de Docker Desktop activada se usa directamente docker.exe de Windows.
if docker version >/dev/null 2>&1; then DOCKER=docker
else DOCKER="/mnt/c/Program Files/Docker/Docker/resources/bin/docker.exe"; fi

# Docker Desktop (Windows) solo monta rutas de Windows: la carpeta de trabajo va en C:\dev.
if grep -qi microsoft /proc/version 2>/dev/null; then
    WORK=/mnt/c/dev/gcc-windows; host_path() { wslpath -w "$1"; }
    INSTALADORES=/mnt/c/dev/gcc-win/build/instalador
else
    WORK="$ROOT/build/gcc-windows"; host_path() { echo "$1"; }
    INSTALADORES="$ROOT/build/instalador"
fi

d() { "$DOCKER" "$@"; }

case "${1:-estado}" in
subir)
    mkdir -p "$WORK/oem" "$WORK/compartido"
    setup=$(ls -1 "$INSTALADORES"/gcc-setup-*.exe 2>/dev/null | sort -V | tail -1 || true)
    [ -n "$setup" ] || { echo "No hay instalador: ejecute primero scripts/win.sh build"; exit 1; }
    rm -f "$WORK"/oem/gcc-setup-*.exe
    cp "$setup" "$ROOT/packaging/windows/prueba-instalacion.ps1" "$ROOT/packaging/windows/v1_mini.py" \
       oem/install.bat oem/ejecutar-prueba.ps1 "$WORK/oem/"
    echo "OEM: $(basename "$setup") + prueba-instalacion.ps1"
    kvm=(--device=/dev/kvm); accel=Y
    if [ ! -e /dev/kvm ]; then
        kvm=(); accel=N
        echo "AVISO: no hay /dev/kvm; Windows correrá sin aceleración (~10x más lento, la instalación tarda horas)."
    fi
    d rm -f "$NAME" >/dev/null 2>&1 || true
    MSYS_NO_PATHCONV=1 d run -d --name "$NAME" "${kvm[@]}" --cap-add NET_ADMIN --stop-timeout 120 \
        -p 127.0.0.1:8006:8006 -p 127.0.0.1:3389:3389/tcp -p 127.0.0.1:3389:3389/udp \
        -e VERSION="${VERSION:-10l}" -e LANGUAGE="${LANGUAGE:-English}" -e REGION=es-ES -e KEYBOARD=es-ES \
        -e USERNAME=gcc -e PASSWORD=gcc -e RAM_SIZE=4G -e CPU_CORES=4 -e DISK_SIZE=40G -e KVM=$accel \
        -v "$VOLUME:/storage" -v "$(host_path "$WORK/oem"):/oem" -v "$(host_path "$WORK/compartido"):/shared" \
        dockurr/windows
    echo "Arrancó. Progreso: $0 estado   Pantalla: http://localhost:8006"
    ;;
estado)
    d ps -a --filter "name=^${NAME}$" --format '{{.Names}}: {{.Status}}'
    d logs --tail 15 "$NAME" 2>&1 || true
    r="$WORK/compartido/resultado-instalacion-gcc.txt"
    if [ -f "$r" ]; then echo "--- Resultado de la prueba dentro de Windows ($r):"; tail -25 "$r"
    else echo "(Aún no hay resultado de la prueba: aparece cuando Windows termina de instalarse)"; fi
    ;;
bajar) d stop "$NAME" ;;
borrar) d rm -f "$NAME"; d volume rm "$VOLUME" ;;
*) echo "Uso: $0 subir|estado|bajar|borrar"; exit 2 ;;
esac
