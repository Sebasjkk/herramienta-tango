"""
Facturas sin remito: lo facturado que todavia no se entrego (ventas) o no entro (compras).

Se lee de la base de Tango (solo lectura, con base_tango):
  GVA87  renglones de facturas de venta con FALTAN_REM: lo que falta remitir de cada renglon.
         Se une con la factura (GVA12) por T_COMP + N_COMP; el cliente sale de GVA14.
  CPA46  renglones de facturas de compra con FALTA_REM: lo facturado por el proveedor que
         todavia no entro con un remito. Se une con la factura (CPA04) por TCOMP_IN_C +
         NCOMP_IN_C; el proveedor sale de CPA01.
  CPA75  facturas de compra atadas a una carpeta de importacion: esas entran por despacho,
         asi que se marcan con su carpeta (se siguen en Importaciones).
Las facturas anuladas no se muestran. Las de hace mas de DIAS_VIEJAS dias se marcan "vieja":
suelen ser renglones que nunca se cerraron en Tango, no mercaderia que se espera.
"""

from __future__ import annotations

import datetime
import re

DIAS_VIEJAS = 365
EPS = 1e-6


def _txt(v) -> str:
    return "" if v is None else str(v).strip()


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _fecha(v) -> str | None:
    t = _txt(v)[:10]
    return t if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t) and t > "1900" else None


def _nro_interno(v) -> str:
    """NCOMP_IN_C es numero en CPA46/CPA04 y texto (a veces con ceros) en CPA75: se compara sin ceros."""
    t = _txt(v)
    m = re.fullmatch(r"(\d+)(?:\.0+)?", t)
    return (m.group(1).lstrip("0") or "0") if m else t


def _anulada(f: dict) -> bool:
    return _fecha(f.get("FECHA_ANU")) is not None or _txt(f.get("ESTADO")).upper() in ("ANU", "A")


def sql(q) -> dict:
    """Las consultas; cada parte que falle queda vacia con su error, y la pantalla lo dice."""
    out: dict = {}
    try:
        out["ventas"] = q(
            "SELECT r.T_COMP AS T_COMP, r.N_COMP AS N_COMP, r.N_RENGL_V AS RENGLON, r.COD_ARTICU AS COD_ARTICU, "
            "r.CANTIDAD AS CANTIDAD, r.FALTAN_REM AS FALTA, r.COD_DEPOSI AS DEPOSITO, r.PRECIO_NET AS PRECIO, "
            "f.FECHA_EMIS AS FECHA, f.FECHA_ANU AS FECHA_ANU, f.ESTADO AS ESTADO, f.COD_CLIENT AS COD_CLIENT, "
            "f.MON_CTE AS MON_CTE, c.RAZON_SOCI AS NOMBRE, a.DESCRIPCIO AS DESCRIPCIO "
            "FROM GVA87 r JOIN GVA12 f ON f.T_COMP COLLATE DATABASE_DEFAULT = r.T_COMP COLLATE DATABASE_DEFAULT "
            "AND f.N_COMP COLLATE DATABASE_DEFAULT = r.N_COMP COLLATE DATABASE_DEFAULT "
            "LEFT JOIN GVA14 c ON c.COD_CLIENT COLLATE DATABASE_DEFAULT = f.COD_CLIENT COLLATE DATABASE_DEFAULT "
            "LEFT JOIN STA11 a ON a.COD_ARTICU COLLATE DATABASE_DEFAULT = r.COD_ARTICU COLLATE DATABASE_DEFAULT "
            "WHERE r.FALTAN_REM > 0")
    except Exception as e:      # ErrorSQL u otra: la otra mitad igual se muestra
        out["ventas"], out["ventas_error"] = [], str(e)
    try:
        out["compras"] = q(
            "SELECT r.TCOMP_IN_C AS TCOMP_IN_C, r.NCOMP_IN_C AS NCOMP_IN_C, r.N_RENGL_C AS RENGLON, "
            "r.COD_ARTICU AS COD_ARTICU, r.CANTIDAD AS CANTIDAD, r.FALTA_REM AS FALTA, r.COD_DEPOSI AS DEPOSITO, "
            "r.PRECIO_NET AS PRECIO, f.T_COMP AS T_COMP, f.N_COMP AS N_COMP, f.FECHA_EMIS AS FECHA, "
            "f.ESTADO AS ESTADO, f.COD_PROVEE AS COD_PROVEE, f.MON_CTE AS MON_CTE, p.NOM_PROVEE AS NOMBRE, "
            "a.DESCRIPCIO AS DESCRIPCIO "
            "FROM CPA46 r JOIN CPA04 f ON f.TCOMP_IN_C COLLATE DATABASE_DEFAULT = r.TCOMP_IN_C COLLATE DATABASE_DEFAULT "
            "AND f.NCOMP_IN_C = r.NCOMP_IN_C "
            "LEFT JOIN CPA01 p ON p.COD_PROVEE COLLATE DATABASE_DEFAULT = f.COD_PROVEE COLLATE DATABASE_DEFAULT "
            "LEFT JOIN STA11 a ON a.COD_ARTICU COLLATE DATABASE_DEFAULT = r.COD_ARTICU COLLATE DATABASE_DEFAULT "
            "WHERE r.FALTA_REM > 0")
    except Exception as e:
        out["compras"], out["compras_error"] = [], str(e)
    try:
        out["carpetas"] = q("SELECT DISTINCT TCOMP_IN_C, NCOMP_IN_C, ID_CARPETA FROM CPA75")
    except Exception:
        out["carpetas"] = []
    return out


