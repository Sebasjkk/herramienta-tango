"""Cotizacion de origen de un pedido y pedidos de una cotizacion (entregas parciales por OC)."""
import unittest
from unittest import mock

from base_falsa import BaseFalsa
from herramienta_tango import base_tango, origen_pedidos
from herramienta_tango.tango.modelos import Cotizacion, Pedido, RenglonCotizacion


def cot(id_, n, cliente="METALI", fecha="2026-11-11", estado=4):
    return Cotizacion(id=id_, talonario=128, numero=f"00001{n:08d}", numero_corto=f"BA{n}", fecha=fecha, vigencia="2026-12-30",
                      codigo_cliente=cliente, cliente="METALIZA", vendedor="FM", estado=estado, estado_texto="Procesada",
                      moneda="US$", perdida=False)


def ren(n, codigo, cant=1.0):
    return RenglonCotizacion(numero=f"00001{n:08d}", codigo_articulo=codigo, descripcion=codigo, cantidad=cant, precio=1,
                             descuento=0, pendiente=None)


def ped(id_, fecha="2026-12-07", oc="4500001", cliente="METALI", estado=2, leyendas=()):
    return Pedido(id=id_, numero=f"0000100000{id_:04d}", codigo_cliente=cliente, cliente="METALIZA", fecha=fecha,
                  fecha_entrega=None, estado=estado, orden_compra_cliente=oc, fecha_orden_compra=None, deposito="",
                  lista_precios="", total=0, leyendas=tuple(leyendas))


class Gestion:
    def __init__(self, renglones):
        self.renglones = renglones
        self.pedidos_consultados = []

    def detalle(self, id_pedido):
        self.pedidos_consultados.append(id_pedido)
        return {"renglones": [{"codigo": c, "cantidad": q, "entregado": e, "falta": q - e}
                              for c, q, e in self.renglones.get(id_pedido, [])], "leyendas": [], "observaciones": ""}


class GestionConAvance(Gestion):
    def avance(self, ids):
        return {i: {"renglones": self.detalle(i)["renglones"]} for i in ids}


class Servicio:
    def __init__(self, cots, rens, peds, renglones_pedidos):
        self._c, self._r, self._p = cots, rens, peds
        self.gestion_pedidos = Gestion(renglones_pedidos)

    def cotizaciones(self, f=False):
        return self._c, 1.0

    def renglones_cotizaciones(self, f=False):
        return self._r, 1.0

    def pedidos(self, f=False):
        return self._p, 1.0


def servicio_caso():
    """BA3212 de METALIZA con 4 renglones; el pedido 50 lleva solo METCO 231A (lo que habia en stock)."""
    cots = [cot(12, 3212), cot(13, 3213, cliente="OTRO")]
    rens = [ren(3212, "1072676", 72.64), ren(3212, "1001053"), ren(3212, "1001061"), ren(3212, "1041073"),
            ren(3213, "1072676")]
    peds = [ped(50), ped(51, fecha="2026-12-20"), ped(60, oc="999")]
    return Servicio(cots, rens, peds, {50: [("1072676", 72.64, 0)], 51: [("1001053", 15.89, 15.89)], 60: [("ZZZ", 1, 0)]})


