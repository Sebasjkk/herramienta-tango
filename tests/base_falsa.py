"""Base de Tango simulada para las pruebas: reemplaza a base_tango._q (un SELECT -> filas)."""
import copy
from unittest import mock

from herramienta_tango import base_tango, sql_tango


class BaseFalsa:
    """reglas: [(pedazo del SQL, filas o una excepcion)]. Gana la primera que aparezca en el SQL;
    si ninguna, devuelve []. Guarda todo lo consultado en .sqls y revisa que sea solo lectura."""

    def __init__(self, reglas=()):
        self.reglas = list(reglas)
        self.sqls: list[str] = []

    def __call__(self, sql):
        sql_tango.validar_lectura(sql)
        self.sqls.append(sql)
        for clave, filas in self.reglas:
            if clave in sql:
                if isinstance(filas, Exception):
                    raise filas
                return copy.deepcopy(list(filas))
        return []

    @property
    def todo(self) -> str:
        return "\n".join(self.sqls)

    def parche(self):
        return mock.patch.object(base_tango, "_q", self)
