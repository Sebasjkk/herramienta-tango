"""
Para revisar en ventas: lo que en Tango quedo abierto pero ya se hizo por otro lado, y lo que se esta demorando.

Se lee de la base de Tango (solo lectura, con base_tango) y no se corrige nada: cada caso dice que hacer en Tango.

  Remitos ya facturados que siguen pendientes
      Remitos (STA14, estado P) cuyos articulos y cantidades coinciden con una factura (GVA12/GVA53) del mismo
      cliente, de la misma fecha o posterior. Pasa cuando la factura se hizo sin aplicar el remito (por ejemplo,
      cuando Tango no dejaba facturar remitos de pedidos con varios renglones: diciembre de 2026). No se usa
      REFERENCIA_REMITO para esto porque en esos casos tambien quedo mal. Cada factura se asigna a un solo remito
      (el mas cercano en fecha).
  Remitos sin facturar
      Los demas remitos pendientes del ultimo ano (DIAS_VENTANA). Los de antes son de arrastre: nunca se cerraron
      en Tango y solo se cuentan.
  Pedidos sin entregar
      Pedidos ingresados o aprobados (GVA21 estado 1 o 2) con algun renglon pendiente de remitir (GVA03.CANT_PEN_D).
      Si lo que falta coincide con un remito del mismo cliente que no es el suyo (por ejemplo, el remito se anulo y
      se rehizo sin el pedido), se avisa que parece entregado ahi.

La pantalla filtra por dias (los que elige cada equipo); aca se devuelve todo lo del ultimo ano con su antiguedad.
"""

from __future__ import annotations

import datetime
import re

DIAS_VENTANA = 365      # remitos y pedidos mas viejos que esto no se listan (de arrastre)
DIAS_FACTURAS = 400     # facturas y remitos que se miran para buscar coincidencias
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


def numero_lindo(n: str) -> str:
    """R0000800000631 -> R 00008-00000631; A0000300013033 -> A 00003-00013033; pedido 0000000000056 -> 56."""
    t = _txt(n)
    m = re.fullmatch(r"([A-Z])(\d{5})(\d{8})", t)
    if m:
        return f"{m.group(1)} {m.group(2)}-{m.group(3)}"
    return t.lstrip("0") or t


