"""
Motor de consultas a la base SQL de Tango (solo lectura).

Cada consulta es un SELECT suelto: consultar(sql) devuelve las filas como lista de dicts.
Lo hace un programa chico en C# (recursos/consultas_sql.cs, ConsultasSql.exe) que queda
abierto y conectado: no abre ventana y no paga el arranque de PowerShell en cada consulta.
Si ese programa no esta (corriendo desde el codigo fuente) o no arranca (por ejemplo, si lo
bloquea el antivirus), se usa un PowerShell abierto que hace lo mismo, como antes.

Los dos hablan el mismo protocolo por stdin/stdout (ver consultas_sql.cs) y se tienen
varios abiertos a la vez: una consulta larga (valorizacion) no frena a las demas.

Errores:
  ErrorSQL          la consulta fallo (columna o tabla que no existe): quien consulta puede
                    probar otra, como hacian los try/catch del PowerShell.
  BaseNoDisponible  no hay conexion con la base, sin permiso, o la consulta tardo demasiado.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger("herramienta_tango")

SERVIDOR_SQL = os.environ.get("HERRAMIENTA_TANGO_SQL", "")       # vacio: se prueba solo (ver consultas_sql.cs)
INSTANCIA = os.environ.get("HERRAMIENTA_TANGO_INSTANCIA", "AXSQLEXPRESS")
BASE = os.environ.get("HERRAMIENTA_TANGO_BASE", "SIANCO_SA")
MAX_PROCESOS = 4
ESPERA_CONSULTA = 180          # segundos que puede tardar una consulta
NOMBRE_EXE = "ConsultasSql.exe"
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class BaseNoDisponible(Exception):
    pass


class ErrorSQL(Exception):
    pass


# ------------------------------------------------------------------ solo lectura
# Ademas de que el usuario de la base solo tiene permiso de lectura, se rechaza cualquier cosa
# que no sea un SELECT, mirando el SQL sin los textos entre comillas.
_PROHIBIDAS = re.compile(r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|EXEC|EXECUTE|GRANT|REVOKE|DENY|"
                         r"INTO|BACKUP|RESTORE|SHUTDOWN|DBCC|OPENROWSET|OPENQUERY|OPENDATASOURCE|BULK|WRITETEXT|UPDATETEXT)\b",
                         re.IGNORECASE)


def validar_lectura(sql: str) -> str:
    sql = (sql or "").strip()
    sin_textos = re.sub(r"'(?:[^']|'')*'", "''", sql)
    if not re.match(r"(SELECT|WITH)\b", sin_textos, re.IGNORECASE) or ";" in sin_textos \
            or _PROHIBIDAS.search(sin_textos) or "--" in sin_textos or "/*" in sin_textos:
        raise ValueError("Solo se permiten consultas de lectura (SELECT).")
    return sql


def error_de_conexion(detalle: str) -> BaseNoDisponible:
    detalle = " ".join((detalle or "").split())[:900]
    if any(t in detalle for t in ("Login failed", "Error de inicio de sesi", "Cannot open database", "No se puede abrir la base")):
        return BaseNoDisponible("La Herramienta no tiene permiso para leer la base de Tango. " + detalle)
    return BaseNoDisponible(f"No se pudo consultar la base de Tango: {detalle or 'sin respuesta'}")


# ------------------------------------------------------------------ los dos motores
_POWERSHELL = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
[Console]::InputEncoding = [Text.Encoding]::UTF8
$inst = '__INSTANCIA__'
$cands = New-Object System.Collections.Generic.List[string]
if ('__SERVIDOR__') { $cands.Add('__SERVIDOR__') }
$cands.Add("lpc:$env:COMPUTERNAME\$inst")
$cands.Add("$env:COMPUTERNAME\$inst")
$cands.Add("localhost\$inst")
try {
  $k = Get-ChildItem 'HKLM:\SOFTWARE\Microsoft\Microsoft SQL Server' -ErrorAction Stop |
       Where-Object { $_.PSChildName -like "MSSQL*.$inst" } | Select-Object -First 1
  if ($k) { $t = Get-ItemProperty (Join-Path $k.PSPath 'MSSQLServer\SuperSocketNetLib\Tcp\IPAll')
    $port = if ($t.TcpPort) { $t.TcpPort } else { $t.TcpDynamicPorts }
    if ($port) { $cands.Add("tcp:127.0.0.1,$port") } }
} catch {}
$cs = $null; $errores = @()
foreach ($srv in $cands) {
  $prueba = "Server=$srv;Database=__BASE__;Integrated Security=True;Connect Timeout=5;ApplicationIntent=ReadOnly"
  try { $cn = New-Object System.Data.SqlClient.SqlConnection($prueba); $cn.Open(); $cn.Close(); $cs = $prueba; break }
  catch { $m = if ($_.Exception.InnerException) { $_.Exception.InnerException.Message } else { $_.Exception.Message }
          $m = ($m -replace '\s+', ' '); if ($m.Length -gt 160) { $m = $m.Substring(0, 160) + '...' }
          $errores += "$srv -> $m" }
}
if (-not $cs) { [Console]::Out.WriteLine('###NOCONEXION###' + ($errores -join ' | ')); [Console]::Out.Flush(); exit 3 }
function Q($sql) {
  $t = New-Object System.Data.DataTable
  $a = New-Object System.Data.SqlClient.SqlDataAdapter($sql, $cs)
  $a.SelectCommand.CommandTimeout = __ESPERA__
  [void]$a.Fill($t)
  ,@($t.Rows | ForEach-Object { $r = $_; $o = [ordered]@{}
      foreach ($c in $t.Columns) { $v = $r[$c.ColumnName]
        if ($v -is [DBNull] -or $v -is [byte[]]) { $v = $null } elseif ($v -is [datetime]) { $v = $v.ToString('yyyy-MM-dd') } elseif ($v -is [string]) { $v = $v.Trim() }
        $o[$c.ColumnName] = $v }
      [pscustomobject]$o })
}
[Console]::Out.WriteLine('###LISTO###'); [Console]::Out.Flush()
while ($true) {
  $lineas = New-Object System.Collections.Generic.List[string]
  while ($true) { $l = [Console]::In.ReadLine(); if ($l -eq $null) { exit 0 }; if ($l -eq '###FIN###') { break }; $lineas.Add($l) }
  try { $sql = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String(($lineas -join '')))
        $filas = Q $sql
        $r = ConvertTo-Json -InputObject ([object[]]$filas) -Depth 3 -Compress
        [Console]::Out.WriteLine('###OK###' + ($r -replace '[\r\n]', ''))
  } catch { [Console]::Out.WriteLine('###ERR###' + ($_.Exception.Message -replace '\s+', ' ')) }
  [Console]::Out.Flush()
}
"""


