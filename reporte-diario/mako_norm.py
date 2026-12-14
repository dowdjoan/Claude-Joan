"""Capa normalizada única del reporte (V4-a2).

Todo lo que el reporte muestra sobre leads, atribución, trazabilidad, consultas, guiones, reuniones y cobros sale de acá:
se calcula UNA vez y las secciones, los CSV y los JSON solo lo leen. Las conciliaciones son identidades explícitas
(partes + residuo): si una no cierra, la métrica afectada se marca «rechazada» y se informa la diferencia.

Solo trabaja sobre datos ya extraídos (sin red) y no guarda nombres, teléfonos ni emails de leads."""
from __future__ import annotations

from collections import Counter

NEG_CI, NEG_P2P, NEG_DESC = "CI", "P2P", "desconocido"
SIN_ATRIB = "sin atribución a campaña"
ESTADOS_CONCILIACION = ("concilia", "diferencia explicada", "NO concilia", "no verificable")


def num(x):
    try:
        return None if x is None else float(x)
    except (TypeError, ValueError):
        return None


def _r(x, k=2):
    return None if x is None else round(x, k)


# ----------------------------------------------------------------------------- consultas (contador único)
def consultas(D, llamadas_http=None):
    """Un único contador: cada GET a MaKo registrado en `D.registro`."""
    reg = list(getattr(D, "registro", []) or [])
    ops = Counter(r.get("op") for r in reg if r.get("tipo") == "op")
    dash = [r for r in reg if r.get("tipo") == "dash"]
    fallidas = [r for r in reg if not r.get("ok")]
    return {"total": len(reg), "dashboard": len(dash), "dashboard_filtradas": sum(1 for r in dash if r.get("filtrada")),
            "operaciones": sum(ops.values()), "por_operacion": dict(sorted(ops.items())),
            "con_error": len(fallidas), "llamadas_http": llamadas_http if llamadas_http is not None else len(reg),
            "reintentos_http": (llamadas_http - len(reg)) if llamadas_http is not None else None}


# ----------------------------------------------------------------------------- lead normalizado
def _utm_txt(u):
    return None if not u else {"campana_id": u.get("campana_id"), "anuncio_id": u.get("anuncio_id"), "conjunto_id": u.get("conjunto_id")}


def _ts(x):
    from datetime import datetime, timezone
    if not x:
        return None
    try:
        t = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def interacciones_vs_captura(tr, fecha_alta=None):
    """Separa las páginas vistas del historial según el momento de CAPTURA de los datos del lead (`dejo_sus_datos`, con hora) o, si falta,
    según su día de alta (UTC, sin hora). **El momento de la reserva confirmada es otra cosa**: MaKo solo informa su día (`fecha_agenda`) y nunca se usa como corte.
    -> {"referencia", "previas", "mismo_dia", "posteriores", "determinable", "tipo_referencia"} con listas de pageviews (ts, c, a, u), de la más antigua a la más reciente.
    Con el día de alta solo, lo del mismo día queda «mismo día»: su orden NO se puede determinar y no se usa para atribuir.
    Sin lista de eventos (extracción anterior) o sin ninguna referencia: no determinable (listas vacías y `referencia` lo dice)."""
    pv = (tr or {}).get("pv_compacto")
    if pv is None:
        return {"referencia": "no determinable: la extracción no guardó la lista de eventos", "tipo_referencia": "ninguna", "previas": [], "mismo_dia": [], "posteriores": [], "determinable": False}
    pvs = sorted(((_ts(p["ts"]), p) for p in pv if _ts(p["ts"])), key=lambda x: x[0])
    ref = _ts((tr or {}).get("dejo_datos_ts"))
    if ref:
        return {"referencia": "hora exacta en que el lead dejó sus datos (captura; no es el momento de la reserva)", "tipo_referencia": "captura con hora", "determinable": True,
                "previas": [p for t, p in pvs if t <= ref], "mismo_dia": [], "posteriores": [p for t, p in pvs if t > ref]}
    if fecha_alta:
        d = str(fecha_alta)[:10]
        return {"referencia": "solo el día de alta del lead (sin hora de captura): lo del mismo día no se puede ordenar", "tipo_referencia": "día de alta", "determinable": True,
                "previas": [p for t, p in pvs if t.date().isoformat() < d], "mismo_dia": [p for t, p in pvs if t.date().isoformat() == d],
                "posteriores": [p for t, p in pvs if t.date().isoformat() > d]}
    return {"referencia": "no determinable: ni hora de captura ni día de alta", "tipo_referencia": "ninguna", "previas": [], "mismo_dia": [], "posteriores": [], "determinable": False}


interacciones_vs_reserva = interacciones_vs_captura   # nombre anterior (compatibilidad); el segundo argumento es ahora el día de ALTA, no el de reserva


