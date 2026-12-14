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
                      ("descuento", "num", 0), ("duracion_meses", "int", 0), ("recurrente", ("si", "no"), 0),
                      ("oferta", "str", 0), ("modalidad", ("pago_unico", "cuotas", "recurrente", "mixto"), 0), ("vigencia_desde", "fecha", 0), ("vigencia_hasta", "fecha", 0),
                      ("estado_contrato", ("vigente", "vencido", "cancelado", "pausado", "renovado"), 0),
                      ("frecuencia_recurrente", ("mensual", "trimestral", "semestral", "anual"), 0), ("importe_recurrente", "num", 0)],
    "eva/cuotas": [("cuota_id", "str", 1), ("contrato_id", "str", 1), ("numero_cuota", "int", 1), ("fecha_vencimiento", "fecha", 1), ("monto_programado", "num", 1),
                   ("moneda", "str", 1)],
    "eva/pagos": [("pago_id", "str", 1), ("contrato_id", "str", 1), ("fecha_vencimiento", "fecha", 1), ("fecha_pago", "fecha", 0), ("monto", "num", 1),
                  ("moneda", "str", 1), ("tipo", ("primer_pago", "cuota", "mantenimiento", "renovacion", "upsell"), 1),
                  ("estado", ("pagado", "pendiente", "reembolsado"), 1), ("reembolso_monto", "num", 0),
                  ("cuota_id", "str", 0), ("pago_parcial", ("si", "no"), 0), ("medio_pago", ("transferencia", "tarjeta", "efectivo", "plataforma", "otro"), 0),
                  ("referencia_transaccion", "str", 0), ("comision", "num", 0), ("monto_neto", "num", 0), ("fecha_reembolso", "fecha", 0)],
    "eva/costos": [("costo_id", "str", 1), ("fecha", "fecha", 1),
                   ("categoria", ("publicidad", "directo", "fijo", "variable", "comision", "transferencia_socio", "otro"), 1),
                   ("monto", "num", 1), ("moneda", "str", 1), ("cliente_id", "str", 0), ("contrato_id", "str", 0), ("nota", "str", 0),
                   ("subcategoria", "str", 0), ("periodo_desde", "fecha", 0), ("periodo_hasta", "fecha", 0),
                   ("origen", ("eva", "joan", "meta", "otro"), 0), ("id_origen", "str", 0)],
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
                          ("pausa_estacional", ("si", "no"), 0),
                          ("contrato_id", "str", 0), ("renovacion_contrato_id", "str", 0), ("fecha_presentacion", "fecha", 0), ("fecha_aceptacion", "fecha", 0),
                          ("fecha_pago", "fecha", 0), ("vigencia_desde", "fecha", 0), ("vigencia_hasta", "fecha", 0)],
    "joan/mapa_identificadores": [("lead_id", "str", 1), ("oportunidad_id", "str", 0), ("cliente_id", "str", 0), ("contrato_id", "str", 0), ("propietario_efectivo", "str", 1),
                                  ("vigente_desde", "fecha", 0), ("vigente_hasta", "fecha", 0), ("fuente_mapeo", "str", 0)],
    "joan/oportunidades": [("oportunidad_id", "str", 1), ("lead_id", "str", 1), ("propietario_efectivo", "str", 1),
                           ("canal", ("outbound", "referido", "organico", "anuncio", "otro"), 1), ("fecha_alta", "fecha", 1), ("fecha_agenda", "fecha", 0),
                           ("asistencia", ("asistio", "no_vino", "sin_marcar", "reprogramada", "aun_no_ocurrio"), 0), ("calificacion", ("si", "no", "pendiente"), 0),
                           ("oferta_presentada", ("si", "no"), 0), ("fecha_oferta", "fecha", 0), ("oferta_monto", "num", 0), ("oferta_moneda", "str", 0),
                           ("condiciones_pago", "str", 0), ("aceptacion", ("aceptada", "rechazada", "pendiente", "sin_oferta"), 0), ("objecion", "str", 0),
                           ("estado", ("abierta", "ganada", "perdida", "pausada"), 0), ("motivo_perdida", "str", 0), ("fecha_ultimo_seguimiento", "fecha", 0),
                           ("proxima_accion", "str", 0), ("fecha_proxima_accion", "fecha", 0)],
    "joan/seguimientos": [("seguimiento_id", "str", 1), ("oportunidad_id", "str", 1), ("fecha", "fecha", 1), ("tipo", ("llamada", "mensaje", "email", "reunion", "otro"), 1),
                          ("responsable", "str", 1), ("resultado", "str", 0), ("proxima_accion", "str", 0), ("fecha_proxima_accion", "fecha", 0)],
    "joan/precall": [("precall_id", "str", 1), ("oportunidad_id", "str", 1), ("fecha_precall", "fecha", 0), ("realizado", ("si", "no", "no_aplica"), 1), ("responsable", "str", 0),
                     ("resultado", ("apto", "no_apto", "sin_respuesta", "reprogramado", "pendiente"), 0), ("motivo", "str", 0), ("fecha_r1_programada", "fecha", 0)],
    "joan/hitos_entrega": [("cliente_id", "str", 1), ("contrato_id", "str", 0),
                           ("hito", ("formulario", "contrato_firmado", "guiones", "material_bruto", "edicion", "campana_activada", "primer_lead_calificado", "otro"), 1),
                           ("fecha_planificada", "fecha", 0), ("fecha_real", "fecha", 0), ("estado", ("pendiente", "hecho", "bloqueado", "no_aplica"), 1),
                           ("responsable", "str", 0), ("bloqueo", "str", 0)],
}

