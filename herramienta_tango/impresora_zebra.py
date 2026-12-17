"""Estado de la Zebra de etiquetas (ZD230 por USB) de esta PC.

Dos fuentes, las dos solo de lectura (no imprimen nada):
- la cola de Windows (EnumPrinters): si esta instalada, en pausa / sin conexion, trabajos esperando;
- la impresora misma: se le manda ~HS por su interfaz USB y contesta su estado (sin etiquetas,
  en pausa, tapa abierta, sin ribbon, temperatura, etiquetas pendientes).

Mientras hay trabajos en la cola no se le pregunta a la impresora (para no meterse con lo que
esta imprimiendo): se informa la cola y lo ultimo que dijo la impresora.
"""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from ctypes import wintypes

log = logging.getLogger(__name__)

ZEBRA_VID = "vid_0a5f"
GUID_USBPRINT = "{28d78fad-5a12-11d1-ae5b-0000f803a8c2}"
DPMM = 8                      # 203 dpi = 8 puntos por mm
CACHE_S = 3.0                 # no preguntarle a la impresora mas de una vez cada 3 s
ESPERA_S = 2.5                # cuanto se espera la respuesta de ~HS
VIGENCIA_S = 60               # lo que dijo la impresora vale, mientras imprime, hasta 1 minuto

_lock = threading.Lock()
_ultimo: dict | None = None
_ultimo_momento = 0.0
_ultima_impresora: dict | None = None     # lo ultimo que contesto la impresora (con su hora)


# --- Cola de Windows -------------------------------------------------------------------------

class _PRINTER_INFO_2(ctypes.Structure):
    _fields_ = [(n, wintypes.LPWSTR) for n in ("pServerName", "pPrinterName", "pShareName", "pPortName",
                                                "pDriverName", "pComment", "pLocation")] + [
        ("pDevMode", ctypes.c_void_p), ("pSepFile", wintypes.LPWSTR), ("pPrintProcessor", wintypes.LPWSTR),
        ("pDatatype", wintypes.LPWSTR), ("pParameters", wintypes.LPWSTR), ("pSecurityDescriptor", ctypes.c_void_p),
        ("Attributes", wintypes.DWORD), ("Priority", wintypes.DWORD), ("DefaultPriority", wintypes.DWORD),
        ("StartTime", wintypes.DWORD), ("UntilTime", wintypes.DWORD), ("Status", wintypes.DWORD),
        ("cJobs", wintypes.DWORD), ("AveragePPM", wintypes.DWORD)]


# Bits de PRINTER_INFO_2.Status que importan
_ESTADOS_COLA = [
    (0x00000001, "La cola de Windows está en pausa"),
    (0x00000002, "La impresora tiene un error"),
    (0x00000008, "Se trabó el papel"),
    (0x00000010, "Sin papel"),
    (0x00000080, "Sin conexión"),
    (0x00000800, "Sin conexión"),
    (0x00002000, "La impresora no responde"),
    (0x00040000, "Sin ribbon o etiquetas"),
    (0x00080000, "Necesita atención"),
    (0x00400000, "La tapa está abierta"),
]
_ATTR_OFFLINE = 0x00000400


def _colas_zebra() -> list[dict]:
    w = ctypes.WinDLL("winspool.drv", use_last_error=True)
    necesario, cuantas = wintypes.DWORD(), wintypes.DWORD()
    flags = 0x2 | 0x4             # PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS
    w.EnumPrintersW(flags, None, 2, None, 0, ctypes.byref(necesario), ctypes.byref(cuantas))
    if not necesario.value:
        return []
    buf = ctypes.create_string_buffer(necesario.value)
    if not w.EnumPrintersW(flags, None, 2, buf, necesario, ctypes.byref(necesario), ctypes.byref(cuantas)):
        return []
    infos = ctypes.cast(buf, ctypes.POINTER(_PRINTER_INFO_2))
    colas = []
    for i in range(cuantas.value):
        p = infos[i]
        nombre, driver = p.pPrinterName or "", p.pDriverName or ""
        if "zdesigner" not in (nombre + driver).lower() and "zebra" not in (nombre + driver).lower():
            continue
        avisos = [t for bit, t in _ESTADOS_COLA if p.Status & bit]
        if p.Attributes & _ATTR_OFFLINE and "Sin conexión" not in avisos:
            avisos.append("Sin conexión")
        colas.append({"nombre": nombre, "puerto": p.pPortName or "", "trabajos": int(p.cJobs),
                      "avisos": list(dict.fromkeys(avisos))})
    return colas


