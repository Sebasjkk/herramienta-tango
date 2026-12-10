"""
Seguimiento de envios de DHL Global Forwarding (lo que se ve en myDHLi) para las carpetas de importacion.

La guia de DHL (housebill: K675562 por avion, PIAC49480 por barco) se anota en la carpeta de Tango,
en Observaciones o en una leyenda. Con eso la Herramienta del servidor consulta la API
«Shipment Tracking v2 (DHL Global Forwarding)» y muestra en Importaciones si el envio ya llego a
Argentina o ya paso la aduana, aunque todavia no se haya cargado el despacho en Tango.

API: GET https://api.dhl.com/dgff/transportation/v2/shipment-tracking?search-type=housebill&value=K675562
con el encabezado DHL-API-Key. La clave se saca en developer.dhl.com (My Apps) y se guarda cifrada
con DPAPI en dhl.dat, como el token de Tango.

Condiciones de DHL que se respetan: las respuestas se guardan en dhl_seguimiento.json solo para no
gastar consultas, y se borran a los 30 dias de entregado el envio; se muestra «Delivered by Deutsche
Post DHL Group» junto a los datos.
"""

from __future__ import annotations

import datetime
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config

log = logging.getLogger("herramienta_tango")

URL = "https://api.dhl.com/dgff/transportation/v2/shipment-tracking"
TIMEOUT = 25
VIGENCIA = 3 * 3600              # cada cuanto se vuelve a preguntar por un envio en curso
VIGENCIA_ENTREGADO = 24 * 3600   # uno entregado casi no cambia
VIGENCIA_ERROR = 3600            # una guia que DHL no encontro no se repregunta enseguida
BORRAR_DIAS = 30                 # condicion de DHL: borrar los datos 30 dias despues de la entrega
LEYENDA = "Delivered by Deutsche Post DHL Group"

# Guias de DHL Global Forwarding: una letra y 6 numeros (aereo: K675562, J042668) o 4 letras y numeros
# (maritimo: PIAC49480). Se toman solo palabras sueltas para no confundir con otros numeros.
_PATRON_GUIA = re.compile(r"(?<![A-Z0-9])([A-Z]\d{6}|[A-Z]{4}\d{5,8})(?![A-Z0-9])")


def guias_en(texto: str) -> list[str]:
    """Las guias de DHL anotadas en un texto (observaciones o leyendas de la carpeta), sin repetir."""
    vistas = []
    for g in _PATRON_GUIA.findall((texto or "").upper()):
        if g not in vistas:
            vistas.append(g)
    return vistas


# ------------------------------------------------------------------ clave
def _ruta_clave():
    return config.CARPETA / "dhl.dat"


def _ruta_cache():
    return config.CARPETA / "dhl_seguimiento.json"


def _demo() -> bool:
    return os.environ.get("HERRAMIENTA_TANGO_DEMO") == "1"


def leer_clave() -> str | None:
    if os.environ.get("HERRAMIENTA_TANGO_DHL_KEY"):       # solo para pruebas
        return os.environ["HERRAMIENTA_TANGO_DHL_KEY"].strip()
    ruta = _ruta_clave()
    if not ruta.exists():
        return None
    try:
        datos = ruta.read_bytes()
        if os.name == "nt":
            from .credenciales import _dpapi
            datos = _dpapi(datos, cifrar=False)
        return datos.decode("utf-8").strip() or None
    except Exception:
        log.warning("No se pudo leer dhl.dat (se guardó en otra PC).")
        return None


def guardar_clave(clave: str) -> None:
    clave = (clave or "").strip()
    ruta = _ruta_clave()
    if not clave:
        ruta.unlink(missing_ok=True)
        return
    if not re.fullmatch(r"[A-Za-z0-9_\-]{8,128}", clave):
        raise ValueError("La clave de DHL tiene letras y números, sin espacios (es la «Consumer Key» de My Apps).")
    datos = clave.encode("utf-8")
    if os.name == "nt":
        from .credenciales import _dpapi
        datos = _dpapi(datos, cifrar=True)
    ruta.write_bytes(datos)
    with _lock:
        _cache.clear()
        _guardar_cache()


def configurado() -> bool:
    return _demo() or bool(leer_clave())


