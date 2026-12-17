"""
Importaciones: lo que esta en camino y el precio de compra de cada articulo.

Se lee de la base de Tango (solo lectura, con base_tango):
  CPA65  carpetas de importacion (cabecera: fecha, estado, proveedor, moneda...)
  CPA66  renglones de cada carpeta: CANT_PEDID (pedido), CANT_NACIO (ya nacionalizado,
         o sea llego por despacho), CANT_FACTU, PREC_ORIG (precio del proveedor) y
         CAN_EQUIVA (equivalencia entre la unidad de compra y la de stock)
  STA08  partidas: las que creo cada despacho de la carpeta (N_DESPACHO, FECHA)
  CPA67  embarques: CONOC_EMBA (conocimiento de embarque: la guia aerea o el BL, de ahi sale la
         guia de DHL), BARCO, CONTENEDOR, FECHA_EMBA, FECHA_PUER (llegada a puerto), PUERTO_CAR/DES
  CPA68  renglones de cada embarque: une el embarque (ID_EMBARQU) con la carpeta (ID_CARPETA)
  CPA01  proveedores

Cabecera (CPA65), columnas reales en la base (revisado el 30/11/2026):
  ESTADO_CAR  A = abierta (orden al proveedor, todavia sin factura atada)
              V = vigente (ya tiene factura del proveedor, CPA77)
              C = cumplida: todo lo pedido ya se embarco y se facturo. NO quiere decir que
                  haya llegado: el 14/12/2026 habia carpetas en C sin nada nacionalizado.
  Tango no tiene una marca de "carpeta terminada". Una carpeta esta terminada ("cerrada")
  cuando se nacionalizo todo lo pedido, cuando todos sus renglones estan cerrados (CPA66.CERRADO)
  o cuando lo que falto siguio en otra carpeta (el saldo: "PO.979/1" es el saldo de la 979).

Lo demas de cada carpeta:
  CPA66  ademas: FEC_P_PUER (llegada a puerto prevista), FEC_NACION, CERRADO
  CPA68  cuanto de la carpeta viaja en cada embarque (un embarque puede traer varias carpetas)
  CPA77 + CPA04  comprobantes de compra atados a la carpeta: la factura del proveedor
         (COD_GASTO PRE) y los gastos (DES: despachante, etc.), con numero, fecha y estado de pago
  CPA71 + CPA70  gastos de importacion por tipo y lo que falta repartir entre las partidas
  STA10  cuanto entro y cuanto queda hoy de cada partida del despacho
  FEC_APERT   fecha de apertura      FEC_VIGENC  fecha de vigencia
  MON_CTE     en moneda corriente     MON_ORIGEN  "D.M." (dolares) u "OTRA"
  COTIZ, OBSERVACIO, LEYENDA1..5

"En camino" = pedido - nacionalizado, en carpetas que no estan cerradas y que tuvieron
movimiento en el ultimo año. En Tango quedan muchas carpetas A o V de hace años que nunca
se cerraron (ordenes que no se embarcaron, o que llegaron por otra carpeta): esas se marcan
"sin_movimiento" y no se cuentan como mercaderia en camino.
De la cabecera los nombres se buscan tambien por nombre parecido, por si otra version de
Tango los cambia; la respuesta dice cuales encontro.
"""

from __future__ import annotations

import datetime
import re
from collections import defaultdict

from . import dhl

EPS = 0.0001
# Carpeta no cerrada sin apertura ni despacho en este tiempo: se considera abandonada
DIAS_SIN_MOVIMIENTO = 365

ESTADOS = {"A": "Abierta", "V": "Vigente", "C": "Cumplida"}
PAGO = {"PEN": "Pendiente de pago", "PAG": "Pagada", "CAN": "Cancelada"}
# "PO.979/1", "PO 978/2": el saldo de la carpeta 979 / 978
_SALDO_DE = re.compile(r"\bP\.?\s*O\.?\s*[-#:]?\s*0*(\d{1,8})\s*/\s*\d{1,3}\b", re.I)


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _txt(v) -> str:
    return "" if v is None else str(v).strip()


