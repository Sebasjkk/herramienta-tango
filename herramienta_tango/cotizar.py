"""
Cotizar: Fran arma la cotizacion en la Herramienta y Gus la carga en Tango de escritorio.

No se usa la API de Pedidos (y la API no crea cotizaciones): la Herramienta no escribe en Tango.
  1. Fran elige cliente, articulos, cantidades y precios (en dolares) y la envia.
  2. A Gus le llega un aviso (avisos_cotizar.py, en su PC) y ve todo en el orden de la pantalla
     "Generacion de cotizaciones" de Tango, para copiar cada dato con un clic.
  3. Cuando Gus la graba en Tango, la Herramienta la encuentra sola en la base (mismo cliente y
     mismos articulos, cargada despues de que Fran la envio), le deja a Fran el numero y el PDF,
     y marca lo que no coincide (precio, cantidad, bonificacion).

Estados: enviada -> en_carga (Gus la esta cargando) -> cargada, o devuelta (Gus la devuelve con
un comentario; Fran la corrige y vuelve a enviada).

Todo se guarda en cotizar.json, en la Herramienta del servidor de Tango (las otras PCs le reenvian
los pedidos, como con los recuentos). La busqueda en Tango corre solo en el servidor.
"""

from __future__ import annotations

import calendar
import json
import logging
import threading
from datetime import date, datetime
from pathlib import Path

from . import base_tango, config
from .precios import PedidoInvalido
from .tango import TangoError

log = logging.getLogger(__name__)

MAX_RENGLONES = 40
MAX_OBSERVACIONES = 120
MAX_NOTA = 300
MAX_HISTORIAL = 400           # solicitudes que se guardan (las mas viejas cargadas se van)
CADA_SEGUNDOS = 120
EPS = 0.005
PENDIENTES = ("enviada", "en_carga")
TEXTO_ESTADO = {"enviada": "Para cargar", "en_carga": "Cargándose", "cargada": "Cargada en Tango", "devuelta": "Devuelta"}


def ruta_registro() -> Path:
    return config.CARPETA / "cotizar.json"


def _ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _un_mes_despues(d: date) -> date:
    """Como propone Tango la vigencia: el mismo dia del mes que viene (11/11 -> 11/12)."""
    anio, mes = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return date(anio, mes, min(d.day, calendar.monthrange(anio, mes)[1]))


def _numero(valor, que: str, minimo: float | None = 0, maximo: float = 1e9) -> float:
    if valor in (None, ""):
        raise PedidoInvalido(f"Falta {que}.")
    texto = str(valor).strip()
    if "," in texto:                       # 1.234,56 o 12,5
        texto = texto.replace(".", "").replace(",", ".")
    try:
        n = float(texto)
    except ValueError:
        raise PedidoInvalido(f"{que[0].upper() + que[1:]} no es un número.") from None
    if n != n or (minimo is not None and n < minimo) or n > maximo:
        raise PedidoInvalido(f"Revisá {que}.")
    return round(n, 4)


def corto(numero: str) -> str:
    """'0000100003215' -> 'BA3215', como lo imprime el formulario de cotizaciones."""
    d = "".join(ch for ch in (numero or "") if ch.isdigit())
    return "BA" + (d[-8:].lstrip("0") or "0") if d else (numero or "")


def nombre(quien: str) -> str:
    """'Fran (10.0.0.5)' -> 'Fran'."""
    return (quien or "").split(" (")[0].strip()


def total(s: dict) -> float:
    sub = sum(r["cantidad"] * r["precio"] * (1 - (r.get("bonificacion") or 0) / 100) for r in s["renglones"])
    return round(sub * (1 - (s.get("bonificacion") or 0) / 100), 2)


