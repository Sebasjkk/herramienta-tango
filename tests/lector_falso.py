"""Hace de ConsultasSql.exe en las pruebas: mismo protocolo, sin base.
Uso: python lector_falso.py MODO   (ok | sin_conexion | sin_permiso | se_cae)"""
import json
import sys

sys.stdout.reconfigure(encoding="utf-8")       # como ConsultasSql.exe (en Windows Python usaria cp1252)
sys.stdin.reconfigure(encoding="utf-8")
modo = sys.argv[1] if len(sys.argv) > 1 else "ok"
if modo == "se_cae":
    sys.exit(1)
if modo == "sin_conexion":
    print("###NOCONEXION###lpc:SRV\\AXSQLEXPRESS -> no existe", flush=True)
    sys.exit(3)
if modo == "sin_permiso":
    print("###NOCONEXION###SRV\\AXSQLEXPRESS -> Login failed for user 'NT AUTHORITY\\SYSTEM'.", flush=True)
    sys.exit(3)
print("###LISTO###", flush=True)
lineas = []
for l in sys.stdin:
    l = l.rstrip("\n")
    if l != "###FIN###":
        lineas.append(l)
        continue
    sql = "\n".join(lineas)
    lineas = []
    if "NO_EXISTE" in sql:
        print("###ERR###Invalid object name 'NO_EXISTE'.", flush=True)
    elif "CERRAR" in sql:
        sys.exit(0)
    else:
        print("###OK###" + json.dumps([{"sql": sql, "ñ": "año", "n": 1.5}], ensure_ascii=False), flush=True)
