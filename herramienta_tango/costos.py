"""
Costo de ingreso de cada carpeta de importacion: precio del proveedor + flete + derechos + gastos.

Reemplaza la planilla "Movimiento de inventarios". Por carpeta se cargan solo los
totales de los papeles del despacho; los productos, cantidades y precios vienen de Tango.

El costo que vale es EXACTAMENTE el de la planilla (columnas P a S):
  costo unitario = precio / FOB x CIF / FOB x (1 + derechos % + tasa %) x (CIF + gastos)
  (FOB y CIF los del despacho; lo comprado en lb pasa a kg multiplicando por 2,205)

Al lado se muestra como se veria sin el flete dos veces ni los derechos sobre los gastos
(lo que realmente se pago, repartido):
  FOB de cada renglon  = cantidad x precio del proveedor
  CIF                  = FOB + flete y seguro, repartido segun el FOB de cada renglon
  Derechos y tasa      = CIF del renglon x (derechos % de su posicion + tasa de estadistica %)
  Demas gastos         = Danzas, ANA, despacho... (los de pesos, divididos por la cotizacion),
                         repartidos segun el FOB de cada renglon
  Costo del renglon    = CIF + derechos y tasa + demas gastos
  Costo unitario       = costo del renglon / cantidad          (unidad de compra, ej. lb)
  Costo por u. stock   = costo unitario / equivalencia         (unidad de stock de Tango, ej. kg)

Si el FOB del despacho no coincide con lo que suman los productos (cargos de la factura, descuentos),
el CIF del despacho (FOB del despacho + flete y seguro) es el que se reparte segun el FOB de cada renglon.

Diferencias con esa planilla (que daba un 3-5 % mas): ahi el flete entraba dos veces
(CIF/FOB multiplicaba a un total que ya tenia el CIF) y los derechos se aplicaban tambien sobre
los gastos de despacho. Los derechos se cobran sobre el CIF.

Tambien se puede cargar el costo de un articulo directo, sin calcular la carpeta (como una fila de
la planilla de costos): queda en costos_directos.json y vale como un ingreso mas (el mas nuevo manda).

Se guarda en costos.json, en la Herramienta del servidor de Tango (como los recuentos): todas las
PCs ven lo mismo. Tango no se toca.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path

from . import config
from .precios import PedidoInvalido

LIBRA_KG = 0.45359237
LIBRA_PLANILLA = 2.205         # la planilla pasa de costo por lb a costo por kg multiplicando por esto
TASA_ESTADISTICA = 3.0
MAX_RENGLONES = 300
MAX_GASTOS = 30
MAX_TEXTO = 120
EPS = 1e-9
# Coeficiente (costo / precio del proveedor) que se marca para revisar
COEF_MINIMO = 1.0
COEF_MAXIMO = 2.5
MONEDAS = ("USD", "$")
# FOB del despacho contra lo que suman los productos: hasta 10 % son cargos de la factura o
# descuentos; mas, seguro falta (o sobra) un producto
DIFERENCIA_FOB = 0.10
_NOTA_FOB = re.compile(r"\s*Ahí el FOB decía ([\d,]+\.\d+) y los productos suman ([\d,]+\.\d+)\.")
PLANILLA = "Planilla de movimiento de inventarios"
NOTA_IMPORTADO = "Importado de la planilla de movimiento de inventarios."
CARGADO_A_MANO = "Cargado a mano"
UNIDADES_DIRECTO = ("kg", "lb", "un")
GASTOS_INICIALES = [{"concepto": "Danzas", "importe": None, "moneda": "USD"},
                    {"concepto": "ANA", "importe": None, "moneda": "USD"},
                    {"concepto": "Despacho y gastos", "importe": None, "moneda": "$"}]


def ruta_registro() -> Path:
    return config.CARPETA / "costos.json"


def codigo_sin_ceros(codigo) -> str:
    t = _txt(codigo)
    if re.fullmatch(r"\d+(\.0+)?", t):
        t = t.split(".")[0].lstrip("0") or "0"
    return t.upper()


def _txt(v, maximo: int = MAX_TEXTO) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return " ".join(str(v).split())[:maximo]


def _num(v, nombre: str, minimo: float | None = 0.0, vacio=None):
    if v is None or (isinstance(v, str) and not v.strip()):
        return vacio
    if isinstance(v, bool):
        raise PedidoInvalido(f"{nombre}: tiene que ser un número.")
    if isinstance(v, (int, float)):
        n = float(v)
    else:
        t = str(v).strip().replace(" ", "")
        if "," in t:                       # 1.234,56 -> 1234.56
            t = t.replace(".", "").replace(",", ".")
        try:
            n = float(t)
        except ValueError:
            raise PedidoInvalido(f"{nombre}: «{v}» no es un número.") from None
    if n != n or n in (float("inf"), float("-inf")):
        raise PedidoInvalido(f"{nombre}: no es un número válido.")
    if minimo is not None and n < minimo:
        raise PedidoInvalido(f"{nombre}: no puede ser negativo.")
    return n


def _fecha(v) -> str:
    t = _txt(v)[:10]
    if not t:
        return ""
    try:
        return datetime.strptime(t, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise PedidoInvalido("La fecha de ingreso tiene que tener el formato AAAA-MM-DD.") from None


def unidades(equivalencia: float, unidad: str = "") -> tuple[str, str]:
    """(unidad de compra, unidad de stock) para mostrar."""
    u = (unidad or "").strip().lower()
    if abs(equivalencia - LIBRA_KG) < 0.001 or u in ("lb", "lbs", "libra", "libras"):
        return "lb", "kg"
    if u in ("kg", "kgs", "kilo", "kilos"):
        return "kg", "kg"
    return u, u


# ------------------------------------------------------------------ validar lo que manda la pantalla
def limpiar(d: dict) -> dict:
    """Valida un calculo y lo deja con la forma que se guarda."""
    if not isinstance(d, dict):
        raise PedidoInvalido("Datos inválidos.")
    renglones = []
    for i, r in enumerate((d.get("renglones") or [])[:MAX_RENGLONES], 1):
        if not isinstance(r, dict):
            continue
        codigo, descripcion = _txt(r.get("codigo"), 30), _txt(r.get("descripcion"))
        cantidad = _num(r.get("cantidad"), f"Renglón {i}, cantidad", vacio=0.0)
        precio = _num(r.get("precio"), f"Renglón {i}, precio", vacio=0.0)
        if not codigo and not descripcion and not cantidad and not precio:
            continue
        eq = _num(r.get("equivalencia"), f"Renglón {i}, equivalencia", vacio=1.0) or 1.0
        x = {}
        # Por cuanto multiplico la planilla para pasar a unidad de stock (2,2025 o 2,205 segun la fila)
        factor = _num(r.get("factor_stock"), f"Renglón {i}, factor")
        if factor:
            x["factor_stock"] = factor
        renglones.append({**x, "codigo": codigo, "descripcion": descripcion, "unidad": _txt(r.get("unidad"), 10),
                          "cantidad": cantidad, "equivalencia": eq, "precio": precio,
                          "derechos": _num(r.get("derechos"), f"Renglón {i}, derechos %"),
                          "posicion": _txt(r.get("posicion"), 30)})
    if not renglones:
        raise PedidoInvalido("No hay ningún producto con cantidad y precio.")
    gastos = []
    for i, g in enumerate((d.get("gastos") or [])[:MAX_GASTOS], 1):
        if not isinstance(g, dict):
            continue
        concepto = _txt(g.get("concepto"), 60)
        importe = _num(g.get("importe"), f"Gasto «{concepto or i}»", minimo=None)
        if not concepto and importe is None:
            continue
        moneda = g.get("moneda") if g.get("moneda") in MONEDAS else "USD"
        gastos.append({"concepto": concepto or f"Gasto {i}", "importe": importe, "moneda": moneda})
    return {
        "carpeta": _txt(d.get("carpeta"), 30),           # ID_CARPETA de Tango ("" si no esta atada)
        "carpeta_corto": _txt(d.get("carpeta_corto"), 30),
        "referencia": _txt(d.get("referencia"), 60),     # folio, PO, despacho...
        "proveedor": _txt(d.get("proveedor")),
        "fecha": _fecha(d.get("fecha")),
        "cotizacion": _num(d.get("cotizacion"), "Cotización"),
        # El FOB que declara el despacho (casillero de la aduana). Si no coincide con lo que suman los
        # productos (cargos de la factura, descuentos), la diferencia se reparte entre ellos. None = el de los productos
        "fob_despacho": _num(d.get("fob_despacho"), "FOB del despacho") or None,
        "flete_seguro": _num(d.get("flete_seguro"), "Flete y seguro"),     # None = todavia no llego
        "tasa_estadistica": _num(d.get("tasa_estadistica"), "Tasa de estadística", vacio=TASA_ESTADISTICA),
        "gastos": gastos,
        "renglones": renglones,
        "nota": _txt(d.get("nota"), 300),
        # Los gastos llegan de a poco: hasta que se marca completo, el calculo no se usa como costo
        "completo": bool(d.get("completo")),
    }


def completo(r: dict) -> bool:
    """Los guardados antes de que existiera la marca ya estaban completos."""
    return r.get("completo", True) is not False


# ------------------------------------------------------------------ calculo
def calcular(d: dict) -> dict:
    """El calculo de una carpeta: costo de cada renglon y totales. d ya validado (limpiar)."""
    avisos = []
    renglones = d["renglones"]
    fob_total = sum(r["cantidad"] * r["precio"] for r in renglones)
    cot = d.get("cotizacion") or 0.0
    gastos_usd = 0.0
    en_pesos = 0.0
    for g in d["gastos"]:
        imp = g["importe"] or 0.0
        if g["moneda"] == "$":
            en_pesos += imp
            if cot > EPS:
                gastos_usd += imp / cot
        else:
            gastos_usd += imp
    if fob_total <= EPS:
        avisos.append("El FOB da cero: falta cantidad o precio.")
    flete = d.get("flete_seguro") or 0.0
    fob_despacho = d.get("fob_despacho") or None
    fob_base = fob_despacho if fob_despacho and fob_total > EPS else fob_total
    if fob_despacho and fob_total > EPS and abs(fob_despacho / fob_total - 1) > DIFERENCIA_FOB:
        avisos.append(f"El FOB del despacho ({fob_despacho:,.2f}) es {abs(fob_despacho / fob_total - 1):.0%} distinto "
                      f"de lo que suman los productos ({fob_total:,.2f}): revisar que estén todos.")
    cif_total = fob_base + flete
    tasa = d.get("tasa_estadistica")
    tasa = TASA_ESTADISTICA if tasa is None else tasa
    salida, total, total_real, derechos_total = [], 0.0, 0.0, 0.0
    for r in renglones:
        fob = r["cantidad"] * r["precio"]
        parte = fob / fob_total if fob_total > EPS else 0.0
        pct = r["derechos"]
        factor = 1 + ((pct or 0.0) + tasa) / 100
        eq = r["equivalencia"] or 1.0
        en_lb = abs(eq - LIBRA_KG) < 0.001
        con_cant = r["cantidad"] > EPS
        # Como la planilla (columnas P, Q, R y S): precio / FOB x CIF / FOB x (1 + derechos + tasa) x (CIF + gastos)
        unit = (r["precio"] / fob_base * cif_total / fob_base * factor * (cif_total + gastos_usd)
                if con_cant and fob_base > EPS else None)
        # Sin el flete dos veces ni derechos sobre los gastos: CIF + derechos sobre el CIF + gastos, repartidos
        cif = cif_total * parte
        derechos = cif * (factor - 1)
        gastos = gastos_usd * parte
        costo_real = cif + derechos + gastos
        unit_real = costo_real / r["cantidad"] if con_cant else None
        # lo comprado en lb pasa a kg: la planilla multiplica por 2,205 (en las filas viejas, 2,2025)
        f_stock = r.get("factor_stock")
        a_stock = ((lambda u: u * f_stock) if f_stock else (lambda u: u * LIBRA_PLANILLA) if en_lb
                   else (lambda u: u / eq))
        costo = unit * r["cantidad"] if unit is not None else 0.0
        compra, stock = unidades(eq, r["unidad"])
        # coeficiente sobre el costo por unidad de stock, como la columna U de la planilla
        coef = a_stock(unit) * eq / r["precio"] if unit is not None and r["precio"] > EPS else None
        x = {**r, "fob": round(fob, 2), "cif": round(cif, 2), "derechos_usd": round(derechos, 2),
             "gastos_usd": round(gastos, 2), "costo_total": round(costo, 2),
             "costo_unitario": round(unit, 4) if unit is not None else None,
             "costo_stock": round(a_stock(unit), 4) if unit is not None else None,
             "costo_total_real": round(costo_real, 2),
             "costo_unitario_real": round(unit_real, 4) if unit_real is not None else None,
             "costo_stock_real": round(a_stock(unit_real), 4) if unit_real is not None else None,
             "unidad_compra": compra, "unidad_stock": stock,
             "coeficiente": round(coef, 4) if coef is not None else None, "revisar": ""}
        if pct is None and r["cantidad"] > EPS:
            x["revisar"] = "Falta el % de derechos"
        elif coef is not None and not (COEF_MINIMO - 1e-6 <= coef <= COEF_MAXIMO):
            x["revisar"] = f"Coeficiente {coef:.2f}: revisar cantidad, unidad o precio"
        salida.append(x)
        total += costo
        total_real += costo_real
        derechos_total += derechos
    faltan = sum(1 for x in salida if x["revisar"] == "Falta el % de derechos")
    # Coeficiente muy distinto al del resto de la carpeta (como Metco 12C en la planilla: 3,10 contra 1,4)
    coefs = sorted(x["coeficiente"] for x in salida if x["coeficiente"])
    if len(coefs) >= 3:
        mediana = coefs[len(coefs) // 2]
        for x in salida:
            if x["coeficiente"] and not x["revisar"] and abs(x["coeficiente"] / mediana - 1) > 0.35:
                x["revisar"] = f"Coeficiente {x['coeficiente']:.2f}, muy distinto al resto ({mediana:.2f})"
    # Lo que todavia no se cargo (los gastos llegan de a poco)
    pendientes = []
    if d.get("flete_seguro") is None:
        pendientes.append("Flete y seguro")
    pendientes += [g["concepto"] for g in d["gastos"] if g["importe"] is None]
    if cot <= EPS and any(g["moneda"] == "$" for g in d["gastos"]):
        pendientes.append("Cotización")
    if faltan:
        pendientes.append(f"% de derechos ({faltan})")
    return {
        "renglones": salida,
        "pendientes": pendientes,
        "fob": round(fob_total, 2), "fob_despacho": round(fob_base, 2), "ajuste_fob": round(fob_base - fob_total, 2),
        "flete_seguro": round(flete, 2), "cif": round(cif_total, 2),
        "derechos": round(derechos_total, 2), "gastos": round(gastos_usd, 2), "gastos_pesos": round(en_pesos, 2),
        "total": round(total, 2),
        "coeficiente": round(total / fob_total, 4) if fob_total > EPS else None,
        # Como se veria sin el flete dos veces ni los derechos sobre los gastos (lo que se pago)
        "sin_doble": {"total": round(total_real, 2),
                      "coeficiente": round(total_real / fob_total, 4) if fob_total > EPS else None,
                      "diferencia": round(total_real - total, 2)},
        "avisos": avisos,
        "revisar": sum(1 for x in salida if x["revisar"]),
    }


# ------------------------------------------------------------------ registro (costos.json)
class Costos:
    def __init__(self, ruta: Path | None = None):
        self.ruta = ruta or ruta_registro()
        self.ruta_directos = self.ruta.with_name("costos_directos.json")
        self._lock = threading.Lock()

    def _leer(self) -> list[dict]:
        try:
            datos = json.loads(self.ruta.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        # Los importados no llevan el nombre de nadie: ni quien los subio ni de quien era la planilla.
        # Lo guardado por versiones anteriores se corrige una vez en el archivo.
        cambio = False
        for r in datos:
            if r.get("origen") != "excel":
                continue
            nota = re.sub(r"^Importado de la planilla de [^.]*\.", NOTA_IMPORTADO, r.get("nota") or "")
            if r.get("creado_por") != PLANILLA or nota != (r.get("nota") or ""):
                r["creado_por"], r["nota"], cambio = PLANILLA, nota, True
            # Antes el FOB del despacho quedaba solo en la nota (y la diferencia no se repartia)
            if "fob_despacho" not in r:
                r["fob_despacho"], cambio = None, True
                m = _NOTA_FOB.search(r["nota"])
                if m:
                    r["fob_despacho"] = float(m.group(1).replace(",", ""))
                    r["nota"] = _NOTA_FOB.sub("", r["nota"])
        if cambio:
            self._guardar(datos)
        return datos

    def _guardar(self, datos: list[dict]) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.ruta.with_suffix(".tmp")
        tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.ruta)

    @staticmethod
    def _resumen(r: dict) -> dict:
        c = calcular(r)
        return {k: r.get(k) for k in ("id", "carpeta", "carpeta_corto", "referencia", "proveedor", "fecha", "origen",
                                       "creado", "creado_por", "modificado", "modificado_por")} | {
            "productos": len(r["renglones"]), "fob": c["fob"], "total": c["total"], "coeficiente": c["coeficiente"],
            "revisar": c["revisar"], "avisos": len(c["avisos"]), "completo": completo(r), "pendientes": c["pendientes"]}

    def derechos_por_posicion(self) -> dict[str, float]:
        """Posicion arancelaria -> derechos % que se usaron la ultima vez (para proponerlos en un calculo nuevo)."""
        with self._lock:
            datos = self._leer()
        out: dict[str, tuple] = {}
        for r in datos:
            for x in r.get("renglones") or []:
                pos = re.sub(r"\D", "", x.get("posicion") or "")
                if pos and x.get("derechos") is not None:
                    clave = (r.get("fecha") or "", r.get("id") or 0)
                    if pos not in out or clave >= out[pos][0]:
                        out[pos] = (clave, x["derechos"])
        return {k: v[1] for k, v in out.items()}

    def todos(self) -> list[dict]:
        with self._lock:
            datos = self._leer()
        return sorted((self._resumen(r) for r in datos), key=lambda x: (x["fecha"] or "", x["id"]), reverse=True)

    def uno(self, id_calculo: int) -> dict:
        with self._lock:
            r = next((x for x in self._leer() if x["id"] == id_calculo), None)
        if not r:
            raise PedidoInvalido("Ese cálculo no existe.")
        return {**r, "calculo": calcular(r)}

    def guardar(self, d: dict, quien: str, origen: str = "manual") -> dict:
        limpio = limpiar(d)
        ahora = datetime.now().isoformat(timespec="seconds")
        id_calculo = d.get("id")
        with self._lock:
            datos = self._leer()
            if id_calculo not in (None, ""):
                r = next((x for x in datos if x["id"] == int(id_calculo)), None)
                if not r:
                    raise PedidoInvalido("Ese cálculo ya no existe (¿lo borraron?).")
                r.update(limpio, modificado=ahora, modificado_por=quien)
            else:
                r = {"id": max([x["id"] for x in datos] + [0]) + 1, **limpio, "origen": origen,
                     "creado": ahora, "creado_por": quien}
                datos.append(r)
            self._guardar(datos)
        return {**r, "calculo": calcular(r)}

    def borrar(self, id_calculo: int) -> dict:
        with self._lock:
            datos = self._leer()
            r = next((x for x in datos if x["id"] == id_calculo), None)
            if not r:
                raise PedidoInvalido("Ese cálculo no existe.")
            datos.remove(r)
            self._guardar(datos)
        return {"borrado": r.get("referencia") or r.get("carpeta_corto") or str(id_calculo)}

    def importar(self, borradores: list[dict], quien: str) -> dict:
        """Guarda los calculos leidos de la planilla. Los que ya estaban (misma referencia) se
        actualizan con lo que dice la planilla, salvo que alguien los haya modificado en la app."""
        with self._lock:
            ya = {x.get("referencia"): x for x in self._leer() if x.get("origen") == "excel"}
        nuevos, actualizados, repetidos, errores = [], 0, 0, []
        for b in borradores:
            previo = ya.get(b["referencia"])
            try:
                if previo is None:
                    nuevos.append(self.guardar(b, PLANILLA, origen="excel")["id"])
                elif previo.get("modificado"):
                    repetidos += 1
                else:
                    with self._lock:
                        datos = self._leer()
                        r = next((x for x in datos if x["id"] == previo["id"]), None)
                        if r is not None:
                            antes = {k: r.get(k) for k in ("carpeta", "carpeta_corto")}
                            r.update(limpiar(b))
                            r.update({k: v for k, v in antes.items() if v and not r.get(k)})
                            self._guardar(datos)
                    actualizados += 1
            except PedidoInvalido as e:
                errores.append(f"{b['referencia']}: {e}")
        return {"importados": len(nuevos), "actualizados": actualizados, "repetidos": repetidos, "errores": errores}

    # -------------------------------------------------------------- costos cargados a mano
    def _leer_directos(self) -> list[dict]:
        try:
            return json.loads(self.ruta_directos.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []

    def _guardar_directos(self, datos: list[dict]) -> None:
        self.ruta_directos.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.ruta_directos.with_suffix(".tmp")
        tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.ruta_directos)

    def directos(self) -> list[dict]:
        with self._lock:
            return self._leer_directos()

    def cargar_costo(self, d: dict, quien: str) -> dict:
        """El costo de un articulo sin calcular la carpeta. Con id, cambia uno cargado antes.
        Si el costo es por libra, se guarda por kilo (x 2,205, como la planilla)."""
        codigo = _txt(d.get("codigo"), 30)
        if not codigo:
            raise PedidoInvalido("Falta el código del artículo.")
        costo = _num(d.get("costo"), "Costo")
        if not costo or costo <= EPS:
            raise PedidoInvalido("Falta el costo (en USD, mayor que cero).")
        unidad = _txt(d.get("unidad"), 5).lower() or "un"
        if unidad not in UNIDADES_DIRECTO:
            raise PedidoInvalido("Unidad inválida: por kg, por lb o por unidad.")
        fecha = _fecha(d.get("fecha")) or datetime.now().date().isoformat()
        x = {"codigo": codigo, "descripcion": _txt(d.get("descripcion")),
             "costo_stock": round(costo * LIBRA_PLANILLA, 6) if unidad == "lb" else costo,
             "unidad_stock": "kg" if unidad == "lb" else unidad, "unidad_compra": unidad,
             "fecha": fecha, "carpeta_corto": _txt(d.get("carpeta"), 30), "proveedor": _txt(d.get("proveedor")),
             "nota": _txt(d.get("nota"), 300)}
        ahora = datetime.now().isoformat(timespec="seconds")
        id_directo = d.get("id")
        with self._lock:
            datos = self._leer_directos()
            if id_directo not in (None, ""):
                r = next((y for y in datos if y["id"] == int(id_directo)), None)
                if not r:
                    raise PedidoInvalido("Ese costo ya no existe (¿lo borraron?).")
                antes = r["costo_stock"]
                r.update(x, modificado=ahora, modificado_por=quien)
            else:
                antes = None
                r = {"id": max([y["id"] for y in datos] + [0]) + 1, **x, "creado": ahora, "creado_por": quien}
                datos.append(r)
            self._guardar_directos(datos)
        return {**r, "antes": antes}

    def borrar_costo(self, id_directo: int) -> dict:
        with self._lock:
            datos = self._leer_directos()
            r = next((y for y in datos if y["id"] == id_directo), None)
            if not r:
                raise PedidoInvalido("Ese costo no existe.")
            datos.remove(r)
            self._guardar_directos(datos)
        return r

    # -------------------------------------------------------------- para valorizar y para el inventario
    def costos_por_articulo(self) -> dict[str, list[dict]]:
        """codigo -> ingresos con costo (del mas nuevo al mas viejo): los calculos por carpeta y los
        costos cargados a mano. Con la misma fecha manda el que se cargo ultimo."""
        with self._lock:
            datos = self._leer()
            directos = self._leer_directos()
        por: dict[str, list[dict]] = {}
        # los codigos se juntan sin ceros adelante (0039812 = 39812), con el codigo del primero que aparece
        nombre: dict[str, str] = {}
        for r in datos:
            if not completo(r):
                continue                   # faltan gastos: sigue valiendo el costo del ingreso anterior
            for x in calcular(r)["renglones"]:
                if not x["codigo"] or x["costo_stock"] is None or x["cantidad"] <= EPS:
                    continue
                cod = nombre.setdefault(codigo_sin_ceros(x["codigo"]), x["codigo"])
                por.setdefault(cod, []).append({
                    "id": r["id"], "directo": None, "creado": r.get("creado") or "", "creado_por": r.get("creado_por") or "",
                    "carpeta": r.get("carpeta") or "", "carpeta_corto": r.get("carpeta_corto") or "",
                    "referencia": r.get("referencia") or "", "fecha": r.get("fecha") or "",
                    "proveedor": r.get("proveedor") or "", "costo_stock": x["costo_stock"],
                    "costo_stock_real": x["costo_stock_real"], "fob": x["fob"],
                    "costo_total": x["costo_total"], "costo_total_real": x["costo_total_real"],
                    "costo_unitario": x["costo_unitario"], "unidad_compra": x["unidad_compra"],
                    "unidad_stock": x["unidad_stock"], "cantidad_stock": x["cantidad"] * (x["equivalencia"] or 1.0),
                    "precio": x["precio"], "coeficiente": x["coeficiente"], "derechos": x["derechos"],
                    "descripcion": x["descripcion"]})
        for x in directos:
            cod = nombre.setdefault(codigo_sin_ceros(x["codigo"]), x["codigo"])
            por.setdefault(cod, []).append({
                "id": None, "directo": x["id"], "creado": x.get("modificado") or x.get("creado") or "",
                "creado_por": x.get("modificado_por") or x.get("creado_por") or "",
                "carpeta": "", "carpeta_corto": x.get("carpeta_corto") or "", "referencia": CARGADO_A_MANO,
                "fecha": x["fecha"], "proveedor": x.get("proveedor") or "", "nota": x.get("nota") or "",
                "costo_stock": x["costo_stock"], "costo_stock_real": x["costo_stock"], "fob": None,
                "costo_total": None, "costo_total_real": None, "costo_unitario": x["costo_stock"],
                "unidad_compra": x["unidad_compra"], "unidad_stock": x["unidad_stock"], "cantidad_stock": 0.0,
                "precio": None, "coeficiente": None, "derechos": None, "descripcion": x.get("descripcion") or ""})
        for v in por.values():
            v.sort(key=lambda y: (y["fecha"], y["creado"], y["id"] or 0), reverse=True)
        return por

    def vigentes(self) -> list[dict]:
        """El costo de cada articulo segun su ultimo ingreso (lo que hoy usa la planilla de inventario)."""
        salida = []
        for codigo, ingresos in self.costos_por_articulo().items():
            u = ingresos[0]
            salida.append({"codigo": codigo, **u, "ingresos": len(ingresos),
                           "anterior": ingresos[1]["costo_stock"] if len(ingresos) > 1 else None})
        return sorted(salida, key=lambda x: x["codigo"])


_registro: Costos | None = None
_registro_lock = threading.Lock()


def registro() -> Costos:
    """El registro de esta Herramienta (en el servidor de Tango es el que vale para todos)."""
    global _registro
    with _registro_lock:
        if _registro is None:
            _registro = Costos()
        return _registro


def para_valorizar(por_articulo: dict[str, list[dict]]) -> dict:
    """Lo que usa la valorizacion, con los codigos sin ceros adelante:
      ultimo / ultimo_real:   costo del ultimo ingreso de cada articulo (como la planilla / sin flete doble)
      ultimo_ref:             de que ingreso sale («carpeta 979» o la referencia)
      por_carpeta(_real):     costo por (carpeta, articulo); si llego en dos despachos, promedio por cantidad
      coef_carpeta:           carpeta -> (coeficiente, coeficiente sin flete doble): costo / FOB
      coef_tipico:            la mediana de los coeficientes de las carpetas (para estimar lo que no tiene costo)"""
    por_carpeta: dict[tuple[str, str], list[float]] = {}
    ultimo, ultimo_real, ultimo_ref = {}, {}, {}
    por_folder: dict[str, list[float]] = {}
    for codigo, ingresos in por_articulo.items():
        k = codigo_sin_ceros(codigo)
        u = ingresos[0]
        if k not in ultimo:
            ultimo[k] = u["costo_stock"]
            ultimo_real[k] = u.get("costo_stock_real") or u["costo_stock"]
            ultimo_ref[k] = f"carpeta {u['carpeta_corto']}" if u.get("carpeta_corto") else u.get("referencia") or ""
        for x in ingresos:
            if x["carpeta"]:
                s = por_carpeta.setdefault((x["carpeta"], k), [0.0, 0.0, 0.0])
                s[0] += x["costo_stock"] * x["cantidad_stock"]
                s[1] += (x.get("costo_stock_real") or x["costo_stock"]) * x["cantidad_stock"]
                s[2] += x["cantidad_stock"]
                if x.get("fob"):
                    f = por_folder.setdefault(x["carpeta"], [0.0, 0.0, 0.0])
                    f[0] += x.get("costo_total") or 0.0
                    f[1] += x.get("costo_total_real") or 0.0
                    f[2] += x["fob"]
    coef_carpeta = {c: (v[0] / v[2], v[1] / v[2]) for c, v in por_folder.items() if v[2] > EPS and v[0] > EPS}

    def mediana(xs):
        xs = sorted(xs)
        return (xs[len(xs) // 2] + xs[(len(xs) - 1) // 2]) / 2 if xs else None

    tipico = None
    if coef_carpeta:
        tipico = (mediana(v[0] for v in coef_carpeta.values()), mediana(v[1] for v in coef_carpeta.values()))
    return {"por_carpeta": {k: v[0] / v[2] for k, v in por_carpeta.items() if v[2] > EPS},
            "por_carpeta_real": {k: v[1] / v[2] for k, v in por_carpeta.items() if v[2] > EPS},
            "ultimo": ultimo, "ultimo_real": ultimo_real, "ultimo_ref": ultimo_ref,
            "coef_carpeta": coef_carpeta, "coef_tipico": tipico}


# ------------------------------------------------------------------ planilla de movimiento de inventarios
def _en_libras(f: list, tango: dict | None, cantidad: float) -> bool:
    """En la planilla la cantidad es un numero con formato «50 lb»: la unidad no queda escrita.
    Se deduce, en este orden: de la cantidad en Tango (los polvos se cargan en kg: 22,7 kg = 50 lb),
    de la formula de la planilla (a lo comprado en lb le divide el coeficiente por 2,2025) y de la
    descripcion («POWDER 5 lb»)."""
    if tango and cantidad > EPS:
        en_tango = tango.get("facturado") or tango.get("pedido") or 0
        if en_tango:
            r = en_tango / cantidad
            if abs(r - LIBRA_KG) < 0.02:
                return True
            if abs(r - 1) < 0.02:
                return False
    s, n, u = f[18], f[13], f[20]
    if all(isinstance(x, (int, float)) for x in (s, n, u)) and n * u > EPS:
        r = s / (n * u)
        if abs(r - 2.2025) < 0.05:
            return True
        if abs(r - 1) < 0.05:
            return False
    return bool(re.search(r"\d\s*lbs?\b", _txt(f[12]), re.I))


FACTORES_PLANILLA = (1.0, 2.2025, LIBRA_PLANILLA)


def _igualar_planilla(b: dict, costos_planilla: list) -> None:
    """Que cada renglon de exactamente lo que dice la columna S de la planilla: se toma el factor
    con que paso a unidad de stock (2,2025 o 2,205; a veces ninguno, a veces uno de mas) y, si
    aun asi no da (la formula apunta a otra carpeta), se deja anotado."""
    try:
        c = calcular(limpiar(b))
    except PedidoInvalido:
        return
    distintos = []
    for item, x, s in zip(b["renglones"], c["renglones"], costos_planilla):
        if not isinstance(s, (int, float)) or s <= 0 or not x["costo_unitario"]:
            continue
        r = s / x["costo_unitario"]
        f = next((f for f in FACTORES_PLANILLA if abs(r / f - 1) < 0.0005), None)
        if f is None:
            if abs(s - x["costo_stock"]) > 0.01:
                distintos.append(f"{x['codigo'] or x['descripcion'][:25]} daba {s:,.2f}")
            continue
        eq = item["equivalencia"] or 1.0
        en_lb = abs(eq - LIBRA_KG) < 0.001
        if f == 1.0 and not en_lb:
            continue                       # por unidad de compra: a stock se pasa con la equivalencia de Tango
        normal = LIBRA_PLANILLA if en_lb else 1 / eq
        if abs(f / normal - 1) > 1e-9:
            item["factor_stock"] = f
    if distintos:
        b["nota"] += " En la planilla " + "; ".join(distintos) + " (con otros totales)."


def desde_planilla(hojas: dict[str, list[list]], carpetas: list[dict], codigos_tango: list[str]) -> list[dict]:
    """Lee la hoja de altas de la planilla «Movimiento de inventarios»: un bloque por
    ingreso (encabezado «Item | Cant. | SAP», renglones y, en el ultimo, FOB, CIF, Danzas, ANA,
    Despacho y gastos y cotizacion). carpetas: las de Tango (importaciones), para atar cada bloque
    a su carpeta por el numero de la columna «Orden» y tomar de ahi las equivalencias."""
    hoja = next((h for n, h in hojas.items() if n.lower().startswith("altas")), None)
    if hoja is None:
        raise PedidoInvalido("La planilla no tiene una hoja «Altas …».")
    por_corto = {c.get("corto"): c for c in carpetas}
    codigos = {codigo_sin_ceros(c): c for c in codigos_tango}
    bloques, actual = [], []
    for fila in hoja[1:]:
        f = list(fila) + [None] * 31
        if _txt(f[9]).lower() == "item":
            actual = []
            continue
        if isinstance(f[13], (int, float)) and f[10] not in (None, ""):
            actual.append(f)
        if isinstance(f[21], (int, float)) and f[21] and actual:
            bloques.append((actual, f))
            actual = []
    salida = []
    for renglones, tot in bloques:
        folio = _txt(renglones[0][0])
        if not re.fullmatch(r"\d+(/\d+)?", folio):
            continue                       # «FACTURA», «xxx» y renglones sueltos: no son ingresos
        orden = _txt(renglones[0][1])
        num = re.sub(r"\D", "", orden)
        c = por_corto.get(num.lstrip("0")) if 3 <= len(num.lstrip("0")) <= 8 else None
        eq_tango = {codigo_sin_ceros(r["codigo"]): r for r in (c or {}).get("renglones", [])}
        saps = {codigo_sin_ceros(f[11]) for f in renglones if _txt(f[11])}
        if c and eq_tango and not saps & set(eq_tango):
            c, eq_tango = None, {}         # el numero coincide pero los productos no: no es esa carpeta
        items, usados = [], []
        for f in renglones:
            if isinstance(f[10], (int, float)):            # 4000
                cantidad, unidad = float(f[10]), ""
            else:                                           # "50 lb", "10 kg"
                m = re.match(r"([\d.,]+)\s*([a-zA-Z]*)", _txt(f[10]))
                if not m:
                    continue
                cantidad, unidad = _num(m.group(1), f"Folio {folio}, cantidad", vacio=0.0), m.group(2).lower()
            sap = f[11]
            sap_txt = _txt(sap)
            if sap_txt.lower() in ("lb", "lbs", "kg", "kgs"):
                unidad, sap_txt = unidad or sap_txt.lower(), ""
            k = codigo_sin_ceros(sap_txt) if sap_txt else ""
            codigo = codigos.get(k, sap_txt)
            # La unidad de la planilla manda: en Tango los polvos se cargan en kg (22,7 kg en vez
            # de 50 lb) y el stock es en kg, asi que lo comprado en lb se pasa a kg.
            t = eq_tango.get(k)
            if not unidad and _en_libras(f, t, cantidad):
                unidad = "lb"
            if unidad in ("lb", "lbs"):
                eq = LIBRA_KG
            elif unidad in ("kg", "kgs"):
                eq = 1.0
            else:
                eq = (t or {}).get("equivalencia") or 1.0
            items.append({"codigo": codigo, "descripcion": _txt(f[12]), "unidad": unidad, "cantidad": cantidad,
                          "equivalencia": eq, "precio": float(f[13]),
                          "derechos": float(f[19]) if isinstance(f[19], (int, float)) else None,
                          "posicion": _txt(f[5], 30)})
            usados.append(f)
        fob, cif = tot[21], tot[22] if isinstance(tot[22], (int, float)) else tot[21]
        cot = tot[28] if isinstance(tot[28], (int, float)) and tot[28] > 0 else None
        gastos = []
        for concepto, v in (("Danzas", tot[23]), ("ANA", tot[24]), ("Despacho y gastos", tot[25])):
            if isinstance(v, (int, float)) and v:
                gastos.append({"concepto": concepto, "importe": round(float(v), 2), "moneda": "USD"})
        fecha = renglones[0][3] if isinstance(renglones[0][3], (int, float)) else renglones[0][2]
        fecha_iso = (datetime(1899, 12, 30) + timedelta(days=float(fecha))).date().isoformat() if isinstance(fecha, (int, float)) else ""
        suma = sum(i["cantidad"] * i["precio"] for i in items)
        # el FOB del despacho, como lo usa la planilla (si es muy distinto, el calculo avisa)
        fob_despacho = round(float(fob), 2) if abs(suma - fob) > 0.5 else None
        nota = NOTA_IMPORTADO
        salida.append({
            "carpeta": (c or {}).get("id", ""), "carpeta_corto": (c or {}).get("corto", ""),
            "referencia": f"Folio {folio}" + (f" · {orden}" if orden else ""),
            "proveedor": (c or {}).get("proveedor") or _txt(renglones[0][6]),
            "fecha": fecha_iso, "cotizacion": cot,
            # FOB y CIF del despacho: el CIF es el que se reparte entre los productos
            "fob_despacho": fob_despacho,
            "flete_seguro": round(max(0.0, cif - fob), 2), "tasa_estadistica": TASA_ESTADISTICA,
            "gastos": gastos, "renglones": items, "nota": nota, "completo": True,
        })
        _igualar_planilla(salida[-1], [f[18] for f in usados])
    if not salida:
        raise PedidoInvalido("No encontré ingresos en la planilla (bloques con Item, Cant., SAP y el FOB al final).")
    return salida


# ------------------------------------------------------------------ Excel de costos (para el inventario)
def excel_vigentes(vigentes: list[dict]) -> bytes:
    from . import xlsx
    n, t = "numero", "texto"
    filas = []
    for v in vigentes:
        por_lb = v["costo_stock"] / LIBRA_PLANILLA if v["unidad_stock"] == "kg" and v["unidad_compra"] == "lb" else None
        filas.append([v["codigo"], v["descripcion"], v["costo_stock"], v["unidad_stock"], por_lb,
                      v["coeficiente"], v["derechos"], v["carpeta_corto"], v["referencia"], v["fecha"], v["proveedor"],
                      v["anterior"]])
    cols = [("SAP", t), ("Descripción", t), ("Costo USD por unidad de stock", n), ("Unidad", t), ("Costo USD x Lbs", n),
            ("Coeficiente", n), ("Derechos %", n), ("Carpeta", t), ("Ingreso", t), ("Fecha ingreso", t), ("Proveedor", t),
            ("Costo del ingreso anterior", n)]
    return xlsx.escribir_libro([("Costos vigentes", cols, filas)])


def excel_calculo(r: dict) -> bytes:
    from . import xlsx
    n, t = "numero", "texto"
    c = r["calculo"]
    resumen = [["Carpeta", r.get("carpeta_corto") or ""], ["Ingreso", r.get("referencia") or ""],
               ["Proveedor", r.get("proveedor") or ""], ["Fecha de ingreso", r.get("fecha") or ""],
               ["Cotización", r.get("cotizacion")], ["FOB de los productos USD", c["fob"]],
               ["FOB del despacho USD", c["fob_despacho"]], ["Flete y seguro USD", c["flete_seguro"]],
               ["CIF USD", c["cif"]], ["Derechos y tasa USD", c["derechos"]], ["Otros gastos USD", c["gastos"]],
               ["Costo total USD", c["total"]], ["Coeficiente", c["coeficiente"]],
               ["Sin flete doble ni derechos sobre gastos: costo total USD", c["sin_doble"]["total"]],
               ["Sin flete doble ni derechos sobre gastos: coeficiente", c["sin_doble"]["coeficiente"]],
               ["Sin flete doble ni derechos sobre gastos: diferencia USD", c["sin_doble"]["diferencia"]]]
    for g in r["gastos"]:
        resumen.append([f"  {g['concepto']} ({g['moneda']})", g["importe"]])
    cols = [("SAP", t), ("Descripción", t), ("Cantidad", n), ("Unidad", t), ("Precio USD", n), ("FOB USD", n),
            ("Derechos %", n), ("Costo total USD", n), ("Costo unitario USD", n), ("Costo por unidad de stock USD", n),
            ("Unidad de stock", t), ("Coeficiente", n),
            ("Sin flete doble ni derechos s/gastos: costo unitario USD", n),
            ("Sin flete doble ni derechos s/gastos: por unidad de stock USD", n), ("Revisar", t)]
    filas = [[x["codigo"], x["descripcion"], x["cantidad"], x["unidad_compra"], x["precio"], x["fob"], x["derechos"],
              x["costo_total"], x["costo_unitario"], x["costo_stock"], x["unidad_stock"], x["coeficiente"],
              x["costo_unitario_real"], x["costo_stock_real"], x["revisar"]] for x in c["renglones"]]
    return xlsx.escribir_libro([("Resumen", [("Concepto", t), ("Valor", n)], resumen), ("Productos", cols, filas)])
