"""Ingesta de datos que MaKo no tiene (Eva: finanzas · Joan: canales, resultados de clientes, entrega, renovaciones).

- Lee CSV (o JSON con la misma estructura) desde entradas/eva/ y entradas/joan/ (carpetas ignoradas por git).
- Valida contra un esquema explícito; una fila inválida se informa, nunca se corrige en silencio.
- Conserva la moneda original: NUNCA suma monedas distintas ni convierte sin una tabla de tipos de cambio cargada.
- No inventa datos: si falta algún insumo, el cálculo devuelve «no calculable» con el motivo.
Solo biblioteca estándar. No consulta ninguna red.
"""
import csv
import json
from datetime import date, timedelta
from pathlib import Path

NC = "no calculable"

# (columna, tipo, requerida). Tipos: str, int, num, fecha, o una tupla de valores permitidos.
ESQUEMAS = {
    "eva/contratos": [("contrato_id", "str", 1), ("cliente_id", "str", 1), ("oportunidad_id", "str", 0), ("fecha_contrato", "fecha", 1),
                      ("tipo", ("inicial", "renovacion", "upsell", "mantenimiento"), 1), ("monto_contratado", "num", 1), ("moneda", "str", 1),
                      ("descuento", "num", 0), ("duracion_meses", "int", 0), ("recurrente", ("si", "no"), 0)],
    "eva/pagos": [("pago_id", "str", 1), ("contrato_id", "str", 1), ("fecha_vencimiento", "fecha", 1), ("fecha_pago", "fecha", 0), ("monto", "num", 1),
                  ("moneda", "str", 1), ("tipo", ("primer_pago", "cuota", "mantenimiento", "renovacion", "upsell"), 1),
                  ("estado", ("pagado", "pendiente", "reembolsado"), 1), ("reembolso_monto", "num", 0)],
    "eva/costos": [("costo_id", "str", 1), ("fecha", "fecha", 1),
                   ("categoria", ("publicidad", "directo", "fijo", "variable", "comision", "transferencia_socio", "otro"), 1),
                   ("monto", "num", 1), ("moneda", "str", 1), ("cliente_id", "str", 0), ("contrato_id", "str", 0), ("nota", "str", 0)],
    "eva/tipos_cambio": [("fecha", "fecha", 1), ("moneda", "str", 1), ("a_usd", "num", 1), ("fuente", "str", 1)],
    "joan/canales": [("fecha", "fecha", 1), ("canal", ("outbound", "referido", "organico"), 1), ("responsable", "str", 1), ("contactados", "int", 1),
                     ("respuestas", "int", 0), ("respuestas_positivas", "int", 0), ("conversaciones_calificadas", "int", 0), ("agendas", "int", 0),
                     ("asistencias", "int", 0), ("ofertas", "int", 0), ("cierres", "int", 0), ("pagos", "int", 0), ("costo", "num", 0), ("moneda", "str", 0)],
    "joan/resultados_clientes": [("cliente_id", "str", 1), ("desde", "fecha", 1), ("hasta", "fecha", 1), ("inversion_publicitaria", "num", 0), ("moneda", "str", 0),
                                 ("consultas", "int", 0), ("propietarios_calificados", "int", 0), ("no_calificados", "int", 0), ("pendientes", "int", 0),
                                 ("compradores", "int", 0), ("contactados", "int", 0), ("tiempo_respuesta_horas", "num", 0), ("tasaciones", "int", 0),
                                 ("captaciones", "int", 0), ("exclusivas", "int", 0), ("ventas_verificadas", "int", 0),
                                 ("cumple_compromiso", ("si", "no", "desconocido"), 0)],
    "joan/entregables": [("cliente_id", "str", 1), ("servicio", "str", 1), ("inicio_contrato", "fecha", 0), ("inicio_operativo", "fecha", 0),
                         ("fin_esperado", "fecha", 0), ("responsable", "str", 0), ("estado", "str", 0), ("pago_estado", "str", 0),
                         ("formulario", ("si", "no", "desconocido"), 0), ("contrato_firmado", ("si", "no", "desconocido"), 0),
                         ("guiones", ("si", "no", "desconocido"), 0), ("material_bruto", ("si", "no", "desconocido"), 0),
                         ("edicion", ("si", "no", "desconocido"), 0), ("campana_activada", ("si", "no", "desconocido"), 0),
                         ("primer_lead_calificado", "fecha", 0), ("horas_trabajo", "num", 0), ("costos_directos", "num", 0), ("moneda", "str", 0),
                         ("bloqueos", "str", 0), ("pendientes", "str", 0)],
    "joan/renovaciones": [("cliente_id", "str", 1), ("tipo_contrato", ("plazo_fijo", "suscripcion"), 1), ("fecha_inicio", "fecha", 1), ("fecha_fin", "fecha", 0),
                          ("elegible_renovacion", ("si", "no"), 0), ("renovacion_presentada", ("si", "no"), 0), ("renovacion_aceptada", ("si", "no"), 0),
                          ("renovacion_cobrada", ("si", "no"), 0), ("mrr", "num", 0), ("moneda", "str", 0), ("motivo_cancelacion", "str", 0),
                          ("pausa_estacional", ("si", "no"), 0)],
}