class _JOB_INFO_1(ctypes.Structure):
    _fields_ = [("JobId", wintypes.DWORD)] + [(n, wintypes.LPWSTR) for n in (
        "pPrinterName", "pMachineName", "pUserName", "pDocument", "pDatatype", "pStatus")] + [
        ("Status", wintypes.DWORD), ("Priority", wintypes.DWORD), ("Position", wintypes.DWORD),
        ("TotalPages", wintypes.DWORD), ("PagesPrinted", wintypes.DWORD), ("Submitted", wintypes.WORD * 8)]


_JOB_BORRANDO = 0x00000004


def _trabajos(impresora: str) -> tuple[int, int]:
    """(activos, trabados): los que se estan borrando ya no mandan nada; quedan hasta reiniciar la cola."""
    w = ctypes.WinDLL("winspool.drv", use_last_error=True)
    h = wintypes.HANDLE()
    if not w.OpenPrinterW(impresora, ctypes.byref(h), None):
        return 0, 0
    try:
        necesario, cuantos = wintypes.DWORD(), wintypes.DWORD()
        w.EnumJobsW(h, 0, 50, 1, None, 0, ctypes.byref(necesario), ctypes.byref(cuantos))
        if not necesario.value:
            return 0, 0
        buf = ctypes.create_string_buffer(necesario.value)
        if not w.EnumJobsW(h, 0, 50, 1, buf, necesario, ctypes.byref(necesario), ctypes.byref(cuantos)):
            return 0, 0
        jobs = ctypes.cast(buf, ctypes.POINTER(_JOB_INFO_1))
        trabados = sum(1 for i in range(cuantos.value) if jobs[i].Status & _JOB_BORRANDO)
        return cuantos.value - trabados, trabados
    finally:
        w.ClosePrinter(h)


def _elegir_cola(colas: list[dict]) -> dict | None:
    """La de etiquetas: la ZD230 si esta; si no, la primera Zebra."""
    for c in colas:
        if "zd230" in c["nombre"].lower():
            return c
    return colas[0] if colas else None


# --- La impresora por USB (~HS) ------------------------------------------------------------

class _SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("InterfaceClassGuid", ctypes.c_byte * 16),
                ("Flags", wintypes.DWORD), ("Reserved", ctypes.c_void_p)]


def _rutas_usb() -> list[str]:
    sa = ctypes.WinDLL("setupapi.dll", use_last_error=True)
    sa.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    sa.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
    sa.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                                               ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA)]
    sa.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA),
                                                    ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                                    ctypes.c_void_p]
    sa.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    guid = ctypes.create_string_buffer(16)
    ctypes.oledll.ole32.CLSIDFromString(GUID_USBPRINT, guid)
    h = sa.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, 0x12)      # DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
    if not h or h == ctypes.c_void_p(-1).value:
        return []
    rutas = []
    try:
        i = 0
        while True:
            di = _SP_DEVICE_INTERFACE_DATA()
            di.cbSize = ctypes.sizeof(di)
            if not sa.SetupDiEnumDeviceInterfaces(h, None, ctypes.byref(guid), i, ctypes.byref(di)):
                break
            i += 1
            req = wintypes.DWORD()
            sa.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(di), None, 0, ctypes.byref(req), None)
            det = ctypes.create_string_buffer(req.value)
            ctypes.memmove(det, ctypes.byref(wintypes.DWORD(8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6)), 4)
            if sa.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(di), det, req, None, None):
                ruta = ctypes.wstring_at(ctypes.addressof(det) + 4)
                if ZEBRA_VID in ruta.lower():
                    rutas.append(ruta)
    finally:
        sa.SetupDiDestroyDeviceInfoList(h)
    return rutas


class _OVERLAPPED(ctypes.Structure):
    _fields_ = [("Internal", ctypes.c_void_p), ("InternalHigh", ctypes.c_void_p),
                ("Offset", wintypes.DWORD), ("OffsetHigh", wintypes.DWORD), ("hEvent", ctypes.c_void_p)]


