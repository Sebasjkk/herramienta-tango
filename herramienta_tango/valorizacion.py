"""
Valorizacion del stock: cuanta plata hay en el deposito 1 (CENTRAL), en dolares, al costo.

No escribe nada en Tango. Lee la base (solo lectura, con base_tango) y calcula igual que la
Simulacion de Generacion de costos de importacion (verificado el 11/11/2026 contra las
carpetas 862 y 979):

  Costo de una partida que vino por despacho =
      precio de la factura de importacion (gasto PRE de la carpeta, CPA71) / cantidad facturada (CPA66,
      pasada a unidad de stock con CAN_EQUIVA)
    + gastos de despacho cargados en Tango (los demas gastos de CPA71, ya repartidos por Tango
      a cada partida-articulo en CPA74) / cantidad que entro por ese despacho (STA10.CANT_DESPA)
  Todo en dolares: un gasto en pesos (MON_CTE verdadero) se divide por su cotizacion.

El valor principal es como la planilla de inventario: cada renglon (articulo + partida) con saldo
en Central, al ULTIMO costo de ingreso del articulo. Por renglon se usa, en este orden:
  "cargado":  el ultimo costo de ingreso calculado en la Herramienta (pantalla Costos, igual que
              la planilla de movimiento de inventarios).
  "carpeta":  el costo de la carpeta de la partida en Tango, si tiene gastos de despacho cargados.
  "tango":    el costo que ya tiene grabado la partida en Tango (COSTO_EX), si es mayor a cero
              (por ejemplo, un ajuste valorizado AJV).
  "estimado": el precio de la factura (de la carpeta de la partida o de la ultima importacion del
              articulo) por el coeficiente de esa carpeta en Costos o, si no lo tiene, el tipico
              (la mediana de las carpetas calculadas). Con solo el precio de la factura (sin flete ni
              derechos) el total quedaba corto.
  "ultima":   (solo si todavia no hay ningun costo calculado) el precio de la factura, sin gastos.
  "sin":      sin costo. Se muestra aparte; no suma.

Alternativas (para comparar, en el resumen y en cada renglon):
  por partida: el costo de la carpeta de cada partida (el criterio anterior de esta pantalla).
  sin doble:   sin contar el flete dos veces ni cobrar derechos sobre los gastos.

Fuera del total: saldos negativos, el articulo INSUMOS y los articulos que no llevan partidas
(se listan con un valor estimado, aparte).
"""

from __future__ import annotations

from collections import defaultdict

from .importaciones import _campo, _num, _txt, numero_corto

DEPOSITO = "1"
EXCLUIDOS = {"INSUMOS"}
VERIFICAR_COSTO = 2000.0      # costo unitario en USD desde el que conviene ver que exista
VERIFICAR_VALOR = 10000.0     # valor del renglon en USD desde el que conviene ver que exista
EPS = 0.000001

ORIGENES = {
    "cargado": "Último costo de ingreso (Costos)",
    "carpeta": "Carpeta en Tango, con gastos",
    "tango": "Costo grabado en Tango",
    "estimado": "Estimado: precio × coeficiente",
    "ultima": "Última importación, sin gastos",
    "sin": "Sin costo",
}


def _lista(datos: dict, k: str) -> list:
    v = datos.get(k)
    return [] if v is None else (v if isinstance(v, list) else [v])


def _en_pesos(v) -> bool:
    """MON_CTE: verdadero = moneda corriente (pesos); falso = moneda extranjera."""
    if isinstance(v, bool):
        return v
    return _txt(v).upper() in ("TRUE", "S", "SI", "1", "T")


def _usd(importe: float, mon_cte, cotizacion: float) -> float | None:
    if _en_pesos(mon_cte):
        return importe / cotizacion if cotizacion > EPS else None
    return importe


def _dep(v) -> str:
    return _txt(v).lstrip("0") or _txt(v)


