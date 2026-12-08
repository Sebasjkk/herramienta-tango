"""
Modificar la ficha de un cliente (proceso 2117) desde la Herramienta, como en el ABM de
clientes del Tango web (Ventas > Clientes > Modificar), agrupado en las mismas solapas.

Mismo camino que asignar_lista en precios.py, que ya anda con la licencia de Sianco
(probado el 19/11/2026): se lee la ficha completa con GetById, se cambian solo los
campos elegidos y se manda entera con Update. Despues se relee para confirmar.
Solo se ofrecen los campos de la lista CAMPOS que la ficha de ese cliente trae.
La ficha anterior queda en cambios_clientes.jsonl.

Los campos que en Tango se eligen de una tabla (vendedor, zona, provincia...) se guardan
por su ID interno y, ademas, en uno o dos campos "espejo" con el codigo (COD_VENDED,
COD_ZONA...), que se actualizan juntos para que la ficha quede coherente.
De donde salen las opciones (probado el 08/12/2026):
- vendedores 952, transportes 960, condiciones de venta 2497, listas de precios 984 (api/Get);
- zonas, provincias y categorias de IVA no tienen proceso propio en la API: se arman con los
  valores que usan los clientes (el listado de 2117 trae codigo y descripcion de cada uno).
"""

from __future__ import annotations

import threading
import time

from . import config
from .precios import PedidoInvalido, RegistroCambios
from .tango import TangoError, procesos

PROCESO_VENDEDORES = 952
PROCESO_TRANSPORTES = 960
PROCESO_CONDICIONES = 2497

DIAS = (("LUNES", "Lunes"), ("MARTES", "Martes"), ("MIERCOLES", "Miércoles"), ("JUEVES", "Jueves"),
        ("VIERNES", "Viernes"), ("SABADO", "Sábado"), ("DOMINGO", "Domingo"))

# (campo en Tango, etiqueta, largo maximo / opciones, tipo, solapa)
# tipos: texto, largo (varias lineas), si_no (booleano), sn ('S'/'N'), numero, opcion (desplegable)
CAMPOS = (
    ("RAZON_SOCI", "Razón social", 60, "texto", "Principal"),
    ("NOM_COM", "Nombre comercial", 60, "texto", "Principal"),
    ("ID_TIPO_DOCUMENTO_GV", "Tipo de documento", "documentos", "opcion", "Principal"),
    ("CUIT", "CUIT / número de documento", 20, "texto", "Principal"),
    ("ID_CATEGORIA_IVA", "Categoría de IVA", "iva", "opcion", "Principal"),
    ("DOMICILIO", "Domicilio", 30, "texto", "Principal"),
    ("LOCALIDAD", "Localidad", 20, "texto", "Principal"),
    ("C_POSTAL", "Código postal", 8, "texto", "Principal"),
    ("ID_GVA18", "Provincia", "provincias", "opcion", "Principal"),
    ("TELEFONO_1", "Teléfono", 30, "texto", "Principal"),
    ("TELEFONO_2", "Teléfono 2", 30, "texto", "Principal"),
    ("TELEFONO_MOVIL", "Celular", 30, "texto", "Principal"),
    ("E_MAIL", "E-mail", 255, "texto", "Principal"),
    ("WEB", "Página web", 60, "texto", "Principal"),
    ("DIR_COM", "Domicilio comercial", 30, "texto", "Principal"),
    ("HABILITADO", "Habilitado", None, "si_no", "Principal"),

    ("ID_GVA23", "Vendedor", "vendedores", "opcion", "Comerciales"),
    ("ID_GVA05", "Zona", "zonas", "opcion", "Comerciales"),
    ("ID_GVA01", "Condición de venta", "condiciones", "opcion", "Comerciales"),
    ("ID_GVA10", "Lista de precios", "listas", "opcion", "Comerciales"),
    ("ID_GVA24", "Transporte", "transportes", "opcion", "Comerciales"),
    ("PORC_DESC", "% de descuento", (0, 100), "numero", "Comerciales"),
    ("CUPO_CREDI", "Cupo de crédito", (0, None), "numero", "Comerciales"),

    ("MAIL_DE", "E-mail para comprobantes electrónicos", 255, "texto", "Cobranza"),
    ("HORARIO_COBRANZA", "Horario de cobranza", 30, "texto", "Cobranza"),
    *((f"COBRA_{d}", f"Cobranza: {et}", None, "sn", "Cobranza") for d, et in DIAS),

    ("OBSERVACIO", "Observaciones", 1000, "largo", "Observaciones"),
)
_POR_CAMPO = {c[0]: c for c in CAMPOS}

