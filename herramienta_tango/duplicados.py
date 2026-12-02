"""
Articulos duplicados: el mismo producto dado de alta dos veces en Tango (03000200 y 3000200,
"Alambre de Zinc Z100 2.00mm" y "ZINC 2.00mm"). La pantalla busca los pares, muestra stock y precios de
cada uno, y el que no va mas se deshabilita por la API (proceso 87, Articulos):

  - Perfil = Inhabilitado (STA11.PERFIL = "N"): Tango no deja usarlo en pedidos, remitos ni facturas,
    pero queda todo su historial.
  - Descripcion con "NO USAR " adelante (Tango corta la descripcion a 30 caracteres).
  - Descripcion adicional = "USAR <codigo del que queda>", para que quien lo vea sepa cual va.

Antes de grabar se guarda el registro completo en duplicados.jsonl (en la Herramienta del servidor),
asi se puede volver a habilitar con la descripcion original. No se deshabilita un articulo con stock.

Como se buscan los pares (sin inhabilitados):
  - "codigo": el mismo codigo sin los ceros de adelante (03000200 = 3000200).
  - "descripcion": la misma descripcion sin mayusculas, acentos, espacios ni puntuacion.
"""

from __future__ import annotations

import json
import re
import threading
import unicodedata
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from . import config
from .precios import PedidoInvalido
from .tango import procesos

PERFIL_INHABILITADO = "N"
PREFIJO = "NO USAR "
LARGO_DESCRIPCION = 30
LARGO_ADICIONAL = 30
EPS = 0.0001


def ruta_registro() -> Path:
    return config.CARPETA / "duplicados.jsonl"


def _txt(v) -> str:
    return " ".join(str(v or "").split())


def clave_codigo(codigo: str) -> str:
    c = _txt(codigo).upper()
    return c.lstrip("0") or c


def clave_descripcion(descripcion: str) -> str:
    t = unicodedata.normalize("NFD", _txt(descripcion).lower())
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]", "", t)


def inhabilitado(perfil: str, descripcion: str = "") -> bool:
    return _txt(perfil).upper() == PERFIL_INHABILITADO or _txt(descripcion).upper().startswith(PREFIJO.strip())


def descripcion_no_usar(descripcion: str) -> str:
    d = _txt(descripcion)
    if d.upper().startswith(PREFIJO.strip()):
        return d[:LARGO_DESCRIPCION]
    return (PREFIJO + d)[:LARGO_DESCRIPCION]


def agrupar(articulos: list[dict]) -> list[dict]:
    """articulos: [{codigo, descripcion, perfil, ...}]. Devuelve los grupos de 2 o mas que parecen el
    mismo producto: {"motivos": [...], "articulos": [...]}. Los inhabilitados no cuentan."""
    activos = [a for a in articulos if a.get("codigo") and not inhabilitado(a.get("perfil", ""), a.get("descripcion", ""))]
    padre = list(range(len(activos)))

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    motivos: dict[tuple[int, int], set] = defaultdict(set)
    for motivo, clave in (("codigo", lambda a: clave_codigo(a["codigo"])),
                          ("descripcion", lambda a: clave_descripcion(a.get("descripcion", "")))):
        por_clave: dict[str, list[int]] = defaultdict(list)
        for i, a in enumerate(activos):
            k = clave(a)
            if len(k) >= 3:                 # descripciones vacias o de dos letras no son un duplicado
                por_clave[k].append(i)
        for idx in por_clave.values():
            for j in idx[1:]:
                padre[raiz(j)] = raiz(idx[0])
                motivos[(idx[0], j)].add(motivo)
    grupos: dict[int, list[int]] = defaultdict(list)
    for i in range(len(activos)):
        grupos[raiz(i)].append(i)
    salida = []
    for miembros in grupos.values():
        if len(miembros) < 2:
            continue
        ms = set()
        for (a, b), m in motivos.items():
            if raiz(a) == raiz(miembros[0]):
                ms |= m
        arts = sorted((activos[i] for i in miembros), key=lambda a: (clave_codigo(a["codigo"]), len(a["codigo"]), a["codigo"]))
        salida.append({"motivos": sorted(ms), "articulos": arts})
    return sorted(salida, key=lambda g: g["articulos"][0]["codigo"])


