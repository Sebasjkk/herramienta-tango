"""
Lecturas puntuales de la base SQL de Tango, para lo que la API no informa.

Solo lectura y solo consultas fijas: la API no dice con que lista de precios se
hizo cada cotizacion o factura (probado el 20/11/2026), y la base si
(GVA08.ID_GVA10, GVA12.NRO_DE_LIS). Corre en el servidor, donde esta la
Herramienta. Cada consulta es una funcion _sql_* que recibe q (un SELECT -> filas) y
arma el resultado; los SELECT los hace sql_tango (un programa en C# que queda abierto y
conectado, o PowerShell si no esta). Nunca se escribe en la base: solo pasan SELECT.

La cuenta con la que corre la Herramienta (SYSTEM en modo servidor) necesita
permiso de lectura en la base; si no lo tiene, se devuelve el motivo.
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request
import os
import re
import sys
import time
from datetime import date, timedelta

from . import sql_tango
from .sql_tango import BaseNoDisponible, ErrorSQL

VIGENCIA = 300
_cache: dict[tuple, tuple[float, dict]] = {}


def _q(sql: str) -> list[dict]:
    """Filas de un SELECT (ver sql_tango: programa en C#, o PowerShell si no esta). ErrorSQL si falla."""
    return sql_tango.consultar(sql)


def _correr(consulta, *args) -> dict:
    """Corre una consulta (una funcion que recibe q y hace los SELECT que necesite) en esta PC."""
    if os.environ.get("HERRAMIENTA_TANGO_DEMO") == "1":
        raise BaseNoDisponible("En el modo demo no hay base de datos de Tango.")
    if sys.platform != "win32":
        raise BaseNoDisponible("La base de Tango solo se lee desde el servidor (Windows).")
    try:
        return consulta(_q, *args)
    except ErrorSQL as e:
        raise BaseNoDisponible(f"No se pudo consultar la base de Tango: {e}") from None


# ------------------------------------------------------------------ ayudas para armar las consultas
def _primero(filas: list[dict], campo: str):
    return filas[0].get(campo) if filas else None


def _texto(v) -> str:
    return "" if v is None else str(v)


def _E(v) -> str:
    """Texto listo para ir entre comillas simples en el SQL."""
    return _texto(v).replace("'", "''")


def _contiene(lista, nombre: str) -> bool:
    """Como -contains de PowerShell: sin distinguir mayusculas."""
    return str(nombre).upper() in {str(x).upper() for x in lista or []}


def _tiene(cols: list[dict]):
    """Para filas {t: tabla, c: columna} de INFORMATION_SCHEMA: tiene('STA20', 'ID_STA14')."""
    hay = {(str(x.get("t") or "").upper(), str(x.get("c") or "").upper()) for x in cols}
    return lambda t, c: (str(t).upper(), str(c).upper()) in hay

def _sql_usos_lista(q, id_lista: int, numero_lista: int) -> dict:
    return {
        "cotizaciones": q(f"SELECT TOP 50 q.ID_GVA08 AS id, q.N_COTIZ AS numero, q.FECHA_EMIS AS fecha, q.FECHA_VIG AS vigencia, q.ESTADO AS estado, q.COD_CLIENT AS codigo_cliente, c.RAZON_SOCI AS cliente FROM GVA08 q LEFT JOIN GVA14 c ON c.ID_GVA14 = q.ID_GVA14 WHERE q.ID_GVA10 = {id_lista} ORDER BY q.FECHA_EMIS DESC"),
        "cotizaciones_total": _primero(q(f"SELECT COUNT(*) AS n FROM GVA08 WHERE ID_GVA10 = {id_lista}"), "n"),
        "facturas_por_anio": q(f"SELECT YEAR(FECHA_EMIS) AS anio, COUNT(*) AS n FROM GVA12 WHERE NRO_DE_LIS = {numero_lista} GROUP BY YEAR(FECHA_EMIS) ORDER BY 1"),
    }


def _usos_local(id_lista: int, numero_lista: int) -> dict:
    """Cotizaciones (GVA08) y facturas (GVA12, por año) que usan la lista."""
    id_lista, numero_lista = int(id_lista), int(numero_lista)     # enteros: nada de texto libre en el SQL
    clave = ("usos", id_lista, numero_lista)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA:
        return _cache[clave][1]
    datos = _correr(_sql_usos_lista, id_lista, numero_lista)
    for campo in ("cotizaciones", "facturas_por_anio"):
        v = datos.get(campo)
        datos[campo] = [] if v is None else (v if isinstance(v, list) else [v])
    _cache[clave] = (time.time(), datos)
    return datos


def _sql_comprobantes(q, numero_lista: int, anio: int) -> dict:
    return {"filas": q(f"SELECT TOP 500 f.*, c.RAZON_SOCI AS RAZON_CLIENTE FROM GVA12 f LEFT JOIN GVA14 c ON c.COD_CLIENT = f.COD_CLIENT WHERE f.NRO_DE_LIS = {numero_lista} AND YEAR(f.FECHA_EMIS) = {anio} ORDER BY f.FECHA_EMIS, f.N_COMP")}

def _sql_renglones(q, t_comp: str, n_comp: str) -> dict:
    return {"filas": q(f"SELECT r.*, a.DESCRIPCIO AS DESC_ARTICULO FROM GVA53 r LEFT JOIN STA11 a ON a.COD_ARTICU = r.COD_ARTICU WHERE r.T_COMP = '{t_comp}' AND r.N_COMP = '{n_comp}'")}

_TIPOS = {"FAC": "Factura", "N/C": "Nota de crédito", "N/D": "Nota de débito", "REM": "Remito", "REC": "Recibo",
          "AJU": "Ajuste", "PED": "Pedido", "TIN": "Toma de inventario", "TRA": "Transferencia", "TRF": "Transferencia",
          "DEV": "Devolución", "EGR": "Egreso", "ING": "Ingreso", "RCP": "Recepción", "RCO": "Remito de compra",
          "DES": "Despacho", "IMP": "Importación"}


def _filas(datos: dict) -> list[dict]:
    v = datos.get("filas")
    return [] if v is None else (v if isinstance(v, list) else [v])


def _campo(fila: dict, *nombres, defecto=None):
    for n in nombres:
        if fila.get(n) not in (None, ""):
            return fila[n]
    return defecto


def _numero_comprobante(n: str) -> str:
    """'A000100001234' -> 'A 0001-00001234' (como lo muestra Tango)."""
    n = (n or "").strip()
    m = re.fullmatch(r"([A-Z]?)\s*(\d{4,5})(\d{8})", n)
    return f"{m.group(1)} {m.group(2)[-4:]}-{m.group(3)}".strip() if m else n


def _comprobantes_local(numero_lista: int, anio: int) -> list[dict]:
    """Comprobantes de venta (GVA12) de un año hechos con la lista."""
    numero_lista, anio = int(numero_lista), int(anio)
    clave = ("comprobantes", numero_lista, anio)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA:
        return _cache[clave][1]
    filas = _filas(_correr(_sql_comprobantes, numero_lista, anio))
    res = []
    for f in filas:
        t = str(f.get("T_COMP") or "").strip()
        res.append({"t_comp": t, "tipo": _TIPOS.get(t, t), "n_comp": str(f.get("N_COMP") or "").rstrip(),   # tal cual (puede empezar con espacio)
                    "numero": _numero_comprobante(str(f.get("N_COMP") or "")), "fecha": f.get("FECHA_EMIS"),
                    "codigo_cliente": str(f.get("COD_CLIENT") or "").strip(), "cliente": f.get("RAZON_CLIENTE") or "",
                    "importe": _campo(f, "IMPORTE", "IMPORTE_TOTAL"), "moneda": "U$S" if f.get("MON_CTE") is False else "$"})
    _cache[clave] = (time.time(), res)
    return res


_T_COMP = re.compile(r"[A-Z/]{1,3}")
_N_COMP = re.compile(r"[A-Z0-9 ]{1,14}")


def _renglones_validar(t_comp: str, n_comp: str) -> tuple[str, str]:
    t_comp, n_comp = (t_comp or "").strip().upper(), (n_comp or "").rstrip().upper()
    if not _T_COMP.fullmatch(t_comp) or not _N_COMP.fullmatch(n_comp):
        raise ValueError("Comprobante inválido.")
    return t_comp, n_comp


def _renglones_local(t_comp: str, n_comp: str) -> list[dict]:
    """Renglones (GVA53) de un comprobante. Los textos se validan antes de ir al SQL."""
    t_comp, n_comp = _renglones_validar(t_comp, n_comp)
    clave = ("renglones", t_comp, n_comp)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA:
        return _cache[clave][1]
    filas = _filas(_correr(_sql_renglones, t_comp, n_comp))
    filas.sort(key=lambda f: _campo(f, "N_RENGL_V", "RENGLON", defecto=0) or 0)
    res = [{"codigo": str(f.get("COD_ARTICU") or "").strip(), "descripcion": f.get("DESC_ARTICULO") or "",
            "cantidad": _campo(f, "CANTIDAD", "CANT_FACT", defecto=0),
            "precio": _campo(f, "PRECIO_NET", "PRECIO", "PRECIO_PAN")} for f in filas]
    _cache[clave] = (time.time(), res)
    return res



# ------------------------------------------------------------------ movimientos de un articulo
# STA14: cabecera del movimiento de stock (comprobante, fecha, cliente o proveedor)
# STA20: renglones (articulo, cantidad, deposito, E/S)
# La forma de unirlas cambio entre versiones de Tango (ID_STA14 o TCOMP_IN_S + NCOMP_IN_S) y no
# todas las bases tienen los mismos nombres de columna: se prueba de la consulta mas completa a la
# mas simple y se usa la primera que funcione. Todas son SELECT: nunca se escribe.
def _sql_movimientos(q, codigo: str) -> dict:
    n = MAX_MOVIMIENTOS
    consultas = [
        f"SELECT TOP {n} c.T_COMP AS C_T_COMP, c.N_COMP AS C_N_COMP, c.FECHA_MOV AS C_FECHA, c.COD_PRO_CL AS C_COD, g.RAZON_SOCI AS C_CLIENTE, p.NOM_PROVEE AS C_PROVEEDOR, d.NOMBRE_SUC AS C_DEPOSITO, r.* FROM STA20 r JOIN STA14 c ON c.ID_STA14 = r.ID_STA14 LEFT JOIN GVA14 g ON g.COD_CLIENT = c.COD_PRO_CL LEFT JOIN CPA01 p ON p.COD_PROVEE = c.COD_PRO_CL LEFT JOIN STA22 d ON d.COD_SUCURS = r.COD_DEPOSI WHERE r.COD_ARTICU = '{codigo}' ORDER BY c.FECHA_MOV DESC, c.ID_STA14 DESC",
        f"SELECT TOP {n} c.T_COMP AS C_T_COMP, c.N_COMP AS C_N_COMP, c.FECHA_MOV AS C_FECHA, c.COD_PRO_CL AS C_COD, g.RAZON_SOCI AS C_CLIENTE, r.* FROM STA20 r JOIN STA14 c ON c.ID_STA14 = r.ID_STA14 LEFT JOIN GVA14 g ON g.COD_CLIENT = c.COD_PRO_CL WHERE r.COD_ARTICU = '{codigo}' ORDER BY c.FECHA_MOV DESC, c.ID_STA14 DESC",
        f"SELECT TOP {n} c.T_COMP AS C_T_COMP, c.N_COMP AS C_N_COMP, c.FECHA_MOV AS C_FECHA, c.COD_PRO_CL AS C_COD, r.* FROM STA20 r JOIN STA14 c ON c.TCOMP_IN_S = r.TCOMP_IN_S AND c.NCOMP_IN_S = r.NCOMP_IN_S WHERE r.COD_ARTICU = '{codigo}' ORDER BY c.FECHA_MOV DESC",
        f"SELECT TOP {n} r.* FROM STA20 r WHERE r.COD_ARTICU = '{codigo}' ORDER BY r.FECHA_MOV DESC",
    ]
    ultimo = ""
    for i, sql in enumerate(consultas):
        try:
            return {"filas": q(sql), "consulta": i}
        except ErrorSQL as e:
            ultimo = str(e)
    raise ErrorSQL(f"Movimientos: {ultimo}")
MAX_MOVIMIENTOS = 300
_COD_ARTICULO = re.compile(r"[A-Za-z0-9 ._/\-]{1,20}")


def _validar_articulo(codigo: str) -> str:
    codigo = (codigo or "").strip()
    if not _COD_ARTICULO.fullmatch(codigo):
        raise ValueError("Código de artículo inválido.")
    return codigo


def _movimientos_local(codigo: str) -> list[dict]:
    """Ultimos movimientos de stock de un articulo, del mas nuevo al mas viejo."""
    codigo = _validar_articulo(codigo)
    clave = ("movimientos", codigo)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA:
        return _cache[clave][1]
    filas = _filas(_correr(_sql_movimientos, codigo))
    res = []
    for f in filas:
        t = str(_campo(f, "C_T_COMP", "T_COMP", defecto="")).strip()
        tipo_mov = str(f.get("TIPO_MOV") or "").strip().upper()
        cantidad = _campo(f, "CANTIDAD", "CANT_STOCK", defecto=0) or 0
        try:
            cantidad = float(cantidad)
        except (TypeError, ValueError):
            cantidad = 0.0
        partida = next((str(v).strip() for k, v in f.items() if "PARTIDA" in k.upper() and v not in (None, "")), "")
        res.append({
            "fecha": _campo(f, "C_FECHA", "FECHA_MOV"),
            "t_comp": t, "tipo": _TIPOS.get(t, t),
            "numero": _numero_comprobante(str(_campo(f, "C_N_COMP", "N_COMP", defecto=""))),
            "entrada": tipo_mov != "S",
            "cantidad": round(abs(cantidad), 4) * (-1 if tipo_mov == "S" else 1),
            "deposito": str(_campo(f, "C_DEPOSITO", "COD_DEPOSI", defecto="")).strip(),
            "tercero": str(_campo(f, "C_CLIENTE", "C_PROVEEDOR", "C_COD", defecto="")).strip(),
            "partida": partida,
        })
    _cache[clave] = (time.time(), res)
    return res


# ------------------------------------------------------------------ remitos de un pedido
# El pedido (GVA21) guarda solo el ultimo remito. Para ver todas las entregas hay que buscar
# los renglones de stock (STA20) o las cabeceras (STA14) que apuntan al pedido. El nombre de esa
# columna cambia entre versiones de Tango: se mira cuales existen y se usa la primera que este.
# El numero del pedido se toma de GVA21 dentro del mismo SQL (por su ID, que es un entero).
def _sql_remitos_pedido(q, id_pedido: int) -> dict:
    out: dict = {}
    cols = q("SELECT TABLE_NAME AS t, COLUMN_NAME AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME IN ('STA14','STA20') AND (COLUMN_NAME LIKE '%PEDI%' OR COLUMN_NAME LIKE '%GVA21%')")
    out["columnas"] = [f"{x.get('t')}.{x.get('c')}" for x in cols]
    # GVA106: cuanto de cada renglon del pedido salio en cada remito (encontrado el 26/11/2026)
    try:
        out["filas"] = q(f"SELECT c.T_COMP AS T_COMP, c.N_COMP AS N_COMP, c.FECHA_MOV AS FECHA, d.COD_ARTICU AS COD_ARTICU, g.CANT_REM AS CANTIDAD, 'S' AS TIPO_MOV FROM GVA106 g JOIN GVA21 p ON p.NRO_PEDIDO COLLATE DATABASE_DEFAULT = g.NRO_PEDIDO COLLATE DATABASE_DEFAULT AND p.TALON_PED = g.TALON_PED JOIN STA14 c ON c.TCOMP_IN_S COLLATE DATABASE_DEFAULT = g.TCOMP_IN_S COLLATE DATABASE_DEFAULT AND c.NCOMP_IN_S COLLATE DATABASE_DEFAULT = g.NCOMP_IN_S COLLATE DATABASE_DEFAULT LEFT JOIN GVA03 d ON d.NRO_PEDIDO COLLATE DATABASE_DEFAULT = g.NRO_PEDIDO COLLATE DATABASE_DEFAULT AND d.TALON_PED = g.TALON_PED AND d.N_RENGLON = g.N_RENG_PED WHERE p.ID_GVA21 = {id_pedido} ORDER BY c.FECHA_MOV, c.N_COMP")
        out["relacion"] = True
        out["origen"] = "GVA106"
        return out
    except ErrorSQL as e:
        out["gva106_error"] = str(e)
    tiene = _tiene(cols)
    nro = f"(SELECT NRO_PEDIDO FROM GVA21 WHERE ID_GVA21 = {id_pedido})"
    sel = "c.T_COMP AS T_COMP, c.N_COMP AS N_COMP, c.FECHA_MOV AS FECHA, r.COD_ARTICU AS COD_ARTICU, r.CANTIDAD AS CANTIDAD, r.TIPO_MOV AS TIPO_MOV"
    union = "c.ID_STA14 = r.ID_STA14" if tiene("STA20", "ID_STA14") else "c.TCOMP_IN_S = r.TCOMP_IN_S AND c.NCOMP_IN_S = r.NCOMP_IN_S"
    sql = None
    if tiene("STA20", "ID_GVA21"):
        sql = f"SELECT {sel} FROM STA20 r JOIN STA14 c ON {union} WHERE r.ID_GVA21 = {id_pedido}"
    elif tiene("STA14", "ID_GVA21"):
        sql = f"SELECT {sel} FROM STA20 r JOIN STA14 c ON {union} WHERE c.ID_GVA21 = {id_pedido}"
    else:
        for c in ("NRO_PEDIDO", "N_PEDIDO", "NRO_PEDI"):
            if tiene("STA20", c):
                sql = f"SELECT {sel} FROM STA20 r JOIN STA14 c ON {union} WHERE r.{c} = {nro}"
                break
            if tiene("STA14", c):
                sql = f"SELECT {sel} FROM STA20 r JOIN STA14 c ON {union} WHERE c.{c} = {nro}"
                break
    if sql:
        out["filas"] = q(sql + " ORDER BY c.FECHA_MOV, c.N_COMP")
        out["relacion"] = True
    else:
        out["filas"] = []
        out["relacion"] = False
    return out


def _remitos_pedido_local(id_pedido: int) -> dict:
    """Comprobantes de stock (remitos, devoluciones) hechos contra un pedido, agrupados por comprobante."""
    id_pedido = int(id_pedido)
    clave = ("remitos_pedido", id_pedido)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA:
        return _cache[clave][1]
    datos = _correr(_sql_remitos_pedido, id_pedido)
    comprobantes: dict[tuple, dict] = {}
    for f in _filas(datos):
        t = str(f.get("T_COMP") or "").strip()
        n = str(f.get("N_COMP") or "")
        c = comprobantes.setdefault((t, n), {"t_comp": t, "tipo": _TIPOS.get(t, t), "numero": _numero_comprobante(n), "n_comp": n.strip(),
                                             "fecha": f.get("FECHA"), "renglones": []})
        try:
            cant = abs(float(f.get("CANTIDAD") or 0))
        except (TypeError, ValueError):
            cant = 0.0
        # Un remito saca del stock (S); una devolucion vuelve a entrar (E) y resta de lo entregado
        signo = 1 if str(f.get("TIPO_MOV") or "S").strip().upper() == "S" else -1
        c["renglones"].append({"codigo": str(f.get("COD_ARTICU") or "").strip(), "cantidad": round(cant * signo, 4)})
    columnas = datos.get("columnas") or []
    res = {"relacion": bool(datos.get("relacion")), "comprobantes": list(comprobantes.values()),
           "columnas": columnas if isinstance(columnas, list) else [columnas]}
    _cache[clave] = (time.time(), res)
    return res


# ------------------------------------------------------------------ remitos: pedido de cada uno y renglones
# Que pedido (o pedidos) tiene cada remito del ultimo año. Misma deteccion de columnas que
# _REMITOS_PEDIDO: la relacion puede estar en STA20 o STA14, por ID_GVA21 o por numero.
def _sql_remitos_con_pedido(q) -> dict:
    out: dict = {}
    desde = "DATEADD(day, -400, GETDATE())"
    gva55 = "SELECT DISTINCT g.N_COMP COLLATE DATABASE_DEFAULT AS N_COMP, p.ID_GVA21 AS ID_PEDIDO, p.NRO_PEDIDO COLLATE DATABASE_DEFAULT AS NRO_PEDIDO FROM GVA55 g JOIN GVA21 p ON p.NRO_PEDIDO COLLATE DATABASE_DEFAULT = g.NRO_PEDIDO COLLATE DATABASE_DEFAULT AND p.TALON_PED = g.TALON_PED WHERE g.T_COMP = 'REM' AND g.FECHA_PEDI >= DATEADD(day, -800, GETDATE())"
    # REFERENCIA_REMITO (TIPO P = pedido) une el remito (ID_STA14) con el pedido (talonario + numero).
    # GVA55 (remito por numero) queda como respaldo. Encontrado con el diagnostico del 26/11/2026.
    try:
        out["filas"] = q(f"SELECT DISTINCT c.N_COMP COLLATE DATABASE_DEFAULT AS N_COMP, p.ID_GVA21 AS ID_PEDIDO, p.NRO_PEDIDO COLLATE DATABASE_DEFAULT AS NRO_PEDIDO FROM REFERENCIA_REMITO r JOIN STA14 c ON c.ID_STA14 = r.ID_STA14 JOIN GVA21 p ON p.NRO_PEDIDO COLLATE DATABASE_DEFAULT = r.NRO_PEDIDO COLLATE DATABASE_DEFAULT AND p.TALON_PED = r.TALON_PED WHERE r.TIPO = 'P' AND c.T_COMP = 'REM' AND c.FECHA_MOV >= {desde} UNION SELECT DISTINCT g.N_COMP COLLATE DATABASE_DEFAULT, p.ID_GVA21, p.NRO_PEDIDO COLLATE DATABASE_DEFAULT FROM GVA55 g JOIN GVA21 p ON p.NRO_PEDIDO COLLATE DATABASE_DEFAULT = g.NRO_PEDIDO COLLATE DATABASE_DEFAULT AND p.TALON_PED = g.TALON_PED WHERE g.T_COMP = 'REM' AND g.FECHA_PEDI >= DATEADD(day, -800, GETDATE())")
    except ErrorSQL as e:
        out["referencia_error"] = str(e)
        out["filas"] = q(gva55)
    out["relacion"] = True
    # Factura de cada remito: GVA107 (remitos que salen de un pedido) y GVA54 (renglon del remito ->
    # renglon de la factura, para los demas). Encontradas con los diagnosticos del 26/11/2026.
    try:
        out["facturas"] = q(f"SELECT DISTINCT c.N_COMP COLLATE DATABASE_DEFAULT AS N_COMP, f.TCOMP_V COLLATE DATABASE_DEFAULT AS T_COMP, f.NCOMP_V COLLATE DATABASE_DEFAULT AS N_FAC FROM GVA107 f JOIN STA14 c ON c.TCOMP_IN_S COLLATE DATABASE_DEFAULT = f.TCOMP_IN_S COLLATE DATABASE_DEFAULT AND c.NCOMP_IN_S COLLATE DATABASE_DEFAULT = f.NCOMP_IN_S COLLATE DATABASE_DEFAULT WHERE c.T_COMP = 'REM' AND c.FECHA_MOV >= {desde} UNION SELECT DISTINCT c.N_COMP COLLATE DATABASE_DEFAULT, f.T_COMP_V COLLATE DATABASE_DEFAULT, f.N_COMP COLLATE DATABASE_DEFAULT FROM GVA54 f JOIN STA14 c ON c.TCOMP_IN_S COLLATE DATABASE_DEFAULT = f.TCOMP_IN_S COLLATE DATABASE_DEFAULT AND c.NCOMP_IN_S COLLATE DATABASE_DEFAULT = f.NCOMP_IN_S COLLATE DATABASE_DEFAULT WHERE c.T_COMP = 'REM' AND c.FECHA_MOV >= {desde}")
    except ErrorSQL as e:
        out["facturas"] = []
        out["facturas_error"] = str(e)
    # Remitos anulados: la consulta Live de comprobantes de venta no los trae. Anulado = FECHA_ANU cargada
    # (los vigentes tienen 1800-01-01) o ESTADO_MOV = A.
    try:
        out["anulados"] = q(f"SELECT c.ID_STA14 AS ID_STA14, c.N_COMP AS N_COMP, c.FECHA_MOV AS FECHA, c.FECHA_ANU AS FECHA_ANU, c.USUARIO_ANU AS USUARIO_ANU, c.COD_PRO_CL AS COD_CLIENT, c.ID_GVA14 AS ID_GVA14, cl.RAZON_SOCI AS RAZON_SOCI FROM STA14 c LEFT JOIN GVA14 cl ON cl.COD_CLIENT COLLATE DATABASE_DEFAULT = c.COD_PRO_CL COLLATE DATABASE_DEFAULT WHERE c.T_COMP = 'REM' AND c.FECHA_MOV >= {desde} AND (c.FECHA_ANU > '1900-01-01' OR c.ESTADO_MOV = 'A')")
    except ErrorSQL as e:
        out["anulados"] = []
        out["anulados_error"] = str(e)
    # Remitos que Tango ya marca como facturados (STA14.ESTADO_MOV = F), aunque no se encuentre la factura
    try:
        out["estado_f"] = q(f"SELECT c.N_COMP COLLATE DATABASE_DEFAULT AS N_COMP FROM STA14 c WHERE c.T_COMP = 'REM' AND c.ESTADO_MOV = 'F' AND c.FECHA_MOV >= {desde}")
    except ErrorSQL:
        out["estado_f"] = []
    # Posible factura de los remitos pendientes: factura del mismo cliente, por el mismo importe sin impuestos
    # (GVA12.IMPORTE_GR = STA14.IMPORTE_TOTAL_CON_IMPUESTOS, que en el remito es el neto), de 5 dias antes a 45 despues.
    # Caso visto el 26/11/2026: remito 596 de SCIPIO y factura A 0003-00013004, hecha sin elegir el remito.
    try:
        out["posibles"] = q(f"SELECT c.N_COMP COLLATE DATABASE_DEFAULT AS N_COMP, f.T_COMP COLLATE DATABASE_DEFAULT AS T_COMP, f.N_COMP COLLATE DATABASE_DEFAULT AS N_FAC, f.FECHA_EMIS AS FECHA, f.ESTADO_STK AS ESTADO_STK FROM STA14 c JOIN GVA12 f ON f.COD_CLIENT COLLATE DATABASE_DEFAULT = c.COD_PRO_CL COLLATE DATABASE_DEFAULT AND f.T_COMP = 'FAC' AND f.FECHA_EMIS BETWEEN DATEADD(day, -5, c.FECHA_MOV) AND DATEADD(day, 45, c.FECHA_MOV) AND ABS(f.IMPORTE_GR - c.IMPORTE_TOTAL_CON_IMPUESTOS) <= 1 WHERE c.T_COMP = 'REM' AND c.ESTADO_MOV <> 'F' AND c.IMPORTE_TOTAL_CON_IMPUESTOS > 0 AND c.FECHA_MOV >= {desde}")
    except ErrorSQL as e:
        out["posibles"] = []
        out["posibles_error"] = str(e)
    # Facturas hechas directo sobre el pedido, sin remito (el cliente paga antes de que se entregue):
    # GVA55 une comprobantes con pedidos, igual que para los remitos. ESTADO_STK = P: falta entregar.
    fac_ped = ("SELECT DISTINCT g.T_COMP COLLATE DATABASE_DEFAULT AS T_COMP, g.N_COMP COLLATE DATABASE_DEFAULT AS N_FAC, p.ID_GVA21 AS ID_PEDIDO "
               "FROM GVA55 g JOIN GVA21 p ON p.NRO_PEDIDO COLLATE DATABASE_DEFAULT = g.NRO_PEDIDO COLLATE DATABASE_DEFAULT AND p.TALON_PED = g.TALON_PED "
               "WHERE g.T_COMP = 'FAC' AND g.FECHA_PEDI >= DATEADD(day, -800, GETDATE())")
    try:
        out["facturas_pedido"] = q(f"SELECT x.T_COMP AS T_COMP, x.N_FAC AS N_FAC, x.ID_PEDIDO AS ID_PEDIDO, f.FECHA_EMIS AS FECHA, f.ESTADO_STK AS ESTADO_STK "
                                   f"FROM ({fac_ped}) x LEFT JOIN GVA12 f ON f.T_COMP COLLATE DATABASE_DEFAULT = x.T_COMP AND f.N_COMP COLLATE DATABASE_DEFAULT = x.N_FAC")
    except ErrorSQL as e:
        out["facturas_pedido"] = []
        out["facturas_pedido_error"] = str(e)
    # Si estan pagas: sus cuotas (GVA46). Pagada = tiene cuotas y todas canceladas (ESTADO_VTO = CAN).
    # Sin cuotas no se sabe (contado, o la tabla no es lo que se supone): no se da por pagada.
    if out["facturas_pedido"]:
        try:
            out["pagos"] = q(f"SELECT v.T_COMP COLLATE DATABASE_DEFAULT AS T_COMP, v.N_COMP COLLATE DATABASE_DEFAULT AS N_FAC, COUNT(*) AS CUOTAS, "
                             f"SUM(CASE WHEN ISNULL(v.ESTADO_VTO, '') COLLATE DATABASE_DEFAULT <> 'CAN' THEN v.IMPORTE_VT ELSE 0 END) AS PENDIENTE "
                             f"FROM GVA46 v JOIN (SELECT DISTINCT T_COMP, N_FAC FROM ({fac_ped}) y) x ON x.T_COMP = v.T_COMP COLLATE DATABASE_DEFAULT "
                             f"AND x.N_FAC = v.N_COMP COLLATE DATABASE_DEFAULT GROUP BY v.T_COMP, v.N_COMP")
        except ErrorSQL as e:
            out["pagos"] = []
            out["pagos_error"] = str(e)
    return out

# Renglones de un remito (por ID_STA14) con su descripcion y, si se encuentra la tabla, sus partidas.
def _tabla_partidas(cols: list[dict], excluir: tuple[str, ...]) -> list[str]:
    """Tablas STA (sin las de 'excluir') con N_PARTIDA, COD_ARTICU, CANTIDAD y el comprobante interno."""
    tiene = _tiene(cols)
    tablas: list[str] = []
    for x in cols:
        t = str(x.get("t") or "")
        if str(x.get("c") or "").upper() == "N_PARTIDA" and t.upper() not in excluir and t not in tablas:
            tablas.append(t)
    return [t for t in tablas if all(tiene(t, c) for c in ("NCOMP_IN_S", "TCOMP_IN_S", "COD_ARTICU", "CANTIDAD"))]


def _sql_renglones_remito(q, id_remito: int) -> dict:
    out: dict = {}
    cols = q("SELECT TABLE_NAME AS t, COLUMN_NAME AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME LIKE 'STA%' AND COLUMN_NAME IN ('ID_STA14','N_PARTIDA','NCOMP_IN_S','TCOMP_IN_S','COD_ARTICU','CANTIDAD')")
    tiene = _tiene(cols)
    union = "c.ID_STA14 = r.ID_STA14" if tiene("STA20", "ID_STA14") else "c.TCOMP_IN_S = r.TCOMP_IN_S AND c.NCOMP_IN_S = r.NCOMP_IN_S"
    out["renglones"] = q(f"SELECT r.COD_ARTICU AS COD_ARTICU, a.DESCRIPCIO AS DESCRIPCION, r.CANTIDAD AS CANTIDAD, r.TIPO_MOV AS TIPO_MOV FROM STA20 r JOIN STA14 c ON {union} LEFT JOIN STA11 a ON a.COD_ARTICU = r.COD_ARTICU WHERE c.ID_STA14 = {id_remito}")
    t = _tabla_partidas(cols, ("STA20", "STA08"))
    out["tabla_partidas"] = t[0] if t else None
    out["partidas"] = []
    if t:
        try:
            out["partidas"] = q(f"SELECT x.COD_ARTICU AS COD_ARTICU, x.N_PARTIDA AS N_PARTIDA, x.CANTIDAD AS CANTIDAD FROM {t[0]} x JOIN STA14 c ON c.TCOMP_IN_S = x.TCOMP_IN_S AND c.NCOMP_IN_S = x.NCOMP_IN_S WHERE c.ID_STA14 = {id_remito}")
        except ErrorSQL as e:
            out["partidas_error"] = str(e)
    return out


# Diagnostico: que une un remito con su pedido. Se parte de un par conocido (el ultimo remito
# que el pedido guarda) y se busca en toda la base: las columnas con "PEDI"/"GVA21" y, en cada
# tabla que las tenga, las filas que apuntan a ese pedido. Solo lectura.
# Diagnostico: donde queda la factura de un remito sin pedido. Busca el numero del remito
# (N_COMP y el numero interno NCOMP_IN_S) en todas las columnas de texto con nombre de
# comprobante o remito, y trae las facturas del cliente cercanas a la fecha. Solo lectura.
def _sql_diag_factura_remito(q, id_remito: int) -> dict:
    out: dict = {}
    out["remito"] = q(f"SELECT * FROM STA14 WHERE ID_STA14 = {id_remito}")
    if not out["remito"]:
        out["error"] = "No encontré ese remito."
        return out
    r = out["remito"][0]
    ncomp, nin, tin, cli, fec = (_E(r.get("N_COMP")), _E(r.get("NCOMP_IN_S")), _E(r.get("TCOMP_IN_S")),
                                 _E(r.get("COD_PRO_CL")), _E(r.get("FECHA_MOV")))
    cols = q("SELECT c.TABLE_NAME AS t, c.COLUMN_NAME AS c FROM INFORMATION_SCHEMA.COLUMNS c JOIN INFORMATION_SCHEMA.TABLES x ON x.TABLE_NAME = c.TABLE_NAME AND x.TABLE_TYPE = 'BASE TABLE' WHERE c.DATA_TYPE IN ('varchar','char','nvarchar','nchar') AND c.CHARACTER_MAXIMUM_LENGTH BETWEEN 8 AND 40 AND (c.COLUMN_NAME LIKE '%COMP%' OR c.COLUMN_NAME LIKE '%REMI%' OR c.COLUMN_NAME LIKE '%REM%') AND c.TABLE_NAME NOT IN ('STA14','STA20')")
    por_tabla: dict[str, list[str]] = {}
    for x in cols:
        por_tabla.setdefault(x.get("t"), []).append(str(x.get("c") or ""))
    out["coincidencias"] = []
    for x in cols:
        t, c = x.get("t"), str(x.get("c") or "")
        if re.search("IN_S", c, re.I):
            if re.match("T", c, re.I):
                continue
            w = f"[{c}] COLLATE DATABASE_DEFAULT = '{nin}'"
            tc = next((k for k in por_tabla[t] if re.match(r"TCOMP.*IN_S", k, re.I)), None)
            if tc:
                w += f" AND [{tc}] COLLATE DATABASE_DEFAULT = '{tin}'"
        else:
            w = f"[{c}] COLLATE DATABASE_DEFAULT = '{ncomp}'"
        try:
            n = _primero(q(f"SELECT COUNT(*) AS n FROM [{t}] WHERE {w}"), "n") or 0
            if n > 0:
                out["coincidencias"].append({"tabla": t, "columna": c, "filas": n, "ejemplo": q(f"SELECT TOP 3 * FROM [{t}] WHERE {w}")})
        except ErrorSQL:
            pass
    out["facturas_cliente"] = q(f"SELECT TOP 8 * FROM GVA12 WHERE COD_CLIENT = '{cli}' AND T_COMP IN ('FAC','N/D') AND FECHA_EMIS BETWEEN DATEADD(day, -15, '{fec}') AND DATEADD(day, 60, '{fec}') ORDER BY FECHA_EMIS")
    return out


def _diag_factura_remito_local(id_remito: int) -> dict:
    datos = _correr(_sql_diag_factura_remito, int(id_remito))
    if datos.get("error"):
        return {"error": datos["error"]}
    return {"remito": [_sin_vacios(f) for f in _como_lista(datos.get("remito"))],
            "coincidencias": [{**{k: v for k, v in c.items() if k != "ejemplo"},
                               "ejemplo": [_sin_vacios(f) for f in _como_lista(c.get("ejemplo"))]}
                              for c in _como_lista(datos.get("coincidencias"))],
            "facturas_cliente": [_sin_vacios(f) for f in _como_lista(datos.get("facturas_cliente"))]}


def diag_factura_remito(id_remito: int) -> dict:
    if es_servidor():
        return _diag_factura_remito_local(id_remito)
    return _remoto("diag_factura_remito", {"remito": int(id_remito)}, tiempo=260)


def _sql_diag_pedido_remito(q, id_pedido: int, id_remito: int) -> dict:
    out: dict = {}
    out["pedido"] = q(f"SELECT * FROM GVA21 WHERE ID_GVA21 = {id_pedido}")
    out["remito"] = q(f"SELECT * FROM STA14 WHERE ID_STA14 = {id_remito}")
    nro = _texto(out["pedido"][0].get("NRO_PEDIDO")) if out["pedido"] else ""
    out["columnas"] = q("SELECT c.TABLE_NAME AS t, c.COLUMN_NAME AS c, c.DATA_TYPE AS tipo FROM INFORMATION_SCHEMA.COLUMNS c JOIN INFORMATION_SCHEMA.TABLES x ON x.TABLE_NAME = c.TABLE_NAME AND x.TABLE_TYPE = 'BASE TABLE' WHERE (c.COLUMN_NAME LIKE '%PEDI%' OR c.COLUMN_NAME LIKE '%GVA21%' OR c.COLUMN_NAME LIKE '%GVA03%') AND c.TABLE_NAME NOT IN ('GVA21')")
    out["coincidencias"] = []
    for x in out["columnas"]:
        t, c, tipo = x.get("t"), str(x.get("c") or ""), str(x.get("tipo") or "")
        w = None
        if re.search("int|numeric|decimal", tipo, re.I):
            if re.search("GVA21|ID_", c, re.I):
                w = f"[{c}] = {id_pedido}"
        elif re.search("char|text", tipo, re.I) and nro:
            d = re.sub(r"\D", "", nro)[-8:]
            w = f"([{c}] = '{_E(nro)}' OR (LEN(RTRIM([{c}])) > 0 AND RTRIM([{c}]) LIKE '%{_E(d)}'))"
        if not w:
            continue
        try:
            n = _primero(q(f"SELECT COUNT(*) AS n FROM [{t}] WHERE {w}"), "n") or 0
            if n > 0:
                out["coincidencias"].append({"tabla": t, "columna": c, "filas": n, "ejemplo": q(f"SELECT TOP 3 * FROM [{t}] WHERE {w}")})
        except ErrorSQL as e:
            out["coincidencias"].append({"tabla": t, "columna": c, "error": str(e)})
    return out


def _diag_pedido_remito_local(id_pedido: int, id_remito: int) -> dict:
    datos = _correr(_sql_diag_pedido_remito, int(id_pedido), int(id_remito))
    res = {"pedido": [_sin_vacios(f) for f in _como_lista(datos.get("pedido"))],
           "remito": [_sin_vacios(f) for f in _como_lista(datos.get("remito"))],
           "columnas": [f"{c.get('t')}.{c.get('c')} ({c.get('tipo')})" for c in _como_lista(datos.get("columnas"))],
           "coincidencias": []}
    for c in _como_lista(datos.get("coincidencias")):
        res["coincidencias"].append({**{k: v for k, v in c.items() if k != "ejemplo"},
                                     "ejemplo": [_sin_vacios(f) for f in _como_lista(c.get("ejemplo"))]})
    return res


def diag_pedido_remito(id_pedido: int, id_remito: int) -> dict:
    if es_servidor():
        return _diag_pedido_remito_local(id_pedido, id_remito)
    return _remoto("diag_pedido_remito", {"pedido": int(id_pedido), "remito": int(id_remito)}, tiempo=200)


def _como_lista(v) -> list[dict]:
    """ConvertTo-Json devuelve un objeto suelto cuando hay una sola fila."""
    if isinstance(v, dict):
        return [v]
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _remitos_con_pedido_local() -> dict:
    clave = ("remitos_con_pedido",)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA:
        return _cache[clave][1]
    datos = _correr(_sql_remitos_con_pedido)
    por_remito: dict[str, list[dict]] = {}
    for f in _como_lista(datos.get("filas")):
        n = str(f.get("N_COMP") or "").strip()
        lista = por_remito.setdefault(n, [])
        x = {"id": f.get("ID_PEDIDO"), "numero": str(f.get("NRO_PEDIDO") or "").strip()}
        if x not in lista:
            lista.append(x)
    facturas: dict[str, list[dict]] = {}
    for f in _como_lista(datos.get("facturas")):
        n = str(f.get("N_COMP") or "").strip()
        t = str(f.get("T_COMP") or "").strip()
        x = {"tipo": _TIPOS.get(t, t), "numero": _numero_comprobante(str(f.get("N_FAC") or "")),
             "t_comp": t, "n_comp": str(f.get("N_FAC") or "").strip()}
        if x not in facturas.setdefault(n, []):
            facturas[n].append(x)
    posibles: dict[str, list[dict]] = {}
    for f in _como_lista(datos.get("posibles")):
        n = str(f.get("N_COMP") or "").strip()
        t = str(f.get("T_COMP") or "").strip()
        x = {"tipo": _TIPOS.get(t, t), "numero": _numero_comprobante(str(f.get("N_FAC") or "")), "t_comp": t,
             "n_comp": str(f.get("N_FAC") or "").strip(), "fecha": f.get("FECHA"),
             "sin_entregar": str(f.get("ESTADO_STK") or "").strip().upper() == "P"}
        if x not in posibles.setdefault(n, []):
            posibles[n].append(x)
    pagos = {(str(f.get("T_COMP") or "").strip(), str(f.get("N_FAC") or "").strip()): f for f in _como_lista(datos.get("pagos"))}
    facturas_pedido: dict = {}
    for f in _como_lista(datos.get("facturas_pedido")):
        t, n = str(f.get("T_COMP") or "").strip(), str(f.get("N_FAC") or "").strip()
        pago = pagos.get((t, n))
        pendiente = _num(pago.get("PENDIENTE")) if pago else None
        x = {"tipo": _TIPOS.get(t, t), "numero": _numero_comprobante(n), "t_comp": t, "n_comp": n, "fecha": f.get("FECHA"),
             "sin_entregar": str(f.get("ESTADO_STK") or "").strip().upper() == "P",
             # True: todas sus cuotas canceladas; False: debe algo; None: no se sabe
             "pagada": None if not pago or not int(pago.get("CUOTAS") or 0) or pendiente is None else pendiente <= 0.01,
             "pendiente": round(pendiente, 2) if pendiente is not None else None}
        if x not in facturas_pedido.setdefault(str(f.get("ID_PEDIDO")), []):
            facturas_pedido[str(f.get("ID_PEDIDO"))].append(x)
    res = {"relacion": bool(datos.get("relacion")), "remitos": por_remito, "facturas": facturas,
           "facturas_pedido": facturas_pedido,
           "facturas_leidas": not datos.get("facturas_error"),
           "estado_f": sorted({str(f.get("N_COMP") or "").strip() for f in _como_lista(datos.get("estado_f"))}),
           "posibles": posibles,
           "anulados": [{"id": f.get("ID_STA14"), "numero": str(f.get("N_COMP") or "").strip(), "fecha": f.get("FECHA"),
                         "fecha_anulacion": f.get("FECHA_ANU") if str(f.get("FECHA_ANU") or "") > "1900" else None,
                         "usuario_anulacion": str(f.get("USUARIO_ANU") or "").strip(),
                         "codigo_cliente": str(f.get("COD_CLIENT") or "").strip(), "id_cliente": f.get("ID_GVA14"),
                         "cliente": str(f.get("RAZON_SOCI") or "").strip()} for f in _como_lista(datos.get("anulados"))]}
    _cache[clave] = (time.time(), res)
    return res


def _id_factura_local(t_comp: str, n_comp: str) -> int:
    t_comp, n_comp = _renglones_validar(t_comp, n_comp)
    datos = _correr(lambda q: {"filas": q(f"SELECT TOP 1 ID_GVA12 FROM GVA12 WHERE T_COMP = '{t_comp}' AND N_COMP = '{n_comp}'")})
    filas = _como_lista(datos.get("filas"))
    if not filas or not filas[0].get("ID_GVA12"):
        raise BaseNoDisponible("No encontré esa factura en la base de Tango.")
    return int(filas[0]["ID_GVA12"])


def id_factura(t_comp: str, n_comp: str) -> int:
    """ID_GVA12 de un comprobante de venta, para pedir su PDF (base, solo lectura)."""
    if es_servidor():
        return _id_factura_local(t_comp, n_comp)
    return int(_remoto("id_factura", {"t": t_comp, "n": n_comp}))


def remitos_con_pedido() -> dict:
    """{numero de remito tal cual Tango: [pedidos]} para los remitos del ultimo año (base, solo lectura)."""
    if es_servidor():
        return _remitos_con_pedido_local()
    return _remoto("remitos_con_pedido", {})


def _renglones_remito_local(id_remito: int) -> dict:
    id_remito = int(id_remito)
    clave = ("renglones_remito", id_remito)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA:
        return _cache[clave][1]
    datos = _correr(_sql_renglones_remito, id_remito)
    partidas: dict[str, list[dict]] = {}
    for f in _como_lista(datos.get("partidas")):
        cod = str(f.get("COD_ARTICU") or "").strip()
        partidas.setdefault(cod, []).append({"partida": str(f.get("N_PARTIDA") or "").strip(),
                                             "cantidad": round(abs(_num(f.get("CANTIDAD")) or 0), 4)})
    renglones = []
    for f in _como_lista(datos.get("renglones")):
        cod = str(f.get("COD_ARTICU") or "").strip()
        signo = 1 if str(f.get("TIPO_MOV") or "S").strip().upper() == "S" else -1
        renglones.append({"codigo": cod, "descripcion": str(f.get("DESCRIPCION") or "").strip(),
                          "cantidad": round(abs(_num(f.get("CANTIDAD")) or 0) * signo, 4),
                          "partidas": partidas.get(cod, [])})
    res = {"renglones": renglones, "partidas_leidas": bool(datos.get("tabla_partidas")) and not datos.get("partidas_error")}
    _cache[clave] = (time.time(), res)
    return res


def renglones_remito(id_remito: int) -> dict:
    """Articulos (y partidas, si se encuentran) de un remito, por su ID_STA14 (base, solo lectura)."""
    id_remito = int(id_remito)
    if es_servidor():
        return _renglones_remito_local(id_remito)
    return _remoto("renglones_remito", {"id": id_remito})


def remitos_pedido(id_pedido: int) -> dict:
    """Remitos y devoluciones hechos contra un pedido (base, solo lectura)."""
    id_pedido = int(id_pedido)
    if es_servidor():
        return _remitos_pedido_local(id_pedido)
    return _remoto("remitos_pedido", {"id": id_pedido})


# ------------------------------------------------------------------ cotizacion de origen de cada pedido
# Al pasar una cotizacion a pedido, Tango guarda la referencia en algun lado (la API de pedidos
# habla de "la cotizacion asociada" al anular), pero no se sabe en que tabla ni con que columna.
# Se buscan columnas de cotizacion (N_COTIZ, ID_GVA08...) en tablas que tambien tengan una del
# pedido (NRO_PEDIDO, ID_GVA21), empezando por el pedido (GVA21) y sus renglones (GVA03), y se usa
# la primera que une algo. Si ninguna une nada, la Herramienta lo deduce por parecido (origen_pedidos.py).
_COLS_COTIZ = ("ID_GVA08", "N_COTIZ", "NRO_COTIZ", "N_COTIZACION", "NRO_COTIZACION")
_COLS_PEDIDO = ("ID_GVA21", "NRO_PEDIDO", "N_PEDIDO")


def _sql_cotizacion_pedido(q) -> dict:
    out: dict = {"candidatos": [], "errores": []}
    en = ",".join(f"'{c}'" for c in _COLS_COTIZ + _COLS_PEDIDO + ("TALON_PED",))
    cols = q("SELECT c.TABLE_NAME AS t, c.COLUMN_NAME AS c FROM INFORMATION_SCHEMA.COLUMNS c JOIN INFORMATION_SCHEMA.TABLES x "
             f"ON x.TABLE_NAME = c.TABLE_NAME AND x.TABLE_TYPE = 'BASE TABLE' WHERE c.COLUMN_NAME IN ({en})")
    por_tabla: dict[str, set] = {}
    for x in cols:
        por_tabla.setdefault(str(x.get("t") or "").upper(), set()).add(str(x.get("c") or "").upper())
    orden = sorted(por_tabla, key=lambda t: ({"GVA21": 0, "GVA03": 1}.get(t, 2), t))
    for t in orden:
        cs = por_tabla[t]
        if not re.fullmatch(r"[A-Z0-9_]+", t):
            continue
        for cc in (c for c in _COLS_COTIZ if c in cs):
            for cp in (c for c in _COLS_PEDIDO if c in cs):
                if t == "GVA21" and cp in ("ID_GVA21", "NRO_PEDIDO"):
                    lado_p = "x"                   # el propio pedido
                    union_p = ""
                elif cp == "ID_GVA21":
                    lado_p, union_p = "p", "JOIN GVA21 p ON p.ID_GVA21 = x.ID_GVA21"
                else:
                    talon = " AND p.TALON_PED = x.TALON_PED" if "TALON_PED" in cs else ""
                    lado_p, union_p = "p", f"JOIN GVA21 p ON p.NRO_PEDIDO COLLATE DATABASE_DEFAULT = x.{cp} COLLATE DATABASE_DEFAULT{talon}"
                if cc == "ID_GVA08":
                    union_c = "JOIN GVA08 q ON q.ID_GVA08 = x.ID_GVA08"
                else:
                    union_c = (f"JOIN GVA08 q ON q.N_COTIZ COLLATE DATABASE_DEFAULT = x.{cc} COLLATE DATABASE_DEFAULT "
                               f"AND LEN(RTRIM(x.{cc})) > 0")
                sql = (f"SELECT DISTINCT {lado_p}.ID_GVA21 AS ID_PEDIDO, q.ID_GVA08 AS ID_COT, q.N_COTIZ AS N_COTIZ "
                       f"FROM {t} x {union_p} {union_c}")
                nombre = f"{t}.{cc} + {t}.{cp}"
                out["candidatos"].append(nombre)
                try:
                    filas = q(sql)
                except ErrorSQL as e:
                    out["errores"].append(f"{nombre}: {e}")
                    continue
                if filas:
                    out["filas"] = filas
                    out["origen"] = nombre
                    return out
    out["filas"] = []
    out["origen"] = None
    return out


def _cotizacion_pedido_local() -> dict:
    clave = ("cotizacion_pedido",)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA:
        return _cache[clave][1]
    datos = _correr(_sql_cotizacion_pedido)
    pares = []
    for f in _como_lista(datos.get("filas")):
        try:
            pares.append({"pedido": int(f.get("ID_PEDIDO")), "cotizacion": int(f.get("ID_COT")),
                          "numero": str(f.get("N_COTIZ") or "").strip()})
        except (TypeError, ValueError):
            continue
    res = {"origen": datos.get("origen"), "pares": pares, "candidatos": datos.get("candidatos") or [],
           "errores": datos.get("errores") or []}
    _cache[clave] = (time.time(), res)
    return res


def cotizacion_pedido() -> dict:
    """Pares {pedido: ID_GVA21, cotizacion: ID_GVA08} segun la base (solo lectura). origen = None si
    no se encontro en la base como se unen (entonces pares viene vacio)."""
    if es_servidor():
        return _cotizacion_pedido_local()
    return _remoto("cotizacion_pedido", {})


# ------------------------------------------------------------------ importaciones
# Carpetas (CPA65) con su proveedor, renglones (CPA66: pedido, nacionalizado, precio) y
# las partidas que creo cada despacho (STA08). Si la union con proveedores falla por
# nombres de columna, se lee la cabecera sola.
def _sql_importaciones(q) -> dict:
    out: dict = {}
    out["columnas"] = [x.get("c") for x in q("SELECT COLUMN_NAME AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'CPA65'")]
    try:
        out["carpetas"] = q("SELECT c.*, p.NOM_PROVEE AS NOMBRE_PROVEEDOR FROM CPA65 c LEFT JOIN CPA01 p ON p.COD_PROVEE = c.COD_PROVEE")
    except ErrorSQL:
        out["carpetas"] = q("SELECT * FROM CPA65")
    try:     # todo el renglon: tambien embarcado, fechas prevista de puerto y de nacionalizacion, cerrado
        out["renglones"] = q("SELECT * FROM CPA66")
    except ErrorSQL:
        out["renglones"] = q("SELECT ID_CARPETA, COD_ARTICU, CANT_PEDID, CANT_NACIO, CANT_FACTU, PREC_ORIG, CAN_EQUIVA FROM CPA66")
    out["despachos"] = q("SELECT DISTINCT ID_CARPETA, N_DESPACHO, N_PARTIDA, FECHA FROM STA08 WHERE ISNULL(ID_CARPETA, '') <> ''")
    try:     # embarques (CPA67) y a que carpeta van (CPA68: renglones del embarque)
        out["embarques"] = q("SELECT DISTINCT r.ID_CARPETA, e.ID_EMBARQU, e.CONOC_EMBA, e.BARCO, e.CONTENEDOR, e.FECHA_EMBA, "
                             "e.FECHA_PUER, e.PUERTO_CAR, e.PUERTO_DES, e.OBSERVACIO, e.DESC_BIENE "
                             "FROM CPA67 e JOIN CPA68 r ON r.ID_EMBARQU = e.ID_EMBARQU")
    except ErrorSQL:
        out["embarques"] = []
    try:
        out["proveedores"] = q("SELECT COD_PROVEE, NOM_PROVEE FROM CPA01")
    except ErrorSQL:
        out["proveedores"] = []
    # Lo demas de la carpeta (revisado con carpetas reales el 14/12/2026). Si algo falla, la carpeta
    # se arma igual sin ese dato y queda el motivo en "errores".
    out["errores"] = {}
    extras = {
        # cuanto de cada carpeta viaja en cada embarque (un embarque puede traer varias carpetas)
        "embarque_renglones": "SELECT ID_CARPETA, ID_EMBARQU, SUM(CANTIDAD) AS CANTIDAD, SUM(CANT_NACIO) AS CANT_NACIO "
                              "FROM CPA68 GROUP BY ID_CARPETA, ID_EMBARQU",
        # comprobantes de compra atados a la carpeta (CPA77): la factura del proveedor y los gastos
        "comprobantes": "SELECT f.ID_CARPETA, f.IMP_CARPET, f.TCOMP_IN_C, f.NCOMP_IN_C, c.T_COMP, c.N_COMP, c.FECHA_EMIS, "
                        "c.COD_PROVEE, c.COD_GASTO, c.ESTADO, c.IMPORTE_TO, c.COTIZACION, c.DESPACHO, c.LEYENDA, p.NOM_PROVEE "
                        "FROM CPA77 f LEFT JOIN CPA04 c ON c.TCOMP_IN_C = f.TCOMP_IN_C AND c.NCOMP_IN_C = f.NCOMP_IN_C "
                        "LEFT JOIN CPA01 p ON p.COD_PROVEE = c.COD_PROVEE",
        # gastos de importacion por tipo (CPA71 + CPA70) y lo que falta repartir entre las partidas
        "gastos": "SELECT g.ID_CARPETA, g.COD_GASTO, t.DESC_GASTO, SUM(g.IMPORTE) AS IMPORTE, SUM(g.PEN_DISTRI) AS PENDIENTE "
                  "FROM CPA71 g LEFT JOIN CPA70 t ON t.COD_GASTO = g.COD_GASTO GROUP BY g.ID_CARPETA, g.COD_GASTO, t.DESC_GASTO",
        # cuanto entro y cuanto queda hoy de cada partida que creo un despacho
        "saldos": "SELECT p.ID_CARPETA, s.N_PARTIDA, SUM(s.CANTIDAD) AS SALDO, SUM(s.CANT_DESPA) AS DESPACHADO, "
                  "COUNT(DISTINCT s.COD_ARTICU) AS ARTICULOS FROM STA10 s JOIN STA08 p ON p.ID_STA08 = s.ID_STA08 "
                  "WHERE ISNULL(p.ID_CARPETA, '') <> '' GROUP BY p.ID_CARPETA, s.N_PARTIDA",
    }
    for clave, sql in extras.items():
        try:
            out[clave] = q(sql)
        except ErrorSQL as e:
            out[clave] = []
            out["errores"][clave] = str(e)
    return out
VIGENCIA_IMPORTACIONES = 600


def _importaciones_local() -> dict:
    from . import importaciones
    clave = ("importaciones",)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA_IMPORTACIONES:
        return _cache[clave][1]
    res = importaciones.armar(_correr(_sql_importaciones))
    _cache[clave] = (time.time(), res)
    return res


def importaciones_datos(forzar: bool = False) -> dict:
    """Carpetas de importacion y, por articulo, lo que esta en camino y el precio de compra."""
    if _es_demo():
        from . import demo_base
        return demo_base.importaciones()
    if forzar:
        _cache.pop(("importaciones",), None)
    if es_servidor():
        return _importaciones_local()
    return _remoto("importaciones", {"refrescar": "1"} if forzar else {})


def dhl_seguimiento(forzar: bool = False) -> dict:
    """Estado en DHL de las carpetas abiertas con guia anotada (lo consulta la Herramienta del servidor,
    que tiene la clave)."""
    if es_servidor():
        from . import dhl
        return dhl.seguimiento(importaciones_datos()["carpetas"], forzar)
    return _remoto("dhl", {"refrescar": "1"} if forzar else {})


# ------------------------------------------------------------------ partidas de despacho
# Numeros de partida que nacieron de un despacho de importacion (STA08 con N_DESPACHO). Tango no deja
# sumarles mercaderia con un ajuste; la planilla de ajuste manda esas entradas a la partida generica.
def _sql_partidas_despacho(q) -> dict:
    return {"partidas": [x.get("N_PARTIDA") for x in q("SELECT DISTINCT N_PARTIDA FROM STA08 WHERE ISNULL(LTRIM(RTRIM(N_DESPACHO)), '') <> ''")]}


def partidas_despacho() -> frozenset:
    """Solo en el servidor de Tango (ahi se arman las planillas de ajuste); en otra PC, vacio."""
    if not es_servidor():
        return frozenset()
    datos = _correr(_sql_partidas_despacho)
    v = datos.get("partidas") or []
    if isinstance(v, str):
        v = [v]
    return frozenset(str(x).strip() for x in v if str(x or "").strip())


# ------------------------------------------------------------------ valorizacion
# Lo necesario para valorizar el stock de Central en dolares (ver valorizacion.py):
# saldos por partida (STA10) de Central y de las partidas que vinieron por despacho,
# cabeceras de partidas (STA08), cantidades facturadas (CPA66), gastos de carpeta (CPA71)
# y su reparto por partida (CPA74). Los articulos sin partidas salen de STA19.
def _sql_valorizacion(q) -> dict:
    out: dict = {}
    out["partidas"] = q("SELECT ID_STA08, N_PARTIDA, N_DESPACHO, ID_CARPETA, FECHA FROM STA08")
    out["saldos"] = q("SELECT s.COD_ARTICU, s.N_PARTIDA, s.COD_DEPOSI, s.CANTIDAD, s.CANT_DESPA, s.COSTO_EX, s.ID_STA08 FROM STA10 s LEFT JOIN STA08 p ON p.ID_STA08 = s.ID_STA08 WHERE (LTRIM(RTRIM(s.COD_DEPOSI)) = '1' AND s.CANTIDAD <> 0) OR ISNULL(p.ID_CARPETA, '') <> ''")
    out["renglones"] = q("SELECT ID_CARPETA, COD_ARTICU, CANT_FACTU, CAN_EQUIVA FROM CPA66")
    out["gastos"] = q("SELECT * FROM CPA71")
    try:
        out["distribucion"] = q("SELECT * FROM CPA74")
    except ErrorSQL:
        out["distribucion"] = []
    out["articulos"] = q("SELECT COD_ARTICU, DESCRIPCIO FROM STA11")
    try:
        out["sin_partidas"] = q("SELECT * FROM STA19 WHERE LTRIM(RTRIM(COD_DEPOSI)) = '1'")
    except ErrorSQL:
        out["sin_partidas"] = []
    return out
VIGENCIA_VALORIZACION = 600


def _valorizacion_local() -> dict:
    from . import costos, valorizacion
    clave = ("valorizacion",)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA_VALORIZACION:
        return _cache[clave][1]
    try:
        cargados = costos.para_valorizar(costos.registro().costos_por_articulo())
    except Exception:
        import logging
        logging.getLogger("herramienta_tango").exception("Valorización: no se pudieron leer los costos de ingreso")
        cargados = None
    res = valorizacion.calcular(_correr(_sql_valorizacion), cargados, valorizacion.leer_fisico())
    res["calculado"] = time.strftime("%Y-%m-%d %H:%M")
    _cache[clave] = (time.time(), res)
    return res


def valorizacion_datos(forzar: bool = False) -> dict:
    """Stock de Central valorizado en dolares, renglon por renglon (base, solo lectura)."""
    if forzar:
        _cache.pop(("valorizacion",), None)
    if es_servidor():
        return _valorizacion_local()
    return _remoto("valorizacion", {"refrescar": "1"} if forzar else {}, tiempo=200)


# ------------------------------------------------------------------ ventas de un articulo
# Ultimas facturas (GVA12) con sus renglones (GVA53) de un articulo, para el precio sugerido.
# PRECIO_NET es el precio unitario neto del renglon; PREC_ULC_E, el costo de ultima compra en
# moneda extranjera que Tango anoto al vender. La cotizacion de la factura (COTIZ) puede no
# existir con ese nombre: si falla, se lee sin ella.
def _sql_ventas_articulo(q, codigo: str) -> dict:
    out: dict = {}
    desde = f"FROM GVA53 r JOIN GVA12 f ON f.T_COMP = r.T_COMP AND f.N_COMP = r.N_COMP LEFT JOIN GVA14 c ON c.COD_CLIENT = f.COD_CLIENT WHERE r.COD_ARTICU = '{codigo}' AND r.T_COMP IN ('FAC', 'N/C') ORDER BY f.FECHA_EMIS DESC"
    try:
        out["filas"] = q(f"SELECT TOP 120 f.FECHA_EMIS AS F_FECHA, f.COD_CLIENT AS F_CLIENTE, c.RAZON_SOCI AS F_RAZON, f.MON_CTE AS F_MON_CTE, f.COTIZ AS F_COTIZ, r.* {desde}")
    except ErrorSQL as e:
        out["aviso"] = str(e)
        out["filas"] = q(f"SELECT TOP 120 f.FECHA_EMIS AS F_FECHA, f.COD_CLIENT AS F_CLIENTE, c.RAZON_SOCI AS F_RAZON, f.MON_CTE AS F_MON_CTE, r.* {desde}")
    return out


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _en_pesos(v) -> bool:
    """MON_CTE: verdadero = moneda corriente (pesos)."""
    if isinstance(v, bool):
        return v
    return str(v or "").strip().upper() in ("TRUE", "S", "SI", "1", "T")


def _ventas_articulo_local(codigo: str) -> dict:
    codigo = _validar_articulo(codigo)
    clave = ("ventas_articulo", codigo)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA:
        return _cache[clave][1]
    datos = _correr(_sql_ventas_articulo, codigo)
    filas = []
    for f in _filas(datos):
        t = str(f.get("T_COMP") or "").strip()
        precio = _num(_campo(f, "PRECIO_NET", "PRECIO", "PRECIO_PAN"))
        cantidad = _num(_campo(f, "CANTIDAD", "CANT_FACT")) or 0.0
        cotiz = _num(f.get("F_COTIZ"))
        pesos = _en_pesos(f.get("F_MON_CTE"))
        usd = None
        if precio is not None:
            if pesos and cotiz and cotiz > 1:
                usd = precio / cotiz
            elif not pesos:
                usd = precio
        filas.append({
            "fecha": f.get("F_FECHA"), "t_comp": t, "tipo": _TIPOS.get(t, t),
            "numero": _numero_comprobante(str(f.get("N_COMP") or "")),
            "codigo_cliente": str(f.get("F_CLIENTE") or "").strip(), "cliente": str(f.get("F_RAZON") or "").strip(),
            "cantidad": round(cantidad, 4), "precio": round(precio, 4) if precio is not None else None,
            "moneda": "$" if pesos else "US$", "cotizacion": round(cotiz, 4) if cotiz else None,
            "precio_usd": round(usd, 4) if usd is not None else None,
            "costo_al_vender_usd": _num(f.get("PREC_ULC_E")) or None,
        })
    res = {"filas": filas, "aviso": datos.get("aviso")}
    _cache[clave] = (time.time(), res)
    return res


def ventas_articulo(codigo: str) -> dict:
    """Ultimas facturas y notas de credito de un articulo (base, solo lectura)."""
    codigo = _validar_articulo(codigo)
    if es_servidor():
        return _ventas_articulo_local(codigo)
    return _remoto("ventas_articulo", {"art": codigo})


# ------------------------------------------------------------------ cuenta corriente de un cliente
# Lo del "Panel de clientes" de Tango (Gestion de clientes, proceso 12321), leido de la base:
# - GVA14 (ficha del cliente): saldo de cuenta corriente, deudas documentadas (cheques), cupo.
#   Se lee SELECT * y se toman las columnas que haya, por si el nombre cambia entre versiones.
# - GVA12 (comprobantes de venta) de los ultimos 12 meses: ventas, notas de credito, cobranzas.
# - Cuotas pendientes (GVA46, si tiene las columnas esperadas) para deuda vencida / a vencer y la
#   operacion mas antigua. Ese calculo se muestra solo si su total coincide con el saldo de la
#   ficha: si no coincide es que la tabla no es lo que se supone, y no se inventa el numero.
def _sql_cuenta_cliente(q, cli: str) -> dict:
    """cli ya validado y con las comillas duplicadas."""
    out: dict = {}
    out["cliente"] = q(f"SELECT * FROM GVA14 WHERE COD_CLIENT = '{cli}'")
    if not out["cliente"]:
        out["error"] = "No encontré ese cliente en la base."
        return out
    c12 = [x.get("c") for x in q("SELECT COLUMN_NAME AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'GVA12'")]
    est = ", ESTADO" if _contiene(c12, "ESTADO") else ""
    try:
        out["comprobantes"] = q(f"SELECT T_COMP{est}, COUNT(*) AS N, SUM(IMPORTE) AS IMPORTE, MIN(FECHA_EMIS) AS DESDE, MAX(FECHA_EMIS) AS HASTA FROM GVA12 WHERE COD_CLIENT = '{cli}' AND FECHA_EMIS >= DATEADD(month, -12, CAST(GETDATE() AS date)) GROUP BY T_COMP{est}")
    except ErrorSQL as e:
        out["comprobantes_error"] = str(e)
    c46 = [x.get("c") for x in q("SELECT COLUMN_NAME AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'GVA46'")]
    out["gva46_columnas"] = c46
    if all(_contiene(c46, c) for c in ("FECHA_VTO", "IMPORTE_VT", "T_COMP", "N_COMP")):
        w = " AND ISNULL(v.ESTADO_VTO, '') COLLATE DATABASE_DEFAULT <> 'CAN'" if _contiene(c46, "ESTADO_VTO") else ""
        try:
            out["cuotas"] = q(f"SELECT TOP 400 v.*, g.FECHA_EMIS AS F_EMIS FROM GVA46 v JOIN GVA12 g ON g.T_COMP COLLATE DATABASE_DEFAULT = v.T_COMP COLLATE DATABASE_DEFAULT AND g.N_COMP COLLATE DATABASE_DEFAULT = v.N_COMP COLLATE DATABASE_DEFAULT WHERE g.COD_CLIENT = '{cli}'{w} ORDER BY v.FECHA_VTO")
        except ErrorSQL as e:
            out["cuotas_error"] = str(e)
    return out

_COD_CLIENTE = re.compile(r"[A-Za-z0-9 ._/\-]{1,15}")
VIGENCIA_CUENTA = 120


def _validar_cliente(codigo: str) -> str:
    codigo = (codigo or "").strip()
    if not _COD_CLIENTE.fullmatch(codigo):
        raise ValueError("Código de cliente inválido.")
    return codigo


def _fecha_corta(v) -> str | None:
    t = str(v or "")[:10]
    return t if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t) and not t.startswith("1800") else None


