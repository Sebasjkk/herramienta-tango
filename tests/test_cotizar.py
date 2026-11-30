"""
Cotizar: Fran pide la cotizacion, Gus la carga en Tango y la Herramienta la encuentra sola.
Sin Tango ni base reales: la base se reemplaza con cotizaciones inventadas.
"""

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from herramienta_tango import base_tango, config
from herramienta_tango.avisos_cotizar import AvisosCotizar, script_notificacion, texto_aviso
from herramienta_tango.contexto import Contexto
from herramienta_tango.cotizar import Cotizar, RegistroCotizar, _un_mes_despues, corto
from herramienta_tango.precios import PedidoInvalido
from herramienta_tango.web.servidor import crear_servidor


def articulo(codigo, desc, unidad="UNI"):
    return SimpleNamespace(codigo=codigo, descripcion=desc, unidad=unidad)


class ServicioFalso:
    def clientes(self, forzar=False):
        return [SimpleNamespace(codigo="TECSPR", razon_social="TECSPRAY S.R.L.", lista_precios="TECSPRAY", id=1),
                SimpleNamespace(codigo="SCIPIO", razon_social="SCIPIO S.A.", lista_precios="SCIPIO", id=2)], 0

    def articulos(self, forzar=False):
        return [articulo("1084120", "9MB63-TF"), articulo("1001335", "6MP427 FILTER ELEMENT"),
                articulo("1001722", "9MP56415 PINCH VALVE ASSEMBLY"), articulo("1000089", "METCO 450NS", "KG")], 0


PEDIDO = {"cliente": "tecspr", "observaciones": "  Entrega   inmediata ", "renglones": [
    {"articulo": "1084120", "cantidad": "5", "precio": "138"},
    {"articulo": "1001335", "cantidad": 1, "precio": "88,17"},
    {"articulo": "1001722", "cantidad": 1, "precio": 450.23, "bonificacion": ""}]}


def en_tango(i, cli="TECSPR", renglones=None, en_pesos=False, fecha=None):
    """Una cotizacion como la devuelve base_tango.cotizaciones_desde."""
    if renglones is None:
        renglones = [("1084120", 5, 138.0), ("1001335", 1, 88.17), ("1001722", 1, 450.23)]
    return {"id": i, "numero": f"00001{i:08d}", "estado": 2, "id_lista": 12, "codigo_cliente": cli, "id_cliente": 1,
            "fecha": fecha or date.today().isoformat() + "T00:00:00", "en_pesos": en_pesos,
            "renglones": [{"codigo": c, "descripcion": "", "cantidad": q, "precio": p, "bonificacion": 0, "renglon": n}
                          for n, (c, q, p) in enumerate(renglones, 1)]}


class BaseFalsa:
    """Reemplaza las consultas a la base que usa Cotizar."""

    def __init__(self, maximo=3209):
        self.maximo = maximo
        self.cotizaciones = []

    def grabar(self, c):
        self.cotizaciones.append(c)
        self.maximo = max(self.maximo, c["id"])

    def desde(self, desde_id):
        cs = sorted((c for c in self.cotizaciones if c["id"] > desde_id), key=lambda c: -c["id"])[:60]
        return {"maximo": self.maximo, "cotizaciones": cs}

    def parches(self):
        return [mock.patch.object(base_tango, "maximo_cotizacion", lambda: self.maximo),
                mock.patch.object(base_tango, "cotizaciones_desde", self.desde)]


