"""Control de importaciones: paso a paso de cada carpeta, invoice contra Tango, avisos y datos para Costos."""
import datetime
import unittest

from herramienta_tango import control_importaciones as ci

HOY = datetime.date(2026, 12, 14)


def carpeta(corto, renglones, estado="V", despachos=(), embarques=(), cerrada=False, sin_movimiento=False, referencia=""):
    idc = "00001" + str(corto).zfill(8)
    return {"id": idc, "corto": str(corto), "numero": f"00001-{str(corto).zfill(8)}", "fecha": "2026-11-01", "estado": estado,
            "cerrada": cerrada, "sin_movimiento": sin_movimiento, "ultimo_movimiento": "2026-11-01", "moneda": "US$",
            "proveedor": "OERLIKON", "referencia": referencia, "guias": [], "despachos": list(despachos),
            "embarques": list(embarques),
            "renglones": [{"codigo": c, "pedido": p, "nacionalizado": n, "facturado": f, "falta": max(0, p - n),
                           "equivalencia": eq, "precio": pr} for c, p, n, f, eq, pr in renglones]}


def item(sap, cantidad, precio, unidad="PC", po=None, lote=None, total=None, posicion=None):
    return {"sap": sap, "descripcion": "x", "cantidad": cantidad, "precio": precio, "unidad": unidad, "po": po, "lote": lote,
            "total": total if total is not None else (cantidad * precio if cantidad is not None and precio is not None else None),
            "posicion": posicion, "origen": "US"}


def invoice(numero, items, cargado="2026-12-10T10:00", id_inv=None):
    return {"id": id_inv or "inv" + numero, "numero": numero, "fecha": "10.12.2026", "total": 0, "items": items, "avisos": [],
            "cargado": cargado, "archivo": f"{numero}.pdf"}