def armar_cuenta(datos: dict, hoy: str | None = None) -> dict:
    """Arma la cuenta del cliente con lo que devolvio la base (separado para poder probarlo)."""
    hoy = hoy or time.strftime("%Y-%m-%d")
    cli = (_como_lista(datos.get("cliente")) or [{}])[0]
    saldo = _num(_campo(cli, "SALDO_CC", "SALDO_CTA_CTE", "SALDO"))
    doc = _num(_campo(cli, "SALDO_DOC", "SALDO_DOCUM"))
    cupo = _num(_campo(cli, "CUPO_CREDI", "CUPO_CRED", "CUPO"))
    total = None if saldo is None and doc is None else round((saldo or 0) + (doc or 0), 2)
    res = {"codigo": str(cli.get("COD_CLIENT") or "").strip(), "razon_social": str(cli.get("RAZON_SOCI") or "").strip(),
           "saldo_cc": saldo, "deudas_documentadas": doc, "total_deuda": total, "cupo": cupo,
           "credito_disponible": round(cupo - total, 2) if cupo is not None and total is not None else None,
           "fecha_inhabilitacion": _fecha_corta(cli.get("FECHA_INHA")), "ultimos_12_meses": None,
           "vencimientos": None, "vencimientos_motivo": "",
           "tecnico": {"gva14": {k: v for k, v in cli.items() if re.search(r"SALDO|CUPO|INHA|CRED", k)},
                       "gva46_columnas": datos.get("gva46_columnas"),
                       "comprobantes": _como_lista(datos.get("comprobantes")),
                       **{k: datos[k] for k in ("comprobantes_error", "cuotas_error") if datos.get(k)}}}
    # Ultimos 12 meses (los anulados, si GVA12 los marca, no cuentan)
    if not datos.get("comprobantes_error"):
        sumas: dict[str, dict] = {}
        for f in _como_lista(datos.get("comprobantes")):
            if str(f.get("ESTADO") or "").strip().upper() in ("ANU", "A"):
                continue
            t = str(f.get("T_COMP") or "").strip()
            x = sumas.setdefault(t, {"n": 0, "importe": 0.0})
            x["n"] += int(f.get("N") or 0)
            x["importe"] = round(x["importe"] + (_num(f.get("IMPORTE")) or 0), 2)
        cero = {"n": 0, "importe": 0.0}
        fac, nd, nc, rec = (sumas.get(t, cero) for t in ("FAC", "N/D", "N/C", "REC"))
        res["ultimos_12_meses"] = {
            "facturas": fac, "notas_credito": nc, "notas_debito": nd, "cobranzas": rec,
            "ventas_netas": round(fac["importe"] + nd["importe"] - nc["importe"], 2)}
    # Vencimientos: solo si cierran con el saldo de la ficha
    cuotas = _como_lista(datos.get("cuotas"))
    if datos.get("cuotas_error"):
        res["vencimientos_motivo"] = "No se pudieron leer las cuotas pendientes."
    elif "cuotas" not in datos:
        res["vencimientos_motivo"] = "La tabla de cuotas no tiene la forma esperada."
    else:
        vencida = a_vencer = 0.0
        mas_vieja = None
        for q in cuotas:
            imp = _num(q.get("IMPORTE_VT")) or 0.0
            if str(q.get("T_COMP") or "").strip() == "N/C":
                imp = -abs(imp)
            vto = _fecha_corta(q.get("FECHA_VTO")) or ""
            if vto and vto < hoy:
                vencida += imp
            else:
                a_vencer += imp
            if imp > 0 and (mas_vieja is None or (_fecha_corta(q.get("F_EMIS")) or "9") < mas_vieja["fecha"]):
                mas_vieja = {"fecha": _fecha_corta(q.get("F_EMIS")) or vto, "vencimiento": vto or None,
                             "comprobante": f'{str(q.get("T_COMP") or "").strip()} {_numero_comprobante(str(q.get("N_COMP") or ""))}',
                             "importe": round(imp, 2)}
        suma = round(vencida + a_vencer, 2)
        if saldo is not None and abs(suma - saldo) <= max(1.0, abs(saldo) * 0.005):
            res["vencimientos"] = {"vencida": round(vencida, 2), "a_vencer": round(a_vencer, 2), "mas_antigua": mas_vieja}
        else:
            res["vencimientos_motivo"] = "Las cuotas pendientes no cierran con el saldo de la ficha: no se muestran para no dar un número equivocado."
            res["tecnico"]["cuotas_suma"] = suma
            res["tecnico"]["cuotas_muestra"] = [_sin_vacios(q) for q in cuotas[:5]]
    return res


