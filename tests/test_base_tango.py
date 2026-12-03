"""Pruebas de la lectura de la base de Tango (sin SQL real: se simula PowerShell)."""
import os
import subprocess
import unittest
from unittest import mock

from herramienta_tango import base_tango


def salida(stdout="", stderr="", rc=0):
    return subprocess.CompletedProcess([], rc, stdout, stderr)


class TestBaseTango(unittest.TestCase):
    def setUp(self):
        base_tango._cache.clear()
        p_simple = mock.patch.dict(os.environ, {"HERRAMIENTA_TANGO_SQL_SIMPLE": "1"}); p_simple.start(); self.addCleanup(p_simple.stop)
        p = mock.patch.object(base_tango.sys, "platform", "win32"); p.start(); self.addCleanup(p.stop)

    def test_fuera_de_windows(self):
        with mock.patch.object(base_tango.sys, "platform", "linux"):
            with self.assertRaises(base_tango.BaseNoDisponible):
                base_tango.usos_lista(2, 6)

    def test_lee_y_normaliza(self):
        js = '{"cotizaciones":{"numero":"BA3213"},"cotizaciones_total":1,"facturas_por_anio":null}'
        with mock.patch.object(base_tango.subprocess, "run", return_value=salida("aviso\n" + js)) as run:
            d = base_tango.usos_lista("2", "6")
        self.assertEqual(d["cotizaciones"], [{"numero": "BA3213"}])     # una sola fila llega como objeto
        self.assertEqual(d["facturas_por_anio"], [])
        script = run.call_args[0][0][-1]
        self.assertIn("WHERE q.ID_GVA10 = 2", script)
        self.assertIn("NRO_DE_LIS = 6", script)
        self.assertNotIn("INSERT", script.upper().replace("INSERTAR", ""))
        with mock.patch.object(base_tango.subprocess, "run") as run2:     # segunda vez sale de la cache
            base_tango.usos_lista(2, 6)
        run2.assert_not_called()

    def test_ids_solo_enteros(self):
        with self.assertRaises(ValueError):
            base_tango.usos_lista("2; DROP TABLE GVA10", 6)

    def test_sin_permiso(self):
        with mock.patch.object(base_tango.subprocess, "run",
                               return_value=salida(stderr="Login failed for user 'NT AUTHORITY\\SYSTEM'.", rc=1)):
            with self.assertRaisesRegex(base_tango.BaseNoDisponible, "permiso"):
                base_tango.usos_lista(2, 6)

    def test_powershell_falla(self):
        with mock.patch.object(base_tango.subprocess, "run", side_effect=subprocess.TimeoutExpired("powershell", 40)):
            with self.assertRaises(base_tango.BaseNoDisponible):
                base_tango.usos_lista(2, 6)

    def test_comprobantes(self):
        js = ('{"filas":[{"T_COMP":"FAC","N_COMP":"A000100001234","FECHA_EMIS":"2007-03-01","COD_CLIENT":"METALI",'
              '"RAZON_CLIENTE":"METALIZA S.A.","IMPORTE":1500.5,"MON_CTE":true,"OTRA":1}]}')
        with mock.patch.object(base_tango.subprocess, "run", return_value=salida(js)) as run:
            cs = base_tango.comprobantes_lista(6, 2007)
        self.assertEqual(cs[0]["tipo"], "Factura")
        self.assertEqual(cs[0]["numero"], "A 0001-00001234")
        self.assertEqual(cs[0]["importe"], 1500.5)
        self.assertIn("NRO_DE_LIS = 6 AND YEAR(f.FECHA_EMIS) = 2007", run.call_args[0][0][-1])

    def test_renglones_validan_el_comprobante(self):
        for t, n in (("FAC", "A0001' OR 1=1"), ("FACTURA", "A000100001234"), ("", "")):
            with self.assertRaises(ValueError):
                base_tango.renglones_comprobante(t, n)
        js = '{"filas":[{"N_RENGL_V":2,"COD_ARTICU":"B","CANTIDAD":1},{"N_RENGL_V":1,"COD_ARTICU":"A","CANTIDAD":3,"PRECIO_NET":10,"DESC_ARTICULO":"Zinc"}]}'
        with mock.patch.object(base_tango.subprocess, "run", return_value=salida(js)) as run:
            rs = base_tango.renglones_comprobante("fac", "A000100001234")
        self.assertEqual([r["codigo"] for r in rs], ["A", "B"])
        self.assertEqual(rs[0]["descripcion"], "Zinc")
        self.assertIn("T_COMP = 'FAC' AND r.N_COMP = 'A000100001234'", run.call_args[0][0][-1])


    def test_movimientos(self):
        js = ('{"consulta":1,"filas":[{"C_T_COMP":"REM","C_N_COMP":"R000800000110","C_FECHA":"2026-11-14","C_CLIENTE":"METALIZA S.A.",'
              '"TIPO_MOV":"S","CANTIDAD":25,"COD_DEPOSI":" 1","N_PARTIDA":"HIST-PO0001"},'
              '{"C_T_COMP":"AJU","C_N_COMP":" 000100000012","C_FECHA":"2026-11-10","TIPO_MOV":"E","CANTIDAD":55.5}]}')
        with mock.patch.object(base_tango.subprocess, "run", return_value=salida(js)) as run:
            ms = base_tango.movimientos_articulo(" 01029071 ")
        script = run.call_args[0][0][-1]
        self.assertIn("r.COD_ARTICU = '01029071'", script)
        self.assertNotIn("UPDATE", script.upper())
        self.assertEqual((ms[0]["tipo"], ms[0]["cantidad"], ms[0]["tercero"], ms[0]["partida"], ms[0]["deposito"]),
                         ("Remito", -25, "METALIZA S.A.", "HIST-PO0001", "1"))
        self.assertEqual((ms[1]["tipo"], ms[1]["cantidad"], ms[1]["entrada"]), ("Ajuste", 55.5, True))

    def test_movimientos_codigo_invalido(self):
        for malo in ("X'; DROP TABLE STA11 --", "", "A" * 30, "$(calc)"):
            with self.assertRaises(ValueError):
                base_tango.movimientos_articulo(malo)


    def test_remitos_de_un_pedido(self):
        js = ('{"columnas":["STA20.NRO_PEDIDO"],"relacion":true,"filas":['
              '{"T_COMP":"REM","N_COMP":"R000800000110","FECHA":"2026-11-14","COD_ARTICU":"ZINC","CANTIDAD":50,"TIPO_MOV":"S"},'
              '{"T_COMP":"REM","N_COMP":"R000800000110","FECHA":"2026-11-14","COD_ARTICU":"METCO","CANTIDAD":5,"TIPO_MOV":"S"},'
              '{"T_COMP":"DEV","N_COMP":"R000800000115","FECHA":"2026-11-18","COD_ARTICU":"ZINC","CANTIDAD":2,"TIPO_MOV":"E"}]}')
        with mock.patch.object(base_tango.subprocess, "run", return_value=salida(js)) as run:
            r = base_tango.remitos_pedido("31")
        self.assertIn("WHERE ID_GVA21 = 31", run.call_args[0][0][-1])
        self.assertTrue(r["relacion"])
        self.assertEqual([(c["tipo"], c["numero"], len(c["renglones"])) for c in r["comprobantes"]],
                         [("Remito", "R 0008-00000110", 2), ("Devolución", "R 0008-00000115", 1)])
        self.assertEqual(r["comprobantes"][1]["renglones"][0]["cantidad"], -2)       # la devolucion resta
        with self.assertRaises(ValueError):
            base_tango.remitos_pedido("31; DROP TABLE GVA21")

    def test_remitos_sin_relacion(self):
        js = '{"columnas":"STA14.COD_PEDIDO_X","relacion":false,"filas":[]}'
        with mock.patch.object(base_tango.subprocess, "run", return_value=salida(js)):
            r = base_tango.remitos_pedido(31)
        self.assertEqual((r["relacion"], r["comprobantes"], r["columnas"]), (False, [], ["STA14.COD_PEDIDO_X"]))


