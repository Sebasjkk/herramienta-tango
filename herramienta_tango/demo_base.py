"""Datos inventados de la base de Tango para el modo demo (movimientos, partidas, ordenes de compra, descuentos).

Salen de los mismos articulos, partidas y clientes que demo.ClienteDemo, siempre iguales.
"""
from __future__ import annotations

import random
from datetime import date, timedelta
from functools import lru_cache

from . import base_tango


@lru_cache(maxsize=1)
def _cliente():
    from .demo import ClienteDemo
    return ClienteDemo()


def _semilla(*partes) -> random.Random:
    return random.Random("|".join(str(p) for p in partes))


def _nro(letra: str, n: int) -> str:
    return f"{letra}00008{n:08d}"


def movimientos(codigo: str) -> list[dict]:
    c = _cliente()
    if not any(a["COD_STA11"] == codigo for a in c.articulos):
        return []
    r = _semilla("mov", codigo)
    hoy = date.today()
    partidas = [p["PARTIDA"] for p in c.partidas if p["COD_ARTICULO"] == codigo] or [""]
    salida = []
    for i in range(r.randint(18, 45)):
        t = r.choice(["REM", "REM", "FAC", "AJU", "RCO", "TRA"])
        entra = t in ("RCO",) or (t in ("AJU", "TRA") and r.random() < .5)
        cant = float(r.choice([1, 2, 5, 10, 20, 25, 50]))
        tercero = (r.choice(c.clientes)["RAZON_SOCI"] if t in ("REM", "FAC") else
                   "PROVEEDOR DEMO S.A." if t == "RCO" else "")
        salida.append({"fecha": (hoy - timedelta(days=i * 4 + r.randint(0, 3))).isoformat(), "t_comp": t,
                       "tipo": base_tango._TIPOS.get(t, t), "numero": base_tango._numero_comprobante(_nro("R" if t == "REM" else "A", 900 + i)),
                       "entrada": entra, "cantidad": cant if entra else -cant, "deposito": "CENTRAL",
                       "tercero": tercero, "partida": r.choice(partidas)})
    salida.sort(key=lambda m: m["fecha"], reverse=True)
    return salida


def traza_articulo(codigo: str, desde: str, hasta: str) -> dict:
    """Arma, con los movimientos de demo, lo mismo que devuelve la consulta SQL."""
    movs = [m for m in movimientos(codigo) if desde <= m["fecha"] <= hasta]
    grupos: dict[tuple, dict] = {}
    filas = []
    for m in movs:
        sale = m["cantidad"] < 0
        es_prov = m["t_comp"] == "RCO"
        cod = ("P" if es_prov else "C") + str(sum(map(ord, m["tercero"])) % 1000).zfill(3) if m["tercero"] else ""
        g = grupos.setdefault((m["t_comp"], sale, cod), {
            "T_COMP": m["t_comp"], "TIPO_MOV": "S" if sale else "E", "COD": cod,
            "CLIENTE": None if es_prov else (m["tercero"] or None), "PROVEEDOR": m["tercero"] if es_prov else None,
            "CANTIDAD": 0.0, "COMPROBANTES": 0, "RENGLONES": 0, "PRIMERA": m["fecha"], "ULTIMA": m["fecha"]})
        g["CANTIDAD"] += abs(m["cantidad"]); g["COMPROBANTES"] += 1; g["RENGLONES"] += 1
        g["PRIMERA"], g["ULTIMA"] = min(g["PRIMERA"], m["fecha"]), max(g["ULTIMA"], m["fecha"])
        filas.append({"C_T_COMP": m["t_comp"], "C_N_COMP": m["numero"].replace(" ", "").replace("-", ""), "C_FECHA": m["fecha"],
                      "C_COD": cod, "CLIENTE": None if es_prov else (m["tercero"] or None),
                      "PROVEEDOR": m["tercero"] if es_prov else None, "TIPO_MOV": "S" if sale else "E",
                      "CANTIDAD": abs(m["cantidad"]), "COD_DEPOSI": m["deposito"], "N_PARTIDA": m["partida"]})
    return base_tango.armar_traza_articulo({"grupos": list(grupos.values()), "movimientos": filas, "consulta": 0},
                                           codigo, desde, hasta)