def _cuenta_cliente_local(codigo: str) -> dict:
    codigo = _validar_cliente(codigo)
    clave = ("cuenta", codigo)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA_CUENTA:
        return _cache[clave][1]
    datos = _correr(_sql_cuenta_cliente, codigo.replace("'", "''"))
    if datos.get("error"):
        return {"error": datos["error"]}
    res = armar_cuenta(datos)
    _cache[clave] = (time.time(), res)
    return res


def cuenta_cliente(codigo: str) -> dict:
    """Saldo, cheques, cupo, ventas y cobranzas del ultimo año y vencimientos de un cliente."""
    codigo = _validar_cliente(codigo)
    if es_servidor():
        return _cuenta_cliente_local(codigo)
    return _remoto("cuenta_cliente", {"cli": codigo})


# ------------------------------------------------------------------ aduana de una carpeta
# Diagnostico (solo lectura): que comprobantes de proveedor estan atados a una carpeta
# (CPA77) o son de Aduana cerca de la fecha del despacho, y en que cuentas contables
# quedaron. No se sabe de antemano en que tabla guarda Tango las imputaciones de
# Compras: se buscan las tablas CPA con columnas de cuenta y de comprobante, y se
# muestra lo que tengan para esos comprobantes. Sirve para decidir que cuentas
# son costo (derechos, tasa de estadistica) y cuales no (IVA, percepciones).
def _sql_aduana(q, carpeta8: str) -> dict:
    out: dict = {}
    out["carpetas"] = q(f"SELECT * FROM CPA65 WHERE RIGHT(RTRIM(ID_CARPETA), 8) = '{carpeta8}'")
    ids = ["'" + _E(x.get("ID_CARPETA")) + "'" for x in out["carpetas"]]
    if not ids:
        out["error"] = "No encontré esa carpeta."
        return out
    lista = ",".join(ids)
    out["despachos"] = q(f"SELECT DISTINCT N_DESPACHO, FECHA FROM STA08 WHERE ID_CARPETA IN ({lista})")
    try:
        out["cpa77"] = q(f"SELECT * FROM CPA77 WHERE ID_CARPETA IN ({lista})")
    except ErrorSQL as e:
        out["cpa77"] = []
        out["cpa77_error"] = str(e)
    out["proveedores_aduana"] = q("SELECT COD_PROVEE, NOM_PROVEE FROM CPA01 WHERE NOM_PROVEE LIKE '%ADUANA%' OR NOM_PROVEE LIKE '%A.F.I.P%' OR NOM_PROVEE LIKE '%AFIP%' OR NOM_PROVEE LIKE '%ARCA%'")
    prov = ["'" + _E(x.get("COD_PROVEE")) + "'" for x in out["proveedores_aduana"]]
    # Comprobantes: los de CPA77 y los de Aduana dentro de los 60 dias del despacho
    conds = []
    for r in out["cpa77"]:
        if "T_COMP" in r and "N_COMP" in r:
            c = f"(T_COMP = '{_E(r['T_COMP'])}' AND N_COMP = '{_E(r['N_COMP'])}'"
            if r.get("COD_PROVEE"):
                c += f" AND COD_PROVEE = '{_E(r['COD_PROVEE'])}'"
            conds.append(c + ")")
    fechas = [d["FECHA"] for d in out["despachos"] if d.get("FECHA")]
    if prov and fechas:
        f = sorted(str(x) for x in fechas)[0]
        conds.append(f"(COD_PROVEE IN ({','.join(prov)}) AND FECHA_EMIS BETWEEN DATEADD(day, -60, '{_E(f)}') AND DATEADD(day, 60, '{_E(f)}'))")
    out["comprobantes"] = []
    if conds:
        try:
            out["comprobantes"] = q("SELECT TOP 40 * FROM CPA04 WHERE " + " OR ".join(conds) + " ORDER BY FECHA_EMIS")
        except ErrorSQL as e:
            out["comprobantes_error"] = str(e)
            sin_fecha = [c for c in conds if "FECHA_EMIS" not in c.upper()]
            if sin_fecha:
                out["comprobantes"] = q("SELECT TOP 40 * FROM CPA04 WHERE " + " OR ".join(sin_fecha))
    # Tablas de Compras con cuenta contable y comprobante
    cols = q("SELECT TABLE_NAME AS t, COLUMN_NAME AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME LIKE 'CPA%' OR TABLE_NAME LIKE 'CP_%'")
    por_tabla: dict[str, list[str]] = {}
    for x in cols:
        por_tabla.setdefault(str(x.get("t") or ""), []).append(str(x.get("c") or ""))
    out["tablas_con_cuenta"] = []
    out["imputaciones"] = {}
    for t in sorted(por_tabla, key=str.upper):
        c = por_tabla[t]
        cuenta = [k for k in c if re.search("CTA|CUENTA", k, re.I)]
        if not cuenta:
            continue
        out["tablas_con_cuenta"].append({"tabla": t, "cuentas": ", ".join(cuenta), "columnas": len(c)})
        if not (_contiene(c, "N_COMP") and _contiene(c, "T_COMP")):
            continue
        w = []
        for k in out["comprobantes"]:
            x = f"(T_COMP = '{_E(k.get('T_COMP'))}' AND N_COMP = '{_E(k.get('N_COMP'))}'"
            if _contiene(c, "COD_PROVEE"):
                x += f" AND COD_PROVEE = '{_E(k.get('COD_PROVEE'))}'"
            w.append(x + ")")
        if not w:
            continue
        try:
            out["imputaciones"][t] = q(f"SELECT TOP 200 * FROM {t} WHERE " + " OR ".join(w))
        except ErrorSQL as e:
            out["imputaciones"][t] = [{"error": str(e)}]
    # Plan de cuentas, si esta en esta base (para poner nombre a las cuentas)
    plan = q("SELECT TOP 1 TABLE_NAME AS t FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME IN ('CPA92','CPA92B','GVA65','CO_CUENTA','CUENTAS')")
    out["plan_tabla"] = plan[0].get("t") if plan else None
    return out


