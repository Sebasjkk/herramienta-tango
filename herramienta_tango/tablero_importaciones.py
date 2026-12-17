"""
Importaciones: en que etapa esta cada carpeta y que falta, con los datos de Tango.

Las etapas salen de lo que Tango registra (importaciones.armar) y de lo ultimo que se supo de
DHL, no de marcas que haya que poner a mano:

  pedida      todavia no se embarco nada (no hay embarque en Tango ni guia de DHL)
  viaje       hay embarque y la llegada todavia no paso
  esperando   ya llego (DHL lo confirma) o paso la llegada prevista del embarque, y no hay despacho
  despachada  hay despacho pero falta mercaderia, y no hay carpeta de saldo que la siga
  costo       llego todo (o lo que falto siguio en otra carpeta) y falta el costo en Costos
  terminada   llego todo y tiene el costo, o es de antes de usar Costos (DIAS_COSTO)
  vieja       sigue abierta en Tango sin movimiento hace mas de un año

La fecha de llegada a puerto del embarque (CPA67) es la prevista: el 14/12/2026 una guia que DHL
dio por llegada el 4/12 figuraba en Tango con el 10/12. Solo DHL confirma la llegada.
"""

from __future__ import annotations

import datetime

from .control_importaciones import ORDEN_DHL, envio_de, fecha_ar

EPS = 0.0001
# Despachos mas viejos que esto sin costo: de antes de usar Costos, no se piden
DIAS_COSTO = 120

ETAPAS = [
    {"id": "pedida", "titulo": "Pedidas", "ayuda": "Todavía no se embarcó nada."},
    {"id": "viaje", "titulo": "En viaje", "ayuda": "Embarcadas; la llegada prevista todavía no pasó."},
    {"id": "esperando", "titulo": "Esperando despacho",
     "ayuda": "Ya llegaron según DHL, o pasó la llegada prevista del embarque, y falta cargar el despacho."},
    {"id": "despachada", "titulo": "Despachadas", "ayuda": "Hay despacho, pero falta mercadería y no hay carpeta de saldo que la siga."},
    {"id": "costo", "titulo": "Para cerrar", "ayuda": "Llegó todo; falta cargar el costo en Costos."},
    {"id": "terminada", "titulo": "Terminadas", "ayuda": "Llegó todo y tiene el costo cargado (o es de antes de usar Costos)."},
    {"id": "vieja", "titulo": "Viejas sin movimiento", "ayuda": "Siguen abiertas en Tango, pero no se mueven hace más de un año."},
]
ACTIVAS = ("pedida", "viaje", "esperando", "despachada", "costo")


def _plural(n: int, uno: str, varios: str) -> str:
    return f"{n} {uno if n == 1 else varios}"


def _dias(desde: str | None, hoy: datetime.date) -> int | None:
    try:
        return (hoy - datetime.date.fromisoformat(desde)).days if desde else None
    except ValueError:
        return None


def llegada(c: dict, envio: dict | None) -> dict | None:
    """Cuando llega (o llego) la carpeta: confirmada por DHL, o la prevista del embarque o de la carpeta."""
    if envio and envio.get("etapa") in ORDEN_DHL and ORDEN_DHL.index(envio["etapa"]) >= ORDEN_DHL.index("llego"):
        ult = envio.get("ultimo") or {}
        return {"fecha": (ult.get("fecha") or "")[:10] or None, "confirmada": True, "fuente": "DHL", "guia": envio.get("guia")}
    if envio and envio.get("llegada_estimada"):
        return {"fecha": envio["llegada_estimada"][:10], "confirmada": False, "fuente": "DHL", "guia": envio.get("guia")}
    fs = [e["fecha_puerto"] for e in c.get("embarques") or [] if e.get("fecha_puerto")]
    if fs:
        return {"fecha": max(fs), "confirmada": False, "fuente": "embarque"}
    fs = [r["puerto_prevista"] for r in c.get("renglones") or [] if r.get("puerto_prevista")]
    if fs:
        return {"fecha": max(fs), "confirmada": False, "fuente": "carpeta"}
    return None


def _texto_llegada(ll: dict, hoy_iso: str) -> str:
    f = fecha_ar(ll["fecha"]) if ll.get("fecha") else ""
    if ll["confirmada"]:
        return f"Llegó{' el ' + f if f else ''} según DHL ({ll.get('guia')})"
    paso = ll.get("fecha") and ll["fecha"] <= hoy_iso
    de = {"DHL": f"según DHL ({ll.get('guia')})", "embarque": "según el embarque", "carpeta": "según la carpeta"}[ll["fuente"]]
    return f"{'Llegada prevista para el' if paso else 'Llega el'} {f}, {de}"


