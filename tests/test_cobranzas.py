"""Cobranzas: deuda por factura (GVA12 + cuotas GVA46 - aplicado GVA07), creditos a cuenta, cheques en cartera."""
import datetime
import unittest
from unittest import mock

from herramienta_tango import base_tango, cobranzas

HOY = datetime.date(2026, 12, 17)


def cliente(cod, saldo, **extra):
    return dict({"COD_CLIENT": cod, "RAZON_SOCI": cod + " SA", "SALDO_CC": saldo, "SALDO_DOC": 0, "CUPO_CREDI": 0,
                 "E_MAIL": "", "MAIL_DE": "", "TELEFONO_1": "", "TELEFONO_MOVIL": "", "HORARIO_COBRANZA": "", "COD_VENDED": "1"}, **extra)


def deb(cod, n, fecha, importe, t="FAC", mon=True):
    return {"COD_CLIENT": cod, "T_COMP": t, "N_COMP": n, "FECHA_EMIS": fecha, "IMPORTE": importe, "MON_CTE": mon}


class TestCobranzas(unittest.TestCase):
    def test_cuotas_y_pago_parcial(self):
        # Factura de 300 en 3 cuotas de 100; se pagaron 150: se cancela la 1ra y media 2da (la mas vieja primero)
        datos = {"clientes": [cliente("SUL", 150)],
                 "debitos": [deb("SUL", "A0000300013000", "2026-10-01", 300)],
                 "cuotas": [{"T_COMP": "FAC", "N_COMP": "A0000300013000", "FECHA_VTO": "2026-12-31", "IMPORTE_VT": 100},
                            {"T_COMP": "FAC", "N_COMP": "A0000300013000", "FECHA_VTO": "2026-10-31", "IMPORTE_VT": 100},
                            {"T_COMP": "FAC", "N_COMP": "A0000300013000", "FECHA_VTO": "2026-11-30", "IMPORTE_VT": 100}],
                 "aplicado": [{"T_COMP": "FAC", "N_COMP": "A0000300013000", "IMPORTE": 150}],
                 "vendedores": [{"COD_VENDED": "1", "NOMBRE_VEN": "BRUNO"}]}
        c = cobranzas.armar(datos, HOY)["clientes"][0]
        self.assertEqual([(x["vencimiento"], x["pendiente"], x["dias_vencida"], x["cuota"]) for x in c["comprobantes"]],
                         [("2026-11-30", 50.0, 17, "2 de 3"), ("2026-12-31", 100.0, 0, "3 de 3")])
        self.assertEqual((c["vencido"], c["a_vencer"], c["diferencia"], c["vendedor"]), (50.0, 100.0, 0.0, "BRUNO"))
        self.assertEqual(c["comprobantes"][0]["numero"], "A 00003-00013000")

    def test_credito_a_cuenta_cubre_la_mas_vieja(self):
        # Recibo a cuenta sin aplicar por 80: cubre la factura vieja (sin cuotas: vence el dia que se emitio)
        datos = {"clientes": [cliente("BUST", 20)],
                 "debitos": [deb("BUST", "A1", "2026-09-01", 80), deb("BUST", "A2", "2026-12-15", 20)],
                 "creditos": [{"COD_CLIENT": "BUST", "T_COMP": "REC", "N_COMP": "0000100019000", "FECHA_EMIS": "2026-09-10", "IMPORTE": 100, "USADO": 20}]}
        c = cobranzas.armar(datos, HOY)["clientes"][0]
        self.assertEqual([x["n_comp"] for x in c["comprobantes"]], ["A2"])
        self.assertEqual((c["sin_imputar"], c["a_favor"], c["vencido"], c["diferencia"]), (80.0, 0.0, 20.0, 0.0))

    def test_diferencia_con_el_saldo_de_tango(self):
        datos = {"clientes": [cliente("FADEAS", 1000)], "debitos": [deb("FADEAS", "A1", "2026-12-01", 600)]}
        c = cobranzas.armar(datos, HOY)["clientes"][0]
        self.assertEqual((c["saldo"], c["diferencia"]), (1000.0, 400.0))

    def test_sin_deuda_no_aparece_y_redondeo(self):
        datos = {"clientes": [cliente("NADA", 0), cliente("CENT", 0)],
                 "debitos": [deb("CENT", "A1", "2026-01-01", 100)],
                 "aplicado": [{"T_COMP": "FAC", "N_COMP": "A1", "IMPORTE": 99.6}]}       # quedan 40 centavos
        self.assertEqual(cobranzas.armar(datos, HOY)["clientes"], [])

    def test_cheques_mails_y_totales(self):
        datos = {"clientes": [cliente("SCIPIO", 0, MAIL_DE="info@scipioni.com.ar ;martin@scipioni.com.ar",
                                      HORARIO_COBRANZA="Martin <martin@scipioni.com.ar>; pagos@scipioni.com.ar")],
                 "cheques": [{"COD_CLIENT": "SCIPIO", "ESTADO": "C", "N_CHEQUE": 38, "IMPORTE_CH": 1000, "FECHA_CHEQ": "2026-12-20",
                              "FECHA_REC": "2026-12-01", "RAZON_EMIS": "SCIPIONI", "TIPO_CHEQU": "E", "N_COMP_REC": "0000100019820"},
                             {"COD_CLIENT": "SCIPIO", "ESTADO": "C", "N_CHEQUE": 39, "IMPORTE_CH": 500, "FECHA_CHEQ": "2027-02-15"},
                             {"COD_CLIENT": "SCIPIO", "ESTADO": "R", "N_CHEQUE": 7, "IMPORTE_CH": 50, "FECHA_RECH": "2026-06-01"}],
                 "cobros": [{"COD_CLIENT": "SCIPIO", "N_COMP": "0000100019820", "FECHA_EMIS": "2026-12-01", "IMPORTE": 1500},
                            {"COD_CLIENT": "SCIPIO", "N_COMP": "0000100019700", "FECHA_EMIS": "2026-08-01", "IMPORTE": 10}]}
        r = cobranzas.armar(datos, HOY)
        c = r["clientes"][0]
        self.assertEqual(c["mails"], ["info@scipioni.com.ar", "martin@scipioni.com.ar", "pagos@scipioni.com.ar"])
        self.assertEqual([x["numero"] for x in c["cheques"]], ["38", "39"])
        self.assertTrue(c["cheques"][0]["electronico"])
        self.assertEqual(len(c["rechazados"]), 1)
        self.assertEqual(c["ultimo_cobro"]["numero"], "00001-00019820")
        self.assertEqual((r["totales"]["cheques"], r["totales"]["cheques_semana"]), (1500.0, 1000.0))

    def test_orden_primero_lo_vencido(self):
        datos = {"clientes": [cliente("A", 500), cliente("B", 100)],
                 "debitos": [deb("A", "A1", "2026-12-16", 500), deb("B", "B1", "2026-11-01", 100)],
                 "cuotas": [{"T_COMP": "FAC", "N_COMP": "A1", "FECHA_VTO": "2027-01-15", "IMPORTE_VT": 500}]}
        r = cobranzas.armar(datos, HOY)
        self.assertEqual([c["codigo"] for c in r["clientes"]], ["B", "A"])
        self.assertEqual(r["totales"]["tramos"], {"31 a 60 días": 100.0})

    def test_sql_solo_lee_y_sigue_si_falla_una_parte(self):
        textos = []

        def q(t):
            textos.append(t)
            if t.startswith("SELECT COD_GVA14"):
                raise RuntimeError("sin permiso")
            return []
        d = cobranzas.sql(q)
        self.assertEqual(d["cheques_error"], "sin permiso")
        for t in textos:
            self.assertTrue(t.lstrip().upper().startswith("SELECT"), t)
            for palabra in ("INSERT", "UPDATE ", "DELETE", "EXEC", ";"):
                self.assertNotIn(palabra, t.upper())
        self.assertEqual(cobranzas.armar(d, HOY)["avisos"], ["No se pudo leer cheques: sin permiso"])

    def test_demo_y_otra_pc(self):
        with mock.patch.object(base_tango, "_es_demo", return_value=True):
            self.assertEqual(base_tango.cobranzas()["clientes"], [])
        with mock.patch.object(base_tango, "_es_demo", return_value=False), \
             mock.patch.object(base_tango, "es_servidor", return_value=False), \
             mock.patch.object(base_tango, "_remoto", return_value={}) as remoto:
            base_tango.cobranzas(forzar=True)
        remoto.assert_called_once_with("cobranzas", {"refrescar": "1"})


if __name__ == "__main__":
    unittest.main()
