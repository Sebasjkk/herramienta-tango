"""
Etiqueta para el cliente (rotulo): el nombre con el que se le presenta el producto al cliente
("N1 Polvo Base Niquel") y su peso neto ("1 kg."), en grande, para pegar en el envase.

El nombre no es la descripcion de Tango, asi que se escribe a mano la primera vez y queda
guardado por articulo en rotulos.json, en la Herramienta del servidor de Tango (como los
faltantes): desde cualquier PC se imprime igual. Tango no se toca.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

from . import config
from .precios import PedidoInvalido

UNIDADES = ("kg", "g", "l")
MAX_NOMBRE = 80
MAX_CODIGO = 40
MAX_PESO = 100000


def ruta_registro() -> Path:
    return config.CARPETA / "rotulos.json"


def limpiar(d: dict) -> dict:
    """Valida lo que llega de la pantalla. Devuelve {codigo, nombre, peso, unidad}."""
    codigo = str(d.get("codigo") or "").strip()
    nombre = " ".join(str(d.get("nombre") or "").split())
    if not codigo or len(codigo) > MAX_CODIGO:
        raise PedidoInvalido("Falta el código del artículo.")
    if not nombre:
        raise PedidoInvalido("Escribí el nombre que va en la etiqueta.")
    if len(nombre) > MAX_NOMBRE:
        raise PedidoInvalido(f"El nombre es muy largo (hasta {MAX_NOMBRE} letras).")
    try:
        peso = float(str(d.get("peso")).replace(",", "."))
    except (TypeError, ValueError):
        raise PedidoInvalido("El peso tiene que ser un número.") from None
    if not (0 < peso <= MAX_PESO):
        raise PedidoInvalido("El peso tiene que ser mayor que cero.")
    unidad = str(d.get("unidad") or "kg").strip().lower()
    if unidad not in UNIDADES:
        raise PedidoInvalido("Unidad desconocida: " + unidad)
    return {"codigo": codigo, "nombre": nombre, "peso": peso, "unidad": unidad}


class Rotulos:
    def __init__(self, ruta: Path | None = None):
        self.ruta = ruta or ruta_registro()
        self._lock = threading.Lock()

    def _leer(self) -> dict:
        try:
            return json.loads(self.ruta.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}

    def _guardar(self, datos: dict) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.ruta.with_suffix(".tmp")
        tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.ruta)

    def todos(self) -> dict:
        """{codigo: {nombre, peso, unidad, modificado, quien}}"""
        with self._lock:
            return self._leer()

    def guardar(self, d: dict, quien: str) -> dict:
        x = limpiar(d)
        codigo = x.pop("codigo")
        with self._lock:
            datos = self._leer()
            antes = datos.get(codigo)
            r = {**x, "modificado": datetime.now().isoformat(timespec="seconds"), "quien": quien}
            datos[codigo] = r
            self._guardar(datos)
        return {"codigo": codigo, **r, "antes": antes}

    def borrar(self, codigo: str) -> dict:
        codigo = str(codigo or "").strip()
        with self._lock:
            datos = self._leer()
            r = datos.pop(codigo, None)
            if r is None:
                raise PedidoInvalido("Ese artículo no tiene etiqueta guardada.")
            self._guardar(datos)
        return {"codigo": codigo, **r}


_registro: Rotulos | None = None
_registro_lock = threading.Lock()


def registro() -> Rotulos:
    global _registro
    with _registro_lock:
        if _registro is None:
            _registro = Rotulos()
        return _registro