def _ultimo_despacho(c: dict) -> str | None:
    fs = [d["fecha"] for d in c.get("despachos") or [] if d.get("fecha")]
    fs += [r["fecha_nacionalizado"] for r in c.get("renglones") or [] if r.get("fecha_nacionalizado")]
    return max(fs) if fs else None


def etapa(c: dict, envio: dict | None, hoy: datetime.date) -> str:
    rs = c.get("renglones") or []
    llego = sum(r["nacionalizado"] for r in rs)
    if c.get("cerrada"):
        costo_ok = any(k.get("completo") for k in c.get("costos") or [])
        dias = _dias(_ultimo_despacho(c), hoy)
        if llego > EPS and not costo_ok and (dias is None or dias <= DIAS_COSTO):
            return "costo"
        return "terminada"
    if llego > EPS:
        return "despachada"
    if c.get("sin_movimiento"):
        return "vieja"
    ll = llegada(c, envio)
    if ll and (ll["confirmada"] or (ll.get("fecha") and ll["fecha"] <= hoy.isoformat())):
        return "esperando"
    if c.get("embarques") or envio:
        return "viaje"
    return "pedida"


def _resumen(c: dict, et: str, ll: dict | None, hoy_iso: str) -> str:
    rs = c.get("renglones") or []
    pedido = sum(r["pedido"] for r in rs)
    llego = sum(r["nacionalizado"] for r in rs)
    ult = _ultimo_despacho(c)
    prov = [x for x in c.get("comprobantes") or [] if x["tipo"] == "proveedor"]
    if et == "pedida":
        if prov and prov[0].get("fecha"):
            return f"Facturada el {fecha_ar(prov[0]['fecha'])}. Todavía no se embarcó."
        return f"Pedida el {fecha_ar(c['fecha'])}. Todavía no se embarcó." if c.get("fecha") else "Todavía no se embarcó."
    if et == "viaje":
        embs = [e for e in c.get("embarques") or [] if e.get("fecha_embarque")]
        sale = f"Embarcó el {fecha_ar(embs[-1]['fecha_embarque'])}. " if embs else ""
        return sale + (_texto_llegada(ll, hoy_iso) + "." if ll else "Sin fecha de llegada.")
    if et == "esperando":
        return _texto_llegada(ll, hoy_iso) + ". Falta el despacho."
    if et == "despachada":
        pct = round(100 * llego / pedido) if pedido else 0
        return f"Despacho del {fecha_ar(ult)}: llegó el {pct}% de lo pedido." if ult else f"Llegó el {pct}% de lo pedido."
    if et == "vieja":
        return f"Sin movimiento desde el {fecha_ar(c.get('ultimo_movimiento'))}."
    base = f"Llegó todo{' (despacho del ' + fecha_ar(ult) + ')' if ult else ''}."
    if c.get("saldos_en"):
        base = f"Llegó una parte{' (despacho del ' + fecha_ar(ult) + ')' if ult else ''}; lo que faltó siguió en la carpeta {', '.join(c['saldos_en'])}."
    if et == "costo":
        return base + " Falta el costo."
    if llego <= EPS:
        return "Renglones cerrados en Tango sin que llegara nada."
    return base


def faltas(c: dict, et: str, ll: dict | None, hoy_iso: str) -> list[dict]:
    """Lo que hay que hacer con la carpeta, lo urgente primero."""
    out = []
    rs = c.get("renglones") or []
    if et == "esperando":
        out.append({"tipo": "llego", "urgente": True, "texto": _texto_llegada(ll, hoy_iso) + ", y todavía no se cargó el despacho.",
                    "accion": "Cargar el despacho en Tango"})
    sin_partida = [d for d in c.get("despachos") or [] if not d.get("partida")]
    if sin_partida:
        out.append({"tipo": "partida", "urgente": True, "texto": _plural(len(sin_partida), "despacho entró", "despachos entraron") + " sin número de partida.",
                    "accion": "Poner el número de partida en Tango"})
    inv = c.get("invoice") or {}
    if inv.get("mal"):
        out.append({"tipo": "invoice", "urgente": True, "texto": inv.get("texto") or "El invoice no coincide con Tango.",
                    "accion": "Revisarlo contra el PDF (más abajo, en Factura del proveedor)"})
    if et == "despachada":
        faltan = [r for r in rs if r["falta"] > EPS and not r.get("cerrado")]
        out.append({"tipo": "saldo", "urgente": False, "texto": f"Falta llegar {_plural(len(faltan), 'artículo', 'artículos')} de lo pedido.",
                    "accion": f"Si viene en otro envío, abrir la carpeta de saldo (PO.{c['corto']}/1); si no va a venir, cerrar esos renglones en Tango"})
    if et == "costo":
        incompletos = [k for k in c.get("costos") or [] if not k.get("completo")]
        pend = list(dict.fromkeys(p for k in incompletos for p in k.get("pendientes") or []))
        texto = ("Está cargado en Costos, pero falta " + (", ".join(pend) if pend else "marcarlo como completo") + ".") if incompletos \
            else "Llegó la mercadería y todavía no se cargó su costo."
        out.append({"tipo": "costo", "urgente": False, "texto": texto, "accion": "Cargarlo en Costos", "href": f"/costos?carpeta={c['corto']}"})
    embarcada = bool(c.get("embarques")) or any(r["nacionalizado"] > EPS for r in rs)
    if et in ACTIVAS and embarcada and not any(x["tipo"] == "proveedor" for x in c.get("comprobantes") or []):
        out.append({"tipo": "factura", "urgente": False, "texto": "La factura del proveedor no está atada a la carpeta en Tango.",
                    "accion": "Cargarla en la carpeta"})
    out.sort(key=lambda x: not x["urgente"])
    return out


