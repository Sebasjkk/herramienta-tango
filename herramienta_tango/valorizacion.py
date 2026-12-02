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


def calcular(datos: dict, cargados: dict | None = None, fisico: dict | None = None) -> dict:
    """De las filas leidas de la base al detalle valorizado y los resumenes.
    cargados: lo de costos.para_valorizar (costos de ingreso calculados en la Herramienta).
    fisico: el ultimo inventario fisico (leer_fisico): si esta, las cantidades salen de ahi."""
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
    # --- con inventario fisico: lo que suma es lo que esta en el deposito
    no_en_deposito, no_figura = [], []
    if fisico and fisico.get("articulos"):
        ultima_sc = {codigo_sin_ceros(c): v for c, v in ultima.items()}

        def costo_sin_tango(k):
            if k in ultimo:
                return {"costo": ultimo[k], "costo_real": ultimo_real.get(k, ultimo[k]), "origen": "cargado",
                        "referencia": ultimo_ref.get(k, "")}
            u = ultima_sc.get(k)
            if u:
                coef = coef_carpeta.get(u["idc"]) or coef_tipico
                if coef:
                    return {"costo": u["costo"] * coef[0], "costo_real": u["costo"] * coef[1], "origen": "estimado",
                            "referencia": f"{u['carpeta']} × {coef[0]:.2f}".replace(".", ",")}
                return {"costo": u["costo"], "origen": "ultima", "referencia": u["carpeta"]}
            return None

        filas, no_en_deposito, no_figura = aplicar_fisico(filas, fisico, costo_sin_tango)
        no_en_deposito.sort(key=lambda f: -(f["valor"] or 0))
        no_figura.sort(key=lambda f: -(f["valor"] or 0))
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

    resumen = resumir(filas, negativos, sin_partidas, coef_tipico)
    if fisico and fisico.get("articulos"):
        suma = lambda fs: {"renglones": len(fs), "articulos": len({f["codigo"] for f in fs}),
                           "valor": round(sum(f["valor"] or 0 for f in fs), 2)}
        resumen["fisico"] = {"nombre": fisico.get("nombre"), "cargado": fisico.get("cargado"),
                             "cargado_por": fisico.get("cargado_por"), "articulos": len(fisico["articulos"]),
                             "no_en_deposito": suma(no_en_deposito), "no_figura": suma(no_figura),
                             "contado_de_mas": suma([f for f in filas if f.get("sobrante")])}
    return {"filas": filas, "negativos": negativos, "sin_partidas": sin_partidas,
            "no_en_deposito": no_en_deposito, "no_figura": no_figura,
            "resumen": resumen,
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
               *([[f"Cantidades del inventario físico «{res['fisico']['nombre']}» ({(res['fisico'].get('cargado') or '')[:10]})", None],
                  [f"Stock en Tango que no está en el depósito ({res['fisico']['no_en_deposito']['articulos']} artículos), no suma",
                   res["fisico"]["no_en_deposito"]["valor"]],
                  [f"Artículos que el inventario no lista ({res['fisico']['no_figura']['articulos']}), no suman",
                   res["fisico"]["no_figura"]["valor"]],
                  ["Total si se suman los que el inventario no lista", round(res["total"] + res["fisico"]["no_figura"]["valor"], 2)]]
                 if res.get("fisico") else [["Cantidades de Tango (sin inventario físico cargado)", None]]),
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
             *([("No está en el depósito", cols, det(r.get("no_en_deposito") or [])),
                ("No figura en el inventario", cols, det(r.get("no_figura") or []))] if res.get("fisico") else []),
             ("Sin partidas", [("Código", t), ("Descripción", t), ("Cantidad", n), ("Costo estimado USD", n), ("Valor estimado USD", n)],
              [[f["codigo"], f["descripcion"], f["cantidad"], f["costo"], f["valor"]] for f in r["sin_partidas"]])]
    return xlsx.escribir_libro(hojas)


# ------------------------------------------------------------------ inventario fisico
# Tango tiene stock de partidas viejas (2016-2019) que en el deposito ya no esta. Hasta corregirlo en
# Tango (Ajuste de stock), la valorizacion toma la cantidad del ultimo inventario fisico (el Excel de
# inventario, Inventario_Metco_*.xls) y muestra aparte lo que Tango tiene de mas.
# Se guarda en inventario_fisico.json, en la Herramienta del servidor de Tango.
LIBRA_KG = 0.45359237
TOLERANCIA_FISICO = 0.005


def ruta_fisico():
    from . import config
    return config.CARPETA / "inventario_fisico.json"