class TestComparar(unittest.TestCase):
    def test_coincide(self):
        c = carpeta(980, [("1001448", 2, 0, 0, 1, 416.26)])
        r = ci.control_invoice(c, {"items": [item("1001448", 2, 416.26)], "invoices": []})
        self.assertEqual((r["diferencias"], r["texto"]), (0, "Invoice: coincide con Tango"))
        self.assertEqual(r["filas"][0]["estado"], "ok")

    def test_mismo_sap_en_varios_lotes_se_suma(self):
        c = carpeta(980, [("1000299", 80, 0, 0, 1, 50.65)])
        r = ci.control_invoice(c, {"items": [item("1000299", 40, 50.65, "LB", lote="30777"),
                                             item("1000299", 40, 50.65, "LB", lote="30778")], "invoices": []})
        f = r["filas"][0]
        self.assertEqual((f["estado"], f["invoice"]["cantidad"], f["invoice"]["lotes"]), ("ok", 80, ["30777", "30778"]))
        self.assertIn("se sumaron", f["notas"][0])

    def test_mismo_sap_repetido_en_la_carpeta(self):
        # antes quedaba solo el ultimo renglon de la carpeta y daba "Cantidad: en Tango 30"
        c = carpeta(980, [("1001448", 20, 0, 0, 1, 10), ("1001448", 30, 0, 0, 1, 10)])
        r = ci.control_invoice(c, {"items": [item("1001448", 50, 10)], "invoices": []})
        self.assertEqual(r["filas"][0]["estado"], "ok")

    def test_libras_contra_kilos(self):
        # Tango compra en KG (equivalencia 1, unidad de stock KG) y el invoice viene en LB
        c = carpeta(980, [("1000299", 18.1437, 0, 0, 1, 111.664)])
        r = ci.control_invoice(c, {"items": [item("1000299", 40, 50.65, "LB")], "invoices": []}, {"1000299": "KG"})
        f = r["filas"][0]
        self.assertEqual(f["estado"], "ok", f["problemas"])
        self.assertAlmostEqual(f["comparado"]["cantidad"], 18.1437, places=3)
        self.assertIn("se pasó a KG", " ".join(f["notas"]))

    def test_libras_con_equivalencia_de_libras(self):
        # Tango compra en LB (equivalencia 0,4536 a KG de stock): se compara directo
        c = carpeta(980, [("1000299", 40, 0, 0, ci.LIBRA_KG, 50.65)])
        r = ci.control_invoice(c, {"items": [item("1000299", 40, 50.65, "LB")], "invoices": []}, {"1000299": "Kg"})
        self.assertEqual(r["filas"][0]["estado"], "ok")
        self.assertEqual(r["filas"][0]["tango"]["unidad_compra"], "LB")

    def test_unidad_que_no_se_puede_convertir(self):
        c = carpeta(980, [("1001448", 5, 0, 0, 1, 10)])
        r = ci.control_invoice(c, {"items": [item("1001448", 5, 10, "LB")], "invoices": []}, {"1001448": "UNI"})
        self.assertIn("Unidad distinta", r["filas"][0]["problemas"][0])

    def test_precio_y_cantidad_de_mas(self):
        c = carpeta(980, [("1", 5, 0, 0, 1, 10), ("2", 5, 0, 0, 1, 10)])
        r = ci.control_invoice(c, {"items": [item("1", 5, 10.2), item("2", 6, 10)], "invoices": []})
        self.assertEqual(r["diferencias"], 2)
        self.assertIn("Precio", r["filas"][0]["problemas"][0])
        self.assertIn("trae 6", r["filas"][1]["problemas"][0])

    def test_precio_dentro_de_la_tolerancia(self):
        c = carpeta(980, [("1", 5, 0, 0, 1, 1000)])
        r = ci.control_invoice(c, {"items": [item("1", 5, 1004)], "invoices": []})       # 0,4 %
        self.assertEqual(r["diferencias"], 0)

    def test_llego_una_parte_no_es_diferencia(self):
        c = carpeta(980, [("1", 10, 0, 0, 1, 10), ("2", 3, 0, 0, 1, 5)])
        r = ci.control_invoice(c, {"items": [item("1", 4, 10)], "invoices": []})
        self.assertEqual((r["diferencias"], r["parcial"], r["texto"]), (0, True, "Invoice: coincide (llegó una parte)"))
        self.assertEqual(r["filas"][0]["estado"], "parcial")
        self.assertEqual([x["codigo"] for x in r["faltan"]], ["2"])

    def test_facturado_en_tango_menos_que_el_invoice(self):
        c = carpeta(980, [("1", 10, 0, 4, 1, 10)])
        r = ci.control_invoice(c, {"items": [item("1", 10, 10)], "invoices": []})
        self.assertIn("falta cargar parte de la factura", r["filas"][0]["problemas"][0])

    def test_no_esta_e_ilegible(self):
        c = carpeta(980, [("1", 10, 0, 0, 1, 10)])
        r = ci.control_invoice(c, {"items": [item("9", 1, 1), item("1", None, 10, total=100)], "invoices": []})
        estados = {f["codigo"]: (f["estado"], f["problemas"]) for f in r["filas"]}
        self.assertEqual(estados["9"][0], "no_esta")
        self.assertEqual(estados["1"][0], "diferencia")
        self.assertIn("No se pudo leer bien", estados["1"][1][-1])

    def test_codigos_con_y_sin_ceros(self):
        c = carpeta(980, [("0039812", 4, 0, 0, 1, 10)])
        r = ci.control_invoice(c, {"items": [item("39812", 4, 10)], "invoices": []})
        self.assertEqual(r["filas"][0]["estado"], "ok")

    def test_sin_invoice(self):
        self.assertIsNone(ci.control_invoice(carpeta(980, []), None))