def _sin_vacios(fila: dict) -> dict:
    return {k: v for k, v in fila.items() if v not in (None, "", 0, 0.0, False) and not str(k).startswith("FILLER")}


def _aduana_local(carpeta: int) -> dict:
    carpeta = int(carpeta)
    if not 0 < carpeta < 10 ** 8:
        raise ValueError("Número de carpeta inválido.")
    datos = _correr(_sql_aduana, f"{carpeta:08d}")
    for k in ("carpetas", "despachos", "cpa77", "proveedores_aduana", "comprobantes", "tablas_con_cuenta"):
        v = datos.get(k)
        datos[k] = [] if v is None else (v if isinstance(v, list) else [v])
    for k in ("carpetas", "cpa77", "comprobantes"):
        datos[k] = [_sin_vacios(f) for f in datos[k]]
    imp = datos.get("imputaciones") or {}
    datos["imputaciones"] = {t: [_sin_vacios(f) for f in (v if isinstance(v, list) else [v])] for t, v in imp.items() if v}
    return datos


def aduana_carpeta(carpeta: int) -> dict:
    """Comprobantes de proveedor (y de Aduana) de una carpeta, con sus cuentas. Diagnostico."""
    if es_servidor():
        return _aduana_local(carpeta)
    return _remoto("aduana", {"carpeta": int(carpeta)}, tiempo=140)


