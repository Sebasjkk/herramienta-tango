"""
Cobranzas: lo que debe cada cliente, factura por factura, con su vencimiento, los cheques en cartera y el
ultimo cobro. Para Estela y Francisco (pantalla Clientes > Cobranzas y la ficha de cada cliente).

Se lee de la base de Tango (solo lectura, con base_tango):
  GVA14   ficha: saldo de cuenta corriente (el numero oficial de Tango), contacto de cobranzas, vendedor.
  GVA12   comprobantes abiertos: FAC / N/D con estado PEN, PAG o CTA; los creditos sin aplicar (REC, N/C) en CTA.
  GVA46   cuotas de cada factura (fecha de vencimiento e importe).
  GVA07   lo que se aplico de cada recibo o N/C a cada factura. Lo aplicado se descuenta de las cuotas en orden
          de vencimiento (la mas vieja primero), como se cobra.
  SBA14   cheques de terceros: en cartera (estado C) y rechazados (R).
El saldo que se muestra es siempre el de la ficha de Tango. Si la suma de lo abierto no da ese saldo (por
ejemplo, una diferencia de cambio sin aplicar), se avisa la diferencia en vez de esconderla.
"""

from __future__ import annotations

import datetime
import re

DEBITOS = ("FAC", "N/D", "NDI", "DDC")
CREDITOS = ("REC", "N/C", "NCI", "CDC")
ABIERTOS = ("PEN", "PAG", "CTA")
DIAS_COBROS = 180       # recibos que se miran para "ultimo cobro"
DIAS_RECHAZOS = 365     # cheques rechazados que se avisan
TRAMOS = ((30, "1 a 30 días"), (60, "31 a 60 días"), (90, "61 a 90 días"), (None, "más de 90 días"))
EPS = 0.01
RESTO = 1.0             # menos de $ 1 pendiente es redondeo: no se cuenta
RESTO_RELATIVO = 0.005  # ... y lo que queda de una factura grande por diferencia de cambio (menos del 0,5 % y de RESTO_MAXIMO)
RESTO_MAXIMO = 5000.0
DIAS_CHEQUE = 30        # un cheque se puede depositar hasta 30 dias despues de su fecha: despues ya no esta "en cartera"


def _txt(v) -> str:
    return "" if v is None else str(v).strip()


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _fecha(v) -> str | None:
    t = _txt(v)[:10]
    return t if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t) and t > "1900" else None


def numero_lindo(n: str) -> str:
    """A0000300013017 -> A 00003-00013017; 0000100019818 -> 00001-00019818."""
    t = _txt(n)
    m = re.fullmatch(r"([A-Z]?)(\d{5})(\d{8})", t)
    return f"{m.group(1) + ' ' if m.group(1) else ''}{m.group(2)}-{m.group(3)}" if m else t