class RegistroCotizar:
    """Solicitudes de cotizacion en un archivo JSON de la carpeta del programa."""

    def __init__(self, ruta: Path | None = None):
        self.ruta = ruta or ruta_registro()
        self._lock = threading.RLock()

    def _leer(self) -> list[dict]:
        try:
            datos = json.loads(self.ruta.read_text(encoding="utf-8"))
            return datos if isinstance(datos, list) else []
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def _guardar(self, datos: list[dict]) -> None:
        if len(datos) > MAX_HISTORIAL:
            viejas = sorted((s for s in datos if s["estado"] == "cargada"), key=lambda s: s["id"])
            sobran = {s["id"] for s in viejas[:len(datos) - MAX_HISTORIAL]}
            datos = [s for s in datos if s["id"] not in sobran]
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.ruta.with_suffix(".tmp")
        tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.ruta)

    def todas(self) -> list[dict]:
        with self._lock:
            return sorted(self._leer(), key=lambda s: s["id"], reverse=True)

    def una(self, id_solicitud: int) -> dict:
        s = next((x for x in self.todas() if x["id"] == id_solicitud), None)
        if s is None:
            raise PedidoInvalido("Esa cotización ya no existe.")
        return s

    def agregar(self, s: dict) -> dict:
        with self._lock:
            datos = self._leer()
            s = {**s, "id": max([x["id"] for x in datos] + [0]) + 1}
            datos.append(s)
            self._guardar(datos)
            return s

    def cambiar(self, id_solicitud: int, cambio) -> dict | None:
        """Aplica cambio(s) y guarda. Si cambio marca s["_borrar"], se borra (devuelve None)."""
        with self._lock:
            datos = self._leer()
            s = next((x for x in datos if x["id"] == id_solicitud), None)
            if s is None:
                raise PedidoInvalido("Esa cotización ya no existe.")
            cambio(s)
            self._guardar([x for x in datos if not x.get("_borrar")])
            return None if s.get("_borrar") else s