class TestCotizar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = BaseFalsa()
        self.parches = self.base.parches()
        for p in self.parches:
            p.start()
        self.cot = Cotizar(lambda: ServicioFalso(), RegistroCotizar(Path(self.tmp.name) / "cotizar.json"))

    def tearDown(self):
        for p in self.parches:
            p.stop()
        self.tmp.cleanup()

    def crear(self, **cambios):
        return self.cot.crear({**PEDIDO, **cambios}, "Fran (10.0.0.5)")

    # ------------------------------------------------------------ alta
    def test_crear(self):
        s = self.crear()
        self.assertEqual(s["id"], 1)
        self.assertEqual(s["estado"], "enviada")
        self.assertEqual(s["cliente"], {"codigo": "TECSPR", "razon_social": "TECSPRAY S.R.L.", "lista": "TECSPRAY"})
        self.assertEqual([r["precio"] for r in s["renglones"]], [138.0, 88.17, 450.23])
        self.assertEqual(s["renglones"][1]["descripcion"], "6MP427 FILTER ELEMENT")
        self.assertEqual(s["observaciones"], "Entrega inmediata")
        self.assertEqual(s["vigencia"], _un_mes_despues(date.today()).isoformat())
        self.assertEqual(s["desde_id"], 3209)              # la ultima de Tango al enviarla
        self.assertEqual(s["total"], 1228.4)               # como el subtotal de Tango
        self.assertEqual(s["quien_nombre"], "Fran")
        p = self.cot.pendientes()
        self.assertEqual(p["cantidad"], 1)
        self.assertEqual(p["solicitudes"][0]["cliente"], "TECSPRAY S.R.L.")
        self.assertEqual(p["solicitudes"][0]["renglones"], 3)

    def test_un_mes_despues(self):
        self.assertEqual(_un_mes_despues(date(2026, 11, 11)), date(2026, 12, 11))
        self.assertEqual(_un_mes_despues(date(2026, 12, 20)), date(2027, 1, 20))
        self.assertEqual(_un_mes_despues(date(2027, 1, 31)), date(2027, 2, 28))

    def test_validaciones(self):
        casos = [
            ({"cliente": ""}, "Elegí el cliente"),
            ({"cliente": "NOEXISTE"}, "no está en Tango"),
            ({"renglones": []}, "al menos un artículo"),
            ({"renglones": [{"articulo": "9999", "cantidad": 1, "precio": 1}]}, "elegí un artículo"),
            ({"renglones": [{"articulo": "1084120", "cantidad": 0, "precio": 1}]}, "mayor que cero"),
            ({"renglones": [{"articulo": "1084120", "cantidad": 1, "precio": ""}]}, "Falta el precio"),
            ({"renglones": [{"articulo": "1084120", "cantidad": "x", "precio": 1}]}, "no es un número"),
            ({"renglones": [{"articulo": "1084120", "cantidad": 1, "precio": 1, "bonificacion": 120}]}, "Revisá la bonificación"),
            ({"renglones": [{"articulo": "1084120", "cantidad": 1, "precio": 1}, {"articulo": "1084120", "cantidad": 2, "precio": 1}]}, "dos veces"),
            ({"vigencia": (date.today() - timedelta(days=1)).isoformat()}, "desde hoy"),
            ({"vigencia": "mañana"}, "no es una fecha"),
        ]
        for cambio, texto in casos:
            with self.subTest(texto=texto), self.assertRaisesRegex(PedidoInvalido, texto):
                self.crear(**cambio)
        self.assertEqual(self.cot.registro.todas(), [])

    def test_sin_base_igual_se_envia(self):
        with mock.patch.object(base_tango, "maximo_cotizacion", side_effect=base_tango.BaseNoDisponible("sin base")):
            s = self.crear()
        self.assertIsNone(s["desde_id"])

    # ------------------------------------------------------------ estados
    def test_tomar_devolver_corregir(self):
        s = self.crear()
        self.cot.tomar(s["id"], "Gus (10.0.0.9)")
        self.assertEqual(self.cot.registro.una(s["id"])["estado"], "en_carga")
        with self.assertRaisesRegex(PedidoInvalido, "pedile que te la devuelva"):
            self.cot.editar(s["id"], PEDIDO, "Fran")
        with self.assertRaisesRegex(PedidoInvalido, "no se puede borrar"):
            self.cot.borrar(s["id"], "Fran")
        with self.assertRaisesRegex(PedidoInvalido, "qué hay que corregir"):
            self.cot.devolver(s["id"], "   ", "Gus")
        d = self.cot.devolver(s["id"], "Falta el precio del filtro", "Gus (10.0.0.9)")
        self.assertEqual(d["estado"], "devuelta")
        self.assertEqual(self.cot.pendientes()["cantidad"], 0)
        self.assertEqual(self.cot.pendientes()["devueltas"], 1)
        self.base.maximo = 3215
        e = self.cot.editar(s["id"], {**PEDIDO, "renglones": PEDIDO["renglones"][:2]}, "Fran")
        self.assertEqual(e["estado"], "enviada")
        self.assertEqual(len(e["renglones"]), 2)
        self.assertEqual(e["desde_id"], 3215)
        self.assertEqual([h["accion"] for h in e["historial"]],
                         ["Enviada", "La está cargando", "Devuelta", "Corregida y reenviada"])
        self.cot.borrar(s["id"], "Fran")
        self.assertEqual(self.cot.registro.todas(), [])

    # ------------------------------------------------------------ busqueda en Tango
    def test_la_encuentra_sola(self):
        s = self.crear()
        otra = self.crear(cliente="SCIPIO")
        self.base.grabar(en_tango(3205))                       # anterior al envio: no es
        self.base.grabar(en_tango(3210, cli="SCIPIO", renglones=[("1084120", 1, 1.0)]))   # otro cliente, otros articulos
        self.assertEqual(self.cot.buscar_en_tango(), [])
        self.base.grabar(en_tango(3211))
        hechas = self.cot.buscar_en_tango()
        self.assertEqual([h["id"] for h in hechas], [s["id"]])
        s = self.cot.registro.una(s["id"])
        self.assertEqual(s["estado"], "cargada")
        self.assertEqual(s["tango"]["id"], 3211)
        self.assertEqual(s["tango"]["numero_corto"], "BA3211")
        self.assertEqual(s["tango"]["diferencias"], [])
        self.assertEqual(self.cot.registro.una(otra["id"])["estado"], "enviada")
        self.assertEqual(self.cot.pendientes()["cantidad"], 1)

    def test_diferencias(self):
        s = self.crear()
        self.base.grabar(en_tango(3211, renglones=[("1084120", 4, 138.0), ("1001335", 1, 85.0), ("1001722", 1, 450.23)], en_pesos=True))
        self.cot.buscar_en_tango()
        dif = self.cot.registro.una(s["id"])["tango"]["diferencias"]
        self.assertEqual([(d["codigo"], d["que"]) for d in dif], [("1084120", "cantidad"), ("1001335", "precio"), ("", "moneda")])
        self.assertEqual((dif[1]["pedido"], dif[1]["tango"]), (88.17, 85.0))

    def test_con_otros_articulos_no_se_vincula_sola(self):
        s = self.crear()
        self.base.grabar(en_tango(3211, renglones=[("1084120", 5, 138.0), ("1001335", 1, 88.17)]))
        self.assertEqual(self.cot.buscar_en_tango(), [])
        # pero aparece para elegirla a mano, y se puede vincular
        cands = self.cot.candidatas(s["id"])
        self.assertEqual([c["id"] for c in cands], [3211])
        self.assertAlmostEqual(cands[0]["coincidencia"], 0.67, places=2)
        v = self.cot.vincular(s["id"], 3211, "Gus")
        self.assertEqual(v["estado"], "cargada")
        self.assertEqual([d["que"] for d in v["tango"]["diferencias"]], ["falta"])

    def test_dos_pedidos_iguales_dos_cotizaciones(self):
        a, b = self.crear(), self.crear()
        self.base.grabar(en_tango(3211))
        self.base.grabar(en_tango(3212))
        self.cot.buscar_en_tango()
        self.assertEqual(self.cot.registro.una(a["id"])["tango"]["id"], 3211)   # la primera pedida, la primera cargada
        self.assertEqual(self.cot.registro.una(b["id"])["tango"]["id"], 3212)

    def test_elige_la_que_coincide_mejor(self):
        s = self.crear()
        self.base.grabar(en_tango(3211, renglones=[("1084120", 5, 1.0), ("1001335", 1, 88.17), ("1001722", 1, 450.23)]))
        self.base.grabar(en_tango(3212))
        self.cot.buscar_en_tango()
        self.assertEqual(self.cot.registro.una(s["id"])["tango"]["id"], 3212)

    def test_sin_id_de_envio_filtra_por_fecha(self):
        with mock.patch.object(base_tango, "maximo_cotizacion", side_effect=base_tango.BaseNoDisponible("sin base")):
            s = self.crear()
        ayer = (date.today() - timedelta(days=1)).isoformat()
        self.base.grabar(en_tango(3100, fecha=ayer))
        self.assertEqual(self.cot.buscar_en_tango(), [])
        self.base.grabar(en_tango(3101))
        self.cot.buscar_en_tango()
        self.assertEqual(self.cot.registro.una(s["id"])["tango"]["id"], 3101)

    def test_ya_cargada_y_desvincular(self):
        s = self.crear()
        r = self.cot.ya_cargada(s["id"], "Gus")
        self.assertFalse(r["encontrada"])
        self.assertEqual(r["candidatas"], [])
        self.assertEqual(r["solicitud"]["estado"], "en_carga")
        self.base.grabar(en_tango(3211))
        r = self.cot.ya_cargada(s["id"], "Gus")
        self.assertTrue(r["encontrada"])
        self.assertEqual(r["solicitud"]["tango"]["numero_corto"], "BA3211")
        d = self.cot.desvincular(s["id"], "Fran")
        self.assertEqual(d["estado"], "en_carga")
        self.assertEqual(d["descartadas"], [3211])
        self.assertEqual(self.cot.buscar_en_tango(), [])       # la descartada no se vuelve a vincular sola
        self.base.grabar(en_tango(3212))
        self.cot.buscar_en_tango()
        self.assertEqual(self.cot.registro.una(s["id"])["tango"]["id"], 3212)

    def test_sin_base_avisa(self):
        self.crear()
        with mock.patch.object(base_tango, "cotizaciones_desde", side_effect=base_tango.BaseNoDisponible("sin base")):
            with self.assertRaisesRegex(PedidoInvalido, "No se pudo buscar en Tango: sin base"):
                self.cot.buscar_en_tango()
        self.assertEqual(self.cot.revision["error"], "sin base")

    def test_corto(self):
        self.assertEqual(corto("0000100003215"), "BA3215")
        self.assertEqual(corto(""), "")