def _carpeta_datos() -> Path:
    from . import config
    return config.CARPETA


def _exe_empaquetado() -> Path:
    from . import config
    return config.ruta_recurso("recursos/" + NOMBRE_EXE)


def _preparar_exe() -> Path | None:
    """El .exe viene en app\\recursos, pero se corre una copia fuera de app: un programa abierto
    adentro de app no dejaria al actualizador renombrar esa carpeta. La copia lleva el tamaño y la
    fecha en el nombre, asi cada version usa la suya; las viejas se borran cuando ya no estan en uso."""
    origen = _exe_empaquetado()
    if not origen.is_file():
        return None
    st = origen.stat()
    carpeta = _carpeta_datos() / "consultas"
    destino = carpeta / f"ConsultasSql-{st.st_size}-{int(st.st_mtime)}.exe"
    if not destino.is_file():
        carpeta.mkdir(parents=True, exist_ok=True)
        temporal = destino.with_suffix(f".{os.getpid()}.tmp")
        shutil.copyfile(origen, temporal)
        try:
            os.replace(temporal, destino)
        except OSError:
            temporal.unlink(missing_ok=True)
            if not destino.is_file():          # si no, otra copia del programa la dejo recien
                raise
    for viejo in carpeta.glob("ConsultasSql-*.exe"):
        if viejo != destino:
            try:
                viejo.unlink()
            except OSError:
                pass                    # lo esta usando otra copia del programa: queda para la proxima
    return destino


def _comando_csharp() -> tuple[list[str], str] | None:
    exe = _preparar_exe()
    if exe is None:
        return None
    return ([str(exe), "--servidor", SERVIDOR_SQL, "--instancia", INSTANCIA, "--base", BASE,
             "--espera", str(ESPERA_CONSULTA)], "csharp")