def _conv(valor, tipo):
    v = (valor or "").strip()
    if tipo == "str":
        return v
    if tipo == "int":
        return int(v)
    if tipo == "num":
        return float(v.replace(",", ".")) if v.count(",") == 1 and "." not in v else float(v)
    if tipo == "fecha":
        return date.fromisoformat(v)
    if isinstance(tipo, tuple):
        if v.lower() not in tipo:
            raise ValueError(f"valor «{v}» fuera de {tipo}")
        return v.lower()
    raise ValueError(f"tipo desconocido {tipo}")


def validar(nombre, filas):
    """filas: lista de dict de texto. -> (filas_validas, errores). Una fila con error NO entra a ningún cálculo."""
    esq = ESQUEMAS[nombre]
    ok, errores = [], []
    for i, f in enumerate(filas, start=2):
        fila, mal = {}, []
        for col, tipo, req in esq:
            raw = f.get(col)
            if raw is None or str(raw).strip() == "":
                if req:
                    mal.append(f"falta «{col}»")
                fila[col] = None
                continue
            try:
                fila[col] = _conv(str(raw), tipo)
            except (ValueError, TypeError) as e:
                mal.append(f"«{col}»: {e}")
        if mal:
            errores.append({"archivo": nombre, "linea": i, "errores": mal})
        else:
            ok.append(fila)
    return ok, errores


def cargar(base, nombre):
    """-> {'estado': 'ok'|'ausente', 'filas': [...], 'errores': [...]}. Acepta .csv o .json (lista de objetos)."""
    base = Path(base)
    carpeta, archivo = nombre.split("/")
    ruta_csv, ruta_json = base / carpeta / f"{archivo}.csv", base / carpeta / f"{archivo}.json"
    if ruta_csv.exists():
        with open(ruta_csv, newline="", encoding="utf-8") as fh:
            crudas = list(csv.DictReader(fh))
    elif ruta_json.exists():
        crudas = json.loads(ruta_json.read_text(encoding="utf-8"))
    else:
        return {"estado": "ausente", "filas": [], "errores": []}
    ok, err = validar(nombre, crudas)
    return {"estado": "ok", "filas": ok, "errores": err}


def cargar_todo(base):
    return {n: cargar(base, n) for n in ESQUEMAS}


