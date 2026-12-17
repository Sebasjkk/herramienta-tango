# Herramienta Sianco

Capa intermedia entre Tango Gestión y las herramientas internas de la empresa. Habla con la API de Tango, traduce sus datos a nombres claros y los ofrece en la red de la oficina: como páginas para el celular y como una API propia que cualquier otro programa puede usar.

Hoy es **solo lectura**: no carga ni modifica nada en Tango.

## Módulos

| Módulo | Estado | Dónde |
|---|---|---|
| Inicio | Listo | Lo que hay que hacer hoy, caso por caso (cada uno abre su ficha): pedidos con la entrega pasada, pedidos para entregar esta semana, cotizaciones por vencer, remitos sin facturar, artículos para reponer, mezclas sin subir e importaciones en camino; abajo, lo abierto hace poco y los negativos |
| Buscar artículo | Listo | Buscar (`/buscar`): catálogo completo con filtros y orden, vistos hace poco; ficha con stock por lote, movimientos (base), precios y cotizaciones |
| Importaciones | Listo | Carpetas (`/importaciones`): un tablero con una columna por etapa (pedida, en viaje, esperando despacho, despachada, para cerrar) armado con todo lo que tiene Tango de cada carpeta (embarques, comprobantes atados, despachos, partidas, gastos) y lo último de DHL; en cada carpeta, qué falta hacer, el control con los invoices del proveedor (varios por carpeta; cada renglón va a la carpeta de su PO; LB/KG; el PDF queda guardado) y la guía de DHL. Las etapas y avisos están en `tablero_importaciones.py` (también los usa Inicio); el control del invoice en `control_importaciones.py` (también lo usa Costos). Invoices reales anonimizados para las pruebas: `scripts/anonimizar_invoice.py` → `tests/invoices/` |
| Clientes | Listo | Clientes (`/clientes`): lista de precios, precios especiales, pedidos, cotizaciones y direcciones de entrega |
| Stock por partida | Listo | Stock |
| Listas de precios | Ver y modificar | Precios |
| Cotizaciones | Ver, por estado, y reimprimir el PDF de Tango. «Para cargar en Tango»: las que se arman por fuera de Tango; **Subir PDF** lee la cotización hecha con el formato de Sianco (`cotizacion_pdf.py`, OCR de Windows) y **Escribir en Tango** tipea los renglones en la ventana Generación de cotizaciones de la PC donde está abierta la Herramienta (`robot_tango.py`; las teclas por renglón se ajustan en el mismo diálogo) | Cotizaciones |
| Etiquetas de envío | Etiqueta 10 × 15 cm desde un remito (Zebra ZD220) | Etiquetas |
| Etiqueta para el cliente | Nombre del producto en grande y peso neto, 10 × 20 cm en la Zebra ZD230 (apaisada, se imprime girada); el nombre y el peso quedan guardados por artículo en la PC del servidor (`rotulos.json`) | Buscar artículo > ficha > Código de barras > Etiqueta para el cliente |
| Faltantes de repuestos | Lo que un cliente pidió y no hay, atado a la cotización u OC del cliente y a la PO (carpeta de importación); importa la hoja «Faltantes Repuestos» del Inventario Metco y sugiere renglones de pedidos sin stock | Stock > Faltantes repuestos (`/faltantes`) |

Las páginas para los usuarios comparten `comun.css` y `comun.js` (navegación: barra lateral en la PC, pestañas abajo en el celular con "Más" para los módulos que no entran; esqueletos de carga, errores que dicen si falló la red, Tango o la Herramienta, colores de estado comunes).

Velocidad: el servidor trae lo más usado al arrancar y renueva los datos de Tango en segundo plano (nadie espera a Tango salvo la primera vez o con «Actualizar»); las páginas de Tango se piden de a 4 en paralelo; las consultas a la base SQL las hace un programa chico en C# (`recursos/consultas_sql.cs`, ConsultasSql.exe) que queda abierto y conectado; si no está o no arranca, se usa PowerShell como antes (`HERRAMIENTA_TANGO_SQL_MOTOR=powershell` lo fuerza).

