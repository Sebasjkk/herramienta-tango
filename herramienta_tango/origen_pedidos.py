"""
Cotizacion de origen de cada pedido, y que paso con cada cotizacion: a que pedido (o pedidos) fue,
que renglones quedaron afuera y cuanto se entrego. Sirve para las entregas parciales por OC: el
cliente acepta parte de una cotizacion (lo que hay en stock), Fran hace el pedido solo con eso y
lo demas queda en la cotizacion.

Solo lectura. El vinculo se busca en este orden:
  1. base: la columna de la base de Tango que une el pedido con la cotizacion (base_tango.cotizacion_pedido);
  2. leyenda: el pedido nombra la cotizacion (BA3212) en una leyenda;
  3. parecido: mismo cliente, cotizacion anterior al pedido y articulos en comun. Se avisa que es deducido.
"""

from __future__ import annotations

import re
import threading
import time
from datetime import date, timedelta

from . import base_tango
from .precios import PedidoInvalido
from .tango import TangoError

DIAS_MAX = 365          # entre la cotizacion y el pedido, como mucho
MAX_CANDIDATOS = 10     # pedidos que se miran por parecido (cada uno es una consulta a Tango)
VIGENCIA = 300
ANULADOS = (5, 6)
EPS = 1e-6

_cache: dict = {}
_lock = threading.Lock()


def _cod(x) -> str:
    return str(x or "").strip().upper()


def _ref(x) -> str:
    """OC o numero comparable: sin espacios, guiones ni ceros adelante."""
    return re.sub(r"[^0-9A-Z]", "", str(x or "").upper()).lstrip("0")


def _dia(x):
    try:
        return date.fromisoformat(str(x)[:10])
    except (TypeError, ValueError):
        return None


def _corto_pedido(numero: str) -> str:
    return (numero or "").strip()[-8:].lstrip("0") or "0"


def _detalle(servicio, id_pedido: int) -> dict | None:
    with _lock:
        x = _cache.get(("detalle", id_pedido))
    if x and time.time() - x[0] < VIGENCIA:
        return x[1]
    try:
        d = servicio.gestion_pedidos.detalle(id_pedido)
    except (TangoError, PedidoInvalido):
        d = None
    with _lock:
        _cache[("detalle", id_pedido)] = (time.time(), d)
    return d


def _pares_base() -> tuple[list[dict], bool, str]:
    """(pares pedido-cotizacion, si la base dijo como se unen, aviso)."""
    try:
        r = base_tango.cotizacion_pedido()
    except base_tango.BaseNoDisponible as e:
        return [], False, str(e)
    if not r.get("origen"):
        return [], False, "En la base de Tango no se encontró dónde queda la cotización de cada pedido."
    return r.get("pares") or [], True, ""


def _menciones(textos) -> set[str]:
    """Numeros de cotizacion nombrados en un texto: BA3212, BA 3212, BA-3212."""
    out = set()
    for t in textos:
        for m in re.finditer(r"\bBA\s*-?\s*(\d{3,8})\b", str(t or ""), re.I):
            out.add("BA" + str(int(m.group(1))))
    return out


def _renglones_cot(servicio, forzar: bool) -> dict[str, list]:
    todos, _ = servicio.renglones_cotizaciones(forzar)
    por: dict[str, list] = {}
    for r in todos:
        por.setdefault(r.numero.strip(), []).append(r)
    return por


def _cot_dict(c, segun: str) -> dict:
    return {"id": c.id, "numero": c.numero, "numero_corto": c.numero_corto, "estado": c.estado_texto,
            "fecha": c.fecha, "vigencia": c.vigencia, "segun": segun}


SIN_ENTREGA = (4, 5, 6)     # cerrado, anulado, desaprobado: si no se entrego nada, el pedido quedo sin efecto
TEXTO_ESTADO = {4: "cerrado", 5: "anulado", 6: "desaprobado"}


