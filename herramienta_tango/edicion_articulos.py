"""
Modificar y dar de alta articulos (proceso 87) desde la Herramienta.

Modificar: igual que los clientes (edicion_clientes.py): se lee la ficha con GetById, se cambian solo
los campos elegidos, se manda entera con Update y se relee para confirmar.

Alta: como "copiar" en Tango. Se parte de la ficha de un articulo parecido (el modelo) y se copia su
configuracion (impuestos, unidades, partidas, perfil, cuentas...), cambiando codigo, descripcion y lo
cargado en el formulario. No se copian precios (GVA17), proveedores (CPA15) ni el resto de las listas
propias del modelo; la unidad de compra si, sin sus ID.

Probado contra el Tango de Sianco el 08/12/2026:
- Tango exige ID_GVA125 e ID_CPA14_COD_IVA_CO al crear; los articulos viejos (2009) no tienen el segundo,
  asi que como modelo sirve uno cargado en los ultimos años.
- Largos: DESCRIPCIO 50, DESC_ADIC 20, SINONIMO 15, COD_BARRA 40; codigo hasta 15 (el mas largo que hay).
- No se ofrecen porque Tango los rechaza con esta licencia o usuario: % de comision ("no disponible para el
  modulo de Ventas"), % de bonificacion (idem) y "Es remitible" ("no posee permiso"). El perfil tampoco:
  pasar a Venta choca con la unidad de compra, e inhabilitar ya se hace desde Duplicados con sus controles.
  IVA y partidas no se tocan: tienen efecto fiscal y de stock.
La ficha anterior queda en cambios_articulos.jsonl.
"""

from __future__ import annotations

import threading
from datetime import date

from . import config
from .duplicados import clave_codigo
from .edicion_clientes import _txt, _valor
from .precios import PedidoInvalido, RegistroCambios
from .tango import TangoError, procesos

LARGO_CODIGO = 15

# (campo, etiqueta, largo maximo / (minimo, maximo), tipo, solapa)
CAMPOS = (
    ("DESCRIPCIO", "Descripción", 50, "texto", "Principal"),
    ("DESC_ADIC", "Descripción adicional", 20, "texto", "Principal"),
    ("SINONIMO", "Sinónimo", 15, "texto", "Principal"),
    ("COD_BARRA", "Código de barras", 40, "texto", "Principal"),
    ("STOCK_MINI", "Stock mínimo", (0, None), "numero", "Stock"),
    ("STOCK_MAXI", "Stock máximo", (0, None), "numero", "Stock"),
    ("PTO_PEDIDO", "Punto de pedido", (0, None), "numero", "Stock"),
    ("OBSERVACIONES", "Observaciones", 5000, "largo", "Observaciones"),
)
_POR_CAMPO = {c[0]: c for c in CAMPOS}

# Del modelo no se copia: lo que identifica al articulo y lo que se calcula
NO_COPIAR = ("ID_STA11", "COD_STA11", "COD_DESCRIP", "FECHA_MODI", "DESC_ADIC", "SINONIMO", "COD_BARRA",
             "OBSERVACIONES", "SERIE_DESC_ADICIONAL_1", "SERIE_DESC_ADICIONAL_2")
LISTAS_VACIAS = ("GVA17", "CPA15", "STA83", "GVA11", "CTA_ARTICULO_POR_SUCURSAL")


def _normalizar(k: str, v):
    _, et, extra, tipo, _ = _POR_CAMPO[k]
    if tipo == "numero":
        try:
            n = float(str(v).replace(",", ".")) if v not in (None, "") else 0.0
        except ValueError:
            raise PedidoInvalido(f"{et}: tiene que ser un número.") from None
        if n < extra[0]:
            raise PedidoInvalido(f"{et}: no puede ser menor a {extra[0]}.")
        return n
    v = str(v or "").strip() if tipo == "largo" else _txt(v)
    if extra and len(v) > extra:
        raise PedidoInvalido(f"{et}: hasta {extra} caracteres ({len(v)} escritos).")
    if k == "DESCRIPCIO" and not v:
        raise PedidoInvalido("La descripción no puede quedar vacía.")
    return v