_ERROR_IO_PENDING = 997
_WAIT_OBJECT_0 = 0


def _kernel32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                              wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    k.CreateEventW.restype = ctypes.c_void_p
    k.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    k.WriteFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                            ctypes.POINTER(_OVERLAPPED)]
    k.ReadFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                           ctypes.POINTER(_OVERLAPPED)]
    k.GetOverlappedResult.argtypes = [ctypes.c_void_p, ctypes.POINTER(_OVERLAPPED), ctypes.POINTER(wintypes.DWORD),
                                      wintypes.BOOL]
    k.WaitForSingleObject.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    k.WaitForSingleObject.restype = wintypes.DWORD
    k.CancelIoEx.argtypes = [ctypes.c_void_p, ctypes.POINTER(_OVERLAPPED)]
    k.ResetEvent.argtypes = [ctypes.c_void_p]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    return k


def _io(k, h, ev, leer: bool, buf, n: int, ms: int) -> int:
    """Una lectura o escritura asincronica con tiempo limite: si vence, se cancela (nunca queda colgada)."""
    ov = _OVERLAPPED()
    ov.hEvent = ev
    k.ResetEvent(ev)
    hechos = wintypes.DWORD()
    ok = (k.ReadFile if leer else k.WriteFile)(h, buf, n, ctypes.byref(hechos), ctypes.byref(ov))
    if not ok:
        err = ctypes.get_last_error()
        if err != _ERROR_IO_PENDING:
            raise OSError(f"error {err} al {'leer' if leer else 'escribir'} el USB")
        if k.WaitForSingleObject(ev, ms) != _WAIT_OBJECT_0:
            k.CancelIoEx(h, ctypes.byref(ov))
        k.GetOverlappedResult(h, ctypes.byref(ov), ctypes.byref(hechos), True)   # espera la cancelacion
    return hechos.value


def _preguntar_hs(ruta: str) -> str:
    k = _kernel32()
    # leer/escribir, compartido, OPEN_EXISTING, FILE_FLAG_OVERLAPPED
    h = k.CreateFileW(ruta, 0xC0000000, 3, None, 3, 0x40000000, None)
    if h is None or h == ctypes.c_void_p(-1).value:
        raise OSError(f"no se pudo abrir el USB (error {ctypes.get_last_error()})")
    ev = k.CreateEventW(None, True, False, None)
    try:
        buf = ctypes.create_string_buffer(512)
        # tirar lo que haya quedado de una consulta anterior, para no mezclar respuestas
        for _ in range(5):
            if not _io(k, h, ev, True, buf, 512, 80):
                break
        q = b"~HS"
        if _io(k, h, ev, False, q, len(q), 1500) != len(q):
            raise OSError("no se pudo mandar la consulta")
        resp = b""
        fin = time.monotonic() + ESPERA_S
        while resp.count(b"\x03") < 3:
            falta = int((fin - time.monotonic()) * 1000)
            if falta <= 0:
                break
            # el USB a veces trae ceros de relleno antes de la respuesta
            resp += buf.raw[:_io(k, h, ev, True, buf, 512, falta)].replace(b"\x00", b"")
        return resp.decode("ascii", "replace")
    finally:
        k.CloseHandle(ev)
        k.CloseHandle(h)


def _interpretar_hs(texto: str) -> dict:
    """~HS devuelve 3 renglones entre STX/ETX (manual de programacion ZPL)."""
    partes = [p.split("\x03")[0].strip() for p in texto.split("\x02")[1:]]
    if len(partes) < 2:
        raise ValueError("respuesta incompleta")
    a, b = partes[0].split(","), partes[1].split(",")
    sin_etiquetas, pausa = a[1] == "1", a[2] == "1"
    largo_mm = round(int(a[3]) / DPMM) if a[3].isdigit() else None
    buffer_lleno, sub_temp, sobre_temp = a[5] == "1", a[10] == "1", a[11] == "1"
    cabezal_abierto, sin_ribbon, transferencia = b[2] == "1", b[3] == "1", b[4] == "1"
    pendientes = int(b[8]) if len(b) > 8 and b[8].isdigit() else 0
    avisos = []
    if cabezal_abierto:
        avisos.append("La tapa está abierta")
    if sin_etiquetas:
        avisos.append("Sin etiquetas")
    if sin_ribbon and transferencia:
        avisos.append("Sin ribbon")
    if sobre_temp:
        avisos.append("El cabezal está muy caliente")
    if sub_temp:
        avisos.append("El cabezal está frío")
    if buffer_lleno:
        avisos.append("Memoria llena")
    if pausa:
        avisos.append("En pausa: apretá FEED")
    return {"pausa": pausa, "sin_etiquetas": sin_etiquetas, "tapa_abierta": cabezal_abierto,
            "sin_ribbon": sin_ribbon and transferencia, "largo_mm": largo_mm, "pendientes": pendientes,
            "avisos": avisos}


