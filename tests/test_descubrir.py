import unittest
from unittest import mock

from herramienta_tango import descubrir


class Redes(unittest.TestCase):
    def test_solo_redes_privadas(self):
        redes = descubrir._redes(["192.168.1.35", "100.85.16.63", "8.8.8.8", "10.0.5.9", "169.254.1.2"])
        self.assertEqual([str(r) for r in redes], ["192.168.1.0/24", "10.0.5.0/24"])

    def test_no_repite_ni_pasa_del_maximo(self):
        ips = ["192.168.1.2", "192.168.1.3", "10.0.1.1", "10.0.2.1", "10.0.3.1", "10.0.4.1"]
        self.assertEqual(len(descubrir._redes(ips)), descubrir.MAX_REDES)


class Buscar(unittest.TestCase):
    def test_si_esta_en_esta_pc_no_busca_en_la_red(self):
        with mock.patch.object(descubrir, "_puerto_abierto", return_value=True) as abierto, \
             mock.patch.object(descubrir, "_responde_http", return_value=True):
            r = descubrir.buscar(["192.168.1.35"])
        self.assertEqual(r, [{"servidor": "http://localhost:17000", "ip": "127.0.0.1", "esta_pc": True}])
        abierto.assert_called_once()

    def test_encuentra_en_la_red_con_nombre(self):
        abierto = lambda ip, puerto, espera=0: ip == "192.168.1.10"
        with mock.patch.object(descubrir, "_puerto_abierto", side_effect=abierto), \
             mock.patch.object(descubrir, "_responde_http", return_value=True), \
             mock.patch.object(descubrir, "_nombre", return_value="servidor"):
            r = descubrir.buscar(["192.168.1.35"])
        self.assertEqual(r, [{"servidor": "http://servidor:17000", "ip": "192.168.1.10", "esta_pc": False}])

    def test_sin_nombre_usa_la_ip_y_descarta_lo_que_no_es_web(self):
        abierto = lambda ip, puerto, espera=0: ip in ("192.168.1.10", "192.168.1.20")
        with mock.patch.object(descubrir, "_puerto_abierto", side_effect=abierto), \
             mock.patch.object(descubrir, "_responde_http", side_effect=lambda base: "192.168.1.20" in base), \
             mock.patch.object(descubrir, "_nombre", return_value=None):
            r = descubrir.buscar(["192.168.1.35"])
        self.assertEqual([x["servidor"] for x in r], ["http://192.168.1.20:17000"])

    def test_no_se_busca_a_si_misma(self):
        vistas = []
        def abierto(ip, puerto, espera=0):
            vistas.append(ip); return False
        with mock.patch.object(descubrir, "_puerto_abierto", side_effect=abierto):
            self.assertEqual(descubrir.buscar(["192.168.1.35"]), [])
        self.assertNotIn("192.168.1.35", vistas)
        self.assertEqual(len(vistas), 1 + 253)       # esta PC (127.0.0.1) y el resto de la red


if __name__ == "__main__":
    unittest.main()
