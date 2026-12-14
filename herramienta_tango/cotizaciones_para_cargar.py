"""
Cotizaciones para cargar en Tango.

A veces una cotizacion se arma por fuera de Tango (la hace el vendedor) y otra persona la carga
despues en Tango. Tango no deja crear cotizaciones por la API con la licencia de Sianco ("Su licencia
no incluye el uso del API de Transacciones Tango Ventas", el mismo limite que los pedidos), asi que la
Herramienta:

  1. guarda la cotizacion (cliente, renglones con precio y bonificacion, moneda, vigencia, notas) en
     cotizaciones_para_cargar.json de la carpeta del programa, a la vista de todos los equipos;
  2. quien la carga en Tango la ve armada, con los codigos listos para copiar;
  3. al terminar la marca como cargada, con el numero que le dio Tango (BA...).

Los precios no se calculan: son los que puso quien la armo. La lista del cliente solo se muestra
como referencia en el formulario.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import date, datetime
from pathlib import Path

from . import config
from .precios import PedidoInvalido
from .tango import TangoError

MAX_RENGLONES = 60
MAX_NOTAS = 1000
MAX_TEXTO = 120
MONEDAS = ("$", "US$")
PARA_CARGAR, CARGADA = "para_cargar", "cargada"


def ruta_registro() -> Path:
    return config.CARPETA / "cotizaciones_para_cargar.json"


def _txt(v, largo: int = MAX_TEXTO) -> str:
    return " ".join(str(v or "").split())[:largo]


def _numero(v, que: str, minimo: float = 0.0, maximo: float = 1e12, cero: bool = True) -> float:
    try:
        n = float(str(v).replace(",", ".")) if v not in (None, "") else 0.0
    except ValueError:
        raise PedidoInvalido(f"{que}: tiene que ser un número.") from None
    if n < minimo or n > maximo or (not cero and n == 0):
        raise PedidoInvalido(f"{que}: fuera de rango.")
    return n


class RegistroParaCargar:
    """Las cotizaciones en un JSON (lista); se reescribe entero con un archivo temporal."""

    def __init__(self, ruta: Path):
        self.ruta = ruta
        self._lock = threading.Lock()

    def _leer(self) -> list[dict]:
        try:
            return json.loads(self.ruta.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []

    def _guardar(self, datos: list[dict]) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.ruta.with_suffix(".tmp")
        tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.ruta)

    def todas(self) -> list[dict]:
        with self._lock:
            return sorted(self._leer(), key=lambda c: c["id"], reverse=True)

    def cambiar(self, id_: int | None, cambio) -> dict:
        """cambio(lista, actual) -> la cotizacion que queda (None = borrarla). id None = nueva."""
        with self._lock:
            datos = self._leer()
            actual = next((c for c in datos if c["id"] == id_), None) if id_ is not None else None
            if id_ is not None and actual is None:
                raise PedidoInvalido("Esa cotización ya no está: puede que alguien la haya borrado.")
            nueva = cambio(datos, actual)
            resto = [c for c in datos if c is not actual]
            if nueva is not None:
                if actual is None:
                    nueva["id"] = max([c["id"] for c in datos] + [0]) + 1
                resto.append(nueva)
            self._guardar(resto)
            return nueva if nueva is not None else actual


class CotizacionesParaCargar:
    def __init__(self, servicio, registro: RegistroParaCargar | None = None):
        self._servicio = servicio
        self.registro = registro or RegistroParaCargar(ruta_registro())

    def todas(self) -> list[dict]:
        return self.registro.todas()

    # -------------------------------------------------------------- validar
    def _limpiar(self, datos: dict) -> dict:
        if not isinstance(datos, dict):
            raise PedidoInvalido("Faltan los datos de la cotización.")
        cli = datos.get("cliente") if isinstance(datos.get("cliente"), dict) else {}
        codigo, nombre = _txt(cli.get("codigo"), 20).upper(), _txt(cli.get("nombre"))
        if codigo:
            try:
                c = next((x for x in self._servicio.clientes()[0] if x.codigo.upper() == codigo), None)
            except TangoError:
                c = None      # sin Tango igual se guarda: el codigo lo eligio de la lista
                nombre = nombre or codigo
            else:
                if not c:
                    raise PedidoInvalido(f"No encuentro el cliente {codigo} en Tango.")
                nombre = c.razon_social or codigo
        if not nombre:
            raise PedidoInvalido("Elegí el cliente (o escribí el nombre si todavía no está en Tango).")

        moneda = datos.get("moneda") or "$"
        if moneda not in MONEDAS:
            raise PedidoInvalido("La moneda es pesos o dólares.")
        vigencia = _txt(datos.get("vigencia"), 10) or None
        if vigencia:
            try:
                date.fromisoformat(vigencia)
            except ValueError:
                raise PedidoInvalido("La vigencia no es una fecha válida.") from None

        renglones = datos.get("renglones")
        if not isinstance(renglones, list) or not renglones:
            raise PedidoInvalido("Agregá al menos un artículo.")
        if len(renglones) > MAX_RENGLONES:
            raise PedidoInvalido(f"Una cotización puede tener hasta {MAX_RENGLONES} renglones.")
        try:
            articulos = {a.codigo.upper(): a for a in self._servicio.articulos()[0]}
        except TangoError:
            articulos = None
        salida = []
        for i, r in enumerate(renglones, 1):
            if not isinstance(r, dict):
                raise PedidoInvalido("Pedido inválido.")
            cod, desc = _txt(r.get("codigo"), 20).upper(), _txt(r.get("descripcion"), 200)
            if cod and articulos is not None:
                a = articulos.get(cod)
                if not a:
                    raise PedidoInvalido(f"Renglón {i}: el artículo {cod} no está en Tango.")
                desc = desc or a.descripcion
            if not cod and not desc:
                raise PedidoInvalido(f"Renglón {i}: elegí el artículo o escribí qué es.")
            cantidad = _numero(r.get("cantidad"), f"Renglón {i}, cantidad", 0, 1e9, cero=False)
            precio = _numero(r.get("precio"), f"Renglón {i}, precio", 0)
            bonif = _numero(r.get("bonificacion"), f"Renglón {i}, bonificación (%)", 0, 100)
            importe = round(cantidad * precio * (1 - bonif / 100), 2)
            salida.append({"codigo": cod, "descripcion": desc, "cantidad": round(cantidad, 4), "precio": round(precio, 4),
                           "bonificacion": round(bonif, 2), "importe": importe, "nota": _txt(r.get("nota"), 200)})
        return {"cliente": {"codigo": codigo, "nombre": nombre}, "moneda": moneda, "vigencia": vigencia,
                "orden_compra": _txt(datos.get("orden_compra"), 40),
                "observaciones": _txt(datos.get("observaciones"), MAX_TEXTO),     # van al campo Observaciones de Tango
                "notas": str(datos.get("notas") or "").strip()[:MAX_NOTAS],
                "renglones": salida, "total": round(sum(r["importe"] for r in salida), 2)}

    # -------------------------------------------------------------- acciones
    def guardar(self, id_: int | None, datos: dict, quien: str) -> dict:
        limpio = self._limpiar(datos)
        ahora = datetime.now().isoformat(timespec="seconds")

        def cambio(_, actual):
            if actual is None:
                return {**limpio, "estado": PARA_CARGAR, "creada": ahora, "creada_por": quien}
            if actual["estado"] != PARA_CARGAR:
                raise PedidoInvalido("Esa cotización ya se cargó en Tango: los cambios se hacen allá.")
            return {**actual, **limpio, "modificada": ahora, "modificada_por": quien}
        return self.registro.cambiar(id_, cambio)

    def marcar_cargada(self, id_: int, numero: str, id_tango: int | None, quien: str) -> dict:
        numero = _txt(numero, 20).upper()
        if numero and not re.fullmatch(r"[A-Z0-9 -]+", numero):
            raise PedidoInvalido("El número de Tango tiene caracteres raros.")
        ahora = datetime.now().isoformat(timespec="seconds")

        def cambio(_, actual):
            if actual["estado"] == CARGADA:
                raise PedidoInvalido("Esa cotización ya está marcada como cargada.")
            return {**actual, "estado": CARGADA, "cargada": ahora, "cargada_por": quien,
                    "numero_tango": numero, "id_tango": id_tango}
        return self.registro.cambiar(id_, cambio)

    def reabrir(self, id_: int, quien: str) -> dict:
        def cambio(_, actual):
            nueva = {k: v for k, v in actual.items() if k not in ("cargada", "cargada_por", "numero_tango", "id_tango")}
            return {**nueva, "estado": PARA_CARGAR, "modificada": datetime.now().isoformat(timespec="seconds"),
                    "modificada_por": quien}
        return self.registro.cambiar(id_, cambio)

    def borrar(self, id_: int, quien: str) -> dict:
        return self.registro.cambiar(id_, lambda _, actual: None)
