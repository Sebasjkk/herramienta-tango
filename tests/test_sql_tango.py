"""Motor de consultas a la base (sql_tango): solo lectura, protocolo con ConsultasSql.exe y respaldo con PowerShell."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from base_falsa import BaseFalsa
from herramienta_tango import base_tango, sql_tango

FALSO = str(Path(__file__).with_name("lector_falso.py"))


def comando(modo):
    return lambda: ([sys.executable, "-I", FALSO, modo], "csharp")


class SoloLectura(unittest.TestCase):
    def test_acepta_select(self):
        for sql in ("SELECT * FROM GVA12", "  select TOP 3 * FROM [GVA55] WHERE [N_COMP] = 'A; DROP'",
                    "WITH x AS (SELECT 1 AS a) SELECT * FROM x", "SELECT * FROM CPA01 WHERE NOM_PROVEE LIKE '%A.F.I.P%' -- nada" [:-8]):
            sql_tango.validar_lectura(sql)

    def test_rechaza_lo_que_escribe(self):
        for sql in ("UPDATE GVA12 SET X = 1", "SELECT 1; DELETE FROM GVA12", "SELECT * INTO NUEVA FROM GVA12",
                    "EXEC xp_cmdshell 'dir'", "SELECT 1 -- comentario", "SELECT 1 /* x */", "DROP TABLE STA11", "",
                    "SELECT * FROM OPENROWSET('x')"):
            with self.assertRaises(ValueError, msg=sql):
                sql_tango.validar_lectura(sql)

    def test_todas_las_consultas_son_solo_lectura(self):
        # Corre cada consulta de base_tango contra una base que devuelve de todo, para pasar por todas las ramas
        fila = {"t": "STA09", "c": "N_PARTIDA", "tipo": "int", "n": 1, "m": 5, "ID_GVA08": 7, "NRO_PEDIDO": "37",
                "ID_CARPETA": "0000100000979", "COD_PROVEE": "ADUANA", "FECHA": "2026-01-01", "T_COMP": "FAC",
                "N_COMP": "A000100001234", "N_PARTIDA": "715"}
        b = BaseFalsa([("", [fila])])
        llamadas = [(base_tango._sql_usos_lista, 1, 2), (base_tango._sql_comprobantes, 1, 2007),
                    (base_tango._sql_renglones, "FAC", "A1"), (base_tango._sql_movimientos, "A1"),
                    (base_tango._sql_remitos_pedido, 3), (base_tango._sql_remitos_con_pedido,),
                    (base_tango._sql_renglones_remito, 4), (base_tango._sql_diag_factura_remito, 5),
                    (base_tango._sql_diag_pedido_remito, 6, 7), (base_tango._sql_importaciones,),
                    (base_tango._sql_partidas_despacho,), (base_tango._sql_valorizacion,),
                    (base_tango._sql_ventas_articulo, "A1"), (base_tango._sql_cuenta_cliente, "SCIPIO"),
                    (base_tango._sql_aduana, "00000979"), (base_tango._sql_cotizaciones_desde, 1),
                    (base_tango._sql_traza_partida, "715"), (base_tango._sql_traza_articulo, "A1", "2026-01-01", "2026-02-01"),
                    (base_tango._sql_ordenes_compra,), (base_tango._sql_descuentos, 30, 10.0),
                    (base_tango._sql_ultimos_movimientos, "'A1'")]
        for f, *args in llamadas:
            self.assertIsInstance(f(b, *args), dict, f.__name__)
        self.assertGreater(len(b.sqls), 40)


class Motor(unittest.TestCase):
    def setUp(self):
        self.motor = sql_tango._Motor()
        self.addCleanup(self.cerrar)
        e = mock.patch.dict(os.environ); e.start(); self.addCleanup(e.stop)
        os.environ.pop("HERRAMIENTA_TANGO_SQL_MOTOR", None)

    def cerrar(self):
        for p in self.motor._libres:
            p.cerrar()

    def test_consulta_y_reusa_el_proceso(self):
        with mock.patch.object(sql_tango, "_comando_csharp", comando("ok")) as c:
            filas = self.motor.consultar("SELECT 1\nFROM X", 10)
            self.motor.consultar("SELECT 2", 10)
        self.assertEqual(filas, [{"sql": "SELECT 1\nFROM X", "ñ": "año", "n": 1.5}])
        self.assertEqual(self.motor.motor_actual(), "csharp")
        self.assertEqual(len(self.motor._libres), 1)

    def test_error_de_sql(self):
        with mock.patch.object(sql_tango, "_comando_csharp", comando("ok")):
            with self.assertRaisesRegex(sql_tango.ErrorSQL, "NO_EXISTE"):
                self.motor.consultar("SELECT * FROM NO_EXISTE", 10)
            self.assertEqual(self.motor.consultar("SELECT 1", 10)[0]["sql"], "SELECT 1")    # el proceso sigue

    def test_sin_permiso(self):
        with mock.patch.object(sql_tango, "_comando_csharp", comando("sin_permiso")):
            with self.assertRaisesRegex(sql_tango.BaseNoDisponible, "permiso"):
                self.motor.consultar("SELECT 1", 10)
        self.assertEqual(self.motor._cantidad, 0)

    def test_sin_conexion(self):
        with mock.patch.object(sql_tango, "_comando_csharp", comando("sin_conexion")):
            with self.assertRaisesRegex(sql_tango.BaseNoDisponible, "no existe"):
                self.motor.consultar("SELECT 1", 10)

    def test_si_el_exe_no_arranca_usa_powershell(self):
        with mock.patch.object(sql_tango, "_comando_csharp", comando("se_cae")), \
             mock.patch.object(sql_tango, "_comando_powershell", lambda: ([sys.executable, "-I", FALSO, "ok"], "otro")):
            self.assertEqual(self.motor.consultar("SELECT 1", 10)[0]["sql"], "SELECT 1")
        self.assertEqual(self.motor.motor_actual(), "otro")
        self.assertGreater(self.motor._csharp_roto_hasta, 0)

    def test_si_no_hay_exe_usa_powershell(self):
        with mock.patch.object(sql_tango, "_comando_csharp", return_value=None), \
             mock.patch.object(sql_tango, "_comando_powershell", lambda: ([sys.executable, "-I", FALSO, "ok"], "otro")):
            self.motor.consultar("SELECT 1", 10)
        self.assertEqual(self.motor.motor_actual(), "otro")

    def test_si_el_proceso_se_cierra_arranca_otro(self):
        with mock.patch.object(sql_tango, "_comando_csharp", comando("ok")):
            self.motor.consultar("SELECT 1", 10)
            with self.assertRaises(sql_tango.BaseNoDisponible):
                self.motor.consultar("SELECT CERRAR", 10)          # se cae en las dos vueltas
            self.assertEqual(self.motor.consultar("SELECT 3", 10)[0]["sql"], "SELECT 3")
        self.assertLessEqual(self.motor._cantidad, 1)

    def test_varias_a_la_vez(self):
        import threading
        res = []
        with mock.patch.object(sql_tango, "_comando_csharp", comando("ok")):
            hilos = [threading.Thread(target=lambda i=i: res.append(self.motor.consultar(f"SELECT {i}", 20)[0]["sql"]))
                     for i in range(8)]
            for h in hilos:
                h.start()
            for h in hilos:
                h.join()
        self.assertEqual(sorted(res), sorted(f"SELECT {i}" for i in range(8)))
        self.assertLessEqual(self.motor._cantidad, sql_tango.MAX_PROCESOS)


class CopiaDelExe(unittest.TestCase):
    def test_corre_una_copia_fuera_de_app(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "app" / "recursos").mkdir(parents=True)
            exe = d / "app" / "recursos" / sql_tango.NOMBRE_EXE
            exe.write_bytes(b"MZ uno")
            viejo = d / "consultas" / "ConsultasSql-1-1.exe"
            viejo.parent.mkdir()
            viejo.write_bytes(b"MZ viejo")
            with mock.patch.object(sql_tango, "_exe_empaquetado", return_value=exe), \
                 mock.patch.object(sql_tango, "_carpeta_datos", return_value=d):
                copia = sql_tango._preparar_exe()
                self.assertEqual(sql_tango._preparar_exe(), copia)
            self.assertEqual(copia.parent, d / "consultas")
            self.assertEqual(copia.read_bytes(), b"MZ uno")
            self.assertFalse(viejo.exists())

    def test_sin_exe(self):
        with mock.patch.object(sql_tango, "_exe_empaquetado", return_value=Path("/no/existe.exe")):
            self.assertIsNone(sql_tango._comando_csharp())


if __name__ == "__main__":
    unittest.main()
