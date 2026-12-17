"""Tablero de importaciones: etapas y que falta, con carpetas armadas como las reales del 14/12/2026."""

import datetime
import unittest

from herramienta_tango import control_importaciones, importaciones, tablero_importaciones as t

HOY = datetime.date(2026, 12, 14)


def _cab(corto, estado, apertura, ref, prov="OERLIK"):
    return {"ID_CARPETA": f"00001{int(corto):08d}", "ESTADO_CAR": estado, "FEC_APERT": apertura, "MON_CTE": False,
            "MON_ORIGEN": "D.M.", "COTIZ": 1615, "OBSERVACIO": ref, "COD_PROVEE": prov, "NOMBRE_PROVEEDOR": prov}


def _ren(corto, n, cod, pedido, nac, puerto="1800-01-01", **extra):
    return {"ID_CARPETA": f"00001{int(corto):08d}", "RENGL_CARP": n, "COD_ARTICU": cod, "CANT_PEDID": pedido, "CANT_NACIO": nac,
            "CANT_FACTU": pedido, "PREC_ORIG": 10, "CAN_EQUIVA": 1, "FEC_P_PUER": puerto, "CERRADO": False, **extra}


def _emb(corto, ide, guia, sale, puerto):
    return {"ID_CARPETA": f"00001{int(corto):08d}", "ID_EMBARQU": ide, "CONOC_EMBA": guia, "FECHA_EMBA": sale, "FECHA_PUER": puerto}


DATOS = {
    "carpetas": [
        _cab("979", "C", "2026-09-22", "PO.979"),
        _cab("9791", "V", "2026-11-25", "PO.979/1"),
        _cab("980", "C", "2026-11-06", "PO.980"),
        _cab("52032", "C", "2026-08-27", "ORDEN 0009", "POLYME"),
        _cab("981", "A", "2026-12-01", "PO 981"),
        _cab("982", "V", "2026-12-05", "PO 982"),
        _cab("700", "A", "2024-01-10", "PO 700"),
        _cab("975", "V", "2026-10-01", "PO 975"),
    ],
    "renglones": [
        _ren("979", 1, "1000143", 2, 2, FEC_NACION="2026-10-16"),
        _ren("979", 2, "1000262", 9, 3, FEC_NACION="2026-10-16"),     # faltaron 6: siguieron en la 9791
        _ren("9791", 1, "1000262", 6, 0, "2027-02-10"),
        _ren("980", 1, "1001448", 176.67, 0, "2026-12-15"),
        _ren("52032", 1, "9000542", 1539.11, 0, "2026-11-30"),
        _ren("981", 1, "1000143", 5, 0),
        _ren("982", 1, "1000143", 5, 0, "2027-01-20"),
        _ren("700", 1, "1000143", 5, 0),
        _ren("975", 1, "1000143", 10, 4, FEC_NACION="2026-11-20"),
        _ren("975", 2, "1000262", 10, 0),
    ],
    "despachos": [
        {"ID_CARPETA": "0000100000979", "N_DESPACHO": "26073IC04115196E", "N_PARTIDA": "97899", "FECHA": "2026-10-16"},
        {"ID_CARPETA": "0000100000975", "N_DESPACHO": "26073IC04115999E", "N_PARTIDA": "", "FECHA": "2026-11-20"},
    ],
    "embarques": [
        _emb("979", 344, "K231225", "2026-10-13", "2026-10-16"),
        _emb("980", 349, "K675562", "2026-12-02", "2026-12-10"),
        _emb("9791", 349, "K675562", "2026-12-02", "2026-12-10"),
        _emb("52032", 346, "PIAC49480", "2026-11-27", "2026-12-04"),
        _emb("982", 350, "K677232", "2026-12-12", "2026-12-20"),
    ],
    "embarque_renglones": [
        {"ID_CARPETA": "0000100000980", "ID_EMBARQU": 349, "CANTIDAD": 176.67, "CANT_NACIO": 0},
        {"ID_CARPETA": "0000100009791", "ID_EMBARQU": 349, "CANTIDAD": 4, "CANT_NACIO": 0},
    ],
    "comprobantes": [
        {"ID_CARPETA": "0000100000980", "IMP_CARPET": 12807.3, "TCOMP_IN_C": "FP", "NCOMP_IN_C": 34329.0, "T_COMP": "FAC",
         "N_COMP": "E0000930835683", "FECHA_EMIS": "2026-11-25", "COD_GASTO": "PRE", "ESTADO": "PEN", "NOM_PROVEE": "OERLIKON"},
        {"ID_CARPETA": "0000100000979", "IMP_CARPET": 7.92, "TCOMP_IN_C": "FP", "NCOMP_IN_C": 34209, "T_COMP": "FAC",
         "N_COMP": "E2607304115196", "FECHA_EMIS": "2026-10-16", "COD_GASTO": "DES", "ESTADO": "CAN", "NOM_PROVEE": "DESPACHANTE"},
        {"ID_CARPETA": "0000100000979", "IMP_CARPET": 9788.78, "TCOMP_IN_C": "FP", "NCOMP_IN_C": 34189, "T_COMP": "FAC",
         "N_COMP": "E0000930828210", "FECHA_EMIS": "2026-09-29", "COD_GASTO": "PRE", "ESTADO": "PAG", "NOM_PROVEE": "OERLIKON"},
    ],
    "gastos": [{"ID_CARPETA": "0000100000979", "COD_GASTO": "DES", "DESC_GASTO": "Gastos de Despacho", "IMPORTE": 7.92, "PENDIENTE": 0}],
    "saldos": [{"ID_CARPETA": "0000100000979", "N_PARTIDA": "97899", "SALDO": 3, "DESPACHADO": 5, "ARTICULOS": 2}],
}