def _comando_powershell() -> tuple[list[str], str]:
    script = (_POWERSHELL.replace("__SERVIDOR__", SERVIDOR_SQL.replace("'", "''"))
              .replace("__INSTANCIA__", INSTANCIA.replace("'", "''")).replace("__BASE__", BASE)
              .replace("__ESPERA__", str(ESPERA_CONSULTA)))
    return (["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script], "powershell")


class _SinMotor(Exception):
    """El proceso no arranco o se cerro sin responder: probar con el otro motor."""


class _Proceso:
    """Un lector abierto (C# o PowerShell)."""

    def __init__(self, comando: list[str], tipo: str):
        self.tipo = tipo
        self._proc = subprocess.Popen(
            comando, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=SIN_VENTANA)
        self._salida: queue.Queue = queue.Queue()
        proc, salida = self._proc, self._salida

        def leer():
            try:
                for l in proc.stdout:
                    salida.put(l.rstrip("\r\n"))
            except (OSError, ValueError):
                pass
            salida.put(None)
        threading.Thread(target=leer, name=f"sql-{tipo}", daemon=True).start()
        while True:
            l = self._linea(60)
            if l is None:
                self.cerrar()
                raise _SinMotor(f"{tipo}: no respondió al arrancar")
            if l == "###LISTO###":
                return
            if l.startswith("###NOCONEXION###"):
                self.cerrar()
                raise error_de_conexion(l[16:])

    def vivo(self) -> bool:
        return self._proc.poll() is None

    def _linea(self, tiempo: float) -> str | None:
        try:
            return self._salida.get(timeout=tiempo)
        except queue.Empty:
            return None

    def cerrar(self) -> None:
        try:
            self._proc.kill()
            self._proc.wait(5)
        except (OSError, subprocess.SubprocessError):
            pass
        for f in (self._proc.stdin, self._proc.stdout):
            try:
                f.close()
            except (OSError, ValueError):
                pass

    def consultar(self, sql: str, tiempo: float) -> list[dict]:
        texto = base64.b64encode(sql.encode("utf-8")).decode("ascii") if self.tipo == "powershell" else sql
        try:
            self._proc.stdin.write(texto + "\n###FIN###\n")
            self._proc.stdin.flush()
        except (OSError, ValueError):
            self.cerrar()
            raise _SinMotor(f"{self.tipo}: se cerró")
        while True:
            l = self._linea(tiempo)
            if l is None:
                vivo = self.vivo()
                self.cerrar()
                if vivo:
                    raise BaseNoDisponible(f"La consulta a la base de Tango tardó más de {int(tiempo)} segundos.")
                raise _SinMotor(f"{self.tipo}: se cerró")
            if l.startswith("###OK###"):
                try:
                    filas = json.loads(l[8:] or "[]")
                except json.JSONDecodeError:
                    raise BaseNoDisponible("La base de Tango devolvió algo que no se pudo leer.") from None
                if isinstance(filas, dict):
                    filas = [filas]
                return [f for f in filas if isinstance(f, dict)] if isinstance(filas, list) else []
            if l.startswith("###ERR###"):
                raise ErrorSQL(l[9:].strip() or "La consulta falló.")


class _Motor:
    """Hasta MAX_PROCESOS lectores abiertos, que se arrancan a medida que hacen falta."""

    def __init__(self):
        self._libres: list[_Proceso] = []
        self._cantidad = 0
        self._cond = threading.Condition()
        self._csharp_roto_hasta = 0.0

    def _nuevo(self) -> _Proceso:
        forzar = os.environ.get("HERRAMIENTA_TANGO_SQL_MOTOR", "").lower()
        if forzar != "powershell" and time.time() >= self._csharp_roto_hasta:
            try:
                comando = _comando_csharp()
            except OSError as e:
                log.warning(f"Base de Tango: no se pudo preparar {NOMBRE_EXE} ({e}); se usa PowerShell.")
                comando = None
            if comando:
                try:
                    return _Proceso(*comando)
                except (OSError, _SinMotor) as e:
                    self._csharp_roto_hasta = time.time() + 600
                    log.warning(f"Base de Tango: {NOMBRE_EXE} no arrancó ({e}); se usa PowerShell por 10 minutos.")
        try:
            return _Proceso(*_comando_powershell())
        except (OSError, _SinMotor) as e:
            raise BaseNoDisponible(f"No se pudo consultar la base de Tango: {e}") from None

    def _tomar(self, tiempo: float) -> _Proceso | None:
        limite = time.monotonic() + tiempo
        with self._cond:
            while True:
                while self._libres:
                    p = self._libres.pop()
                    if p.vivo():
                        return p
                    self._cantidad -= 1
                if self._cantidad < MAX_PROCESOS:
                    self._cantidad += 1
                    return None             # hay lugar para uno nuevo: se arranca fuera del lock
                resto = limite - time.monotonic()
                if resto <= 0:
                    raise BaseNoDisponible("La base de Tango está ocupada con otras consultas; probá de nuevo en un rato.")
                self._cond.wait(resto)

    def _devolver(self, p: _Proceso | None) -> None:
        with self._cond:
            if p is not None and p.vivo():
                self._libres.append(p)
            else:
                self._cantidad -= 1
            self._cond.notify()

    def consultar(self, sql: str, tiempo: float = ESPERA_CONSULTA) -> list[dict]:
        for intento in range(2):
            p = self._tomar(tiempo)
            try:
                if p is None:
                    p = self._nuevo()
                return p.consultar(sql, tiempo)
            except _SinMotor as e:
                p = None
                if intento:
                    raise BaseNoDisponible(f"No se pudo consultar la base de Tango: {e}") from None
            except BaseNoDisponible:
                if p is not None and not p.vivo():
                    p = None
                raise
            finally:
                self._devolver(p)
        raise BaseNoDisponible("No se pudo consultar la base de Tango.")

    def motor_actual(self) -> str:
        with self._cond:
            return self._libres[-1].tipo if self._libres else ""


_motor = _Motor()


def consultar(sql: str, tiempo: float = ESPERA_CONSULTA + 20) -> list[dict]:
    """Filas de un SELECT. ErrorSQL si la consulta falla; BaseNoDisponible si no hay base."""
    return _motor.consultar(validar_lectura(sql), tiempo)
