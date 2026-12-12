#!/usr/bin/env python3
"""Extractor y generador del reporte diario de Código Inmobiliario.

SOLO LECTURA: únicamente hace GET a operaciones de una lista cerrada (ALLOWED).
Cualquier otra cosa lanza error antes de enviar nada.

Uso:
    python3 mako_extract.py                    # extrae y genera el reporte de hoy
    python3 mako_extract.py --fecha 2026-12-13 # simula otra fecha "hoy" (zona Argentina)
    python3 mako_extract.py --solo-plan        # imprime ventanas y llamadas, sin red

Autenticación:
    - Si existe la variable MAKO_TOKEN se envía como "Authorization: Bearer ...".
    - Si no existe, no se envía nada (en las sesiones de Claude lo inyecta el proxy).
    El token NUNCA se escribe en disco ni en el reporte.

Salidas (carpeta salidas/, ignorada por git porque puede traer datos de leads):
    salidas/YYYY-MM-DD/raw.json      respuestas crudas + estado + encabezados
    salidas/YYYY-MM-DD/reporte.md    reporte con estructura fija A–G
    salidas/YYYY-MM-DD/datos.csv     todos los valores numéricos, formato largo
"""
import argparse
import csv
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = "https://hola-mako.com"
API_VERSION = "2026-10-08"
USER_AGENT = "codigo-inmobiliario-reporte-diario/1.0"
TZ = ZoneInfo("America/Argentina/Buenos_Aires")
MIN_INTERVALO = 0.6  # s entre pedidos => ~100/min, bajo el tope de 120/min por workspace
AQUI = Path(__file__).resolve().parent

# Lista cerrada de operaciones. Todas son GET, costo "gratis" según el OpenAPI.
# clave -> (ruta, parámetros fijos)
ALLOWED = {
    # --- con rango desde/hasta: se piden una vez por ventana ---
    "metricas_negocio":            ("/api/v1/metricas/numeros", {"grano": "dia", "formato": "json"}),
    "resumir_marketing_periodo":   ("/api/v1/metricas/marketing/resumen", {}),
    "ver_revenue_periodo":         ("/api/v1/metricas/ingresos", {}),
    "analisis_negocio":            ("/api/v1/metricas/analisis", {}),
    "comparar_agendas_meta_crm":   ("/api/v1/metricas/agendas/comparacion", {}),
    "diagnosticar_funnel":         ("/api/v1/metricas/embudo/etapas", {}),
    "ver_embudo_comercial_maduro": ("/api/v1/metricas/cohortes/maduras", {}),
    "embudo_closing":              ("/api/v1/closing/embudo", {}),
    "metricas_closers":            ("/api/v1/closing/closers", {}),
    "ver_rendimiento_anuncios":    ("/api/v1/ads/estadisticas/anuncios", {"limite": "100"}),
    "ver_cuadrante_retencion":     ("/api/v1/ads/estadisticas/retencion", {}),
    # --- estado actual / sin rango: se piden una vez por corrida ---
    "ver_mrr_activo":              ("/api/v1/metricas/mrr", {}),
    "ver_cac_mensual":             ("/api/v1/metricas/cac/meses", {"meses": "6"}),
    "ver_cac_acumulado":           ("/api/v1/metricas/cac", {}),
    "ver_ciclo_venta":             ("/api/v1/metricas/ciclo-venta", {}),
    "ver_distribucion_pipeline":   ("/api/v1/metricas/pipeline", {}),
    "detectar_fatiga_adsets":      ("/api/v1/metricas/conjuntos-anuncios/fatigados", {}),
    "listar_campanas_meta":        ("/api/v1/ads/campanas", {}),
    "listar_incidentes_meta":      ("/api/v1/ads/incidentes", {"limite": "50"}),
    "listar_cobros_pendientes":    ("/api/v1/cobros/cobros", {"estado": "pendiente", "limite": "100"}),
    "contar_leads_por_etapa":      ("/api/v1/crm/estadisticas/leads", {}),
    "reuniones_proximas":          ("/api/v1/crm/reuniones/proximas", {"dias": "7"}),
    "tiempo_primer_contacto":      ("/api/v1/crm/primer-contacto", {"dias": "28"}),
    "ver_serie_vsl":               ("/api/v1/metricas/vsl/plays", {"dias": "90"}),
    "listar_landings":             ("/api/v1/landing/landings", {}),
    "ver_estado_pixel":            ("/api/v1/landing/pixel/estado", {}),
    "ver_integraciones":           ("/api/v1/integraciones/servicios", {}),
    "ver_tablero_kpis":            ("/api/v1/general/kpis/tablero", {}),
    "listar_objetivos":            ("/api/v1/general/objetivos", {}),
    "ver_capacidad_instalada":     ("/api/v1/general/capacidad", {}),
    "ver_moneda_negocio":          ("/api/v1/cobros/moneda", {}),
    "ver_zona_horaria_workspace":  ("/api/v1/equipo/negocio/zona-horaria", {}),
    "ver_catalogo_dashboard":      ("/api/v1/metricas/dashboard/catalogo", {"seccion": "conjuntos", "formato": "json"}),
}
CON_RANGO = [
    "metricas_negocio", "resumir_marketing_periodo", "ver_revenue_periodo", "analisis_negocio",
    "comparar_agendas_meta_crm", "diagnosticar_funnel", "ver_embudo_comercial_maduro",
    "embudo_closing", "metricas_closers", "ver_rendimiento_anuncios", "ver_cuadrante_retencion",
]
SIN_RANGO = [k for k in ALLOWED if k not in CON_RANGO]


