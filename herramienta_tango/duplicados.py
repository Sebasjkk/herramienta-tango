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
import time
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from . import config, xls, xlsx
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


# ------------------------------------------------------------------ el Excel de inventario
# El Inventario Metco tiene el codigo (columna "SAP") en las hojas de inventario y en las de
# movimientos (Ingresos, Egresos). El codigo que aparece ahi es el que se usa: sirve para elegir
# cual de los duplicados queda. Cuando la celda es un numero se pierden los ceros de adelante
# (1000125 en lugar de 01000125): ese caso solo dice "es alguno de los que tienen ese numero".
def ruta_excel() -> Path:
    return config.CARPETA / "duplicados_excel.json"


def _norm_encabezado(v) -> str:
    t = unicodedata.normalize("NFD", str(v or "").lower())
    return re.sub(r"[^a-z]", "", "".join(ch for ch in t if not unicodedata.combining(ch)))


def _fecha_excel(v) -> str | None:
    """Numero de serie de Excel (o texto dd/mm/aaaa) -> AAAA-MM-DD; None si no parece una fecha de uso."""
    d = None
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 30000 < v < 80000:
        d = date(1899, 12, 30) + timedelta(days=int(v))
    elif isinstance(v, str):
        m = re.fullmatch(r"\s*(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\s*", v)
        if m:
            dia, mes, anio = int(m.group(1)), int(m.group(2)), int(m.group(3))
            try:
                d = date(anio + 2000 if anio < 100 else anio, mes, dia)
            except ValueError:
                d = None
    if not d or d.year < 2000 or d > date.today() + timedelta(days=366):
        return None
    return d.isoformat()


def _numero(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip().replace(".", "").replace(",", ".")) if "," in str(v) else float(str(v).strip())
    except ValueError:
        return None


def leer_excel(contenido: bytes) -> dict:
    """Por codigo (sin ceros adelante): como aparece escrito, en que hojas, movimientos y ultima fecha."""
    try:
        hojas = xls.leer(contenido) if xls.es_xls(contenido) else xlsx.leer(contenido)
    except (xls.XlsInvalido, xlsx.ExcelInvalido) as e:
        raise PedidoInvalido(str(e)) from None
    codigos: dict[str, dict] = {}
    for hoja, filas in hojas.items():
        nombre = hoja.strip()
        es_mov = bool(re.search(r"(?i)ingreso|egreso|movimiento", nombre))
        es_inv = nombre.lower().startswith("inv")
        # encabezado: la primera de las primeras filas con una columna "SAP"
        enc_i = next((i for i, f in enumerate(filas[:6]) if any(_norm_encabezado(c) == "sap" for c in f)), None)
        if enc_i is None:
            continue
        enc = [_norm_encabezado(c) for c in filas[enc_i]]
        c_sap = [i for i, h in enumerate(enc) if h == "sap"]
        c_fecha = [i for i, h in enumerate(enc) if h.startswith("fecha")]
        c_cant = next((i for i, h in enumerate(enc) if h == "cantidad"), None)
        c_desc = [i for i, h in enumerate(enc) if h.startswith("descripcion")]
        for f in filas[enc_i + 1:]:
            val = lambda i: f[i] if i is not None and i < len(f) else None
            for n_col, cs in enumerate(c_sap):
                v = val(cs)
                if isinstance(v, bool) or v in (None, ""):
                    continue
                if isinstance(v, float):
                    if v != int(v) or v <= 0:
                        continue
                    escrito, numero = str(int(v)), True
                else:
                    escrito, numero = _txt(v), False
                    if not re.fullmatch(r"[A-Za-z0-9._/\- ]{2,20}", escrito):     # "*", textos sueltos
                        continue
                clave = clave_codigo(escrito)
                x = codigos.setdefault(clave, {"escritos": [], "numero": False, "hojas": {}, "movimientos": 0,
                                               "ultima": None, "inventario": None, "descripcion": ""})
                if numero:
                    x["numero"] = True
                elif escrito not in x["escritos"]:
                    x["escritos"].append(escrito)
                x["hojas"][nombre] = x["hojas"].get(nombre, 0) + 1
                desc = c_desc[n_col] if n_col < len(c_desc) else (c_desc[0] if c_desc else None)
                if not x["descripcion"] and _txt(val(desc)):
                    x["descripcion"] = _txt(val(desc))[:60]
                if es_mov:
                    x["movimientos"] += 1
                    fechas = [d for d in (_fecha_excel(val(c)) for c in c_fecha) if d]
                    if fechas:
                        x["ultima"] = max([x["ultima"] or ""] + fechas)
                if es_inv and c_cant is not None:
                    cant = _numero(val(c_cant))
                    if cant is not None:
                        x["inventario"] = round((x["inventario"] or 0) + cant, 4)
    if not codigos:
        raise PedidoInvalido("No encontré códigos en el Excel: tiene que haber una columna «SAP» con el código del artículo.")
    return codigos


def guardar_excel(contenido: bytes, nombre: str, quien: str) -> dict:
    codigos = leer_excel(contenido)
    datos = {"nombre": _txt(nombre)[:120] or "Excel", "fecha": datetime.now().isoformat(timespec="seconds"),
             "quien": quien, "codigos": codigos}
    ruta = ruta_excel()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    tmp.replace(ruta)
    con_mov = sum(1 for x in codigos.values() if x["movimientos"])
    return {"nombre": datos["nombre"], "codigos": len(codigos), "con_movimientos": con_mov}


def quitar_excel() -> dict:
    try:
        ruta_excel().unlink()
    except FileNotFoundError:
        pass
    return {"ok": True}