class Cotizar:
    def __init__(self, servicio_fn, registro: RegistroCotizar | None = None):
        self._servicio = servicio_fn            # funcion: devuelve el ServicioTango actual
        self.registro = registro or RegistroCotizar()
        self._parar = threading.Event()
        self._buscando = threading.Lock()
        self.revision = {"activa": False, "ultima": None, "error": None}

    # ------------------------------------------------------------ consultas
    def todas(self) -> dict:
        return {"solicitudes": [self._para_ver(s) for s in self.registro.todas()], "revision": dict(self.revision)}

    def pendientes(self) -> dict:
        pend = [s for s in self.registro.todas() if s["estado"] in PENDIENTES]
        pend.sort(key=lambda s: s["id"])
        return {"cantidad": len(pend), "devueltas": sum(1 for s in self.registro.todas() if s["estado"] == "devuelta"),
                "solicitudes": [{"id": s["id"], "estado": s["estado"], "creada": s["creada"], "quien": nombre(s["quien"]),
                                 "cliente": s["cliente"]["razon_social"], "codigo_cliente": s["cliente"]["codigo"],
                                 "renglones": len(s["renglones"]), "total": total(s)} for s in pend]}

    @staticmethod
    def _para_ver(s: dict) -> dict:
        return {**s, "total": total(s), "estado_texto": TEXTO_ESTADO.get(s["estado"], s["estado"]),
                "quien_nombre": nombre(s["quien"])}

    # ------------------------------------------------------------ alta y cambios
    def _validar(self, datos: dict) -> dict:
        if not isinstance(datos, dict):
            raise PedidoInvalido("Pedido inválido.")
        servicio = self._servicio()
        codigo = str(datos.get("cliente") or "").strip().upper()
        if not codigo:
            raise PedidoInvalido("Elegí el cliente.")
        cliente = next((c for c in servicio.clientes()[0] if c.codigo.strip().upper() == codigo), None)
        if cliente is None:
            raise PedidoInvalido("Ese cliente no está en Tango.")
        renglones = datos.get("renglones")
        if not isinstance(renglones, list) or not renglones:
            raise PedidoInvalido("Agregá al menos un artículo.")
        if len(renglones) > MAX_RENGLONES:
            raise PedidoInvalido(f"Una cotización puede tener hasta {MAX_RENGLONES} artículos.")
        articulos = {a.codigo.strip(): a for a in servicio.articulos()[0]}
        salida, vistos = [], set()
        for i, r in enumerate(renglones, 1):
            if not isinstance(r, dict):
                raise PedidoInvalido("Pedido inválido.")
            cod = str(r.get("articulo") or "").strip()
            art = articulos.get(cod)
            if art is None:
                raise PedidoInvalido(f"Artículo {i}: elegí un artículo de la lista.")
            if cod in vistos:
                raise PedidoInvalido(f"{cod} está dos veces: dejalo en un solo renglón.")
            vistos.add(cod)
            cantidad = _numero(r.get("cantidad"), f"la cantidad de {cod}", maximo=1e7)
            precio = _numero(r.get("precio"), f"el precio de {cod}", maximo=1e9)
            if cantidad <= 0:
                raise PedidoInvalido(f"Artículo {i} ({cod}): poné una cantidad mayor que cero.")
            if precio <= 0:
                raise PedidoInvalido(f"Artículo {i} ({cod}): poné el precio.")
            bonif = _numero(r.get("bonificacion") or 0, f"la bonificación de {cod}", maximo=100)
            salida.append({"codigo": cod, "descripcion": art.descripcion, "unidad": art.unidad,
                           "cantidad": cantidad, "precio": precio, "bonificacion": bonif})
        hoy = date.today()
        vig = str(datos.get("vigencia") or "").strip()
        if vig:
            try:
                vigencia = date.fromisoformat(vig)
            except ValueError:
                raise PedidoInvalido("La vigencia no es una fecha.") from None
            if not hoy <= vigencia <= date(hoy.year + 1, hoy.month, min(hoy.day, 28)):
                raise PedidoInvalido("La vigencia tiene que ser desde hoy y hasta dentro de un año.")
        else:
            vigencia = _un_mes_despues(hoy)
        return {"cliente": {"codigo": cliente.codigo, "razon_social": cliente.razon_social, "lista": cliente.lista_precios},
                "vigencia": vigencia.isoformat(),
                "observaciones": " ".join(str(datos.get("observaciones") or "").split())[:MAX_OBSERVACIONES],
                "bonificacion": _numero(datos.get("bonificacion") or 0, "la bonificación general", maximo=100),
                "renglones": salida}

    def _desde_id(self) -> int | None:
        """La ultima cotizacion que hay en Tango ahora: la de Fran va a ser posterior."""
        try:
            return base_tango.maximo_cotizacion()
        except (base_tango.BaseNoDisponible, ValueError):
            return None

    def crear(self, datos: dict, quien: str) -> dict:
        s = self._validar(datos)
        ahora = _ahora()
        s.update(estado="enviada", creada=ahora, quien=quien, desde_id=self._desde_id(), tango=None,
                 historial=[{"fecha": ahora, "quien": quien, "accion": "Enviada"}])
        s = self.registro.agregar(s)
        log.info(f"Cotizar: {quien} envió la {s['id']} ({s['cliente']['razon_social']}, {len(s['renglones'])} artículos)")
        return self._para_ver(s)

    def editar(self, id_solicitud: int, datos: dict, quien: str) -> dict:
        nuevo = self._validar(datos)
        desde = self._desde_id()

        def cambio(s):
            if s["estado"] not in ("enviada", "devuelta"):
                raise PedidoInvalido("Gus ya la está cargando: pedile que te la devuelva para cambiarla.")
            reenviada = s["estado"] == "devuelta"
            s.update(nuevo, estado="enviada")
            if desde is not None:
                s["desde_id"] = desde
            s["historial"].append({"fecha": _ahora(), "quien": quien, "accion": "Corregida y reenviada" if reenviada else "Corregida"})
        return self._para_ver(self.registro.cambiar(id_solicitud, cambio))

    def tomar(self, id_solicitud: int, quien: str) -> dict:
        def cambio(s):
            if s["estado"] not in PENDIENTES:
                raise PedidoInvalido("Esa cotización ya no está para cargar.")
            if s["estado"] == "enviada":
                s["estado"] = "en_carga"
                s["historial"].append({"fecha": _ahora(), "quien": quien, "accion": "La está cargando"})
        return self._para_ver(self.registro.cambiar(id_solicitud, cambio))

    def devolver(self, id_solicitud: int, nota: str, quien: str) -> dict:
        nota = " ".join(str(nota or "").split())[:MAX_NOTA]
        if not nota:
            raise PedidoInvalido("Escribí qué hay que corregir.")

        def cambio(s):
            if s["estado"] not in PENDIENTES:
                raise PedidoInvalido("Esa cotización ya no está para cargar.")
            s["estado"] = "devuelta"
            s["historial"].append({"fecha": _ahora(), "quien": quien, "accion": "Devuelta", "nota": nota})
        return self._para_ver(self.registro.cambiar(id_solicitud, cambio))

    def borrar(self, id_solicitud: int, quien: str) -> None:
        def cambio(s):
            if s["estado"] not in ("enviada", "devuelta"):
                raise PedidoInvalido("Esa cotización ya se está cargando o está en Tango: no se puede borrar.")
            s["_borrar"] = True
        self.registro.cambiar(id_solicitud, cambio)
        log.info(f"Cotizar: {quien} borró la {id_solicitud}")

    def desvincular(self, id_solicitud: int, quien: str) -> dict:
        """Si se vinculo con la cotizacion equivocada: vuelve a 'cargandose' y se busca de nuevo."""
        def cambio(s):
            if s["estado"] != "cargada":
                raise PedidoInvalido("Esa cotización no está vinculada con Tango.")
            anterior = s.get("tango") or {}
            if anterior.get("id") is not None and anterior["id"] not in s.setdefault("descartadas", []):
                s["descartadas"].append(anterior["id"])       # que no la vuelva a vincular sola
            numero = anterior.get("numero_corto", "")
            s.update(estado="en_carga", tango=None)
            s["historial"].append({"fecha": _ahora(), "quien": quien, "accion": f"No era la {numero}"})
        return self._para_ver(self.registro.cambiar(id_solicitud, cambio))

    # ------------------------------------------------------------ Tango
    def encabezado(self, codigo: str, forzar: bool = False) -> dict:
        """Talonario, condicion, vendedor, transporte y lista como la ultima cotizacion del cliente.
        Es una ayuda: si la base no esta, Gus lo completa como siempre."""
        try:
            if forzar:
                base_tango._cache.pop(("defaults_cliente", codigo), None)
            return base_tango.defaults_cliente(codigo)
        except (ValueError, base_tango.BaseNoDisponible) as e:
            return {"error": str(e)}

    def _cotizaciones_tango(self, desde_id: int) -> list[dict]:
        return base_tango.cotizaciones_desde(max(0, desde_id))["cotizaciones"]

    @staticmethod
    def _candidata_valida(s: dict, c: dict) -> bool:
        if (c.get("codigo_cliente") or "").strip().upper() != s["cliente"]["codigo"].strip().upper():
            return False
        if c["id"] in (s.get("descartadas") or []):
            return False
        if s.get("desde_id") is not None:
            return c["id"] > s["desde_id"]
        return str(c.get("fecha") or "")[:10] >= s["creada"][:10]

    @staticmethod
    def diferencias(s: dict, c: dict) -> list[dict]:
        """Lo que Gus cargo distinto de lo que pidio Fran."""
        dif = []
        tango = {}
        for r in c.get("renglones") or []:
            tango.setdefault(r["codigo"], r)
        pedidos = {r["codigo"] for r in s["renglones"]}
        for r in s["renglones"]:
            t = tango.get(r["codigo"])
            if t is None:
                dif.append({"codigo": r["codigo"], "que": "falta", "texto": f"{r['codigo']}: no está en la cotización de Tango"})
                continue
            if t.get("cantidad") is not None and abs(t["cantidad"] - r["cantidad"]) > EPS:
                dif.append({"codigo": r["codigo"], "que": "cantidad", "pedido": r["cantidad"], "tango": t["cantidad"]})
            if t.get("precio") is not None and abs(t["precio"] - r["precio"]) > EPS:
                dif.append({"codigo": r["codigo"], "que": "precio", "pedido": r["precio"], "tango": t["precio"]})
            if abs((t.get("bonificacion") or 0) - (r.get("bonificacion") or 0)) > EPS:
                dif.append({"codigo": r["codigo"], "que": "bonificacion", "pedido": r.get("bonificacion") or 0,
                            "tango": t.get("bonificacion") or 0})
        for cod in tango:
            if cod and cod not in pedidos:
                dif.append({"codigo": cod, "que": "sobra", "texto": f"{cod}: está en Tango y no en lo que pidió Fran"})
        if c.get("en_pesos"):
            dif.append({"codigo": "", "que": "moneda", "texto": "En Tango quedó en pesos (Fran la pidió en dólares)"})
        return dif

    @staticmethod
    def _coincidencia(s: dict, c: dict) -> float:
        """0 a 1: que parte de los articulos coincide (1 = los mismos articulos, sin sobrantes)."""
        pedidos = {r["codigo"] for r in s["renglones"]}
        tango = {r["codigo"] for r in c.get("renglones") or [] if r.get("codigo")}
        if not pedidos or not tango:
            return 0.0
        return len(pedidos & tango) / len(pedidos | tango)

    def _vincular(self, s: dict, c: dict, quien: str) -> None:
        dif = self.diferencias(s, c)
        s["estado"] = "cargada"
        s["tango"] = {"id": c["id"], "numero": c.get("numero") or "", "numero_corto": corto(c.get("numero") or ""),
                      "fecha": str(c.get("fecha") or "")[:10] or None, "estado": c.get("estado"),
                      "vinculada": _ahora(), "diferencias": dif}
        accion = f"Cargada en Tango: {s['tango']['numero_corto']}"
        s["historial"].append({"fecha": _ahora(), "quien": quien, "accion": accion,
                               **({"nota": f"{len(dif)} diferencia{'s' if len(dif) != 1 else ''} con lo pedido"} if dif else {})})
        log.info(f"Cotizar: la {s['id']} es la {s['tango']['numero_corto']} de Tango ({quien})")

    def buscar_en_tango(self, quien: str = "Automático") -> list[dict]:
        """Busca en Tango las pendientes y vincula las que encuentra. Devuelve las que vinculo."""
        with self._buscando:
            pend = [s for s in self.registro.todas() if s["estado"] in PENDIENTES]
            if not pend:
                self.revision.update(ultima=_ahora(), error=None)
                return []
            desde = min((s["desde_id"] for s in pend if s.get("desde_id") is not None), default=None)
            sin_id = any(s.get("desde_id") is None for s in pend)
            try:
                # sin el ID del momento del envio: las 60 mas nuevas (despues se filtran por fecha)
                cotizaciones = self._cotizaciones_tango(0 if desde is None or sin_id else desde)
            except (base_tango.BaseNoDisponible, ValueError) as e:
                self.revision.update(ultima=_ahora(), error=str(e))
                raise PedidoInvalido(f"No se pudo buscar en Tango: {e}") from None
            self.revision.update(ultima=_ahora(), error=None)
            usadas = {(s.get("tango") or {}).get("id") for s in self.registro.todas() if s["estado"] == "cargada"}
            hechas = []
            for s in sorted(pend, key=lambda x: x["id"]):        # la mas vieja primero
                candidatas = [c for c in cotizaciones if c["id"] not in usadas and self._candidata_valida(s, c)
                              and self._coincidencia(s, c) == 1.0]
                if not candidatas:
                    continue
                # entre varias con los mismos articulos: la que tiene menos diferencias, y la primera cargada
                c = min(candidatas, key=lambda c: (len(self.diferencias(s, c)), c["id"]))

                def vincular(x, c=c):
                    if x["estado"] in PENDIENTES:          # mientras se buscaba, pudieron devolverla
                        self._vincular(x, c, quien)
                try:
                    x = self.registro.cambiar(s["id"], vincular)
                except PedidoInvalido:                     # la borraron mientras se buscaba
                    continue
                if x["estado"] == "cargada":
                    usadas.add(c["id"])
                    hechas.append(x)
            return [self._para_ver(s) for s in hechas]

    def candidatas(self, id_solicitud: int) -> list[dict]:
        """Cotizaciones de Tango del mismo cliente, posteriores al envio, para elegir a mano."""
        s = self.registro.una(id_solicitud)
        desde = s.get("desde_id")
        try:
            cotizaciones = self._cotizaciones_tango(desde if desde is not None else 0)
        except (base_tango.BaseNoDisponible, ValueError) as e:
            raise PedidoInvalido(f"No se pudo leer Tango: {e}") from None
        usadas = {(x.get("tango") or {}).get("id") for x in self.registro.todas() if x["estado"] == "cargada"}
        salida = []
        for c in cotizaciones:
            if c["id"] in usadas or (c.get("codigo_cliente") or "").strip().upper() != s["cliente"]["codigo"].strip().upper():
                continue
            if desde is None and str(c.get("fecha") or "")[:10] < s["creada"][:10]:
                continue
            salida.append({"id": c["id"], "numero": c.get("numero"), "numero_corto": corto(c.get("numero") or ""),
                           "fecha": str(c.get("fecha") or "")[:10] or None, "coincidencia": round(self._coincidencia(s, c), 2),
                           "renglones": len(c.get("renglones") or []), "diferencias": self.diferencias(s, c)})
        salida.sort(key=lambda x: (-x["coincidencia"], -x["id"]))
        return salida[:10]

    def vincular(self, id_solicitud: int, id_tango: int, quien: str) -> dict:
        elegida = next((c for c in self.candidatas(id_solicitud) if c["id"] == id_tango), None)
        if elegida is None:
            raise PedidoInvalido("Esa cotización de Tango no es de este cliente o ya está vinculada con otra.")
        s = self.registro.una(id_solicitud)
        c = next(c for c in self._cotizaciones_tango((s.get("desde_id") or 0)) if c["id"] == id_tango)

        def cambio(x):
            if x["estado"] not in PENDIENTES:
                raise PedidoInvalido("Esa cotización ya no está para cargar.")
            self._vincular(x, c, quien)
        return self._para_ver(self.registro.cambiar(id_solicitud, cambio))

    def ya_cargada(self, id_solicitud: int, quien: str) -> dict:
        """Gus avisa que la grabo en Tango: se busca en el momento."""
        s = self.registro.una(id_solicitud)
        if s["estado"] == "enviada":
            self.tomar(id_solicitud, quien)
        if s["estado"] in PENDIENTES:
            self.buscar_en_tango(quien)
        s = self.registro.una(id_solicitud)
        res = {"solicitud": self._para_ver(s), "encontrada": s["estado"] == "cargada"}
        if not res["encontrada"]:
            res["candidatas"] = self.candidatas(id_solicitud)
        return res

    # ------------------------------------------------------------ ciclo (solo en el servidor)
    def iniciar(self) -> None:
        self.revision["activa"] = True

        def ciclo():
            self._parar.wait(60)                       # que primero conecte con Tango
            while not self._parar.is_set():
                try:
                    if any(s["estado"] in PENDIENTES for s in self.registro.todas()):
                        self.buscar_en_tango()
                except PedidoInvalido as e:
                    log.warning(f"Cotizar: {e}")
                except Exception as e:                # nunca tirar abajo el hilo
                    log.warning(f"Cotizar: no se pudo buscar en Tango ({e})")
                self._parar.wait(CADA_SEGUNDOS)
        threading.Thread(target=ciclo, name="cotizar", daemon=True).start()

    def detener(self) -> None:
        self._parar.set()


