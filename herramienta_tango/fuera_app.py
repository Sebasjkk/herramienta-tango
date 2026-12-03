"""Precios que se cambiaron directo en Tango (no desde la Herramienta).

Cada renglon de lista de precios (GVA17) guarda la fecha de su ultima modificacion (FECHA_MODI).
Los cambios que hace la Herramienta quedan en su registro (cambios_precios.jsonl). Un renglon
modificado en los ultimos dias que no aparece en el registro ese mismo dia (o el anterior o el
siguiente, por las horas) se cambio fuera de la Herramienta: en Tango o en otra PC.
"""
from __future__ import annotations

from datetime import date, timedelta

MAX_DIAS = 400
ACCIONES_RENGLON = {"cambiar precio", "agregar artículo", "quitar artículo"}
ACCIONES_LISTA = {"restaurar lista", "crear lista"}


def _n(x) -> str:
    return str(x or "").strip().upper()


def _dias_cerca(dia: str) -> list[str]:
    try:
        d = date.fromisoformat(dia)
    except ValueError:
        return [dia]
    return [(d + timedelta(days=k)).isoformat() for k in (-1, 0, 1)]


def armar(renglones: list[dict], listas: list[dict], registro: list[dict], dias: int, hoy: date | None = None) -> dict:
    hoy = hoy or date.today()
    desde = (hoy - timedelta(days=dias)).isoformat()
    tocados, listas_dia, dias_todo = set(), set(), set()
    for e in registro:
        dia = str(e.get("fecha") or "")[:10]
        accion = e.get("accion")
        if accion in ACCIONES_RENGLON:
            tocados.add((_n(e.get("lista")), _n(e.get("articulo")), dia))
        elif accion == "ajuste de precios":
            for c in e.get("cambios") or []:
                tocados.add((_n(c.get("lista")), _n(c.get("articulo")), dia))
        elif accion in ACCIONES_LISTA:
            listas_dia.add((_n(e.get("lista")), dia))
        elif accion == "revertir ajuste de precios":
            dias_todo.add(dia)
    por_id = {l.get("ID_GVA10"): l for l in listas}
    cambios = []
    for r in renglones:
        mod = str(r.get("FECHA_MODI") or "")[:10]
        if not mod or mod < desde:
            continue
        lista = por_id.get(r.get("ID_GVA10")) or {}
        nombre = lista.get("NOMBRE_LIS") or f"Lista {r.get('NRO_DE_LIS') or ''}".strip()
        codigo = str(r.get("COD_STA11") or r.get("COD_ARTICU") or "").strip()
        cerca = _dias_cerca(mod)
        if any((_n(nombre), _n(codigo), d) in tocados or (_n(nombre), d) in listas_dia or d in dias_todo for d in cerca):
            continue
        cambios.append({"lista": nombre, "id_lista": r.get("ID_GVA10"), "numero_lista": r.get("NRO_DE_LIS"),
                        "moneda": "$" if lista.get("MON_CTE", True) else "US$",
                        "codigo": codigo, "descripcion": str(r.get("DESCRIPCIO") or "").strip(),
                        "precio": r.get("PRECIO"), "modificado": mod})
    cambios.sort(key=lambda c: (c["modificado"], c["lista"], c["codigo"]), reverse=True)
    return {"cambios": cambios, "dias": dias, "desde": desde,
            "registro_desde": min((str(e.get("fecha") or "")[:10] for e in registro if e.get("fecha")), default=None)}


def precios_fuera(servicio, dias: int = 30) -> dict:
    dias = int(dias)
    if not 1 <= dias <= MAX_DIAS:
        raise ValueError(f"Los días tienen que estar entre 1 y {MAX_DIAS}.")
    editor = servicio.editor
    return armar(editor._todos_los_renglones(), editor._listas_crudas(), editor.registro.ultimos(50000), dias)
