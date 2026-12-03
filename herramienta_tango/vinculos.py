"""
Vinculos de remitos hechos a mano en la Herramienta (Tango no se toca):

- Factura: un remito que para Tango sigue "sin facturar" porque la factura se hizo sin elegirlo
  (la "posible factura"), u otra que se escribe a mano. Con eso deja de figurar como sin facturar.
- Pedido: un remito hecho sin pedido que en realidad corresponde a uno.
- No se factura: remitos que nunca se van a facturar (muestras, prestamos, garantias…): se hacen
  para que la mercaderia viaje con documentacion. Salen de "sin facturar" y van a su propio grupo.

Se guarda en vinculos_remitos.json, en la Herramienta del servidor de Tango (como los recuentos):
todas las PCs ven lo mismo. La clave es el numero del remito (solo digitos, sin ceros adelante).
"""

from __future__ import annotations

import json
import threading
import urllib.request
from datetime import datetime
from pathlib import Path

from . import config
from .precios import PedidoInvalido
from .tango.modelos import solo_digitos

MOTIVOS = ("Muestra", "Préstamo", "Garantía", "Reposición sin cargo", "Otro")
MAX_TEXTO = 120


def ruta_registro() -> Path:
    return config.CARPETA / "vinculos_remitos.json"


def clave(numero_remito: str) -> str:
    c = solo_digitos(numero_remito or "").lstrip("0")
    if not c:
        raise PedidoInvalido("Falta el número de remito.")
    return c


def _txt(v, maximo: int = MAX_TEXTO) -> str:
    return " ".join(str(v or "").split())[:maximo]


class Vinculos:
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
        with self._lock:
            return self._leer()

    def _cambiar(self, numero_remito: str, campo: str, valor, quien: str) -> dict:
        k = clave(numero_remito)
        with self._lock:
            datos = self._leer()
            v = datos.get(k) or {"remito": _txt(numero_remito, 30)}
            if valor is None:
                v.pop(campo, None)
            else:
                v[campo] = {**valor, "quien": quien, "cuando": datetime.now().isoformat(timespec="seconds")}
            if any(c in v for c in ("factura", "pedido", "no_factura")):
                datos[k] = v
            else:
                datos.pop(k, None)
            self._guardar(datos)
            return datos.get(k) or {}

    def factura(self, numero_remito: str, factura: dict | None, quien: str) -> dict:
        """Confirma con que factura se facturo el remito (None = quitar el vinculo)."""
        if factura is not None:
            if not isinstance(factura, dict):
                raise PedidoInvalido("Factura inválida.")
            numero = _txt(factura.get("numero"), 40)
            if not numero:
                raise PedidoInvalido("Escribí el número de la factura.")
            factura = {"numero": numero, "t_comp": _txt(factura.get("t_comp"), 5), "n_comp": _txt(factura.get("n_comp"), 20),
                       "fecha": _txt(factura.get("fecha"), 10)}
        return self._cambiar(numero_remito, "factura", factura, quien)

    def pedido(self, numero_remito: str, pedido: dict | None, quien: str) -> dict:
        """Une el remito a un pedido (None = quitar el vinculo)."""
        if pedido is not None:
            if not isinstance(pedido, dict) or not _txt(pedido.get("numero"), 30):
                raise PedidoInvalido("Elegí el pedido.")
            id_pedido = pedido.get("id")
            pedido = {"id": int(id_pedido) if str(id_pedido or "").isdigit() else None, "numero": _txt(pedido.get("numero"), 30),
                      "orden_compra": _txt(pedido.get("orden_compra"), 40)}
        return self._cambiar(numero_remito, "pedido", pedido, quien)

    def no_factura(self, numero_remito: str, motivo: str | None, nota: str, quien: str) -> dict:
        """Marca el remito como que no se factura (motivo vacio = quitar la marca)."""
        motivo = _txt(motivo, 40)
        if motivo and motivo not in MOTIVOS:
            raise PedidoInvalido("Motivo inválido.")
        valor = {"motivo": motivo, "nota": _txt(nota, 200)} if motivo else None
        return self._cambiar(numero_remito, "no_factura", valor, quien)


_registro: Vinculos | None = None
_registro_lock = threading.Lock()


def registro() -> Vinculos:
    global _registro
    with _registro_lock:
        if _registro is None:
            _registro = Vinculos()
        return _registro


def leer_todos() -> tuple[dict, str]:
    """Los vinculos, esten en esta PC o en la Herramienta del servidor de Tango. (vinculos, error)."""
    from . import base_tango
    if base_tango.es_servidor():
        return registro().todos(), ""
    destino = base_tango._servidor_tango()
    if not destino:
        return registro().todos(), ""
    try:
        with urllib.request.urlopen(f"http://{destino[0]}:{destino[1]}/api/vinculos", timeout=8) as r:
            return json.loads(r.read().decode("utf-8")).get("datos") or {}, ""
    except Exception as e:                       # sin el servidor, los remitos se ven igual, sin lo vinculado a mano
        return {}, f"No se pudieron leer los vínculos hechos en la Herramienta del servidor ({e})."


def con_remitos_vinculados(pedidos: list, hechos: dict | None = None) -> list:
    """Los pedidos pendientes (Ingresado o Aprobado) a los que se les vinculo a mano un remito pasan a
    Cumplido, con el remito en remito_vinculado (y el estado de Tango en estado_tango). Tango no cambia:
    asi el pedido deja de figurar como pendiente en la Herramienta (Pedidos, Inicio, Clientes, Faltantes)."""
    from dataclasses import replace
    if hechos is None:
        hechos, _ = leer_todos()
    por_id, por_numero = {}, {}
    for v in (hechos or {}).values():
        p = v.get("pedido") if isinstance(v, dict) else None
        if not p:
            continue
        dato = {"remito": v.get("remito", ""), "quien": p.get("quien", ""), "cuando": p.get("cuando", "")}
        if p.get("id") is not None:
            por_id[p["id"]] = dato
        n = solo_digitos(p.get("numero", "")).lstrip("0")
        if n:
            por_numero[n] = dato
    if not por_id and not por_numero:
        return pedidos
    salida = []
    for x in pedidos:
        dato = por_id.get(x.id) or por_numero.get(solo_digitos(x.numero).lstrip("0"))
        if dato and x.estado in (1, 2):
            x = replace(x, estado=3, estado_tango=x.estado, remito_vinculado=dato)
        salida.append(x)
    return salida


def aplicar(remito: dict, v: dict | None) -> dict:
    """Suma a un remito de remitos.vista lo vinculado a mano."""
    if not v:
        return remito
    r = dict(remito)
    if v.get("pedido") and not r["pedidos"]:
        p = v["pedido"]
        r["pedidos"] = [{"id": p.get("id"), "numero": p.get("numero", ""), "orden_compra": p.get("orden_compra", ""),
                         "estado": None, "manual": True, "quien": p.get("quien", "")}]
    if r.get("anulado"):
        return r
    if v.get("factura") and not r.get("facturas"):
        f = v["factura"]
        r["facturas"] = [{"numero": f["numero"], "t_comp": f.get("t_comp", ""), "n_comp": f.get("n_comp", ""),
                          "manual": True, "quien": f.get("quien", "")}]
        r["sin_facturar"] = False
        r["posibles_facturas"] = []
    if v.get("no_factura") and not r.get("facturas"):
        r["no_factura"] = {k: v["no_factura"].get(k, "") for k in ("motivo", "nota", "quien", "cuando")}
        r["sin_facturar"] = False
        r["posibles_facturas"] = []
    return r
