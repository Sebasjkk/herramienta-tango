"""
Invoice del proveedor (Oerlikon Metco): lo lee de un PDF escaneado y saca sus renglones.

El PDF que se baja de myDHLi (Documentos > Factura comercial) es un escaneo, sin texto: se lee
con lo que trae Windows (Windows.Data.Pdf para dibujar cada pagina y Windows.Media.Ocr para el
texto), por un script de PowerShell. No hace falta instalar nada ni mandar el PDF a ningun lado.

Cada renglon del invoice ("Proforma invoice") trae:
  1000299 (Plant 3004)   METCO 307NS POWDER 5 lb        <- SAP (= codigo de articulo en Tango) y descripcion
  Origin / Tariff no.    CA / 7504000010                <- origen y posicion arancelaria
  Your purchase order no. PO 0980                       <- la orden de compra de Sianco
  Batch                  30777                          <- lote del proveedor (polvos y alambres)
  Total item price       40 LB   47.82   1,912.80       <- cantidad, precio unitario y total
  Nickel Surcharge       40 LB    2.83     113.20       <- recargos (si los hay)
  Net price              40 LB   50.65   2,026.00       <- con los recargos: este es el que vale
Las paginas del remito ("Delivery Note") que vienen en el mismo PDF se saltean.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile

UNIDADES = {"PC", "PCS", "LB", "KG", "PAC", "SET", "EA", "M", "L", "G", "ROL", "BOX"}

# Dibuja cada pagina y la pasa por el OCR de Windows; devuelve {"paginas": [{"ancho", "alto", "palabras": [[x, y, texto], ...]}]}
_SCRIPT = r"""
param([string]$Pdf)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$m = [System.WindowsRuntimeSystemExtensions].GetMethods()
$asTask = ($m | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$asAccion = ($m | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' })[0]
function Esperar($op, [Type]$tipo) { $t = $asTask.MakeGenericMethod($tipo).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
function EsperarAccion($op) { $t = $asAccion.Invoke($null, @($op)); $t.Wait(-1) | Out-Null }
[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType = WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType = WindowsRuntime] | Out-Null
$idiomas = @([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages)
if (-not $idiomas.Count) { throw "Windows no tiene instalado el reconocimiento de texto (OCR)." }
$idioma = ($idiomas | Where-Object { $_.LanguageTag -like 'en*' } | Select-Object -First 1)
if (-not $idioma) { $idioma = $idiomas[0] }
$motor = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($idioma)
$archivo = Esperar ([Windows.Storage.StorageFile]::GetFileFromPathAsync($Pdf)) ([Windows.Storage.StorageFile])
$doc = Esperar ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($archivo)) ([Windows.Data.Pdf.PdfDocument])
$paginas = @()
for ($i = 0; $i -lt $doc.PageCount; $i++) {
  $pag = $doc.GetPage($i)
  $ops = New-Object Windows.Data.Pdf.PdfPageRenderOptions
  $ops.DestinationWidth = [uint32]2000
  $mem = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
  EsperarAccion ($pag.RenderToStreamAsync($mem, $ops))
  $dec = Esperar ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($mem)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bmp = Esperar ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $res = Esperar ($motor.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
  $palabras = New-Object System.Collections.ArrayList
  foreach ($l in $res.Lines) { foreach ($w in $l.Words) { $r = $w.BoundingRect; [void]$palabras.Add(@([int]$r.X, [int]($r.Y + $r.Height / 2), $w.Text)) } }
  $paginas += ,@{ ancho = $bmp.PixelWidth; alto = $bmp.PixelHeight; palabras = $palabras }
}
@{ paginas = $paginas } | ConvertTo-Json -Depth 6 -Compress
"""


class InvoiceIlegible(Exception):
    pass


def ocr_pdf(contenido: bytes, tiempo: int = 180) -> dict:
    """Las palabras de cada pagina, con su posicion (OCR de Windows)."""
    if not contenido.startswith(b"%PDF"):
        raise InvoiceIlegible("El archivo no es un PDF.")
    with tempfile.TemporaryDirectory(prefix="ht_invoice_") as d:
        pdf, ps = os.path.join(d, "invoice.pdf"), os.path.join(d, "ocr.ps1")
        with open(pdf, "wb") as f:
            f.write(contenido)
        with open(ps, "w", encoding="utf-8-sig") as f:
            f.write(_SCRIPT)
        try:
            p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", ps, "-Pdf", pdf],
                               capture_output=True, timeout=tiempo, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as e:
            raise InvoiceIlegible(f"No se pudo leer el PDF: {e}") from None
        salida = p.stdout.decode("utf-8", "replace").strip()
        if p.returncode != 0 or not salida:
            error = p.stderr.decode("utf-8", "replace").strip().splitlines()
            raise InvoiceIlegible("No se pudo leer el PDF" + (f": {error[0]}" if error else "."))
    try:
        return json.loads(salida[salida.index("{"):])
    except ValueError:
        raise InvoiceIlegible("No se pudo leer el PDF.") from None


def _filas(pagina: dict) -> list[list[tuple[float, str]]]:
    """Las palabras de una pagina agrupadas en filas (misma altura), cada una de izquierda a derecha.
    x queda como fraccion del ancho de la pagina."""
    ancho = float(pagina.get("ancho") or 1) or 1.0
    tol = max(6.0, float(pagina.get("alto") or 2800) * 0.0045)
    palabras = sorted(((float(y), float(x) / ancho, str(t)) for x, y, t in pagina.get("palabras") or []), key=lambda p: p[0])
    filas: list[tuple[float, list]] = []
    for y, x, t in palabras:
        if filas and abs(filas[-1][0] - y) <= tol:
            filas[-1][1].append((x, t))
        else:
            filas.append((y, [(x, t)]))
    return [sorted(f) for _, f in filas]


def _numero(t: str) -> float | None:
    """Un numero del invoice (1,912.80); tolera lo que confunde el OCR (4.795.14, espacios)."""
    t = re.sub(r"\s", "", t or "").replace(",", "")
    if t.count(".") > 1:
        a, b = t.rsplit(".", 1)
        t = a.replace(".", "") + "." + b
    return float(t) if re.fullmatch(r"\d+(?:\.\d+)?", t) else None


def _texto(fila, desde=0.0, hasta=1.01) -> str:
    return " ".join(t for x, t in fila if desde <= x < hasta).strip()


def _leer_remito(filas, remito: dict) -> None:
    """Delivery Note: "000130  1084120 9MB63-TF Electrode ...   5 PC   5 PC" -> {sap: (cantidad, unidad)}."""
    for fila in filas:
        toks = [t for _, t in fila]
        sap = next((t for x, t in fila if x < 0.3 and re.fullmatch(r"\d{7,8}", t)), None)
        if not sap:
            continue
        pares = [(_numero(toks[k]), toks[k + 1].upper()) for k in range(len(toks) - 1)
                 if _numero(toks[k]) is not None and toks[k + 1].upper() in UNIDADES]
        if pares:
            remito.setdefault(sap, pares[-1])


def armar(ocr: dict) -> dict:
    """Los renglones del invoice a partir del OCR (ver el formato arriba)."""
    numero = fecha = total = None
    items: list[dict] = []
    remito: dict[str, tuple] = {}
    actual = None
    for n, pagina in enumerate(ocr.get("paginas") or []):
        filas = _filas(pagina)
        cabecera = " ".join(_texto(f) for f in filas[:25]).lower()
        titulos = {re.sub(r"[^a-z ]", "", _texto(f).lower()).strip() for f in filas[:20]}
        if titulos & {"delivery note", "packing list"}:
            _leer_remito(filas, remito)                     # el remito: solo para completar cantidades que el OCR no vio
            continue
        if n == 0 or numero is None:
            m = re.search(r"invoice number\D{0,40}?(\d{8,10})", cabecera)
            numero = numero or (m and m.group(1))
            m = re.search(r"\b(\d{2}\.\d{2}\.\d{4})\b", cabecera)
            fecha = fecha or (m and m.group(1))
        for fila in filas:
            todo = _texto(fila)
            toks = [t for _, t in fila]
            m = re.search(r"\b(\d{7,8})\s*\(?\s*Plant\b", todo)
            if m:
                i = next((k for k, (_, t) in enumerate(fila) if t.startswith("3004") or t.rstrip(")").isdigit() and k > 0 and "Plant" in toks[k - 1]), None)
                desc = " ".join(toks[i + 1:]) if i is not None else re.sub(r".*Plant\s*\S*\)?\s*", "", todo)
                actual = {"sap": m.group(1), "descripcion": desc.strip(), "origen": None, "posicion": None, "po": None, "lote": None,
                          "cantidad": None, "unidad": None, "precio": None, "total": None, "recargos": []}
                items.append(actual)
                continue
            if re.match(r"total items\b", todo, re.I):
                nums = [v for v in (_numero(t) for t in toks) if v is not None]
                total = nums[-1] if nums else None
                actual = None
                continue
            if actual is None:
                continue
            m = re.search(r"\b([A-Z]{2})\s*(?:[/|]\s*(\d{8,10})|1(\d{10}))\b", todo, re.I)   # "US / 8481100090" (o la barra leida como 1)
            if m and not actual["posicion"] and "tariff" in todo.lower():
                actual["origen"], actual["posicion"] = m.group(1).upper(), m.group(2) or m.group(3)
            m = re.search(r"\bPO\s*(\d{3,6})\b", todo, re.I)
            if m and not actual["po"]:
                actual["po"] = m.group(1)
            if toks and toks[0].lower() == "batch" and len(toks) > 1:
                actual["lote"] = toks[1]
            # fila de precio: "<etiqueta> | <cantidad> <unidad> | <precio> | <total>", por columnas
            etiqueta = _texto(fila, 0, 0.5).lower()
            if not re.match(r"(total item price|net price|.*surcharge|.*index)", etiqueta):
                continue
            col_cant = [t for x, t in fila if 0.5 <= x < 0.66]
            precio, tot = _numero("".join(t for x, t in fila if 0.66 <= x < 0.79)), _numero("".join(t for x, t in fila if x >= 0.79))
            cant = _numero(col_cant[0]) if col_cant else None
            unidad = next((t.upper() for t in col_cant[1:] if t.upper() in UNIDADES), None)
            if cant is None and precio and tot:
                c = tot / precio                          # el OCR a veces no ve la cantidad: sale de total / precio
                cant = round(c) if abs(c - round(c)) < 0.01 else None
            elif precio is None and cant and tot:
                precio = round(tot / cant, 4)             # ni el precio: sale de total / cantidad
            if "surcharge" in etiqueta or "index" in etiqueta:
                actual["recargos"].append({"concepto": _texto(fila, 0, 0.5), "precio": precio, "total": tot})
            elif actual["cantidad"] is None or "net" in etiqueta:
                actual.update(cantidad=cant, unidad=unidad, precio=precio, total=tot)
    for x in items:                                     # lo que no se leyo en el invoice, del remito
        cant, unidad = remito.get(x["sap"], (None, None))
        if x["unidad"] is None and unidad and (x["cantidad"] is None or x["cantidad"] == cant):
            x["unidad"] = unidad
        if x["cantidad"] is None and cant and x["total"]:
            x["cantidad"], x["unidad"], x["precio"] = cant, unidad, round(x["total"] / cant, 4)
            x["del_remito"] = True
    avisos = []
    if not items:
        avisos.append("No encontré renglones de invoice en el PDF (ítems con «(Plant …)»). ¿Es la «Factura comercial»?")
    suma = round(sum(x["total"] or 0 for x in items), 2)
    if total is not None and items and abs(suma - total) > 0.05:
        avisos.append(f"Los renglones leídos suman {suma:,.2f} y el invoice dice {total:,.2f}: puede haber un renglón mal leído.")
    for x in items:
        if x["cantidad"] is None or x["precio"] is None:
            avisos.append(f"No pude leer la cantidad o el precio del SAP {x['sap']}.")
    return {"numero": numero, "fecha": fecha, "total": total, "suma": suma, "items": items, "avisos": avisos}


def leer(contenido: bytes) -> dict:
    return armar(ocr_pdf(contenido))


# ------------------------------------------------------------------ invoices guardados por carpeta
# Lo leido de cada invoice queda guardado en la PC del servidor (invoices.json), asi la carpeta
# se compara sola cada vez que se abre, desde cualquier PC. El PDF no se guarda.
import datetime as _dt
import threading as _threading

_lock = _threading.Lock()
_demo_guardados: dict = {}


def _demo() -> bool:
    return os.environ.get("HERRAMIENTA_TANGO_DEMO") == "1"


def _ruta():
    from . import config
    return config.CARPETA / "invoices.json"


def guardados() -> dict[str, dict]:
    """{id_carpeta: invoice leido}."""
    if _demo():
        return dict(_demo_guardados)
    try:
        d = json.loads(_ruta().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def guardar(carpeta: str, invoice: dict, archivo: str, quien: str = "") -> dict:
    carpeta = str(carpeta or "").strip()
    if not carpeta:
        raise ValueError("Falta la carpeta.")
    dato = {**invoice, "archivo": str(archivo or "")[:120], "cargado": _dt.datetime.now().isoformat(timespec="minutes")}
    with _lock:
        todos = guardados()
        todos[carpeta] = dato
        _escribir(todos)
    return dato


def borrar(carpeta: str) -> bool:
    with _lock:
        todos = guardados()
        hubo = todos.pop(str(carpeta or "").strip(), None) is not None
        _escribir(todos)
    return hubo


def _escribir(todos: dict) -> None:
    if _demo():
        _demo_guardados.clear()
        _demo_guardados.update(todos)
        return
    ruta = _ruta()
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(todos, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ruta)