def _ped_dict(p, segun: str | None = None, sin_efecto: bool = False) -> dict:
    x = {"id": p.id, "numero": _corto_pedido(p.numero), "estado": p.estado, "fecha": p.fecha,
         "orden_compra": p.orden_compra_cliente, "ultimo_remito": p.numero_remito,
         "sin_efecto": sin_efecto, "motivo": TEXTO_ESTADO.get(p.estado, "") if sin_efecto else ""}
    if segun:
        x["segun"] = segun
    return x


def _parecidas(p, cods_ped: set, cots, renglones) -> list:
    """Cotizaciones del mismo cliente, anteriores al pedido (hasta DIAS_MAX), con mas articulos en comun.
    Entre empates: primero las Procesadas y despues la mas nueva."""
    dp = _dia(p.fecha)
    mejor, puntaje = [], 0
    for c in cots:
        dc = _dia(c.fecha)
        if _cod(c.codigo_cliente) != _cod(p.codigo_cliente) or c.estado in ANULADOS or not dp or not dc:
            continue
        if not (dp - timedelta(days=DIAS_MAX) <= dc <= dp):
            continue
        n = len(cods_ped & {_cod(r.codigo_articulo) for r in renglones.get(c.numero.strip(), [])})
        if n > puntaje:
            mejor, puntaje = [c], n
        elif n and n == puntaje:
            mejor.append(c)
    mejor.sort(key=lambda c: (c.estado != 4, -(_dia(c.fecha) or date.min).toordinal()))
    return mejor


def de_pedido(servicio, id_pedido: int, forzar: bool = False) -> dict:
    """La cotizacion de donde salio el pedido (con sus renglones: cuales entraron al pedido y cuales no)
    y los otros pedidos con la misma OC del cliente."""
    pedidos, _ = servicio.pedidos(forzar)
    p = next((x for x in pedidos if x.id == id_pedido), None)
    if not p:
        raise PedidoInvalido("Ese pedido ya no existe en Tango.")
    cots, momento = servicio.cotizaciones(forzar)
    por_id = {c.id: c for c in cots}
    por_corto = {c.numero_corto.upper(): c for c in cots}
    d = _detalle(servicio, id_pedido) or {}
    cods_ped = {_cod(r.get("codigo")) for r in d.get("renglones") or [] if r.get("codigo")}

    pares, leida, aviso = _pares_base()
    renglones = _renglones_cot(servicio, forzar)
    def en_comun(c) -> bool:
        return bool({_cod(x.codigo_articulo) for x in renglones.get(c.numero.strip(), [])} & cods_ped)
    elegidas = [(por_id[x["cotizacion"]], "base") for x in pares if x["pedido"] == id_pedido and x["cotizacion"] in por_id]
    elegidas = [(c, s_) for c, s_ in elegidas if en_comun(c)]
    if not elegidas:
        textos = list(p.leyendas) + list(d.get("leyendas") or []) + [d.get("observaciones"), p.orden_compra_cliente]
        elegidas = [(por_corto[n], "leyenda") for n in sorted(_menciones(textos)) if n in por_corto]
        elegidas = [(c, s_) for c, s_ in elegidas if en_comun(c)]
    if not elegidas and cods_ped:
        elegidas = [(c, "parecido") for c in _parecidas(p, cods_ped, cots, renglones)[:2]]

    salida = []
    for c, segun in elegidas:
        x = _cot_dict(c, segun)
        x["renglones"] = [{"codigo": r.codigo_articulo.strip(), "descripcion": r.descripcion, "cantidad": r.cantidad,
                           "en_pedido": _cod(r.codigo_articulo) in cods_ped}
                          for r in renglones.get(c.numero.strip(), [])]
        salida.append(x)

    misma_oc = []
    oc = _ref(p.orden_compra_cliente)
    if oc:
        misma_oc = [_ped_dict(x) for x in pedidos if x.id != id_pedido and _ref(x.orden_compra_cliente) == oc
                    and _cod(x.codigo_cliente) == _cod(p.codigo_cliente)]
        misma_oc.sort(key=lambda x: x["fecha"] or "")
    if salida and salida[0]["segun"] == "base":
        aviso = ""
    elif salida and salida[0]["segun"] == "parecido":
        aviso = ("Deducida: es la cotización de este cliente, anterior al pedido, que más artículos tiene en común. "
                 + (aviso if not leida else ""))
    # Los demas pedidos de la misma cotizacion (por ejemplo el nuevo que reemplaza a uno cerrado)
    otros = []
    if salida:
        try:
            circ, _ = circuito(servicio, forzar)
            otros = [x for x in (circ["cotizaciones"].get(salida[0]["id"]) or {}).get("pedidos", []) if x["id"] != id_pedido]
        except Exception:                           # noqa: BLE001  es un extra: sin esto la ficha igual sirve
            otros = []
    return {"cotizaciones": salida, "misma_oc": misma_oc, "otros_de_cotizacion": otros,
            "aviso": aviso.strip(), "base_leida": leida}, momento