# ------------------------------------------------------------------ radiografia de carpetas
# Diagnostico (solo lectura) para rehacer Importaciones: todo lo que Tango tiene de unas
# carpetas, tabla por tabla, mas las columnas de cada tabla. Cada tabla se lee aparte: si
# una no existe o falla, queda el motivo y se sigue con las demas.
TABLAS_IMPORTACION = ("CPA65", "CPA66", "CPA67", "CPA68", "CPA69", "CPA_EMBARQUE_CARPETA", "CPA70", "CPA71",
                      "CPA72", "CPA74", "CPA75", "CPA77", "STA08", "STA10", "STA_ARTICULO_UNIDAD_COMPRA", "MEDIDA")
MAX_RADIOGRAFIA = 6


def _sql_radiografia(q, carpetas8: list[str]) -> dict:
    out: dict = {"tablas": {}, "errores": {}}

    def leer(nombre: str, sql: str) -> list[dict]:
        try:
            filas = q(sql)
        except ErrorSQL as e:
            out["errores"][nombre] = str(e)
            filas = []
        filas = filas if isinstance(filas, list) else ([filas] if filas else [])
        out["tablas"][nombre] = filas
        return filas

    def en(valores) -> str:
        vistos = sorted({_texto(v).strip() for v in valores if _texto(v).strip()})
        return ",".join("'" + _E(v) + "'" for v in vistos)

    nombres = ",".join("'" + t + "'" for t in TABLAS_IMPORTACION)
    try:
        cols = q("SELECT TABLE_NAME AS t, COLUMN_NAME AS c, DATA_TYPE AS tipo FROM INFORMATION_SCHEMA.COLUMNS "
                 f"WHERE TABLE_NAME IN ({nombres}) ORDER BY TABLE_NAME, ORDINAL_POSITION")
    except ErrorSQL as e:
        out["errores"]["columnas"] = str(e)
        cols = []
    out["columnas"] = {}
    for x in cols:
        out["columnas"].setdefault(_texto(x.get("t")), []).append(f"{_texto(x.get('c'))} ({_texto(x.get('tipo'))})")

    if carpetas8:
        condicion = " OR ".join(f"RIGHT(RTRIM(ID_CARPETA), 8) = '{_E(c)}'" for c in carpetas8)
    else:   # sin numeros: las ultimas carpetas cargadas
        condicion = f"ID_CPA65 IN (SELECT TOP {MAX_RADIOGRAFIA} ID_CPA65 FROM CPA65 ORDER BY ID_CPA65 DESC)"
    cab = leer("CPA65", f"SELECT * FROM CPA65 WHERE {condicion}")
    ids = en(x.get("ID_CARPETA") for x in cab)
    if not ids:
        out["error"] = "No encontré esas carpetas."
        return out
    renglones = leer("CPA66", f"SELECT * FROM CPA66 WHERE ID_CARPETA IN ({ids})")
    emb = leer("CPA68", f"SELECT * FROM CPA68 WHERE ID_CARPETA IN ({ids})")
    emb += leer("CPA69", f"SELECT * FROM CPA69 WHERE ID_CARPETA IN ({ids})")
    leer("CPA_EMBARQUE_CARPETA", f"SELECT * FROM CPA_EMBARQUE_CARPETA WHERE ID_CARPETA IN ({ids})")
    embarques = en(x.get("ID_EMBARQU") for x in emb)
    leer("CPA67", f"SELECT * FROM CPA67 WHERE ID_EMBARQU IN ({embarques})" if embarques else "SELECT * FROM CPA67 WHERE 1 = 0")
    leer("CPA70", "SELECT * FROM CPA70")
    gastos = leer("CPA71", f"SELECT * FROM CPA71 WHERE ID_CARPETA IN ({ids})")
    distrib = en(x.get("ID_DISTRIB") for x in gastos)
    leer("CPA74", f"SELECT * FROM CPA74 WHERE ID_DISTRIB IN ({distrib})" if distrib else "SELECT * FROM CPA74 WHERE 1 = 0")
    leer("CPA72", f"SELECT * FROM CPA72 WHERE ID_CARPETA IN ({ids})")
    facturas = leer("CPA75", f"SELECT * FROM CPA75 WHERE ID_CARPETA IN ({ids})")
    comprob = leer("CPA77", f"SELECT * FROM CPA77 WHERE ID_CARPETA IN ({ids})")
    # Comprobantes de compra (CPA04) de las facturas y gastos atados a las carpetas
    nros = en(x.get(k) for x in facturas + comprob for k in ("NCOMP_IN_C", "N_COMP") if x.get(k) not in (None, ""))
    if nros:
        leer("CPA04", f"SELECT TOP 60 * FROM CPA04 WHERE CAST(NCOMP_IN_C AS varchar(30)) IN ({nros}) OR N_COMP IN ({nros})")
    partidas = leer("STA08", f"SELECT * FROM STA08 WHERE ID_CARPETA IN ({ids})")
    id08 = ",".join(sorted({str(int(x["ID_STA08"])) for x in partidas if str(x.get("ID_STA08") or "").isdigit()}))
    if id08:
        leer("STA10", f"SELECT TOP 300 * FROM STA10 WHERE ID_STA08 IN ({id08})")
    arts = en(x.get("COD_ARTICU") for x in renglones)
    if arts:
        leer("STA_ARTICULO_UNIDAD_COMPRA", "SELECT u.*, a.COD_ARTICU FROM STA_ARTICULO_UNIDAD_COMPRA u "
             f"JOIN STA11 a ON a.ID_STA11 = u.ID_STA11 WHERE a.COD_ARTICU IN ({arts})")
    leer("MEDIDA", "SELECT * FROM MEDIDA")
    return out


def _radiografia_local(carpetas: list[int]) -> dict:
    datos = _correr(_sql_radiografia, [f"{int(c):08d}" for c in carpetas])
    datos["tablas"] = {t: [_sin_vacios(f) for f in filas] for t, filas in (datos.get("tablas") or {}).items()}
    datos["filas"] = {t: len(filas) for t, filas in datos["tablas"].items()}
    return datos


def radiografia_carpetas(carpetas: list[int]) -> dict:
    """Todo lo que Tango tiene de unas carpetas de importacion (o de las ultimas). Diagnostico."""
    carpetas = [int(c) for c in carpetas]
    if len(carpetas) > MAX_RADIOGRAFIA or any(not 0 < c < 10 ** 8 for c in carpetas):
        raise ValueError(f"Poné hasta {MAX_RADIOGRAFIA} números de carpeta válidos, separados por coma.")
    if es_servidor():
        return _radiografia_local(carpetas)
    return _remoto("radiografia", {"carpetas": ",".join(map(str, carpetas))}, tiempo=200)


# ------------------------------------------------------------------ radiografia de Tango (configuracion)
# Diagnostico (solo lectura) para adaptar Tango a la empresa: las tablas de configuracion enteras
# (campos adicionales, listas, condiciones, talonarios, perfiles, cuentas...), cuanto se usa cada
# cosa y que columnas de los maestros tienen datos. Por grupos, para que cada pedido tarde poco.
# Solo consultas fijas; los nombres de tablas y columnas que salen de la base se validan antes de
# armar un SELECT. Cada consulta se lee aparte: si una falla, queda el motivo y se sigue.
MAX_FILAS_CONFIG = 3000
MAX_TEXTO_CONFIG = 2000

_ENTERAS = {
    "campos": ("CAMPO", "CAMPOADICIONAL", "DOMINIO", "ITEMDOMINIO", "TABLA", "FILA_TABLA", "PROCESO", "TYP",
               "XML_COMPONENTE"),
    "ventas": ("GVA10", "GVA01", "RENGLON_CONDICION_VENTA", "GVA43", "GVA05", "GVA23", "GVA24", "TIPO_COMPROBANTE_GV",
               "PERFIL_FACTURACION", "PERFIL_FACTURACION_USUARIO", "PERFIL_PEDIDO", "PERFIL_PEDIDO_USUARIO",
               "PERFIL_REMITO", "TALONARIO_PERFIL_REMITO", "USUARIO_PERFIL_REMITO", "PERFIL_NOTA_CREDITO",
               "USUARIO_PERFIL_NOTA_CREDITO", "PERFIL_MEDIO_PAGO", "MODELO_PEDIDO", "MODELO_PEDIDO_CLIENTE",
               "ASIENTO_MODELO_GV", "GVA_AUDITORIA_BAJA_COMPROBANTES", "TIENDA"),
    "compras": ("CPA70", "TIPO_GASTO_CP", "CONDICION_COMPRA", "RENGLON_CONDICION_COMPRA", "CONCEPTO_CP", "CPA14",
                "CPA56", "CPA57", "TIPO_COMPROBANTE_CP", "TIPO_COMPROBANTE_TALONARIO_COMPRAS", "CPA_CAMPO_AUTORIZACION",
                "CPA_CONCEPTO_AUTORIZACION", "CPA_PARAMETRO_CONCEPTO_AUTORIZACION_OC", "PARAMETRO_CP",
                "ASIENTO_MODELO_CP", "CPA_AUDITORIA_BAJA_COMPROBANTE"),
    "stock": ("STA22", "MEDIDA", "STA13", "STA03", "STA16", "STA17", "TIPO_UNIDAD"),
    "tesoreria": ("SBA01", "SBA02", "SBA03", "SBA12", "SBA29", "SBA42", "SBA43", "TIPO_COMPROBANTE_SB",
                  "MODELO_INGRESO_SB", "MODELO_INGRESO_SB_USUARIO", "PERFIL_CIERRE_CAJA", "FORMA_COBRO"),
    "contabilidad": ("CUENTA", "EJERCICIO", "TIPO_ASIENTO", "PARAMETRO_CN", "MONEDA", "RUBRO_CN", "TIPO_AUXILIAR",
                     "AUXILIAR", "REGLA_APROPIACION", "MODULO"),
    "sistema": ("EMPRESA", "SUCURSAL", "AUDI_MAESTROAUDITORIA", "AUDI_REGISTROMAESTRO", "AUDI_CAMPOMAESTRO",
                "FORMULARIO_GRAFICO", "TALONARIO_VENTAS_FORMULARIO_GRAFICO", "TN_MODULO"),
}

# Cuanto se usa cada cosa (agrupados, sin traer movimientos uno por uno)
_USO = {
    "ventas": {
        "uso_listas_precios": "SELECT ID_GVA10, COUNT(*) AS PRECIOS FROM GVA17 GROUP BY ID_GVA10",
        "uso_listas_facturas": "SELECT NRO_DE_LIS, COUNT(*) AS COMPROBANTES, MIN(FECHA_EMIS) AS PRIMERA, "
                               "MAX(FECHA_EMIS) AS ULTIMA FROM GVA12 GROUP BY NRO_DE_LIS",
        "uso_listas_clientes": "SELECT ID_GVA10, COUNT(*) AS CLIENTES FROM GVA14 GROUP BY ID_GVA10",
        "uso_condiciones_facturas": "SELECT COND_VTA, COUNT(*) AS COMPROBANTES, MAX(FECHA_EMIS) AS ULTIMA "
                                    "FROM GVA12 GROUP BY COND_VTA",
        "uso_condiciones_clientes": "SELECT ID_GVA01, COUNT(*) AS CLIENTES FROM GVA14 GROUP BY ID_GVA01",
        "uso_talonarios": "SELECT T_COMP, TALONARIO, COUNT(*) AS COMPROBANTES, MAX(FECHA_EMIS) AS ULTIMA "
                          "FROM GVA12 GROUP BY T_COMP, TALONARIO",
        "uso_vendedores": "SELECT COD_VENDED, COUNT(*) AS COMPROBANTES, MAX(FECHA_EMIS) AS ULTIMA FROM GVA12 GROUP BY COD_VENDED",
        "uso_usuarios": "SELECT USUARIO_INGRESO, TERMINAL_INGRESO, COUNT(*) AS COMPROBANTES, MAX(FECHA_INGRESO) AS ULTIMA "
                        "FROM GVA12 GROUP BY USUARIO_INGRESO, TERMINAL_INGRESO",
        "uso_tipos_comprobante": "SELECT T_COMP, YEAR(FECHA_EMIS) AS ANIO, COUNT(*) AS COMPROBANTES FROM GVA12 "
                                 "GROUP BY T_COMP, YEAR(FECHA_EMIS)",
    },
    "compras": {
        "uso_gastos": "SELECT COD_GASTO, COUNT(*) AS COMPROBANTES, MAX(FECHA_EMIS) AS ULTIMA FROM CPA04 GROUP BY COD_GASTO",
        "uso_condiciones": "SELECT COND_COMPR, COUNT(*) AS COMPROBANTES, MAX(FECHA_EMIS) AS ULTIMA FROM CPA04 GROUP BY COND_COMPR",
        "uso_vencimientos": "SELECT YEAR(FECHA_EMIS) AS ANIO, COUNT(*) AS COMPROBANTES, SUM(CASE WHEN FECHA_VTO IS NULL "
                            "OR FECHA_VTO < '1900-01-02' THEN 1 ELSE 0 END) AS SIN_VENCIMIENTO FROM CPA04 GROUP BY YEAR(FECHA_EMIS)",
        "uso_usuarios": "SELECT USUARIO_INGRESO, TERMINAL_INGRESO, COUNT(*) AS COMPROBANTES, MAX(FECHA_INGRESO) AS ULTIMA "
                        "FROM CPA04 GROUP BY USUARIO_INGRESO, TERMINAL_INGRESO",
        "uso_tipos_comprobante": "SELECT T_COMP, YEAR(FECHA_EMIS) AS ANIO, COUNT(*) AS COMPROBANTES FROM CPA04 "
                                 "GROUP BY T_COMP, YEAR(FECHA_EMIS)",
        "uso_carpetas": "SELECT ESTADO_CAR, YEAR(FEC_APERT) AS ANIO, COUNT(*) AS CARPETAS FROM CPA65 GROUP BY ESTADO_CAR, YEAR(FEC_APERT)",
    },
    "stock": {
        "uso_medidas": "SELECT ID_MEDIDA_STOCK, COUNT(*) AS ARTICULOS FROM STA11 GROUP BY ID_MEDIDA_STOCK",
        "uso_depositos": "SELECT ID_STA22, COUNT(*) AS ARTICULOS, SUM(CASE WHEN CANT_STOCK <> 0 THEN 1 ELSE 0 END) "
                         "AS CON_SALDO FROM STA19 GROUP BY ID_STA22",
        "uso_tipos_comprobante": "SELECT T_COMP, YEAR(FECHA_MOV) AS ANIO, COUNT(*) AS COMPROBANTES FROM STA14 "
                                 "GROUP BY T_COMP, YEAR(FECHA_MOV)",
    },
    "tesoreria": {
        "uso_cuentas": "SELECT r.ID_SBA01, COUNT(*) AS RENGLONES, MAX(c.FECHA) AS ULTIMA FROM SBA05 r "
                       "JOIN SBA04 c ON c.ID_SBA04 = r.ID_SBA04 GROUP BY r.ID_SBA01",
        "uso_cuentas_sin_fecha": "SELECT ID_SBA01, COUNT(*) AS RENGLONES FROM SBA05 GROUP BY ID_SBA01",
    },
    "contabilidad": {
        "uso_cuentas": "SELECT ID_CUENTA, COUNT(*) AS RENGLONES FROM RENGLON_ANALITICO_CN GROUP BY ID_CUENTA",
    },
    "sistema": {
        "auditoria_ultimos": "SELECT TOP 300 * FROM AUDITORIA ORDER BY 1 DESC",
    },
}

# Maestros y comprobantes: que columnas tienen datos (de ahi sale que campos se usan de verdad)
_LLENADO = {
    "maestros": ("STA11", "GVA14", "CPA01", "GVA23", "GVA24", "STA22", "SBA01"),
    "comprobantes": ("GVA12", "GVA53", "GVA21", "GVA03", "CPA04", "CPA65", "CPA66", "STA14", "STA20", "SBA04"),
}

GRUPOS_RADIOGRAFIA_TANGO = {
    "catalogo": "Todas las tablas (también las vacías: lo que Tango tiene y no se usa), vistas, procedimientos y triggers",
    "campos": "Campos adicionales y dónde se usan",
    "ventas": "Listas de precios, condiciones, talonarios, perfiles, comprobantes borrados y cuánto se usa cada uno",
    "compras": "Conceptos de gasto, condiciones, talonarios, autorizaciones, comprobantes borrados y uso",
    "stock": "Depósitos, unidades de medida, tipos de comprobante y uso",
    "tesoreria": "Cuentas, tipos de comprobante, modelos de ingreso, cierre de caja y uso de cada cuenta",
    "contabilidad": "Plan de cuentas, ejercicios, tipos de asiento, parámetros y uso de cada cuenta",
    "sistema": "Empresa, sucursales, auditoría configurada y últimos cambios auditados, formularios",
    "maestros": "Artículos, clientes, proveedores y demás: qué columnas tienen datos y en cuántos registros",
    "comprobantes": "Comprobantes de venta, compra, stock y tesorería: qué columnas tienen datos",
}

_NOMBRE_SQL = re.compile(r"^[A-Za-z0-9_]{1,128}$")


def _corto(v):
    if isinstance(v, str) and len(v) > MAX_TEXTO_CONFIG:
        return v[:MAX_TEXTO_CONFIG] + f"… ({len(v)} caracteres)"
    return v


def _condicion_lleno(columna: str, tipo: str) -> str:
    c = f"[{columna}]"
    tipo = (tipo or "").lower()
    if tipo in ("char", "varchar", "nchar", "nvarchar", "text", "ntext"):
        return f"LTRIM(RTRIM(CAST({c} AS nvarchar(4000)))) <> ''"
    if tipo in ("int", "bigint", "smallint", "tinyint", "decimal", "numeric", "float", "real", "money", "smallmoney"):
        return f"{c} <> 0"
    if tipo in ("datetime", "smalldatetime", "date", "datetime2"):
        return f"{c} > '1800-01-02'"
    if tipo == "bit":
        return f"{c} = 1"
    if tipo == "xml":
        return f"CAST({c} AS nvarchar(max)) LIKE '%<CA[_]%'"
    return f"{c} IS NOT NULL"