def buscar(servicio, forzar: bool = False) -> dict:
    articulos, momento = servicio.articulos(forzar)
    stock: dict[str, float] = defaultdict(float)
    try:
        saldos, _ = servicio.saldos_por_articulo(forzar)
        for s in saldos:
            stock[s.codigo_articulo] += s.saldo
    except Exception:                       # noqa: BLE001 - sin stock igual se pueden ver los pares
        stock = None
    precios: dict[str, set] = defaultdict(set)
    try:
        for p in servicio.precios(forzar)[0]:
            precios[p.codigo_articulo].add(p.lista)
    except Exception:                       # noqa: BLE001
        precios = None
    filas = [{"id": a.id, "codigo": a.codigo, "descripcion": a.descripcion, "perfil": a.perfil, "unidad": a.unidad,
              "stock": None if stock is None else round(stock.get(a.codigo, 0.0), 4),
              "listas": None if precios is None else sorted(precios.get(a.codigo, ()))}
             for a in articulos]
    grupos = agrupar(filas)
    return {"grupos": grupos, "articulos": len(articulos),
            "inhabilitados": sum(1 for a in articulos if inhabilitado(a.perfil, a.descripcion)),
            "deshabilitados": registro().ultimos()}, momento


class Registro:
    """duplicados.jsonl: una linea por articulo deshabilitado o vuelto a habilitar, con el registro original."""

    def __init__(self, ruta: Path | None = None):
        self.ruta = ruta or ruta_registro()
        self._lock = threading.Lock()

    def anotar(self, entrada: dict) -> None:
        with self._lock:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            with self.ruta.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entrada, ensure_ascii=False) + "\n")

    def todas(self) -> list[dict]:
        with self._lock:
            try:
                lineas = self.ruta.read_text(encoding="utf-8").splitlines()
            except FileNotFoundError:
                return []
        salida = []
        for linea in lineas:
            try:
                salida.append(json.loads(linea))
            except ValueError:
                continue
        return salida

    def ultimos(self, n: int = 100) -> list[dict]:
        """Los articulos que hoy estan deshabilitados desde la Herramienta (el ultimo movimiento de cada uno)."""
        ultimo: dict[int, dict] = {}
        for e in self.todas():
            ultimo[e["id"]] = e
        vigentes = [{k: e.get(k) for k in ("id", "codigo", "descripcion_original", "usar", "fecha", "quien")}
                    for e in ultimo.values() if e.get("accion") == "deshabilitar"]
        return sorted(vigentes, key=lambda e: e.get("fecha") or "", reverse=True)[:n]

    def original(self, id_articulo: int) -> dict | None:
        ultimo = None
        for e in self.todas():
            if e.get("id") == id_articulo:
                ultimo = e
        return ultimo if ultimo and ultimo.get("accion") == "deshabilitar" else None


