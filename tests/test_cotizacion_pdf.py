"""Cotizacion hecha fuera de Tango (PDF con el formato de Sianco) -> formulario de «Para cargar», y robot de teclado."""

import unittest
from types import SimpleNamespace as NS

from herramienta_tango import cotizacion_pdf as cp
from herramienta_tango import robot_tango as rt


def ocr(filas):
    """Arma lo que devuelve el OCR de Windows: cada fila es una lista de (x, texto) a una altura."""
    palabras = []
    for k, fila in enumerate(filas):
        y = 300 + k * 45
        for x, texto in fila:
            for j, palabra in enumerate(texto.split()):
                palabras.append([x + j * 60, y, palabra])
    return {"paginas": [{"ancho": 2000, "alto": 2800, "palabras": palabras}]}


# Datos inventados, con la forma de una cotizacion real
PDF = ocr([
    [(285, "Buenos Aires, 26 de octubre de 2026")],
    [(285, "TALLER EJEMPLO S.R.L.")],
    [(285, "Calle Falsa 123")],
    [(285, "Para: Claudio")],
    [(800, "COTIZACION BA3208")],
    [(285, "Plazo de entrega: Inmediata, salvo Item 2")],
    [(285, "Forma de pago: echeq 30 Días FF.")],
    [(285, "Validez de la oferta: 15 noviembre 2099")],
    [(285, "Moneda: Dólares estadounidenses (USD) TC BNA")],
    [(285, "Precios NO incluyen IVA.")],
    [(300, "Item"), (420, "Cant."), (560, "SAP"), (900, "Descripción"), (1500, "Unit Price"), (1700, "Total Price")],
    [(300, "1"), (420, "7,26 KG"), (560, "1018636"), (750, "METCO 8234"), (1500, "47,00"), (1750, "341,22")],
    [(300, "2"), (420, "25"), (560, "1000359"), (750, "2-014V O-Ring (QTY-2)PKG"), (1500, "3,02"), (1750, "75,5")],
    [(300, "3"), (420, "2"), (560, "9999999"), (750, "Repuesto que no está"), (1500, "1.296,00"), (1750, "2.592,00")],
    [(300, "4"), (420, "1"), (560, "1001727"), (750, "SEAL 9MP"), (1500, "187.76"), (1750, "187,76")],   # el OCR leyo un punto
    [(1750, "3.196,48")],
    [(285, "Nota: FC $ con leyenda de ajuste NC o ND")],
])


class Servicio:
    def clientes(self):
        return [NS(codigo="TALLER", razon_social="TALLER EJEMPLO SRL", habilitado=True),
                NS(codigo="OTRO", razon_social="EJEMPLO HERMANOS", habilitado=True)], 0

    def articulos(self):
        return [NS(codigo="1018636", descripcion="METCO 8234 POLVO"), NS(codigo="1000359", descripcion="O-RING VITON"),
                NS(codigo="0001001727", descripcion="SEAL PACKAGE 9MP", perfil="A"),          # con ceros adelante
                NS(codigo="1001727", descripcion="NO USAR SEAL", perfil="N")], 0                 # el duplicado inhabilitado


