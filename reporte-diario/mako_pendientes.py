"""Matriz de pendientes técnicos y de correcciones (V4-a2).

Cuatro estados, sin ambigüedad:
- resuelto: se recuperó o se concilió con los datos de esta corrida.
- parcial: se recuperó una parte; lo que falta está dicho.
- bloqueado por acceso: existe la operación pero es «externa» (lectura en vivo de Meta/Cal.com con costo o efecto externo) y JuanFran no la autorizó, o no hay operación en la API.
- pendiente de datos externos: lo tiene otra persona o herramienta (Eva, Joan, Cal.com, Meta Ads Manager) y MaKo no lo guarda.

No contiene cifras del negocio: solo identificadores de operaciones del OpenAPI público de MaKo y estados."""
from __future__ import annotations

RESUELTO, PARCIAL, ACCESO, EXTERNO = "resuelto", "parcial", "bloqueado por acceso", "pendiente de datos externos"
ESTADOS = (RESUELTO, PARCIAL, ACCESO, EXTERNO)

# Operaciones que existen en la API pero son «externas» (consultan Meta/Cal.com en vivo): NO se llaman sin autorización expresa.
OPS_EXTERNAS_NO_LLAMADAS = {
    "ver_estado_meta": "estado en vivo de campañas, conjuntos y anuncios",
    "listar_anuncios_meta": "anuncios en vivo (estado de publicación, ids)",
    "listar_conjuntos_meta": "conjuntos en vivo (estado, presupuesto)",
    "ver_datos_campana_meta": "objetivo, optimización y presupuesto de una campaña",
    "ver_datos_conjunto_meta": "qué pide un conjunto (presupuesto, optimización)",
    "ver_publico_conjunto_meta": "segmentación actual de un conjunto",
    "listar_eventos_pixel_meta": "eventos activos del píxel (Schedule, QualifiedLead)",
    "listar_conversiones_meta": "conversiones personalizadas y su regla",
    "probar_capi_meta": "ENVÍA un evento de prueba a Meta: prohibido por las reglas del proyecto",
    "verificar_pagina_pixel": "verificación del píxel de una página: puede disparar eventos; no se llama",
}


def _c(concs, prefijo):
    """Estado de las conciliaciones cuyo id empieza con `prefijo`: 'ok' si todas cierran o están explicadas."""
    xs = [c for c in concs if c["id"].startswith(prefijo)]
    if not xs:
        return None
    return "no" if any(c["estado"] == "NO concilia" for c in xs) else ("explicada" if any(c["estado"] == "diferencia explicada" for c in xs) else "ok")


