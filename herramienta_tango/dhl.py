"""
Seguimiento de envios de DHL Global Forwarding (lo que se ve en myDHLi) para las carpetas de importacion.

La guia de DHL (housebill: K675562 por avion, PIAC49480 por barco) se carga en la Herramienta, en la
carpeta (Importaciones), y queda en dhl_guias.json del servidor: las carpetas de Tango no se modifican.
Si la carpeta ya trae la guia en Observaciones o en una leyenda, tambien se toma. Con eso la Herramienta del servidor consulta a DHL y muestra en
Importaciones si el envio ya llego a Argentina o ya paso la aduana, aunque todavia no se haya cargado
el despacho en Tango.

Sirve cualquiera de las dos APIs de developer.dhl.com; en Configuracion se elige cual es la clave:
- «Shipment Tracking v2 (DHL Global Forwarding)», la mas completa (codigo de cada hito, aduana,
  demoras). DHL la habilita a mano con el numero de cuenta de Sianco (ARSIA005).
  GET https://api.dhl.com/dgff/transportation/v2/shipment-tracking?search-type=housebill&value=K675562
- «Shipment Tracking - Unified», la del autoservicio: estado general y eventos en texto, 250
  consultas por dia y no mas de una cada 5 segundos.
  GET https://api-eu.dhl.com/track/shipments?trackingNumber=K675562&service=dgf
Las dos van con el encabezado DHL-API-Key. La clave se guarda cifrada con DPAPI en dhl.dat (como el
token de Tango), con la API adelante: «unified:clave» o «dgf:clave».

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
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config

log = logging.getLogger("herramienta_tango")

URL = "https://api.dhl.com/dgff/transportation/v2/shipment-tracking"
URL_UNIFIED = "https://api-eu.dhl.com/track/shipments"
APIS = {"unified": "Shipment Tracking - Unified", "dgf": "Shipment Tracking v2 (DHL Global Forwarding)"}
RITMO_UNIFIED = 5.5              # segundos entre consultas a Unified (DHL permite una cada 5)
TIMEOUT = 25
VIGENCIA = 3 * 3600              # cada cuanto se vuelve a preguntar por un envio en curso
VIGENCIA_ENTREGADO = 24 * 3600   # uno entregado casi no cambia
VIGENCIA_ERROR = 3600            # una guia que DHL no encontro no se repregunta enseguida
BORRAR_DIAS = 30                 # condicion de DHL: borrar los datos 30 dias despues de la entrega
LEYENDA = "Delivered by Deutsche Post DHL Group"

# Guias de DHL Global Forwarding: una letra y 6 numeros (aereo: K675562, J042668) o 4 letras y numeros
# (maritimo: PIAC49480). Se toman solo palabras sueltas para no confundir con otros numeros.
# Contenedor (ISO 6346): 3 letras del dueño, U/J/Z y 7 numeros. Se parece a una guia maritima.
_CONTENEDOR = re.compile(r"[A-Z]{3}[UJZ]\d{7}")
_PATRON_GUIA = re.compile(r"(?<![A-Z0-9])([A-Z]\d{6}|[A-Z]{4}\d{5,8})(?![A-Z0-9])")


def guias_en(texto: str) -> list[str]:
    """Las guias de DHL anotadas en un texto (observaciones o leyendas de la carpeta), sin repetir."""
    vistas = []
    for g in _PATRON_GUIA.findall((texto or "").upper()):
        if _CONTENEDOR.fullmatch(g):      # MSCU1234567 es un contenedor, no una guia
            continue
        if g not in vistas:
            vistas.append(g)
    return vistas


# ------------------------------------------------------------------ guias cargadas en la Herramienta
_guias_demo: dict[str, list[str]] = {}


def _ruta_guias():
    return config.CARPETA / "dhl_guias.json"


def guias_cargadas() -> dict[str, list[str]]:
    """{id_carpeta: [guias]} cargadas a mano en la Herramienta."""
    if _demo():
        return dict(_guias_demo)
    try:
        datos = json.loads(_ruta_guias().read_text(encoding="utf-8"))
        return {str(k): [str(g) for g in v] for k, v in datos.items() if isinstance(v, list)}
    except (FileNotFoundError, json.JSONDecodeError, OSError, AttributeError):
        return {}


def guardar_guias(carpeta: str, texto: str) -> list[str]:
    """Reemplaza las guias cargadas de la carpeta por las que haya en el texto (vacio: se borran)."""
    carpeta = str(carpeta or "").strip()
    if not carpeta:
        raise ValueError("Falta la carpeta.")
    guias = guias_en(texto)
    if (texto or "").strip() and not guias:
        raise ValueError("No parece una guía de DHL: es una letra y 6 números (K675562) o 4 letras y números (PIAC49480).")
    with _lock:
        todas = guias_cargadas()
        if guias:
            todas[carpeta] = guias
        else:
            todas.pop(carpeta, None)
        if _demo():
            _guias_demo.clear()
            _guias_demo.update(todas)
        else:
            _ruta_guias().write_text(json.dumps(todas, ensure_ascii=False), encoding="utf-8")
    return guias


# ------------------------------------------------------------------ clave
def _ruta_clave():
    return config.CARPETA / "dhl.dat"


def _ruta_cache():
    return config.CARPETA / "dhl_seguimiento.json"


def _demo() -> bool:
    return os.environ.get("HERRAMIENTA_TANGO_DEMO") == "1"


def _leer() -> tuple[str | None, str | None]:
    """(api, clave) guardadas. Sin «api:» adelante es la de Global Forwarding (como se guardaba antes)."""
    texto = os.environ.get("HERRAMIENTA_TANGO_DHL_KEY", "").strip()     # solo para pruebas
    if not texto:
        ruta = _ruta_clave()
        if not ruta.exists():
            return None, None
        try:
            datos = ruta.read_bytes()
            if os.name == "nt":
                from .credenciales import _dpapi
                datos = _dpapi(datos, cifrar=False)
            texto = datos.decode("utf-8").strip()
        except Exception:
            log.warning("No se pudo leer dhl.dat (se guardó en otra PC).")
            return None, None
    if not texto:
        return None, None
    api, _, clave = texto.partition(":")
    return (api, clave) if clave and api in APIS else ("dgf", texto)


def leer_clave() -> str | None:
    return _leer()[1]


def api_actual() -> str | None:
    """Que API se usa: «unified», «dgf», o None sin clave."""
    return "dgf" if _demo() else _leer()[0]


def guardar_clave(clave: str, api: str = "unified") -> None:
    clave = (clave or "").strip()
    ruta = _ruta_clave()
    if not clave:
        ruta.unlink(missing_ok=True)
        return
    if api not in APIS:
        raise ValueError("Elegí de qué API de DHL es la clave.")
    if not re.fullmatch(r"[A-Za-z0-9_\-]{8,128}", clave):
        raise ValueError("La clave de DHL tiene letras y números, sin espacios (es la «API Key» de My Apps).")
    datos = f"{api}:{clave}".encode("utf-8")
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
    """La respuesta de la API (cualquiera de las dos), reducida a lo que usa Importaciones."""
    if isinstance(respuesta, dict) and "shipments" in respuesta:
        return _resumir_unified(guia, respuesta)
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


# Unified no trae codigos de hito: solo statusCode (pre-transit, transit, delivered, failure) y el texto
# del evento. La etapa sale del texto y de si el evento paso en el pais de destino.
def _lugar(x: dict) -> tuple[str, str]:
    a = ((x or {}).get("location") or {}).get("address") or (x or {}).get("address") or {}
    return str(a.get("addressLocality") or ""), str(a.get("countryCode") or "").upper()


def _etapa_evento(codigo: str, texto: str, en_destino: bool) -> str | None:
    t = texto.lower()
    if codigo == "delivered" or (re.search(r"\bdelivered\b", t) and not re.search(r"\b(not|un)\s*delivered", t)):
        return "entregado"
    if "cancel" in t:
        return "cancelado"
    if "out for delivery" in t:
        return "liberado"
    if "custom" in t and re.search(r"clear|releas", t) and "export" not in t and (en_destino or "import" in t):
        return "liberado"
    if en_destino and re.search(r"arriv|broker|custom|import", t):
        return "llego"
    if codigo == "transit" or re.search(r"depart|picked|pick-?up|export|transit", t):
        return "en_viaje"
    return None


def _resumir_unified(guia: str, respuesta: dict) -> dict:
    envios = [x for x in respuesta.get("shipments") or [] if isinstance(x, dict)]
    s = next((x for x in envios if str(x.get("id") or "").upper() == guia.upper()), envios[0] if envios else {})
    origen, destino = _lugar(s.get("origin")), _lugar(s.get("destination"))
    pais_destino = destino[1] or "AR"
    eventos = []
    for e in s.get("events") or []:
        if not isinstance(e, dict):
            continue
        ciudad, pais = _lugar(e)
        texto = str(e.get("description") or e.get("status") or "")
        en_destino = pais == pais_destino or "destination" in texto.lower()
        eventos.append({"codigo": str(e.get("statusCode") or ""), "texto": texto, "fecha": _fecha(e.get("timestamp")),
                        "lugar": ", ".join(x for x in (ciudad, pais) if x),
                        "etapa": _etapa_evento(str(e.get("statusCode") or ""), texto, en_destino)})
    eventos.sort(key=lambda e: e["fecha"] or "")
    estado = s.get("status") or {}
    codigo = str(estado.get("statusCode") or "")
    etapas = [e["etapa"] for e in eventos if e["etapa"]]
    if codigo == "delivered":
        etapas.append("entregado")
    elif codigo == "transit":
        etapas.append("en_viaje")
    if "entregado" in etapas:
        etapa = "entregado"
    elif "cancelado" in etapas:
        etapa = "cancelado"
    else:
        etapa = max(etapas, key=ORDEN.index, default="preparando")
    llegada = next((e["fecha"] for e in eventos if e["etapa"] in ("llego", "liberado")), None)
    entrega = next((e["fecha"] for e in eventos if e["etapa"] == "entregado"), None) \
        or (_fecha(estado.get("timestamp")) if codigo == "delivered" else None)
    ciudad, pais = _lugar(estado)
    producto = (s.get("details") or {}).get("product") or {}
    return {
        "guia": guia, "ok": True, "etapa": etapa, "texto": TEXTOS[etapa],
        "modo": str(producto.get("productName") or ""),
        "origen": ", ".join(x for x in origen if x), "destino": ", ".join(x for x in destino if x),
        "llegada": llegada, "llegada_estimada": None if llegada else _fecha(s.get("estimatedTimeOfDelivery")),
        "entrega": entrega,
        "ultimo": {"texto": str(estado.get("description") or estado.get("status") or (eventos[-1]["texto"] if eventos else "")),
                   "fecha": _fecha(estado.get("timestamp")) or (eventos[-1]["fecha"] if eventos else None),
                   "lugar": ", ".join(x for x in (ciudad, pais) if x) or (eventos[-1]["lugar"] if eventos else "")},
        "eventos": [{k: e[k] for k in ("codigo", "texto", "fecha", "lugar")} for e in eventos[-12:]],
        "demorado": False,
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
    """Shipment Tracking v2 (DHL Global Forwarding)."""
    return _http(URL + "?" + urllib.parse.urlencode({"search-type": "housebill", "value": guia}), clave)


_ritmo = threading.Lock()
_ultimo_pedido = 0.0


def _pedir_unified(guia: str, clave: str) -> dict:
    """Shipment Tracking - Unified, respetando una consulta cada 5 segundos."""
    global _ultimo_pedido
    with _ritmo:
        espera = RITMO_UNIFIED - (time.monotonic() - _ultimo_pedido)
        if espera > 0:
            time.sleep(espera)
        try:
            return _http(URL_UNIFIED + "?" + urllib.parse.urlencode({"trackingNumber": guia, "service": "dgf"}), clave)
        finally:
            _ultimo_pedido = time.monotonic()


# Raiz de la cadena de api.dhl.com y api-eu.dhl.com (DHL Global TLS CA I7 -> GlobalSign Root R46).
# Windows no la trae instalada de entrada (la baja recien cuando un navegador la pide) y Python solo
# lee las que ya estan, asi que fallaba con CERTIFICATE_VERIFY_FAILED. Se suma a las de Windows.
# SHA-256: 4FA3126D8D3A11D1C4855A4F807CBAD6CF919D3A5A88B03BEA2C6372D93C40C9
_RAIZ_DHL = """-----BEGIN CERTIFICATE-----
MIIFWjCCA0KgAwIBAgISEdK7udcjGJ5AXwqdLdDfJWfRMA0GCSqGSIb3DQEBDAUA
MEYxCzAJBgNVBAYTAkJFMRkwFwYDVQQKExBHbG9iYWxTaWduIG52LXNhMRwwGgYD
VQQDExNHbG9iYWxTaWduIFJvb3QgUjQ2MB4XDTE5MDMyMDAwMDAwMFoXDTQ2MDMy
MDAwMDAwMFowRjELMAkGA1UEBhMCQkUxGTAXBgNVBAoTEEdsb2JhbFNpZ24gbnYt
c2ExHDAaBgNVBAMTE0dsb2JhbFNpZ24gUm9vdCBSNDYwggIiMA0GCSqGSIb3DQEB
AQUAA4ICDwAwggIKAoICAQCsrHQy6LNl5brtQyYdpokNRbopiLKkHWPd08EsCVeJ
OaFV6Wc0dwxu5FUdUiXSE2te4R2pt32JMl8Nnp8semNgQB+msLZ4j5lUlghYruQG
vGIFAha/r6gjA7aUD7xubMLL1aa7DOn2wQL7Id5m3RerdELv8HQvJfTqa1VbkNud
316HCkD7rRlr+/fKYIje2sGP1q7Vf9Q8g+7XFkyDRTNrJ9CG0Bwta/OrffGFqfUo
0q3v84RLHIf8E6M6cqJaESvWJ3En7YEtbWaBkoe0G1h6zD8K+kZPTXhc+CtI4wSE
y132tGqzZfxCnlEmIyDLPRT5ge1lFgBPGmSXZgjPjHvjK8Cd+RTyG/FWaha/LIWF
zXg4mutCagI0GIMXTpRW+LaCtfOW3T3zvn8gdz57GSNrLNRyc0NXfeD412lPFzYE
+cCQYDdF3uYM2HSNrpyibXRdQr4G9dlkbgIQrImwTDsHTUB+JMWKmIJ5jqSngiCN
I/onccnfxkF0oE32kRbcRoxfKWMxWXEM2G/CtjJ9++ZdU6Z+Ffy7dXxd7Pj2Fxzs
x2sZy/N78CsHpdlseVR2bJ0cpm4O6XkMqCNqo98bMDGfsVR7/mrLZqrcZdCinkqa
ByFrgY/bxFn63iLABJzjqls2k+g9vXqhnQt2sQvHnf3PmKgGwvgqo6GDoLclcqUC
4wIDAQABo0IwQDAOBgNVHQ8BAf8EBAMCAYYwDwYDVR0TAQH/BAUwAwEB/zAdBgNV
HQ4EFgQUA1yrc4GHqMywptWU4jaWSf8FmSwwDQYJKoZIhvcNAQEMBQADggIBAHx4
7PYCLLtbfpIrXTncvtgdokIzTfnvpCo7RGkerNlFo048p9gkUbJUHJNOxO97k4Vg
JuoJSOD1u8fpaNK7ajFxzHmuEajwmf3lH7wvqMxX63bEIaZHU1VNaL8FpO7XJqti
2kM3S+LGteWygxk6x9PbTZ4IevPuzz5i+6zoYMzRx6Fcg0XERczzF2sUyQQCPtIk
pnnpHs6i58FZFZ8d4kuaPp92CC1r2LpXFNqD6v6MVenQTqnMdzGxRBF6XLE+0xRF
FRhiJBPSy03OXIPBNvIQtQ6IbbjhVp+J3pZmOUdkLG5NrmJ7v2B0GbhWrJKsFjLt
rWhV/pi60zTe9Mlhww6G9kuEYO4Ne7UyWHmRVSyBQ7N0H3qqJZ4d16GLuc1CLgSk
ZoNNiTW2bKg2SnkheCLQQrzRQDGQob4Ez8pn7fXwgNNgyYMqIgXQBztSvwyeqiv5
u+YfjyW6hY0XHgL+XVAEV8/+LbzvXMAaq7afJMbfc2hIkCwU9D9SGuTSyxTDYWnP
4vkYxboznxSjBF25cfe1lNj2M8FawTSLfJvdkzrnE6JwYZ+vj+vYxXX4M2bUdGc6
N3ec592kD3ZDZopD8p/7DEJ4Y9HiD2971KE9dJeFt0g5QdYg/NA6s/rob8SKunE3
vouXsXgxT7PntgMTzlSdriVZzH81Xwj3QEUxeCp6
-----END CERTIFICATE-----
"""


def _contexto_ssl() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.load_verify_locations(cadata=_RAIZ_DHL)
    return ctx


def _http(url: str, clave: str) -> dict:
    pedido = urllib.request.Request(url, headers={"DHL-API-Key": clave, "Accept": "application/json",
                                                  "User-Agent": "HerramientaTango"})
    try:
        with urllib.request.urlopen(pedido, timeout=TIMEOUT, context=_contexto_ssl()) as r:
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
        api, clave = _leer()
        if not clave:
            return {"guia": guia, "ok": False, "error": "Falta la clave de DHL en Configuración."}
        try:
            respuesta, error = (pedir or (_pedir_unified if api == "unified" else _pedir))(guia, clave), None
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


def guardado(guia: str) -> dict | None:
    """Lo ultimo que se supo de la guia, sin consultar a DHL (None si nunca se consulto)."""
    with _lock:
        _cargar_cache()
        x = _cache.get(guia)
    return (x or {}).get("dato")


def seguimiento(carpetas: list[dict], forzar: bool = False, solo_guardado: bool = False) -> dict:
    """{id_carpeta: [estado de cada guia]} de las carpetas abiertas con guia (de Tango o cargada aca).
    cargadas: {id_carpeta: [guias]} cargadas en la Herramienta, para mostrarlas en la carpeta.
    solo_guardado: no consulta a DHL, usa lo ultimo que se supo (para no hacer esperar a nadie)."""
    cargadas = guias_cargadas()
    res = {"configurado": configurado(), "leyenda": LEYENDA, "carpetas": {}, "cargadas": cargadas}
    if not res["configurado"]:
        return res
    for c in carpetas:
        guias = list(dict.fromkeys(list(c.get("guias") or []) + cargadas.get(str(c.get("id")), [])))
        if c.get("cerrada") or c.get("sin_movimiento") or not guias:
            continue
        if solo_guardado:
            envios = [x for x in (guardado(g) for g in guias) if x]
            if envios:
                res["carpetas"][c["id"]] = envios
        else:
            res["carpetas"][c["id"]] = [consultar(g, forzar) for g in guias]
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