class TestRepartir(unittest.TestCase):
    def setUp(self):
        self.c979 = carpeta(979, [("1001448", 1, 0, 0, 1, 416.26)])
        self.c980 = carpeta(980, [("1000299", 40, 0, 0, 1, 50.65)])

    def test_cada_renglon_va_a_la_carpeta_de_su_po(self):
        inv = invoice("99349906", [item("1001448", 1, 416.26, po="0979"), item("1000299", 40, 50.65, "LB", po="0980")])
        r = ci.controlar({"carpetas": [self.c979, self.c980]}, {self.c980["id"]: [inv]}, [], None, {}, HOY)
        por = {c["corto"]: c["invoice"] for c in r["carpetas"]}
        self.assertEqual([f["codigo"] for f in por["979"]["filas"]], ["1001448"])
        self.assertEqual(por["979"]["diferencias"], 0)
        self.assertTrue(por["979"]["invoices"][0]["de_otra_carpeta"])
        self.assertEqual([f["codigo"] for f in por["980"]["filas"]], ["1000299"])
        self.assertEqual(por["980"]["invoices"][0]["en_otras_carpetas"], {"979": 1})

    def test_po_en_la_referencia(self):
        c = carpeta(1040, [("1", 1, 0, 0, 1, 1)], referencia="PO 0555 · DHL K675562")
        rep = ci.repartir([c, self.c980], {self.c980["id"]: [invoice("1", [item("1", 1, 1, po="555")])]})
        self.assertEqual(len(rep["por_carpeta"][c["id"]]["items"]), 1)

    def test_po_desconocida_queda_en_la_carpeta_donde_se_cargo(self):
        inv = invoice("1", [item("1000299", 40, 50.65, po="0123")])
        r = ci.control_invoice(self.c980, ci.repartir([self.c980], {self.c980["id"]: [inv]})["por_carpeta"][self.c980["id"]])
        self.assertIn("no encontré una carpeta", r["filas"][0]["notas"][0])

    def test_varios_invoices_en_una_carpeta(self):
        a = invoice("1", [item("1000299", 20, 50.65)], "2026-12-01T10:00")
        b = invoice("2", [item("1000299", 20, 50.65)], "2026-12-05T10:00")
        rep = ci.repartir([self.c980], {self.c980["id"]: [a, b]})["por_carpeta"][self.c980["id"]]
        r = ci.control_invoice(self.c980, rep)
        self.assertEqual((len(r["invoices"]), r["filas"][0]["invoice"]["cantidad"], r["diferencias"]), (2, 40, 0))

    def test_mismo_invoice_en_dos_carpetas_cuenta_una_vez(self):
        viejo = invoice("99349906", [item("1000299", 40, 50.65)], "2026-12-01T10:00", "a")
        nuevo = invoice("99349906", [item("1000299", 40, 50.65)], "2026-12-05T10:00", "b")
        rep = ci.repartir([self.c979, self.c980], {self.c979["id"]: [viejo], self.c980["id"]: [nuevo]})
        self.assertEqual(rep["duplicados"], [{"numero": "99349906", "carpetas": [self.c980["id"], self.c979["id"]]}])
        self.assertEqual(rep["por_carpeta"][self.c979["id"]]["items"], [])
        r = ci.control_invoice(self.c979, rep["por_carpeta"][self.c979["id"]])
        self.assertTrue(r["mal"])
        self.assertIn("también está cargado en la carpeta 980", r["avisos"][0])


def envio(etapa, fecha="2026-12-10"):
    return {"ok": True, "guia": "K675562", "etapa": etapa, "texto": {"llego": "Llegó", "en_viaje": "En viaje"}.get(etapa, etapa),
            "llegada_estimada": "2026-12-20", "ultimo": {"fecha": fecha + "T10:00:00"}}


