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
# Despues del cliente: condicion, vendedor, lista, transporte (los pone Tango), Observaciones y el primer Artículo.
# El {AVISO}: por si Tango avisa algo del cliente.
# Con el codigo de cliente vacio, un Enter abre el buscador de clientes («Buscar»): si aparece antes de escribir
# el cliente, se cierra con Esc y se sigue; si aparece despues, Tango no encontro el cliente y el robot se detiene.
ENCABEZADO = "{ENTER 4}{AVISO}{cliente}{ENTER}{AVISO}{ENTER 4}{observaciones}{ENTER}"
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


def parte_del_cliente(plantilla: str = ENCABEZADO) -> int:
    """En que parte del encabezado (cortado por {AVISO}) se escribe el cliente."""
    return next(i for i, p in enumerate(_partes(validar_plantilla(plantilla, "{cliente}", ENCABEZADO))) if "{cliente}" in p)


def teclas_encabezado(cliente: str, plantilla: str = ENCABEZADO, observaciones: str = "") -> list[str]:
    """Desde Talonario hasta el primer Artículo, cargando el cliente (la lista de precios la pone Tango: la del
    cliente) y las observaciones."""
    plantilla = validar_plantilla(plantilla, "{cliente}", ENCABEZADO)
    cliente = str(cliente or "").strip()
    if not cliente:
        raise RobotError("El cliente no está en Tango: cargá el encabezado a mano y destildá «Completar el cliente».")
    observaciones = " ".join(str(observaciones or "").split())
    return _partes(plantilla.replace("{cliente}", _escapar(cliente)).replace("{observaciones}", _escapar(observaciones)))


