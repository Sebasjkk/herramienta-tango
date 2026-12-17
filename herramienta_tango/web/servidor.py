"""
Servidor web de la herramienta (red local).

API propia, de solo lectura sobre Tango, para que cualquier pagina o programa
de la empresa consulte Tango sin conocer su API:

    GET /api/estado                  version y estado de las actualizaciones
    GET /api/stock/partidas          saldos por partida
    GET /api/stock/articulos         saldos por articulo y deposito (tambien los que no llevan partidas)
    GET /api/recuentos               recuentos de stock guardados (y si ya esta la plantilla de Ajustes)
    GET /api/recuentos/<id>          un recuento con todos sus conteos
    GET /recuentos/<id>.xlsx         Excel del recuento (diferencias y todo lo contado)
    GET /recuentos/<id>/ajuste.xlsx  planilla de Ajustes de stock para importar en Tango (solo diferencias)
    POST /api/recuentos/{crear,contar,estado,borrar,plantilla,referencia}
    GET /api/ajustes                 ajustes de stock manuales (y si ya esta la plantilla de Ajustes)
    GET /ajustes/<id>.xlsx           planilla de Ajustes de stock de ese ajuste, para importar en Tango
    GET /api/categorias              grupo de cada articulo (Polvos, Alambres, Repuestos, Soldadura, Otros) y el Excel cargado
    POST /api/categorias/inventario  {"nombre", "archivo": base64 del Inventario Metco} -> grupos segun sus hojas
    GET /api/vinculos                lo vinculado a mano en remitos (factura, pedido, "no se factura")
    POST /api/vinculos/{factura,pedido,no-factura}  {"remito", "factura"|"pedido"|"motivo","nota"} (null/"" = quitar)
    GET /api/actividad?seccion=      historial: lo ultimo que se hizo en cada seccion (quien, cuando, que)
    POST /api/actividad/anotar       {"entrada"}: una linea del historial que manda otra PC
    POST /api/ajustes/inventario     {"nombre", "archivo": base64 del Inventario Metco} -> lo que difiere con Tango (Central)
    POST /api/ajustes/crear          {"nota", "renglones": [{codigo, partida, descripcion, unidad, tango, real, nueva}]}
    GET /api/faltantes               faltantes de repuestos, cruzados con stock, cotizaciones, pedidos (OC) y carpetas
    POST /api/faltantes/guardar      {"id"?, "codigo", "descripcion", "motivo": cliente|stock_minimo, "cliente", "cantidad",
                                      "unidad", "referencia" (cotizacion u OC), "po", "nota"}
    POST /api/faltantes/{cerrar,borrar}  {"id", "cerrado"?, "motivo"?}
    POST /api/faltantes/importar     {"nombre", "archivo": base64 del Inventario Metco} -> hoja "Faltantes Repuestos"
    GET /api/rotulos                 etiquetas para el cliente: {codigo: {nombre, peso, unidad, modificado, quien}}
    POST /api/rotulos/guardar        {"codigo", "nombre", "peso", "unidad": kg|g|l}
    POST /api/rotulos/borrar         {"codigo"}
    GET /api/costos                  costos de ingreso por carpeta (calculos y costo vigente de cada articulo)
    GET /api/costos/<id>             un calculo con el costo de cada producto
    GET /costos/<id>.xlsx            ese calculo en Excel
    GET /costos/vigentes.xlsx        costo de ingreso vigente de cada articulo (lo que usa la planilla de inventario)
    POST /api/costos/{vista-previa,guardar,borrar,importar}
    POST /api/costos/costo           {"codigo","costo","unidad": kg|lb|un,"fecha","carpeta","proveedor","nota","id"?} costo cargado a mano
    POST /api/costos/costo/borrar    {"id"}
    (recuentos, ajustes y costos se guardan en la Herramienta del servidor de Tango; las otras PCs le reenvian el pedido)
    GET /api/articulos
    GET /api/depositos
    GET /api/clientes
    GET /api/pedidos
    GET /api/pedidos/<id>            detalle completo (renglones con entregado y falta, notas, lista, cliente)
    GET /api/pedidos/avance          cuanto se entrego de cada pedido pendiente (sin entregar / parcial / entregado)
    GET /api/pedidos/<id>/remitos    remitos y devoluciones hechos contra el pedido (base, solo lectura)
    GET /api/pedidos/<id>/origen     cotizacion de donde salio el pedido y otros pedidos con la misma OC
    GET/POST /api/opciones           opciones para todos los equipos ({"clave", "valor"})
    GET  /api/duplicados             articulos que parecen el mismo (codigo sin ceros adelante o misma descripcion)
    POST /api/duplicados/deshabilitar {"id", "usar"}  inhabilita el duplicado y le pone "NO USAR" (ver duplicados.py)
    POST /api/duplicados/habilitar   {"id"}  lo deja como estaba
    POST /api/importaciones/invoice  {"carpeta", "nombre", "archivo": base64 del PDF del invoice} -> sus renglones (invoice_ocr.py,
                                     OCR de Windows); con carpeta queda guardado en el servidor
    POST /api/importaciones/invoice/borrar  {"carpeta", "id"?} olvida un invoice de la carpeta (sin id, todos)
    GET  /api/importaciones/invoices los invoices leidos de cada carpeta
    GET  /api/importaciones/invoice/pdf?id=  el PDF de un invoice cargado
    GET  /api/importaciones/tablero  las carpetas por etapa (pedida, en viaje, esperando despacho...) con lo
                                     que falta en cada una (tablero_importaciones.py)
    GET  /api/importaciones/para-costo?carpeta=ID  los renglones de cada invoice de la carpeta, listos para Costos
    POST /api/duplicados/excel       {"nombre", "archivo": base64 del Inventario Metco} -> codigos que se usan (columna SAP)
    POST /api/duplicados/excel/quitar  olvida el Excel cargado
    GET  /duplicados/ajuste.xlsx?quedan=a|b  los duplicados con stock en 0, para subir en Ajuste de stock
    POST /api/pedidos/cerrar         {"id": n}   pasa el pedido a Cerrado (si la licencia lo permite)
    POST /api/pedidos/crear          {"cotizacion": id, "renglones": [{"codigo", "cantidad"}], "orden_compra", "fecha_entrega"}
    POST /api/pedidos/eliminar       {"id": n, "confirmar": "31"}   copia en cambios_pedidos.jsonl
    GET /api/listas-precios
    GET /api/precios                 precios vigentes de todas las listas
    GET /api/ventas?desde=AAAA-MM-DD&hasta=AAAA-MM-DD

Listas de precios (leidas de las tablas de Tango, no de la consulta 12742):

    GET /api/listas                  listas con cantidad de articulos y clientes asignados
    GET /api/listas/<id>             articulos de una lista, con precios especiales por cliente
    GET /api/articulos/<codigo>/precios   en que listas esta un articulo
    GET /api/articulos/<codigo>/cotizaciones   cotizaciones donde aparece (con cantidad y precio)
    GET /api/valorizacion            stock de Central valorizado en USD, renglon por renglon (base, solo lectura)
    GET /api/valorizacion/aduana?carpeta=N  diagnostico: comprobantes de Aduana de una carpeta y sus cuentas
    GET /api/importaciones/radiografia?carpetas=N,M  diagnostico: todo lo que Tango tiene de esas carpetas
                                     (sin numeros: las ultimas cargadas), tabla por tabla
    GET /api/tango/radiografia?grupo=  diagnostico: configuracion de Tango y cuanto se usa cada cosa, por grupo
                                     (sin grupo: la lista de grupos)
    GET /api/precio-sugerido?art=&cliente=  ventas del articulo, precio en la lista del cliente (solo lectura)
    GET /api/precio-sugerido/costo?art=     costo unitario en USD (valorizacion o ultima importacion)
    GET /valorizacion.xlsx           lo mismo en Excel
    GET /api/importaciones/dhl       estado en DHL de las carpetas abiertas con guia anotada (dhl.py)
    GET /api/servidor-tango          version, actualizaciones y conexion de la Herramienta del servidor de
                                     Tango, vistas desde otra PC
    POST /api/servidor-tango/actualizar   la Herramienta del servidor busca e instala la version nueva
                                     (desde otra PC se le reenvia); lo unico que se le puede pedir
    GET /api/facturas/sin-remito     facturas de venta sin entregar y de compra sin recibir (sin_remito.py)
    GET /api/ventas/revisar          remitos ya facturados que siguen pendientes, remitos sin facturar y pedidos sin entregar (revisar_ventas.py)
    GET /api/cobranzas               deuda de cada cliente por factura, vencimientos, cheques en cartera y ultimo cobro (cobranzas.py)
    GET /api/tango/cambios-base      triggers, procedimientos y vistas de la base modificados hace poco (modo desarrollador)
    GET /api/costos/historial-compra cambios de costo de compra de cada articulo (costo_compras.py)
    GET /api/dhl                     si esta cargada la clave de DHL (desde otra PC se le pregunta al servidor)
    POST /api/dhl/guia               {"carpeta": id, "guias": "K675562 ..."}  guias de la carpeta (vacio: se borran); en el servidor
    POST /api/dhl/clave              {"clave": "...", "api": "unified"|"dgf"}  clave de la API de DHL (vacia: se borra); se guarda en el servidor
    GET /api/importaciones           carpetas de importacion y, por articulo, en camino y precio de compra (base, solo lectura)
    GET /api/articulos/<codigo>/movimientos    ultimos movimientos de stock (base, solo lectura)
    GET /api/articulos/traza?art=&desde=&hasta=  cuanto entro y salio, a que clientes y de que proveedores
    POST /api/inventario/comparar    {"nombre", "archivo": base64 del .xls/.xlsx de inventario} -> diferencias con Tango + Excel
    POST /api/exportar               {"nombre", "columnas": [{"titulo", "tipo"}], "filas": [[...]]} -> .xlsx
    GET /api/cotizaciones            todas las cotizaciones (consulta 17948)
    GET /api/cotizaciones/<numero>/renglones
    GET /api/cotizaciones/circuito   por cotizacion: pedidos, entregado/falta, remitos y facturas (pasos de la lista)
    GET /api/cotizaciones/<id>/pedidos  a que pedidos paso la cotizacion, por renglon (entregado / falta)
    GET /api/listas/<id>/comprobantes?anio=  comprobantes de venta de un año con esa lista (base, solo lectura)
    GET /api/base/{usos,comprobantes,renglones}  lo mismo, para la Herramienta de otra PC
    GET /api/comprobantes/renglones?t=&n=   renglones de un comprobante (base, solo lectura)
    GET /factura.pdf?t=FAC&n=A0000300013006   PDF de una factura (prueba procesos de GetPdf)
    GET /remito/<id>.pdf             PDF de un remito (Ficha Live de remitos, id = ID_STA14)
    GET /pedido/<id>.pdf             PDF de un pedido (prueba procesos de GetPdf)
    GET /cotizacion/<id>.pdf         el PDF del formulario 128, como lo imprime Tango
    GET /api/remitos                 remitos del ultimo año (consulta 17965), con la OC del pedido
    GET /api/remitos/vista           los mismos, con todos sus pedidos (relacion leida de la base)
    GET /api/remitos/<id>/renglones  articulos y partidas de un remito (base, solo lectura)
    GET /api/clientes/<id>/campos    datos de la ficha que se pueden modificar, con su valor
    POST /api/clientes/modificar     {"id": n, "cambios": {"DOMICILIO": "..."}}  copia en cambios_clientes.jsonl
    GET /api/clientes/nuevo          campos del alta de un cliente (vacios o con lo mas usado)
    POST /api/clientes/crear         {"datos": {"COD_GVA14": "...", "RAZON_SOCI": "...", ...}}  api/Create del 2117
    GET /api/articulos/<id>/campos   datos de la ficha del articulo que se pueden modificar
    POST /api/articulos/modificar    {"id": n, "cambios": {"COD_BARRA": "..."}}  copia en cambios_articulos.jsonl
    GET /api/articulos/nuevo?modelo=<id>  campos del alta (copia la configuracion del modelo)
    GET /api/articulos/sap?codigo=&descripcion=  ¿el SAP esta libre? si no, SAP + letra (saps.verificar)
    GET /api/articulos/sap?familia=&medida=  SAP propuesto para un producto propio (saps.py); sin familia, las familias
    POST /api/articulos/crear        {"datos": {"COD_STA11": "...", "MODELO": "codigo", "DESCRIPCIO": "...", ...}}
    GET /api/clientes/<id>/envio     direcciones de entrega y contacto, para las etiquetas
    GET /api/impresora               estado de la Zebra de etiquetas de esta PC (lista, pausa, sin etiquetas...)
    GET /api/clientes/cuenta?cod=    cuenta corriente (saldo, cheques, cupo, ventas, vencimientos) leida de la base
    GET /api/precios/cambios         registro de cambios hechos desde la herramienta
    GET /api/mezclas                 mezclas de polvos cargadas (historial)
    GET /mezclas/planilla.xlsx?ids=1,2   planilla de Egresos de Stock para importar en Tango
    GET /api/sesion                  si se pueden modificar precios y quien esta adentro
    POST /api/sql/consulta           {"sql": "SELECT ...", "max": n}  consola SQL de solo lectura (pagina Consola SQL);
                                     corre en el servidor de Tango (desde otra PC se le reenvia)

Modificar precios (cualquier equipo de la red; el encabezado X-Nombre, opcional,
dice quien hace el cambio y queda en el registro junto con la IP):

    POST /api/precios/cambiar        {"renglon": id, "precio": n, "cliente": id_cliente|null}
    POST /api/precios/agregar        {"lista": id, "articulo": "codigo", "precio": n, "cliente": id|null, "codigo_cliente": "..."}
    POST /api/precios/quitar         {"renglon": id}
    POST /api/listas/crear           {"nombre": "...", "moneda": "$"|"US$", "numero": n|null, "cliente": id|null}
    POST /api/listas/asignar         {"lista": id, "cliente": id}   cambia la lista en la ficha del cliente
    POST /api/listas/importar/analizar  {"archivo": base64 del .xlsx}   vista previa, no escribe
    POST /api/listas/importar/aplicar   {"plan": id, "actualizar_distintos": bool, "saltear_observaciones": bool}
    GET  /api/listas/importar/estado    avance de la importacion
    POST /api/mezclas/crear          {"referencia": "...", "renglones": [{"articulo", "partida", "cantidad"}]}
    POST /api/mezclas/subidas        {"ids": [..]}   ya se importaron en Tango
    POST /api/mezclas/borrar         {"id": n}       solo las que no se subieron
    GET  /api/cotizaciones/para-cargar   cotizaciones armadas en la Herramienta para cargar en Tango
    POST /api/cotizaciones/para-cargar/guardar  {"id": n|null, "datos": {cliente, moneda, vigencia, renglones, notas}}
    POST /api/cotizaciones/para-cargar/cargada  {"id": n, "numero": "BA...", "id_tango": n|null}
    POST /api/cotizaciones/para-cargar/reabrir  {"id": n}
    POST /api/cotizaciones/para-cargar/borrar   {"id": n}
    POST /api/cotizaciones/para-cargar/leer-pdf {"nombre", "archivo": base64 del PDF} -> la cotizacion hecha fuera de Tango,
                                     armada para el formulario (cotizacion_pdf.py, OCR de Windows); no guarda nada
    POST /api/robot/diagnostico      {} que ve Windows de la ventana de cotizaciones de Tango de ESTA PC (UI Automation y Win32),
                                     para saber si el robot puede escribir campo por campo; solo lee
    POST /api/robot/cotizacion       {"renglones": [{codigo, cantidad, precio, bonificacion}], "con_cliente", "cliente"} escribe el
                                     cliente (desde Talonario) y los renglones en la
                                     ventana de cotizaciones de Tango de ESTA PC (robot_tango.py); solo desde la misma PC
    POST /api/listas/eliminar        {"lista": id, "confirmar": "NOMBRE"}

Con ?refrescar=1 se saltea la cache. Las respuestas tienen la forma
{"ok": true, "actualizado": "...", "datos": [...]}, o {"ok": false, "error": "..."}.

Panel de la PC (solo desde la misma PC donde corre el programa):

    GET  /configuracion               configuracion (solo desde esta PC; /panel redirige aca)
    GET  /api/sistema                 estado completo
    POST /api/sistema/configurar      {"servidor": "...", "token": "..."}
    POST /api/sistema/probar          vuelve a probar la conexion con Tango
    POST /api/sistema/buscar-tango    busca el Tango de la oficina (esta PC y la red local, puerto 17000)
    POST /api/sistema/inicio-automatico   {"activo": true|false}
    POST /api/sistema/buscar-actualizacion
    POST /api/sistema/accesos-directos   crea los accesos directos de nuevo
    POST /api/sistema/modo-servidor   {"activo": true|false}
    POST /api/sistema/copia           copia de seguridad de los datos de la Herramienta, ahora
    POST /api/sistema/copias-carpeta  {"carpeta": "..."}  otra carpeta para las copias ("" = ninguna)

Para las otras PCs:
    GET /acceso-directo.url           acceso directo de Windows que abre el menu
    POST /api/sistema/cerrar

Los POST exigen el encabezado X-Herramienta-Tango, para que una pagina web
cualquiera abierta en la PC no pueda dispararlos.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import mimetypes
import os
import threading
import re
import urllib.parse
from dataclasses import asdict, is_dataclass
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

import time

from .. import VERSION, opciones, sistema
from ..precios import PedidoInvalido as DatoInvalido
from ..config import ruta_recurso
from ..tango import TangoError

log = logging.getLogger("herramienta_tango")

CARPETA_ESTATICA = ruta_recurso("herramienta_tango/web/estatico")
TIPOS = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
         ".png": "image/png", ".ico": "image/x-icon", ".svg": "image/svg+xml", ".woff2": "font/woff2"}
MAX_DIAS_VENTAS = 366
MAX_CUERPO = 10_000
MAX_CUERPO_ARCHIVO = 8_000_000      # Excel en base64 para importar listas, y datos para exportar
MAX_COLUMNAS_EXPORTAR = 30
MAX_CUERPO_INVENTARIO = 60_000_000   # el Excel de inventario pesa ~10 MB (tiene Ingresos y Egresos), en base64 ~14 MB
MAX_FILAS_SQL = 5000                 # filas que devuelve la consola SQL (se informa el total)
MAX_FILAS_RESPUESTA = 600            # renglones con diferencias que se mandan a la pantalla (el Excel lleva todos)
ENCABEZADO_PANEL = "X-Herramienta-Tango"
ENCABEZADO_NOMBRE = "X-Nombre"
DIRECCIONES_LOCALES = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}


class PedidoInvalido(Exception):
    pass


RUTAS_APP = {"/api/precios/cambiar", "/api/precios/agregar", "/api/precios/quitar",
             "/api/listas/crear", "/api/listas/eliminar", "/api/listas/asignar",
             "/api/mezclas/crear", "/api/mezclas/subidas", "/api/mezclas/borrar",
             "/api/cotizaciones/para-cargar/guardar", "/api/cotizaciones/para-cargar/cargada",
             "/api/cotizaciones/para-cargar/reabrir", "/api/cotizaciones/para-cargar/borrar",
             "/api/cotizaciones/para-cargar/leer-pdf", "/api/robot/cotizacion", "/api/robot/diagnostico",
             "/api/listas/importar/analizar", "/api/listas/importar/aplicar", "/api/listas/restaurar",
             "/api/pedidos/eliminar", "/api/pedidos/cerrar", "/api/pedidos/crear", "/api/clientes/modificar", "/api/clientes/crear",
             "/api/articulos/modificar", "/api/articulos/crear", "/api/opciones", "/api/dhl/clave", "/api/dhl/guia",
             "/api/precios/ajuste/vista-previa", "/api/precios/ajuste", "/api/precios/ajuste/revertir",
             "/api/recuentos/crear", "/api/recuentos/contar", "/api/recuentos/estado", "/api/recuentos/borrar",
             "/api/recuentos/plantilla", "/api/recuentos/referencia", "/api/ajustes/crear", "/api/ajustes/inventario",
             "/api/vinculos/factura", "/api/vinculos/pedido", "/api/vinculos/no-factura",
             "/api/categorias/inventario", "/api/actividad/anotar",
             "/api/costos/guardar", "/api/costos/vista-previa", "/api/costos/borrar", "/api/costos/importar",
             "/api/costos/inventario-fisico", "/api/costos/inventario-fisico/quitar",
             "/api/costos/costo", "/api/costos/costo/borrar",
             "/api/duplicados/deshabilitar", "/api/duplicados/habilitar", "/api/duplicados/excel", "/api/duplicados/excel/quitar",
             "/api/faltantes/guardar", "/api/faltantes/cerrar", "/api/faltantes/borrar", "/api/faltantes/importar",
             "/api/rotulos/guardar", "/api/rotulos/borrar",
             "/api/importaciones/invoice", "/api/importaciones/invoice/borrar"}
RUTAS_ARCHIVO = {"/api/listas/importar/analizar", "/api/cotizaciones/para-cargar/leer-pdf", "/api/recuentos/plantilla", "/api/recuentos/referencia",
                 "/api/costos/importar", "/api/costos/guardar", "/api/costos/vista-previa",
                 # listas largas: un ajuste de stock de cientos de renglones pesa decenas de KB (no entra en MAX_CUERPO)
                 "/api/ajustes/crear", "/api/precios/ajuste", "/api/precios/ajuste/vista-previa", "/api/mezclas/crear"}

_recuentos = None
_recuentos_lock = threading.Lock()


def partidas_de_despacho(contexto) -> frozenset:
    """Numeros de partida que vinieron por un despacho de importacion. Tango no deja sumarles
    mercaderia, asi que la planilla de ajuste manda esas entradas a la partida generica. Se leen de la
    base (STA08, todas) y de la consulta Live de saldos por partida (las que tienen saldo). Si las dos
    fallan, la planilla sale igual (y Tango avisa en esos renglones)."""
    partidas: set[str] = set()
    try:
        from .. import base_tango
        partidas |= base_tango.partidas_despacho()
    except Exception as e:                  # noqa: BLE001 - la planilla no depende de esto
        log.warning("No se pudieron leer de la base las partidas de despacho: %s", e)
    try:
        saldos, _ = contexto.servicio().saldos_por_partida()
        partidas |= {x.partida for x in saldos if x.partida and x.despacho}
    except Exception as e:                  # noqa: BLE001
        log.warning("No se pudieron leer de la API las partidas de despacho: %s", e)
    return frozenset(partidas)


def recuentos():
    global _recuentos
    with _recuentos_lock:
        if _recuentos is None:
            from ..recuentos import Recuentos
            _recuentos = Recuentos()
        return _recuentos


def es_ruta_recuento(ruta: str) -> bool:
    """Lo que se guarda en la Herramienta del servidor de Tango: recuentos, ajustes de stock y costos de ingreso."""
    return any(ruta == f"/api/{x}" or ruta.startswith(f"/api/{x}/") or ruta.startswith(f"/{x}/")
               for x in ("recuentos", "ajustes", "costos", "categorias", "vinculos", "actividad", "duplicados", "faltantes", "rotulos"))


def _recuentos_en_otra_pc() -> tuple[str, int] | None:
    """Los recuentos se guardan en la Herramienta del servidor de Tango, asi todos los equipos ven
    los mismos. Las otras PCs le reenvian el pedido. None = se atiende aca."""
    from .. import base_tango
    if base_tango.es_servidor():
        return None
    return base_tango._servidor_tango()


# Lo de DHL (la clave y su estado) vive en la Herramienta del servidor, que es la que consulta a DHL;
# desde cualquier otra PC se ve y se carga igual, reenviandole el pedido.
RUTAS_DHL = {"/api/dhl", "/api/dhl/clave", "/api/dhl/guia"}
# Los invoices de las carpetas se leen y se guardan en la PC del servidor (los ven todas)
RUTAS_INVOICE = {"/api/importaciones/invoice", "/api/importaciones/invoice/borrar", "/api/importaciones/invoices",
                 "/api/importaciones/invoice/pdf", "/api/importaciones/para-costo",
                 "/api/importaciones/tablero"}
# Las cotizaciones para cargar viven en la Herramienta del servidor: desde cualquier PC se ven las mismas
# (asi quien carga en Tango, en su PC, ve las que armo otro). El robot no: escribe en la PC donde se pide.
RUTAS_PARA_CARGAR = {"/api/cotizaciones/para-cargar", "/api/cotizaciones/para-cargar/guardar",
                     "/api/cotizaciones/para-cargar/cargada", "/api/cotizaciones/para-cargar/reabrir",
                     "/api/cotizaciones/para-cargar/borrar", "/api/cotizaciones/para-cargar/leer-pdf"}


def _a_json(valor) -> object:
    if is_dataclass(valor):
        return asdict(valor)
    if isinstance(valor, (list, tuple)):
        return [_a_json(v) for v in valor]
    return valor


def _fecha_param(qs: dict, nombre: str, defecto: date) -> date:
    valor = (qs.get(nombre) or [""])[0]
    if not valor:
        return defecto
    try:
        return date.fromisoformat(valor)
    except ValueError:
        raise PedidoInvalido(f"La fecha '{nombre}' tiene que tener el formato AAAA-MM-DD.") from None


def crear_rutas(contexto) -> dict[str, Callable[[dict, bool], tuple]]:
    s = contexto.servicio

    def ventas(qs: dict, forzar: bool):
        hasta = _fecha_param(qs, "hasta", date.today())
        desde = _fecha_param(qs, "desde", hasta - timedelta(days=30))
        if desde > hasta:
            raise PedidoInvalido("'desde' no puede ser posterior a 'hasta'.")
        if (hasta - desde).days > MAX_DIAS_VENTAS:
            raise PedidoInvalido(f"El rango de fechas no puede superar {MAX_DIAS_VENTAS} días.")
        return s().ventas(desde, hasta, forzar)

    def importaciones(qs: dict, forzar: bool):
        from .. import base_tango
        try:
            return base_tango.importaciones_datos(forzar), time.time()
        except base_tango.BaseNoDisponible as e:
            raise PedidoInvalido(str(e)) from None

    def importaciones_dhl(qs: dict, forzar: bool):
        from .. import base_tango
        try:
            return base_tango.dhl_seguimiento(forzar), time.time()
        except base_tango.BaseNoDisponible as e:
            raise PedidoInvalido(str(e)) from None

    def invoices_guardados(qs: dict, forzar: bool):
        from .. import invoice_ocr
        return invoice_ocr.guardados(), time.time()

    def unidades_stock() -> dict:
        """codigo -> unidad de stock, para saber en que unidad compra Tango (si Tango no contesta, sin unidades)."""
        try:
            return {a.codigo: a.unidad for a in s().articulos()[0]}
        except Exception as e:                      # el control anda igual, sin convertir unidades
            log.warning("Importaciones: sin unidades de los artículos (%s)", e)
            return {}

    def _control(forzar: bool):
        """Las carpetas con el control del invoice y lo cargado en Costos, y lo guardado de DHL."""
        from .. import base_tango, control_importaciones, costos, dhl, invoice_ocr
        try:
            datos = base_tango.importaciones_datos(forzar)
        except base_tango.BaseNoDisponible as e:
            raise PedidoInvalido(str(e)) from None
        try:
            calculos, error = costos.registro().todos(), False
        except Exception as e:
            log.warning("Importaciones: no se pudo leer Costos (%s)", e)
            calculos, error = None, True
        try:
            seg = dhl.seguimiento(datos["carpetas"], solo_guardado=True)
        except Exception as e:
            log.warning("Importaciones: no se pudo leer lo guardado de DHL (%s)", e)
            seg = None
        control = control_importaciones.controlar(datos, invoice_ocr.guardados(), calculos, seg, unidades_stock(),
                                                  costos_error=error)
        control["errores"] = datos.get("errores") or {}
        return control, seg

    def importaciones_tablero(qs: dict, forzar: bool):
        from .. import tablero_importaciones
        control, seg = _control(forzar)
        return tablero_importaciones.armar(control, seg), time.time()

    def importaciones_para_costo(qs: dict, forzar: bool):
        from .. import base_tango, control_importaciones, costos, invoice_ocr
        carpeta = (qs.get("carpeta") or [""])[0].strip()
        if not carpeta:
            raise PedidoInvalido("Falta la carpeta.")
        try:
            datos = base_tango.importaciones_datos(forzar)
            return control_importaciones.para_costo(datos, invoice_ocr.guardados(), carpeta, unidades_stock(),
                                                    costos.registro().derechos_por_posicion()), time.time()
        except (ValueError, base_tango.BaseNoDisponible) as e:
            raise PedidoInvalido(str(e)) from None

    def servidor_tango(qs: dict, forzar: bool):
        """Lo que dice /api/estado la Herramienta del servidor de Tango, para verlo en Configuracion de otra PC."""
        import urllib.error
        import urllib.request
        from .. import base_tango
        if base_tango.es_servidor():
            return {"es_servidor": True}, time.time()
        destino = base_tango._servidor_tango()
        if not destino:
            return {"es_servidor": False, "equipo": "", "error": "No está configurado cuál es el servidor de Tango."}, time.time()
        res = {"es_servidor": False, "equipo": destino[0], "direccion": f"http://{destino[0]}:{destino[1]}"}
        try:
            with urllib.request.urlopen(res["direccion"] + "/api/estado", timeout=6) as r:
                e = json.loads(r.read().decode("utf-8"))
            res.update({"version": e.get("version"), "tango": e.get("tango"), "actualizacion": e.get("actualizacion")})
        except (urllib.error.URLError, OSError, ValueError) as e:
            res["error"] = f"La Herramienta del servidor no contestó. ¿Está prendida? ({e})"
        return res, time.time()

    def estado_dhl(qs: dict, forzar: bool):
        from .. import base_tango, dhl
        servidor = base_tango.es_servidor()
        return {"servidor": servidor, "configurado": dhl.configurado() if servidor else None,
                "api": dhl.api_actual() if servidor else None, "apis": dhl.APIS}, time.time()

    def valorizacion(qs: dict, forzar: bool):
        from .. import base_tango
        try:
            return base_tango.valorizacion_datos(forzar), time.time()
        except base_tango.BaseNoDisponible as e:
            raise PedidoInvalido(str(e)) from None

    def radiografia(qs: dict, forzar: bool):
        from .. import base_tango
        texto = (qs.get("carpetas") or qs.get("carpeta") or [""])[0]
        partes = [x.strip() for x in re.split(r"[,; ]+", texto) if x.strip()]
        if any(not x.isdigit() for x in partes):
            raise PedidoInvalido("Poné los números de carpeta separados por coma, por ejemplo 979,980.")
        try:
            return base_tango.radiografia_carpetas([int(x) for x in partes]), time.time()
        except ValueError as e:
            raise PedidoInvalido(str(e)) from None
        except base_tango.BaseNoDisponible as e:
            raise PedidoInvalido(str(e)) from None

    def radiografia_tango(qs: dict, forzar: bool):
        from .. import base_tango
        grupo = (qs.get("grupo") or [""])[0].strip().lower()
        if not grupo:
            return {"grupos": base_tango.GRUPOS_RADIOGRAFIA_TANGO}, time.time()
        try:
            return base_tango.radiografia_tango(grupo), time.time()
        except ValueError as e:
            raise PedidoInvalido(str(e)) from None
        except base_tango.BaseNoDisponible as e:
            raise PedidoInvalido(str(e)) from None

    def aduana(qs: dict, forzar: bool):
        from .. import base_tango
        carpeta = (qs.get("carpeta") or [""])[0].strip()
        if not carpeta.isdigit():
            raise PedidoInvalido("Falta el número de carpeta.")
        try:
            return base_tango.aduana_carpeta(int(carpeta)), time.time()
        except ValueError as e:
            raise PedidoInvalido(str(e)) from None
        except base_tango.BaseNoDisponible as e:
            raise PedidoInvalido(str(e)) from None

    def precio_sugerido(qs: dict, forzar: bool):
        from .. import base_tango, precio_sugerido as ps
        art = (qs.get("art") or [""])[0].strip()
        if not art:
            raise PedidoInvalido("Falta el artículo.")
        try:
            return ps.armar(s(), art, (qs.get("cliente") or [""])[0]), time.time()
        except ValueError as e:
            raise PedidoInvalido(str(e)) from None

    def cuenta_cliente(qs: dict, forzar: bool):
        from .. import base_tango
        cod = (qs.get("cod") or [""])[0].strip()
        if not cod:
            raise PedidoInvalido("Falta el cliente.")
        try:
            if forzar:
                base_tango._cache.pop(("cuenta", cod), None)
            return base_tango.cuenta_cliente(cod), time.time()
        except ValueError as e:
            raise PedidoInvalido(str(e)) from None
        except base_tango.BaseNoDisponible as e:
            raise PedidoInvalido(str(e)) from None

    def precio_sugerido_costo(qs: dict, forzar: bool):
        from .. import precio_sugerido as ps
        art = (qs.get("art") or [""])[0].strip()
        if not art:
            raise PedidoInvalido("Falta el artículo.")
        return ps.costo(s(), art), time.time()

    def _precios_auto():
        pa = getattr(contexto, "precios_auto", None)
        if pa is None:
            return {"activo": False}
        e = pa.leer()
        return {"activo": True, "desde_id": e.get("desde_id"), "ultima_revision": e.get("ultima_revision"),
                "historial": list(reversed(e.get("historial", [])))[:20]}

    def _remitos_diag():
        from .. import base_tango, remitos as rem
        try:
            return rem.diagnostico(s()), time.time()
        except base_tango.BaseNoDisponible as e:
            raise PedidoInvalido(str(e)) from None

    def _base(funcion, *args):
        from .. import base_tango
        try:
            return funcion(*args), time.time()
        except (ValueError, base_tango.BaseNoDisponible) as e:
            raise PedidoInvalido(str(e)) from None

    def traza_partida(qs: dict, forzar: bool):
        from .. import base_tango
        q = (qs.get("q") or [""])[0].strip()
        if not q:
            raise PedidoInvalido("Escribí el número de partida o de despacho.")
        if forzar:
            base_tango._cache.pop(("traza", q.upper()), None)
        return _base(base_tango.traza_partida, q)

    def traza_articulo(qs: dict, forzar: bool):
        from .. import base_tango
        p = lambda k: (qs.get(k) or [""])[0].strip()
        codigo = p("art")
        if not codigo:
            raise PedidoInvalido("Elegí un artículo.")
        if forzar:
            for k in [k for k in base_tango._cache if k[:2] == ("traza_art", codigo)]:
                base_tango._cache.pop(k, None)
        r, momento = _base(base_tango.traza_articulo, codigo, p("desde"), p("hasta"))
        # stock de hoy por deposito (API de Tango), para ver contra lo que entro y salio
        try:
            depositos: dict[str, float] = {}
            for x in s().saldos_por_articulo(forzar)[0]:
                if x.codigo_articulo == codigo:
                    d = (x.deposito or "").strip() or "?"
                    depositos[d] = round(depositos.get(d, 0.0) + x.saldo, 4)
            r = {**r, "stock": {"total": round(sum(depositos.values()), 4), "depositos": depositos}}
        except Exception:                   # noqa: BLE001 - sin stock igual se ve la trazabilidad
            r = {**r, "stock": None}
        return r, momento

    def historial_costos_compra(qs: dict, forzar: bool):
        from .. import base_tango
        return _base(base_tango.historial_costos_compra, forzar)

    def sin_remito(qs: dict, forzar: bool):
        from .. import base_tango
        return _base(base_tango.facturas_sin_remito, forzar)

    def revisar_ventas(qs: dict, forzar: bool):
        from .. import base_tango
        return _base(base_tango.revisar_ventas, forzar)

    def cambios_base(qs: dict, forzar: bool):
        from .. import base_tango
        return _base(base_tango.cambios_base)

    def cobranzas(qs: dict, forzar: bool):
        from .. import base_tango
        return _base(base_tango.cobranzas, forzar)

    def ordenes_compra(qs: dict, forzar: bool):
        from .. import base_tango
        return _base(base_tango.ordenes_compra, forzar)

    def descuentos(qs: dict, forzar: bool):
        from .. import base_tango
        return _base(base_tango.descuentos_facturas, (qs.get("dias") or ["90"])[0], (qs.get("umbral") or ["10"])[0])

    def precios_fuera(qs: dict, forzar: bool):
        from .. import fuera_app
        if forzar:
            s().editor._invalidar()
        try:
            return fuera_app.precios_fuera(s(), int((qs.get("dias") or ["30"])[0] or 30)), time.time()
        except ValueError as e:
            raise PedidoInvalido(str(e)) from None

    def _circuito_cot(serv, forzar: bool):
        from .. import origen_pedidos
        return origen_pedidos.circuito(serv, forzar)

    def _remitos_vista(forzar: bool):
        from .. import remitos as rem
        return rem.vista(s(), forzar)

    return {
        "/api/stock/partidas": lambda qs, f: s().saldos_por_partida(f),
        "/api/duplicados": lambda qs, f: _duplicados(s(), f),
        "/api/faltantes": lambda qs, f: _faltantes(s(), f),
        "/api/rotulos": lambda qs, f: (_rotulos().todos(), time.time()),
        "/api/stock/articulos": lambda qs, f: s().saldos_por_articulo(f),
        "/api/articulos": lambda qs, f: s().articulos(f),
        "/api/depositos": lambda qs, f: s().depositos(f),
        "/api/clientes": lambda qs, f: s().clientes(f),
        "/api/pedidos": lambda qs, f: _pedidos_con_vinculos(s().pedidos(f)),
        "/api/pedidos/avance": lambda qs, f: s().avance_pedidos(f),
        "/api/listas-precios": lambda qs, f: s().listas_precios(f),
        "/api/precios": lambda qs, f: s().precios(f),
        "/api/ventas": ventas,
        "/api/listas": lambda qs, f: (s().editor.listas(f), time.time()),
        "/api/cotizaciones": lambda qs, f: s().cotizaciones(f),
        "/api/cotizaciones/circuito": lambda qs, f: _circuito_cot(s(), f),
        "/api/remitos": lambda qs, f: s().remitos(f),
        "/api/remitos/vista": lambda qs, f: _remitos_vista(f),
        "/api/remitos/diagnostico": lambda qs, f: _remitos_diag(),
        "/api/precios/cambios": lambda qs, f: (s().editor.registro.ultimos(300), time.time()),
        "/api/mezclas": lambda qs, f: (s().mezclas.registro.todas(), time.time()),
        "/api/cotizaciones/para-cargar": lambda qs, f: (s().para_cargar.todas(), time.time()),
        "/api/recuentos": lambda qs, f: (_lista_recuentos(), time.time()),
        "/api/ajustes": lambda qs, f: (_lista_ajustes(), time.time()),
        "/api/actividad": lambda qs, f: (_actividad(qs), time.time()),
        "/api/vinculos": lambda qs, f: (_vinculos().todos(), time.time()),
        "/api/categorias": lambda qs, f: _categorias(s, f),
        "/api/costos": lambda qs, f: (_lista_costos(), time.time()),
        "/api/listas/importar/estado": lambda qs, f: (s().importador.estado(), time.time()),
        "/api/listas/restaurar/estado": lambda qs, f: (s().editor.estado_restauracion(), time.time()),
        "/api/precios/ajuste/estado": lambda qs, f: (s().editor.estado_ajuste(), time.time()),
        "/api/precios/automaticos": lambda qs, f: (_precios_auto(), time.time()),
        "/api/opciones": lambda qs, f: (opciones.leer(), time.time()),
        "/api/impresora": lambda qs, f: (_estado_impresora(), time.time()),
        "/api/importaciones": importaciones,
        "/api/importaciones/dhl": importaciones_dhl,
        "/api/importaciones/invoices": invoices_guardados,
        "/api/importaciones/tablero": importaciones_tablero,
        "/api/importaciones/para-costo": importaciones_para_costo,
        "/api/dhl": estado_dhl,
        "/api/servidor-tango": servidor_tango,
        "/api/valorizacion": valorizacion,
        "/api/valorizacion/aduana": aduana,
        "/api/importaciones/radiografia": radiografia,
        "/api/tango/radiografia": radiografia_tango,
        "/api/precio-sugerido": precio_sugerido,
        "/api/precio-sugerido/costo": precio_sugerido_costo,
        "/api/clientes/cuenta": cuenta_cliente,
        "/api/partidas/traza": traza_partida,
        "/api/articulos/traza": traza_articulo,
        "/api/compras/ordenes": ordenes_compra,
        "/api/facturas/sin-remito": sin_remito,
        "/api/ventas/revisar": revisar_ventas,
        "/api/tango/cambios-base": cambios_base,
        "/api/cobranzas": cobranzas,
        "/api/costos/historial-compra": historial_costos_compra,
        "/api/tango/descuentos": descuentos,
        "/api/tango/precios-fuera": precios_fuera,
    }


def _info_plantilla() -> dict | None:
    """La plantilla de Ajustes de stock de Tango (la usan los recuentos y los ajustes manuales)."""
    from ..recuentos import describir_plantilla, ruta_plantilla
    if not ruta_plantilla().exists():
        return None
    try:
        info = describir_plantilla(ruta_plantilla().read_bytes())
    except DatoInvalido:
        return None
    return {"hoja": info["hoja"], "cargada": datetime.fromtimestamp(ruta_plantilla().stat().st_mtime).isoformat(timespec="seconds")}


def _estado_impresora() -> dict:
    """La Zebra de etiquetas de esta PC (cola de Windows + ~HS por USB; no imprime nada)."""
    from .. import impresora_zebra
    return impresora_zebra.estado()


def _lista_recuentos() -> dict:
    return {"recuentos": recuentos().todos(), "plantilla": _info_plantilla()}


def _categorias(s, forzar: bool) -> tuple[dict, float]:
    from .. import categorias
    articulos, momento = s().articulos(forzar)
    reg = categorias.registro()
    return {"excel": reg.info(), **reg.grupos(articulos)}, momento


def _actividad(qs: dict) -> dict:
    from .. import actividad
    seccion = (qs.get("seccion") or [""])[0]
    return {"entradas": actividad.registro().ultimas(seccion if seccion in actividad.SECCIONES else ""),
            "secciones": actividad.SECCIONES}


def describir_accion(ruta: str, datos: dict, r) -> tuple[str, str, str, str] | None:
    """(seccion, accion, detalle, enlace) de lo que se acaba de hacer, para el historial. None = no se anota
    (consultas, vistas previas, cada conteo de un recuento, o lo que ya anota su propio registro: precios y pedidos)."""
    from ..remitos import _corto
    r = r if isinstance(r, dict) else {}
    texto = lambda k: str(datos.get(k) or "").strip()
    if ruta == "/api/mezclas/crear":
        n = len(datos.get("renglones") or [])
        return "stock", "Mezcla creada", f"{texto('referencia')} · {n} {'artículo' if n == 1 else 'artículos'}", "/mezclas"
    if ruta == "/api/mezclas/subidas":
        n = len(datos.get("ids") or [])
        return "stock", "Mezclas marcadas como subidas a Tango", f"{n} {'mezcla' if n == 1 else 'mezclas'}", "/mezclas"
    if ruta == "/api/mezclas/borrar":
        return "stock", "Mezcla borrada", f"Mezcla {texto('id')}", "/mezclas"
    if ruta in ("/api/cotizaciones/para-cargar/leer-pdf", "/api/robot/cotizacion", "/api/robot/diagnostico"):
        return None
    if ruta.startswith("/api/cotizaciones/para-cargar/"):
        cli = (r.get("cliente") or {}).get("nombre", "")
        enlace = f"/cotizaciones?cargar={r.get('id', '')}"
        if ruta.endswith("/guardar"):
            return "ventas", "Cotización para cargar " + ("modificada" if datos.get("id") else "armada"), cli, enlace
        if ruta.endswith("/cargada"):
            return "ventas", "Cotización cargada en Tango", f"{cli} · {r.get('numero_tango') or 'sin número'}", enlace
        if ruta.endswith("/reabrir"):
            return "ventas", "Cotización vuelta a «para cargar»", cli, enlace
        return "ventas", "Cotización para cargar borrada", cli, "/cotizaciones"
    if ruta == "/api/categorias/inventario":
        return "stock", "Grupos de artículos actualizados", f"Desde «{texto('nombre')}» · {r.get('articulos', 0)} artículos", "/buscar"
    if ruta == "/api/recuentos/crear":
        return "inventario", "Recuento creado", r.get("nombre", ""), f"/recuento?id={r.get('id', '')}"
    if ruta == "/api/recuentos/estado":
        cerrado = r.get("estado") == "cerrado"
        return "inventario", "Recuento cerrado" if cerrado else "Recuento reabierto", r.get("nombre", ""), f"/recuento?id={r.get('id', '')}"
    if ruta == "/api/recuentos/borrar":
        return "inventario", "Recuento borrado", r.get("borrado", ""), "/recuento"
    if ruta == "/api/recuentos/plantilla":
        return "inventario", "Plantilla de Ajustes de stock cargada", f"Hoja «{r.get('hoja', '')}»", "/ajuste-stock"
    if ruta == "/api/recuentos/referencia":
        return "inventario", "Inventario Excel cargado en un recuento", f"{r.get('articulos', 0)} artículos", f"/recuento?id={texto('id')}"
    if ruta == "/api/ajustes/crear":
        n = len(r.get("renglones") or [])
        nota = f" · {r['nota']}" if r.get("nota") else ""
        return "inventario", "Ajuste de stock armado", f"Ajuste {r.get('id', '')} · {n} {'renglón' if n == 1 else 'renglones'}{nota}", "/ajuste-stock#historial"
    if ruta.startswith("/api/vinculos/"):
        rem = f"Remito {_corto(texto('remito'))}"
        enlace = "/remitos?q=" + urllib.parse.quote(texto("remito"))
        if ruta == "/api/vinculos/factura":
            f = datos.get("factura")
            return ("ventas", "Factura vinculada a un remito", f"{rem} · factura {f.get('numero', '')}", enlace) if f                 else ("ventas", "Se quitó la factura vinculada", rem, enlace)
        if ruta == "/api/vinculos/pedido":
            p = datos.get("pedido")
            return ("ventas", "Remito vinculado a un pedido", f"{rem} · pedido {str(p.get('numero', '')).lstrip('0')}", enlace) if p                 else ("ventas", "Se quitó el pedido vinculado", rem, enlace)
        return ("ventas", "Remito marcado: no se factura", f"{rem} · {texto('motivo')}" + (f" · {texto('nota')}" if texto("nota") else ""), enlace)             if texto("motivo") else ("ventas", "Remito vuelve a «sin facturar»", rem, enlace)
    if ruta == "/api/costos/guardar":
        nombre = r.get("carpeta_corto") or r.get("referencia") or r.get("id", "")
        return "importaciones", "Costo de carpeta guardado", f"Carpeta {nombre}" + (" · completo" if r.get("completo") else " · faltan gastos"), "/costos"
    if ruta == "/api/costos/borrar":
        return "importaciones", "Cálculo de costo borrado", str(r.get("borrado", "")), "/costos"
    if ruta == "/api/costos/importar":
        return "importaciones", "Costos importados de la planilla", f"{r.get('importados', 0)} cálculos nuevos", "/costos"
    if ruta == "/api/costos/inventario-fisico":
        return "stock", "Inventario físico cargado en la valorización", f"{r.get('nombre', '')} · {r.get('articulos', 0)} artículos", "/valorizacion"
    if ruta == "/api/costos/costo":
        antes = r.get("antes")
        cambio = (f"{antes:.4f}".rstrip("0").rstrip(".") + " → " if antes is not None else "") + f"{r.get('costo_stock', 0):.4f}".rstrip("0").rstrip(".")
        return ("importaciones", "Costo cambiado" if antes is not None else "Costo cargado",
                f"{r.get('codigo', '')} {r.get('descripcion', '')} · USD {cambio} / {r.get('unidad_stock', '')}", "/costos")
    if ruta == "/api/costos/costo/borrar":
        return "importaciones", "Costo cargado a mano borrado", f"{r.get('codigo', '')} {r.get('descripcion', '')}", "/costos"
    if ruta == "/api/costos/inventario-fisico/quitar":
        return "stock", "La valorización deja de usar el inventario físico", "", "/valorizacion"
    if ruta == "/api/duplicados/deshabilitar":
        return "inventario", "Artículo duplicado deshabilitado", f"{r.get('codigo', '')} {r.get('descripcion_original', '')} · usar {r.get('usar', '')}", "/duplicados"
    if ruta == "/api/duplicados/excel":
        return "inventario", "Excel cargado en Duplicados", f"«{texto('nombre')}» · {r.get('codigos', 0)} códigos", "/duplicados"
    if ruta == "/api/duplicados/excel/quitar":
        return "inventario", "Excel quitado de Duplicados", "", "/duplicados"
    if ruta == "/api/duplicados/habilitar":
        return "inventario", "Artículo vuelto a habilitar", f"{r.get('codigo', '')} {r.get('descripcion', '')}", "/duplicados"
    if ruta == "/api/rotulos/guardar":
        return ("stock", "Etiqueta para el cliente " + ("cambiada" if r.get("antes") else "guardada"),
                f"{r.get('codigo', '')} · {r.get('nombre', '')}", "/buscar?art=" + urllib.parse.quote(r.get("codigo", "")))
    if ruta == "/api/rotulos/borrar":
        return "stock", "Etiqueta para el cliente borrada", f"{r.get('codigo', '')} · {r.get('nombre', '')}", ""
    if ruta == "/api/faltantes/guardar":
        que = f"{r.get('codigo', '')} {r.get('descripcion', '')}".strip()
        para = r.get("cliente") or ("stock mínimo" if r.get("motivo") == "stock_minimo" else "")
        ref = f" · {r['referencia']}" if r.get("referencia") else ""
        return "stock", "Faltante cambiado" if "antes" in r else "Faltante agregado", f"{que} · {para}{ref}".strip(" ·"), "/faltantes"
    if ruta == "/api/faltantes/cerrar":
        return "stock", "Faltante cerrado" if r.get("cerrado") else "Faltante reabierto", f"{r.get('codigo', '')} {r.get('descripcion', '')}", "/faltantes"
    if ruta == "/api/faltantes/borrar":
        return "stock", "Faltante borrado", f"{r.get('codigo', '')} {r.get('descripcion', '')}", "/faltantes"
    if ruta == "/api/faltantes/importar":
        return "stock", "Faltantes importados del Excel", f"«{texto('nombre')}» · {r.get('nuevos', 0)} nuevos", "/faltantes"
    if ruta == "/api/dhl/guia":
        return "importaciones", "Guía de DHL " + ("cargada" if r.get("guias") else "borrada"), \
            f"Carpeta {texto('carpeta')}" + (f" · {' '.join(r['guias'])}" if r.get("guias") else ""), "/importaciones?ver=" + texto("carpeta")
    if ruta == "/api/importaciones/invoice" and texto("carpeta") and r.get("items"):
        return "importaciones", "Invoice cargado", f"Carpeta {texto('carpeta')} · invoice {r.get('numero') or ''} · {len(r['items'])} renglones", "/importaciones?ver=" + texto("carpeta")
    if ruta == "/api/importaciones/invoice/borrar" and r.get("borrado"):
        return "importaciones", "Invoice borrado", f"Carpeta {texto('carpeta')}", "/importaciones?ver=" + texto("carpeta")
    if ruta == "/api/dhl/clave":
        return "sistema", "Clave de DHL " + ("cargada" if r.get("configurado") else "borrada"), "", ""
    if ruta == "/api/opciones":
        return "sistema", "Opción cambiada", f"{texto('clave')} = {datos.get('valor')}", ""
    return None


def _duplicados(servicio, forzar: bool):
    from .. import duplicados
    return duplicados.buscar(servicio, forzar)


def _rotulos():
    from .. import rotulos
    return rotulos.registro()


def _faltantes(servicio, forzar: bool):
    from .. import faltantes
    if forzar:
        for k in ("pedidos", "avance_pedidos", "cotizaciones", "saldos_partida", "saldos_articulo"):
            try:
                servicio.olvidar(k)
            except Exception:                    # noqa: BLE001
                pass
    return faltantes.vista(servicio, faltantes.registro().todos()), time.time()


def _pedidos_con_vinculos(r):
    """Pedidos de Tango con los remitos vinculados a mano aplicados (cuentan como cumplidos)."""
    from .. import vinculos
    pedidos, momento = r
    return vinculos.con_remitos_vinculados(pedidos), momento


def _vinculos():
    from .. import vinculos
    return vinculos.registro()


def _lista_ajustes() -> dict:
    from .. import ajustes
    return {"ajustes": ajustes.registro().todos(), "plantilla": _info_plantilla()}


def _lista_costos() -> dict:
    from .. import costos
    reg = costos.registro()
    return {"calculos": reg.todos(), "vigentes": reg.vigentes(), "gastos_iniciales": costos.GASTOS_INICIALES,
            "tasa_estadistica": costos.TASA_ESTADISTICA}


def ruta_variable(contexto, ruta: str):
    """/api/listas/<id> y /api/articulos/<codigo>/precios"""
    partes = ruta.strip("/").split("/")
    if len(partes) == 3 and partes[:2] == ["api", "costos"] and partes[2].isdigit():
        from .. import costos
        id_calculo = int(partes[2])
        return lambda qs, f: (costos.registro().uno(id_calculo), time.time())
    if len(partes) == 3 and partes[:2] == ["api", "recuentos"] and partes[2].isdigit():
        id_recuento = int(partes[2])
        return lambda qs, f: (recuentos().uno(id_recuento), time.time())
    if len(partes) == 3 and partes[:2] == ["api", "listas"] and partes[2].isdigit():
        id_lista = int(partes[2])
        return lambda qs, f: (contexto.servicio().editor.lista(id_lista, f), time.time())
    if len(partes) == 4 and partes[:2] == ["api", "listas"] and partes[2].isdigit() and partes[3] == "usos":
        id_lista = int(partes[2])
        return lambda qs, f: (contexto.servicio().editor.usos(id_lista), time.time())
    if len(partes) == 4 and partes[:2] == ["api", "listas"] and partes[2].isdigit() and partes[3] == "comprobantes":
        id_lista = int(partes[2])
        def comprobantes(qs, f):
            anio = (qs.get("anio") or [""])[0]
            if not anio.isdigit():
                raise PedidoInvalido("Falta el año.")
            return contexto.servicio().editor.comprobantes(id_lista, int(anio)), time.time()
        return comprobantes
    if len(partes) == 3 and partes[:2] == ["api", "base"]:
        # Para las Herramientas de otras PCs: la base de Tango solo se lee aca (solo lectura)
        from .. import base_tango
        ruta = partes[2]
        def base(qs, f):
            try:
                return base_tango.responder_remoto(ruta, qs), time.time()
            except ValueError as e:
                raise PedidoInvalido(str(e)) from None
            except base_tango.BaseNoDisponible as e:
                raise PedidoInvalido(str(e)) from None
        return base
    if partes == ["api", "comprobantes", "renglones"]:
        return lambda qs, f: (contexto.servicio().editor.renglones_comprobante((qs.get("t") or [""])[0], (qs.get("n") or [""])[0]), time.time())
    if len(partes) == 4 and partes[:2] == ["api", "remitos"] and partes[2].isdigit() and partes[3] == "diagnostico-factura":
        id_remito = int(partes[2])
        def diag_factura(qs, f):
            from .. import base_tango
            try:
                return base_tango.diag_factura_remito(id_remito), time.time()
            except base_tango.BaseNoDisponible as e:
                raise PedidoInvalido(str(e)) from None
        return diag_factura
    if len(partes) == 4 and partes[:2] == ["api", "remitos"] and partes[2].isdigit() and partes[3] == "renglones":
        id_remito = int(partes[2])
        def renglones_remito(qs, f):
            from .. import base_tango, remitos as rem
            try:
                return rem.renglones(id_remito), time.time()
            except base_tango.BaseNoDisponible as e:
                raise PedidoInvalido(str(e)) from None
        return renglones_remito
    if len(partes) == 4 and partes[:2] == ["api", "pedidos"] and partes[2].isdigit() and partes[3] == "remitos":
        from .. import base_tango
        id_pedido = int(partes[2])
        def remitos(qs, f):
            try:
                r = base_tango.remitos_pedido(id_pedido)
            except base_tango.BaseNoDisponible as e:
                raise PedidoInvalido(str(e)) from None
            # La factura de cada remito (misma lectura que la pantalla de Remitos); si falla, sin facturas
            try:
                facturas = base_tango.remitos_con_pedido().get("facturas") or {}
            except base_tango.BaseNoDisponible:
                facturas = None
            for c in r.get("comprobantes") or []:
                c["facturas"] = None if facturas is None else facturas.get(str(c.get("n_comp") or "").strip(), [])
            return r, time.time()
        return remitos
    if len(partes) == 4 and partes[:2] == ["api", "pedidos"] and partes[2].isdigit() and partes[3] == "origen":
        id_pedido = int(partes[2])
        def origen(qs, f):
            from .. import origen_pedidos
            return origen_pedidos.de_pedido(contexto.servicio(), id_pedido, f)
        return origen
    if len(partes) == 4 and partes[:2] == ["api", "cotizaciones"] and partes[2].isdigit() and partes[3] == "pedidos":
        id_cot = int(partes[2])
        def pedidos_cot(qs, f):
            from .. import origen_pedidos
            return origen_pedidos.de_cotizacion(contexto.servicio(), id_cot, f)
        return pedidos_cot
    if len(partes) == 3 and partes[:2] == ["api", "pedidos"] and partes[2].isdigit():
        id_pedido = int(partes[2])
        return lambda qs, f: (contexto.servicio().gestion_pedidos.detalle(id_pedido), time.time())
    if len(partes) == 4 and partes[:2] == ["api", "cotizaciones"] and partes[3] == "renglones":
        numero = urllib.parse.unquote(partes[2]).strip()
        def renglones(qs, f):
            todos, momento = contexto.servicio().renglones_cotizaciones(f)
            return [r for r in todos if r.numero.strip() == numero], momento
        return renglones
    if partes == ["api", "articulos", "sap"]:
        def sap_propuesto(qs, f):
            from .. import saps
            fam = (qs.get("familia") or [""])[0]
            cod = (qs.get("codigo") or [""])[0]
            if cod:
                arts, momento = contexto.servicio().articulos()
                return saps.verificar(cod, [(a.codigo, a.descripcion) for a in arts],
                                      (qs.get("descripcion") or [""])[0]), momento
            if not fam:
                return {"familias": saps.familias()}, time.time()
            arts, momento = contexto.servicio().articulos()
            return saps.sugerir(fam, [(a.codigo, a.descripcion) for a in arts], (qs.get("medida") or [""])[0]), momento
        return sap_propuesto
    if partes == ["api", "articulos", "nuevo"]:
        def plantilla_articulo(qs, f):
            m = (qs.get("modelo") or [""])[0]
            return contexto.servicio().edicion_articulos.plantilla_alta(int(m) if m.isdigit() else None), time.time()
        return plantilla_articulo
    if len(partes) == 4 and partes[:2] == ["api", "articulos"] and partes[2].isdigit() and partes[3] == "campos":
        id_articulo = int(partes[2])
        return lambda qs, f: (contexto.servicio().edicion_articulos.campos(id_articulo), time.time())
    if partes == ["api", "clientes", "nuevo"]:
        return lambda qs, f: (contexto.servicio().edicion_clientes.plantilla_alta(), time.time())
    if len(partes) == 4 and partes[:2] == ["api", "clientes"] and partes[2].isdigit() and partes[3] == "campos":
        id_cliente = int(partes[2])
        return lambda qs, f: (contexto.servicio().edicion_clientes.campos(id_cliente), time.time())
    if len(partes) == 4 and partes[:2] == ["api", "clientes"] and partes[2].isdigit() and partes[3] == "envio":
        id_cliente = int(partes[2])
        return lambda qs, f: (contexto.servicio().datos_envio(id_cliente), time.time())
    if len(partes) == 4 and partes[:2] == ["api", "articulos"] and partes[3] == "movimientos":
        from .. import base_tango
        codigo = urllib.parse.unquote(partes[2]).strip()
        def movimientos(qs, f):
            try:
                return base_tango.movimientos_articulo(codigo), time.time()
            except (ValueError, base_tango.BaseNoDisponible) as e:
                raise PedidoInvalido(str(e)) from None
        return movimientos
    if len(partes) == 4 and partes[:2] == ["api", "articulos"] and partes[3] == "cotizaciones":
        codigo = urllib.parse.unquote(partes[2]).strip()
        return lambda qs, f: cotizaciones_de_articulo(contexto.servicio(), codigo, f)
    if len(partes) == 4 and partes[:2] == ["api", "articulos"] and partes[3] == "precios":
        codigo = urllib.parse.unquote(partes[2])
        return lambda qs, f: (contexto.servicio().editor.precios_de_articulo(codigo), time.time())
    return None


def cotizaciones_de_articulo(servicio, codigo: str, forzar: bool = False):
    """Cotizaciones en las que aparece un articulo, de la mas nueva a la mas vieja.
    Usa las mismas consultas (y la misma cache) que la pantalla de Cotizaciones."""
    renglones, momento = servicio.renglones_cotizaciones(forzar)
    cotizaciones, _ = servicio.cotizaciones(forzar)
    por_numero = {c.numero.strip(): c for c in cotizaciones}
    salida = []
    for r in renglones:
        if r.codigo_articulo.strip() != codigo:
            continue
        c = por_numero.get(r.numero.strip())
        if c is None:
            continue
        salida.append({**asdict(c), "cantidad": r.cantidad, "precio": r.precio, "descuento": r.descuento})
    salida.sort(key=lambda x: (x["fecha"] or "", x["numero"]), reverse=True)
    return salida, momento


def crear_manejador(contexto):
    from ..contexto import NoConfigurado

    rutas = crear_rutas(contexto)
    raiz_estatica = CARPETA_ESTATICA.resolve()

    def accion_configurar(datos: dict) -> tuple[int, dict]:
        ok, mensaje = contexto.configurar(str(datos.get("servidor", "")), str(datos.get("token", "")))
        return (200 if ok else 400), {"ok": ok, "mensaje": mensaje, "sistema": contexto.info()}

    def accion_buscar_tango(datos: dict) -> tuple[int, dict]:
        from .. import descubrir
        if contexto.modo_demo:
            return 200, {"ok": True, "encontrados": [{"servidor": "http://demo:17000", "ip": "127.0.0.1", "esta_pc": True}]}
        return 200, {"ok": True, "encontrados": descubrir.buscar(sistema.direcciones_locales())}

    def accion_probar(datos: dict) -> tuple[int, dict]:
        contexto.probar_conexion()
        return 200, {"ok": True, "sistema": contexto.info()}

    def accion_inicio(datos: dict) -> tuple[int, dict]:
        try:
            sistema.activar_inicio_automatico(bool(datos.get("activo")))
        except OSError as e:
            return 400, {"ok": False, "mensaje": f"No se pudo cambiar: {e}"}
        return 200, {"ok": True, "sistema": contexto.info()}

    def accion_actualizacion(datos: dict) -> tuple[int, dict]:
        if not contexto.actualizador:
            return 400, {"ok": False, "mensaje": "Las actualizaciones están desactivadas."}
        # Pedido a mano desde el panel: si hay version nueva se instala aunque la automatica este apagada
        threading.Thread(target=contexto.actualizador.revisar, kwargs={"instalar": True}, daemon=True).start()
        return 200, {"ok": True, "mensaje": "Buscando actualizaciones..."}

    def accion_accesos(datos: dict) -> tuple[int, dict]:
        try:
            lugares = sistema.crear_accesos_directos()
        except Exception as e:
            return 400, {"ok": False, "mensaje": f"No se pudieron crear: {e}"}
        if not lugares:
            return 400, {"ok": False, "mensaje": "Solo disponible con el programa instalado en Windows."}
        return 200, {"ok": True, "mensaje": "Listo: hay un acceso directo en el escritorio y en el menú Inicio."}

    def accion_modo_servidor(datos: dict) -> tuple[int, dict]:
        if datos.get("activo"):
            ok, mensaje = contexto.activar_modo_servidor()
        else:
            ok, mensaje = contexto.desactivar_modo_servidor()
        return (200 if ok else 400), {"ok": ok, "mensaje": mensaje, "sistema": contexto.info()}

    def accion_cerrar(datos: dict) -> tuple[int, dict]:
        threading.Timer(0.5, contexto.al_cerrar).start()
        return 200, {"ok": True, "mensaje": "El programa se está cerrando."}

    def accion_copia(datos: dict) -> tuple[int, dict]:
        from .. import copias
        try:
            r = copias.registro().hacer("a mano")
        except (copias.CopiaInvalida, OSError) as e:
            return 400, {"ok": False, "mensaje": f"No se pudo hacer la copia: {e}", "sistema": contexto.info()}
        if r.get("error_otra"):
            return 200, {"ok": True, "mensaje": f"Copia hecha en {r['carpeta']}, pero no en la otra carpeta. {r['error_otra']}",
                         "sistema": contexto.info()}
        donde = r["carpeta"] + (f" y en {r['otra_carpeta']}" if r.get("otra_carpeta") else "")
        return 200, {"ok": True, "mensaje": f"Listo: copia de {r['archivos']} archivos en {donde}.", "sistema": contexto.info()}

    def accion_copias_carpeta(datos: dict) -> tuple[int, dict]:
        from .. import copias
        try:
            carpeta = copias.registro().cambiar_otra_carpeta(str(datos.get("carpeta") or ""))
        except copias.CopiaInvalida as e:
            return 400, {"ok": False, "mensaje": str(e), "sistema": contexto.info()}
        except OSError as e:
            return 400, {"ok": False, "mensaje": f"No se pudo guardar en config.ini: {e}", "sistema": contexto.info()}
        log.info(f"Copias: otra carpeta = {carpeta or '(ninguna)'}")
        return 200, {"ok": True, "mensaje": f"Las copias también van a {carpeta}." if carpeta else "Las copias quedan solo en la carpeta del programa.",
                     "sistema": contexto.info()}

    acciones = {
        "/api/sistema/copia": accion_copia,
        "/api/sistema/copias-carpeta": accion_copias_carpeta,
        "/api/sistema/configurar": accion_configurar,
        "/api/sistema/probar": accion_probar,
        "/api/sistema/buscar-tango": accion_buscar_tango,
        "/api/sistema/inicio-automatico": accion_inicio,
        "/api/sistema/buscar-actualizacion": accion_actualizacion,
        "/api/sistema/accesos-directos": accion_accesos,
        "/api/sistema/modo-servidor": accion_modo_servidor,
        "/api/sistema/cerrar": accion_cerrar,
    }

    class Manejador(BaseHTTPRequestHandler):
        server_version = f"HerramientaSianco/{VERSION}"

        def log_message(self, formato, *args):
            pass

        # --------------------------------------------------------- utilidades
        def _es_local(self) -> bool:
            return self.client_address[0] in DIRECCIONES_LOCALES

        def _responder(self, estado: int, tipo: str, cuerpo: bytes, extra: dict | None = None) -> None:
            self.send_response(estado)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(cuerpo)

        def _json(self, estado: int, contenido: dict) -> None:
            cuerpo = json.dumps(contenido, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self._responder(estado, "application/json; charset=utf-8", cuerpo)

        def _estatico(self, relativa: str) -> None:
            archivo = (raiz_estatica / relativa).resolve()
            if raiz_estatica not in archivo.parents or not archivo.is_file():
                self._responder(404, "text/plain; charset=utf-8", "No encontrado".encode())
                return
            # Tipos fijos: en Windows mimetypes lee el registro, que a veces dice text/plain
            # para .js; con nosniff el navegador no correria el script.
            tipo = TIPOS.get(archivo.suffix.lower()) or mimetypes.guess_type(archivo.name)[0] or "application/octet-stream"
            if tipo.startswith("text/") or tipo in ("application/javascript", "application/json"):
                tipo += "; charset=utf-8"
            self._responder(200, tipo, archivo.read_bytes())

        def _acceso_directo(self) -> None:
            """Archivo .url: al abrirlo en otra PC de Windows abre el menu en el navegador.
            Usa el nombre de esta PC (no la IP), que sigue andando aunque la IP cambie."""
            base = f"http://{sistema.nombre_equipo()}:{contexto.cfg.puerto}"
            texto = f"[InternetShortcut]\r\nURL={base}/\r\nIconFile={base}/icono.ico\r\nIconIndex=0\r\n"
            self._responder(200, "application/octet-stream", texto.encode("ascii", "replace"),
                            {"Content-Disposition": 'attachment; filename="Herramienta Sianco.url"'})

        # --------------------------------------------------------- GET
        def _actualizar_servidor(self) -> None:
            """Desde otra PC: que la Herramienta del servidor de Tango busque e instale la version nueva.
            Es lo mismo que hace sola cada tanto, asi que se permite desde cualquier equipo de la red."""
            destino = _recuentos_en_otra_pc()
            if destino:
                self._reenviar(destino, b"{}")
                return
            if self.headers.get(ENCABEZADO_PANEL) != "1":
                self._json(403, {"ok": False, "error": "Pedido no permitido."})
                return
            if not contexto.actualizador:
                self._json(200, {"ok": False, "error": "En la PC del servidor las actualizaciones están desactivadas (config.ini)."})
                return
            threading.Thread(target=contexto.actualizador.revisar, kwargs={"instalar": True}, daemon=True).start()
            log.info(f"Actualizar: {self._quien()} pidió buscar la versión nueva desde otra PC")
            self._json(200, {"ok": True, "datos": {"mensaje": "Buscando la versión nueva…"}})

        def _reenviar(self, destino: tuple[str, int], cuerpo: bytes | None = None) -> None:
            """Pasa el pedido tal cual a la Herramienta del servidor y devuelve su respuesta."""
            import urllib.error
            import urllib.request
            encabezados = {k: v for k, v in (("Content-Type", self.headers.get("Content-Type")),
                                               (ENCABEZADO_NOMBRE, self.headers.get(ENCABEZADO_NOMBRE)),
                                               (ENCABEZADO_PANEL, self.headers.get(ENCABEZADO_PANEL))) if v}
            pedido = urllib.request.Request(f"http://{destino[0]}:{destino[1]}{self.path}", data=cuerpo,
                                            headers=encabezados, method=self.command)
            try:
                with urllib.request.urlopen(pedido, timeout=240) as r:   # comparar el inventario tarda
                    estado, tipo, disp, datos = r.status, r.headers.get("Content-Type"), r.headers.get("Content-Disposition"), r.read()
            except urllib.error.HTTPError as e:
                estado, tipo, disp, datos = e.code, e.headers.get("Content-Type"), None, e.read()
                if estado == 404 and not (tipo or "").startswith("application/json"):
                    datos = json.dumps({"ok": False, "error": "La Herramienta del servidor tiene una versión anterior que "
                                        "no tiene esta pantalla. Se actualiza sola en hasta 15 minutos."}).encode()
                    tipo = "application/json; charset=utf-8"
            except (urllib.error.URLError, OSError) as e:
                self._json(502, {"ok": False, "error": f"Esto se guarda en la Herramienta del servidor de Tango "
                                 f"({destino[0]}) y no respondió. ¿Está prendida? {e}"})
                return
            self._responder(estado, tipo or "application/octet-stream", datos,
                            {"Content-Disposition": disp} if disp else None)

        def do_GET(self):
            url = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(url.query)
            if es_ruta_recuento(url.path) or url.path in RUTAS_DHL or url.path in RUTAS_INVOICE or url.path in RUTAS_PARA_CARGAR:
                destino = _recuentos_en_otra_pc()
                if destino:
                    self._reenviar(destino)
                    return
            try:
                if url.path == "/api/estado":
                    act = contexto.actualizador.estado.como_dict() if contexto.actualizador else None
                    self._json(200, {"ok": True, "version": VERSION, "configurado": contexto.configurado,
                                     "tango": contexto.estado_tango.get("estado"), "actualizacion": act})
                elif url.path == "/api/sistema":
                    if not self._es_local():
                        self._json(403, {"ok": False, "error": "Solo desde la PC donde está instalado el programa."})
                    else:
                        self._json(200, {"ok": True, **contexto.info()})
                elif url.path in rutas or ruta_variable(contexto, url.path):
                    forzar = qs.get("refrescar") == ["1"]
                    datos, momento = (rutas.get(url.path) or ruta_variable(contexto, url.path))(qs, forzar)
                    self._json(200, {
                        "ok": True,
                        "actualizado": datetime.fromtimestamp(momento).isoformat(timespec="seconds"),
                        "datos": _a_json(datos),
                    })
                elif url.path.startswith("/api/"):
                    self._json(404, {"ok": False, "error": "Esa consulta no existe."})
                elif url.path in ("/panel", "/panel/"):
                    # El panel viejo ahora es la pagina Configuracion, dentro de la app
                    destino = "/configuracion" if self._es_local() else "/"
                    self._responder(302, "text/plain; charset=utf-8", b"", {"Location": destino})
                elif url.path in ("", "/"):
                    if url.query and ("q" in qs or "art" in qs):
                        # Links viejos (Buscar estaba en el inicio): /?q=... -> /buscar?q=...
                        self._responder(302, "text/plain; charset=utf-8", b"", {"Location": "/buscar?" + url.query})
                    else:
                        self._estatico("inicio.html")
                elif url.path == "/acceso-directo.url":
                    self._acceso_directo()
                elif url.path == "/api/importaciones/invoice/pdf":
                    from .. import invoice_ocr
                    try:
                        nombre, contenido = invoice_ocr.pdf((qs.get("id") or [""])[0])
                    except (FileNotFoundError, OSError):
                        raise PedidoInvalido("No está el PDF de ese invoice (los cargados antes no se guardaban).") from None
                    self._responder(200, "application/pdf", contenido,
                                    {"Content-Disposition": "inline; filename*=UTF-8''" + urllib.parse.quote(nombre)})
                elif url.path.startswith("/cotizacion/") and url.path.endswith(".pdf"):
                    id_texto = url.path[len("/cotizacion/"):-4]
                    if not id_texto.isdigit():
                        raise PedidoInvalido("Número de cotización inválido.")
                    nombre, contenido = contexto.servicio().pdf_cotizacion(int(id_texto))
                    nombre = nombre.replace('"', "").encode("ascii", "replace").decode()
                    self._responder(200, "application/pdf", contenido,
                                    {"Content-Disposition": f'inline; filename="{nombre}"'})
                elif url.path.startswith("/remito/") and url.path.endswith(".pdf"):
                    id_texto = url.path[len("/remito/"):-4]
                    if not id_texto.isdigit():
                        raise PedidoInvalido("Número de remito inválido.")
                    nombre, contenido = contexto.servicio().pdf_remito(int(id_texto))
                    nombre = nombre.replace('"', "").encode("ascii", "replace").decode()
                    self._responder(200, "application/pdf", contenido,
                                    {"Content-Disposition": f'inline; filename="{nombre}"'})
                elif url.path == "/factura.pdf" or (url.path.startswith("/pedido/") and url.path.endswith(".pdf")):
                    from .. import base_tango
                    try:
                        if url.path == "/factura.pdf":
                            id_fac = base_tango.id_factura((qs.get("t") or [""])[0], (qs.get("n") or [""])[0])
                            nombre, contenido = contexto.servicio().pdf_factura(id_fac)
                        else:
                            id_texto = url.path[len("/pedido/"):-4]
                            if not id_texto.isdigit():
                                raise PedidoInvalido("Número de pedido inválido.")
                            nombre, contenido = contexto.servicio().pdf_pedido(int(id_texto))
                    except (ValueError, base_tango.BaseNoDisponible) as e:
                        raise PedidoInvalido(str(e)) from None
                    nombre = nombre.replace('"', "").encode("ascii", "replace").decode()
                    self._responder(200, "application/pdf", contenido,
                                    {"Content-Disposition": f'inline; filename="{nombre}"'})
                elif url.path.startswith("/recuentos/") and url.path.endswith(".xlsx"):
                    resto = url.path[len("/recuentos/"):-5]
                    ajuste = resto.endswith("/ajuste")
                    id_texto = resto[:-len("/ajuste")] if ajuste else resto
                    if not id_texto.isdigit():
                        raise PedidoInvalido("Recuento inválido.")
                    r = recuentos().uno(int(id_texto))
                    nombre = f"{'Ajuste de stock' if ajuste else 'Recuento'} {r['nombre']} {time.strftime('%d-%m-%Y')}.xlsx"
                    nombre = "".join(ch for ch in nombre if ch not in '\\/:*?"<>|')
                    contenido = recuentos().planilla_ajuste(int(id_texto), partidas_despacho=partidas_de_despacho(contexto)) if ajuste else recuentos().excel(int(id_texto))
                    self._responder(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", contenido,
                                    {"Content-Disposition": "attachment; filename*=UTF-8''" + urllib.parse.quote(nombre)})
                elif url.path.startswith("/ajustes/") and url.path.endswith(".xlsx"):
                    from .. import ajustes
                    id_texto = url.path[len("/ajustes/"):-5]
                    if not id_texto.isdigit():
                        raise PedidoInvalido("Ajuste inválido.")
                    r = ajustes.registro().uno(int(id_texto))
                    nombre = f"Ajuste de stock {r['id']} {r['creado'][:10]}.xlsx"
                    contenido = ajustes.registro().planilla(int(id_texto), partidas_despacho=partidas_de_despacho(contexto))
                    self._responder(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", contenido,
                                    {"Content-Disposition": "attachment; filename*=UTF-8''" + urllib.parse.quote(nombre)})
                elif url.path == "/duplicados/ajuste.xlsx":
                    from .. import duplicados
                    quedan = {c.strip() for c in (qs.get("quedan") or [""])[0].split("|") if c.strip()}
                    d, _ = duplicados.buscar(contexto.servicio())
                    contenido, _ = duplicados.excel_ajuste(d["grupos"], quedan)
                    nombre = f"Duplicados con stock {time.strftime('%d-%m-%Y')}.xlsx"
                    self._responder(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", contenido,
                                    {"Content-Disposition": "attachment; filename*=UTF-8''" + urllib.parse.quote(nombre)})
                elif url.path.startswith("/costos/") and url.path.endswith(".xlsx"):
                    from .. import costos
                    resto = url.path[len("/costos/"):-5]
                    hoy = time.strftime("%d-%m-%Y")
                    if resto == "vigentes":
                        nombre, contenido = f"Costos de ingreso {hoy}.xlsx", costos.excel_vigentes(costos.registro().vigentes())
                    elif resto.isdigit():
                        r = costos.registro().uno(int(resto))
                        nombre = f"Costo carpeta {r.get('carpeta_corto') or r.get('referencia') or resto} {hoy}.xlsx"
                        contenido = costos.excel_calculo(r)
                    else:
                        raise PedidoInvalido("Planilla inválida.")
                    nombre = "".join(ch for ch in nombre if ch not in '\\/:*?"<>|')
                    self._responder(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", contenido,
                                    {"Content-Disposition": "attachment; filename*=UTF-8''" + urllib.parse.quote(nombre)})
                elif url.path == "/mezclas/planilla.xlsx":
                    try:
                        ids = [int(x) for x in (qs.get("ids") or [""])[0].split(",") if x.strip()]
                    except ValueError:
                        raise PedidoInvalido("Mezclas inválidas.") from None
                    nombre, contenido = contexto.servicio().mezclas.planilla(ids)
                    self._responder(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", contenido,
                                    {"Content-Disposition": f'attachment; filename="{nombre}"'})
                elif url.path == "/valorizacion.xlsx":
                    from .. import base_tango, valorizacion
                    try:
                        datos = base_tango.valorizacion_datos(False)
                    except base_tango.BaseNoDisponible as e:
                        raise PedidoInvalido(str(e)) from None
                    hoy = time.strftime("%d-%m-%Y")
                    contenido = valorizacion.excel(datos, datos.get("calculado") or hoy)
                    self._responder(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", contenido,
                                    {"Content-Disposition": f'attachment; filename="Valorizacion stock {hoy}.xlsx"'})
                elif url.path == "/icono.ico":
                    icono = ruta_recurso("recursos/icono.ico")
                    if icono.is_file():
                        self._responder(200, "image/x-icon", icono.read_bytes())
                    else:
                        self._responder(404, "text/plain; charset=utf-8", "No encontrado".encode())
                else:
                    relativa = url.path.strip("/")
                    if "." not in relativa.rsplit("/", 1)[-1]:
                        relativa += ".html"   # /stock -> stock.html
                    self._estatico(relativa)
            except (PedidoInvalido, DatoInvalido) as e:
                self._json(400, {"ok": False, "error": str(e)})
            except NoConfigurado as e:
                self._json(503, {"ok": False, "error": str(e)})
            except TangoError as e:
                log.error(str(e))
                self._json(502, {"ok": False, "error": str(e)})
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:
                log.exception("Error inesperado")
                self._json(500, {"ok": False, "error": f"Error inesperado en el programa: {e.__class__.__name__}"})

        # --------------------------------------------------------- POST (solo panel)
        def _leer_cuerpo(self, maximo: int = MAX_CUERPO) -> dict | None:
            try:
                largo = int(self.headers.get("Content-Length") or 0)
                if largo > maximo:
                    # Se lee (y se descarta) lo que mando antes de contestar: si se corta la conexion a mitad del
                    # envio, el navegador no ve la respuesta y solo dice "Failed to fetch".
                    if largo <= MAX_CUERPO_INVENTARIO:
                        self.rfile.read(largo)
                    self._json(413, {"ok": False, "error": "Son demasiados datos para enviar de una vez: partilo en partes más chicas."})
                    return None
                cuerpo = self.rfile.read(largo) if largo else b"{}"
                datos = json.loads(cuerpo.decode("utf-8") or "{}")
                if not isinstance(datos, dict):
                    raise ValueError
                return datos
            except (ValueError, UnicodeDecodeError):
                self._json(400, {"ok": False, "error": "Pedido inválido."})
                return None

        def _consulta_sql(self) -> None:
            """Consola SQL de solo lectura. La base esta en el servidor de Tango: desde otra PC se le
            reenvia el pedido a la Herramienta de alla. Solo pasan SELECT / WITH (sql_tango.validar_lectura),
            y ademas la cuenta con la que se lee la base solo tiene permiso de lectura. Queda anotado
            en el registro quien consulto y que."""
            from .. import base_tango, sql_tango
            if self.headers.get(ENCABEZADO_PANEL) != "1":
                self._json(403, {"ok": False, "error": "Pedido no permitido."})
                return
            if not base_tango.es_servidor():
                destino = base_tango._servidor_tango()
                largo = int(self.headers.get("Content-Length") or 0)
                if largo > MAX_CUERPO:
                    self._json(413, {"ok": False, "error": "La consulta es demasiado larga."})
                    return
                if destino:
                    self._reenviar(destino, self.rfile.read(largo) if largo else b"{}")
                    return
            datos = self._leer_cuerpo()
            if datos is None:
                return
            try:
                maximo = max(1, min(int(datos.get("max") or 1000), MAX_FILAS_SQL))
            except (TypeError, ValueError):
                maximo = 1000
            try:
                sql = sql_tango.validar_lectura(str(datos.get("sql") or ""))
            except ValueError as e:
                self._json(400, {"ok": False, "error": f"{e} Sin ; ni comentarios (-- o /*)."})
                return
            log.info(f"Consola SQL: {self._quien()}: {' '.join(sql.split())[:400]}")
            inicio = time.time()
            try:
                filas = sql_tango.consultar(sql)
            except sql_tango.ErrorSQL as e:
                self._json(400, {"ok": False, "error": f"Error de SQL: {e}"})
                return
            except sql_tango.BaseNoDisponible as e:
                self._json(502, {"ok": False, "error": str(e)})
                return
            columnas: list[str] = []
            for f in filas[:maximo]:
                for c in f:
                    if c not in columnas:
                        columnas.append(c)
            self._json(200, {"ok": True, "actualizado": datetime.now().isoformat(timespec="seconds"), "datos": {
                "columnas": columnas, "filas": [[f.get(c) for c in columnas] for f in filas[:maximo]],
                "total": len(filas), "segundos": round(time.time() - inicio, 1)}})

        def _quien(self) -> str:
            """Nombre que mando la pagina (lo recuerda cada equipo) y la IP, para el registro."""
            nombre = urllib.parse.unquote(self.headers.get(ENCABEZADO_NOMBRE) or "")
            nombre = " ".join(nombre.split())[:40]
            return f"{nombre} ({self.client_address[0]})" if nombre else self.client_address[0]

        def _post_app(self, ruta: str) -> None:
            datos = self._leer_cuerpo(MAX_CUERPO_INVENTARIO if ruta in ("/api/recuentos/referencia", "/api/categorias/inventario", "/api/ajustes/inventario",
                                                                       "/api/costos/inventario-fisico", "/api/faltantes/importar",
                                                                       "/api/duplicados/excel", "/api/importaciones/invoice")
                                      else MAX_CUERPO_ARCHIVO if ruta in RUTAS_ARCHIVO else MAX_CUERPO)
            if datos is None:
                return
            texto = lambda clave: str(datos.get(clave) or "")
            entero = lambda clave: int(datos[clave]) if datos.get(clave) not in (None, "") else None
            quien = self._quien()
            try:
                editor = contexto.servicio().editor
                if ruta == "/api/precios/cambiar":
                    r = editor.cambiar_precio(entero("renglon"), datos.get("precio"), quien, entero("cliente"))
                elif ruta == "/api/precios/agregar":
                    r = editor.agregar_articulo(entero("lista"), texto("articulo"), datos.get("precio"),
                                                quien, entero("cliente"), texto("codigo_cliente"))
                elif ruta == "/api/precios/quitar":
                    r = editor.quitar_articulo(entero("renglon"), quien)
                elif ruta == "/api/listas/crear":
                    r = editor.crear_lista(texto("nombre"), texto("moneda"), quien, entero("numero"), entero("cliente"))
                elif ruta == "/api/listas/asignar":
                    r = editor.asignar_lista(entero("lista"), entero("cliente"), quien)
                elif ruta == "/api/pedidos/cerrar":
                    if not opciones.leer()["pedidos_eliminar"]:
                        raise DatoInvalido("Cerrar pedidos desde la Herramienta está desactivado: la licencia de Tango "
                                           "no lo permite. Cerralo desde la pantalla de Pedidos de Tango.")
                    r = contexto.servicio().gestion_pedidos.cerrar(entero("id"), quien)
                elif ruta == "/api/clientes/modificar":
                    r = contexto.servicio().edicion_clientes.modificar(entero("id"), datos.get("cambios"), quien)
                elif ruta == "/api/clientes/crear":
                    r = contexto.servicio().edicion_clientes.crear(datos.get("datos"), quien)
                elif ruta == "/api/articulos/modificar":
                    r = contexto.servicio().edicion_articulos.modificar(entero("id"), datos.get("cambios"), quien)
                elif ruta == "/api/articulos/crear":
                    r = contexto.servicio().edicion_articulos.crear(datos.get("datos"), quien)
                elif ruta == "/api/pedidos/crear":
                    if not opciones.leer()["pedidos_eliminar"]:
                        raise DatoInvalido("Crear pedidos desde la Herramienta está desactivado (Opciones de Pedidos). "
                                           "Hacelo desde la pantalla de Pedidos de Tango.")
                    r = contexto.servicio().gestion_pedidos.crear_desde_cotizacion(
                        entero("cotizacion"), datos.get("renglones") or [], texto("orden_compra"),
                        texto("fecha_entrega") or None, quien)
                elif ruta == "/api/pedidos/eliminar":
                    if not opciones.leer()["pedidos_eliminar"]:
                        raise DatoInvalido("Eliminar pedidos desde la Herramienta está desactivado: la licencia de Tango "
                                           "no lo permite. Hacelo desde la pantalla de Pedidos de Tango.")
                    r = contexto.servicio().gestion_pedidos.eliminar(entero("id"), texto("confirmar"), quien)
                elif ruta == "/api/dhl/clave":
                    from .. import base_tango, dhl
                    if not base_tango.es_servidor():
                        raise DatoInvalido("La clave de DHL se carga en la Herramienta de la PC del servidor de Tango, "
                                           "que es la que consulta a DHL.")
                    try:
                        dhl.guardar_clave(texto("clave"), texto("api") or "unified")
                    except ValueError as e:
                        raise DatoInvalido(str(e)) from None
                    r = {"configurado": dhl.configurado(), "api": dhl.api_actual()}
                    log.info(f"DHL: {quien} {'cargó' if r['configurado'] else 'borró'} la clave")
                elif ruta == "/api/dhl/guia":
                    from .. import base_tango, dhl
                    if not base_tango.es_servidor():
                        raise DatoInvalido("Las guías de DHL se guardan en la Herramienta del servidor de Tango y no se pudo llegar a ella.")
                    try:
                        guias = dhl.guardar_guias(texto("carpeta"), texto("guias"))
                    except ValueError as e:
                        raise DatoInvalido(str(e)) from None
                    try:
                        seguimiento = base_tango.dhl_seguimiento(False)
                    except base_tango.BaseNoDisponible:
                        seguimiento = None
                    r = {"guias": guias, "seguimiento": seguimiento}
                    log.info(f"DHL: {quien} cargó en la carpeta {texto('carpeta')} las guías {guias}")
                elif ruta == "/api/opciones":
                    try:
                        r = opciones.cambiar(texto("clave"), datos.get("valor"))
                    except ValueError as e:
                        raise DatoInvalido(str(e)) from None
                    log.info(f"Opciones: {quien} cambió {texto('clave')} a {datos.get('valor')}")
                elif ruta == "/api/listas/restaurar":
                    r = editor.restaurar_lista(texto("fecha"), texto("lista"), quien)
                elif ruta == "/api/precios/ajuste/vista-previa":
                    r = editor.vista_previa_ajuste(datos.get("porcentaje"), entero("lista"), datos.get("articulos"))
                elif ruta == "/api/precios/ajuste":
                    r = editor.ajustar_precios(datos.get("porcentaje"), quien, entero("lista"), datos.get("articulos"))
                elif ruta == "/api/precios/ajuste/revertir":
                    r = editor.revertir_ajuste(texto("fecha"), quien)
                elif ruta == "/api/listas/importar/analizar":
                    try:
                        contenido = base64.b64decode(texto("archivo"), validate=True)
                    except (binascii.Error, ValueError):
                        raise DatoInvalido("No se pudo leer el archivo.") from None
                    r = contexto.servicio().importador.analizar(contenido)
                elif ruta == "/api/listas/importar/aplicar":
                    r = contexto.servicio().importador.aplicar(texto("plan"), quien, bool(datos.get("actualizar_distintos")),
                                                               bool(datos.get("saltear_observaciones")))
                elif ruta.startswith("/api/recuentos/"):
                    r = self._post_recuento(ruta, datos, texto, entero, quien)
                elif ruta.startswith("/api/costos/"):
                    r = self._post_costos(ruta, datos, texto, entero, quien)
                elif ruta == "/api/categorias/inventario":
                    from .. import categorias
                    try:
                        contenido = base64.b64decode(texto("archivo"), validate=True)
                    except (binascii.Error, ValueError):
                        raise DatoInvalido("No se pudo leer el archivo.") from None
                    r = categorias.registro().cargar(contenido, texto("nombre"), quien)
                    log.info(f"Categorías: {quien} cargó el inventario «{texto('nombre')}» ({r['articulos']} artículos)")
                elif ruta == "/api/importaciones/invoice":
                    from .. import invoice_ocr
                    try:
                        contenido = base64.b64decode(texto("archivo"), validate=True)
                    except (binascii.Error, ValueError):
                        raise DatoInvalido("No se pudo leer el archivo.") from None
                    try:
                        if os.environ.get("HERRAMIENTA_TANGO_DEMO") == "1":     # sin el OCR de Windows: uno inventado
                            from .. import base_tango
                            car = next((c for c in base_tango.importaciones_datos()["carpetas"] if c["id"] == texto("carpeta")), {})
                            r, ocr = invoice_ocr.demo(car), {"paginas": []}
                        else:
                            r, ocr = invoice_ocr.leer_con_ocr(contenido)
                    except invoice_ocr.InvoiceIlegible as e:
                        raise DatoInvalido(str(e)) from None
                    if texto("carpeta") and r["items"]:
                        r = invoice_ocr.guardar(texto("carpeta"), r, texto("nombre"), quien, pdf=contenido, ocr=ocr)
                    log.info(f"Importaciones: {quien} leyó el invoice «{texto('nombre')}» ({len(r['items'])} renglones)")
                elif ruta == "/api/importaciones/invoice/borrar":
                    from .. import invoice_ocr
                    r = {"borrado": invoice_ocr.borrar(texto("carpeta"), texto("id") or None)}
                elif ruta.startswith("/api/vinculos/"):
                    reg = _vinculos()
                    remito = texto("remito")
                    if ruta == "/api/vinculos/factura":
                        r = reg.factura(remito, datos.get("factura"), quien)
                    elif ruta == "/api/vinculos/pedido":
                        r = reg.pedido(remito, datos.get("pedido"), quien)
                    else:
                        r = reg.no_factura(remito, texto("motivo"), texto("nota"), quien)
                    log.info(f"Remitos: {quien} cambió {ruta.rsplit('/', 1)[1]} del remito {remito}")
                elif ruta == "/api/actividad/anotar":
                    from .. import actividad
                    try:
                        actividad.recibir(datos.get("entrada"))
                    except ValueError as e:
                        raise DatoInvalido(str(e)) from None
                    r = None
                elif ruta == "/api/ajustes/inventario":
                    from .. import ajustes
                    try:
                        contenido = base64.b64decode(texto("archivo"), validate=True)
                    except (binascii.Error, ValueError):
                        raise DatoInvalido("No se pudo leer el archivo.") from None
                    r = ajustes.desde_inventario(contenido, contexto.servicio(), texto("nombre"))
                elif ruta == "/api/ajustes/crear":
                    from .. import ajustes
                    r = ajustes.registro().crear(datos.get("renglones"), texto("nota"), quien)
                    log.info(f"Ajustes de stock: {quien} armó el ajuste {r['id']} ({len(r['renglones'])} renglones)")
                elif ruta == "/api/duplicados/deshabilitar":
                    from .. import duplicados
                    r = duplicados.deshabilitar(contexto.servicio(), entero("id"), texto("usar"), quien)
                    log.info(f"Duplicados: {quien} deshabilitó {r['codigo']} (usar {r['usar']})")
                elif ruta == "/api/duplicados/excel":
                    from .. import duplicados
                    try:
                        contenido = base64.b64decode(texto("archivo"), validate=True)
                    except (binascii.Error, ValueError):
                        raise DatoInvalido("No se pudo leer el archivo.") from None
                    r = duplicados.guardar_excel(contenido, texto("nombre"), quien)
                    log.info(f"Duplicados: {quien} cargó el Excel «{r['nombre']}» ({r['codigos']} códigos)")
                elif ruta == "/api/duplicados/excel/quitar":
                    from .. import duplicados
                    r = duplicados.quitar_excel()
                elif ruta == "/api/duplicados/habilitar":
                    from .. import duplicados
                    r = duplicados.habilitar(contexto.servicio(), entero("id"), quien)
                    log.info(f"Duplicados: {quien} volvió a habilitar {r['codigo']}")
                elif ruta.startswith("/api/faltantes/"):
                    r = self._post_faltantes(ruta, datos, texto, entero, quien)
                elif ruta == "/api/rotulos/guardar":
                    r = _rotulos().guardar(datos, quien)
                    log.info(f"Etiquetas para el cliente: {quien} guardó {r['codigo']} «{r['nombre']}»")
                elif ruta == "/api/rotulos/borrar":
                    r = _rotulos().borrar(texto("codigo"))
                    log.info(f"Etiquetas para el cliente: {quien} borró {r['codigo']}")
                elif ruta == "/api/cotizaciones/para-cargar/guardar":
                    r = contexto.servicio().para_cargar.guardar(entero("id"), datos.get("datos"), quien)
                elif ruta == "/api/cotizaciones/para-cargar/cargada":
                    r = contexto.servicio().para_cargar.marcar_cargada(entero("id"), texto("numero"), entero("id_tango"), quien)
                elif ruta == "/api/cotizaciones/para-cargar/reabrir":
                    r = contexto.servicio().para_cargar.reabrir(entero("id"), quien)
                elif ruta == "/api/cotizaciones/para-cargar/borrar":
                    r = contexto.servicio().para_cargar.borrar(entero("id"), quien)
                elif ruta == "/api/cotizaciones/para-cargar/leer-pdf":
                    from .. import cotizacion_pdf
                    try:
                        contenido = base64.b64decode(texto("archivo"), validate=True)
                    except (binascii.Error, ValueError):
                        raise DatoInvalido("No se pudo leer el archivo.") from None
                    try:
                        if os.environ.get("HERRAMIENTA_TANGO_DEMO") == "1":     # sin el OCR de Windows
                            r = cotizacion_pdf.para_cargar(cotizacion_pdf.demo(contexto.servicio()), contexto.servicio())
                        else:
                            r = cotizacion_pdf.leer(contenido, contexto.servicio())
                    except cotizacion_pdf.CotizacionIlegible as e:
                        raise DatoInvalido(str(e)) from None
                    log.info(f"Cotizaciones: {quien} leyó el PDF «{texto('nombre')}» ({len(r['renglones'])} renglones)")
                elif ruta == "/api/robot/diagnostico":
                    from .. import robot_tango
                    if not self._es_local():
                        raise DatoInvalido("El diagnóstico mira el Tango de la PC donde está abierta la Herramienta: abrila desde "
                                           "el acceso directo de la PC donde tenés Tango.")
                    try:
                        r = robot_tango.diagnostico()
                    except robot_tango.RobotError as e:
                        raise DatoInvalido(str(e)) from None
                    log.info(f"Cotizaciones: {quien} hizo el diagnóstico de la pantalla de Tango ({r['resumen']['veredicto'][:60]})")
                elif ruta == "/api/robot/cotizacion":
                    from .. import robot_tango
                    if not self._es_local():
                        raise DatoInvalido("Para que escriba en Tango, abrí la Herramienta desde el acceso directo de la PC "
                                           "donde tenés Tango abierto (no desde el navegador de otra PC).")
                    opc = opciones.leer()
                    try:
                        r = robot_tango.escribir(datos.get("renglones") or [], opc["robot_decimal"], opc["robot_pausa_ms"],
                                                 texto("cliente") if datos.get("con_cliente") else None,
                                                 texto("observaciones"), texto("subtotal"),
                                                 talonario=opc["robot_talonario"])
                    except robot_tango.RobotError as e:
                        raise DatoInvalido(str(e)) from None
                    log.info(f"Cotizaciones: {quien} escribió {r['escritos']} renglones en Tango con el robot")
                elif ruta == "/api/mezclas/crear":
                    r = contexto.servicio().mezclas.crear(texto("referencia"), datos.get("renglones"), quien)
                elif ruta == "/api/mezclas/subidas":
                    r = contexto.servicio().mezclas.marcar_subidas([int(x) for x in datos.get("ids") or []], quien)
                elif ruta == "/api/mezclas/borrar":
                    contexto.servicio().mezclas.borrar(entero("id"), quien); r = None
                else:
                    r = editor.eliminar_lista(entero("lista"), texto("confirmar"), quien, entero("reasignar_a"))
                if ruta != "/api/actividad/anotar":
                    try:
                        hecho = describir_accion(ruta, datos, r)
                        if hecho:
                            from .. import actividad
                            actividad.anotar(hecho[0], hecho[1], hecho[2], quien, hecho[3])
                    except Exception as e:
                        log.warning(f"Historial: {e}")
                self._json(200, {"ok": True, "datos": r})
            except DatoInvalido as e:
                self._json(400, {"ok": False, "error": str(e)})
            except (KeyError, TypeError, ValueError):
                self._json(400, {"ok": False, "error": "Faltan datos en el pedido."})
            except NoConfigurado as e:
                self._json(503, {"ok": False, "error": str(e)})
            except TangoError as e:
                log.error(f"Precios: {e}")
                self._json(502, {"ok": False, "error": str(e)})
            except Exception as e:
                log.exception("Error al modificar")
                self._json(500, {"ok": False, "error": f"Error inesperado: {e.__class__.__name__}"})

        def _post_recuento(self, ruta, datos, texto, entero, quien):
            reg = recuentos()
            def archivo() -> bytes:
                try:
                    return base64.b64decode(texto("archivo"), validate=True)
                except (binascii.Error, ValueError):
                    raise DatoInvalido("No se pudo leer el archivo.") from None
            if ruta == "/api/recuentos/crear":
                r = reg.crear(texto("nombre"), quien)
                log.info(f"Recuentos: {quien} creó «{r['nombre']}»")
                return r
            if ruta == "/api/recuentos/contar":
                return reg.contar(entero("id"), texto("codigo"), texto("partida"), datos.get("cantidad"), datos.get("tango"),
                                  quien, texto("nota"), texto("unidad"), texto("descripcion"), bool(datos.get("nueva")),
                                  texto("cuando"))
            if ruta == "/api/recuentos/estado":
                return reg.cambiar_estado(entero("id"), texto("estado"), quien)
            if ruta == "/api/recuentos/borrar":
                r = reg.borrar(entero("id"), texto("confirmar"))
                log.info(f"Recuentos: {quien} borró «{r['borrado']}»")
                return r
            if ruta == "/api/recuentos/referencia":
                return reg.cargar_referencia(entero("id"), archivo(), contexto.servicio(), texto("nombre")[:120])
            # plantilla de Ajustes de stock: se valida y queda en la carpeta del programa
            from ..recuentos import describir_plantilla, ruta_plantilla
            contenido = archivo()
            info = describir_plantilla(contenido)
            destino = ruta_plantilla()
            destino.parent.mkdir(parents=True, exist_ok=True)
            tmp = destino.with_suffix(".tmp")
            tmp.write_bytes(contenido)
            tmp.replace(destino)
            log.info(f"Recuentos: {quien} cargó la plantilla de Ajustes de stock (hoja {info['hoja']})")
            return {"hoja": info["hoja"], "columnas": info["columnas"]}

        def _post_faltantes(self, ruta, datos, texto, entero, quien):
            from .. import faltantes
            reg = faltantes.registro()
            if ruta == "/api/faltantes/guardar":
                r = reg.guardar(datos, quien)
                log.info(f"Faltantes: {quien} {'cambió' if 'antes' in r else 'agregó'} {r['codigo']} ({r.get('referencia', '')})")
                return r
            if ruta == "/api/faltantes/cerrar":
                return reg.cerrar(entero("id"), bool(datos.get("cerrado", True)), quien, texto("motivo"))
            if ruta == "/api/faltantes/borrar":
                r = reg.borrar(entero("id"))
                log.info(f"Faltantes: {quien} borró {r['codigo']} ({r.get('referencia', '')})")
                return r
            from .. import xls, xlsx
            try:
                contenido = base64.b64decode(texto("archivo"), validate=True)
            except (binascii.Error, ValueError):
                raise DatoInvalido("No se pudo leer el archivo.") from None
            try:
                hojas = xls.leer(contenido) if xls.es_xls(contenido) else xlsx.leer(contenido)
            except Exception:
                raise DatoInvalido("No se pudo leer el Excel.") from None
            r = reg.importar(faltantes.desde_excel(hojas), quien)
            log.info(f"Faltantes: {quien} importó «{texto('nombre')}» ({r['nuevos']} nuevos, {r['repetidos']} ya estaban)")
            return r

        def _post_costos(self, ruta, datos, texto, entero, quien):
            from .. import base_tango, costos
            reg = costos.registro()
            if ruta == "/api/costos/vista-previa":
                return costos.calcular(costos.limpiar(datos.get("calculo") or {}))
            if ruta == "/api/costos/guardar":
                r = reg.guardar(datos.get("calculo") or {}, quien)
                log.info(f"Costos: {quien} guardó el cálculo {r['id']} (carpeta {r.get('carpeta_corto') or r.get('referencia')})")
            elif ruta == "/api/costos/borrar":
                r = reg.borrar(entero("id"))
                log.info(f"Costos: {quien} borró el cálculo «{r['borrado']}»")
            elif ruta == "/api/costos/costo":
                r = reg.cargar_costo(datos, quien)
                log.info(f"Costos: {quien} cargó a mano el costo de {r['codigo']}: USD {r['costo_stock']} / {r['unidad_stock']}")
            elif ruta == "/api/costos/costo/borrar":
                r = reg.borrar_costo(entero("id"))
                log.info(f"Costos: {quien} borró el costo cargado a mano de {r['codigo']}")
            elif ruta == "/api/costos/inventario-fisico/quitar":
                from .. import valorizacion
                valorizacion.guardar_fisico(None)
                r = {"quitado": True}
                log.info(f"Valorización: {quien} dejó de usar el inventario físico")
            elif ruta == "/api/costos/inventario-fisico":
                from .. import inventario, valorizacion
                try:
                    contenido = base64.b64decode(texto("archivo"), validate=True)
                except (binascii.Error, ValueError):
                    raise DatoInvalido("No se pudo leer el archivo.") from None
                try:
                    f = valorizacion.fisico_desde_excel(contenido, texto("nombre")[:120], quien)
                except inventario.InventarioInvalido as e:
                    raise DatoInvalido(str(e)) from None
                valorizacion.guardar_fisico(f)
                r = {"nombre": f["nombre"], "articulos": len(f["articulos"])}
                log.info(f"Valorización: {quien} cargó el inventario físico «{f['nombre']}» ({len(f['articulos'])} artículos)")
            else:
                from .. import xls, xlsx
                try:
                    contenido = base64.b64decode(texto("archivo"), validate=True)
                except (binascii.Error, ValueError):
                    raise DatoInvalido("No se pudo leer el archivo.") from None
                try:
                    hojas = xls.leer(contenido) if xls.es_xls(contenido) else xlsx.leer(contenido)
                except Exception:
                    raise DatoInvalido("No se pudo leer el Excel. ¿Es la planilla de Movimiento de inventarios?") from None
                try:
                    imp = base_tango.importaciones_datos()
                except base_tango.BaseNoDisponible as e:
                    raise DatoInvalido(f"Hace falta leer las carpetas de Tango para atar cada ingreso: {e}") from None
                borradores = costos.desde_planilla(hojas, imp.get("carpetas") or [], list(imp.get("articulos") or {}))
                r = reg.importar(borradores, quien)
                log.info(f"Costos: {quien} importó la planilla de movimiento de inventarios ({r['importados']} cálculos nuevos)")
            base_tango._cache.pop(("valorizacion",), None)
            return r

        def _exportar(self) -> None:
            """Arma un .xlsx con lo que manda la pagina (lo que se ve en pantalla). No toca Tango."""
            from .. import xlsx
            datos = self._leer_cuerpo(MAX_CUERPO_ARCHIVO)
            if datos is None:
                return
            try:
                columnas = [(str(c["titulo"])[:80], "numero" if c.get("tipo") == "numero" else "texto")
                            for c in datos["columnas"]][:MAX_COLUMNAS_EXPORTAR]
                filas = datos["filas"]
                if not columnas or not isinstance(filas, list) or not all(isinstance(f, list) for f in filas):
                    raise ValueError
                contenido = xlsx.escribir(columnas, filas, str(datos.get("nombre") or "Datos"))
            except ValueError as e:
                self._json(400, {"ok": False, "error": str(e) or "Datos inválidos para exportar."})
                return
            except (KeyError, TypeError):
                self._json(400, {"ok": False, "error": "Datos inválidos para exportar."})
                return
            nombre = " ".join(str(datos.get("nombre") or "Herramienta Sianco").split())[:80]
            ascii_ = nombre.encode("ascii", "replace").decode().replace('"', "").replace("?", "_")
            self._responder(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", contenido,
                            {"Content-Disposition": f'attachment; filename="{ascii_}.xlsx"; filename*=UTF-8\'\'{urllib.parse.quote(nombre)}.xlsx'})

        def _comparar_inventario(self) -> None:
            """Compara el Excel de inventario con el stock de Tango. Solo lee."""
            from .. import inventario
            datos = self._leer_cuerpo(MAX_CUERPO_INVENTARIO)
            if datos is None:
                return
            try:
                contenido = base64.b64decode(str(datos.get("archivo") or ""), validate=True)
                if not contenido:
                    raise ValueError
            except (binascii.Error, ValueError):
                self._json(400, {"ok": False, "error": "No se pudo leer el archivo."})
                return
            try:
                r = inventario.comparar(contenido, contexto.servicio(), str(datos.get("nombre") or "")[:120])
            except inventario.InventarioInvalido as e:
                self._json(400, {"ok": False, "error": str(e)})
                return
            except NoConfigurado as e:
                self._json(503, {"ok": False, "error": str(e)})
                return
            except TangoError as e:
                self._json(502, {"ok": False, "error": str(e)})
                return
            except Exception as e:
                log.exception("Error al comparar el inventario")
                self._json(500, {"ok": False, "error": f"Error inesperado: {e.__class__.__name__}"})
                return
            distintas = [f for f in r["filas"] if f["estado"] != "Coincide"]
            self._json(200, {"ok": True, "datos": {
                "resumen": r["resumen"], "filas": distintas[:MAX_FILAS_RESPUESTA], "total_distintas": len(distintas),
                "archivo": base64.b64encode(r["archivo"]).decode("ascii")}})

        def do_POST(self):
            url = urllib.parse.urlparse(self.path)
            if es_ruta_recuento(url.path) and url.path in RUTAS_APP:
                destino = _recuentos_en_otra_pc()
                if destino:
                    largo = int(self.headers.get("Content-Length") or 0)
                    if largo > MAX_CUERPO_INVENTARIO:
                        self._json(413, {"ok": False, "error": "Pedido demasiado grande."})
                        return
                    self._reenviar(destino, self.rfile.read(largo) if largo else b"{}")
                    return
            if url.path == "/api/servidor-tango/actualizar":
                self._actualizar_servidor()
                return
            if url.path in RUTAS_DHL or url.path in RUTAS_INVOICE or url.path in RUTAS_PARA_CARGAR:
                destino = _recuentos_en_otra_pc()
                if destino:
                    largo = int(self.headers.get("Content-Length") or 0)
                    if largo > (MAX_CUERPO_INVENTARIO if url.path in RUTAS_INVOICE else
                                MAX_CUERPO_ARCHIVO if url.path in RUTAS_ARCHIVO else MAX_CUERPO):
                        self._json(413, {"ok": False, "error": "Pedido demasiado grande."})
                        return
                    self._reenviar(destino, self.rfile.read(largo) if largo else b"{}")
                    return
            if url.path == "/api/inventario/comparar":
                self._comparar_inventario()
                return
            if url.path == "/api/sql/consulta":
                self._consulta_sql()
                return
            if url.path == "/api/exportar":
                self._exportar()
                return
            if url.path in RUTAS_APP:
                self._post_app(url.path)
                return
            accion = acciones.get(url.path)
            if accion is None:
                self._json(405, {"ok": False, "error": "Solo lectura."})
                return
            if not self._es_local():
                self._json(403, {"ok": False, "error": "Solo desde la PC donde está instalado el programa."})
                return
            if self.headers.get(ENCABEZADO_PANEL) != "1":
                self._json(403, {"ok": False, "error": "Pedido no permitido."})
                return
            datos = self._leer_cuerpo()
            if datos is None:
                return
            try:
                estado, respuesta = accion(datos)
                self._json(estado, respuesta)
            except Exception as e:
                log.exception("Error en acción del panel")
                self._json(500, {"ok": False, "mensaje": f"Error inesperado: {e.__class__.__name__}"})

        def _no_permitido(self):
            self._json(405, {"ok": False, "error": "Solo lectura."})

        do_PUT = do_PATCH = do_DELETE = _no_permitido

    return Manejador


def crear_servidor(contexto, puerto: int) -> ThreadingHTTPServer:
    servidor = ThreadingHTTPServer(("0.0.0.0", puerto), crear_manejador(contexto))
    servidor.daemon_threads = True
    return servidor