def _utm_de(pv_lista, ultimo):
    c = [p for p in pv_lista if p["u"]]
    if not c:
        return None
    p = c[-1] if ultimo else c[0]
    return {"ts": p["ts"], "campana_id": p["c"], "anuncio_id": p["a"]}


def coincidencia(declarado_ad, declarado_camp, tr, inter=None):
    """Compara el anuncio declarado por MaKo contra las UTM del historial. No asume que una diferencia sea un error.
    Si se conoce la separación antes/después de la captura, SOLO cuentan las UTM previas: una interacción posterior nunca explica cómo llegó el lead."""
    if not tr or not tr.get("visitante"):
        return "sin visitante vinculado", "sin visitante"
    if inter is not None and inter.get("determinable"):
        pri, ult = _utm_de(inter["previas"], False), _utm_de(inter["previas"], True)
        ads = {str(p["a"]) for p in inter["previas"] if p["u"] and p["a"]}
        post_ads = {str(p["a"]) for p in inter["posteriores"] + inter["mismo_dia"] if p["u"] and p["a"]}
        if not pri:
            if post_ads:
                return "las UTM de anuncio son todas posteriores a la captura de datos (o del mismo día sin hora): no explican la adquisición", "sin UTM previa"
            return "sin UTM de anuncio en los eventos leídos", "sin UTM"
    else:
        ult, pri = (tr.get("utm_ultima") or {}).get("utm"), (tr.get("utm_primera") or {}).get("utm")
        ads = {str(a) for a in (tr.get("anuncios_utm") or [])}
        post_ads = set()
        if not ult and not pri:
            return "sin UTM de anuncio en los eventos leídos", "sin UTM"
    if not declarado_ad:
        return "sin anuncio declarado en la ficha", "sin declarado"
    d = str(declarado_ad)
    solo_post = d in post_ads and d not in ads
    if solo_post:
        return "el anuncio declarado solo aparece en interacciones posteriores a la captura de datos: no se atribuye la adquisición", "difiere: solo posterior"
    if ult and str(ult.get("anuncio_id")) == d:
        return ("coincide con la última UTM previa" + (" (única UTM)" if len(ads) <= 1 else " (hubo otras UTM antes)")), "coincide"
    if pri and str(pri.get("anuncio_id")) == d:
        return "coincide solo con la PRIMERA UTM observada (la última previa es de otro anuncio)", "difiere: multi-toque"
    if d in ads:
        return "el declarado aparece en una visita intermedia, no es ni la primera ni la última UTM previa", "difiere: multi-toque"
    mismo_camp = declarado_camp and ult and str(ult.get("campana_id")) == str(declarado_camp)
    if mismo_camp:
        return "ninguna UTM coincide con el anuncio declarado (misma campaña, otro anuncio)", "difiere: misma campaña"
    return "ninguna UTM coincide con el anuncio declarado (otra campaña)", "difiere: otra campaña"




def asistencia_estado(asistio, fecha_r1, ayer):
    """Cuatro estados excluyentes: asistió / no vino / sin marcar (la reunión ya pasó) / aún no ocurrió (hoy o futura) / sin fecha de R1."""
    if asistio is True:
        return "asistió"
    if asistio is False:
        return "no vino"
    if not fecha_r1:
        return "sin fecha de R1"
    if ayer and fecha_r1 > ayer:
        return "aún no ocurrió"
    return "sin marcar (la reunión ya pasó)"


ASISTENCIA_ESTADOS = ("asistió", "no vino", "sin marcar (la reunión ya pasó)", "aún no ocurrió", "sin fecha de R1")
MARCAS = ("sí", "no", "pendiente")


def dimensiones(filas, D, w):
    """Etapa actual, marca de calificación y asistencia son TRES dimensiones distintas del mismo lead. Cada una es una partición del universo
    (suma = universo) y se cruzan sin mezclarse. Nada de esto es una pérdida confirmada ni una venta."""
    en = leads_en(filas, D, w)
    marca = Counter(f["calificado"] for f in en)
    etapa = Counter(f["etapa"] or "sin dato" for f in en)
    asist = Counter(f["asistencia_estado"] for f in en)
    cruce_em = Counter((f["etapa"] or "sin dato", f["calificado"]) for f in en)
    cruce_ea = Counter((f["etapa"] or "sin dato", f["asistencia_estado"]) for f in en)
    cruce_ma = Counter((f["calificado"], f["asistencia_estado"]) for f in en)
    sub = sum(1 for f in en if f["calificado"] == "sí" and f["asistencia_estado"] == "asistió")
    return {"ventana": w, "universo": len(en), "marca": {k: marca.get(k, 0) for k in MARCAS}, "etapa": dict(etapa),
            "asistencia": {k: asist.get(k, 0) for k in ASISTENCIA_ESTADOS},
            "etapa_x_marca": {f"{e}|{m}": c for (e, m), c in cruce_em.items()},
            "etapa_x_asistencia": {f"{e}|{a}": c for (e, a), c in cruce_ea.items()},
            "marca_x_asistencia": {f"{m}|{a}": c for (m, a), c in cruce_ma.items()},
            "calificado_si_y_asistio": sub, "calificado_si": marca.get("sí", 0),
            "calificados_sin_asistencia_registrada": sorted(f["lead_id"] for f in en if f["calificado"] == "sí" and f["asistencia_estado"] != "asistió")}