# Identificadores que deben ser únicos dentro de cada archivo (la segunda aparición se descarta y se informa: evita contar dos veces).
IDS_UNICOS = {"eva/contratos": ["contrato_id"], "eva/pagos": ["pago_id", "referencia_transaccion"], "eva/costos": ["costo_id"], "eva/cuotas": ["cuota_id"],
              "joan/oportunidades": ["oportunidad_id"], "joan/seguimientos": ["seguimiento_id"], "joan/precall": ["precall_id"]}
CATEGORIAS_COSTO_REQUERIDAS = ("publicidad", "directo", "fijo", "variable", "comision")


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


def deduplicar_ids(nombre, filas):
    """Primera aparición se conserva; las repetidas se descartan (evita doble contabilización). -> (únicas, errores)."""
    vistos = {c: {} for c in IDS_UNICOS.get(nombre, [])}
    ok, err = [], []
    for i, f in enumerate(filas, start=2):
        rep = [f"«{c}» repetido ({f[c]}), ya figuraba en la línea {vistos[c][f[c]]}: se descarta esta fila para no contarla dos veces"
               for c in vistos if f.get(c) not in (None, "") and f[c] in vistos[c]]
        if rep:
            err.append({"archivo": nombre, "linea": i, "errores": rep})
            continue
        for c in vistos:
            if f.get(c) not in (None, ""):
                vistos[c][f[c]] = i
        ok.append(f)
    return ok, err


def cargar_todo(base):
    out = {}
    for n in ESQUEMAS:
        r = cargar(base, n)
        if r["estado"] == "ok":
            r["filas"], dup = deduplicar_ids(n, r["filas"])
            r["errores"] = r["errores"] + dup
        out[n] = r
    return out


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


def _imputado(x, d, h):
    """Parte del costo que corresponde a la ventana. Con período de imputación se prorratea por días; sin período se usa la fecha del movimiento."""
    pd_, ph = x.get("periodo_desde"), x.get("periodo_hasta")
    if pd_ and ph and ph >= pd_:
        total = (ph - pd_).days + 1
        solap = (min(ph, h) - max(pd_, d)).days + 1
        return x["monto"] * max(solap, 0) / total
    return x["monto"] if _en(x["fecha"], d, h) else 0.0


def _sin_duplicados(costos):
    """Dos filas con el mismo (origen, id_origen) son el mismo gasto: se cuenta una sola vez (la primera)."""
    vistos, out = set(), []
    for x in costos:
        if x.get("id_origen"):
            k = (x.get("origen") or "otro", x["id_origen"])
            if k in vistos:
                continue
            vistos.add(k)
        out.append(x)
    return out


def categoria_declarada(decl, categoria, desde, hasta):
    """¿Eva declaró COMPLETA esta categoría de costos para toda la ventana (período, categoría y fuentes)? -> (bool, motivo).
    Cargar algunas filas no es declarar: una carga parcial no sustituye a otra fuente."""
    if not isinstance(decl, dict) or not decl.get("costos_completos"):
        return False, "sin declaración de costos completos"
    try:
        c_d, c_h = date.fromisoformat(str(decl.get("cubre_desde"))), date.fromisoformat(str(decl.get("cubre_hasta")))
    except ValueError:
        return False, "la declaración no indica el período"
    if not (c_d <= desde and hasta <= c_h):
        return False, f"la declaración cubre {c_d} a {c_h}, que no incluye la ventana {desde} a {hasta}"
    if categoria not in {str(c).lower() for c in (decl.get("categorias_completas") or [])}:
        return False, f"la categoría «{categoria}» no figura como completa"
    if not [f for f in (decl.get("fuentes") or []) if str(f).strip()]:
        return False, "la declaración no indica fuentes"
    return True, "categoría declarada completa para la ventana"


