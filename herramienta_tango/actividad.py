"""
Historial de actividad: lo que se hizo desde la Herramienta en cada seccion (Ventas, Precios, Stock,
Inventario, Importaciones), quien y cuando. Es para la gente, no el log tecnico (herramienta_tango.log).

Se guarda en actividad.jsonl, en la Herramienta del servidor de Tango (una linea por accion): todas las
PCs ven lo mismo. Si la accion se hace en otra PC (por ejemplo, un cambio de precio, que va directo a
Tango), esa PC le manda la linea al servidor en segundo plano; si el servidor no responde, la guarda en
su propio archivo para no perderla.
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.request
from datetime import datetime
from pathlib import Path

from . import config

log = logging.getLogger(__name__)

SECCIONES = {"ventas": "Ventas", "precios": "Precios", "stock": "Stock", "inventario": "Inventario",
             "importaciones": "Importaciones", "sistema": "Sistema"}
MAX_TEXTO = 300
MAX_LEER = 3000          # lineas del final del archivo que se leen para mostrar


def ruta_registro() -> Path:
    return config.CARPETA / "actividad.jsonl"


def _txt(v, maximo: int = MAX_TEXTO) -> str:
    return " ".join(str(v or "").split())[:maximo]


def entrada(seccion: str, accion: str, detalle: str = "", quien: str = "", enlace: str = "", error: bool = False,
            datos: dict | None = None) -> dict:
    e = {"fecha": datetime.now().isoformat(timespec="seconds"), "seccion": seccion if seccion in SECCIONES else "sistema",
         "accion": _txt(accion, 80), "detalle": _txt(detalle), "quien": _txt(quien, 80)}
    if enlace:
        e["enlace"] = _txt(enlace, 200)
    if error:
        e["error"] = True
    if datos:
        e["datos"] = datos
    return e


class Actividad:
    def __init__(self, ruta: Path | None = None):
        self.ruta = ruta or ruta_registro()
        self._lock = threading.Lock()

    def guardar(self, e: dict) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, open(self.ruta, "a", encoding="utf-8") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")

    def ultimas(self, seccion: str = "", limite: int = 400) -> list[dict]:
        """Lo mas nuevo primero; con seccion, solo esa."""
        if not self.ruta.exists():
            return []
        with self._lock:
            lineas = self.ruta.read_text(encoding="utf-8").splitlines()[-MAX_LEER:]
        salida = []
        for l in reversed(lineas):
            try:
                e = json.loads(l)
            except json.JSONDecodeError:
                continue
            if seccion and e.get("seccion") != seccion:
                continue
            salida.append(e)
            if len(salida) >= limite:
                break
        return salida


_registro: Actividad | None = None
_registro_lock = threading.Lock()


def registro() -> Actividad:
    global _registro
    with _registro_lock:
        if _registro is None:
            _registro = Actividad()
        return _registro


def anotar(seccion: str, accion: str, detalle: str = "", quien: str = "", enlace: str = "", error: bool = False,
           datos: dict | None = None) -> None:
    """Anota una accion. Nunca falla: el historial no puede frenar lo que se esta haciendo."""
    if _en_pruebas():
        return
    try:
        e = entrada(seccion, accion, detalle, quien, enlace, error, datos)
        from . import base_tango
        destino = None if base_tango.es_servidor() else base_tango._servidor_tango()
        if not destino:
            registro().guardar(e)
            return
        threading.Thread(target=_mandar, args=(destino, e), daemon=True).start()
    except Exception as ex:                       # pragma: no cover - solo por las dudas
        log.warning(f"Historial: no se pudo anotar «{accion}»: {ex}")


def _en_pruebas() -> bool:
    """Las pruebas automaticas no anotan nada (ni en la carpeta del programa ni en el servidor de la oficina),
    salvo las del propio historial, que lo piden con HERRAMIENTA_TANGO_HISTORIAL=1."""
    import os
    import sys
    return "unittest" in sys.modules and os.environ.get("HERRAMIENTA_TANGO_HISTORIAL") != "1"


def _mandar(destino: tuple[str, int], e: dict) -> None:
    try:
        pedido = urllib.request.Request(f"http://{destino[0]}:{destino[1]}/api/actividad/anotar",
                                        data=json.dumps({"entrada": e}).encode("utf-8"),
                                        headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(pedido, timeout=10):
            pass
    except Exception as ex:
        log.warning(f"Historial: el servidor no respondió, queda anotado en esta PC: {ex}")
        registro().guardar(e)


def recibir(e: dict) -> None:
    """Una linea que manda otra PC: se valida la forma y se guarda."""
    if not isinstance(e, dict) or not e.get("accion"):
        raise ValueError("Entrada inválida.")
    limpia = entrada(str(e.get("seccion") or ""), e.get("accion"), e.get("detalle"), e.get("quien"), e.get("enlace") or "",
                     bool(e.get("error")), e.get("datos") if isinstance(e.get("datos"), dict) else None)
    limpia["fecha"] = _txt(e.get("fecha"), 19) or limpia["fecha"]
    registro().guardar(limpia)