def traza_partida(texto: str) -> dict:
    c = _cliente()
    t = texto.strip().upper()
    partidas = [p for p in c.partidas if p["PARTIDA"].upper() == t or p["NUMERO_DE_DESPACHO"].upper() == t]
    if not partidas:
        return base_tango.armar_traza({"tabla": "STA09", "partidas": [], "saldos": [], "movimientos": []}, texto)
    datos = {"tabla": "STA09", "partidas": [], "saldos": [], "movimientos": []}
    hoy = date.today()
    for p in partidas:
        r = _semilla("traza", p["PARTIDA"])
        datos["partidas"].append({"N_PARTIDA": p["PARTIDA"], "N_DESPACHO": p["NUMERO_DE_DESPACHO"], "ID_CARPETA": r.randint(20, 60),
                                  "FECHA": (hoy - timedelta(days=200)).isoformat()})
        datos["saldos"].append({"COD_ARTICU": p["COD_ARTICULO"], "DESCRIPCION": p["DESCRIPCION"], "N_PARTIDA": p["PARTIDA"],
                                "DEPOSITO": p["DESCRIPCION_DEPOSITO"], "CANTIDAD": p["SALDO_CONTROL_STOCK"]})
        salidas = []
        for i in range(r.randint(3, 9)):
            cli = r.choice(c.clientes)
            cant = float(r.choice([5, 10, 25, 50]))
            salidas.append(cant)
            datos["movimientos"].append({"COD_ARTICU": p["COD_ARTICULO"], "DESCRIPCION": p["DESCRIPCION"], "N_PARTIDA": p["PARTIDA"],
                                         "CANTIDAD": cant, "TIPO_MOV": "S", "T_COMP": "REM", "N_COMP": _nro("R", 2000 + i * 7 + int(p["PARTIDA"])),
                                         "FECHA": (hoy - timedelta(days=180 - i * 17)).isoformat(),
                                         "COD_TERCERO": cli["COD_GVA14"], "CLIENTE": cli["RAZON_SOCI"]})
        datos["movimientos"].append({"COD_ARTICU": p["COD_ARTICULO"], "DESCRIPCION": p["DESCRIPCION"], "N_PARTIDA": p["PARTIDA"],
                                     "CANTIDAD": round(sum(salidas) + max(p["SALDO_CONTROL_STOCK"], 0), 2), "TIPO_MOV": "E", "T_COMP": "DES",
                                     "N_COMP": p["NUMERO_DE_DESPACHO"][:14], "FECHA": (hoy - timedelta(days=195)).isoformat(),
                                     "COD_TERCERO": "P0001", "PROVEEDOR": "ZINC INTERNACIONAL LTD"})
    datos["movimientos"].sort(key=lambda m: m["FECHA"], reverse=True)
    return base_tango.armar_traza(datos, texto)


def ordenes_compra() -> dict:
    c = _cliente()
    r = _semilla("oc")
    hoy = date.today()
    proveedores = [("P0001", "ZINC INTERNACIONAL LTD"), ("P0002", "METALES DEL PLATA S.A."), ("P0003", "QUIMICA ANDINA SRL")]
    cab, ren = [], []
    for i in range(1, 15):
        cod, nom = r.choice(proveedores)
        emision = hoy - timedelta(days=r.randint(5, 120))
        entrega = emision + timedelta(days=r.choice([15, 30, 45, 60]))
        cab.append({"ID_CPA35": i, "N_ORDEN_CO": f"0001{i + 300:08d}", "FEC_EMISIO": emision.isoformat(),
                    "FEC_ENTREG": entrega.isoformat(), "COD_PROVEE": cod, "NOMBRE_PROVEEDOR": nom,
                    "ESTADO": "P", "MON_CTE": r.random() < .4})
        for a in r.sample(c.articulos, r.randint(1, 4)):
            pedida = float(r.choice([50, 100, 200, 500]))
            recibida = r.choice([0, 0, pedida / 2, pedida])
            ren.append({"ID_CPA35": i, "COD_ARTICU": a["COD_STA11"], "DESC_ARTICULO": a["DESCRIPCIO"],
                        "CANT_PEDID": pedida, "CANT_RECIB": recibida,
                        "PRECIO_PAN": round(c.base_precio[a["ID_STA11"]] * (950 if cab[-1]["MON_CTE"] else 1), 2)})
    datos = {"columnas_cab": list(cab[0]), "columnas_ren": list(ren[0]), "enlace": "ID_CPA35", "cabeceras": cab, "renglones": ren}
    return base_tango.armar_ordenes(datos, hoy.isoformat())


