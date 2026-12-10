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

    def test_carpeta_toma_guias_de_los_embarques(self):
        import datetime
        datos = {"carpetas": [{"ID_CARPETA": "1", "ESTADO_CAR": "V", "FEC_APERT": "2025-01-10", "OBSERVACIO": "DHL K675562"},
                              {"ID_CARPETA": "2", "ESTADO_CAR": "V", "FEC_APERT": "2026-11-01"}],
                 "embarques": [{"ID_CARPETA": "1", "ID_EMBARQU": 7, "CONOC_EMBA": "HAWB K677232", "FECHA_EMBA": "2026-12-01T00:00:00",
                                "FECHA_PUER": "2026-12-06T00:00:00", "PUERTO_DES": "EZEIZA", "BARCO": ""},
                               {"ID_CARPETA": "1", "ID_EMBARQU": 7, "CONOC_EMBA": "HAWB K677232"},          # otro renglon, mismo embarque
                               {"ID_CARPETA": "2", "ID_EMBARQU": 8, "CONOC_EMBA": "MSCU1234567", "FECHA_PUER": "1800-01-01"},
                               {"ID_CARPETA": "9", "ID_EMBARQU": 9, "CONOC_EMBA": "K000001"}]}           # carpeta que no existe
        r = {c["id"]: c for c in importaciones.armar(datos, datetime.date(2026, 12, 10))["carpetas"]}
        self.assertEqual(r["1"]["guias"], ["K677232", "K675562"])
        e = r["1"]["embarques"]
        self.assertEqual((len(e), e[0]["fecha_puerto"], e[0]["puerto_destino"], e[0]["guias"]), (1, "2026-12-06", "EZEIZA", ["K677232"]))
        self.assertEqual((r["1"]["ultimo_movimiento"], r["1"]["sin_movimiento"]), ("2026-12-06", False))  # el embarque la mantiene viva
        self.assertEqual((r["2"]["guias"], r["2"]["embarques"][0]["fecha_puerto"]), ([], None))
        self.assertEqual(importaciones.armar({"carpetas": [{"ID_CARPETA": "3"}]})["carpetas"][0]["embarques"], [])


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

    def test_guias_cargadas_en_la_herramienta(self):
        self.assertEqual(dhl.guardar_guias("7", "dhl k675562 y PIAC49480"), ["K675562", "PIAC49480"])
        self.assertEqual(dhl.guias_cargadas(), {"7": ["K675562", "PIAC49480"]})
        with self.assertRaises(ValueError):
            dhl.guardar_guias("7", "no es una guia")
        carpetas = [{"id": "7", "guias": ["K675562"]}, {"id": "8", "guias": []}]
        with mock.patch.object(dhl, "_pedir", lambda g, k: _respuesta(["APT"])):
            r = dhl.seguimiento(carpetas)
        self.assertEqual([x["guia"] for x in r["carpetas"]["7"]], ["K675562", "PIAC49480"])   # sin repetir
        self.assertEqual(r["cargadas"], {"7": ["K675562", "PIAC49480"]})
        self.assertEqual(dhl.guardar_guias("7", " "), [])
        self.assertEqual(dhl.guias_cargadas(), {})

    def test_sin_clave(self):
        with mock.patch.dict(os.environ, {"HERRAMIENTA_TANGO_DHL_KEY": ""}):
            self.assertFalse(dhl.configurado())
            self.assertEqual(dhl.seguimiento([{"id": "1", "guias": ["K1"]}])["carpetas"], {})

    def test_guardar_clave_invalida(self):
        with self.assertRaises(ValueError):
            dhl.guardar_clave("con espacios no")


def _unified(eventos, codigo="transit", eta=None):
    ev = [{"timestamp": f, "statusCode": c, "status": t, "description": t,
           "location": {"address": {"addressLocality": ciudad, "countryCode": pais}}} for f, c, t, ciudad, pais in eventos]
    ultimo = ev[-1] if ev else {}
    return {"shipments": [{"id": "K675562", "service": "dgf",
                           "origin": {"address": {"addressLocality": "Westbury", "countryCode": "US"}},
                           "destination": {"address": {"addressLocality": "Buenos Aires", "countryCode": "AR"}},
                           "status": dict(ultimo, statusCode=codigo), "estimatedTimeOfDelivery": eta,
                           "events": list(reversed(ev))}]}     # Unified los manda del mas nuevo al mas viejo


class TestUnified(unittest.TestCase):
    PARTIO = [("2026-12-01T10:00:00", "transit", "Picked up", "Westbury", "US"),
              ("2026-12-02T10:00:00", "transit", "Export customs cleared", "New York", "US"),
              ("2026-12-03T10:00:00", "transit", "Departed", "New York", "US")]

    def test_en_viaje_con_estimada(self):
        r = dhl.resumir("K675562", _unified(self.PARTIO, eta="2026-12-09T09:00:00"))
        self.assertEqual((r["etapa"], r["llegada"], r["llegada_estimada"]), ("en_viaje", None, "2026-12-09 09:00"))
        self.assertEqual((r["origen"], r["eventos"][0]["texto"], r["ultimo"]["texto"]), ("Westbury, US", "Picked up", "Departed"))

    def test_llego_y_aduana(self):
        llego = self.PARTIO + [("2026-12-04T08:00:00", "transit", "Arrived at destination", "Buenos Aires", "AR")]
        r = dhl.resumir("K675562", _unified(llego))
        self.assertEqual((r["etapa"], r["llegada"]), ("llego", "2026-12-04 08:00"))
        libre = llego + [("2026-12-06T12:00:00", "transit", "Customs clearance completed", "Buenos Aires", "AR")]
        self.assertEqual(dhl.resumir("K675562", _unified(libre))["etapa"], "liberado")

    def test_entregado(self):
        ev = self.PARTIO + [("2026-12-08T15:00:00", "delivered", "Delivered", "Buenos Aires", "AR")]
        r = dhl.resumir("K675562", _unified(ev, codigo="delivered"))
        self.assertEqual((r["etapa"], r["entrega"]), ("entregado", "2026-12-08 15:00"))

    def test_sin_eventos(self):
        self.assertEqual(dhl.resumir("K1", {"shipments": []})["etapa"], "preparando")

    def test_clave_guarda_la_api(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "CARPETA", Path(d)), \
                mock.patch.dict(os.environ, {"HERRAMIENTA_TANGO_DHL_KEY": ""}), mock.patch.object(dhl, "_cargado", True):
            os.environ.pop("HERRAMIENTA_TANGO_DEMO", None)
            dhl.guardar_clave("abcdefgh1234", "unified")
            self.assertEqual(dhl._leer(), ("unified", "abcdefgh1234"))
            llamadas = []
            with mock.patch.object(dhl, "_pedir_unified", lambda g, k: llamadas.append(k) or _unified(self.PARTIO)):
                self.assertEqual(dhl.consultar("K675562", ahora=1000)["etapa"], "en_viaje")
            self.assertEqual(llamadas, ["abcdefgh1234"])
            dhl.guardar_clave("abcdefgh1234", "dgf")
            self.assertEqual(dhl.api_actual(), "dgf")
            with self.assertRaises(ValueError):
                dhl.guardar_clave("abcdefgh1234", "otra")
            dhl._cache.clear()


if __name__ == "__main__":
    unittest.main()