# Muestra una ventanita arriba de todo (no le saca el foco a Tango) con el avance, trae Tango adelante y
# tipea parte por parte. Antes de cada parte confirma que la ventana de adelante sigue siendo la de
# cotizaciones (o el cartel «Atención», que acepta); si no, se detiene y lo dice en la ventanita.
_SCRIPT = r"""
param([string]$Archivo)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System; using System.Text; using System.Runtime.InteropServices;
public static class VentanaHT {
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  public static string Titulo() { var s = new StringBuilder(512); GetWindowText(GetForegroundWindow(), s, 512); return s.ToString().ToUpper(); }
}
"@
$datos = Get-Content -Raw -Encoding UTF8 $Archivo | ConvertFrom-Json
$total = @($datos.renglones).Count

# --- ventanita de avance (abajo a la derecha, siempre arriba)
$f = New-Object Windows.Forms.Form
$f.FormBorderStyle = "None"; $f.TopMost = $true; $f.ShowInTaskbar = $false; $f.StartPosition = "Manual"
$f.BackColor = [Drawing.Color]::FromArgb(28, 28, 34); $f.Size = New-Object Drawing.Size(460, 150); $f.Opacity = 0.95
$area = [Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$f.Location = New-Object Drawing.Point(($area.Right - 476), ($area.Bottom - 166))
$titulo = New-Object Windows.Forms.Label
$titulo.ForeColor = [Drawing.Color]::White; $titulo.Font = New-Object Drawing.Font("Segoe UI", 11, [Drawing.FontStyle]::Bold)
$titulo.Location = New-Object Drawing.Point(16, 12); $titulo.Size = New-Object Drawing.Size(430, 24)
$detalle = New-Object Windows.Forms.Label
$detalle.ForeColor = [Drawing.Color]::FromArgb(210, 210, 220); $detalle.Font = New-Object Drawing.Font("Segoe UI", 10)
$detalle.Location = New-Object Drawing.Point(16, 40); $detalle.Size = New-Object Drawing.Size(430, 44)
$barra = New-Object Windows.Forms.ProgressBar
$barra.Location = New-Object Drawing.Point(16, 90); $barra.Size = New-Object Drawing.Size(428, 14); $barra.Maximum = [Math]::Max(1, $total)
$pie = New-Object Windows.Forms.Label
$pie.ForeColor = [Drawing.Color]::FromArgb(160, 160, 175); $pie.Font = New-Object Drawing.Font("Segoe UI", 8.5)
$pie.Location = New-Object Drawing.Point(16, 112); $pie.Size = New-Object Drawing.Size(430, 32)
$pie.Text = "No toques el teclado. Para frenar, hacé clic en cualquier otra ventana."
$f.Controls.AddRange([Windows.Forms.Control[]]@($titulo, $detalle, $barra, $pie))
function Mostrar($t, $d) { $titulo.Text = $t; $detalle.Text = $d; $f.Refresh(); [Windows.Forms.Application]::DoEvents() }
function Terminar($t, $d, $color, $salida, $codigo) {
  $pie.Text = ""; $titulo.ForeColor = $color; Mostrar $t $d
  Write-Output $salida
  $fin = (Get-Date).AddSeconds(6); while ((Get-Date) -lt $fin) { [Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 100 }
  $f.Close(); exit $codigo
}
$rojo = [Drawing.Color]::FromArgb(255, 120, 110); $verde = [Drawing.Color]::FromArgb(120, 220, 150)
function Salir($n, $motivo) {
  $texto = "Se cambió de ventana. Escribí $n de $total renglones: revisá en Tango lo que quedó."
  if ($motivo -eq "cliente") { $texto = "Tango no encontró el cliente " + $datos.cliente + " (abrió el buscador). Revisá el código." }
  Terminar "Me detuve" $texto $rojo "{""escritos"":$n,""error"":""$motivo""}" 4
}
function EnTango { return [VentanaHT]::Titulo().Contains($datos.titulo) }
# Escribe las partes; entre una y otra, si Tango mostro un cartel («Atencion !»), lo acepta con Enter. Si abrio
# el buscador de clientes: antes de escribir el cliente se cierra con Esc y se sigue; despues, no lo encontro.
function Escribir($partes, $n, $parteCliente) {
  for ($i = 0; $i -lt $partes.Count; $i++) {
    if ($i -gt 0) {
      $fin = (Get-Date).AddMilliseconds($datos.espera_aviso); while ((Get-Date) -lt $fin) { [Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 50 }
      if (-not (EnTango)) {
        $t = [VentanaHT]::Titulo()
        if ($t.StartsWith($datos.aviso)) { [System.Windows.Forms.SendKeys]::SendWait("{ENTER}"); Start-Sleep -Milliseconds 300 }
        elseif ($t.StartsWith("BUSCAR") -and $parteCliente -ge 0) {
          [System.Windows.Forms.SendKeys]::SendWait("{ESC}"); Start-Sleep -Milliseconds 400
          if ($i -gt $parteCliente) { Salir $n "cliente" }
        }
        else { Salir $n "foco" }
      }
    }
    if (-not (EnTango)) { Salir $n "foco" }
    if ($partes[$i]) { [System.Windows.Forms.SendKeys]::SendWait($partes[$i]) }
    [Windows.Forms.Application]::DoEvents()
  }
}

$f.Show()
Mostrar "Robot de cotizaciones" "Buscando la ventana de Tango…"
$shell = New-Object -ComObject WScript.Shell
if (-not $shell.AppActivate($datos.titulo_activar)) {
  Terminar "No encontré Tango" "Abrí Generación de cotizaciones y tocá Agregar." $rojo "{""escritos"":0,""error"":""ventana""}" 3
}
Start-Sleep -Milliseconds 700
if (-not (EnTango)) { Salir 0 "foco" }
if ($datos.encabezado) {
  Mostrar "Cargando el encabezado" $datos.texto_encabezado
  Escribir @($datos.encabezado) 0 $datos.parte_cliente
  Start-Sleep -Milliseconds $datos.pausa
}
$n = 0
foreach ($r in $datos.renglones) {
  Mostrar ("Renglón " + ($n + 1) + " de " + $total) $datos.etiquetas[$n]
  Escribir @($r) $n -1
  $n++
  $barra.Value = $n
  Start-Sleep -Milliseconds $datos.pausa
}
Terminar "Listo: $n de $total renglones" ("Revisá en Tango que el subtotal sea " + $datos.subtotal + " y grabá.") $verde "{""escritos"":$n}" 0
"""


def _etiqueta(r: dict) -> str:
    desc = " ".join(str(r.get("descripcion") or "").split())[:40]
    cant, precio = _numero(r.get("cantidad"), ","), _numero(r.get("precio"), ",")
    return f"{r.get('codigo')} · {desc}\n{cant} × {precio}" + (f" (bonif. {_numero(r.get('bonificacion'), ',')} %)" if r.get("bonificacion") else "")


