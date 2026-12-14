"""
Control del invoice del proveedor contra lo cargado en Tango, y lo cargado en Costos de cada carpeta.
Lo usan el tablero de Importaciones (tablero_importaciones.py: etapas y que falta) y Costos.

Entradas (todas ya leidas; este modulo no consulta nada):
  datos      importaciones.armar(): carpetas con renglones, despachos y embarques
  invoices   invoice_ocr.guardados(): {id_carpeta: [invoices leidos]}
  calculos   costos.registro().todos(): calculos de costo (None si no se pudieron leer)
  dhl        dhl.seguimiento(): {"carpetas": {id_carpeta: [envio]}, ...} (None sin datos de DHL)
  unidades   {codigo: unidad de stock de Tango} para saber en que unidad compra Tango

El invoice:
  - Una carpeta puede tener varios invoices (un pedido que viene en varios embarques): se suman.
  - Un SAP puede venir en varios renglones (lotes distintos): se suman.
  - Cada renglon dice su PO; la PO es el numero corto de la carpeta (PO 0980 = carpeta 980). Si el
    renglon es de otra carpeta, se compara con esa (un invoice puede traer cosas de dos POs).
  - El mismo invoice cargado en dos carpetas se cuenta una sola vez (el ultimo que se cargo).
  - Unidades: si el invoice esta en LB y Tango compra en KG (o al reves) se convierte antes de comparar.
"""

from __future__ import annotations

import datetime
import re
from collections import defaultdict

EPS = 0.0001
LIBRA_KG = 0.45359237
ORDEN_DHL = ["preparando", "en_viaje", "llego", "liberado", "entregado"]
# Diferencia de precio que se tolera: medio por ciento (o un centavo)
TOLERANCIA_PRECIO = 0.005


# ------------------------------------------------------------------ utilidades
def _txt(v) -> str:
    return "" if v is None else str(v).strip()


def sin_ceros(v) -> str:
    t = _txt(v)
    return t.lstrip("0") or ("0" if t else "")


def norm_ref(v) -> str:
    """'PO 0980' -> '980'; 'BA 3199' -> 'BA3199' (sin espacios, guiones ni ceros adelante)."""
    t = re.sub(r"[^0-9A-Z]", "", _txt(v).upper())
    t = re.sub(r"^PO", "", t)
    return t.lstrip("0")


def fecha_ar(iso) -> str:
    """'2026-11-30' -> '30/11/2026'."""
    t = _txt(iso)[:10]
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", t)
    return f"{int(m.group(3))}/{int(m.group(2))}/{m.group(1)}" if m else t


def _num(n: float) -> str:
    """Numero corto para los textos: 40, 18,14, 1.912,8."""
    if n is None:
        return "?"
    if abs(n - round(n)) < 0.005:
        return f"{round(n):,}".replace(",", ".")
    return f"{n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".").rstrip("0").rstrip(",")


def _precio(n: float) -> str:
    return f"{n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if n is not None else "?"


def _plural(n: int, uno: str, varios: str) -> str:
    return f"{_num(n)} {uno if n == 1 else varios}"


# ------------------------------------------------------------------ unidades
_UNIDADES = {
    "KG": ("KG", "KGS", "KILO", "KILOS", "KILOGRAMO", "KILOGRAMOS"),
    "LB": ("LB", "LBS", "LIBRA", "LIBRAS"),
    "G": ("G", "GR", "GRS", "GRAMO", "GRAMOS"),
    "UN": ("PC", "PCS", "UN", "UNI", "UNID", "UNIDAD", "UNIDADES", "EA", "U", "PZA", "PIEZA", "PIEZAS"),
}
_MASA = {"KG": 1.0, "LB": LIBRA_KG, "G": 0.001}


def unidad(u) -> str | None:
    """La unidad con un solo nombre: KG, LB, G, UN; otra tal cual; None si no hay."""
    t = re.sub(r"[^A-Z]", "", _txt(u).upper())
    if not t:
        return None
    return next((k for k, v in _UNIDADES.items() if t in v), t)


