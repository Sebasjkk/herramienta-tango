"""
Modificar la ficha de un cliente (proceso 2117) desde la Herramienta.

Mismo camino que asignar_lista en precios.py, que ya anda con la licencia de Sianco
(probado el 19/11/2026): se lee la ficha completa con GetById, se cambian solo los
campos elegidos y se manda entera con Update. Despues se relee para confirmar.
Solo se ofrecen los campos de la lista CAMPOS que la ficha de ese cliente trae.
La ficha anterior queda en cambios_clientes.jsonl.
"""

from __future__ import annotations

import threading

from . import config
from .precios import PedidoInvalido, RegistroCambios
from .tango import TangoError, procesos

# (campo en Tango, etiqueta, largo maximo, tipo)
CAMPOS = (
    ("RAZON_SOCI", "Razón social", 60, "texto"),
    ("NOM_COM", "Nombre comercial", 60, "texto"),
    ("CUIT", "CUIT", 20, "texto"),
    ("DOMICILIO", "Domicilio", 30, "texto"),
    ("LOCALIDAD", "Localidad", 20, "texto"),
    ("C_POSTAL", "Código postal", 8, "texto"),
    ("TELEFONO_1", "Teléfono", 30, "texto"),
    ("TELEFONO_2", "Teléfono 2", 30, "texto"),
    ("TELEFONO_MOVIL", "Celular", 30, "texto"),
    ("E_MAIL", "E-mail", 255, "texto"),
    ("DIR_COM", "Domicilio comercial", 30, "texto"),
    ("OBSERVACIO", "Observaciones", 1000, "largo"),
    ("HABILITADO", "Habilitado", None, "si_no"),
)
_POR_CAMPO = {c[0]: c for c in CAMPOS}


def _txt(v) -> str:
    return " ".join(str(v).split()) if v is not None else ""


class EditorClientes:
    def __init__(self, cliente, servicio, registro: RegistroCambios | None = None):
        self._c = cliente
        self._servicio = servicio
        self.registro = registro or RegistroCambios(config.CARPETA / "cambios_clientes.jsonl", seccion="ventas")
        self._lock = threading.Lock()

    def _ficha(self, id_cliente: int) -> dict:
        f = self._c.obtener(procesos.CLIENTES, id_cliente) if id_cliente else None
        if not f:
            raise PedidoInvalido("Ese cliente ya no existe en Tango.")
        return f

    def campos(self, id_cliente: int) -> dict:
        """Los campos editables que trae la ficha, con su valor actual."""
        f = self._ficha(id_cliente)
        return {"id": id_cliente, "codigo": _txt(f.get("COD_GVA14")), "campos": [
            {"campo": k, "etiqueta": et, "largo": largo, "tipo": tipo,
             "valor": bool(f.get(k)) if tipo == "si_no" else (f.get(k) or "").strip() if tipo == "largo" else _txt(f.get(k))}
            for k, et, largo, tipo in CAMPOS if k in f]}

    def modificar(self, id_cliente: int, cambios: dict, quien: str) -> dict:
        if not isinstance(cambios, dict) or not cambios:
            raise PedidoInvalido("No hay cambios para guardar.")
        with self._lock:
            ficha = self._ficha(id_cliente)
            nuevos = {}
            for k, v in cambios.items():
                if k not in _POR_CAMPO or k not in ficha:
                    raise PedidoInvalido(f"El campo {k} no se puede modificar desde la Herramienta.")
                _, et, largo, tipo = _POR_CAMPO[k]
                if tipo == "si_no":
                    v = bool(v)
                else:
                    v = (str(v or "").strip() if tipo == "largo" else _txt(v))
                    if largo and len(v) > largo:
                        raise PedidoInvalido(f"{et}: hasta {largo} caracteres ({len(v)} escritos).")
                    if k == "RAZON_SOCI" and not v:
                        raise PedidoInvalido("La razón social no puede quedar vacía.")
                actual = bool(ficha.get(k)) if tipo == "si_no" else (ficha.get(k) or "").strip() if tipo == "largo" else _txt(ficha.get(k))
                if v != actual:
                    nuevos[k] = v
            codigo = _txt(ficha.get("COD_GVA14"))
            if not nuevos:
                return {"codigo": codigo, "sin_cambios": True}
            antes = {k: ficha.get(k) for k in nuevos}
            self.registro.anotar(quien, "modificar cliente", cliente=codigo, antes=antes, despues=nuevos, copia=ficha)
            try:
                self._c.actualizar(procesos.CLIENTES, {**ficha, **nuevos})
                despues = self._c.obtener(procesos.CLIENTES, id_cliente) or {}
                no_quedo = [_POR_CAMPO[k][1] for k, v in nuevos.items()
                            if (bool(despues.get(k)) if isinstance(v, bool) else _txt(despues.get(k))) != (v if isinstance(v, bool) else _txt(v))]
                if no_quedo:
                    raise TangoError("Tango respondió bien pero no guardó: " + ", ".join(no_quedo) + ".")
            except TangoError as e:
                self.registro.anotar(quien, "error al modificar cliente", cliente=codigo, error=str(e))
                raise TangoError(f"Tango no dejó modificar el cliente {codigo}: {e}") from None
            finally:
                self._servicio.olvidar("clientes")
            return {"codigo": codigo, "cambiados": [_POR_CAMPO[k][1] for k in nuevos]}