def matriz(D, N):
    concs = N["conciliaciones"] if N else []
    T = getattr(D, "tecnico", None) or {}
    px = T.get("pixel") or {}
    sin_tec = not T

    cons = getattr(D, "consistencia", None)
    fallas_cons = [c["descripcion"] for c in (cons or {}).get("controles", []) if c["estado"] != "ok"]

    def est_corr(prefijo, explicacion):
        r = _c(concs, prefijo)
        if r in ("ok", "explicada") and fallas_cons:
            # una incidencia no se declara resuelta si algún control de consistencia sigue fallando en cualquier sección
            return PARCIAL, f"conciliado, pero {len(fallas_cons)} control(es) de consistencia siguen en falla: no se declara resuelto. " + explicacion
        if r == "ok":
            return RESUELTO, explicacion
        if r == "explicada":
            return RESUELTO, explicacion + " (con diferencia explicada)"
        if r == "no":
            return PARCIAL, "NO concilia en esta corrida: la métrica queda rechazada. " + explicacion
        return PARCIAL, "no verificable con los datos de esta corrida. " + explicacion

    M = []
    A = M.append

    # ---- A. correcciones del brief V4-a2
    e, ev = est_corr("consultas", "contador único de consultas (Dashboard + operaciones) usado en cobertura, cierre y manifest")
    A(("corr", "Contador de consultas único (cobertura vs estado de fuentes)", e, ev, "—", "—"))
    e, ev = est_corr("leads_", "lista de leads en día Argentina contra el Dashboard, con el lead de borde UTC/Argentina identificado")
    A(("corr", "Leads recuperados individualmente vs Dashboard (UTC vs Argentina)", e, ev, "crm/leads + Dashboard `leads` por día", "—"))
    e, ev = est_corr("atrib_", "atribuidos + sin atribución = universo, contra las filas por anuncio del Dashboard")
    A(("corr", "Atribuidos / sin atribución consistentes en todas las secciones", e, ev, "crm/leads + ficha_lead", "—"))
    e, ev = est_corr("cuenta_", "cuenta = CI + P2P + desconocido; los anuncios de campañas sin clasificar se muestran aparte y no se asumen CI")
    A(("corr", "Gasto de campañas sin clasificar en la tabla de 90 días", e, ev, "Dashboard `meta`", "JuanFran / Joan: clasificar las campañas sin regla"))
    e, ev = est_corr("guion_", "guiones CI + anuncios CI sin guion = inversión CI, con fila de residuo por ventana")
    A(("corr", "Inversión que no figura en el desglose por guion", e, ev, "Dashboard `guiones` + ver_estado_analisis_guiones", "—"))
    e, ev = est_corr("r1_", "R1 del calendario contra metricas_negocio en el rango común")
    A(("corr", "R1: ventana de 90 días vs calendario — cobertura temporal real", e, ev + "; el calendario solo cubre desde su primer día", "llamadas_del_equipo + metricas_negocio", "—"))
    e, ev = est_corr("r2_", "R2 de metricas_negocio vs calendario en el rango común; las R2 anteriores al calendario son diferencia de cobertura")
    A(("corr", "R2: cobertura temporal del calendario", e, ev, "listar_eventos_agenda", "Responsable técnico: revisar si el evento R2 de Cal.com está vinculado a una etapa del CRM (observación; no es la causa probada)"))
    e, ev = est_corr("saldo_", "un solo modelo: flujo por vencimiento de la ventana y saldo al corte")
    A(("corr", "Saldos pendientes y cantidad de cuotas consistentes", e, ev, "Dashboard `revenue`/`pagos_estado` + cobranza", "—"))
    A(("corr", "Cierres, close rate, CAC y ROAS", PARCIAL, "La clave interna `ganado` ya no se presenta como cierre; ningún indicador de venta real se calcula. Venta cerrada = al menos un pago efectivo.",
       "—", "Eva: registro real de ventas y cobros"))

    # ---- B. pendientes técnicos (ítem 6)
    ext = lambda k: f"`{k}` es una operación externa (lectura en vivo): no se llamó sin autorización"
    A(("tec", "Estado de publicación de anuncios y conjuntos", ACCESO, ext("ver_estado_meta") + ". Hoy solo se sabe si cada anuncio tuvo gasto en la ventana.",
       "ver_estado_meta, listar_anuncios_meta, listar_conjuntos_meta", "JuanFran: autorizar la lectura en vivo de Meta"))
    A(("tec", "Presupuestos actuales", ACCESO, ext("ver_datos_campana_meta") + ".", "ver_datos_campana_meta, ver_datos_conjunto_meta", "JuanFran: autorizar la lectura en vivo de Meta"))
    A(("tec", "Fechas de lanzamiento", PARCIAL, "Se observa el primer día con gasto dentro de los 90 días consultados; el lanzamiento real y lo anterior requiere Meta. "
       "`listar_publicaciones_mako_meta` cubre solo lo publicado desde MaKo.", "listar_publicaciones_mako_meta (gratis), Dashboard", "JuanFran: autorizar Meta en vivo o exportar desde Ads Manager"))
    A(("tec", "Historial de cambios (presupuesto, creativos, pausas)", ACCESO, "La API de MaKo no expone el registro de actividad de Meta; `listar_incidentes_meta` solo informa incidentes de la cuenta.",
       "listar_incidentes_meta (incidentes, no cambios)", "Exportar el historial de actividad desde Meta Ads Manager"))
    A(("tec", "Rendimiento desde la última modificación", ACCESO, "Depende del historial de cambios, que no está disponible.", "—", "Mismo que el historial de cambios"))
    A(("tec", "Segmentación de cada conjunto", ACCESO, ext("ver_publico_conjunto_meta") + ".", "ver_publico_conjunto_meta", "JuanFran: autorizar Meta en vivo"))
    A(("tec", "Ubicaciones (placements)", ACCESO, "Ningún conjunto del Dashboard ni operación gratuita desglosa por ubicación.", "—", "Exportar desde Ads Manager (desglose por ubicación)"))
    A(("tec", "Dispositivos", PARCIAL, "Hay clics en la landing por dispositivo (Dashboard); no hay desglose de Meta por dispositivo.", "Dashboard `clics` por dispositivo", "Exportar desde Ads Manager"))
    A(("tec", "Alcance único real por ventana", PARCIAL, "Se estima impresiones ÷ frecuencia por anuncio y se rotula como estimado; el alcance diario no se suma como mensual y MaKo no guarda alcance único.",
       "ver_rendimiento_anuncios", "Meta en vivo con la ventana exacta (externo, no autorizado)"))
    A(("tec", "Eventos Schedule y QualifiedLead en Meta", ACCESO, ext("listar_eventos_pixel_meta") + ". Solo se conoce la conversión AGENDA que MaKo trae por anuncio.",
       "listar_eventos_pixel_meta, listar_conversiones_meta", "JuanFran: autorizar la lectura; responsable técnico: confirmar los eventos configurados"))
    A(("tec", "Booking UID de Cal.com", EXTERNO, "MaKo no lo expone en la ficha ni en el calendario; sin él no hay vínculo evento de Meta ↔ reserva.", "—", "Joan / responsable técnico: exportar Booking UID desde Cal.com o agregarlo al CRM"))
    A(("tec", "Event ID y origen (navegador/servidor) de los eventos de Meta", ACCESO, "`probar_capi_meta` envía eventos de prueba y está prohibida; el diagnóstico en Events Manager no está en MaKo.",
       "probar_capi_meta (no se llama)", "Responsable técnico: revisar Events Manager"))
    A(("tec", "Cancelaciones y reprogramaciones", PARCIAL, "El calendario de MaKo (`llamadas_del_equipo`) devuelve lo que Cal.com informa; al reagendar se pisa la fecha y no queda historial. Hay un indicio por etapa «Reprogramar».",
       "llamadas_del_equipo, ficha_lead", "Joan / responsable técnico: exportar eventos de Cal.com con cancelaciones y reprogramaciones"))
    A(("tec", "Pre-call (preparación y confirmación previa)", EXTERNO, "MaKo no tiene un campo de pre-call estructurado.", "—", "Joan"))
    A(("tec", "IDs estables de cliente y de vendedor", PARCIAL, "Los leads, campañas y anuncios tienen ID estable. Closers y clientes del Dashboard salen anonimizados («Closer N») y sin mapa a su ID estable.",
       "Dashboard `closer`, cartera", "Joan: mapa cliente/closer ↔ ID estable"))

    # ---- C. píxel, VSL
    if sin_tec:
        A(("vsl", "Versión del píxel instalada vs vigente", PARCIAL, "No se pudo leer el estado del píxel en esta corrida.", "ver_estado_pixel, ver_novedades_pixel", "—"))
    else:
        A(("vsl", "Versión del píxel instalada vs vigente", RESUELTO if px.get("instalada") and px.get("actual") else PARCIAL,
           "Se documenta la diferencia de versión y las mejoras que MaKo informa (`novedades_pixel`, solo lectura). No se modificó ninguna configuración.",
           "ver_estado_pixel, ver_novedades_pixel", "Responsable técnico: confirmar la versión instalada, actualizar el VSL declarado en MaKo y fechas de instalación/publicación"))
    A(("vsl", "Fecha de publicación verificada del video nuevo", EXTERNO, "MaKo no expone fecha de publicación; solo se observa el primer día con plays.", "listar_videos_landing", "Responsable técnico"))
    A(("vsl", "Conversión individual visitante → agenda", EXTERNO, "No existe vínculo individual (MaKo no expone el ID del visitante ni el Booking UID): no se calcula.", "—", "Responsable técnico"))
    # ---- D. cierre técnico: todo se deriva de lo medido en la corrida, no se declara a mano
    hist = getattr(D, "historia", None) or {}
    A(("cierre", "Histórico diario automático (último reporte válido, mismas fechas)", RESUELTO if hist.get("estado") == "ok" else PARCIAL,
       (f"se comparó contra el corte {(hist.get('elegido') or {}).get('corte')}; las versiones anteriores del mismo corte se conservan en `versiones/`" if hist.get("estado") == "ok"
        else f"hoy no hubo con qué comparar: {hist.get('mensaje') or hist.get('estado') or 'sin historial'}"),
       "salidas/ y salidas/_historial/", "Duet: restaurar `_historial/` desde Drive antes de correr" if hist.get("estado") != "ok" else "—"))
    tr = [t for t in (getattr(D, "tracking", {}) or {}).values() if t.get("visitante")]
    con_lista = sum(1 for t in tr if "pv_compacto" in t)
    recort = sum(1 for t in tr if t.get("eventos_recortados"))
    if tr and con_lista == len(tr) and not recort:
        e_utm, ev_utm = RESUELTO, "todas las interacciones se separan en previas y posteriores a la captura del lead"
    elif con_lista:
        e_utm, ev_utm = PARCIAL, f"interacciones separadas en previas/posteriores; {recort} lead(s) con historial recortado a 60 eventos: la primera UTM observada puede no ser la primera real"
    else:
        e_utm, ev_utm = PARCIAL, "esta corrida no trae la lista de eventos: la UTM no se separa en antes/después de la captura de datos"
    A(("cierre", "UTM primera/última observadas y antes/después de la captura de datos (≠ reserva confirmada)", e_utm, ev_utm, "tracking_lead", "MaKo: ampliar el tope de 60 eventos" if recort else "—"))
    pw = ((getattr(D, "landing", None) or {}).get("por_ventana") or {})
    multi = [w for w, v_ in pw.items() if sum(1 for x in (v_.get("videos") or []) if ((x.get("todos") or {}).get("arrancaron") or 0) > 0) > 1]
    A(("cierre", "VSL: personas únicas entre videos", PARCIAL if multi else RESUELTO,
       ("MaKo no cruza personas entre videos: en " + ", ".join(multi) + " la tasa es una cota (mínimo = video con más personas, máximo = suma)") if multi else "una sola versión con inicios en todas las ventanas: sin doble conteo",
       "retencion_landing + Dashboard visitas", "MaKo: exponer visitor_id por reproducción" if multi else "—"))
    exp = any(x.get("expuestos") is not None for v_ in pw.values() for x in (v_.get("videos") or []))
    A(("cierre", "VSL: visitantes expuestos por versión (su período de uso ∩ ventana)", PARCIAL,
       "se calcula con visitantes únicos de la página durante el período observado de uso de cada versión; no es exposición individual" if exp else "esta corrida no trae la exposición por versión", "Dashboard visitas filtrado por página",
       "Responsable técnico: fecha de publicación verificada de cada versión"))
    ing = getattr(D, "ingesta", None) or {}
    for quien, pref in (("Eva", "eva/"), ("Joan", "joan/")):
        total = [k for k in ing if k.startswith(pref)]
        faltan = [k for k in total if ing[k]["estado"] != "ok"]
        A(("cierre", f"Datos de {quien} cargados en `entradas/{pref}`", EXTERNO if faltan else RESUELTO,
           (f"{len(faltan)} de {len(total)} archivos sin cargar; las plantillas completas con ejemplos y reglas están en `plantillas/{pref}`" if faltan else "todos los archivos cargados"),
           "plantillas/" + pref, quien))
    return [dict(zip(("area", "item", "estado", "evidencia", "operacion", "responsable"), x)) for x in M]