def calcular(datos: dict, cargados: dict | None = None) -> dict:
    """De las filas leidas de la base al detalle valorizado y los resumenes.
    cargados: lo de costos.para_valorizar (costos de ingreso calculados en la Herramienta)."""
    from .costos import codigo_sin_ceros
    cargados = cargados or {}
    por_carpeta = cargados.get("por_carpeta") or {}
    ultimo = cargados.get("ultimo") or {}
    ultimo_real = cargados.get("ultimo_real") or {}
    ultimo_ref = cargados.get("ultimo_ref") or {}
    coef_carpeta = cargados.get("coef_carpeta") or {}
    coef_tipico = cargados.get("coef_tipico")
    descripciones = {_txt(a.get("COD_ARTICU")): _txt(a.get("DESCRIPCIO")) for a in _lista(datos, "articulos")}
    partidas = {}
    for p in _lista(datos, "partidas"):
        partidas[_txt(p.get("ID_STA08"))] = {
            "partida": _txt(p.get("N_PARTIDA")), "despacho": _txt(p.get("N_DESPACHO")),
            "carpeta": _txt(p.get("ID_CARPETA")), "fecha": _txt(p.get("FECHA"))[:10] or None,
        }

    # --- precio de factura (PRE) por carpeta y articulo, en USD por unidad de stock
    #     (la cantidad facturada esta en la unidad de compra: por la equivalencia pasa a la de stock,
    #     igual que en Importaciones; ej. comprado en libras y stock en kilos)
    facturado: dict[tuple, float] = defaultdict(float)
    for r in _lista(datos, "renglones"):
        facturado[(_txt(r.get("ID_CARPETA")), _txt(r.get("COD_ARTICU")))] += _num(r.get("CANT_FACTU")) * (_num(r.get("CAN_EQUIVA")) or 1.0)
    pre: dict[tuple, float] = defaultdict(float)
    gastos_usd: dict[str, tuple[float, float]] = {}       # ID_DISTRIB -> (importe original, importe USD)
    for g in _lista(datos, "gastos"):
        importe = _num(_campo(g, "IMPORTE"))
        usd = _usd(importe, _campo(g, "MON_CTE"), _num(_campo(g, "COTIZACION")))
        if usd is None:
            continue
        if _txt(_campo(g, "COD_GASTO")).upper() == "PRE":
            pre[(_txt(g.get("ID_CARPETA")), _txt(g.get("COD_ARTICU")))] += usd
        else:
            idd = _txt(_campo(g, "ID_DISTRIB"))
            if idd:
                o, u = gastos_usd.get(idd, (0.0, 0.0))
                gastos_usd[idd] = (o + importe, u + usd)
    costo_pre = {k: v / facturado[k] for k, v in pre.items() if facturado.get(k, 0) > EPS}

    # --- gastos de despacho repartidos por Tango a cada partida-articulo (CPA74), en USD
    des: dict[tuple, float] = defaultdict(float)
    for d in _lista(datos, "distribucion"):
        o_u = gastos_usd.get(_txt(_campo(d, "ID_DISTRIB")))
        if not o_u or abs(o_u[0]) < EPS:
            continue
        des[(_txt(d.get("N_PARTIDA")), _txt(d.get("COD_ARTICU")))] += _num(_campo(d, "IMPORTE")) * o_u[1] / o_u[0]
    despachado: dict[tuple, float] = defaultdict(float)
    saldos = _lista(datos, "saldos")
    for s in saldos:
        despachado[(_txt(s.get("N_PARTIDA")), _txt(s.get("COD_ARTICU")))] += _num(s.get("CANT_DESPA"))

    # --- referencia: la ultima importacion (por fecha de la partida) de cada articulo con precio
    ultima: dict[str, dict] = {}
    for s in saldos:
        cod = _txt(s.get("COD_ARTICU"))
        p = partidas.get(_txt(s.get("ID_STA08"))) or {}
        k = (p.get("carpeta") or "", cod)
        if k[0] and k in costo_pre:
            f = p.get("fecha") or ""
            if cod not in ultima or f > ultima[cod]["fecha"]:
                ultima[cod] = {"fecha": f, "costo": costo_pre[k], "carpeta": numero_corto(k[0]), "idc": k[0]}

    filas, negativos, con_partidas = [], [], set()
    for s in saldos:
        cod = _txt(s.get("COD_ARTICU"))
        con_partidas.add(cod)
        if _dep(s.get("COD_DEPOSI")) != DEPOSITO or cod.upper() in EXCLUIDOS:
            continue
        cant = _num(s.get("CANTIDAD"))
        if abs(cant) < EPS:
            continue
        p = partidas.get(_txt(s.get("ID_STA08"))) or {}
        npart = _txt(s.get("N_PARTIDA")) or p.get("partida", "")
        idc = p.get("carpeta") or ""
        costo_tango = _num(s.get("COSTO_EX"))
        k_art = codigo_sin_ceros(cod)
        # precio de la factura de la carpeta de la partida + gastos cargados en Tango
        gasto = 0.0
        if idc and (idc, cod) in costo_pre:
            unidades = despachado.get((npart, cod), 0)
            gasto = des.get((npart, cod), 0) / unidades if unidades > EPS else 0.0

        # --- alternativa: por partida, con el costo de la carpeta de cada una (el criterio anterior)
        ref_p = ""
        if idc and (idc, k_art) in por_carpeta:
            costo_p, origen_p, ref_p = por_carpeta[(idc, k_art)], "cargado", numero_corto(idc)
        elif idc and (idc, cod) in costo_pre:
            costo_p, origen_p, ref_p = costo_pre[(idc, cod)] + gasto, "carpeta", numero_corto(idc)
        elif costo_tango > EPS:
            costo_p, origen_p = costo_tango, "tango"
        elif k_art in ultimo:
            costo_p, origen_p, ref_p = ultimo[k_art], "ultima", "costo cargado"
        elif cod in ultima:
            costo_p, origen_p, ref_p = ultima[cod]["costo"], "ultima", ultima[cod]["carpeta"]
        else:
            costo_p, origen_p = None, "sin"

        # --- principal: el ultimo costo de ingreso del articulo, como la planilla de inventario
        referencia = ""
        if k_art in ultimo:
            costo, real, origen, referencia = ultimo[k_art], ultimo_real.get(k_art, ultimo[k_art]), "cargado", ultimo_ref.get(k_art, "")
        elif idc and (idc, cod) in costo_pre and gasto > EPS:
            costo = real = costo_pre[(idc, cod)] + gasto
            origen, referencia = "carpeta", numero_corto(idc)
        elif costo_tango > EPS:
            costo, real, origen = costo_tango, costo_tango, "tango"
        else:
            # sin costo de ingreso: el precio de la factura (de su carpeta o de la ultima importacion)
            # por el coeficiente de esa carpeta o, si no lo tiene, el tipico
            base, idc_base = None, ""
            if idc and (idc, cod) in costo_pre:
                base, idc_base = costo_pre[(idc, cod)], idc
            elif cod in ultima:
                base, idc_base = ultima[cod]["costo"], ultima[cod]["idc"]
            coef = coef_carpeta.get(idc_base) or coef_tipico
            if base is None:
                costo = real = None
                origen = "sin"
            elif coef:
                costo, real, origen = base * coef[0], base * coef[1], "estimado"
                de = "de la carpeta" if idc_base in coef_carpeta else "típico"
                referencia = f"{numero_corto(idc_base)} × {coef[0]:.2f}".replace(".", ",") + f" (coef. {de})"
            else:
                costo = real = base
                origen = "carpeta" if idc_base == idc else "ultima"
                referencia = numero_corto(idc_base)

        fecha = p.get("fecha")
        r4 = lambda x: round(x, 4) if x is not None else None
        r2 = lambda x: round(cant * x, 2) if x is not None else None
        fila = {
            "codigo": cod, "descripcion": descripciones.get(cod, ""), "partida": npart,
            "despacho": p.get("despacho", ""), "carpeta": numero_corto(idc) if idc else "",
            "fecha": fecha, "anio": fecha[:4] if fecha else "",
            "cantidad": round(cant, 4), "costo": r4(costo), "valor": r2(costo),
            "origen": origen, "referencia": referencia,
            "costo_partida": r4(costo_p), "valor_partida": r2(costo_p), "origen_partida": origen_p, "referencia_partida": ref_p,
            "costo_real": r4(real), "valor_real": r2(real),
            "costo_tango": round(costo_tango, 4) if costo_tango > EPS else None,
        }
        if cant < 0:
            negativos.append(fila)
            continue
        fila["verificar"] = costo is not None and (costo >= VERIFICAR_COSTO or cant * costo >= VERIFICAR_VALOR)
        filas.append(fila)
    filas.sort(key=lambda f: -(f["valor"] or 0))
    negativos.sort(key=lambda f: f["cantidad"])

    # --- articulos sin partidas con saldo en Central (catalogo viejo): aparte, valor estimado
    sin_partidas = []
    for a in _lista(datos, "sin_partidas"):
        cod = _txt(a.get("COD_ARTICU"))
        if not cod or cod in con_partidas or cod.upper() in EXCLUIDOS or _dep(_campo(a, "COD_DEPOSI")) != DEPOSITO:
            continue
        cant = _num(_campo(a, "CANT_STOCK", "CANTIDAD", "SALDO"))
        if abs(cant) < EPS:
            continue
        # el ultimo costo de ingreso; si no, la ultima importacion por el coeficiente
        k_art = codigo_sin_ceros(cod)
        ref = ultima.get(cod)
        if k_art in ultimo:
            c = ultimo[k_art]
        elif ref:
            coef = coef_carpeta.get(ref["idc"]) or coef_tipico
            c = ref["costo"] * (coef[0] if coef else 1.0)
        else:
            c = None
        sin_partidas.append({"codigo": cod, "descripcion": descripciones.get(cod, ""), "cantidad": round(cant, 4),
                             "costo": round(c, 4) if c is not None else None,
                             "valor": round(cant * c, 2) if c is not None and cant > 0 else None})
    sin_partidas.sort(key=lambda f: (f["cantidad"] < 0, -(f["valor"] or 0), f["codigo"]))

    return {"filas": filas, "negativos": negativos, "sin_partidas": sin_partidas,
            "resumen": resumir(filas, negativos, sin_partidas, coef_tipico),
            "criterio": {"deposito": DEPOSITO, "excluidos": sorted(EXCLUIDOS), "verificar_costo": VERIFICAR_COSTO,
                         "verificar_valor": VERIFICAR_VALOR, "origenes": ORIGENES}}