class TestDesdeOtraPC(unittest.TestCase):
    def setUp(self):
        base_tango._cache.clear()
        p_simple = mock.patch.dict(os.environ, {"HERRAMIENTA_TANGO_SQL_SIMPLE": "1"}); p_simple.start(); self.addCleanup(p_simple.stop)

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


class TrabajadorAbierto(unittest.TestCase):
    def setUp(self):
        base_tango._cache.clear()
        e = mock.patch.dict(os.environ); e.start(); self.addCleanup(e.stop)
        os.environ.pop("HERRAMIENTA_TANGO_SQL_SIMPLE", None)
        p = mock.patch.object(base_tango.sys, "platform", "win32"); p.start(); self.addCleanup(p.stop)

    def test_usa_el_powershell_abierto(self):
        with mock.patch.object(base_tango._trabajador, "correr", return_value={"x": 1}) as t, \
             mock.patch.object(base_tango.subprocess, "run") as run:
            self.assertEqual(base_tango._correr("$out"), {"x": 1})
        t.assert_called_once()
        run.assert_not_called()

    def test_si_falla_usa_un_powershell_aparte(self):
        with mock.patch.object(base_tango._trabajador, "correr", return_value=None), \
             mock.patch.object(base_tango.subprocess, "run", return_value=salida('{"x": 2}')) as run:
            self.assertEqual(base_tango._correr("$out"), {"x": 2})
        run.assert_called_once()


