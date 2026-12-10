"""
Copias de seguridad de los datos de la Herramienta.

Lo que se carga en la Herramienta (recuentos, ajustes de stock, costos, mezclas, vinculos de remitos,
faltantes, historial, registro de cambios de precios, opciones, la plantilla de Ajustes...) vive en
archivos de la carpeta del programa del servidor de Tango. Si se rompe el disco, se pierde.

Una vez por dia (y cuando se pide desde el panel) se arma un .zip con esos archivos:
  - en la carpeta "copias" de la carpeta del programa (C:\\HerramientaTango\\copias), y
  - si esta configurada, tambien en OTRA carpeta: otro disco, una carpeta de OneDrive o de
    Google Drive (la que sincroniza con la nube) o una carpeta compartida de la red.
Se guardan las ultimas N de cada lado (30 por defecto) y se borran las mas viejas.

No se copia token.dat (esta cifrado para esta PC: en otra no sirve) ni el log.
Para volver atras se descomprime el .zip en la carpeta del programa, con la Herramienta cerrada.

Ojo en modo servidor: el programa corre con la cuenta SYSTEM. Una carpeta de OneDrive o de otro disco
de la PC anda; una unidad de red con letra (Z:) o la unidad G: de Google Drive no existen para SYSTEM:
hay que usar la ruta completa (\\\\SERVIDOR\\carpeta o C:\\Users\\...\\OneDrive\\...).
"""

from __future__ import annotations

import json
import logging
import shutil
import threading
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from . import config

log = logging.getLogger("herramienta_tango")

PREFIJO = "Herramienta Sianco "
PATRONES = ("*.json", "*.jsonl", "*.xlsx", "config.ini")
EXCLUIR = {"token.dat", "dhl.dat"}
CADA_HORAS = 24
REVISAR_CADA_SEGUNDOS = 3600
ESPERA_INICIAL_SEGUNDOS = 120


class CopiaInvalida(ValueError):
    pass


def carpeta_copias() -> Path:
    return config.CARPETA / "copias"


def archivos_de_datos(carpeta: Path) -> list[Path]:
    """Los archivos que se copian: los datos de la Herramienta en la carpeta del programa (sin subcarpetas)."""
    vistos: dict[str, Path] = {}
    for patron in PATRONES:
        for p in carpeta.glob(patron):
            if p.is_file() and p.name not in EXCLUIR and not p.name.endswith(".tmp"):
                vistos[p.name] = p
    return sorted(vistos.values(), key=lambda p: p.name.lower())


def _copias_en(carpeta: Path) -> list[Path]:
    if not carpeta.is_dir():
        return []
    return sorted((p for p in carpeta.glob(PREFIJO + "*.zip") if p.is_file()), key=lambda p: p.name)


def _podar(carpeta: Path, guardar: int) -> int:
    viejas = _copias_en(carpeta)[:-guardar] if guardar > 0 else []
    for p in viejas:
        try:
            p.unlink()
        except OSError as e:
            log.warning(f"Copias: no se pudo borrar la copia vieja {p}: {e}")
    return len(viejas)


def validar_carpeta(texto: str) -> str:
    """'' = sin otra carpeta. Si no, tiene que ser una ruta completa donde se pueda escribir."""
    t = " ".join(str(texto or "").split()).strip().strip('"')
    if not t:
        return ""
    p = Path(t)
    if not (p.is_absolute() or t.startswith("\\\\")):
        raise CopiaInvalida("Escribí la ruta completa de la carpeta (por ejemplo D:\\Copias o \\\\SERVIDOR\\Copias).")
    if p.resolve() == carpeta_copias().resolve() or p.resolve() == config.CARPETA.resolve():
        raise CopiaInvalida("Elegí una carpeta distinta de la del programa: la idea es tener la copia en otro lado.")
    try:
        p.mkdir(parents=True, exist_ok=True)
        prueba = p / ".prueba-herramienta"
        prueba.write_text("ok", encoding="utf-8")
        prueba.unlink()
    except OSError as e:
        raise CopiaInvalida(f"No se puede escribir en esa carpeta desde la Herramienta: {e}. "
                            "Si es una unidad de red con letra o la unidad de Google Drive, usá la ruta completa.") from None
    return t