# Campo con ID -> (campo de la opcion -> campo de la ficha) que se copian al elegirla
ESPEJOS = {
    "ID_GVA23": {"codigo": ("COD_GVA23", "COD_VENDED")},
    "ID_GVA05": {"codigo": ("COD_GVA05", "COD_ZONA")},
    "ID_GVA18": {"codigo": ("COD_GVA18", "COD_PROVIN")},
    "ID_GVA01": {"numero": ("COND_VTA",)},
    "ID_GVA24": {"codigo": ("COD_GVA24", "COD_TRANSP")},
    "ID_GVA10": {"numero": ("NRO_LISTA",)},
    "ID_TIPO_DOCUMENTO_GV": {"numero": ("TIPO_DOC",)},
}
VIGENCIA_OPCIONES = 600

# ------------------------------------------------------------------ alta de clientes (api/Create)
# Probado el 08/12/2026: Tango pide estos campos al crear (uno por uno, "El campo X es requerido")
# y crea solo la direccion de entrega PRINCIPAL con el domicilio, y los codigos espejo (COD_ZONA...).
# Los valores son los que usa la mayoria de los 1088 clientes de Sianco; los parametros de
# comprobantes (idioma, detalle de articulos, comentarios) quedan "P" = segun parametros.
LARGO_CODIGO = 6
ALTA_FIJOS = {
    "ID_SUCURSAL": 1, "MON_CTE": True, "EXPORTA": False, "CLAUSULA": False, "DESTINO_DE": "T",
    "SOBRE_IVA": "N", "II_D": "N", "SOBRE_II": "N", "II_L": "N", "APLICA_MORA": "N",
    "TYP_FEX": "H", "TYP_NCEX": "H", "TYP_NDEX": "H", "RG_3572_EMPRESA_VINCULADA_CLIENTE": False,
    "INHABILITADO_NEXO_COBRANZAS": "N", "PUBLICA_WEB_CLIENTES": "N",
    "IDIOMA_CTE": "P", "DET_ARTIC": "P", "INC_COMENT": "P",
    **{f"COBRA_{d}": "N" for d, _ in DIAS},
}
ALTA_OBLIGATORIOS = frozenset({"RAZON_SOCI", "ID_TIPO_DOCUMENTO_GV", "ID_CATEGORIA_IVA", "ID_GVA05", "ID_GVA01"})
# Desplegables que arrancan con lo mas usado (por codigo): CUIT y Responsable inscripto
ALTA_SUGERIDOS = {"ID_TIPO_DOCUMENTO_GV": "80", "ID_CATEGORIA_IVA": "RI"}

# Tablas sin proceso en la API: nombre de las opciones -> (ID en la ficha, codigo y descripcion en el listado)
POR_CODIGO = {
    "zonas": ("ID_GVA05", "GVA05_CODIGO", "GVA05_DESCRIPCION"),
    "provincias": ("ID_GVA18", "GVA18_CODIGO", "GVA18_DESCRIPCION"),
    "iva": ("ID_CATEGORIA_IVA", "COD_CATEGORIA_IVA", "DESC_CATEGORIA_IVA"),
    "documentos": ("ID_TIPO_DOCUMENTO_GV", "COD_TIPO_DOCUMENTO_GV", "DESC_TIPO_DOCUMENTO_GV"),
}


def _txt(v) -> str:
    return " ".join(str(v).split()) if v is not None else ""


def _valor(tipo: str, v):
    """El valor de la ficha tal como se muestra y se compara."""
    if tipo == "si_no":
        return v in (True, "S", "s", 1)
    if tipo == "sn":
        return str(v or "").strip().upper() == "S"
    if tipo == "largo":
        return (v or "").strip()
    if tipo == "numero":
        return float(v or 0)
    if tipo == "opcion":
        return v if isinstance(v, int) else None
    return _txt(v)