def resumen(m):
    out = {e: 0 for e in ESTADOS}
    for x in m:
        out[x["estado"]] += 1
    return out


# ----------------------------------------------------------------------------- lectura en vivo de Meta: lista exacta para autorizar
# (id de operación, método y ruta del OpenAPI público de MaKo, para qué se necesita, cuántas consultas, qué pendiente cierra)
# Clase del OpenAPI: «externo» = MaKo consulta a Meta en el momento. El OpenAPI no declara un precio en dinero para esta clase: costo «no informado por MaKo»;
# sí consume cuota de la API de Meta de la cuenta (lecturas, sin escritura). Ninguna de estas operaciones modifica campañas, presupuestos ni públicos.
LECTURA_PURA = [
    ("ver_estado_meta", "GET", "/api/v1/ads/estado", "Estado operativo de la cuenta y de cada campaña (activa/pausada/en revisión), objetivo y presupuesto diario", "1", "Estado de publicación y presupuestos actuales"),
    ("listar_conjuntos_meta", "GET", "/api/v1/ads/conjuntos", "Estado, presupuesto diario y fase de aprendizaje de cada conjunto (una sola llamada para toda la cuenta)", "1", "Estado y presupuestos"),
    ("listar_anuncios_meta", "GET", "/api/v1/ads/anuncios", "Estado efectivo de cada anuncio y problemas de entrega (una sola llamada para toda la cuenta)", "1", "Estado de publicación de anuncios"),
    ("ver_datos_campana_meta", "GET", "/api/v1/ads/campanas/{campaignId}", "Objetivo, CBO/ABO y optimización real de cada campaña de CI", "N_CAMPANAS", "Presupuestos y objetivo de optimización"),
    ("ver_datos_conjunto_meta", "GET", "/api/v1/ads/conjuntos/{adsetId}", "Meta de optimización de cada conjunto de CI", "N_CONJUNTOS", "Optimización por conjunto"),
    ("ver_publico_conjunto_meta", "GET", "/api/v1/ads/conjuntos/{adsetId}/segmentacion", "Segmentación completa de cada conjunto de CI (lugares, edades, intereses, públicos)", "N_CONJUNTOS", "Segmentación"),
    ("listar_pixeles_meta", "GET", "/api/v1/ads/pixeles", "Obtener el ID del píxel para poder consultar sus eventos", "1", "Prerrequisito de la lectura de eventos"),
    ("listar_eventos_pixel_meta", "GET", "/api/v1/ads/pixeles/{pixel}/eventos", "Qué eventos recibió el píxel en 30 días (PageView, Lead, Schedule…)", "1", "Eventos Schedule / QualifiedLead en Meta"),
    ("listar_conversiones_meta", "GET", "/api/v1/ads/conversiones", "Conversiones personalizadas y la regla de cada una (¿las «agendas» de Meta son reservas reales?)", "1", "Qué mide realmente el evento AGENDA"),
]
# Pueden disparar eventos o enviar algo: NO se piden ni se llaman, aunque sean GET.
PUEDEN_DISPARAR_EVENTOS = [
    ("probar_capi_meta", "GET", "/api/v1/integraciones/meta/prueba-capi", "ENVÍA un evento de prueba al píxel de Meta (efecto externo)"),
    ("verificar_pagina_pixel", "GET", "/api/v1/landing/pixel/verificacion", "Verifica una página con el píxel; regla del proyecto: no se llama porque puede registrar actividad"),
    ("contar_eventos_prueba", "GET", "/api/v1/landing/pixel/pruebas/{prueba}/eventos", "Cuenta eventos de una prueba del píxel; solo tiene sentido después de disparar una prueba"),
    ("ver_diagnostico_landing", "GET", "/api/v1/landing/landings/diagnostico", "Diagnóstico de una landing: clase «gratis», pero lo excluyen las reglas del proyecto por si dispara un análisis de la página en el momento"),
]


def lista_accesos_meta(n_campanas=None, n_conjuntos=None):
    """Filas de la lista exacta de lecturas en vivo de Meta. N_CAMPANAS/N_CONJUNTOS se reemplazan por el conteo real si se conoce.
    -> (filas_lectura, total_consultas o None si algún conteo se desconoce, filas_no_pedidas)."""
    filas, total, desconocido = [], 0, False
    for op, met, ruta, para, cant, cierra in LECTURA_PURA:
        if cant == "N_CAMPANAS":
            q = n_campanas
        elif cant == "N_CONJUNTOS":
            q = n_conjuntos
        else:
            q = int(cant)
        if q is None:
            desconocido = True
        else:
            total += q
        filas.append({"operacion": op, "metodo": met, "ruta": ruta, "para_que": para, "consultas": q if q is not None else cant, "clase": "externo (lectura en vivo)",
                      "costo": "no informado por MaKo (sin precio en dinero en el OpenAPI; consume cuota de lectura de la API de Meta)", "cierra": cierra, "modifica_algo": "no"})
    return filas, (None if desconocido else total), [dict(zip(("operacion", "metodo", "ruta", "motivo"), x)) for x in PUEDEN_DISPARAR_EVENTOS]