def numero_carpeta(id_carpeta: str) -> str:
    """'0000100000979' -> '00001-00000979' (como la muestra Tango)."""
    d = re.sub(r"\D", "", id_carpeta or "")
    return f"{d[:-8].zfill(5)}-{d[-8:]}" if len(d) > 8 else (id_carpeta or "").strip()


def numero_corto(id_carpeta: str) -> str:
    d = re.sub(r"\D", "", id_carpeta or "")
    if not d:
        return (id_carpeta or "").strip()
    return d[-8:].lstrip("0") or "0"


def _campo(fila: dict, *patrones: str):
    """El valor de la primera columna cuyo nombre coincide (exacto o que empiece) con alguno de los patrones."""
    claves = {k.upper(): k for k in fila}
    for p in patrones:
        if p in claves and fila[claves[p]] not in (None, ""):
            return fila[claves[p]]
    for p in patrones:
        for k in claves:
            if k.startswith(p) and fila[claves[k]] not in (None, ""):
                return fila[claves[k]]
    return None


def _si(v) -> bool:
    return v is True or _txt(v).upper() in ("1", "S", "SI", "TRUE", "T")


def _moneda(cab: dict) -> str:
    """MON_CTE dice si la carpeta esta en moneda corriente; si no, MON_ORIGEN dice cual."""
    origen = _txt(_campo(cab, "MON_ORIGEN", "MONEDA", "COD_MONEDA", "DESC_MONED"))
    extranjera = {"D.M.": "US$", "DM": "US$", "U$S": "US$", "USD": "US$", "DOLAR": "US$", "OTRA": "Otra"}.get(origen.upper(), origen)
    if "MON_CTE" in {k.upper() for k in cab}:
        v = _campo(cab, "MON_CTE")
        if v is True or _txt(v).upper() in ("S", "1", "TRUE"):
            return "$"
        return extranjera or "US$"
    return extranjera


def _fecha(v) -> str | None:
    """'2016-05-03...' -> '2016-05-03'. Tango usa 1800-01-01 como fecha vacia."""
    t = _txt(v)[:10]
    return t if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t) and t > "1900" else None


def _cabecera_vacia(idc: str) -> dict:
    return {"id": idc, "numero": numero_carpeta(idc), "corto": numero_corto(idc), "fecha": None, "vigencia": None,
            "estado": "", "estado_texto": "", "cerrada": False, "proveedor": "", "moneda": "", "cotizacion": None,
            "referencia": "", "guias": [], "renglones": [], "despachos": [], "embarques": [],
            "comprobantes": [], "gastos": [], "saldo_de": None, "saldos_en": []}


