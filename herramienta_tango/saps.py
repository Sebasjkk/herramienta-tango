"""
Codigo (SAP) para un articulo nuevo.

1) Con el SAP del proveedor (verificar): si ningun articulo de Tango lo usa se carga tal cual. Si ya esta
   usado (contando 03000200 = 3000200, como en Duplicados) no se puede repetir: se propone el SAP con una
   letra al final, la siguiente a la ultima que se uso (1041234 -> 1041234A -> 1041234B...). Asi se sigue
   viendo de que SAP viene y cada presentacion queda con su codigo. No se usan la I ni la O (se confunden
   con 1 y 0) y no se rellenan huecos: si existe 1041234C se propone la D aunque falte la B.
   Con la descripcion avisa si ya hay un articulo que se llama igual (puede ser el mismo producto).

2) Productos propios sin SAP del proveedor (sugerir, por familia):

Los productos de Metco traen su SAP del proveedor (1000xxx, 1041xxx...). Los propios llevan un
numero de 7 cifras dentro de un rango por familia, como se venia haciendo en el Inventario Metco
(revisado el 10/12/2026):

  Alambre de metalizacion  9000xxx  correlativo: 9000001 aluminio, 9000050 FeAl, 9000730 316...
  Zinc                     3000xxx  3000 + diametro en centesimas de mm: 3000200 = 2,00 mm,
                                    3000317 = 3,17 mm. La variante del mismo diametro (continuo,
                                    caja) va en el numero siguiente libre: 3000201 = 2,00 mm continuo.
                                    (3001160 = 1,6 mm es anterior a la regla.)
  Granalla                 4000xxx  4000 + numero de grano: 4000014 = BTR #14, 4000024 = #24.

La regla queda escrita aca (FAMILIAS) para que el que cargue un articulo nuevo no tenga que
preguntar: elige la familia y, si hace falta, la medida, y la Herramienta propone el primer codigo
libre mirando los articulos de Tango. Para sumar una familia se agrega una entrada.
"""

from __future__ import annotations

import re

from .duplicados import clave_codigo, clave_descripcion
from .precios import PedidoInvalido

# modo "correlativo": el siguiente al mas alto del rango
# modo "medida": base + medida * factor (y si esta ocupado, el siguiente libre: la variante)
FAMILIAS = (
    {"id": "alambre", "nombre": "Alambre de metalización (propio)", "desde": 9000001, "hasta": 9000999,
     "modo": "correlativo",
     "regla": "9000 + número correlativo: el siguiente al último que se usó."},
    {"id": "zinc", "nombre": "Zinc", "desde": 3000000, "hasta": 3000999, "modo": "medida",
     "medida": "Diámetro en mm", "factor": 100, "ejemplo": "3,17",
     "regla": "3000 + diámetro en centésimas de mm (2,00 mm → 3000200; 3,17 mm → 3000317). "
              "Otra presentación del mismo diámetro (continuo, caja) va en el número siguiente libre."},
    {"id": "granalla", "nombre": "Granalla", "desde": 4000000, "hasta": 4000999, "modo": "medida",
     "medida": "Número de grano", "factor": 1, "ejemplo": "24",
     "regla": "4000 + número de grano (#14 → 4000014; #24 → 4000024). "
              "Otra presentación del mismo grano va en el número siguiente libre."},
)
_POR_ID = {f["id"]: f for f in FAMILIAS}
VARIANTES = 9          # cuantos numeros despues de la base se buscan para una variante (medida)


def familias() -> list[dict]:
    return [{k: f.get(k) for k in ("id", "nombre", "modo", "medida", "ejemplo", "regla")} for f in FAMILIAS]


def _numero(codigo: str) -> int | None:
    c = (codigo or "").strip()
    return int(c) if re.fullmatch(r"\d{7}", c) else None


def _medida(texto, factor: int) -> int:
    t = str(texto or "").strip().replace(" ", "").replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        raise PedidoInvalido("La medida tiene que ser un número (por ejemplo 3,17).") from None
    n = round(v * factor)
    if abs(n - v * factor) > 1e-6:
        raise PedidoInvalido(f"La medida {texto} tiene más decimales de los que entran en el código.")
    return n