def _agrupar(filas: list[dict], clave, cabecera, hoy: datetime.date) -> list[dict]:
    limite = (hoy - datetime.timedelta(days=DIAS_VIEJAS)).isoformat()
    comprobantes: dict = {}
    for f in filas:
        if _anulada(f) or _num(f.get("FALTA")) <= EPS:
            continue
        k = clave(f)
        c = comprobantes.get(k)
        if c is None:
            c = comprobantes[k] = cabecera(f)
            c.update({"fecha": _fecha(f.get("FECHA")), "renglones": [],
                      "moneda": "$" if f.get("MON_CTE") in (True, 1, "1", "True", None) else "US$"})
            c["dias"] = (hoy - datetime.date.fromisoformat(c["fecha"])).days if c["fecha"] else None
            c["vieja"] = bool(c["fecha"] and c["fecha"] < limite)
        ren = {"renglon": int(_num(f.get("RENGLON"))), "codigo": _txt(f.get("COD_ARTICU")),
               "descripcion": _txt(f.get("DESCRIPCIO")), "deposito": _txt(f.get("DEPOSITO")),
               "cantidad": round(_num(f.get("CANTIDAD")), 4), "falta": round(_num(f.get("FALTA")), 4),
               "precio": round(_num(f.get("PRECIO")), 4) or None}
        if ren not in c["renglones"]:
            c["renglones"].append(ren)
    res = list(comprobantes.values())
    for c in res:
        c["renglones"].sort(key=lambda r: r["renglon"])
        c["importe_pendiente"] = round(sum(r["falta"] * (r["precio"] or 0) for r in c["renglones"]), 2)
    res.sort(key=lambda c: (c["vieja"], c["fecha"] or "9999"), reverse=False)
    return res


def armar(datos: dict, hoy: datetime.date | None = None) -> dict:
    hoy = hoy or datetime.date.today()
    filas = lambda k: [] if datos.get(k) is None else (datos[k] if isinstance(datos[k], list) else [datos[k]])
    ventas = _agrupar(filas("ventas"), lambda f: (_txt(f.get("T_COMP")), _txt(f.get("N_COMP"))),
                      lambda f: {"tipo": _txt(f.get("T_COMP")), "numero": _txt(f.get("N_COMP")),
                                 "codigo": _txt(f.get("COD_CLIENT")), "nombre": _txt(f.get("NOMBRE"))}, hoy)
    carpetas: dict = {}
    for x in filas("carpetas"):
        carpetas.setdefault((_txt(x.get("TCOMP_IN_C")), _nro_interno(x.get("NCOMP_IN_C"))), _txt(x.get("ID_CARPETA")))
    compras = _agrupar(filas("compras"), lambda f: (_txt(f.get("TCOMP_IN_C")), _nro_interno(f.get("NCOMP_IN_C"))),
                       lambda f: {"tipo": _txt(f.get("T_COMP")), "numero": _txt(f.get("N_COMP")),
                                  "codigo": _txt(f.get("COD_PROVEE")), "nombre": _txt(f.get("NOMBRE")),
                                  "carpeta": carpetas.get((_txt(f.get("TCOMP_IN_C")), _nro_interno(f.get("NCOMP_IN_C")))) or None},
                       hoy)
    avisos = [f"No se pudieron leer las {k}: {datos[k + '_error']}" for k in ("ventas", "compras") if datos.get(k + "_error")]
    return {"ventas": ventas, "compras": compras, "dias_viejas": DIAS_VIEJAS, "avisos": avisos}
