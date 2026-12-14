"""
Cotizacion hecha por fuera de Tango (PDF con el formato de Sianco): la lee y la deja armada para cargar.

A veces el vendedor arma la cotizacion en su PC, con el mismo formato que la de Tango, y otra persona
la tiene que cargar despues. Este modulo lee ese PDF con el OCR de Windows (el mismo de los invoices,
invoice_ocr.ocr_pdf) y saca:

  Buenos Aires, 26 de octubre de 2026            <- fecha
  TECSPRAY S.R.L.                                <- cliente (el primer renglon despues de la fecha)
  Para: Claudio                                  <- contacto
  COTIZACION BA3208                              <- numero (queda como referencia)
  Plazo de entrega / Forma de pago / ...         <- condiciones (van a las notas)
  Validez de la oferta: 15 noviembre 2026        <- vigencia
  Moneda: Dolares ... / U$D                      <- moneda
  Item Cant. SAP Descripcion Precio Total        <- encabezado de los renglones
  1  2  1000313  14E208 O-RING ...  17,48  34,96 <- renglon (la cantidad puede traer la unidad: 7,26 KG)
  606,28                                         <- total
  Nota: FC $ con leyenda de ajuste NC o ND       <- observaciones (van al campo Observaciones de Tango)

Despues busca el cliente por nombre y cada articulo por su SAP (= codigo en Tango). Lo que no
encuentra queda igual, con un aviso, para que lo corrija quien la revisa antes de guardarla.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

from .duplicados import inhabilitado
from .invoice_ocr import _filas

MESES = {m: i for i, m in enumerate(("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                                     "septiembre", "octubre", "noviembre", "diciembre"), 1)}
MESES["setiembre"] = 9
UNIDADES = {"KG", "KGS", "LB", "LBS", "UN", "UNI", "U", "PC", "PCS", "EA", "M", "MT", "L", "G", "GR", "PAC", "SET", "ROL", "BOX"}
# Palabras que no son parte del nombre del cliente al compararlo con Tango
SOCIEDADES = {"SA", "SAS", "SRL", "SACI", "SAIC", "SAIYC", "SACIF", "SCA", "SH", "SC", "LTDA", "INC", "LLC", "DE", "Y", "LA", "EL", "LOS", "LAS"}
CONDICIONES = (("plazo de entrega", "Plazo de entrega"), ("lugar de entrega", "Lugar de entrega"),
               ("condiciones de entrega", "Condiciones de entrega"), ("forma de pago", "Forma de pago"),
               ("pedido", "Pedido"))


class CotizacionIlegible(Exception):
    pass


def _sin_acentos(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def _bajo(t: str) -> str:
    return _sin_acentos(t).lower()


def numero_es(t: str) -> list[float]:
    """Un numero escrito a la argentina (1.227,50 / 75,5 / 17,48). Devuelve las lecturas posibles: si el OCR
    confunde la coma con un punto ("17.48") queda ambiguo y se decide despues con la cuenta del renglon."""
    t = re.sub(r"\s", "", t or "").replace("−", "-").rstrip(".")
    if not re.fullmatch(r"-?[\d.,]*\d", t):
        return []
    if "," in t:
        ent, dec = t.rsplit(",", 1)
        if "," in ent:                       # 1,227,50: la ultima es la coma decimal
            ent = ent.replace(",", "")
        return [float(ent.replace(".", "") + "." + dec)]
    if t.count(".") > 1:                     # 1.227.50 (el OCR leyo la coma como punto) o 1.227.500
        a, b = t.rsplit(".", 1)
        return [float(a.replace(".", "") + "." + b)] if len(b) != 3 else [float(t.replace(".", ""))]
    if "." in t:
        a, b = t.split(".")
        puntos = [float(t)]                  # decimal con punto
        if len(b) == 3:
            puntos.append(float(a + b))      # miles con punto
        return puntos
    return [float(t)]


def _uno(t: str) -> float | None:
    v = numero_es(t)
    return v[0] if v else None


def fecha_es(texto: str) -> str | None:
    """'15 noviembre 2026', '8 de enero de 2027', '15/11/2026' -> '2026-11-15'."""
    t = _bajo(texto)
    m = re.search(r"(\d{1,2})\s*(?:de\s+)?([a-z]+)\s*(?:de\s+|del\s+)?(\d{4})", t)
    try:
        if m and m.group(2) in MESES:
            return date(int(m.group(3)), MESES[m.group(2)], int(m.group(1))).isoformat()
        m = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", t)
        if m:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
    except ValueError:
        return None
    return None


def _despues_de_dos_puntos(texto: str) -> str:
    return texto.split(":", 1)[1].strip() if ":" in texto else ""


def _es_sap(t: str) -> bool:
    return bool(re.fullmatch(r"[0-9A-Z][0-9A-Z-]{3,14}", t)) and any(c.isdigit() for c in t)


def _renglon(toks: list[str]) -> dict | None:
    """'1 7,26 KG 1018636 METCO 8234 47,00 341,22' -> el renglon; None si no tiene esa forma."""
    if len(toks) < 5 or not re.fullmatch(r"\d{1,3}", toks[0]):
        return None
    cantidades = numero_es(toks[1])
    if not cantidades:
        return None
    k = 2
    unidad = ""
    if k < len(toks) and toks[k].upper().strip(".") in UNIDADES:
        unidad, k = toks[k].upper().strip("."), k + 1
    if k >= len(toks) or not _es_sap(toks[k]):
        return None
    sap = toks[k]
    precios, totales = numero_es(toks[-2]), numero_es(toks[-1])
    if not precios or not totales:
        return None
    descripcion = " ".join(toks[k + 1:-2]).strip()
    # Entre las lecturas posibles, la que cierra la cuenta cantidad x precio = total
    mejor = None
    for c in cantidades:
        for p in precios:
            for t in totales:
                dif = abs(round(c * p, 2) - t)
                if mejor is None or dif < mejor[0]:
                    mejor = (dif, c, p, t)
    dif, cantidad, precio, total = mejor
    aviso = None
    if dif > max(0.02, total * 0.005):
        aviso = f"SAP {sap}: {_fmt(cantidad)} x {_fmt(precio)} no da {_fmt(total)} (revisá lo que leyó)."
    return {"item": int(toks[0]), "sap": sap, "descripcion": descripcion, "unidad": unidad,
            "cantidad": cantidad, "precio": precio, "total": total, "aviso": aviso}


def _fmt(n: float) -> str:
    return f"{n:,.2f}".replace(",", "x").replace(".", ",").replace("x", ".")


def armar(ocr: dict) -> dict:
    """Lo que dice el PDF, sin buscar nada en Tango (ver el formato arriba)."""
    filas = [[t for _, t in f] for pag in ocr.get("paginas") or [] for f in _filas(pag)]
    textos = [" ".join(f) for f in filas]
    r: dict = {"numero": None, "fecha": None, "cliente": "", "contacto": "", "vigencia": None, "moneda": None,
               "condiciones": [], "observaciones": "", "renglones": [], "total": None, "avisos": []}
    i_fecha = next((i for i, t in enumerate(textos) if re.search(r",\s*\d{1,2}\s+de\s+\w+\s+de\s+\d{4}", _bajo(t))), None)
    if i_fecha is not None:
        r["fecha"] = fecha_es(textos[i_fecha])
        # el cliente es el primer renglon despues de la fecha (los siguientes son la direccion)
        r["cliente"] = next((t for t in textos[i_fecha + 1:i_fecha + 4] if t and not _bajo(t).startswith("para")), "")

    en_renglones = False
    for toks, t in zip(filas, textos):
        b = _bajo(t)
        m = re.search(r"cotizaci[o0]n\s*:?\s*([a-z]{0,3}\s?-?\d{3,8})\b", b)
        if m and not r["numero"]:
            r["numero"] = re.sub(r"[\s-]", "", m.group(1)).upper()
        if b.startswith("para:") or b.startswith("para "):
            r["contacto"] = _despues_de_dos_puntos(t) or t[4:].strip()
        elif b.startswith("validez"):
            r["vigencia"] = fecha_es(t)
        elif b.startswith("moneda"):
            valor = _bajo(_despues_de_dos_puntos(t))
            r["moneda"] = "US$" if re.search(r"dolar|usd|u\$s|u\$d|us\$|u\$", valor) else "$"
        elif b.startswith("nota") and ":" in t:
            r["observaciones"] = _despues_de_dos_puntos(t)
        elif "precios" in b and "iva" in b:
            r["condiciones"].append(t.strip())
        else:
            for clave, nombre in CONDICIONES:
                if b.startswith(clave) and ":" in t:
                    r["condiciones"].append(f"{nombre}: {_despues_de_dos_puntos(t)}")
                    break
        if "sap" in b and "descrip" in b:
            en_renglones = True
            continue
        if not en_renglones:
            continue
        ren = _renglon(toks)
        if ren:
            aviso = ren.pop("aviso")
            if aviso:
                r["avisos"].append(f"Renglón {ren['item']}: {aviso}")
            r["renglones"].append(ren)
        elif r["renglones"] and len(toks) == 1 and _uno(toks[0]) is not None and r["total"] is None:
            r["total"] = _uno(toks[0])
    if not r["renglones"]:
        raise CotizacionIlegible("No encontré los renglones de la cotización (Item, Cant., SAP, Descripción, Precio). "
                                 "¿Es una cotización con el formato de Sianco?")
    suma = round(sum(x["total"] for x in r["renglones"]), 2)
    r["suma"] = suma
    if r["total"] is not None and abs(r["total"] - suma) > 0.05:
        r["avisos"].append(f"La suma de los renglones ({_fmt(suma)}) no coincide con el total del PDF ({_fmt(r['total'])}): "
                           "puede faltar algún renglón.")
    if not r["cliente"]:
        r["avisos"].append("No encontré el nombre del cliente.")
    return r


# ------------------------------------------------------------------ buscar en Tango
def _palabras_nombre(t: str) -> list[str]:
    t = re.sub(r"[^A-Z0-9 ]", " ", _sin_acentos(t).upper().replace(".", ""))
    return [p for p in t.split() if p not in SOCIEDADES]


def buscar_cliente(nombre: str, clientes: list) -> tuple[object | None, list]:
    """(el cliente, si hay uno solo que coincide; los parecidos, para elegir). Compara sin S.A./S.R.L., puntos ni acentos."""
    buscado = _palabras_nombre(nombre)
    if not buscado:
        return None, []
    clave = " ".join(buscado)
    puntajes = []
    for c in clientes:
        if getattr(c, "habilitado", True) is False:
            continue
        suyo = _palabras_nombre(c.razon_social or "")
        if not suyo:
            continue
        if " ".join(suyo) == clave:
            puntajes.append((1.0, c))
            continue
        comunes = len(set(buscado) & set(suyo))
        if comunes:
            puntajes.append((comunes / max(len(set(buscado)), len(set(suyo))), c))
    puntajes.sort(key=lambda p: -p[0])
    exactos = [c for p, c in puntajes if p == 1.0]
    if len(exactos) == 1:
        return exactos[0], []
    if len(puntajes) == 1 and puntajes[0][0] >= 0.5:
        return puntajes[0][1], []
    if len(puntajes) >= 2 and puntajes[0][0] >= 0.5 and puntajes[0][0] > puntajes[1][0] + 0.2:
        return puntajes[0][1], []
    return None, [c for p, c in puntajes[:5] if p >= 0.3]


def para_cargar(leida: dict, servicio) -> dict:
    """Lo leido, como lo espera el formulario de «Para cargar en Tango» (cotizaciones_para_cargar.py)."""
    avisos = list(leida["avisos"])
    try:
        clientes = servicio.clientes()[0]
        # sin los inhabilitados (los duplicados con «NO USAR»)
        todos = [a for a in servicio.articulos()[0] if not inhabilitado(getattr(a, "perfil", ""), a.descripcion or "")]
        articulos = {a.codigo.upper(): a for a in todos}
        # En Tango hay codigos con ceros adelante (0001056405) y el PDF trae el SAP sin ellos (1056405)
        sin_ceros: dict[str, list] = {}
        for a in todos:
            sin_ceros.setdefault(a.codigo.upper().lstrip("0"), []).append(a)
    except Exception as e:      # sin Tango: se arma igual, sin codigos
        clientes, articulos, sin_ceros = [], None, {}
        avisos.append(f"No pude consultar Tango ({e}): elegí el cliente y los artículos a mano.")
    cli = {"codigo": "", "nombre": leida["cliente"]}
    if clientes:
        c, parecidos = buscar_cliente(leida["cliente"], clientes)
        if c:
            cli = {"codigo": c.codigo, "nombre": c.razon_social or c.codigo}
        elif leida["cliente"]:
            avisos.append(f"No encontré «{leida['cliente']}» en los clientes de Tango"
                          + (": ¿es " + " o ".join(f"{p.razon_social} ({p.codigo})" for p in parecidos[:3]) + "?" if parecidos else
                             ": elegilo en el formulario, o queda como cliente nuevo."))
    renglones = []
    for x in leida["renglones"]:
        a = None
        if articulos is not None:
            a = articulos.get(x["sap"].upper())
            if not a:
                parecidos = sin_ceros.get(x["sap"].upper().lstrip("0"), [])
                if len(parecidos) == 1:
                    a = parecidos[0]
                elif parecidos:
                    avisos.append(f"Renglón {x['item']}: el SAP {x['sap']} está en Tango como "
                                  + " y ".join(p.codigo for p in parecidos) + ": elegí cuál.")
                else:
                    avisos.append(f"Renglón {x['item']}: el SAP {x['sap']} no está en Tango (queda sin código).")
        renglones.append({"codigo": a.codigo if a else "",
                          "descripcion": a.descripcion if a else f"{x['sap']} {x['descripcion']}".strip(),
                          "cantidad": x["cantidad"], "precio": x["precio"], "bonificacion": 0})
    notas = []
    if leida["numero"]:
        notas.append(f"Cotización {leida['numero']} hecha fuera de Tango"
                     + (f" el {date.fromisoformat(leida['fecha']).strftime('%d/%m/%Y')}" if leida["fecha"] else "") + ".")
    if leida["contacto"]:
        notas.append(f"Para: {leida['contacto']}")
    notas += leida["condiciones"]
    if leida["moneda"] is None:
        avisos.append("No encontré la moneda: revisala.")
    if leida["vigencia"] and leida["vigencia"] < date.today().isoformat():
        avisos.append(f"La validez de la oferta ya venció ({date.fromisoformat(leida['vigencia']).strftime('%d/%m/%Y')}).")
    return {"cliente": cli, "moneda": leida["moneda"] or "$", "vigencia": leida["vigencia"],
            "orden_compra": leida["numero"] or "", "observaciones": leida.get("observaciones") or "", "notas": "\n".join(notas), "renglones": renglones,
            "total_pdf": leida["total"] if leida["total"] is not None else leida["suma"], "avisos": avisos}


def leer(contenido: bytes, servicio) -> dict:
    from .invoice_ocr import InvoiceIlegible, ocr_pdf
    try:
        ocr = ocr_pdf(contenido)
    except InvoiceIlegible as e:
        raise CotizacionIlegible(str(e)) from None
    return para_cargar(armar(ocr), servicio)


def demo(servicio) -> dict:
    """Modo demo (sin OCR de Windows): una cotizacion inventada con clientes y articulos de la demo."""
    cli = servicio.clientes()[0][0]
    renglones = []
    for k, a in enumerate(servicio.articulos()[0][:3], 1):
        renglones.append({"item": k, "sap": a.codigo, "descripcion": a.descripcion, "unidad": "", "cantidad": 2.0 * k,
                          "precio": 17.5 * k, "total": round(35.0 * k * k, 2)})
    suma = round(sum(r["total"] for r in renglones), 2)
    return {"numero": "BA3208", "fecha": "2026-10-26", "cliente": cli.razon_social, "contacto": "Claudio",
            "vigencia": "2027-01-15", "moneda": "US$", "condiciones": ["Plazo de entrega: Inmediata", "Forma de pago: echeq 30 días FF."],
            "renglones": renglones, "total": suma, "suma": suma, "avisos": []}