def _describir(f: dict, obligatorios=frozenset()) -> list[dict]:
    out = []
    for k, et, extra, tipo, solapa in CAMPOS:
        if k not in f:
            continue
        c = {"campo": k, "etiqueta": et, "tipo": tipo, "solapa": solapa, "valor": _valor(tipo, f.get(k)),
             "obligatorio": k in obligatorios}
        if tipo == "numero":
            c["minimo"], c["maximo"] = extra
        else:
            c["largo"] = extra
        out.append(c)
    return out


def _a_ficha(k: str, v):
    """Texto vacio -> null, como lo deja Tango."""
    return None if v == "" else v


class EditorArticulos:
    def __init__(self, cliente, servicio, registro: RegistroCambios | None = None):
        self._c = cliente
        self._servicio = servicio
        self.registro = registro or RegistroCambios(config.CARPETA / "cambios_articulos.jsonl", seccion="stock")
        self._lock = threading.Lock()

    def _ficha(self, id_articulo: int) -> dict:
        f = self._c.obtener(procesos.ARTICULOS, id_articulo) if id_articulo else None
        if not f:
            raise PedidoInvalido("Ese artículo ya no existe en Tango.")
        return f

    def _por_codigo(self, codigo: str) -> dict | None:
        codigo = _txt(codigo).upper()
        x = next((a for a in self._c.listar(procesos.ARTICULOS) if _txt(a.get("COD_STA11")).upper() == codigo), None)
        return self._c.obtener(procesos.ARTICULOS, x["ID_STA11"]) if x else None

    # ------------------------------------------------------------ modificar
    def campos(self, id_articulo: int) -> dict:
        f = self._ficha(id_articulo)
        return {"id": id_articulo, "codigo": _txt(f.get("COD_STA11")), "campos": _describir(f)}

    def modificar(self, id_articulo: int, cambios: dict, quien: str) -> dict:
        if not isinstance(cambios, dict) or not cambios:
            raise PedidoInvalido("No hay cambios para guardar.")
        with self._lock:
            ficha = self._ficha(id_articulo)
            elegidos = {}
            for k, v in cambios.items():
                if k not in _POR_CAMPO or k not in ficha:
                    raise PedidoInvalido(f"El campo {k} no se puede modificar desde la Herramienta.")
                v = _normalizar(k, v)
                if v != _valor(_POR_CAMPO[k][3], ficha.get(k)):
                    elegidos[k] = v
            codigo = _txt(ficha.get("COD_STA11"))
            if not elegidos:
                return {"codigo": codigo, "sin_cambios": True}
            nuevos = {k: _a_ficha(k, v) for k, v in elegidos.items()}
            self.registro.anotar(quien, "modificar artículo", articulo=codigo, antes={k: ficha.get(k) for k in nuevos},
                                 despues=nuevos, copia=ficha)
            try:
                self._c.actualizar(procesos.ARTICULOS, {**ficha, **nuevos})
                despues = self._c.obtener(procesos.ARTICULOS, id_articulo) or {}
                no_quedo = [_POR_CAMPO[k][1] for k, v in elegidos.items() if _valor(_POR_CAMPO[k][3], despues.get(k)) != v]
                if no_quedo:
                    raise TangoError("Tango respondió bien pero no guardó: " + ", ".join(no_quedo) + ".")
            except TangoError as e:
                self.registro.anotar(quien, "error al modificar artículo", articulo=codigo, error=str(e))
                raise TangoError(f"Tango no dejó modificar el artículo {codigo}: {e}") from None
            finally:
                self._servicio.olvidar("articulos")
            return {"codigo": codigo, "cambiados": [_POR_CAMPO[k][1] for k in elegidos]}

    # ------------------------------------------------------------ alta
    def plantilla_alta(self, id_modelo: int | None = None) -> dict:
        modelo = self._ficha(id_modelo) if id_modelo else None
        base = {k: None for k, *_ in CAMPOS}
        if modelo:
            base.update({k: modelo.get(k) for k in ("STOCK_MINI", "STOCK_MAXI", "PTO_PEDIDO")})
        campos = [
            {"campo": "COD_STA11", "etiqueta": "Código del artículo nuevo", "tipo": "texto", "solapa": "Principal",
             "valor": "", "largo": LARGO_CODIGO, "obligatorio": True},
            {"campo": "MODELO", "etiqueta": "Copiar la configuración de (código)", "tipo": "texto", "solapa": "Principal",
             "valor": _txt(modelo.get("COD_STA11")) if modelo else "", "largo": LARGO_CODIGO, "obligatorio": True},
        ]
        return {"modelo": {"codigo": _txt(modelo.get("COD_STA11")), "descripcion": _txt(modelo.get("DESCRIPCIO"))} if modelo else None,
                "campos": campos + _describir(base, frozenset({"DESCRIPCIO"}))}

    def crear(self, datos: dict, quien: str) -> dict:
        if not isinstance(datos, dict):
            raise PedidoInvalido("Faltan los datos del artículo.")
        codigo = _txt(datos.get("COD_STA11")).upper()
        if not codigo:
            raise PedidoInvalido("Falta el código del artículo.")
        if len(codigo) > LARGO_CODIGO or " " in codigo:
            raise PedidoInvalido(f"El código va de 1 a {LARGO_CODIGO} caracteres, sin espacios.")
        cod_modelo = _txt(datos.get("MODELO")).upper()
        if not cod_modelo:
            raise PedidoInvalido("Elegí de qué artículo se copia la configuración.")
        elegidos = {}
        for k, v in datos.items():
            if k in ("COD_STA11", "MODELO"):
                continue
            if k not in _POR_CAMPO:
                raise PedidoInvalido(f"El campo {k} no se puede cargar desde la Herramienta.")
            elegidos[k] = _normalizar(k, v)
        if not elegidos.get("DESCRIPCIO"):
            raise PedidoInvalido("Falta la descripción.")
        with self._lock:
            if self._por_codigo(codigo):
                raise PedidoInvalido(f"Ya hay un artículo con el código {codigo}.")
            igual = next((c for c in (_txt(a.get("COD_STA11")).upper() for a in self._c.listar(procesos.ARTICULOS))
                          if c and clave_codigo(c) == clave_codigo(codigo)), None)
            if igual:
                raise PedidoInvalido(f"Ya hay un artículo con el código {igual}, que es el mismo que {codigo} "
                                     "con ceros adelante. Generá otro en Importaciones › Generar SAP.")
            modelo = self._por_codigo(cod_modelo)
            if not modelo:
                raise PedidoInvalido(f"No encuentro el artículo {cod_modelo} para copiar su configuración.")
            registro = {k: v for k, v in modelo.items() if k not in NO_COPIAR}
            registro.update({k: [] for k in LISTAS_VACIAS if k in modelo})
            registro["STA_ARTICULO_UNIDAD_COMPRA"] = [{**u, "ID_STA_ARTICULO_UNIDAD_COMPRA": None, "ID_STA11": None}
                                                      for u in modelo.get("STA_ARTICULO_UNIDAD_COMPRA") or []]
            registro.update({"COD_STA11": codigo, "FECHA_ALTA": date.today().isoformat() + "T00:00:00"})
            registro.update({k: _a_ficha(k, v) for k, v in elegidos.items()})
            self.registro.anotar(quien, "crear artículo", articulo=codigo, modelo=cod_modelo,
                                 datos={k: registro.get(k) for k in elegidos})
            try:
                id_nuevo = self._c.crear(procesos.ARTICULOS, registro)
                if not id_nuevo:
                    raise TangoError("Tango respondió bien pero no devolvió el número del artículo.")
            except TangoError as e:
                self.registro.anotar(quien, "error al crear artículo", articulo=codigo, error=str(e))
                pista = (" Probá copiando la configuración de un artículo cargado hace poco."
                         if "requerido" in str(e) else "")
                raise TangoError(f"Tango no dejó crear el artículo {codigo}: {e}.{pista}") from None
            finally:
                self._servicio.olvidar("articulos")
            self.registro.anotar(quien, "artículo creado", articulo=codigo, id=id_nuevo)
            return {"id": id_nuevo, "codigo": codigo, "descripcion": registro.get("DESCRIPCIO", "")}