def _consultar_impresora(rutas: list[str]) -> dict:
    """~HS con tiempo limite (lecturas asincronicas que se cancelan): nunca se cuelga."""
    try:
        return {**_interpretar_hs(_preguntar_hs(rutas[0])), "momento": time.time()}
    except (OSError, ValueError, IndexError) as e:
        raise OSError(str(e) or "la impresora no contestó") from None


# --- Estado final --------------------------------------------------------------------------

def estado() -> dict:
    """{"estado": lista|imprimiendo|atencion|desconectada|sin_instalar, "texto", "avisos", ...}"""
    global _ultimo, _ultimo_momento, _ultima_impresora
    if sys.platform != "win32":
        return {"estado": "sin_instalar", "texto": "Solo en Windows", "avisos": []}
    with _lock:
        if _ultimo and time.time() - _ultimo_momento < CACHE_S:
            return _ultimo
        try:
            cola = _elegir_cola(_colas_zebra())
        except Exception as e:           # noqa: BLE001
            log.warning(f"Zebra: no se pudo leer la cola: {e}")
            cola = None
        try:
            rutas = _rutas_usb()
        except Exception as e:           # noqa: BLE001
            log.warning(f"Zebra: no se pudo buscar el USB: {e}")
            rutas = []

        trabados = 0
        if cola and cola["trabajos"]:
            try:
                cola["trabajos"], trabados = _trabajos(cola["nombre"])
            except Exception as e:       # noqa: BLE001
                log.warning(f"Zebra: no se pudieron leer los trabajos: {e}")
            if trabados:
                cola["avisos"].append("Hay un trabajo trabado en la cola (se va al reiniciar la PC)")
        r: dict = {"impresora": cola["nombre"] if cola else None, "trabajos": cola["trabajos"] if cola else 0,
                   "conectada": bool(rutas), "avisos": [], "consultada": None}
        if not cola and not rutas:
            r.update(estado="sin_instalar", texto="No hay una Zebra instalada en esta PC")
        elif not rutas:
            r.update(estado="desconectada", texto="Zebra desconectada o apagada",
                     avisos=["Revisá el cable USB y que esté prendida"])
        else:
            imp = None
            if r["trabajos"] == 0:
                try:
                    imp = _ultima_impresora = _consultar_impresora(rutas)
                except OSError as e:
                    log.info(f"Zebra: ~HS sin respuesta: {e}")
            elif _ultima_impresora and time.time() - _ultima_impresora["momento"] < VIGENCIA_S:
                # imprimiendo: no se le pregunta; vale lo ultimo que dijo, si es reciente
                imp = _ultima_impresora
            avisos = list(dict.fromkeys((imp["avisos"] if imp else []) + (cola["avisos"] if cola else [])))
            # "sin conexion" de la cola no vale si la impresora contesto recien
            if imp and imp.get("momento", 0) > time.time() - 10:
                avisos = [a for a in avisos if a not in ("Sin conexión", "La impresora no responde")]
            r["avisos"] = avisos
            if imp:
                r["largo_mm"] = imp.get("largo_mm")
                r["consultada"] = imp.get("momento")
            if avisos:
                r.update(estado="atencion", texto=avisos[0])
            elif r["trabajos"]:
                r.update(estado="imprimiendo",
                         texto=f"Imprimiendo ({r['trabajos']} {'trabajo' if r['trabajos'] == 1 else 'trabajos'} en cola)")
            elif imp is None:
                r.update(estado="atencion", texto="La Zebra no contesta", avisos=["Probá apagarla y prenderla"])
            else:
                r.update(estado="lista", texto="Lista para imprimir")
        _ultimo, _ultimo_momento = r, time.time()
        return r