class TestLeerPdf(unittest.TestCase):
    def test_lee_encabezado_y_renglones(self):
        r = cp.armar(PDF)
        self.assertEqual((r["numero"], r["fecha"], r["cliente"], r["contacto"]), ("BA3208", "2026-10-26", "TALLER EJEMPLO S.R.L.", "Claudio"))
        self.assertEqual((r["vigencia"], r["moneda"]), ("2099-11-15", "US$"))
        self.assertIn("Forma de pago: echeq 30 Días FF.", r["condiciones"])
        self.assertEqual(r["observaciones"], "FC $ con leyenda de ajuste NC o ND")
        self.assertEqual([(x["sap"], x["cantidad"], x["precio"], x["total"]) for x in r["renglones"]],
                         [("1018636", 7.26, 47.0, 341.22), ("1000359", 25.0, 3.02, 75.5),
                          ("9999999", 2.0, 1296.0, 2592.0), ("1001727", 1.0, 187.76, 187.76)])
        self.assertEqual(r["renglones"][0]["unidad"], "KG")
        self.assertEqual((r["total"], r["suma"], r["avisos"]), (3196.48, 3196.48, []))

    def test_avisa_si_la_cuenta_no_cierra(self):
        filas = [[(300, "Item"), (560, "SAP"), (900, "Descripción")],
                 [(300, "1"), (420, "2"), (560, "1018636"), (750, "METCO"), (1500, "47,00"), (1750, "100,00")],
                 [(1750, "500,00")]]
        r = cp.armar(ocr(filas))
        self.assertEqual(len(r["avisos"]), 3)      # la cuenta del renglon, el total y el cliente
        self.assertIn("no da", r["avisos"][0])

    def test_sin_renglones(self):
        with self.assertRaises(cp.CotizacionIlegible):
            cp.armar(ocr([[(100, "Una carta cualquiera")]]))

    def test_numeros_y_fechas(self):
        self.assertEqual(cp.numero_es("1.227,50"), [1227.5])
        self.assertEqual(cp.numero_es("75,5"), [75.5])
        self.assertEqual(cp.numero_es("1.612"), [1.612, 1612.0])      # ambiguo: lo decide la cuenta del renglon
        self.assertEqual(cp.numero_es("abc"), [])
        self.assertEqual(cp.fecha_es("Validez de la oferta: 8 enero 2027"), "2027-01-08")
        self.assertEqual(cp.fecha_es("Validez: 15/11/2026"), "2026-11-15")
        self.assertIsNone(cp.fecha_es("31 febrero 2026"))


# Cotizacion sin la columna SAP (los articulos se buscan por descripcion)
SIN_SAP = ocr([
    [(285, "Buenos Aires, 20 de agosto de 2026")],
    [(285, "TALLER EJEMPLO S.R.L.")],
    [(800, "COTIZACION BA3199")],
    [(300, "Item"), (420, "Cant."), (900, "Descripción"), (1500, "Unit Price"), (1700, "Total")],
    [(1750, "Price")],
    [(300, "1"), (420, "1"), (600, "7GH Hydrogen Multi-Stage Regulator"), (1500, "694,00"), (1750, "694,00")],
    [(300, "2"), (420, "1"), (600, "DJ102 ASSY VALVE CORE"), (1500, "1.479,00"), (1750, "1.479,00")],
    [(300, "3"), (420, "1"), (600, "COMPLETE UNIT DJ8WL HARDWARE PACKAGE"), (1500, "6.159,60"), (1750, "6.159,60")],
    [(1750, "8.332,60")],
])


class TestSinSap(unittest.TestCase):
    ARTICULOS = [NS(codigo="1000777", descripcion="7GH HYDROGEN REGULATOR", descripcion_adicional="", sinonimo=""),
                 NS(codigo="1000888", descripcion="VALVE CORE ASSY", descripcion_adicional="DJ102", sinonimo=""),
                 NS(codigo="1000999", descripcion="HARDWARE PACKAGE DJ2700", descripcion_adicional="", sinonimo=""),
                 NS(codigo="1000111", descripcion="OXYGEN REGULATOR", descripcion_adicional="", sinonimo="")]

    def test_lee_renglones_sin_sap(self):
        r = cp.armar(SIN_SAP)
        self.assertEqual([(x["sap"], x["descripcion"], x["precio"]) for x in r["renglones"]],
                         [("", "7GH Hydrogen Multi-Stage Regulator", 694.0), ("", "DJ102 ASSY VALVE CORE", 1479.0),
                          ("", "COMPLETE UNIT DJ8WL HARDWARE PACKAGE", 6159.6)])
        self.assertEqual((r["total"], r["avisos"]), (8332.6, []))

    def test_busca_por_descripcion(self):
        # el modelo (7GH, DJ102) pesa mas; tambien se busca en la descripcion adicional
        self.assertEqual(cp.buscar_por_descripcion("7GH Hydrogen Multi-Stage Regulator", self.ARTICULOS)[0].codigo, "1000777")
        self.assertEqual(cp.buscar_por_descripcion("DJ102 ASSY VALVE CORE", self.ARTICULOS)[0].codigo, "1000888")
        # sin el modelo no se elige solo: queda como sugerencia
        a, parecidos = cp.buscar_por_descripcion("COMPLETE UNIT DJ8WL HARDWARE PACKAGE", self.ARTICULOS)
        self.assertIsNone(a)
        self.assertEqual([p.codigo for p in parecidos], ["1000999"])
        self.assertEqual(cp.buscar_por_descripcion("ALGO QUE NO ESTA", self.ARTICULOS), (None, []))

    def test_para_cargar_avisa_que_confirme(self):
        class S(Servicio):
            def articulos(s):
                return self.ARTICULOS, 0
        r = cp.para_cargar(cp.armar(SIN_SAP), S())
        self.assertEqual([x["codigo"] for x in r["renglones"]], ["1000777", "1000888", ""])
        self.assertIn("Confirmalo", r["avisos"][0])
        self.assertIn("1000999", r["avisos"][2])