def sql(q) -> dict:
    """Las consultas; cada parte que falle queda vacia con su error, y la pantalla lo dice."""
    c = "COLLATE DATABASE_DEFAULT"
    out: dict = {}
    partes = {
        "remitos": (
            "SELECT s.ID_STA14 AS ID, s.N_COMP AS N_COMP, s.COD_PRO_CL AS COD_CLIENT, s.FECHA_MOV AS FECHA, "
            "r.COD_ARTICU AS COD_ARTICU, r.CANTIDAD AS CANTIDAD, r.CANT_PEND AS PEND, cl.RAZON_SOCI AS NOMBRE, "
            "a.DESCRIPCIO AS DESCRIPCIO "
            "FROM STA14 s JOIN STA20 r ON r.ID_STA14 = s.ID_STA14 "
            f"LEFT JOIN GVA14 cl ON cl.COD_CLIENT {c} = s.COD_PRO_CL {c} "
            f"LEFT JOIN STA11 a ON a.COD_ARTICU {c} = r.COD_ARTICU {c} "
            "WHERE s.T_COMP = 'REM' AND s.ESTADO_MOV = 'P' AND r.COD_ARTICU <> '' "
            f"AND s.FECHA_MOV >= DATEADD(day, -{DIAS_VENTANA}, GETDATE())"),
        "remitos_viejos": (
            "SELECT COUNT(*) AS N FROM STA14 WHERE T_COMP = 'REM' AND ESTADO_MOV = 'P' "
            f"AND FECHA_MOV < DATEADD(day, -{DIAS_VENTANA}, GETDATE())"),
        "facturas": (
            "SELECT f.N_COMP AS N_COMP, f.COD_CLIENT AS COD_CLIENT, f.FECHA_EMIS AS FECHA, f.FECHA_ANU AS FECHA_ANU, "
            "f.ESTADO AS ESTADO, r.COD_ARTICU AS COD_ARTICU, r.CANTIDAD AS CANTIDAD "
            f"FROM GVA12 f JOIN GVA53 r ON r.T_COMP {c} = f.T_COMP {c} AND r.N_COMP {c} = f.N_COMP {c} "
            "WHERE f.T_COMP = 'FAC' AND r.COD_ARTICU <> '' "
            f"AND f.FECHA_EMIS >= DATEADD(day, -{DIAS_FACTURAS}, GETDATE())"),
        "pedidos": (
            "SELECT p.ID_GVA21 AS ID, p.NRO_PEDIDO AS NRO_PEDIDO, p.COD_CLIENT AS COD_CLIENT, p.FECHA_PEDI AS FECHA, "
            "p.FECHA_ENTR AS ENTREGA, p.N_REMITO AS N_REMITO, r.COD_ARTICU AS COD_ARTICU, r.CANT_PEDID AS CANTIDAD, "
            "r.CANT_PEN_D AS FALTA, cl.RAZON_SOCI AS NOMBRE, a.DESCRIPCIO AS DESCRIPCIO "
            "FROM GVA21 p JOIN GVA03 r ON r.ID_GVA21 = p.ID_GVA21 "
            f"LEFT JOIN GVA14 cl ON cl.COD_CLIENT {c} = p.COD_CLIENT {c} "
            f"LEFT JOIN STA11 a ON a.COD_ARTICU {c} = r.COD_ARTICU {c} "
            "WHERE p.ESTADO IN (1, 2) AND r.COD_ARTICU <> '' "
            f"AND p.FECHA_PEDI >= DATEADD(day, -{DIAS_VENTANA}, GETDATE())"),
        "remitos_todos": (
            "SELECT s.N_COMP AS N_COMP, s.COD_PRO_CL AS COD_CLIENT, s.FECHA_MOV AS FECHA, "
            "r.COD_ARTICU AS COD_ARTICU, r.CANTIDAD AS CANTIDAD "
            "FROM STA14 s JOIN STA20 r ON r.ID_STA14 = s.ID_STA14 "
            "WHERE s.T_COMP = 'REM' AND s.ESTADO_MOV <> 'A' AND r.COD_ARTICU <> '' "
            f"AND s.FECHA_MOV >= DATEADD(day, -{DIAS_FACTURAS}, GETDATE())"),
    }
    for clave, consulta in partes.items():
        try:
            out[clave] = q(consulta)
        except Exception as e:      # ErrorSQL u otra: lo demas igual se muestra
            out[clave], out[clave + "_error"] = [], str(e)
    return out


def _lista(datos: dict, clave: str) -> list[dict]:
    v = datos.get(clave)
    return [] if v is None else (v if isinstance(v, list) else [v])


def _firma(renglones) -> tuple:
    """Articulos y cantidades, sin importar el orden: lo que se compara entre remito, factura y pedido."""
    suma: dict = {}
    for cod, cant in renglones:
        suma[cod] = suma.get(cod, 0.0) + cant
    return tuple(sorted((cod, round(cant, 2)) for cod, cant in suma.items() if cant > EPS))


def _agrupar(filas: list[dict], clave: str = "N_COMP") -> dict:
    grupos: dict = {}
    for f in filas:
        grupos.setdefault(_txt(f.get(clave)), []).append(f)
    return grupos


def _anulada(f: dict) -> bool:
    return _fecha(f.get("FECHA_ANU")) is not None or _txt(f.get("ESTADO")).upper() in ("ANU", "A")