# ------------------------------------------------------------------ que paso con el envio
# Codigos de la API (listas «Timestamp Code Air» y «Other»). Solo los hechos, no las estimaciones.
_ETAPAS = (
    ("cancelado", {"CAN", "A40"}),
    ("entregado", {"POD", "A32", "SHO", "B07", "DOH", "A60"}),
    ("liberado", {"CLC", "A39", "OFD", "A12", "A13"}),
    ("llego", {"ARV", "ARR", "DIH", "FPR", "DLV", "REC", "TBN", "CUS", "A41", "ARD", "AID", "ADB", "DDB", "A62"}),
    ("en_viaje", {"APT", "RCD", "EXD", "DOS", "ECR", "DEW", "CAC", "RCS", "DEP", "EAA", "EAB", "EAC", "EAD",
                  "A04", "A30", "A45", "A05", "A42", "A56", "A57", "A58", "A59"}),
)
ORDEN = ["preparando", "en_viaje", "llego", "liberado", "entregado"]
TEXTOS = {"preparando": "Reservado en DHL, todavía no salió", "en_viaje": "En viaje", "llego": "Llegó a Argentina",
          "liberado": "Liberado en la aduana", "entregado": "Entregado", "cancelado": "Cancelado en DHL"}
_FASES = {"Completed": "entregado", "Cancelled": "cancelado"}
_LLEGADA = {"ARV", "ARR", "ARD", "A41", "TBN", "REC"}


def _fecha(t) -> str | None:
    t = str(t or "")
    return t[:16].replace("T", " ") if re.match(r"\d{4}-\d{2}-\d{2}", t) else None


def resumir(guia: str, respuesta: dict) -> dict:
    """La respuesta de la API, reducida a lo que usa Importaciones."""
    s = ((respuesta or {}).get("shipmentTracking") or {}).get("shipment") or {}
    eventos = [{"codigo": str(e.get("timestampCode") or ""), "texto": str(e.get("timestampDescription") or ""),
                "fecha": _fecha(e.get("timestampDateTime")), "lugar": str(e.get("locationName") or "")}
               for e in (s.get("timestamps") or []) if isinstance(e, dict)]
    hechos = {e["codigo"] for e in eventos}
    etapa = "preparando"
    for nombre, codigos in _ETAPAS:
        if hechos & codigos:
            etapa = nombre
            break
    etapa = _FASES.get(str(s.get("phase") or ""), etapa) if etapa not in ("cancelado", "entregado") else etapa
    legs = [x for x in (s.get("transportLegs") or []) if isinstance(x, dict)]
    ultimo_leg = legs[-1] if legs else {}
    llegada_real = next((e["fecha"] for e in reversed(eventos) if e["codigo"] in _LLEGADA), None) \
        or _fecha(ultimo_leg.get("actualArrivalDate"))
    ultimo = s.get("lastEvent") or {}
    entrega = next((e["fecha"] for e in reversed(eventos) if e["codigo"] in _ETAPAS[1][1]), None)
    return {
        "guia": guia, "ok": True, "etapa": etapa, "texto": TEXTOS[etapa],
        "modo": str(s.get("modeOfTransport") or ""),
        "origen": str((s.get("origin") or {}).get("locationName") or ""),
        "destino": str((s.get("destination") or {}).get("locationName") or ""),
        "llegada": llegada_real, "llegada_estimada": None if llegada_real else _fecha(ultimo_leg.get("estimatedArrivalDate")),
        "entrega": entrega,
        "ultimo": {"texto": str(ultimo.get("timestampDescription") or (eventos[-1]["texto"] if eventos else "")),
                   "fecha": _fecha(ultimo.get("timestampDateTime")) or (eventos[-1]["fecha"] if eventos else None),
                   "lugar": str(ultimo.get("locationName") or (eventos[-1]["lugar"] if eventos else ""))},
        "eventos": eventos[-12:],
        "demorado": str(s.get("status") or "") == "Delayed",
    }


# ------------------------------------------------------------------ consultas (con cache)
_lock = threading.Lock()
_cache: dict[str, dict] = {}
_cargado = False


def _cargar_cache():
    global _cargado
    if _cargado:
        return
    _cargado = True
    if _demo():
        return
    try:
        _cache.update(json.loads(_ruta_cache().read_text(encoding="utf-8")))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        pass