class Copias:
    def __init__(self, carpeta_datos: Path | None = None, destino: Path | None = None,
                 otra_carpeta: str | None = None, guardar: int | None = None):
        self.carpeta_datos = carpeta_datos or config.CARPETA
        self.destino = destino or carpeta_copias()
        self._otra = otra_carpeta
        self._guardar = guardar
        self._lock = threading.Lock()
        self._parar = threading.Event()
        self.ultimo_error = ""

    # ---------------------------------------------------------------- configuracion
    def otra_carpeta(self) -> str:
        return config.copias()[0] if self._otra is None else self._otra

    def guardar(self) -> int:
        return config.copias()[1] if self._guardar is None else self._guardar

    def cambiar_otra_carpeta(self, texto: str) -> str:
        carpeta = validar_carpeta(texto)
        if self._otra is None:
            config.guardar_otra_carpeta_copias(carpeta)
        else:
            self._otra = carpeta
        return carpeta

    # ---------------------------------------------------------------- copia
    def hacer(self, motivo: str = "diaria", ahora: datetime | None = None) -> dict:
        ahora = ahora or datetime.now()
        with self._lock:
            archivos = archivos_de_datos(self.carpeta_datos)
            if not archivos:
                raise CopiaInvalida("No hay datos de la Herramienta para copiar todavía.")
            self.destino.mkdir(parents=True, exist_ok=True)
            nombre = f"{PREFIJO}{ahora:%Y-%m-%d %H-%M-%S}.zip"
            final = self.destino / nombre
            tmp = final.with_suffix(".tmp")
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                for p in archivos:
                    z.write(p, p.name)
                z.writestr("LEEME.txt", (
                    f"Copia de los datos de la Herramienta Sianco del {ahora:%d/%m/%Y %H:%M} ({motivo}).\r\n"
                    "Para volver a esta copia: cerrá la Herramienta, descomprimí estos archivos en la carpeta\r\n"
                    f"del programa ({config.CARPETA}) reemplazando los que están, y volvé a abrirla.\r\n"))
            tmp.replace(final)
            guardar = self.guardar()
            _podar(self.destino, guardar)
            resultado = {"nombre": nombre, "carpeta": str(self.destino), "archivos": len(archivos),
                         "bytes": final.stat().st_size, "fecha": ahora.isoformat(timespec="seconds"), "motivo": motivo,
                         "otra_carpeta": "", "error_otra": ""}
            otra = self.otra_carpeta()
            if otra:
                try:
                    Path(otra).mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(final, Path(otra) / nombre)
                    _podar(Path(otra), guardar)
                    resultado["otra_carpeta"] = otra
                except OSError as e:
                    resultado["error_otra"] = f"No se pudo copiar a {otra}: {e}"
                    log.warning(f"Copias: {resultado['error_otra']}")
            self._anotar(resultado)
            log.info(f"Copias: copia {motivo} {nombre} ({len(archivos)} archivos)"
                     + (f", también en {otra}" if resultado["otra_carpeta"] else ""))
            return resultado

    def _ruta_estado(self) -> Path:
        return self.destino / "ultima_copia.json"

    def _anotar(self, resultado: dict) -> None:
        try:
            self._ruta_estado().write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    def ultima(self) -> dict | None:
        try:
            return json.loads(self._ruta_estado().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def estado(self) -> dict:
        copias = _copias_en(self.destino)
        return {"carpeta": str(self.destino), "otra_carpeta": self.otra_carpeta(), "guardar": self.guardar(),
                "cantidad": len(copias), "ultima": self.ultima(), "error": self.ultimo_error,
                "archivos_de_datos": len(archivos_de_datos(self.carpeta_datos))}

    def toca(self, ahora: datetime | None = None) -> bool:
        """True si la ultima copia tiene mas de un dia (o no hay ninguna)."""
        ahora = ahora or datetime.now()
        u = self.ultima()
        try:
            hecha = datetime.fromisoformat(u["fecha"]) if u else None
        except (KeyError, TypeError, ValueError):
            hecha = None
        if hecha is None:
            copias = _copias_en(self.destino)
            hecha = datetime.fromtimestamp(copias[-1].stat().st_mtime) if copias else None
        return hecha is None or ahora - hecha >= timedelta(hours=CADA_HORAS) - timedelta(minutes=30)

    # ---------------------------------------------------------------- automatica
    def iniciar(self) -> None:
        def ciclo():
            if self._parar.wait(ESPERA_INICIAL_SEGUNDOS):
                return
            while True:
                try:
                    if self.toca():
                        self.hacer("diaria")
                    self.ultimo_error = ""
                except Exception as e:           # noqa: BLE001 - que una falla no corte las proximas
                    self.ultimo_error = f"{datetime.now():%d/%m %H:%M}: {e}"
                    log.exception("Copias: no se pudo hacer la copia diaria")
                if self._parar.wait(REVISAR_CADA_SEGUNDOS):
                    return
        threading.Thread(target=ciclo, name="copias", daemon=True).start()

    def detener(self) -> None:
        self._parar.set()


_registro: Copias | None = None
_registro_lock = threading.Lock()


def registro() -> Copias:
    global _registro
    with _registro_lock:
        if _registro is None:
            _registro = Copias()
        return _registro