def plantillas(destino):
    """Escribe un CSV vacío (solo encabezados) por cada esquema."""
    destino = Path(destino)
    for nombre, esq in ESQUEMAS.items():
        carpeta, archivo = nombre.split("/")
        (destino / carpeta).mkdir(parents=True, exist_ok=True)
        with open(destino / carpeta / f"{archivo}.csv", "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerow([c for c, _, _ in esq])


# ----------------------------------------------------------------------------- finanzas (Eva)
def _en(f, d, h):
    return f is not None and d <= f <= h


def _div(a, b):
    return None if a is None or b in (None, 0) else a / b


def finanzas(contratos, pagos, costos, desde, hasta, hoy, gasto_meta_usd=None, costos_completos=False):
    """Cálculos por moneda (nunca se mezclan monedas). Cada medida trae su valor o «no calculable» con el motivo.

    Flujo (ventana desde-hasta): ventas contratadas, cobrado, costos, nuevos clientes. Saldos (stock a la fecha `hoy`):
    pendiente, vencido, futuro. «Esperado a T días» = cuotas pendientes con vencimiento en (hoy, hoy+T]: es lo programado, no una predicción de cobro."""
    out = {}
    monedas = sorted({x["moneda"] for x in contratos + pagos + costos})
    for m in monedas:
        c = [x for x in contratos if x["moneda"] == m]
        p = [x for x in pagos if x["moneda"] == m]
        k = [x for x in costos if x["moneda"] == m]
        nuevos = [x for x in c if x["tipo"] == "inicial" and _en(x["fecha_contrato"], desde, hasta)]
        ventas = sum(x["monto_contratado"] for x in c if _en(x["fecha_contrato"], desde, hasta))
        ventas_ini = sum(x["monto_contratado"] for x in nuevos)
        cobrado = sum(x["monto"] for x in p if x["estado"] == "pagado" and _en(x["fecha_pago"], desde, hasta))
        reemb = sum((x["reembolso_monto"] or x["monto"]) for x in p if x["estado"] == "reembolsado" and _en(x["fecha_pago"] or x["fecha_vencimiento"], desde, hasta))
        primeros = [x["monto"] for x in p if x["tipo"] == "primer_pago" and x["estado"] == "pagado" and _en(x["fecha_pago"], desde, hasta)]
        pend = [x for x in p if x["estado"] == "pendiente"]
        vencido = sum(x["monto"] for x in pend if x["fecha_vencimiento"] < hoy)
        futuro = sum(x["monto"] for x in pend if x["fecha_vencimiento"] >= hoy)
        esperado = {t: sum(x["monto"] for x in pend if hoy < x["fecha_vencimiento"] <= hoy + timedelta(days=t)) for t in (7, 14, 30, 60)}
        por_cat = {}
        for x in k:
            if _en(x["fecha"], desde, hasta):
                por_cat[x["categoria"]] = por_cat.get(x["categoria"], 0.0) + x["monto"]
        publicidad = por_cat.get("publicidad")
        cac_pub = _div(publicidad, len(nuevos)) if nuevos and publicidad is not None else None
        costos_adq = [por_cat.get(c_, 0.0) for c_ in ("publicidad", "directo", "fijo", "variable", "comision")]
        cac_full = _div(sum(costos_adq), len(nuevos)) if nuevos and costos_completos else None
        contrib = (cobrado - reemb - sum(por_cat.get(c_, 0.0) for c_ in ("directo", "variable", "comision"))) if costos_completos else None
        neto = (cobrado - reemb - sum(v for c_, v in por_cat.items() if c_ != "transferencia_socio")) if costos_completos else None
        margen_cli = _div(contrib, len(nuevos)) if contrib is not None and nuevos else None
        out[m] = {
            "ventas_contratadas": ventas, "ventas_contratadas_iniciales": ventas_ini, "clientes_nuevos": len(nuevos),
            "cobrado": cobrado, "reembolsos": reemb,
            "ticket_promedio_contratado": _div(ventas_ini, len(nuevos)) if nuevos else NC,
            "primer_pago_promedio": (sum(primeros) / len(primeros)) if primeros else NC,
            "saldo_pendiente_total": vencido + futuro, "vencido": vencido, "futuro_programado": futuro,
            "esperado_programado": esperado, "costos_por_categoria": por_cat,
            "cac_publicitario": cac_pub if cac_pub is not None else NC,
            "cac_completo": cac_full if cac_full is not None else NC + " (Eva no declaró costos completos o no hay clientes nuevos)",
            "roas_contratado": _div(ventas, publicidad) if publicidad else NC,
            "roas_cobrado": _div(cobrado, publicidad) if publicidad else NC,
            "margen_contribucion": contrib if contrib is not None else NC + " (falta declaración de costos completos)",
            "utilidad_neta": neto if neto is not None else NC + " (falta declaración de costos completos)",
            "cac_payback_meses": _div(cac_full, margen_cli) if cac_full is not None and margen_cli not in (None, 0) else NC,
        }
        if gasto_meta_usd is not None and m == "USD" and publicidad is not None:
            out[m]["diferencia_publicidad_eva_vs_meta"] = round(publicidad - gasto_meta_usd, 2)
    if len(monedas) > 1:
        out["_aviso"] = "Hay más de una moneda: no se suman ni se convierten sin tabla de tipos de cambio cargada."
    return out


# ----------------------------------------------------------------------------- canales (Joan)
ETAPAS_CANAL = ["contactados", "respuestas", "respuestas_positivas", "conversaciones_calificadas", "agendas", "asistencias", "ofertas", "cierres", "pagos"]


def canales(filas):
    """Suma por canal y responsable; cada conversión = etapa ÷ etapa anterior. Si falta una etapa: «no calculable», no 0."""
    grupos = {}
    for f in filas:
        g = grupos.setdefault((f["canal"], f["responsable"]), {e: None for e in ETAPAS_CANAL} | {"costo": {}})
        for e in ETAPAS_CANAL:
            if f.get(e) is not None:
                g[e] = (g[e] or 0) + f[e]
        if f.get("costo") is not None:
            g["costo"][f.get("moneda") or "sin moneda"] = g["costo"].get(f.get("moneda") or "sin moneda", 0) + f["costo"]
    out = []
    for (canal, resp), g in sorted(grupos.items()):
        conv = {}
        for a, b in zip(ETAPAS_CANAL, ETAPAS_CANAL[1:]):
            conv[f"{b}_sobre_{a}"] = _div(g[b], g[a]) if g[a] and g[b] is not None else NC
        out.append({"canal": canal, "responsable": resp, **{e: g[e] for e in ETAPAS_CANAL}, "costo_por_moneda": g["costo"], "conversiones": conv})
    return out


def retencion(filas, hoy):
    """Clientes activos, elegibles a renovar, renovaciones y MRR. Contrato de plazo fijo ≠ suscripción recurrente real."""
    act = [f for f in filas if f["fecha_fin"] is None or f["fecha_fin"] >= hoy]
    susc = [f for f in act if f["tipo_contrato"] == "suscripcion"]
    mrr = {}
    for f in susc:
        if f["mrr"] is not None:
            mrr[f["moneda"] or "sin moneda"] = mrr.get(f["moneda"] or "sin moneda", 0) + f["mrr"]
    elegibles = [f for f in filas if f["elegible_renovacion"] == "si"]
    return {"clientes": len({f["cliente_id"] for f in filas}), "activos": len(act), "suscripciones_activas": len(susc), "plazo_fijo_activos": len(act) - len(susc),
            "elegibles_renovacion": len(elegibles), "presentadas": sum(1 for f in elegibles if f["renovacion_presentada"] == "si"),
            "aceptadas": sum(1 for f in elegibles if f["renovacion_aceptada"] == "si"), "cobradas": sum(1 for f in elegibles if f["renovacion_cobrada"] == "si"),
            "mrr_por_moneda": mrr or NC, "tasa_renovacion": _div(sum(1 for f in elegibles if f["renovacion_cobrada"] == "si"), len(elegibles)) if elegibles else NC}
