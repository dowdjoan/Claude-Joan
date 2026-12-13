#!/usr/bin/env python3
"""Reporte diario de Código Inmobiliario (versión 2) — SOLO LECTURA sobre la API de MaKo.

Reglas de diseño
- Solo GET, contra una lista cerrada de operaciones (OPS) y el endpoint de consultas del Dashboard (DASH).
- Nunca consulta WhatsApp (conjuntos `whatsapp` y `conversaciones` excluidos a propósito).
- Todo ratio se recalcula desde numerador y denominador; se contrasta con lo que dice MaKo (bloque 1).
- Lo que MaKo no devuelve sale como «sin dato», nunca como 0.
- Las campañas de P2P que comparten la cuenta publicitaria se separan: los ratios de Código Inmobiliario
  usan solo campañas que NO son P2P.
- Los datos personales de los leads no se guardan: solo IDs y campos operativos.

Uso
    python3 mako_extract.py                       # corrida normal
    python3 mako_extract.py --previo datos-AAAA-MM-DD.csv   # compara con el CSV del reporte anterior
    python3 mako_extract.py --fecha 2026-12-13    # simula otra fecha «hoy»
    python3 mako_extract.py --solo-plan           # ventanas y cantidad de llamadas, sin red

Token: variable MAKO_TOKEN si existe (se manda como Bearer); si no, lo inyecta el proxy de Claude.
Salidas en salidas/AAAA-MM-DD/: reporte.md, datos.csv (formato largo) y raw.json (tablas normalizadas).
"""
import argparse
import csv
import math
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
USER_AGENT = "codigo-inmobiliario-reporte-diario/2.0"
TZ = ZoneInfo("America/Argentina/Buenos_Aires")
MIN_INTERVALO = 0.55  # ~109 pedidos/min, bajo el tope de 120/min por workspace
AQUI = Path(__file__).resolve().parent
DASH = "/api/v1/metricas/dashboard/datos"
LIMITE_DASH = 50      # tope de «limite» en el Dashboard (verificado)
MAX_LEADS_DETALLE = 80

# ----------------------------------------------------------------------------- operaciones directas
# id -> (ruta, parámetros fijos). Todas GET, costo «gratis» según el OpenAPI.
OPS = {
    # con rango desde/hasta (se piden por ventana)
    "metricas_negocio":          ("/api/v1/metricas/numeros", {"grano": "dia", "formato": "json"}),
    "resumen_marketing":         ("/api/v1/metricas/marketing/resumen", {}),
    "ingresos":                  ("/api/v1/metricas/ingresos", {}),
    "agendas_meta_crm":          ("/api/v1/metricas/agendas/comparacion", {}),
    "embudo_maduro":             ("/api/v1/metricas/cohortes/maduras", {}),
    "rendimiento_anuncios":      ("/api/v1/ads/estadisticas/anuncios", {"limite": "100"}),
    # estado actual (una vez por corrida)
    "mrr":                       ("/api/v1/metricas/mrr", {}),
    "ciclo_venta":               ("/api/v1/metricas/ciclo-venta", {}),
    "cobros_pendientes":         ("/api/v1/cobros/cobros", {"estado": "pendiente", "limite": "100"}),
    "estado_leads":              ("/api/v1/crm/estadisticas/leads", {}),
    "etapas_funnel":             ("/api/v1/crm/etapas", {}),
    "primer_contacto":           ("/api/v1/crm/primer-contacto", {"dias": "28"}),
    "tareas_vencidas":           ("/api/v1/plan/tareas/vencidas", {"dias": "0"}),
    "integraciones":             ("/api/v1/integraciones/servicios", {}),
    "estado_pixel":              ("/api/v1/landing/pixel/estado", {}),
    "incidentes_meta":           ("/api/v1/ads/incidentes", {"limite": "50"}),
    "objetivos":                 ("/api/v1/general/objetivos", {}),
    "capacidad":                 ("/api/v1/general/capacidad", {}),
    # pipeline (se piden con parámetros propios)
    "leads":                     ("/api/v1/crm/leads", {}),
    "ficha_lead":                ("/api/v1/crm/leads/{id}", {}),
    "hitos_lead":                ("/api/v1/crm/leads/{id}/hitos", {}),
}
CON_RANGO = ["metricas_negocio", "resumen_marketing", "ingresos", "agendas_meta_crm", "embudo_maduro",
             "rendimiento_anuncios"]
ESTADO = ["mrr", "ciclo_venta", "cobros_pendientes", "estado_leads", "etapas_funnel", "primer_contacto",
          "tareas_vencidas", "integraciones", "estado_pixel", "incidentes_meta", "objetivos", "capacidad"]

# ----------------------------------------------------------------------------- consultas del Dashboard
# nivel «kpi»: totales (se piden también para ayer_previo, que sirve para detectar correcciones).
# nivel «det»: desgloses (solo ventanas del tablero).
def S(c, m, dim=None, nivel="det", fecha=None, lim=None, desde_fijo=None):
    return dict(c=c, m=m, dim=dim, nivel=nivel, fecha=fecha, lim=lim, desde_fijo=desde_fijo)

META6 = "gasto,impresiones,clics,leads,agendas,vistas_landing"
CRM7 = "leads,agendas,asistencias,calificados,cierres,vendido,cobrado"
SPECS = {
    # --- publicidad
    "meta_total":     S("meta", META6, nivel="kpi"),
    "meta_campana":   S("meta", META6, "campana", lim=LIMITE_DASH),
    "meta_conjunto":  S("meta", META6, "conjunto", lim=LIMITE_DASH),
    "meta_anuncio":   S("meta", META6, "anuncio", lim=LIMITE_DASH),
    "audiencia_plat": S("audiencia", "alcance,impresiones,gasto", "plataforma"),
    "guion_retencion": S("guiones", "gasto,impresiones,plays_3s,thruplays,p25,p50,p75,p100", "guion", lim=LIMITE_DASH),
    "guion_resultado": S("guiones", "hook_rate,retencion_final,ret_cta,thruplay_rate,clics,agendas,cierres", "guion", lim=LIMITE_DASH),
    # --- resultados comerciales atribuidos (base: fecha de alta del lead)
    "crm_total":      S("leads", CRM7, nivel="kpi", fecha="alta"),
    "crm_anuncio":    S("leads", CRM7, "anuncio", fecha="alta", lim=LIMITE_DASH),
    "crm_campana":    S("leads", CRM7, "campana", fecha="alta", lim=LIMITE_DASH),
    "crm_origen":     S("leads", "leads,agendas,asistencias,calificados,cierres", "origen", fecha="alta", lim=LIMITE_DASH),
    "crm_etapa":      S("leads", "leads,agendas,asistencias,calificados,cierres", "etapa", fecha="alta", lim=LIMITE_DASH),
    "crm_producto":   S("leads", "leads,agendas,asistencias,calificados,cierres,vendido", "producto", fecha="alta", lim=LIMITE_DASH),
    "crm_motivo":     S("leads", "leads,cierres", "motivo", fecha="alta", lim=LIMITE_DASH),
    # --- resultados comerciales por fecha de reunión
    "crm_closer":     S("leads", "leads,agendas,asistencias,calificados,cierres,vendido,cobrado", "closer", fecha="agenda", lim=LIMITE_DASH),
    "crm_total_ag":   S("leads", "agendas,asistencias,calificados,cierres,no_show", nivel="kpi", fecha="agenda"),
    "crm_cambios":    S("crm_cambios", "cambios,leads", "campo", lim=LIMITE_DASH),
    "formularios":    S("formularios", "respuestas,leads", "formulario", nivel="kpi"),
    # --- landing y VSL
    "visitas_total":  S("visitas", "visitas,visitantes", nivel="kpi"),
    "visitas_pagina": S("visitas", "visitas,visitantes", "pagina", lim=LIMITE_DASH),
    "visitas_origen": S("visitas", "visitas,visitantes", "origen", lim=LIMITE_DASH),
    "vsl_total":      S("vsl", "reproducciones,personas,espectadores,agendaron", nivel="kpi"),
    "vsl_video":      S("vsl", "eventos,reproducciones,personas,espectadores,agendaron", "video"),
    "ret_vsl_total":  S("retencion_vsl", "arrancaron,medidos,pasaron_25,pasaron_50,pasaron_75,llegaron_final", nivel="kpi"),
    "ret_vsl_video":  S("retencion_vsl", "arrancaron,medidos,pasaron_25,pasaron_50,pasaron_75,llegaron_final", "video"),
    "ret_vsl_corte":  S("retencion_vsl", "pasaron_corte,medidos_corte", "corte", lim=LIMITE_DASH),
    "clics_total":    S("clics", "clics,personas", nivel="kpi"),
    "clics_disp":     S("clics", "clics,personas", "dispositivo"),
    "clics_destino":  S("clics", "clics,personas", "destino", lim=LIMITE_DASH),
    "scroll_pagina":  S("scroll", "medidos,llegaron_25,llegaron_50,llegaron_75,llegaron_100", "pagina"),
    # --- economía
    "revenue_total":  S("revenue", "vendido,cobrado,pendiente,cierres,cuotas_cobradas,cuotas_pendientes", nivel="kpi"),
    "pagos_estado":   S("pagos", "monto,cobrado,pendiente,pagos,clientes", "estado", fecha="vencimiento"),
}
# consultas de estado (no dependen de la ventana). desde_fijo: el Dashboard las pide con rango.
ESTADO_DASH = {
    "cobranza_cliente":  S("cobranza", "vendido,cobrado_total,pendiente,proxima_monto,dias", "cliente", lim=LIMITE_DASH),
    "cobranza_urgencia": S("cobranza", "pendiente,clientes", "urgencia"),
    "suscripciones":     S("suscripciones", "mrr,activas"),
    "cartera_estado":    S("cartera", "clientes,atencion,cuotas_vencidas,deuda_vencida_usd,sesiones", "estado"),
    "cartera_contacto":  S("cartera", "clientes,atencion", "tramo_contacto"),
    "cartera_senal":     S("cartera", "clientes,atencion", "senal"),
    "agencia_cliente":   S("cartera_agencia", "clientes,inversion,consultas,costo_consulta,calificados,contactos_humanos", "cliente", lim=LIMITE_DASH),
    "agencia_total":     S("cartera_agencia", "clientes,consultas,calificados,contactos_humanos"),
    "entrega_etapa":     S("entrega", "clientes", "etapa"),
    "entrega_producto":  S("entrega", "clientes", "producto"),
}
DESDE_ESTADO = "2025-01-01"

# ----------------------------------------------------------------------------- ventanas
VENTANAS_TABLERO = ["ayer", "ult7", "ult7_previos", "ult28", "ult28_previos", "mes_actual", "mes_anterior_mismo_periodo"]
ETIQ = {"ayer": "Ayer", "ult7": "7 días", "ult7_previos": "7 previos", "ult28": "28 días", "ult28_previos": "28 previos",
        "mes_actual": "Mes actual", "mes_anterior_mismo_periodo": "Mes ant. (mismo período)"}


def ventanas(hoy: date) -> dict:
    ayer = hoy - timedelta(days=1)
    pm = hoy.replace(day=1)
    fin_ant = pm - timedelta(days=1)
    pm_ant = fin_ant.replace(day=1)
    dias = (ayer - pm).days + 1 if ayer >= pm else 0
    v = {
        "ayer": (ayer, ayer),
        "ult7": (ayer - timedelta(days=6), ayer),
        "ult7_previos": (ayer - timedelta(days=13), ayer - timedelta(days=7)),
        "ult28": (ayer - timedelta(days=27), ayer),
        "ult28_previos": (ayer - timedelta(days=55), ayer - timedelta(days=28)),
    }
    if dias > 0:
        v["mes_actual"] = (pm, ayer)
        v["mes_anterior_mismo_periodo"] = (pm_ant, min(pm_ant + timedelta(days=dias - 1), fin_ant))
    v["ayer_previo"] = (ayer - timedelta(days=1), ayer - timedelta(days=1))  # solo para correcciones
    return v


# ----------------------------------------------------------------------------- red
class Cliente:
    def __init__(self):
        self.ultimo = 0.0
        ca = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
        self.ctx = ssl.create_default_context(cafile=ca) if ca else ssl.create_default_context()
        self.token = os.environ.get("MAKO_TOKEN")
        self.llamadas = 0

    def _get(self, ruta, params):
        url = BASE + ruta + ("?" + urllib.parse.urlencode(params) if params else "")
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT, "X-MaKo-Api-Version": API_VERSION}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(url, headers=headers, method="GET")
        for intento in range(4):
            espera = MIN_INTERVALO - (time.monotonic() - self.ultimo)
            if espera > 0:
                time.sleep(espera)
            self.ultimo = time.monotonic()
            self.llamadas += 1
            try:
                with urllib.request.urlopen(req, timeout=60, context=self.ctx) as r:
                    return r.status, r.headers, r.read()
            except urllib.error.HTTPError as e:
                if e.code == 429 and intento < 3:
                    time.sleep(min(int(e.headers.get("retry-after", "30")), 90))
                    continue
                return e.code, e.headers, e.read()
            except Exception as e:  # red, DNS, timeout
                return 0, {}, f"{type(e).__name__}: {e}".encode()
        return 429, {}, b"limite de pedidos"

    @staticmethod
    def _parse(status, headers, cuerpo):
        texto = cuerpo.decode("utf-8", "replace")
        out = {"status": status, "fecha_respuesta": headers.get("Date") if headers else None,
               "request_id": headers.get("X-MaKo-Request-Id") if headers else None}
        try:
            out["json"] = json.loads(texto)
        except ValueError:
            out["texto"] = texto[:500]
        out["ok"] = status == 200 and isinstance(out.get("json"), dict) and out["json"].get("ok", True) is not False
        if not out["ok"]:
            j = out.get("json")
            out["error"] = (j.get("error") if isinstance(j, dict) else None) or texto[:300]
        return out

    def op(self, clave, extra=None, ruta_vars=None):
        if clave not in OPS:
            raise PermissionError(f"Operación fuera de la lista cerrada: {clave}")
        ruta, fijos = OPS[clave]
        for k, v in (ruta_vars or {}).items():
            ruta = ruta.replace("{" + k + "}", str(int(v)))
        r = self._parse(*self._get(ruta, {**fijos, **(extra or {})}))
        r["op"] = clave
        return r

    def dash(self, spec, desde, hasta):
        if spec["c"] in ("whatsapp", "conversaciones"):
            raise PermissionError("WhatsApp no se consulta")
        p = {"conjunto": spec["c"], "metricas": spec["m"], "desde": desde, "hasta": hasta, "formato": "json"}
        for k_spec, k_api in (("dim", "dimension"), ("fecha", "fecha"), ("lim", "limite")):
            if spec.get(k_spec):
                p[k_api] = spec[k_spec]
        r = self._parse(*self._get(DASH, p))
        return normalizar_tabla(r)