def sugerir(id_familia: str, articulos: list[tuple[str, str]], medida=None) -> dict:
    """articulos: (codigo, descripcion) de Tango. Devuelve el codigo propuesto, como se armo y los
    que ya hay en la familia (para ver que no se repita un producto con otro codigo)."""
    f = _POR_ID.get(id_familia)
    if not f:
        raise PedidoInvalido("Elegí una familia.")
    por_num = {}
    for cod, desc in articulos:
        n = _numero(cod)
        if n is not None:
            por_num[n] = (cod.strip(), (desc or "").strip())
    # Los de la familia, con un margen para ver los anteriores a la regla (3001160 en el zinc)
    margen = 1000 if f["modo"] == "medida" else 0
    existentes = [{"codigo": c, "descripcion": d} for n, (c, d) in sorted(por_num.items())
                  if f["desde"] <= n <= f["hasta"] + margen]
    aviso = ""
    if f["modo"] == "correlativo":
        usados = [n for n in por_num if f["desde"] <= n <= f["hasta"]]
        n = (max(usados) + 1) if usados else f["desde"]
        while n in por_num and n <= f["hasta"]:
            n += 1
        if n > f["hasta"]:
            raise PedidoInvalido(f"No quedan códigos libres en {f['nombre']} ({f['desde']}–{f['hasta']}).")
        como = f"El último usado es {max(usados)}: va el siguiente." if usados else "Es el primero de la familia."
    else:
        if medida in (None, ""):
            raise PedidoInvalido(f"Falta la medida: {f['medida'].lower()}.")
        m = _medida(medida, f["factor"])
        base = f["desde"] + m
        if m < 1 or base > f["hasta"]:
            raise PedidoInvalido(f"{f['medida']} {medida}: no entra en el rango de {f['nombre']}.")
        n = base
        while n in por_num and n <= min(base + VARIANTES, f["hasta"]):
            n += 1
        if n in por_num or n > f["hasta"]:
            raise PedidoInvalido(f"Ya están ocupados del {base} al {n - 1}: revisá si el producto ya existe.")
        como = f"{f['desde'] // 1000} + {f['medida'].lower()} {str(medida).strip()} → {base}."
        if n != base:
            ocupados = ", ".join(f"{x} ({por_num[x][1]})" for x in range(base, n))
            aviso = (f"El {base} ya existe: {ocupados}. Si es otra presentación (continuo, caja…) "
                     f"va el {n}; si es el mismo producto, no hace falta uno nuevo.")
    return {"codigo": str(n), "familia": f["nombre"], "regla": f["regla"], "como": como, "aviso": aviso,
            "existentes": existentes}


LARGO_CODIGO = 15                                   # COD_STA11 en Tango
LETRAS = "ABCDEFGHJKLMNPQRSTUVWXYZ"                 # sin I ni O


def verificar(codigo: str, articulos: list[tuple[str, str]], descripcion: str = "") -> dict:
    """articulos: (codigo, descripcion) de Tango. Dice si el codigo esta libre y, si no, propone SAP + letra."""
    cod = " ".join(str(codigo or "").split()).upper()
    if not cod:
        raise PedidoInvalido("Escribí el SAP del proveedor.")
    if " " in cod or len(cod) > LARGO_CODIGO:
        raise PedidoInvalido(f"El código va de 1 a {LARGO_CODIGO} caracteres, sin espacios.")
    por_clave: dict[str, tuple[str, str]] = {}
    for c, d in articulos:
        c = " ".join(str(c or "").split()).upper()
        if c:
            por_clave.setdefault(clave_codigo(c), (c, " ".join(str(d or "").split())))
    ocupa = lambda c: por_clave.get(clave_codigo(c))

    # Si escribieron una variante (1041234B) y el SAP sin letra existe, la raiz es el SAP sin letra
    raiz = cod
    m = re.fullmatch(r"(.*\d)([A-Z])", cod)
    if m and ocupa(m.group(1)):
        raiz = m.group(1)
    variantes = []
    for letra in [""] + list(LETRAS):
        x = ocupa(raiz + letra)
        if x:
            variantes.append({"codigo": x[0], "descripcion": x[1], "letra": letra})

    parecidos = []
    clave_d = clave_descripcion(descripcion)
    if clave_d:
        parecidos = [{"codigo": c, "descripcion": d} for c, d in por_clave.values() if clave_descripcion(d) == clave_d]

    actual = ocupa(cod)
    if not actual:
        return {"libre": True, "codigo": cod, "pedido": cod, "ocupado_por": None, "variantes": variantes,
                "parecidos": parecidos,
                "como": f"Ningún artículo usa {cod}: se puede cargar con ese código."}
    usadas = [LETRAS.index(v["letra"]) for v in variantes if v["letra"]]
    desde = (max(usadas) + 1) if usadas else 0
    nuevo = next((raiz + l for l in LETRAS[desde:] if not ocupa(raiz + l)), None)
    if not nuevo:
        raise PedidoInvalido(f"Ya se usaron todas las letras para {raiz}.")
    if len(nuevo) > LARGO_CODIGO:
        raise PedidoInvalido(f"{raiz} con una letra pasa los {LARGO_CODIGO} caracteres que admite Tango.")
    mismo = f" ({actual[0]} cuenta como {cod}: es el mismo código con ceros adelante)" if actual[0] != cod else ""
    return {"libre": False, "codigo": nuevo, "pedido": cod,
            "ocupado_por": {"codigo": actual[0], "descripcion": actual[1]}, "variantes": variantes,
            "parecidos": parecidos,
            "como": f"Va {nuevo}: el SAP con la letra siguiente a la última usada{mismo}."}
