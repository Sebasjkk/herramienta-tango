"""
Robot de teclado: escribe los renglones de una cotizacion en la ventana de Tango.

Tango no deja crear cotizaciones por la API con la licencia de Sianco, asi que la Herramienta hace lo
que haria una persona: pone en primer plano la ventana «Generación de cotizaciones» y tipea con
SendKeys de Windows el cliente y cada renglon. Quien carga toca Agregar en Tango (el cursor queda en
Talonario), despues el boton de la Herramienta, y al final revisa y graba.

Recorrido de la pantalla (Tango 25.1 de Sianco, diciembre 2026):
  encabezado: 5 Enter desde Talonario hasta el codigo de cliente; el cliente completa solo condicion,
              vendedor, lista de precios (la del cliente) y transporte; 6 Enter hasta el primer Artículo.
  renglon:    codigo, Enter (si el articulo no tiene precio en la lista del cliente sale el cartel
              «Atención !», que se acepta con Enter) -> Cantidad, Enter -> Precio, Enter -> Bonif.,
              Enter -> Importe, Enter -> Artículo del renglon siguiente.

Corre en la PC donde esta abierto Tango (la Herramienta de esa PC, no la del servidor): por eso la ruta
solo se acepta desde la misma PC. Antes de cada renglon se fija que la ventana de adelante siga siendo
la de Tango; si alguien cambio de ventana, se detiene.

Las teclas salen de dos plantillas (opciones «robot_encabezado_teclas» y «robot_cotizacion_teclas»),
por si el recorrido cambia. {AVISO} = esperar un momento y, si salio un cartel de Tango, aceptarlo.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile

TITULO_VENTANA = "GENERACION DE COTIZACIONES"
PLANTILLA = "{codigo}{ENTER}{AVISO}{cantidad}{ENTER}{precio}{ENTER}{bonificacion}{ENTER}{ENTER}"
ENCABEZADO = "{ENTER 5}{cliente}{ENTER}{AVISO}{ENTER 5}"   # el {AVISO}: por si Tango avisa algo del cliente
AVISO = "{AVISO}"
MAX_RENGLONES = 60


class RobotError(Exception):
    pass


def _escapar(texto: str) -> str:
    """SendKeys trata + ^ % ~ ( ) { } [ ] como teclas especiales: van entre llaves."""
    return re.sub(r"([+^%~(){}\[\]])", r"{\1}", texto)


def _numero(n, decimal: str) -> str:
    t = f"{float(n or 0):.4f}".rstrip("0").rstrip(".")
    return t.replace(".", decimal)


def validar_plantilla(plantilla: str, obligatorio: str = "{codigo}", defecto: str = PLANTILLA) -> str:
    plantilla = (plantilla or "").strip() or defecto
    if obligatorio not in plantilla:
        raise RobotError(f"La plantilla de teclas tiene que tener {obligatorio}.")
    if len(plantilla) > 300:
        raise RobotError("La plantilla de teclas es demasiado larga.")
    return plantilla


def _partes(texto: str) -> list[str]:
    """Las teclas, cortadas donde va {AVISO} (entre parte y parte se acepta el cartel de Tango, si salio)."""
    return [p for p in texto.split(AVISO)]


def teclas(renglones: list[dict], plantilla: str = PLANTILLA, decimal: str = ".") -> list[list[str]]:
    """Las teclas de cada renglon, listas para SendKeys (cada renglon, en partes separadas por {AVISO})."""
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
        salida.append(_partes(re.sub(r"\{(codigo|cantidad|precio|bonificacion)\}", lambda m: valores[m.group(1)], plantilla)))
    return salida


def teclas_encabezado(cliente: str, plantilla: str = ENCABEZADO) -> list[str]:
    """Desde Talonario hasta el primer Artículo, cargando el cliente (la lista de precios la pone Tango: la del cliente)."""
    plantilla = validar_plantilla(plantilla, "{cliente}", ENCABEZADO)
    cliente = str(cliente or "").strip()
    if not cliente:
        raise RobotError("El cliente no está en Tango: cargá el encabezado a mano y destildá «Completar el cliente».")
    return _partes(plantilla.replace("{cliente}", _escapar(cliente)))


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
  public static string Titulo() { var s = new StringBuilder(512); GetWindowText(GetForegroundWindow(), s, 512); return s.ToString().ToUpper(); }
}
"@
$datos = Get-Content -Raw -Encoding UTF8 $Archivo | ConvertFrom-Json
function Salir($n, $motivo) { Write-Output "{""escritos"":$n,""error"":""$motivo""}"; exit 4 }
function EnTango { return [VentanaHT]::Titulo().Contains($datos.titulo) }
# Escribe las partes; entre una y otra, si Tango mostro un cartel («Atencion !»), lo acepta con Enter
function Escribir($partes, $n) {
  for ($i = 0; $i -lt $partes.Count; $i++) {
    if ($i -gt 0) {
      Start-Sleep -Milliseconds $datos.espera_aviso
      if (-not (EnTango)) {
        if ([VentanaHT]::Titulo().StartsWith($datos.aviso)) { [System.Windows.Forms.SendKeys]::SendWait("{ENTER}"); Start-Sleep -Milliseconds 300 }
        else { Salir $n "foco" }
      }
    }
    if (-not (EnTango)) { Salir $n "foco" }
    if ($partes[$i]) { [System.Windows.Forms.SendKeys]::SendWait($partes[$i]) }
  }
}
$shell = New-Object -ComObject WScript.Shell
if (-not $shell.AppActivate($datos.titulo_activar)) { Write-Output "{""escritos"":0,""error"":""ventana""}"; exit 3 }
Start-Sleep -Milliseconds 700
if (-not (EnTango)) { Salir 0 "foco" }
if ($datos.encabezado) { Escribir @($datos.encabezado) 0; Start-Sleep -Milliseconds $datos.pausa }
$n = 0
foreach ($r in $datos.renglones) {
  Escribir @($r) $n
  $n++
  Start-Sleep -Milliseconds $datos.pausa
}
Write-Output "{""escritos"":$n}"
"""


