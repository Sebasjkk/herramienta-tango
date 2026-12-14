"""
Convierte lo que leyo el OCR de un invoice real en un caso de prueba, sin datos de nadie.

Cada invoice que se carga en Importaciones deja, en la Herramienta del servidor, el PDF y lo que leyo
el OCR de Windows:  C:\\HerramientaSianco\\invoices\\<id>.ocr.json
Con ese archivo:

    python scripts/anonimizar_invoice.py C:\\HerramientaSianco\\invoices\\<id>.ocr.json tests/invoices/metco-aereo-1.json

Que queda y que se borra:
  - Se quedan los renglones de producto (SAP, descripcion, origen, posicion, PO, lote, cantidades, precios),
    el numero y la fecha del invoice y el total.
  - Se borra la cabecera (direcciones, nombres, telefonos, CUIT/Tax ID) y el pie (datos del banco, firmas),
    y cualquier palabra con @.
  - En el remito («Delivery Note») quedan solo los renglones con SAP.
Despues de anonimizar se vuelve a leer el invoice y tiene que dar EXACTAMENTE lo mismo que el original;
si no, no se guarda (algo que se borro hacia falta para leerlo).

Lo que queda como «esperado» es lo que hoy lee el programa. Abrí el PDF y revisá renglon por renglon: si
algo esta mal leido, corregilo en el .json (en "esperado") y poné "revisado": true. La prueba
(tests/test_invoices_reales.py) avisa si una version nueva lee distinto.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from herramienta_tango import invoice_ocr  # noqa: E402

CAMPOS_ITEM = ("sap", "cantidad", "unidad", "precio", "total", "po", "lote", "posicion", "origen")
_CABECERA = re.compile(r"invoice|proforma|date|number|delivery note|packing list", re.I)


def esperado(inv: dict) -> dict:
    """Lo que tiene que leer la prueba (sin descripciones: el OCR las lee con variaciones que no importan)."""
    return {"numero": inv.get("numero"), "fecha": inv.get("fecha"), "total": inv.get("total"), "formato": inv.get("formato"),
            "items": [{k: x.get(k) for k in CAMPOS_ITEM} for x in inv.get("items") or []]}


def _filas_con_y(pagina: dict) -> list[list[list]]:
    """Las palabras (x, y, texto) agrupadas en filas, como las agrupa invoice_ocr._filas."""
    tol = max(6.0, float(pagina.get("alto") or 2800) * 0.0045)
    filas: list[tuple[float, list]] = []
    for p in sorted(pagina.get("palabras") or [], key=lambda p: float(p[1])):
        if filas and abs(filas[-1][0] - float(p[1])) <= tol:
            filas[-1][1].append(p)
        else:
            filas.append((float(p[1]), [p]))
    return [f for _, f in filas]


def anonimizar_pagina(pagina: dict) -> dict:
    filas = _filas_con_y(pagina)
    texto = [" ".join(str(p[2]) for p in sorted(f, key=lambda p: float(p[0]))) for f in filas]
    es_remito = any(re.sub(r"[^a-z ]", "", t.lower()).strip() in ("delivery note", "packing list") for t in texto[:20])
    primer_item = next((i for i, t in enumerate(texto) if re.search(r"\b\d{7,8}\s*\(?\s*Plant\b", t)), None)
    fin = next((i for i, t in enumerate(texto) if re.match(r"\s*total items\b", t, re.I)), None)
    quedan = []
    for i, (f, t) in enumerate(zip(filas, texto)):
        if es_remito:
            ok = i < 20 and _CABECERA.search(t) or re.search(r"\b\d{7,8}\b", t)
        elif primer_item is None or i < primer_item:
            # cabecera: solo los titulos y la fila de abajo de «Invoice Number» (numero y fecha)
            ok = _CABECERA.search(t) or (i > 0 and re.search(r"invoice number", texto[i - 1], re.I))
        else:
            ok = fin is None or i <= fin           # renglones y el total; el pie (banco, firmas) no
        if ok:
            quedan.extend(p for p in f if "@" not in str(p[2]))
    return {"ancho": pagina.get("ancho"), "alto": pagina.get("alto"), "palabras": quedan}


def anonimizar(ocr: dict) -> dict:
    return {"paginas": [anonimizar_pagina(p) for p in ocr.get("paginas") or []]}


def main(origen: str, destino: str) -> int:
    ocr = json.loads(Path(origen).read_text(encoding="utf-8-sig"))
    antes = esperado(invoice_ocr.armar(ocr))
    anon = anonimizar(ocr)
    despues = esperado(invoice_ocr.armar(anon))
    if antes != despues:
        print("Anonimizado se lee distinto que el original: no se guardó.", file=sys.stderr)
        print(json.dumps({"original": antes, "anonimizado": despues}, ensure_ascii=False, indent=1), file=sys.stderr)
        return 1
    if not antes["items"]:
        print("No se leyó ningún renglón: no sirve como prueba.", file=sys.stderr)
        return 1
    caso = {"descripcion": Path(destino).stem, "revisado": False, "esperado": antes, "ocr": anon}
    Path(destino).parent.mkdir(parents=True, exist_ok=True)
    Path(destino).write_text(json.dumps(caso, ensure_ascii=False, indent=1), encoding="utf-8")
    quitadas = sum(len(p.get("palabras") or []) for p in ocr["paginas"]) - sum(len(p["palabras"]) for p in anon["paginas"])
    print(f"Guardado {destino}: {len(antes['items'])} renglones, invoice {antes['numero']}; se quitaron {quitadas} palabras.")
    print("Abrí el PDF y revisá «esperado»; si está bien, poné \"revisado\": true.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1], sys.argv[2]))