Las pantallas muestran al instante lo último que se vio en ese equipo (guardado en el navegador, con su hora) mientras piden lo nuevo a Tango. Lo que se ve se puede exportar a Excel (`POST /api/exportar`, el .xlsx lo arma `xlsx.py` sin librerías). Precios: después de cambiar o quitar un precio queda unos segundos un botón Deshacer. Mezclas: Repetir copia una mezcla anterior y se sugiere la última partida usada de cada polvo. Buscar: filtro «En camino» y sección Importaciones en la ficha (lo que viene en carpetas abiertas y el último precio de compra; `importaciones.py`). Stock: «Comparar con inventario Excel» sube el Inventario_Metco y muestra las diferencias con Tango (`inventario.py`; los .xls viejos los lee `xls.py`, sin librerías). Pedidos: entregas parciales (etiqueta, barra de avance y filtro), y en la ficha pedido / entregado / falta por artículo con los remitos del pedido.

Cada pantalla se puede abrir directo con un link: `/clientes?ver=<código>`, `/buscar?art=<código>`, `/buscar?q=zinc&f=neg`, `/pedidos?ver=<id>`, `/cotizaciones?ver=<id>`. Los links viejos `/?q=` redirigen a `/buscar`. Un módulo nuevo se agrega en `MODULOS` de `comun.js`. La configuración del programa (`configuracion.html`) se abre desde **Configuración**, abajo a la izquierda, y solo funciona en la PC donde está instalado.

## Cómo está armado

El programa corre con el **Python oficial** embebido (`pythonw.exe`, firmado por la Python Software Foundation) y su código son archivos `.py`. No hay un `.exe` propio: así los antivirus (Avast, Defender) no lo confunden con algo peligroso.

Instalado en la PC queda así:

```
C:\HerramientaSianco\            (las instalaciones de antes siguen en C:\HerramientaTango)
  Herramienta Sianco.exe         abre el programa (la primera vez crea los accesos directos)
  Abrir Herramienta Sianco.cmd   lo mismo, por si el antivirus bloquea el .exe
  python\                        Python oficial embebido (no cambia)
  app\                           código del programa (es lo que se actualiza)
  config.ini, token.dat, herramienta_tango.log   datos (no se tocan al actualizar)
```

Código en este repositorio:

```
HerramientaTango.pyw           punto de entrada (nombre viejo a propósito: lo abren las instalaciones existentes)
herramienta_tango/
  tango/
    cliente.py                 única parte que habla con la API de Tango (solo GET)
    procesos.py                números de proceso de Tango, en un solo lugar
    modelos.py                 entidades con nombres claros (Articulo, SaldoPartida, Pedido...)
    servicio.py                puerta única hacia Tango, con caché
  web/
    servidor.py                API propia + páginas
    estatico/                  menú, módulos y configuración
  config.py                    config.ini y carpetas
  credenciales.py              token de Tango cifrado (DPAPI)
  actualizador.py              actualización automática desde los Releases
  contexto.py                  estado del programa y acciones de Configuración
  sistema.py                   Windows: instalación, inicio automático, accesos directos, avisos
  base_tango.py                consultas a la base SQL de Tango (solo SELECT), una función _sql_* por consulta
  sql_tango.py                 motor de esas consultas: ConsultasSql.exe abierto (o PowerShell si no está)
recursos/icono.ico             ícono de los accesos directos
recursos/consultas_sql.cs      ConsultasSql.exe: lee la base de Tango, solo lectura, sin ventana
scripts/armar_paquete.ps1      arma el paquete para Windows (lo usa el workflow)
tests/                         pruebas (sin Tango real)
```

Referencia de la API de Tango (endpoints, números de proceso, formato de respuestas, API de Pedidos): [`docs/api-tango.md`](docs/api-tango.md).

Para agregar algo nuevo: el dato se pide a `ServicioTango`, nunca directo a la API de Tango. Si Tango no lo trae todavía, se agrega primero el proceso en `procesos.py`, el modelo en `modelos.py` y el método en `servicio.py`. Cada módulo nuevo se suma a la lista `MODULOS` de `web/estatico/comun.js`.