def publicidad_efectiva(costos, moneda, gasto_meta_usd, desde, hasta, declarada=False):
    """Fuente única de la inversión publicitaria de una moneda. NUNCA se suman dos fuentes del mismo gasto y una carga parcial de Eva no sustituye a Meta.

    - Eva declarada completa para la ventana (y con filas) -> Eva; Meta queda como contraste.
    - Si no: Meta (API, solo campañas CI, solo USD) es la base; lo que Eva haya cargado se informa como «carga parcial» y no entra al cálculo.
    - Sin Meta para esa moneda: Eva, rotulada como parcial/no declarada (es lo único que hay).
    -> {"valor", "fuente", "eva", "meta", "eva_parcial_no_usada"}"""
    eva = sum(_imputado(x, desde, hasta) for x in _sin_duplicados(costos) if x["categoria"] == "publicidad" and x["moneda"] == moneda)
    meta = gasto_meta_usd if (moneda == "USD" and gasto_meta_usd) else None
    base = {"eva": eva or None, "meta": meta, "eva_parcial_no_usada": None}
    if eva and declarada:
        return {**base, "valor": eva, "fuente": "Eva (publicidad declarada completa para la ventana)"}
    if meta:
        return {**base, "valor": meta, "fuente": "Meta (API, solo campañas CI)" + ("; la carga de Eva es parcial/no declarada y no sustituye" if eva else ""),
                "eva_parcial_no_usada": eva or None}
    if eva:
        return {**base, "valor": eva, "fuente": "Eva (parcial: sin declaración de publicidad completa y sin Meta para contrastar)"}
    return {**base, "valor": None, "fuente": "sin dato"}