def _leer_guardado() -> dict | None:
    try:
        return json.loads(ruta_excel().read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None


def en_excel(codigo: str, codigos: dict) -> dict | None:
    """Como aparece un codigo de Tango en el Excel. exacto: escrito igual (con sus ceros); si no, solo
    coincide el numero (el Excel lo tiene como numero o escrito con otros ceros)."""
    x = codigos.get(clave_codigo(codigo))
    if not x:
        return None
    exacto = _txt(codigo) in x["escritos"]     # como numero no cuenta: no se sabe con cuantos ceros era
    if not exacto and not x["numero"]:
        return None                            # en el Excel esta escrito con otros ceros: es otro codigo
    return {"exacto": exacto, "hojas": x["hojas"], "movimientos": x["movimientos"], "ultima": x["ultima"],
            "inventario": x["inventario"], "descripcion": x["descripcion"]}


def recomendar(grupo: list[dict]) -> str | None:
    """El que queda segun el Excel y la base de Tango; None si ninguno de los dos ayuda a decidir.
    Orden: escrito igual en el Excel > esta en el Excel > ultimo movimiento en el Excel > ultimo en Tango."""
    def clave(a):
        e = a.get("excel") or {}
        return (bool(e.get("exacto")), bool(e), e.get("ultima") or "", a.get("ultimo_tango") or "")
    orden = sorted(grupo, key=clave, reverse=True)
    if len(orden) < 2 or clave(orden[0]) == clave(orden[1]) or clave(orden[0]) == (False, False, "", ""):
        return None
    return orden[0]["codigo"]


def motivo_recomendado(a: dict, grupo: list[dict]) -> str:
    e = a.get("excel") or {}
    otros = [x for x in grupo if x is not a]
    if e.get("exacto") and not any((x.get("excel") or {}).get("exacto") for x in otros):
        return "es el que figura en el Excel"
    if e and not any(x.get("excel") for x in otros):
        return "es el que figura en el Excel"
    if e.get("ultima") and all((x.get("excel") or {}).get("ultima", "") < e["ultima"] for x in otros):
        return "tiene el último movimiento del Excel"
    return "tiene el último movimiento en Tango"


REINTENTO_BASE = 600          # segundos
_fallo_base: tuple[float, str] | None = None


HOJA_AJUSTE = "Inv. Duplicados"     # empieza con "Inv." para que el Ajuste de stock la lea como inventario


def excel_ajuste(grupos: list[dict], quedan: set[str]) -> tuple[bytes, int]:
    """Los que no quedan y tienen stock, con cantidad 0: se sube en Ajuste de stock (Subir Inventario Metco)
    y sale la planilla que los deja en 0. En cada grupo queda el codigo de `quedan`; si no hay, el recomendado."""
    filas = []
    for g in grupos:
        arts = g["articulos"]
        queda = next((a for a in arts if a["codigo"] in quedan), None) or \
            next((a for a in arts if a["codigo"] == g.get("recomendado")), None)
        if queda is None:
            continue
        for a in arts:
            if a is queda or a["stock"] is None or abs(a["stock"]) <= EPS:
                continue
            filas.append(["Duplicado", a["codigo"], a["descripcion"], 0, a["stock"], a.get("unidad") or "",
                          queda["codigo"], queda["descripcion"], queda["stock"]])
    if not filas:
        raise PedidoInvalido("No hay artículos con stock para sacar: en los grupos con uno que queda, los demás están en 0.")
    columnas = [("Tipo", "texto"), ("SAP", "texto"), ("Descripción", "texto"), ("Cantidad", "numero"),
                ("Stock en Tango", "numero"), ("Unidad Tango", "texto"), ("Queda", "texto"),
                ("Descripción del que queda", "texto"), ("Stock del que queda", "numero")]
    return xlsx.escribir_libro([(HOJA_AJUSTE, columnas, filas)]), len(filas)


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
    # Lo que dice el Excel cargado y la ultima vez que cada uno se movio en Tango (si se puede leer la base)
    guardado = _leer_guardado()
    codigos_excel = (guardado or {}).get("codigos") or {}
    ultimos, aviso_base = {}, None
    global _fallo_base
    if not forzar and _fallo_base and time.time() - _fallo_base[0] < REINTENTO_BASE:
        aviso_base = _fallo_base[1]     # fallo hace poco: no se vuelve a esperar a la base en cada consulta
    else:
        try:
            from . import base_tango
            ultimos = base_tango.ultimos_movimientos([a["codigo"] for g in grupos for a in g["articulos"]])
            _fallo_base = None
        except Exception as e:          # noqa: BLE001 - sin la base igual se decide con el Excel
            aviso_base = str(e)
            _fallo_base = (time.time(), aviso_base)
    for g in grupos:
        for a in g["articulos"]:
            a["excel"] = en_excel(a["codigo"], codigos_excel) if guardado else None
            u = ultimos.get(a["codigo"]) or {}
            a["ultimo_tango"], a["movimientos_tango"] = u.get("fecha"), u.get("cantidad")
        g["recomendado"] = recomendar(g["articulos"])
        if g["recomendado"]:
            elegido = next(a for a in g["articulos"] if a["codigo"] == g["recomendado"])
            g["por_que"] = motivo_recomendado(elegido, g["articulos"])
    excel = None
    if guardado:
        excel = {"nombre": guardado.get("nombre"), "fecha": guardado.get("fecha"), "quien": guardado.get("quien"),
                 "codigos": len(codigos_excel)}
    return {"grupos": grupos, "articulos": len(articulos),
            "inhabilitados": sum(1 for a in articulos if inhabilitado(a.perfil, a.descripcion)),
            "deshabilitados": registro().ultimos(), "excel": excel,
            "base_tango": aviso_base is None, "aviso_base": aviso_base}, momento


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
