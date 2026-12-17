"""Pruebas de la lectura de la base de Tango (sin SQL real: se simula la base)."""
import unittest
from unittest import mock

from base_falsa import BaseFalsa
from herramienta_tango import base_tango
from herramienta_tango.sql_tango import ErrorSQL


class TestBaseTango(unittest.TestCase):
    def setUp(self):
        base_tango._cache.clear()
        p = mock.patch.object(base_tango.sys, "platform", "win32"); p.start(); self.addCleanup(p.stop)

    def test_fuera_de_windows(self):
        with mock.patch.object(base_tango.sys, "platform", "linux"):
            with self.assertRaises(base_tango.BaseNoDisponible):
                base_tango.usos_lista(2, 6)

    def test_lee_y_normaliza(self):
        b = BaseFalsa([("COUNT(*) AS n FROM GVA08", [{"n": 1}]), ("FROM GVA08", [{"numero": "BA3213"}])])
        with b.parche():
            d = base_tango.usos_lista("2", "6")
        self.assertEqual(d["cotizaciones"], [{"numero": "BA3213"}])
        self.assertEqual(d["cotizaciones_total"], 1)
        self.assertEqual(d["facturas_por_anio"], [])
        self.assertIn("WHERE q.ID_GVA10 = 2", b.todo)
        self.assertIn("NRO_DE_LIS = 6", b.todo)
        b2 = BaseFalsa()
        with b2.parche():                                               # segunda vez sale de la cache
            base_tango.usos_lista(2, 6)
        self.assertEqual(b2.sqls, [])

    def test_ids_solo_enteros(self):
        with self.assertRaises(ValueError):
            base_tango.usos_lista("2; DROP TABLE GVA10", 6)

    def test_sin_conexion(self):
        with mock.patch.object(base_tango, "_q", side_effect=base_tango.BaseNoDisponible("sin base")):
            with self.assertRaisesRegex(base_tango.BaseNoDisponible, "sin base"):
                base_tango.usos_lista(2, 6)

    def test_consulta_que_falla(self):
        with BaseFalsa([("FROM GVA08", ErrorSQL("Invalid column name 'X'"))]).parche():
            with self.assertRaisesRegex(base_tango.BaseNoDisponible, "Invalid column"):
                base_tango.usos_lista(2, 6)

    def test_comprobantes(self):
        filas = [{"T_COMP": "FAC", "N_COMP": "A000100001234", "FECHA_EMIS": "2007-03-01", "COD_CLIENT": "METALI",
                  "RAZON_CLIENTE": "METALIZA S.A.", "IMPORTE": 1500.5, "MON_CTE": True, "OTRA": 1}]
        b = BaseFalsa([("FROM GVA12", filas)])
        with b.parche():
            cs = base_tango.comprobantes_lista(6, 2007)
        self.assertEqual(cs[0]["tipo"], "Factura")
        self.assertEqual(cs[0]["numero"], "A 0001-00001234")
        self.assertEqual(cs[0]["importe"], 1500.5)
        self.assertIn("NRO_DE_LIS = 6 AND YEAR(f.FECHA_EMIS) = 2007", b.todo)

    def test_renglones_validan_el_comprobante(self):
        for t, n in (("FAC", "A0001' OR 1=1"), ("FACTURA", "A000100001234"), ("", "")):
            with self.assertRaises(ValueError):
                base_tango.renglones_comprobante(t, n)
        filas = [{"N_RENGL_V": 2, "COD_ARTICU": "B", "CANTIDAD": 1},
                 {"N_RENGL_V": 1, "COD_ARTICU": "A", "CANTIDAD": 3, "PRECIO_NET": 10, "DESC_ARTICULO": "Zinc"}]
        b = BaseFalsa([("FROM GVA53", filas)])
        with b.parche():
            rs = base_tango.renglones_comprobante("fac", "A000100001234")
        self.assertEqual([r["codigo"] for r in rs], ["A", "B"])
        self.assertEqual(rs[0]["descripcion"], "Zinc")
        self.assertIn("T_COMP = 'FAC' AND r.N_COMP = 'A000100001234'", b.todo)

    def test_movimientos(self):
        filas = [{"C_T_COMP": "REM", "C_N_COMP": "R000800000110", "C_FECHA": "2026-11-14", "C_CLIENTE": "METALIZA S.A.",
                  "TIPO_MOV": "S", "CANTIDAD": 25, "COD_DEPOSI": " 1", "N_PARTIDA": "HIST-PO0001"},
                 {"C_T_COMP": "AJU", "C_N_COMP": " 000100000012", "C_FECHA": "2026-11-10", "TIPO_MOV": "E", "CANTIDAD": 55.5}]
        # la consulta mas completa falla (columna que no existe): se usa la siguiente
        b = BaseFalsa([("NOMBRE_SUC", ErrorSQL("Invalid object name 'STA22'")), ("FROM STA20", filas)])
        with b.parche():
            ms = base_tango.movimientos_articulo(" 01029071 ")
        self.assertEqual(len(b.sqls), 2)
        self.assertIn("r.COD_ARTICU = '01029071'", b.sqls[1])
        self.assertEqual((ms[0]["tipo"], ms[0]["cantidad"], ms[0]["tercero"], ms[0]["partida"], ms[0]["deposito"]),
                         ("Remito", -25, "METALIZA S.A.", "HIST-PO0001", "1"))
        self.assertEqual((ms[1]["tipo"], ms[1]["cantidad"], ms[1]["entrada"]), ("Ajuste", 55.5, True))

    def test_movimientos_si_fallan_todas(self):
        with BaseFalsa([("FROM STA20", ErrorSQL("sin STA20"))]).parche():
            with self.assertRaisesRegex(base_tango.BaseNoDisponible, "Movimientos: sin STA20"):
                base_tango.movimientos_articulo("01029071")

    def test_movimientos_codigo_invalido(self):
        for malo in ("X'; DROP TABLE STA11 --", "", "A" * 30, "$(calc)"):
            with self.assertRaises(ValueError):
                base_tango.movimientos_articulo(malo)

    def test_remitos_de_un_pedido(self):
        filas = [{"T_COMP": "REM", "N_COMP": "R000800000110", "FECHA": "2026-11-14", "COD_ARTICU": "ZINC", "CANTIDAD": 50, "TIPO_MOV": "S"},
                 {"T_COMP": "REM", "N_COMP": "R000800000110", "FECHA": "2026-11-14", "COD_ARTICU": "METCO", "CANTIDAD": 5, "TIPO_MOV": "S"},
                 {"T_COMP": "DEV", "N_COMP": "R000800000115", "FECHA": "2026-11-18", "COD_ARTICU": "ZINC", "CANTIDAD": 2, "TIPO_MOV": "E"}]
        b = BaseFalsa([("INFORMATION_SCHEMA", [{"t": "STA20", "c": "NRO_PEDIDO"}]),
                       ("FROM GVA106", ErrorSQL("Invalid object name 'GVA106'")),
                       ("FROM STA20", filas)])
        with b.parche():
            r = base_tango.remitos_pedido("31")
        self.assertIn("WHERE r.NRO_PEDIDO = (SELECT NRO_PEDIDO FROM GVA21 WHERE ID_GVA21 = 31)", b.todo)
        self.assertTrue(r["relacion"])
        self.assertEqual(r["columnas"], ["STA20.NRO_PEDIDO"])
        self.assertEqual([(c["tipo"], c["numero"], len(c["renglones"])) for c in r["comprobantes"]],
                         [("Remito", "R 0008-00000110", 2), ("Devolución", "R 0008-00000115", 1)])
        self.assertEqual(r["comprobantes"][1]["renglones"][0]["cantidad"], -2)       # la devolucion resta
        with self.assertRaises(ValueError):
            base_tango.remitos_pedido("31; DROP TABLE GVA21")

    def test_remitos_por_gva106(self):
        b = BaseFalsa([("FROM GVA106", [{"T_COMP": "REM", "N_COMP": "R000800000110", "COD_ARTICU": "ZINC", "CANTIDAD": 50, "TIPO_MOV": "S"}])])
        with b.parche():
            r = base_tango.remitos_pedido(31)
        self.assertEqual(len(b.sqls), 2)                                  # columnas + GVA106, nada mas
        self.assertEqual(r["comprobantes"][0]["renglones"][0]["cantidad"], 50)

    def test_remitos_sin_relacion(self):
        b = BaseFalsa([("INFORMATION_SCHEMA", [{"t": "STA14", "c": "COD_PEDIDO_X"}]), ("FROM GVA106", ErrorSQL("no"))])
        with b.parche():
            r = base_tango.remitos_pedido(31)
        self.assertEqual((r["relacion"], r["comprobantes"], r["columnas"]), (False, [], ["STA14.COD_PEDIDO_X"]))