class TestBaseCotizaciones(unittest.TestCase):
    def test_lee_cantidad_y_encabezado(self):
        datos = {"maximo": 3215, "cabeceras": [{"ID_GVA08": 3215, "N_COTIZ": "0000100003215", "ESTADO": 2, "ID_GVA10": 12,
                                                "COD_CLIENT": "TECSPR", "ID_GVA14": 1, "FECHA_EMIS": "2026-11-11T00:00:00",
                                                "MON_CTE": False, "TALONARIO": 128, "COND_VTA": 2, "COD_VENDED": "1",
                                                "COD_TRANSP": "01", "COTIZ": 1570.0}],
                 "renglones": {"ID_GVA08": 3215, "COD_ARTICU": "1084120", "CANTIDAD": 5.0, "PRECIO": 138.0, "N_RENGLON": 1}}
        with mock.patch.object(base_tango, "_correr", return_value=datos):
            c = base_tango._cotizaciones_desde_local(0)["cotizaciones"][0]
        self.assertEqual((c["talonario"], c["cond_vta"], c["vendedor"], c["transporte"], c["cotizacion"]), ("128", "2", "1", "01", 1570.0))
        self.assertEqual(c["renglones"][0]["cantidad"], 5.0)

    def test_defaults_cliente(self):
        datos = {"maximo": 3215, "cotizacion": {"ID_GVA08": 3210, "N_COTIZ": "0000100003210", "TALONARIO": 128, "COND_VTA": 2,
                                                "COD_VENDED": "1", "COD_TRANSP": "01", "NRO_LISTA": 12, "FECHA_EMIS": "2026-11-11T00:00:00",
                                                "MON_CTE": False},
                 "cliente": {"COD_CLIENT": "TECSPR", "COND_VTA": 1, "COD_VENDED": "9", "COD_TRANSP": "02", "NRO_LISTA": 3}}
        base_tango._cache.pop(("defaults_cliente", "TECSPR"), None)
        with mock.patch.object(base_tango, "_correr", return_value=datos), mock.patch.object(base_tango, "es_servidor", return_value=True):
            d = base_tango.defaults_cliente("TECSPR")
        base_tango._cache.pop(("defaults_cliente", "TECSPR"), None)
        self.assertEqual((d["talonario"], d["cond_vta"], d["vendedor"], d["transporte"], d["lista"]), ("128", "2", "1", "01", "12"))
        self.assertEqual(d["ultima"]["numero"], "0000100003210")
        with self.assertRaises(ValueError):
            base_tango.defaults_cliente("x'; DROP")