def leads(D, clasif):
    """Una fila por lead con todo lo que se sabe de él, sin datos personales."""
    uni = getattr(D, "universo", {}) or {}
    tr_all = getattr(D, "tracking", {}) or {}
    etiquetas = {}
    for w, (d, h) in D.vent.items():
        etiquetas[w] = (d.isoformat(), h.isoformat())
    filas = []
    ayer = D.vent["ayer"][1].isoformat() if "ayer" in D.vent else None
    for i, x in sorted(uni.items(), key=lambda t: (t[1]["alta"], t[0]), reverse=True):
        fi = x.get("ficha") or {}
        tr = tr_all.get(i) or {}
        cid, aid = fi.get("campana_id"), fi.get("anuncio_id")
        origen = str(fi.get("origen") or "")
        if cid is None and origen.isdigit():
            cid = origen
        neg = clasif.por_id(cid) if cid else SIN_ATRIB
        if aid and cid:
            cat = f"anuncio {neg}"
        elif cid:
            cat = f"solo campaña {neg}"
        else:
            cat = f"sin anuncio: origen «{origen or 'sin dato'}»"
        inter = interacciones_vs_captura(tr, x.get("alta_utc", x["alta"])) if tr.get("visitante") else None
        texto_coin, clase_coin = coincidencia(aid, cid, tr, inter)
        up, ul = tr.get("utm_primera") or {}, tr.get("utm_ultima") or {}
        upp, ulp = (_utm_de(inter["previas"], False), _utm_de(inter["previas"], True)) if inter and inter["determinable"] else (None, None)
        videos = tr.get("videos") or []
        cobrado = num(x.get("cobrado_usd"))
        asistio = fi.get("asistio_j1")
        fila = {
            "lead_id": i, "alta_art": x["alta"], "alta_utc": x.get("alta_utc", x["alta"]), "alta_fuente": x.get("alta_fuente", "lista (UTC)"),
            "banda": None, "etapa": x.get("etapa"), "etapa_key": x.get("etapa_key"), "estado": x.get("estado"),
            "negocio": neg, "categoria_atribucion": cat, "origen": origen or None,
            "campana_declarada": cid, "anuncio_declarado": aid,
            "visitante_vinculado": "sí" if tr.get("visitante") else ("no" if i in tr else "sin dato"),
            "visitante_id": "no expuesto por MaKo", "visitas": tr.get("visitas"),
            "primera_visita": tr.get("primera_visita"), "ultima_visita": tr.get("ultima_visita"),
            "eventos_leidos": tr.get("eventos_n"), "eventos_tope": tr.get("eventos_tope"),
            "historial_recortado": ("sí (límite de eventos alcanzado)" if tr.get("eventos_recortados") else ("no" if tr.get("visitante") else None)),
            "cobertura_historial": tr.get("cobertura_historial") if tr.get("visitante") else None,
            "utm_primera_campana": up.get("utm", {}).get("campana_id") if up else None,
            "utm_primera_anuncio": up.get("utm", {}).get("anuncio_id") if up else None,
            "utm_primera_ts": up.get("ts") if up else None,
            "utm_ultima_campana": ul.get("utm", {}).get("campana_id") if ul else None,
            "utm_ultima_anuncio": ul.get("utm", {}).get("anuncio_id") if ul else None,
            "utm_ultima_ts": ul.get("ts") if ul else None,
            "utm_primera_previa_anuncio": upp["anuncio_id"] if upp else None, "utm_primera_previa_ts": upp["ts"] if upp else None,
            "utm_ultima_previa_anuncio": ulp["anuncio_id"] if ulp else None, "utm_ultima_previa_ts": ulp["ts"] if ulp else None,
            "interacciones_previas": len(inter["previas"]) if inter and inter["determinable"] else None,
            "interacciones_mismo_dia": len(inter["mismo_dia"]) if inter and inter["determinable"] else None,
            "interacciones_posteriores": len(inter["posteriores"]) if inter and inter["determinable"] else None,
            "referencia_captura": inter["referencia"] if inter else None,
            "anuncios_utm_distintos": len(tr.get("anuncios_utm") or []) if tr.get("visitante") else None,
            "pageviews_fbclid_sin_utm": tr.get("pageviews_con_fbclid_sin_utm"),
            "coincidencia": texto_coin, "coincidencia_clase": clase_coin,
            "plays_registrados": tr.get("plays") if tr.get("visitante") else None,
            "autoplay": "no distinguible por lead (tracking_lead no lo separa)" if tr.get("visitante") else None,
            "retencion_max_pct": tr.get("max_pct") if tr.get("visitante") else None,
            "video_ids": ";".join(str(v.get("id")) for v in videos if v.get("id")) or None,
            "fecha_reserva": fi.get("fecha_agenda"), "booking_uid": "no expuesto por MaKo", "fecha_r1": fi.get("fecha_j1"),
            "asistencia_r1": "asistió" if asistio is True else ("no vino" if asistio is False else "sin marcar"),
            "asistencia_estado": asistencia_estado(asistio, fi.get("fecha_j1"), ayer),
            "calificado": "sí" if fi.get("calificado") is True else ("no" if fi.get("calificado") is False else "pendiente"),
            "cobrado_registrado_usd": cobrado,
            "pago_registrado": "sí (sin corroboración de Eva)" if (cobrado or 0) > 0 else "sin pago registrado en MaKo",
        }
        filas.append(fila)
    return filas