def _orden(c: dict) -> tuple:
    et, ll = c["etapa"], c.get("llegada") or {}
    if et in ("viaje", "esperando"):
        return (ll.get("fecha") or "9999", c["corto"].zfill(10))
    if et == "pedida":
        return (c.get("fecha") or "9999", c["corto"].zfill(10))
    if et in ("despachada", "costo"):
        return (_ultimo_despacho(c) or "9999", c["corto"].zfill(10))
    return ("",)   # terminadas y viejas: quedan como estaban (lo mas nuevo primero)


# Avisos para Inicio: un renglon por tipo de tarea (tipo, singular, plural, que hacer)
_AVISOS = [
    ("llego", "Carpeta esperando despacho", "Carpetas esperando despacho", "Cargar el despacho en Tango"),
    ("partida", "Carpeta con un despacho sin partida", "Carpetas con despachos sin partida", "Poner el número de partida"),
    ("invoice", "Carpeta con diferencias con el invoice", "Carpetas con diferencias con el invoice", "Revisar contra el PDF"),
    ("costo", "Carpeta para cerrar: falta el costo", "Carpetas para cerrar: falta el costo", "Cargarlo en Costos"),
]


def avisos(carpetas: list[dict]) -> list[dict]:
    out = []
    for tipo, uno, varios, hacer in _AVISOS:
        cs = [c for c in carpetas if c["etapa"] in ACTIVAS and any(f["tipo"] == tipo for f in c["faltas"])]
        if not cs:
            continue
        urgente = any(f["urgente"] for c in cs for f in c["faltas"] if f["tipo"] == tipo)
        cortos = [c["corto"] for c in cs]
        lista = ", ".join(cortos[:4]) + (f" y {len(cortos) - 4} más" if len(cortos) > 4 else "")
        out.append({"tipo": tipo, "n": len(cs), "urgente": urgente, "titulo": uno if len(cs) == 1 else varios,
                    "sub": f"{hacer} · {'carpeta' if len(cs) == 1 else 'carpetas'} {lista}", "carpetas": cortos,
                    "href": f"/importaciones?ver={cs[0]['id']}" if len(cs) == 1 else "/importaciones"})
    return out


def armar(control: dict, dhl: dict | None = None, hoy: datetime.date | None = None) -> dict:
    """De control_importaciones.controlar (carpetas con invoice y costos) al tablero por etapa."""
    hoy = hoy or datetime.date.today()
    hoy_iso = hoy.isoformat()
    salida = []
    for c in control.get("carpetas") or []:
        env = envio_de(c, dhl)
        et = etapa(c, env, hoy)
        ll = llegada(c, env)
        rs = c.get("renglones") or []
        pedido = sum(r["pedido"] for r in rs)
        x = {k: v for k, v in c.items() if k != "circuito"}
        x.update({"etapa": et, "llegada": ll, "envio": env, "envios": ((dhl or {}).get("carpetas") or {}).get(c["id"]) or [], "resumen": _resumen(c, et, ll, hoy_iso),
                  "faltas": faltas(c, et, ll, hoy_iso),
                  "total": round(sum(r["pedido"] * r["precio"] for r in rs), 2),
                  "avance": round(100 * sum(r["nacionalizado"] for r in rs) / pedido) if pedido else 0})
        salida.append(x)
    salida.sort(key=lambda c: c.get("ultimo_movimiento") or "", reverse=True)
    salida.sort(key=_orden)
    cuantas = {e["id"]: sum(1 for c in salida if c["etapa"] == e["id"]) for e in ETAPAS}
    info_dhl = {k: (dhl or {}).get(k) for k in ("configurado", "leyenda", "cargadas")} if dhl is not None else None
    return {"etapas": ETAPAS, "activas": list(ACTIVAS), "cuantas": cuantas, "carpetas": salida, "avisos": avisos(salida),
            "info_dhl": info_dhl,
            "proveedores": control.get("proveedores") or [], "costos_error": control.get("costos_error"),
            "dhl": control.get("dhl"), "errores": control.get("errores") or {}}
