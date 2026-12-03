"""
Faltantes de repuestos: lo que un cliente pidio (o lo que tiene que haber por stock minimo) y no hay,
atado a la cotizacion o la orden de compra del cliente y a la compra al proveedor (PO / carpeta de
importacion). Reemplaza la hoja "Faltantes Repuestos" del Inventario Metco.

Cada renglon se carga a mano (o se importa de esa hoja) y queda en faltantes.json, en la Herramienta del
servidor de Tango (como los recuentos): todas las PCs ven lo mismo. Tango no se toca.

Al mostrarlos, cada renglon se cruza con Tango:
  - stock de hoy en Central;
  - referencia: una cotizacion de Sianco (numero corto, BA3199) o la OC del cliente en un pedido
    (4500035502), con su estado y lo que falta entregar de ese articulo;
  - compra: la carpeta de importacion de la PO (980) y lo que viene en camino en carpetas abiertas.
Y sale el estado: Hay stock, Pedido al proveedor (hay PO o algo en camino) o Falta pedir.

Ademas se sugieren los renglones de pedidos pendientes cuyo stock no alcanza y que todavia no estan
en la lista.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from . import config
from .precios import PedidoInvalido

log = logging.getLogger("herramienta_tango")

DEPOSITO_PRINCIPAL = "CENTRAL"
MOTIVOS = ("cliente", "stock_minimo")
ESTADOS = {"falta_pedir": "Falta pedir", "en_camino": "Pedido al proveedor", "hay_stock": "Hay stock", "cerrado": "Cerrado"}
HOJA = "Faltantes Repuestos"
MAX_TEXTO = 120
EPS = 1e-6


def ruta_registro() -> Path:
    return config.CARPETA / "faltantes.json"


def _txt(v, maximo: int = MAX_TEXTO) -> str:
    if isinstance(v, float) and v == int(v):
        v = int(v)
    return " ".join(str(v if v is not None else "").split())[:maximo]


def norm_codigo(c) -> str:
    return re.sub(r"\s+", "", _txt(c)).upper().lstrip("0")


def norm_ref(r) -> str:
    """Referencia sin espacios, guiones ni ceros adelante: 'BA 3199' = 'BA3199', '0014195' = '14195'."""
    return re.sub(r"[^0-9A-Z]", "", _txt(r).upper()).lstrip("0")


def _cantidad(v) -> float | None:
    if v is None or isinstance(v, bool) or v == "":
        return None
    if isinstance(v, (int, float)):
        n = float(v)
    else:
        t = str(v).strip().replace(" ", "")
        t = t.replace(".", "").replace(",", ".") if "," in t else t
        try:
            n = float(t)
        except ValueError:
            raise PedidoInvalido("La cantidad tiene que ser un número.") from None
    if n < 0 or n > 1e9:
        raise PedidoInvalido("La cantidad tiene que ser positiva.")
    return round(n, 4)


# ---------------------------------------------------------------- hoja "Faltantes Repuestos"
_SOLICITUD = re.compile(r"^(?P<cliente>.*?)\s*\(\s*(?P<cant>[\d.,]+)\s*(?P<unidad>[A-Za-zÁÉÍÓÚáéíóú.]*)\s*\)\s*$")
_MINIMO = re.compile(r"stock\s*m[ií]nimo\s*:?\s*(?P<cant>[\d.,]+)", re.I)


def leer_solicitud(texto) -> dict:
    """'Sulzer (9,08 kg.)' -> cliente Sulzer, 9.08 kg · 'Stock Minimo: 2' -> stock minimo 2 · 'Scipioni' -> cliente."""
    t = _txt(texto)
    m = _MINIMO.search(t)
    if m:
        return {"motivo": "stock_minimo", "cliente": "", "cantidad": _cantidad(m["cant"]), "unidad": ""}
    m = _SOLICITUD.match(t)
    if m:
        unidad = m["unidad"].strip(".").lower()
        return {"motivo": "cliente", "cliente": m["cliente"].strip(), "cantidad": _cantidad(m["cant"]),
                "unidad": "" if unidad in ("", "un", "u", "uni", "unid") else unidad}
    return {"motivo": "cliente", "cliente": t, "cantidad": None, "unidad": ""}


def desde_excel(hojas: dict) -> list[dict]:
    """Renglones de la hoja Faltantes Repuestos. Los renglones vacios separan pedidos; se respeta el orden."""
    nombre = next((h for h in hojas if h.strip().lower() == HOJA.lower()), None) \
        or next((h for h in hojas if "faltante" in h.lower()), None)
    if nombre is None:
        raise PedidoInvalido(f"El Excel no tiene la hoja «{HOJA}».")
    filas = hojas[nombre]
    if not filas:
        return []
    enc = [_txt(c).lower() for c in filas[0]]

    def col(*claves, defecto=None):
        for i, c in enumerate(enc):
            if any(k in c for k in claves):
                return i
        return defecto
    i_cod, i_desc = col("sap", "código", "codigo", defecto=0), col("descrip", defecto=1)
    i_sol, i_ref, i_po = col("solicitud", defecto=3), col("o.c", "cotiz", defecto=4), col("po", defecto=5)
    dato = lambda f, i: f[i] if i is not None and i < len(f) else None
    salida, anterior = [], None
    for f in filas[1:]:
        codigo = _txt(dato(f, i_cod), 40)
        if not codigo:
            anterior = None                  # un renglon vacio separa un pedido del siguiente
            continue
        s = leer_solicitud(dato(f, i_sol))
        x = {"codigo": codigo, "descripcion": _txt(dato(f, i_desc)), **s,
             "referencia": _txt(dato(f, i_ref), 40), "po": _txt(dato(f, i_po), 40), "nota": ""}
        # Sin solicitud ni referencia: es del mismo pedido que el renglon de arriba (mismo bloque)
        if not x["cliente"] and x["motivo"] == "cliente" and not x["referencia"] and anterior and anterior["motivo"] == "cliente":
            x["cliente"], x["referencia"] = anterior["cliente"], anterior["referencia"]
        salida.append(x)
        anterior = x
    return salida


# ---------------------------------------------------------------- registro
def limpiar(d: dict) -> dict:
    if not isinstance(d, dict):
        raise PedidoInvalido("Datos inválidos.")
    codigo = _txt(d.get("codigo"), 40)
    if not codigo:
        raise PedidoInvalido("Falta el código del artículo.")
    motivo = d.get("motivo") or "cliente"
    if motivo not in MOTIVOS:
        raise PedidoInvalido("Motivo inválido.")
    x = {"codigo": codigo, "descripcion": _txt(d.get("descripcion")), "motivo": motivo,
         "cliente": "" if motivo == "stock_minimo" else _txt(d.get("cliente"), 80),
         "cantidad": _cantidad(d.get("cantidad")), "unidad": _txt(d.get("unidad"), 10),
         "referencia": _txt(d.get("referencia"), 40), "po": _txt(d.get("po"), 40), "nota": _txt(d.get("nota"), 300)}
    if motivo == "stock_minimo" and x["cantidad"] is None:
        raise PedidoInvalido("Escribí el stock mínimo.")
    return x


def _clave(x: dict) -> tuple:
    return norm_codigo(x["codigo"]), norm_ref(x.get("referencia")), (x.get("cliente") or "").strip().upper(), x.get("motivo")


class Faltantes:
    def __init__(self, ruta: Path | None = None):
        self.ruta = ruta or ruta_registro()
        self._lock = threading.Lock()

    def _leer(self) -> dict:
        try:
            return json.loads(self.ruta.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"ultimo_id": 0, "renglones": []}

    def _guardar(self, datos: dict) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.ruta.with_suffix(".tmp")
        tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.ruta)

    def todos(self) -> list[dict]:
        with self._lock:
            return self._leer()["renglones"]

    def guardar(self, d: dict, quien: str) -> dict:
        """Agrega un renglon, o lo cambia si viene con id."""
        x = limpiar(d)
        ahora = datetime.now().isoformat(timespec="seconds")
        with self._lock:
            datos = self._leer()
            id_ = d.get("id")
            if id_ not in (None, ""):
                r = next((r for r in datos["renglones"] if r["id"] == int(id_)), None)
                if r is None:
                    raise PedidoInvalido("Ese faltante ya no existe.")
                antes = {k: r.get(k) for k in x}
                r.update(x, modificado=ahora, modificado_por=quien)
                self._guardar(datos)
                return {**r, "antes": antes}
            datos["ultimo_id"] += 1
            r = {"id": datos["ultimo_id"], **x, "cerrado": False, "creado": ahora, "quien": quien}
            datos["renglones"].append(r)
            self._guardar(datos)
            return r

    def cerrar(self, id_: int, cerrado: bool, quien: str, motivo: str = "") -> dict:
        with self._lock:
            datos = self._leer()
            r = next((r for r in datos["renglones"] if r["id"] == id_), None)
            if r is None:
                raise PedidoInvalido("Ese faltante ya no existe.")
            r["cerrado"] = bool(cerrado)
            if cerrado:
                r.update(cerrado_el=datetime.now().isoformat(timespec="seconds"), cerrado_por=quien, motivo_cierre=_txt(motivo, 120))
            else:
                for k in ("cerrado_el", "cerrado_por", "motivo_cierre"):
                    r.pop(k, None)
            self._guardar(datos)
            return r

    def borrar(self, id_: int) -> dict:
        with self._lock:
            datos = self._leer()
            r = next((r for r in datos["renglones"] if r["id"] == id_), None)
            if r is None:
                raise PedidoInvalido("Ese faltante ya no existe.")
            datos["renglones"].remove(r)
            self._guardar(datos)
            return r

    def importar(self, renglones: list[dict], quien: str) -> dict:
        """Agrega los renglones del Excel que no estan (mismo articulo, referencia y cliente, abiertos)."""
        ahora = datetime.now().isoformat(timespec="seconds")
        nuevos, repetidos, errores = 0, 0, []
        with self._lock:
            datos = self._leer()
            existentes = {_clave(r) for r in datos["renglones"] if not r.get("cerrado")}
            for i, d in enumerate(renglones):
                try:
                    x = limpiar(d)
                except PedidoInvalido as e:
                    errores.append(f"{_txt(d.get('codigo'), 40) or f'Renglón {i + 2}'}: {e}")
                    continue
                if _clave(x) in existentes:
                    repetidos += 1
                    continue
                existentes.add(_clave(x))
                datos["ultimo_id"] += 1
                datos["renglones"].append({"id": datos["ultimo_id"], **x, "cerrado": False, "creado": ahora, "quien": quien,
                                           "importado": True})
                nuevos += 1
            self._guardar(datos)
        return {"nuevos": nuevos, "repetidos": repetidos, "errores": errores[:20]}


_registro: Faltantes | None = None
_registro_lock = threading.Lock()


def registro() -> Faltantes:
    global _registro
    with _registro_lock:
        if _registro is None:
            _registro = Faltantes()
        return _registro


# ---------------------------------------------------------------- cruce con Tango
def _stock_central(servicio, avisos: list) -> tuple[dict | None, dict]:
    """({codigo normalizado: stock en Central} o None si no se pudo leer,
    {codigo normalizado: (codigo de Tango, descripcion, unidad)})."""
    stock: dict[str, float] = defaultdict(float)
    info: dict[str, tuple] = {}
    try:
        articulos, _ = servicio.articulos()
    except Exception as e:                       # noqa: BLE001
        avisos.append(f"No se pudieron leer los artículos de Tango: {e}")
        articulos = []
    con_partidas = {a.codigo for a in articulos if a.usa_partidas}
    for a in articulos:
        info.setdefault(norm_codigo(a.codigo), (a.codigo, a.descripcion, a.unidad))
    try:
        partidas, _ = servicio.saldos_por_partida()
        por_articulo, _ = servicio.saldos_por_articulo()
    except Exception as e:                       # noqa: BLE001
        avisos.append(f"No se pudo leer el stock de Tango: {e}")
        return None, info
    # por partida para los que llevan partidas, por articulo para el resto (como el inventario)
    for s in partidas:
        if s.deposito.strip().upper() == DEPOSITO_PRINCIPAL:
            stock[norm_codigo(s.codigo_articulo)] += s.saldo
        info.setdefault(norm_codigo(s.codigo_articulo), (s.codigo_articulo, s.descripcion, s.unidad))
    for s in por_articulo:
        if s.codigo_articulo not in con_partidas and s.deposito.strip().upper() == DEPOSITO_PRINCIPAL:
            stock[norm_codigo(s.codigo_articulo)] += s.saldo
        info.setdefault(norm_codigo(s.codigo_articulo), (s.codigo_articulo, s.descripcion, s.unidad))
    return dict(stock), info


def _importaciones(avisos: list) -> dict:
    try:
        from . import base_tango
        return base_tango.importaciones_datos()
    except Exception as e:                       # noqa: BLE001 - sin la base se ve igual, sin carpetas
        avisos.append(f"No se pudieron leer las carpetas de importación: {e}")
        return {}


def vista(servicio, renglones: list[dict]) -> dict:
    """Los faltantes con el cruce con Tango, y las sugerencias desde los pedidos pendientes."""
    from .pedidos import ESTADOS as ESTADOS_PEDIDO
    avisos: list[str] = []
    stock, info = _stock_central(servicio, avisos)

    try:
        cotizaciones, _ = servicio.cotizaciones()
    except Exception as e:                       # noqa: BLE001
        avisos.append(f"No se pudieron leer las cotizaciones: {e}")
        cotizaciones = []
    por_cot = {norm_ref(c.numero_corto): c for c in cotizaciones if c.numero_corto}

    try:
        pedidos, _ = servicio.pedidos()
        from . import vinculos
        pedidos = vinculos.con_remitos_vinculados(pedidos)
    except Exception as e:                       # noqa: BLE001
        avisos.append(f"No se pudieron leer los pedidos: {e}")
        pedidos = []
    por_oc: dict[str, list] = defaultdict(list)
    for p in pedidos:
        if norm_ref(p.orden_compra_cliente):
            por_oc[norm_ref(p.orden_compra_cliente)].append(p)
    try:
        avance = {a["id"]: a for a in servicio.avance_pedidos()[0]}
    except Exception as e:                       # noqa: BLE001
        avisos.append(f"No se pudo leer lo que falta entregar de los pedidos: {e}")
        avance = {}

    imp = _importaciones(avisos)
    carpetas = {norm_ref(c.get("corto")): c for c in imp.get("carpetas") or [] if c.get("corto")}
    en_camino = {norm_codigo(k): v for k, v in (imp.get("articulos") or {}).items()}

    def corto_pedido(numero: str) -> str:
        return (numero or "").strip()[-8:].lstrip("0") or "0"

    def falta_en_pedido(id_pedido, codigo_n):
        a = avance.get(id_pedido)
        if not a:
            return None
        return round(sum(r["falta"] for r in a.get("renglones") or [] if norm_codigo(r["codigo"]) == codigo_n), 4)

    filas = []
    pedidos_en_lista: set[tuple] = set()
    for r in renglones:
        cn = norm_codigo(r["codigo"])
        cod_tango, desc_tango, unidad = info.get(cn, ("", "", ""))
        st = round(stock.get(cn, 0.0), 4) if stock is not None else None
        x = {**r, "codigo_tango": cod_tango, "descripcion_tango": desc_tango, "unidad_tango": unidad, "stock": st,
             "referencia_tango": None, "compra": None, "en_camino": 0.0, "carpetas_en_camino": []}
        ref = norm_ref(r.get("referencia"))
        if ref and ref in por_cot:
            c = por_cot[ref]
            x["referencia_tango"] = {"tipo": "cotizacion", "id": c.id, "numero": c.numero_corto, "estado": c.estado_texto,
                                     "cliente": c.cliente, "codigo_cliente": c.codigo_cliente, "fecha": c.fecha, "vigencia": c.vigencia}
        elif ref and ref in por_oc:
            ps = sorted(por_oc[ref], key=lambda p: (p.estado not in (1, 2), p.fecha or ""))
            p = ps[0]
            x["referencia_tango"] = {"tipo": "pedido", "id": p.id, "numero": corto_pedido(p.numero), "estado": ESTADOS_PEDIDO.get(p.estado, str(p.estado)),
                                     "pendiente": p.estado in (1, 2), "cliente": p.cliente, "codigo_cliente": p.codigo_cliente,
                                     "fecha": p.fecha, "falta": falta_en_pedido(p.id, cn), "otros": len(ps) - 1}
            pedidos_en_lista.add((p.id, cn))
        po = norm_ref(r.get("po"))
        e = en_camino.get(cn) or {}
        x["en_camino"] = e.get("en_camino", 0.0)
        x["carpetas_en_camino"] = e.get("carpetas_en_camino", [])
        if po and po in carpetas:
            c = carpetas[po]
            renglon = next((y for y in c.get("renglones") or [] if norm_codigo(y["codigo"]) == cn), None)
            x["compra"] = {"id": c["id"], "carpeta": c.get("corto"), "estado": c.get("estado_texto") or c.get("estado"),
                           "cerrada": c.get("cerrada"), "proveedor": c.get("proveedor"), "fecha": c.get("fecha"),
                           "tiene_articulo": renglon is not None, "falta": renglon["falta_stock"] if renglon else None,
                           "pedido": round(renglon["pedido"] * renglon["equivalencia"], 4) if renglon else None}
        x["estado"] = estado(x)
        x["estado_texto"] = ESTADOS[x["estado"]]
        filas.append(x)

    # Sugerencias: renglones de pedidos pendientes que el stock de Central no alcanza a cubrir
    abiertos = {(norm_codigo(r["codigo"]), norm_ref(r.get("referencia"))) for r in renglones if not r.get("cerrado")}
    por_id = {p.id: p for p in pedidos}
    falta_total: dict[str, float] = defaultdict(float)
    for a in avance.values():
        for y in a.get("renglones") or []:
            if y["falta"] > EPS:
                falta_total[norm_codigo(y["codigo"])] += y["falta"]
    sugeridos = []
    stock = stock or {}
    for id_pedido, a in avance.items():
        p = por_id.get(id_pedido)
        if p is None:
            continue
        for y in a.get("renglones") or []:
            cn = norm_codigo(y["codigo"])
            if y["falta"] <= EPS or not cn or stock.get(cn, 0.0) + EPS >= falta_total[cn]:
                continue
            if (id_pedido, cn) in pedidos_en_lista or (cn, norm_ref(p.orden_compra_cliente)) in abiertos \
                    or (cn, norm_ref(corto_pedido(p.numero))) in abiertos:
                continue
            e = en_camino.get(cn) or {}
            sugeridos.append({"codigo": y["codigo"], "descripcion": y["descripcion"], "cantidad": y["falta"],
                              "cliente": p.cliente, "codigo_cliente": p.codigo_cliente,
                              "referencia": p.orden_compra_cliente or f"Pedido {corto_pedido(p.numero)}",
                              "pedido": {"id": p.id, "numero": corto_pedido(p.numero), "fecha": p.fecha},
                              "stock": round(stock.get(cn, 0.0), 4), "falta_total": round(falta_total[cn], 4),
                              "en_camino": e.get("en_camino", 0.0), "unidad_tango": info.get(cn, ("", "", ""))[2]})
    sugeridos.sort(key=lambda s: (s["pedido"]["fecha"] or "", s["pedido"]["numero"]), reverse=True)
    resumen = defaultdict(int)
    for x in filas:
        resumen[x["estado"]] += 1
    return {"renglones": filas, "sugeridos": sugeridos, "resumen": dict(resumen), "avisos": avisos,
            "estados": ESTADOS}


def estado(x: dict) -> str:
    if x.get("cerrado"):
        return "cerrado"
    st, cant = x.get("stock"), x.get("cantidad")
    if st is not None and ((cant and st + EPS >= cant) or (not cant and st > EPS)):
        return "hay_stock"
    if x.get("po") or (x.get("en_camino") or 0) > EPS:
        return "en_camino"
    return "falta_pedir"
