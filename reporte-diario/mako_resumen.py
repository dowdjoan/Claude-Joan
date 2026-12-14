"""Resumen ejecutivo de una página: lógica pura (sin red, sin archivos) para que se pueda probar.

Separa estrictamente dos cosas que no se mezclan:
- ALERTAS DE CALIDAD (¿puedo confiar en el dato?): estado por departamento e incidencias materiales.
- TENDENCIAS COMERCIALES (¿qué se mueve en el negocio?): solo cambios con base suficiente, nunca un % grande sobre una base chica.
"""
from __future__ import annotations

import math

CONFIABLE, RESERVAS, NO_DISPONIBLE = "confiable", "con reservas", "no disponible"

# Pisos de base para hablar de una variación. Un cambio relativo solo se informa si AMBOS períodos tienen al menos esta base.
PISO_CONTEO = 10          # eventos, leads, visitas, reuniones…
PISO_USD = 50.0           # montos en dólares
PISO_DENOMINADOR = 20     # denominador de un ratio (visitantes, impresiones en miles no aplica: se usa el conteo base)
UMBRAL_CAMBIO_PCT = 20.0


def evaluar_cambio(fmt, a, b, den_a=None, den_b=None):
    """Variación de `a` (actual) contra `b` (previo). -> dict {apto, pct, base, motivo}.
    No apto = base insuficiente o previo en cero: se muestra como «base insuficiente», no como un porcentaje."""
    if a is None or b is None:
        return {"apto": False, "pct": None, "base": None, "motivo": "sin dato en alguno de los dos períodos"}
    if den_a is not None or den_b is not None:           # ratio: manda el denominador
        base = min(den_a or 0, den_b or 0)
        piso, unidad = PISO_DENOMINADOR, "denominador"
    elif fmt == "usd":
        base, piso, unidad = min(abs(a), abs(b)), PISO_USD, "USD"
    else:
        base, piso, unidad = min(abs(a), abs(b)), PISO_CONTEO, "unidades"
    if b == 0 or base < piso:
        return {"apto": False, "pct": None, "base": base, "motivo": f"base insuficiente ({base:g} {unidad}; mínimo {piso:g}) en el período más chico"}
    pct = (a - b) / abs(b) * 100
    return {"apto": True, "pct": pct, "base": base, "motivo": ""}


def puntaje(ev):
    """Orden de las tendencias: tamaño del cambio ponderado por la base (log), para que 40 % sobre 300 gane a 300 % sobre 12."""
    return abs(ev["pct"]) * math.log10(1 + ev["base"])


def top_tendencias(candidatos, n=5):
    """candidatos: [{etiqueta, ventana, familia, fmt, a, b, den_a, den_b}]. -> las n mejores, una por familia, solo aptas y con |cambio| ≥ umbral."""
    aptos = []
    for c in candidatos:
        ev = evaluar_cambio(c["fmt"], c["a"], c["b"], c.get("den_a"), c.get("den_b"))
        if ev["apto"] and abs(ev["pct"]) >= UMBRAL_CAMBIO_PCT:
            aptos.append((puntaje(ev), c, ev))
    aptos.sort(key=lambda x: -x[0])
    vistos, out = set(), []
    for _, c, ev in aptos:
        if c["familia"] in vistos:
            continue
        vistos.add(c["familia"])
        out.append({**c, **ev})
        if len(out) == n:
            break
    return out


_CRM = ("conv_", "calif", "asist", "r1_", "r2_", "show_", "cobertura_marcado", "leads", "agendas", "etapa_", "cierres", "ganados")
_FIN = ("vendido", "cobrado", "pendiente", "saldo_", "primeros_pagos")
_LAN = ("vsl", "play", "ret_", "visitas", "visitantes", "autoplay", "tasa_final")


def depto_de_metrica(clave):
    """A qué departamento pertenece una métrica rechazada (para no cargarle a Marketing lo que es del CRM)."""
    c = str(clave)
    if c.startswith(_FIN):
        return "Finanzas (cobros reales, costos)"
    if c.startswith(_CRM):
        return "CRM y embudo comercial"
    if c.startswith(_LAN):
        return "Landing y VSL"
    return "Marketing pago (Meta)"