def _guardar_cache():
    if _demo():                     # el modo demo no deja archivos
        return
    try:
        _ruta_cache().write_text(json.dumps(_cache, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        log.warning("No se pudo guardar dhl_seguimiento.json: %s", e)


def _purgar(ahora: float):
    limite = (datetime.date.fromtimestamp(ahora) - datetime.timedelta(days=BORRAR_DIAS)).isoformat()
    for g in [g for g, x in _cache.items() if (x.get("dato") or {}).get("entrega") and x["dato"]["entrega"][:10] < limite]:
        del _cache[g]


class ErrorDHL(Exception):
    pass


def _pedir(guia: str, clave: str) -> dict:
    url = URL + "?" + urllib.parse.urlencode({"search-type": "housebill", "value": guia})
    pedido = urllib.request.Request(url, headers={"DHL-API-Key": clave, "Accept": "application/json",
                                                  "User-Agent": "HerramientaTango"})
    try:
        with urllib.request.urlopen(pedido, timeout=TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ErrorDHL("DHL no encuentra esa guía.") from None
        if e.code in (401, 403):
            raise ErrorDHL("DHL rechazó la clave: revisala en Configuración.") from None
        if e.code == 429:
            raise ErrorDHL("Se llegó al límite de consultas del día en DHL; se reintenta más tarde.") from None
        raise ErrorDHL(f"DHL respondió con error {e.code}.") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ErrorDHL(f"No se pudo consultar a DHL: {e}") from None


def consultar(guia: str, forzar: bool = False, ahora: float | None = None, pedir=None) -> dict:
    """Estado del envio, de la cache si es reciente. pedir(guia, clave) es para las pruebas."""
    ahora = ahora or time.time()
    with _lock:
        _cargar_cache()
        x = _cache.get(guia)
        if x and not forzar:
            d = x.get("dato") or {}
            vig = VIGENCIA_ERROR if not d.get("ok") else VIGENCIA_ENTREGADO if d.get("etapa") in ("entregado", "cancelado") else VIGENCIA
            if ahora - x.get("hora", 0) < vig:
                return d
    if _demo() and pedir is None:
        respuesta, error = _respuesta_demo(guia), None
    else:
        clave = leer_clave()
        if not clave:
            return {"guia": guia, "ok": False, "error": "Falta la clave de DHL en Configuración."}
        try:
            respuesta, error = (pedir or _pedir)(guia, clave), None
        except ErrorDHL as e:
            respuesta, error = None, str(e)
    dato = resumir(guia, respuesta) if error is None else {"guia": guia, "ok": False, "error": error}
    if error and "límite" in error and x:          # sin cupo: mejor lo ultimo que se supo
        return x.get("dato") or dato
    with _lock:
        _cache[guia] = {"hora": ahora, "dato": dato}
        _purgar(ahora)
        _guardar_cache()
    return dato


def seguimiento(carpetas: list[dict], forzar: bool = False) -> dict:
    """{id_carpeta: [estado de cada guia]} de las carpetas abiertas que tienen guia anotada."""
    res = {"configurado": configurado(), "leyenda": LEYENDA, "carpetas": {}}
    if not res["configurado"]:
        return res
    for c in carpetas:
        if c.get("cerrada") or c.get("sin_movimiento") or not c.get("guias"):
            continue
        res["carpetas"][c["id"]] = [consultar(g, forzar) for g in c["guias"]]
    return res


def _respuesta_demo(guia: str) -> dict:
    """Envios inventados para el modo demo: uno liberado en la aduana y otro en viaje."""
    hoy = datetime.date.today()
    d = lambda n, h="10:00": f"{hoy - datetime.timedelta(days=n)}T{h}:00"
    if guia.endswith("2"):
        codigos = [("APT", "Actual Pickup Time", d(16), "Westbury, US"), ("ECR", "Export Customs Cleared", d(14), "New York, US"),
                   ("DEP", "Carrier: Departed", d(8), "New York, US"), ("ARV", "Arrived Final Destination", d(6), "Buenos Aires, AR"),
                   ("TBN", "Broker Notified", d(6, "14:00"), "Buenos Aires, AR"), ("CLC", "Import Customs Cleared", d(2), "Buenos Aires, AR")]
        fase, legs = "InTransit", [{"actualArrivalDate": d(6)}]
    else:
        codigos = [("APT", "Actual Pickup Time", d(5), "Plymouth, US"), ("ECR", "Export Customs Cleared", d(3), "Detroit, US"),
                   ("DEP", "Carrier: Departed", d(1), "Detroit, US")]
        fase, legs = "InTransit", [{"estimatedArrivalDate": f"{hoy + datetime.timedelta(days=3)}T09:00:00"}]
    ev = [{"timestampCode": c, "timestampDescription": t, "timestampDateTime": f, "locationName": l} for c, t, f, l in codigos]
    return {"shipmentTracking": {"shipment": {"housebillNumber": guia, "phase": fase, "modeOfTransport": "AIR",
                                              "origin": {"locationName": codigos[0][3]}, "destination": {"locationName": "Buenos Aires"},
                                              "timestamps": ev, "transportLegs": legs,
                                              "lastEvent": ev[-1]}}}