def de_cotizacion(servicio, id_cotizacion: int, forzar: bool = False) -> dict:
    """A que pedido (o pedidos) paso la cotizacion y, por renglon, en que pedido esta, cuanto se entrego
    y cuanto falta. Los renglones que no estan en ningun pedido son los que el cliente no pidio (todavia)."""
    cots, momento = servicio.cotizaciones(forzar)
    c = next((x for x in cots if x.id == id_cotizacion), None)
    if not c:
        raise PedidoInvalido("Esa cotización ya no está en Tango.")
    pedidos, _ = servicio.pedidos(forzar)
    por_id = {p.id: p for p in pedidos}
    renglones_todos = _renglones_cot(servicio, forzar)
    renglones = renglones_todos.get(c.numero.strip(), [])
    cods_cot = {_cod(r.codigo_articulo) for r in renglones}

    pares, leida, aviso = _pares_base()
    elegidos = [(por_id[x["pedido"]], "base") for x in pares if x["cotizacion"] == id_cotizacion and x["pedido"] in por_id]
    elegidos = [(p, s_) for p, s_ in elegidos if cods_cot & {_cod(r.get("codigo")) for r in (_detalle(servicio, p.id) or {}).get("renglones") or []}]
    if not elegidos:
        elegidos = [(p, "leyenda") for p in pedidos
                    if c.numero_corto.upper() in _menciones(list(p.leyendas) + [p.orden_compra_cliente])]
    detalles: dict[int, dict] = {}
    if not elegidos and cods_cot:
        dc = _dia(c.fecha)
        cand = []
        for p in pedidos:
            dp = _dia(p.fecha)
            if _cod(p.codigo_cliente) != _cod(c.codigo_cliente) or not dp or not dc:
                continue
            if dc <= dp <= dc + timedelta(days=DIAS_MAX):
                cand.append(p)
        cand.sort(key=lambda p: p.fecha or "")
        for p in cand[:MAX_CANDIDATOS]:
            d = _detalle(servicio, p.id)
            if not d:
                continue
            detalles[p.id] = d
            cods_ped = {_cod(r.get("codigo")) for r in d.get("renglones") or [] if r.get("codigo")}
            # Solo si esta cotizacion es la que mas se le parece al pedido (no otra del mismo cliente)
            if cods_cot & cods_ped and c.id in [x.id for x in _parecidas(p, cods_ped, cots, renglones_todos)[:1]]:
                elegidos.append((p, "parecido"))

    salida = []
    por_codigo: dict[str, list] = {}
    for p, segun in elegidos:
        d = detalles.get(p.id) or _detalle(servicio, p.id) or {}
        salida.append(_ped_dict(p, segun))
        for r in d.get("renglones") or []:
            k = _cod(r.get("codigo"))
            if k in cods_cot:
                por_codigo.setdefault(k, []).append({"pedido": _corto_pedido(p.numero), "id": p.id,
                                                     "orden_compra": p.orden_compra_cliente,
                                                     "cantidad": r.get("cantidad"), "entregado": r.get("entregado"),
                                                     "falta": r.get("falta"), "pendiente": p.estado in (1, 2)})
    filas = [{"codigo": r.codigo_articulo.strip(), "descripcion": r.descripcion, "cantidad": r.cantidad,
              "pedidos": por_codigo.get(_cod(r.codigo_articulo), [])} for r in renglones]
    if salida and all(x["segun"] == "base" for x in salida):
        aviso = ""
    elif salida and any(x["segun"] == "parecido" for x in salida):
        aviso = ("Deducido: pedidos de este cliente, posteriores a la cotización, con artículos en común. "
                 + (aviso if not leida else ""))
    return {"pedidos": salida, "renglones": filas, "aviso": aviso.strip(), "base_leida": leida}, momento