class GrupoDeTrabajadores(unittest.TestCase):
    def test_si_uno_esta_ocupado_usa_el_siguiente(self):
        g = base_tango._Grupo(2)
        with mock.patch.object(g._trabajadores[0], "correr", return_value=base_tango._OCUPADO), \
             mock.patch.object(g._trabajadores[1], "correr", return_value={"x": 3}) as segundo:
            self.assertEqual(g.correr("$out", 5), {"x": 3})
        segundo.assert_called_once()

    def test_si_uno_falla_no_prueba_los_demas(self):
        g = base_tango._Grupo(2)
        with mock.patch.object(g._trabajadores[0], "correr", return_value=None), \
             mock.patch.object(g._trabajadores[1], "correr") as segundo:
            self.assertIsNone(g.correr("$out", 5))
        segundo.assert_not_called()

    def test_todos_ocupados(self):
        g = base_tango._Grupo(2)
        for t in g._trabajadores:
            t._lock.acquire()
        self.assertIsNone(g.correr("$out", 5))

    def test_las_consultas_no_usan_exit(self):
        # exit cierra el PowerShell que queda abierto: la consulta se perderia y se correria dos veces
        import re
        for nombre, valor in vars(base_tango).items():
            if isinstance(valor, str) and "$out" in valor:
                self.assertIsNone(re.search(r"\bexit\b", valor), nombre)


class TestAduana(unittest.TestCase):
    def setUp(self):
        base_tango._cache.clear()
        p = mock.patch.object(base_tango.sys, "platform", "win32"); p.start(); self.addCleanup(p.stop)
        q = mock.patch.object(base_tango, "es_servidor", return_value=True); q.start(); self.addCleanup(q.stop)
        p_simple = mock.patch.dict(os.environ, {"HERRAMIENTA_TANGO_SQL_SIMPLE": "1"}); p_simple.start(); self.addCleanup(p_simple.stop)

    def test_arma_la_consulta_y_limpia_vacios(self):
        js = ('{"carpetas":{"ID_CARPETA":"0000100000979","OBS":""},"despachos":[{"N_DESPACHO":"26001IC04","FECHA":"2026-08-10"}],'
              '"cpa77":null,"proveedores_aduana":{"COD_PROVEE":"ADUANA","NOM_PROVEE":"ADUANA"},'
              '"comprobantes":[{"T_COMP":"FAC","N_COMP":"A000100001234","IMPORTE":100.5,"FILLER_1":"x","VACIO":null}],'
              '"tablas_con_cuenta":{"tabla":"CPA14","cuentas":"COD_CTA","columnas":20},'
              '"imputaciones":{"CPA14":{"T_COMP":"FAC","COD_CTA":"1274","IMPORTE":50}}}')
        with mock.patch.object(base_tango.subprocess, "run", return_value=salida(js)) as run:
            d = base_tango.aduana_carpeta(979)
        script = run.call_args[0][0][-1]
        self.assertIn("RIGHT(RTRIM(ID_CARPETA), 8) = '00000979'", script)
        self.assertNotRegex(script.upper(), r"\b(INSERT|UPDATE|DELETE|DROP|ALTER)\b")
        self.assertEqual(d["cpa77"], [])
        self.assertEqual(d["comprobantes"], [{"T_COMP": "FAC", "N_COMP": "A000100001234", "IMPORTE": 100.5}])
        self.assertEqual(d["imputaciones"]["CPA14"][0]["COD_CTA"], "1274")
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