## API propia (red local)

Todas responden `{"ok": true, "actualizado": "...", "datos": [...]}`. Con `?refrescar=1` se saltea la caché.

| Ruta | Qué devuelve |
|---|---|
| `/api/estado` | Versión del programa |
| `/api/stock/partidas` | Saldo por partida (artículo, depósito, lote, despacho, vencimiento, saldo) |
| `/api/articulos` | Artículos (código, descripción, código de barras, NCM, usa partidas, punto de pedido...) |
| `/api/importaciones` | Carpetas de importación (base, solo lectura) y, por artículo, lo que está en camino (pedido − nacionalizado en carpetas abiertas) y el historial de precios de compra |
| `/api/importaciones/tablero` | Las carpetas por etapa (pedida, en viaje, esperando despacho, despachada, para cerrar) con lo que falta en cada una y los avisos para Inicio (`tablero_importaciones.py`) |
| `/api/importaciones/para-costo?carpeta=` | Los renglones de cada invoice de la carpeta (cantidad y precio en la unidad de compra de Tango, posición y derechos), para empezar el cálculo en Costos |
| `/api/importaciones/invoice/pdf?id=` | El PDF de un invoice cargado |
| `POST /api/inventario/comparar` | Compara el Excel de inventario (Inventario_Metco, .xls o .xlsx) con el stock de Tango: diferencias contra Central, lo que no está en Tango, lo que solo está en Tango, y un Excel con todo. No modifica Tango |
| `/api/pedidos/avance` | Cuánto se entregó de cada pedido pendiente: sin entregar, parcial o entregado, con porcentaje y lo que falta |
| `/api/pedidos/<id>/remitos` | Remitos y devoluciones hechos contra el pedido (base, solo lectura; busca la columna que une remito y pedido en esa versión de Tango) |
| `POST /api/sql/consulta` | Consola SQL de solo lectura (página **Consola SQL**, en Historial): `{"sql": "SELECT ...", "max": n}` → columnas, filas y total. Solo pasan SELECT / WITH (el mismo control de `sql_tango`), corre en el servidor de Tango (desde otras PCs se le reenvía) y queda anotado en el registro quién consultó y qué |
| `/api/ventas/revisar` | Para revisar en ventas (base, solo lectura; `revisar_ventas.py`): remitos pendientes que ya se facturaron (mismo cliente, artículos y cantidades que una factura igual o posterior), los demás remitos pendientes del último año, pedidos con algo por remitir (y si lo que falta coincide con otro remito del cliente) y cuántos remitos pendientes de más de un año hay. Lo muestran Pendientes e Inicio |
| `/api/cobranzas` | Cobranzas (base, solo lectura; `cobranzas.py`): por cliente, las facturas y N/D abiertas por cuota (GVA12 + GVA46 menos lo aplicado en GVA07, la cuota más vieja primero), los recibos y N/C a cuenta descontados de las más viejas, cheques en cartera y rechazados (SBA14), último cobro, mails y teléfonos. El saldo es el de la ficha (GVA14.SALDO_CC); si lo abierto no cierra con él se informa la diferencia. Lo muestran Cobranzas y la ficha del cliente |
| `/api/tango/cambios-base` | Triggers, procedimientos, funciones y vistas modificados en los últimos 120 días y todos los triggers con su estado (modo desarrollador, en la Consola SQL) |
| `/api/articulos/<código>/movimientos` | Últimos 60 movimientos de stock del artículo (base SQL, solo lectura; desde otras PCs se le pide al servidor) |
| `/api/articulos/<código>/cotizaciones` | Cotizaciones donde aparece un artículo, con cantidad y precio (las más nuevas primero) |
| `/api/depositos` | Depósitos |
| `/api/clientes` | Clientes (código, razón social, CUIT, lista de precios) |
| `/api/pedidos` | Pedidos de venta (encabezado, con OC del cliente) |
| `/api/listas-precios` | Listas de precios |
| `/api/precios` | Precios vigentes de todas las listas (artículo, lista, precio, moneda, cliente) |
| `/api/ventas?desde=AAAA-MM-DD&hasta=AAAA-MM-DD` | Renglones de comprobantes de venta (máx. 366 días) |