def unidad_compra(equivalencia, unidad_stock) -> str | None:
    """En que unidad compra Tango ese renglon: la de stock (equivalencia 1) o LB/KG si la equivalencia es la de
    libras a kilos. None si no se sabe (equivalencias de cajas, packs...)."""
    us = unidad(unidad_stock)
    eq = float(equivalencia or 1)
    if us is None:
        return None
    if abs(eq - 1) < 0.001:
        return us
    if us == "KG" and abs(eq - LIBRA_KG) < 0.002:
        return "LB"
    if us == "LB" and abs(eq - 1 / LIBRA_KG) < 0.01:
        return "KG"
    return None


def factor(desde: str | None, hacia: str | None) -> float | None:
    """Por cuanto multiplicar una cantidad en «desde» para tenerla en «hacia». None si no se puede."""
    if not desde or not hacia or desde == hacia:
        return 1.0
    if desde in _MASA and hacia in _MASA:
        return _MASA[desde] / _MASA[hacia]
    return None


# ------------------------------------------------------------------ invoices: a que carpeta va cada renglon
_PO_EN_TEXTO = re.compile(r"\bPO\s*[-:#Nº°.]*\s*(\d{2,6})\b", re.I)


def _indice_po(carpetas: list[dict]) -> dict[str, str]:
    """PO -> id de carpeta. La PO es el numero corto; tambien vale «PO 980» escrito en la referencia."""
    por_corto = {norm_ref(c.get("corto")): c["id"] for c in carpetas if c.get("corto")}
    por_ref: dict[str, set] = defaultdict(set)
    for c in carpetas:
        for m in _PO_EN_TEXTO.finditer(_txt(c.get("referencia"))):
            por_ref[norm_ref(m.group(1))].add(c["id"])
    out = dict(por_corto)
    for po, ids in por_ref.items():
        if po not in out and len(ids) == 1:
            out[po] = next(iter(ids))
    return out


def _numero_inv(n) -> str:
    return re.sub(r"\D", "", _txt(n)).lstrip("0")


def repartir(carpetas: list[dict], invoices: dict[str, list[dict]]) -> dict:
    """Los renglones de todos los invoices, repartidos por carpeta segun su PO.
    -> {"por_carpeta": {id: {"invoices": [...], "items": [...]}}, "duplicados": [...]}"""
    ids = {c["id"] for c in carpetas}
    corto = {c["id"]: c.get("corto") or c["id"] for c in carpetas}
    indice = _indice_po(carpetas)
    # el mismo invoice en dos carpetas: vale el ultimo que se cargo
    todos = [(idc, inv) for idc, lista in (invoices or {}).items() for inv in lista or []]
    todos.sort(key=lambda x: _txt(x[1].get("cargado")), reverse=True)
    vistos: dict[str, str] = {}
    duplicados = []
    por: dict[str, dict] = defaultdict(lambda: {"invoices": [], "items": []})
    for idc, inv in todos:
        n = _numero_inv(inv.get("numero"))
        meta = {k: inv.get(k) for k in ("id", "numero", "fecha", "total", "suma", "archivo", "cargado", "cargado_por",
                                        "con_pdf", "avisos", "formato")}
        meta["avisos"] = list(meta.get("avisos") or [])
        meta["renglones"] = len(inv.get("items") or [])
        meta["pos"] = sorted({norm_ref(x.get("po")) for x in inv.get("items") or [] if x.get("po")}, key=lambda p: (len(p), p))
        meta["cargado_en"] = idc
        if n and n in vistos and vistos[n] != idc:
            duplicados.append({"numero": inv.get("numero"), "carpetas": [vistos[n], idc]})
            meta["duplicado_de"] = vistos[n]
            meta["avisos"].append(f"Este invoice también está cargado en la carpeta {corto.get(vistos[n], vistos[n])}: "
                                  "se cuenta allá. Borralo de una de las dos.")
            por[idc]["invoices"].append(meta)
            continue
        if n:
            vistos[n] = idc
        otras: dict[str, int] = defaultdict(int)
        for x in inv.get("items") or []:
            po = norm_ref(x.get("po"))
            destino = indice.get(po) if po else None
            item = {**x, "invoice": inv.get("numero"), "invoice_id": inv.get("id"), "cargado_en": idc}
            if po and destino is None:
                item["po_desconocida"] = True
            if destino and destino != idc:
                otras[destino] += 1
            por[destino or idc]["items"].append(item)
        meta["en_otras_carpetas"] = {corto.get(d, d): k for d, k in otras.items()}
        por[idc]["invoices"].append(meta)
        for d in otras:                      # en la otra carpeta se ve de donde vienen esos renglones
            por[d]["invoices"].append({**meta, "de_otra_carpeta": True, "renglones": otras[d], "en_otras_carpetas": {}})
    for v in por.values():
        v["invoices"].sort(key=lambda m: _txt(m.get("cargado")))
    return {"por_carpeta": {k: v for k, v in por.items() if k in ids or v["items"] or v["invoices"]}, "duplicados": duplicados}