class EditorClientes:
    def __init__(self, cliente, servicio, registro: RegistroCambios | None = None):
        self._c = cliente
        self._servicio = servicio
        self.registro = registro or RegistroCambios(config.CARPETA / "cambios_clientes.jsonl", seccion="ventas")
        self._lock = threading.Lock()
        self._lock_opciones = threading.Lock()
        self._opciones: tuple[float, dict] | None = None
        self._ids: dict[tuple[str, str], int] = {}     # (campo ID, codigo) -> ID interno; ver _por_codigo

    def _ficha(self, id_cliente: int) -> dict:
        f = self._c.obtener(procesos.CLIENTES, id_cliente) if id_cliente else None
        if not f:
            raise PedidoInvalido("Ese cliente ya no existe en Tango.")
        return f

    # ------------------------------------------------------------ opciones de los desplegables
    def _leer(self, proceso: int) -> list[dict]:
        try:
            return self._c.listar(proceso)
        except TangoError:
            return []

    def _armar_opciones(self) -> dict:
        def tabla(filas, id_, cod, desc, numero=None, activo=None):
            out = {}
            for x in filas:
                i = x.get(id_)
                if not isinstance(i, int) or (activo and not activo(x)):
                    continue
                c = _txt(x.get(cod))
                out[i] = {"id": i, "codigo": c, "texto": f"{c} - {_txt(x.get(desc))}" if c else _txt(x.get(desc))}
                if numero:
                    out[i]["numero"] = x.get(numero)
            return out

        clientes = self._leer(procesos.CLIENTES)
        ops = {
            nombre: self._por_codigo(clientes, id_, cod, desc)
            for nombre, (id_, cod, desc) in POR_CODIGO.items()
        }
        ops.update({
            "vendedores": tabla(self._leer(PROCESO_VENDEDORES), "ID_GVA23", "COD_GVA23", "NOMBRE_VEN",
                                activo=lambda x: not x.get("INHABILITA")),
            "transportes": tabla(self._leer(PROCESO_TRANSPORTES), "ID_GVA24", "COD_GVA24", "NOMBRE_TRA"),
            "condiciones": tabla(self._leer(PROCESO_CONDICIONES), "ID_GVA01", "COND_VTA", "DESC_COND", numero="COND_VTA"),
            "listas": tabla(self._leer(procesos.LISTAS_PRECIOS), "ID_GVA10", "NRO_DE_LIS", "NOMBRE_LIS", numero="NRO_DE_LIS",
                            activo=lambda x: x.get("HABILITADA") is not False),
        })
        for nombre in ("iva", "documentos"):   # el codigo (RI, 80...) no aporta: se muestra la descripcion
            for o in ops[nombre].values():
                o["texto"] = o["texto"].split(" - ", 1)[-1]
        return ops

    def _por_codigo(self, clientes: list[dict], id_: str, cod: str, desc: str) -> dict:
        """Opciones de una tabla que la API no lista (zonas, provincias, categorias de IVA).

        El listado de clientes trae el codigo y la descripcion pero no el ID interno, que es lo
        que se guarda en la ficha: por cada codigo que falta se lee la ficha de un cliente que
        lo usa. Son pocos y no cambian, asi que se recuerdan mientras la Herramienta este abierta.
        """
        vistos: dict[str, tuple[str, int]] = {}
        for x in clientes:
            c = _txt(x.get(cod))
            if c and c not in vistos and isinstance(x.get("ID_GVA14"), int):
                vistos[c] = (_txt(x.get(desc)), x["ID_GVA14"])
        out = {}
        for c, (d, ejemplo) in vistos.items():
            if (id_, c) not in self._ids:
                try:
                    i = (self._c.obtener(procesos.CLIENTES, ejemplo) or {}).get(id_)
                except TangoError:
                    continue
                if isinstance(i, int):
                    self._ids[(id_, c)] = i
            i = self._ids.get((id_, c))
            if i is not None:
                out[i] = {"id": i, "codigo": c, "texto": f"{c} - {d}", "numero": int(c) if c.isdigit() else None}
        return out

    def opciones(self, forzar: bool = False) -> dict:
        with self._lock_opciones:
            if forzar or not self._opciones or time.time() - self._opciones[0] > VIGENCIA_OPCIONES:
                self._opciones = (time.time(), self._armar_opciones())
            return self._opciones[1]

    # ------------------------------------------------------------ lectura y modificacion
    def campos(self, id_cliente: int) -> dict:
        """Los campos editables que trae la ficha, con su valor actual y, si son desplegables, sus opciones."""
        f = self._ficha(id_cliente)
        return {"id": id_cliente, "codigo": _txt(f.get("COD_GVA14")), "campos": self._describir(f)}

    def _describir(self, f: dict, obligatorios: frozenset = frozenset()) -> list[dict]:
        ops = self.opciones()
        lista = []
        for k, et, extra, tipo, solapa in CAMPOS:
            if k not in f:
                continue
            c = {"campo": k, "etiqueta": et, "tipo": tipo, "solapa": solapa, "valor": _valor(tipo, f.get(k)),
                 "obligatorio": k in obligatorios}
            if tipo in ("texto", "largo"):
                c["largo"] = extra
            elif tipo == "numero":
                c["minimo"], c["maximo"] = extra
            elif tipo == "opcion":
                disponibles = dict(ops.get(extra) or {})
                v = c["valor"]
                if v is not None and v not in disponibles:   # el valor actual siempre se ofrece
                    disponibles[v] = {"id": v, "texto": f"(actual, id {v})"}
                c["opciones"] = sorted(({"id": o["id"], "texto": o["texto"]} for o in disponibles.values()),
                                       key=lambda o: o["texto"].lower())
            lista.append(c)
        return lista

    # ------------------------------------------------------------ alta
    def _codigos_usados(self) -> set[str]:
        return {_txt(x.get("COD_GVA14")).upper() for x in self._c.listar(procesos.CLIENTES)}

    def _base_alta(self) -> dict:
        """Ficha vacia: los valores por defecto de ALTA_FIJOS mas los campos del formulario."""
        base = dict(ALTA_FIJOS)
        ops = self.opciones()
        for k, _, extra, tipo, _ in CAMPOS:
            if k in base or k == "HABILITADO":
                continue
            base[k] = None
            if tipo == "opcion" and k in ALTA_SUGERIDOS:     # lo mas usado, si existe
                cod = ALTA_SUGERIDOS[k]
                base[k] = next((o["id"] for o in (ops.get(extra) or {}).values() if o.get("codigo") == cod), None)
        return base

    def plantilla_alta(self) -> dict:
        """El formulario de «Nuevo cliente»: los mismos campos que modificar, vacios o con el valor mas usado."""
        campos = [{"campo": "COD_GVA14", "etiqueta": "Código de cliente", "tipo": "texto", "solapa": "Principal",
                   "valor": "", "largo": LARGO_CODIGO, "obligatorio": True}]
        return {"campos": campos + self._describir(self._base_alta(), ALTA_OBLIGATORIOS)}

    def crear(self, datos: dict, quien: str) -> dict:
        if not isinstance(datos, dict):
            raise PedidoInvalido("Faltan los datos del cliente.")
        codigo = _txt(datos.get("COD_GVA14")).upper()
        if not codigo:
            raise PedidoInvalido("Falta el código del cliente.")
        if len(codigo) > LARGO_CODIGO or not all(ch.isalnum() or ch in "-_." for ch in codigo):
            raise PedidoInvalido(f"El código va de 1 a {LARGO_CODIGO} letras o números, sin espacios.")
        base = self._base_alta()
        elegidos = {}
        for k, v in datos.items():
            if k == "COD_GVA14":
                continue
            if k not in _POR_CAMPO or k not in base:
                raise PedidoInvalido(f"El campo {k} no se puede cargar desde la Herramienta.")
            elegidos[k] = self._normalizar(k, v)
        for k in ALTA_OBLIGATORIOS:
            v = elegidos.get(k, base.get(k))
            if v in (None, ""):
                raise PedidoInvalido(f"Falta: {_POR_CAMPO[k][1]}.")
            elegidos[k] = v
        registro = {k: v for k, v in ALTA_FIJOS.items()}
        registro["COD_GVA14"] = codigo
        for k, v in elegidos.items():
            if v in (None, "") and _POR_CAMPO[k][3] not in ("si_no", "sn"):
                continue
            registro.update(self._a_ficha(k, v, {**base, **{c: None for cs in ESPEJOS.get(k, {}).values() for c in cs}}))
        with self._lock:
            if codigo in self._codigos_usados():
                raise PedidoInvalido(f"Ya hay un cliente con el código {codigo}.")
            self.registro.anotar(quien, "crear cliente", cliente=codigo, ficha=registro)
            try:
                id_nuevo = self._c.crear(procesos.CLIENTES, registro)
                if not id_nuevo:
                    raise TangoError("Tango respondió bien pero no devolvió el número del cliente.")
            except TangoError as e:
                self.registro.anotar(quien, "error al crear cliente", cliente=codigo, error=str(e))
                raise TangoError(f"Tango no dejó crear el cliente {codigo}: {e}") from None
            finally:
                self._servicio.olvidar("clientes")
            self.registro.anotar(quien, "cliente creado", cliente=codigo, id=id_nuevo)
            return {"id": id_nuevo, "codigo": codigo, "razon_social": registro.get("RAZON_SOCI", "")}

    def _normalizar(self, k: str, v):
        _, et, extra, tipo, _ = _POR_CAMPO[k]
        if tipo in ("si_no", "sn"):
            return bool(v)
        if tipo == "numero":
            try:
                n = float(str(v).replace(",", ".")) if v not in (None, "") else 0.0
            except ValueError:
                raise PedidoInvalido(f"{et}: tiene que ser un número.") from None
            minimo, maximo = extra
            if (minimo is not None and n < minimo) or (maximo is not None and n > maximo):
                raise PedidoInvalido(f"{et}: tiene que estar entre {minimo} y {maximo}." if maximo is not None
                                     else f"{et}: no puede ser menor a {minimo}.")
            return n
        if tipo == "opcion":
            if v in (None, ""):
                return None
            try:
                return int(v)
            except (TypeError, ValueError):
                raise PedidoInvalido(f"{et}: opción inválida.") from None
        v = str(v or "").strip() if tipo == "largo" else _txt(v)
        if extra and len(v) > extra:
            raise PedidoInvalido(f"{et}: hasta {extra} caracteres ({len(v)} escritos).")
        if k == "RAZON_SOCI" and not v:
            raise PedidoInvalido("La razón social no puede quedar vacía.")
        return v

    def _a_ficha(self, k: str, v, ficha: dict) -> dict:
        """Lo que hay que escribir en la ficha para dejar el campo k con el valor v (con sus espejos)."""
        tipo = _POR_CAMPO[k][3]
        if tipo == "sn":
            return {k: "S" if v else "N"}
        if tipo == "si_no":
            return {k: ("S" if v else "N") if isinstance(ficha.get(k), str) else v}
        if tipo == "opcion" and k in ESPEJOS:
            if v is None:
                return {k: None, **{c: None for cs in ESPEJOS[k].values() for c in cs}}
            op = (self.opciones().get(_POR_CAMPO[k][2]) or {}).get(v)
            if not op:
                raise PedidoInvalido(f"{_POR_CAMPO[k][1]}: esa opción ya no existe en Tango.")
            out = {k: v}
            for desde, hacia in ESPEJOS[k].items():
                for c in hacia:
                    if c in ficha:
                        out[c] = op.get(desde)
            return out
        return {k: v}

    def modificar(self, id_cliente: int, cambios: dict, quien: str) -> dict:
        if not isinstance(cambios, dict) or not cambios:
            raise PedidoInvalido("No hay cambios para guardar.")
        with self._lock:
            ficha = self._ficha(id_cliente)
            elegidos: dict = {}
            for k, v in cambios.items():
                if k not in _POR_CAMPO or k not in ficha:
                    raise PedidoInvalido(f"El campo {k} no se puede modificar desde la Herramienta.")
                v = self._normalizar(k, v)
                if v != _valor(_POR_CAMPO[k][3], ficha.get(k)):
                    elegidos[k] = v
            codigo = _txt(ficha.get("COD_GVA14"))
            if not elegidos:
                return {"codigo": codigo, "sin_cambios": True}
            nuevos: dict = {}
            for k, v in elegidos.items():
                nuevos.update(self._a_ficha(k, v, ficha))
            antes = {k: ficha.get(k) for k in nuevos}
            self.registro.anotar(quien, "modificar cliente", cliente=codigo, antes=antes, despues=nuevos, copia=ficha)
            try:
                self._c.actualizar(procesos.CLIENTES, {**ficha, **nuevos})
                despues = self._c.obtener(procesos.CLIENTES, id_cliente) or {}
                no_quedo = [_POR_CAMPO[k][1] for k, v in elegidos.items()
                            if _valor(_POR_CAMPO[k][3], despues.get(k)) != v]
                if no_quedo:
                    raise TangoError("Tango respondió bien pero no guardó: " + ", ".join(no_quedo) + ".")
            except TangoError as e:
                self.registro.anotar(quien, "error al modificar cliente", cliente=codigo, error=str(e))
                raise TangoError(f"Tango no dejó modificar el cliente {codigo}: {e}") from None
            finally:
                self._servicio.olvidar("clientes")
            return {"codigo": codigo, "cambiados": [_POR_CAMPO[k][1] for k in elegidos]}
