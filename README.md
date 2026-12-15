# GC&C — facturación para lavandería y tintorería (v2)

Programa de escritorio para Windows 10/11 de 64 bits. Funciona sin internet. Se desarrolla en Linux (WSL) y se compila y prueba en Windows.

## Dónde vive cada cosa en una PC instalada

| Carpeta | Qué hay | Actualizaciones |
|---|---|---|
| `C:\GCC\app` | el programa (`gcc.exe`, `gcc-cli.exe`) | se reemplaza completa |
| `C:\GCC\datos\gcc.db` | **la base de datos** (clientes, facturas, pagos y configuración) | nunca se toca |
| `C:\GCC\datos\respaldos` | 14 diarios, 12 mensuales, eventos (antes de migrar o restaurar) y el original de la v1 | — |
| `C:\GCC\datos\logs` | registro de errores | — |
| `C:\GCC\datos\config\entrante` | `.gccconfig` que llegan por Syncthing o USB; se aplican al abrir | — |

## Primera vez en una sede

El asistente ofrece tres caminos:

1. **Sede nueva**: base vacía. Opcionalmente copia solo los clientes de otra base y fija el número de la primera factura.
2. **Migrar desde la v1**: elige el `.db` viejo. Se archiva una copia intacta, se convierten fechas, estados y pagos, se validan conteos y sumas, y la numeración continúa. Si algo no cuadra, no se guarda nada.
3. **Restaurar un respaldo** de la v2.

Lo mismo se puede hacer sin ventana:

```
gcc-cli importar-v1 D:\migration_test.db --negocio "GAMUZAS, CUERO & COLOR" --sede 2 --prefijo S2 --pin 1234 --telefono 3203198958
gcc-cli nueva-sede --negocio "GAMUZAS, CUERO & COLOR" --sede 3 --prefijo S3 --consecutivo 1 --clientes-de D:\sede1.db --pin 1234
gcc-cli info
```

## Desarrollo

```bash
# En WSL (Ubuntu, WSL 2)
uv sync
scripts/check.sh            # ruff + pytest (Qt sin pantalla)
uv run gcc-cli autoprueba   # flujo completo; deja recibo.png/pdf/escpos en una carpeta temporal

# Contra Windows: copia a C:\dev\gcc-win y usa el Python de Windows
scripts/win.sh test         # pruebas en Windows
scripts/win.sh run          # abre la app en Windows
scripts/win.sh build        # gcc.exe + gcc-cli.exe + build\instalador\gcc-setup-X.exe + latest.json
```

Reglas:
- `core`, `db` y `services` no importan Qt ni win32. Lo verifica `tests/test_updater_arch_cli.py`.
- Siempre `encoding="utf-8"` (ruff PLW1514).
- Fechas en la base en ISO; dinero en pesos enteros.
- Cada cambio de esquema es un archivo nuevo `src/gcc/db/sql/NNNN_nombre.sql`. Nunca se edita uno publicado.

## Versiones y actualización

1. Subir `__version__` en `src/gcc/__init__.py`.
2. `scripts/win.sh build`.
3. Publicar `gcc-setup-X.exe` y `latest.json` en GitHub Releases, en una carpeta compartida o en una USB.
4. En Configuración, la "URL de actualizaciones" apunta a ese `latest.json` (también vale `file:///D:/latest.json`).

La app verifica el SHA-256, respalda la base, instala en silencio y se vuelve a abrir. Sin conexión no pasa nada.

## Impresión

Modos (Configuración > Modo de impresión):

- **Imagen ESC/POS**: la misma imagen de la vista previa se envía cruda a la cola de Windows. Funciona con el driver del fabricante o con el driver integrado "Generic / Text Only".
- **Texto ESC/POS**: para impresoras lentas.
- **Driver**: pasa por el driver de Windows.
- **Red**: IP y puerto 9100.
- **Archivo**: guarda PNG y ESC/POS en `datos\impresiones`, para pruebas.

## Multi-sede

Cada sede tiene su propia `gcc.db`, con número y prefijo de sede.

- Con "Copia diaria también en" apuntando a una carpeta de Syncthing, el dueño recibe `gcc-sedeN.db` y ve el total de todas las sedes en Reportes > Consolidado.
- Un `.gccconfig` dejado en `datos\config\entrante` de una sede se aplica al abrir. Si trae `"branch_id": N`, solo se aplica en esa sede.
