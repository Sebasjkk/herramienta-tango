"""
Ajuste de stock manual: se eligen uno o mas articulos (y lotes), se escribe el stock real y sale la
planilla de "Ajustes de stock" para importar en Tango (Stock > Movimientos masivos > Ajustes de stock).

La API de Tango no deja grabar ajustes (401), asi que el camino es el mismo que el de los recuentos:
la diferencia real - Tango va como entrada o salida sobre la plantilla original de Tango
(recuentos.armar_planilla_ajuste). Como va la diferencia y no el saldo, si entre que se arma la
planilla y se importa sale un remito, el remito no se pisa.

Cada ajuste queda guardado en ajustes_stock.json, en la Herramienta del servidor de Tango (como los
recuentos): quien, cuando, cuanto decia Tango y cuanto se puso. Tango no cambia hasta que se importa.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

from . import config
from .precios import PedidoInvalido
from .recuentos import armar_planilla_ajuste, clave, ruta_plantilla

EPS = 0.0001
MAX_RENGLONES = 500
MAX_NOTA = 200


def ruta_registro() -> Path:
    return config.CARPETA / "ajustes_stock.json"


def _numero(v, nombre: str, negativo: bool = False) -> float:
    if v is None or (isinstance(v, str) and not v.strip()):
        raise PedidoInvalido(f"{nombre}: falta la cantidad.")
    if isinstance(v, bool):
        raise PedidoInvalido(f"{nombre}: la cantidad tiene que ser un número.")
    if isinstance(v, (int, float)):
        n = float(v)
    else:
        t = str(v).strip().replace(" ", "")
        if "," in t:                                    # 1.234,5 -> 1234.5
            t = t.replace(".", "").replace(",", ".")
        try:
            n = float(t)
        except ValueError:
            raise PedidoInvalido(f"{nombre}: «{v}» no es un número.") from None
    if n != n or n in (float("inf"), float("-inf")):
        raise PedidoInvalido(f"{nombre}: la cantidad no es válida.")
    if n < 0 and not negativo:
        raise PedidoInvalido(f"{nombre}: el stock real no puede ser negativo.")
    return round(n, 4)


def _txt(v, maximo: int) -> str:
    return " ".join(str(v or "").split())[:maximo]


def limpiar(renglones) -> list[dict]:
    """Valida lo que manda la pantalla. Devuelve solo los renglones con diferencia."""
    if not isinstance(renglones, list) or not renglones:
        raise PedidoInvalido("Agregá al menos un artículo.")
    if len(renglones) > MAX_RENGLONES:
        raise PedidoInvalido(f"Son demasiados renglones (máximo {MAX_RENGLONES}): partilo en dos ajustes.")
    vistos: dict[str, dict] = {}
    for r in renglones:
        if not isinstance(r, dict):
            raise PedidoInvalido("Datos inválidos.")
        codigo = _txt(r.get("codigo"), 30)
        if not codigo:
            raise PedidoInvalido("Hay un renglón sin artículo.")
        partida = _txt(r.get("partida"), 30)
        nombre = f"{codigo}" + (f" lote {partida}" if partida else "")
        real = _numero(r.get("real"), nombre)
        tango = _numero(r.get("tango") or 0, nombre, negativo=True)
        vistos[clave(codigo, partida)] = {      # si se repite, vale el ultimo
            "codigo": codigo, "partida": partida, "descripcion": _txt(r.get("descripcion"), 120),
            "unidad": _txt(r.get("unidad"), 10), "tango": tango, "real": real,
            "diferencia": round(real - tango, 4), "nueva": bool(r.get("nueva")),
        }
    filas = [x for x in vistos.values() if abs(x["diferencia"]) > EPS]
    if not filas:
        raise PedidoInvalido("El stock real es igual a lo que dice Tango: no hay nada que ajustar.")
    return sorted(filas, key=lambda x: (x["codigo"], x["partida"]))


class Ajustes:
    def __init__(self, ruta: Path | None = None):
        self.ruta = ruta or ruta_registro()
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

    def todos(self) -> list[dict]:
        with self._lock:
            datos = self._leer()
        return sorted(datos, key=lambda x: x["id"], reverse=True)

    def uno(self, id_ajuste: int) -> dict:
        with self._lock:
            r = next((x for x in self._leer() if x["id"] == id_ajuste), None)
        if not r:
            raise PedidoInvalido("Ese ajuste no existe.")
        return r

    def crear(self, renglones, nota: str, quien: str) -> dict:
        filas = limpiar(renglones)
        with self._lock:
            datos = self._leer()
            r = {"id": max([x["id"] for x in datos] + [0]) + 1, "creado": datetime.now().isoformat(timespec="seconds"),
                 "creado_por": quien, "deposito": "CENTRAL", "nota": _txt(nota, MAX_NOTA), "renglones": filas}
            datos.append(r)
            self._guardar(datos)
        return r

    def planilla(self, id_ajuste: int, plantilla: Path | None = None, partidas_despacho=frozenset()) -> bytes:
        plantilla = plantilla or ruta_plantilla()
        if not plantilla.exists():
            raise PedidoInvalido("Falta la plantilla de Ajustes de stock de Tango: cargala una vez desde esta pantalla.")
        return armar_planilla_ajuste(self.uno(id_ajuste)["renglones"], plantilla, partidas_despacho)


# ------------------------------------------------------------------ desde el inventario Excel
# El Inventario Metco tiene el stock real de cada articulo, pero no por partida. Se compara con el
# deposito Central de Tango (inventario.comparar, lo mismo que Stock > Comparar con inventario) y la
# pantalla decide: sin partidas o con un solo lote se ajusta directo; con varios lotes hay que repartir.
ESTADOS_EXCEL = ("Tango tiene más", "Tango tiene menos", "Revisar unidad", "No está en Tango", "Solo en Tango")


def desde_inventario(contenido: bytes, servicio, nombre_archivo: str = "") -> dict:
    """Lo que difiere entre el Excel y Tango (Central), una fila por articulo. Los que coinciden solo se cuentan."""
    from . import inventario
    try:
        r = inventario.comparar(contenido, servicio, nombre_archivo)
    except inventario.InventarioInvalido as e:
        raise PedidoInvalido(str(e)) from None
    filas = []
    for f in r["filas"]:
        if f["estado"] not in ESTADOS_EXCEL:
            continue
        if f["estado"] == "Solo en Tango" and abs(f["tango_central"] or 0) <= EPS:
            continue                       # solo tiene stock en otros depositos: no es de este ajuste
        filas.append({k: f[k] for k in ("estado", "tipo", "codigo_excel", "descripcion_excel", "cantidad_excel", "unidad_excel",
                                        "excel_en_unidad_tango", "codigo_tango", "descripcion_tango", "unidad_tango",
                                        "tango_central", "diferencia", "ubicacion", "notas")})
    res = r["resumen"]
    return {"resumen": {"archivo": (nombre_archivo or "")[:120], "saldos_tango": res["saldos_tango"],
                        "articulos_comparados": res["articulos_comparados"], "estados": res["estados"],
                        "cargado": datetime.now().isoformat(timespec="seconds")},
            "filas": filas}


_registro: Ajustes | None = None
_registro_lock = threading.Lock()


def registro() -> Ajustes:
    global _registro
    with _registro_lock:
        if _registro is None:
            _registro = Ajustes()
        return _registro
