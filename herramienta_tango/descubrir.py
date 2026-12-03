"""
Encuentra el Tango de la oficina sin que nadie tenga que saber su direccion.

Tango atiende su API en el puerto 17000. Se prueba primero esta PC (lo normal es
instalar la Herramienta en el servidor de Tango) y, si no esta aca, las PCs de la
red local (solo redes privadas: 192.168.x.x, 10.x.x.x, 172.16-31.x.x).

Solo se abre una conexion al puerto y se hace un GET sin token: no se manda nada
a Tango ni se guarda nada. Cada direccion encontrada se devuelve con el nombre de la
PC cuando se puede (sigue andando aunque la IP cambie).
"""

from __future__ import annotations

import ipaddress
import socket
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, TimeoutError as Vencido

PUERTO_TANGO = 17000
ESPERA_PUERTO = 0.5      # segundos por equipo para ver si el puerto esta abierto
MAX_REDES = 3            # redes de la PC que se recorren (una por placa de red, como mucho)


def _puerto_abierto(ip: str, puerto: int, espera: float = ESPERA_PUERTO) -> bool:
    try:
        with socket.create_connection((ip, puerto), timeout=espera):
            return True
    except OSError:
        return False


def _responde_http(base: str) -> bool:
    """Tango contesta algo (aunque sea 401 por no mandar token): es un servidor web y no otra cosa."""
    try:
        with urllib.request.urlopen(f"{base}/api/Get?process=87&pageSize=1&pageIndex=0", timeout=4):
            return True
    except urllib.error.HTTPError:
        return True
    except (urllib.error.URLError, OSError, ValueError):
        return False


def _nombre(ip: str) -> str | None:
    """Nombre de la PC si se resuelve y vuelve a dar la misma IP; si no, None (se usa la IP)."""
    try:
        nombre = socket.gethostbyaddr(ip)[0].split(".")[0].lower()
        return nombre if nombre and ip in socket.gethostbyname_ex(nombre)[2] else None
    except OSError:
        return None


def _redes(ips_locales: list[str]) -> list[ipaddress.IPv4Network]:
    redes: list[ipaddress.IPv4Network] = []
    for ip in ips_locales:
        try:
            dir_ip = ipaddress.IPv4Address(ip)
        except ValueError:
            continue
        if not dir_ip.is_private or dir_ip.is_loopback or dir_ip.is_link_local:
            continue
        red = ipaddress.IPv4Network(f"{ip}/24", strict=False)
        if red not in redes:
            redes.append(red)
    return redes[:MAX_REDES]


def buscar(ips_locales: list[str], puerto: int = PUERTO_TANGO) -> list[dict]:
    """[{"servidor": "http://nombre:17000", "ip": "...", "esta_pc": bool}], esta PC primero."""
    encontrados: list[dict] = []
    if _puerto_abierto("127.0.0.1", puerto) and _responde_http(f"http://localhost:{puerto}"):
        encontrados.append({"servidor": f"http://localhost:{puerto}", "ip": "127.0.0.1", "esta_pc": True})
        return encontrados          # esta en esta PC: no hace falta buscar en la red

    propias = set(ips_locales)
    candidatos = [str(h) for red in _redes(ips_locales) for h in red.hosts() if str(h) not in propias]
    if not candidatos:
        return encontrados
    grupo = ThreadPoolExecutor(max_workers=64)
    try:
        abiertos = [ip for ip, ok in zip(candidatos, grupo.map(lambda ip: _puerto_abierto(ip, puerto), candidatos)) if ok]
        abiertos = [ip for ip, ok in zip(abiertos, grupo.map(lambda ip: _responde_http(f"http://{ip}:{puerto}"), abiertos)) if ok]
        futuros = {ip: grupo.submit(_nombre, ip) for ip in abiertos}
        nombres = {}
        for ip, futuro in futuros.items():
            try:
                nombres[ip] = futuro.result(timeout=3)
            except Vencido:
                nombres[ip] = None      # el nombre tarda (DNS lento): se usa la IP
    finally:
        grupo.shutdown(wait=False, cancel_futures=True)
    for ip in abiertos:
        encontrados.append({"servidor": f"http://{nombres[ip] or ip}:{puerto}", "ip": ip, "esta_pc": False})
    return encontrados