class TestOrigenPedidos(unittest.TestCase):
    def setUp(self):
        origen_pedidos._cache.clear()
        base_tango._cache.clear()

    def sin_base(self):
        return mock.patch.object(base_tango, "cotizacion_pedido", side_effect=base_tango.BaseNoDisponible("sin base"))

    def test_pedido_por_parecido_con_lo_que_quedo_afuera(self):
        with self.sin_base():
            d, _ = origen_pedidos.de_pedido(servicio_caso(), 50)
        self.assertEqual([c["numero_corto"] for c in d["cotizaciones"]], ["BA3212"])     # BA3213 es de otro cliente
        c = d["cotizaciones"][0]
        self.assertEqual(c["segun"], "parecido")
        self.assertEqual([r["codigo"] for r in c["renglones"] if not r["en_pedido"]], ["1001053", "1001061", "1041073"])
        self.assertEqual([x["id"] for x in d["misma_oc"]], [51])                              # la otra entrega de la OC
        self.assertIn("Deducida", d["aviso"])

    def test_pedido_por_base(self):
        with mock.patch.object(base_tango, "cotizacion_pedido",
                               return_value={"origen": "GVA21.N_COTIZ", "pares": [{"pedido": 50, "cotizacion": 12}]}):
            d, _ = origen_pedidos.de_pedido(servicio_caso(), 50)
        self.assertEqual(d["cotizaciones"][0]["segun"], "base")
        self.assertEqual(d["aviso"], "")

    def test_pedido_por_leyenda(self):
        s = servicio_caso()
        s._p[0] = ped(50, leyendas=("Cotizacion BA 3213",))
        with self.sin_base():
            d, _ = origen_pedidos.de_pedido(s, 50)
        self.assertEqual([(c["numero_corto"], c["segun"]) for c in d["cotizaciones"]], [("BA3213", "leyenda")])

    def test_cotizacion_reparte_renglones_entre_pedidos(self):
        with self.sin_base():
            d, _ = origen_pedidos.de_cotizacion(servicio_caso(), 12)
        self.assertEqual(sorted(p["id"] for p in d["pedidos"]), [50, 51])
        por = {r["codigo"]: r["pedidos"] for r in d["renglones"]}
        self.assertEqual(por["1072676"][0]["falta"], 72.64)
        self.assertEqual(por["1001053"][0]["entregado"], 15.89)
        self.assertEqual(por["1001061"], [])                                                   # no se pidio
        self.assertEqual(por["1041073"], [])

    def test_cotizacion_no_se_queda_con_pedidos_de_otra(self):
        s = servicio_caso()
        s._c.append(cot(14, 3214, fecha="2026-12-15"))                    # cotizacion posterior con 1001053
        s._r.append(ren(3214, "1001053"))
        with self.sin_base():
            d, _ = origen_pedidos.de_cotizacion(s, 12)
        self.assertEqual([p["id"] for p in d["pedidos"]], [50])          # el 51 sale de la BA3214

    def test_circuito_de_todas(self):
        s = servicio_caso()
        s.gestion_pedidos = GestionConAvance(s.gestion_pedidos.renglones)
        s.remitos = lambda f=False: ([], 1.0)
        rem = {"relacion": True, "remitos": {"R0000800000110": [{"id": 50, "numero": "x"}]},
               "facturas": {"R0000800000110": [{"tipo": "Factura", "numero": "A 0001-00000001"}]}}
        with self.sin_base(), mock.patch.object(base_tango, "remitos_con_pedido", return_value=rem):
            d, _ = origen_pedidos.circuito(s)
        c = d["cotizaciones"][12]
        self.assertEqual(sorted(p["id"] for p in c["pedidos"]), [50, 51])
        self.assertEqual((c["renglones"], c["renglones_pedidos"]), (4, 2))
        self.assertEqual(c["falta"], 72.64)                                       # el 51 ya se entrego
        self.assertEqual(c["remitos"][0]["facturas"][0]["numero"], "A 0001-00000001")
        self.assertEqual(d["cotizaciones"][13]["pedidos"], [])                   # otro cliente

    def test_circuito_cruza_por_id_de_articulo(self):
        """La API de pedidos trae ID_STA11 y no el codigo: igual cuenta cuantos renglones se pidieron (BA3230)."""
        from types import SimpleNamespace
        s = Servicio([cot(30, 3230, fecha="2026-12-07", estado=3)],
                     [ren(3230, "1041073", 20), ren(3230, "1001053"), ren(3230, "1001061"), ren(3230, "1072676")],
                     [ped(49)], {})

        class SoloId(GestionConAvance):
            def avance(self, ids):
                return {i: {"renglones": [{"codigo": "", "id_articulo": 7, "cantidad": 9.08, "entregado": 0, "falta": 9.08}]}
                        for i in ids}
        s.gestion_pedidos = SoloId({})
        s.articulos = lambda f=False: ([SimpleNamespace(id=7, codigo="1041073 ")], 1.0)
        s.remitos = lambda f=False: ([], 1.0)
        with mock.patch.object(base_tango, "cotizacion_pedido",
                               return_value={"origen": "GVA21.N_COTIZ", "pares": [{"pedido": 49, "cotizacion": 30}]}), \
             mock.patch.object(base_tango, "remitos_con_pedido", return_value={"remitos": {}, "facturas": {}}):
            d, _ = origen_pedidos.circuito(s)
        c = d["cotizaciones"][30]
        self.assertEqual((c["renglones"], c["renglones_pedidos"]), (4, 1))
        self.assertEqual(c["falta"], 9.08)

    def test_factura_antes_del_remito(self):
        """Facturado sobre el pedido y sin remitir: el circuito lo cuenta y trae la factura con su pago."""
        s = Servicio([cot(30, 3230, fecha="2026-12-01")], [ren(3230, "1041073", 12)], [ped(44)], {})

        class Facturado(GestionConAvance):
            def avance(self, ids):
                return {i: {"renglones": [{"codigo": "1041073", "cantidad": 12, "entregado": 0, "falta": 12,
                                           "pendiente_facturar": 0}]} for i in ids}
        s.gestion_pedidos = Facturado({})
        s.remitos = lambda f=False: ([], 1.0)
        fac = {"tipo": "Factura", "numero": "A 0003-00013100", "t_comp": "FAC", "n_comp": "A000300013100",
               "fecha": "2026-12-05", "sin_entregar": True, "pagada": False, "pendiente": 1500.5}
        with mock.patch.object(base_tango, "cotizacion_pedido",
                               return_value={"origen": "GVA21.N_COTIZ", "pares": [{"pedido": 44, "cotizacion": 30}]}), \
             mock.patch.object(base_tango, "remitos_con_pedido",
                               return_value={"remitos": {}, "facturas": {}, "facturas_pedido": {"44": [fac]}}):
            d, _ = origen_pedidos.circuito(s)
        c = d["cotizaciones"][30]
        self.assertEqual(c["facturado_sin_entregar"], 12)
        self.assertEqual([(f["numero"], f["pagada"], f["pedido"]) for f in c["facturas_sin_remito"]], [("A 0003-00013100", False, "44")])
        self.assertFalse(c["pedidos"][0]["sin_efecto"])

    def test_pedido_cerrado_sin_entregar_queda_sin_efecto(self):
        s = servicio_caso()
        s.gestion_pedidos = GestionConAvance(s.gestion_pedidos.renglones)
        s.remitos = lambda f=False: ([], 1.0)
        s._p[0] = ped(50, estado=4)                                              # el 50 se cerro sin entregar
        with self.sin_base(), mock.patch.object(base_tango, "remitos_con_pedido",
                                                return_value={"relacion": True, "remitos": {}, "facturas": {}}):
            d, _ = origen_pedidos.circuito(s)
            c = d["cotizaciones"][12]
            self.assertEqual({p["id"]: p["sin_efecto"] for p in c["pedidos"]}, {50: True, 51: False})
            self.assertEqual({p["motivo"] for p in c["pedidos"] if p["sin_efecto"]}, {"cerrado"})
            self.assertEqual(c["renglones_pedidos"], 1)                           # solo cuenta el 51
            self.assertEqual(c["falta"], 0)                                       # lo del 50 no es "falta"
            origen_pedidos._cache.clear()
            s._p = [ped(50, estado=4)]                                            # sin pedido nuevo todavia
            d, _ = origen_pedidos.circuito(s)
            c = d["cotizaciones"][12]
            self.assertEqual([p["sin_efecto"] for p in c["pedidos"]], [True])
            self.assertEqual(c["renglones_pedidos"], 0)
            # La ficha del pedido cerrado dice cual es el nuevo
            origen_pedidos._cache.clear()
            s._p = [ped(50, estado=4), ped(52, fecha="2026-12-09", oc="4500001")]
            s.gestion_pedidos.renglones[52] = [("1072676", 72.64, 0)]
            o, _ = origen_pedidos.de_pedido(s, 50)
            self.assertEqual([x["id"] for x in o["otros_de_cotizacion"]], [52])

    def test_pedido_anulado_que_tango_da_por_entregado(self):
        """Como la BA3212 con el pedido 48: al anularlo Tango deja en 0 lo que faltaba descargar, entonces el
        pedido parece entregado entero aunque no tenga remitos. Va tachado y el nuevo, hecho a mano, al lado."""
        s = servicio_caso()
        s.gestion_pedidos = GestionConAvance({48: [("1072676", 72.64, 72.64)], 60: [("ZZZ", 1, 0)]})
        s.remitos = lambda f=False: ([], 1.0)
        s._p = [ped(48, fecha="2026-12-04", estado=5), ped(60, oc="999")]
        base = {"origen": "GVA21.N_COTIZ", "pares": [{"pedido": 48, "cotizacion": 12}]}
        sin_remitos = {"relacion": True, "remitos": {}, "facturas": {}}
        with mock.patch.object(base_tango, "cotizacion_pedido", return_value=base), \
                mock.patch.object(base_tango, "remitos_con_pedido", return_value=sin_remitos):
            d, _ = origen_pedidos.circuito(s)
            c = d["cotizaciones"][12]
            self.assertEqual([(p["id"], p["sin_efecto"], p["motivo"]) for p in c["pedidos"]], [(48, True, "anulado")])
            self.assertEqual((c["entregado"], c["remitos"]), (0, []))
            # Se carga el pedido nuevo a mano (sin unir a la cotizacion en Tango)
            origen_pedidos._cache.clear()
            s._p += [ped(52, fecha="2026-12-09"), ped(53, fecha="2026-12-01")]   # el 53 es anterior al anulado
            s.gestion_pedidos.renglones[52] = [("1072676", 40, 0)]
            s.gestion_pedidos.renglones[53] = [("1072676", 5, 0)]
            d, _ = origen_pedidos.circuito(s)
            c = d["cotizaciones"][12]
            self.assertEqual([(p["id"], p["sin_efecto"]) for p in c["pedidos"]], [(48, True), (52, False)])
            self.assertEqual(c["segun"], "reemplazo")
            self.assertEqual((c["pedido"], c["falta"], c["renglones_pedidos"]), (40, 40, 1))
            self.assertEqual(d["cotizaciones"][13]["pedidos"], [])
            # Las fichas dicen lo mismo
            o, _ = origen_pedidos.de_cotizacion(s, 12)
            self.assertEqual([(p["id"], p["sin_efecto"]) for p in o["pedidos"]], [(48, True), (52, False)])
            self.assertEqual([x["pedido"] for x in o["renglones"][0]["pedidos"]], ["52"])
            o, _ = origen_pedidos.de_pedido(s, 52)
            self.assertEqual([(x["numero_corto"], x["segun"]) for x in o["cotizaciones"]], [("BA3212", "reemplazo")])
            self.assertEqual([x["id"] for x in o["otros_de_cotizacion"]], [48])
            o, _ = origen_pedidos.de_pedido(s, 48)
            self.assertEqual([x["id"] for x in o["otros_de_cotizacion"]], [52])

    def test_base_sql_encuentra_columna(self):
        b = BaseFalsa([("INFORMATION_SCHEMA", [{"t": "GVA21", "c": "ID_GVA21"}, {"t": "GVA21", "c": "NRO_PEDIDO"},
                                               {"t": "GVA03", "c": "NRO_PEDIDO"}, {"t": "GVA03", "c": "N_COTIZ"},
                                               {"t": "GVA03", "c": "TALON_PED"}]),
                       ("FROM GVA03 x", [{"ID_PEDIDO": 50, "ID_COT": 12, "N_COTIZ": "0000100003212"}])])
        with mock.patch.object(base_tango.sys, "platform", "win32"), b.parche():
            r = base_tango.cotizacion_pedido()
        self.assertEqual(r["origen"], "GVA03.N_COTIZ + GVA03.NRO_PEDIDO")
        self.assertEqual(r["pares"], [{"pedido": 50, "cotizacion": 12, "numero": "0000100003212"}])
        self.assertIn("p.TALON_PED = x.TALON_PED", b.todo)

    def test_base_sql_sin_columna(self):
        b = BaseFalsa([("INFORMATION_SCHEMA", [{"t": "GVA21", "c": "ID_GVA21"}])])
        with mock.patch.object(base_tango.sys, "platform", "win32"), b.parche():
            r = base_tango.cotizacion_pedido()
        self.assertIsNone(r["origen"])
        self.assertEqual(r["pares"], [])


if __name__ == "__main__":
    unittest.main()