def _problemas(cob):
    return sum(cob.get(k, 0) for k in ("no_coinciden", "truncadas", "con_errores"))


def calidad_departamentos(s):
    """-> [(departamento, estado, motivo)] a partir de las señales ya medidas. Nada de esto es opinión: cada estado sale de una condición."""
    out = []
    # Marketing pago
    cm = s["cob_areas"].get("marketing", {})
    mot, est = [], CONFIABLE
    if _problemas(cm):
        est = RESERVAS
        mot.append(f"{_problemas(cm)} verificaciones de cobertura no coinciden")
    if s["campanas_sin_clasificar"]:
        est = RESERVAS
        mot.append(f"{s['campanas_sin_clasificar']} campañas sin clasificar quedan fuera de los ratios de CI")
    rm = [k for k in s["rechazadas"] if depto_de_metrica(k) == "Marketing pago (Meta)"]
    if rm:
        est = RESERVAS
        mot.append("métricas rechazadas: " + ", ".join(rm[:3]))
    out.append(("Marketing pago (Meta)", est, "; ".join(mot) or "cobertura completa y conciliada"))
    # Landing / VSL
    cl = s["cob_areas"].get("landing", {})
    mot, est = [], CONFIABLE
    if _problemas(cl):
        est = RESERVAS
        mot.append("cobertura incompleta")
    rl = [k for k in s["rechazadas"] if depto_de_metrica(k) == "Landing y VSL"]
    if rl:
        est = RESERVAS
        mot.append("métricas rechazadas: " + ", ".join(rl[:3]))
    if not s.get("vsl_sin_doble_conteo", False):
        est = RESERVAS
        mot.append("tasas de VSL aproximadas en las ventanas con más de un video (MaKo no cruza personas entre videos): se informan como cota inferior y superior")
    if s.get("pixel_desalineado"):
        est = RESERVAS
        mot.append("versión del píxel instalada distinta de la vigente")
    out.append(("Landing y VSL", est, "; ".join(mot) or "completa"))
    # CRM / embudo
    cc = s["cob_areas"].get("crm", {})
    mot, est = [], CONFIABLE
    if _problemas(cc):
        est = RESERVAS
        mot.append("cobertura de leads incompleta")
    rc = [k for k in s["rechazadas"] if depto_de_metrica(k) == "CRM y embudo comercial"]
    if rc:
        est = RESERVAS
        mot.append("métricas rechazadas: " + ", ".join(rc[:3]))
    if s["calificados_sin_asistencia"]:
        est = RESERVAS
        mot.append(f"{s['calificados_sin_asistencia']} lead(s) calificados sin asistencia registrada")
    if s.get("r1_sin_marcar_pct") is not None and s["r1_sin_marcar_pct"] >= 20:
        est = RESERVAS
        mot.append(f"{s['r1_sin_marcar_pct']:.0f} % de las reuniones pasadas sin asistencia marcada")
    out.append(("CRM y embudo comercial", est, "; ".join(mot) or "completo"))
    # Atribución
    mot, est = [], CONFIABLE
    if s.get("sin_atribucion_pct") is not None and s["sin_atribucion_pct"] >= 10:
        est = RESERVAS
        mot.append(f"{s['sin_atribucion_pct']:.0f} % de los leads sin anuncio atribuido")
    if s.get("tracking_recortado"):
        est = RESERVAS
        mot.append(f"{s['tracking_recortado']} leads con historial de eventos recortado (60 eventos): primera UTM observable ≠ primera real")
    if not s.get("pre_post_reserva", False):
        est = RESERVAS
        mot.append("no se separa aún qué interacciones fueron antes o después de la captura de datos")
    out.append(("Atribución", est, "; ".join(mot) or "completa"))
    # Finanzas
    if not s["eva_cargado"]:
        out.append(("Finanzas (cobros reales, costos)", NO_DISPONIBLE, "Eva no cargó contratos, pagos ni costos: solo hay lo registrado en MaKo"))
    elif [k for k in s["rechazadas"] if depto_de_metrica(k) == "Finanzas (cobros reales, costos)"]:
        out.append(("Finanzas (cobros reales, costos)", RESERVAS, "métricas rechazadas: " + ", ".join(k for k in s["rechazadas"] if depto_de_metrica(k) == "Finanzas (cobros reales, costos)")))
    elif not s["declaracion_habilitada"]:
        out.append(("Finanzas (cobros reales, costos)", RESERVAS, "hay cobros cargados pero sin declaración de costos completos con período: no hay utilidad neta"))
    else:
        out.append(("Finanzas (cobros reales, costos)", CONFIABLE, "cargadas y con declaración vigente"))
    # Clientes / entrega
    out.append(("Clientes y entrega", CONFIABLE if s["joan_cargado"] else NO_DISPONIBLE,
                "hitos, renovaciones y resultados cargados por Joan" if s["joan_cargado"] else "Joan no cargó hitos de entrega, renovaciones ni resultados: MaKo solo informa cartera y cobranza"))
    return out