def escribir(renglones: list[dict], plantilla: str = PLANTILLA, decimal: str = ".", pausa_ms: int = 500,
             cliente: str | None = None, encabezado: str = ENCABEZADO, observaciones: str = "",
             subtotal: str = "", tiempo: int = 300) -> dict:
    """Escribe en la ventana de cotizaciones de Tango el cliente y las observaciones (si viene el cliente; el
    cursor tiene que estar en Talonario) y los renglones, mostrando el avance. Devuelve {"escritos", "total"}."""
    lista = teclas(renglones, plantilla, decimal)
    cabeza = teclas_encabezado(cliente, encabezado, observaciones) if cliente is not None else None
    if os.name != "nt":
        raise RobotError("El robot solo funciona en Windows, en la PC donde está abierto Tango.")
    with tempfile.TemporaryDirectory(prefix="ht_robot_") as d:
        archivo, ps = os.path.join(d, "renglones.json"), os.path.join(d, "robot.ps1")
        with open(archivo, "w", encoding="utf-8") as f:
            json.dump({"titulo": TITULO_VENTANA, "titulo_activar": "GENERACION DE COTIZACIONES - Tango", "aviso": "ATENCI",
                       "encabezado": cabeza, "cliente": cliente or "",
                       "parte_cliente": parte_del_cliente(encabezado) if cabeza else -1, "renglones": lista, "pausa": max(100, min(int(pausa_ms), 3000)),
                       "espera_aviso": 600, "etiquetas": [_etiqueta(r) for r in renglones], "subtotal": subtotal,
                       "texto_encabezado": f"Cliente {cliente}" + (f"\nObservaciones: {observaciones[:60]}" if observaciones else "")},
                      f, ensure_ascii=False)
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
    if r.get("error") == "cliente":
        raise RobotError(f"Tango no encontró el cliente {cliente} (abrió el buscador de clientes). Revisá el código del "
                         "cliente en la cotización, cerrá la cotización en Tango sin grabar y volvé a probar.")
    if r.get("error") == "foco":
        raise RobotError(f"Se cambió de ventana mientras escribía: me detuve después de {r.get('escritos', 0)} "
                         f"de {len(lista)} renglones. Revisá en Tango lo que quedó.")
    return {"escritos": int(r.get("escritos") or 0), "total": len(lista)}


# ------------------------------------------------------------------ diagnostico de la pantalla de Tango
# Para saber si el robot puede dejar de contar Enter: lista lo que Windows «ve» de la ventana de cotizaciones,
# de dos formas. UI Automation (cada control con su tipo, nombre, id y, si se puede, su valor) y las ventanas
# hijas de Win32 (clase y texto). Si los campos se ven con su valor, el robot puede escribir en cada uno por
# nombre o posicion y leer de vuelta lo que quedo. Solo lee: no toca nada en Tango.
_SCRIPT_DIAGNOSTICO = r"""
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @"
using System; using System.Text; using System.Collections.Generic; using System.Runtime.InteropServices;
public static class HijasHT {
  public delegate bool Cada(IntPtr h, IntPtr p);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr padre, Cada f, IntPtr p);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr h, int msg, IntPtr w, StringBuilder s);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetParent(IntPtr h);
  [DllImport("user32.dll")] public static extern int GetDlgCtrlID(IntPtr h);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  public static List<string> Listar(IntPtr ventana) {
    var r = new List<string>(); RECT w; GetWindowRect(ventana, out w);
    EnumChildWindows(ventana, (h, p) => {
      if (r.Count >= 800) return false;
      var c = new StringBuilder(256); GetClassName(h, c, 256);
      var t = new StringBuilder(512); SendMessage(h, 0x000D, (IntPtr)512, t);
      RECT x; GetWindowRect(h, out x);
      r.Add(String.Join("\t", new string[] { h.ToString(), GetParent(h).ToString(), GetDlgCtrlID(h).ToString(), c.ToString(),
        t.ToString().Replace("\t", " ").Replace("\r", " ").Replace("\n", " "), (x.L - w.L) + "," + (x.T - w.T) + "," + (x.R - x.L) + "," + (x.B - x.T),
        IsWindowVisible(h) ? "1" : "0" }));
      return true; }, IntPtr.Zero);
    return r;
  }
}
"@
$ventana = $null
foreach ($v in [Windows.Automation.AutomationElement]::RootElement.FindAll([Windows.Automation.TreeScope]::Children, [Windows.Automation.Condition]::TrueCondition)) {
  if ($v.Current.Name.ToUpper().Contains("GENERACION DE COTIZACIONES")) { $ventana = $v; break }
}
if (-not $ventana) { Write-Output '{"error":"ventana"}'; exit 3 }
$base = $ventana.Current.BoundingRectangle
$walker = [Windows.Automation.TreeWalker]::RawViewWalker
$uia = New-Object System.Collections.ArrayList
function Recorrer($e, $nivel) {
  if ($uia.Count -ge 1500 -or $nivel -gt 14) { return }
  $c = $e.Current
  $valor = $null
  try { $valor = $e.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).Current.Value } catch {}
  $r = $c.BoundingRectangle
  $pos = if ($r.IsEmpty) { "" } else { "$([int]($r.X - $base.X)),$([int]($r.Y - $base.Y)),$([int]$r.Width),$([int]$r.Height)" }
  $tipo = ($c.ControlType.ProgrammaticName -replace "ControlType\.", "")
  $patrones = (($e.GetSupportedPatterns() | ForEach-Object { $_.ProgrammaticName -replace "PatternIdentifiers\.Pattern", "" }) -join ",")
  $item = @{ n = $nivel; tipo = $tipo; nombre = $c.Name; id = $c.AutomationId; clase = $c.ClassName; valor = $valor; pos = $pos;
    foco = $c.HasKeyboardFocus; enfocable = $c.IsKeyboardFocusable; patrones = $patrones }
  [void]$uia.Add($item)
  $h = $walker.GetFirstChild($e)
  while ($h -ne $null) { Recorrer $h ($nivel + 1); $h = $walker.GetNextSibling($h) }
}
Recorrer $ventana 0
$win32 = [HijasHT]::Listar([IntPtr]$ventana.Current.NativeWindowHandle)
@{ ventana = $ventana.Current.Name; clase = $ventana.Current.ClassName; proceso = (Get-Process -Id $ventana.Current.ProcessId).ProcessName;
   tamano = "$([int]$base.Width)x$([int]$base.Height)"; uia = $uia; win32 = @($win32) } | ConvertTo-Json -Depth 4 -Compress
"""