class TestDesdeOtraPC(unittest.TestCase):
    def setUp(self):
        base_tango._cache.clear()

    def test_reconoce_el_servidor(self):
        with mock.patch.object(base_tango, "_servidor_tango", return_value=("desktop-b11ba4h", 8085)):
            with mock.patch.object(base_tango.socket, "gethostname", return_value="DESKTOP-B11BA4H"):
                self.assertTrue(base_tango.es_servidor())
            with mock.patch.object(base_tango.socket, "gethostname", return_value="SC"):
                self.assertFalse(base_tango.es_servidor())

    def test_otra_pc_le_pide_al_servidor(self):
        import io, json
        resp = io.BytesIO(json.dumps({"ok": True, "datos": {"cotizaciones": [], "facturas_por_anio": []}}).encode())
        with mock.patch.object(base_tango, "es_servidor", return_value=False), \
             mock.patch.object(base_tango, "_servidor_tango", return_value=("desktop-b11ba4h", 8085)), \
             mock.patch.object(base_tango.urllib.request, "urlopen", return_value=resp) as u, \
             mock.patch.object(base_tango, "_correr") as local:
            d = base_tango.usos_lista(2, 6)
        local.assert_not_called()
        self.assertEqual(u.call_args[0][0], "http://desktop-b11ba4h:8085/api/base/usos?id=2&nro=6")
        self.assertEqual(d["cotizaciones"], [])

    def test_error_del_servidor_se_muestra(self):
        import io, json
        resp = io.BytesIO(json.dumps({"ok": False, "error": "sin permiso"}).encode())
        with mock.patch.object(base_tango, "es_servidor", return_value=False), \
             mock.patch.object(base_tango, "_servidor_tango", return_value=("srv", 8085)), \
             mock.patch.object(base_tango.urllib.request, "urlopen", return_value=resp):
            with self.assertRaisesRegex(base_tango.BaseNoDisponible, "sin permiso"):
                base_tango.comprobantes_lista(6, 2007)

    def test_servidor_responde_siempre_local(self):
        with mock.patch.object(base_tango, "_usos_local", return_value={"x": 1}) as loc:
            self.assertEqual(base_tango.responder_remoto("usos", {"id": ["2"], "nro": ["6"]}), {"x": 1})
        loc.assert_called_once_with(2, 6)
        with self.assertRaises(ValueError):
            base_tango.responder_remoto("borrar", {})


