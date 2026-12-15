# Compila gcc.exe + gcc-cli.exe (PyInstaller) y el instalador (Inno Setup) con latest.json.
# Uso (en la copia de Windows, nunca sobre \\wsl.localhost):
#   powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1 [-SinPruebas] [-SinInstalador]
param([switch]$SinPruebas, [switch]$SinInstalador)
$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '..\..')
Set-Location $Root

function Find-Tool($name, $fallbacks) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($f in $fallbacks) { if (Test-Path $f) { return $f } }
    throw "No se encontro $name"
}
function Invoke-Checked($exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "$exe $($arguments -join ' ') termino con codigo $LASTEXITCODE" }
}

$uv = Find-Tool 'uv' @("$env:USERPROFILE\.local\bin\uv.exe")
Invoke-Checked $uv @('sync', '--frozen')
if (-not $SinPruebas) { Invoke-Checked $uv @('run', 'pytest') }

$version = (& $uv run python -c "import gcc; print(gcc.__version__)").Trim()
Write-Host "Version $version"
if (Test-Path build\dist) { Remove-Item -Recurse -Force build\dist }
Invoke-Checked $uv @('run', 'pyinstaller', '--noconfirm', '--clean', '--log-level', 'WARN',
    '--distpath', 'build\dist', '--workpath', 'build\work', 'packaging\windows\gcc.spec')

# Prueba del ejecutable recien compilado antes de empaquetarlo.
$tmp = Join-Path $env:TEMP "gcc-build-autoprueba"
if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
Invoke-Checked 'build\dist\gcc\gcc-cli.exe' @('autoprueba', '--salida', $tmp)

if ($SinInstalador) { return }
$iscc = Find-Tool 'ISCC' @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe")
Invoke-Checked $iscc @("/DAppVersion=$version", '/Q', 'packaging\windows\gcc.iss')
$setup = Resolve-Path "build\instalador\gcc-setup-$version.exe"
Invoke-Checked 'build\dist\gcc\gcc-cli.exe' @('manifiesto', $setup, $version)
Write-Host "Instalador: $setup"