def normalizar_tabla(r):
    """Respuesta del Dashboard -> tabla simple. Elimina URLs de imágenes."""
    if not r["ok"]:
        return {"ok": False, "status": r.get("status"), "error": r.get("error")}
    try:
        res = r["json"]["resultado"]["resultado"]
        cols = [c["id"] for c in res.get("columnas", [])]
        tot = res.get("totales") or []
        return {"ok": True, "cols": cols, "tot": dict(zip(cols, tot)), "fuera": res.get("fuera") or 0,
                "fecha_respuesta": r.get("fecha_respuesta"), "request_id": r.get("request_id"),
                "datos_hasta": (r["json"]["resultado"].get("periodo") or {}).get("datos_hasta"),
                "filas": [{"k": f.get("etiqueta"), "ref": f.get("ref"), "v": dict(zip(cols, f.get("valores", [])))}
                          for f in res.get("filas", [])]}
    except (KeyError, TypeError) as e:
        return {"ok": False, "status": r.get("status"), "error": f"respuesta inesperada: {e}"}


# ----------------------------------------------------------------------------- utilidades numéricas
def n(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def div(a, b, k=1.0):
    a, b = n(a), n(b)
    return None if a is None or b in (None, 0) else a / b * k


def suma(vals):
    v = [n(x) for x in vals if n(x) is not None]
    return sum(v) if v else None


def fnum(v, f="n"):
    if v is None:
        return "sin dato"
    if f == "usd":
        return f"{v:,.2f}"
    if f == "pct":
        return f"{v:,.1f}%"
    if f == "x":
        return f"{v:,.2f}x"
    if f == "d1":
        return f"{v:,.1f}"
    if isinstance(v, float) and v != int(v):
        return f"{v:,.1f}"
    return f"{int(round(v)):,}"


def celda(v):
    return str(v).replace("|", "/").replace("\n", " ")


def tabla_md(cab, filas):
    out = ["| " + " | ".join(cab) + " |", "|" + "---|" * len(cab)]
    out += ["| " + " | ".join(celda(c) for c in f) + " |" for f in filas]
    return out


def delta(act, prev, f="n"):
    """(cambio absoluto, % de cambio) como texto. Base < 3: solo conteos, sin porcentaje."""
    if act is None or prev is None:
        return "sin dato", "sin dato"
    d = act - prev
    dtxt = ("+" if d > 0 else "") + fnum(d, "usd" if f == "usd" else ("d1" if f in ("pct", "d1") else "n"))
    if f == "n" and abs(prev) < 3:
        return dtxt, "base<3"
    if prev == 0:
        return dtxt, "sin base"
    return dtxt, f"{(act - prev) / abs(prev) * 100:+.1f}%"


# ----------------------------------------------------------------------------- acceso a datos
class Datos:
    def __init__(self, vent):
        self.vent = vent
        self.w = {}      # ventana -> {spec/op: resultado}
        self.estado = {}  # estado actual
        self.pipeline = []
        self.notas = []

    def t(self, w, spec):
        r = self.w.get(w, {}).get(spec)
        return r if isinstance(r, dict) and r.get("ok") else None

    def tot(self, w, spec, col):
        t = self.t(w, spec)
        return n(t["tot"].get(col)) if t else None

    def filas(self, w, spec):
        t = self.t(w, spec)
        return t["filas"] if t else []

    def op_json(self, w, op):
        r = self.w.get(w, {}).get(op)
        return (r.get("json") or {}).get("resultado") if isinstance(r, dict) and r.get("ok") else None

    def est_json(self, op):
        r = self.estado.get(op)
        return (r.get("json") or {}).get("resultado") if isinstance(r, dict) and r.get("ok") else None

    def est_t(self, spec):
        r = self.estado.get(spec)
        return r if isinstance(r, dict) and r.get("ok") and "cols" in r else None


P2P = re.compile(r"p2p", re.I)


def es_p2p(nombre):
    return bool(P2P.search(nombre or ""))


# --- métricas de publicidad de Código Inmobiliario: solo campañas que NO son P2P
def ci_filas(D, w):
    return [f for f in D.filas(w, "meta_campana") if not es_p2p(f["k"])]


def ci(D, w, col):
    if not D.t(w, "meta_campana"):
        return None
    return suma(f["v"].get(col) for f in ci_filas(D, w))


def p2p_gasto(D, w):
    if not D.t(w, "meta_campana"):
        return None
    return suma(f["v"].get("gasto") for f in D.filas(w, "meta_campana") if es_p2p(f["k"])) or 0.0


def rep(D, w, grupo, clave):
    """Valor de un campo de metricas_negocio.totales (fecha de reunión / agenda)."""
    j = D.op_json(w, "metricas_negocio")
    return n(((j or {}).get("totales") or {}).get(clave))


# ----------------------------------------------------------------------------- catálogo de métricas del tablero
# (bloque, clave, etiqueta, formato, función(D,w) -> (valor, numerador, denominador))
def M(bloque, clave, etiqueta, fmt, fn):
    return dict(bloque=bloque, clave=clave, etiqueta=etiqueta, fmt=fmt, fn=fn)


def v(x):
    return (x, None, None)


def r_(num, den, k=1.0):
    return (div(num, den, k), n(num), n(den))


METRICAS = [
    # --- Publicidad (solo campañas de Código Inmobiliario)
    M("pub", "gasto_ci", "Inversión CI (USD)", "usd", lambda D, w: v(ci(D, w, "gasto"))),
    M("pub", "impr_ci", "Impresiones CI", "n", lambda D, w: v(ci(D, w, "impresiones"))),
    M("pub", "clics_enlace_ci", "Clics de enlace CI", "n", lambda D, w: v(ci(D, w, "clics"))),
    M("pub", "ctr_enlace_ci", "CTR de enlace CI (clics enlace ÷ impresiones)", "pct",
      lambda D, w: r_(ci(D, w, "clics"), ci(D, w, "impresiones"), 100)),
    M("pub", "cpc_enlace_ci", "CPC por clic de enlace CI (USD)", "usd",
      lambda D, w: r_(ci(D, w, "gasto"), ci(D, w, "clics"))),
    M("pub", "cpm_ci", "CPM CI (USD)", "usd", lambda D, w: r_(ci(D, w, "gasto"), ci(D, w, "impresiones"), 1000)),
    M("pub", "vistas_meta_ci", "Visitas a landing según Meta (píxel) CI", "n", lambda D, w: v(ci(D, w, "vistas_landing"))),
    M("pub", "costo_vista_meta_ci", "Costo por visita a landing (Meta) CI (USD)", "usd",
      lambda D, w: r_(ci(D, w, "gasto"), ci(D, w, "vistas_landing"))),
    M("pub", "leads_meta_ci", "Leads que reporta Meta CI", "n", lambda D, w: v(ci(D, w, "leads"))),
    M("pub", "agenda_meta_ci", "Eventos AGENDA de Meta CI (no son reservas)", "n", lambda D, w: v(ci(D, w, "agendas"))),
    M("pub", "costo_agenda_meta_ci", "Costo por evento AGENDA de Meta CI (USD)", "usd",
      lambda D, w: r_(ci(D, w, "gasto"), ci(D, w, "agendas"))),
    M("pub", "gasto_p2p", "Gasto P2P en la misma cuenta (excluido) (USD)", "usd", lambda D, w: v(p2p_gasto(D, w))),
    M("pub", "gasto_cuenta", "Gasto total de la cuenta (CI + P2P) (USD)", "usd", lambda D, w: v(D.tot(w, "meta_total", "gasto"))),
    # --- Landing y VSL (MaKo)
    M("lan", "visitas", "Visitas a landing (MaKo)", "n", lambda D, w: v(D.tot(w, "visitas_total", "visitas"))),
    M("lan", "visitantes", "Visitantes únicos (MaKo, calculado sobre todo el período)", "n",
      lambda D, w: v(D.tot(w, "visitas_total", "visitantes"))),
    M("lan", "vsl_repro", "Reproducciones de VSL", "n", lambda D, w: v(D.tot(w, "vsl_total", "reproducciones"))),
    M("lan", "vsl_personas", "Personas con eventos de VSL", "n", lambda D, w: v(D.tot(w, "vsl_total", "personas"))),
    M("lan", "vsl_espect", "Espectadores de VSL", "n", lambda D, w: v(D.tot(w, "vsl_total", "espectadores"))),
    M("lan", "play_rate", "Play rate (espectadores ÷ personas)", "pct",
      lambda D, w: r_(D.tot(w, "vsl_total", "espectadores"), D.tot(w, "vsl_total", "personas"), 100)),
    M("lan", "clics_cta", "Clics registrados en la landing", "n", lambda D, w: v(D.tot(w, "clics_total", "clics"))),
    M("lan", "form_resp", "Formularios completados (respuestas)", "n", lambda D, w: v(D.tot(w, "formularios", "respuestas"))),
    M("lan", "ret_arrancaron", "VSL: arrancaron (retención medida)", "n", lambda D, w: v(D.tot(w, "ret_vsl_total", "arrancaron"))),
    M("lan", "ret_final", "VSL: llegaron al final", "n", lambda D, w: v(D.tot(w, "ret_vsl_total", "llegaron_final"))),
    M("lan", "tasa_final", "VSL: tasa de final (final ÷ medidos)", "pct",
      lambda D, w: r_(D.tot(w, "ret_vsl_total", "llegaron_final"), D.tot(w, "ret_vsl_total", "medidos"), 100)),
    # --- Funnel por fecha de alta del lead (cohorte)
    M("crm", "leads", "Leads nuevos (por alta)", "n", lambda D, w: v(D.tot(w, "crm_total", "leads"))),
    M("crm", "agendas_alta", "Leads con agenda (por alta)", "n", lambda D, w: v(D.tot(w, "crm_total", "agendas"))),
    M("crm", "asist_alta", "Asistieron (por alta)", "n", lambda D, w: v(D.tot(w, "crm_total", "asistencias"))),
    M("crm", "calif_alta", "Calificados (por alta)", "n", lambda D, w: v(D.tot(w, "crm_total", "calificados"))),
    M("crm", "cierres_alta", "Cierres registrados (por alta)", "n", lambda D, w: v(D.tot(w, "crm_total", "cierres"))),
    M("crm", "conv_agenda", "Agenda ÷ leads", "pct", lambda D, w: r_(D.tot(w, "crm_total", "agendas"), D.tot(w, "crm_total", "leads"), 100)),
    M("crm", "conv_asist", "Asistieron ÷ agendas", "pct",
      lambda D, w: r_(D.tot(w, "crm_total", "asistencias"), D.tot(w, "crm_total", "agendas"), 100)),
    M("crm", "conv_calif", "Calificados ÷ asistieron", "pct",
      lambda D, w: r_(D.tot(w, "crm_total", "calificados"), D.tot(w, "crm_total", "asistencias"), 100)),
    # --- Reuniones por fecha de reunión
    M("reu", "r1_prog", "R1 programadas (por fecha de reunión)", "n", lambda D, w: v(rep(D, w, "t", "j1_programadas"))),
    M("reu", "r1_real", "R1 realizadas (asistencia marcada)", "n", lambda D, w: v(rep(D, w, "t", "j1_realizadas"))),
    M("reu", "r1_noshow", "R1 no-show (marcado)", "n", lambda D, w: v(rep(D, w, "t", "j1_noshow"))),
    M("reu", "r1_sinmarcar", "R1 sin marcar", "n", lambda D, w: v(rep(D, w, "t", "j1_sin_marcar"))),
    M("reu", "r2_prog", "R2 programadas", "n", lambda D, w: v(rep(D, w, "t", "j2_programadas"))),
    M("reu", "r2_real", "R2 realizadas", "n", lambda D, w: v(rep(D, w, "t", "j2_realizadas"))),
    M("reu", "ganados", "Cierres (ganados) en el período", "n", lambda D, w: v(rep(D, w, "t", "ganados"))),
    M("reu", "cobertura_marcado", "Cobertura de asistencia marcada ((realizadas+no-show) ÷ programadas)", "pct",
      lambda D, w: r_(suma([rep(D, w, "t", "j1_realizadas"), rep(D, w, "t", "j1_noshow")]), rep(D, w, "t", "j1_programadas"), 100)),
    M("reu", "show_piso", "Show rate piso (realizadas ÷ programadas)", "pct",
      lambda D, w: r_(rep(D, w, "t", "j1_realizadas"), rep(D, w, "t", "j1_programadas"), 100)),
    M("reu", "show_marcadas", "Show rate sobre marcadas (realizadas ÷ (realizadas+no-show))", "pct",
      lambda D, w: r_(rep(D, w, "t", "j1_realizadas"), suma([rep(D, w, "t", "j1_realizadas"), rep(D, w, "t", "j1_noshow")]), 100)),
    M("reu", "costo_r1_real", "Costo por R1 realizada (inversión CI ÷ R1 realizadas, todas las fuentes) (USD)", "usd",
      lambda D, w: r_(ci(D, w, "gasto"), rep(D, w, "t", "j1_realizadas"))),
    M("reu", "costo_agenda_crm", "Costo por agenda CRM (inversión CI ÷ agendas creadas, todas las fuentes) (USD)", "usd",
      lambda D, w: r_(ci(D, w, "gasto"), rep(D, w, "t", "agendas_creadas"))),
    # --- Economía registrada en MaKo
    M("eco", "vendido", "Vendido registrado en MaKo (USD)", "usd", lambda D, w: v(D.tot(w, "revenue_total", "vendido"))),
    M("eco", "cobrado", "Cobrado registrado en MaKo (USD)", "usd", lambda D, w: v(D.tot(w, "revenue_total", "cobrado"))),
    M("eco", "pendiente", "Pendiente registrado en MaKo (USD)", "usd", lambda D, w: v(D.tot(w, "revenue_total", "pendiente"))),
    M("eco", "cierres_rev", "Cierres registrados en MaKo", "n", lambda D, w: v(D.tot(w, "revenue_total", "cierres"))),
]
ETIQ_BLOQUE = {"pub": "Publicidad (solo campañas de Código Inmobiliario)", "lan": "Landing y VSL",
               "crm": "Funnel por fecha de alta del lead", "reu": "Reuniones por fecha de reunión",
               "eco": "Economía registrada en MaKo"}


def calcular_metricas(D):
    """-> {clave: {ventana: (valor, num, den)}}"""
    out = {}
    for m_ in METRICAS:
        out[m_["clave"]] = {}
        for w in list(D.vent):
            try:
                out[m_["clave"]][w] = m_["fn"](D, w)
            except Exception:  # un dato mal formado no debe tumbar el reporte
                out[m_["clave"]][w] = (None, None, None)
    return out


# ----------------------------------------------------------------------------- extracción
class Acceso401(Exception):
    pass


def revisar_401(r):
    if r.get("status") == 401:
        raise Acceso401(r.get("error"))


def extraer(cli, D, hoy):
    for w, (d, h) in D.vent.items():
        D.w[w] = {}
        ds, hs = d.isoformat(), h.isoformat()
        for sid, spec in SPECS.items():
            if w == "ayer_previo" and spec["nivel"] != "kpi" and sid != "meta_campana":
                continue
            r = cli.dash(spec, ds, hs)
            revisar_401(r)
            D.w[w][sid] = r
        for op in (CON_RANGO if w != "ayer_previo" else ["metricas_negocio"]):
            r = cli.op(op, {"desde": ds, "hasta": hs})
            revisar_401(r)
            D.w[w][op] = r
    ayer = (hoy - timedelta(days=1)).isoformat()
    for op in ESTADO:
        D.estado[op] = cli.op(op)
    for sid, spec in ESTADO_DASH.items():
        D.estado[sid] = cli.dash(spec, DESDE_ESTADO, ayer)
    extraer_pipeline(cli, D)


def extraer_pipeline(cli, D):
    """Oportunidades abiertas. Se guardan SOLO IDs y campos operativos (sin nombre, teléfono ni email)."""
    leads = []
    for banda in ("activo", "nutricion"):
        r = cli.op("leads", {"banda": banda, "limite": "500"})
        if not r["ok"]:
            D.notas.append(f"No se pudo listar leads de la banda {banda}: {r.get('error')}")
            continue
        res = r["json"]["resultado"]
        if res.get("omitidos"):
            D.notas.append(f"Banda {banda}: {res['omitidos']} leads quedaron fuera del límite de 500")
        for l in res.get("leads", []):
            leads.append({"id": l.get("id"), "banda": banda, "etapa": l.get("etapa_label") or l.get("etapa"), "etapa_key": l.get("etapa"),
                          "estado": l.get("estado"), "closer": l.get("closer"), "setter": l.get("setter"),
                          "alta": (l.get("created_at") or "")[:10], "monto_cierre_usd": l.get("monto_cierre_usd"),
                          "cobrado_usd": l.get("total_cobrado_usd"), "falta_cobrar_usd": l.get("falta_cobrar_usd")})
    if len(leads) > MAX_LEADS_DETALLE:
        D.notas.append(f"Pipeline: se detallan {MAX_LEADS_DETALLE} de {len(leads)} oportunidades")
    for l in leads[:MAX_LEADS_DETALLE]:
        f = cli.op("ficha_lead", ruta_vars={"id": l["id"]})
        if f["ok"]:
            fl = (f["json"].get("resultado") or {}).get("lead") or {}
            ad = fl.get("anuncio_de_origen")
            l.update({"calificado": fl.get("calificado"), "asistio_j1": fl.get("asistio_j1"),
                      "asistio_j2": fl.get("asistio_j2"), "fecha_j1": fl.get("fecha_junta_1"),
                      "fecha_j2": fl.get("fecha_junta_2"), "motivo_perdida": fl.get("motivo_perdida"),
                      "origen": fl.get("origen"), "venta_tipo": fl.get("venta_tipo"),
                      "anuncio": (ad.get("id") or ad.get("ad_id")) if isinstance(ad, dict) else None})
        h = cli.op("hitos_lead", ruta_vars={"id": l["id"]})
        if h["ok"]:
            l["hitos"] = [{"hito": x.get("hito"), "fecha": (x.get("fecha") or "")[:10], "estado": x.get("estado")}
                          for x in ((h["json"].get("resultado") or {}).get("hitos") or [])]
    D.pipeline = leads


# ----------------------------------------------------------------------------- bloque 0 y A
def estado_fuentes(D):
    todas = []
    for w, ops in D.w.items():
        todas += [(w, k, r) for k, r in ops.items()]
    todas += [("estado", k, r) for k, r in D.estado.items()]
    mal = [(w, k, r) for w, k, r in todas if not (isinstance(r, dict) and r.get("ok"))]
    return todas, mal


def bloque_cabecera(D, hoy, ahora, version):
    todas, mal = estado_fuentes(D)
    L = [f"# Reporte diario — Código Inmobiliario — {hoy.isoformat()}", ""]
    L.append(f"Extracción: {ahora:%Y-%m-%d %H:%M} (hora Argentina). Versión del extractor: {version}. "
             f"Ventanas en días completos hasta {(hoy - timedelta(days=1)).isoformat()}. "
             "El último día de Meta puede no estar consolidado.")
    L.append("Convención: **sin dato** = la fuente no lo devolvió (no es cero). Un cero es un cero que MaKo informó. "
             "Los ratios se recalculan siempre desde numerador y denominador; ningún porcentaje se promedia entre días.")
    if mal:
        motivos = sorted({f"{k}: {r.get('error')}" for w, k, r in mal if isinstance(r, dict) and r.get("error")})
        L += ["", f"> **ACCESO INCOMPLETO A MAKO: {len(mal)} de {len(todas)} consultas fallaron.**"]
        L += [f"> - {m}" for m in motivos[:6]]
        if len(mal) == len(todas):
            L.append("> Ninguna fuente respondió: este reporte NO contiene números.")
    L += ["", "## Ventanas", ""]
    L += tabla_md(["Ventana", "Desde", "Hasta"], [(ETIQ[k], d, h) for k, (d, h) in D.vent.items() if k in ETIQ])
    return L


RESUMEN = ["gasto_ci", "ctr_enlace_ci", "cpc_enlace_ci", "cpm_ci", "agenda_meta_ci", "costo_agenda_meta_ci", "leads",
           "agendas_alta", "r1_prog", "r1_real", "r1_noshow", "r1_sinmarcar", "cobertura_marcado", "calif_alta",
           "visitantes", "play_rate", "cierres_rev", "vendido", "cobrado", "pendiente"]


def bloque_resumen(D, MET):
    L = ["", "## A. Resumen ejecutivo", "",
         "Inversión y ratios de publicidad: **solo campañas de Código Inmobiliario** (las de P2P de la misma cuenta se excluyen). "
         "Ventas, cobros y cierres son **lo registrado en MaKo**, no necesariamente las ventas reales del negocio.", ""]
    por_clave = {m_["clave"]: m_ for m_ in METRICAS}
    filas = []
    for k in RESUMEN:
        m_ = por_clave[k]
        g = lambda w: MET[k].get(w, (None,))[0]
        filas.append([m_["etiqueta"]] + [fnum(g(w), m_["fmt"]) for w in ("ayer", "ult7", "ult28", "mes_actual")])
    L += tabla_md(["Métrica", "Ayer", "7 días", "28 días", "Mes actual"], filas)
    return L


# ----------------------------------------------------------------------------- bloque 1: validación matemática
def chk(nombre, detalle, estado):
    return [nombre, detalle, estado]


def bloque_validacion(D, MET, hoy):
    L = ["", "## 1. Validación matemática", ""]
    L.append("Cada ratio se recalcula desde sus totales y se contrasta con la cifra que informa MaKo. "
             "Ventanas verificadas: 28 días y 7 días.")
    L.append("")
    filas = []
    alertas = []
    for w in ("ult28", "ult7"):
        rs = D.op_json(w, "resumen_marketing") or {}
        meta = rs.get("meta") or {}
        g_t = D.tot(w, "meta_total", "gasto")
        i_t = D.tot(w, "meta_total", "impresiones")
        c_link = D.tot(w, "meta_total", "clics")
        c_tot = n(meta.get("clics_totales"))
        v_t = D.tot(w, "meta_total", "vistas_landing")
        gasto_ci, clics_ci, impr_ci = ci(D, w, "gasto"), ci(D, w, "clics"), ci(D, w, "impresiones")
        pares = [
            ("CPC por clic de enlace (CI)", gasto_ci, clics_ci, 1, None, "usd", "CI: inversión ÷ clics de enlace"),
            ("CPC por clics totales (cuenta completa, incluye P2P)", g_t, c_tot, 1, n(meta.get("cpc_usd")), "usd",
             "es lo que informa MaKo como cpc_usd; usa clics TOTALES, no de enlace"),
            ("CPC por clic de enlace (cuenta completa)", g_t, c_link, 1, None, "usd", "no es el cpc_usd de MaKo"),
            ("CTR de enlace (cuenta completa)", c_link, i_t, 100, n(meta.get("ctr_link_pct")), "pct", "clics de enlace ÷ impresiones"),
            ("CTR clics totales (cuenta completa)", c_tot, i_t, 100, n(meta.get("ctr_clics_totales_pct")), "pct", "clics totales ÷ impresiones"),
            ("CPM (cuenta completa)", g_t, i_t, 1000, n(meta.get("cpm_usd")), "usd", "inversión ÷ impresiones × 1000"),
            ("Costo por visita a landing Meta (cuenta completa)", g_t, v_t, 1, n(meta.get("costo_por_landing_view_usd")), "usd", ""),
            ("CPM (CI)", gasto_ci, impr_ci, 1000, None, "usd", "CI = sin campañas P2P"),
        ]
        for nom, num, den, k, informado, f, nota in pares:
            propio = div(num, den, k)
            if informado is None:
                estado = "propio (MaKo no lo informa)" if propio is not None else "sin dato"
            elif propio is None:
                estado = "sin dato"
            else:
                estado = "OK" if abs(propio - informado) <= max(0.015, abs(informado) * 0.01) else "DIFIERE"
            if estado == "DIFIERE":
                alertas.append(f"{nom} ({w}): propio {fnum(propio, f)} vs MaKo {fnum(informado, f)}")
            filas.append([w, nom, fnum(num, "usd" if nom.startswith(("CPC", "CPM", "Costo")) else "n"),
                          fnum(den) if den is not None else "sin dato", fnum(propio, f),
                          fnum(informado, f) if informado is not None else "—", estado, nota])
    L += tabla_md(["Ventana", "Ratio", "Numerador", "Denominador", "Recalculado", "Informado por MaKo", "Estado", "Nota"], filas)
    L += ["",
          "**Clics:** hay tres cosas distintas. *Clics totales* (reacciones, perfil, «ver más», enlace) vienen de `resumen_marketing`; "
          "*clics de enlace* son los del Dashboard y `metricas_negocio`; *visitas según Meta* son las vistas de landing del píxel; "
          "*visitas MaKo* son las del snippet propio; *visitantes únicos* se calculan sobre todo el período y no se suman. "
          "No se mezclan nunca en un mismo ratio.", ""]

    # --- consistencia entre fuentes
    cons = []
    for w in ("ult28", "ult7"):
        rs = D.op_json(w, "resumen_marketing") or {}
        mn = D.op_json(w, "metricas_negocio") or {}
        tt = mn.get("totales") or {}
        g1, g2, g3 = D.tot(w, "meta_total", "gasto"), n(tt.get("meta_inversion_usd")), n((rs.get("meta") or {}).get("gasto_usd"))
        gs = suma(f["v"].get("gasto") for f in D.filas(w, "meta_campana"))
        iguales = all(x is not None and abs(x - g1) < 0.05 for x in (g2, g3, gs)) if g1 is not None else False
        cons.append(chk(f"Inversión {w}: Dashboard {fnum(g1,'usd')} · metricas_negocio {fnum(g2,'usd')} · resumen {fnum(g3,'usd')} · suma de campañas {fnum(gs,'usd')}",
                        "las cuatro fuentes deben coincidir", "OK" if iguales else "REVISAR"))
        c1, c2, c3 = D.tot(w, "meta_total", "clics"), n(tt.get("meta_clics_link")), n((rs.get("meta") or {}).get("clics_link"))
        cons.append(chk(f"Clics de enlace {w}: Dashboard {fnum(c1)} · metricas_negocio {fnum(c2)} · resumen {fnum(c3)}",
                        "deben coincidir", "OK" if c1 is not None and c1 == c2 == c3 else "REVISAR"))
        # visitantes únicos: suma de filas diarias vs total
        filas_d = (mn.get("filas") or [])
        sd = suma(x.get("landing_visitantes") for x in filas_d)
        tv, dv = n(tt.get("landing_visitantes")), D.tot(w, "visitas_total", "visitantes")
        cons.append(chk(f"Visitantes únicos {w}: suma de días {fnum(sd)} · total del período {fnum(tv)} · Dashboard {fnum(dv)}",
                        "la suma diaria NO es el único del período (una persona vuelve)", "INFO" if sd is not None and tv is not None and sd != tv else "OK"))
        # VSL
        vs = (rs.get("vsl_plays"), n(tt.get("vsl_plays")), D.tot(w, "vsl_total", "reproducciones"), D.tot(w, "ret_vsl_total", "arrancaron"))
        cons.append(chk(f"VSL {w}: resumen_marketing {fnum(n(vs[0]))} · metricas_negocio {fnum(vs[1])} · Dashboard reproducciones {fnum(vs[2])} · retención arrancaron {fnum(vs[3])}",
                        "cuatro definiciones distintas de «play»; no se comparan entre sí", "INFO"))
        # no-show
        ns_dash = D.tot(w, "crm_total_ag", "no_show")
        ns, sm = n(tt.get("j1_noshow")), n(tt.get("j1_sin_marcar"))
        ag_dash = D.tot(w, "crm_total_ag", "agendas")
        cons.append(chk(f"No-show {w}: Dashboard {fnum(ns_dash)} (= agendas {fnum(ag_dash)} − asistieron: incluye sin marcar) · metricas_negocio {fnum(ns)} no-show + {fnum(sm)} sin marcar",
                        "se usa la separación de metricas_negocio", "INFO"))
        # base de fecha
        cons.append(chk(f"Base de fecha {w}: asistieron por fecha de ALTA {fnum(D.tot(w,'crm_total','asistencias'))} · realizadas por fecha de REUNIÓN {fnum(n(tt.get('j1_realizadas')))}",
                        "no se dividen entre sí: cada conversión declara su base", "INFO"))
        # leads = agendas
        lt, la = D.tot(w, "crm_total", "leads"), D.tot(w, "crm_total", "agendas")
        if lt is not None and la is not None:
            cons.append(chk(f"Leads {fnum(lt)} vs leads con agenda {fnum(la)} ({w}, por alta)",
                            "si son iguales, un lead solo existe al agendar: «agenda ÷ lead» no es una conversión real y el tope del embudo está en formularios/visitas" if lt == la else "difieren: hay leads sin agenda",
                            "REVISAR" if lt == la else "OK"))
        # AGENDA Meta vs CRM
        am = D.op_json(w, "agendas_meta_crm") or {}
        cons.append(chk(f"AGENDA {w}: Meta (campañas CI) {fnum(ci(D,w,'agendas'))} · Meta (cuenta) {fnum(D.tot(w,'meta_total','agendas'))} · MaKo «según Meta» {fnum(n(am.get('agendas_segun_meta')))} · CRM «según CRM» {fnum(n(am.get('agendas_segun_crm')))} · agendas creadas {fnum(n(tt.get('agendas_creadas')))} · R1 programadas {fnum(n(tt.get('j1_programadas')))}",
                        "Meta mide eventos del píxel; el CRM mide reuniones. Sin Booking UID vinculado NO están conciliadas aunque se parezcan", "NO CONCILIADO"))
        cie = rep(D, w, "t", "ganados")
        cons.append(chk(f"Cierres {w}: MaKo cuenta {fnum(cie)} (leads con fecha de cierre en la etapa «Calificado», clave interna `ganado`) · leads hoy en etapa «Cerrados»: {n_etapa(D, 'Cerrados')} (stock)",
                        "no se sabe cuál de las dos etapas representa la venta cerrada del negocio; el reporte no la elige", "NO CONCILIADO"))
        g_anu = suma(a["gasto"] for a in anuncios_unidos(D, w) if not es_p2p(a["campana"] or ""))
        g_ci = ci(D, w, "gasto")
        if g_anu is not None and g_ci is not None:
            cons.append(chk(f"Suma de anuncios CI {w}: {fnum(g_anu,'usd')} vs inversión de campañas CI {fnum(g_ci,'usd')}",
                            "los anuncios sin campaña conocida se asumen de CI: la suma debe coincidir", "OK" if abs(g_anu - g_ci) < 0.5 else "REVISAR"))
        # cobertura de filas
        for spec in ("meta_campana", "meta_conjunto", "meta_anuncio", "crm_anuncio", "crm_closer"):
            t = D.t(w, spec)
            if t and t.get("fuera"):
                cons.append(chk(f"Truncamiento {w}/{spec}: {t['fuera']} filas fuera del límite de {LIMITE_DASH}", "los totales siguen siendo correctos; el detalle está incompleto", "ALERTA"))
    L += ["### Consistencia entre fuentes", ""] + tabla_md(["Verificación", "Lectura", "Estado"], cons)
    # P2P
    p = p2p_gasto(D, "ult28")
    L += ["", f"**P2P en la misma cuenta publicitaria:** USD {fnum(p,'usd')} en 28 días (campañas cuyo nombre contiene «P2P»). "
          "Se excluyen de todos los ratios de Código Inmobiliario; si hay campañas de CI con otro nombre, hay que avisarlo."]
    if alertas:
        L += ["", "**Diferencias detectadas:**"] + [f"- {a}" for a in alertas]
    D.validacion = {"alertas": alertas, "cons": cons}
    return L


# ----------------------------------------------------------------------------- bloque 2: tablero
def bloque_tablero(D, MET):
    L = ["", "## 2. Comparación temporal", "",
         "Cambio absoluto y porcentual contra el período comparable. «base<3» = base demasiado chica para dar porcentaje: se informan conteos. "
         "Estado actual (MRR, cobros pendientes) está en los bloques 7 y 8, no se suma por día.", ""]
    cab = ["Métrica", "Ayer", "7 días", "7 prev", "Δ7", "%7", "28 días", "28 prev", "Δ28", "%28", "Mes", "Mes ant.", "Δmes", "%mes"]
    for bl in ("pub", "lan", "crm", "reu", "eco"):
        filas = []
        for m_ in [x for x in METRICAS if x["bloque"] == bl]:
            g = lambda w, k=m_["clave"]: MET[k].get(w, (None,))[0]
            f = m_["fmt"]
            d7, p7 = delta(g("ult7"), g("ult7_previos"), f)
            d28, p28 = delta(g("ult28"), g("ult28_previos"), f)
            dm, pm = delta(g("mes_actual"), g("mes_anterior_mismo_periodo"), f)
            filas.append([m_["etiqueta"], fnum(g("ayer"), f), fnum(g("ult7"), f), fnum(g("ult7_previos"), f), d7, p7,
                          fnum(g("ult28"), f), fnum(g("ult28_previos"), f), d28, p28, fnum(g("mes_actual"), f),
                          fnum(g("mes_anterior_mismo_periodo"), f), dm, pm])
        L += [f"### {ETIQ_BLOQUE[bl]}"] + tabla_md(cab, filas) + [""]
    # numeradores y denominadores
    filas = []
    for m_ in METRICAS:
        for w in ("ult7", "ult28"):
            val, num, den = MET[m_["clave"]].get(w, (None, None, None))
            if num is not None or den is not None:
                filas.append([m_["etiqueta"], ETIQ[w], fnum(num, "usd" if m_["fmt"] == "usd" else "n"), fnum(den), fnum(val, m_["fmt"])])
    L += ["### Numeradores y denominadores de cada ratio", ""] + tabla_md(["Ratio", "Ventana", "Numerador", "Denominador", "Resultado"], filas)
    return L


# ----------------------------------------------------------------------------- bloque 3: publicidad
def recortar(s, k=38):
    s = s or ""
    return s if len(s) <= k else s[: k - 1] + "…"


def anuncios_unidos(D, w):
    rend = {str(a.get("ad_id")): a for a in ((D.op_json(w, "rendimiento_anuncios") or {}).get("anuncios") or [])}
    meta = {str(f["ref"]): f for f in D.filas(w, "meta_anuncio") if f.get("ref")}
    crm = {str(f["k"]): f for f in D.filas(w, "crm_anuncio")}
    out = []
    for ad_id in list(dict.fromkeys(list(meta.keys()) + list(rend.keys()))):
        m_, r_, c_ = meta.get(ad_id), rend.get(ad_id, {}), crm.get(ad_id)
        mv = m_["v"] if m_ else {}
        cv = c_["v"] if c_ else {}
        gasto = n(mv.get("gasto")) if m_ else n(r_.get("gasto_usd"))
        impr = n(mv.get("impresiones")) if m_ else n(r_.get("impresiones"))
        frec = n(r_.get("frecuencia"))
        out.append({
            "id": ad_id, "anuncio": (m_ or {}).get("k") or r_.get("anuncio"), "campana": r_.get("campana"),
            "conjunto": r_.get("conjunto"), "gasto": gasto, "impr": impr, "frec": frec,
            "alcance": div(impr, frec), "clics": n(mv.get("clics")) if m_ else None,
            "vistas": n(mv.get("vistas_landing")) if m_ else None, "agenda_meta": n(mv.get("agendas")) if m_ else n(r_.get("agendas_meta")),
            "hook": n(r_.get("hook_rate_pct")), "hold": n(r_.get("hold_rate_pct")), "veredicto": r_.get("veredicto"),
            "crm": cv if c_ else None,
        })
    return out


def tabla_anuncios(D, w):
    ads = anuncios_unidos(D, w)
    ci_ads = [a for a in ads if not es_p2p(a["campana"] or "")]
    p2p = [a for a in ads if es_p2p(a["campana"] or "")]
    ci_ads.sort(key=lambda a: -(a["gasto"] or 0))
    total = suma(a["gasto"] for a in ci_ads)
    L, acum = [], 0.0
    ent, com = [], []
    for a in ci_ads:
        if not a["gasto"]:
            continue
        acum += a["gasto"]
        ent.append([recortar(a["anuncio"]), recortar(a["campana"], 22), fnum(a["gasto"], "usd"),
                    fnum(div(a["gasto"], total, 100), "pct"), fnum(div(acum, total, 100), "pct"), fnum(a["impr"]),
                    fnum(a["alcance"]) + " (est.)" if a["alcance"] is not None else "sin dato", fnum(a["frec"], "d1"),
                    fnum(div(a["gasto"], a["impr"], 1000), "usd"), fnum(a["clics"]),
                    fnum(div(a["clics"], a["impr"], 100), "pct"), fnum(div(a["gasto"], a["clics"]), "usd"),
                    fnum(a["hook"], "pct"), fnum(a["hold"], "pct"), fnum(a["vistas"]), fnum(a["agenda_meta"]),
                    fnum(div(a["gasto"], a["agenda_meta"]), "usd")])
        c = a["crm"]
        tabla_crm = D.t(w, "crm_anuncio")
        if c is None and tabla_crm and not tabla_crm.get("fuera"):
            c = {k_: 0 for k_ in ("leads", "agendas", "asistencias", "calificados", "cierres", "vendido", "cobrado")}
        g = lambda k: n(c.get(k)) if c else None
        ag, asi, cal, cie = g("agendas"), g("asistencias"), g("calificados"), g("cierres")
        com.append([recortar(a["anuncio"]), fnum(g("leads")), fnum(ag), fnum(div(a["gasto"], ag), "usd"), fnum(asi),
                    fnum(cal), fnum(div(a["gasto"], cal), "usd"), "sin dato", fnum(cie), fnum(g("cobrado"), "usd"),
                    fnum(div(a["gasto"], cie), "usd") if cie else "sin cierres registrados",
                    fnum(div(g("vendido"), a["gasto"]), "x") if cie else "sin cierres registrados",
                    fnum(div(g("cobrado"), a["gasto"]), "x") if cie else "sin cierres registrados", recortar(a["veredicto"] or "sin dato", 14)])
    L += tabla_md(["Anuncio", "Campaña", "Gasto", "% gasto", "% acum.", "Impr.", "Alcance", "Frec.", "CPM", "Clics enlace", "CTR enlace",
                   "CPC enlace", "Hook", "Hold", "Visitas LP (Meta)", "AGENDA Meta", "USD/AGENDA Meta"], ent)
    L += ["", "Resultados comerciales por anuncio (atribución **registrada** en el CRM, por fecha de alta del lead; no corroborada):", ""]
    L += tabla_md(["Anuncio", "Leads CRM", "Agendas CRM", "USD/agenda CRM", "Asistieron", "Calificados", "USD/calificado", "Ofertas",
                   "Cierres", "Cobrado USD", "CAC", "ROAS contratado", "ROAS cobrado", "Veredicto MaKo"], com)
    tc = D.t(w, "crm_anuncio")
    lt = D.tot(w, "crm_total", "leads")
    if tc and lt is not None:
        atr = suma(f["v"].get("leads") for f in tc["filas"])
        L += ["", f"Leads del CRM en la ventana: {fnum(lt)}; atribuidos a un anuncio con nombre: {fnum(atr)}; "
              f"sin anuncio atribuido: {fnum(lt - atr if atr is not None else None)}" + (f" (tabla truncada: {tc['fuera']} filas fuera)" if tc.get("fuera") else "") + "."]
    if p2p:
        L += ["", f"Excluidos por ser campañas P2P: {len(p2p)} anuncios, USD {fnum(suma(a['gasto'] for a in p2p),'usd')}."]
    # concentración
    acum, cuantos = 0.0, 0
    for a in ci_ads:
        if not a["gasto"]:
            continue
        acum += a["gasto"]
        cuantos += 1
        if total and acum / total >= 0.8:
            break
    if total:
        L += ["", f"Concentración: {cuantos} anuncios acumulan el {fnum(div(acum, total, 100), 'pct')} de la inversión CI de la ventana "
              f"(USD {fnum(total,'usd')} en {len([a for a in ci_ads if a['gasto']])} anuncios con gasto)."]
    return L


def bloque_publicidad(D, MET):
    L = ["", "## 3. Desglose publicitario", "",
         "Solo campañas de Código Inmobiliario. Alcance por anuncio = impresiones ÷ frecuencia (estimado, no medido: MaKo no guarda alcance único). "
         "«Reservas reales vinculadas»: sin Booking UID de Cal.com no hay vínculo anuncio→reserva; se muestran las agendas del CRM atribuidas al anuncio.", ""]
    for w in ("ult28", "ult7", "ayer"):
        L += [f"### Campañas — {ETIQ[w]} ({D.vent[w][0]} a {D.vent[w][1]})", ""]
        crm_c = {str(f["k"]): f for f in D.filas(w, "crm_campana")}
        filas = []
        for f in D.filas(w, "meta_campana"):
            v_ = f["v"]
            es = es_p2p(f["k"])
            c = crm_c.get(str(f.get("ref") or ""))
            cv = c["v"] if c else {}
            filas.append([recortar(f["k"], 40) + (" [P2P: excluida]" if es else ""), fnum(v_.get("gasto"), "usd"), fnum(v_.get("impresiones")),
                          fnum(v_.get("clics")), fnum(div(v_.get("clics"), v_.get("impresiones"), 100), "pct"),
                          fnum(div(v_.get("gasto"), v_.get("clics")), "usd"), fnum(div(v_.get("gasto"), v_.get("impresiones"), 1000), "usd"),
                          fnum(v_.get("vistas_landing")), fnum(v_.get("agendas")), fnum(div(v_.get("gasto"), v_.get("agendas")), "usd"),
                          fnum(n(cv.get("agendas"))) if c else "sin dato", fnum(n(cv.get("asistencias"))) if c else "sin dato",
                          fnum(n(cv.get("calificados"))) if c else "sin dato", fnum(n(cv.get("cierres"))) if c else "sin dato"])
        L += tabla_md(["Campaña", "Gasto", "Impr.", "Clics enlace", "CTR enlace", "CPC enlace", "CPM", "Visitas LP (Meta)", "AGENDA Meta",
                       "USD/AGENDA", "Agendas CRM", "Asistieron", "Calificados", "Cierres"], filas) + [""]
        if w == "ayer":
            continue
        L += [f"### Conjuntos — {ETIQ[w]}", ""]
        por_conj = {}
        conj_p2p = {a["conjunto"] for a in anuncios_unidos(D, w) if es_p2p(a["campana"] or "")}
        for a in anuncios_unidos(D, w):
            if es_p2p(a["campana"] or ""):
                continue
            x = por_conj.setdefault(a["conjunto"] or "(sin conjunto)", {"ag": 0, "asi": 0, "cal": 0, "cie": 0, "tiene": False})
            if a["crm"]:
                x["tiene"] = True
                for k_, kk in (("ag", "agendas"), ("asi", "asistencias"), ("cal", "calificados"), ("cie", "cierres")):
                    x[k_] += n(a["crm"].get(kk)) or 0
        filas = []
        for f in D.filas(w, "meta_conjunto"):
            v_ = f["v"]
            if f["k"] in conj_p2p and f["k"] not in por_conj:
                continue
            x = por_conj.get(f["k"])
            tiene = bool(x and x["tiene"])
            filas.append([recortar(f["k"], 40), fnum(v_.get("gasto"), "usd"), fnum(v_.get("impresiones")), fnum(v_.get("clics")),
                          fnum(div(v_.get("clics"), v_.get("impresiones"), 100), "pct"), fnum(div(v_.get("gasto"), v_.get("clics")), "usd"),
                          fnum(div(v_.get("gasto"), v_.get("impresiones"), 1000), "usd"), fnum(v_.get("vistas_landing")), fnum(v_.get("agendas")),
                          fnum(div(v_.get("gasto"), v_.get("agendas")), "usd"),
                          fnum(x["ag"]) if tiene else "sin dato", fnum(x["asi"]) if tiene else "sin dato",
                          fnum(x["cal"]) if tiene else "sin dato", fnum(x["cie"]) if tiene else "sin dato"])
        L += tabla_md(["Conjunto", "Gasto", "Impr.", "Clics enlace", "CTR enlace", "CPC enlace", "CPM", "Visitas LP (Meta)", "AGENDA Meta",
                       "USD/AGENDA", "Agendas CRM*", "Asistieron*", "Calificados*", "Cierres*"], filas)
        L += ["", "*Resultados del CRM sumados desde los anuncios de cada conjunto.", ""]
    for w in ("ult28", "ult7", "ayer"):
        L += [f"### Anuncios — {ETIQ[w]}", ""] + tabla_anuncios(D, w) + [""]
    # evolución por anuncio
    L += ["### Evolución del gasto y de las AGENDA de Meta por anuncio (CI)", ""]
    base = [a for a in anuncios_unidos(D, "ult28") if not es_p2p(a["campana"] or "") and a["gasto"]]
    base.sort(key=lambda a: -a["gasto"])
    wins = ["ayer", "ult7", "ult7_previos", "ult28", "ult28_previos", "mes_actual"]
    idx = {w: {a["id"]: a for a in anuncios_unidos(D, w)} for w in wins}
    filas = []
    for a in base[:15]:
        fila = [recortar(a["anuncio"], 34)]
        for w in wins:
            x = idx[w].get(a["id"])
            fila.append(f"{fnum(x['gasto'],'usd')} / {fnum(x['agenda_meta'])}" if x and x["gasto"] is not None else "—")
        filas.append(fila)
    L += tabla_md(["Anuncio (gasto USD / AGENDA Meta)"] + [ETIQ[w] for w in wins], filas)
    # retención de creativos
    L += ["", "### Retención de creativos (por guion) — 28 días", ""]
    res = {f["k"]: f["v"] for f in D.filas("ult28", "guion_resultado")}
    filas = []
    for f in D.filas("ult28", "guion_retencion"):
        v_ = f["v"]
        r2 = res.get(f["k"], {})
        filas.append([recortar(f["k"], 36), fnum(v_.get("gasto"), "usd"), fnum(v_.get("impresiones")), fnum(v_.get("plays_3s")),
                      fnum(div(v_.get("plays_3s"), v_.get("impresiones"), 100), "pct"), fnum(v_.get("thruplays")),
                      fnum(div(v_.get("thruplays"), v_.get("plays_3s"), 100), "pct"), fnum(v_.get("p25")), fnum(v_.get("p50")),
                      fnum(v_.get("p75")), fnum(v_.get("p100")), fnum(div(v_.get("p100"), v_.get("plays_3s"), 100), "pct"),
                      fnum(n(r2.get("agendas"))), fnum(n(r2.get("cierres")))])
    L += tabla_md(["Guion", "Gasto", "Impr.", "Plays 3s", "Hook (3s÷impr.)", "ThruPlays", "ThruPlay÷3s", "25%", "50%", "75%", "100%",
                   "100%÷3s", "Agendas", "Cierres"], filas)
    t = D.t("ult28", "guion_retencion")
    if t and t.get("fuera"):
        L.append(f"\nTruncado: {t['fuera']} guiones fuera del límite de {LIMITE_DASH}.")
    return L


# ----------------------------------------------------------------------------- bloque 4: landing y VSL
def fila_tabla(f, cols, fmt_list=None):
    return [fnum(n(f["v"].get(c))) for c in cols]


def bloque_landing(D, MET):
    L = ["", "## 4. Landing y VSL", ""]
    L.append("Fuente: Ops Center → Landing / Dashboard de MaKo (snippet propio). **No disponibles en la API:** sesiones, duración total de la VSL, "
             "tiempo promedio de reproducción, formularios *iniciados* (solo hay completados), visitas por dispositivo o versión (solo clics por dispositivo; "
             "la «versión» se aproxima con la URL de la página).")
    L.append("")
    for w in ("ult28", "ult7", "ayer"):
        L += [f"### {ETIQ[w]} ({D.vent[w][0]} a {D.vent[w][1]})", ""]
        sc = {f["k"]: f["v"] for f in D.filas(w, "scroll_pagina")}
        filas = []
        for f in D.filas(w, "visitas_pagina"):
            s = sc.get(f["k"], {})
            med = n(s.get("medidos"))
            filas.append([recortar(f["k"], 44), fnum(f["v"].get("visitas")), fnum(f["v"].get("visitantes")), fnum(med),
                          fnum(div(s.get("llegaron_25"), med, 100), "pct"), fnum(div(s.get("llegaron_50"), med, 100), "pct"),
                          fnum(div(s.get("llegaron_75"), med, 100), "pct"), fnum(div(s.get("llegaron_100"), med, 100), "pct")])
        L += ["Por página/versión de landing:", ""] + tabla_md(["Página", "Visitas", "Visitantes únicos", "Scroll medidos", "Bajó 25%", "50%", "75%", "100%"], filas)
        L += ["", "Por fuente de tráfico:", ""] + tabla_md(["Origen", "Visitas", "Visitantes únicos"],
              [[recortar(f["k"], 40), fnum(f["v"].get("visitas")), fnum(f["v"].get("visitantes"))] for f in D.filas(w, "visitas_origen")])
        vsl = D.filas(w, "vsl_video")
        L += ["", "VSL por video (personas y espectadores se miden solo entre quienes generaron eventos de ese video; «(sin dato)» agrupa eventos de página sin video asociado; "
              "el play rate global está en el bloque 2):", ""]
        L += tabla_md(["Video", "Eventos", "Reproducciones", "Personas", "Espectadores", "Agendaron"],
              [[recortar(f["k"], 44), fnum(f["v"].get("eventos")), fnum(f["v"].get("reproducciones")), fnum(f["v"].get("personas")),
                fnum(f["v"].get("espectadores")), fnum(f["v"].get("agendaron"))] for f in vsl])
        L += ["", "Retención de la VSL por video (tasas = personas que pasaron ÷ medidos):", ""]
        L += tabla_md(["Video", "Arrancaron", "Medidos", "25%", "50%", "75%", "Final", "% 25", "% 50", "% 75", "% final"],
              [[recortar(f["k"], 44), fnum(f["v"].get("arrancaron")), fnum(f["v"].get("medidos")), fnum(f["v"].get("pasaron_25")),
                fnum(f["v"].get("pasaron_50")), fnum(f["v"].get("pasaron_75")), fnum(f["v"].get("llegaron_final")),
                fnum(div(f["v"].get("pasaron_25"), f["v"].get("medidos"), 100), "pct"), fnum(div(f["v"].get("pasaron_50"), f["v"].get("medidos"), 100), "pct"),
                fnum(div(f["v"].get("pasaron_75"), f["v"].get("medidos"), 100), "pct"), fnum(div(f["v"].get("llegaron_final"), f["v"].get("medidos"), 100), "pct")]
               for f in D.filas(w, "ret_vsl_video")])
        cortes = {f["k"]: f["v"] for f in D.filas(w, "ret_vsl_corte")}
        filas = []
        for c in ("15", "30", "60"):
            x = cortes.get(c)
            filas.append([f"{c} segundos", fnum(n(x.get("pasaron_corte"))) if x else "sin dato", fnum(n(x.get("medidos_corte"))) if x else "sin dato",
                          fnum(div(x.get("pasaron_corte"), x.get("medidos_corte"), 100), "pct") if x else "sin dato"])
        L += ["", "Retención por segundo (todos los videos):", ""] + tabla_md(["Corte", "Siguen viendo", "Medidos", "% siguen"], filas)
        L += ["", "Clics en la landing por dispositivo:", ""] + tabla_md(["Dispositivo", "Clics", "Personas"],
              [[f["k"], fnum(f["v"].get("clics")), fnum(f["v"].get("personas"))] for f in D.filas(w, "clics_disp")])
        L += ["", "Clics por destino / CTA (los 8 principales):", ""] + tabla_md(["Destino", "Clics", "Personas"],
              [[recortar(f["k"], 60), fnum(f["v"].get("clics")), fnum(f["v"].get("personas"))] for f in D.filas(w, "clics_destino")[:8]])
        crm_o = {f["k"]: f["v"] for f in D.filas(w, "crm_origen")}
        vis = D.tot(w, "visitas_total", "visitantes")
        lp = crm_o.get("Landing", {})
        L += ["", f"Formularios completados: {fnum(D.tot(w,'formularios','respuestas'))} respuestas de {fnum(D.tot(w,'formularios','leads'))} leads. "
              f"Agendas CRM con origen Landing (por alta): {fnum(n(lp.get('agendas')))}. "
              f"Conversión visitante único → agenda (origen Landing): {fnum(div(lp.get('agendas'), vis, 100), 'pct')} "
              f"(numerador {fnum(n(lp.get('agendas')))}, denominador {fnum(vis)}; bases de fecha distintas: alta vs. visita).", ""]
    return L


# ----------------------------------------------------------------------------- bloque 5: funnel
def bloque_funnel(D, MET):
    L = ["", "## 5. Funnel comercial completo", ""]
    L.append("Dos bases de fecha que **no se mezclan**: *por alta* (cohorte de leads creados en la ventana) y *por fecha de reunión*. "
             "Las cohortes recientes no maduraron: una agenda de hace 3 días todavía puede asistir o cerrar.")
    L.append("")
    cab = ["Etapa"] + [ETIQ[w] for w in VENTANAS_TABLERO]
    ws = [w for w in VENTANAS_TABLERO if w in D.vent]
    def fila(etq, f):
        return [etq] + [fnum(f(w)) for w in ws]
    cab = ["Etapa"] + [ETIQ[w] for w in ws]
    tt = lambda k: (lambda w: rep(D, w, "t", k))
    def desc(w):
        if not D.t(w, "crm_etapa"):
            return None
        return next((n(f["v"].get("leads")) for f in D.filas(w, "crm_etapa") if "descal" in (f["k"] or "").lower()), 0)
    pp = lambda w: n(((D.op_json(w, "ingresos") or {}).get("clientes_con_primer_pago_en_ventana")))
    filas = [
        fila("Leads nuevos (alta)", lambda w: D.tot(w, "crm_total", "leads")),
        fila("Agendas creadas (fecha de creación de la agenda)", lambda w: rep(D, w, "t", "agendas_creadas")),
        fila("R1 programadas (fecha de reunión)", tt("j1_programadas")),
        fila("R1 realizadas (asistencia marcada)", tt("j1_realizadas")),
        fila("R1 no-show (marcado)", tt("j1_noshow")),
        fila("R1 asistencia desconocida (sin marcar)", tt("j1_sin_marcar")),
        fila("Cancelaciones", lambda w: None),
        fila("Reprogramaciones", lambda w: None),
        fila("Calificados (alta)", lambda w: D.tot(w, "crm_total", "calificados")),
        fila("Descalificados (alta, etapa «Descalificado»)", desc),
        fila("Pendientes de calificación", lambda w: None),
        fila("R2 programadas", tt("j2_programadas")),
        fila("R2 realizadas", tt("j2_realizadas")),
        fila("Ofertas presentadas", lambda w: None),
        fila("Aceptaciones comerciales", lambda w: None),
        fila("Primeros pagos (clientes con primer pago en la ventana)", pp),
        fila("Cierres registrados (fecha de cierre)", tt("ganados")),
    ]
    L += tabla_md(cab, filas)
    L += ["", f"Stock actual (no es un flujo): {n_etapa(D, 'Calificado')} leads en la etapa «Calificado» (clave interna `ganado`, la que MaKo cuenta como cierre) y {n_etapa(D, 'Cerrados')} en la etapa «Cerrados». "
          "No está confirmado cuál de las dos representa una venta cerrada; la fila «Cierres registrados» usa solo la primera.", "",
          "«sin dato» = MaKo no lo registra o no lo expone: cancelaciones y reprogramaciones (la fecha de reunión se pisa al reagendar y una "
          "reunión cancelada deja la fecha vacía), ofertas presentadas, aceptaciones y pendientes de calificación. "
          "Pedir a Joan/closers que lo registren en el CRM.", ""]
    # conversiones
    filas = []
    def conv(nom, nf, df, base, cob_nf=None):
        for w in ("ult28", "ult7"):
            num, den = nf(w), df(w)
            cob = ""
            filas.append([nom, ETIQ[w], fnum(num), fnum(den), fnum(div(num, den, 100), "pct") if (den or 0) >= 3 else ("base<3" if den else "sin dato"), base])
    conv("Agenda ÷ leads", lambda w: D.tot(w, "crm_total", "agendas"), lambda w: D.tot(w, "crm_total", "leads"), "por alta")
    conv("Asistieron ÷ agendas", lambda w: D.tot(w, "crm_total", "asistencias"), lambda w: D.tot(w, "crm_total", "agendas"), "por alta (cohorte inmadura)")
    conv("Calificados ÷ asistieron", lambda w: D.tot(w, "crm_total", "calificados"), lambda w: D.tot(w, "crm_total", "asistencias"), "por alta")
    conv("Cierres ÷ calificados", lambda w: D.tot(w, "crm_total", "cierres"), lambda w: D.tot(w, "crm_total", "calificados"), "por alta")
    conv("Cierres ÷ asistieron", lambda w: D.tot(w, "crm_total", "cierres"), lambda w: D.tot(w, "crm_total", "asistencias"), "por alta")
    conv("R1 realizadas ÷ programadas (piso)", tt("j1_realizadas"), tt("j1_programadas"), "fecha de reunión; el sin marcar cuenta como no realizada")
    conv("R1 realizadas ÷ (realizadas + no-show)", tt("j1_realizadas"), lambda w: suma([rep(D, w, "t", "j1_realizadas"), rep(D, w, "t", "j1_noshow")]), "fecha de reunión; solo marcadas")
    conv("Cobertura de asistencia marcada", lambda w: suma([rep(D, w, "t", "j1_realizadas"), rep(D, w, "t", "j1_noshow")]), tt("j1_programadas"), "fecha de reunión")
    conv("R2 programadas ÷ R1 realizadas", tt("j2_programadas"), tt("j1_realizadas"), "fecha de reunión")
    L += ["### Conversiones con numerador, denominador y base"] + [""] + tabla_md(["Conversión", "Ventana", "Numerador", "Denominador", "Tasa", "Base de fecha / cobertura"], filas)
    # maduras
    em = D.op_json("ult28", "embudo_maduro") or {}
    L += ["", f"Cohortes maduras (R1 hace 14 días o más, histórico): {fnum(n(em.get('cohortes_maduras')))} semanas, {fnum(n(em.get('reuniones_1')))} R1, "
          f"{fnum(n(em.get('asistencias')))} asistencias, {fnum(n(em.get('limpias')))} limpias, {fnum(n(em.get('cierres')))} cierres "
          f"(cierre ÷ limpias: {fnum(n(em.get('tasa_cierre_madura_pct')), 'pct')})."]
    # cortes
    def corte(spec, titulo, ventanas_=("ult28", "ult7")):
        out = []
        for w in ventanas_:
            filas_ = []
            for f in D.filas(w, spec):
                v_ = f["v"]
                filas_.append([recortar(f["k"], 36), fnum(n(v_.get("leads"))), fnum(n(v_.get("agendas"))), fnum(n(v_.get("asistencias"))),
                               fnum(n(v_.get("calificados"))), fnum(n(v_.get("cierres"))), fnum(n(v_.get("vendido")), "usd") if "vendido" in v_ else "—",
                               fnum(n(v_.get("cobrado")), "usd") if "cobrado" in v_ else "—"])
            out += [f"### {titulo} — {ETIQ[w]}", ""] + tabla_md([titulo.split(' (')[0], "Leads", "Agendas", "Asistieron", "Calificados", "Cierres", "Vendido", "Cobrado"], filas_) + [""]
        return out
    L += [""] + corte("crm_closer", "Vendedor (closer; base: fecha de agenda)")
    L += ["Los nombres de closers pueden salir anonimizados («Closer 1») por HTTP; si es así, falta el mapa de nombres.", ""]
    L += corte("crm_origen", "Canal de origen (base: alta)", ("ult28",)) + corte("crm_producto", "Oferta / producto (base: alta)", ("ult28",))
    L += corte("crm_etapa", "Etapa actual del lead (base: alta)", ("ult28",))
    L += ["### Motivos de pérdida documentados — 28 días", ""] + tabla_md(["Motivo", "Leads", "Cierres"],
          [[recortar(f["k"], 40), fnum(n(f["v"].get("leads"))), fnum(n(f["v"].get("cierres")))] for f in D.filas("ult28", "crm_motivo")])
    L += ["", "«Segmento» (agentes, dueños, brokers, proyectos) no existe como campo en MaKo: sin dato.", ""]
    return L


# ----------------------------------------------------------------------------- bloque 6: pipeline
def fecha_iso(t):
    """«dd/mm/aaaa» -> «aaaa-mm-dd»; vacío -> None."""
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", t or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def ultimo_y_proximo(l, hoy):
    """Última actividad = último hito cumplido (done). Próximo paso = primer hito pendiente con fecha futura."""
    hs = [dict(x, iso=fecha_iso(x.get("fecha"))) for x in (l.get("hitos") or [])]
    hechos = sorted([x for x in hs if x.get("estado") == "done" and x["iso"]], key=lambda x: x["iso"])
    prox = sorted([x for x in hs if x.get("estado") != "done" and x["iso"] and x["iso"] >= hoy.isoformat()], key=lambda x: x["iso"])
    ult = f"{hechos[-1]['iso']} · {hechos[-1]['hito']}" if hechos else "sin dato"
    nxt = f"{prox[0]['iso']} · {prox[0]['hito']}" if prox else "sin próximo paso registrado"
    return ult, nxt, bool(prox)


def n_etapa(D, label):
    if not D.pipeline:
        return "sin dato"
    return len([l for l in D.pipeline if l.get("etapa") == label])


def banderas_pipeline(D, hoy):
    """Listas de IDs que necesitan atención (solo leads con estado «abierto»)."""
    ab = [l for l in D.pipeline if l.get("estado") == "abierto"]
    return {
        "abiertos": ab,
        "calif_sin_prox": [l["id"] for l in ab if l.get("calificado") is True and not ultimo_y_proximo(l, hoy)[2]],
        "sin_resp": [l["id"] for l in ab if not (l.get("closer") or l.get("setter"))],
        "r1_vencida": [l["id"] for l in ab if l.get("fecha_j1") and l["fecha_j1"] < hoy.isoformat() and l.get("asistio_j1") is None],
        "sin_prox": [l["id"] for l in ab if not ultimo_y_proximo(l, hoy)[2]],
        "ganados": [l["id"] for l in D.pipeline if l.get("estado") == "ganado"],
        "con_monto": [l["id"] for l in D.pipeline if l.get("monto_cierre_usd")],
    }


def bloque_pipeline(D, hoy):
    L = ["", "## 6. Pipeline comercial", ""]
    if not D.pipeline:
        return L + ["sin dato (no se pudo leer el CRM)."]
    fl = banderas_pipeline(D, hoy)
    L.append(f"Leads en las bandas activo y nutrición del CRM: {len(D.pipeline)} (estado «abierto»: {len(fl['abiertos'])}). Solo IDs: sin nombres ni datos de contacto. "
             "Valor potencial, oferta presentada y venta aceptada son columnas distintas; MaKo solo registra el monto de cierre cuando hay venta.")
    L.append("")
    filas, sin_resp, calif_sin_prox, sin_det = [], [], [], 0
    for l in sorted(D.pipeline, key=lambda x: (x["banda"], str(x["etapa"]), x["id"])):
        if "hitos" not in l and "calificado" not in l:
            sin_det += 1
        ult, prox, hay = ultimo_y_proximo(l, hoy)
        resp = " / ".join(dict.fromkeys(x for x in (l.get("closer"), l.get("setter")) if x)) or "SIN RESPONSABLE"
        calif = {True: "calificado", False: "no calificado", None: "pendiente"}.get(l.get("calificado"), "pendiente")
        if resp == "SIN RESPONSABLE":
            sin_resp.append(l["id"])
        if l.get("calificado") is True and not hay:
            calif_sin_prox.append(l["id"])
        filas.append([l["id"], resp, f"{l['etapa']} [{l.get('etapa_key')}]", l.get("estado") or "sin dato", calif, "sin dato", "sin dato",
                      fnum(n(l.get("monto_cierre_usd")), "usd") if l.get("monto_cierre_usd") is not None else "sin monto cargado",
                      l.get("motivo_perdida") or "sin dato", ult, prox, l.get("fecha_j1") or "sin dato", l.get("origen") or "sin dato"])
    L += tabla_md(["ID", "Responsable", "Etapa", "Estado CRM", "Calificación", "Oferta presentada", "Valor potencial", "Venta aceptada (USD)", "Objeción / motivo",
                   "Última actividad registrada", "Próximo paso", "Fecha R1", "Origen"], filas)
    L += ["", f"- Leads con estado interno **«ganado»**: {len(fl['ganados'])} {fl['ganados'][:25]}; con monto de cierre cargado: {len(fl['con_monto'])}. "
          "En este CRM la clave interna `ganado` se muestra como etapa «Calificado»: MaKo cuenta como «cierre» lo que pasa a esa etapa. "
          f"Leads hoy en la etapa «Cerrados» (clave `st1`): {n_etapa(D, 'Cerrados')}. Qué significa cada una para el negocio **no está confirmado** (pregunta abierta para JuanFran/Joan).",
          f"- Abiertas **sin próximo paso registrado**: {len(fl['sin_prox'])} {fl['sin_prox'][:25]} (MaKo no tiene campo de «próximo paso»: solo hay hitos con fecha, así que este número es estructural; de ellas calificadas: {len(fl['calif_sin_prox'])} {fl['calif_sin_prox'][:25]})",
          f"- Abiertas **sin responsable** (ni closer ni setter): {len(fl['sin_resp'])} {fl['sin_resp'][:25]}",
          f"- Abiertas con **fecha de R1 pasada y asistencia sin marcar**: {len(fl['r1_vencida'])} {fl['r1_vencida'][:25]}"]
    tv = D.est_json("tareas_vencidas")
    if tv is not None:
        listas = [v_ for v_ in (tv.values() if isinstance(tv, dict) else []) if isinstance(v_, list)]
        L.append(f"- Tareas vencidas del Plan (no son seguimientos de leads): {fnum(float(len(listas[0]))) if listas else 'sin dato'}")
    L.append("- Objeción, oferta presentada, valor potencial y próximo paso estructurado **no existen como campos** en MaKo: pedirlos a los closers (Joan) o registrarlos como tareas.")
    for nota in D.notas:
        L.append(f"- Nota: {nota}")
    return L


# ----------------------------------------------------------------------------- bloque 7: economía
def bloque_economia(D, MET):
    L = ["", "## 7. Economía del negocio", ""]
    L.append("**Lo que sigue es lo registrado en MaKo, no las ventas reales.** Si MaKo muestra 0 cierres, significa «0 registrados»: "
             "las ventas que se cierran fuera del CRM, o que están en una etapa que MaKo no cuenta como cierre, no aparecen. "
             f"Hoy hay {n_etapa(D, 'Cerrados')} leads en la etapa «Cerrados» y {n_etapa(D, 'Calificado')} en «Calificado» (la que MaKo cuenta como cierre), "
             "sin monto cargado en ninguno. Egresos, margen y beneficio neto: **pendientes de Eva**.")
    L.append("")
    ws = [w for w in VENTANAS_TABLERO if w in D.vent]
    cab = ["Concepto (USD)"] + [ETIQ[w] for w in ws]
    ing = lambda k: (lambda w: n((D.op_json(w, "ingresos") or {}).get(k)))
    rev = lambda c: (lambda w: D.tot(w, "revenue_total", c))
    filas = [["Ventas contratadas registradas (sold)"] + [fnum(ing("sold_usd")(w), "usd") for w in ws],
             ["Cobrado en la ventana (cash, incluye cuotas de clientes anteriores)"] + [fnum(ing("cash_cobrado_usd")(w), "usd") for w in ws],
             ["Pendiente con vencimiento desde el inicio de la ventana (outstanding)"] + [fnum(ing("outstanding_usd")(w), "usd") for w in ws],
             ["Clientes con primer pago en la ventana"] + [fnum(ing("clientes_con_primer_pago_en_ventana")(w)) for w in ws],
             ["Cuotas cobradas (cantidad)"] + [fnum(rev("cuotas_cobradas")(w)) for w in ws],
             ["Cuotas pendientes (cantidad)"] + [fnum(rev("cuotas_pendientes")(w)) for w in ws]]
    L += tabla_md(cab, filas)
    L += ["", "### Cobros por estado (base: vencimiento) — 28 días", ""]
    L += tabla_md(["Estado", "Monto", "Cobrado", "Pendiente", "Pagos", "Clientes"],
                  [[f["k"], fnum(n(f["v"].get("monto")), "usd"), fnum(n(f["v"].get("cobrado")), "usd"), fnum(n(f["v"].get("pendiente")), "usd"),
                    fnum(n(f["v"].get("pagos"))), fnum(n(f["v"].get("clientes")))] for f in D.filas("ult28", "pagos_estado")])
    L += ["", "### Cuentas por cobrar", ""]
    t = D.est_t("cobranza_cliente")
    filas = []
    for f in (t["filas"] if t else []):
        v_ = f["v"]
        if (n(v_.get("pendiente")) or 0) > 0:
            filas.append([f["k"], "ver cobros", fnum(n(v_.get("pendiente")), "usd"), fnum(n(v_.get("proxima_monto")), "usd"), fnum(n(v_.get("dias"))), "vencido" if (n(v_.get("dias")) or 0) < 0 else "por vencer"])
    L += tabla_md(["Cliente", "Concepto", "Pendiente USD", "Próxima cuota USD", "Días al vencimiento", "Estado"], filas) if filas else ["Sin cuentas por cobrar registradas."]
    cu = D.est_t("cobranza_urgencia")
    if cu:
        L += ["", "Por urgencia: " + "; ".join(f"{f['k']}: USD {fnum(n(f['v'].get('pendiente')),'usd')} ({fnum(n(f['v'].get('clientes')))} clientes)" for f in cu["filas"])]
    mrr = D.est_t("suscripciones")
    mj = D.est_json("mrr")
    L += ["", f"**Recurrencia (MRR):** {fnum(n((mrr or {}).get('tot', {}).get('mrr')), 'usd')} USD con {fnum(n((mrr or {}).get('tot', {}).get('activas')))} suscripciones activas registradas en MaKo. "
          "Una instalación pagada por adelantado de varios meses no cuenta como MRR."]
    L += ["", "**Sin dato (pedir a Eva):** gastos totales, comisiones, equipo, software, edición, procesamiento de pagos, devoluciones, margen de contribución, "
          "beneficio neto, CAC completo, tipo de cambio ARS/USD, movimientos entre socios, renovaciones, mantenimiento y upsells.",
          "**Sin dato (sin fuente):** costos directos de entrega, tiempo de recuperación del CAC."]
    return L


# ----------------------------------------------------------------------------- bloque 8: entrega y retención
def bloque_clientes(D):
    L = ["", "## 8. Entrega y retención (clientes de la agencia — separado de las ventas de Código Inmobiliario)", ""]
    L.append("Fuente: conjuntos «Clients» de MaKo (cartera, entrega, cartera de la agencia). Los nombres salen anonimizados. "
             "La inversión de cada cliente puede estar en monedas distintas y no se suma. **No está confirmado que esta cartera sea solo de Código Inmobiliario** "
             "(la cuenta publicitaria también tiene campañas de P2P): validar con Joan.")
    L.append("")
    def tab(spec, cab, cols, titulo):
        t = D.est_t(spec)
        out = [f"### {titulo}", ""]
        if not t:
            return out + ["sin dato", ""]
        filas = [[recortar(f["k"], 36)] + [fnum(n(f["v"].get(c)), "usd" if c in ("deuda_vencida_usd", "costo_consulta", "inversion") else "n") for c in cols]
                 for f in t["filas"] if not (spec == "agencia_cliente" and not n(f["v"].get("clientes")))]
        filas.append(["**Total**"] + [fnum(n(t["tot"].get(c))) for c in cols])
        return out + tabla_md(cab, filas) + [""]
    L += tab("cartera_estado", ["Estado", "Clientes", "Con atención", "Cuotas vencidas", "Deuda vencida USD", "Sesiones"],
             ["clientes", "atencion", "cuotas_vencidas", "deuda_vencida_usd", "sesiones"], "Cartera por estado (activos, pausados, graduados, bajas)")
    L += tab("entrega_etapa", ["Etapa de entrega", "Clientes"], ["clientes"], "Entrega: clientes por etapa (onboarding/arranque/operaciones)")
    L += tab("agencia_cliente", ["Cliente", "Clientes", "Inversión (moneda original)", "Consultas", "Costo por consulta", "Calificados", "Contactos humanos"],
             ["clientes", "inversion", "consultas", "costo_consulta", "calificados", "contactos_humanos"], "Resultados por cliente (consultas y calificados)")
    L += tab("cartera_contacto", ["Último contacto", "Clientes", "Con atención"], ["clientes", "atencion"], "Antigüedad desde el último contacto con el cliente")
    L += tab("cartera_senal", ["Señal", "Clientes", "Con atención", "Sesiones"], ["clientes", "atencion", "sesiones"], "Señal de salud de la cartera")
    L += ["No disponible en MaKo: campañas activas/pausadas por cliente, tiempo desde pago hasta activación, costo por lead calificado normalizado a una sola moneda, "
          "leads contactados vs. pendientes (solo «contactos humanos»), tasaciones, captaciones y ventas del cliente, próximos vencimientos y renovaciones/cancelaciones "
          "(solo el estado «Baja»/«Pausado»). Se pide al responsable de entrega.", ""]
    return L


# ----------------------------------------------------------------------------- bloque 9: alertas y diagnóstico
def bloque_alertas(D, MET, hoy, correcciones):
    L = ["", "## 9. Alertas y diagnóstico numérico", "",
         "Observaciones sobre números, con su volumen. No se declaran causas ni cuellos de botella: eso requiere más evidencia."]
    # 1. cinco cambios
    cand = []
    # No se rankean: cohortes por alta que aún no maduraron, stocks y datos de otra unidad de negocio
    EXCL = {"gasto_p2p", "gasto_cuenta", "asist_alta", "calif_alta", "cierres_alta", "conv_asist", "conv_calif", "conv_agenda", "pendiente"}
    for m_ in METRICAS:
        if m_["clave"] in EXCL:
            continue
        fam = "vsl" if m_["clave"].startswith(("vsl", "ret_", "play", "tasa_final")) else m_["clave"]
        for w, p in (("ult7", "ult7_previos"), ("ult28", "ult28_previos")):
            a, num_a, den_a = MET[m_["clave"]][w]
            b, num_b, den_b = MET[m_["clave"]][p]
            if a is None or b is None or b == 0:
                continue
            if den_a is not None or den_b is not None:           # ratio: exige base en el denominador
                if (den_a or 0) < 5 or (den_b or 0) < 5:
                    continue
                base = min(den_a, den_b)
            elif m_["fmt"] == "usd":
                if abs(b) < 30:
                    continue
                base = max(abs(a), abs(b))
            elif abs(b) < 3:
                continue
            else:
                base = max(abs(a), abs(b))
            ch = (a - b) / abs(b) * 100
            if abs(ch) >= 20:
                cand.append((abs(ch) * math.log10(1 + base), m_, w, a, b, ch, fam))
    cand.sort(key=lambda x: -x[0])
    vistos, filas = set(), []
    for _, m_, w, a, b, ch, fam in cand:
        if fam in vistos:
            continue
        vistos.add(fam)
        filas.append([m_["etiqueta"], ETIQ[w], fnum(a, m_["fmt"]), fnum(b, m_["fmt"]), f"{ch:+.1f}%"])
        if len(filas) == 5:
            break
    L += ["", "### Los cinco cambios más relevantes (cambio ≥ 20%; conteos con base ≥ 3, montos ≥ USD 30, ratios con denominador ≥ 5; ordenados por tamaño del cambio ponderado por volumen; las cohortes por alta que aún no maduraron no se rankean; una sola métrica por familia)", ""]
    L += tabla_md(["Métrica", "Ventana", "Actual", "Previo", "Cambio"], filas) if filas else ["Ningún cambio supera el umbral con base suficiente."]
    # 2. pérdida de volumen
    L += ["", "### Etapas con mayor pérdida de volumen (28 días, por alta; cohortes recientes inmaduras)", ""]
    etapas = [("Leads → agenda", "leads", "agendas"), ("Agenda → asistieron", "agendas", "asistencias"),
              ("Asistieron → calificados", "asistencias", "calificados"), ("Calificados → cierres", "calificados", "cierres")]
    pasos = []
    for nom, a, b in etapas:
        na, nb = D.tot("ult28", "crm_total", a), D.tot("ult28", "crm_total", b)
        if na is not None and nb is not None:
            pasos.append((na - nb, nom, na, nb))
    pasos.sort(key=lambda x: -x[0])
    L += tabla_md(["Paso", "Entran", "Pasan", "Pérdida", "% perdido"], [[nom, fnum(na), fnum(nb), fnum(p), fnum(div(p, na, 100), "pct") if na >= 3 else "base<3"] for p, nom, na, nb in pasos])
    pr, rr, ns, sm = (rep(D, "ult28", "t", k) for k in ("j1_programadas", "j1_realizadas", "j1_noshow", "j1_sin_marcar"))
    L += ["", f"Por fecha de reunión (28 días): {fnum(pr)} programadas → {fnum(rr)} realizadas, {fnum(ns)} no-show, {fnum(sm)} sin marcar "
          f"(cobertura de marcado {fnum(div(suma([rr, ns]), pr, 100), 'pct')}). La pérdida real entre «sin marcar» y asistencia no se puede saber."]
    # 3. anuncios
    L += ["", "### Anuncios con mayor cambio (7 días vs 7 previos; gasto ≥ USD 30 en ambos períodos)", ""]
    a1 = {a["id"]: a for a in anuncios_unidos(D, "ult7") if not es_p2p(a["campana"] or "")}
    a0 = {a["id"]: a for a in anuncios_unidos(D, "ult7_previos") if not es_p2p(a["campana"] or "")}
    filas = []
    for i, x in a1.items():
        y = a0.get(i)
        if not y or (x["gasto"] or 0) < 30 or (y["gasto"] or 0) < 30:
            continue
        c1, c0 = div(x["gasto"], x["agenda_meta"]), div(y["gasto"], y["agenda_meta"])
        filas.append((x["gasto"], [recortar(x["anuncio"], 34), f"{fnum(x['gasto'],'usd')} / {fnum(x['agenda_meta'])}", f"{fnum(y['gasto'],'usd')} / {fnum(y['agenda_meta'])}",
                                   fnum(c1, "usd") if c1 is not None else "sin AGENDA", fnum(c0, "usd") if c0 is not None else "sin AGENDA",
                                   delta(c1, c0, "usd")[1] if c1 is not None and c0 is not None else "no comparable"]))
    filas.sort(key=lambda x: -x[0])
    L += tabla_md(["Anuncio", "7d: gasto / AGENDA Meta", "7 prev: gasto / AGENDA Meta", "USD/AGENDA 7d", "USD/AGENDA 7 prev", "Cambio"], [f for _, f in filas[:10]]) if filas else \
        ["Ningún anuncio con gasto ≥ USD 30 en ambos períodos: volumen insuficiente para comparar."]
    # 4. oportunidades
    L += ["", "### Oportunidades que necesitan atención", ""]
    fl = banderas_pipeline(D, hoy)
    L += [f"- Leads con estado interno «ganado» (etapa «Calificado») sin monto de cierre cargado: {len([i for i in fl['ganados'] if i not in fl['con_monto']])} {fl['ganados'][:20]}; leads en etapa «Cerrados»: {n_etapa(D, 'Cerrados')}",
          f"- Abiertas sin próximo paso registrado: {len(fl['sin_prox'])} {fl['sin_prox'][:20]}",
          f"- Abiertas sin responsable: {len(fl['sin_resp'])} {fl['sin_resp'][:20]}",
          f"- R1 con fecha pasada y asistencia sin marcar (leads abiertos): {len(fl['r1_vencida'])} {fl['r1_vencida'][:20]}",
          f"- R1 sin asistencia marcada en 28 días (todas las reuniones): {fnum(sm)}"]
    # 5. faltantes
    L += ["", "### Datos faltantes que impiden decidir", "",
          "- Egresos, margen y beneficio neto → **Eva**.",
          "- Ventas reales fuera del CRM, renovaciones, mantenimiento, upsells → **Eva / JuanFran**.",
          "- Outbound, referidos, orgánico y WhatsApp → **Joan**.",
          "- Ofertas presentadas, aceptaciones, objeciones y próximo paso estructurado → **closers**.",
          "- Cancelaciones y reprogramaciones, Booking UID de Cal.com → **MaKo / Joan**.",
          "- Nombres reales de closers (la API los anonimiza) → **MaKo**."]
    # 6. inconsistencias
    L += ["", "### Inconsistencias respecto del reporte anterior", ""]
    if correcciones is None:
        L.append("No se cargó el reporte anterior (`--previo`): no se pueden detectar correcciones hoy.")
    elif correcciones["estado"] != "ok":
        L.append(f"**No comparable**: {correcciones['msg']}. No se afirma que no haya correcciones.")
    elif not correcciones["dif"]:
        L.append(f"Sin diferencias: se compararon {correcciones['comparadas']} métricas del día {correcciones['dif'] and '' or ''}anterior contra lo que MaKo devuelve hoy para ese mismo día.")
    else:
        L += [f"Se compararon {correcciones['comparadas']} métricas; {len(correcciones['dif'])} cambiaron respecto de lo que decía el reporte anterior (no se pisó el histórico):", ""]
        L += tabla_md(["Métrica", "Decía el reporte anterior", "Ahora", "Día"], correcciones["dif"][:40])
    al = D.validacion["alertas"] if hasattr(D, "validacion") else []
    if al:
        L += ["", "Diferencias internas de hoy (bloque 1): " + "; ".join(al[:6])]
    return L


# ----------------------------------------------------------------------------- bloque G
GAPS = [
    ("Egresos, margen de contribución, beneficio neto, CAC completo, tipo de cambio, movimientos entre socios", "MaKo solo conoce el gasto de Meta", "Eva"),
    ("Ventas reales no registradas en el CRM; renovaciones, mantenimiento y upsells", "MaKo muestra lo que se carga en el CRM", "Eva / JuanFran"),
    ("Outbound, referidos y orgánico (contactos, respuestas, agendas, cierres, costos)", "No existe en MaKo; WhatsApp no se consulta", "Joan"),
    ("Orgánico de Instagram", "`ver_rendimiento_redes` consulta Instagram en vivo (costo externo) y no está habilitado", "JuanFran decide"),
    ("Booking UID de Cal.com y vínculo anuncio → reserva", "El CRM guarda origen «Cal.com» pero no el UID; sin vínculo las agendas de Meta no se concilian", "Joan / MaKo"),
    ("Cancelaciones y reprogramaciones", "MaKo pisa la fecha de reunión al reagendar", "MaKo"),
    ("Ofertas, aceptaciones, objeciones, próximo paso estructurado, valor potencial", "No son campos del CRM", "Closers / Joan"),
    ("Sesiones, duración de VSL, tiempo promedio de reproducción, formularios iniciados, visitas por dispositivo", "No se exponen en la API", "MaKo"),
    ("Alcance único y frecuencia por campaña", "MaKo no guarda alcance único; por anuncio se estima con impresiones ÷ frecuencia", "MaKo"),
    ("Nombres reales de vendedores y clientes", "La API los anonimiza", "MaKo"),
    ("Entrega: pago→activación, campañas activas por cliente, tasaciones, captaciones, ventas del cliente", "No están en la cartera de MaKo", "Responsable de entrega"),
    ("Separación P2P / Código Inmobiliario en landing, VSL y cartera de clientes", "Solo las campañas de Meta se separan por nombre", "Joan"),
]


def bloque_faltantes(D):
    L = ["", "## G. Datos faltantes y estado de las fuentes", ""]
    L += tabla_md(["Dato", "Motivo", "Quién lo puede aportar"], [list(g) for g in GAPS])
    todas, mal = estado_fuentes(D)
    L += ["", f"Consultas realizadas: {len(todas)}; con error: {len(mal)}."]
    if mal:
        L += tabla_md(["Ventana", "Consulta", "Error"], [[w, k, (r or {}).get("error")] for w, k, r in mal[:30]])
    fechas = sorted({r.get("fecha_respuesta") for _, _, r in todas if isinstance(r, dict) and r.get("fecha_respuesta")})
    if fechas:
        L += ["", f"Respuestas de MaKo fechadas entre {fechas[0]} y {fechas[-1]}."]
    dh = sorted({r.get("datos_hasta") for _, _, r in todas if isinstance(r, dict) and r.get("datos_hasta")})
    if dh:
        L += [f"Datos disponibles hasta: {dh[-1]} (Meta llega con un día de atraso)."]
    return L


# ----------------------------------------------------------------------------- CSV y correcciones
def filas_csv(D, MET):
    rows = []
    for w, (d, h) in D.vent.items():
        rows.append([w, "ventana", "fechas", "periodo", "desde", str(d), "", ""])
        rows.append([w, "ventana", "fechas", "periodo", "hasta", str(h), "", ""])
    for m_ in METRICAS:
        for w, (val, num, den) in MET[m_["clave"]].items():
            rows.append([w, "metrica", m_["bloque"], m_["clave"], "valor", "" if val is None else val, "" if num is None else num, "" if den is None else den])
    for w, ops in D.w.items():
        for sid, t in ops.items():
            if isinstance(t, dict) and t.get("ok") and "cols" in t:
                for c, vv in t["tot"].items():
                    rows.append([w, sid, "total", "(total)", c, "" if vv is None else vv, "", ""])
                for f in t["filas"]:
                    for c, vv in f["v"].items():
                        rows.append([w, sid, "fila", f["k"], c, "" if vv is None else vv, "", ""])
    for sid, t in D.estado.items():
        if isinstance(t, dict) and t.get("ok") and "cols" in t:
            for f in t["filas"]:
                for c, vv in f["v"].items():
                    rows.append(["estado", sid, "fila", f["k"], c, "" if vv is None else vv, "", ""])
    for l in D.pipeline:
        rows.append(["estado", "pipeline", "lead", l["id"], "etapa", l.get("etapa"), "", ""])
    return rows


def correcciones_vs_previo(ruta_previo, rows_hoy):
    """Compara el «ayer» del reporte anterior con el «ayer_previo» de hoy (mismo día, vuelto a pedir).
    -> None (sin archivo) o {"estado": "ok"|"no_comparable", "msg", "dif": [...], "comparadas": n}"""
    if not ruta_previo:
        return None
    if not Path(ruta_previo).exists():
        return {"estado": "no_comparable", "msg": f"no existe el archivo anterior ({Path(ruta_previo).name})", "dif": [], "comparadas": 0}
    previo, hasta_previo = {}, None
    with open(ruta_previo, newline="", encoding="utf-8") as f:
        for r in csv.reader(f):
            if len(r) < 6 or r[0] != "ayer":
                continue
            if r[1] == "metrica":
                previo[(r[2], r[3])] = r[5]
            elif r[1] == "ventana" and r[4] == "hasta":
                hasta_previo = r[5]
    hasta_hoy = next((r[5] for r in rows_hoy if r[0] == "ayer_previo" and r[1] == "ventana" and r[4] == "hasta"), None)
    if hasta_previo is None:
        return {"estado": "no_comparable", "msg": "el archivo anterior no trae las fechas de sus ventanas (formato viejo)", "dif": [], "comparadas": 0}
    if hasta_previo != hasta_hoy:
        return {"estado": "no_comparable", "msg": f"el archivo anterior cierra el {hasta_previo} y hoy se compara el {hasta_hoy}: no es el reporte de ayer", "dif": [], "comparadas": 0}
    out, comp = [], 0
    for r in rows_hoy:
        if r[0] == "ayer_previo" and r[1] == "metrica":
            antes = previo.get((r[2], r[3]))
            if antes is None:
                continue
            try:
                a, b = float(antes) if antes != "" else None, float(r[5]) if r[5] != "" else None
            except ValueError:
                continue
            comp += 1
            if a != b and not (a is not None and b is not None and abs(a - b) < 0.005):
                out.append([r[3], "sin dato" if a is None else f"{a:g}", "sin dato" if b is None else f"{b:g}", hasta_hoy])
    if comp == 0:
        return {"estado": "no_comparable", "msg": "ninguna métrica coincide entre ambos archivos", "dif": [], "comparadas": 0}
    return {"estado": "ok", "msg": "", "dif": out, "comparadas": comp}


# ----------------------------------------------------------------------------- principal
VERSION = "2.0"


def construir(D, MET, hoy, ahora, correcciones):
    L = bloque_cabecera(D, hoy, ahora, VERSION)
    L += bloque_resumen(D, MET)
    L += bloque_validacion(D, MET, hoy)
    L += bloque_tablero(D, MET)
    L += bloque_publicidad(D, MET)
    L += bloque_landing(D, MET)
    L += bloque_funnel(D, MET)
    L += bloque_pipeline(D, hoy)
    L += bloque_economia(D, MET)
    L += bloque_clientes(D)
    L += bloque_alertas(D, MET, hoy, correcciones)
    L += bloque_faltantes(D)
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fecha", help="YYYY-MM-DD: usar como «hoy» (zona Argentina)")
    ap.add_argument("--previo", help="CSV (datos-AAAA-MM-DD.csv) del reporte anterior, para detectar correcciones")
    ap.add_argument("--solo-plan", action="store_true")
    a = ap.parse_args()
    ahora = datetime.now(TZ)
    hoy = date.fromisoformat(a.fecha) if a.fecha else ahora.date()
    vent = ventanas(hoy)
    D = Datos(vent)
    n_det = sum(1 for w in vent for k, s in SPECS.items() if not (w == "ayer_previo" and s["nivel"] != "kpi" and k != "meta_campana"))
    n_ops = sum(len(CON_RANGO) if w != "ayer_previo" else 1 for w in vent)
    total = n_det + n_ops + len(ESTADO) + len(ESTADO_DASH) + 2 + 2 * MAX_LEADS_DETALLE
    if a.solo_plan:
        for k, (d, h) in vent.items():
            print(f"{k:28s} {d} -> {h}")
        print(f"\nLlamadas aproximadas: {total} (~{total * MIN_INTERVALO / 60:.1f} min)")
        return 0
    out = AQUI / "salidas" / hoy.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    cli = Cliente()
    try:
        extraer(cli, D, hoy)
    except Acceso401 as e:
        print(f"401: {e}", file=sys.stderr)
        return 2
    MET = calcular_metricas(D)
    rows = filas_csv(D, MET)
    corr = correcciones_vs_previo(a.previo, rows) if a.previo else None
    md = construir(D, MET, hoy, ahora, corr)
    (out / "reporte.md").write_text(md, encoding="utf-8")
    with open(out / "datos.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["ventana", "fuente", "tipo", "clave", "metrica", "valor", "numerador", "denominador"])
        wr.writerows(rows)
    with open(out / "kpi.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["ventana", "fuente", "tipo", "clave", "metrica", "valor", "numerador", "denominador"])
        wr.writerows(r for r in rows if r[1] in ("metrica", "ventana"))
    raw = {"extraido": ahora.isoformat(), "version": VERSION, "ventanas": {k: [str(x) for x in v_] for k, v_ in vent.items()},
           "tablas": {w: {k: r for k, r in ops.items() if isinstance(r, dict) and "cols" in r} for w, ops in D.w.items()},
           "estado": {k: r for k, r in D.estado.items() if isinstance(r, dict) and "cols" in r}, "pipeline": D.pipeline,
           "llamadas": cli.llamadas}
    (out / "raw.json").write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Listo ({cli.llamadas} llamadas): {out}/reporte.md y datos.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
