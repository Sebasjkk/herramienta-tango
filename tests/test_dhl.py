"""Seguimiento de DHL Global Forwarding para las carpetas de importacion."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from herramienta_tango import config, dhl, importaciones


def _respuesta(codigos, fase="InTransit", legs=None):
    ev = [{"timestampCode": c, "timestampDescription": c + " texto", "timestampDateTime": f"2026-12-0{i + 1}T10:00:00",
           "locationName": "Buenos Aires"} for i, c in enumerate(codigos)]
    return {"shipmentTracking": {"shipment": {"housebillNumber": "K675562", "phase": fase, "modeOfTransport": "AIR",
                                              "origin": {"locationName": "Westbury"}, "destination": {"locationName": "Buenos Aires"},
                                              "timestamps": ev, "transportLegs": legs or [], "lastEvent": ev[-1] if ev else {}}}}


class TestGuias(unittest.TestCase):
    def test_guias_en(self):
        self.assertEqual(dhl.guias_en("PO 978 · DHL k675562 / PIAC49480, K675562"), ["K675562", "PIAC49480"])
        self.assertEqual(dhl.guias_en("PO 978 factura 99342439 carpeta 801 SAP 1000125"), [])
        self.assertEqual(dhl.guias_en("AK6755621 XK675562"), [])

    def test_carpeta_toma_guias_de_observaciones_y_leyendas(self):
        datos = {"carpetas": [{"ID_CARPETA": "1", "ESTADO_CAR": "V", "OBSERVACIO": "PO 980", "LEYENDA3": "guia K675562"}]}
        self.assertEqual(importaciones.armar(datos)["carpetas"][0]["guias"], ["K675562"])


class TestResumen(unittest.TestCase):
    def test_etapas(self):
        casos = [(["HBE"], "preparando"), (["APT", "ECR", "DEP"], "en_viaje"), (["APT", "DEP", "ARV", "TBN"], "llego"),
                 (["ARV", "CLC"], "liberado"), (["ARV", "CLC", "POD"], "entregado"), (["A04", "A42"], "en_viaje"),
                 (["A42", "ARD", "A41"], "llego"), (["ARD", "A39"], "liberado"), (["A40"], "cancelado")]
        for codigos, etapa in casos:
            with self.subTest(codigos=codigos):
                self.assertEqual(dhl.resumir("K1", _respuesta(codigos))["etapa"], etapa)

    def test_fase_completada(self):
        self.assertEqual(dhl.resumir("K1", _respuesta(["ARV"], fase="Completed"))["etapa"], "entregado")

    def test_llegada_y_estimada(self):
        r = dhl.resumir("K1", _respuesta(["APT", "ARV"]))
        self.assertEqual((r["llegada"], r["llegada_estimada"]), ("2026-12-02 10:00", None))
        r = dhl.resumir("K1", _respuesta(["APT"], legs=[{"estimatedArrivalDate": "2026-12-20T09:00:00Z"}]))
        self.assertEqual((r["llegada"], r["llegada_estimada"]), (None, "2026-12-20 09:00"))
        self.assertEqual(r["ultimo"]["texto"], "APT texto")

    def test_respuesta_vacia(self):
        self.assertEqual(dhl.resumir("K1", {})["etapa"], "preparando")


class TestConsultas(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.p = [mock.patch.object(config, "CARPETA", Path(self.dir.name)),
                  mock.patch.dict(os.environ, {"HERRAMIENTA_TANGO_DHL_KEY": "clave123456"}),
                  mock.patch.object(dhl, "_cargado", False)]
        for x in self.p:
            x.start()
        os.environ.pop("HERRAMIENTA_TANGO_DEMO", None)
        dhl._cache.clear()

    def tearDown(self):
        for x in self.p:
            x.stop()
        dhl._cache.clear()
        self.dir.cleanup()

    def test_cache_y_vigencia(self):
        llamadas = []
        pedir = lambda g, k: llamadas.append((g, k)) or _respuesta(["APT", "DEP"])
        r = dhl.consultar("K675562", ahora=1000, pedir=pedir)
        self.assertEqual((r["etapa"], llamadas), ("en_viaje", [("K675562", "clave123456")]))
        dhl.consultar("K675562", ahora=1000 + 60, pedir=pedir)
        self.assertEqual(len(llamadas), 1)                                   # de la cache
        dhl.consultar("K675562", ahora=1000 + dhl.VIGENCIA + 1, pedir=pedir)
        self.assertEqual(len(llamadas), 2)
        self.assertTrue((Path(self.dir.name) / "dhl_seguimiento.json").exists())

    def test_error_y_limite(self):
        def falla(texto):
            def pedir(g, k):
                raise dhl.ErrorDHL(texto)
            return pedir
        r = dhl.consultar("K1", ahora=1000, pedir=falla("DHL no encuentra esa guía."))
        self.assertEqual((r["ok"], r["error"]), (False, "DHL no encuentra esa guía."))
        dhl.consultar("K2", ahora=1000, pedir=lambda g, k: _respuesta(["ARV"]))
        r = dhl.consultar("K2", forzar=True, ahora=2000, pedir=falla("Se llegó al límite de consultas del día en DHL"))
        self.assertEqual(r["etapa"], "llego")                                # sin cupo: lo ultimo que se supo

    def test_se_borra_a_los_30_dias_de_entregado(self):
        dhl.consultar("K1", ahora=1000, pedir=lambda g, k: _respuesta(["ARV", "POD"]))     # entregado el 2/12/2026
        import datetime
        despues = datetime.datetime(2027, 1, 10).timestamp()
        dhl.consultar("K2", ahora=despues, pedir=lambda g, k: _respuesta(["APT"]))
        self.assertNotIn("K1", dhl._cache)

    def test_seguimiento_solo_abiertas_con_guia(self):
        carpetas = [{"id": "1", "guias": ["K1"]}, {"id": "2", "guias": []}, {"id": "3", "guias": ["K3"], "cerrada": True},
                    {"id": "4", "guias": ["K4"], "sin_movimiento": True}]
        with mock.patch.object(dhl, "_pedir", lambda g, k: _respuesta(["APT"])):
            r = dhl.seguimiento(carpetas)
        self.assertEqual(list(r["carpetas"]), ["1"])
        self.assertTrue(r["configurado"])

    def test_sin_clave(self):
        with mock.patch.dict(os.environ, {"HERRAMIENTA_TANGO_DHL_KEY": ""}):
            self.assertFalse(dhl.configurado())
            self.assertEqual(dhl.seguimiento([{"id": "1", "guias": ["K1"]}])["carpetas"], {})

    def test_guardar_clave_invalida(self):
        with self.assertRaises(ValueError):
            dhl.guardar_clave("con espacios no")


if __name__ == "__main__":
    unittest.main()
