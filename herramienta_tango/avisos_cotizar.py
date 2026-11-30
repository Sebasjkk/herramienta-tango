"""
Aviso de cotizaciones para cargar, en la PC de quien las carga en Tango (Gus).

Las cotizaciones de Cotizar se guardan en la Herramienta del servidor. Chrome no deja mostrar
notificaciones desde http://SERVIDOR:8085 (no es un sitio seguro), asi que el aviso lo da la
Herramienta instalada en la PC de Gus: cada 30 segundos le pregunta al servidor si hay
cotizaciones nuevas y, por cada una, muestra una notificacion de Windows. Al tocarla se abre la
cotizacion en http://127.0.0.1:<puerto>/cotizar (la Herramienta de esa PC le reenvia todo al
servidor, y desde 127.0.0.1 el navegador deja copiar al portapapeles).

Se activa en el panel de esa PC (Ajustes > Avisarme de cotizaciones para cargar) y queda en
config.ini, seccion [avisos]. No corre como servicio (no hay pantalla) ni en el servidor.
"""

from __future__ import annotations

import base64
import json
import logging
import subprocess
import threading
import urllib.error
import urllib.request
from xml.sax.saxutils import escape, quoteattr

from . import config, sistema

log = logging.getLogger(__name__)

CADA_SEGUNDOS = 30
APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
MAX_AVISADAS = 300


def _ruta_avisadas():
    return config.CARPETA / "avisos_cotizar.json"


def _plata(n) -> str:
    """1228.4 -> '1.228,40'"""
    try:
        return f"{float(n):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (TypeError, ValueError):
        return ""


def texto_aviso(s: dict) -> tuple[str, str]:
    n = s.get("renglones") or 0
    titulo = f"Cotización para cargar · {s.get('cliente', '')}"
    texto = f"{n} artículo{'s' if n != 1 else ''} · USD {_plata(s.get('total'))}"
    if s.get("quien"):
        texto += f" · pedida por {s['quien']}"
    return titulo, texto


def script_notificacion(titulo: str, texto: str, url: str) -> str:
    """PowerShell que muestra una notificacion de Windows 10/11 (al tocarla abre la url)."""
    xml = (f'<toast activationType="protocol" launch={quoteattr(url)} duration="long">'
           f'<visual><binding template="ToastGeneric"><text>{escape(titulo)}</text><text>{escape(texto)}</text></binding></visual>'
           f'<actions><action content="Abrir" activationType="protocol" arguments={quoteattr(url)}/></actions>'
           f'<audio src="ms-winsoundevent:Notification.Reminder"/></toast>')
    b64 = base64.b64encode(xml.encode("utf-8")).decode("ascii")
    return ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null;"
            "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null;"
            f"$t = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64}'));"
            "$x = New-Object Windows.Data.Xml.Dom.XmlDocument; $x.LoadXml($t);"
            f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{APP_ID}')"
            ".Show([Windows.UI.Notifications.ToastNotification]::new($x))")


def notificar(titulo: str, texto: str, url: str) -> None:
    """Notificacion de Windows; si no se puede, la ventana de aviso de siempre (sin trabar el hilo)."""
    if not sistema.es_windows():
        log.info(f"Aviso: {titulo} - {texto}")
        return
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-Command", script_notificacion(titulo, texto, url)],
                           capture_output=True, text=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode == 0:
            return
        log.warning(f"Aviso de cotizaciones: la notificación falló ({(r.stderr or '').strip()[:300]})")
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning(f"Aviso de cotizaciones: la notificación falló ({e})")
    threading.Thread(target=sistema.aviso, args=(titulo, f"{texto}\n\nAbrí la Herramienta > Cotizar.", False),
                     daemon=True).start()