def leads_en(filas, D, w):
    d, h = (x.isoformat() for x in D.vent[w])
    return [f for f in filas if d <= f["alta_art"] <= h]


def bordes_utc_art(filas, D, ventanas):
    """Leads cuya fecha UTC y fecha Argentina difieren y cuyo día cae distinto respecto del borde de cada ventana."""
    out = []
    for w in ventanas:
        d, h = (x.isoformat() for x in D.vent[w])
        for f in filas:
            en_art = d <= f["alta_art"] <= h
            en_utc = d <= f["alta_utc"] <= h
            if en_art != en_utc:
                out.append({"ventana": w, "lead_id": f["lead_id"], "alta_utc": f["alta_utc"], "alta_art": f["alta_art"],
                            "cuenta_en": "lista (UTC)" if en_utc else "Dashboard (Argentina)"})
    return out


def discrepancias(filas, D, ventana="ult90"):
    """Leads con UTM de anuncio distinta del anuncio declarado, con su patrón (sin asumir error)."""
    out = []
    for f in leads_en(filas, D, ventana):
        if f["coincidencia_clase"].startswith("difiere"):
            ts_u, ts_d = f.get("utm_ultima_ts"), f.get("ultima_visita")
            out.append({k: f[k] for k in ("lead_id", "alta_art", "negocio", "campana_declarada", "anuncio_declarado", "utm_primera_campana",
                                          "utm_primera_anuncio", "utm_ultima_campana", "utm_ultima_anuncio", "anuncios_utm_distintos",
                                          "visitas", "coincidencia", "coincidencia_clase", "historial_recortado", "origen")})
    return out


# ----------------------------------------------------------------------------- atribución por ventana
def atribucion(filas, D, w):
    en = leads_en(filas, D, w)
    cats = Counter(f["categoria_atribucion"] for f in en)
    con_anuncio = [f for f in en if f["anuncio_declarado"] and f["campana_declarada"]]
    t = D.t(w, "crm_total")
    total_dash = num((t or {}).get("tot", {}).get("leads"))
    ta = D.t(w, "crm_anuncio")
    filas_dash = {str(f["k"]): num(f["v"].get("leads")) or 0 for f in (ta["filas"] if ta else [])}
    sin_dato_dash = filas_dash.get("(sin dato)", 0)
    atrib_dash = sum(v for k, v in filas_dash.items() if k != "(sin dato)")
    return {"ventana": w, "universo": len(en), "categorias": dict(cats), "atribuidos_lista": len(con_anuncio),
            "sin_atribucion_lista": len(en) - len(con_anuncio), "total_dashboard": total_dash,
            "atribuidos_dashboard": atrib_dash, "sin_dato_dashboard": sin_dato_dash,
            "dashboard_truncado": bool(ta and ta.get("fuera")),
            "leads_meta_reportados": num(((D.t(w, "meta_total") or {}).get("tot") or {}).get("leads"))}


# ----------------------------------------------------------------------------- guiones
def guiones(D, w, ci_gasto):
    t = D.t(w, "guion_retencion")
    if not t:
        return None
    suma = sum(num(f["v"].get("gasto")) or 0 for f in t["filas"])
    return {"ventana": w, "filas": len(t["filas"]), "gasto_guiones_ci": _r(suma), "gasto_ci": _r(ci_gasto),
            "residuo_sin_guion": _r(None if ci_gasto is None else ci_gasto - suma), "truncada": bool(t.get("fuera"))}


