"""
Robot que carga una cotizacion en la ventana de Tango, campo por campo y verificando.

Tango no deja crear cotizaciones por la API con la licencia de Sianco, asi que la Herramienta hace lo
que haria una persona: escribe con el teclado (SendKeys de Windows) en la ventana «Generación de
cotizaciones». Quien carga toca Agregar en Tango (el cursor queda en Talonario), despues el boton de
la Herramienta, y al final revisa y graba (el robot nunca graba).

No cuenta Enter a ciegas. La pantalla de Tango (Delphi) tiene cada campo como un control de Windows
que se puede leer (diagnostico del 14/12/2026): el robot sabe en que campo esta el cursor y que quedo
escrito en cada uno. Asi:
  - aprieta Enter hasta que el cursor llega al campo que busca (Código de Cliente, Observaciones,
    Artículo, Cantidad...), con un maximo: si no llega, se detiene y dice donde quedo;
  - escribe y lee de vuelta lo que quedo (cantidad, precio y bonificacion se comparan como numero);
  - despues del cliente confirma que Tango completo la razon social (si abre «Buscar», no lo encontro);
  - si el articulo no tiene precio en la lista del cliente sale «Atención !» y lo acepta con Enter.

Los campos se reconocen por su lugar en la pantalla, no por coordenadas fijas (cambian con la escala de
Windows): Observaciones es el campo de texto mas ancho; arriba de el, el encabezado en filas (la segunda
fila: tipo, Código de Cliente, Razón social...); abajo, los editores del renglon activo de izquierda a
derecha: Artículo, Cantidad, UM, Precio, Bonif., Importe.

Corre en la PC donde esta abierto Tango (la Herramienta de esa PC, no la del servidor). Mientras
escribe muestra el avance en una ventanita arriba de todo; para frenarlo alcanza con hacer clic en
otra ventana.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile

TITULO_VENTANA = "GENERACION DE COTIZACIONES"
MAX_RENGLONES = 60


class RobotError(Exception):
    pass


def _escapar(texto: str) -> str:
    """SendKeys trata + ^ % ~ ( ) { } [ ] como teclas especiales: van entre llaves."""
    return re.sub(r"([+^%~(){}\[\]])", r"{\1}", texto)


def _numero(n, decimal: str) -> str:
    t = f"{float(n or 0):.4f}".rstrip("0").rstrip(".")
    return t.replace(".", decimal)


def _etiqueta(r: dict) -> str:
    desc = " ".join(str(r.get("descripcion") or "").split())[:40]
    cant, precio = _numero(r.get("cantidad"), ","), _numero(r.get("precio"), ",")
    return f"{r.get('codigo')} · {desc}\n{cant} × {precio}" + (f" (bonif. {_numero(r.get('bonificacion'), ',')} %)" if r.get("bonificacion") else "")


def plan(renglones: list[dict], cliente: str | None = None, observaciones: str = "", decimal: str = ".") -> dict:
    """Lo que el robot tiene que escribir, listo para el script: cada valor escapado para SendKeys y su numero
    para verificar lo que quedo en Tango."""
    if not renglones:
        raise RobotError("No hay renglones para escribir.")
    if len(renglones) > MAX_RENGLONES:
        raise RobotError(f"Son más de {MAX_RENGLONES} renglones.")
    if cliente is not None and not str(cliente).strip():
        raise RobotError("El cliente no está en Tango: cargá el encabezado a mano y destildá «Completar el cliente».")
    filas = []
    for i, r in enumerate(renglones, 1):
        codigo = str(r.get("codigo") or "").strip()
        if not codigo:
            raise RobotError(f"El renglón {i} no tiene código de artículo de Tango: elegilo antes (o cargalo a mano).")
        fila = {"codigo": _escapar(codigo), "codigo_txt": codigo, "etiqueta": _etiqueta(r)}
        for k in ("cantidad", "precio", "bonificacion"):
            fila[k] = _escapar(_numero(r.get(k), decimal))
            fila[k + "_n"] = round(float(r.get(k) or 0), 4)
        filas.append(fila)
    obs = " ".join(str(observaciones or "").split())
    return {"titulo": TITULO_VENTANA, "cliente": _escapar(str(cliente).strip()) if cliente else "",
            "cliente_txt": str(cliente or "").strip(), "observaciones": _escapar(obs), "observaciones_txt": obs,
            "renglones": filas}


# Ventanita de avance, reconocimiento de campos (C#) y la carga paso a paso. Sale con un JSON:
# {"escritos": n} o {"escritos": n, "error": "...", "mensaje": "lo que paso, para la persona"}.
_SCRIPT = r"""
param([string]$Archivo)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System; using System.Text; using System.Collections.Generic; using System.Runtime.InteropServices;
public class CampoHT { public IntPtr H; public string Clase; public int X, Y, W, A; }
public static class TangoHT {
  public delegate bool Cada(IntPtr h, IntPtr p);
  [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr padre, Cada f, IntPtr p);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr SendMessage(IntPtr h, int msg, IntPtr w, StringBuilder s);
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] static extern bool GetGUIThreadInfo(uint hilo, ref GUITHREADINFO g);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [StructLayout(LayoutKind.Sequential)] public struct GUITHREADINFO {
    public int cbSize; public int flags; public IntPtr hwndActive, hwndFocus, hwndCapture, hwndMenuOwner, hwndMoveSize, hwndCaret; public RECT rcCaret; }
  static readonly string[] EDITABLES = { "TEdit", "TNumEditTg", "TMaskEdit", "TDateTg" };

  public static string Titulo() { var s = new StringBuilder(512); GetWindowText(GetForegroundWindow(), s, 512); return s.ToString().ToUpper(); }
  public static IntPtr Adelante() { return GetForegroundWindow(); }
  public static string Texto(IntPtr h) { var s = new StringBuilder(1024); SendMessage(h, 0x000D, (IntPtr)1024, s); return s.ToString(); }
  public static IntPtr Foco(IntPtr ventana) {
    uint pid; uint hilo = GetWindowThreadProcessId(ventana, out pid);
    var g = new GUITHREADINFO(); g.cbSize = Marshal.SizeOf(g);
    return GetGUIThreadInfo(hilo, ref g) ? g.hwndFocus : IntPtr.Zero;
  }
  static List<CampoHT> Editables(IntPtr ventana) {
    var r = new List<CampoHT>(); RECT w; GetWindowRect(ventana, out w);
    EnumChildWindows(ventana, (h, p) => {
      var c = new StringBuilder(128); GetClassName(h, c, 128);
      if (Array.IndexOf(EDITABLES, c.ToString()) >= 0 && IsWindowVisible(h)) {
        RECT x; GetWindowRect(h, out x);
        r.Add(new CampoHT { H = h, Clase = c.ToString(), X = x.L - w.L, Y = x.T - w.T, W = x.R - x.L, A = x.B - x.T });
      }
      return true; }, IntPtr.Zero);
    return r;
  }
  // Los campos por su lugar: Observaciones es el TEdit mas ancho; arriba, el encabezado en filas; abajo,
  // los editores del renglon activo de izquierda a derecha.
  public static Dictionary<string, IntPtr> Campos(IntPtr ventana) {
    var d = new Dictionary<string, IntPtr>();
    var todos = Editables(ventana);
    CampoHT obs = null;
    foreach (var c in todos) if (c.Clase == "TEdit" && (obs == null || c.W > obs.W)) obs = c;
    if (obs == null) return d;
    d["observaciones"] = obs.H;
    var cab = new List<CampoHT>(); var grilla = new List<CampoHT>();
    foreach (var c in todos) {
      if (c.Y < obs.Y - obs.A / 2) cab.Add(c);
      else if (c.Y > obs.Y + obs.A * 2) grilla.Add(c);
    }
    cab.Sort((a, b) => a.Y != b.Y ? a.Y.CompareTo(b.Y) : a.X.CompareTo(b.X));
    var filas = new List<List<CampoHT>>();
    foreach (var c in cab) {
      if (filas.Count == 0 || Math.Abs(filas[filas.Count - 1][0].Y - c.Y) > c.A / 2) filas.Add(new List<CampoHT>());
      filas[filas.Count - 1].Add(c);
    }
    foreach (var f in filas) f.Sort((a, b) => a.X.CompareTo(b.X));
    if (filas.Count >= 2 && filas[0].Count >= 1) d["talonario"] = filas[0][0].H;
    if (filas.Count >= 2 && filas[1].Count >= 3) { d["tipo"] = filas[1][0].H; d["cliente"] = filas[1][1].H; d["razon"] = filas[1][2].H; }
    grilla.Sort((a, b) => a.X.CompareTo(b.X));
    string[] nombres = { "articulo", "cantidad", "um", "precio", "bonificacion", "importe" };
    if (grilla.Count >= nombres.Length) for (int i = 0; i < nombres.Length; i++) d[nombres[i]] = grilla[i].H;
    return d;
  }
  public static string CampoEnFoco(IntPtr ventana) {
    var f = Foco(ventana);
    foreach (var kv in Campos(ventana)) if (kv.Value == f) return kv.Key;
    return f == IntPtr.Zero ? "" : "otro";
  }
}
"@
$datos = Get-Content -Raw -Encoding UTF8 $Archivo | ConvertFrom-Json
$total = @($datos.renglones).Count
$NOMBRES = @{ talonario = "Talonario"; tipo = "tipo de cliente"; cliente = "Código de Cliente"; razon = "Razón social"; observaciones = "Observaciones";
  articulo = "Artículo"; cantidad = "Cantidad"; um = "UM"; precio = "Precio"; bonificacion = "Bonif."; importe = "Importe"; otro = "otro campo"; "" = "ningún campo" }