def armar(datos: dict, hoy: datetime.date | None = None) -> dict:
    hoy = hoy or datetime.date.today()
    dias = lambda f: (hoy - datetime.date.fromisoformat(f)).days if f else None

    # ---- facturas y remitos para comparar
    facturas = []
    for n, filas in _agrupar([f for f in _lista(datos, "facturas") if not _anulada(f)]).items():
        facturas.append({"numero": n, "cliente": _txt(filas[0].get("COD_CLIENT")), "fecha": _fecha(filas[0].get("FECHA")),
                         "firma": _firma((_txt(f.get("COD_ARTICU")), _num(f.get("CANTIDAD"))) for f in filas)})
    remitos_todos = []
    for n, filas in _agrupar(_lista(datos, "remitos_todos")).items():
        remitos_todos.append({"numero": n, "cliente": _txt(filas[0].get("COD_CLIENT")), "fecha": _fecha(filas[0].get("FECHA")),
                              "firma": _firma((_txt(f.get("COD_ARTICU")), _num(f.get("CANTIDAD"))) for f in filas)})

    # ---- remitos pendientes
    pendientes = []
    for n, filas in _agrupar(_lista(datos, "remitos")).items():
        f0 = filas[0]
        renglones = [{"codigo": _txt(f.get("COD_ARTICU")), "descripcion": _txt(f.get("DESCRIPCIO")),
                      "cantidad": round(_num(f.get("CANTIDAD")), 4), "pendiente": round(_num(f.get("PEND")), 4)} for f in filas]
        if not any(r["pendiente"] > EPS for r in renglones):
            continue
        fecha = _fecha(f0.get("FECHA"))
        pendientes.append({"id": int(_num(f0.get("ID"))), "numero": n, "numero_lindo": numero_lindo(n),
                           "codigo_cliente": _txt(f0.get("COD_CLIENT")), "cliente": _txt(f0.get("NOMBRE")),
                           "fecha": fecha, "dias": dias(fecha), "renglones": renglones,
                           "firma": _firma((r["codigo"], r["cantidad"]) for r in renglones)})

    # Cada factura se asigna a un solo remito: el pendiente mas cercano en fecha que tenga lo mismo.
    candidatos = []
    for r in pendientes:
        for fac in facturas:
            if fac["cliente"] == r["codigo_cliente"] and fac["firma"] == r["firma"] and r["fecha"] and fac["fecha"] \
                    and fac["fecha"] >= r["fecha"]:
                candidatos.append(((datetime.date.fromisoformat(fac["fecha"]) - datetime.date.fromisoformat(r["fecha"])).days,
                                   r["numero"], fac))
    usadas, asignado = set(), {}
    for _, num_remito, fac in sorted(candidatos, key=lambda x: (x[0], x[1])):
        if num_remito in asignado or fac["numero"] in usadas:
            continue
        asignado[num_remito] = fac
        usadas.add(fac["numero"])

    ya_facturados, sin_facturar = [], []
    for r in sorted(pendientes, key=lambda x: x["fecha"] or "9999"):
        r.pop("firma")
        fac = asignado.get(r["numero"])
        if fac:
            ya_facturados.append({**r, "factura": fac["numero"], "factura_lindo": numero_lindo(fac["numero"]),
                                  "factura_fecha": fac["fecha"]})
        else:
            sin_facturar.append(r)

    # ---- pedidos sin entregar
    pedidos = []
    for id_txt, filas in _agrupar(_lista(datos, "pedidos"), "ID").items():
        f0 = filas[0]
        falta = [{"codigo": _txt(f.get("COD_ARTICU")), "descripcion": _txt(f.get("DESCRIPCIO")),
                  "pedido": round(_num(f.get("CANTIDAD")), 4), "falta": round(_num(f.get("FALTA")), 4)}
                 for f in filas if _num(f.get("FALTA")) > EPS]
        if not falta:
            continue
        fecha, entrega = _fecha(f0.get("FECHA")), _fecha(f0.get("ENTREGA"))
        cli, propio = _txt(f0.get("COD_CLIENT")), _txt(f0.get("N_REMITO"))
        firma = _firma((x["codigo"], x["falta"]) for x in falta)
        parecido = sorted((x for x in remitos_todos if x["cliente"] == cli and x["firma"] == firma and x["numero"] != propio
                           and x["fecha"] and fecha and x["fecha"] >= fecha), key=lambda x: x["fecha"])
        pedidos.append({"id": int(_num(id_txt)), "numero": _txt(f0.get("NRO_PEDIDO")), "numero_lindo": numero_lindo(f0.get("NRO_PEDIDO")),
                        "codigo_cliente": cli, "cliente": _txt(f0.get("NOMBRE")), "fecha": fecha, "entrega": entrega,
                        "dias": dias(fecha), "falta": falta,
                        "parece_entregado_en": numero_lindo(parecido[0]["numero"]) if parecido else None})
    pedidos.sort(key=lambda p: p["fecha"] or "9999")

    viejos = _lista(datos, "remitos_viejos")
    avisos = [f"No se pudo leer {k.replace('_', ' ')}: {datos[k + '_error']}"
              for k in ("remitos", "remitos_viejos", "facturas", "pedidos", "remitos_todos") if datos.get(k + "_error")]
    return {"ya_facturados": ya_facturados, "remitos_sin_facturar": sin_facturar, "pedidos_sin_entregar": pedidos,
            "remitos_de_arrastre": int(_num(viejos[0].get("N"))) if viejos else 0, "dias_ventana": DIAS_VENTANA,
            "avisos": avisos}
