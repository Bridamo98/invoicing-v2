# GC&C v2 — Facturación para lavandería y tintorería

Programa de escritorio para **Gamuzas, Cuero & Color**: factura prendas, registra abonos y entregas, imprime recibos en impresora térmica de 80 mm y saca reportes de caja.

- **Funciona sin internet** y en PCs modestas.
- **Una instalación por sede**, cada una con su propia base de datos.
- **Todo es gratuito**: no depende de ningún servicio de pago ni de un servidor que se pueda caer.

Reemplaza a la v1 (repo [`Bridamo98/invoicing`](https://github.com/Bridamo98/invoicing)), que se mantiene solo para arreglos urgentes mientras las sedes migran.

> **Estado: MVP funcional (0.3.0).** Asistente que revisa e instala la impresora térmica con un clic. Todas las funciones de la v1 (verificado pantalla por pantalla contra la v1 real, ver [1.1](#11-equivalencia-con-la-v1-pantalla-por-pantalla)) más las mejoras propuestas. La interfaz funciona pero no tiene diseño visual todavía. Ver [Próximos pasos](#14-próximos-pasos).

---

## Contenido

1. [Qué cambia respecto a la v1](#1-qué-cambia-respecto-a-la-v1)
   - [1.1 Equivalencia con la v1, pantalla por pantalla](#11-equivalencia-con-la-v1-pantalla-por-pantalla)
   - [1.2 Diferencias intencionales (errores de la v1 corregidos)](#12-diferencias-intencionales-errores-de-la-v1-corregidos)
2. [Cómo funciona el sistema (visión general)](#2-cómo-funciona-el-sistema-visión-general)
3. [Cómo está construido el código](#3-cómo-está-construido-el-código)
4. [Modelo de datos y reglas de negocio](#4-modelo-de-datos-y-reglas-de-negocio)
5. [Impresión](#5-impresión)
6. [Instalar en una PC que no tiene nada](#6-instalar-en-una-pc-que-no-tiene-nada)
7. [Migrar una sede que usa la v1](#7-migrar-una-sede-que-usa-la-v1)
8. [Respaldos, restauración y cambio de PC](#8-respaldos-restauración-y-cambio-de-pc)
9. [Actualizaciones](#9-actualizaciones)
10. [Varias sedes](#10-varias-sedes)
11. [Cómo se probó](#11-cómo-se-probó)
12. [Desarrollo: entorno y ciclo de trabajo](#12-desarrollo-entorno-y-ciclo-de-trabajo)
13. [Contenerización: qué se analizó y qué se decidió](#13-contenerización-qué-se-analizó-y-qué-se-decidió)
14. [Próximos pasos](#14-próximos-pasos)
15. [Soporte técnico (gcc-cli y problemas comunes)](#15-soporte-técnico)

---

## 1. Qué cambia respecto a la v1

| Tema | v1 | v2 |
|---|---|---|
| Instalar o actualizar | Compilar en modo carpeta y copiar todo a mano sin pisar la `.db` | Un instalador de **29 MB** (`gcc-setup-X.exe`). Actualiza en silencio y **nunca toca los datos** |
| Datos | `static_dependencies\migration_test.db`, mezclada con el programa | `C:\GCC\datos\gcc.db`, separada del programa (`C:\GCC\app`) |
| Configuración del recibo | Escrita en el código (`utils.py`) | Guardada en la base y editable desde la app; se lee en cada impresión |
| Nueva sede | Copiar el programa, copiar la base y borrar clientes a mano | Asistente: sede nueva, copiar solo clientes, fijar consecutivo |
| Migración | — | Importador validado: si no cuadra un peso, no guarda nada |
| Caja | Se calculaba desde las facturas, así que un día cerrado cambiaba después | Libro de pagos con fecha: un día cerrado no cambia nunca |
| Anular | `DELETE` y reajuste del autoincremento | Anulación con PIN y motivo; la devolución queda registrada |
| Respaldos | Manuales | Automáticos (14 diarios + 12 mensuales) y antes de cada cambio delicado |
| Impresión | HTML → wkhtmltopdf → PDF → Ghostscript → gsprint (≈125 MB, 2014–2020) | HTML → imagen con Qt → ESC/POS directo (0 MB extra). Vista previa idéntica, PDF y código de barras |
| Error de "mes actual" en diciembre | Cerraba la app | Corregido (y cubierto por pruebas) |
| Arquitectura | 32 bits, Python 3.9, PyQt5 5.9, Miniconda | 64 bits, Python 3.12, PySide6 (Qt 6), uv |

### 1.1 Equivalencia con la v1, pantalla por pantalla

Se ejecutaron **las dos versiones con los mismos datos** (14/12/2026):

- La v1 real (`system_logic.pyw`, Python 3.9 de 32 bits) se manejó con un guion sobre una **copia** de su base.
- Su recorrido fue: factura nueva, abono, abono excesivo, entrega parcial, entrega total con cambio, reimpresión, cliente existente, teléfono con otro nombre, abono mayor que el total, anulación, editar cliente, filtros, los 8 reportes, rango manual y estado actual.
- Después la base que dejó la v1 se importó en la v2 y se compararon las cifras de cada pantalla.
- El mismo recorrido quedó como prueba automática: `tests/test_v1_parity.py`.

**Generar factura → Facturar (F2)**

| v1 | v2 |
|---|---|
| Teléfono (solo dígitos) + **Buscar** → nombre; error si no existe | Teléfono + **Buscar** (o Enter) → nombre, o "Cliente nuevo: escriba el nombre" |
| Agregar artículo: Cantidad, Servicio (Lavado/Tintura/Arreglo), Descripción **obligatoria**, **Valor unitario** | Igual. Valor del artículo = cantidad × valor unitario. Los servicios se editan y tienen precio sugerido |
| Tabla Cantidad / Servicio / Descripción / Valor, botón **X** | Cant / Servicio / Descripción / Valor unitario / Valor, *Quitar artículo seleccionado* |
| Total artículos, Total, Abono, Saldo (automático) | Total prendas, Total, Abono, Saldo (automático) |
| Abono mayor que el total → "El deposito ingresado no es permitido" | Rechazado con mensaje |
| Teléfono existente con otro nombre → rechaza | Pregunta si se cambia el nombre; con *No* no factura |
| Cliente nuevo → "Se ha guardado el cliente…" | Se guarda y se avisa en la barra de estado |
| GENERAR FACTURA → imprime RECIBO y COPIA | *Generar e imprimir (F9)* → RECIBO y COPIA (o 1 copia, configurable) |

**Consultar factura → Consultar (F3)**

| v1 | v2 |
|---|---|
| Código de factura + **Consultar** | Número, código de barras o teléfono (facturas abiertas) + **Consultar** / **Buscar** |
| Código, fecha de generación, fecha de cancelación, teléfono, nombre, estado | Lo mismo en el encabezado |
| Tabla de artículos con estado NE/E | Tabla con casilla *Entregar*, Estado (Sin entregar/Entregado) y fecha de entrega de cada prenda |
| Total artículos, Saldo total, Abono, **Abono disponible para cancelación**, SALDO A CANCELAR | Prendas, Total, Abonado, **Abono disponible**, Saldo, más el historial de pagos con fecha |
| Abono **+** (no puede superar el saldo) | *Abonar* (no puede superar el saldo) |
| CANCELACIÓN PARCIAL: quitar artículos con **X** → valor a cancelar, abono disponible luego, saldo a cancelar parcialmente, saldo luego | Marcar prendas → panel *Entrega parcial* con los mismos 4 valores; lo que hay que cobrar se pone solo |
| Cancelar parcialmente | *Entregar marcadas* |
| Dinero recibido → Cambio | Dinero recibido → Cambio |
| Cancelar factura | *Entregar todo y saldar* (registra el pago del saldo) |
| Imprimir (`CONSULTA - COPIA`) | *Reimprimir* (`COPIA`), *Vista previa*, *Guardar PDF* |
| Anular (borra la factura, sin confirmación) | *Anular…* con PIN y motivo; queda marcada y registra la devolución |

**Clientes y Facturas → Clientes y facturas (F4)**

| v1 | v2 |
|---|---|
| Filtrar clientes por teléfono y por nombre | Un buscador por teléfono o nombre; muestra cuántas facturas tiene y cuántas abiertas |
| Editar cliente (solo nombre) | *Editar cliente…* (nombre y teléfono, sin repetir teléfonos) |
| Botón **->**: facturas del cliente | Al seleccionar el cliente se filtran sus facturas |
| Filtrar facturas: Teléfono (exacto), Estado (-, Sin entregar, Entrega parcial, Entregado) | Teléfono exacto, Estado (todos, los 3 de la v1 y Anulada), *Ver todas* |
| Columnas: Código, Teléfono, #, Total, Abono, Abono can., Saldo, Estado, Fecha gen., Fecha can. | Factura, Teléfono, Cliente, Prendas, Total, Abonado, Abono disp., Saldo, Estado, Creada, Entregada |
| TOTALES: #, Total, Abono, Abono can., Saldo | TOTALES: facturas, prendas, total, abonado, abono disp., saldo |

**Reportes → Reportes (F5)**

| v1 | v2 |
|---|---|
| Botones Día/Semana/Mes/Año, actual y anterior | Los mismos 8 botones |
| Rango manual con dos calendarios; error si la inicial es mayor | Desde / Hasta con calendario; mismo error |
| Tipo de reporte, fecha inicial, fecha final | Tipo y fechas del periodo |
| FACTURAS GENERADAS y FACTURAS CANCELADAS | FACTURAS GENERADAS y FACTURAS CON ENTREGAS (también las parciales), doble clic para abrir |
| Facturación/ingreso: artículos ingresados, dinero facturado, abonos recibidos | Lo mismo, más el número de facturas |
| Cancelación/salida: artículos entregados, dinero ingresado | Artículos entregados, dinero recibido al entregar |
| Resumen: total dinero ingresado | Total dinero ingresado, más anuladas y devoluciones |
| ESTADO DE INVENTARIO ACTUAL: ingresados, facturado, en inventario, entregados, dinero ingresado | Lo mismo, más facturas pendientes, por cobrar y sin reclamar |
| — | *Imprimir cierre*, *Sin reclamar…*, *Consolidado de sedes…* |

**Configuración** (oculta en la v1) → pestaña con PIN: datos del recibo, impresora, logo, servicios, respaldos, actualizaciones.

**Recibo**: la v2 imprime lo mismo que la v1:

- número grande, RECIBO/COPIA, nombre, teléfono, estado y fecha de entrega;
- artículos con su estado;
- total de prendas, total, abono y saldo;
- teléfono del negocio.

Además agrega el código de barras, el logo y las condiciones.

**Resultados del cruce** (misma base, mismo día):

| Cifra | v1 | v2 |
|---|---|---|
| Reporte del día: artículos ingresados / facturado / abonos | 4 / 58.000 / 30.000 | 4 / $58.000 / $30.000 |
| Reporte del día: artículos entregados / dinero al entregar / total ingresado | 3 / 20.000 / 50.000 | 3 / $20.000 / $50.000 |
| Los otros 7 periodos y el rango manual de agosto 2024 | Iguales | Iguales |
| Filtro "Sin entregar": facturas / prendas / total / abono / abono disp. / saldo | 4 / 5 / 20.000 / 2.500 / 2.500 / 17.500 | 4 / 5 / $20.000 / $2.500 / $2.500 / $17.500 |
| Estado actual: ingresados / facturado / en inventario / entregados | 8 / 70.000 / 5 / 3 | 8 / $70.000 / 5 / 3 |
| Estado actual: dinero ingresado | 82.500 ❌ | $52.500 ✅ (ver 1.2) |
| Factura entregada 2115: abono / saldo | 30.000 / 20.000 ❌ | $50.000 / $0 ✅ (ver 1.2) |

### 1.2 Diferencias intencionales (errores de la v1 corregidos)

| En la v1 | En la v2 |
|---|---|
| *Cancelar factura* no registra el pago del saldo: una factura entregada sigue mostrando saldo, y los totales de "Entregado" y "-" suman saldo que ya se cobró | El pago queda en el libro con su fecha y el saldo pasa a 0 |
| "Dinero ingresado" del estado actual suma el total de las entregadas **más** todos los abonos: cuenta dos veces los abonos de las facturas entregadas (82.500 en vez de 52.500) | Suma de todos los pagos menos devoluciones |
| *Anular* borra la factura sin confirmación y reinicia el autoincremento: el número se reutiliza | Marca anulada con PIN y motivo; el número nunca se reutiliza |
| *Cancelar parcialmente* queda deshabilitado si el saldo después sería 0: con abono suficiente no se puede entregar solo una parte | Se puede entregar en partes aunque no haya nada que cobrar |
| Se puede abonar a una factura ya entregada (el botón **+** queda activo) | Bloqueado |
| El pago de una entrega parcial se suma al "abono" | Se registra como "pago al entregar" y el total del día es el mismo |

---

## 2. Cómo funciona el sistema (visión general)

Esta sección explica el comportamiento completo sin entrar al código: qué piezas hay, qué se guarda y dónde, y qué pasa paso a paso en cada proceso.

### 2.1 Mapa general

```mermaid
flowchart LR
    subgraph PC["PC de la sede (Windows 10/11, 64 bits)"]
        direction TB
        APP["C:\GCC\app<br/>gcc.exe (ventana)<br/>gcc-cli.exe (soporte)"]
        DB[("C:\GCC\datos\gcc.db<br/>clientes, facturas, pagos,<br/>configuración, logo")]
        FILES["C:\GCC\datos\<br/>respaldos · logs · config · impresiones"]
        PRN["Impresora térmica<br/>(cola de Windows, USB o red)"]
        APP -- "lee y escribe" --> DB
        APP -- "copias, registros" --> FILES
        APP -- "bytes ESC/POS" --> PRN
    end
    REL["latest.json + instalador<br/>(GitHub Releases, carpeta o USB)"]
    SYNC["Carpeta Syncthing<br/>(PC del dueño)"]
    REL -. "opcional: buscar actualización" .-> APP
    FILES -. "opcional: copia diaria" .-> SYNC
    SYNC -. "opcional: .gccconfig" .-> FILES
```

Hay tres ideas que explican casi todo:

1. **Programa y datos están separados.** `C:\GCC\app` se puede borrar y reinstalar cuando sea. Lo valioso es `C:\GCC\datos\gcc.db`, y nada del instalador lo toca.
2. **Todo lo que importa vive en un solo archivo**, `gcc.db`: datos, configuración del recibo, logo, servicios, PIN (cifrado) y bitácora. Respaldar o mover una sede es copiar ese archivo.
3. **Nada depende de internet.** Las únicas conexiones son opcionales: consultar si hay actualización (falla en silencio) y Syncthing, que es un programa aparte.

### 2.2 Qué se guarda y dónde

| Dato | Dónde | Cuándo se escribe | ¿Va en los respaldos? |
|---|---|---|---|
| Clientes | `gcc.db` → `clients` | Al facturar a un teléfono nuevo, al editar un cliente, al migrar | Sí |
| Facturas y su estado | `gcc.db` → `bills` | Al facturar, entregar o anular. Nunca se borran | Sí |
| Artículos de cada factura | `gcc.db` → `bill_items` | Al facturar; la fecha de entrega se pone al entregar | Sí |
| Dinero (abonos, pagos, devoluciones) | `gcc.db` → `payments` | En cada movimiento de dinero, con su fecha y hora | Sí |
| Bitácora de acciones | `gcc.db` → `audit_log` | En cada acción importante | Sí |
| Negocio, recibo, impresora, sede, URL de actualización | `gcc.db` → `settings` | Asistente, Configuración, `.gccconfig` | Sí |
| PIN de administrador | `gcc.db` → `settings.admin.pin_hash` | Asistente o "Cambiar PIN". Solo el hash PBKDF2, nunca el PIN | Sí |
| Logo | `gcc.db` → `assets` | Configuración → Cargar logo | Sí |
| Servicios y precios sugeridos | `gcc.db` → `services` | Configuración → Servicios | Sí |
| Versión del esquema | `gcc.db` → `PRAGMA user_version` | Al migrar el esquema | Sí |
| Cambios aún no consolidados | `gcc.db-wal`, `gcc.db-shm` | Mientras el programa está abierto (modo WAL). Son parte de la base: **no borrarlos con el programa abierto** | La copia de respaldo los incluye |
| Respaldos | `datos\respaldos\{diarios,mensuales,eventos,v1-original}` | Al abrir (diario y mensual), antes de migrar, restaurar o actualizar, al importar la v1 | — |
| Registro de errores | `datos\logs\gcc.log` (5 × 1 MB) | Siempre | No |
| Configuración remota | `datos\config\entrante` → `aplicada` | Llega por Syncthing o USB; se procesa al abrir | No |
| Recibos en modo "Archivo" | `datos\impresiones` | Al imprimir en ese modo | No |
| Instaladores descargados | `datos\actualizaciones` | Al actualizar | No |
| Candado de instancia única | `datos\gcc.lock` | Mientras la ventana está abierta | No |
| El programa | `C:\GCC\app` (`gcc.exe`, `gcc-cli.exe`, `_internal\`: Python, Qt, plantillas, fuentes, migraciones SQL) | Instalador | No (se reinstala) |
| Registro de Windows | Solo la entrada de desinstalación (usuario actual) y los accesos directos | Instalador | No |

En la nube no se guarda nada.

### 2.3 Flujos paso a paso

#### Arranque del programa (cada vez que se abre `gcc.exe`)

```mermaid
flowchart TD
    A[gcc.exe] --> B["Ubicar datos:<br/>--datos, GCC_DATOS o ..\datos"]
    B --> C[Crear carpetas que falten<br/>y abrir el log]
    C --> D{¿Ya hay otra<br/>ventana abierta?}
    D -- sí --> X[Avisar y salir]
    D -- no --> E["Abrir gcc.db<br/>(la crea si no existe)"]
    E --> F{¿Migraciones<br/>pendientes?}
    F -- sí --> G[Respaldo antes-vN<br/>y aplicar cada SQL<br/>en una transacción]
    F -- no --> H
    G --> H[Aplicar .gccconfig<br/>de config\entrante]
    H --> I[Respaldo diario / mensual<br/>si no existe el de hoy]
    I --> J{¿Sede configurada?}
    J -- no --> K[Asistente de<br/>primera ejecución]
    K -- cancelado --> Y[Salir sin cambios]
    K -- listo --> L
    J -- sí --> L[Ventana principal]
    L --> M[En segundo plano:<br/>¿hay actualización?]
```

Detalles:
- La base se abre con `journal_mode=WAL` (rápida y segura ante cortes de luz), `foreign_keys=ON` y `synchronous=NORMAL`.
- Si la base viene de una versión **más nueva** del programa, no se abre (para no dañarla): hay que actualizar el programa.
- Un error inesperado en cualquier botón se registra en el log y se muestra en un mensaje. La ventana no se cierra.
- Al cerrar se hace `PRAGMA optimize`, se cierra la base y se libera el candado.

#### Instalación limpia (PC sin nada)

1. **El instalador** (`gcc-setup-X.exe`, sin permisos de administrador):
   - copia el programa a `C:\GCC\app`,
   - crea `C:\GCC\datos` vacía (marcada para que ni el desinstalador la borre),
   - crea los accesos directos,
   - abre `gcc.exe`.
2. **El arranque** crea `gcc.db` con el esquema 1 y los servicios Lavado, Tintura y Arreglo. Hace el primer respaldo diario y, como la sede no está configurada, abre el asistente.
3. **El asistente, opción "Sede nueva"**, en una sola transacción:
   - guarda `business.*`, `ticket.*`, `printer.*`, `branch.*` y el hash del PIN en `settings`,
   - fija el primer número de factura en `sqlite_sequence`, si se pidió,
   - copia los clientes de otra base, si se eligió,
   - marca `setup.completed = 1`,
   - escribe `SETUP_NEW` en la bitácora.
4. Desde ese momento, cada arranque va directo a la ventana principal.

#### Migración desde la v1

1. Se elige `migration_test.db`. El programa comprueba que tenga las tablas `Clients`, `Bills` y `Articles`.
2. Se **copia** a `respaldos\v1-original\` y se trabaja sobre esa copia, abierta en solo lectura. El archivo original nunca se modifica.
3. Se verifica que la base nueva esté vacía.
4. En una sola transacción:
   1. Se insertan los clientes.
   2. Se insertan las facturas con su mismo número, convirtiendo fechas y estados.
   3. Se insertan los pagos: el abono en la fecha de creación y el saldo en la fecha de entrega si estaba entregada.
   4. Se insertan los artículos, marcando entregados los que lo estaban.
   5. El consecutivo continúa.
5. **Validación**: el número de facturas, la suma de totales, el número de artículos y el de clientes deben coincidir con la v1. Si algo no cuadra, **se deshace todo** y la base queda vacía.
6. Se guardan los datos del negocio, la sede y la impresora del asistente, y se marca la sede como configurada.
7. Se muestra el resumen y las advertencias (por ejemplo, clientes creados como `SIN NOMBRE`). También quedan en el log.

#### Restauración de un respaldo (misma PC o PC nueva)

1. Se verifica el archivo elegido:
   - que sea una base sana (`PRAGMA integrity_check`),
   - que sea de la v2,
   - que no venga de una versión más nueva.
2. La base actual (si existe) se respalda en `respaldos\eventos\…-antes-de-restaurar.db`.
3. Se cierra la conexión, se borran `-wal` y `-shm` y se reemplaza `gcc.db` por una copia del respaldo.
4. Se vuelve a abrir. Si el respaldo era de un esquema anterior, se migra solo.
5. La configuración, el logo y el PIN vuelven con la base, porque viven dentro de ella. En una PC nueva quizá haya que elegir otra vez la impresora.

#### Facturar

1. Se escribe el teléfono:
   - si el cliente existe, aparece su nombre;
   - si no, se pide el nombre.
2. Se agregan artículos: cantidad, servicio (con precio unitario sugerido), descripción (obligatoria) y **valor unitario**; el valor del artículo es cantidad × valor unitario, como en la v1. Se ven el total de prendas, el total y el saldo. Se puede poner un abono.
3. **Generar (F9)**:
   1. Se valida: teléfono, al menos un artículo, valores ≥ 0, abono ≤ total. Si el teléfono ya es de un cliente con **otro nombre**, se pregunta si se cambia el nombre (la v1 lo rechazaba); con *No* no se factura.
   2. En una transacción:
      - se crea o actualiza el cliente,
      - se crea la factura en `PENDING`,
      - se guardan los artículos,
      - se registra un `DEPOSIT` en `payments` si hubo abono,
      - se escribe `CREATE` en la bitácora.
4. **Imprimir**: se lee la configuración **en ese momento** y se imprimen RECIBO y COPIA. Si la impresora falla, la factura ya quedó guardada: se avisa y se reimprime desde *Consultar*.

#### Consultar, abonar, entregar y anular

- **Buscar**: por número (`S2-2115` o `2115`), escaneando el código de barras del recibo, o por teléfono (muestra las facturas abiertas).
- **Abonar**: inserta un `DEPOSIT` con la fecha de hoy. El saldo baja porque se recalcula: total − pagos.
- **Entregar marcadas** (v1: *Cancelar parcialmente*): al marcar prendas, el panel *Entrega parcial* calcula:
  - el valor de lo marcado;
  - el **abono disponible**: lo pagado que aún no cubre prendas entregadas;
  - **lo que hay que cobrar**: valor marcado − abono disponible. Este valor se pone solo en *Pago al entregar*;
  - el abono que queda y el saldo después.

  Al confirmar, marca la fecha de entrega en esas prendas y registra el pago como `BALANCE` (puede ser 0). La factura pasa a `PARTIAL`.
- **Cambio**: *Dinero recibido* − pago a recibir (como *Dinero recibido / Cambio* de la v1).
- **Entregar todo y saldar**: exige pagar el saldo completo. Marca todos los artículos y la factura pasa a `DELIVERED` con fecha de entrega.
- **Reimprimir** (Ctrl+P): imprime una sola copia titulada `COPIA` (v1: `CONSULTA - COPIA`). El recibo muestra estado y fecha de entrega.
- A una factura entregada o anulada ya no se le puede abonar ni entregar (botones deshabilitados).
- **Anular**: pide el PIN y el motivo.
  - La factura pasa a `VOID`; no se borra nada y el número no se reutiliza.
  - Si había pagos, se registra un `REFUND` negativo **con la fecha de hoy** y se avisa cuánto devolver al cliente.

Todas estas acciones se escriben en `audit_log`.

#### Imprimir un recibo

```mermaid
flowchart LR
    A[Factura + configuración<br/>leída en ese momento] --> B[Plantilla recibo.html<br/>Jinja2]
    B --> C[Qt dibuja imagen<br/>576 px, fuente incluida]
    C --> D{Modo}
    D -- Imagen --> E[Blanco y negro, 1 bit<br/>→ ESC/POS GS v 0 por bandas] --> F[Cola de Windows RAW]
    D -- Red --> E2[Igual que Imagen] --> G[IP:9100]
    D -- Driver --> H[QPrinter → driver]
    D -- Texto --> I[Líneas de texto<br/>ESC/POS, página 850] --> F
    D -- Archivo --> J[PNG + .escpos<br/>en datos\impresiones]
    C --> K[Vista previa / PDF]
```

La vista previa y el PDF salen de **la misma imagen** que se imprime. El logo se convierte a blanco y negro con tramado para que se vea bien en papel térmico. El código de barras es CODE128 con el número de factura.

#### Reportes

- **Del periodo elegido**:
  - *facturado*: facturas no anuladas, por fecha de creación;
  - *prendas recibidas y entregadas*: por fecha de creación y de entrega;
  - *anuladas*: por fecha de anulación;
  - ***dinero recibido***: suma de `payments` por la **fecha del pago**, separado en abonos, pagos al entregar y devoluciones.
- **Estado actual**: facturas pendientes, prendas por entregar, dinero por cobrar y facturas sin reclamar con más de N días.
- **Cierre de caja**: el mismo reporte impreso en la térmica.
- **Consolidado**: abre en solo lectura las bases de varias sedes y suma.

Como el dinero se cuenta por la fecha del pago, anular o entregar hoy una factura vieja cambia el reporte de **hoy**, nunca el de un día ya cerrado.

#### Respaldos automáticos

Al abrir el programa:
- si no existe `respaldos\diarios\gcc-AAAA-MM-DD.db`, se crea y se borran los más viejos (quedan 14);
- igual con `mensuales\gcc-AAAA-MM.db` (quedan 12);
- si "Copia diaria también en" tiene una carpeta, se copia allí como `gcc-sedeN.db`.

Los respaldos de eventos (antes de migrar, restaurar o actualizar) no se borran solos.

#### Actualización

```mermaid
sequenceDiagram
    participant App as gcc.exe 0.1.0
    participant Src as latest.json (Releases / carpeta / USB)
    participant Inst as gcc-setup-0.1.1.exe
    App->>Src: GET latest.json, máximo 3 s, sin red no pasa nada
    Src-->>App: versión 0.1.1, url, sha256
    App->>Src: descargar instalador
    App->>App: verificar SHA-256 (si no coincide, se descarta)
    App->>App: respaldo "antes-de-0.1.1"
    App->>Inst: ejecutar /VERYSILENT y cerrarse
    Inst->>Inst: reemplazar C:\GCC\app (datos intactos)
    Inst->>App: abrir gcc.exe 0.1.1
    App->>App: migrar esquema si hace falta (con respaldo)
```

#### Configuración remota y varias sedes

- **Del dueño a la sede**: un `.gccconfig` (JSON) dejado en `datos\config\entrante` se aplica al abrir el programa y se mueve a `aplicada`.
  - Si trae `branch_id`, solo lo aplica esa sede.
  - Nunca cambia el PIN ni la identidad de la sede.
- **De la sede al dueño**: la copia diaria `gcc-sedeN.db` llega por Syncthing a la PC del dueño, que la abre en Reportes → *Consolidado*.

### 2.4 Tecnologías y por qué se eligieron

| Necesidad | Elegido | Alternativas consideradas | Por qué |
|---|---|---|---|
| Lenguaje | **Python 3.12, 64 bits** | C#/.NET, Electron, Tauri | El mismo lenguaje de la v1 (se reaprovecha el conocimiento del negocio). Rápido de iterar; el rendimiento está de sobra para una caja |
| Interfaz gráfica | **PySide6 (Qt 6)** | PyQt5 (v1), Tkinter, web local | Qt es nativo y ligero en PCs lentas, y además dibuja el recibo, hace PDF y maneja impresoras: una sola librería para todo. PySide6 es LGPL (sin problema de licencia) y tiene soporte activo; Qt 5 ya no recibe parches públicos. PyQt5 sigue siendo la opción si alguna PC tiene Windows 7/8 |
| Base de datos | **SQLite** en modo WAL | PostgreSQL/MySQL, base en la nube | No hay servidor que instalar ni que se caiga. Es un solo archivo, fácil de respaldar y mover, y funciona sin internet. WAL la hace rápida y resistente a cortes de luz |
| Versiones del esquema | **`PRAGMA user_version` + archivos SQL numerados** | Alembic | Sin dependencias extra; cada cambio es un archivo, transaccional y con respaldo previo |
| Plantilla del recibo | **Jinja2 → HTML** | Recibo armado en código | El diseño del recibo se edita como HTML, y Jinja2 escapa caracteres raros en nombres y descripciones |
| Dibujar el recibo | **QTextDocument → imagen** | wkhtmltopdf + Ghostscript + gsprint (v1) | La cadena de la v1 pesaba ~125 MB, tenía software abandonado (2014–2020) y dependía de un PDF temporal. Ahora es 0 MB extra, más rápido, y la vista previa es exactamente lo impreso |
| Hablar con la impresora | **ESC/POS crudo** (codificador propio) por la cola de Windows | python-escpos, imprimir siempre por el driver | El codificador son ~100 líneas sin dependencias y se puede probar. El modo crudo es el más rápido y funciona incluso con el driver genérico de Windows. El modo driver queda como alternativa |
| Acceso a impresoras de Windows | **pywin32** | — | Es la forma estándar de enviar un trabajo RAW a una cola |
| Seguridad del PIN | **PBKDF2-SHA256** (biblioteca estándar) | Guardar el PIN tal cual | Si alguien copia la base, no puede leer el PIN |
| Entorno y dependencias | **uv** (`pyproject.toml` + `uv.lock`) | Miniconda (v1), pip + venv | Descarga el Python exacto y fija cada versión. Instala en segundos e igual en Linux y Windows |
| Empaquetar | **PyInstaller, modo carpeta** | Modo un solo archivo, Nuitka | El modo un solo archivo se descomprime en cada arranque (lento) y los antivirus lo marcan más. Nuitka es una mejora posible a futuro |
| Instalador | **Inno Setup 6** | MSI/WiX, NSIS, MSIX | Gratis y simple. Instala en silencio, no exige administrador (las actualizaciones no muestran UAC), puede encadenar el driver y nunca toca los datos. MSIX exige un certificado de pago y no instala drivers |
| Actualizar | **latest.json + SHA-256 + instalador silencioso** | Servicio de actualizaciones | Funciona con GitHub Releases, una carpeta o una USB, sin servidor propio. El SHA-256 evita instalar un archivo dañado |
| Varias sedes | **Base local + Syncthing** | Base central en la nube | Sin costo ni dependencia de internet; cada sede sigue facturando aunque se caiga la red |
| Pruebas y calidad | **pytest, pytest-qt, ruff** | — | Estándar en Python. pytest-qt prueba la ventana sin pantalla; ruff revisa estilo y errores comunes (como abrir archivos sin UTF-8) |
| Desarrollo | **WSL 2 (Linux) + copia en Windows** | Desarrollar solo en Windows, Docker | La lógica se prueba en Linux en segundos; lo que depende de Windows (impresora, exe, instalador) se prueba en Windows real |
| Compilación automática | **GitHub Actions** | Compilar a mano | Cada push compila en una máquina Windows limpia y deja el instalador listo |
| Fuente del recibo | **DejaVu Sans incluida** | Fuentes del sistema | El recibo sale idéntico en cualquier PC |

---

## 3. Cómo está construido el código

Las tecnologías y el porqué de cada una están en [2.4](#24-tecnologías-y-por-qué-se-eligieron).

### Capas

El código está separado para que casi todo se pueda probar en Linux sin pantalla ni impresora:

```
src/gcc/
├─ core/        Reglas puras: fechas y rangos, dinero, validaciones, código de barras CODE128.
│               No importa Qt, Windows ni SQLite.
├─ db/          SQLite: conexión, migraciones (sql/NNNN_*.sql), respaldos, configuración,
│               importador de la v1.
├─ services/    Casos de uso: facturar, abonar, entregar, anular, reportes, sede nueva/migrar/
│               restaurar, actualizador, PIN.
├─ printing/    receipt.py y escpos.py son puros. render.py y printer.py usan Qt para dibujar
│               e imprimir. templates/ tiene recibo.html y cierre.html; fonts/ trae DejaVu Sans
│               incluida.
├─ platform/    windows.py (cola de impresión RAW) y linux.py (desarrollo).
├─ ui/          Ventana principal (5 pestañas), asistente de primera ejecución y utilidades.
├─ context.py   Arranque compartido: abre la base, migra, aplica la configuración remota y respalda.
├─ app.py       Entrada de gcc.exe.
├─ cli.py       Entrada de gcc-cli.exe.
└─ paths.py     Dónde están los datos.
```

**Regla de arquitectura**, verificada por una prueba (`tests/test_updater_arch_cli.py`): `core`, `db` y `services` nunca importan Qt, `win32` ni la UI. Por eso el 90 % de la lógica se prueba en Linux en segundos, y cambiar la interfaz (por ejemplo, volver a PyQt5) no toca la lógica.

### Dónde vive cada cosa en una PC instalada

| Ruta | Contenido | ¿La toca una actualización? |
|---|---|---|
| `C:\GCC\app\gcc.exe` | El programa | Se reemplaza completo |
| `C:\GCC\app\gcc-cli.exe` | Herramienta de soporte (consola) | Se reemplaza |
| `C:\GCC\datos\gcc.db` | **La base de datos**: clientes, facturas, pagos, configuración y logo | **Nunca** |
| `C:\GCC\datos\respaldos\diarios`, `mensuales` | Respaldos automáticos | Nunca |
| `C:\GCC\datos\respaldos\eventos` | Respaldo antes de migrar el esquema, restaurar o actualizar | Nunca |
| `C:\GCC\datos\respaldos\v1-original` | Copia intacta de la base de la v1 importada | Nunca |
| `C:\GCC\datos\logs\gcc.log` | Registro de errores (rota en 5 × 1 MB) | Nunca |
| `C:\GCC\datos\config\entrante` / `aplicada` | Configuración remota (`.gccconfig`) | Nunca |
| `C:\GCC\datos\impresiones` | Salida del modo de impresión "Archivo" | Nunca |
| `C:\GCC\datos\actualizaciones` | Instaladores descargados | Nunca |

Regla: la carpeta de datos es siempre `..\datos` relativa al ejecutable. Si se instala en `D:\GCC\app`, los datos quedan en `D:\GCC\datos`. La variable de entorno `GCC_DATOS` o la opción `--datos` la cambian.

---

## 4. Modelo de datos y reglas de negocio

### Tablas (`src/gcc/db/sql/0001_esquema.sql`)

| Tabla | Para qué |
|---|---|
| `clients` | `id`, `phone` (texto, único), `name`, `created_at` |
| `bills` | `id` (es el consecutivo), `client_id`, `total`, `status` (`PENDING` sin entregar, `PARTIAL` entrega parcial, `DELIVERED` entregada, `VOID` anulada), `created_at`, `delivered_at`, `voided_at`, `void_reason` |
| `bill_items` | Artículos: `qty`, `service`, `description`, `value`, `delivered_at` |
| `payments` | **Libro de pagos**: `amount`, `kind` (`DEPOSIT` abono, `BALANCE` pago al entregar, `REFUND` devolución, en negativo), `created_at` |
| `audit_log` | Bitácora: crear, abonar, entregar, anular, editar cliente, configurar, importar |
| `settings` | Configuración (negocio, recibo, impresora, sede, PIN, respaldos, URL de actualización) |
| `assets` | Logo del recibo (imagen dentro de la base) |
| `services` | Servicios con precio sugerido (Lavado, Tintura, Arreglo y los que se agreguen) |

Formatos:
- **Fechas**: `AAAA-MM-DD HH:MM:SS`, hora local. Se pueden ordenar y comparar como texto.
- **Dinero**: pesos enteros.
- **Versión del esquema**: `PRAGMA user_version`.
- **Modo de la base**: `journal_mode=WAL`, `foreign_keys=ON`.

### Reglas

- **Saldo** = total − suma de abonos y pagos al entregar. Nunca se guarda: se calcula.
- **Abono**: mayor que 0 y no mayor que el saldo. No se permite en facturas entregadas ni anuladas.
- **Entrega parcial**: se marcan artículos y se registra lo que se cobró (puede ser 0). Para entregar lo último, la factura tiene que quedar saldada.
- **Anulación**: pide PIN y motivo; nada se borra.
  - Si la factura tenía pagos, se registra una devolución **con la fecha de hoy**. Por eso el cierre de días anteriores no cambia.
- **Reportes**:
  - "Dinero recibido" sale del libro de pagos, según la fecha de cada pago.
  - "Facturado" sale de las facturas no anuladas, según su fecha de creación.
  - Rangos disponibles: hoy, ayer, semana, semana pasada, mes, mes pasado, año, año pasado y personalizado.
- **Numeración**: consecutiva por sede, con prefijo opcional (por ejemplo `S2-2115`).
  - Se puede fijar el número inicial al crear la sede.
  - Al migrar, la numeración continúa donde quedó la v1.
- **Configuración**: se lee en cada impresión. Si cambia el teléfono del negocio, el siguiente recibo ya sale bien.

---

## 5. Impresión

```
datos de la factura ──► plantilla recibo.html (Jinja2) ──► Qt dibuja una imagen de 576 px
                                                            (72 mm a 203 ppp, igual que la v1)
                                                                   │
          ┌──────────────────┬──────────────────┬──────────────────┼──────────────────┐
     vista previa       ESC/POS raster       driver de Windows   PDF (Guardar PDF)  archivo PNG
   (lo que se ve es      (por bandas,          (QPrinter)
    lo que sale)         impresora USB/red)
```

Modos (Configuración → *Modo de impresión*):

| Modo | Cuándo usarlo |
|---|---|
| **Imagen ESC/POS** (recomendado) | Impresora térmica instalada en Windows, con el driver del fabricante (POS-80C) o con el driver integrado "Generic / Text Only". La imagen se envía cruda a la cola |
| **Texto ESC/POS** | Impresoras viejas o lentas: texto plano, con acentos en la página de códigos 850 y código de barras nativo |
| **Driver de Windows** | Cualquier impresora que no hable ESC/POS. Pasa por el driver |
| **Red** | Impresora con IP (puerto 9100) |
| **Archivo** | Sin impresora: guarda `.png` y `.escpos` en `datos\impresiones`. Sirve para pruebas |

Qué lleva cada recibo:
- Logo (opcional), nombre, subtítulo, dirección, teléfono y NIT.
- Número de factura, cliente y artículos.
- Total, abonado y saldo.
- **Código de barras CODE128** con el número: un lector USB lo "teclea" en *Consultar* y abre la factura.
- Condiciones y pie de página.

Se imprimen "RECIBO" y "COPIA" (configurable: 1 o 2 copias). Papel de 58 mm: elegir "58 mm (384 puntos)".

### Revisar e instalar la impresora con un clic

Un solo botón revisa el equipo y guía hasta imprimir un recibo de prueba. Está en tres lugares:

- al terminar el instalador: casilla **"Revisar e instalar la impresora térmica"** (marcada en instalaciones nuevas);
- en el asistente de primera ejecución, página *Impresora*;
- en Configuración → **Revisar impresora (automático)…**.

Qué mira, sin pedir permisos:

- las colas de impresión de Windows (nombre, driver, puerto, si están "sin conexión");
- los dispositivos USB de impresión **aunque no tengan driver** (interfaz *USB Printing Support* en el registro: puerto `USB00x`, nombre que reporta la impresora y si está conectada ahora mismo);
- los drivers instalados.

Qué decide (`src/gcc/core/printer_plan.py`, cubierto por pruebas):

| Situación | Qué hace |
|---|---|
| Hay una térmica instalada y conectada | La configura en modo imagen ESC/POS e imprime la prueba. Si Windows la dejó "sin conexión" al desconectarla, le quita esa marca |
| Hay una impresora USB conectada **sin instalar** | Crea la cola en ese puerto. Usa el driver del fabricante si ya está en Windows y su nombre coincide (p. ej. `POS-80C`); si no, **"Generic / Text Only"**, que viene con Windows y basta porque el recibo va en crudo ESC/POS. Pide permiso de administrador (UAC) **solo en este paso** |
| La térmica está instalada pero no conectada | Pide conectar el cable y encenderla, y "Revisar de nuevo". Si Windows creó una copia en otro puerto (`POS-80C (copy 1)`), prefiere la que está conectada |
| No hay nada | Instrucciones, o **Seguir sin impresora** (modo archivo) |

Impresoras de oficina (Canon, HP, Epson L…) y colas virtuales (PDF, XPS, OneNote, Fax) se ignoran. Después de la prueba pregunta cómo salió:

- **"Sí, salió bien"**: queda configurada.
- **"Salió cortado"**: cambia a papel de 58 mm y reimprime.
- **"Salió raro o lento"**: prueba el modo texto.
- **"No salió nada"**: indica revisar papel, tapa y encendido.

Sin ventana: `gcc-cli impresora revisar` (solo mira), `gcc-cli impresora configurar --instalar --elevar` (todo el flujo) y `gcc-cli impresora instalar --puerto USB001` (como administrador).

La fuente DejaVu Sans va incluida, así que el recibo sale igual en Linux y en Windows. Su licencia está en `printing/fonts/LICENSE-DejaVu.txt`.

---

## 6. Instalar en una PC que no tiene nada

### Requisitos

- Windows 10 u 11 de **64 bits**. Con Windows 7/8 no funciona; ver [Próximos pasos](#14-próximos-pasos).
- ~150 MB libres.
- No hace falta Python, internet ni permisos de administrador para el programa. El driver de la impresora sí puede pedirlos.

### Paso a paso: sede nueva desde cero

1. **Conseguir el instalador** `gcc-setup-X.Y.Z.exe`, por una de estas vías:
   - En GitHub → Actions → la última ejecución de `ci` → artefacto **instalador**. En una versión etiquetada `vX.Y.Z` también aparece en *Releases*.
   - Compilarlo uno mismo (ver [sección 12](#12-desarrollo-entorno-y-ciclo-de-trabajo)).
   - Copiarlo en una USB.
2. **Conectar la impresora térmica por USB y encenderla.** No hace falta instalar su driver: el paso 3 lo revisa y lo instala (ver [sección 5](#revisar-e-instalar-la-impresora-con-un-clic)). Instalación manual, solo si el asistente no la encuentra:
   - Opción A: el driver del fabricante (`POS Printer Driver Setup V7.17_02.exe`, en `SmartPos Drivers\`). Es un instalador Inno; en silencio: `"POS Printer Driver Setup V7.17_02.exe" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART`.
   - Opción B, sin driver del fabricante: con la impresora USB conectada, en PowerShell **como administrador**:
     ```powershell
     Get-PrinterPort | Where-Object Name -like 'USB*'
     ```
     ```powershell
     Add-Printer -Name "POS-RAW" -DriverName "Generic / Text Only" -PortName "USB001"
     ```
     (usar el puerto USB que corresponda a la impresora).
3. **Ejecutar el instalador**: siguiente → instalar. Queda en `C:\GCC\app`, con acceso directo en el escritorio. Al final, con la casilla **"Revisar e instalar la impresora térmica"** marcada, se abre el asistente de impresora: un clic la detecta, la instala si falta (Windows pide permiso una vez), la configura e imprime una prueba. Después se abre el programa.
4. **Asistente de primera ejecución** → elegir **"Sede nueva"**:
   - *Archivo* (opcional): base de otra sede para **copiar solo sus clientes**. Marcar la casilla.
   - *Primera factura número*: por ejemplo `1`, o el que se quiera.
   - *Datos del negocio*: nombre (obligatorio), subtítulo, dirección, teléfono, NIT, pie y condiciones.
   - *Sede y seguridad*: número de sede, nombre, prefijo (`S3`) y **PIN de administrador** (mínimo 4 dígitos; protege anular, configurar y restaurar).
   - *Impresora*: si ya se revisó en el paso 3, viene llena. Si no, **Revisar e instalar la impresora automáticamente…**; o a mano: modo "Imagen ESC/POS", la impresora (`POS-80C` o `POS-RAW`), papel de 80 mm, copias y **Imprimir prueba**.
5. Listo: se abre la ventana en la pestaña *Facturar*.

Atajos de teclado:

| Tecla | Acción |
|---|---|
| F2 | Facturar |
| F3 | Consultar (escanear código) |
| F4 | Clientes y facturas |
| F5 | Reportes |
| F9 | Generar e imprimir |
| Ctrl+P | Reimprimir |

Para configurar varias PCs iguales: en la primera, Configuración → **Exportar configuración** (`sede.gccconfig`). En las demás, impórtela en el asistente o en Configuración.

### Instalación silenciosa (soporte remoto, scripts)

```powershell
gcc-setup-0.3.0.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
```

Opciones:
- `/DIR="D:\GCC\app"`: cambia la carpeta (los datos quedan en `D:\GCC\datos`).
- `/NOLAUNCH`: no abre el programa al terminar.

Configurar la sede sin ventana:

```powershell
C:\GCC\app\gcc-cli.exe nueva-sede --negocio "GAMUZAS, CUERO & COLOR" --sede 3 --nombre-sede "Sede 3" --prefijo S3 --consecutivo 1 --pin 1234 --telefono 3203198958 --impresora POS-80C --modo-impresora image
```

---

## 7. Migrar una sede que usa la v1

La base de la v1 está en la carpeta del programa viejo: **`...\static_dependencies\migration_test.db`**, al lado de la carpeta `system_logic`.

1. **Cerrar la v1** en esa PC. No hace falta desinstalarla: queda como plan B.
2. **Copiar** `migration_test.db` a una USB o al escritorio (por seguridad, trabajar con una copia).
3. **Instalar la v2** (sección 6, pasos 1–3).
4. En el asistente elegir **"Migrar desde el sistema anterior"** y escoger el archivo. Debe mostrar *Tipo de archivo: v1*.
5. Completar los datos del negocio, la sede y el PIN, y la impresora. Así se reemplazan los textos fijos de la v1, como `GAMUZAS, CUERO & COLOR 2` y el teléfono `3203198958`.
6. Al terminar aparece un **resumen**: clientes, facturas por estado, artículos, total facturado, total pagado, saldo por cobrar y siguiente número. **Compararlo con la v1** (pestaña de reportes, estado actual).
7. Durante 1–2 semanas, revisar el cierre de caja diario. Si algo falla, la v1 sigue instalada con su base intacta.

Lo mismo sin ventana:

```powershell
C:\GCC\app\gcc-cli.exe importar-v1 D:\migration_test.db --negocio "GAMUZAS, CUERO & COLOR" --sede 2 --nombre-sede "Sede 2" --prefijo S2 --pin 1234 --telefono 3203198958 --impresora POS-80C
```

### Qué hace exactamente el importador (`src/gcc/db/legacy.py`)

| v1 | v2 |
|---|---|
| `Clients(phone INTEGER, name)` | `clients(phone TEXT, name)`; nombre vacío → `SIN NOMBRE` |
| Factura con un teléfono que no existe en `Clients` | Se crea el cliente `SIN NOMBRE` (se avisa) |
| `generation_date` / `cancelation_date` en `dd/mm/aaaa HH:MM` | ISO `AAAA-MM-DD HH:MM:00`. Si una fecha es ilegible, se usa la de migración (se avisa) |
| `state`: `Sin entregar` / `Entrega parcial` / `Entregado` | `PENDING` / `PARTIAL` / `DELIVERED` |
| `deposit` | Un pago `DEPOSIT` en la fecha de creación |
| Factura `Entregado` | Además, un pago `BALANCE` por (total − abono) en la fecha de entrega |
| `Articles.state = 'E'` | El artículo queda entregado |
| Último número (`sqlite_sequence`) | La numeración continúa (p. ej. 2114 → 2115) |

Garantías:
- Se trabaja sobre una **copia archivada** en `respaldos\v1-original`; el archivo original no se modifica.
- Solo se importa sobre una base vacía.
- Todo ocurre en **una transacción**: si no coinciden el número de facturas, la suma de totales, el número de artículos o el de clientes, **no se guarda nada**.

Aproximación conocida: la v1 no guardaba la historia de abonos (solo el acumulado). Por eso el abono total se registra en la fecha de creación. **Los totales son exactos**, pero el "dinero recibido por día" de fechas *anteriores* a la migración es aproximado. Desde la migración en adelante es exacto.

---

## 8. Respaldos, restauración y cambio de PC

### Automáticos

Al abrir el programa, una vez al día se crea un respaldo diario (se conservan 14) y uno mensual (se conservan 12) en `datos\respaldos`. Además se crea uno antes de:
- cada migración de esquema,
- cada restauración,
- cada actualización.

Todos se hacen con la API de respaldo de SQLite, así que son consistentes aunque la base esté abierta.

Opcional: Configuración → "Copia diaria también en" (una carpeta de Syncthing o una USB). Ahí se copia `gcc-sedeN.db` cada día.

### Manual

- Configuración → **Respaldar ahora en…** (por ejemplo, una USB).
- O: `gcc-cli respaldar --destino E:\`

### Restaurar un respaldo

Por ejemplo, si se dañó la base o se borró algo.

1. Configuración → desbloquear con PIN → **Restaurar respaldo…** → elegir el `.db`.
2. Se verifica: que sea un archivo válido (`integrity_check`), que sea de la v2 y que no venga de una versión más nueva.
3. La base actual se guarda primero en `respaldos\eventos\…-antes-de-restaurar.db`.

Sin ventana: `gcc-cli restaurar D:\gcc-2026-12-14.db` (con el programa cerrado).

### Cambiar de PC o reinstalar Windows

1. En la PC vieja: Configuración → *Respaldar ahora en…* una USB. O copiar `C:\GCC\datos\gcc.db` con el programa cerrado.
2. En la PC nueva: instalar (sección 6) y en el asistente elegir **"Restaurar un respaldo"** con ese archivo. Vuelve todo: facturas, clientes, configuración, logo y PIN.
3. Volver a elegir la impresora si cambió su nombre.

---

## 9. Actualizaciones

### Cómo funciona

1. La app consulta un `latest.json` con versión, URL del instalador y SHA-256:
   - en segundo plano al abrir,
   - o manualmente con Configuración → *Buscar actualización*.
2. Si hay una versión nueva:
   1. Descarga el instalador y **verifica el SHA-256**; si no coincide, no instala.
   2. **Respalda la base.**
   3. Lanza el instalador en silencio (`/VERYSILENT`) y se cierra.
   4. El instalador reemplaza `C:\GCC\app` (borra restos de `_internal`), **no toca `C:\GCC\datos`** y vuelve a abrir el programa.
3. Sin conexión no pasa nada: la consulta falla en silencio en ~3 segundos.
4. Al abrir la nueva versión, si el esquema de la base cambió, se migra automáticamente (con respaldo previo).
5. Sin URL, o sin internet en la sede: Configuración → **Instalar actualización desde archivo…** (por ejemplo, desde una USB).

### Publicar una versión

1. Subir `__version__` en `src/gcc/__init__.py` (p. ej. `0.3.0`) y hacer commit.
2. Crear y subir la etiqueta: `git tag v0.3.0 && git push --tags`. El CI compila y publica `gcc-setup-0.3.0.exe` + `latest.json` en *Releases*.
3. Alternativa local: `scripts/win.sh build` → `build\instalador\` contiene ambos archivos.

### Canal de actualizaciones (repo público)

El repo es **público**, así que cualquier PC puede descargar los archivos de *Releases* sin cuenta de GitHub. Por eso la URL viene configurada de fábrica:

```
https://github.com/Bridamo98/invoicing-v2/releases/latest/download/latest.json
```

- GitHub redirige `releases/latest/download/…` a la última versión publicada. Es gratis y no necesita servidor propio.
- El `latest.json` que publica el CI trae la URL **fija de su etiqueta** (`…/releases/download/v0.3.0/gcc-setup-0.3.0.exe`). Así el instalador y su SHA-256 siempre corresponden, aunque salga otra versión entre la consulta y la descarga.
- El CI se niega a publicar si la etiqueta no coincide con `__version__`.
- Sin internet no pasa nada: la consulta falla en silencio y se puede usar la USB.

Otros canales, también gratuitos (se cambian en Configuración → *URL de actualizaciones*, o por `.gccconfig`):

| Canal | URL | Cuándo |
|---|---|---|
| GitHub Releases (por defecto) | la de arriba | Sedes con internet |
| Carpeta compartida por Syncthing | `file:///C:/Sync/gcc-actualizaciones/latest.json` | Probar una versión en una sola sede antes de publicarla |
| USB | — | Configuración → *Instalar actualización desde archivo…* |
| Ninguno | dejar el campo vacío | Desactivar la consulta automática |

Las instalaciones hechas con la 0.1.x no tenían URL: al actualizar a la 0.2.0 toman la de fábrica, salvo que alguien hubiera guardado otra en Configuración.

---

## 10. Varias sedes

Diseño **local primero**: cada sede trabaja sola, aunque se caiga internet. No hay base central en la nube (descartada: cuesta, depende de internet y tiene intermitencia).

- **Identidad de la sede**: número, nombre y prefijo de factura (`S1-…`, `S2-…`), guardados en su propia `gcc.db`.
- **Ver todas las sedes juntas**:
  1. Cada sede copia su respaldo diario a una carpeta sincronizada con **Syncthing** (gratis, P2P, sin servidor): Configuración → "Copia diaria también en".
  2. En la PC del dueño llegan `gcc-sede1.db`, `gcc-sede2.db`, etc.
  3. Reportes → **Consolidado de sedes…** → elegir esos archivos. Muestra facturado y recibido por sede y el total, en solo lectura.
  - Sin ventana: `gcc-cli consolidado sede1.db sede2.db --rango mes`
- **Configuración remota**: un `.gccconfig` dejado en `datos\config\entrante` de una sede (por Syncthing o USB) se aplica al abrir el programa y se mueve a `config\aplicada`.
  - Si el archivo trae `"branch_id": 2`, solo se aplica en la sede 2.
  - Nunca cambia el PIN ni la identidad de la sede.
- **Soporte remoto**: RustDesk (gratuito) para entrar a la PC de la sede.

Ejemplo de `.gccconfig` para cambiar el teléfono en el recibo de la sede 2:

```json
{"format": "gcc-config", "version": 1, "branch_id": 2,
 "settings": {"business.phone": "3001234567", "ticket.footer": "Nuevo horario: 8am-6pm"}}
```

---

## 11. Cómo se probó

### Pruebas automáticas (87, en Linux y en Windows)

| Archivo | Qué cubre |
|---|---|
| `test_core.py` | Rangos de fecha en todos los días de 2024–2025, incluidos diciembre→enero (el error de la v1), años bisiestos y semanas. Formato de dinero, CODE128, validaciones |
| `test_db.py` | Migraciones: base nueva, idempotencia, respaldo antes de migrar, rollback si una migración falla, rechazo de bases de versiones más nuevas, claves foráneas. Exportar/importar configuración, configuración remota por sede, retención de respaldos, archivos corruptos |
| `test_billing.py` | Facturar, abonar, entrega parcial y total, saldo, anular con devolución **sin alterar días anteriores**, bitácora, reportes y estado actual, consecutivo inicial, editar cliente, PIN |
| `test_setup_legacy.py` | Importar una base v1 con los 3 estados y un cliente faltante: pagos con sus fechas, artículos entregados, numeración que continúa, original archivado. Rechazos (base no vacía, archivo equivocado), **rollback total** ante un error, sede nueva con clientes copiados, restauración |
| `test_printing.py` | Codificación ESC/POS (bits, bandas, página de códigos 850, código de barras), recibo de texto ≤ 48 columnas, imagen de 576 px con texto real, cambio de ancho leído en caliente, logo, modo archivo, PDF, modos texto e imagen enviados a la cola |
| `test_updater_arch_cli.py` | Actualizador contra un servidor HTTP local: versión nueva, descarga, **SHA-256 incorrecto rechazado**, sin conexión en silencio, manifiesto. Regla de capas. CLI `autoprueba`, `importar-v1` e `info` |
| `test_v1_parity.py` | **El mismo recorrido que se ejecutó sobre la v1 real**, con sus mismos números. Cubre: cantidad × valor unitario; abono y abono excesivo; entrega parcial (cobra 15.000 y deja saldo 20.000, igual que la v1); cambio; entrega total; reimpresión `COPIA`; cliente existente y teléfono con otro nombre; abono mayor que el total; anulación; editar cliente; filtros de facturas con totales; los 8 periodos de reporte y el estado actual; descripción obligatoria; recibo con estado y fecha de entrega |
| `test_printer_assistant.py` | Decisiones del asistente de impresora con escaneos simulados (incluido el de la PC de desarrollo): lista, instalar con driver del fabricante o genérico, desconectada, copia de Windows, impresoras de oficina ignoradas, nombres que no chocan. Instalación con UAC, CLI `impresora` y la ventana de un clic (instalar → configurar → prueba; imagen → texto; modo archivo) |
| `test_ui.py` | Asistente (sede nueva y migración), flujo completo en la ventana (facturar → buscar → entregar parcial → entregar todo → reporte → clientes), errores mostrados en vez de cerrar la app, PIN, arranque y cierre de `gcc.exe` |

### Pruebas manuales hechas el 14/12/2026 en la PC de desarrollo (Windows 10 Home)

1. **Compilación**: carpeta de 103 MB (181 archivos) e instalador de **28,6 MB**.
2. **Autoprueba del `.exe` compilado** (`gcc-cli autoprueba`):
   - Sede nueva, factura, abono, entregas, anulación y reportes.
   - Recibo en PNG, PDF y ESC/POS.
   - Respaldo y restauración.
3. **Instalación silenciosa** en `C:\dev\gcc-prueba\app` → `datos` creada al lado.
4. **Migración de una copia de la base real de la v1** con el ejecutable instalado: 729 clientes, 3 facturas, 4 artículos, total $12.000, siguiente factura 2115, sin advertencias.
5. **Arranque de la ventana**: ~2 s, cierre limpio, log y respaldos diario y mensual creados.
6. **Actualización automática 0.1.0 → 0.1.1** desde un servidor local:
   - descarga y verificación,
   - respaldo previo,
   - instalación silenciosa,
   - versión 0.1.1 activa con los **mismos datos** (729 clientes, 3 facturas).
   - Sin servidor, la consulta siguiente respondió en silencio.
7. **CI en GitHub**: Ubuntu (lint + pruebas) en 48 s y Windows (pruebas + exe + autoprueba + instalador) en 2 min 26 s, ambos en verde.
8. **Comparación con la v1 real** (ver [1.1](#11-equivalencia-con-la-v1-pantalla-por-pantalla)):
   - el recorrido completo se ejecutó en la v1 y en la v2;
   - la base resultante de la v1 se importó en la v2;
   - todas las cifras coinciden, salvo los dos errores de la v1 documentados en 1.2.
9. **Versión 0.2.0** (las pantallas completas como en la v1):
   - 62 pruebas en Linux y en Windows;
   - ejecutable y autoprueba del ejecutable;
   - instalador `gcc-setup-0.2.0.exe`.

   La actualización silenciosa sobre la instalación de prueba 0.1.1 conservó los datos: 729 clientes, 3 facturas, siguiente 2115. La ventana abrió en ~1 s.

10. **Versión 0.3.0** (asistente de impresora):
    - 87 pruebas en Linux; en Windows 86 + 1 omitida (la que simula Linux);
    - `gcc-cli impresora revisar` sobre las impresoras reales de la PC de desarrollo: detectó la `POS-80C` instalada pero desconectada (puerto `USB005` sin equipo), ignoró la Canon y las colas virtuales;
    - instalador `gcc-setup-0.3.0.exe` y autoprueba del ejecutable.
11. **Instalación en un Windows limpio** (CI, job `instalacion`, Windows Server 2025 recién creado), todo en verde:
    - 0.2.0 descargada de Releases, sede migrada de una v1 (2 clientes, 3 facturas, siguiente 103);
    - actualización silenciosa a 0.3.0 con los **mismos datos**;
    - revisión de impresora: "No hay impresora de recibos";
    - driver **Generic / Text Only** y cola `POS-80 GCC` instalados; recibo de prueba de 54.540 bytes ESC/POS (`ESC @` + imagen) y luego en modo texto;
    - ventana principal y asistente abiertos y cerrados sin error; desinstalación sin tocar `C:\GCC\datos`.

### Prueba de instalación en un Windows limpio

`packaging/windows/prueba-instalacion.ps1` hace, en una máquina sin nada:

1. instala la **versión publicada anterior** (descargada de Releases) y crea una sede migrada de una base v1 de 3 facturas;
2. **actualiza en silencio** a la versión nueva y comprueba que negocio, sede, clientes, facturas y consecutivo no cambiaron;
3. revisa la impresora (no hay), **instala el driver "Generic / Text Only" y una cola** en un puerto de archivo, la configura con `impresora configurar` y comprueba que llegó el recibo ESC/POS (`ESC @` + imagen `GS v 0`); luego repite en modo texto;
4. abre la ventana principal y el asistente de impresora unos segundos;
5. desinstala y comprueba que `C:\GCC\datos` sigue ahí.

Dónde corre:

| Dónde | Cómo | Para qué |
|---|---|---|
| **GitHub Actions** (job `instalacion`) | En cada push, en una VM Windows nueva, con el instalador recién compilado | La prueba rápida y oficial (~3 min, gratis por ser repo público) |
| **Windows en Docker** | `deploy/windows-docker/levantar.sh subir` (ver [sección 13](#windows-en-docker-para-probar-la-instalación)) | Un Windows 10 con escritorio, para ver y usar el programa instalado |
| VM o PC real | Copiar el instalador y el script, PowerShell como administrador | Sedes, pruebas con la impresora física |

### Lo que todavía **no** se ha probado

- Impresión física en la térmica: la POS-80C de la PC de desarrollo estaba desconectada. Es lo primero al conectarla: Configuración → *Revisar impresora (automático)…*.
- Las PCs reales de las sedes: versión de Windows, RAM, resolución de 1366×768.
- El nombre del driver genérico en un Windows en español (en inglés es "Generic / Text Only"; el script trae un respaldo con `ntprint.inf`).
- Migrar las bases completas de todas las sedes (solo se probó la copia de desarrollo de 3 facturas).

---

## 12. Desarrollo: entorno y ciclo de trabajo

Se programa en Linux (WSL 2) y se compila, prueba y ejecuta en Windows.

### Preparar una PC de desarrollo desde cero

En Windows (PowerShell, una vez):

```powershell
wsl --install -d Ubuntu
```
```powershell
wsl --set-version Ubuntu 2
```
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```
```powershell
winget install --id JRSoftware.InnoSetup -e --scope user
```

En Ubuntu (WSL):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
sudo apt install -y git rsync libegl1 libxkbcommon0 libfontconfig1 libdbus-1-3
git clone https://github.com/Bridamo98/invoicing-v2.git ~/projects/gcc
cd ~/projects/gcc && uv sync
```

> WSL 1 no sirve: `uv` falla con "Cannot allocate memory" al copiar archivos. Por eso Ubuntu se pasó a WSL 2.

### Ciclo diario

```bash
scripts/check.sh            # ruff + 87 pruebas en Linux (Qt sin pantalla), ~5 s
uv run gcc-cli autoprueba   # flujo completo; deja recibo.png / .pdf / .escpos para revisar
scripts/win.sh test         # copia a C:\dev\gcc-win y corre las pruebas con Python de Windows
scripts/win.sh run          # abre la app en Windows
scripts/win.sh cli info     # cualquier comando de gcc-cli en Windows
scripts/win.sh build        # exe + autoprueba del exe + instalador + latest.json
```

`win.sh` copia el proyecto a `C:\dev\gcc-win` con rsync. Nunca se compila desde `\\wsl.localhost`: es lento y PyInstaller falla.

### Reglas del código

- `core`, `db` y `services` sin Qt ni win32. Lo verifica una prueba.
- Siempre `encoding="utf-8"` al abrir archivos (ruff `PLW1514`); Windows usa cp1252 por defecto.
- `.gitattributes` fuerza LF, salvo `.ps1`, `.bat` e `.iss`, que van en CRLF.
- **Cambios de esquema**: crear `src/gcc/db/sql/0002_descripcion.sql`. **Nunca editar uno ya publicado.** La app lo aplica sola, con respaldo previo, al abrir.
- Los errores de negocio se lanzan como `BillingError` con un mensaje para el usuario; la UI los muestra sin cerrarse (`@guarded`).
- Los scripts `.ps1` van en ASCII o en UTF-8 **con BOM**: PowerShell 5.1 lee mal UTF-8 sin BOM.

### Archivos de empaquetado

| Archivo | Qué hace |
|---|---|
| `packaging/windows/gcc.spec` | PyInstaller: dos exe (`gcc`, `gcc-cli`) en una carpeta. Excluye módulos de Qt que no se usan. Sin UPX |
| `packaging/windows/gcc.iss` | Inno Setup: 64 bits, `PrivilegesRequired=lowest` (sin UAC, para que las actualizaciones sean silenciosas), `C:\GCC\app`, `datos` con `uninsneveruninstall`, `/NOLAUNCH` |
| `packaging/windows/build.ps1` | sync → pruebas → PyInstaller → autoprueba del exe → ISCC → `latest.json` |
| `.github/workflows/ci.yml` | Ubuntu (ruff + pytest), Windows (build completo) e `instalacion` (prueba en un Windows limpio). Con una etiqueta `v*` publica en Releases |
| `packaging/windows/prueba-instalacion.ps1` | Prueba de instalación completa en un Windows limpio (ver [sección 11](#prueba-de-instalación-en-un-windows-limpio)) |
| `packaging/windows/v1_mini.py` | Base v1 ficticia de 3 facturas para esa prueba |
| `deploy/windows-docker/` | `levantar.sh` y la carpeta OEM que instala y prueba GCC dentro del Windows de Docker |

---

## 13. Contenerización: qué se analizó y qué se decidió

| Idea | Decisión | Motivo |
|---|---|---|
| App en Docker (Linux + WSLg en la sede) | ❌ | Exige virtualización, WSL 2 y mucha más RAM; la impresora USB habría que pasarla con `usbipd`; arranca lento. Lo contrario de "PC mala y rápida" |
| Contenedores de Windows | ❌ | No tienen interfaz gráfica ni USB y no existen en Windows Home |
| MSIX / Microsoft Store | ❌ por ahora | Requiere certificado de firma (pago) y no instala drivers |
| Drivers de impresora en contenedor | ❌ imposible | Un driver vive en el kernel de Windows. Lo que sí se hace: instalarlo en silencio, o no necesitarlo (ESC/POS crudo con "Generic / Text Only", o red por el puerto 9100) |
| **Instalador Inno de 64 bits** | ✅ | Resuelve lo que se buscaba con contenedores: instalar rápido, actualizar en silencio y no tocar datos. 29 MB, sin admin |
| Compilar el `.exe` desde Linux (Wine) | ❌ | PyInstaller no compila para otro sistema operativo; las imágenes Wine están abandonadas |
| **Windows en Docker** (`dockurr/windows`) | ✅ para pruebas | Un Windows 10 completo dentro de un contenedor (QEMU), con pantalla en el navegador. Sirve para probar instalación, actualización y asistente en una máquina limpia. Detalle abajo |
| **Desarrollo "contenerizado"** | ✅ en 4 capas | (1) `uv` fija Python y dependencias en Linux y Windows. (2) WSL 2 para el núcleo y las pruebas. (3) GitHub Actions `windows-latest` compila en limpio. (4) VM o PC real para la prueba de instalación y la impresora. Un devcontainer es opcional: WSL + uv ya da lo mismo |

### Windows en Docker para probar la instalación

```bash
deploy/windows-docker/levantar.sh subir    # copia el último instalador a la carpeta OEM y arranca
deploy/windows-docker/levantar.sh estado   # progreso y resultado de la prueba
deploy/windows-docker/levantar.sh bajar    # apaga (conserva el disco); borrar = desde cero
```

- Imagen `dockurr/windows`, gratuita. Descarga sola un **Windows 10 LTSC de evaluación** de Microsoft (90 días, gratis) y lo instala desatendido.
- Pantalla en **http://localhost:8006** o Escritorio remoto a `localhost:3389`. Usuario y clave de la VM: `gcc` / `gcc`. Los puertos solo escuchan en el propio PC.
- Al terminar de instalarse Windows, `oem/install.bat` ejecuta `prueba-instalacion.ps1`: versión publicada → versión nueva → driver de impresora → recibo de prueba. **Deja GCC instalado y configurado** para usarlo desde el navegador.
- El resultado queda en `C:\dev\gcc-windows\compartido\resultado-instalacion-gcc.txt` (en el host) y en el escritorio de la VM.
- Windows en español: `VERSION=10 LANGUAGE=Spanish levantar.sh subir` (Windows 10 Pro sin activar). El LTSC de evaluación solo existe en inglés.

**Limitación en la PC de desarrollo** (Windows 10 Home, AMD Ryzen 5 4600H):

- Docker Desktop corre sobre WSL 2, y en Windows 10 WSL 2 **no ofrece virtualización anidada**: no hay `/dev/kvm`. Con procesadores AMD, Windows la habilita recién desde Windows 11.
- Comprobado: el contenedor se niega a arrancar con KVM. Con `KVM=N` arranca, pero emulado por software, **~10 veces más lento**: instalar Windows tarda horas.
- Por eso la prueba rápida de cada cambio es el job `instalacion` del CI. El Windows de Docker queda para revisarlo a ojo.
- Para usarlo a velocidad normal hay dos caminos: un PC con Linux (KVM nativo), o actualizar este PC a Windows 11 (gratis si el hardware lo admite; el Ryzen 4600H lo admite) y activar `nestedVirtualization=true` en `.wslconfig`.
- La impresora USB física no se puede pasar a la VM de Docker en Windows. La impresión real se prueba en la PC de la sede, con el asistente.

---

## 14. Próximos pasos

En orden sugerido:

1. **Probar la impresión real**: conectar la POS-80C → Configuración → **Revisar impresora (automático)…** → seguir el asistente hasta el recibo de prueba.
2. **Inventario de las PCs de las sedes**: versión de Windows y si es de 64 bits, RAM, resolución, cómo se conecta la impresora.
   ```powershell
   Get-ComputerInfo -Property OsName,OsArchitecture,CsTotalPhysicalMemory; Get-Printer | Select Name,DriverName,PortName
   ```
   Si alguna tiene Windows 7/8: cambiar PySide6 por PyQt5 5.15. Solo toca `ui/` y `printing/render.py`.
3. **Copias (anonimizadas) de la base de cada sede** → `gcc-cli importar-v1` con cada una en una carpeta temporal. Revisar el resumen y las advertencias.
4. **Instalador interactivo con clics** en el Windows de Docker o en una PC de sede (la versión silenciosa ya se prueba sola en el CI, en un Windows limpio).
5. **Piloto en una sede** con la v1 todavía instalada; revisar el cierre de caja 1–2 semanas. Después, sede por sede.
6. **Publicar cada versión con una etiqueta** (`git tag vX.Y.Z && git push --tags`): las sedes con internet la reciben solas desde GitHub Releases (ver [sección 9](#9-actualizaciones)).
7. **Recuperar el PIN olvidado**: hoy no hay un comando para eso. Agregar `gcc-cli cambiar-pin` (requiere acceso a la PC).
8. **Diseño visual** (lo que quedó fuera del MVP):
   - tema con el color de la marca y botones de servicio con precio sugerido,
   - autocompletar clientes,
   - panel del día (dinero de hoy, prendas pendientes, sin reclamar),
   - asistente con vista previa del recibo,
   - que todo quepa en 1366×768.
9. **Funciones pendientes**:
   - editar artículos de una factura ya creada,
   - exportador inverso v2 → v1 (plan B del piloto),
   - pantalla de servicios en tabla (hoy es una lista de texto),
   - informe de auditoría.
10. **Mantenimiento del CI**: actualizar las acciones que usan Node 20 (`actions/checkout`, `upload-artifact`, `setup-uv`) cuando salgan sus versiones nuevas.
11. **Costos**: el repo es público, así que GitHub Actions y Releases son gratis y sin límite de minutos para el CI de Linux y Windows. Lo único que no debe subirse nunca es una base real (`*.db` está en `.gitignore`) ni datos de clientes.

---

## 15. Soporte técnico

### `gcc-cli.exe`

Está junto a `gcc.exe`. La opción `--datos CARPETA` va antes del comando.

| Comando | Para qué |
|---|---|
| `gcc-cli version` | Versión del programa y del esquema |
| `gcc-cli info` | Carpeta de datos, sede, número de clientes y facturas, siguiente número, impresora |
| `gcc-cli autoprueba [--salida DIR]` | Prueba todo el flujo en una carpeta temporal (no toca los datos reales) |
| `gcc-cli nueva-sede --negocio N --sede S [--prefijo P] [--consecutivo C] [--clientes-de BASE] [--pin] [--config F.gccconfig]` | Configura una sede sin ventana |
| `gcc-cli importar-v1 BASE_V1 --negocio N --sede S [...]` | Migra desde la v1 |
| `gcc-cli respaldar [--destino CARPETA]` | Respaldo manual |
| `gcc-cli verificar BASE` | Comprueba si un archivo está sano y de qué versión es |
| `gcc-cli restaurar BASE` | Restaura un respaldo v2 (con el programa cerrado) |
| `gcc-cli config exportar\|importar ARCHIVO [--sin-sede]` | Configuración `.gccconfig` |
| `gcc-cli imprimir-prueba` | Recibo de prueba con la configuración actual |
| `gcc-cli impresora revisar` | Qué impresoras y dispositivos USB hay y qué haría falta. No cambia nada. Código 0 = lista |
| `gcc-cli impresora configurar [--instalar] [--elevar] [--modo image\|text\|driver] [--sin-prueba]` | Flujo de un clic: revisa, instala si hay una USB sin driver (con `--elevar` pide UAC), configura e imprime prueba |
| `gcc-cli impresora instalar [--puerto USB001] [--driver D] [--nombre N]` | Crea la cola de impresión (como administrador). Sin `--puerto` usa lo que encontró la revisión |
| `gcc-cli impresora en-linea NOMBRE` | Quita la marca "sin conexión" de una cola |
| `gcc-cli consolidado BASE... [--rango mes]` | Totales de varias sedes |
| `gcc-cli actualizar [--url URL] [--no-instalar] [--sin-abrir]` | Busca, descarga, verifica e instala una actualización |
| `gcc-cli manifiesto INSTALADOR VERSION` | Genera `latest.json` (lo usa la compilación) |

### Problemas comunes

| Síntoma | Qué hacer |
|---|---|
| "El programa ya está abierto en este computador" | Ya hay una ventana abierta (se bloquea con `datos\gcc.lock`). Si no se ve, cerrar `gcc.exe` en el Administrador de tareas |
| La factura se guardó pero no imprimió | La factura **sí quedó guardada**: reimprimir desde *Consultar*. Luego Configuración → **Revisar impresora (automático)…**: detecta si está desconectada, sin instalar o "sin conexión" y lo arregla. Sin ventana: `gcc-cli impresora revisar` |
| Recibo con caracteres raros | Usar el modo "Imagen ESC/POS". En el modo texto, la impresora debe soportar la página de códigos 850 |
| "La base de datos es de una versión más nueva" | Se restauró o copió una base de una versión posterior: actualizar el programa |
| Algo se borró o salió mal | `datos\respaldos` tiene un respaldo por día y uno antes de cada cambio grande → *Restaurar respaldo* |
| Ver qué pasó | `C:\GCC\datos\logs\gcc.log` y la tabla `audit_log` de la base |