# ------------------------------------------------------------------ invoice contra la carpeta
def comparar(carpeta: dict, items: list[dict], unidades: dict | None = None) -> dict:
    """Los renglones del invoice (ya repartidos a esta carpeta) contra los renglones de la carpeta en Tango."""
    unidades = {sin_ceros(k): v for k, v in (unidades or {}).items()}
    tango: dict[str, dict] = {}
    for r in carpeta.get("renglones") or []:
        k = sin_ceros(r.get("codigo"))
        t = tango.setdefault(k, {"codigo": r.get("codigo"), "pedido": 0.0, "facturado": 0.0, "monto": 0.0,
                                 "precios": set(), "equivalencia": r.get("equivalencia") or 1.0, "renglones": 0})
        t["pedido"] += float(r.get("pedido") or 0)
        t["facturado"] += float(r.get("facturado") or 0)
        t["monto"] += float(r.get("pedido") or 0) * float(r.get("precio") or 0)
        if r.get("precio"):
            t["precios"].add(round(float(r["precio"]), 4))
        t["renglones"] += 1
    por_inv: dict[str, list[dict]] = {}
    for x in items:
        por_inv.setdefault(sin_ceros(x.get("sap")), []).append(x)

    filas = []
    for k, its in por_inv.items():
        problemas, notas = [], []
        ilegible = any(x.get("cantidad") is None or x.get("precio") is None for x in its)
        unidades_inv = [unidad(x.get("unidad")) for x in its if unidad(x.get("unidad"))]
        u_inv = unidades_inv[0] if unidades_inv else None
        if len(set(unidades_inv)) > 1:
            problemas.append("Los renglones del invoice vienen en unidades distintas: " + ", ".join(sorted(set(unidades_inv))))
        cant = sum(float(x["cantidad"]) for x in its if x.get("cantidad") is not None)
        total = sum(float(x["total"]) if x.get("total") is not None else float(x.get("cantidad") or 0) * float(x.get("precio") or 0)
                    for x in its)
        precio = round(total / cant, 4) if cant > EPS else next((x.get("precio") for x in its if x.get("precio") is not None), None)
        lotes = [x.get("lote") for x in its if x.get("lote")]
        inv = {"cantidad": round(cant, 4) if cant > EPS else None, "unidad": u_inv, "precio": precio, "total": round(total, 2),
               "lotes": list(dict.fromkeys(lotes)), "renglones": len(its),
               "posicion": next((x.get("posicion") for x in its if x.get("posicion")), None),
               "origen": next((x.get("origen") for x in its if x.get("origen")), None),
               "pos": sorted({_txt(x.get("po")) for x in its if x.get("po")}),
               "invoices": list(dict.fromkeys(_txt(x.get("invoice")) for x in its if x.get("invoice"))),
               "descripcion": next((x.get("descripcion") for x in its if x.get("descripcion")), "")}
        if len(its) > 1:
            notas.append(f"Viene en {len(its)} renglones" + (f" (lotes {', '.join(inv['lotes'])})" if len(inv["lotes"]) > 1 else "")
                         + (f" de {len(inv['invoices'])} invoices" if len(inv["invoices"]) > 1 else "") + ": se sumaron.")
        if any(x.get("po_desconocida") for x in its):
            notas.append(f"PO {', '.join(inv['pos'])}: no encontré una carpeta con ese número; se compara con esta.")
        if any(x.get("cargado_en") and x["cargado_en"] != carpeta.get("id") for x in its):
            notas.append("Vino en un invoice cargado en otra carpeta (la PO es de esta).")
        t = tango.get(k)
        fila = {"codigo": t["codigo"] if t else its[0].get("sap"), "invoice": inv, "tango": None, "problemas": problemas, "notas": notas}
        if t is None:
            problemas.append("No está en la carpeta")
            estado = "no_esta"
        else:
            eq = float(t["equivalencia"] or 1)
            uc = unidad_compra(eq, unidades.get(k))
            precio_t = round(t["monto"] / t["pedido"], 4) if t["pedido"] > EPS else (max(t["precios"]) if t["precios"] else 0.0)
            fila["tango"] = {"pedido": round(t["pedido"], 4), "facturado": round(t["facturado"], 4), "precio": precio_t,
                             "equivalencia": eq, "unidad_compra": uc}
            f = factor(u_inv, uc)
            if f is None:
                problemas.append(f"Unidad distinta: el invoice está en {u_inv} y Tango compra en {uc}")
            elif abs(f - 1) > EPS:
                notas.append(f"El invoice está en {u_inv} y Tango compra en {uc}: se pasó a {uc} para comparar.")
            if len(t["precios"]) > 1:
                notas.append(f"En la carpeta está en {t['renglones']} renglones con precios distintos: se usa el promedio.")
            parcial = False
            if f is not None:
                cant_c = cant * f if cant > EPS else None
                precio_c = precio / f if precio is not None else None
                fila["comparado"] = {"cantidad": round(cant_c, 4) if cant_c is not None else None,
                                     "precio": round(precio_c, 4) if precio_c is not None else None, "unidad": uc or u_inv}
                if precio_c is not None and precio_t > 0 and abs(precio_c - precio_t) > max(0.011, precio_t * TOLERANCIA_PRECIO):
                    problemas.append(f"Precio: invoice {_precio(precio_c)}, en Tango {_precio(precio_t)}")
                if cant_c is not None:
                    tol = max(EPS, t["pedido"] * 0.0005)
                    if cant_c > t["pedido"] + tol:
                        problemas.append(f"Cantidad: el invoice trae {_num(cant_c)} y en Tango se pidió {_num(t['pedido'])}")
                    elif t["facturado"] > EPS and cant_c > t["facturado"] + tol:
                        problemas.append(f"En Tango figura facturado {_num(t['facturado'])} y el invoice trae {_num(cant_c)}: "
                                         "falta cargar parte de la factura en la carpeta")
                    elif cant_c < t["pedido"] - tol:
                        parcial = True
                        notas.append(f"Vino {_num(cant_c)} de {_num(t['pedido'])} pedidos.")
            estado = "diferencia" if problemas else "parcial" if parcial else "ok"
        if ilegible:
            problemas.append("No se pudo leer bien: revisalo en el PDF")
            estado = "diferencia" if estado != "no_esta" else estado
        fila["estado"] = estado
        filas.append(fila)
    faltan = [{"codigo": t["codigo"], "pedido": round(t["pedido"], 4), "precio": round(t["monto"] / t["pedido"], 4) if t["pedido"] > EPS else 0.0}
              for k, t in tango.items() if k not in por_inv]
    return {"filas": filas, "faltan": faltan}