def armar(datos: dict, hoy: datetime.date | None = None) -> dict:
    """De las filas leidas de la base a carpetas y a un resumen por articulo."""
    filas = lambda k: [] if datos.get(k) is None else (datos[k] if isinstance(datos[k], list) else [datos[k]])
    hoy = hoy or datetime.date.today()
    limite = (hoy - datetime.timedelta(days=DIAS_SIN_MOVIMIENTO)).isoformat()
    cabeceras = {}
    for c in filas("carpetas"):
        idc = _txt(_campo(c, "ID_CARPETA", "N_CARPETA", "NRO_CARPETA"))
        if not idc:
            continue
        estado = _txt(_campo(c, "ESTADO_CAR", "ESTADO", "EST_CARPET", "CERRADA"))
        cab = _cabecera_vacia(idc)
        cab.update({
            "fecha": _fecha(_campo(c, "FEC_APERT", "FECHA_APER", "FECHA_ALTA", "FECHA_EMIS", "FECHA")),
            "vigencia": _fecha(_campo(c, "FEC_VIGENC", "FECHA_VIGE")),
            "estado": estado, "estado_texto": ESTADOS.get(estado.upper(), estado), "cerrada": False,
            "proveedor": _txt(_campo(c, "NOMBRE_PROVEEDOR")) or _txt(_campo(c, "COD_PROVEE")),
            "moneda": _moneda(c), "cotizacion": _num(_campo(c, "COTIZ", "COTIZACION")) or None,
            "referencia": _txt(_campo(c, "OBSERVACIO", "LEYENDA", "REFERENCIA", "DESCRIPCIO")),
            # guias de DHL anotadas en Observaciones o en las leyendas (dhl.py las sigue)
            "guias": dhl.guias_en(" ".join(_txt(v) for k, v in c.items()
                                           if str(k).upper().startswith(("OBSERVACIO", "LEYENDA")))),
        })
        cabeceras[idc] = cab
    for d in filas("despachos"):
        idc = _txt(d.get("ID_CARPETA"))
        if idc in cabeceras:
            x = {"despacho": _txt(d.get("N_DESPACHO")), "partida": _txt(d.get("N_PARTIDA")), "fecha": _fecha(d.get("FECHA"))}
            if x not in cabeceras[idc]["despachos"]:
                cabeceras[idc]["despachos"].append(x)

    for e in filas("embarques"):
        cab = cabeceras.get(_txt(e.get("ID_CARPETA")))
        if cab is None:
            continue
        conoc = _txt(e.get("CONOC_EMBA"))
        x = {"id": _txt(e.get("ID_EMBARQU")), "conocimiento": conoc, "barco": _txt(e.get("BARCO")),
             "contenedor": _txt(e.get("CONTENEDOR")), "fecha_embarque": _fecha(e.get("FECHA_EMBA")),
             "fecha_puerto": _fecha(e.get("FECHA_PUER")), "puerto_carga": _txt(e.get("PUERTO_CAR")),
             "puerto_destino": _txt(e.get("PUERTO_DES")), "descripcion": _txt(e.get("DESC_BIENE")),
             "observaciones": _txt(e.get("OBSERVACIO")),
             "guias": dhl.guias_en(conoc + " " + _txt(e.get("OBSERVACIO")))}
        if any(y["id"] == x["id"] for y in cab["embarques"]):
            continue
        cab["embarques"].append(x)
        # la guia del embarque va primero: es lo que se cargo en Tango para ese envio
        cab["guias"] = list(dict.fromkeys(x["guias"] + cab["guias"]))

    # Cuanto de cada carpeta viaja en cada embarque, y que otras carpetas vienen en el mismo
    por_embarque: dict[str, list[str]] = defaultdict(list)
    cantidades: dict[tuple, dict] = {}
    for x in filas("embarque_renglones"):
        idc, ide = _txt(x.get("ID_CARPETA")), _txt(x.get("ID_EMBARQU"))
        cantidades[(idc, ide)] = {"cantidad": round(_num(x.get("CANTIDAD")), 4), "nacionalizado": round(_num(x.get("CANT_NACIO")), 4)}
    for cab in cabeceras.values():
        for e in cab["embarques"]:
            por_embarque[e["id"]].append(cab["id"])
    for cab in cabeceras.values():
        for e in cab["embarques"]:
            e.update(cantidades.get((cab["id"], e["id"])) or {"cantidad": None, "nacionalizado": None})
            e["otras_carpetas"] = [numero_corto(x) for x in por_embarque[e["id"]] if x != cab["id"]]

    # Comprobantes de compra atados a la carpeta: la factura del proveedor (PRE) y los gastos
    for x in filas("comprobantes"):
        cab = cabeceras.get(_txt(x.get("ID_CARPETA")))
        if cab is None:
            continue
        gasto = _txt(x.get("COD_GASTO")).upper()
        estado = _txt(x.get("ESTADO")).upper()
        cab["comprobantes"].append({
            "tipo": "proveedor" if gasto in ("PRE", "") else "gasto", "gasto": gasto,
            "comprobante": _txt(x.get("T_COMP")) or _txt(x.get("TCOMP_IN_C")), "numero": _txt(x.get("N_COMP")),
            "interno": _txt(x.get("NCOMP_IN_C")).split(".")[0], "fecha": _fecha(x.get("FECHA_EMIS")),
            "proveedor": _txt(x.get("NOM_PROVEE")) or _txt(x.get("COD_PROVEE")),
            "importe": round(_num(x.get("IMP_CARPET")), 2), "total_pesos": round(_num(x.get("IMPORTE_TO")), 2) or None,
            "cotizacion": _num(x.get("COTIZACION")) or None, "despacho": _txt(x.get("DESPACHO")),
            "estado": estado, "estado_texto": PAGO.get(estado, estado), "leyenda": _txt(x.get("LEYENDA"))})
    for x in filas("gastos"):
        cab = cabeceras.get(_txt(x.get("ID_CARPETA")))
        if cab is not None:
            cod = _txt(x.get("COD_GASTO"))
            cab["gastos"].append({"codigo": cod, "descripcion": _txt(x.get("DESC_GASTO")) or cod,
                                  "importe": round(_num(x.get("IMPORTE")), 2), "sin_repartir": round(_num(x.get("PENDIENTE")), 2)})
    # Cuanto entro y cuanto queda hoy de cada partida
    saldos = {(_txt(x.get("ID_CARPETA")), _txt(x.get("N_PARTIDA"))): x for x in filas("saldos")}
    for cab in cabeceras.values():
        for d in cab["despachos"]:
            x = saldos.get((cab["id"], d["partida"]))
            d["entro"] = round(_num(x.get("DESPACHADO")), 4) if x else None
            d["queda"] = round(_num(x.get("SALDO")), 4) if x else None
            d["articulos"] = int(_num(x.get("ARTICULOS"))) if x else None

    # Los renglones
    for r in filas("renglones"):
        idc = _txt(r.get("ID_CARPETA"))
        cab = cabeceras.get(idc)
        if cab is None:
            cab = cabeceras[idc] = _cabecera_vacia(idc)
        eq = _num(r.get("CAN_EQUIVA")) or 1.0
        pedido, llego = _num(r.get("CANT_PEDID")), _num(r.get("CANT_NACIO"))
        falta = max(0.0, pedido - llego)
        precio = _num(r.get("PREC_ORIG"))
        cab["renglones"].append({
            "codigo": _txt(r.get("COD_ARTICU")), "renglon": int(_num(r.get("RENGL_CARP"))) or None,
            "pedido": round(pedido, 4), "nacionalizado": round(llego, 4), "facturado": round(_num(r.get("CANT_FACTU")), 4),
            "falta": round(falta, 4), "equivalencia": eq, "precio": round(precio, 4),
            # en unidad de stock: la cantidad de compra por la equivalencia; el precio, dividido
            "falta_stock": round(falta * eq, 4), "precio_stock": round(precio / eq, 4) if eq else None,
            "puerto_prevista": _fecha(r.get("FEC_P_PUER")), "fecha_nacionalizado": _fecha(r.get("FEC_NACION")),
            "cerrado": _si(r.get("CERRADO"))})

    # Carpetas de saldo: "PO.979/1" sigue lo que falto de la 979
    por_corto = {c["corto"]: c for c in cabeceras.values()}
    for cab in cabeceras.values():
        m = _SALDO_DE.search(cab["referencia"])
        madre = por_corto.get(m.group(1).lstrip("0")) if m else None
        if madre is not None and madre is not cab:
            cab["saldo_de"] = madre["corto"]
            madre["saldos_en"].append(cab["corto"])

    # Terminada: llego todo, o los renglones estan cerrados, o lo que falto siguio en otra carpeta
    for cab in cabeceras.values():
        rs = cab["renglones"]
        llego_algo = any(r["nacionalizado"] > EPS for r in rs) or bool(cab["despachos"])
        cab["cerrada"] = bool(rs) and (all(r["falta"] <= EPS or r["cerrado"] for r in rs)
                                       or (bool(cab["saldos_en"]) and llego_algo))
    # Ultimo movimiento: apertura, embarque o ultimo despacho. Sin ninguna fecha no se puede juzgar: no se marca.
    for cab in cabeceras.values():
        cab["despachos"].sort(key=lambda x: x["fecha"] or "")
        cab["embarques"].sort(key=lambda x: (x["fecha_embarque"] or "", x["id"]))
        cab["comprobantes"].sort(key=lambda x: (x["tipo"] != "proveedor", x["fecha"] or ""))
        fechas = [f for f in [cab["fecha"]] + [x["fecha"] for x in cab["despachos"]] + [x["fecha"] for x in cab["comprobantes"]]
                  + [x[k] for x in cab["embarques"] for k in ("fecha_embarque", "fecha_puerto")] if f and f <= hoy.isoformat()]
        cab["ultimo_movimiento"] = max(fechas) if fechas else None
        cab["sin_movimiento"] = (not cab["cerrada"] and cab["ultimo_movimiento"] is not None
                                 and cab["ultimo_movimiento"] < limite)

    por_articulo: dict[str, dict] = defaultdict(lambda: {"en_camino": 0.0, "carpetas_en_camino": [], "compras": []})
    for cab in cabeceras.values():
        for renglon in cab["renglones"]:
            a = por_articulo[renglon["codigo"]]
            pedido, llego, eq = renglon["pedido"], renglon["nacionalizado"], renglon["equivalencia"]
            if renglon["falta"] > EPS and not renglon["cerrado"] and not cab["cerrada"] and not cab["sin_movimiento"]:
                a["en_camino"] += renglon["falta_stock"]
                a["carpetas_en_camino"].append({"id": cab["id"], "carpeta": cab["numero"], "corto": cab["corto"], "fecha": cab["fecha"], "proveedor": cab["proveedor"],
                                                "falta": renglon["falta_stock"], "pedido": round(pedido * eq, 4), "llego": round(llego * eq, 4),
                                                "estado": cab["estado_texto"] or cab["estado"]})
            if renglon["precio"] > 0:
                # "A" = orden sin factura del proveedor: el precio es el de la orden, no una compra hecha
                a["compras"].append({"id": cab["id"], "carpeta": cab["numero"], "corto": cab["corto"], "fecha": cab["fecha"], "proveedor": cab["proveedor"],
                                     "moneda": cab["moneda"], "precio": renglon["precio_stock"], "precio_compra": renglon["precio"], "equivalencia": eq,
                                     "cantidad": round(pedido * eq, 4), "facturada": cab["estado"].upper() != "A"})
    for a in por_articulo.values():
        a["en_camino"] = round(a["en_camino"], 4)
        a["compras"].sort(key=lambda x: (x["fecha"] or "", x["carpeta"]), reverse=True)
        hechas = [x for x in a["compras"] if x["facturada"]]
        a["ultima_compra"] = hechas[0] if hechas else (a["compras"][0] if a["compras"] else None)
        a["compras"] = a["compras"][:10]
    carpetas = sorted(cabeceras.values(), key=lambda c: (c["fecha"] or "", c["id"]), reverse=True)
    columnas = filas("columnas")
    # proveedores de Tango (CPA01) y los de las carpetas, sin repetir, por nombre
    nombres: dict[str, str] = {}
    for n in [_txt(p.get("NOM_PROVEE")) for p in filas("proveedores")] + [c.get("proveedor") or "" for c in carpetas]:
        n = " ".join(n.split())
        if n:
            nombres.setdefault(n.upper(), n)
    return {"carpetas": carpetas, "articulos": {k: v for k, v in por_articulo.items() if k},
            "proveedores": sorted(nombres.values(), key=str.upper),
            "columnas_carpeta": [_txt(x) for x in columnas], "dias_sin_movimiento": DIAS_SIN_MOVIMIENTO,
            "errores": datos.get("errores") or {}}
