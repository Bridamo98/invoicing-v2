# Prueba de instalación completa en un Windows LIMPIO (Windows en Docker, VM o el runner de GitHub Actions).
#
#   1. (opcional) Instala la versión anterior publicada y crea datos (sede + facturas importadas de una v1).
#   2. Instala/actualiza en silencio a la versión nueva y comprueba que los datos siguen ahí.
#   3. Impresora: revisa (no hay), INSTALA el driver "Generic / Text Only" en un puerto de archivo,
#      configura e imprime un recibo de prueba; comprueba que llegó ESC/POS a la "impresora".
#   4. Abre la ventana principal y el asistente de impresora unos segundos (prueba de humo).
#   5. Desinstala y comprueba que C:\GCC\datos se conserva.
#
# Ojo: nada de funciones con nombres cortos (cli = Clear-Item): los alias de PowerShell ganan.
# Uso (PowerShell como administrador, para poder instalar el driver):
#   powershell -ExecutionPolicy Bypass -File prueba-instalacion.ps1 -Instalador .\gcc-setup-0.3.0.exe [-Anterior URL|archivo]
param(
    [Parameter(Mandatory = $true)][string]$Instalador,
    [string]$Anterior = '',
    [switch]$SinDesinstalar
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8  # gcc-cli escribe UTF-8
$App = 'C:\GCC\app'
$Datos = 'C:\GCC\datos'
$Cli = Join-Path $App 'gcc-cli.exe'
$Prn = 'C:\GCC\pos-prueba.prn'
$Cola = 'POS-80 GCC'
$results = [ordered]@{}

function Step($name, [scriptblock]$body) {
    Write-Host "`n=== $name" -ForegroundColor Cyan
    try { & $body; $results[$name] = 'OK'; Write-Host "OK: $name" -ForegroundColor Green }
    catch { $results[$name] = "FALLA: $_"; Write-Host "FALLA: $name -> $_" -ForegroundColor Red }
}
function Install-Gcc($exe) {
    $p = Start-Process -FilePath $exe -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/NOLAUNCH' -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "El instalador terminó con código $($p.ExitCode)" }
    if (-not (Test-Path $Cli)) { throw "No quedó $Cli" }
}
function Invoke-GccCli([string[]]$a, [int[]]$ok = @(0)) {
    $ErrorActionPreference = 'Continue'  # en PS 5.1, una línea en stderr con 'Stop' sería una excepción
    $out = & $Cli @a 2>&1 | Out-String
    if ($ok -notcontains $LASTEXITCODE) { throw "gcc-cli $($a -join ' ') -> código $LASTEXITCODE`n$out" }
    return $out
}
function Get-GccJson([string[]]$a, [int[]]$ok = @(0)) { return (Invoke-GccCli $a $ok | ConvertFrom-Json) }
function Assert($cond, $msg) { if (-not $cond) { throw $msg } }

$Instalador = (Resolve-Path $Instalador).Path
$expected = [regex]::Match((Split-Path $Instalador -Leaf), 'gcc-setup-(.+)\.exe').Groups[1].Value
Write-Host "Instalador: $Instalador (versión $expected)"
Write-Host "Windows: $((Get-CimInstance Win32_OperatingSystem).Caption)  Admin: $(([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole('Administrators'))"

$before = $null
if ($Anterior) {
    Step 'Instalar versión anterior y crear datos' {
        $exe = $Anterior
        if ($Anterior -match '^https?://') {
            $exe = Join-Path $env:TEMP (Split-Path $Anterior -Leaf)
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            Invoke-WebRequest -Uri $Anterior -OutFile $exe -UseBasicParsing
        }
        Install-Gcc $exe
        $py = Get-Command python -ErrorAction SilentlyContinue
        if ($py) {
            # Sede migrada de una base v1 mínima (3 facturas): así se comprueba que las facturas sobreviven.
            $v1 = Join-Path $env:TEMP 'v1-mini.db'
            if (Test-Path $v1) { Remove-Item $v1 }
            & $py.Source (Join-Path $PSScriptRoot 'v1_mini.py') $v1
            Invoke-GccCli @('--datos', $Datos, 'importar-v1', $v1, '--negocio', 'GAMUZAS PRUEBA', '--sede', '2',
                  '--prefijo', 'S2', '--pin', '1234', '--modo-impresora', 'file') | Out-Null
        } else {
            Invoke-GccCli @('--datos', $Datos, 'nueva-sede', '--negocio', 'GAMUZAS PRUEBA', '--sede', '2', '--prefijo', 'S2',
                  '--pin', '1234', '--modo-impresora', 'file') | Out-Null
        }
        $script:before = Get-GccJson @('--datos', $Datos, 'info')
        Write-Host ($before | ConvertTo-Json -Compress)
    }
}

Step 'Instalar versión nueva en silencio' {
    Install-Gcc $Instalador
    $v = (Invoke-GccCli @('version')).Trim()
    Assert ($v -match [regex]::Escape($expected)) "gcc-cli version dice '$v', se esperaba $expected"
}

if ($before) {
    Step 'Los datos se conservan tras actualizar' {
        $after = Get-GccJson @('--datos', $Datos, 'info')
        foreach ($k in 'negocio', 'sede', 'siguiente_factura', 'facturas', 'clientes') {
            Assert ("$($after.$k)" -eq "$($before.$k)") "$k cambió: '$($before.$k)' -> '$($after.$k)'"
        }
        Assert (Test-Path "$Datos\respaldos") 'No hay carpeta de respaldos'
    }
} else {
    Step 'Crear sede nueva' {
        Invoke-GccCli @('--datos', $Datos, 'nueva-sede', '--negocio', 'GAMUZAS PRUEBA', '--sede', '2', '--prefijo', 'S2',
              '--pin', '1234', '--modo-impresora', 'file') | Out-Null
    }
}

Step 'Impresora: revisión en un equipo sin impresora' {
    $r = Get-GccJson @('--datos', $Datos, 'impresora', 'revisar') @(0, 3)
    Write-Host "Estado: $($r.status) - $($r.title)"
    Assert ($r.status -in 'sin-impresora', 'desconectada', 'lista', 'instalar') "Estado desconocido $($r.status)"
}

Step 'Impresora: instalar driver Generic / Text Only y la cola' {
    if (Test-Path $Prn) { Remove-Item $Prn -Force }
    $r = Get-GccJson @('impresora', 'instalar', '--puerto', $Prn, '--crear-puerto', '--nombre', $Cola, '--driver', 'Generic / Text Only') @(0, 2)
    Assert $r.ok "No se instaló: $($r.error)"
    $q = Get-Printer -Name $Cola
    Write-Host "Cola: $($q.Name) driver=$($q.DriverName) puerto=$($q.PortName)"
}

Step 'Impresora: configurar con un clic e imprimir prueba (imagen ESC/POS)' {
    $r = Get-GccJson @('--datos', $Datos, 'impresora', 'configurar') @(0, 3)
    Assert ($r.status -eq 'lista' -and $r.printer -eq $Cola) "Se esperaba '$Cola' lista; quedó $($r.status) / $($r.printer)"
    $deadline = (Get-Date).AddSeconds(30)
    while (-not ((Test-Path $Prn) -and (Get-Item $Prn).Length -gt 1000) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 500 }
    $bytes = [IO.File]::ReadAllBytes($Prn)
    Assert ($bytes.Length -gt 1000) "La impresora de prueba recibió $($bytes.Length) bytes"
    Assert ($bytes[0] -eq 0x1B -and $bytes[1] -eq 0x40) 'El trabajo no empieza con ESC @'
    $hex = [BitConverter]::ToString($bytes[0..([Math]::Min($bytes.Length, 400) - 1)])
    Assert ($hex -match '1D-76-30') 'No llegó la imagen raster (GS v 0)'
    Write-Host "Recibo de prueba: $($bytes.Length) bytes ESC/POS"
}

Step 'Impresora: modo texto' {
    Remove-Item $Prn -Force
    Get-GccJson @('--datos', $Datos, 'impresora', 'configurar', '--modo', 'text') | Out-Null
    Start-Sleep -Seconds 3
    $text = [Text.Encoding]::GetEncoding(850).GetString([IO.File]::ReadAllBytes($Prn))
    Assert ($text -match 'CLIENTE DE PRUEBA') 'El recibo en texto no trae el cliente de prueba'
}

Step 'Ventana principal y asistente de impresora (humo)' {
    $p = Start-Process -FilePath (Join-Path $App 'gcc.exe') -ArgumentList '--datos', $Datos, '--salir-tras', '4' -Wait -PassThru
    Assert ($p.ExitCode -eq 0) "gcc.exe terminó con $($p.ExitCode)"
    Assert (Select-String -Path "$Datos\logs\gcc.log" -Pattern 'Ventana principal abierta' -Quiet) 'El log no muestra la ventana abierta'
    $p = Start-Process -FilePath (Join-Path $App 'gcc.exe') -ArgumentList '--datos', $Datos, '--impresora', '--salir-tras', '3' -Wait -PassThru
    Assert ($p.ExitCode -eq 0) "gcc.exe --impresora terminó con $($p.ExitCode)"
}

if (-not $SinDesinstalar) {
    Step 'Desinstalar conserva los datos' {
        Get-Printer -Name $Cola -ErrorAction SilentlyContinue | Remove-Printer
        $un = Get-ChildItem $App -Filter 'unins*.exe' | Select-Object -First 1
        $p = Start-Process -FilePath $un.FullName -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait -PassThru
        Assert ($p.ExitCode -eq 0) "Desinstalador terminó con $($p.ExitCode)"
        Start-Sleep -Seconds 2
        Assert (-not (Test-Path (Join-Path $App 'gcc.exe'))) 'gcc.exe sigue instalado'
        Assert (Test-Path "$Datos\gcc.db") 'Se borró la base de datos'
    }
}

Write-Host "`n===== RESUMEN" -ForegroundColor Cyan
$results.GetEnumerator() | ForEach-Object { Write-Host ("{0,-70} {1}" -f $_.Key, $_.Value) }
$failed = @($results.Values | Where-Object { $_ -ne 'OK' }).Count
if ($failed) { Write-Host "$failed paso(s) fallaron" -ForegroundColor Red; exit 1 }
Write-Host 'Todo OK' -ForegroundColor Green