if __name__ == "__main__":
    unittest.main()


class TestAduana(unittest.TestCase):
    def setUp(self):
        base_tango._cache.clear()
        p = mock.patch.object(base_tango.sys, "platform", "win32"); p.start(); self.addCleanup(p.stop)
        q = mock.patch.object(base_tango, "es_servidor", return_value=True); q.start(); self.addCleanup(q.stop)

    def test_arma_la_consulta_y_limpia_vacios(self):
        b = BaseFalsa([
            ("FROM CPA65", [{"ID_CARPETA": "0000100000979", "OBS": ""}]),
            ("FROM STA08", [{"N_DESPACHO": "26001IC04", "FECHA": "2026-08-10"}]),
            ("FROM CPA77", ErrorSQL("Invalid object name 'CPA77'")),
            ("NOM_PROVEE LIKE '%ADUANA%'", [{"COD_PROVEE": "ADUANA", "NOM_PROVEE": "ADUANA"}]),
            ("FROM CPA04", [{"T_COMP": "FAC", "N_COMP": "A000100001234", "COD_PROVEE": "ADUANA", "IMPORTE": 100.5, "FILLER_1": "x", "VACIO": None}]),
            ("INFORMATION_SCHEMA.COLUMNS", [{"t": "CPA14", "c": c} for c in ("T_COMP", "N_COMP", "COD_PROVEE", "COD_CTA", "IMPORTE")]),
            ("FROM CPA14", [{"T_COMP": "FAC", "COD_CTA": "1274", "IMPORTE": 50}]),
        ])
        with b.parche():
            d = base_tango.aduana_carpeta(979)
        self.assertIn("RIGHT(RTRIM(ID_CARPETA), 8) = '00000979'", b.todo)
        self.assertIn("ID_CARPETA IN ('0000100000979')", b.todo)
        self.assertIn("COD_PROVEE IN ('ADUANA') AND FECHA_EMIS BETWEEN DATEADD(day, -60, '2026-08-10')", b.todo)
        self.assertIn("FROM CPA14 WHERE (T_COMP = 'FAC' AND N_COMP = 'A000100001234' AND COD_PROVEE = 'ADUANA')", b.todo)
        self.assertNotRegex(b.todo.upper(), r"\b(INSERT|UPDATE|DELETE|DROP|ALTER)\b")
        self.assertEqual(d["cpa77"], [])
        self.assertIn("CPA77", d["cpa77_error"])
        self.assertEqual(d["comprobantes"], [{"T_COMP": "FAC", "N_COMP": "A000100001234", "COD_PROVEE": "ADUANA", "IMPORTE": 100.5}])
        self.assertEqual(d["imputaciones"]["CPA14"][0]["COD_CTA"], "1274")
        self.assertEqual(d["tablas_con_cuenta"], [{"tabla": "CPA14", "cuentas": "COD_CTA", "columnas": 5}])
        self.assertEqual(d["carpetas"], [{"ID_CARPETA": "0000100000979"}])

    def test_carpeta_invalida(self):
        for n in (0, -1, 10 ** 9):
            with self.assertRaises(ValueError):
                base_tango.aduana_carpeta(n)

    def test_desde_otra_pc(self):
        with mock.patch.object(base_tango, "es_servidor", return_value=False), \
             mock.patch.object(base_tango, "_remoto", return_value={"ok": 1}) as r:
            base_tango.aduana_carpeta(979)
        r.assert_called_once_with("aduana", {"carpeta": 979}, tiempo=140)


