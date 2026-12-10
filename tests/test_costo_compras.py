"""Historial de costos de compra (STA_AUDITORIA_COSTO_COMPRA)."""
import datetime
import unittest

from herramienta_tango import costo_compras

HOY = datetime.date(2026, 12, 10)


def fila(**k):
    base = {"ID": 1, "FECHA": "2026-12-01T00:00:00", "COD_PROVEE": "P1", "NOMBRE": "PROV", "T_COMP": "FAC", "N_COMP": "A1",
            "COD_ARTICU": "X1", "DESCRIPCIO": "POLVO", "COTIZACION": 1000, "U_L_ANT": 0, "U_E_ANT": 10, "U_L_ACT": 0, "U_E_ACT": 11,
            "REP_ANT": 10, "REP_ACT": 11}
    return {**base, **k}


class TestCostoCompras(unittest.TestCase):
    def test_variacion_en_dolares_y_suba_fuerte(self):
        d = costo_compras.armar({"cambios": [fila(), fila(ID=2, U_E_ACT=12, FECHA="2026-12-05")]}, HOY)
        a, b = d["cambios"]                                   # la mas nueva primero
        self.assertEqual((a["id"], a["variacion"], a["fuerte"], a["dias"]), (2, 20.0, True, 5))
        self.assertEqual((b["variacion"], b["fuerte"], b["comprobante"]), (10.0, True, "FAC A1"))

    def test_compra_en_pesos_pasa_por_la_cotizacion(self):
        d = costo_compras.armar({"cambios": [fila(U_E_ANT=0, U_E_ACT=0, U_L_ANT=10000, U_L_ACT=10500)]}, HOY)
        x = d["cambios"][0]
        self.assertEqual((x["anterior"], x["actual"], x["variacion"], x["fuerte"]), (10.0, 10.5, 5.0, False))

    def test_baja_sin_anterior_y_sin_cambios(self):
        d = costo_compras.armar({"cambios": [
            fila(ID=1, U_E_ACT=9),                                         # baja
            fila(ID=2, U_E_ANT=0, U_L_ANT=0, FECHA="2026-11-01"),          # primera compra: sin variacion
            fila(ID=3, U_E_ACT=10, REP_ACT=10, FECHA="2026-10-01"),        # nada cambio: afuera
            fila(ID=4, COD_ARTICU="", FECHA="2026-10-02"),                 # sin articulo: afuera
        ]}, HOY)
        v = {x["id"]: x for x in d["cambios"]}
        self.assertEqual(sorted(v), [1, 2])
        self.assertEqual((v[1]["variacion"], v[1]["fuerte"]), (-10.0, False))
        self.assertIsNone(v[2]["variacion"])

    def test_no_lee_quien_lo_cargo(self):
        texto = []
        costo_compras.sql(lambda q: texto.append(q) or [])
        self.assertNotIn("USUARIO", texto[0])
        self.assertNotIn("TERMINAL", texto[0])

    def test_error_de_la_consulta(self):
        def q(_):
            raise RuntimeError("Invalid object name")
        d = costo_compras.armar(costo_compras.sql(q), HOY)
        self.assertEqual((d["cambios"], d["avisos"]), ([], ["No se pudo leer el historial de costos: Invalid object name"]))


if __name__ == "__main__":
    unittest.main()
