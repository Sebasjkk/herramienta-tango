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

    def test_po_del_renglon(self):
        self.assertEqual((self.i["1001448"]["po"], self.i["1000299"]["po"]), ("0979", "0980"))
        self.assertIsNone(self.d["po"])

    def test_no_es_pdf(self):
        with self.assertRaises(invoice_ocr.InvoiceIlegible):
            invoice_ocr.ocr_pdf(b"hola")


class TestInvoiceReal(unittest.TestCase):
    """Lo que se vio en invoices reales: PO en la cabecera, escaneo torcido, Total net price y recargos negativos."""
    def test_po_de_la_cabecera_y_total_net_price(self):
        d = invoice_ocr.armar({"paginas": [pagina([
            [(.48, "Proforma invoice")],
            [(.48, "Invoice Number"), (.7, "Date")],
            [(.48, "99351191"), (.7, "09.12.2026")],
            [(.1, "Heredia 478"), (.48, "Your Reference no."), (.7, "Date")],
            [(.1, "1427 BUENOS AIRES"), (.48, "PO 981"), (.7, "26.11.2026")],
            [(.07, "3"), (.11, "1030506 (Plant 3004)"), (.28, "Metco Aluminum 1100 15ga 50lb (C)")],
            [(.11, "Origin / Tariff no."), (.28, "DE / 7605290000")],
            [(.28, "Total item price"), (.57, "300 LB"), (.71, "4.44"), (.83, "1,332.00")],
            [(.28, "Titanium Surcharge"), (.57, "300 LB"), (.71, "-0.09"), (.83, "-27.00")],
            [(.28, "Net price"), (.57, "300 LB"), (.71, "4.35"), (.83, "1,305.00")],
            [(.28, "Import Tariff 8,000 %"), (.83, "104.40")],
            [(.28, "Total net price"), (.57, "300 LB"), (.71, "4.70"), (.83, "1,409.40")],
            [(.06, "Total items"), (.81, "1,409.40")],
        ])]})
        x = d["items"][0]
        self.assertEqual((d["po"], x["po"], x["precio"], x["total"], d["avisos"]), ("981", "981", 4.70, 1409.40, []))
        self.assertEqual([r["total"] for r in x["recargos"]], [-27.0, 104.40])

    def test_escaneo_torcido(self):
        # la pagina baja 1 px cada 100 hacia la derecha: el total queda 16 px mas abajo que su etiqueta
        p = pagina([
            [(.48, "Invoice Number")], [(.48, "99349906"), (.7, "20.11.2026")],
            [(.11, "1001448 (Plant 3004)"), (.28, "7GH Regulator")],
            [(.28, "Total item price"), (.57, "2 PC"), (.71, "10.00"), (.83, "20.00")],
            [(.11, "Batch"), (.28, "30777")],
            [(.06, "Total items"), (.81, "20.00")]])
        p["palabras"] = [[x, y + x // 100, t] for x, y, t in p["palabras"]]
        d = invoice_ocr.armar({"paginas": [p]})
        self.assertEqual((d["total"], d["items"][0]["total"], d["items"][0]["lote"]), (20.0, 20.0, "30777"))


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
        d = invoice_ocr.guardar("0000100001037", {"numero": "99349906", "items": [{"sap": "1001448"}]}, "invoice.pdf",
                                "ana", pdf=b"%PDF-1", ocr={"paginas": []})
        self.assertEqual((d["archivo"], d["numero"], d["cargado_por"], d["reemplazo"]), ("invoice.pdf", "99349906", "ana", False))
        self.assertEqual(invoice_ocr.pdf(d["id"]), ("invoice.pdf", b"%PDF-1"))
        # otro invoice: se suma (un pedido que viene en dos embarques)
        e = invoice_ocr.guardar("0000100001037", {"numero": "2", "items": []}, "otro.pdf")
        self.assertEqual([x["numero"] for x in invoice_ocr.guardados()["0000100001037"]], ["99349906", "2"])
        # el mismo numero otra vez: reemplaza al anterior y borra su PDF
        f = invoice_ocr.guardar("0000100001037", {"numero": "099349906", "items": []}, "de nuevo.pdf")
        self.assertTrue(f["reemplazo"])
        self.assertEqual([x["numero"] for x in invoice_ocr.guardados()["0000100001037"]], ["2", "099349906"])
        with self.assertRaises(FileNotFoundError):
            invoice_ocr.pdf(d["id"])
        # el mismo invoice en otra carpeta: se guarda y avisa
        g = invoice_ocr.guardar("0000100001040", {"numero": "2", "items": []}, "x.pdf")
        self.assertEqual(g["otras_carpetas"], ["0000100001037"])
        self.assertTrue(invoice_ocr.borrar("0000100001037", e["id"]))
        self.assertEqual([x["numero"] for x in invoice_ocr.guardados()["0000100001037"]], ["099349906"])
        self.assertTrue(invoice_ocr.borrar("0000100001037"))
        self.assertFalse(invoice_ocr.borrar("0000100001037"))
        self.assertEqual(list(invoice_ocr.guardados()), ["0000100001040"])

    def test_formato_viejo_un_invoice_por_carpeta(self):
        from herramienta_tango import config
        import json
        (config.CARPETA / "invoices.json").write_text(json.dumps({"0000100001037": {"numero": "1", "items": []}}), encoding="utf-8")
        g = invoice_ocr.guardados()
        self.assertEqual((g["0000100001037"][0]["numero"], g["0000100001037"][0]["id"]), ("1", "v1-1"))
        with self.assertRaises(FileNotFoundError):
            invoice_ocr.pdf("v1-1")
        with self.assertRaises(FileNotFoundError):
            invoice_ocr.pdf("../config")

    def test_sin_carpeta(self):
        with self.assertRaises(ValueError):
            invoice_ocr.guardar("", {}, "x.pdf")


if __name__ == "__main__":
    unittest.main()