# ----------------------------------------------------------------------------- reuniones
def reuniones_cobertura(D):
    cal = getattr(D, "cal", None) or {}
    out = {"calendario_desde": cal.get("min"), "calendario_hasta": cal.get("max"), "filas": cal.get("n"), "por_tipo": cal.get("por_tipo")}
    ventanas = {}
    for w, (d, h) in D.vent.items():
        if w == "ayer_previo":
            continue
        ini = d.isoformat()
        if not cal.get("min"):
            est = "sin calendario"
        elif ini >= cal["min"]:
            est = "completa"
        else:
            est = f"parcial: el calendario empieza el {cal['min']}"
        ventanas[w] = est
    out["ventanas"] = ventanas
    # contraste en el rango común calendario ↔ metricas_negocio
    cmp = cal.get("cmp") or {}
    if cmp and cal.get("min"):
        rows = [x for x in D.reuniones if x.get("reunion") == "R1" and cal["cmp_desde"] <= (x.get("fecha") or "") <= cal["cmp_hasta"]]
        est = Counter(x.get("estado") for x in rows)
        out["contraste_rango_comun"] = {
            "desde": cal["cmp_desde"], "hasta": cal["cmp_hasta"],
            "R1": {"programadas": (len(rows), num(cmp.get("j1_programadas"))),
                   "realizadas": (est.get("Asistió", 0), num(cmp.get("j1_realizadas"))),
                   "no_vino": (est.get("No vino", 0), num(cmp.get("j1_noshow"))),
                   "sin_marcar": (est.get("Sin marcar", 0), num(cmp.get("j1_sin_marcar")))},
            "R2": {"programadas": (sum(1 for x in D.reuniones if x.get("reunion") == "R2" and cal["cmp_desde"] <= (x.get("fecha") or "") <= cal["cmp_hasta"]),
                                   num(cmp.get("j2_programadas"))),
                   "realizadas": (None, num(cmp.get("j2_realizadas")))}}
    return out


# ----------------------------------------------------------------------------- cobros: modelo único
def finanzas(D, ventanas):
    """Flujo por ventana (cuotas con vencimiento dentro de la ventana) y saldo al corte (stock), de la MISMA fuente."""
    flujo = {}
    for w in ventanas:
        rev = D.t(w, "revenue_total")
        pe = D.t(w, "pagos_estado")
        ing = D.op_json(w, "ingresos") or {}
        filas = pe["filas"] if pe else []
        flujo[w] = {
            "monto_programado": _r(sum(num(f["v"].get("monto")) or 0 for f in filas)) if pe else None,
            "cobrado_de_cuotas_de_la_ventana": _r(sum(num(f["v"].get("cobrado")) or 0 for f in filas)) if pe else None,
            "pendiente_de_cuotas_de_la_ventana": _r(sum(num(f["v"].get("pendiente")) or 0 for f in filas)) if pe else None,
            "cuotas_en_ventana": int(sum(num(f["v"].get("pagos")) or 0 for f in filas)) if pe else None,
            "cuotas_cobradas_dashboard": num((rev or {}).get("tot", {}).get("cuotas_cobradas")),
            "cuotas_pendientes_dashboard": num((rev or {}).get("tot", {}).get("cuotas_pendientes")),
            "pendiente_dashboard": num((rev or {}).get("tot", {}).get("pendiente")),
            "cobrado_por_fecha_de_pago": num(ing.get("cash_cobrado_usd")),
            "vendido_registrado": num(ing.get("sold_usd")),
            "primeros_pagos": num(ing.get("clientes_con_primer_pago_en_ventana")),
            "referencia_mako_outstanding_sin_tope": num(ing.get("outstanding_usd")),
        }
    cu = D.est_t("cobranza_urgencia")
    cc = D.est_t("cobranza_cliente")
    stock = {"pendiente_total": num((cu or {}).get("tot", {}).get("pendiente")), "clientes_con_saldo": num((cu or {}).get("tot", {}).get("clientes")),
             "por_urgencia": {f["k"]: {"pendiente": num(f["v"].get("pendiente")), "clientes": num(f["v"].get("clientes"))} for f in (cu["filas"] if cu else [])},
             "por_cliente_pendiente": _r(sum(num(f["v"].get("pendiente")) or 0 for f in (cc["filas"] if cc else []))) if cc else None,
             "clientes_filas": len([f for f in (cc["filas"] if cc else []) if (num(f["v"].get("pendiente")) or 0) > 0]) if cc else None}
    return {"flujo": flujo, "stock": stock}