def facturas_sin_remito() -> dict:
    """Facturas de venta sin entregar y de compra sin recibir, inventadas (una vieja y una de importacion)."""
    from . import sin_remito
    c = _cliente()
    r = _semilla("sin_remito")
    hoy = date.today()
    ventas, compras = [], []
    for i, dias in enumerate([3, 12, 26, 41, 400], 1):
        cli = r.choice(c.clientes)
        for k, a in enumerate(r.sample(c.articulos, r.randint(1, 3)), 1):
            cant = float(r.choice([5, 10, 20]))
            ventas.append({"T_COMP": "FAC", "N_COMP": _nro("A", 7100 + i), "RENGLON": k, "COD_ARTICU": a["COD_STA11"],
                           "DESCRIPCIO": a["DESCRIPCIO"], "CANTIDAD": cant, "FALTA": cant if k == 1 else cant / 2, "DEPOSITO": "1",
                           "PRECIO": c.base_precio[a["ID_STA11"]], "FECHA": (hoy - timedelta(days=dias)).isoformat(),
                           "COD_CLIENT": cli["COD_GVA14"], "NOMBRE": cli["RAZON_SOCI"], "MON_CTE": True})
    proveedores = [("P0002", "METALES DEL PLATA S.A."), ("P0003", "QUIMICA ANDINA SRL"), ("P0101", "ZINC INTERNACIONAL LTD")]
    for i, ((cod, nom), dias) in enumerate(zip(proveedores, [6, 20, 30]), 1):
        for k, a in enumerate(r.sample(c.articulos, 2), 1):
            cant = float(r.choice([50, 100]))
            compras.append({"TCOMP_IN_C": "FC", "NCOMP_IN_C": 9000 + i, "T_COMP": "FAC", "N_COMP": f"A0002{3000 + i:08d}", "RENGLON": k,
                            "COD_ARTICU": a["COD_STA11"], "DESCRIPCIO": a["DESCRIPCIO"], "CANTIDAD": cant, "FALTA": cant,
                            "DEPOSITO": "1", "PRECIO": c.base_precio[a["ID_STA11"]], "FECHA": (hoy - timedelta(days=dias)).isoformat(),
                            "COD_PROVEE": cod, "NOMBRE": nom, "MON_CTE": i != 3})
    return sin_remito.armar({"ventas": ventas, "compras": compras,
                             "carpetas": [{"TCOMP_IN_C": "FC", "NCOMP_IN_C": "00009003", "ID_CARPETA": f"00001{1037:08d}"}]}, hoy)


def historial_costos_compra() -> dict:
    """Cambios de costo de compra inventados: la mayoria chicos, algunas subas fuertes y alguna baja."""
    from . import costo_compras
    c = _cliente()
    r = _semilla("costo_compras")
    hoy = date.today()
    proveedores = [("P0002", "METALES DEL PLATA S.A."), ("P0003", "QUIMICA ANDINA SRL"), ("P0101", "ZINC INTERNACIONAL LTD")]
    filas, n = [], 0
    for a in r.sample(c.articulos, min(12, len(c.articulos))):
        costo = round(c.base_precio[a["ID_STA11"]] * .6, 2)
        cod, nom = r.choice(proveedores)
        for dias in sorted(r.sample(range(3, 400), r.randint(1, 4)), reverse=True):
            n += 1
            nuevo = round(costo * r.choice([1.02, 1.04, 1.06, .97, 1.15, 1.25]), 2)
            cot = 1000.0
            local = cod != "P0101"
            filas.append({"ID": n, "FECHA": (hoy - timedelta(days=dias)).isoformat(), "COD_PROVEE": cod, "NOMBRE": nom,
                          "T_COMP": "FAC" if not local else "REM", "N_COMP": f"A0002{4000 + n:08d}", "COD_ARTICU": a["COD_STA11"],
                          "DESCRIPCIO": a["DESCRIPCIO"], "COTIZACION": cot,
                          "U_L_ANT": costo * cot, "U_E_ANT": 0 if local else costo, "U_L_ACT": nuevo * cot, "U_E_ACT": 0 if local else nuevo,
                          "REP_ANT": costo, "REP_ACT": nuevo})
            costo = nuevo
    return costo_compras.armar({"cambios": filas}, hoy)