def finanzas(contratos, pagos, costos, desde, hasta, hoy, gasto_meta_usd=None, costos_completos=False, directos_joan=None, cuotas=None,
             publicidad_declarada=False, oportunidades=None):
    """Cálculos por moneda (nunca se mezclan monedas). Cada medida trae su valor o «no calculable» con el motivo.

    Flujo (ventana desde-hasta): ventas contratadas, cobrado, costos, nuevos clientes. Saldos (stock a la fecha `hoy`):
    pendiente, vencido, futuro. «Esperado a T días» = cuotas pendientes con vencimiento en (hoy, hoy+T]: es lo programado, no una predicción de cobro."""
    out = {}
    monedas = sorted({x["moneda"] for x in contratos + pagos + costos + list(cuotas or [])})
    for m in monedas:
        c = [x for x in contratos if x["moneda"] == m]
        p = [x for x in pagos if x["moneda"] == m]
        k = _sin_duplicados([x for x in costos if x["moneda"] == m])
        nuevos = [x for x in c if x["tipo"] == "inicial" and _en(x["fecha_contrato"], desde, hasta)]
        ventas = sum(x["monto_contratado"] for x in c if _en(x["fecha_contrato"], desde, hasta))
        ventas_ini = sum(x["monto_contratado"] for x in nuevos)
        cobrado = sum(x["monto"] for x in p if x["estado"] == "pagado" and _en(x["fecha_pago"], desde, hasta))
        reemb = sum((x["reembolso_monto"] or x["monto"]) for x in p if x["estado"] == "reembolsado" and _en(x["fecha_pago"] or x["fecha_vencimiento"], desde, hasta))
        primeros = [x["monto"] for x in p if x["tipo"] == "primer_pago" and x["estado"] == "pagado" and _en(x["fecha_pago"], desde, hasta)]
        pend = [{"monto": x["monto"], "fecha_vencimiento": x["fecha_vencimiento"]} for x in p if x["estado"] == "pendiente" and not (cuotas and x.get("cuota_id"))]
        if cuotas:   # con cuotas programadas, el saldo de cada cuota = programado − cobrado vinculado (pago parcial); los «pendiente» con cuota_id no se vuelven a sumar
            cobr = {}
            for x in p:
                if x["estado"] == "pagado" and x.get("cuota_id"):
                    cobr[x["cuota_id"]] = cobr.get(x["cuota_id"], 0.0) + x["monto"]
            for q in cuotas:
                if q["moneda"] == m:
                    saldo = q["monto_programado"] - cobr.get(q["cuota_id"], 0.0)
                    if saldo > 0.005:
                        pend.append({"monto": saldo, "fecha_vencimiento": q["fecha_vencimiento"]})
        vencido = sum(x["monto"] for x in pend if x["fecha_vencimiento"] < hoy)
        futuro = sum(x["monto"] for x in pend if x["fecha_vencimiento"] >= hoy)
        esperado = {t: sum(x["monto"] for x in pend if hoy < x["fecha_vencimiento"] <= hoy + timedelta(days=t)) for t in (7, 14, 30, 60)}
        por_cat = {}
        for x in k:
            v_ = _imputado(x, desde, hasta)
            if v_:
                por_cat[x["categoria"]] = por_cat.get(x["categoria"], 0.0) + v_
        extra_directo = (directos_joan or {}).get(m, 0.0)
        if extra_directo:
            por_cat["directo"] = por_cat.get("directo", 0.0) + extra_directo
        pagados = [x for x in p if x["estado"] == "pagado" and _en(x["fecha_pago"], desde, hasta)]
        con_neto = [x for x in pagados if x.get("monto_neto") is not None or x.get("comision") is not None]
        neto_cobrado = sum((x["monto_neto"] if x.get("monto_neto") is not None else x["monto"] - x["comision"]) for x in con_neto)
        pub_info = publicidad_efectiva(k, m, gasto_meta_usd, desde, hasta, declarada=bool(publicidad_declarada or costos_completos))
        publicidad = pub_info["valor"]
        por_cat.pop("publicidad", None)
        if publicidad:
            por_cat["publicidad"] = publicidad      # la ÚNICA publicidad que entra al margen, a la utilidad y al CAC
        calc = dict(por_cat)
        # cohorte compatible con la atribución: CAC/ROAS de adquisición solo con clientes nuevos que Joan vincula a un anuncio (oportunidad_id → canal «anuncio»)
        canal_de = {o["oportunidad_id"]: o["canal"] for o in (oportunidades or [])}
        nuevos_anuncio = [x for x in nuevos if canal_de.get(x.get("oportunidad_id")) == "anuncio"]
        sin_vinculo = [x for x in nuevos if x.get("oportunidad_id") not in canal_de]
        ids_coh = {x["contrato_id"] for x in nuevos_anuncio}
        if oportunidades is None:
            cac_at = roas_c_coh = roas_cob_coh = NC + " (Joan no cargó oportunidades.csv: no se sabe qué clientes nuevos vienen de anuncios)"
        elif sin_vinculo:
            cac_at = roas_c_coh = roas_cob_coh = NC + f" ({len(sin_vinculo)} de {len(nuevos)} clientes nuevos sin oportunidad vinculada: el canal es desconocido)"
        elif not nuevos_anuncio:
            cac_at = roas_c_coh = roas_cob_coh = NC + " (ningún cliente nuevo del período viene de anuncios)"
        else:
            cac_at = _div(publicidad, len(nuevos_anuncio)) if publicidad is not None else NC
            roas_c_coh = _div(sum(x["monto_contratado"] for x in nuevos_anuncio), publicidad) if publicidad else NC
            roas_cob_coh = _div(sum(x["monto"] for x in p if x["estado"] == "pagado" and x["contrato_id"] in ids_coh and (x["fecha_pago"] is None or x["fecha_pago"] <= hoy)), publicidad) if publicidad else NC
        cac_pub = _div(publicidad, len(nuevos)) if nuevos and publicidad is not None else None
        costos_adq = [(publicidad or 0.0) if c_ == "publicidad" else por_cat.get(c_, 0.0) for c_ in ("publicidad", "directo", "fijo", "variable", "comision")]
        cac_full = _div(sum(costos_adq), len(nuevos)) if nuevos and costos_completos else None
        contrib = (cobrado - reemb - sum(calc.get(c_, 0.0) for c_ in ("directo", "variable", "comision"))) if costos_completos else None
        neto = (cobrado - reemb - sum(v for c_, v in calc.items() if c_ != "transferencia_socio")) if costos_completos else None
        margen_cli = _div(contrib, len(nuevos)) if contrib is not None and nuevos else None
        out[m] = {
            "ventas_contratadas": ventas, "ventas_contratadas_iniciales": ventas_ini, "clientes_nuevos": len(nuevos),
            "cobrado": cobrado, "reembolsos": reemb,
            "cobrado_neto_de_comisiones": neto_cobrado if pagados and len(con_neto) == len(pagados) else NC + f" (neto informado en {len(con_neto)} de {len(pagados)} pagos)",
            "pagos_parciales": sum(1 for x in pagados if x.get("pago_parcial") == "si"),
            "ticket_promedio_contratado": _div(ventas_ini, len(nuevos)) if nuevos else NC,
            "primer_pago_promedio": (sum(primeros) / len(primeros)) if primeros else NC,
            "saldo_pendiente_total": vencido + futuro, "vencido": vencido, "futuro_programado": futuro,
            "esperado_programado": esperado, "costos_por_categoria": por_cat,
            "publicidad_usada": publicidad, "publicidad_fuente": pub_info["fuente"], "publicidad_eva_parcial_no_usada": pub_info["eva_parcial_no_usada"],
            "clientes_nuevos_anuncio": len(nuevos_anuncio) if oportunidades is not None else None, "clientes_nuevos_sin_canal": len(sin_vinculo) if oportunidades is not None else None,
            "cac_publicitario": cac_pub if cac_pub is not None else NC,          # publicidad ÷ TODOS los clientes nuevos del período (cualquier canal)
            "cac_publicitario_atribuido": cac_at,                                  # publicidad ÷ clientes nuevos vinculados a anuncios (misma cohorte que el gasto)
            "roas_contratado_cohorte": roas_c_coh, "roas_cobrado_cohorte": roas_cob_coh,
            "cac_completo": cac_full if cac_full is not None else NC + " (Eva no declaró costos completos o no hay clientes nuevos)",
            "roas_contratado": _div(ventas, publicidad) if publicidad else NC,
            "roas_cobrado": _div(cobrado, publicidad) if publicidad else NC,
            "margen_contribucion": contrib if contrib is not None else NC + " (falta declaración de costos completos)",
            "utilidad_neta": neto if neto is not None else NC + " (falta declaración de costos completos)",
            "cac_payback_meses": _div(cac_full, margen_cli) if cac_full is not None and margen_cli not in (None, 0) else NC,
        }
        if gasto_meta_usd is not None and m == "USD" and pub_info["eva"] is not None:
            out[m]["diferencia_publicidad_eva_vs_meta"] = round(pub_info["eva"] - gasto_meta_usd, 2)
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