# SAP en «0», fecha sin coma, I.V.A. con puntos y el mismo articulo dos veces en Tango (con y sin ceros adelante)
SAP_CERO = ocr([
    [(285, "Buenos Aires 8 de octubre de 2026")],
    [(285, "SIAM EJEMPLO S.A.")],
    [(800, "COTIZACION BA3207")],
    [(285, "Precios No Incluyen I.V.A.")],
    [(300, "Item"), (420, "Cant."), (560, "SAP"), (900, "Description"), (1500, "Unit Price"), (1700, "Precio Total")],
    [(300, "1"), (420, "1"), (560, "0"), (700, "UNIT 5P-II THERMOSPRAY GUN"), (1500, "9620,00"), (1750, "9620,00")],
    [(1750, "9620,00")],
])


class TestSapEnCero(unittest.TestCase):
    def articulos(self, deshabilitado=False):
        return [NS(codigo="01001200", descripcion=("NO USAR " if deshabilitado else "") + "COMPLETE UNIT 5P-II",
                   descripcion_adicional="", sinonimo="", perfil="N" if deshabilitado else "A", unidad="KG"),
                NS(codigo="1001200", descripcion="COMPLETE UNIT 5P-II", descripcion_adicional="", sinonimo="", perfil="A", unidad="UN")]

    def servicio(self, deshabilitado):
        prueba = self
        class S(Servicio):
            def articulos(self):
                return prueba.articulos(deshabilitado), 0
        return S()

    def test_lee(self):
        r = cp.armar(SAP_CERO)
        self.assertEqual((r["fecha"], r["numero"], r["total"]), ("2026-10-08", "BA3207", 9620.0))
        self.assertIn("Precios No Incluyen I.V.A.", r["condiciones"])
        self.assertEqual([(x["sap"], x["descripcion"]) for x in r["renglones"]], [("", "UNIT 5P-II THERMOSPRAY GUN")])

    def test_lo_que_lee_mal_el_ocr(self):
        # el OCR de Windows lee el «0» como «O», o no lo ve
        for sap in ("O", "", "—"):
            filas = [[(300, "Item"), (420, "Cant."), (560, "SAP"), (900, "Description"), (1500, "Unit Price")],
                     [(300, "1"), (420, "1")] + ([(560, sap)] if sap else []) + [(700, "UNIT 5P-II THERMOSPRAY GUN"), (1500, "9620,00"), (1750, "9620,00")]]
            r = cp.armar(ocr(filas))
            self.assertEqual([(x["sap"], x["descripcion"], x["total"]) for x in r["renglones"]], [("", "UNIT 5P-II THERMOSPRAY GUN", 9620.0)], sap)

    def test_duplicado_no_se_elige_solo(self):
        r = cp.para_cargar(cp.armar(SAP_CERO), self.servicio(False))
        self.assertEqual(r["renglones"][0]["codigo"], "")
        avisos = " | ".join(r["avisos"])
        self.assertIn("1001200 · COMPLETE UNIT 5P-II (UN)", avisos)
        self.assertIn("Duplicados", avisos)

    def test_con_el_duplicado_deshabilitado_queda_el_bueno(self):
        r = cp.para_cargar(cp.armar(SAP_CERO), self.servicio(True))
        self.assertEqual(r["renglones"][0]["codigo"], "1001200")


