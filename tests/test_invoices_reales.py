"""Invoices reales (anonimizados) en tests/invoices/: el programa los tiene que seguir leyendo igual.

Cada .json lo arma scripts/anonimizar_invoice.py con lo que leyo el OCR de Windows de un invoice de verdad.
Si el proveedor cambia el formato del invoice, se suma un caso nuevo y esta prueba muestra que se rompe.
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import anonimizar_invoice  # noqa: E402
from herramienta_tango import invoice_ocr  # noqa: E402

CARPETA = Path(__file__).resolve().parent / "invoices"


def casos():
    return sorted(CARPETA.glob("*.json")) if CARPETA.is_dir() else []


class TestInvoicesReales(unittest.TestCase):
    def test_cada_invoice_se_lee_como_se_reviso(self):
        if not casos():
            self.skipTest("Todavía no hay invoices reales en tests/invoices (ver scripts/anonimizar_invoice.py).")
        for ruta in casos():
            with self.subTest(ruta.name):
                caso = json.loads(ruta.read_text(encoding="utf-8"))
                leido = anonimizar_invoice.esperado(invoice_ocr.armar(caso["ocr"]))
                self.assertEqual(leido, caso["esperado"])
                self.assertEqual(leido["formato"], "oerlikon", "No reconoció el formato del invoice")


class TestAnonimizar(unittest.TestCase):
    def test_quita_cabecera_y_pie_y_se_lee_igual(self):
        from test_invoice_ocr import INVOICE, REMITO, pagina
        cab = pagina([[(.1, "Oerlikon Metco (US) Inc. 1101 Prospect Ave")], [(.1, "Westbury NY 11590 ventas@ejemplo.com")]])
        pie = pagina([[(.1, "Bank: Ejemplo Bank IBAN 123456789")]])
        # la cabecera arriba de todo y el pie abajo, en la misma pagina que los renglones
        primera = {"ancho": INVOICE["ancho"], "alto": INVOICE["alto"],
                   "palabras": [[x, y - 90, t] for x, y, t in cab["palabras"]] + INVOICE["palabras"]
                   + [[x, y + 2000, t] for x, y, t in pie["palabras"]]}
        ocr = {"paginas": [primera, REMITO]}
        anon = anonimizar_invoice.anonimizar(ocr)
        palabras = " ".join(str(p[2]) for pg in anon["paginas"] for p in pg["palabras"])
        for dato in ("Prospect", "Westbury", "ventas@ejemplo.com", "IBAN", "123456789"):
            self.assertNotIn(dato, palabras)
        self.assertEqual(anonimizar_invoice.esperado(invoice_ocr.armar(anon)), anonimizar_invoice.esperado(invoice_ocr.armar(ocr)))


if __name__ == "__main__":
    unittest.main()