# ----------------------------------------------------------------------------- conciliaciones
def _c(id_, titulo, partes, esperado, obtenido, tol=0.01, nota="", metricas=None, explicada=False, unidad="n"):
    resid = None if (esperado is None or obtenido is None) else _r(obtenido - esperado)
    if resid is None:
        est = "no verificable"
    elif abs(resid) <= tol:
        est = "concilia"
    else:
        est = "diferencia explicada" if explicada else "NO concilia"
    return {"id": id_, "titulo": titulo, "partes": partes, "esperado": esperado, "obtenido": obtenido, "residuo": resid,
            "estado": est, "nota": nota, "metricas_afectadas": metricas or [], "unidad": unidad}


def conciliaciones(D, N, ci_fn, p2p_fn, desc_fn, ventanas):
    """Identidades que deben cerrar. Cada una trae partes y residuo; las que no cierran rechazan las métricas afectadas."""
    out = []
    # 1. contador de consultas
    c = N["consultas"]
    cob = D.cov.resumen() if hasattr(D.cov, "resumen") else {}
    out.append(_c("consultas", "Contador único de consultas: Dashboard + operaciones = total",
                  [("Dashboard", c["dashboard"]), ("Operaciones", c["operaciones"])], c["total"], c["dashboard"] + c["operaciones"],
                  nota=f"Llamadas HTTP incluidas reintentos: {c['llamadas_http']}.", metricas=["consultas"]))
    # 2. cuenta = CI + P2P + desconocido, por ventana y nivel
    for w in ventanas:
        cuenta = D.tot(w, "meta_total", "gasto")
        partes = [("CI", ci_fn(D, w, "gasto")), ("P2P", p2p_fn(D, w)), ("desconocido", desc_fn(D, w))]
        tot = sum(p[1] or 0 for p in partes)
        out.append(_c(f"cuenta_{w}", f"Cuenta publicitaria = CI + P2P + desconocido ({w})", partes, cuenta, _r(tot), tol=0.05,
                      metricas=["gasto_ci", "gasto_p2p", "gasto_cuenta"], unidad="usd"))
    # 3. guiones + sin guion = CI
    for w in ventanas:
        g = guiones(D, w, ci_fn(D, w, "gasto"))
        if g:
            out.append(_c(f"guion_{w}", f"Guiones CI + anuncios sin guion = inversión CI ({w})",
                          [("Guiones CI", g["gasto_guiones_ci"]), ("Anuncios CI sin guion", g["residuo_sin_guion"])], g["gasto_ci"],
                          _r((g["gasto_guiones_ci"] or 0) + (g["residuo_sin_guion"] or 0)), tol=0.05, metricas=["guiones"], unidad="usd"))
    # 4. leads
    for w in ventanas:
        a = N["atribucion"][w]
        out.append(_c(f"leads_{w}", f"Leads de la lista (día Argentina) = leads del Dashboard ({w})",
                      [("Lista, día Argentina", a["universo"])], a["total_dashboard"], a["universo"], tol=0, metricas=["leads"]))
        if not a["dashboard_truncado"]:
            out.append(_c(f"atrib_{w}", f"Atribuidos + sin atribución = universo; atribuidos de la lista = filas por anuncio del Dashboard ({w})",
                          [("Atribuidos (lista)", a["atribuidos_lista"]), ("Sin atribución (lista)", a["sin_atribucion_lista"]),
                           ("Filas por anuncio (Dashboard)", a["atribuidos_dashboard"]), ("«(sin dato)» (Dashboard)", a["sin_dato_dashboard"])],
                          a["atribuidos_dashboard"], a["atribuidos_lista"], tol=0, metricas=["leads_atribuidos", "leads_sin_atribucion"]))
    # 4b. etapa, marca de calificación y asistencia: tres particiones del mismo universo y su concordancia con el Dashboard
    for w in ventanas:
        dm = N["dimensiones"][w]
        u = dm["universo"]
        out.append(_c(f"marca_{w}", f"Marca de calificación (sí + no + pendiente) = universo de leads ({w})",
                      [(k, v_) for k, v_ in dm["marca"].items()], u, sum(dm["marca"].values()), tol=0, metricas=["calificacion"]))
        out.append(_c(f"etapa_{w}", f"Etapa actual (suma de etapas) = universo de leads ({w})",
                      [("Etapas distintas", len(dm["etapa"]))], u, sum(dm["etapa"].values()), tol=0, metricas=["calificacion"]))
        out.append(_c(f"asistencia_{w}", f"Asistencia (asistió + no vino + sin marcar + aún no ocurrió + sin fecha) = universo de leads ({w})",
                      [(k, v_) for k, v_ in dm["asistencia"].items()], u, sum(dm["asistencia"].values()), tol=0, metricas=["asistencia"]))
        cal_d = num(((D.t(w, "crm_total") or {}).get("tot") or {}).get("calificados"))
        if cal_d is not None:
            out.append(_c(f"calificados_{w}", f"Calificados del Dashboard = leads con marca «sí» en la lista individual ({w})",
                          [("Marca «sí» (lista)", dm["marca"]["sí"])], cal_d, dm["marca"]["sí"], tol=0, metricas=["calificacion"]))
        asi_d = num(((D.t(w, "crm_total") or {}).get("tot") or {}).get("asistencias"))
        if asi_d is not None:
            out.append(_c(f"asistieron_{w}", f"Asistieron (Dashboard, por alta) = leads con asistencia «asistió» en la lista individual ({w})",
                          [("«asistió» (lista)", dm["asistencia"]["asistió"])], asi_d, dm["asistencia"]["asistió"], tol=0, metricas=["asistencia"]))
        out.append(_c(f"califsubconj_{w}", f"Numerador ⊆ denominador: calificados «sí» que además asistieron = calificados «sí» ({w})",
                      [("Calificados «sí» que asistieron", dm["calificado_si_y_asistio"])], dm["calificado_si"], dm["calificado_si_y_asistio"], tol=0,
                      nota="Si no cierra, «calificados ÷ asistieron» mezcla poblaciones distintas y no es una tasa (leads «sí» sin asistencia registrada: "
                           + (", ".join(str(i) for i in dm["calificados_sin_asistencia_registrada"]) or "ninguno") + ").", metricas=["calificado_subconjunto"]))
    # 5. reuniones: calendario vs metricas_negocio en el rango común
    rc = N["reuniones"].get("contraste_rango_comun")
    if rc:
        for k, (cal, mn) in rc["R1"].items():
            out.append(_c(f"r1_{k}", f"R1 {k.replace('_', ' ')}: calendario = metricas_negocio en {rc['desde']}..{rc['hasta']}",
                          [("Calendario", cal)], mn, cal, tol=0, metricas=["r1_" + k]))
        p, m = rc["R2"]["programadas"]
        out.append(_c("r2_programadas", f"R2 programadas: calendario = metricas_negocio en {rc['desde']}..{rc['hasta']}",
                      [("Calendario", p)], m, p, tol=0,
                      nota="Si en el rango común hay R2 en una fuente y no en la otra, el calendario no las lista (el evento de R2 de Cal.com no está vinculado a una etapa del CRM: "
                           "observación a verificar). Las R2 anteriores al primer día del calendario son una diferencia de cobertura.", metricas=["r2"], explicada=True))
    # 6. cobros
    f = N["finanzas"]
    pt, pc = f["stock"]["pendiente_total"], f["stock"]["por_cliente_pendiente"]
    out.append(_c("saldo_stock", "Saldo pendiente al corte = suma de saldos por cliente",
                  [("Suma por cliente", pc)], pt, pc, tol=0.01, metricas=["pendiente"], unidad="usd"))
    venc = f["stock"]["por_urgencia"].get("Vencida", {}).get("pendiente")
    wmax = "ult90"
    if wmax in f["flujo"] and venc is not None:
        out.append(_c("saldo_vencido_vs_ventana", "Saldo vencido al corte = pendiente de cuotas vencidas con vencimiento en los últimos 90 días",
                      [("Pendiente de cuotas de la ventana", f["flujo"][wmax]["pendiente_de_cuotas_de_la_ventana"])], venc,
                      f["flujo"][wmax]["pendiente_de_cuotas_de_la_ventana"], tol=0.01,
                      nota="Solo cierra si ninguna cuota vencida es anterior a la ventana.", metricas=["pendiente"], unidad="usd"))
    for w in ventanas:
        fl = f["flujo"].get(w)
        if fl and fl["cuotas_pendientes_dashboard"] is not None and fl["cuotas_en_ventana"] is not None:
            esperado = (fl["cuotas_cobradas_dashboard"] or 0) + (fl["cuotas_pendientes_dashboard"] or 0)
            out.append(_c(f"cuotas_{w}", f"Cuotas cobradas + pendientes = cuotas con vencimiento en la ventana ({w})",
                          [("Cobradas", fl["cuotas_cobradas_dashboard"]), ("Pendientes", fl["cuotas_pendientes_dashboard"])],
                          fl["cuotas_en_ventana"], esperado, tol=0, metricas=["cuotas"]))
    return out