class TestRadiografia(unittest.TestCase):
    def setUp(self):
        base_tango._cache.clear()
        p = mock.patch.object(base_tango.sys, "platform", "win32"); p.start(); self.addCleanup(p.stop)
        q = mock.patch.object(base_tango, "es_servidor", return_value=True); q.start(); self.addCleanup(q.stop)

    def test_lee_cada_tabla_y_sigue_si_una_falla(self):
        b = BaseFalsa([
            ("INFORMATION_SCHEMA.COLUMNS", [{"t": "CPA65", "c": "ID_CARPETA", "tipo": "varchar"}]),
            ("FROM CPA65", [{"ID_CARPETA": "0000100000979", "OBS": ""}]),
            ("FROM CPA66", [{"ID_CARPETA": "0000100000979", "COD_ARTICU": "1001063"}]),
            ("FROM CPA68", [{"ID_CARPETA": "0000100000979", "ID_EMBARQU": 55}]),
            ("FROM CPA69", ErrorSQL("Invalid object name 'CPA69'")),
            ("FROM CPA67", [{"ID_EMBARQU": 55, "FECHA_PUER": "2026-12-10"}]),
            ("FROM CPA71", [{"ID_DISTRIB": 7, "COD_GASTO": "FLE"}]),
            ("FROM CPA75", [{"TCOMP_IN_C": "FAC", "NCOMP_IN_C": "00123"}]),
            ("FROM STA08", [{"ID_STA08": 9, "N_PARTIDA": "P1"}]),
        ])
        with b.parche():
            d = base_tango.radiografia_carpetas([979])
        self.assertIn("RIGHT(RTRIM(ID_CARPETA), 8) = '00000979'", b.todo)
        self.assertIn("CPA67 WHERE ID_EMBARQU IN ('55')", b.todo)
        self.assertIn("CPA74 WHERE ID_DISTRIB IN ('7')", b.todo)
        self.assertIn("STA10 WHERE ID_STA08 IN (9)", b.todo)
        self.assertIn("a.COD_ARTICU IN ('1001063')", b.todo)
        self.assertIn("IN ('00123')", b.todo)
        self.assertIn("CPA69", d["errores"])
        self.assertEqual(d["tablas"]["CPA65"], [{"ID_CARPETA": "0000100000979"}])
        self.assertEqual(d["filas"]["CPA67"], 1)
        self.assertEqual(d["columnas"]["CPA65"], ["ID_CARPETA (varchar)"])

    def test_sin_numeros_trae_las_ultimas(self):
        b = BaseFalsa()
        with b.parche():
            d = base_tango.radiografia_carpetas([])
        self.assertIn("SELECT TOP 6 ID_CPA65 FROM CPA65 ORDER BY ID_CPA65 DESC", b.todo)
        self.assertEqual(d["error"], "No encontré esas carpetas.")

    def test_numeros_invalidos(self):
        for lista in ([0], [10 ** 9], list(range(1, 9))):
            with self.assertRaises(ValueError):
                base_tango.radiografia_carpetas(lista)

    def test_desde_otra_pc(self):
        with mock.patch.object(base_tango, "es_servidor", return_value=False), \
             mock.patch.object(base_tango, "_remoto", return_value={}) as r:
            base_tango.radiografia_carpetas([979, 980])
        r.assert_called_once_with("radiografia", {"carpetas": "979,980"}, tiempo=200)


