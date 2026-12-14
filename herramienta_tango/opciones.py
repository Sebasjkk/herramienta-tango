"""
Opciones de la Herramienta que valen para todos los equipos (se guardan en el
servidor, en opciones.json de la carpeta del programa).
"""

from __future__ import annotations

import json
import threading

from . import config
from .robot_tango import ENCABEZADO, PLANTILLA

# Solo estas claves, con su valor por defecto
OPCIONES = {
    # Cerrar y eliminar pedidos por la API: requieren la "API de Transacciones Tango Ventas",
    # que la licencia de Sianco no incluye (eliminar 19/11/2026, cerrar 26/11/2026). Se activa si se compra.
    "pedidos_eliminar": False,
    # Robot que escribe la cotizacion en Tango (robot_tango.py): las teclas del encabezado (desde Talonario,
    # cargando el cliente) y de cada renglon, el separador decimal que espera Tango y la pausa entre renglones
    "robot_encabezado_teclas": ENCABEZADO,
    "robot_cotizacion_teclas": PLANTILLA,
    "robot_decimal": ".",
    "robot_pausa_ms": 500,
}

# Valores por defecto que se corrigieron (si alguien los guardo tal cual, se reemplazan por el nuevo)
VIEJOS_DEFECTOS = {
    # eran 5 Enter hasta el cliente: el quinto abria el buscador de clientes (14/12/2026)
    "robot_encabezado_teclas": {"{ENTER 5}{cliente}{ENTER}{AVISO}{ENTER 4}{observaciones}{ENTER}",
                                "{ENTER 5}{cliente}{ENTER}{AVISO}{ENTER 5}"},
    "robot_cotizacion_teclas": {"{codigo}{ENTER}{cantidad}{ENTER}{precio}{ENTER}{bonificacion}{ENTER}"},
}

_lock = threading.Lock()


def _ruta():
    return config.CARPETA / "opciones.json"


def leer() -> dict:
    try:
        guardadas = json.loads(_ruta().read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        guardadas = {}
    for k, viejos in VIEJOS_DEFECTOS.items():       # si se guardo el valor por defecto de antes, vale el nuevo
        if guardadas.get(k) in viejos:
            guardadas.pop(k)
    return {k: guardadas.get(k, v) for k, v in OPCIONES.items()}


def cambiar(clave: str, valor) -> dict:
    if clave not in OPCIONES:
        raise ValueError("Opción desconocida.")
    if not isinstance(valor, type(OPCIONES[clave])):
        raise ValueError("Valor inválido.")
    with _lock:
        actuales = leer()
        actuales[clave] = valor
        _ruta().parent.mkdir(parents=True, exist_ok=True)
        _ruta().write_text(json.dumps(actuales, indent=1), encoding="utf-8")
    return actuales