def escribir(renglones: list[dict], plantilla: str = PLANTILLA, decimal: str = ".", pausa_ms: int = 500,
             cliente: str | None = None, encabezado: str = ENCABEZADO, tiempo: int = 240) -> dict:
    """Escribe en la ventana de cotizaciones de Tango el cliente (si viene; el cursor tiene que estar en
    Talonario) y los renglones. Devuelve {"escritos": n, "total": n}."""
    lista = teclas(renglones, plantilla, decimal)
    cabeza = teclas_encabezado(cliente, encabezado) if cliente is not None else None
    if os.name != "nt":
        raise RobotError("El robot solo funciona en Windows, en la PC donde está abierto Tango.")
    with tempfile.TemporaryDirectory(prefix="ht_robot_") as d:
        archivo, ps = os.path.join(d, "renglones.json"), os.path.join(d, "robot.ps1")
        with open(archivo, "w", encoding="utf-8") as f:
            json.dump({"titulo": TITULO_VENTANA, "titulo_activar": "GENERACION DE COTIZACIONES - Tango", "aviso": "ATENCI",
                       "encabezado": cabeza, "renglones": lista, "pausa": max(100, min(int(pausa_ms), 3000)),
                       "espera_aviso": 600}, f)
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
                         "Abrila y tocá Agregar.")
    if r.get("error") == "foco":
        raise RobotError(f"Se cambió de ventana mientras escribía: me detuve después de {r.get('escritos', 0)} "
                         f"de {len(lista)} renglones. Revisá en Tango lo que quedó.")
    return {"escritos": int(r.get("escritos") or 0), "total": len(lista)}