# ----------------------------------------------------------------------------- declaración de completitud (Eva)
def declaracion_costos(decl, desde, hasta):
    """¿Se puede habilitar CAC completo / margen / utilidad neta para la ventana desde-hasta? -> (habilitado, motivo).
    Una declaración genérica («costos_completos»: true) NO alcanza: hace falta período cubierto, categorías completas y fuentes."""
    if not isinstance(decl, dict) or not decl:
        return False, "Eva no cargó `declaracion.json`"
    if not decl.get("costos_completos"):
        return False, "la declaración no afirma que los costos estén completos"
    try:
        c_d, c_h = date.fromisoformat(str(decl.get("cubre_desde"))), date.fromisoformat(str(decl.get("cubre_hasta")))
    except ValueError:
        return False, "la declaración no indica el período que cubre (`cubre_desde` y `cubre_hasta`): una declaración genérica no habilita utilidad neta"
    if c_d > c_h:
        return False, "el período declarado es inválido (cubre_desde posterior a cubre_hasta)"
    if not (c_d <= desde and hasta <= c_h):
        return False, f"la declaración cubre {c_d} a {c_h}, que no incluye la ventana {desde} a {hasta}"
    cats = {str(c).lower() for c in (decl.get("categorias_completas") or [])}
    faltan = [c for c in CATEGORIAS_COSTO_REQUERIDAS if c not in cats]
    if faltan:
        return False, "la declaración no marca como completas estas categorías: " + ", ".join(faltan)
    if not [f for f in (decl.get("fuentes") or []) if str(f).strip()]:
        return False, "la declaración no indica las fuentes usadas (extractos, facturas, planilla…)"
    return True, "declaración con período, categorías y fuentes que cubren la ventana"