# ------------------------------------------------------------------ circuito de todas las cotizaciones (lista)
def _sin_ceros(x) -> str:
    from .tango.modelos import solo_digitos
    return solo_digitos(str(x or "")).lstrip("0")


def circuito(servicio, forzar: bool = False) -> tuple[dict, float]:
    """Para cada cotizacion: sus pedidos, cuanto se pidio de sus renglones, cuanto se entrego y falta,
    y los remitos con su factura. Es lo que la lista de Cotizaciones dibuja como pasos (como Importaciones).
    Una consulta de pedidos para todos (de a varios a la vez), cacheada como el resto."""
    clave = ("circuito",)
    with _lock:
        x = _cache.get(clave)
    if x and not forzar and time.time() - x[0] < VIGENCIA:
        return x[1], x[2]
    cots, momento = servicio.cotizaciones(forzar)
    pedidos, _ = servicio.pedidos(forzar)
    renglones = _renglones_cot(servicio, forzar)
    por_corto = {c.numero_corto.upper(): c for c in cots}
    cots_vivas = [c for c in cots if c.estado not in ANULADOS]
    clientes = {}
    for c in cots_vivas:
        d = _dia(c.fecha)
        if d:
            k = _cod(c.codigo_cliente)
            clientes[k] = min(clientes.get(k, d), d)

    pares, leida, aviso_base = _pares_base()
    por_id = {c.id: c for c in cots}
    asignado: dict[int, tuple] = {}            # id pedido -> (id cotizacion, segun)
    for x in pares:
        if x["cotizacion"] in por_id:
            asignado.setdefault(x["pedido"], (x["cotizacion"], "base"))
    for p in pedidos:
        if p.id in asignado:
            continue
        for n in sorted(_menciones(list(p.leyendas) + [p.orden_compra_cliente])):
            if n in por_corto:
                asignado[p.id] = (por_corto[n].id, "leyenda")
                break
    # Pedidos que pueden venir de una cotizacion: del cliente de alguna, desde su primera cotizacion
    candidatos = []
    for p in pedidos:
        dp, desde = _dia(p.fecha), clientes.get(_cod(p.codigo_cliente))
        if p.id is None or not dp or not desde or dp < desde:
            continue
        if leida and p.id not in asignado:
            continue                                # la base dice como se unen: los demas no vienen de cotizacion
        candidatos.append(p)
    avances = servicio.gestion_pedidos.avance([p.id for p in candidatos]) if candidatos else {}
    pedidos_por_id = {p.id: p for p in pedidos}
    # Un pedido asociado (por la base o por su leyenda) que no tiene ningun articulo de la cotizacion no es
    # avance de esa cotizacion: se separa como sospechoso para revisarlo a mano.
    sospechosos: dict[int, list] = {}
    for id_p, (id_c, segun) in list(asignado.items()):
        if segun == "parecido" or id_p not in avances or id_p not in pedidos_por_id:
            continue
        c = por_id.get(id_c)
        cods_cot = {_cod(x.codigo_articulo) for x in renglones.get(c.numero.strip(), [])} if c else set()
        cods_ped = {_cod(x.get("codigo")) for x in avances[id_p].get("renglones") or []}
        if not (cods_cot & cods_ped):
            sospechosos.setdefault(id_c, []).append(pedidos_por_id[id_p])
            del asignado[id_p]
    if not leida:
        for p in candidatos:
            if p.id in asignado or p.id not in avances:
                continue
            cods = {_cod(r["codigo"]) for r in avances[p.id].get("renglones") or [] if r.get("codigo")}
            mejor = _parecidas(p, cods, cots_vivas, renglones)[:1] if cods else []
            if mejor:
                asignado[p.id] = (mejor[0].id, "parecido")

    # Remitos (todos los de cada pedido, de la base) con su factura
    remitos_leidos, rem_por_pedido, fecha_rem = True, {}, {}
    try:
        datos = base_tango.remitos_con_pedido()
        facturas = datos.get("facturas") or {}
        for n, peds in (datos.get("remitos") or {}).items():
            for x in peds:
                rem_por_pedido.setdefault(x.get("id"), []).append({"n_comp": n, "facturas": facturas.get(n, [])})
        try:
            fecha_rem = {_sin_ceros(r.numero): (r.fecha, r.numero_corto) for r in servicio.remitos(forzar)[0]}
        except Exception:                           # noqa: BLE001  sin fechas igual sirve
            fecha_rem = {}
    except base_tango.BaseNoDisponible:
        remitos_leidos = False

    res: dict[int, dict] = {}
    for id_p, (id_c, segun) in asignado.items():
        p = pedidos_por_id.get(id_p)
        c = por_id.get(id_c)
        if not p or not c:
            continue
        r = res.setdefault(id_c, {"pedidos": [], "segun": segun, "pedidos_cods": set(), "pedido": 0.0, "entregado": 0.0,
                                  "falta": 0.0, "remitos": []})
        if segun != "base":
            r["segun"] = "parecido" if "parecido" in (segun, r["segun"]) else segun
        renglones_p = (avances.get(id_p) or {}).get("renglones") or []
        remitos_p = rem_por_pedido.get(id_p, []) if remitos_leidos else []
        # Cerrado o anulado sin haber entregado nada: ese pedido no cuenta, falta el nuevo
        sin_efecto = (p.estado in SIN_ENTREGA and not remitos_p and not p.numero_remito
                      and sum(float(x.get("entregado") or 0) for x in renglones_p) <= EPS)
        r["pedidos"].append(_ped_dict(p, sin_efecto=sin_efecto))
        if sin_efecto:
            continue
        cods_cot = {_cod(x.codigo_articulo) for x in renglones.get(c.numero.strip(), [])}
        for x in renglones_p:
            if _cod(x.get("codigo")) in cods_cot:
                r["pedidos_cods"].add(_cod(x.get("codigo")))
            r["pedido"] += float(x.get("cantidad") or 0)
            r["entregado"] += float(x.get("entregado") or 0)
            if p.estado in (1, 2):
                r["falta"] += float(x.get("falta") or 0)
        if remitos_leidos:
            for x in remitos_p:
                f, corto = fecha_rem.get(_sin_ceros(x["n_comp"]), (None, x["n_comp"]))
                r["remitos"].append({"numero": corto, "fecha": f, "facturas": x["facturas"]})
        elif p.numero_remito:
            r["remitos"].append({"numero": p.numero_remito, "fecha": None, "facturas": None})
    salida = {}
    for c in cots:
        r = res.get(c.id)
        total = len(renglones.get(c.numero.strip(), []))
        sosp = [_ped_dict(p) for p in sospechosos.get(c.id, [])]
        if not r:
            salida[c.id] = {"pedidos": [], "renglones": total, "renglones_pedidos": 0, "remitos": [], "segun": None,
                            "pedido": 0, "entregado": 0, "falta": 0, "remitos_leidos": remitos_leidos, "sospechosos": sosp}
            continue
        r["remitos"].sort(key=lambda x: x["fecha"] or "")
        r["pedidos"].sort(key=lambda x: x["fecha"] or "")
        salida[c.id] = {"pedidos": r["pedidos"], "renglones": total, "renglones_pedidos": len(r["pedidos_cods"]),
                        "remitos": r["remitos"], "segun": r["segun"], "pedido": round(r["pedido"], 4),
                        "entregado": round(r["entregado"], 4), "falta": round(r["falta"], 4),
                        "remitos_leidos": remitos_leidos, "sospechosos": sosp}
    out = {"cotizaciones": salida, "base_leida": leida,
           "aviso": "" if leida else ("Los pedidos se asocian por parecido (mismo cliente y artículos en común). " + aviso_base).strip()}
    with _lock:
        _cache[clave] = (time.time(), out, momento)
    return out, momento