def control_invoice(carpeta: dict, reparto: dict | None, unidades: dict | None = None) -> dict | None:
    """El control completo de la carpeta (None si no tiene ningun invoice)."""
    if not reparto or (not reparto.get("items") and not reparto.get("invoices")):
        return None
    cmp = comparar(carpeta, reparto.get("items") or [], unidades)
    mal = [f for f in cmp["filas"] if f["problemas"]]
    avisos = [a for m in reparto.get("invoices") or [] if not m.get("de_otra_carpeta") for a in m.get("avisos") or []]
    parcial = bool(cmp["faltan"]) or any(f["estado"] == "parcial" for f in cmp["filas"])
    if mal:
        texto = "Invoice: " + _plural(len(mal), "diferencia", "diferencias") + " con Tango"
    elif avisos:
        texto = "Invoice: " + _plural(len(avisos), "aviso", "avisos") + " al leerlo"
    elif parcial:
        texto = "Invoice: coincide (llegó una parte)"
    else:
        texto = "Invoice: coincide con Tango"
    return {"invoices": reparto.get("invoices") or [], **cmp, "diferencias": len(mal), "avisos": avisos,
            "mal": bool(mal or avisos), "parcial": parcial, "texto": texto}


# ------------------------------------------------------------------ costos y DHL de la carpeta
def calculos_de(c: dict, calculos: list[dict] | None) -> list[dict] | None:
    if calculos is None:
        return None
    return [k for k in calculos if (k.get("carpeta") and k["carpeta"] == c["id"])
            or (not k.get("carpeta") and sin_ceros(k.get("carpeta_corto")) == c.get("corto"))]