def _sql_radiografia_tango(q, grupo: str) -> dict:
    out: dict = {"grupo": grupo, "tablas": {}, "errores": {}}

    def leer(nombre: str, sql: str) -> list[dict]:
        try:
            filas = q(sql)
        except ErrorSQL as e:
            out["errores"][nombre] = str(e)
            filas = []
        filas = filas if isinstance(filas, list) else ([filas] if filas else [])
        out["tablas"][nombre] = filas
        return filas

    if grupo == "catalogo":
        leer("tablas", "SELECT t.name AS TABLA, SUM(p.rows) AS FILAS, MAX(c.n) AS COLUMNAS, MAX(t.create_date) AS CREADA, "
                       "MAX(t.modify_date) AS MODIFICADA FROM sys.tables t JOIN sys.partitions p ON p.object_id = t.object_id "
                       "AND p.index_id IN (0, 1) JOIN (SELECT object_id, COUNT(*) AS n FROM sys.columns GROUP BY object_id) c "
                       "ON c.object_id = t.object_id GROUP BY t.name ORDER BY t.name")
        leer("objetos", "SELECT o.type_desc AS TIPO, o.name AS NOMBRE, OBJECT_NAME(o.parent_object_id) AS TABLA, "
                        "o.create_date AS CREADO, o.modify_date AS MODIFICADO FROM sys.objects o "
                        "WHERE o.type IN ('V', 'P', 'FN', 'IF', 'TF', 'TR') ORDER BY o.type_desc, o.name")
        leer("triggers_codigo", "SELECT TOP 300 OBJECT_NAME(t.object_id) AS TRIGGER_NOMBRE, OBJECT_NAME(t.parent_id) AS TABLA, "
                                "t.is_disabled AS DESHABILITADO, m.definition AS CODIGO FROM sys.triggers t "
                                "JOIN sys.sql_modules m ON m.object_id = t.object_id")
        return out

    for tabla in _ENTERAS.get(grupo, ()):
        leer(tabla, f"SELECT TOP {MAX_FILAS_CONFIG} * FROM {tabla}")
    for nombre, sql in _USO.get(grupo, {}).items():
        leer(nombre, sql)

    if grupo == "campos":
        # Tablas con columna CAMPOS_ADICIONALES: cuantos registros tienen alguno cargado y ejemplos
        cols = leer("tablas_con_campos", "SELECT c.TABLE_NAME AS TABLA FROM INFORMATION_SCHEMA.COLUMNS c "
                    "JOIN INFORMATION_SCHEMA.TABLES x ON x.TABLE_NAME = c.TABLE_NAME AND x.TABLE_TYPE = 'BASE TABLE' "
                    "WHERE c.COLUMN_NAME = 'CAMPOS_ADICIONALES' ORDER BY c.TABLE_NAME")
        uso = []
        for fila in cols:
            t = _texto(fila.get("TABLA"))
            if not _NOMBRE_SQL.match(t):
                continue
            cuenta = leer(f"uso:{t}", f"SELECT COUNT(*) AS TOTAL, SUM(CASE WHEN CAST(CAMPOS_ADICIONALES AS nvarchar(max)) "
                                      f"LIKE '%<CA[_]%' THEN 1 ELSE 0 END) AS CON_DATOS FROM [{t}]")
            out["tablas"].pop(f"uso:{t}", None)
            if not cuenta or not cuenta[0].get("CON_DATOS"):
                continue
            ejemplos = leer(f"ej:{t}", f"SELECT TOP 3 CAST(CAMPOS_ADICIONALES AS nvarchar(max)) AS XML FROM [{t}] "
                                       f"WHERE CAST(CAMPOS_ADICIONALES AS nvarchar(max)) LIKE '%<CA[_]%'")
            out["tablas"].pop(f"ej:{t}", None)
            uso.append({"TABLA": t, "TOTAL": cuenta[0].get("TOTAL"), "CON_DATOS": cuenta[0].get("CON_DATOS"),
                        "EJEMPLOS": [_texto(e.get("XML")) for e in ejemplos]})
        out["tablas"]["uso_campos_adicionales"] = uso

    for tabla in _LLENADO.get(grupo, ()):
        cols = leer(f"columnas:{tabla}", "SELECT COLUMN_NAME AS c, DATA_TYPE AS tipo FROM INFORMATION_SCHEMA.COLUMNS "
                    f"WHERE TABLE_NAME = '{tabla}' ORDER BY ORDINAL_POSITION")
        out["tablas"].pop(f"columnas:{tabla}", None)
        cols = [x for x in cols if _NOMBRE_SQL.match(_texto(x.get("c"))) and
                _texto(x.get("tipo")).lower() not in ("timestamp", "image", "varbinary", "binary")]
        if not cols:
            continue
        sumas = ", ".join(f"SUM(CASE WHEN {_condicion_lleno(_texto(x.get('c')), _texto(x.get('tipo')))} "
                          f"THEN 1 ELSE 0 END) AS c{i}" for i, x in enumerate(cols))
        res = leer(f"llenado:{tabla}", f"SELECT COUNT(*) AS TOTAL, {sumas} FROM [{tabla}]")
        out["tablas"].pop(f"llenado:{tabla}", None)
        if not res:
            continue
        total = res[0].get("TOTAL") or 0
        out["tablas"][tabla] = [{"COLUMNA": _texto(x.get("c")), "TIPO": _texto(x.get("tipo")),
                                 "CON_DATOS": res[0].get(f"c{i}") or 0, "TOTAL": total} for i, x in enumerate(cols)]
    return out


def _radiografia_tango_local(grupo: str) -> dict:
    datos = _correr(_sql_radiografia_tango, grupo)
    # Sin vacios ni FILLER, pero los ceros y los "no" quedan: en configuracion tambien dicen algo
    limpiar = lambda f: {k: _corto(v) for k, v in f.items() if v not in (None, "") and not str(k).startswith("FILLER")}
    datos["tablas"] = {t: [limpiar(f) if isinstance(f, dict) else f for f in filas]
                       for t, filas in (datos.get("tablas") or {}).items()}
    datos["filas"] = {t: len(filas) for t, filas in datos["tablas"].items()}
    return datos


def radiografia_tango(grupo: str) -> dict:
    """Configuracion de Tango y cuanto se usa cada cosa, por grupo (ver GRUPOS_RADIOGRAFIA_TANGO). Diagnostico."""
    grupo = (grupo or "").strip().lower()
    if grupo not in GRUPOS_RADIOGRAFIA_TANGO:
        raise ValueError("Grupos: " + ", ".join(GRUPOS_RADIOGRAFIA_TANGO))
    if es_servidor():
        return _radiografia_tango_local(grupo)
    return _remoto("radiografia_tango", {"grupo": grupo}, tiempo=900)


# ------------------------------------------------------------------ cotizaciones nuevas (para precios automaticos)
# Cabecera (GVA08) y renglones (GVA09) de las cotizaciones con ID mayor a uno dado. Los renglones se
# unen por ID_GVA08 si existe esa columna en GVA09; si no, por talonario y numero.
def _sql_cotizaciones_desde(q, desde_id: int) -> dict:
    out: dict = {}
    out["maximo"] = _primero(q("SELECT ISNULL(MAX(ID_GVA08), 0) AS m FROM GVA08"), "m")
    out["cabeceras"] = q(f"SELECT TOP 60 * FROM GVA08 WHERE ID_GVA08 > {desde_id} ORDER BY ID_GVA08 DESC")
    cols = [x.get("c") for x in q("SELECT COLUMN_NAME AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'GVA09'")]
    out["renglones"] = []
    if out["cabeceras"]:
        ids = ",".join(str(int(x.get("ID_GVA08") or 0)) for x in out["cabeceras"])
        if _contiene(cols, "ID_GVA08"):
            out["renglones"] = q(f"SELECT r.*, a.DESCRIPCIO AS DESC_ARTICULO FROM GVA09 r LEFT JOIN STA11 a ON a.COD_ARTICU = r.COD_ARTICU WHERE r.ID_GVA08 IN ({ids})")
        else:
            out["renglones"] = q(f"SELECT q.ID_GVA08 AS ID_GVA08, r.*, a.DESCRIPCIO AS DESC_ARTICULO FROM GVA09 r JOIN GVA08 q ON q.N_COTIZ COLLATE DATABASE_DEFAULT = r.N_COTIZ COLLATE DATABASE_DEFAULT LEFT JOIN STA11 a ON a.COD_ARTICU = r.COD_ARTICU WHERE q.ID_GVA08 IN ({ids})")
    return out


def _cotizaciones_desde_local(desde_id: int) -> dict:
    datos = _correr(_sql_cotizaciones_desde, int(desde_id))
    renglones: dict[int, list[dict]] = {}
    for r in _como_lista(datos.get("renglones")):
        precio = _num(_campo(r, "PRECIO", "PRECIO_LISTA", "PRECIO_PAN"))
        renglones.setdefault(int(r.get("ID_GVA08") or 0), []).append({
            "codigo": str(r.get("COD_ARTICU") or "").strip(), "descripcion": str(r.get("DESC_ARTICULO") or "").strip(),
            "precio": round(precio, 4) if precio is not None else None,
            "bonificacion": _num(_campo(r, "PORC_BONIF", "BONIFICACI", "PORC_DTO", defecto=0)) or 0,
            "renglon": _campo(r, "N_RENGLON", "N_RENGL_V", defecto=0)})
    cotizaciones = []
    for c in _como_lista(datos.get("cabeceras")):
        i = int(c.get("ID_GVA08") or 0)
        cotizaciones.append({"id": i, "numero": str(c.get("N_COTIZ") or "").strip(), "estado": c.get("ESTADO"),
                             "id_lista": c.get("ID_GVA10"), "codigo_cliente": str(c.get("COD_CLIENT") or "").strip(),
                             "id_cliente": c.get("ID_GVA14"), "fecha": c.get("FECHA_EMIS"),
                             "en_pesos": _en_pesos(_campo(c, "MON_CTE", "MONEDA", defecto=True)),
                             "renglones": sorted(renglones.get(i, []), key=lambda x: x["renglon"] or 0)})
    return {"maximo": int(datos.get("maximo") or 0), "cotizaciones": cotizaciones}


def cotizaciones_desde(desde_id: int) -> dict:
    """Las 60 cotizaciones mas nuevas con ID_GVA08 > desde_id, con sus renglones, y el ID mas alto (base, solo lectura).
    Solo se usa en la Herramienta del servidor."""
    return _cotizaciones_desde_local(desde_id)


# ------------------------------------------------------------------ trazabilidad de una partida
# Dada una partida o un despacho: en que partidas quedo (STA08), cuanto queda y donde (STA10) y
# todos los comprobantes que la movieron, con su cliente o proveedor. La tabla que une renglon de
# stock con partida cambia entre versiones: se busca igual que en _RENGLONES_REMITO. Solo lectura.
def _sql_traza_partida(q, p: str) -> dict:
    out: dict = {}
    en = f"SELECT N_PARTIDA FROM STA08 WHERE N_PARTIDA = '{p}' OR N_DESPACHO = '{p}' UNION SELECT '{p}'"
    try:
        out["partidas"] = q(f"SELECT TOP 60 * FROM STA08 WHERE N_PARTIDA = '{p}' OR N_DESPACHO = '{p}'")
    except ErrorSQL as e:
        out["partidas"] = []
        out["partidas_error"] = str(e)
    try:
        out["saldos"] = q(f"SELECT s.COD_ARTICU AS COD_ARTICU, a.DESCRIPCIO AS DESCRIPCION, s.N_PARTIDA AS N_PARTIDA, d.NOMBRE_SUC AS DEPOSITO, s.CANTIDAD AS CANTIDAD FROM STA10 s LEFT JOIN STA11 a ON a.COD_ARTICU = s.COD_ARTICU LEFT JOIN STA22 d ON d.COD_SUCURS = s.COD_DEPOSI WHERE s.N_PARTIDA IN ({en})")
    except ErrorSQL as e:
        out["saldos"] = []
        out["saldos_error"] = str(e)
    cols = q("SELECT TABLE_NAME AS t, COLUMN_NAME AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME LIKE 'STA%' AND COLUMN_NAME IN ('ID_STA14','N_PARTIDA','NCOMP_IN_S','TCOMP_IN_S','COD_ARTICU','CANTIDAD','TIPO_MOV')")
    tiene = _tiene(cols)
    tp = _tabla_partidas(cols, ("STA20", "STA08", "STA10"))
    out["tabla"] = tp[0] if tp else None
    out["movimientos"] = []
    if tp:
        t = tp[0]
        u20 = "r.ID_STA14 = c.ID_STA14" if tiene("STA20", "ID_STA14") else "r.TCOMP_IN_S = c.TCOMP_IN_S AND r.NCOMP_IN_S = c.NCOMP_IN_S"
        tipo = "x.TIPO_MOV" if tiene(t, "TIPO_MOV") else f"(SELECT TOP 1 r.TIPO_MOV FROM STA20 r WHERE {u20} AND r.COD_ARTICU = x.COD_ARTICU)"
        sel = f"SELECT TOP 1000 x.COD_ARTICU AS COD_ARTICU, x.N_PARTIDA AS N_PARTIDA, x.CANTIDAD AS CANTIDAD, {tipo} AS TIPO_MOV, c.T_COMP AS T_COMP, c.N_COMP AS N_COMP, c.FECHA_MOV AS FECHA, c.COD_PRO_CL AS COD_TERCERO"
        de = f" FROM {t} x JOIN STA14 c ON c.TCOMP_IN_S = x.TCOMP_IN_S AND c.NCOMP_IN_S = x.NCOMP_IN_S"
        donde = f" WHERE x.N_PARTIDA IN ({en}) ORDER BY c.FECHA_MOV DESC"
        try:
            out["movimientos"] = q(sel + ", g.RAZON_SOCI AS CLIENTE, pr.NOM_PROVEE AS PROVEEDOR, a.DESCRIPCIO AS DESCRIPCION" + de + " LEFT JOIN GVA14 g ON g.COD_CLIENT = c.COD_PRO_CL LEFT JOIN CPA01 pr ON pr.COD_PROVEE = c.COD_PRO_CL LEFT JOIN STA11 a ON a.COD_ARTICU = x.COD_ARTICU" + donde)
        except ErrorSQL as e:
            out["aviso"] = str(e)
            try:
                out["movimientos"] = q(sel + de + donde)
            except ErrorSQL as e2:
                out["movimientos"] = []
                out["movimientos_error"] = str(e2)
    return out
_PARTIDA = re.compile(r"[A-Za-z0-9 ._/\-]{1,30}")
_SALIDAS = {"FAC", "REM", "EGR", "DEV"}     # si no se sabe el TIPO_MOV


def _validar_partida(texto: str) -> str:
    texto = (texto or "").strip()
    if not _PARTIDA.fullmatch(texto):
        raise ValueError("Escribí un número de partida o de despacho (letras, números, guiones o puntos).")
    return texto


def armar_traza(datos: dict, texto: str) -> dict:
    """Ordena lo que devuelve _TRAZA_PARTIDA: partidas, saldos, movimientos y a que clientes salio."""
    partidas = []
    for f in _como_lista(datos.get("partidas")):
        partidas.append({"partida": str(f.get("N_PARTIDA") or "").strip(), "despacho": str(f.get("N_DESPACHO") or "").strip(),
                         "carpeta": f.get("ID_CARPETA"), "fecha": _fecha_corta(_campo(f, "FECHA", "FECHA_ING", "FEC_ALTA")),
                         "vencimiento": _fecha_corta(_campo(f, "FECHA_VTO", "FEC_VENCIM", "F_VENCIM"))})
    saldos = []
    for f in _como_lista(datos.get("saldos")):
        cant = round(_num(f.get("CANTIDAD")) or 0, 4)
        saldos.append({"codigo": str(f.get("COD_ARTICU") or "").strip(), "descripcion": str(f.get("DESCRIPCION") or "").strip(),
                       "partida": str(f.get("N_PARTIDA") or "").strip(), "deposito": str(f.get("DEPOSITO") or "").strip(),
                       "cantidad": cant})
    movimientos = []
    for f in _como_lista(datos.get("movimientos")):
        t = str(f.get("T_COMP") or "").strip()
        tipo_mov = str(f.get("TIPO_MOV") or "").strip().upper()
        sale = tipo_mov == "S" if tipo_mov in ("S", "E") else t in _SALIDAS
        cant = abs(_num(f.get("CANTIDAD")) or 0)
        cliente = str(f.get("CLIENTE") or "").strip()
        movimientos.append({
            "fecha": _fecha_corta(f.get("FECHA")), "t_comp": t, "tipo": _TIPOS.get(t, t),
            "numero": _numero_comprobante(str(f.get("N_COMP") or "")),
            "codigo": str(f.get("COD_ARTICU") or "").strip(), "descripcion": str(f.get("DESCRIPCION") or "").strip(),
            "partida": str(f.get("N_PARTIDA") or "").strip(),
            "cantidad": round(-cant if sale else cant, 4),
            "tercero": cliente or str(f.get("PROVEEDOR") or "").strip() or str(f.get("COD_TERCERO") or "").strip(),
            "codigo_tercero": str(f.get("COD_TERCERO") or "").strip(),
            "es_cliente": bool(cliente),
        })
    # A que clientes salio: salidas netas por cliente (las devoluciones restan)
    clientes: dict[str, dict] = {}
    for m in movimientos:
        if not m["es_cliente"]:
            continue
        c = clientes.setdefault(m["codigo_tercero"] or m["tercero"], {"cliente": m["tercero"], "codigo": m["codigo_tercero"],
                                                                     "cantidad": 0.0, "comprobantes": [], "ultima": None})
        c["cantidad"] = round(c["cantidad"] - m["cantidad"], 4)
        c["comprobantes"].append(f"{m['t_comp']} {m['numero']}".strip())
        c["ultima"] = max(c["ultima"] or "", m["fecha"] or "") or None
    por_cliente = sorted(clientes.values(), key=lambda c: -c["cantidad"])
    return {"buscado": texto, "partidas": partidas, "saldos": saldos, "movimientos": movimientos, "clientes": por_cliente,
            "saldo_total": round(sum(s["cantidad"] for s in saldos), 4),
            "tabla": datos.get("tabla"), "movimientos_leidos": bool(datos.get("tabla")) and not datos.get("movimientos_error"),
            "aviso": datos.get("movimientos_error") or datos.get("saldos_error") or datos.get("partidas_error")}


def _traza_partida_local(texto: str) -> dict:
    texto = _validar_partida(texto)
    clave = ("traza", texto.upper())
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA:
        return _cache[clave][1]
    res = armar_traza(_correr(_sql_traza_partida, texto), texto)
    _cache[clave] = (time.time(), res)
    return res


def traza_partida(texto: str) -> dict:
    """Trazabilidad de una partida o despacho: saldos, movimientos y clientes a los que salio (base, solo lectura)."""
    texto = _validar_partida(texto)
    if _es_demo():
        from . import demo_base
        return demo_base.traza_partida(texto)
    if es_servidor():
        return _traza_partida_local(texto)
    return _remoto("traza_partida", {"p": texto})


# ------------------------------------------------------------------ trazabilidad de un articulo
# Cuanto entro y salio de un articulo en un periodo, agrupado por comprobante y por cliente o
# proveedor (todo el periodo, sumado en SQL), y el detalle de los ultimos movimientos. Mismas uniones
# que _MOVIMIENTOS, de la mas completa a la mas simple. Solo lectura.
def _sql_traza_articulo(q, codigo: str, desde: str, hasta_excl: str) -> dict:
    out: dict = {}
    fil = f"r.COD_ARTICU = '{codigo}' AND c.FECHA_MOV >= '{desde}' AND c.FECHA_MOV < '{hasta_excl}'"
    uniones = [
        {"de": "FROM STA20 r JOIN STA14 c ON c.ID_STA14 = r.ID_STA14 LEFT JOIN GVA14 g ON g.COD_CLIENT = c.COD_PRO_CL LEFT JOIN CPA01 p ON p.COD_PROVEE = c.COD_PRO_CL", "nombres": "MAX(g.RAZON_SOCI) AS CLIENTE, MAX(p.NOM_PROVEE) AS PROVEEDOR", "nom1": "g.RAZON_SOCI AS CLIENTE, p.NOM_PROVEE AS PROVEEDOR"},
        {"de": "FROM STA20 r JOIN STA14 c ON c.ID_STA14 = r.ID_STA14 LEFT JOIN GVA14 g ON g.COD_CLIENT = c.COD_PRO_CL", "nombres": "MAX(g.RAZON_SOCI) AS CLIENTE", "nom1": "g.RAZON_SOCI AS CLIENTE"},
        {"de": "FROM STA20 r JOIN STA14 c ON c.TCOMP_IN_S = r.TCOMP_IN_S AND c.NCOMP_IN_S = r.NCOMP_IN_S", "nombres": "MAX(c.COD_PRO_CL) AS COD2", "nom1": "c.COD_PRO_CL AS COD2"},
    ]
    ultimo = ""
    for i, u in enumerate(uniones):
        try:
            out["grupos"] = q("SELECT c.T_COMP AS T_COMP, r.TIPO_MOV AS TIPO_MOV, c.COD_PRO_CL AS COD, " + u["nombres"] + ", SUM(ABS(r.CANTIDAD)) AS CANTIDAD, COUNT(DISTINCT c.N_COMP) AS COMPROBANTES, COUNT(*) AS RENGLONES, MIN(c.FECHA_MOV) AS PRIMERA, MAX(c.FECHA_MOV) AS ULTIMA " + u["de"] + f" WHERE {fil} GROUP BY c.T_COMP, r.TIPO_MOV, c.COD_PRO_CL")
            out["movimientos"] = q(f"SELECT TOP {MAX_MOVIMIENTOS_TRAZA} c.T_COMP AS C_T_COMP, c.N_COMP AS C_N_COMP, c.FECHA_MOV AS C_FECHA, c.COD_PRO_CL AS C_COD, " + u["nom1"] + ", r.* " + u["de"] + f" WHERE {fil} ORDER BY c.FECHA_MOV DESC, c.N_COMP DESC")
            out["consulta"] = i
            return out
        except ErrorSQL as e:
            ultimo = str(e)
    raise ErrorSQL(f"Trazabilidad: {ultimo}")