def leer_declaracion(base):
    ruta = Path(base) / "eva" / "declaracion.json"
    try:
        d = json.loads(ruta.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


# ----------------------------------------------------------------------------- conciliación Meta · Eva · Joan (sin duplicar costos)
def conciliar_costos(costos, entregables, gasto_meta_usd, desde, hasta, tolerancia=0.05, publicidad_declarada=False):
    """Reglas (una sola fuente por concepto; nunca se suman dos fuentes del mismo gasto):

    1. PUBLICIDAD: Eva reemplaza a Meta SOLO si declaró la publicidad completa para la ventana (`declaracion.json`). Una carga parcial de Eva no sustituye la inversión
       recuperada de Meta (que es la base), se informa como contraste y NO se suma. Sin Meta, Eva es la única fuente y se rotula como parcial.
       Una fila de Eva con origen «meta» es el mismo gasto que la API: se cuenta una vez, jamás Meta + Eva.
    2. COSTO DIRECTO por cliente: si Eva cargó filas `directo` para ese cliente, esa es la fuente; el `costos_directos` de Joan queda como contraste.
       Si Eva no cargó nada para ese cliente y Joan sí, se usa el de Joan (una sola vez) y se rotula como «fuente Joan».
    3. Dos filas con el mismo (origen, id_origen) son el mismo gasto: se cuenta una vez."""
    out = {"publicidad": {}, "directos": [], "directos_joan_usados": {}, "duplicados_origen": []}
    vistos = {}
    for x in costos:
        if x.get("id_origen"):
            k = (x.get("origen") or "otro", x["id_origen"])
            if k in vistos:
                out["duplicados_origen"].append({"origen": k[0], "id_origen": k[1], "costo_ids": [vistos[k], x["costo_id"]]})
            vistos.setdefault(k, x["costo_id"])
    costos = _sin_duplicados(costos)
    monedas = sorted({x["moneda"] for x in costos if x["categoria"] == "publicidad"} | ({"USD"} if gasto_meta_usd else set()))
    pub = {}
    for mon in monedas:
        info = publicidad_efectiva(costos, mon, gasto_meta_usd, desde, hasta, declarada=publicidad_declarada)
        if info["valor"] is not None:
            pub[mon] = info
    if pub:
        usd = pub.get("USD")
        out["publicidad"] = {"fuente": (usd or next(iter(pub.values())))["fuente"], "por_moneda": {m_: i["valor"] for m_, i in pub.items()}}
        if usd and usd["eva"] is not None and usd["meta"]:
            dif = usd["eva"] - usd["meta"]
            out["publicidad"].update({"meta_usd": usd["meta"], "eva_usd": usd["eva"], "diferencia_usd": round(dif, 2), "relativa": dif / usd["meta"],
                                      "coincide": abs(dif) <= tolerancia * usd["meta"], "eva_parcial_no_usada": usd["eva_parcial_no_usada"]})
    eva_dir = {}
    for x in costos:
        if x["categoria"] == "directo" and x.get("cliente_id"):
            v_ = _imputado(x, desde, hasta)
            eva_dir[(x["cliente_id"], x["moneda"])] = eva_dir.get((x["cliente_id"], x["moneda"]), 0.0) + v_
    eva_clientes = {c for c, _ in eva_dir}
    for e in entregables:
        if e.get("costos_directos") is None:
            continue
        c, mon = e["cliente_id"], e.get("moneda") or "sin moneda"
        if c in eva_clientes:
            out["directos"].append({"cliente_id": c, "moneda": mon, "fuente_usada": "Eva", "eva": eva_dir.get((c, mon)), "joan": e["costos_directos"],
                                    "diferencia": None if eva_dir.get((c, mon)) is None else round(eva_dir[(c, mon)] - e["costos_directos"], 2)})
        else:
            out["directos"].append({"cliente_id": c, "moneda": mon, "fuente_usada": "Joan", "eva": None, "joan": e["costos_directos"], "diferencia": None})
            out["directos_joan_usados"][mon] = out["directos_joan_usados"].get(mon, 0.0) + e["costos_directos"]
    return out


# ----------------------------------------------------------------------------- coherencia entre archivos
def inconsistencias(ing, tol=0.01):
    """Revisa relaciones entre archivos y dentro de cada fila. NO modifica nada: devuelve [{archivo, id, problema}]. Una fila inconsistente se informa, no se corrige."""
    def filas(n):
        return ing.get(n, {}).get("filas", []) if ing.get(n, {}).get("estado") == "ok" else None
    out = []

    def add(a, i, t):
        out.append({"archivo": a, "id": i, "problema": t})
    contratos, cuotas, pagos, opor = filas("eva/contratos"), filas("eva/cuotas"), filas("eva/pagos"), filas("joan/oportunidades")
    ids_ctr = {c["contrato_id"] for c in contratos} if contratos is not None else None
    ids_cuo = {c["cuota_id"] for c in cuotas} if cuotas is not None else None
    for c in contratos or []:
        if c["vigencia_desde"] and c["vigencia_hasta"] and c["vigencia_hasta"] < c["vigencia_desde"]:
            add("eva/contratos", c["contrato_id"], "vigencia_hasta anterior a vigencia_desde")
        if c["recurrente"] == "si" and (c["frecuencia_recurrente"] is None or c["importe_recurrente"] is None):
            add("eva/contratos", c["contrato_id"], "contrato recurrente sin frecuencia o sin importe recurrente")
        if c["recurrente"] == "no" and c["frecuencia_recurrente"]:
            add("eva/contratos", c["contrato_id"], "tiene frecuencia recurrente pero está marcado como no recurrente")
    for q in cuotas or []:
        if ids_ctr is not None and q["contrato_id"] not in ids_ctr:
            add("eva/cuotas", q["cuota_id"], f"el contrato {q['contrato_id']} no está en contratos.csv")
    for x in pagos or []:
        i = x["pago_id"]
        if ids_ctr is not None and x["contrato_id"] not in ids_ctr:
            add("eva/pagos", i, f"el contrato {x['contrato_id']} no está en contratos.csv")
        if x["cuota_id"] and ids_cuo is not None and x["cuota_id"] not in ids_cuo:
            add("eva/pagos", i, f"la cuota {x['cuota_id']} no está en cuotas.csv")
        if x["comision"] is not None and x["monto_neto"] is not None and abs(x["monto"] - x["comision"] - x["monto_neto"]) > tol:
            add("eva/pagos", i, "bruto − comisión no es igual al neto")
        if x["monto_neto"] is not None and x["monto_neto"] > x["monto"] + tol:
            add("eva/pagos", i, "el neto supera al bruto")
        if x["estado"] == "pagado" and x["fecha_pago"] is None:
            add("eva/pagos", i, "pagado sin fecha de pago")
        if (x["estado"] == "reembolsado" or x["reembolso_monto"]) and x["fecha_reembolso"] is None:
            add("eva/pagos", i, "reembolso sin fecha de reembolso")
        if x["reembolso_monto"] is not None and x["reembolso_monto"] > x["monto"] + tol:
            add("eva/pagos", i, "el reembolso supera al monto cobrado")
    if cuotas is not None and pagos is not None:
        pag = {}
        for x in pagos:
            if x["cuota_id"] and x["estado"] == "pagado":
                pag[x["cuota_id"]] = pag.get(x["cuota_id"], 0.0) + x["monto"]
        for q in cuotas:
            if pag.get(q["cuota_id"], 0.0) > q["monto_programado"] + tol:
                add("eva/cuotas", q["cuota_id"], "lo cobrado en la cuota supera al monto programado")
    ids_op = {o["oportunidad_id"] for o in opor} if opor is not None else None
    for n in ("joan/seguimientos", "joan/precall"):
        for f in filas(n) or []:
            if ids_op is not None and f["oportunidad_id"] not in ids_op:
                add(n, f.get("seguimiento_id") or f.get("precall_id"), f"la oportunidad {f['oportunidad_id']} no está en oportunidades.csv")
    for o in opor or []:
        i = o["oportunidad_id"]
        if o["aceptacion"] == "aceptada" and o["oferta_presentada"] != "si":
            add("joan/oportunidades", i, "aceptación registrada sin oferta presentada")
        if o["estado"] == "perdida" and not o["motivo_perdida"]:
            add("joan/oportunidades", i, "perdida sin motivo de pérdida")
        if o["estado"] != "perdida" and o["motivo_perdida"]:
            add("joan/oportunidades", i, "tiene motivo de pérdida pero el estado no es «perdida»")
        if o["estado"] == "abierta" and not (o["proxima_accion"] and o["fecha_proxima_accion"]):
            add("joan/oportunidades", i, "oportunidad abierta sin próxima acción y fecha")
        if o["asistencia"] == "asistio" and o["fecha_agenda"] is None:
            add("joan/oportunidades", i, "asistió pero no tiene fecha de agenda")
    mapa = filas("joan/mapa_identificadores")
    vistos = {}
    for m in mapa or []:
        for campo in ("lead_id", "oportunidad_id"):
            v_ = m.get(campo)
            if v_:
                k = (campo, v_)
                if k in vistos and (m["vigente_desde"], m["vigente_hasta"]) == vistos[k]:
                    add("joan/mapa_identificadores", v_, f"{campo} repetido con la misma vigencia: no queda claro el propietario efectivo")
                vistos.setdefault(k, (m["vigente_desde"], m["vigente_hasta"]))
        if m["vigente_desde"] and m["vigente_hasta"] and m["vigente_hasta"] < m["vigente_desde"]:
            add("joan/mapa_identificadores", m["lead_id"], "vigente_hasta anterior a vigente_desde")
    for h in filas("joan/hitos_entrega") or []:
        i = f"{h['cliente_id']}/{h['hito']}"
        if h["estado"] == "hecho" and h["fecha_real"] is None:
            add("joan/hitos_entrega", i, "hito hecho sin fecha real")
        if h["estado"] in ("pendiente", "bloqueado") and h["fecha_real"] is not None:
            add("joan/hitos_entrega", i, "tiene fecha real pero el estado no es «hecho»")
        if h["estado"] == "bloqueado" and not h["bloqueo"]:
            add("joan/hitos_entrega", i, "bloqueado sin descripción del bloqueo")
    for r in filas("joan/renovaciones") or []:
        i = r["contrato_id"] or r["cliente_id"]
        if r["renovacion_aceptada"] == "si" and r["renovacion_presentada"] == "no":
            add("joan/renovaciones", i, "aceptada sin haber sido presentada")
        if r["renovacion_cobrada"] == "si" and r["fecha_pago"] is None:
            add("joan/renovaciones", i, "renovación cobrada sin fecha de pago")
        if r["fecha_presentacion"] and r["fecha_aceptacion"] and r["fecha_aceptacion"] < r["fecha_presentacion"]:
            add("joan/renovaciones", i, "aceptación anterior a la presentación")
        if r["fecha_aceptacion"] and r["fecha_pago"] and r["fecha_pago"] < r["fecha_aceptacion"]:
            add("joan/renovaciones", i, "pago anterior a la aceptación")
    return out


# ----------------------------------------------------------------------------- Joan: hitos y canales vs CRM
def hitos(filas, hoy):
    """Por hito: fecha planificada vs real. Atraso = real − planificada (o hoy − planificada si sigue pendiente). Sin fecha planificada → «sin dato», no 0."""
    res = []
    for h in filas:
        pl, re_ = h["fecha_planificada"], h["fecha_real"]
        if h["estado"] == "no_aplica":
            atraso, est = None, "no aplica"
        elif re_ is not None and pl is not None:
            atraso, est = (re_ - pl).days, "hecho " + ("en término" if re_ <= pl else "con atraso")
        elif re_ is not None:
            atraso, est = None, "hecho (sin fecha planificada)"
        elif pl is not None:
            atraso = (hoy - pl).days
            est = "vencido sin hacer" if atraso > 0 else "en plazo"
        else:
            atraso, est = None, "sin fecha planificada"
        res.append({"cliente_id": h["cliente_id"], "hito": h["hito"], "estado": h["estado"], "situacion": est, "dias_atraso": atraso})
    return res


MAPEO_CANAL_CRM = {"agendas": lambda o: o["fecha_agenda"] is not None, "asistencias": lambda o: o["asistencia"] == "asistio",
                   "ofertas": lambda o: o["oferta_presentada"] == "si", "cierres": lambda o: o["aceptacion"] == "aceptada"}


def canales_vs_crm(canales_filas, oportunidades, desde, hasta):
    """Regla: `canales.csv` es un agregado diario; `oportunidades.csv` es el resultado individual. Para las etapas desde la agenda en adelante, si existen oportunidades
    de ese canal, manda el CRM individual y el agregado se muestra aparte como contraste; NUNCA se suman. -> lista por canal."""
    out = []
    for canal in sorted({f["canal"] for f in canales_filas} | {o["canal"] for o in oportunidades}):
        agg = {e: None for e in MAPEO_CANAL_CRM}
        for f in canales_filas:
            if f["canal"] == canal and desde <= f["fecha"] <= hasta:
                for e in agg:
                    if f.get(e) is not None:
                        agg[e] = (agg[e] or 0) + f[e]
        crm_filas = [o for o in oportunidades if o["canal"] == canal and desde <= o["fecha_alta"] <= hasta]
        crm = {e: sum(1 for o in crm_filas if fn(o)) for e, fn in MAPEO_CANAL_CRM.items()} if crm_filas else None
        out.append({"canal": canal, "agregado": agg, "crm_individual": crm, "oportunidades_crm": len(crm_filas),
                    "fuente_usada": "CRM individual (el agregado es contraste)" if crm else "agregado de canales.csv (no hay oportunidades individuales)",
                    "difieren": [e for e in agg if crm is not None and agg[e] is not None and agg[e] != crm[e]]})
    return out