def deshabilitar(servicio, id_articulo: int, codigo_usar: str, quien: str, registro_: Registro | None = None) -> dict:
    reg = registro_ or registro()
    cliente = servicio._cliente
    if not id_articulo:
        raise PedidoInvalido("Falta el artículo.")
    codigo_usar = _txt(codigo_usar)
    actual = cliente.obtener(procesos.ARTICULOS, id_articulo)
    if not actual:
        raise PedidoInvalido("Ese artículo ya no existe en Tango.")
    codigo = _txt(actual.get("COD_STA11"))
    if not codigo_usar:
        raise PedidoInvalido("Elegí cuál artículo queda.")
    if codigo_usar == codigo:
        raise PedidoInvalido("El artículo que queda no puede ser el mismo que se deshabilita.")
    if inhabilitado(actual.get("PERFIL"), actual.get("DESCRIPCIO")):
        raise PedidoInvalido(f"{codigo} ya está deshabilitado.")
    articulos, _ = servicio.articulos()
    bueno = next((a for a in articulos if a.codigo == codigo_usar), None)
    if not bueno:
        raise PedidoInvalido(f"No encuentro el artículo {codigo_usar} en Tango.")
    if inhabilitado(bueno.perfil, bueno.descripcion):
        raise PedidoInvalido(f"{codigo_usar} también está deshabilitado: elegí otro para que quede.")
    saldos, _ = servicio.saldos_por_articulo(True)
    stock = sum(s.saldo for s in saldos if s.codigo_articulo == codigo)
    if abs(stock) > EPS:
        cantidad = f"{round(stock, 2):g}".replace(".", ",")
        raise PedidoInvalido(f"{codigo} tiene stock ({cantidad}). Primero pasalo a {codigo_usar} con un ajuste "
                             "(salida en uno, entrada en el otro) y después deshabilitalo.")

    nuevo = dict(actual)
    nuevo["PERFIL"] = PERFIL_INHABILITADO
    nuevo["DESCRIPCIO"] = descripcion_no_usar(actual.get("DESCRIPCIO"))
    nuevo["DESC_ADIC"] = f"USAR {codigo_usar}"[:LARGO_ADICIONAL]
    entrada = {"accion": "deshabilitar", "fecha": datetime.now().isoformat(timespec="seconds"), "quien": quien,
               "id": id_articulo, "codigo": codigo, "usar": codigo_usar,
               "descripcion_original": _txt(actual.get("DESCRIPCIO")), "original": actual}
    cliente.actualizar(procesos.ARTICULOS, nuevo)
    servicio.olvidar("articulos")
    leido = cliente.obtener(procesos.ARTICULOS, id_articulo) or {}
    if _txt(leido.get("PERFIL")).upper() != PERFIL_INHABILITADO:
        reg.anotar({**entrada, "accion": "fallo", "leido_perfil": leido.get("PERFIL")})
        raise PedidoInvalido(f"Tango aceptó el cambio pero {codigo} no quedó inhabilitado (perfil «{leido.get('PERFIL')}»). "
                             "Revisalo en la ficha del artículo.")
    reg.anotar(entrada)
    return {"id": id_articulo, "codigo": codigo, "descripcion": _txt(leido.get("DESCRIPCIO")), "usar": codigo_usar,
            "descripcion_original": entrada["descripcion_original"]}


def habilitar(servicio, id_articulo: int, quien: str, registro_: Registro | None = None) -> dict:
    """Vuelve a habilitar un articulo deshabilitado desde la Herramienta: perfil, descripcion y descripcion
    adicional como estaban."""
    reg = registro_ or registro()
    cliente = servicio._cliente
    previo = reg.original(id_articulo)
    if not previo:
        raise PedidoInvalido("Ese artículo no se deshabilitó desde la Herramienta: habilitalo desde la ficha en Tango.")
    actual = cliente.obtener(procesos.ARTICULOS, id_articulo)
    if not actual:
        raise PedidoInvalido("Ese artículo ya no existe en Tango.")
    orig = previo.get("original") or {}
    nuevo = dict(actual)
    for k in ("PERFIL", "DESCRIPCIO", "DESC_ADIC"):
        nuevo[k] = orig.get(k)
    cliente.actualizar(procesos.ARTICULOS, nuevo)
    servicio.olvidar("articulos")
    reg.anotar({"accion": "habilitar", "fecha": datetime.now().isoformat(timespec="seconds"), "quien": quien,
                "id": id_articulo, "codigo": previo.get("codigo"), "descripcion_original": previo.get("descripcion_original")})
    return {"id": id_articulo, "codigo": previo.get("codigo"), "descripcion": _txt(orig.get("DESCRIPCIO"))}


_registro: Registro | None = None
_registro_lock = threading.Lock()


def registro() -> Registro:
    global _registro
    with _registro_lock:
        if _registro is None:
            _registro = Registro()
        return _registro