# ----------------------------------------------------------------------------- ventanas
def ventanas(hoy: date) -> dict:
    """Todas las ventanas del reporte, en días completos de la zona Argentina."""
    ayer = hoy - timedelta(days=1)
    primero_mes = hoy.replace(day=1)
    fin_mes_ant = primero_mes - timedelta(days=1)
    primero_mes_ant = fin_mes_ant.replace(day=1)
    dias_acum = (ayer - primero_mes).days + 1 if ayer >= primero_mes else 0
    v = {
        "ayer": (ayer, ayer),
        "ayer_previo": (ayer - timedelta(days=1), ayer - timedelta(days=1)),  # para detectar correcciones
        "ult7": (ayer - timedelta(days=6), ayer),
        "ult7_previos": (ayer - timedelta(days=13), ayer - timedelta(days=7)),
        "ult28": (ayer - timedelta(days=27), ayer),
        "ult28_previos": (ayer - timedelta(days=55), ayer - timedelta(days=28)),
        "mes_anterior": (primero_mes_ant, fin_mes_ant),
        "ult90": (ayer - timedelta(days=89), ayer),
    }
    if dias_acum > 0:
        v["mes_actual"] = (primero_mes, ayer)
        fin_mismo = min(primero_mes_ant + timedelta(days=dias_acum - 1), fin_mes_ant)
        v["mes_anterior_mismo_periodo"] = (primero_mes_ant, fin_mismo)
    return v


# ----------------------------------------------------------------------------- red
class Cliente:
    def __init__(self):
        self.ultimo = 0.0
        ca = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
        self.ctx = ssl.create_default_context(cafile=ca) if ca else ssl.create_default_context()
        self.token = os.environ.get("MAKO_TOKEN")

    def get(self, clave: str, extra: dict | None = None) -> dict:
        if clave not in ALLOWED:
            raise PermissionError(f"Operación fuera de la lista cerrada: {clave}")
        ruta, fijos = ALLOWED[clave]
        params = {**fijos, **(extra or {})}
        url = BASE + ruta + ("?" + urllib.parse.urlencode(params) if params else "")
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT,
                   "X-MaKo-Api-Version": API_VERSION}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(url, headers=headers, method="GET")  # método fijo
        for intento in range(4):
            espera = MIN_INTERVALO - (time.monotonic() - self.ultimo)
            if espera > 0:
                time.sleep(espera)
            self.ultimo = time.monotonic()
            try:
                with urllib.request.urlopen(req, timeout=60, context=self.ctx) as r:
                    return self._resp(clave, params, r.status, r.headers, r.read())
            except urllib.error.HTTPError as e:
                if e.code == 429 and intento < 3:
                    time.sleep(min(int(e.headers.get("retry-after", "30")), 90))
                    continue
                return self._resp(clave, params, e.code, e.headers, e.read())
            except Exception as e:  # red, DNS, timeout
                return {"op": clave, "params": params, "status": 0, "error": f"{type(e).__name__}: {e}"}
        return {"op": clave, "params": params, "status": 429, "error": "límite de pedidos"}

    @staticmethod
    def _resp(clave, params, status, headers, cuerpo):
        texto = cuerpo.decode("utf-8", "replace")
        out = {"op": clave, "params": params, "status": status,
               "fecha_respuesta": headers.get("Date"),
               "request_id": headers.get("X-MaKo-Request-Id"),
               "etag": headers.get("ETag")}
        try:
            out["json"] = json.loads(texto)
        except ValueError:
            out["texto"] = texto[:20000]
        if status >= 400:
            out["error"] = (out.get("json") or {}).get("error") if isinstance(out.get("json"), dict) else texto[:300]
        return out