class TestParaCargar(unittest.TestCase):
    def test_busca_cliente_y_articulos_en_tango(self):
        r = cp.para_cargar(cp.armar(PDF), Servicio())
        self.assertEqual(r["cliente"], {"codigo": "TALLER", "nombre": "TALLER EJEMPLO SRL"})
        self.assertEqual((r["moneda"], r["vigencia"], r["orden_compra"]), ("US$", "2099-11-15", "BA3208"))
        self.assertEqual(r["observaciones"], "FC $ con leyenda de ajuste NC o ND")
        self.assertEqual([x["codigo"] for x in r["renglones"]], ["1018636", "1000359", "", "0001001727"])
        self.assertEqual(r["renglones"][0]["descripcion"], "METCO 8234 POLVO")              # la de Tango
        self.assertEqual(r["renglones"][3]["descripcion"], "SEAL PACKAGE 9MP")
        self.assertEqual(r["renglones"][2]["descripcion"], "9999999 Repuesto que no está")  # sin codigo, con el SAP
        self.assertEqual(r["total_pdf"], 3196.48)
        self.assertTrue(r["notas"].startswith("Cotización BA3208 hecha fuera de Tango el 26/10/2026."))
        self.assertIn("Para: Claudio", r["notas"])
        self.assertEqual(len(r["avisos"]), 1)
        self.assertIn("9999999", r["avisos"][0])

    def test_cliente_que_no_esta(self):
        clientes = Servicio().clientes()[0]
        self.assertEqual(cp.buscar_cliente("Ejemplo Hermanos S.A.", clientes)[0].codigo, "OTRO")
        c, parecidos = cp.buscar_cliente("ACME S.A.", clientes)
        self.assertIsNone(c)
        self.assertEqual(parecidos, [])
        c, parecidos = cp.buscar_cliente("EJEMPLO", clientes)       # dos parecidos: que elija
        self.assertIsNone(c)
        self.assertEqual(len(parecidos), 2)

    def test_sin_tango_igual_se_arma(self):
        class Caido:
            def clientes(self):
                raise OSError("sin conexión")
        r = cp.para_cargar(cp.armar(PDF), Caido())
        self.assertEqual(r["cliente"], {"codigo": "", "nombre": "TALLER EJEMPLO S.R.L."})
        self.assertTrue(all(x["codigo"] == "" for x in r["renglones"]))
        self.assertIn("No pude consultar Tango", r["avisos"][0])


