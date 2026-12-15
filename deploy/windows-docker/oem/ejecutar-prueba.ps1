# Dentro del Windows de Docker: instala GCC (primero la versión publicada, luego la nueva), instala el driver
# de impresora, imprime una prueba y deja todo listo para usar. El resultado queda en C:\OEM\resultado.txt
# y se copia a la carpeta compartida (\\host.lan\Data = deploy/windows-docker/compartido en el host).
$log = 'C:\OEM\resultado.txt'
Start-Transcript -Path $log -Force | Out-Null
try {
    $setup = Get-ChildItem 'C:\OEM' -Filter 'gcc-setup-*.exe' | Sort-Object Name | Select-Object -Last 1
    & 'C:\OEM\prueba-instalacion.ps1' -Instalador $setup.FullName -SinDesinstalar `
        -Anterior 'https://github.com/Bridamo98/invoicing-v2/releases/download/v0.2.0/gcc-setup-0.2.0.exe'
    "CODIGO_SALIDA=$LASTEXITCODE"
} catch {
    "ERROR: $_"
} finally {
    Stop-Transcript | Out-Null
    foreach ($dest in '\\host.lan\Data', 'C:\Users\Public\Desktop') {
        try { Copy-Item $log (Join-Path $dest 'resultado-instalacion-gcc.txt') -Force } catch {}
    }
}