def descuentos_facturas(dias: int, umbral: float) -> dict:
    c = _cliente()
    r = _semilla("desc")
    hoy = date.today()
    cab, ren = [], []
    for i in range(1, 13):
        cli = r.choice(c.clientes)
        fecha = (hoy - timedelta(days=r.randint(0, 120))).isoformat()
        n = _nro("A", 5000 + i)
        general = r.choice([0, 0, 5, 12, 20, 35])
        if general >= umbral:
            cab.append({"T_COMP": "FAC", "N_COMP": n, "FECHA": fecha, "COD_CLIENT": cli["COD_GVA14"], "CLIENTE": cli["RAZON_SOCI"],
                        "PORC": general, "IMPORTE": round(r.uniform(50000, 900000), 2), "MON_CTE": True})
        for a in r.sample(c.articulos, r.randint(1, 3)):
            b = r.choice([0, 0, 0, 10, 15, 25, 40])
            if b >= umbral:
                ren.append({"T_COMP": "FAC", "N_COMP": n, "FECHA": fecha, "COD_CLIENT": cli["COD_GVA14"], "CLIENTE": cli["RAZON_SOCI"],
                            "COD_ARTICU": a["COD_STA11"], "DESCRIPCION": a["DESCRIPCIO"], "PORC": b, "MON_CTE": True,
                            "CANTIDAD": float(r.choice([5, 10, 20])), "PRECIO_NET": c.base_precio[a["ID_STA11"]]})
    desde = (hoy - timedelta(days=dias)).isoformat()
    cab = [x for x in cab if x["FECHA"] >= desde]
    ren = [x for x in ren if x["FECHA"] >= desde]
    return base_tango.armar_descuentos({"col_cab": "PORC_BONIF", "col_ren": "PORC_BONIF", "cabeceras": cab, "renglones": ren})


def ultimos_movimientos(codigos: list[str]) -> dict:
    """Ultimo movimiento inventado: los codigos con un 0 adelante quedaron sin usar hace mas tiempo."""
    hoy = date.today()
    salida = {}
    for cod in codigos:
        r = _semilla("ultimo", cod)
        dias = r.randint(300, 900) if cod.startswith("0") else r.randint(1, 60)
        salida[cod] = {"fecha": (hoy - timedelta(days=dias)).isoformat(), "cantidad": r.randint(1, 80)}
    return salida