class TestRobot(unittest.TestCase):
    def test_plan(self):
        # cada valor escapado para SendKeys y su numero para comparar con lo que quedo en Tango
        p = rt.plan([{"codigo": "0001056405", "descripcion": "Guante", "cantidad": 7.26, "precio": 47, "bonificacion": 0},
                     {"codigo": "A+B(1)", "cantidad": 2.5, "precio": "3.02", "bonificacion": 10}],
                    cliente="SCIPIO", observaciones="FC $ con  leyenda (NC)")
        self.assertEqual(p["titulo"], "GENERACION DE COTIZACIONES")
        self.assertEqual((p["cliente"], p["cliente_txt"]), ("SCIPIO", "SCIPIO"))
        self.assertEqual((p["observaciones"], p["observaciones_txt"]), ("FC $ con leyenda {(}NC{)}", "FC $ con leyenda (NC)"))
        r1, r2 = p["renglones"]
        self.assertEqual((r1["codigo"], r1["cantidad"], r1["cantidad_n"], r1["precio"], r1["bonificacion"]), ("0001056405", "7.26", 7.26, "47", "0"))
        self.assertEqual((r2["codigo"], r2["codigo_txt"], r2["precio_n"], r2["bonificacion"]), ("A{+}B{(}1{)}", "A+B(1)", 3.02, "10"))
        self.assertIn("0001056405 · Guante", r1["etiqueta"])
        self.assertEqual(rt.plan([{"codigo": "X", "cantidad": 1.5, "precio": 2}], decimal=",")["renglones"][0]["cantidad"], "1,5")
        self.assertEqual(rt.plan([{"codigo": "X", "cantidad": 1, "precio": 2}])["cliente"], "")

    def test_rechazos(self):
        with self.assertRaises(rt.RobotError):
            rt.plan([])
        with self.assertRaises(rt.RobotError):
            rt.plan([{"codigo": "", "cantidad": 1, "precio": 1}])
        with self.assertRaises(rt.RobotError):
            rt.plan([{"codigo": "X", "cantidad": 1, "precio": 1}], cliente=" ")

    def test_script(self):
        # reconoce los campos por su lugar y nunca graba
        for x in ("GetGUIThreadInfo", "0x000D", "articulo", "razon", "observaciones"):
            self.assertIn(x, rt._SCRIPT)
        self.assertNotIn("F10", rt._SCRIPT)

    def test_script_prepara_la_pantalla(self):
        # trae la ventana adelante, toca Agregar por el menu, no pisa una cotizacion a medio cargar, pone el talonario
        # y acepta solo el aviso de limite de credito
        for x in ("TocarAgregar", "EstadoAgregar", "0x0111", "a medio", "TFormTg", "TfrmMenuAxoft", "$datos.talonario",
                  "LÍMITE DE CRÉDITO", "TextoCartel"):
            self.assertIn(x, rt._SCRIPT)
        # el robot no abre Tango ni la pantalla: solo la busca
        self.assertNotIn("MENUA.EXE", rt._SCRIPT.upper())
        self.assertNotIn("GV_1", rt._SCRIPT)

    def test_escribir_pasa_el_talonario(self):
        import json, os, subprocess
        from unittest import mock
        vistos = {}

        def correr(args, **kw):
            with open(args[args.index("-Archivo") + 1], encoding="utf-8") as f:
                vistos.update(json.load(f))
            return subprocess.CompletedProcess(args, 0, b'{"escritos":1}', b"")
        with mock.patch.object(rt.os, "name", "nt"), mock.patch.object(rt.subprocess, "run", correr):
            r = rt.escribir([{"codigo": "X", "cantidad": 1, "precio": 2}], cliente="C1", talonario=128)
        self.assertEqual(r, {"escritos": 1, "total": 1})
        self.assertEqual(vistos["talonario"], 128)
        with mock.patch.object(rt.os, "name", "nt"), mock.patch.object(rt.subprocess, "run", correr):
            rt.escribir([{"codigo": "X", "cantidad": 1, "precio": 2}], talonario=-3)
        self.assertEqual(vistos["talonario"], 0)

    def test_escribir_devuelve_el_mensaje_del_robot(self):
        import subprocess
        from unittest import mock
        salida = '{"escritos":0,"error":"a medio","mensaje":"En Tango hay una cotización a medio cargar."}'.encode()
        with mock.patch.object(rt.os, "name", "nt"), \
                mock.patch.object(rt.subprocess, "run", lambda a, **k: subprocess.CompletedProcess(a, 4, salida, b"")):
            with self.assertRaisesRegex(rt.RobotError, "a medio cargar"):
                rt.escribir([{"codigo": "X", "cantidad": 1, "precio": 2}], cliente="C1")


class TestDiagnostico(unittest.TestCase):
    def test_se_puede(self):
        uia = [{"tipo": "Window", "nombre": "GENERACION DE COTIZACIONES - Tango Ventas"}]
        uia += [{"tipo": "Edit", "nombre": n, "valor": v, "patrones": "Value", "pos": "1,2,3,4"}
                for n, v in (("Talonario Cotización:", "128"), ("Código de Cliente:", "SCIPIO"), ("Lista de Precios:", "10"),
                             ("Código Transporte:", "30"), ("Observaciones:", ""))]
        r = rt.resumir({"ventana": "GENERACION DE COTIZACIONES", "uia": uia, "win32": []})
        self.assertEqual((r["campos"], r["campos_con_valor"]), (5, 4))
        self.assertTrue(r["veredicto"].startswith("Se puede"))
        self.assertIn("CÓDIGO DE CLIENTE", r["rotulos"])

    def test_no_se_ve_nada(self):
        r = rt.resumir({"uia": [{"tipo": "Window", "nombre": "GENERACION"}], "win32": []})
        self.assertTrue(r["veredicto"].startswith("No parece"))
        r = rt.resumir({"uia": [], "win32": ["1\t0\t0\tEdit\tSCIPIO\t0,0,10,10\t1"] * 12})
        self.assertTrue(r["veredicto"].startswith("Probablemente"))


if __name__ == "__main__":
    unittest.main()