def leer_fisico() -> dict | None:
    import json
    try:
        return json.loads(ruta_fisico().read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None


def fisico_desde_excel(contenido: bytes, nombre: str, quien: str) -> dict:
    """Cantidades del Excel de inventario, por codigo (sin ceros), en la unidad de stock de Tango:
    lo que esta en libras pasa a kilos (en Tango polvos y alambres van en kg)."""
    from datetime import datetime
    from . import inventario
    from .costos import codigo_sin_ceros
    renglones, otras = inventario.leer_excel(contenido)
    articulos: dict[str, dict] = {}
    for r in renglones:
        if not r["codigo"]:
            continue
        q = r["cantidad"] or 0.0
        if r["unidad"] in ("lbs", "lb", "libras"):
            q = r["kg"] if r["kg"] is not None and abs(r["kg"] - q * LIBRA_KG) < 0.01 else q * LIBRA_KG
        a = articulos.setdefault(codigo_sin_ceros(r["codigo"]), {"cantidad": 0.0, "hoja": r["hoja"], "descripcion": r["descripcion"]})
        a["cantidad"] = round(a["cantidad"] + q, 4)
    if not articulos:
        raise inventario.InventarioInvalido("El Excel no tiene artículos con código en las hojas de inventario.")
    return {"nombre": nombre or "Inventario", "cargado": datetime.now().isoformat(timespec="seconds"), "cargado_por": quien,
            "articulos": articulos,
            "obsoletos": sorted({codigo_sin_ceros(c) for c, hojas in otras.items() if any("obsolet" in h.lower() for h in hojas)})}


def guardar_fisico(fisico: dict | None) -> None:
    import json
    ruta = ruta_fisico()
    if fisico is None:
        ruta.unlink(missing_ok=True)
        return
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(fisico, ensure_ascii=False), encoding="utf-8")
    tmp.replace(ruta)


def _con_cantidad(f: dict, q: float, **extra) -> dict:
    x = {**f, **extra, "cantidad": round(q, 4), "cantidad_tango": f.get("cantidad_tango", f["cantidad"])}
    for c, v in (("costo", "valor"), ("costo_partida", "valor_partida"), ("costo_real", "valor_real")):
        x[v] = round(q * x[c], 2) if x.get(c) is not None else None
    x["verificar"] = x.get("costo") is not None and (x["costo"] >= VERIFICAR_COSTO or q * x["costo"] >= VERIFICAR_VALOR)
    return x


def aplicar_fisico(filas: list[dict], fisico: dict, costo_sin_tango=None) -> tuple[list, list, list]:
    """Reparte la cantidad del inventario fisico de cada articulo entre sus partidas en Central, de la
    mas nueva a la mas vieja (lo viejo es lo que se fue consumiendo). Devuelve:
      contadas:        lo que esta en el deposito (lo que suma). Si se conto mas que lo que dice Tango,
                       la diferencia va como un renglon «contado de más», al costo de la partida mas nueva.
      no_en_deposito:  lo que Tango tiene de mas (no suma).
      no_figura:       articulos con saldo en Tango que el inventario no lista (no suma: hay que ver si estan).
    costo_sin_tango(codigo) -> dict con costo/origen para lo contado que Tango no tiene en partidas."""
    from .costos import codigo_sin_ceros
    arts = fisico.get("articulos") or {}
    obsoletos = set(fisico.get("obsoletos") or [])
    por_art: dict[str, list[dict]] = defaultdict(list)
    for f in filas:
        por_art[codigo_sin_ceros(f["codigo"])].append(f)
    contadas, no_en_deposito, no_figura = [], [], []
    for k, rows in por_art.items():
        a = arts.get(k)
        if a is None:
            hoja = "Obsoletos" if k in obsoletos else ""
            no_figura += [_con_cantidad(f, f["cantidad"], en_inventario=hoja) for f in rows]
            continue
        restante = a["cantidad"]
        rows = sorted(rows, key=lambda f: (f.get("fecha") or "", f.get("partida") or ""), reverse=True)
        for f in rows:
            toma = min(f["cantidad"], max(restante, 0.0))
            restante -= toma
            if toma > EPS:
                contadas.append(_con_cantidad(f, toma))
            if f["cantidad"] - toma > EPS:
                no_en_deposito.append(_con_cantidad(f, f["cantidad"] - toma, contado=round(a["cantidad"], 4)))
        if restante > TOLERANCIA_FISICO:
            contadas.append(_con_cantidad(rows[0], restante, partida="", despacho="", carpeta="", fecha=None, anio="",
                                          sobrante=True, cantidad_tango=0.0))
    if costo_sin_tango:
        for k, a in arts.items():
            if k in por_art or a["cantidad"] <= TOLERANCIA_FISICO:
                continue
            c = costo_sin_tango(k) or {}
            base = {"codigo": k, "descripcion": a.get("descripcion") or "", "partida": "", "despacho": "", "carpeta": "",
                    "fecha": None, "anio": "", "cantidad": a["cantidad"], "origen": c.get("origen", "sin"),
                    "referencia": c.get("referencia", ""), "costo": c.get("costo"), "costo_partida": c.get("costo"),
                    "costo_real": c.get("costo_real", c.get("costo")), "origen_partida": c.get("origen", "sin"),
                    "referencia_partida": "", "costo_tango": None}
            contadas.append(_con_cantidad(base, a["cantidad"], sobrante=True, cantidad_tango=0.0))
    return contadas, no_en_deposito, no_figura