# --- ventanita de avance (abajo a la derecha, siempre arriba, sin sacarle el foco a Tango)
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
$rojo = [Drawing.Color]::FromArgb(255, 120, 110); $verde = [Drawing.Color]::FromArgb(120, 220, 150)
function Mostrar($t, $d) { $titulo.Text = $t; $detalle.Text = $d; $f.Refresh(); [Windows.Forms.Application]::DoEvents() }
function Esperar($ms) { $fin = (Get-Date).AddMilliseconds($ms); while ((Get-Date) -lt $fin) { [Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 40 } }
$script:n = 0
function Terminar($t, $d, $color, $falla, $codigo) {
  $pie.Text = ""; $titulo.ForeColor = $color; Mostrar $t $d
  $salida = @{ escritos = $script:n }
  if ($falla) { $salida.error = $falla; $salida.mensaje = $d }
  # directo a la consola: Terminar puede correr dentro de una funcion cuya salida se descarta
  [Console]::Out.WriteLine(($salida | ConvertTo-Json -Compress)); [Console]::Out.Flush()
  Esperar 7000
  $f.Close(); exit $codigo
}
function Parar($falla, $mensaje) { Terminar "Me detuve" $mensaje $rojo $falla 4 }

# --- que hay adelante: Tango, su cartel «Atención !», su buscador, u otra ventana
function Adelante {
  $t = [TangoHT]::Titulo()
  if ([TangoHT]::Adelante() -eq $script:hTango) { return "tango" }
  if ($t.StartsWith("ATENCI")) { return "aviso" }
  if ($t.StartsWith("BUSCAR")) { return "buscar" }
  return "otra"
}
function Campo { return [TangoHT]::CampoEnFoco($script:hTango) }
function Nombre($c) { if ($NOMBRES.ContainsKey($c)) { return $NOMBRES[$c] } return $c }
# Enter hasta que el cursor llegue al campo (acepta «Atención !»; el buscador se cierra con Esc si se permite)
function IrA($campo, $maxEnter, $cerrarBuscar) {
  $avisos = 0
  for ($i = 0; $i -le $maxEnter; $i++) {
    Esperar 300
    $a = Adelante
    if ($a -eq "aviso" -and $avisos -lt 5) { $avisos++; [Windows.Forms.SendKeys]::SendWait("{ENTER}"); Esperar 400; $i--; continue }
    if ($a -eq "buscar") {
      if (-not $cerrarBuscar) { return "buscar" }
      [Windows.Forms.SendKeys]::SendWait("{ESC}"); Esperar 400; continue
    }
    if ($a -ne "tango") { Parar "foco" "Se cambió de ventana. Escribí $($script:n) de $total renglones: revisá en Tango lo que quedó." }
    $c = Campo
    if ($c -eq $campo) { return "ok" }
    if ($i -lt $maxEnter) { [Windows.Forms.SendKeys]::SendWait("{ENTER}") }
  }
  Parar "campo" ("Esperaba el cursor en " + (Nombre $campo) + " y quedó en " + (Nombre (Campo)) + ". Revisá en Tango lo que quedó (escribí $($script:n) de $total renglones).")
}
# Borra lo que haya en el campo, escribe y devuelve lo que quedo
function Escribir($campo, $teclas) {
  [Windows.Forms.SendKeys]::SendWait("{HOME}+{END}{DEL}")
  if ($teclas) { [Windows.Forms.SendKeys]::SendWait($teclas) }
  Esperar 150
  $h = [TangoHT]::Campos($script:hTango)[$campo]
  if ($h) { return [TangoHT]::Texto($h) } return $null
}
# Lo que muestra Tango como numero; puede usar coma o punto decimal, asi que prueba las dos lecturas
function Coincide($t, $esperado) {
  $t = ("" + $t).Trim() -replace "[^\d,.\-]", ""
  if ($t -eq "") { return ([double]$esperado -eq 0) }
  $inv = [Globalization.CultureInfo]::InvariantCulture
  foreach ($c in @($t.Replace(",", ""), $t.Replace(".", "").Replace(",", "."))) {
    $v = 0.0
    if ([double]::TryParse($c, [Globalization.NumberStyles]::Float, $inv, [ref]$v) -and [Math]::Abs($v - [double]$esperado) -lt 0.0001) { return $true }
  }
  return $false
}
function Numero($campo, $teclas, $esperado, $quien) {
  $leido = Escribir $campo $teclas
  if ($leido -ne $null -and -not (Coincide $leido $esperado)) {
    Parar "valor" "$quien`: escribí $esperado y en Tango quedó «$leido». Revisá ese renglón."
  }
}

# --- arranque
$f.Show()
Mostrar "Robot de cotizaciones" "Buscando la ventana de Tango…"
$shell = New-Object -ComObject WScript.Shell
if (-not $shell.AppActivate("GENERACION DE COTIZACIONES - Tango")) {
  Terminar "No encontré Tango" "Abrí Generación de cotizaciones y tocá Agregar." $rojo "ventana" 3
}
Esperar 700
$script:hTango = [TangoHT]::Adelante()
if (-not ([TangoHT]::Titulo().Contains($datos.titulo))) { Parar "foco" "No pude traer adelante la ventana de cotizaciones." }
$campos = [TangoHT]::Campos($script:hTango)
foreach ($k in @("observaciones", "articulo", "cantidad", "precio")) {
  if (-not $campos.ContainsKey($k)) { Parar "pantalla" "No reconozco la pantalla de cotizaciones (no encuentro $(Nombre $k)). ¿Está en Agregar?" }
}

# --- encabezado: cliente (verificando que Tango lo encuentre) y observaciones
if ($datos.cliente) {
  if (-not $campos.ContainsKey("cliente")) { Parar "pantalla" "No encuentro el campo Código de Cliente." }
  Mostrar "Cargando el cliente" ("Código " + $datos.cliente_txt)
  [void](IrA "cliente" 8 $true)
  [void](Escribir "cliente" $datos.cliente)
  [Windows.Forms.SendKeys]::SendWait("{ENTER}")
  Esperar 900
  if ((Adelante) -eq "buscar") {
    [Windows.Forms.SendKeys]::SendWait("{ESC}")
    Parar "cliente" ("Tango no encontró el cliente " + $datos.cliente_txt + " (abrió el buscador). Revisá el código.")
  }
  if ((Adelante) -eq "aviso") { [Windows.Forms.SendKeys]::SendWait("{ENTER}"); Esperar 400 }
  $razon = if ($campos.ContainsKey("razon")) { [TangoHT]::Texto([TangoHT]::Campos($script:hTango)["razon"]).Trim() } else { "?" }
  if (-not $razon) { Parar "cliente" ("Después de escribir el cliente " + $datos.cliente_txt + " la razón social quedó vacía.") }
  Mostrar "Cliente cargado" ($datos.cliente_txt + " · " + $razon)
  Esperar 400
  if ((IrA "observaciones" 10 $false) -eq "buscar") { Parar "buscar" "Tango abrió un buscador antes de llegar a Observaciones." }
  if ($datos.observaciones_txt) { Mostrar "Observaciones" $datos.observaciones_txt; [void](Escribir "observaciones" $datos.observaciones) }
  [Windows.Forms.SendKeys]::SendWait("{ENTER}")
}
# --- renglones
foreach ($r in $datos.renglones) {
  Mostrar ("Renglón " + ($script:n + 1) + " de " + $total) $r.etiqueta
  if ((IrA "articulo" 6 $false) -eq "buscar") { Parar "buscar" "Tango abrió un buscador antes del renglón $($script:n + 1)." }
  [void](Escribir "articulo" $r.codigo)
  [Windows.Forms.SendKeys]::SendWait("{ENTER}")
  Esperar 700
  if ((Adelante) -eq "buscar") {
    [Windows.Forms.SendKeys]::SendWait("{ESC}")
    Parar "articulo" ("Tango no encontró el artículo " + $r.codigo_txt + " (renglón " + ($script:n + 1) + ").")
  }
  if ((IrA "cantidad" 2 $false) -ne "ok") { Parar "buscar" "Tango abrió un buscador en el renglón $($script:n + 1)." }
  Numero "cantidad" $r.cantidad $r.cantidad_n "Cantidad del renglón $($script:n + 1)"
  [Windows.Forms.SendKeys]::SendWait("{ENTER}")
  [void](IrA "precio" 2 $false)
  Numero "precio" $r.precio $r.precio_n "Precio del renglón $($script:n + 1)"
  [Windows.Forms.SendKeys]::SendWait("{ENTER}")
  [void](IrA "bonificacion" 2 $false)
  Numero "bonificacion" $r.bonificacion $r.bonificacion_n "Bonificación del renglón $($script:n + 1)"
  [Windows.Forms.SendKeys]::SendWait("{ENTER}")
  $script:n++
  $barra.Value = $script:n
  Esperar $datos.pausa
}
Terminar "Listo: $($script:n) de $total renglones" ("Revisá en Tango que el subtotal sea " + $datos.subtotal + " y grabá.") $verde $null 0
"""


def escribir(renglones: list[dict], decimal: str = ".", pausa_ms: int = 300, cliente: str | None = None,
             observaciones: str = "", subtotal: str = "", tiempo: int = 400) -> dict:
    """Carga en la ventana de cotizaciones de Tango el cliente y las observaciones (si viene el cliente; el
    cursor tiene que estar en Talonario, recien tocado Agregar) y los renglones, verificando cada campo.
    Devuelve {"escritos", "total"}."""
    datos = plan(renglones, cliente, observaciones, decimal)
    if os.name != "nt":
        raise RobotError("El robot solo funciona en Windows, en la PC donde está abierto Tango.")
    datos.update({"decimal": decimal, "pausa": max(100, min(int(pausa_ms), 3000)), "subtotal": subtotal})
    with tempfile.TemporaryDirectory(prefix="ht_robot_") as d:
        archivo, ps = os.path.join(d, "cotizacion.json"), os.path.join(d, "robot.ps1")
        with open(archivo, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False)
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
        raise RobotError("No encontré abierta la ventana «Generación de cotizaciones» de Tango en esta PC. Abrila y tocá Agregar.")
    if r.get("error"):
        raise RobotError(r.get("mensaje") or "El robot se detuvo.")
    return {"escritos": int(r.get("escritos") or 0), "total": len(datos["renglones"])}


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