MAX_MOVIMIENTOS_TRAZA = 500
_TRANSFERENCIAS = {"TRA", "TRF"}
_AJUSTES = {"AJU", "TIN"}
_FECHA_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")


def _validar_periodo(desde: str, hasta: str) -> tuple[str, str]:
    """desde inclusive, hasta inclusive (aaaa-mm-dd). Vacios: desde el principio / hasta hoy."""
    desde = (desde or "").strip() or "1900-01-01"
    hasta = (hasta or "").strip() or date.today().isoformat()
    for v in (desde, hasta):
        if not _FECHA_ISO.fullmatch(v):
            raise ValueError("Fecha inválida: usá aaaa-mm-dd.")
        date.fromisoformat(v)
    if desde > hasta:
        raise ValueError("La fecha desde es posterior a la fecha hasta.")
    return desde, hasta


def _sale(tipo_mov, t_comp: str) -> bool:
    tipo = str(tipo_mov or "").strip().upper()
    return tipo == "S" if tipo in ("S", "E") else t_comp in _SALIDAS


def _clase(t_comp: str, sale: bool) -> str:
    """En que columna cae un movimiento: transferencia (entre depositos), ajuste, o entrada/salida real."""
    if t_comp in _TRANSFERENCIAS:
        return "transferencia"
    if t_comp in _AJUSTES:
        return "ajuste"
    return "salida" if sale else "entrada"


def armar_traza_articulo(datos: dict, codigo: str, desde: str, hasta: str) -> dict:
    """Ordena lo que devuelve _TRAZA_ARTICULO: totales, por comprobante, por cliente y por proveedor."""
    tot = {"entro": 0.0, "salio": 0.0, "ajustes": 0.0, "transferencias": 0.0, "comprobantes": 0}
    por_tipo: dict[tuple, dict] = {}
    terceros: dict[tuple, dict] = {}
    for f in _como_lista(datos.get("grupos")):
        t = str(f.get("T_COMP") or "").strip()
        sale = _sale(f.get("TIPO_MOV"), t)
        cant = abs(_num(f.get("CANTIDAD")) or 0)
        n = int(_num(f.get("COMPROBANTES")) or 0)
        clase = _clase(t, sale)
        if clase == "entrada":
            tot["entro"] += cant
        elif clase == "salida":
            tot["salio"] += cant
        elif clase == "ajuste":
            tot["ajustes"] += -cant if sale else cant
        else:
            tot["transferencias"] += cant
        tot["comprobantes"] += n
        k = (t, "S" if sale else "E")
        x = por_tipo.setdefault(k, {"t_comp": t, "tipo": _TIPOS.get(t, t), "sale": sale, "clase": clase,
                                    "cantidad": 0.0, "comprobantes": 0, "ultima": None})
        x["cantidad"] += cant
        x["comprobantes"] += n
        x["ultima"] = max(x["ultima"] or "", _fecha_corta(f.get("ULTIMA")) or "") or None
        if clase in ("transferencia", "ajuste"):
            continue
        cod = str(f.get("COD") or f.get("COD2") or "").strip()
        cliente, proveedor = str(f.get("CLIENTE") or "").strip(), str(f.get("PROVEEDOR") or "").strip()
        # el mismo codigo puede ser de un cliente y de un proveedor: lo que sale va a un cliente, lo que entra viene de un proveedor
        if sale:
            lado, nombre = ("cliente", cliente) if cliente or not proveedor else ("proveedor", proveedor)
        else:
            lado, nombre = ("proveedor", proveedor) if proveedor else ("cliente", cliente)
        if not cod and not nombre:
            lado, nombre = ("cliente" if sale else "proveedor"), ""
        y = terceros.setdefault((lado, cod or nombre), {"lado": lado, "codigo": cod, "nombre": nombre or cod or "Sin cliente ni proveedor",
                                                        "salio": 0.0, "entro": 0.0, "comprobantes": 0, "primera": None, "ultima": None})
        y["salio" if sale else "entro"] += cant
        y["comprobantes"] += n
        y["primera"] = min(filter(None, [y["primera"], _fecha_corta(f.get("PRIMERA"))]), default=None)
        y["ultima"] = max(filter(None, [y["ultima"], _fecha_corta(f.get("ULTIMA"))]), default=None)
    redondear = lambda d: {k: round(v, 4) if isinstance(v, float) else v for k, v in d.items()}
    clientes = sorted((redondear(y) for y in terceros.values() if y["lado"] == "cliente"), key=lambda y: (-(y["salio"] - y["entro"]), y["nombre"]))
    proveedores = sorted((redondear(y) for y in terceros.values() if y["lado"] == "proveedor"), key=lambda y: (-(y["entro"] - y["salio"]), y["nombre"]))
    movimientos = []
    for f in _como_lista(datos.get("movimientos")):
        t = str(f.get("C_T_COMP") or "").strip()
        sale = _sale(f.get("TIPO_MOV"), t)
        cant = abs(_num(f.get("CANTIDAD")) or 0)
        cod = str(f.get("C_COD") or "").strip()
        partida = next((str(v).strip() for k, v in f.items() if "PARTIDA" in k.upper() and v not in (None, "")), "")
        movimientos.append({
            "fecha": _fecha_corta(f.get("C_FECHA")), "t_comp": t, "tipo": _TIPOS.get(t, t), "clase": _clase(t, sale),
            "numero": _numero_comprobante(str(f.get("C_N_COMP") or "")),
            "cantidad": round(-cant if sale else cant, 4),
            "deposito": str(f.get("COD_DEPOSI") or "").strip(),
            "tercero": "" if _clase(t, sale) == "transferencia" else
                       str((f.get("PROVEEDOR") if not sale and f.get("PROVEEDOR") else f.get("CLIENTE")) or f.get("PROVEEDOR") or cod).strip(),
            "partida": partida,
        })
    return {"codigo": codigo, "desde": None if desde <= "1900-01-01" else desde, "hasta": hasta,
            "totales": redondear(tot), "por_tipo": sorted((redondear(x) for x in por_tipo.values()), key=lambda x: (x["clase"], -x["cantidad"])),
            "clientes": clientes, "proveedores": proveedores, "movimientos": movimientos,
            "movimientos_total": sum(int(_num(f.get("RENGLONES")) or 0) for f in _como_lista(datos.get("grupos"))),
            "con_nombres": datos.get("consulta") in (0, 1)}


def _traza_articulo_local(codigo: str, desde: str, hasta: str) -> dict:
    codigo = _validar_articulo(codigo)
    desde, hasta = _validar_periodo(desde, hasta)
    clave = ("traza_art", codigo, desde, hasta)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA:
        return _cache[clave][1]
    hasta_excl = (date.fromisoformat(hasta) + timedelta(days=1)).isoformat()
    res = armar_traza_articulo(_correr(_sql_traza_articulo, codigo, desde, hasta_excl), codigo, desde, hasta)
    _cache[clave] = (time.time(), res)
    return res


def traza_articulo(codigo: str, desde: str = "", hasta: str = "") -> dict:
    """Trazabilidad de un articulo: cuanto entro y salio, a que clientes y de que proveedores (base, solo lectura)."""
    codigo = _validar_articulo(codigo)
    desde, hasta = _validar_periodo(desde, hasta)
    if _es_demo():
        from . import demo_base
        return demo_base.traza_articulo(codigo, desde, hasta)
    if es_servidor():
        return _traza_articulo_local(codigo, desde, hasta)
    return _remoto("traza_articulo", {"art": codigo, "desde": desde, "hasta": hasta}, 100)


# ------------------------------------------------------------------ ordenes de compra
# Cabeceras (CPA35) y renglones (CPA36) de las ordenes de compra a proveedores. Los nombres de
# columna no estan documentados y cambian entre versiones: se traen todas y se eligen en Python.
# Si las tablas no estan, se devuelven las que tienen "ORDEN" en algun nombre de columna.
def _sql_ordenes_compra(q) -> dict:
    out: dict = {}
    cols = q("SELECT TABLE_NAME AS t, COLUMN_NAME AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME IN ('CPA35','CPA36')")
    out["columnas_cab"] = [x.get("c") for x in cols if str(x.get("t") or "").upper() == "CPA35"]
    out["columnas_ren"] = [x.get("c") for x in cols if str(x.get("t") or "").upper() == "CPA36"]
    cab, ren = out["columnas_cab"], out["columnas_ren"]
    if not cab or not ren:
        out["candidatas"] = [x.get("t") for x in q("SELECT DISTINCT TABLE_NAME AS t FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME LIKE 'CPA%' AND COLUMN_NAME LIKE '%ORDEN%'")]
        return out
    comunes = [c for c in cab if _contiene(ren, c)]
    enlace = next((e for e in ("ID_CPA35", "N_ORDEN_CO", "NRO_ORDEN", "N_ORDEN") if _contiene(comunes, e)), None)
    if not enlace:
        enlace = next((c for c in comunes if "ORDEN" in str(c).upper()), None)
    out["enlace"] = enlace
    fecha = next((f for f in ("FEC_EMISIO", "FECHA_EMIS", "FECHA_ORDE", "FECHA") if _contiene(cab, f)), None)
    filtro = f"WHERE {fecha} >= DATEADD(month, -24, GETDATE()) ORDER BY {fecha} DESC" if fecha else "ORDER BY 1 DESC"
    prov = ", p.NOM_PROVEE AS NOMBRE_PROVEEDOR" if _contiene(cab, "COD_PROVEE") else ""
    jprov = " LEFT JOIN CPA01 p ON p.COD_PROVEE = h.COD_PROVEE" if prov else ""
    out["cabeceras"] = q(f"SELECT TOP 1500 h.*{prov} FROM CPA35 h{jprov} {filtro}")
    out["renglones"] = []
    if enlace:
        art = ", a.DESCRIPCIO AS DESC_ARTICULO" if _contiene(ren, "COD_ARTICU") else ""
        jart = " LEFT JOIN STA11 a ON a.COD_ARTICU = r.COD_ARTICU" if art else ""
        out["renglones"] = q(f"SELECT r.*{art} FROM CPA36 r{jart} JOIN (SELECT TOP 1500 {enlace} AS ENLACE_OC FROM CPA35 {filtro}) h ON h.ENLACE_OC = r.{enlace}")
    return out
VIGENCIA_ORDENES = 300


def _primera(fila: dict, nombres: tuple, parecidas: tuple = ()):
    """El valor de la primera columna que exista; si ninguna, la primera cuyo nombre tenga todas las partes de 'parecidas'."""
    for n in nombres:
        if n in fila:
            return fila[n]
    for partes in parecidas:
        for k, v in fila.items():
            if all(p in k.upper() for p in partes):
                return v
    return None


def _es_verdadero(v) -> bool:
    if isinstance(v, bool):
        return v
    return str(v or "").strip().upper() in ("TRUE", "S", "SI", "1", "T")


def armar_ordenes(datos: dict, hoy: str | None = None) -> dict:
    """Ordenes de compra con algo pendiente de recibir, la mas atrasada primero."""
    hoy = hoy or time.strftime("%Y-%m-%d")
    diag = {"columnas_cabecera": datos.get("columnas_cab") or [], "columnas_renglon": datos.get("columnas_ren") or [],
            "enlace": datos.get("enlace"), "candidatas": datos.get("candidatas") or []}
    if not diag["columnas_cabecera"] or not diag["columnas_renglon"]:
        return {"ordenes": [], "leidas": False, "diagnostico": diag,
                "aviso": "No encontré las tablas de órdenes de compra (CPA35 y CPA36) en la base de Tango."}
    enlace = datos.get("enlace")
    renglones: dict[str, list[dict]] = {}
    for r in _como_lista(datos.get("renglones")):
        pedida = _num(_primera(r, ("CANT_PEDID", "CANTIDAD", "CANT_PEDI", "CANT_ORDEN"), (("CANT", "PED"),))) or 0
        recibida = _num(_primera(r, ("CANT_RECIB", "CANT_RECI", "CANT_REC", "CANT_INGRE"), (("CANT", "REC"),)))
        pendiente = _num(_primera(r, ("CANT_PENDI", "CANT_PEN_R", "PENDIENTE"), (("CANT", "PEND"),)))
        if pendiente is None:
            pendiente = pedida - (recibida or 0)
        if recibida is None:
            recibida = pedida - pendiente
        renglones.setdefault(str(r.get(enlace) or "").strip(), []).append({
            "codigo": str(r.get("COD_ARTICU") or "").strip(),
            "descripcion": str(_campo(r, "DESC_ARTICULO", "DESCRIPCIO", defecto="")).strip(),
            "pedida": round(pedida, 4), "recibida": round(recibida, 4), "pendiente": round(max(pendiente, 0), 4),
            "precio": _num(_primera(r, ("PRECIO_PAN", "PREC_UNIT", "PRECIO", "PRECIO_NET"), (("PREC",),))),
            "entrega": _fecha_corta(_primera(r, ("FEC_ENTREG", "FECHA_ENTR", "FEC_ENTR"), (("ENTR",),))),
            "anulado": _es_verdadero(_primera(r, ("ANULADO", "ANULADA"))),
        })
    ordenes = []
    for h in _como_lista(datos.get("cabeceras")):
        if _es_verdadero(_primera(h, ("ANULADA", "ANULADO"))):
            continue
        rs = [r for r in renglones.get(str(h.get(enlace) or "").strip(), []) if not r["anulado"]]
        pend = [r for r in rs if r["pendiente"] > 1e-6]
        if not pend:
            continue
        entrega_cab = _fecha_corta(_primera(h, ("FEC_ENTREG", "FECHA_ENTR", "FEC_ENTR", "FEC_PREV"), (("ENTR",),)))
        entregas = [r["entrega"] for r in pend if r["entrega"]] or ([entrega_cab] if entrega_cab else [])
        entrega = min(entregas) if entregas else None
        atraso = None
        if entrega and entrega < hoy:
            atraso = (time.mktime(time.strptime(hoy, "%Y-%m-%d")) - time.mktime(time.strptime(entrega, "%Y-%m-%d"))) // 86400
        numero = str(_primera(h, ("N_ORDEN_CO", "NRO_ORDEN", "N_ORDEN"), (("ORDEN",),)) or h.get(enlace) or "").strip()
        ordenes.append({
            "numero": numero, "fecha": _fecha_corta(_primera(h, ("FEC_EMISIO", "FECHA_EMIS", "FECHA_ORDE", "FECHA"))),
            "entrega": entrega, "dias_atraso": int(atraso) if atraso is not None else None,
            "codigo_proveedor": str(h.get("COD_PROVEE") or "").strip(),
            "proveedor": str(_campo(h, "NOMBRE_PROVEEDOR", "NOM_PROVEE", "COD_PROVEE", defecto="")).strip(),
            "estado": str(h.get("ESTADO") or "").strip(),
            "moneda": "$" if _en_pesos(_primera(h, ("MON_CTE",)) if "MON_CTE" in h else True) else "US$",
            "renglones": rs, "pendientes": len(pend),
            "unidades_pendientes": round(sum(r["pendiente"] for r in pend), 4),
            "importe_pendiente": round(sum(r["pendiente"] * (r["precio"] or 0) for r in pend), 2),
        })
    ordenes.sort(key=lambda o: (-(o["dias_atraso"] or -1), o["entrega"] or "9999", o["fecha"] or ""))
    return {"ordenes": ordenes, "leidas": True, "diagnostico": diag, "aviso": None}


def _ordenes_compra_local() -> dict:
    clave = ("ordenes_compra",)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA_ORDENES:
        return _cache[clave][1]
    res = armar_ordenes(_correr(_sql_ordenes_compra))
    _cache[clave] = (time.time(), res)
    return res


def ordenes_compra(forzar: bool = False) -> dict:
    """Ordenes de compra a proveedores con mercaderia pendiente de recibir (base, solo lectura)."""
    if _es_demo():
        from . import demo_base
        return demo_base.ordenes_compra()
    if forzar:
        _cache.pop(("ordenes_compra",), None)
    if es_servidor():
        return _ordenes_compra_local()
    return _remoto("ordenes_compra", {"refrescar": "1"} if forzar else {})


# ------------------------------------------------------------------ facturas sin remito
# Lo facturado que falta remitir: ventas (GVA87) y compras (CPA46). Ver sin_remito.py.
VIGENCIA_SIN_REMITO = 600


def _sin_remito_local() -> dict:
    from . import sin_remito
    clave = ("sin_remito",)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA_SIN_REMITO:
        return _cache[clave][1]
    res = sin_remito.armar(_correr(sin_remito.sql))
    _cache[clave] = (time.time(), res)
    return res


def facturas_sin_remito(forzar: bool = False) -> dict:
    """Facturas de venta sin entregar y de compra sin recibir (base, solo lectura)."""
    if _es_demo():
        from . import demo_base
        return demo_base.facturas_sin_remito()
    if forzar:
        _cache.pop(("sin_remito",), None)
    if es_servidor():
        return _sin_remito_local()
    return _remoto("sin_remito", {"refrescar": "1"} if forzar else {})


# ------------------------------------------------------------------ para revisar en ventas
# Remitos ya facturados que siguen pendientes, remitos sin facturar y pedidos sin entregar. Ver revisar_ventas.py.
VIGENCIA_REVISAR = 300


def _revisar_ventas_local() -> dict:
    from . import revisar_ventas
    clave = ("revisar_ventas",)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA_REVISAR:
        return _cache[clave][1]
    res = revisar_ventas.armar(_correr(revisar_ventas.sql))
    _cache[clave] = (time.time(), res)
    return res


def revisar_ventas(forzar: bool = False) -> dict:
    """Lo que hay que revisar en ventas (base, solo lectura)."""
    if _es_demo():
        return {"ya_facturados": [], "remitos_sin_facturar": [], "pedidos_sin_entregar": [], "remitos_de_arrastre": 0,
                "dias_ventana": 365, "avisos": ["En el modo demo no hay base de datos de Tango."]}
    if forzar:
        _cache.pop(("revisar_ventas",), None)
    if es_servidor():
        return _revisar_ventas_local()
    return _remoto("revisar_ventas", {"refrescar": "1"} if forzar else {})


# ------------------------------------------------------------------ cobranzas
# Lo que debe cada cliente, factura por factura, con los cheques en cartera. Ver cobranzas.py.
VIGENCIA_COBRANZAS = 300


def _cobranzas_local() -> dict:
    from . import cobranzas
    clave = ("cobranzas",)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA_COBRANZAS:
        return _cache[clave][1]
    res = cobranzas.armar(_correr(cobranzas.sql))
    _cache[clave] = (time.time(), res)
    return res


def cobranzas(forzar: bool = False) -> dict:
    """Deuda de cada cliente por factura, vencimientos, cheques en cartera y ultimo cobro (base, solo lectura)."""
    if _es_demo():
        return {"clientes": [], "totales": {"saldo": 0, "vencido": 0, "a_vencer": 0, "tramos": {}, "clientes_con_vencido": 0,
                                            "cheques": 0, "cheques_semana": 0},
                "cheques": [], "tramos": [], "avisos": ["En el modo demo no hay base de datos de Tango."]}
    if forzar:
        _cache.pop(("cobranzas",), None)
    if es_servidor():
        return _cobranzas_local()
    return _remoto("cobranzas", {"refrescar": "1"} if forzar else {})