def envio_de(c: dict, dhl: dict | None) -> dict | None:
    """El envio mas avanzado de la carpeta segun DHL (si tiene varias guias)."""
    envios = ((dhl or {}).get("carpetas") or {}).get(c["id"]) or []
    ok = [x for x in envios if x.get("ok") and x.get("etapa") in ORDEN_DHL]
    return max(ok, key=lambda x: ORDEN_DHL.index(x["etapa"])) if ok else None


# ------------------------------------------------------------------ todo junto
def controlar(datos: dict, invoices: dict | None = None, calculos: list[dict] | None = None, dhl: dict | None = None,
              unidades: dict | None = None, hoy: datetime.date | None = None, costos_error: bool = False) -> dict:
    """Las carpetas con el control del invoice y lo cargado en Costos."""
    carpetas = datos.get("carpetas") or []
    reparto = repartir(carpetas, invoices or {})
    salida = []
    for c in carpetas:
        inv = control_invoice(c, reparto["por_carpeta"].get(c["id"]), unidades)
        calcs = [{k: x.get(k) for k in ("id", "referencia", "completo", "pendientes", "fecha")} for x in calculos_de(c, calculos) or []]
        salida.append({**c, "invoice": inv, "costos": calcs})
    return {"carpetas": salida, "proveedores": datos.get("proveedores") or [],
            "dias_sin_movimiento": datos.get("dias_sin_movimiento"), "invoices_duplicados": reparto["duplicados"],
            "costos_error": costos_error, "dhl": dhl is not None}


# ------------------------------------------------------------------ para Costos
def para_costo(datos: dict, invoices: dict, id_carpeta: str, unidades: dict | None = None,
               derechos_por_posicion: dict | None = None) -> dict:
    """Para empezar el calculo de costo de una carpeta: sus invoices y, de cada uno, los renglones
    que son de esta carpeta (por la PO), listos para Costos."""
    carpetas = datos.get("carpetas") or []
    c = next((x for x in carpetas if x["id"] == id_carpeta), None)
    if c is None:
        raise ValueError("No encontré esa carpeta en Tango.")
    rep = repartir(carpetas, invoices or {})["por_carpeta"].get(id_carpeta) or {"invoices": [], "items": []}
    salida = []
    for m in rep["invoices"]:
        if m.get("duplicado_de"):
            continue
        items = [x for x in rep["items"] if x.get("invoice_id") == m["id"]]
        if items:
            salida.append({**{k: m.get(k) for k in ("id", "numero", "fecha", "total", "archivo", "de_otra_carpeta")},
                           "renglones": renglones_costo(c, items, unidades, derechos_por_posicion)})
    return {"carpeta": id_carpeta, "invoices": salida}


def renglones_costo(carpeta: dict, items: list[dict], unidades: dict | None = None,
                    derechos_por_posicion: dict | None = None) -> list[dict]:
    """Los renglones de un invoice listos para un calculo de Costos: codigo, cantidad y precio en la unidad
    de compra de Tango, posicion arancelaria y derechos (los de la ultima vez para esa posicion)."""
    dpp = {re.sub(r"\D", "", k): v for k, v in (derechos_por_posicion or {}).items()}
    cmp = comparar(carpeta, items, unidades)
    out = []
    for f in cmp["filas"]:
        inv, t, c = f["invoice"], f.get("tango"), f.get("comparado") or {}
        pos = inv.get("posicion") or ""
        cant = c.get("cantidad") if c.get("cantidad") is not None else inv.get("cantidad")
        precio = c.get("precio") if c.get("precio") is not None else inv.get("precio")
        out.append({"codigo": f["codigo"], "descripcion": inv.get("descripcion") or "", "cantidad": cant, "precio": precio,
                    "equivalencia": (t or {}).get("equivalencia") or 1.0, "posicion": pos,
                    "derechos": dpp.get(re.sub(r"\D", "", pos)), "en_carpeta": t is not None,
                    "lotes": inv.get("lotes") or []})
    return out