# ----------------------------------------------------------------------------- análisis
def hojas_numericas(obj, prefijo=""):
    """(ruta, valor) de cada hoja escalar de dicts anidados. Las listas no se aplanan: van a tablas."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from hojas_numericas(v, f"{prefijo}.{k}" if prefijo else str(k))
    elif isinstance(obj, bool):
        return
    elif isinstance(obj, (int, float)):
        yield prefijo, obj
    elif obj is None:
        yield prefijo, None


def tablas(obj, prefijo=""):
    """Listas de dicts encontradas: (ruta, filas)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from tablas(v, f"{prefijo}.{k}" if prefijo else str(k))
    elif isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj):
        yield prefijo or "(raíz)", obj


def avisos(obj, ruta=""):
    """Textos de advertencias que MaKo manda y que hay que repetir."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in ("advertencias", "avisos", "warnings", "nota", "notas") and v:
                for x in (v if isinstance(v, list) else [v]):
                    yield ruta + "/" + k, x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)
            else:
                yield from avisos(v, f"{ruta}/{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:50]):
            yield from avisos(v, f"{ruta}[{i}]")


def fmt(v):
    if v is None:
        return "sin dato"
    if isinstance(v, float):
        return f"{v:,.2f}"
    return f"{v:,}" if isinstance(v, int) else str(v)


def cel(v):
    """Valor seguro para una celda de tabla markdown (sin | ni saltos de línea)."""
    if isinstance(v, (dict, list)):
        return "…"
    return fmt(v).replace("|", "/").replace("\n", " ")


def variacion(actual, previo):
    if actual is None or previo in (None, 0):
        return "sin dato"
    return f"{(actual - previo) / abs(previo) * 100:+.1f}%"


# Resumen ejecutivo: rutas EXACTAS verificadas en la primera corrida real (2026-12-12).
# Si una ruta no existe en la respuesta, se muestra "sin dato" (nunca 0).
T = "resultado.totales."
RESUMEN = [
    ("Inversión publicitaria Meta (USD)", "metricas_negocio", T + "meta_inversion_usd"),
    ("Impresiones", "metricas_negocio", T + "meta_impresiones"),
    ("Clics de enlace", "metricas_negocio", T + "meta_clics_link"),
    ("Visitas a landing", "metricas_negocio", T + "landing_visitas"),
    ("Visitantes únicos de landing (suma diaria)", "metricas_negocio", T + "landing_visitantes"),
    ("Plays del VSL", "metricas_negocio", T + "vsl_plays"),
    ("Leads nuevos", "metricas_negocio", T + "leads_nuevos"),
    ("Agendas creadas", "metricas_negocio", T + "agendas_creadas"),
    ("R1 programadas", "metricas_negocio", T + "j1_programadas"),
    ("R1 realizadas", "metricas_negocio", T + "j1_realizadas"),
    ("R1 no-show", "metricas_negocio", T + "j1_noshow"),
    ("R1 sin marcar", "metricas_negocio", T + "j1_sin_marcar"),
    ("R2 realizadas", "metricas_negocio", T + "j2_realizadas"),
    ("Cierres (ganados)", "metricas_negocio", T + "ganados"),
    ("Vendido / contratado (USD)", "ver_revenue_periodo", "resultado.sold_usd"),
    ("Cash cobrado (USD)", "ver_revenue_periodo", "resultado.cash_cobrado_usd"),
    ("Pendiente de cobrar (USD)", "ver_revenue_periodo", "resultado.outstanding_usd"),
    ("CAC (USD)", "ver_revenue_periodo", "resultado.cac_usd"),
    ("ROAS sobre cash", "ver_revenue_periodo", "resultado.roas_cash"),
    ("ROAS sobre contratado", "ver_revenue_periodo", "resultado.roas_sold"),
    ("CTR de enlace (%)", "resumir_marketing_periodo", "resultado.meta.ctr_link_pct"),
    ("CPC (USD)", "resumir_marketing_periodo", "resultado.meta.cpc_usd"),
    ("CPM (USD)", "resumir_marketing_periodo", "resultado.meta.cpm_usd"),
    ("Costo por landing view (USD)", "resumir_marketing_periodo", "resultado.meta.costo_por_landing_view_usd"),
    ("Agendas según Meta", "comparar_agendas_meta_crm", "resultado.agendas_segun_meta"),
    ("Agendas según CRM", "comparar_agendas_meta_crm", "resultado.agendas_segun_crm"),
]


def buscar(resp, ruta):
    """Valor en la ruta exacta (a.b.c) o (None, None). None dentro de la respuesta = sin dato."""
    if not resp or "json" not in resp or resp.get("status") != 200:
        return None, None
    cur = resp["json"]
    for k in ruta.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return None, None
        cur = cur[k]
    if isinstance(cur, bool) or not (cur is None or isinstance(cur, (int, float))):
        return None, None
    return ruta, cur


# ----------------------------------------------------------------------------- reporte
GAPS_FIJOS = [
    ("Gastos totales, comisiones, equipo, software, edición, devoluciones, beneficio neto",
     "MaKo solo conoce el gasto de Meta; no tiene libro de egresos", "Eva"),
    ("Tipo de cambio ARS/USD y movimientos en ARS", "No hay operación de tipo de cambio ni caja en ARS", "Eva"),
    ("Separación de movimientos entre socios", "No existe en la API", "Eva"),
    ("Outbound, referidos y orgánico (prospectos contactados, respuestas, cierres)", "MaKo no registra contactos fríos; WhatsApp no se consulta", "Joan"),
    ("Rendimiento orgánico de Instagram (alcance, interacciones por publicación)", "`ver_rendimiento_redes` consulta Instagram en vivo (costo externo) y no está en la lista cerrada; decidir si se habilita", "JuanFran"),
    ("Booking UID de Cal.com", "La agenda de MaKo usa Calendly/Google Calendar; no expone UID de Cal.com", "Joan / revisar integración"),
    ("Reservas, cancelaciones y reprogramaciones por fecha", "Solo hay próximas/pasadas/canceladas por persona, sin rango de fechas", "MaKo (pedir operación)"),
    ("Entrega y operaciones (onboarding, bloqueos, entregables, horas)", "Fuera de la API de ventas", "Responsable de entrega"),
    ("Rendimiento de clientes (sección 10)", "Cada token cubre un solo workspace; hace falta un token por cliente", "JuanFran"),
    ("Resultados por vendedor con nombre real (JuanFran, Joan, Charly, Martín)",
     "Por HTTP, `consultar_datos_dashboard` devuelve las personas como «Closer 1» y no deja filtrar por nombre; se verifica en la primera corrida real si `metricas_closers` trae nombres", "MaKo / JuanFran"),
    ("Alcance único y frecuencia", "No aparecen en las operaciones de rango; verificar en el catálogo del Dashboard", "MaKo"),
    ("Desglose por conjunto de anuncios con métricas", "Las operaciones por conjunto son en vivo (costo externo) y no están en la lista cerrada", "MaKo / decidir"),
    ("Retención de MRR, churn, LTV, renovaciones", "Hay MRR actual y suscripción por lead; sin historial de altas/bajas", "MaKo / Eva"),
]


def construir_reporte(hoy, vent, datos, previo, ahora):
    L = []
    w = L.append
    ayer = hoy - timedelta(days=1)
    w(f"# Reporte diario — Código Inmobiliario — {hoy.isoformat()}")
    w("")
    w(f"Extracción: {ahora:%Y-%m-%d %H:%M} (hora Argentina). Ventanas en días completos hasta {ayer.isoformat()}.")
    w("La pauta de Meta llega con un día de atraso: tratar el último día como no consolidado.")
    w("Convención: **sin dato** = la fuente no devolvió valor (nunca se reemplaza por 0). "
      "Las variaciones comparan totales; ningún porcentaje se promedia entre días.")
    w("")
    todas = [r for ops in datos.values() for r in ops.values()]
    fallidas = [r for r in todas if r.get("status") != 200]
    if fallidas:
        motivos = sorted({f"HTTP {r.get('status')}: {r.get('error')}" for r in fallidas if r.get("error")})
        w(f"> **ACCESO INCOMPLETO A MAKO: {len(fallidas)} de {len(todas)} consultas fallaron.**")
        for m in motivos[:3]:
            w(f"> - {m}")
        if len(fallidas) == len(todas):
            w("> Ninguna fuente respondió: este reporte NO contiene números. Todo figura como «sin dato».")
        w("")
    w("## Ventanas")
    w("| Ventana | Desde | Hasta |")
    w("|---|---|---|")
    for k, (d, h) in vent.items():
        w(f"| {k} | {d} | {h} |")
    w("")

    # --- A
    w("## A. Executive Summary")
    w("| Métrica | Ayer | Últimos 7 días | Últimos 28 días | Mes actual | Fuente (op: ruta) |")
    w("|---|---|---|---|---|---|")
    for etiqueta, op, ruta_fija in RESUMEN:
        celdas, fuente = [], ""
        for vk in ("ayer", "ult7", "ult28", "mes_actual"):
            ruta, val = buscar(datos.get(vk, {}).get(op), ruta_fija)
            celdas.append(fmt(val))
            fuente = fuente or (f"{op}: {ruta}" if ruta else "")
        w(f"| {etiqueta} | " + " | ".join(celdas) + f" | {fuente or 'sin coincidencia'} |")
    w("")
    w("Pendiente: MRR, clientes activos y avance hacia USD 30.000 mensuales contratados (ver B y G). "
      "El resumen usa rutas fijas verificadas en la primera corrida real.")
    w("")

    # --- B
    w("## B. Tablero completo")
    w("Todas las hojas numéricas que devolvió cada operación, por ventana. "
      "Estado actual (MRR, pipeline, cobros pendientes) = valor a la fecha de extracción, no suma diaria.")
    w("")
    pares = [("ayer", "ayer_previo"), ("ult7", "ult7_previos"), ("ult28", "ult28_previos"),
             ("mes_actual", "mes_anterior_mismo_periodo")]
    for op in CON_RANGO:
        valores = {}
        for vk in vent:
            r = datos.get(vk, {}).get(op)
            if r and "json" in r and r.get("status") == 200:
                for ruta, val in hojas_numericas(r["json"]):
                    valores.setdefault(ruta, {})[vk] = val
        if not valores:
            w(f"### {op}\nsin dato (ver estado de fuentes)\n")
            continue
        w(f"### {op}")
        w("| Métrica | Ayer | 7d | 7d previos | 28d | 28d previos | Mes actual | Mismo período mes ant. | Mes anterior | Var 7d | Var 28d | Var mes |")
        w("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for ruta in sorted(valores):
            f = valores[ruta]
            g = lambda k: f.get(k)
            w(f"| {ruta} | {fmt(g('ayer'))} | {fmt(g('ult7'))} | {fmt(g('ult7_previos'))} | {fmt(g('ult28'))} | "
              f"{fmt(g('ult28_previos'))} | {fmt(g('mes_actual'))} | {fmt(g('mes_anterior_mismo_periodo'))} | "
              f"{fmt(g('mes_anterior'))} | {variacion(g('ult7'), g('ult7_previos'))} | "
              f"{variacion(g('ult28'), g('ult28_previos'))} | {variacion(g('mes_actual'), g('mes_anterior_mismo_periodo'))} |")
        w("")
    w("### Estado actual (sin ventana)")
    for op in SIN_RANGO:
        r = datos.get("estado", {}).get(op)
        if r and "json" in r and r.get("status") == 200:
            hojas = [(a, b) for a, b in hojas_numericas(r["json"]) if b is not None][:40]
            if hojas:
                w(f"**{op}**: " + "; ".join(f"{a}={fmt(b)}" for a, b in hojas))
    w("")

    # --- C
    w("## C. Desglose de anuncios")
    for vk in ("ayer", "ult7", "ult28", "mes_actual"):
        r = datos.get(vk, {}).get("ver_rendimiento_anuncios")
        w(f"### {vk}")
        filas = next((t for _, t in tablas(r["json"])), None) if r and "json" in r else None
        if not filas:
            w("sin dato\n")
            continue
        cols = list(filas[0].keys())[:18]
        w("| " + " | ".join(cols) + " |")
        w("|" + "---|" * len(cols))
        for fila in filas:
            w("| " + " | ".join(cel(fila.get(c)) for c in cols) + " |")
        w("")
    w("Atribución: los cierres y el cash por anuncio salen del CRM de MaKo (**registrada**, no corroborada). "
      "AGENDA de Meta no equivale a reservas reales; ver `comparar_agendas_meta_crm` en B.")
    w("")

    # --- D
    w("## D. Desglose comercial")
    for op in ("metricas_closers", "embudo_closing", "ver_embudo_comercial_maduro", "diagnosticar_funnel"):
        for vk in ("ult7", "ult28", "mes_actual"):
            r = datos.get(vk, {}).get(op)
            filas = next((t for _, t in tablas(r["json"])), None) if r and "json" in r else None
            if filas:
                cols = list(filas[0].keys())[:14]
                w(f"### {op} — {vk}")
                w("| " + " | ".join(cols) + " |")
                w("|" + "---|" * len(cols))
                for fila in filas:
                    w("| " + " | ".join(cel(fila.get(c)) for c in cols) + " |")
                w("")
    w("Cohortes comerciales: usar solo semanas maduras (R1 hace 14 días o más); no comparar con cohortes sin madurar.")
    w("")

    # --- E
    w("## E. Desglose de clientes")
    w("sin dato: la API de MaKo cubre un workspace por token. Para ver clientes activos, bloqueos y renovaciones "
      "hace falta una fuente propia (ver G).")
    w("")

    # --- F
    w("## F. Alertas del día")
    n = 0
    for vk in ("ayer", "ult7", "ult28"):
        for op, r in datos.get(vk, {}).items():
            if r.get("status") not in (200, None):
                n += 1
                w(f"- Fuente con error ({vk}/{op}): HTTP {r.get('status')} — {r.get('error')}")
    vistos = set()
    for vk in ("ult28", "ayer"):
        for op, r in datos.get(vk, {}).items():
            if r and "json" in r:
                for ruta, txt in avisos(r["json"]):
                    if txt in vistos:
                        continue
                    vistos.add(txt)
                    n += 1
                    w(f"- Advertencia de MaKo ({op}): {txt}")
    if previo:
        w("")
        w("### Correcciones respecto del reporte anterior")
        cambios = 0
        for op in CON_RANGO:
            ant = previo.get("ayer", {}).get(op)
            act = datos.get("ayer_previo", {}).get(op)
            if not (ant and act and "json" in ant and "json" in act):
                continue
            a = dict(hojas_numericas(ant["json"]))
            b = dict(hojas_numericas(act["json"]))
            for ruta in sorted(set(a) & set(b)):
                if a[ruta] != b[ruta]:
                    cambios += 1
                    w(f"- {op}: {ruta} era {fmt(a[ruta])} y ahora es {fmt(b[ruta])} (día {vent['ayer_previo'][0]})")
        if not cambios:
            w("- Sin correcciones en el día comparable.")
    if n == 0:
        w("- Sin alertas automáticas. Los seguimientos vencidos y las oportunidades sin próximo paso "
          "requieren operaciones de CRM por lead que todavía no están en la lista cerrada.")
    w("")

    # --- G
    w("## G. Datos faltantes y estado de las fuentes")
    w("| Dato | Motivo | Quién lo puede aportar |")
    w("|---|---|---|")
    for dato, motivo, quien in GAPS_FIJOS:
        w(f"| {dato} | {motivo} | {quien} |")
    w("")
    w("### Estado de las fuentes consultadas")
    w("| Ventana | Operación | HTTP | Respuesta (Date) | Request-Id |")
    w("|---|---|---|---|---|")
    for vk, ops in datos.items():
        for op, r in ops.items():
            w(f"| {vk} | {op} | {r.get('status')} | {r.get('fecha_respuesta') or ''} | {r.get('request_id') or ''} |")
    w("")
    return "\n".join(L)


def escribir_csv(ruta, datos):
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["ventana", "operacion", "ruta_json", "valor", "http"])
        for vk, ops in datos.items():
            for op, r in ops.items():
                if "json" in r:
                    for ruta_j, val in hojas_numericas(r["json"]):
                        wr.writerow([vk, op, ruta_j, "" if val is None else val, r.get("status")])
                else:
                    wr.writerow([vk, op, "", "", r.get("status")])


def previo_dir(salidas: Path, hoy: date):
    cand = sorted(p for p in salidas.glob("????-??-??") if p.name < hoy.isoformat() and (p / "raw.json").exists())
    return cand[-1] if cand else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fecha", help="YYYY-MM-DD: usar como 'hoy' en zona Argentina")
    ap.add_argument("--solo-plan", action="store_true", help="mostrar ventanas y llamadas sin conectarse")
    a = ap.parse_args()

    ahora = datetime.now(TZ)
    hoy = date.fromisoformat(a.fecha) if a.fecha else ahora.date()
    vent = ventanas(hoy)
    total = len(vent) * len(CON_RANGO) + len(SIN_RANGO)
    if a.solo_plan:
        for k, (d, h) in vent.items():
            print(f"{k:28s} {d} -> {h}")
        print(f"\nLlamadas: {len(vent)} ventanas x {len(CON_RANGO)} + {len(SIN_RANGO)} = {total}"
              f" (~{total * MIN_INTERVALO / 60:.1f} min)")
        return 0

    salidas = AQUI / "salidas"
    out = salidas / hoy.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    cli = Cliente()
    datos = {}
    for vk, (d, h) in vent.items():
        datos[vk] = {}
        for op in CON_RANGO:
            r = cli.get(op, {"desde": d.isoformat(), "hasta": h.isoformat()})
            datos[vk][op] = r
            if r.get("status") == 401:  # sin credencial válida: no insistir 100 veces
                print(f"401 en {op}: {r.get('error')}", file=sys.stderr)
                (out / "raw.json").write_text(json.dumps({"abortado": "401", "datos": datos}, ensure_ascii=False, indent=1))
                return 2
    datos["estado"] = {op: cli.get(op) for op in SIN_RANGO}

    prev = previo_dir(salidas, hoy)
    previo = None
    if prev:
        anterior = json.loads((prev / "raw.json").read_text())
        # solo comparable si el "ayer" del reporte anterior es el "ayer_previo" de hoy
        if anterior.get("ventanas", {}).get("ayer", [None])[0] == str(vent["ayer_previo"][0]):
            previo = anterior.get("datos")
    (out / "raw.json").write_text(json.dumps({"extraido": ahora.isoformat(), "ventanas": {k: [str(x) for x in v] for k, v in vent.items()},
                                              "datos": datos}, ensure_ascii=False, indent=1))
    (out / "reporte.md").write_text(construir_reporte(hoy, vent, datos, previo, ahora), encoding="utf-8")
    escribir_csv(out / "datos.csv", datos)
    print(f"Listo: {out}/reporte.md y datos.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