class TestRutas(unittest.TestCase):
    """Las rutas del servidor, de punta a punta (crear -> pendientes -> cargada)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        carpeta = Path(cls.tmp.name)
        cls.base_falsa = BaseFalsa()
        cls.parches = [mock.patch.object(config, "RUTA_CONFIG", carpeta / "config.ini"),
                       mock.patch.dict("os.environ", {"HERRAMIENTA_TANGO_BASE_LOCAL": "1"}), *cls.base_falsa.parches()]
        for p in cls.parches:
            p.start()
        cfg = config.Config(servidor="http://tango-prueba:17000", company="3", timeout=5, puerto=0, vigencia_saldos=60,
                            repo_actualizaciones="", actualizacion_automatica=False, actualizacion_cada_minutos=15)
        cls.contexto = Contexto(cfg)
        cls.contexto._servicio = SimpleNamespace(editor=None)     # configurado (Cotizar usa su propio servicio falso)
        cls.contexto.cotizar = Cotizar(lambda: ServicioFalso(), RegistroCotizar(carpeta / "cotizar.json"))
        cls.servidor = crear_servidor(cls.contexto, 0)
        cls.url = f"http://127.0.0.1:{cls.servidor.server_address[1]}"
        threading.Thread(target=cls.servidor.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.servidor.shutdown()
        cls.servidor.server_close()
        for p in cls.parches:
            p.stop()
        cls.tmp.cleanup()

    def pedir(self, ruta, datos=None, nombre="Fran"):
        pedido = urllib.request.Request(self.url + ruta, data=None if datos is None else json.dumps(datos).encode(),
                                        headers={"Content-Type": "application/json", "X-Nombre": nombre}, method="GET" if datos is None else "POST")
        try:
            with urllib.request.urlopen(pedido) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_circuito(self):
        estado, d = self.pedir("/api/cotizar/crear", PEDIDO)
        self.assertEqual(estado, 200, d)
        sid = d["datos"]["id"]
        self.assertTrue(d["datos"]["quien"].startswith("Fran (127.0.0.1"))
        _, p = self.pedir("/api/cotizar/pendientes")
        self.assertIn(sid, [x["id"] for x in p["datos"]["solicitudes"]])
        estado, d = self.pedir("/api/cotizar/tomar", {"id": sid}, "Gus")
        self.assertEqual(d["datos"]["estado"], "en_carga")
        _, d = self.pedir("/api/cotizar/cargada", {"id": sid}, "Gus")
        self.assertFalse(d["datos"]["encontrada"])
        self.base_falsa.grabar(en_tango(self.base_falsa.maximo + 1))
        _, d = self.pedir("/api/cotizar/cargada", {"id": sid}, "Gus")
        self.assertTrue(d["datos"]["encontrada"], d)
        _, todas = self.pedir("/api/cotizar")
        s = next(x for x in todas["datos"]["solicitudes"] if x["id"] == sid)
        self.assertEqual(s["estado"], "cargada")
        self.assertEqual(s["estado_texto"], "Cargada en Tango")

    def test_errores(self):
        estado, d = self.pedir("/api/cotizar/crear", {**PEDIDO, "cliente": "NOEXISTE"})
        self.assertEqual(estado, 400)
        self.assertIn("no está en Tango", d["error"])
        estado, d = self.pedir("/api/cotizar/tomar", {"id": 999})
        self.assertEqual(estado, 400)
        estado, d = self.pedir("/api/cotizar/candidatas?id=x")
        self.assertEqual(estado, 400)

    def test_encabezado_sin_base(self):
        with mock.patch.object(base_tango, "defaults_cliente", side_effect=base_tango.BaseNoDisponible("sin base")):
            estado, d = self.pedir("/api/cotizar/cliente?codigo=TECSPR")
        self.assertEqual(estado, 200)
        self.assertEqual(d["datos"], {"error": "sin base"})

    def test_en_otra_pc_se_reenvia_al_servidor(self):
        # con el servidor en otra PC, el manejador le pasa el pedido (_reenviar) en lugar de atenderlo
        from herramienta_tango.web import servidor as srv
        llamadas = []
        manejador = self.servidor.RequestHandlerClass
        with mock.patch.object(srv, "_recuentos_en_otra_pc", return_value=("servidor", 8085)), \
             mock.patch.object(manejador, "_reenviar", lambda self, destino, cuerpo=None: (llamadas.append((self.path, destino)),
                                                                                         self._json(200, {"ok": True, "datos": "reenviado"}))):
            _, d = self.pedir("/api/cotizar/pendientes")
            _, d2 = self.pedir("/api/cotizar/crear", PEDIDO)
        self.assertEqual(d["datos"], "reenviado")
        self.assertEqual(d2["datos"], "reenviado")
        self.assertEqual([x[0] for x in llamadas], ["/api/cotizar/pendientes", "/api/cotizar/crear"])


class TestAvisos(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.avisos = []
        self.a = AvisosCotizar(8085, lambda t, x, u: self.avisos.append((t, x, u)), Path(self.tmp.name) / "avisadas.json")
        self.pend = []
        self.a._pendientes = lambda: self.pend

    def tearDown(self):
        self.tmp.cleanup()

    def sol(self, i, estado="enviada"):
        return {"id": i, "estado": estado, "cliente": f"CLIENTE {i}", "renglones": 3, "total": 1228.4, "quien": "Fran"}

    def test_avisa_una_vez_cada_una(self):
        self.pend = [self.sol(1)]
        self.a.revisar()
        self.assertEqual(self.avisos, [("Cotización para cargar · CLIENTE 1", "3 artículos · USD 1.228,40 · pedida por Fran",
                                        "http://127.0.0.1:8085/cotizar?ver=1")])
        self.a.revisar()
        self.assertEqual(len(self.avisos), 1)
        self.pend = [self.sol(1), self.sol(2), self.sol(3, "en_carga")]
        self.a.revisar()
        self.assertEqual([u for _, _, u in self.avisos[1:]], ["http://127.0.0.1:8085/cotizar?ver=2"])

    def test_al_activarlo_un_solo_aviso_con_las_que_habia(self):
        self.pend = [self.sol(1), self.sol(2)]
        self.a.revisar()
        self.assertEqual(len(self.avisos), 1)
        self.assertEqual(self.avisos[0][0], "Hay 2 cotizaciones para cargar")
        self.assertTrue(self.avisos[0][2].endswith("/cotizar?vista=cargar"))

    def test_textos(self):
        t, x = texto_aviso(self.sol(1))
        self.assertIn("CLIENTE 1", t)
        script = script_notificacion("Título <con> & cosas", "texto", "http://127.0.0.1:8085/cotizar?ver=1&x=2")
        self.assertIn("FromBase64String", script)
        self.assertNotIn("<con>", script)          # el XML va en base64: nada de comillas ni tags sueltos


if __name__ == "__main__":
    unittest.main()