# ------------------------------------------------------------------ ayuda para poner el precio
def ayuda_articulo(servicio, codigo: str, codigo_cliente: str) -> dict:
    """Todo lo que sirve para cotizar un articulo a un cliente, en un solo pedido. Cada parte es
    opcional: si la base no esta (otra PC, demo), viene lo que se pudo."""
    from . import precio_sugerido as ps
    codigo = (codigo or "").strip()
    art = next((a for a in servicio.articulos()[0] if a.codigo.strip() == codigo), None)
    if art is None:
        raise PedidoInvalido("Ese artículo no está en Tango.")
    cliente = ps._cliente(servicio, codigo_cliente)
    res = {"codigo": codigo, "descripcion": art.descripcion, "unidad": art.unidad, "lista": None,
           "ultima_cotizacion": None, "ultima_venta": None, "ultima_compra": None, "en_camino": None, "stock": None}
    try:
        res["lista"] = ps.precio_en_lista(servicio.editor.precios_de_articulo(codigo), cliente)
    except (TangoError, PedidoInvalido) as e:
        res["lista_error"] = str(e)
    # ultima cotizacion de ese articulo a ese cliente (consulta de cotizaciones de Tango, con cache)
    if cliente:
        try:
            renglones, _ = servicio.renglones_cotizaciones()
            cotizaciones = {c.numero.strip(): c for c in servicio.cotizaciones()[0]
                            if c.codigo_cliente.strip().upper() == cliente.codigo.strip().upper()}
            hechas = [(cotizaciones[r.numero.strip()], r) for r in renglones
                      if r.codigo_articulo.strip() == codigo and r.numero.strip() in cotizaciones]
            if hechas:
                c, r = max(hechas, key=lambda x: (x[0].fecha or "", x[0].numero))
                res["ultima_cotizacion"] = {"id": c.id, "numero": c.numero_corto, "fecha": c.fecha, "moneda": c.moneda,
                                            "precio": r.precio, "cantidad": r.cantidad, "bonificacion": r.descuento}
        except TangoError:
            pass
    try:
        ventas = base_tango.ventas_articulo(codigo)["filas"]
        cod = cliente.codigo.strip().upper() if cliente else None
        res["ultima_venta"] = next((f for f in ventas if cod and f["codigo_cliente"].upper() == cod), None)
    except (base_tango.BaseNoDisponible, ValueError, KeyError):
        pass
    try:
        imp = ((base_tango.importaciones_datos(False).get("articulos") or {}).get(codigo) or {})
        u = imp.get("ultima_compra")
        if u and u.get("precio"):
            res["ultima_compra"] = {"precio": u["precio"], "moneda": u.get("moneda"), "fecha": u.get("fecha"),
                                    "carpeta": u.get("corto") or u.get("carpeta"), "proveedor": u.get("proveedor"),
                                    "facturada": u.get("facturada")}
        res["en_camino"] = imp.get("en_camino") or 0
    except (base_tango.BaseNoDisponible, ValueError):
        pass
    try:
        saldos = [x for x in servicio.saldos_por_articulo()[0] if x.codigo_articulo.strip() == codigo]
        res["stock"] = round(sum(x.saldo for x in saldos), 4)
        res["stock_por_deposito"] = [{"deposito": x.deposito, "saldo": x.saldo} for x in saldos if abs(x.saldo) > 1e-6]
    except TangoError:
        pass
    return res
