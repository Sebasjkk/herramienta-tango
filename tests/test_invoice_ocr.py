"""Invoice de Oerlikon leido por OCR: renglones, recargos, columnas y lo que se completa del remito."""
import unittest

from herramienta_tango import invoice_ocr

ANCHO = 2000


def pagina(filas):
    """filas: [[(x 0-1, texto), ...], ...] -> el formato del OCR (palabras con x en pixeles e y)."""
    palabras = []
    for i, fila in enumerate(filas):
        for x, t in fila:
            for k, w in enumerate(t.split()):
                palabras.append([int(x * ANCHO) + k * 30, 100 + i * 40, w])
    return {"ancho": ANCHO, "alto": 2826, "palabras": palabras}


INVOICE = pagina([
    [(.55, "Proforma invoice")],
    [(.48, "Invoice Number"), (.7, "Date")],
    [(.48, "99349906"), (.7, "20.11.2026")],
    [(.07, "1"), (.11, "1001448 (Plant 3004)"), (.28, "7GH Hydrogen Multi-Stage Regulator")],
    [(.11, "Origin / Tariff no."), (.28, "US / 8481100090")],
    [(.28, "Total item price"), (.71, "416.26"), (.83, "416.26")],                  # sin la cantidad: sale de total / precio
    [(.11, "Your purchase order no."), (.28, "po 0979")],
    [(.07, "5"), (.11, "1000299 (Plant 3004)"), (.28, "METCO 307NS POWDER 5 lb")],
    [(.11, "Origin I Tariff no."), (.28, "CA 17504000010")],                         # la barra leida como 1
    [(.11, "Your purchase order no."), (.28, "PO 0980")],
    [(.11, "Batch"), (.28, "30777")],
    [(.28, "Total item price"), (.57, "40 LB"), (.71, "47.82"), (.83, "1,912.80")],
    [(.28, "Nickel Surcharge"), (.57, "40 LB"), (.71, "2.83"), (.83, "113.20")],
    [(.28, "Net price"), (.57, "40 LB"), (.71, "50.65"), (.83, "2,026.00")],
    [(.07, "10"), (.11, "1001200 (Plant 3004)"), (.28, "COMPLETE UNIT 5P-II GUN")],
    [(.28, "Total item price"), (.71, "4.795.14"), (.82, "4,795.14")],             # punto de miles
    [(.07, "19"), (.11, "1084120 (Plant 3004)"), (.28, "9MB63-TF Electrode Assembly")],
    [(.28, "Total item price"), (.72, "81 RI"), (.83, "409.05")],                  # precio ilegible
    [(.06, "Total items"), (.81, "7,646.45")],
])
REMITO = pagina([
    [(.55, "Delivery Note")],
    [(.06, "000130"), (.13, "1084120 9MB63-TF Electrode"), (.68, "5 PC"), (.88, "5 PC")],
    [(.06, "000010"), (.13, "1001448 7GH Hydrogen"), (.68, "1 PC"), (.88, "1 PC")],
])


class TestInvoice(unittest.TestCase):
    def setUp(self):
        self.d = invoice_ocr.armar({"paginas": [INVOICE, REMITO]})
        self.i = {x["sap"]: x for x in self.d["items"]}

    def test_cabecera_y_total(self):
        self.assertEqual((self.d["numero"], self.d["fecha"], self.d["total"], self.d["suma"]), ("99349906", "20.11.2026", 7646.45, 7646.45))
        self.assertEqual(list(self.i), ["1001448", "1000299", "1001200", "1084120"])
        self.assertEqual(self.d["avisos"], [])

    def test_renglon_simple_sin_cantidad(self):
        x = self.i["1001448"]
        self.assertEqual((x["cantidad"], x["unidad"], x["precio"], x["posicion"], x["origen"], x["po"]), (1, "PC", 416.26, "8481100090", "US", "0979"))
        self.assertEqual(x["descripcion"], "7GH Hydrogen Multi-Stage Regulator")

    def test_recargos_vale_el_neto(self):
        x = self.i["1000299"]
        self.assertEqual((x["cantidad"], x["unidad"], x["precio"], x["total"], x["lote"], x["posicion"], x["origen"]),
                         (40, "LB", 50.65, 2026.0, "30777", "7504000010", "CA"))
        self.assertEqual([r["concepto"] for r in x["recargos"]], ["Nickel Surcharge"])

    def test_numero_con_punto_de_miles(self):
        self.assertEqual((self.i["1001200"]["precio"], self.i["1001200"]["cantidad"]), (4795.14, 1))

    def test_lo_ilegible_sale_del_remito(self):
        x = self.i["1084120"]
        self.assertEqual((x["cantidad"], x["unidad"], x["precio"], x.get("del_remito")), (5, "PC", 81.81, True))

    def test_avisa_si_no_suma(self):
        p = dict(INVOICE, palabras=[w if w[2] != "7,646.45" else [w[0], w[1], "9,999.00"] for w in INVOICE["palabras"]])
        d = invoice_ocr.armar({"paginas": [p, REMITO]})
        self.assertIn("puede haber un renglón mal leído", d["avisos"][0])

    def test_sin_renglones(self):
        d = invoice_ocr.armar({"paginas": [REMITO]})
        self.assertEqual(d["items"], [])
        self.assertIn("No encontré renglones", d["avisos"][0])

    def test_no_es_pdf(self):
        with self.assertRaises(invoice_ocr.InvoiceIlegible):
            invoice_ocr.ocr_pdf(b"hola")


class TestGuardados(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from herramienta_tango import config
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        p = mock.patch.object(config, "CARPETA", Path(self.dir.name))
        p.start(); self.addCleanup(p.stop)
        e = mock.patch.dict("os.environ", {"HERRAMIENTA_TANGO_DEMO": ""})
        e.start(); self.addCleanup(e.stop)

    def test_guardar_leer_y_borrar(self):
        self.assertEqual(invoice_ocr.guardados(), {})
        d = invoice_ocr.guardar("0000100001037", {"numero": "99349906", "items": [{"sap": "1001448"}]}, "invoice.pdf")
        self.assertEqual((d["archivo"], d["numero"]), ("invoice.pdf", "99349906"))
        self.assertEqual(list(invoice_ocr.guardados()), ["0000100001037"])
        invoice_ocr.guardar("0000100001037", {"numero": "2", "items": []}, "otro.pdf")     # otro invoice: reemplaza
        self.assertEqual(invoice_ocr.guardados()["0000100001037"]["numero"], "2")
        self.assertTrue(invoice_ocr.borrar("0000100001037"))
        self.assertFalse(invoice_ocr.borrar("0000100001037"))
        self.assertEqual(invoice_ocr.guardados(), {})

    def test_sin_carpeta(self):
        with self.assertRaises(ValueError):
            invoice_ocr.guardar("", {}, "x.pdf")


if __name__ == "__main__":
    unittest.main()