def resumir(filas: list, negativos: list, sin_partidas: list, coef_tipico=None) -> dict:
    por_origen = {k: {"renglones": 0, "valor": 0.0} for k in ORIGENES}
    por_anio: dict[str, dict] = defaultdict(lambda: {"renglones": 0, "valor": 0.0})
    for f in filas:
        o = por_origen[f["origen"]]
        o["renglones"] += 1
        o["valor"] += f["valor"] or 0
        a = por_anio[f["anio"] or "Sin fecha"]
        a["renglones"] += 1
        a["valor"] += f["valor"] or 0
    for o in por_origen.values():
        o["valor"] = round(o["valor"], 2)
    verificar = [f for f in filas if f.get("verificar")]
    total = round(sum(f["valor"] or 0 for f in filas), 2)

    def alternativa(campo):
        t = round(sum(f.get(campo) or 0 for f in filas), 2)
        return {"total": t, "diferencia": round(t - total, 2)}

    return {
        "total": total,
        # como se veria con otro criterio: por partida (el costo de la carpeta de cada una) y sin
        # contar el flete dos veces ni cobrar derechos sobre los gastos
        "alternativas": {"por_partida": alternativa("valor_partida"), "sin_doble": alternativa("valor_real")},
        "coeficiente_tipico": round(coef_tipico[0], 4) if coef_tipico else None,
        "renglones": len(filas),
        "articulos": len({f["codigo"] for f in filas}),
        "por_origen": por_origen,
        "por_anio": [{"anio": k, "renglones": v["renglones"], "valor": round(v["valor"], 2)} for k, v in sorted(por_anio.items())],
        "verificar": {"renglones": len(verificar), "valor": round(sum(f["valor"] for f in verificar), 2)},
        "negativos": {"renglones": len(negativos)},
        "sin_partidas": {"articulos": len(sin_partidas),
                         "valor_estimado": round(sum(f["valor"] or 0 for f in sin_partidas), 2)},
    }