class AvisosCotizar:
    def __init__(self, puerto_local: int, notificar_fn=notificar, ruta=None):
        self._puerto_local = puerto_local
        self._notificar = notificar_fn
        self._ruta = ruta or _ruta_avisadas()
        self._parar = threading.Event()
        self._hilo: threading.Thread | None = None
        self.ultimo_error: str | None = None

    # -------------------------------------------------------------- avisadas
    def _avisadas(self) -> list[int] | None:
        try:
            return json.loads(self._ruta.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return None

    def _guardar(self, ids: list[int]) -> None:
        try:
            self._ruta.write_text(json.dumps(ids[-MAX_AVISADAS:]), encoding="utf-8")
        except OSError:
            pass

    # -------------------------------------------------------------- servidor
    def _servidor(self) -> tuple[str, int] | None:
        from . import base_tango
        return base_tango._servidor_tango()

    def _pendientes(self) -> list[dict]:
        destino = self._servidor()
        if not destino:
            raise OSError("No sé cuál es el servidor de Tango.")
        url = f"http://{destino[0]}:{destino[1]}/api/cotizar/pendientes"
        with urllib.request.urlopen(url, timeout=15) as r:
            datos = json.loads(r.read().decode("utf-8"))
        if not datos.get("ok"):
            raise OSError(datos.get("error") or "El servidor no respondió bien.")
        return datos["datos"]["solicitudes"]

    def url(self, id_solicitud: int | None = None) -> str:
        base = f"http://127.0.0.1:{self._puerto_local}/cotizar"
        return f"{base}?ver={id_solicitud}" if id_solicitud else base + "?vista=cargar"

    # -------------------------------------------------------------- revisar
    def revisar(self) -> list[dict]:
        """Avisa de las cotizaciones nuevas para cargar. Devuelve de cuales aviso."""
        pend = [s for s in self._pendientes() if s.get("estado") == "enviada"]
        avisadas = self._avisadas()
        primera_vez = avisadas is None
        avisadas = avisadas or []
        nuevas = [s for s in pend if s["id"] not in avisadas]
        if not nuevas:
            return []
        if primera_vez and len(nuevas) > 1:
            # recien activado: un solo aviso con todas las que ya estaban
            self._notificar(f"Hay {len(nuevas)} cotizaciones para cargar",
                            ", ".join(s.get("cliente", "") for s in nuevas[:4]) + ("…" if len(nuevas) > 4 else ""),
                            self.url())
        else:
            for s in nuevas[:5]:
                titulo, texto = texto_aviso(s)
                self._notificar(titulo, texto, self.url(s["id"]))
            if len(nuevas) > 5:
                self._notificar(f"Y {len(nuevas) - 5} cotizaciones más para cargar", "", self.url())
        self._guardar(avisadas + [s["id"] for s in nuevas])
        return nuevas

    def probar(self) -> None:
        self._notificar("Cotización para cargar · CLIENTE DE PRUEBA",
                        "Así llega el aviso cuando Fran manda una cotización. Tocalo para abrir Cotizar.", self.url())

    def iniciar(self) -> None:
        if self._hilo and self._hilo.is_alive():
            return
        self._parar.clear()

        def ciclo():
            self._parar.wait(15)
            while not self._parar.is_set():
                try:
                    self.revisar()
                    if self.ultimo_error:
                        log.info("Aviso de cotizaciones: el servidor volvió a responder")
                    self.ultimo_error = None
                except (OSError, urllib.error.URLError, ValueError, KeyError) as e:
                    if str(e) != self.ultimo_error:
                        log.warning(f"Aviso de cotizaciones: no se pudo preguntar al servidor ({e})")
                    self.ultimo_error = str(e)
                except Exception as e:                    # nunca tirar abajo el hilo
                    log.warning(f"Aviso de cotizaciones: {e}")
                self._parar.wait(CADA_SEGUNDOS)
        self._hilo = threading.Thread(target=ciclo, name="avisos-cotizar", daemon=True)
        self._hilo.start()
        log.info("Aviso de cotizaciones activado")

    def detener(self) -> None:
        self._parar.set()