def importaciones() -> dict:
    """Carpetas de importacion inventadas, armadas como las reales (14/12/2026): una en cada etapa,
    un embarque con dos carpetas, una carpeta de saldo ("PO.1036/1") y una "cumplida" sin despacho."""
    from . import importaciones as imp
    c = _cliente()
    r = _semilla("importaciones")
    hoy = date.today()
    d = lambda n: (hoy + timedelta(days=n)).isoformat()
    proveedores = [("P0101", "ZINC INTERNACIONAL LTD"), ("P0102", "METAL POWDERS INC"), ("P0103", "SPRAY TECH GMBH")]
    # corto, estado, apertura, proveedor, referencia, llego (fraccion), embarque, factura (dias), despacho (dias), partida
    casos = [
        ("1039", "C", -200, 1, "PO 1039", 1, 1, -190, -170, "P1039"),
        ("1038", "A", -6, 0, "PO 1038", 0, None, None, None, None),
        ("1037", "V", -25, 2, "PO 1037", 0, 2, -12, None, None),
        ("1036", "C", -70, 1, "PO 1036", .8, 3, -60, -40, "P1036"),
        ("10361", "V", -30, 1, "PO.1036/1", 0, 4, -20, None, None),
        ("1034", "C", -35, 1, "PO 1034", 0, 4, -20, None, None),
        ("1033", "C", -50, 0, "PO 1033", 1, 5, -45, -20, "P1033"),
        ("1032", "V", -80, 2, "PO 1032", .5, 6, -70, -30, ""),
        ("1030", "A", -800, 0, "PO 1030", 0, None, None, None, None),
    ]
    # embarque: (guia, embarco, llega a puerto)
    emb = {1: ("K601001", -185, -180), 2: ("K677231", -2, 3), 3: ("K640220", -48, -44),
           4: ("K675562", -12, -4), 5: ("K650330", -28, -24), 6: ("K620440", -38, -33)}
    carpetas, renglones, despachos, embarques, emb_reng, comprob, gastos, saldos = [], [], [], [], [], [], [], []
    for corto, estado, abre, ip, ref, llego, ide, fact, desp, partida in casos:
        idc = f"00001{int(corto):08d}"
        cod, nom = proveedores[ip]
        carpetas.append({"ID_CARPETA": idc, "ESTADO_CAR": estado, "FEC_APERT": d(abre), "FEC_VIGENC": "1800-01-01",
                         "MON_CTE": False, "MON_ORIGEN": "D.M.", "COTIZ": 1600, "OBSERVACIO": ref,
                         "COD_PROVEE": cod, "NOMBRE_PROVEEDOR": nom})
        total = cant_total = nac_total = 0.0
        for k, a in enumerate(r.sample(c.articulos, r.randint(2, 5)), 1):
            pedido = float(r.choice([2, 5, 10, 20, 50]))
            nac = pedido if llego == 1 else (pedido if k > 1 else 0) if llego else 0
            if llego and llego < 1 and k == 1:
                nac = 0
            precio = c.base_precio[a["ID_STA11"]]
            total += pedido * precio
            cant_total += pedido
            nac_total += nac
            renglones.append({"ID_CARPETA": idc, "RENGL_CARP": k, "COD_ARTICU": a["COD_STA11"], "CANT_PEDID": pedido, "CANT_NACIO": nac,
                              "CANT_FACTU": pedido if fact else 0, "PREC_ORIG": precio, "CAN_EQUIVA": 1,
                              "CANT_EMBAR": pedido - nac if ide else 0,
                              "FEC_P_PUER": d(emb[ide][2] + 40) if ide else "1800-01-01",
                              "FEC_NACION": d(desp) if nac else "1800-01-01", "CERRADO": False})
        if ide:
            g, sale, llega = emb[ide]
            embarques.append({"ID_CARPETA": idc, "ID_EMBARQU": 40 + ide, "CONOC_EMBA": g, "FECHA_EMBA": d(sale), "FECHA_PUER": d(llega),
                              "PUERTO_CAR": "USA", "PUERTO_DES": "EZEIZA", "OBSERVACIO": ref})
            emb_reng.append({"ID_CARPETA": idc, "ID_EMBARQU": 40 + ide, "CANTIDAD": cant_total, "CANT_NACIO": nac_total})
        if fact is not None:
            comprob.append({"ID_CARPETA": idc, "IMP_CARPET": round(total, 2), "TCOMP_IN_C": "FP", "NCOMP_IN_C": 34000 + int(corto),
                            "T_COMP": "FAC", "N_COMP": f"E00009308{int(corto):05d}", "FECHA_EMIS": d(fact), "COD_PROVEE": cod,
                            "COD_GASTO": "PRE", "ESTADO": "PAG" if fact < -60 else "PEN", "IMPORTE_TO": round(total * 1600, 2),
                            "COTIZACION": 1600, "LEYENDA": ref, "NOM_PROVEE": nom})
            gastos.append({"ID_CARPETA": idc, "COD_GASTO": "PRE", "DESC_GASTO": "Precio de Compra", "IMPORTE": round(total, 2),
                           "PENDIENTE": round(total, 2)})
        if desp is not None:
            despacho = f"{(hoy.year - 2000):02d}073IC04{100000 + int(corto):06d}E"
            despachos.append({"ID_CARPETA": idc, "N_DESPACHO": despacho, "N_PARTIDA": partida, "FECHA": d(desp)})
            if partida:
                saldos.append({"ID_CARPETA": idc, "N_PARTIDA": partida, "SALDO": round(nac_total * .6), "DESPACHADO": nac_total, "ARTICULOS": 3})
            comprob.append({"ID_CARPETA": idc, "IMP_CARPET": 7.92, "TCOMP_IN_C": "FP", "NCOMP_IN_C": 35000 + int(corto), "T_COMP": "FAC",
                            "N_COMP": f"E26073{int(corto):08d}", "FECHA_EMIS": d(desp), "COD_PROVEE": "ANA", "COD_GASTO": "DES",
                            "ESTADO": "CAN", "IMPORTE_TO": 13666.88, "COTIZACION": 1513, "DESPACHO": despacho,
                            "NOM_PROVEE": "DESPACHANTE DEMO"})
            gastos.append({"ID_CARPETA": idc, "COD_GASTO": "DES", "DESC_GASTO": "Gastos de Despacho", "IMPORTE": 7.92, "PENDIENTE": 0})
    return imp.armar({"carpetas": carpetas, "renglones": renglones, "despachos": despachos, "embarques": embarques,
                      "embarque_renglones": emb_reng, "comprobantes": comprob, "gastos": gastos, "saldos": saldos,
                      "proveedores": [{"COD_PROVEE": x, "NOM_PROVEE": n} for x, n in proveedores]}, hoy)