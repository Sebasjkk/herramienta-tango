"""
Historial de costos de compra: cada vez que una compra le cambio el costo a un articulo.

Se lee de la base de Tango (solo lectura, con base_tango):
  STA_AUDITORIA_COSTO_COMPRA  la auditoria que graba Tango al ingresar una compra que actualiza
         el ultimo precio de compra (PRECIO_U_*) o el de reposicion (PRECIO_REP_*) del articulo:
         el valor anterior y el actual, en pesos (_L) y en moneda extranjera (_E), con la
         factura o remito, el proveedor (CPA01) y la cotizacion.
No se leen el usuario ni la terminal que la grabaron: la pantalla no muestra personas.

Por cambio se calcula la variacion del ultimo precio de compra en dolares (si el valor en
moneda extranjera no esta, el de pesos dividido por la cotizacion). Una suba es "fuerte" si
pasa UMBRAL_SUBA %.
"""

from __future__ import annotations

import datetime
import re

UMBRAL_SUBA = 10.0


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


def sql(q) -> dict:
    try:
        return {"cambios": q(
            "SELECT a.ID_STA_AUDITORIA_COSTO_COMPRA AS ID, a.FECHA_COMPROBANTE AS FECHA, a.FECHA_INGRESO AS FECHA_INGRESO, "
            "a.COD_PROVEE AS COD_PROVEE, p.NOM_PROVEE AS NOMBRE, a.T_COMP AS T_COMP, a.N_COMP AS N_COMP, "
            "a.COD_ARTICU AS COD_ARTICU, s.DESCRIPCIO AS DESCRIPCIO, a.COTIZACION AS COTIZACION, "
            "a.PRECIO_U_L_ANTERIOR AS U_L_ANT, a.PRECIO_U_E_ANTERIOR AS U_E_ANT, "
            "a.PRECIO_U_L_ACTUAL AS U_L_ACT, a.PRECIO_U_E_ACTUAL AS U_E_ACT, "
            "a.PRECIO_REP_ANTERIOR AS REP_ANT, a.PRECIO_REP_ACTUAL AS REP_ACT "
            "FROM STA_AUDITORIA_COSTO_COMPRA a "
            "LEFT JOIN CPA01 p ON p.COD_PROVEE COLLATE DATABASE_DEFAULT = a.COD_PROVEE COLLATE DATABASE_DEFAULT "
            "LEFT JOIN STA11 s ON s.COD_ARTICU COLLATE DATABASE_DEFAULT = a.COD_ARTICU COLLATE DATABASE_DEFAULT")}
    except Exception as e:      # ErrorSQL u otra: la pantalla lo dice
        return {"cambios": [], "error": str(e)}


def _dolares(e, l, cot) -> float | None:
    e, l, cot = _num(e), _num(l), _num(cot)
    if e > 0:
        return round(e, 4)
    if l > 0 and cot > 0:
        return round(l / cot, 4)
    return None


def armar(datos: dict, hoy: datetime.date | None = None) -> dict:
    hoy = hoy or datetime.date.today()
    cambios = []
    for f in datos.get("cambios") or []:
        cod = _txt(f.get("COD_ARTICU"))
        fecha = _fecha(f.get("FECHA")) or _fecha(f.get("FECHA_INGRESO"))
        if not cod or not fecha:
            continue
        ant = _dolares(f.get("U_E_ANT"), f.get("U_L_ANT"), f.get("COTIZACION"))
        act = _dolares(f.get("U_E_ACT"), f.get("U_L_ACT"), f.get("COTIZACION"))
        rep_ant, rep_act = _num(f.get("REP_ANT")) or None, _num(f.get("REP_ACT")) or None
        if act is None and rep_act is None:
            continue
        if ant == act and rep_ant == rep_act:
            continue                                    # no cambio nada
        var = round((act - ant) / ant * 100, 1) if ant and act else None
        cambios.append({
            "id": f.get("ID"), "fecha": fecha, "dias": (hoy - datetime.date.fromisoformat(fecha)).days,
            "codigo": cod, "descripcion": _txt(f.get("DESCRIPCIO")),
            "proveedor": _txt(f.get("NOMBRE")) or _txt(f.get("COD_PROVEE")), "cod_proveedor": _txt(f.get("COD_PROVEE")),
            "comprobante": " ".join(x for x in (_txt(f.get("T_COMP")), _txt(f.get("N_COMP"))) if x),
            "anterior": ant, "actual": act, "variacion": var,
            "anterior_pesos": _num(f.get("U_L_ANT")) or None, "actual_pesos": _num(f.get("U_L_ACT")) or None,
            "reposicion_anterior": rep_ant, "reposicion_actual": rep_act,
            "fuerte": var is not None and var >= UMBRAL_SUBA,
        })
    cambios.sort(key=lambda x: (x["fecha"], _num(x["id"])), reverse=True)
    avisos = [f"No se pudo leer el historial de costos: {datos['error']}"] if datos.get("error") else []
    return {"cambios": cambios, "umbral": UMBRAL_SUBA, "avisos": avisos}