def excel(r: dict, fecha: str) -> bytes:
    """Libro con el resumen y el detalle (lo mismo que la pantalla)."""
    from . import xlsx
    res = r["resumen"]
    n, t = "numero", "texto"
    alt = res.get("alternativas") or {}
    resumen = [["Total valorizado al último costo de ingreso (USD)", res["total"]],
               ["Por partida, al costo de la carpeta de cada una (USD)", (alt.get("por_partida") or {}).get("total")],
               ["Sin flete doble ni derechos sobre gastos (USD)", (alt.get("sin_doble") or {}).get("total")],
               ["Coeficiente típico para estimar", res.get("coeficiente_tipico")],
               ["Renglones con saldo", res["renglones"]],
               ["Artículos", res["articulos"]],
               ["Fecha del cálculo", fecha], ["", None], ["Por origen del costo", None]]
    for k, o in res["por_origen"].items():
        resumen.append([ORIGENES[k] + f" ({o['renglones']} renglones)", o["valor"]])
    resumen += [["", None], ["Por año de la partida", None]]
    resumen += [[a["anio"] + f" ({a['renglones']} renglones)", a["valor"]] for a in res["por_anio"]]
    resumen += [["", None],
                [f"Para verificar ({res['verificar']['renglones']} renglones)", res["verificar"]["valor"]],
                [f"Saldos negativos, fuera del total ({res['negativos']['renglones']} renglones)", None],
                [f"Artículos sin partidas, fuera del total ({res['sin_partidas']['articulos']}), valor estimado",
                 res["sin_partidas"]["valor_estimado"]],
                ["", None],
                ["Criterio", None],
                ["Depósito 1 (CENTRAL), sin INSUMOS, en dólares. Costo = el último costo de ingreso del artículo "
                 "calculado en Costos (como la planilla de inventario).", None],
                ["Los artículos sin costo de ingreso se estiman: precio de la factura × el coeficiente de su carpeta "
                 "o, si no lo tiene, el típico.", None]]
    cols = [("Código", t), ("Descripción", t), ("Partida", t), ("Despacho", t), ("Carpeta", t), ("Fecha partida", t),
            ("Cantidad", n), ("Costo unitario USD", n), ("Valor USD", n), ("Origen del costo", t), ("Referencia", t),
            ("Por partida: costo USD", n), ("Por partida: valor USD", n),
            ("Sin flete doble: costo USD", n), ("Sin flete doble: valor USD", n)]

    def det(fs):
        return [[f["codigo"], f["descripcion"], f["partida"], f["despacho"], f["carpeta"], f["fecha"] or "",
                 f["cantidad"], f["costo"], f["valor"], ORIGENES[f["origen"]], f["referencia"],
                 f.get("costo_partida"), f.get("valor_partida"), f.get("costo_real"), f.get("valor_real")] for f in fs]

    hojas = [("Resumen", [("Concepto", t), ("USD", n)], resumen),
             ("Detalle", cols, det(r["filas"])),
             ("Para verificar", cols, det([f for f in r["filas"] if f.get("verificar")])),
             ("Sin costo", cols, det([f for f in r["filas"] if f["origen"] == "sin"])),
             ("Saldos negativos", cols, det(r["negativos"])),
             ("Sin partidas", [("Código", t), ("Descripción", t), ("Cantidad", n), ("Costo estimado USD", n), ("Valor estimado USD", n)],
              [[f["codigo"], f["descripcion"], f["cantidad"], f["costo"], f["valor"]] for f in r["sin_partidas"]])]
    return xlsx.escribir_libro(hojas)