def _tablero(dhl=None, calculos=None):
    datos = importaciones.armar(DATOS, hoy=HOY)
    control = control_importaciones.controlar(datos, {}, calculos or [], dhl, hoy=HOY)
    r = t.armar(control, dhl, hoy=HOY)
    return r, {c["corto"]: c for c in r["carpetas"]}


class TestDatosDeLaCarpeta(unittest.TestCase):
    def setUp(self):
        self.car = {c["corto"]: c for c in importaciones.armar(DATOS, hoy=HOY)["carpetas"]}

    def test_cumplida_no_es_terminada(self):
        """'C' en Tango no quiere decir que llego: 980 y 52032 estan en C sin nada nacionalizado."""
        self.assertEqual((self.car["980"]["estado_texto"], self.car["980"]["cerrada"]), ("Cumplida", False))
        self.assertFalse(self.car["52032"]["cerrada"])

    def test_carpeta_de_saldo(self):
        self.assertEqual(self.car["9791"]["saldo_de"], "979")
        self.assertEqual(self.car["979"]["saldos_en"], ["9791"])
        self.assertTrue(self.car["979"]["cerrada"])          # lo que falto siguio en la 9791
        a = importaciones.armar(DATOS, hoy=HOY)["articulos"]["1000262"]
        # los 6 que faltan se cuentan una sola vez: en la 9791, no tambien en la 979
        self.assertEqual([(x["corto"], x["falta"]) for x in a["carpetas_en_camino"]], [("9791", 6.0), ("975", 10.0)])

    def test_embarque_con_dos_carpetas(self):
        e = self.car["980"]["embarques"][0]
        self.assertEqual((e["conocimiento"], e["cantidad"], e["otras_carpetas"]), ("K675562", 176.67, ["9791"]))
        self.assertEqual(self.car["9791"]["embarques"][0]["otras_carpetas"], ["980"])

    def test_comprobantes_gastos_y_saldos(self):
        comp = self.car["979"]["comprobantes"]
        self.assertEqual([(x["tipo"], x["numero"], x["estado_texto"]) for x in comp],
                         [("proveedor", "E0000930828210", "Pagada"), ("gasto", "E2607304115196", "Cancelada")])
        self.assertEqual(self.car["980"]["comprobantes"][0]["interno"], "34329")
        self.assertEqual(self.car["979"]["gastos"], [{"codigo": "DES", "descripcion": "Gastos de Despacho", "importe": 7.92, "sin_repartir": 0.0}])
        d = self.car["979"]["despachos"][0]
        self.assertEqual((d["partida"], d["entro"], d["queda"]), ("97899", 5.0, 3.0))
        self.assertEqual(self.car["980"]["renglones"][0]["puerto_prevista"], "2026-12-15")


