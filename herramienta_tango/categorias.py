"""
Grupo de cada articulo (Polvos, Alambres, Repuestos, Soldadura u Otros), para dividir Buscar articulo
como las hojas del inventario Excel (Inventario Metco: «Inv. Polvo», «Inv. Alambre», «Inv. Repuesto»,
«Inv. Soldadura»).

1. Si el articulo esta en el Excel, va al grupo de su hoja. El Excel se sube desde Buscar articulo y
   se vuelve a subir cuando cambia; se guarda solo codigo -> grupo en categorias.json, en la
   Herramienta del servidor de Tango (como los recuentos): todas las PCs ven lo mismo.
2. Si no esta, se deduce del codigo (los codigos viejos de Tango dicen que son: 1PAR repuesto,
   1PWD/1PWR polvo, 1WIR alambre), de la descripcion y de la unidad.
3. Lo que no se puede deducir va a Otros.

Solo lee Tango.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path

from . import config
from .precios import PedidoInvalido

POLVOS, ALAMBRES, REPUESTOS, SOLDADURA, OTROS = "Polvos", "Alambres", "Repuestos", "Soldadura", "Otros"
GRUPOS = (POLVOS, ALAMBRES, REPUESTOS, SOLDADURA, OTROS)

# hoja del Excel (sin «Inv.») -> grupo
_HOJAS = (("polv", POLVOS), ("alamb", ALAMBRES), ("repue", REPUESTOS), ("sold", SOLDADURA))

# codigos viejos de Tango: el prefijo dice que es
_PREFIJOS = ((re.compile(r"^\d?PAR"), REPUESTOS), (re.compile(r"^\d?PW"), POLVOS), (re.compile(r"^\d?WIR"), ALAMBRES),
             (re.compile(r"^WOKA"), SOLDADURA),
             # equipos de laboratorio (BAC, BIO) y articulos TUF: no son de metalizado
             (re.compile(r"^\d?(BAC|BIO)|^TUF"), OTROS))

_SOLDADURA = re.compile(r"woka\s*dur|soldadura|electrodo|\bmig\b|\btig\b")
_POLVO = re.compile(r"\bpolvo\b|powder|\bpwdr\b|\bpwd\b")
# alambre: la palabra, el calibre (14ga) o el diametro (1/8, 2.5 mm)
_ALAMBRE = re.compile(r"\balambre\b|\bwire\b(?!\s*(guide|tube|feed|tip|hose|liner))|\d\s*ga\b|\b\d/\d{1,2}\b|\d\s*mm\b")
_REPUESTO = re.compile(r"o-?ring|nozzle|boquilla|siphon|plug|gasket|valve|valvula|hose|manguera|kit\b|assy|assembly|"
                       r"package|\bpkg\b|insert|air cap|gauge|regulator|bracket|fitting|roll|tip\b|spare")
_MARCA_POLVO = re.compile(r"\b(metco|amdry|diamalloy|woka|sulzer)\b")
# la serie 8000 de Metco (y SM 8xxx) es alambre; tambien los metales sueltos que se venden en alambre
_METCO_ALAMBRE = re.compile(r"\b(metco|sm)\s*8\d{3}\b|metcoloy|sprab|\balam\b|\bzinc\b|\bmonel\b|alumin|copper|\bcobre\b|"
                            r"bronze|bronce|molibdeno|molybdenum")
_KILOS = {"KG", "KGR", "KGS", "LB", "LBS"}
_UNIDADES = {"UNI", "UN", "U", "C/U", "CU", "UNIDAD", "UNIDADES", "PZA", "PZ", "PAR", "JGO", "KIT", "***"}


def ruta_registro() -> Path:
    return config.CARPETA / "categorias.json"


def codigo_clave(codigo) -> str:
    """Como se comparan los codigos: sin espacios, en mayuscula y sin ceros adelante (1000125 = 01000125)."""
    if isinstance(codigo, float) and codigo == int(codigo):
        codigo = int(codigo)
    return re.sub(r"\s+", "", str(codigo or "")).upper().lstrip("0")


def grupo_de_hoja(tipo: str) -> str | None:
    t = (tipo or "").strip().lower()
    return next((g for k, g in _HOJAS if t.startswith(k)), None)


def por_reglas(codigo: str, descripcion: str = "", unidad: str = "") -> str:
    """Grupo de un articulo que no esta en el Excel. Lo que mas dice es la unidad: lo que va por unidad
    es repuesto; lo que va en kilos es polvo, alambre o soldadura."""
    c = re.sub(r"\s+", "", str(codigo or "")).upper()
    for patron, grupo in _PREFIJOS:
        if patron.match(c):
            return grupo
    d = " ".join(str(descripcion or "").lower().split())
    if _SOLDADURA.search(d):
        return SOLDADURA
    u = str(unidad or "").strip().upper()
    if u in _KILOS:
        if _ALAMBRE.search(d) or _METCO_ALAMBRE.search(d):
            return ALAMBRES
        return POLVOS            # en kilos, lo que no es alambre ni soldadura es polvo (o granalla, que va con polvos)
    if u in _UNIDADES:
        return REPUESTOS
    if _POLVO.search(d) and not _REPUESTO.search(d):
        return POLVOS
    if _REPUESTO.search(d):
        return REPUESTOS
    return OTROS


def desde_inventario(contenido: bytes) -> dict[str, str]:
    """codigo -> grupo, leido de las hojas «Inv. …» del Excel de inventario."""
    from . import inventario
    try:
        renglones, _ = inventario.leer_excel(contenido)
    except inventario.InventarioInvalido as e:
        raise PedidoInvalido(str(e)) from None
    mapa: dict[str, str] = {}
    for r in renglones:
        grupo = grupo_de_hoja(r["tipo"])
        k = codigo_clave(r["codigo"])
        if grupo and k:
            mapa.setdefault(k, grupo)        # si esta en dos hojas, vale la primera
    if not mapa:
        raise PedidoInvalido("No encontré códigos en las hojas de inventario (Inv. Polvo, Inv. Repuesto…).")
    return mapa


class Categorias:
    def __init__(self, ruta: Path | None = None):
        self.ruta = ruta or ruta_registro()
        self._lock = threading.Lock()

    def _leer(self) -> dict:
        try:
            return json.loads(self.ruta.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}

    def info(self) -> dict | None:
        """De cuando es el Excel cargado (None si todavia no se cargo)."""
        with self._lock:
            d = self._leer()
        if not d:
            return None
        return {k: d.get(k) for k in ("cargado", "cargado_por", "archivo")} | {"articulos": len(d.get("codigos") or {})}

    def cargar(self, contenido: bytes, nombre_archivo: str, quien: str) -> dict:
        mapa = desde_inventario(contenido)
        datos = {"cargado": datetime.now().isoformat(timespec="seconds"), "cargado_por": quien,
                 "archivo": (nombre_archivo or "")[:120], "codigos": mapa}
        with self._lock:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.ruta.with_suffix(".tmp")
            tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.ruta)
        cuenta = {g: 0 for g in GRUPOS}
        for g in mapa.values():
            cuenta[g] += 1
        return {"articulos": len(mapa), "por_grupo": {g: n for g, n in cuenta.items() if n}}

    def grupos(self, articulos) -> dict:
        """{codigo de Tango: grupo} para cada articulo (objetos con codigo, descripcion y unidad), y de
        donde salio cada uno."""
        with self._lock:
            excel = self._leer().get("codigos") or {}
        salida, del_excel = {}, 0
        for a in articulos:
            g = excel.get(codigo_clave(a.codigo))
            if g:
                del_excel += 1
            else:
                g = por_reglas(a.codigo, a.descripcion, a.unidad)
            salida[a.codigo] = g
        return {"grupos": salida, "del_excel": del_excel}


_registro: Categorias | None = None
_registro_lock = threading.Lock()


def registro() -> Categorias:
    global _registro
    with _registro_lock:
        if _registro is None:
            _registro = Categorias()
        return _registro