def _mails(*textos) -> list[str]:
    """Las direcciones de mail que haya en los campos (separadas por ; , espacios o entre < >)."""
    vistos: list[str] = []
    for t in textos:
        for m in re.findall(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+", _txt(t)):
            if m.lower() not in (x.lower() for x in vistos):
                vistos.append(m)
    return vistos


def sql(q) -> dict:
    c = "COLLATE DATABASE_DEFAULT"
    abiertos = "('" + "','".join(ABIERTOS) + "')"
    debitos = "('" + "','".join(DEBITOS) + "')"
    creditos = "('" + "','".join(CREDITOS) + "')"
    partes = {
        "clientes": (
            "SELECT COD_CLIENT, RAZON_SOCI, SALDO_CC, SALDO_DOC, CUPO_CREDI, E_MAIL, MAIL_DE, TELEFONO_1, TELEFONO_MOVIL, "
            "HORARIO_COBRANZA, COD_VENDED, COND_VTA FROM GVA14 WHERE ISNULL(SALDO_CC, 0) <> 0 OR ISNULL(SALDO_DOC, 0) <> 0 "
            f"OR COD_CLIENT {c} IN (SELECT COD_CLIENT {c} FROM GVA12 WHERE ESTADO IN {abiertos}) "
            f"OR COD_CLIENT {c} IN (SELECT COD_GVA14 {c} FROM SBA14 WHERE ESTADO = 'C')"),
        "debitos": (
            "SELECT COD_CLIENT, T_COMP, N_COMP, FECHA_EMIS, IMPORTE, MON_CTE FROM GVA12 "
            f"WHERE ESTADO IN {abiertos} AND T_COMP IN {debitos}"),
        "cuotas": (
            "SELECT v.T_COMP, v.N_COMP, v.FECHA_VTO, v.IMPORTE_VT FROM GVA46 v "
            f"JOIN GVA12 g ON g.T_COMP {c} = v.T_COMP {c} AND g.N_COMP {c} = v.N_COMP {c} "
            f"WHERE g.ESTADO IN {abiertos} AND g.T_COMP IN {debitos}"),
        "aplicado": (
            "SELECT a.T_COMP, a.N_COMP, SUM(a.IMPORT_CAN) AS IMPORTE FROM GVA07 a "
            f"JOIN GVA12 g ON g.T_COMP {c} = a.T_COMP {c} AND g.N_COMP {c} = a.N_COMP {c} "
            f"WHERE g.ESTADO IN {abiertos} AND g.T_COMP IN {debitos} GROUP BY a.T_COMP, a.N_COMP"),
        "creditos": (
            "SELECT g.COD_CLIENT, g.T_COMP, g.N_COMP, g.FECHA_EMIS, g.IMPORTE, ISNULL(SUM(a.IMPORT_CAN), 0) AS USADO FROM GVA12 g "
            f"LEFT JOIN GVA07 a ON a.T_COMP_CAN {c} = g.T_COMP {c} AND a.N_COMP_CAN {c} = g.N_COMP {c} "
            f"WHERE g.ESTADO = 'CTA' AND g.T_COMP IN {creditos} GROUP BY g.COD_CLIENT, g.T_COMP, g.N_COMP, g.FECHA_EMIS, g.IMPORTE"),
        "cheques": (
            "SELECT COD_GVA14 AS COD_CLIENT, ESTADO, N_CHEQUE, IMPORTE_CH, FECHA_CHEQ, FECHA_REC, FECHA_RECH, RAZON_EMIS, "
            "TIPO_CHEQU, N_COMP_REC FROM SBA14 "
            f"WHERE ESTADO = 'C' OR (ESTADO = 'R' AND FECHA_RECH >= DATEADD(day, -{DIAS_RECHAZOS}, GETDATE()))"),
        "cobros": (
            "SELECT COD_CLIENT, N_COMP, FECHA_EMIS, IMPORTE FROM GVA12 WHERE T_COMP = 'REC' AND ESTADO <> 'ANU' "
            f"AND FECHA_EMIS >= DATEADD(day, -{DIAS_COBROS}, GETDATE())"),
        "vendedores": "SELECT COD_VENDED, NOMBRE_VEN FROM GVA23",
    }
    out: dict = {}
    for clave, consulta in partes.items():
        try:
            out[clave] = q(consulta)
        except Exception as e:      # una parte que falla no frena lo demas
            out[clave], out[clave + "_error"] = [], str(e)
    return out


def _lista(datos: dict, clave: str) -> list[dict]:
    v = datos.get(clave)
    return [] if v is None else (v if isinstance(v, list) else [v])


def _tramo(dias: int) -> str:
    for limite, nombre in TRAMOS:
        if limite is None or dias <= limite:
            return nombre
    return TRAMOS[-1][1]


def armar(datos: dict, hoy: datetime.date | None = None) -> dict:
    hoy = hoy or datetime.date.today()
    hoy_iso = hoy.isoformat()
    dias_desde = lambda f: (hoy - datetime.date.fromisoformat(f)).days

    cuotas: dict = {}
    for x in _lista(datos, "cuotas"):
        cuotas.setdefault((_txt(x.get("T_COMP")), _txt(x.get("N_COMP"))), []).append(
            (_fecha(x.get("FECHA_VTO")), _num(x.get("IMPORTE_VT"))))
    aplicado = {(_txt(x.get("T_COMP")), _txt(x.get("N_COMP"))): _num(x.get("IMPORTE")) for x in _lista(datos, "aplicado")}

    # Lo abierto de cada factura o N/D, por cuota: lo aplicado se descuenta de la cuota mas vieja primero
    abiertos: dict[str, list] = {}
    for d in _lista(datos, "debitos"):
        t, n, cli = _txt(d.get("T_COMP")), _txt(d.get("N_COMP")), _txt(d.get("COD_CLIENT"))
        emision = _fecha(d.get("FECHA_EMIS"))
        partes = sorted(cuotas.get((t, n)) or [(emision, _num(d.get("IMPORTE")))], key=lambda x: x[0] or "")
        resto = aplicado.get((t, n), 0.0)
        for i, (vto, imp) in enumerate(partes):
            usado = min(imp, max(resto, 0.0))
            resto -= usado
            pendiente = round(imp - usado, 2)
            if pendiente < RESTO or (usado > 0 and pendiente < min(RESTO_MAXIMO, imp * RESTO_RELATIVO)):
                continue
            vto = vto or emision
            atraso = dias_desde(vto) if vto and vto < hoy_iso else 0
            abiertos.setdefault(cli, []).append({
                "t_comp": t, "n_comp": n, "numero": numero_lindo(n), "fecha": emision, "vencimiento": vto,
                "cuota": f"{i + 1} de {len(partes)}" if len(partes) > 1 else "", "importe": round(imp, 2),
                "pendiente": pendiente, "dias_vencida": atraso, "dolares": d.get("MON_CTE") in (False, 0, "0", "False"),
                "pdf": t == "FAC"})

    creditos: dict[str, list] = {}
    for x in _lista(datos, "creditos"):
        libre = round(_num(x.get("IMPORTE")) - _num(x.get("USADO")), 2)
        if libre >= RESTO:
            creditos.setdefault(_txt(x.get("COD_CLIENT")), []).append(
                {"t_comp": _txt(x.get("T_COMP")), "numero": numero_lindo(x.get("N_COMP")), "fecha": _fecha(x.get("FECHA_EMIS")), "importe": libre})

    cartera: dict[str, list] = {}
    rechazados: dict[str, list] = {}
    viejos: list[dict] = []
    limite_cheque = (hoy - datetime.timedelta(days=DIAS_CHEQUE)).isoformat()
    for x in _lista(datos, "cheques"):
        ch = {"numero": _txt(x.get("N_CHEQUE")), "importe": round(_num(x.get("IMPORTE_CH")), 2), "emisor": _txt(x.get("RAZON_EMIS")),
              "fecha_cobro": _fecha(x.get("FECHA_CHEQ")), "recibido": _fecha(x.get("FECHA_REC")),
              "recibo": numero_lindo(x.get("N_COMP_REC")), "electronico": _txt(x.get("TIPO_CHEQU")).upper() == "E"}
        if _txt(x.get("ESTADO")).upper() == "R":
            rechazados.setdefault(_txt(x.get("COD_CLIENT")), []).append({**ch, "rechazado": _fecha(x.get("FECHA_RECH"))})
        elif (ch["fecha_cobro"] or "") < limite_cheque:
            # En Tango sigue en cartera pero ya no se puede depositar: casi siempre se deposito sin registrarlo
            viejos.append({**ch, "codigo": _txt(x.get("COD_CLIENT"))})
        else:
            cartera.setdefault(_txt(x.get("COD_CLIENT")), []).append(ch)

    ultimo_cobro: dict[str, dict] = {}
    for x in _lista(datos, "cobros"):
        cli, f = _txt(x.get("COD_CLIENT")), _fecha(x.get("FECHA_EMIS"))
        if f and (cli not in ultimo_cobro or f > ultimo_cobro[cli]["fecha"]):
            ultimo_cobro[cli] = {"fecha": f, "numero": numero_lindo(x.get("N_COMP")), "importe": round(_num(x.get("IMPORTE")), 2)}

    vendedores = {_txt(x.get("COD_VENDED")): _txt(x.get("NOMBRE_VEN")) for x in _lista(datos, "vendedores")}

    clientes = []
    for c in _lista(datos, "clientes"):
        cod = _txt(c.get("COD_CLIENT"))
        docs = sorted(abiertos.get(cod, []), key=lambda x: (x["vencimiento"] or "", x["n_comp"]))
        cred = creditos.get(cod, [])
        cheq = sorted(cartera.get(cod, []), key=lambda x: x["fecha_cobro"] or "")
        saldo = round(_num(c.get("SALDO_CC")), 2)
        # Recibos y N/C a cuenta que no se aplicaron a ninguna factura: se descuentan de las mas viejas
        # (es plata que el cliente ya pago). Lo que se descuenta se avisa como "sin imputar" para ordenarlo en Tango.
        a_favor = round(sum(x["importe"] for x in cred), 2)
        libre, sin_imputar = a_favor, 0.0
        for x in docs:
            if libre <= EPS:
                break
            usado = min(libre, x["pendiente"])
            x["pendiente"] = round(x["pendiente"] - usado, 2)
            x["cubierto_a_cuenta"] = round(usado, 2)
            libre -= usado
            sin_imputar += usado
        docs = [x for x in docs if x["pendiente"] >= RESTO]
        a_favor = round(max(libre, 0.0), 2)
        # Si en Tango el cliente no debe nada, lo que quede abierto son comprobantes sin imputar (restos viejos):
        # no es deuda. Se muestran aparte para ordenarlos en Tango.
        sin_saldo = docs if saldo <= RESTO else []
        if sin_saldo:
            docs = []
        if not docs and not cheq and abs(saldo) < 1 and not rechazados.get(cod) and not sin_saldo:
            continue
        vencido = round(sum(x["pendiente"] for x in docs if x["dias_vencida"] > 0), 2)
        a_vencer = round(sum(x["pendiente"] for x in docs if x["dias_vencida"] <= 0), 2)
        tramos: dict = {}
        for x in docs:
            if x["dias_vencida"] > 0:
                k = _tramo(x["dias_vencida"])
                tramos[k] = round(tramos.get(k, 0.0) + x["pendiente"], 2)
        calculado = round(vencido + a_vencer - a_favor, 2)
        diferencia = round(saldo - calculado, 2)
        clientes.append({
            "codigo": cod, "nombre": _txt(c.get("RAZON_SOCI")), "saldo": saldo,
            "cheques_documentados": round(_num(c.get("SALDO_DOC")), 2), "cupo": round(_num(c.get("CUPO_CREDI")), 2),
            "vencido": vencido, "a_vencer": a_vencer, "a_favor": a_favor, "sin_imputar": round(sin_imputar, 2), "tramos": tramos,
            "dias_mas_vieja": max((x["dias_vencida"] for x in docs), default=0),
            "diferencia": diferencia if abs(diferencia) > max(1.0, abs(saldo) * 0.005) else 0.0,
            "comprobantes": docs, "abiertos_sin_saldo": sin_saldo, "creditos": cred, "cheques": cheq, "cheques_total": round(sum(x["importe"] for x in cheq), 2),
            "rechazados": rechazados.get(cod, []), "ultimo_cobro": ultimo_cobro.get(cod),
            "mails": _mails(c.get("MAIL_DE"), c.get("E_MAIL"), c.get("HORARIO_COBRANZA")),
            "telefonos": [t for t in (_txt(c.get("TELEFONO_1")), _txt(c.get("TELEFONO_MOVIL"))) if t],
            "horario_cobranza": _txt(c.get("HORARIO_COBRANZA")),
            "vendedor": vendedores.get(_txt(c.get("COD_VENDED")), _txt(c.get("COD_VENDED")))})
    clientes.sort(key=lambda x: (-x["vencido"], -x["saldo"], x["nombre"]))
    nombres = {_txt(c.get("COD_CLIENT")): _txt(c.get("RAZON_SOCI")) for c in _lista(datos, "clientes")}

    todos_cheques = sorted((dict(ch, codigo=c["codigo"], cliente=c["nombre"]) for c in clientes for ch in c["cheques"]),
                           key=lambda x: x["fecha_cobro"] or "")
    semana = (hoy + datetime.timedelta(days=7)).isoformat()
    tramos_total: dict = {}
    for c in clientes:
        for k, v in c["tramos"].items():
            tramos_total[k] = round(tramos_total.get(k, 0.0) + v, 2)
    avisos = [f"No se pudo leer {k}: {datos[k + '_error']}" for k in
              ("clientes", "debitos", "cuotas", "aplicado", "creditos", "cheques", "cobros", "vendedores") if datos.get(k + "_error")]
    return {
        "clientes": clientes,
        "totales": {"saldo": round(sum(c["saldo"] for c in clientes if c["saldo"] > 0), 2),
                    "vencido": round(sum(c["vencido"] for c in clientes), 2),
                    "a_vencer": round(sum(c["a_vencer"] for c in clientes), 2),
                    "tramos": tramos_total,
                    "clientes_con_vencido": sum(1 for c in clientes if c["vencido"] > EPS),
                    "cheques": round(sum(x["importe"] for x in todos_cheques), 2),
                    "cheques_semana": round(sum(x["importe"] for x in todos_cheques if (x["fecha_cobro"] or "") <= semana), 2)},
        "cheques": todos_cheques, "tramos": [n for _, n in TRAMOS], "avisos": avisos,
        "cheques_vencidos": sorted(({**ch, "cliente": nombres.get(ch["codigo"], ch["codigo"])} for ch in viejos),
                                   key=lambda x: x["fecha_cobro"] or "", reverse=True),
        "clientes_para_ordenar": sum(1 for c in clientes if c["abiertos_sin_saldo"])}