def rechazadas(concs):
    """Métricas rechazadas = las afectadas por conciliaciones que NO cierran."""
    r = {}
    for c in concs:
        if c["estado"] == "NO concilia":
            for m in c["metricas_afectadas"]:
                r.setdefault(m, []).append(f"{c['titulo']}: diferencia {c['residuo']}")
    return r


# Métricas NO CALCULABLES por falta de información (no es una inconsistencia: faltan los datos y alguien tiene que aportarlos).
# Distintas de las RECHAZADAS (hay datos pero una identidad no cierra). Cada una dice qué falta y quién lo aporta.
NO_CALCULABLES = [
    {"metrica": "Tasa de cierre real", "motivo": "falta información", "falta": "pagos efectivos por cliente (primer pago, fecha, importe) y su vínculo con el lead", "quien": "Eva (plantillas de pagos) + Joan (mapa de identificadores)"},
    {"metrica": "CAC real", "motivo": "falta información", "falta": "ventas cerradas reales y costos de adquisición completos (publicidad, comisiones, equipo)", "quien": "Eva"},
    {"metrica": "ROAS real", "motivo": "falta información", "falta": "cobros reales atribuibles al período y a la campaña", "quien": "Eva + Joan"},
    {"metrica": "Margen de contribución", "motivo": "falta información", "falta": "costos directos de entrega y costos operativos con período de imputación", "quien": "Eva + Joan"},
    {"metrica": "Beneficio neto", "motivo": "falta información", "falta": "declaración de completitud de costos con período, categorías y fuentes", "quien": "Eva"},
    {"metrica": "Pérdida confirmada de oportunidades", "motivo": "falta información", "falta": "motivo y fecha de pérdida registrados por el responsable de cada oportunidad", "quien": "Joan"},
]