def resumir(d: dict) -> dict:
    """Lo que dice el diagnostico, en criollo: si el robot puede leer y escribir campo por campo."""
    uia, win32 = d.get("uia") or [], d.get("win32") or []
    editables = [x for x in uia if x.get("tipo") in ("Edit", "ComboBox") or "Value" in (x.get("patrones") or "")]
    con_valor = [x for x in editables if (x.get("valor") or "").strip()]
    nombres = " ".join(str(x.get("nombre") or "") for x in uia).upper()
    textos_win32 = " ".join(f.split("\t")[4] for f in win32 if f.count("\t") >= 6).upper()
    rotulos = [r for r in ("CÓDIGO DE CLIENTE", "TALONARIO", "OBSERVACIONES", "LISTA DE PRECIOS")
               if r in nombres or r in textos_win32 or r.replace("Ó", "O") in nombres or r.replace("Ó", "O") in textos_win32]
    if len(con_valor) >= 4:
        veredicto = (f"Se puede: Windows ve {len(editables)} campos y lee el valor de {len(con_valor)}. "
                     "El robot puede escribir en cada campo y verificar lo que quedó.")
    elif len(win32) >= 10:
        veredicto = (f"Probablemente: UI Automation ve poco, pero hay {len(win32)} controles internos de Windows. "
                     "Hay que mirar el detalle para ver si se pueden leer.")
    else:
        veredicto = ("No parece: Windows casi no ve los campos de esta pantalla. El robot tendría que seguir con el "
                     "teclado (o con clics en la posición de cada campo).")
    return {"ventana": d.get("ventana"), "proceso": d.get("proceso"), "clase": d.get("clase"), "tamano": d.get("tamano"),
            "elementos": len(uia), "campos": len(editables), "campos_con_valor": len(con_valor), "win32": len(win32),
            "rotulos": rotulos, "veredicto": veredicto,
            "ejemplos": [{k: x.get(k) for k in ("tipo", "nombre", "id", "valor", "pos")} for x in con_valor[:12]]}


def diagnostico(tiempo: int = 90) -> dict:
    """Corre el diagnostico en la ventana de cotizaciones abierta en esta PC. Devuelve {"resumen", "detalle"}."""
    if os.name != "nt":
        raise RobotError("El diagnóstico solo funciona en Windows, en la PC donde está abierto Tango.")
    with tempfile.TemporaryDirectory(prefix="ht_diag_") as d:
        ps = os.path.join(d, "diagnostico.ps1")
        with open(ps, "w", encoding="utf-8-sig") as f:
            f.write(_SCRIPT_DIAGNOSTICO)
        try:
            p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", ps],
                               capture_output=True, timeout=tiempo, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as e:
            raise RobotError(f"No se pudo hacer el diagnóstico: {e}") from None
    salida = p.stdout.decode("utf-8", "replace").strip()
    try:
        datos = json.loads(salida[salida.index("{"):])
    except ValueError:
        error = p.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RobotError("No se pudo hacer el diagnóstico" + (f": {error[0]}" if error else ".")) from None
    if datos.get("error") == "ventana":
        raise RobotError("No encontré abierta la ventana «Generación de cotizaciones» de Tango en esta PC.")
    return {"resumen": resumir(datos), "detalle": datos}