class TestRadiografiaTango(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(base_tango.sys, "platform", "win32"); p.start(); self.addCleanup(p.stop)
        p = mock.patch.object(base_tango, "es_servidor", return_value=True); p.start(); self.addCleanup(p.stop)

    def test_todos_los_grupos_son_solo_lectura(self):
        # BaseFalsa rechaza cualquier SQL que no pase validar_lectura
        b = BaseFalsa([("WHERE c.COLUMN_NAME = 'CAMPOS_ADICIONALES'", [{"TABLA": "GVA14"}]),
                       ("FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME", [{"c": "COD_CLIENT", "tipo": "varchar"}]),
                       ("AS CON_DATOS FROM", [{"TOTAL": 10, "CON_DATOS": 2}]),
                       ("SELECT COUNT(*) AS TOTAL, SUM", [{"TOTAL": 10, "c0": 7}])])
        with b.parche():
            for grupo in base_tango.GRUPOS_RADIOGRAFIA_TANGO:
                d = base_tango.radiografia_tango(grupo)
                self.assertEqual(d["grupo"], grupo)
                self.assertEqual(d["errores"], {})
        self.assertIn("SELECT TOP 3000 * FROM GVA10", b.todo)
        self.assertIn("FROM sys.tables", b.todo)

    def test_campos_adicionales_en_uso(self):
        b = BaseFalsa([("WHERE c.COLUMN_NAME = 'CAMPOS_ADICIONALES'", [{"TABLA": "STA08"}, {"TABLA": "MEDIDA"},
                                                                       {"TABLA": "MAL; NOMBRE"}]),
                       ("AS CON_DATOS FROM [STA08]", [{"TOTAL": 1087, "CON_DATOS": 40}]),
                       ("AS CON_DATOS FROM [MEDIDA]", [{"TOTAL": 24, "CON_DATOS": 0}]),
                       ("AS XML FROM [STA08]", [{"XML": "<CAMPOS_ADICIONALES><CA_DESHABILITADA>N</CA_DESHABILITADA></CAMPOS_ADICIONALES>"}]),
                       ("FROM CAMPO", [{"IDCAMPO": 1, "NOMBRE": "DESHABILITADA", "OBLIGATORIO": False}])])
        with b.parche():
            d = base_tango.radiografia_tango("campos")
        uso = d["tablas"]["uso_campos_adicionales"]
        self.assertEqual([u["TABLA"] for u in uso], ["STA08"])          # sin datos o con nombre raro: afuera
        self.assertEqual(uso[0]["CON_DATOS"], 40)
        self.assertIn("CA_DESHABILITADA", uso[0]["EJEMPLOS"][0])
        self.assertNotIn("MAL; NOMBRE", b.todo)
        self.assertEqual(d["tablas"]["CAMPO"], [{"IDCAMPO": 1, "NOMBRE": "DESHABILITADA", "OBLIGATORIO": False}])

    def test_columnas_con_datos(self):
        b = BaseFalsa([("TABLE_NAME = 'STA11'", [{"c": "COD_ARTICU", "tipo": "varchar"}, {"c": "PUNTO_PEDI", "tipo": "decimal"},
                                                 {"c": "ROW_VERSION", "tipo": "timestamp"}, {"c": "MAL-NOMBRE", "tipo": "int"}]),
                       ("FROM [STA11]", [{"TOTAL": 3592, "c0": 3592, "c1": 0}])])
        with b.parche():
            d = base_tango.radiografia_tango("maestros")
        self.assertEqual(d["tablas"]["STA11"], [
            {"COLUMNA": "COD_ARTICU", "TIPO": "varchar", "CON_DATOS": 3592, "TOTAL": 3592},
            {"COLUMNA": "PUNTO_PEDI", "TIPO": "decimal", "CON_DATOS": 0, "TOTAL": 3592}])
        self.assertIn("[PUNTO_PEDI] <> 0", b.todo)
        self.assertNotIn("ROW_VERSION", b.todo.split("FROM [STA11]")[0].split("INFORMATION_SCHEMA")[-1])

    def test_una_consulta_que_falla_no_corta_el_resto(self):
        b = BaseFalsa([("FROM GVA17", ErrorSQL("Invalid column name 'ID_GVA10'")), ("FROM GVA01", [{"COND_VTA": 1}])])
        with b.parche():
            d = base_tango.radiografia_tango("ventas")
        self.assertIn("Invalid column", d["errores"]["uso_listas_precios"])
        self.assertEqual(d["tablas"]["GVA01"], [{"COND_VTA": 1}])

    def test_textos_largos_se_cortan(self):
        with BaseFalsa([("FROM sys.triggers", [{"CODIGO": "x" * 5000}])]).parche():
            d = base_tango.radiografia_tango("catalogo")
        self.assertTrue(d["tablas"]["triggers_codigo"][0]["CODIGO"].endswith("(5000 caracteres)"))

    def test_grupo_desconocido(self):
        for grupo in ("", "nada", "ventas; DROP"):
            with self.assertRaises(ValueError):
                base_tango.radiografia_tango(grupo)
        with self.assertRaises(ValueError):
            base_tango.responder_remoto("radiografia_tango", {"grupo": ["nada"]})

    def test_desde_otra_pc(self):
        with mock.patch.object(base_tango, "es_servidor", return_value=False), \
             mock.patch.object(base_tango, "_remoto", return_value={}) as r:
            base_tango.radiografia_tango("Ventas")
        r.assert_called_once_with("radiografia_tango", {"grupo": "ventas"}, tiempo=900)


class TestServidorViejo(unittest.TestCase):
    def test_avisa_que_el_servidor_esta_desactualizado(self):
        import io, json
        resp = io.BytesIO(json.dumps({"ok": False, "error": "Consulta desconocida."}).encode())
        with mock.patch.object(base_tango, "_servidor_tango", return_value=("srv", 8085)), \
             mock.patch.object(base_tango.urllib.request, "urlopen", return_value=resp):
            with self.assertRaisesRegex(base_tango.BaseNoDisponible, "versión anterior"):
                base_tango._remoto("aduana", {"carpeta": 979})


class TestCuentaCliente(unittest.TestCase):
    """Cuenta corriente de un cliente (como el Panel de clientes de Tango), con los números de SCIPIO."""
    CLIENTE = [{"COD_CLIENT": "SCIPIO", "RAZON_SOCI": "AMG SCIPIONI SERV. IND. SRL", "SALDO_CC": 23314581.52,
                "SALDO_DOC": 19897565.43, "CUPO_CREDI": 999999.0, "FECHA_INHA": "1800-01-01T00:00:00"}]

    def test_saldo_cupo_y_credito(self):
        from herramienta_tango.base_tango import armar_cuenta
        r = armar_cuenta({"cliente": self.CLIENTE, "comprobantes": [], "gva46_columnas": []})
        self.assertEqual((r["saldo_cc"], r["deudas_documentadas"], r["cupo"]), (23314581.52, 19897565.43, 999999.0))
        self.assertEqual(r["total_deuda"], 43212146.95)
        self.assertEqual(r["credito_disponible"], -42212147.95)
        self.assertIsNone(r["fecha_inhabilitacion"])
        self.assertIsNone(r["vencimientos"])                       # la tabla de cuotas no estaba

    def test_ultimos_12_meses(self):
        from herramienta_tango.base_tango import armar_cuenta
        comp = [{"T_COMP": "FAC", "N": 10, "IMPORTE": 1000.0}, {"T_COMP": "N/C", "N": 1, "IMPORTE": 100.0},
                {"T_COMP": "REC", "N": 3, "IMPORTE": 700.0}, {"T_COMP": "FAC", "ESTADO": "ANU", "N": 1, "IMPORTE": 5000.0}]
        m = armar_cuenta({"cliente": self.CLIENTE, "comprobantes": comp})["ultimos_12_meses"]
        self.assertEqual((m["ventas_netas"], m["facturas"]["n"], m["cobranzas"]["importe"]), (900.0, 10, 700.0))

    def test_vencimientos_solo_si_cierran_con_el_saldo(self):
        from herramienta_tango.base_tango import armar_cuenta
        cuotas = [{"T_COMP": "FAC", "N_COMP": "A0000300012972", "FECHA_VTO": "2026-10-29", "IMPORTE_VT": 9103585.90, "F_EMIS": "2026-09-29"},
                  {"T_COMP": "FAC", "N_COMP": "A0000300013100", "FECHA_VTO": "2026-12-20", "IMPORTE_VT": 14210995.62, "F_EMIS": "2026-11-20"}]
        r = armar_cuenta({"cliente": self.CLIENTE, "cuotas": cuotas}, hoy="2026-11-30")
        v = r["vencimientos"]
        self.assertEqual((v["vencida"], v["a_vencer"]), (9103585.9, 14210995.62))
        self.assertEqual(v["mas_antigua"]["comprobante"], "FAC A 0003-00012972")
        r = armar_cuenta({"cliente": self.CLIENTE, "cuotas": cuotas[:1]}, hoy="2026-11-30")
        self.assertIsNone(r["vencimientos"])
        self.assertIn("no cierran", r["vencimientos_motivo"])

    def test_codigo_invalido(self):
        from herramienta_tango.base_tango import _validar_cliente
        with self.assertRaises(ValueError):
            _validar_cliente("X'; DROP")


class TestFacturasSinRemito(unittest.TestCase):
    """Factura hecha sobre el pedido antes del remito (el cliente paga primero) y si esta pagada."""

    def test_facturas_del_pedido_con_pago(self):
        datos = {"filas": [], "facturas": [], "relacion": True,
                 "facturas_pedido": [{"T_COMP": "FAC", "N_FAC": "A000300013100", "ID_PEDIDO": 44, "FECHA": "2026-12-05", "ESTADO_STK": "P"},
                                     {"T_COMP": "FAC", "N_FAC": "A000300013101", "ID_PEDIDO": 45, "FECHA": "2026-12-06", "ESTADO_STK": "P"},
                                     {"T_COMP": "FAC", "N_FAC": "A000300013102", "ID_PEDIDO": 46, "FECHA": "2026-12-06", "ESTADO_STK": "P"}],
                 "pagos": [{"T_COMP": "FAC", "N_FAC": "A000300013100", "CUOTAS": 1, "PENDIENTE": 1500.5},
                           {"T_COMP": "FAC", "N_FAC": "A000300013101", "CUOTAS": 2, "PENDIENTE": 0}]}
        base_tango._cache.clear()
        with mock.patch.object(base_tango, "_correr", return_value=datos):
            r = base_tango._remitos_con_pedido_local()
        base_tango._cache.clear()
        f44, f45, f46 = (r["facturas_pedido"][k][0] for k in ("44", "45", "46"))
        self.assertTrue(f44["sin_entregar"])
        self.assertEqual((f44["pagada"], f44["pendiente"]), (False, 1500.5))
        self.assertIs(f45["pagada"], True)
        self.assertIsNone(f46["pagada"])            # sin cuotas: no se sabe, no se da por pagada