class TestTablero(unittest.TestCase):
    def test_etapas(self):
        r, car = _tablero()
        etapas = {k: c["etapa"] for k, c in car.items()}
        self.assertEqual(etapas, {"979": "costo", "9791": "esperando", "980": "esperando", "52032": "esperando",
                                  "981": "pedida", "982": "viaje", "700": "vieja", "975": "despachada"})
        self.assertEqual(r["cuantas"]["esperando"], 3)
        # esperando: la que llego hace mas tiempo primero (Polymet, el 4/12)
        self.assertEqual([c["corto"] for c in r["carpetas"] if c["etapa"] == "esperando"], ["52032", "980", "9791"])

    def test_llegada_del_embarque_es_prevista(self):
        _, car = _tablero()
        c = car["980"]
        self.assertEqual(c["llegada"], {"fecha": "2026-12-10", "confirmada": False, "fuente": "embarque"})
        self.assertEqual(c["resumen"], "Llegada prevista para el 10/12/2026, según el embarque. Falta el despacho.")
        self.assertEqual(c["faltas"][0]["accion"], "Cargar el despacho en Tango")
        self.assertTrue(c["faltas"][0]["urgente"])
        self.assertEqual(car["982"]["resumen"], "Embarcó el 12/12/2026. Llega el 20/12/2026, según el embarque.")

    def test_dhl_confirma_la_llegada(self):
        dhl = {"carpetas": {"0000100000982": [{"ok": True, "etapa": "llego", "guia": "K677232", "ultimo": {"fecha": "2026-12-13T10:00"}}]}}
        _, car = _tablero(dhl)
        self.assertEqual(car["982"]["etapa"], "esperando")
        self.assertEqual(car["982"]["llegada"]["fuente"], "DHL")
        self.assertTrue(car["982"]["resumen"].startswith("Llegó el 13/12/2026 según DHL (K677232)"))

    def test_despachada_con_falta_y_partida_sin_numero(self):
        _, car = _tablero()
        c = car["975"]
        self.assertEqual(c["resumen"], "Despacho del 20/11/2026: llegó el 20% de lo pedido.")
        acciones = [f["accion"] for f in c["faltas"]]
        self.assertEqual(acciones[0], "Poner el número de partida en Tango")       # lo urgente primero
        self.assertIn("carpeta de saldo (PO.975/1)", acciones[1])
        self.assertIn("La factura del proveedor no está atada", c["faltas"][2]["texto"])

    def test_para_cerrar_sin_costo(self):
        datos = dict(DATOS, despachos=DATOS["despachos"] + [{"ID_CARPETA": "0000100000981", "N_DESPACHO": "X", "N_PARTIDA": "P9", "FECHA": "2026-12-10"}],
                     renglones=[_ren("981", 1, "1000143", 5, 5, FEC_NACION="2026-12-10")] + [x for x in DATOS["renglones"] if "981" not in x["ID_CARPETA"][-3:]])
        control = control_importaciones.controlar(importaciones.armar(datos, hoy=HOY), {}, [], None, hoy=HOY)
        car = {c["corto"]: c for c in t.armar(control, None, hoy=HOY)["carpetas"]}
        self.assertEqual(car["981"]["etapa"], "costo")
        self.assertEqual(car["981"]["faltas"][0]["href"], "/costos?carpeta=981")
        # con el costo completo, terminada
        calc = [{"id": 1, "carpeta_corto": "981", "referencia": "", "completo": True, "pendientes": []}]
        control = control_importaciones.controlar(importaciones.armar(datos, hoy=HOY), {}, calc, None, hoy=HOY)
        car = {c["corto"]: c for c in t.armar(control, None, hoy=HOY)["carpetas"]}
        self.assertEqual(car["981"]["etapa"], "terminada")

    def test_despacho_viejo_sin_costo_es_terminada(self):
        """Despacho de hace mas de DIAS_COSTO: de antes de usar Costos, no se pide el costo."""
        _, car = _tablero()
        self.assertEqual(car["979"]["etapa"], "costo")       # despacho del 16/10: hace 59 dias
        self.assertEqual(car["979"]["resumen"],
                         "Llegó una parte (despacho del 16/10/2026); lo que faltó siguió en la carpeta 9791. Falta el costo.")
        control = control_importaciones.controlar(importaciones.armar(DATOS, hoy=HOY), {}, [], None, hoy=HOY)
        car = {c["corto"]: c for c in t.armar(control, None, hoy=HOY + datetime.timedelta(days=100))["carpetas"]}
        self.assertEqual(car["979"]["etapa"], "terminada")
        self.assertEqual(car["979"]["faltas"], [])

    def test_avisos_para_inicio(self):
        r, car = _tablero()
        av = {a["tipo"]: a for a in r["avisos"]}
        self.assertEqual(list(av), ["llego", "partida", "costo"])
        self.assertEqual((av["llego"]["n"], av["llego"]["urgente"], av["llego"]["href"]), (3, True, "/importaciones"))
        self.assertEqual(av["llego"]["carpetas"], ["52032", "980", "9791"])
        self.assertEqual((av["costo"]["n"], av["costo"]["href"]), (1, "/importaciones?ver=" + car["979"]["id"]))
        self.assertEqual(av["costo"]["titulo"], "Carpeta para cerrar: falta el costo")

    def test_envios_y_datos_de_dhl(self):
        envios = [{"ok": True, "etapa": "en_viaje", "guia": "K677232"}]
        dhl = {"configurado": True, "leyenda": "x", "cargadas": {"0000100000982": ["K677232"]},
               "carpetas": {"0000100000982": envios}}
        r, car = _tablero(dhl)
        self.assertEqual(car["982"]["envios"], envios)
        self.assertEqual(car["981"]["envios"], [])
        self.assertEqual(r["info_dhl"], {"configurado": True, "leyenda": "x", "cargadas": {"0000100000982": ["K677232"]}})
        self.assertIsNone(_tablero()[0]["info_dhl"])


if __name__ == "__main__":
    unittest.main()
