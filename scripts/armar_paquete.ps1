# Arma el paquete de Herramienta Sianco para Windows (Python oficial embebido + lanzador .exe chico):
#
#   dist\HerramientaSianco\
#     Herramienta Sianco.exe        abre el programa (la primera vez crea los accesos directos)
#     Abrir Herramienta Sianco.cmd  lo mismo, por si el antivirus bloquea el .exe
#     README.md
#     python\                        Python oficial embebido (pythonw.exe firmado por la PSF)
#     app\                           codigo del programa (con recursos\ConsultasSql.exe, el lector de la base)
#
#   dist\HerramientaSianco.zip             todo, para la primera instalacion
#   dist\HerramientaTango-app.zip          solo app\, lo que baja el actualizador (nombre viejo a proposito:
#                                          las instalaciones existentes buscan ese archivo)
#   dist\HerramientaTango-app.zip.sha256   para que el actualizador verifique la descarga
#   dist\InstalarHerramientaSianco.exe     instalador que se descomprime solo (recursos/instalador.cs): trae
#                                          HerramientaSianco.zip y el Python embebido de 32 bits adentro
#
# Los .exe se compilan para .NET Framework 4 (viene con Windows 10 y 11) con el manifiesto
# recursos/windows.manifest, que declara compatibilidad con Windows 7 a 11.
#
# Uso: ./scripts/armar_paquete.ps1 -PythonVersion 3.12.10
param([string]$PythonVersion = '3.12.10')
$ErrorActionPreference = 'Stop'

$dist = Join-Path (Get-Location) 'dist'
if (Test-Path $dist) { Remove-Item -Recurse -Force $dist }
$raiz = Join-Path $dist 'HerramientaSianco'
New-Item -ItemType Directory -Force (Join-Path $raiz 'python'), (Join-Path $raiz 'app') | Out-Null

# --- Python oficial embebido ---------------------------------------------------
# 64 bits va en el paquete; 32 bits va solo dentro del instalador, para Windows de 32 bits
function Bajar-Python([string]$Arquitectura) {
    $zip = Join-Path ([IO.Path]::GetTempPath()) "python-$PythonVersion-embed-$Arquitectura.zip"
    Invoke-WebRequest "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-$Arquitectura.zip" -OutFile $zip
    $carpeta = Join-Path ([IO.Path]::GetTempPath()) "python-$PythonVersion-$Arquitectura"
    if (Test-Path $carpeta) { Remove-Item -Recurse -Force $carpeta }
    Expand-Archive $zip $carpeta
    foreach ($exe in 'python.exe', 'pythonw.exe') {
        $firma = Get-AuthenticodeSignature (Join-Path $carpeta $exe)
        if ($firma.Status -ne 'Valid' -or $firma.SignerCertificate.Subject -notmatch 'Python Software Foundation') {
            throw "$exe ($Arquitectura) no tiene una firma valida de la Python Software Foundation ($($firma.Status))"
        }
        Write-Host "$exe ($Arquitectura) firmado por: $($firma.SignerCertificate.Subject)"
    }
    return @{ Zip = $zip; Carpeta = $carpeta }
}
$python64 = Bajar-Python 'amd64'
Copy-Item -Recurse (Join-Path $python64.Carpeta '*') (Join-Path $raiz 'python')
$python32 = Bajar-Python 'win32'

# El Python embebido solo busca modulos donde dice su archivo ._pth: se agrega la carpeta app
$pth = Get-ChildItem (Join-Path $raiz 'python') -Filter 'python*._pth' | Select-Object -First 1
Add-Content $pth.FullName "`r`n..\app" -Encoding ascii

# --- Codigo ------------------------------------------------------------------------
$app = Join-Path $raiz 'app'
Copy-Item HerramientaTango.pyw $app
Copy-Item -Recurse herramienta_tango (Join-Path $app 'herramienta_tango')
Copy-Item -Recurse recursos (Join-Path $app 'recursos')
Get-ChildItem $app -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force

# --- Lanzador y README -------------------------------------------------------------
$lanzador = "@echo off`r`nstart `"`" `"%~dp0python\pythonw.exe`" `"%~dp0app\HerramientaTango.pyw`"`r`n"
[IO.File]::WriteAllText((Join-Path $raiz 'Abrir Herramienta Sianco.cmd'), $lanzador, [Text.Encoding]::ASCII)

# Lanzador .exe con icono (recursos/lanzador.cs): abre lo mismo que el .cmd, sin Python adentro
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$exe = Join-Path $raiz 'Herramienta Sianco.exe'
$manifiesto = '/win32manifest:recursos\windows.manifest'
& $csc /nologo /target:winexe /platform:anycpu /optimize+ $manifiesto /win32icon:recursos\icono.ico /r:System.Windows.Forms.dll "/out:$exe" recursos\lanzador.cs
if ($LASTEXITCODE -ne 0) { throw 'No se pudo compilar el lanzador .exe' }

# Lector de la base de Tango (recursos/consultas_sql.cs): va dentro de app\recursos para que llegue con
# cada actualizacion. La Herramienta corre una copia fuera de app (ver sql_tango.py).
$consultas = Join-Path $app 'recursos\ConsultasSql.exe'
& $csc /nologo /target:winexe /platform:anycpu /optimize+ $manifiesto /r:System.Data.dll "/out:$consultas" recursos\consultas_sql.cs
if ($LASTEXITCODE -ne 0) { throw 'No se pudo compilar ConsultasSql.exe' }
Copy-Item README.md $raiz

# --- Zips ----------------------------------------------------------------------------
$zipApp = Join-Path $dist 'HerramientaTango-app.zip'
python scripts/comprimir.py $app $zipApp
if ($LASTEXITCODE -ne 0) { throw 'No se pudo armar el zip de codigo' }
$hash = (Get-FileHash $zipApp -Algorithm SHA256).Hash.ToLower()
[IO.File]::WriteAllText("$zipApp.sha256", "$hash  HerramientaTango-app.zip", [Text.Encoding]::ASCII)
python scripts/comprimir.py $raiz (Join-Path $dist 'HerramientaSianco.zip') --incluir-carpeta
if ($LASTEXITCODE -ne 0) { throw 'No se pudo armar el zip completo' }

# --- Instalador que se descomprime solo -------------------------------------------------
$instalador = Join-Path $dist 'InstalarHerramientaSianco.exe'
& $csc /nologo /target:winexe /platform:anycpu /optimize+ $manifiesto /win32icon:recursos\icono.ico `
    /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.IO.Compression.dll `
    "/resource:$(Join-Path $dist 'HerramientaSianco.zip'),paquete.zip" "/resource:$($python32.Zip),python-x86.zip" `
    "/out:$instalador" recursos\instalador.cs
if ($LASTEXITCODE -ne 0) { throw 'No se pudo compilar el instalador' }

Get-ChildItem $dist -File | Format-Table Name, Length | Out-String | Write-Output
Write-Output "SHA-256 del paquete de codigo: $hash"