class TestCircuito(unittest.TestCase):
    def test_esperando_la_factura(self):
        r = ci.circuito(carpeta(1, [("1", 5, 0, 0, 1, 10)], estado="A"), [], None, HOY)
        self.assertEqual((r["grupo"], r["estado"], r["paso"]), ("espera", "Esperando la factura", "factura"))
        self.assertEqual(r["pasos"]["pedido"]["det"], "1 artículo por US$ 50,00")

    def test_en_viaje_segun_dhl(self):
        r = ci.circuito(carpeta(1, [("1", 5, 0, 0, 1, 10)]), [], envio("en_viaje"), HOY)
        self.assertEqual((r["grupo"], r["estado"]), ("espera", "En viaje"))
        self.assertIn("llegada estimada 20/12/2026", r["falta"])

    def test_llego_segun_dhl_y_no_hay_despacho(self):
        r = ci.circuito(carpeta(1, [("1", 5, 0, 0, 1, 10)]), [], envio("llego"), HOY)
        self.assertEqual((r["grupo"], r["estado"], r["tipo"]), ("algo", "Llegó a Argentina", "llego"))
        self.assertIn("el 10/12/2026", r["falta"])

    def test_llego_a_puerto_segun_el_embarque(self):
        emb = [{"fecha_embarque": "2026-12-01", "fecha_puerto": "2026-12-12"}]
        r = ci.circuito(carpeta(1, [("1", 5, 0, 0, 1, 10)], embarques=emb), [], None, HOY)
        self.assertEqual((r["estado"], r["tipo"]), ("Llegó a puerto", "llego"))

    def test_partida_sin_numero(self):
        c = carpeta(1, [("1", 5, 5, 5, 1, 10)], despachos=[{"despacho": "D1", "partida": "", "fecha": "2026-12-01"}])
        self.assertEqual(ci.circuito(c, [], None, HOY)["tipo"], "partida")

    def test_falta_el_costo_y_lista_para_cerrar(self):
        c = carpeta(1, [("1", 5, 5, 5, 1, 10)], despachos=[{"despacho": "D1", "partida": "P1", "fecha": "2026-12-01"}])
        r = ci.circuito(c, [], None, HOY)
        self.assertEqual((r["estado"], r["accion"]), ("Falta el costo", "costo"))
        incompleto = [{"id": 1, "carpeta": c["id"], "completo": False, "pendientes": ["flete y seguro"]}]
        self.assertIn("falta flete y seguro", ci.circuito(c, incompleto, None, HOY)["falta"])
        completo = [{"id": 1, "carpeta": "", "carpeta_corto": "0001", "completo": True}]   # atado por numero corto
        r = ci.circuito(c, completo, None, HOY)
        self.assertEqual((r["estado"], r["tipo"], r["falta"]), ("Lista para cerrar", "cerrar", "Llegó todo y el costo está completo."))

    def test_costos_sin_leer(self):
        c = carpeta(1, [("1", 5, 5, 5, 1, 10)], despachos=[{"despacho": "D1", "partida": "P1", "fecha": "2026-12-01"}])
        r = ci.circuito(c, None, None, HOY, costos_error=True)
        self.assertEqual(r["pasos"]["costo"]["e"], "nose")
        self.assertEqual(r["estado"], "Lista para cerrar")        # sin Costos no se puede decir que falta el costo

    def test_llego_una_parte(self):
        c = carpeta(1, [("1", 10, 4, 4, 1, 10)], despachos=[{"despacho": "D1", "partida": "P1", "fecha": "2026-12-01"}])
        r = ci.circuito(c, [{"id": 1, "carpeta": c["id"], "completo": True}], None, HOY)
        self.assertEqual((r["grupo"], r["estado"]), ("espera", "Llegó una parte (40%)"))

    def test_cerrada_y_vieja(self):
        self.assertEqual(ci.circuito(carpeta(1, [], cerrada=True), [], None, HOY)["grupo"], "fin")
        self.assertEqual(ci.circuito(carpeta(1, [("1", 1, 0, 0, 1, 1)], sin_movimiento=True), [], None, HOY)["grupo"], "viejas")

    def test_el_envio_mas_avanzado(self):
        c = carpeta(1, [])
        dhl = {"carpetas": {c["id"]: [envio("llego"), envio("en_viaje"), {"ok": False, "guia": "X"}]}}
        self.assertEqual(ci.envio_de(c, dhl)["etapa"], "llego")