## Cómo se genera el paquete

Cada vez que se sube un cambio a `main`, GitHub Actions corre las pruebas, arma el paquete en una máquina Windows (bajando el Python embebido oficial y verificando su firma), prueba que arranque, que cree los accesos directos y que se actualice solo, y lo publica en **Releases** con un número de versión nuevo.

- Primera instalación: pestaña **Releases**, archivo `InstalarHerramientaSianco.exe` (o `HerramientaSianco.zip`, para hacerlo a mano).
- Para generar de nuevo sin cambiar código: **Actions** > "Generar paquete" > **Run workflow**.

## Instalarlo en la PC de la oficina

Funciona en **Windows 10 y 11**, de 64 o de 32 bits.

1. Bajá `InstalarHerramientaSianco.exe` de la última versión y abrilo. Se descomprime solo en `C:\HerramientaSianco` (si Windows no deja escribir en `C:\`, en la carpeta del usuario) y abre el programa. No hace falta descomprimir ni desbloquear nada. Si Windows muestra **"Windows protegió su PC"**: **Más información** > **Ejecutar de todas formas** (pasa porque el instalador no está firmado). Si la Herramienta ya estaba instalada, el instalador solo la abre.
   - En Windows de 32 bits (o Windows 10 en ARM) instala solo el Python oficial de 32 bits; el resto es igual.
   - A mano, si el antivirus bloquea el instalador: bajá `HerramientaSianco.zip`, clic derecho > Propiedades > tildá **Desbloquear** > Aceptar, descomprimilo en `C:\` y abrí **Herramienta Sianco.exe** (o **Abrir Herramienta Sianco**). Este zip trae el Python de 64 bits.
2. No aparece ninguna ventana negra: se abre la Herramienta en el navegador, y se crea el acceso directo **Herramienta Sianco** en el escritorio y en el menú Inicio. De ahí en adelante se abre desde ese acceso directo.
3. La primera vez se abre **Configuración**, que pide dos datos y los prueba contra Tango antes de guardarlos:
   - **Dirección del servidor de Tango**: la que se ve en el navegador al abrir el Tango web (se puede pegar entera).
   - **Token de Tango**: en el Tango web, menú de usuario > Desarrollador > Generar > **Aceptar**.
   - Dejá marcada la opción **Abrir el programa solo al prender la PC**.
4. Si Windows pregunta si permite el acceso a la red (aparece como "Python"), elegí **Permitir**. Si la red figura como "Pública", marcá también esa opción.
5. En **Configuración** aparece un **código QR**: se escanea con el celular (conectado al Wi-Fi de la oficina) y abre el menú.

Si se vuelve a abrir con el programa ya funcionando, solo abre la Herramienta. **Configuración** (abajo a la izquierda, `http://127.0.0.1:8085/configuracion`) solo aparece y funciona en la misma PC; el link viejo `/panel` lleva ahí.

## Modo servidor (recomendado en la PC que queda siempre prendida)

Lo ideal es instalarlo en el **servidor de Tango**, que está siempre prendido. En **Configuración**: Ajustes > **Modo servidor** > **Activar**. Windows pide permiso de administrador una sola vez, y después:

- El programa corre como **tarea programada de Windows** con la cuenta SYSTEM: arranca al prender la PC **aunque nadie inicie sesión**.
- Un vigilante lo vuelve a abrir si se cae, y después de cada actualización.
- Se agrega la regla **Herramienta Tango** al firewall (la tarea y la regla conservan el nombre viejo para no tener que rehacerlas en el servidor), que deja entrar al puerto 8085 solo desde redes privadas (10.x, 172.16-31.x, 192.168.x).
- Se deja de usar "Abrir al prender la PC" (ya no hace falta).

El token se guarda cifrado a nivel equipo (DPAPI de la máquina): lo puede leer cualquier programa de esa PC, pero copiado a otra no sirve. Para volver al modo normal: **Desactivar** en el mismo lugar.

**Cómo entran los demás**

- **Otras PCs:** `http://NOMBRE-DEL-SERVIDOR:8085`. Al pie del menú está **Descargar acceso directo** (un archivo `.url` que se copia al escritorio).
- **Celulares:** el QR de Configuración. Después, en Chrome: menú ⋮ > **Agregar a la pantalla principal**, y queda un ícono como el de una app. Usa la IP del servidor, así que conviene reservarle una IP fija en el router.

## App de Android

`android/` es una app chica (Java, sin librerías) que abre las páginas de la Herramienta que sirve la PC de la oficina, en pantalla completa y con su ícono. No guarda datos propios: el celular tiene que estar en el WiFi de la oficina y la PC, prendida (conviene el modo servidor).

- **Primera vez:** pide la dirección de la PC (`192.168.0.20:8085`) o la busca sola en el WiFi («Buscar la PC en la red»). Si la PC cambia de dirección, aparece el aviso de que no conecta, con la misma búsqueda; también se puede cambiar manteniendo apretado el ícono y eligiendo «Cambiar PC».
- **Lo que suma a las páginas** (`Puente.java`, sin cambiarlas): «Exportar a Excel» y las planillas se guardan en Descargas › Herramienta Sianco y se abren; «Imprimir» usa la impresión de Android (para la Zebra hace falta su servicio de impresión); compartir links va directo a WhatsApp o mail; copiar funciona aunque la página sea http; el escáner abre la cámara.
- **Cómo se genera:** `.github/workflows/app-android.yml` arma el APK cuando cambia algo en `android/` y lo publica como Release `android-N`. No es el release *latest*, que sigue siendo el de la PC. Para que el APK salga firmado y se publique, el repositorio necesita los secretos `ANDROID_FIRMA_JKS` (la clave `.jks` en base64) y `ANDROID_FIRMA_CLAVE`. **Siempre la misma clave:** si se pierde, los celulares tienen que desinstalar la app para poner la nueva.
- **Instalar:** abrir el Release desde el celular, bajar `HerramientaSianco.apk` y tocarlo (Android pide permitir «instalar apps desconocidas» la primera vez).

## Actualizaciones automáticas

El programa se actualiza solo. Cada 15 minutos consulta los Releases de este repositorio (o en el momento, con **Buscar actualizaciones** en Configuración) y, si hay una versión nueva:

1. Descarga `HerramientaTango-app.zip` (solo el código, unos cientos de KB) y verifica su SHA-256 contra `HerramientaTango-app.zip.sha256`. Si no coincide, no instala nada.
2. Lo descomprime aparte, comprueba que esté completo y cambia la carpeta `app` por la nueva (la anterior queda como `app.old` hasta el próximo arranque). Si algo falla, vuelve todo como estaba.
3. Se reinicia solo. El corte dura unos segundos y las pantallas se recargan solas.

`config.ini`, `token.dat` y el Python embebido no se tocan. En `config.ini`, sección `[actualizaciones]`: `automatica = no` hace que solo avise, y `cada_minutos` cambia la frecuencia. La PC necesita salida a internet hacia github.com.

Ojo: cualquiera con permiso de escritura en este repositorio puede publicar una versión que la PC de la oficina va a instalar sola. Conviene tener activada la verificación en dos pasos en las cuentas de GitHub que tienen acceso.

## Copias de seguridad

Lo que se carga en la Herramienta (recuentos, ajustes, costos, mezclas, vínculos de remitos, faltantes, historial,
registro de precios, opciones y la plantilla de Ajustes) vive en archivos de la carpeta del programa del servidor.
La Herramienta del servidor arma una vez por día un `.zip` con esos archivos en `copias`, dentro de la carpeta del programa, y guarda
las últimas 30 (`copias.py`). En Configuración: Ajustes > **Copias de seguridad** muestra la última y tiene **Hacer copia ahora**;
**Copia en otra carpeta** suma una segunda copia en otro disco, en una carpeta de OneDrive o Google Drive que se sincronice
con la nube, o en una carpeta de la red. En modo servidor el programa corre como SYSTEM: las unidades de red con letra
(Z:) o la unidad G: de Google Drive no existen para esa cuenta, hay que poner la ruta completa. No se copia `token.dat`.
Para volver a una copia: cerrar la Herramienta, descomprimir el `.zip` en la carpeta del programa y abrirla.

## Si algo falla

| Lo que se ve | Qué hacer |
|---|---|
| Configuración dice "Tango rechazó el token" | Generá un token nuevo en Tango (Desarrollador > Generar > Aceptar) y cargalo en Ajustes > Servidor y token. |
| Configuración dice "Sin conexión con Tango" | Revisá que el servidor de Tango esté prendido y la dirección en Ajustes > Servidor y token. |
| "Esta PC no encuentra la computadora …" o `getaddrinfo failed` | Windows no resuelve el nombre del servidor de Tango. La Herramienta reintenta sola con la última IP que anduvo (o con `127.0.0.1` si Tango está en la misma PC). Si nunca llegó a conectarse, cargá la IP en lugar del nombre en Ajustes > Servidor y token (por ejemplo `http://192.168.0.10:17000`) y reservale esa IP fija en el router. |
| El celular no abre la página | El celular tiene que estar en el Wi-Fi de la oficina. Revisá el permiso del firewall. Si Configuración muestra otras direcciones, probá con esas. |
| Aviso "el puerto 8085 está ocupado" | Otro programa usa ese puerto: cambiá `puerto` en `config.ini`. |
| El antivirus bloquea algo | Agregá la carpeta del programa (`C:\HerramientaSianco`, o `C:\HerramientaTango` en las instalaciones viejas) como excepción en el antivirus. |
| Algo no funciona y no se ve por qué | Mirá `herramienta_tango.log` en la carpeta del programa. |

## Modificar listas de precios

Cualquier equipo de la red de la oficina puede modificar: no hay claves (quien llega a la red ya llega a Tango,
y la Herramienta no sale a internet). La primera vez que alguien modifica desde un equipo, la página le pregunta
el nombre y el equipo lo recuerda; el registro guarda ese nombre y la IP.

Cómo guarda Tango los precios (verificado el 17/11/2026 con una lista de prueba):

- Lista: tabla GVA10, proceso 984.
- Artículo en una lista: GVA17, proceso 20091, con el **precio de lista**.
- **Precio especial por cliente**: GVA13, que viaja adentro del renglón de GVA17 (campo `GVA13`) y se graba con el mismo `Update`.
  Las listas de cliente (SCIPIO, TECSPRAY...) tienen el precio de lista en 0 y el precio real como precio especial del cliente;
  el editor respeta eso: en esas listas cambia y agrega precios especiales del cliente.
- La consulta «Precios vigentes a una fecha» (12742) lee un historial y no refleja lo que se carga por la API: no se usa para editar.

Cada cambio se verifica volviendo a leer el registro y queda en `cambios_precios.jsonl` (quién, cuándo, antes y después;
al eliminar una lista, también todo su contenido). No se puede eliminar una lista que un cliente tiene asignada en Tango.
Una lista nueva hay que asignársela al cliente en su ficha en Tango.

## Límites actuales

- Stock por partida muestra solo artículos que llevan partidas.
- Lo único que escribe en Tango es el editor de listas de precios (ver abajo).
- Funciona solo dentro de la red de la oficina, a propósito: el token de Tango viaja sin cifrar y la API propia no pide clave.

## Desarrollo

```
python -m unittest discover -s tests      # pruebas
python HerramientaTango.pyw               # correrlo desde el código (abre la Herramienta)
python HerramientaTango.pyw --demo        # con datos inventados, sin Tango ni base (http://127.0.0.1:8086)
```

Solo usa la librería estándar de Python 3.10 o superior.