# Nombre lógico de la identidad -> claves de `MET` (incluye los ratios derivados). «NO_TABLERO»: afectan tablas que no son métricas del tablero.
MAPA_METRICAS = {
    "consultas": [], "guiones": [], "cuotas": [], "leads_sin_atribucion": [],
    "gasto_ci": ["gasto_ci", "cpc_enlace_ci", "cpm_ci", "costo_vista_meta_ci", "costo_agenda_meta_ci", "costo_lead_atrib_ci", "costo_lead_cota_inf_ci", "costo_agenda_atrib_ci"],
    "gasto_p2p": ["gasto_p2p"], "gasto_cuenta": ["gasto_cuenta"],
    "leads": ["leads"],
    "calificacion": ["calif_alta", "conv_calif"], "calificado_subconjunto": ["conv_calif"], "asistencia": ["asist_alta", "conv_asist"],
    "leads_atribuidos": ["leads_atrib_ci", "agendas_atrib_ci", "leads_sin_campana", "costo_lead_atrib_ci", "costo_lead_cota_inf_ci", "costo_agenda_atrib_ci"],
    "r1_programadas": ["r1_prog", "show_piso", "cobertura_marcado"], "r1_realizadas": ["r1_real", "show_piso", "show_marcadas", "cobertura_marcado"],
    "r1_no_vino": ["r1_noshow", "show_marcadas", "cobertura_marcado"], "r1_sin_marcar": ["r1_sinmarcar"],
    "r2": ["r2_prog", "r2_real"], "pendiente": ["pendiente", "saldo_pendiente_corte"],
}


def rechazar(MET, N, ventanas):
    """Aplica el rechazo: toda métrica afectada por una identidad que NO cierra queda sin valor (None) en la ventana de esa identidad.
    -> lista de (métrica, ventana, motivo)."""
    aplicado = []
    ordenadas = sorted(ventanas, key=len, reverse=True)
    for c in N["conciliaciones"]:
        if c["estado"] != "NO concilia":
            continue
        w = next((x for x in ordenadas if c["id"].endswith("_" + x)), None)
        for nombre in c["metricas_afectadas"]:
            for m in MAPA_METRICAS.get(nombre, [nombre]):
                if m in MET:
                    for ww in ([w] if w else list(MET[m])):
                        if ww in MET[m]:
                            MET[m][ww] = (None, None, None)
                            aplicado.append((m, ww, f"{c['titulo']}: diferencia {c['residuo']} (afecta «{nombre}»)"))
    return aplicado


def construir(D, clasif, ci_fn, p2p_fn, desc_fn, ventanas, llamadas_http=None, bandas=None):
    N = {"consultas": consultas(D, llamadas_http)}
    filas = leads(D, clasif)
    for f in filas:
        f["banda"] = (bandas or {}).get(f["etapa_key"])
    N["leads"] = filas
    ws = [w for w in ventanas if w in D.vent]
    N["atribucion"] = {w: atribucion(filas, D, w) for w in ws}
    N["dimensiones"] = {w: dimensiones(filas, D, w) for w in ws}
    N["bordes_utc_art"] = bordes_utc_art(filas, D, ws)
    N["discrepancias"] = discrepancias(filas, D, "ult90")
    N["reuniones"] = reuniones_cobertura(D)
    N["finanzas"] = finanzas(D, ws)
    N["guiones"] = {w: guiones(D, w, ci_fn(D, w, "gasto")) for w in ws}
    N["conciliaciones"] = conciliaciones(D, N, ci_fn, p2p_fn, desc_fn, ws)
    N["rechazadas"] = rechazadas(N["conciliaciones"])
    return N