class TestAvisos(unittest.TestCase):
    def test_avisos_para_inicio(self):
        desp = [{"despacho": "D1", "partida": "P1", "fecha": "2026-12-01"}]
        cs = [carpeta(1, [("1", 5, 0, 0, 1, 10)]),                                       # llego segun DHL
              carpeta(2, [("1", 5, 5, 5, 1, 10)], despachos=desp),                       # sin costo
              carpeta(3, [("1", 5, 5, 5, 1, 10)], despachos=desp),                       # sin costo
              carpeta(4, [("1", 5, 0, 0, 1, 10)]),                                       # invoice con diferencias
              carpeta(5, [("1", 5, 5, 5, 1, 10)], despachos=desp, cerrada=True)]         # cerrada: nada
        dhl = {"carpetas": {cs[0]["id"]: [envio("llego")]}}
        inv = {cs[3]["id"]: [invoice("7", [item("1", 5, 12)])]}
        r = ci.controlar({"carpetas": cs}, inv, [], dhl, {}, HOY)
        av = {a["tipo"]: a for a in r["avisos"]}
        self.assertEqual(list(av), ["llego", "invoice", "costo"])
        self.assertEqual((av["llego"]["n"], av["llego"]["urgente"], av["llego"]["href"]), (1, True, "/importaciones?ver=" + cs[0]["id"]))
        self.assertEqual((av["costo"]["n"], av["costo"]["titulo"], av["costo"]["href"]),
                         (2, "Carpetas con mercadería y sin costo", "/importaciones?vista=carpetas&f=algo"))
        self.assertEqual(av["invoice"]["carpetas"], ["4"])


class TestParaCosto(unittest.TestCase):
    def test_renglones_de_cada_invoice(self):
        c = carpeta(980, [("1000299", 18.1437, 0, 0, 1, 111.664), ("1001448", 1, 0, 0, 1, 416.26)])
        otra = carpeta(979, [("5", 1, 0, 0, 1, 1)])
        inv = invoice("1", [item("1000299", 40, 50.65, "LB", po="980", posicion="7504000010"),
                            item("1000299", 0, 0, "LB", po="980", total=0),
                            item("5", 1, 1, po="979")])
        r = ci.para_costo({"carpetas": [c, otra]}, {c["id"]: [inv]}, c["id"], {"1000299": "KG"}, {"7504.00.00.10": 2.0})
        self.assertEqual(len(r["invoices"]), 1)
        rs = r["invoices"][0]["renglones"]
        self.assertEqual([x["codigo"] for x in rs], ["1000299"])                     # el de la PO 979 va a la otra carpeta
        self.assertAlmostEqual(rs[0]["cantidad"], 18.1437, places=3)                  # en KG, como compra Tango
        self.assertAlmostEqual(rs[0]["precio"], 111.664, places=2)
        self.assertEqual((rs[0]["posicion"], rs[0]["derechos"]), ("7504000010", 2.0))

    def test_carpeta_que_no_existe(self):
        with self.assertRaises(ValueError):
            ci.para_costo({"carpetas": []}, {}, "x")


class TestUnidades(unittest.TestCase):
    def test_unidad(self):
        self.assertEqual([ci.unidad(x) for x in ("Kg", "lbs", "PCS", "", None, "ROL")], ["KG", "LB", "UN", None, None, "ROL"])
        self.assertEqual(ci.unidad_compra(1, "kg"), "KG")
        self.assertEqual(ci.unidad_compra(0.45359237, "KG"), "LB")
        self.assertIsNone(ci.unidad_compra(5, "UN"))
        self.assertAlmostEqual(ci.factor("LB", "KG"), 0.45359237)
        self.assertIsNone(ci.factor("LB", "UN"))


if __name__ == "__main__":
    unittest.main()