def incidentes(s, n=5):
    """Hasta n incidencias MATERIALES de calidad, por orden de gravedad. Cada una dice qué es y qué se hace con la cifra afectada."""
    c = []
    for d in s["controles_fallas"]:
        c.append(f"Control automático en falla: {d}. El reporte no puede declararse consistente.")
    if s["rechazadas"]:
        c.append("Métricas rechazadas porque una identidad no cierra: " + ", ".join(s["rechazadas"]) + ". No se muestran como cifra.")
    p = _problemas(s["cob"])
    if p:
        c.append(f"{p} verificaciones de cobertura sin coincidir (de {s['cob'].get('entradas', 0)}). El detalle afectado se muestra rotulado como incompleto.")
    if s["consultas_con_error"]:
        c.append(f"{s['consultas_con_error']} consultas con error: lo que dependía de ellas figura como «sin dato».")
    if s["calificados_sin_asistencia"]:
        c.append(f"{s['calificados_sin_asistencia']} lead(s) marcados «sí» calificados sin asistencia registrada: la conversión calificados ÷ asistieron se rechaza.")
    if s["campanas_sin_clasificar"]:
        c.append(f"{s['campanas_sin_clasificar']} campañas sin clasificar: su inversión queda como «desconocido» y no entra a ningún ratio de CI.")
    if s.get("hist_correcciones_fuente"):
        c.append(f"{s['hist_correcciones_fuente']} valores ya informados cambiaron en la fuente para la misma fecha (corrección retroactiva, no un dato nuevo).")
    if s.get("sin_atribucion_pct") is not None and s["sin_atribucion_pct"] >= 10:
        c.append(f"{s['sin_atribucion_pct']:.0f} % de los leads de 28 días sin anuncio atribuido: el costo por lead atribuido subestima el total.")
    return c[:n]


ORDEN_PEND = {"pendiente de datos externos": 0, "bloqueado por acceso": 1, "parcial": 2}
ORDEN_RESP = ("eva", "joan", "juanfran", "responsable técnico")


def pendientes_prioritarios(pend, n=5):
    """Regla (explícita): primero lo que bloquea los KPI de dinero y de cierre (Eva), después el embudo comercial (Joan), después accesos (JuanFran) y lo técnico;
    dentro de cada grupo, «pendiente de datos externos» → «bloqueado por acceso» → «parcial». Los resueltos no entran."""
    def clave(x):
        r = (x.get("responsable") or "").lower()
        g = next((i for i, k in enumerate(ORDEN_RESP) if k in r), len(ORDEN_RESP))
        return (g, ORDEN_PEND.get(x["estado"], 9))
    abiertos = [x for x in pend if x["estado"] != "resuelto"]
    return sorted(abiertos, key=clave)[:n]