# ------------------------------------------------------------------ cambios en la base (modo desarrollador)
# Triggers, procedimientos, funciones y vistas creados o modificados hace poco, y el estado de todos los triggers.
# Sirve para ver si alguien (un CRM, una actualizacion de Tango) toco la base: asi aparecio el trigger del CRM que
# no dejaba facturar remitos de pedidos con varios renglones (diciembre de 2026).
DIAS_CAMBIOS_BASE = 120


def _sql_cambios_base(q) -> dict:
    tipos = "('TR', 'P', 'FN', 'IF', 'TF', 'V')"
    return {
        "objetos": q("SELECT o.name AS nombre, o.type_desc AS tipo, OBJECT_NAME(o.parent_object_id) AS tabla, "
                     "CONVERT(varchar(19), o.create_date, 120) AS creado, CONVERT(varchar(19), o.modify_date, 120) AS modificado "
                     f"FROM sys.objects o WHERE o.type IN {tipos} AND o.is_ms_shipped = 0 "
                     f"AND o.modify_date >= DATEADD(day, -{DIAS_CAMBIOS_BASE}, GETDATE()) ORDER BY o.modify_date DESC"),
        "triggers": q("SELECT t.name AS nombre, OBJECT_NAME(t.parent_id) AS tabla, t.is_disabled AS desactivado, "
                      "CONVERT(varchar(19), o.create_date, 120) AS creado, CONVERT(varchar(19), o.modify_date, 120) AS modificado "
                      "FROM sys.triggers t JOIN sys.objects o ON o.object_id = t.object_id "
                      "WHERE t.parent_class = 1 AND t.is_ms_shipped = 0 ORDER BY OBJECT_NAME(t.parent_id), t.name"),
    }


def _cambios_base_local() -> dict:
    datos = _correr(_sql_cambios_base)
    lista = lambda k: [] if datos.get(k) is None else (datos[k] if isinstance(datos[k], list) else [datos[k]])
    triggers = [{**t, "desactivado": t.get("desactivado") in (True, 1, "1", "True")} for t in lista("triggers")]
    return {"objetos": lista("objetos"), "triggers": triggers, "dias": DIAS_CAMBIOS_BASE}


def cambios_base() -> dict:
    """Objetos de la base modificados hace poco y triggers (solo lectura)."""
    if _es_demo():
        return {"objetos": [], "triggers": [], "dias": DIAS_CAMBIOS_BASE}
    if es_servidor():
        return _cambios_base_local()
    return _remoto("cambios_base", {})


# ------------------------------------------------------------------ historial de costos de compra
# Cada compra que le cambio el costo a un articulo (STA_AUDITORIA_COSTO_COMPRA). Ver costo_compras.py.
VIGENCIA_COSTO_COMPRAS = 600


def _costo_compras_local() -> dict:
    from . import costo_compras
    clave = ("costo_compras",)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA_COSTO_COMPRAS:
        return _cache[clave][1]
    res = costo_compras.armar(_correr(costo_compras.sql))
    _cache[clave] = (time.time(), res)
    return res


def historial_costos_compra(forzar: bool = False) -> dict:
    """Los cambios de costo de compra de cada articulo (base, solo lectura)."""
    if _es_demo():
        from . import demo_base
        return demo_base.historial_costos_compra()
    if forzar:
        _cache.pop(("costo_compras",), None)
    if es_servidor():
        return _costo_compras_local()
    return _remoto("costo_compras", {"refrescar": "1"} if forzar else {})


# ------------------------------------------------------------------ descuentos en facturas
# Facturas (GVA12) y renglones (GVA53) de los ultimos dias con bonificacion mayor o igual a un
# porcentaje. El nombre de la columna de bonificacion se busca entre los conocidos.
def _sql_descuentos(q, dias: int, umbral: float) -> dict:
    out: dict = {}
    c12 = [x.get("c") for x in q("SELECT COLUMN_NAME AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'GVA12'")]
    c53 = [x.get("c") for x in q("SELECT COLUMN_NAME AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'GVA53'")]
    cb = next((c for c in ("PORC_BONIF", "PORC_BONI", "PORC_DESC", "PORC_DTO") if _contiene(c12, c)), None)
    rb = next((c for c in ("PORC_BONIF", "BONIFICACI", "PORC_BONI", "PORC_DESC", "PORC_DTO") if _contiene(c53, c)), None)
    out["col_cab"], out["col_ren"] = cb, rb
    parecidas: list = []
    for c in c12 + c53:
        if any(k in str(c).upper() for k in ("BONIF", "DESC", "DTO")) and c not in parecidas:
            parecidas.append(c)
    out["parecidas"] = parecidas
    desde = f"DATEADD(day, -{int(dias)}, GETDATE())"
    u = repr(float(umbral))
    if cb:
        try:
            out["cabeceras"] = q(f"SELECT TOP 300 f.T_COMP AS T_COMP, f.N_COMP AS N_COMP, f.FECHA_EMIS AS FECHA, f.COD_CLIENT AS COD_CLIENT, g.RAZON_SOCI AS CLIENTE, f.{cb} AS PORC, f.* FROM GVA12 f LEFT JOIN GVA14 g ON g.COD_CLIENT = f.COD_CLIENT WHERE f.T_COMP = 'FAC' AND f.FECHA_EMIS >= {desde} AND f.{cb} >= {u} ORDER BY f.FECHA_EMIS DESC")
        except ErrorSQL as e:
            out["cabeceras"] = []
            out["error_cab"] = str(e)
    if rb:
        try:
            out["renglones"] = q(f"SELECT TOP 500 r.T_COMP AS T_COMP, r.N_COMP AS N_COMP, f.FECHA_EMIS AS FECHA, f.COD_CLIENT AS COD_CLIENT, g.RAZON_SOCI AS CLIENTE, r.COD_ARTICU AS COD_ARTICU, a.DESCRIPCIO AS DESCRIPCION, r.{rb} AS PORC, f.MON_CTE AS MON_CTE, r.* FROM GVA53 r JOIN GVA12 f ON f.T_COMP = r.T_COMP AND f.N_COMP = r.N_COMP LEFT JOIN GVA14 g ON g.COD_CLIENT = f.COD_CLIENT LEFT JOIN STA11 a ON a.COD_ARTICU = r.COD_ARTICU WHERE r.T_COMP = 'FAC' AND f.FECHA_EMIS >= {desde} AND r.{rb} >= {u} ORDER BY f.FECHA_EMIS DESC")
        except ErrorSQL as e:
            out["renglones"] = []
            out["error_ren"] = str(e)
    return out


def armar_descuentos(datos: dict) -> dict:
    facturas: dict[tuple, dict] = {}

    def factura(f):
        t, n = str(f.get("T_COMP") or "").strip(), str(f.get("N_COMP") or "")
        return facturas.setdefault((t, n.strip()), {
            "t_comp": t, "n_comp": n.rstrip(), "numero": _numero_comprobante(n), "fecha": _fecha_corta(f.get("FECHA")),
            "codigo_cliente": str(f.get("COD_CLIENT") or "").strip(), "cliente": str(f.get("CLIENTE") or "").strip(),
            "moneda": "$" if _en_pesos(f.get("MON_CTE") if f.get("MON_CTE") is not None else True) else "US$",
            "bonificacion_general": None, "importe": None, "renglones": []})
    for f in _como_lista(datos.get("cabeceras")):
        x = factura(f)
        x["bonificacion_general"] = round(_num(f.get("PORC")) or 0, 2)
        x["importe"] = _num(_campo(f, "IMPORTE", "IMPORTE_TO", "IMPORTE_TOTAL"))
    for f in _como_lista(datos.get("renglones")):
        factura(f)["renglones"].append({
            "codigo": str(f.get("COD_ARTICU") or "").strip(), "descripcion": str(f.get("DESCRIPCION") or "").strip(),
            "bonificacion": round(_num(f.get("PORC")) or 0, 2),
            "cantidad": _num(_campo(f, "CANTIDAD", "CANT_FACT", defecto=0)) or 0,
            "precio": _num(_campo(f, "PRECIO_NET", "PRECIO", "PRECIO_PAN"))})
    lista = sorted(facturas.values(), key=lambda x: x["fecha"] or "", reverse=True)
    for x in lista:
        x["mayor"] = max([x["bonificacion_general"] or 0] + [r["bonificacion"] for r in x["renglones"]])
    return {"facturas": lista, "columna_factura": datos.get("col_cab"), "columna_renglon": datos.get("col_ren"),
            "parecidas": datos.get("parecidas") or [],
            "aviso": datos.get("error_cab") or datos.get("error_ren") or
            (None if datos.get("col_cab") or datos.get("col_ren") else "No encontré la columna de bonificación en las facturas.")}


def _descuentos_local(dias: int, umbral: float) -> dict:
    clave = ("descuentos", dias, umbral)
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA:
        return _cache[clave][1]
    res = armar_descuentos(_correr(_sql_descuentos, dias, umbral))
    _cache[clave] = (time.time(), res)
    return res


def _validar_descuentos(dias, umbral) -> tuple[int, float]:
    dias, umbral = int(dias), float(umbral)
    if not 1 <= dias <= 400:
        raise ValueError("Los días tienen que estar entre 1 y 400.")
    if not 0 < umbral <= 100:
        raise ValueError("El porcentaje tiene que estar entre 0 y 100.")
    return dias, umbral


def descuentos_facturas(dias: int = 90, umbral: float = 10) -> dict:
    """Facturas de los ultimos dias con una bonificacion (general o de renglon) de al menos 'umbral' % (base, solo lectura)."""
    dias, umbral = _validar_descuentos(dias, umbral)
    if _es_demo():
        from . import demo_base
        return demo_base.descuentos_facturas(dias, umbral)
    if es_servidor():
        return _descuentos_local(dias, umbral)
    return _remoto("descuentos", {"dias": dias, "umbral": umbral})


# ------------------------------------------------------------------ ultimo movimiento de varios articulos
# Para Duplicados: cual de los codigos se sigue usando. Fecha del ultimo movimiento de stock (STA14/STA20)
# y cuantos tiene, por codigo. Los codigos se validan antes de ir al SQL.
def _sql_ultimos_movimientos(q, en: str) -> dict:
    try:
        return {"filas": q(f"SELECT RTRIM(r.COD_ARTICU) AS COD, MAX(c.FECHA_MOV) AS FECHA, COUNT(*) AS CANT FROM STA20 r JOIN STA14 c ON c.ID_STA14 = r.ID_STA14 WHERE r.COD_ARTICU IN ({en}) GROUP BY RTRIM(r.COD_ARTICU)")}
    except ErrorSQL:
        return {"filas": q(f"SELECT RTRIM(r.COD_ARTICU) AS COD, MAX(c.FECHA_MOV) AS FECHA, COUNT(*) AS CANT FROM STA20 r JOIN STA14 c ON c.TCOMP_IN_S = r.TCOMP_IN_S AND c.NCOMP_IN_S = r.NCOMP_IN_S WHERE r.COD_ARTICU IN ({en}) GROUP BY RTRIM(r.COD_ARTICU)")}
MAX_CODIGOS_ULTIMOS = 2000


def _validar_codigos(codigos) -> list[str]:
    salida = sorted({_validar_articulo(c) for c in codigos if str(c or "").strip()})
    if len(salida) > MAX_CODIGOS_ULTIMOS:
        raise ValueError(f"Son demasiados artículos (más de {MAX_CODIGOS_ULTIMOS}).")
    return salida


def _ultimos_movimientos_local(codigos: list[str]) -> dict:
    codigos = _validar_codigos(codigos)
    if not codigos:
        return {}
    clave = ("ultimos_movimientos", tuple(codigos))
    if clave in _cache and time.time() - _cache[clave][0] < VIGENCIA_VALORIZACION:
        return _cache[clave][1]
    en = ", ".join("'" + c.replace("'", "''") + "'" for c in codigos)
    res = {}
    for f in _filas(_correr(_sql_ultimos_movimientos, en)):
        cod = str(f.get("COD") or "").strip()
        if cod:
            res[cod] = {"fecha": _fecha_corta(f.get("FECHA")), "cantidad": int(_num(f.get("CANT")) or 0)}
    _cache[clave] = (time.time(), res)
    return res


def ultimos_movimientos(codigos) -> dict:
    """{codigo: {"fecha": AAAA-MM-DD, "cantidad": n}} de los que tienen movimientos de stock (base, solo lectura)."""
    codigos = _validar_codigos(codigos)
    if not codigos:
        return {}
    if _es_demo():
        from . import demo_base
        return demo_base.ultimos_movimientos(codigos)
    if es_servidor():
        return _ultimos_movimientos_local(codigos)
    return _remoto("ultimos_movimientos", {"arts": "|".join(codigos)}, 100)


def _es_demo() -> bool:
    return os.environ.get("HERRAMIENTA_TANGO_DEMO") == "1"


# ------------------------------------------------------------------ desde otras PCs
# La base esta solo en el servidor de Tango. Una Herramienta que corre en otra PC
# no la puede leer: le pide el dato a la Herramienta del servidor (/api/base/...),
# que hace la consulta local y devuelve el resultado.

def _servidor_tango() -> tuple[str, int] | None:
    from . import config
    try:
        cfg = config.cargar()
    except Exception:
        return None
    host = urllib.parse.urlparse(cfg.servidor).hostname if cfg.servidor else None
    return (host, cfg.puerto) if host else None


def es_servidor() -> bool:
    """True si esta PC es la del servidor de Tango (donde esta la base)."""
    if os.environ.get("HERRAMIENTA_TANGO_DEMO") == "1":
        return True
    if os.environ.get("HERRAMIENTA_TANGO_BASE_LOCAL") == "1":
        return True
    destino = _servidor_tango()
    if not destino:
        return True                     # sin configurar: se intenta local
    host = destino[0].lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        return True
    nombre = socket.gethostname().lower()
    return host == nombre or host.split(".")[0] == nombre.split(".")[0]


def _remoto(ruta: str, parametros: dict, tiempo: int = 70):
    destino = _servidor_tango()
    if not destino:
        raise BaseNoDisponible("No sé cuál es el servidor de Tango para pedirle estos datos.")
    url = f"http://{destino[0]}:{destino[1]}/api/base/{ruta}?{urllib.parse.urlencode(parametros)}"
    try:
        with urllib.request.urlopen(url, timeout=tiempo) as r:
            datos = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            datos = json.loads(e.read().decode("utf-8"))
        except Exception:
            raise BaseNoDisponible(f"La Herramienta del servidor ({destino[0]}) respondió con error {e.code}. "
                                   "Puede que tenga una versión vieja: actualizala.") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise BaseNoDisponible(f"No se pudo pedir el dato a la Herramienta del servidor ({destino[0]}:{destino[1]}). "
                               f"¿Está prendida? {e}") from None
    if not datos.get("ok"):
        error = datos.get("error") or "La Herramienta del servidor no pudo leer la base."
        if error.strip().rstrip(".") == "Consulta desconocida":
            error = ("La Herramienta del servidor tiene una versión anterior y todavía no conoce esta consulta. "
                     "Se actualiza sola en hasta 15 minutos; probá de nuevo en un rato.")
        raise BaseNoDisponible(error)
    return datos.get("datos")


def usos_lista(id_lista: int, numero_lista: int) -> dict:
    """Cotizaciones (GVA08) y facturas (GVA12, por año) que usan la lista."""
    if es_servidor():
        return _usos_local(id_lista, numero_lista)
    return _remoto("usos", {"id": int(id_lista), "nro": int(numero_lista)})


def comprobantes_lista(numero_lista: int, anio: int) -> list[dict]:
    """Comprobantes de venta (GVA12) de un año hechos con la lista."""
    if es_servidor():
        return _comprobantes_local(numero_lista, anio)
    return _remoto("comprobantes", {"nro": int(numero_lista), "anio": int(anio)})


def renglones_comprobante(t_comp: str, n_comp: str) -> list[dict]:
    """Renglones (GVA53) de un comprobante."""
    if es_servidor():
        return _renglones_local(t_comp, n_comp)
    _renglones_validar(t_comp, n_comp)
    return _remoto("renglones", {"t": t_comp, "n": n_comp})


def movimientos_articulo(codigo: str) -> list[dict]:
    """Ultimos movimientos de stock (STA14/STA20) de un articulo."""
    codigo = _validar_articulo(codigo)
    if _es_demo():
        from . import demo_base
        return demo_base.movimientos(codigo)
    if es_servidor():
        return _movimientos_local(codigo)
    return _remoto("movimientos", {"art": codigo})


def responder_remoto(ruta: str, qs: dict):
    """Lo que atiende el servidor para las otras PCs: siempre consulta local."""
    p = lambda k: (qs.get(k) or [""])[0]
    if ruta == "usos":
        return _usos_local(int(p("id")), int(p("nro")))
    if ruta == "comprobantes":
        return _comprobantes_local(int(p("nro")), int(p("anio")))
    if ruta == "renglones":
        return _renglones_local(p("t"), p("n"))
    if ruta == "movimientos":
        return _movimientos_local(p("art"))
    if ruta == "importaciones":
        if p("refrescar") == "1":
            _cache.pop(("importaciones",), None)
        return _importaciones_local()
    if ruta == "dhl":
        from . import dhl
        return dhl.seguimiento(importaciones_datos()["carpetas"], p("refrescar") == "1")
    if ruta == "valorizacion":
        if p("refrescar") == "1":
            _cache.pop(("valorizacion",), None)
        return _valorizacion_local()
    if ruta == "ventas_articulo":
        return _ventas_articulo_local(p("art"))
    if ruta == "cuenta_cliente":
        return _cuenta_cliente_local(p("cli"))
    if ruta == "aduana":
        return _aduana_local(int(p("carpeta")))
    if ruta == "radiografia":
        return _radiografia_local([int(x) for x in p("carpetas").split(",") if x.strip()])
    if ruta == "radiografia_tango":
        if p("grupo") not in GRUPOS_RADIOGRAFIA_TANGO:
            raise ValueError("Grupo desconocido.")
        return _radiografia_tango_local(p("grupo"))
    if ruta == "id_factura":
        return _id_factura_local(p("t"), p("n"))
    if ruta == "diag_factura_remito":
        return _diag_factura_remito_local(int(p("remito")))
    if ruta == "diag_pedido_remito":
        return _diag_pedido_remito_local(int(p("pedido")), int(p("remito")))
    if ruta == "remitos_con_pedido":
        return _remitos_con_pedido_local()
    if ruta == "renglones_remito":
        return _renglones_remito_local(int(p("id")))
    if ruta == "remitos_pedido":
        return _remitos_pedido_local(int(p("id")))
    if ruta == "cotizacion_pedido":
        return _cotizacion_pedido_local()
    if ruta == "traza_articulo":
        return _traza_articulo_local(p("art"), p("desde"), p("hasta"))
    if ruta == "traza_partida":
        return _traza_partida_local(p("p"))
    if ruta == "ordenes_compra":
        if p("refrescar") == "1":
            _cache.pop(("ordenes_compra",), None)
        return _ordenes_compra_local()
    if ruta == "costo_compras":
        if p("refrescar") == "1":
            _cache.pop(("costo_compras",), None)
        return _costo_compras_local()
    if ruta == "sin_remito":
        if p("refrescar") == "1":
            _cache.pop(("sin_remito",), None)
        return _sin_remito_local()
    if ruta == "revisar_ventas":
        if p("refrescar") == "1":
            _cache.pop(("revisar_ventas",), None)
        return _revisar_ventas_local()
    if ruta == "cambios_base":
        return _cambios_base_local()
    if ruta == "cobranzas":
        if p("refrescar") == "1":
            _cache.pop(("cobranzas",), None)
        return _cobranzas_local()
    if ruta == "ultimos_movimientos":
        return _ultimos_movimientos_local(p("arts").split("|"))
    if ruta == "descuentos":
        return _descuentos_local(*_validar_descuentos(p("dias") or 90, p("umbral") or 10))
    raise ValueError("Consulta desconocida.")
