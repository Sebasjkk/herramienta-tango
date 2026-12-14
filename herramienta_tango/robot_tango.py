"""
Robot de teclado: escribe los renglones de una cotizacion en la ventana de Tango.

Tango no deja crear cotizaciones por la API con la licencia de Sianco, asi que la Herramienta hace lo
que haria una persona: pone en primer plano la ventana «Generación de cotizaciones» y tipea cada
renglon (codigo, cantidad, precio, bonificacion) con SendKeys de Windows. Quien carga deja la ventana
en Agregar, con el encabezado completo y el cursor en el primer Artículo; despues revisa y graba.

Corre en la PC donde esta abierto Tango (la Herramienta de esa PC, no la del servidor): por eso la ruta
solo se acepta desde la misma PC. Antes de cada renglon se fija que la ventana de adelante siga siendo
la de Tango; si alguien cambio de ventana, se detiene.

Las teclas de cada renglon salen de una plantilla (opcion «robot_cotizacion_teclas»), porque el
recorrido de la grilla depende de como este configurado Tango:
    {codigo}{ENTER}{cantidad}{ENTER}{precio}{ENTER}{bonificacion}{ENTER}
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile

TITULO_VENTANA = "GENERACION DE COTIZACIONES"
PLANTILLA = "{codigo}{ENTER}{cantidad}{ENTER}{precio}{ENTER}{bonificacion}{ENTER}"
CAMPOS = ("codigo", "cantidad", "precio", "bonificacion")
MAX_RENGLONES = 60


class RobotError(Exception):
    pass


def _escapar(texto: str) -> str:
    """SendKeys trata + ^ % ~ ( ) { } [ ] como teclas especiales: van entre llaves."""
    return re.sub(r"([+^%~(){}\[\]])", r"{\1}", texto)


def _numero(n, decimal: str) -> str:
    t = f"{float(n or 0):.4f}".rstrip("0").rstrip(".")
    return t.replace(".", decimal)


def validar_plantilla(plantilla: str) -> str:
    plantilla = (plantilla or "").strip() or PLANTILLA
    if "{codigo}" not in plantilla:
        raise RobotError("La plantilla de teclas tiene que tener {codigo}.")
    if len(plantilla) > 300:
        raise RobotError("La plantilla de teclas es demasiado larga.")
    return plantilla


def teclas(renglones: list[dict], plantilla: str = PLANTILLA, decimal: str = ".") -> list[str]:
    """Las teclas de cada renglon, listas para SendKeys."""
    plantilla = validar_plantilla(plantilla)
    if not renglones:
        raise RobotError("No hay renglones para escribir.")
    if len(renglones) > MAX_RENGLONES:
        raise RobotError(f"Son más de {MAX_RENGLONES} renglones.")
    salida = []
    for i, r in enumerate(renglones, 1):
        codigo = str(r.get("codigo") or "").strip()
        if not codigo:
            raise RobotError(f"El renglón {i} no tiene código de artículo de Tango: elegilo antes (o cargalo a mano).")
        valores = {"codigo": _escapar(codigo), "cantidad": _numero(r.get("cantidad"), decimal),
                   "precio": _numero(r.get("precio"), decimal), "bonificacion": _numero(r.get("bonificacion"), decimal)}
        salida.append(re.sub(r"\{(codigo|cantidad|precio|bonificacion)\}", lambda m: valores[m.group(1)], plantilla))
    return salida


# Trae Tango adelante, espera y tipea renglon por renglon. Antes de cada uno confirma que la ventana de
# adelante sigue siendo la de cotizaciones (si no, sale con 4 y cuantos llego a escribir).
_SCRIPT = r"""
param([string]$Archivo)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System; using System.Text; using System.Runtime.InteropServices;
public static class VentanaHT {
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  public static string Titulo() { var s = new StringBuilder(512); GetWindowText(GetForegroundWindow(), s, 512); return s.ToString(); }
}
"@
$datos = Get-Content -Raw -Encoding UTF8 $Archivo | ConvertFrom-Json
$shell = New-Object -ComObject WScript.Shell
if (-not $shell.AppActivate($datos.titulo)) { Write-Output "{""escritos"":0,""error"":""ventana""}"; exit 3 }
Start-Sleep -Milliseconds 700
$n = 0
foreach ($r in $datos.renglones) {
  if (-not ([VentanaHT]::Titulo().ToUpper().Contains($datos.titulo))) { Write-Output "{""escritos"":$n,""error"":""foco""}"; exit 4 }
  [System.Windows.Forms.SendKeys]::SendWait($r)
  $n++
  Start-Sleep -Milliseconds $datos.pausa
}
Write-Output "{""escritos"":$n}"
"""


def escribir(renglones: list[dict], plantilla: str = PLANTILLA, decimal: str = ".", pausa_ms: int = 500,
             tiempo: int = 180) -> dict:
    """Escribe los renglones en la ventana de cotizaciones de Tango. Devuelve {"escritos": n}."""
    lista = teclas(renglones, plantilla, decimal)
    if os.name != "nt":
        raise RobotError("El robot solo funciona en Windows, en la PC donde está abierto Tango.")
    with tempfile.TemporaryDirectory(prefix="ht_robot_") as d:
        archivo, ps = os.path.join(d, "renglones.json"), os.path.join(d, "robot.ps1")
        with open(archivo, "w", encoding="utf-8") as f:
            json.dump({"titulo": TITULO_VENTANA, "renglones": lista, "pausa": max(100, min(int(pausa_ms), 3000))}, f)
        with open(ps, "w", encoding="utf-8-sig") as f:
            f.write(_SCRIPT)
        try:
            p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", ps,
                                "-Archivo", archivo], capture_output=True, timeout=tiempo,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as e:
            raise RobotError(f"No se pudo escribir en Tango: {e}") from None
    salida = p.stdout.decode("utf-8", "replace").strip()
    try:
        r = json.loads(salida[salida.rindex("{"):])
    except ValueError:
        error = p.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RobotError("No se pudo escribir en Tango" + (f": {error[0]}" if error else ".")) from None
    if r.get("error") == "ventana":
        raise RobotError("No encontré abierta la ventana «Generación de cotizaciones» de Tango en esta PC. "
                         "Abrila, tocá Agregar, completá el encabezado y dejá el cursor en el primer Artículo.")
    if r.get("error") == "foco":
        raise RobotError(f"Se cambió de ventana mientras escribía: me detuve después de {r.get('escritos', 0)} "
                         f"de {len(lista)} renglones. Revisá en Tango lo que quedó.")
    return {"escritos": int(r.get("escritos") or 0), "total": len(lista)}
