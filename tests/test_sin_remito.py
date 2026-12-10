"""Facturas sin remito: ventas (GVA87) y compras (CPA46)."""
import datetime
import unittest

from herramienta_tango import sin_remito

HOY = datetime.date(2026, 12, 10)


def venta(n, renglon, falta, fecha="2026-12-01T00:00:00", **extra):
    return dict({"T_COMP": "FAC", "N_COMP": n, "RENGLON": renglon, "COD_ARTICU": f"A{renglon}", "CANTIDAD": 10, "FALTA": falta,
                 "PRECIO": 2.5, "FECHA": fecha, "COD_CLIENT": "C1", "NOMBRE": "CLIENTE UNO", "MON_CTE": True}, **extra)


class TestSinRemito(unittest.TestCase):
    def test_ventas_agrupadas_por_factura(self):
        d = sin_remito.armar({"ventas": [venta("A1", 2, 4), venta("A1", 1, 10), venta("A2", 1, 0),
                                         venta("A3", 1, 5, FECHA_ANU="2026-12-02T00:00:00"),
                                         venta("A4", 1, 3, fecha="2025-01-05T00:00:00")]}, HOY)
        v = {x["numero"]: x for x in d["ventas"]}
        self.assertEqual(sorted(v), ["A1", "A4"])                        # sin falta y anulada, afuera
        self.assertEqual([r["renglon"] for r in v["A1"]["renglones"]], [1, 2])
        self.assertEqual((v["A1"]["dias"], v["A1"]["vieja"], v["A1"]["importe_pendiente"], v["A1"]["moneda"]), (9, False, 35.0, "$"))
        self.assertTrue(v["A4"]["vieja"])
        self.assertEqual(d["ventas"][-1]["numero"], "A4")                # las viejas al final

    def test_compras_con_carpeta_de_importacion(self):
        compras = [{"TCOMP_IN_C": "FC", "NCOMP_IN_C": 123, "T_COMP": "FAC", "N_COMP": "A0002", "RENGLON": 1, "COD_ARTICU": "X",
                    "CANTIDAD": 5, "FALTA": 5, "FECHA": "2026-12-05", "COD_PROVEE": "P1", "NOMBRE": "PROV", "MON_CTE": False},
                   {"TCOMP_IN_C": "FC", "NCOMP_IN_C": 124.0, "T_COMP": "FAC", "N_COMP": "A0003", "RENGLON": 1, "COD_ARTICU": "Y",
                    "CANTIDAD": 5, "FALTA": 2, "FECHA": "2026-12-06", "COD_PROVEE": "P1", "NOMBRE": "PROV"}]
        d = sin_remito.armar({"compras": compras, "carpetas": [{"TCOMP_IN_C": "FC", "NCOMP_IN_C": "00000123", "ID_CARPETA": "0000100009791"}]}, HOY)
        c = {x["numero"]: x for x in d["compras"]}
        self.assertEqual((c["A0002"]["carpeta"], c["A0002"]["moneda"]), ("0000100009791", "US$"))
        self.assertIsNone(c["A0003"]["carpeta"])

    def test_error_de_una_parte(self):
        d = sin_remito.armar({"ventas": [], "compras": [], "compras_error": "Invalid column name"}, HOY)
        self.assertEqual(d["avisos"], ["No se pudieron leer las compras: Invalid column name"])

    def test_sql_sigue_si_falla_una_consulta(self):
        def q(texto):
            if "CPA46" in texto:
                raise RuntimeError("no existe CPA46")
            return [{"T_COMP": "FAC"}] if "GVA87" in texto else []
        d = sin_remito.sql(q)
        self.assertEqual((d["ventas"], d["compras"], d["compras_error"]), ([{"T_COMP": "FAC"}], [], "no existe CPA46"))


if __name__ == "__main__":
    unittest.main()
