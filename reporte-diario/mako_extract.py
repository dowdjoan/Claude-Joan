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
from collections import Counter
import csv
import math
import json
import os
import pickle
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

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I no agrega la carpeta del script
import mako_v4 as V4  # noqa: E402
import mako_ingesta as ING  # noqa: E402
import mako_resumen as RES  # noqa: E402
import mako_norm as NORM  # noqa: E402
import mako_pendientes as PEND  # noqa: E402
import mako_consistencia as CONS  # noqa: E402
import mako_entrega as ENT  # noqa: E402
import mako_validacion as VAL  # noqa: E402
import mako_historia as HIST  # noqa: E402
import mako_control as CTRL  # noqa: E402

BASE = "https://hola-mako.com"
API_VERSION = "2026-10-08"
USER_AGENT = "codigo-inmobiliario-reporte-diario/4.0"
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
    "llamadas":                  ("/api/v1/calendario/llamadas", {}),
    "reuniones_prox":            ("/api/v1/crm/reuniones/proximas", {}),
    # landing / VSL / trazabilidad (V4; todas GET de lectura, costo «gratis»)
    "listar_landings":           ("/api/v1/landing/landings", {}),
    "listar_videos_landing":     ("/api/v1/landing/videos", {}),
    "cambios_landing":           ("/api/v1/landing/landings/cambios", {}),
    "comportamiento_landing":    ("/api/v1/landing/landings/comportamiento", {}),
    "retencion_landing":         ("/api/v1/landing/landings/retencion", {}),
    "serie_vsl":                 ("/api/v1/metricas/vsl/plays", {"dias": "56"}),
    "tracking_lead":             ("/api/v1/crm/leads/{id}/visitas", {}),
    # a2: lecturas gratuitas de documentación técnica (ninguna dispara eventos ni modifica nada)
    "novedades_pixel":           ("/api/v1/landing/pixel/novedades", {}),
    "publicaciones_meta_mako":   ("/api/v1/ads/publicaciones", {}),
    "eventos_agenda":            ("/api/v1/crm/eventos-agenda", {}),
    "cobertura_guiones":         ("/api/v1/ads/estadisticas/cobertura-guiones", {}),
}
CON_RANGO = ["metricas_negocio", "resumen_marketing", "ingresos", "agendas_meta_crm", "embudo_maduro",
             "rendimiento_anuncios"]
ESTADO = ["mrr", "ciclo_venta", "cobros_pendientes", "estado_leads", "etapas_funnel", "primer_contacto",
          "tareas_vencidas", "integraciones", "estado_pixel", "incidentes_meta", "objetivos", "capacidad"]

# ----------------------------------------------------------------------------- consultas del Dashboard
# nivel «kpi»: totales (se piden también para ayer_previo, que sirve para detectar correcciones).
# nivel «det»: desgloses (solo ventanas del tablero).
def S(c, m, dim=None, nivel="det", fecha=None, lim=None, desde_fijo=None, des=None):
    return dict(c=c, m=m, dim=dim, nivel=nivel, fecha=fecha, lim=lim, desde_fijo=desde_fijo, des=des)

META6 = "gasto,impresiones,clics,leads,agendas,vistas_landing"
CRM7 = "leads,agendas,asistencias,calificados,cierres,vendido,cobrado"
SPECS = {
    # --- publicidad
    "meta_total":     S("meta", META6, nivel="kpi"),
    "meta_campana":   S("meta", META6 + ",anuncios", "campana", lim=LIMITE_DASH),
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
    "meta_dia":       S("meta", "gasto,impresiones,clics,vistas_landing,agendas", "dia", nivel="solo28", lim=LIMITE_DASH),
    "meta_dia_camp":  S("meta", "gasto", "dia", nivel="solo28", lim=LIMITE_DASH, des="campana"),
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
VENTANAS_TABLERO = ["ayer", "ult7", "ult7_previos", "ult28", "ult28_previos", "mes_actual", "mes_anterior_mismo_periodo",
                    "mes_anterior_completo", "ult90"]
ETIQ = {"ayer": "Ayer", "ult7": "7 días", "ult7_previos": "7 previos", "ult28": "28 días", "ult28_previos": "28 previos",
        "mes_actual": "Mes actual", "mes_anterior_mismo_periodo": "Mes ant. (mismo período)",
        "mes_anterior_completo": "Mes anterior completo", "ult90": "90 días"}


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
    v["mes_anterior_completo"] = (pm_ant, fin_ant)
    v["ult90"] = (ayer - timedelta(days=89), ayer)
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
        self.memo = {}      # fichas e hitos ya leídos en esta corrida (GET idempotentes)
        self.registro = []  # una línea por consulta: qué se pidió y qué volvió (manifest / cobertura)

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
        memo_k = (clave, tuple(sorted((ruta_vars or {}).items()))) if clave in ("ficha_lead", "hitos_lead") else None
        if memo_k and memo_k in self.memo:
            return self.memo[memo_k]
        r = self._parse(*self._get(ruta, {**fijos, **(extra or {})}))
        r["op"] = clave
        self.registro.append({"tipo": "op", "op": clave, "status": r.get("status"), "ok": r["ok"]})
        if memo_k and r["ok"]:
            self.memo[memo_k] = r
        return r

    def dash(self, spec, desde, hasta, etq=None):
        if spec["c"] in ("whatsapp", "conversaciones"):
            raise PermissionError("WhatsApp no se consulta")
        p = {"conjunto": spec["c"], "metricas": spec["m"], "desde": desde, "hasta": hasta, "formato": "json"}
        for k_spec, k_api in (("dim", "dimension"), ("des", "desglose"), ("fecha", "fecha"), ("lim", "limite")):
            if spec.get(k_spec):
                p[k_api] = spec[k_spec]
        if spec.get("filtros"):
            p["filtros"] = json.dumps(spec["filtros"], ensure_ascii=False)
        r = self._parse(*self._get(DASH, p))
        t = normalizar_tabla(r)
        self.registro.append({"tipo": "dash", "etq": etq or f"{spec['c']}|{spec.get('dim')}", "desde": desde, "hasta": hasta,
                              "filtrada": bool(spec.get("filtros")), "status": r.get("status"), "ok": t["ok"],
                              "filas": len(t.get("filas", [])) if t["ok"] else None, "fuera": t.get("fuera") if t["ok"] else None,
                              "error": None if t["ok"] else str(t.get("error"))[:160]})
        return t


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
                "cruce": res.get("cruce"),
                "filas": [{"k": f.get("etiqueta"), "c": f.get("clave"), "ref": f.get("ref"), "v": dict(zip(cols, f.get("valores", [])))}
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
        self.reuniones, self.proximas, self.prox_por_dia, self.fichas = [], [], [], {}
        self.previo, self.alertas, self.top5, self.validacion = None, [], [], {}
        self.cov = V4.Cobertura()
        self.universo, self.universo_meta = {}, {}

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


# Clasificación por ID estable de campaña (clasificacion_negocio.json). El nombre NUNCA decide:
# una campaña que no está en la configuración queda como «desconocido» y no se suma a CI.
CL = V4.Clasificador.desde_archivo()


def neg_nombre(nombre):
    return CL.por_nombre(nombre)


def es_p2p(nombre):
    return neg_nombre(nombre) == V4.P2P


def es_ci(nombre):
    return neg_nombre(nombre) == V4.CI


def neg_fila(f):
    """Negocio de una fila de Meta con ref = ID de campaña (tabla meta_campana)."""
    return CL.por_id(f.get("ref"))


# --- métricas de publicidad de Código Inmobiliario: solo campañas cuyo ID está confirmado como CI
def ci_filas(D, w):
    return [f for f in D.filas(w, "meta_campana") if neg_fila(f) == V4.CI]


def neg_gasto(D, w, neg):
    if not D.t(w, "meta_campana"):
        return None
    return suma(f["v"].get("gasto") for f in D.filas(w, "meta_campana") if neg_fila(f) == neg) or 0.0


def ci(D, w, col):
    if not D.t(w, "meta_campana"):
        return None
    return suma(f["v"].get(col) for f in ci_filas(D, w))


def p2p_gasto(D, w):
    return neg_gasto(D, w, V4.P2P)


def desc_gasto(D, w):
    return neg_gasto(D, w, V4.DESC)


def visitas_clase(D, w, clase):
    """(visitas, visitantes únicos) de las páginas del píxel de una clase: CI, gracias, prueba o desconocido.
    Los visitantes únicos de varias páginas no se pueden sumar (una persona puede estar en más de una): solo se informan si hay una sola."""
    t = D.t(w, "visitas_pagina")
    if not t or t.get("fuera"):
        return (None, None)
    filas = [f for f in t["filas"] if CL.pagina(f["k"]) == clase]
    vis = suma(f["v"].get("visitas") for f in filas) or 0
    uni = n(filas[0]["v"].get("visitantes")) if len(filas) == 1 else (0 if not filas else None)
    return (vis, uni)


def crm_ci(D, w, col):
    """Suma de una columna del CRM para leads cuya campaña (ID) está confirmada como CI. None si la tabla está truncada."""
    t = D.t(w, "crm_campana")
    if not t or t.get("fuera"):
        return None
    return suma(f["v"].get(col) for f in t["filas"] if CL.por_id(f["k"]) == V4.CI) or 0


def sum_n(*xs):
    """Suma de valores; None si falta alguno (desconocido ≠ cero)."""
    return None if any(x is None for x in xs) else sum(xs)


def crm_sin_campana(D, w, col):
    """Columna del CRM para los leads SIN campaña registrada (fila «(sin dato)» del Dashboard por campaña). None si la tabla está truncada."""
    t = D.t(w, "crm_campana")
    if not t or t.get("fuera"):
        return None
    return suma(f["v"].get(col) for f in t["filas"] if f["k"] == "(sin dato)") or 0


def vsl_ventana(D, w):
    """Reproducción voluntaria de la landing de producción (CI) en una ventana. None si no se midió.

    play_propio = personas que le dieron play ellas mismas (retención «dieron_play»); autoplay = arrancaron y no dieron play;
    visitantes = visitantes únicos de la página CI del Dashboard (denominador elegible, ya sin doble conteo: una sola consulta por ventana).

    MaKo da el conteo por video pero NO el cruce individual: una persona que vio dos videos figura en los dos. Por eso las personas únicas con play propio quedan ACOTADAS:
    máximo de un video ≤ únicas ≤ suma de los videos (y ≤ visitantes). Con un solo video con inicios, el valor es exacto; con dos o más, es una aproximación (la suma es la cota superior).
    Por versión: «expuestos» = visitantes únicos de la página durante el período en que esa versión estuvo en uso (primer a último día con plays) dentro de la ventana."""
    pv = ((getattr(D, "landing", None) or {}).get("por_ventana") or {}).get(w)
    if not pv or not pv.get("medido") or not pv.get("videos"):
        return None
    arr = suma(v_["todos"].get("arrancaron") for v_ in pv["videos"])
    pro = suma(v_["dieron_play"].get("arrancaron") for v_ in pv["videos"])
    med = suma(v_["todos"].get("medidos") for v_ in pv["videos"])
    vis = pv.get("visitantes")
    por_video = []
    for v_ in pv["videos"]:
        a_, p_ = n(v_["todos"].get("arrancaron")), n(v_["dieron_play"].get("arrancaron"))
        if not a_:
            continue
        exp = v_.get("expuestos")
        por_video.append({"video_id": v_.get("video_id"), "titulo": v_.get("titulo"), "arrancaron": a_, "play_propio": p_, "autoplay": None if p_ is None else a_ - p_,
                          "expuestos": exp, "expuestos_periodo": v_.get("expuestos_periodo"), "tasa_version": div(p_, exp, 100) if exp else None})
    pros = [x["play_propio"] for x in por_video if x["play_propio"] is not None]
    con_inicios = len(por_video)
    pro_min = max(pros) if pros else None
    pro_max = None if pro is None else (min(pro, vis) if vis is not None else pro)
    return {"visitantes": vis, "visitas": pv.get("visitas"), "arrancaron": arr, "play_propio": pro,
            "autoplay": None if arr is None or pro is None else arr - pro, "medidos": med, "videos": len(pv["videos"]),
            "videos_con_inicios": con_inicios, "exacto": con_inicios <= 1, "play_propio_min": pro_min, "play_propio_max": pro_max, "por_video": por_video}


def rechazada(D, k, w):
    return any(m == k and ww == w for m, ww, _ in (getattr(D, "rechazos", None) or []))


def ratio_txt(val, num, den, f):
    """Texto de un ratio: distingue «no calculable (denominador 0)» de «sin dato» (la fuente no lo devolvió)."""
    if val is not None:
        return fnum(val, f)
    if num is not None and den == 0:
        return "no calculable (den. 0)"
    return "sin dato"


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
    M("lan", "visitas", "Visitas a TODAS las páginas del píxel (incluye gracias, pruebas y otras)", "n", lambda D, w: v(D.tot(w, "visitas_total", "visitas"))),
    M("lan", "visitantes", "Visitantes únicos de todas las páginas (calculado sobre todo el período; no sumable)", "n",
      lambda D, w: v(D.tot(w, "visitas_total", "visitantes"))),
    M("lan", "visitas_ci", "Visitas elegibles a la landing de CI (sin gracias ni pruebas) (MaKo)", "n", lambda D, w: v(visitas_clase(D, w, V4.CI)[0])),
    M("lan", "visitantes_ci", "Visitantes únicos de la landing de CI (solo si hay una página CI)", "n", lambda D, w: v(visitas_clase(D, w, V4.CI)[1])),
    M("lan", "visitas_gracias", "Visitas a la página de gracias (no son visitantes elegibles)", "n", lambda D, w: v(visitas_clase(D, w, "gracias")[0])),
    M("lan", "visitas_prueba", "Visitas a páginas de prueba / vista previa", "n", lambda D, w: v(visitas_clase(D, w, "prueba")[0])),
    M("lan", "visitas_desc", "Visitas a páginas sin negocio asignado (desconocido)", "n", lambda D, w: v(visitas_clase(D, w, V4.DESC)[0])),
    M("lan", "vsl_repro", "Reproducciones de VSL", "n", lambda D, w: v(D.tot(w, "vsl_total", "reproducciones"))),
    M("lan", "vsl_personas", "Personas con eventos de VSL", "n", lambda D, w: v(D.tot(w, "vsl_total", "personas"))),
    M("lan", "vsl_espect", "Espectadores de VSL", "n", lambda D, w: v(D.tot(w, "vsl_total", "espectadores"))),
    M("lan", "play_propio_pct", "Play propio sobre visitantes elegibles de la landing CI — cota superior, aproximada si hay más de un video (suma de personas por video ÷ visitantes únicos de la página CI; sin autoplay)", "pct",
      lambda D, w: (lambda x: r_(x["play_propio"], x["visitantes"], 100) if x else (None, None, None))(vsl_ventana(D, w))),
    M("lan", "play_propio_min_pct", "Play propio sobre visitantes elegibles de la landing CI — cota inferior (el video con más personas ÷ visitantes únicos de la página CI)", "pct",
      lambda D, w: (lambda x: r_(x["play_propio_min"], x["visitantes"], 100) if x else (None, None, None))(vsl_ventana(D, w))),
    M("lan", "play_propio_n", "Personas que dieron play propio (landing CI, por ventana; cota superior: una persona puede contar en dos videos)", "n",
      lambda D, w: (lambda x: v(x["play_propio"]) if x else v(None))(vsl_ventana(D, w))),
    M("lan", "autoplay_personas", "Personas con autoplay sin play propio (landing CI; aproximado: suma de personas por video)", "n",
      lambda D, w: (lambda x: v(x["autoplay"]) if x else v(None))(vsl_ventana(D, w))),
    M("lan", "cobertura_medicion_vsl", "Cobertura de medición de la retención (medidos ÷ arrancaron, landing CI)", "pct",
      lambda D, w: (lambda x: r_(x["medidos"], x["arrancaron"], 100) if x else (None, None, None))(vsl_ventana(D, w))),
    M("lan", "play_rate", "[Indicador técnico secundario] Play rate global de MaKo (espectadores ÷ personas con eventos de VSL; incluye autoplay y TODAS las páginas)", "pct",
      lambda D, w: r_(D.tot(w, "vsl_total", "espectadores"), D.tot(w, "vsl_total", "personas"), 100)),
    M("lan", "clics_cta", "Clics registrados en la landing", "n", lambda D, w: v(D.tot(w, "clics_total", "clics"))),
    M("lan", "form_resp", "Formularios completados (respuestas)", "n", lambda D, w: v(D.tot(w, "formularios", "respuestas"))),
    M("lan", "ret_arrancaron", "VSL: arrancaron (retención medida)", "n", lambda D, w: v(D.tot(w, "ret_vsl_total", "arrancaron"))),
    M("lan", "ret_final", "VSL: llegaron al final", "n", lambda D, w: v(D.tot(w, "ret_vsl_total", "llegaron_final"))),
    M("lan", "tasa_final", "VSL: tasa de final (final ÷ medidos)", "pct",
      lambda D, w: r_(D.tot(w, "ret_vsl_total", "llegaron_final"), D.tot(w, "ret_vsl_total", "medidos"), 100)),
    # --- Funnel por fecha de alta del lead (cohorte)
    M("crm", "leads", "Leads nuevos (por alta)", "n", lambda D, w: v(D.tot(w, "crm_total", "leads"))),
    M("crm", "leads_atrib_ci", "Leads atribuidos a campañas CI (por ID de campaña, por alta)", "n", lambda D, w: v(crm_ci(D, w, "leads"))),
    M("crm", "agendas_atrib_ci", "Leads con agenda atribuidos a campañas CI (por alta)", "n", lambda D, w: v(crm_ci(D, w, "agendas"))),
    M("crm", "leads_sin_campana", "Leads sin campaña registrada (fila «(sin dato)» del Dashboard; no están en el denominador de los costos atribuidos)", "n",
      lambda D, w: v(crm_sin_campana(D, w, "leads"))),
    M("crm", "costo_lead_atrib_ci", "Inversión CI ÷ leads atribuidos a campañas CI (USD) — puede SOBREESTIMAR el costo real por lead: los leads sin atribución no están en el denominador (atribución registrada, no corroborada)", "usd",
      lambda D, w: r_(ci(D, w, "gasto"), crm_ci(D, w, "leads"))),
    M("crm", "costo_lead_cota_inf_ci", "Inversión CI ÷ (leads atribuidos a CI + leads sin campaña) (USD) — cota inferior teórica: supone que todo lead sin campaña vino de anuncios CI", "usd",
      lambda D, w: r_(ci(D, w, "gasto"), sum_n(crm_ci(D, w, "leads"), crm_sin_campana(D, w, "leads")))),
    M("crm", "costo_agenda_atrib_ci", "Inversión CI ÷ agendas de leads atribuidos a campañas CI (USD) — puede sobreestimar el costo real por agenda si hay agendas sin atribución (atribución registrada, no corroborada)", "usd",
      lambda D, w: r_(ci(D, w, "gasto"), crm_ci(D, w, "agendas"))),
    M("crm", "agendas_alta", "Leads con agenda (por alta)", "n", lambda D, w: v(D.tot(w, "crm_total", "agendas"))),
    M("crm", "asist_alta", "Asistieron (por alta)", "n", lambda D, w: v(D.tot(w, "crm_total", "asistencias"))),
    M("crm", "calif_alta", "Calificados (por alta)", "n", lambda D, w: v(D.tot(w, "crm_total", "calificados"))),
    M("crm", "etapa_calificado_alta", "En etapa «Calificado» (clave interna `ganado`), por alta — NO es venta cerrada", "n", lambda D, w: v(D.tot(w, "crm_total", "cierres"))),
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
    M("reu", "etapa_calificado_fecha", "En etapa «Calificado» (clave `ganado`) por fecha de cierre registrada — NO es venta cerrada", "n", lambda D, w: v(rep(D, w, "t", "ganados"))),
    M("reu", "cobertura_marcado", "Cobertura de asistencia marcada ((realizadas+no-show) ÷ programadas)", "pct",
      lambda D, w: r_(suma([rep(D, w, "t", "j1_realizadas"), rep(D, w, "t", "j1_noshow")]), rep(D, w, "t", "j1_programadas"), 100)),
    M("reu", "show_piso", "Show rate piso (realizadas ÷ programadas)", "pct",
      lambda D, w: r_(rep(D, w, "t", "j1_realizadas"), rep(D, w, "t", "j1_programadas"), 100)),
    M("reu", "show_marcadas", "Show rate sobre marcadas (realizadas ÷ (realizadas+no-show))", "pct",
      lambda D, w: r_(rep(D, w, "t", "j1_realizadas"), suma([rep(D, w, "t", "j1_realizadas"), rep(D, w, "t", "j1_noshow")]), 100)),
    # (V4) Se quitan «costo por R1 realizada» y «costo por agenda CRM» de V3: dividían la inversión de CI por reuniones de TODOS los
    # canales (Cal.com directo, landing sin anuncio, carga manual) y no son un costo atribuible a la publicidad.
    # --- Economía registrada en MaKo
    M("eco", "vendido", "Vendido registrado en MaKo (USD)", "usd", lambda D, w: v(D.tot(w, "revenue_total", "vendido"))),
    M("eco", "cobrado", "Cobrado registrado en MaKo (USD)", "usd", lambda D, w: v(D.tot(w, "revenue_total", "cobrado"))),
    M("eco", "pendiente", "Pendiente de las cuotas con vencimiento en la ventana (USD)", "usd", lambda D, w: v(D.tot(w, "revenue_total", "pendiente"))),
    M("eco", "saldo_pendiente_corte", "Saldo pendiente al corte (stock actual: es una foto de hoy, sin ventana ni variaciones históricas)", "usd",
      lambda D, w: v(n((D.est_t("cobranza_urgencia") or {}).get("tot", {}).get("pendiente")))),
    M("eco", "primeros_pagos", "Clientes con primer pago en la ventana (venta cerrada = ≥1 pago)", "n", lambda D, w: v(n((D.op_json(w, "ingresos") or {}).get("clientes_con_primer_pago_en_ventana")))),
]
ETIQ_BLOQUE = {"pub": "Publicidad (solo campañas de Código Inmobiliario)", "lan": "Landing y VSL",
               "crm": "Funnel por fecha de alta del lead", "reu": "Reuniones por fecha de reunión",
               "eco": "Economía registrada en MaKo"}


METRICAS_STOCK = {"saldo_pendiente_corte"}   # fotos del estado de hoy: una sola ventana «corte», sin previos ni variaciones


def calcular_metricas(D):
    """-> {clave: {ventana: (valor, num, den)}}; las métricas de stock tienen una sola ventana, «corte»."""
    out = {}
    for m_ in METRICAS:
        out[m_["clave"]] = {}
        if m_["clave"] in METRICAS_STOCK:
            try:
                out[m_["clave"]]["corte"] = m_["fn"](D, "ayer")
            except Exception:
                out[m_["clave"]]["corte"] = (None, None, None)
            continue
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
            if spec["nivel"] == "solo28" and w != "ult28":
                continue
            r = cli.dash(spec, ds, hs, etq=f"{sid}|{w}")
            revisar_401(r)
            D.w[w][sid] = r
        for op in (CON_RANGO if w != "ayer_previo" else ["metricas_negocio"]):
            r = cli.op(op, {"desde": ds, "hasta": hs})
            revisar_401(r)
            D.w[w][op] = r
    V4.partir_meta(cli, D, D.cov, CL, [w for w in D.vent if w != "ayer_previo"])
    V4.partir_guiones(cli, D, D.cov, CL, [w for w in D.vent if w != "ayer_previo"],
                      {k: SPECS[k] for k in ("guion_retencion", "guion_resultado")})
    ayer = (hoy - timedelta(days=1)).isoformat()
    for op in ESTADO:
        D.estado[op] = cli.op(op)
    for sid, spec in ESTADO_DASH.items():
        D.estado[sid] = cli.dash(spec, DESDE_ESTADO, ayer)
    extraer_pipeline(cli, D)
    extraer_reuniones(cli, D, hoy)
    extraer_fichas(cli, D, hoy)
    V4.universo_leads(cli, D, hoy, D.cov)
    for nombre, fn, args in (("hora Argentina de cada lead", V4.extraer_alta_art, (cli, D, hoy, D.cov)),
                             ("landing y VSL", V4.extraer_landing, (cli, D, D.cov, CL)),
                             ("trazabilidad por lead", V4.extraer_tracking, (cli, D, D.cov, CL)),
                             ("lecturas técnicas", V4.extraer_tecnico, (cli, D, D.cov, hoy)),
                             ("cobertura del calendario", V4.extraer_calendario_cmp, (cli, D, hoy))):
        try:
            fn(*args)
        except Acceso401:
            raise
        except Exception as e:  # un paso opcional que falla no tumba el reporte: queda dicho en las notas y en la cobertura
            D.notas.append(f"Paso «{nombre}» falló y se omitió: {type(e).__name__}: {str(e)[:160]}")
            D.cov.add(f"paso opcional: {nombre}", "ult90", esperado=1, recuperadas=0, errores=1, nota=f"{type(e).__name__}")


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
            fr = ficha_resumen(fl)
            fr.pop("etapa_key", None)
            l.update(fr)
            l["venta_tipo"] = fl.get("venta_tipo")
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
    N = getattr(D, "norm", None)
    reg = getattr(D, "registro", []) or []
    mal = [r for r in reg if not r.get("ok")]
    todas = reg
    L = [f"# Reporte diario — Código Inmobiliario — {hoy.isoformat()}", ""]
    L.append(f"Extracción: {ahora:%Y-%m-%d %H:%M} (hora Argentina). Versión del extractor: {version}. "
             f"Ventanas en días completos hasta {(hoy - timedelta(days=1)).isoformat()}. "
             "El último día de Meta puede no estar consolidado.")
    L.append("Convención: **sin dato** = la fuente no lo devolvió (no es cero). Un cero es un cero que MaKo informó. "
             "Los ratios se recalculan siempre desde numerador y denominador; ningún porcentaje se promedia entre días.")
    if mal:
        motivos = sorted({f"{r.get('op') or r.get('etq')}: {r.get('error') or 'HTTP ' + str(r.get('status'))}" for r in mal})
        L += ["", f"> **ACCESO INCOMPLETO A MAKO: {len(mal)} de {len(todas)} consultas fallaron** (contador único; ver «Estado de las fuentes»)."]
        L += [f"> - {m}" for m in motivos[:6]]
        if len(mal) == len(todas):
            L.append("> Ninguna fuente respondió: este reporte NO contiene números.")
    L += ["", "## Ventanas", ""]
    L += tabla_md(["Ventana", "Desde", "Hasta"], [(ETIQ[k], d, h) for k, (d, h) in D.vent.items() if k in ETIQ])
    return L


RESUMEN = ["gasto_ci", "ctr_enlace_ci", "cpc_enlace_ci", "cpm_ci", "agenda_meta_ci", "costo_agenda_meta_ci", "leads",
           "agendas_alta", "r1_prog", "r1_real", "r1_noshow", "r1_sinmarcar", "cobertura_marcado", "calif_alta",
           "visitas_ci", "visitantes_ci", "play_propio_pct", "autoplay_personas", "primeros_pagos", "vendido", "cobrado", "pendiente"]


def bloque_resumen(D, MET):
    L = ["", "## A. Resumen ejecutivo", "",
         "Inversión y ratios de publicidad: **solo campañas de Código Inmobiliario** (las de P2P de la misma cuenta se excluyen). "
         "Ventas, cobros y cierres son **lo registrado en MaKo**, no necesariamente las ventas reales del negocio.", ""]
    por_clave = {m_["clave"]: m_ for m_ in METRICAS}
    filas = []
    for k in RESUMEN:
        m_ = por_clave[k]
        g = lambda w: MET[k].get(w, (None,))[0]
        filas.append([m_["etiqueta"]] + ["**rechazada (no concilia)**" if rechazada(D, k, w) else fnum(g(w), m_["fmt"]) for w in ("ayer", "ult7", "ult28", "mes_actual")])
    L += tabla_md(["Métrica", "Ayer", "7 días", "28 días", "Mes actual"], filas)
    sp = MET.get("saldo_pendiente_corte", {}).get("corte", (None,))[0]
    L += ["", f"**Stock al corte (foto de hoy, sin ventana ni variación histórica):** saldo pendiente de cobro = "
          + ("**rechazada (no concilia)**" if rechazada(D, "saldo_pendiente_corte", "corte") else fnum(sp, "usd")) + "."]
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
            nc = propio is None and n(num) is not None and n(den) == 0
            if informado is None:
                estado = "propio (MaKo no lo informa)" if propio is not None else ("ratio no puede calcularse (den. 0)" if nc else "sin dato")
            elif propio is None:
                estado = "ratio no puede calcularse (den. 0)" if nc else "sin dato"
            else:
                estado = "OK" if abs(propio - informado) <= max(0.015, abs(informado) * 0.01) else "DIFIERE"
            if estado == "DIFIERE":
                alertas.append(f"{nom} ({w}): propio {fnum(propio, f)} vs MaKo {fnum(informado, f)}")
            filas.append([w, nom, fnum(num, "usd" if nom.startswith(("CPC", "CPM", "Costo")) else "n"),
                          fnum(den) if den is not None else "sin dato", ratio_txt(propio, num, den, f),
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
        cal_et = rep(D, w, "t", "ganados")
        cons.append(chk(f"Etapa «Calificado» {w}: MaKo cuenta {fnum(cal_et)} leads (clave interna `ganado`) · leads hoy en etapa «Cerrados»: {n_etapa(D, 'Cerrados')} (stock)",
                        "no es venta cerrada: venta cerrada = al menos un pago efectivo (definición de JuanFran, 13/12) y los cobros reales los carga Eva. No se informan cierres, close rate, CAC ni ROAS", "INFO"))
        g_anu = suma(a["gasto"] for a in anuncios_unidos(D, w) if a["neg"] == V4.CI)
        g_ci = ci(D, w, "gasto")
        if g_anu is not None and g_ci is not None:
            cons.append(chk(f"Suma de anuncios de campañas CI {w}: {fnum(g_anu,'usd')} vs inversión de campañas CI {fnum(g_ci,'usd')}",
                            "solo anuncios cuya campaña está confirmada como CI por ID; los de campañas sin clasificar quedan aparte como «desconocido» y no se asumen CI", "OK" if abs(g_anu - g_ci) < 0.5 else "REVISAR"))
        # cobertura de filas
        for spec in ("meta_campana", "meta_conjunto", "meta_anuncio", "crm_anuncio", "crm_closer"):
            t = D.t(w, spec)
            if t and t.get("fuera"):
                cons.append(chk(f"Truncamiento {w}/{spec}: {t['fuera']} filas fuera del límite de {LIMITE_DASH}", "los totales siguen siendo correctos; el detalle está incompleto", "ALERTA"))
    L += ["### Consistencia entre fuentes", ""] + tabla_md(["Verificación", "Lectura", "Estado"], cons)
    # P2P
    p = p2p_gasto(D, "ult28")
    dg = desc_gasto(D, "ult28")
    L += ["", f"**Clasificación por ID de campaña** (`clasificacion_negocio.json`, confirmación: {CL.confirmado_por}): "
          f"CI USD {fnum(ci(D, 'ult28', 'gasto'), 'usd')} · P2P USD {fnum(p, 'usd')} · negocio DESCONOCIDO USD {fnum(dg, 'usd')} (28 días). "
          "P2P y desconocido se excluyen de todos los ratios de CI; el nombre de la campaña nunca decide."]
    wsn = [w for w in VENTANAS_TABLERO if w in D.vent]
    filas_n = [["Código Inmobiliario (campañas CI por ID)"] + [fnum(ci(D, w, "gasto"), "usd") for w in wsn],
               ["P2P (excluido de CI)"] + [fnum(p2p_gasto(D, w), "usd") for w in wsn],
               ["Desconocido: campañas sin regla (excluido de CI; no se asume CI)"] + [fnum(desc_gasto(D, w), "usd") for w in wsn],
               ["**Cuenta publicitaria completa**"] + [fnum(D.tot(w, "meta_total", "gasto"), "usd") for w in wsn]]
    L += ["", "**Inversión de la cuenta por negocio** (USD; la suma de las tres primeras filas es la cuarta: ver conciliación 1.4):", ""] + tabla_md(["Negocio"] + [ETIQ[w] for w in wsn], filas_n)
    if CL.sin_regla and "ult90" in D.vent:
        g90 = {str(f.get("ref")): n(f["v"].get("gasto")) for f in D.filas("ult90", "meta_campana")}
        L += ["", "Campañas sin regla de negocio en los últimos 90 días (excluidas de los ratios de CI hasta que JuanFran/Joan confirmen su negocio):", ""]
        L += tabla_md(["ID de campaña", "Nombre", "Pista por nombre (no decide)", "Gasto 90 días (USD)"],
                      [[i, nm, CL.pista_nombre(nm) or "ninguna", fnum(g90.get(i), "usd")] for i, nm in CL.sin_regla.items()])
    if CL.sin_archivo:
        alertas.append("Falta `clasificacion_negocio.json` (está fuera de git: copiar de `clasificacion_negocio.ejemplo.json` y cargar los IDs de campaña). Sin él, TODAS las campañas son «desconocido» y no se informa ningún dato de CI.")
    if CL.sin_regla:
        g90 = {str(f.get("ref")): f["v"].get("gasto") for f in D.filas("ult90", "meta_campana")}
        alertas.append("Campañas vistas SIN regla de negocio (quedan como «desconocido», no suman a CI ni a P2P; confirmar con JuanFran/Joan): " +
                       "; ".join(f"{i} «{nm}» (pista por nombre: {CL.pista_nombre(nm) or 'ninguna'}; gasto 90 días USD {fnum(n(g90.get(i)), 'usd')})"
                                 for i, nm in CL.sin_regla.items()))
    if alertas:
        L += ["", "**Diferencias detectadas:**"] + [f"- {a}" for a in alertas]
    D.validacion = {"alertas": alertas, "cons": cons}
    return L


# ----------------------------------------------------------------------------- bloque 2: tablero
def bloque_tablero(D, MET):
    L = ["", "## 2. Comparación temporal", "",
         "Cambio absoluto y porcentual contra el período comparable. «base<3» = base demasiado chica para dar porcentaje: se informan conteos. "
         "Estado actual (MRR, cobros pendientes) está en los bloques 7 y 8, no se suma por día.", ""]
    cab = ["Métrica", "Ayer", "7 días", "7 prev", "Δ7", "%7", "28 días", "28 prev", "Δ28", "%28", "Mes", "Mes ant.", "Δmes", "%mes",
           "Mes ant. completo", "90 días"]
    for bl in ("pub", "lan", "crm", "reu", "eco"):
        filas = []
        for m_ in [x for x in METRICAS if x["bloque"] == bl and x["clave"] not in METRICAS_STOCK]:
            g = lambda w, k=m_["clave"]: MET[k].get(w, (None,))[0]
            mt = lambda w, k=m_["clave"], f=m_["fmt"]: "**rechazada**" if rechazada(D, k, w) else ratio_txt(*MET[k].get(w, (None, None, None)), f)
            f = m_["fmt"]
            d7, p7 = delta(g("ult7"), g("ult7_previos"), f)
            d28, p28 = delta(g("ult28"), g("ult28_previos"), f)
            dm, pm = delta(g("mes_actual"), g("mes_anterior_mismo_periodo"), f)
            filas.append([m_["etiqueta"], mt("ayer"), mt("ult7"), mt("ult7_previos"), d7, p7,
                          mt("ult28"), mt("ult28_previos"), d28, p28, mt("mes_actual"),
                          mt("mes_anterior_mismo_periodo"), dm, pm, mt("mes_anterior_completo"), mt("ult90")])
        L += [f"### {ETIQ_BLOQUE[bl]}"] + tabla_md(cab, filas) + [""]
    # numeradores y denominadores
    filas = []
    for m_ in METRICAS:
        for w in ("ult7", "ult28"):
            val, num, den = MET[m_["clave"]].get(w, (None, None, None))
            if num is not None or den is not None:
                filas.append([m_["etiqueta"], ETIQ[w], fnum(num, "usd" if m_["fmt"] == "usd" else "n"), fnum(den), ratio_txt(val, num, den, m_["fmt"])])
    L += ["### Numeradores y denominadores de cada ratio", ""] + tabla_md(["Ratio", "Ventana", "Numerador", "Denominador", "Resultado"], filas)
    return L


# ----------------------------------------------------------------------------- bloque 3: publicidad
def recortar(s, k=38):
    s = s or ""
    return s if len(s) <= k else s[: k - 1] + "…"


def hora_art(ts_utc):
    """'2026-12-14T13:00:00+00:00' -> ('2026-12-14', '10:00') en hora Argentina. None si no se puede interpretar (el dato original UTC se conserva aparte)."""
    try:
        dt = datetime.fromisoformat(str(ts_utc).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        return None
    a = dt.astimezone(TZ)
    return a.date().isoformat(), a.strftime("%H:%M")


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
        neg = (m_ or {}).get("neg") or CL.por_nombre(r_.get("campana"))
        out.append({
            "id": ad_id, "anuncio": (m_ or {}).get("k") or r_.get("anuncio"),
            "campana": (m_ or {}).get("campana") or r_.get("campana"), "campana_id": (m_ or {}).get("campana_id"),
            "neg": neg, "en_meta": m_ is not None, "ambiguo": bool(m_ and (n(mv.get("anuncios")) or 0) > 1),
            "conjunto": r_.get("conjunto"), "gasto": gasto, "impr": impr, "frec": frec,
            "alcance": div(impr, frec), "clics": n(mv.get("clics")) if m_ else None,
            "vistas": n(mv.get("vistas_landing")) if m_ else None, "agenda_meta": n(mv.get("agendas")) if m_ else n(r_.get("agendas_meta")),
            "hook": n(r_.get("hook_rate_pct")), "hold": n(r_.get("hold_rate_pct")), "veredicto": r_.get("veredicto"),
            "crm": cv if c_ else None,
        })
    return out


def tabla_anuncios(D, w):
    ads = anuncios_unidos(D, w)
    ci_ads = [a for a in ads if a["neg"] == V4.CI]
    p2p = [a for a in ads if a["neg"] == V4.P2P]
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
        ag, asi, cal = g("agendas"), g("asistencias"), g("calificados")
        com.append([recortar(a["anuncio"]), fnum(g("leads")), fnum(ag), fnum(div(a["gasto"], ag), "usd"), fnum(asi),
                    fnum(cal), fnum(div(a["gasto"], cal), "usd"), recortar(a["veredicto"] or "sin dato", 14)])
    L += tabla_md(["Anuncio", "Campaña", "Gasto", "% gasto", "% acum.", "Impr.", "Alcance", "Frec.", "CPM", "Clics enlace", "CTR enlace",
                   "CPC enlace", "Hook", "Hold", "Visitas LP (Meta)", "AGENDA Meta", "USD/AGENDA Meta"], ent)
    L += ["", "Resultados comerciales por anuncio (atribución **registrada** en el CRM, por fecha de alta del lead; no corroborada):", ""]
    L += tabla_md(["Anuncio", "Leads CRM", "Agendas CRM", "USD/agenda CRM", "Asistieron", "Calificados", "USD/calificado", "Veredicto MaKo"], com)
    L += ["", "**Cierres, CAC y ROAS por anuncio: no calculables** (rechazados). Una venta cerrada exige un pago efectivo y los cobros reales los carga Eva; "
          "la etapa «Calificado» de MaKo no es una venta."]
    at_ = ((getattr(D, "norm", None) or {}).get("atribucion") or {}).get(w)
    if at_:
        L += ["", f"Leads del CRM en la ventana (lista individual, día Argentina): {fnum(at_['universo'])}; **con anuncio atribuido: {fnum(at_['atribuidos_lista'])}; sin atribución: {fnum(at_['sin_atribucion_lista'])}** "
              f"(en el Dashboard: {fnum(at_['atribuidos_dashboard'])} en filas de anuncio con nombre y {fnum(at_['sin_dato_dashboard'])} en la fila «(sin dato)», que se excluye de esta tabla)"
              + (" — tabla del Dashboard truncada." if at_.get("dashboard_truncado") else ".")]
    desc = [a for a in ads if a["neg"] not in (V4.CI, V4.P2P)]
    sin_ci = [a for a in ci_ads if not a["gasto"]]
    L += ["", f"**Universo de esta tabla:** anuncios de campañas CI confirmadas por ID, {len(ci_ads)} con inversión en la ventana (USD {fnum(total,'usd')}). "
          f"**Excluidos:** {len(p2p)} anuncios de campañas P2P (USD {fnum(suma(a['gasto'] for a in p2p) or 0,'usd')}) y "
          f"{len(desc)} anuncios de campañas sin clasificar → negocio «desconocido» (USD {fnum(suma(a['gasto'] for a in desc) or 0,'usd')}); "
          "los desconocidos no se asumen CI ni entran en ningún ratio de CI hasta que JuanFran/Joan confirmen su negocio."]
    g_ci_camp, g_ads = ci(D, w, "gasto"), total
    if g_ci_camp is not None and g_ads is not None:
        L += [f"Diferencia entre la inversión CI de campañas (USD {fnum(g_ci_camp,'usd')}) y la suma de estos anuncios (USD {fnum(g_ads,'usd')}): USD {fnum(round(g_ci_camp - g_ads, 2),'usd')}"
              + (" (sin diferencia)." if abs(g_ci_camp - g_ads) < 0.5 else " — explicada en la conciliación 1.2/1.4.")]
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
            neg_c = neg_fila(f)
            es = neg_c != V4.CI
            c = crm_c.get(str(f.get("ref") or ""))
            cv = c["v"] if c else {}
            filas.append([recortar(f["k"], 40) + ("" if not es else (" [P2P: excluida]" if neg_c == V4.P2P else " [negocio DESCONOCIDO: excluida de CI]")), fnum(v_.get("gasto"), "usd"), fnum(v_.get("impresiones")),
                          fnum(v_.get("clics")), fnum(div(v_.get("clics"), v_.get("impresiones"), 100), "pct"),
                          fnum(div(v_.get("gasto"), v_.get("clics")), "usd"), fnum(div(v_.get("gasto"), v_.get("impresiones"), 1000), "usd"),
                          fnum(v_.get("vistas_landing")), fnum(v_.get("agendas")), fnum(div(v_.get("gasto"), v_.get("agendas")), "usd"),
                          fnum(n(cv.get("agendas"))) if c else "sin dato", fnum(n(cv.get("asistencias"))) if c else "sin dato",
                          fnum(n(cv.get("calificados"))) if c else "sin dato"])
        L += tabla_md(["Campaña", "Gasto", "Impr.", "Clics enlace", "CTR enlace", "CPC enlace", "CPM", "Visitas LP (Meta)", "AGENDA Meta",
                       "USD/AGENDA", "Agendas CRM", "Asistieron", "Calificados"], filas)
        g_cuenta = D.tot(w, "meta_total", "gasto")
        L += ["", f"Universo: todas las campañas de la cuenta con gasto en la ventana (USD {fnum(g_cuenta,'usd')}) = CI USD {fnum(ci(D,w,'gasto'),'usd')} + P2P USD {fnum(p2p_gasto(D,w),'usd')} + desconocido USD {fnum(desc_gasto(D,w),'usd')}. "
              "Solo las filas CI entran en los ratios de CI.", ""]
        if w == "ayer":
            continue
        L += [f"### Conjuntos — {ETIQ[w]}", ""]
        por_conj = {}
        for a in anuncios_unidos(D, w):
            if a["neg"] != V4.CI:
                continue
            x = por_conj.setdefault(a["conjunto"] or "(sin conjunto)", {"ag": 0, "asi": 0, "cal": 0, "tiene": False})
            if a["crm"]:
                x["tiene"] = True
                for k_, kk in (("ag", "agendas"), ("asi", "asistencias"), ("cal", "calificados")):
                    x[k_] += n(a["crm"].get(kk)) or 0
        filas = []
        for f in D.filas(w, "meta_conjunto"):
            v_ = f["v"]
            if f.get("neg") not in (None, V4.CI):
                continue
            x = por_conj.get(f["k"])
            tiene = bool(x and x["tiene"])
            filas.append([recortar(f["k"], 40), fnum(v_.get("gasto"), "usd"), fnum(v_.get("impresiones")), fnum(v_.get("clics")),
                          fnum(div(v_.get("clics"), v_.get("impresiones"), 100), "pct"), fnum(div(v_.get("gasto"), v_.get("clics")), "usd"),
                          fnum(div(v_.get("gasto"), v_.get("impresiones"), 1000), "usd"), fnum(v_.get("vistas_landing")), fnum(v_.get("agendas")),
                          fnum(div(v_.get("gasto"), v_.get("agendas")), "usd"),
                          fnum(x["ag"]) if tiene else "sin dato", fnum(x["asi"]) if tiene else "sin dato",
                          fnum(x["cal"]) if tiene else "sin dato"])
        L += tabla_md(["Conjunto", "Gasto", "Impr.", "Clics enlace", "CTR enlace", "CPC enlace", "CPM", "Visitas LP (Meta)", "AGENDA Meta",
                       "USD/AGENDA", "Agendas CRM*", "Asistieron*", "Calificados*"], filas)
        L += ["", "*Resultados del CRM sumados desde los anuncios de cada conjunto.", ""]
    for w in ("ult28", "ult7", "ayer"):
        L += [f"### Anuncios — {ETIQ[w]}", ""] + tabla_anuncios(D, w) + [""]
    # evolución por anuncio
    L += ["### Evolución del gasto y de las AGENDA de Meta por anuncio (CI)", ""]
    base = [a for a in anuncios_unidos(D, "ult28") if a["neg"] == V4.CI and a["gasto"]]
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
    # retención de creativos (por guion), con su residuo explícito
    N = getattr(D, "norm", None)
    L += ["", "### Retención de creativos (por guion) — universo: anuncios CI con guion asignado", ""]
    L += ["Cada tabla suma los guiones de los anuncios de campañas CI; los anuncios CI que no tienen guion asignado en MaKo aparecen como fila de residuo, "
          "de modo que la tabla siempre cierra contra la inversión CI de la ventana.", ""]
    for w in ("ult28", "ult7", "ult90"):
        if not D.t(w, "guion_retencion"):
            continue
        res = {f["k"]: f["v"] for f in D.filas(w, "guion_resultado")}
        filas = []
        for f in D.filas(w, "guion_retencion"):
            v_ = f["v"]
            r2 = res.get(f["k"], {})
            filas.append([recortar(f["k"], 36), fnum(v_.get("gasto"), "usd"), fnum(v_.get("impresiones")), fnum(v_.get("plays_3s")),
                          fnum(div(v_.get("plays_3s"), v_.get("impresiones"), 100), "pct"), fnum(v_.get("thruplays")),
                          fnum(div(v_.get("thruplays"), v_.get("plays_3s"), 100), "pct"), fnum(v_.get("p25")), fnum(v_.get("p50")),
                          fnum(v_.get("p75")), fnum(v_.get("p100")), fnum(div(v_.get("p100"), v_.get("plays_3s"), 100), "pct"),
                          fnum(n(r2.get("agendas")))])
        g = (N or {}).get("guiones", {}).get(w)
        if g:
            filas.append(["**Anuncios CI sin guion asignado (residuo)**", fnum(g["residuo_sin_guion"], "usd")] + ["—"] * 10)
            filas.append(["**Inversión CI de la ventana**", fnum(g["gasto_ci"], "usd")] + ["—"] * 10)
        L += [f"**{ETIQ[w]}** ({D.vent[w][0]} a {D.vent[w][1]})", ""]
        L += tabla_md(["Guion", "Gasto", "Impr.", "Plays 3s", "Hook (3s÷impr.)", "ThruPlays", "ThruPlay÷3s", "25%", "50%", "75%", "100%",
                       "100%÷3s", "Agendas Meta"], filas)
        t = D.t(w, "guion_retencion")
        if t and t.get("fuera"):
            L.append(f"\nTruncado: {t['fuera']} guiones fuera del límite de {LIMITE_DASH}.")
        L.append("")
    cg = (getattr(D, "tecnico", None) or {}).get("cobertura_guiones")
    if cg:
        L += ["Cobertura de análisis de guiones según MaKo (`cobertura_guiones`, ventana de 28 días): " +
              "; ".join(f"{k}: {v_}" for k, v_ in cg.items() if not isinstance(v_, (dict, list))) + ". "
              "Los anuncios con métricas y sin fila de análisis (sin transcripción o sin guion) son el residuo de arriba.", ""]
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
        lp = crm_o.get("Landing", {})
        L += ["", f"Formularios completados: {fnum(D.tot(w,'formularios','respuestas'))} respuestas de {fnum(D.tot(w,'formularios','leads'))} leads. "
              f"Agendas CRM con origen Landing (por alta): {fnum(n(lp.get('agendas')))}. "
              "**No se calcula «visitante → agenda»:** no existe un vínculo individual visitante → reserva (MaKo no expone el identificador del visitante ni el Booking UID), "
              "y visitas (por fecha de visita) y agendas (por fecha de alta) tienen bases de fecha distintas.", ""]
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
    pp = lambda w: n(((D.op_json(w, "ingresos") or {}).get("clientes_con_primer_pago_en_ventana")))
    filas = [
        fila("Leads nuevos (alta)", lambda w: D.tot(w, "crm_total", "leads")),
        fila("Agendas creadas (fecha de creación de la agenda)", lambda w: rep(D, w, "t", "agendas_creadas")),
        fila("R1 programadas (fecha de reunión)", tt("j1_programadas")),
        fila("R1 realizadas (asistencia marcada)", tt("j1_realizadas")),
        fila("R1 no-show (marcado)", tt("j1_noshow")),
        fila("R1 asistencia desconocida (sin marcar; incluye reuniones que aún no ocurrieron)", tt("j1_sin_marcar")),
        fila("Cancelaciones", lambda w: None),
        fila("Reprogramaciones", lambda w: None),
        fila("Con marca de calificación «sí» (alta)", lambda w: dimN(D, w, "marca", "sí")),
        fila("Con marca de calificación «no» explícita (alta)", lambda w: dimN(D, w, "marca", "no")),
        fila("Calificación pendiente de marcar (alta)", lambda w: dimN(D, w, "marca", "pendiente")),
        fila("R2 programadas", tt("j2_programadas")),
        fila("R2 realizadas", tt("j2_realizadas")),
        fila("Ofertas presentadas", lambda w: None),
        fila("Aceptaciones comerciales", lambda w: None),
        fila("Primeros pagos (clientes con primer pago en la ventana)", pp),
        fila("Calificados por fecha de cierre registrada (etapa «Calificado»; NO es venta cerrada)", tt("ganados")),
    ]
    L += tabla_md(cab, filas)
    L += ["", f"Stock actual (no es un flujo): {n_etapa(D, 'Calificado')} leads hoy en la etapa «Calificado» (clave interna `ganado`; MaKo la llama «cierre», pero NO es venta cerrada) y {n_etapa(D, 'Cerrados')} en la etapa «Cerrados». "
          "Definición confirmada por JuanFran (13/12): **venta cerrada = al menos un pago registrado** (suele ser la mitad del total, upfront); «Calificado» = lead que cumplía criterios para pagar y no cerró. Por eso las ventas cerradas se leen en «Primeros pagos» y no en «Calificados».", "",
          "«sin dato» = MaKo no lo registra o no lo expone: cancelaciones y reprogramaciones (la fecha de reunión se pisa al reagendar y una "
          "reunión cancelada deja la fecha vacía), ofertas presentadas y aceptaciones. "
          "Pedir a Joan/closers que lo registren en el CRM. Las tres filas de calificación (sí / no / pendiente) suman los leads nuevos. La etapa actual (incluida «Descalificado») y la asistencia son otras dimensiones y se desglosan en la sección «Etapa, calificación y asistencia»: no se mezclan en esta tabla.", ""]
    # conversiones
    filas = []
    def conv(nom, nf, df, base, cob_nf=None):
        for w in ("ult28", "ult7"):
            num, den = nf(w), df(w)
            cob = ""
            tasa = fnum(div(num, den, 100), "pct") if (den or 0) >= 3 else ("base<3" if den else "sin dato")
            if nom.startswith("Calificados") and any(c_["id"] == f"califsubconj_{w}" and c_["estado"] == "NO concilia" for c_ in (getattr(D, "norm", None) or {}).get("conciliaciones", [])):
                tasa = "**rechazada (numerador no es subconjunto del denominador)**"
            filas.append([nom, ETIQ[w], fnum(num), fnum(den), tasa, base])
    conv("Calificados «sí» ÷ asistieron", lambda w: dimN(D, w, "marca", "sí"), lambda w: dimN(D, w, "asistencia", "asistió"), "por alta; numerador ⊆ denominador verificado por lead")
    conv("R1 realizadas ÷ programadas (piso)", tt("j1_realizadas"), tt("j1_programadas"), "fecha de reunión; el sin marcar cuenta como no realizada")
    conv("R1 realizadas ÷ (realizadas + no-show)", tt("j1_realizadas"), lambda w: suma([rep(D, w, "t", "j1_realizadas"), rep(D, w, "t", "j1_noshow")]), "fecha de reunión; solo marcadas")
    conv("Cobertura de asistencia marcada", lambda w: suma([rep(D, w, "t", "j1_realizadas"), rep(D, w, "t", "j1_noshow")]), tt("j1_programadas"), "fecha de reunión")
    conv("R2 programadas ÷ R1 realizadas", tt("j2_programadas"), tt("j1_realizadas"), "fecha de reunión")
    L += ["### Conversiones con numerador, denominador y base"] + [""] + tabla_md(["Conversión", "Ventana", "Numerador", "Denominador", "Tasa", "Base de fecha / cobertura"], filas)
    nl_ = getattr(D, "norm", None)
    if nl_:
        tot_ = nl_["dimensiones"].get("ult28", {}).get("universo")
        con_res = sum(1 for x in leads_ventana(nl_, D, "ult28") if x.get("fecha_reserva"))
        L += ["", f"**Lead → agenda no se informa como conversión.** En 28 días {fnum(con_res)} de {fnum(tot_)} leads tienen fecha de reserva: si el lead se crea al reservar, «lead» y «agenda» no son etapas independientes "
              "y el cociente (≈100%) no mide ninguna conversión. Se mostrará como tasa solo cuando se verifique que existen leads sin reserva (p. ej. formulario sin agendar). "
              "Las agendas se informan como cantidad, no como tasa. **La asistencia no se divide por agendas** (ver el rango piso–techo en la sección «Etapa, calificación y asistencia»)."]
    L += ["", "**No se calculan** (rechazadas hasta tener los registros): *close rate real* (ventas cerradas ÷ calificados o ÷ reuniones realizadas), *CAC real* y *ROAS real*. "
          "Venta cerrada = al menos un pago efectivo; los cobros reales que no pasan por MaKo (transferencia, efectivo) los carga Eva. "
          "La etapa «Calificado» (clave `ganado`) no es venta: dividir por ella daría una tasa de cierre falsa.", ""]
    # maduras
    em = D.op_json("ult28", "embudo_maduro") or {}
    L += ["", f"Cohortes maduras (R1 hace 14 días o más, histórico): {fnum(n(em.get('cohortes_maduras')))} semanas, {fnum(n(em.get('reuniones_1')))} R1, "
          f"{fnum(n(em.get('asistencias')))} asistencias, {fnum(n(em.get('limpias')))} limpias, {fnum(n(em.get('cierres')))} en etapa «Calificado» (clave `ganado`). "
          "La «tasa de cierre madura» que calcula MaKo no se usa: parte de esa etapa, que no es venta cerrada."]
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
            out += [f"### {titulo} — {ETIQ[w]}", ""] + tabla_md([titulo.split(' (')[0], "Leads", "Agendas", "Asistieron", "Calificados", "En etapa Calificado (`ganado`; no es venta)", "Vendido", "Cobrado"], filas_) + [""]
        return out
    L += [""] + corte("crm_closer", "Vendedor (closer; base: fecha de agenda)")
    L += ["Los nombres de closers pueden salir anonimizados («Closer 1») por HTTP; si es así, falta el mapa de nombres.", ""]
    L += corte("crm_origen", "Canal de origen (base: alta)", ("ult28",)) + corte("crm_producto", "Oferta / producto (base: alta)", ("ult28",))
    L += corte("crm_etapa", "Etapa actual del lead (base: alta)", ("ult28",))
    L += ["### Motivos registrados en MaKo — 28 días (todos los leads, sin separar tipo de salida)", ""] + tabla_md(["Motivo", "Leads", "En etapa Calificado (`ganado`)"],
          [[recortar(f["k"], 40), fnum(n(f["v"].get("leads"))), fnum(n(f["v"].get("cierres")))] for f in D.filas("ult28", "crm_motivo")])
    L += bloque_salidas(D, getattr(D, "norm", None))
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
    ult = f"{hechos[-1]['iso']} · «{hechos[-1]['hito']}» (texto de MaKo)" if hechos else "sin dato"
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
          f"Leads hoy en la etapa «Cerrados» (clave `st1`): {n_etapa(D, 'Cerrados')}. Definición (JuanFran, 13/12): «Calificado» = podía pagar y no cerró; venta cerrada = al menos un pago. Qué es exactamente «Cerrados» sigue sin confirmarse: sin pago registrado no se toma como venta.",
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
    N = getattr(D, "norm", None)
    L = ["", "## 7. Economía del negocio", ""]
    L.append("**Lo que sigue es lo registrado en MaKo, no las ventas reales.** Venta cerrada = al menos un pago efectivo (definición de JuanFran). Si MaKo muestra 0 pagos, significa «0 registrados»: "
             "los cobros fuera de MaKo (efectivo, transferencia) no aparecen: pendiente de Eva. "
             f"Hoy hay {n_etapa(D, 'Cerrados')} leads en la etapa «Cerrados» y {n_etapa(D, 'Calificado')} en «Calificado» (lead que podía pagar y no cerró; no es venta). "
             "Egresos, margen y beneficio neto: **pendientes de Eva**.")
    L.append("")
    if not N:
        return L + ["Sin capa normalizada en esta corrida."]
    F = N["finanzas"]
    ws = [w for w in VENTANAS_TABLERO if w in F["flujo"]]
    L += ["### 7.0 Un solo modelo de cobros: flujo de la ventana vs saldo al corte", "",
          "**Flujo de la ventana** = cuotas cuyo *vencimiento* cae dentro de la ventana (Dashboard `revenue` y `pagos_estado`, misma fuente: cuotas cobradas + pendientes = cuotas de la ventana). "
          "**Saldo al corte** = lo que hoy está pendiente de cobro, sin importar cuándo venció; es un stock y no pertenece a ninguna ventana (ver la tabla siguiente). "
          "Los dos se muestran separados para que ninguna tabla mezcle universos.", ""]
    fl = lambda k: [fnum(F["flujo"][w][k], "usd") for w in ws]
    fc = lambda k: [fnum(F["flujo"][w][k]) for w in ws]
    filas = [["Monto programado de cuotas de la ventana"] + fl("monto_programado"),
             ["…cobrado (de esas cuotas)"] + fl("cobrado_de_cuotas_de_la_ventana"),
             ["…pendiente (de esas cuotas)"] + fl("pendiente_de_cuotas_de_la_ventana"),
             ["Cuotas de la ventana (cantidad)"] + fc("cuotas_en_ventana"),
             ["…cobradas"] + fc("cuotas_cobradas_dashboard"),
             ["…pendientes"] + fc("cuotas_pendientes_dashboard"),
             ["Cobrado por *fecha de pago* en la ventana (cash; incluye cuotas de meses anteriores)"] + fl("cobrado_por_fecha_de_pago"),
             ["Ventas contratadas registradas en MaKo (sold)"] + fl("vendido_registrado"),
             ["Clientes con primer pago en la ventana"] + fc("primeros_pagos")]
    L += tabla_md(["Concepto (USD)"] + [ETIQ[w] for w in ws], filas)
    L += ["", "*Cobrado de las cuotas de la ventana* (por vencimiento) y *cobrado por fecha de pago* (cash) responden preguntas distintas y no tienen por qué coincidir.", ""]
    st = F["stock"]
    L += ["### Saldo pendiente al corte (stock, no depende de la ventana)", ""]
    L += tabla_md(["Concepto", "Valor"], [["Saldo pendiente total (`cobranza_urgencia`)", fnum(st["pendiente_total"], "usd")],
                                        ["Suma de saldos por cliente (`cobranza_cliente`)", fnum(st["por_cliente_pendiente"], "usd")],
                                        ["Clientes con saldo", fnum(st["clientes_con_saldo"])]] +
                  [[f"…{k}", f"{fnum(v_['pendiente'], 'usd')} ({fnum(v_['clientes'])} clientes)"] for k, v_ in st["por_urgencia"].items()])
    ref = [F["flujo"][w]["referencia_mako_outstanding_sin_tope"] for w in ws]
    L += ["", "**Referencia de MaKo, no usar como pendiente de la ventana:** `ingresos.outstanding_usd` cuenta lo pendiente con vencimiento *desde el inicio de la ventana y sin tope hacia adelante*. "
          "Por eso repite el mismo valor en ventanas distintas e incluso en ventanas sin cuotas: " + "; ".join(f"{ETIQ[w]}: {fnum(r_, 'usd')}" for w, r_ in zip(ws, ref)) + ".", ""]
    L += ["### Cobros por estado de cuota (base: vencimiento) — universo: cuotas con vencimiento en la ventana", ""]
    for w in ("ult28", "ult90"):
        if w not in D.vent or not D.filas(w, "pagos_estado"):
            continue
        filas = [[f["k"], fnum(n(f["v"].get("monto")), "usd"), fnum(n(f["v"].get("cobrado")), "usd"), fnum(n(f["v"].get("pendiente")), "usd"),
                  fnum(n(f["v"].get("pagos"))), fnum(n(f["v"].get("clientes")))] for f in D.filas(w, "pagos_estado")]
        flw = F["flujo"][w]
        filas.append(["**Total de la ventana**", fnum(flw["monto_programado"], "usd"), fnum(flw["cobrado_de_cuotas_de_la_ventana"], "usd"),
                      fnum(flw["pendiente_de_cuotas_de_la_ventana"], "usd"), fnum(flw["cuotas_en_ventana"]), "—"])
        L += [f"**{ETIQ[w]}** ({D.vent[w][0]} a {D.vent[w][1]})", ""] + tabla_md(["Estado", "Monto", "Cobrado", "Pendiente", "Cuotas", "Clientes"], filas) + [""]
    L += bloque_vencimientos(D)
    mrr = D.est_t("suscripciones")
    L += ["", f"**Recurrencia (MRR):** {fnum(n((mrr or {}).get('tot', {}).get('mrr')), 'usd')} USD con {fnum(n((mrr or {}).get('tot', {}).get('activas')))} suscripciones activas registradas en MaKo. "
          "Una instalación pagada por adelantado de varios meses no cuenta como MRR."]
    L += ["", "**CAC, ROAS y close rate reales: no calculables** (rechazados) hasta contar con los registros de ventas y cobros reales de Eva. "
          "`ingresos` de MaKo trae meta_gasto/CAC/ROAS calculados sobre un subconjunto de filas: no se usan.",
          "**Sin dato (pedir a Eva):** gastos totales, comisiones, equipo, software, edición, procesamiento de pagos, devoluciones, margen de contribución, "
          "beneficio neto, CAC completo, tipo de cambio ARS/USD, movimientos entre socios, renovaciones, mantenimiento y upsells.",
          "**Sin dato (sin fuente):** costos directos de entrega, tiempo de recuperación del CAC."]
    return L


# ----------------------------------------------------------------------------- bloque 8: entrega y retención
def bloque_clientes(D):
    L = ["", "## 8. Entrega y retención (clientes de la agencia — separado de las ventas de Código Inmobiliario)", ""]
    L.append("Fuente: conjuntos «Clients» de MaKo (cartera, entrega, cartera de la agencia). Los nombres salen anonimizados. "
             "La inversión de cada cliente puede estar en monedas distintas y no se suma. JuanFran confirmó (13/12) que **toda la cartera de clientes es de Código Inmobiliario**, sin clientes de P2P.")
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
    cart = (D.est_t("cartera_estado") or {}).get("tot", {}).get("clientes")
    entr = (D.est_t("entrega_etapa") or {}).get("tot", {}).get("clientes")
    L += [f"**Conciliación cartera ↔ entrega (calculada en esta corrida):** {fnum(n(cart))} clientes en la cartera y {fnum(n(entr))} registros de entrega. "
          + ("Coinciden." if n(cart) is not None and n(cart) == n(entr) else "No coinciden y MaKo anonimiza los nombres, así que no hay clave común para explicar la diferencia: Joan debe pasar la equivalencia cliente ↔ registro de entrega."), ""]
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
    EXCL = {"gasto_p2p", "gasto_cuenta", "asist_alta", "calif_alta", "etapa_calificado_alta", "conv_asist", "conv_calif", "pendiente"} | METRICAS_STOCK
    for m_ in METRICAS:
        if m_["clave"] in EXCL:
            continue
        fam = "vsl" if m_["clave"].startswith(("vsl", "ret_", "play", "tasa_final")) else m_["clave"]
        if fam == "vsl":      # los indicadores de VSL cambian con el video y con la medición: no son una tendencia comercial (se leen en 4.0)
            continue
        for w, p in (("ult7", "ult7_previos"), ("ult28", "ult28_previos")):
            a, num_a, den_a = MET[m_["clave"]][w]
            b, num_b, den_b = MET[m_["clave"]][p]
            cand.append({"etiqueta": m_["etiqueta"], "ventana": w, "familia": fam, "fmt": m_["fmt"], "a": a, "b": b, "den_a": den_a, "den_b": den_b})
    top = RES.top_tendencias(cand, 5)
    filas = [[t["etiqueta"] + (" (aproximado)" if t["familia"] == "vsl" else ""), ETIQ[t["ventana"]], fnum(t["a"], t["fmt"]), fnum(t["b"], t["fmt"]), f"{t['pct']:+.1f}%", f"{t['base']:g}"] for t in top]
    L += ["", f"### Los cinco cambios más relevantes (cambio ≥ {RES.UMBRAL_CAMBIO_PCT:g}%; solo si el período más chico tiene al menos {RES.PISO_CONTEO} unidades, USD {RES.PISO_USD:g} o un denominador de {RES.PISO_DENOMINADOR}; "
          "ordenados por tamaño del cambio ponderado por volumen; las cohortes por alta que aún no maduraron no se rankean; los indicadores de VSL tampoco (cambian con el video y con la medición: ver 4.0); una sola métrica por familia)", ""]
    D.top5 = filas
    L += tabla_md(["Métrica", "Ventana", "Actual", "Previo", "Cambio", "Base"], filas) if filas else ["Ningún cambio supera el umbral con base suficiente."]
    # 2. pérdida de volumen
    L += ["", "### Caída de volumen entre pasos (28 días, por alta; cohortes recientes inmaduras; no es pérdida confirmada)", ""]
    dm28 = (getattr(D, "norm", None) or {}).get("dimensiones", {}).get("ult28")
    if dm28:
        asi, cal_si = dm28["asistencia"]["asistió"], dm28["marca"]["sí"]
        L += tabla_md(["Paso", "Entran", "Pasan", "Diferencia", "Lectura"],
                      [["Asistieron → calificados «sí»", fnum(asi), fnum(dm28["calificado_si_y_asistio"]), fnum(asi - dm28["calificado_si_y_asistio"]),
                        "los asistentes sin marca «sí» incluyen «no» explícitos y pendientes de marcar; no son una pérdida confirmada"]])
        L += ["", "«Leads → agenda» y «agenda → asistieron» no se muestran como pasos con pérdida: lead y agenda podrían no ser etapas independientes, y la diferencia entre agendados y asistentes "
              "incluye reuniones sin marcar, cancelaciones desconocidas y cohortes inmaduras (ver el desglose de asistencia)."]
    L += ["", "**Calificados → venta cerrada: no calculable.** Venta cerrada exige al menos un pago efectivo y los cobros reales los carga Eva; la etapa «Calificado» de MaKo no es una venta, "
          "así que no se informa ninguna «pérdida» entre calificados y cierres (aparecería como 100% sin que sea un dato real). Etapa, calificación y asistencia se desglosan por separado en la sección 5."]
    pr, rr, ns, sm = (rep(D, "ult28", "t", k) for k in ("j1_programadas", "j1_realizadas", "j1_noshow", "j1_sin_marcar"))
    L += ["", f"Por fecha de reunión (28 días): {fnum(pr)} programadas → {fnum(rr)} realizadas, {fnum(ns)} no-show, {fnum(sm)} sin marcar "
          f"(cobertura de marcado {fnum(div(suma([rr, ns]), pr, 100), 'pct')}). Qué pasó con las reuniones «sin marcar» no se puede saber."]
    # 3. anuncios
    L += ["", "### Anuncios con mayor cambio (7 días vs 7 previos; gasto ≥ USD 30 en ambos períodos)", ""]
    a1 = {a["id"]: a for a in anuncios_unidos(D, "ult7") if a["neg"] == V4.CI}
    a0 = {a["id"]: a for a in anuncios_unidos(D, "ult7_previos") if a["neg"] == V4.CI}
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
    L += [f"- Leads en etapa «Calificado» (podían pagar y no cerraron) sin monto de cierre cargado: {len([i for i in fl['ganados'] if i not in fl['con_monto']])} {fl['ganados'][:20]}; leads en etapa «Cerrados»: {n_etapa(D, 'Cerrados')}",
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
        L.append("No hay un reporte anterior válido: no se pueden detectar correcciones hoy (ver 1.1.1).")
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
    L += bloque_alertas_clasificadas(D, MET, hoy, correcciones)
    return L


# ----------------------------------------------------------------------------- bloque G
# ----------------------------------------------------------------------------- v3: reuniones, trazabilidad, conciliación, alertas clasificadas
ESTADOS_REUNION = ["Asistió", "No vino", "Sin marcar", "Cancelada", "Agendada (futura)"]


def norm_estado(e):
    t = (e or "").lower()
    if "asisti" in t:
        return "Asistió"
    if "no vino" in t or "no show" in t or "no-show" in t:
        return "No vino"
    if "sin marcar" in t:
        return "Sin marcar"
    if "cancel" in t:
        return "Cancelada"
    if "agendada" in t or "program" in t:
        return "Agendada (futura)"
    return e or "sin dato"


def extraer_reuniones(cli, D, hoy):
    """Calendario del CRM (R1/R2): pasadas, canceladas y próximas, más las próximas 14 días con su origen. Sin nombres."""
    vistos = {}
    for cuales in ("pasadas", "canceladas", "proximas"):
        r = cli.op("llamadas", {"cuales": cuales})
        D.estado[f"llamadas_{cuales}"] = {"ok": r["ok"], "error": r.get("error"), "status": r.get("status")}
        if not r["ok"]:
            D.notas.append(f"Calendario de reuniones ({cuales}): {r.get('error')}")
            continue
        res = r["json"]["resultado"]
        for x in res.get("llamadas", []):
            k = (x.get("lead_id"), x.get("reunion"), x.get("fecha"), x.get("hora"))
            vistos[k] = {"lead_id": x.get("lead_id"), "reunion": x.get("reunion"), "fecha": x.get("fecha"), "hora": x.get("hora"),
                         "closer": x.get("closer"), "setter": x.get("setter"), "estado": norm_estado(x.get("estado")),
                         "estado_mako": x.get("estado")}
    D.reuniones = sorted(vistos.values(), key=lambda x: (x["fecha"] or "", x["hora"] or ""))
    r = cli.op("reuniones_prox", {"dias": "14"})
    D.estado["reuniones_prox"] = {"ok": r["ok"], "error": r.get("error"), "status": r.get("status")}
    D.proximas = []
    D.prox_por_dia = []
    if r["ok"]:
        res = r["json"]["resultado"]
        D.prox_por_dia = res.get("por_dia") or []
        for x in res.get("reuniones", []):
            D.proximas.append({"lead_id": x.get("lead_id"), "reunion": x.get("reunion"), "fecha": x.get("fecha"),
                               "hora_utc": x.get("hora"), "origen": x.get("origen"), "vsl_estado": x.get("vsl_estado"),
                               "madurez": x.get("madurez"), "estado": x.get("estado")})


def ficha_resumen(f):
    ad = f.get("anuncio_de_origen")
    return {"etapa_key": f.get("etapa"), "estado": f.get("estado"), "calificado": f.get("calificado"),
            "asistio_j1": f.get("asistio_j1"), "asistio_j2": f.get("asistio_j2"), "fecha_agenda": f.get("fecha_agenda"),
            "fecha_j1": f.get("fecha_junta_1"), "fecha_j2": f.get("fecha_junta_2"), "fecha_cierre": f.get("fecha_cierre"),
            "monto_cierre_usd": f.get("monto_cierre_usd"), "motivo_perdida": f.get("motivo_perdida"),
            "closer": f.get("closer"), "setter": f.get("setter"), "origen": f.get("origen"),
            "campana_id": ad.get("campana_id") if isinstance(ad, dict) else None,
            "campana": ad.get("campana") if isinstance(ad, dict) else None,
            "anuncio_id": ad.get("anuncio_id") if isinstance(ad, dict) else None,
            "anuncio": ad.get("anuncio") if isinstance(ad, dict) else None}


def extraer_fichas(cli, D, hoy, tope=120):
    """Ficha operativa (sin nombre, teléfono ni email) de cada lead con reunión en los últimos 35 días o próxima."""
    desde = (hoy - timedelta(days=35)).isoformat()
    ids = []
    for l in D.pipeline:
        ids.append(l["id"])
    for x in D.reuniones:
        if (x["fecha"] or "") >= desde and x["lead_id"] not in ids:
            ids.append(x["lead_id"])
    for x in D.proximas:
        if x["lead_id"] not in ids:
            ids.append(x["lead_id"])
    if len(ids) > tope:
        D.notas.append(f"Trazabilidad: se leyeron {tope} de {len(ids)} fichas de leads")
    en_pipe = {l["id"]: l for l in D.pipeline}
    D.fichas = {}
    for i in ids[:tope]:
        if i in en_pipe and "calificado" in en_pipe[i]:
            D.fichas[i] = en_pipe[i]
            continue
        f = cli.op("ficha_lead", ruta_vars={"id": i})
        if f["ok"]:
            D.fichas[i] = ficha_resumen((f["json"].get("resultado") or {}).get("lead") or {})
        else:
            D.fichas[i] = {"error": f.get("error")}


def etiqueta_etapa(D, key):
    j = D.est_json("etapas_funnel") or {}
    for banda in ("activo", "nutricion", "descartado"):
        for e in j.get(banda, []):
            if e.get("key") == key:
                return f"{e.get('label')} [{key}]"
    return key or "sin dato"


def calidad_atribucion(fi):
    """-> (tipo, calidad). No es una atribución de ventas: describe qué identificador trae el lead."""
    if not fi or fi.get("error"):
        return "sin dato", "sin ficha"
    if fi.get("anuncio_id"):
        return "anuncio de Meta (anuncio_id + campaña_id)", "Media: último contacto declarado por MaKo; sin Booking UID ni visitante"
    o = str(fi.get("origen") or "")
    if o.isdigit():
        return "solo campaña de Meta (id en origen)", "Baja: no identifica anuncio"
    if o == "calcom":
        return "Cal.com directo", "Sin atribución: reserva sin parámetros de anuncio"
    if o in ("landing", "carga_manual", "directo"):
        return o, "Sin atribución a anuncio"
    return o or "sin dato", "Sin atribución a anuncio"


# ---------------------------------------------------------------- conciliación contra el reporte anterior
def cargar_previo(ruta):
    if not ruta or not Path(ruta).exists():
        return None
    P = {"archivo": Path(ruta).name, "metricas": {}, "ventanas": {}, "serie": {}}
    with open(ruta, newline="", encoding="utf-8") as f:
        for r in csv.reader(f):
            if len(r) < 6:
                continue
            if r[1] == "metrica":
                P["metricas"][(r[0], r[3])] = r[5]
            elif r[1] == "ventana":
                P["ventanas"].setdefault(r[0], {})[r[4]] = r[5]
            elif r[0] == "serie" and r[1] == "serie_dia":
                P["serie"].setdefault(r[3], {})[r[4]] = r[5]
    return P


def serie_dia(D):
    """{iso: {cuenta, ci, p2p, impr, clics, agendas}} desde el Dashboard (dimensión día y desglose por campaña)."""
    t = D.t("ult28", "meta_dia")
    tc = D.t("ult28", "meta_dia_camp")
    S_ = {}
    if not t:
        return S_
    for f in t["filas"]:
        S_[f["c"]] = {"cuenta": n(f["v"].get("gasto")), "impr": n(f["v"].get("impresiones")), "clics": n(f["v"].get("clics")),
                      "agendas": n(f["v"].get("agendas")), "ci": None, "p2p": None}
    cr = (tc or {}).get("cruce") or {}
    claves, celdas = cr.get("claves") or [], cr.get("celdas") or []
    if tc and claves and len(celdas) == len(tc["filas"]):
        for f, cel in zip(tc["filas"], celdas):
            if f["c"] not in S_:
                continue
            ci_ = sum((x or 0) for cl, x in zip(claves, cel) if neg_nombre(cl) == V4.CI)
            p2 = sum((x or 0) for cl, x in zip(claves, cel) if neg_nombre(cl) == V4.P2P)
            S_[f["c"]]["ci"], S_[f["c"]]["p2p"] = ci_, p2
            S_[f["c"]]["desc"] = sum((x or 0) for cl, x in zip(claves, cel) if neg_nombre(cl) == V4.DESC)
    return S_


def dia_provisorio(S_):
    """Último día con gasto 0 o sin impresiones: Meta probablemente no lo sincronizó."""
    if not S_:
        return None
    ult = max(S_)
    x = S_[ult]
    if not x["cuenta"] or not x["impr"]:
        return ult
    return None


def bloque_conciliacion(D, MET, hoy):
    L = ["", "### 1.1 Conciliación del gasto contra el reporte anterior", ""]
    S_ = serie_dia(D)
    P = D.previo
    prov = dia_provisorio(S_)
    if prov:
        L += [f"> **Dato provisional:** el día {prov} figura con gasto {fnum(S_[prov]['cuenta'], 'usd') if S_[prov]['cuenta'] is not None else 'sin dato'} "
              "y sin impresiones. Meta puede no haberlo sincronizado todavía: MaKo lo corregirá retroactivamente. Ese día NO debe leerse como «no hubo gasto».", ""]
    if P is None:
        L += ["No hay un reporte anterior válido (o se pidió no compararlo): no se puede conciliar el acumulado contra lo informado ayer. Ver el histórico diario (1.1.1)."]
        return L
    filas = []
    for clave, nom in (("gasto_ci", "Inversión CI"), ("gasto_p2p", "Gasto P2P (excluido de CI)"), ("gasto_cuenta", "Cuenta publicitaria completa (CI + P2P)")):
        a = P["metricas"].get(("mes_actual", clave))
        b = MET[clave].get("mes_actual", (None,))[0]
        try:
            a = float(a) if a not in (None, "") else None
        except ValueError:
            a = None
        vp, vh = P["ventanas"].get("mes_actual", {}), D.vent.get("mes_actual")
        filas.append([nom, f"{vp.get('desde','?')} a {vp.get('hasta','?')}", fnum(a, "usd"),
                      f"{vh[0]} a {vh[1]}" if vh else "sin dato", fnum(b, "usd"),
                      delta(b, a, "usd")[0]])
    L += ["Acumulado del mes, tal como lo informó el reporte anterior y como lo informa hoy:", ""]
    L += tabla_md(["Medida", "Reporte anterior: período", "Anterior (USD)", "Hoy: período", "Hoy (USD)", "Δ"], filas)
    a_c, a_p, a_t = (P["metricas"].get(("mes_actual", k)) for k in ("gasto_ci", "gasto_p2p", "gasto_cuenta"))
    try:
        if a_c and a_p and a_t:
            L += ["", f"**Qué se comparó:** el acumulado de la cuenta publicitaria completa del reporte anterior (USD {float(a_t):,.2f}) es CI (USD {float(a_c):,.2f}) "
                  f"más campañas P2P (USD {float(a_p):,.2f}). Las dos cifras salen en el mismo reporte y miden cosas distintas: no es una caída, es la diferencia entre «cuenta» y «solo CI»."]
    except ValueError:
        pass
    if P["serie"]:
        filas = []
        dias = sorted(set(P["serie"]) | set(S_))
        tot_cambio = 0.0
        for d_ in dias:
            a = P["serie"].get(d_, {})
            b = S_.get(d_, {})
            ap, bp = a.get("cuenta"), b.get("cuenta")
            try:
                ap = float(ap) if ap not in (None, "") else None
            except ValueError:
                ap = None
            if ap is None and bp is None:
                continue
            if ap is None:
                est = "día nuevo"
            elif bp is None:
                est = "día que ya no figura"
            elif abs(ap - bp) < 0.005:
                est = "sin cambios"
            else:
                est = "RECALCULADO por Meta"
            if est != "sin cambios":
                tot_cambio += (bp or 0) - (ap or 0)
            filas.append([d_, fnum(ap, "usd"), fnum(bp, "usd"), delta(bp, ap, "usd")[0] if ap is not None and bp is not None else "—", est])
        L += ["", "Gasto diario de la cuenta, día por día (reporte anterior vs hoy):", ""] + tabla_md(["Día", "Anterior (USD)", "Hoy (USD)", "Δ", "Estado"], filas)
        L += ["", f"Suma de los cambios día por día: {('+' if tot_cambio > 0 else '')}{tot_cambio:,.2f} USD. Los días «RECALCULADO» son correcciones retroactivas de Meta, no gasto nuevo."]
    else:
        L += ["", "El archivo anterior no trae la serie diaria (se agrega desde esta versión): la conciliación día por día empieza mañana."]
    return L


# ---------------------------------------------------------------- reuniones
def bloque_reuniones(D, MET, hoy):
    L = ["", "## 5.1 Reuniones (R1 y R2): estado de cada una", ""]
    if not D.reuniones:
        return L + ["sin dato: no se pudo leer el calendario del CRM."]
    L.append("Fuente: calendario de R1/R2 del CRM (`llamadas_del_equipo`: dos meses atrás y cuatro adelante) por **fecha de reunión**. "
             "Las categorías se separan tal como las marca MaKo: asistió, no vino, sin marcar, cancelada y agendada a futuro. "
             "MaKo no registra eventos de reprogramación (ver más abajo).")
    L.append("")
    ws = [w for w in VENTANAS_TABLERO if w in D.vent]
    N = getattr(D, "norm", None)
    cobv = (N or {}).get("reuniones", {}).get("ventanas", {})
    for reun in ("R1", "R2"):
        filas = []
        for w in ws:
            d, h = (x.isoformat() for x in D.vent[w])
            sel = [x for x in D.reuniones if x["reunion"] == reun and d <= (x["fecha"] or "") <= h]
            c = {e: len([x for x in sel if x["estado"] == e]) for e in ESTADOS_REUNION}
            filas.append([ETIQ[w], f"{d} a {h}", cobv.get(w, "sin dato"), len(sel)] + [c[e] for e in ESTADOS_REUNION])
        L += [f"### {reun} (calendario del CRM)", ""] + tabla_md(["Ventana", "Fechas", "Cobertura del calendario", "Total"] + ESTADOS_REUNION, filas) + [""]
    if N:
        L += bloque_calendario(D, N)
    # detalle 7 días
    d7, h7 = (x.isoformat() for x in D.vent["ult7"])
    sel = [x for x in D.reuniones if d7 <= (x["fecha"] or "") <= h7]
    L += ["", f"### Detalle de las reuniones de los últimos 7 días ({d7} a {h7})", ""]
    filas = []
    for x in sel:
        fi = D.fichas.get(x["lead_id"], {})
        filas.append([x["lead_id"], x["reunion"], x["fecha"], x["hora"] or "sin dato", x["estado"], fi.get("closer") or x["closer"] or "sin responsable",
                      etiqueta_etapa(D, fi.get("etapa_key")) if fi.get("etapa_key") else "sin dato",
                      {True: "sí", False: "no", None: "sin dato"}.get(fi.get("calificado"), "sin dato"), fi.get("origen") or "sin dato"])
    L += tabla_md(["Lead", "Reunión", "Fecha", "Hora", "Estado", "Responsable", "Etapa actual del lead", "Calificado", "Origen"], filas)
    cnt = {e: len([x for x in sel if x["estado"] == e]) for e in ESTADOS_REUNION}
    L += ["", "Resumen: " + ", ".join(f"{e}: {c}" for e, c in cnt.items()) + f" (total {len(sel)}).",
          "Leer así: «Sin marcar» = la reunión ya pasó y nadie cargó si el prospecto asistió; no se puede afirmar que no vino. "
          "«No vino» solo cuando alguien lo marcó."]
    # reprogramaciones
    rep_ids = [l for l in D.pipeline if l.get("etapa") == "Reprogramar"]
    L += ["", f"### Reprogramaciones y cancelaciones", "",
          f"- **Canceladas** según el calendario del CRM: {len([x for x in D.reuniones if x['estado'] == 'Cancelada'])} (la consulta de canceladas devolvió "
          f"{'0 registros' if D.estado.get('llamadas_canceladas', {}).get('ok') else 'error'}). Cero registrado no prueba que no hubo cancelaciones en Cal.com: MaKo solo ve lo que Cal.com le informa.",
          f"- **Reprogramaciones**: MaKo no guarda un evento de reprogramación; al reagendar se pisa la fecha. Como indicio se muestran los leads hoy en la etapa «Reprogramar»: "
          f"{len(rep_ids)} {[l['id'] for l in rep_ids][:20]} (es una **inferencia por etapa**, no un conteo de eventos)."]
    # próximas
    L += ["", "### Próximas reuniones (14 días)", ""]
    if D.prox_por_dia:
        L += ["Por día: " + "; ".join(f"{x['fecha']}: {x['reuniones']}" for x in D.prox_por_dia if x.get('reuniones')) + (" (resto de los días: 0 en el CRM)." if any(not x.get('reuniones') for x in D.prox_por_dia) else "."), ""]
    filas = []
    for x in D.proximas:
        fi = D.fichas.get(x["lead_id"], {})
        tipo, cal_ = calidad_atribucion(fi)
        ha = hora_art(x["hora_utc"])
        filas.append([x["lead_id"], x["reunion"], ha[0] if ha else x["fecha"], ha[1] if ha else "sin dato", x["estado"], x["madurez"] or "sin dato",
                      x["vsl_estado"] or "sin dato", x["origen"] or "sin dato", fi.get("anuncio_id") or "sin anuncio", fi.get("closer") or "sin responsable"])
    L += tabla_md(["Lead", "Reunión", "Fecha (Argentina)", "Hora (Argentina)", "Estado", "Madurez", "Vio el VSL", "Origen", "Anuncio (id)", "Responsable"], filas) if filas else ["Sin reuniones próximas en el CRM."]
    L += ["", "Horario: la hora que informa MaKo para las próximas reuniones es UTC; acá se muestra en hora Argentina (UTC−3) y el valor UTC original se conserva en `reuniones-*.csv` "
          "(`hora_original_utc`). La fecha de cada reunión del calendario es la del negocio (la API la entrega «en la zona del negocio»), por eso agrupar reuniones por día no mueve ninguna "
          "entre ventanas (a diferencia de la fecha de alta de los leads, que sí llega en UTC)."]
    return L


# ---------------------------------------------------------------- trazabilidad (única, sobre la capa normalizada)
def corto(x):
    x = str(x) if x is not None else ""
    return "—" if not x else ("…" + x[-6:] if len(x) > 8 else x)


def bloque_trazabilidad(D, MET, hoy):
    N = getattr(D, "norm", None)
    L = ["", "## 6.2 Trazabilidad por lead (tabla única: visitante, UTM, anuncio declarado, VSL, reserva, asistencia, calificación)", ""]
    if not N:
        return L + ["Sin capa normalizada en esta corrida."]
    L += ["Cada lead aparece una sola vez y todas las secciones leen esta misma tabla (`trazabilidad-AAAA-MM-DD.csv` tiene el detalle completo con IDs enteros). "
          "**MaKo no expone el identificador del visitante** (solo informa si hay un visitante vinculado y sus eventos), ni el Booking UID, ni distingue autoplay por lead. "
          "La atribución declarada es el anuncio que MaKo guarda en la ficha del lead (último contacto declarado); las UTM salen de las páginas vistas del historial del visitante. "
          "Una diferencia entre ambas **no se asume error**: puede ser multi-toque (el lead vio más de un anuncio) o un cambio posterior de la ficha.", ""]
    ws = [w for w in ("ult7", "ult28", "ult90") if w in D.vent]
    cols = {w: leads_ventana(N, D, w) for w in ws}
    cnt = lambda w, f: sum(1 for x in cols[w] if f(x))
    cobertura = [
        ("Leads con alta en la ventana (día Argentina)", lambda x: True),
        ("Con anuncio declarado en la ficha", lambda x: bool(x["anuncio_declarado"])),
        ("Con visitante vinculado (historial disponible)", lambda x: x["visitante_vinculado"] == "sí"),
        ("…con UTM de anuncio en los eventos leídos", lambda x: bool(x["utm_ultima_anuncio"] or x["utm_primera_anuncio"])),
        ("…con pageviews con fbclid pero sin UTM", lambda x: (x["pageviews_fbclid_sin_utm"] or 0) > 0),
        ("…con interacciones previas a la captura de datos identificadas", lambda x: (x["interacciones_previas"] or 0) > 0),
        ("…con interacciones posteriores a la captura de datos (no se usan para atribuir)", lambda x: (x["interacciones_posteriores"] or 0) > 0),
        ("…con orden previo/posterior no determinable", lambda x: x["visitante_vinculado"] == "sí" and x["interacciones_previas"] is None),
        ("…historial recortado por el límite de eventos", lambda x: str(x["historial_recortado"]).startswith("sí")),
        ("…con play registrado", lambda x: (x["plays_registrados"] or 0) > 0),
        ("Con fecha de reserva (agenda)", lambda x: bool(x["fecha_reserva"])),
        ("Con R1 con fecha", lambda x: bool(x["fecha_r1"])),
        ("R1 con asistencia marcada «asistió»", lambda x: x["asistencia_r1"] == "asistió"),
        ("Calificado = sí", lambda x: x["calificado"] == "sí"),
        ("Oferta presentada", lambda x: False),
        ("Aceptación verificable", lambda x: False),
        ("Pago registrado en MaKo (sin corroboración de Eva)", lambda x: (x["cobrado_registrado_usd"] or 0) > 0)]
    filas = [[nom] + [f"{cnt(w, f)} ({pct_txt(cnt(w, f), len(cols[w]))})" if i else len(cols[w]) for w in ws] + ["no registrado en MaKo" if "Oferta" in nom or "Aceptación" in nom else ""]
             for i, (nom, f) in enumerate(cobertura)]
    L += ["### Cobertura de cada eslabón", ""] + tabla_md(["Eslabón"] + [ETIQ[w] for w in ws] + ["Nota"], filas)
    # coincidencia
    clases = ["coincide", "difiere: multi-toque", "difiere: misma campaña", "difiere: otra campaña", "difiere: solo posterior", "sin UTM previa", "sin UTM", "sin declarado", "sin visitante"]
    L += ["", "### Declarado vs UTM (primera y última interacción OBSERVADAS dentro del historial disponible, solo previas a la captura de datos cuando se puede determinar)", ""]
    L += tabla_md(["Resultado de la comparación"] + [ETIQ[w] for w in ws],
                  [[c_] + [cnt(w, lambda x, c_=c_: x["coincidencia_clase"] == c_) for w in ws] for c_ in clases] + [["**Total**"] + [len(cols[w]) for w in ws]])
    art = {w: cnt(w, lambda x: x["coincidencia_clase"] in ("sin UTM previa", "difiere: solo posterior") and str(x["historial_recortado"]).startswith("sí")) for w in ws}
    L += ["", "Leads clasificados «sin UTM previa» o «difiere: solo posterior» **con historial recortado** (el tope de 60 eventos descarta los más antiguos, así que la UTM previa pudo quedar fuera de lo que MaKo devuelve y la clase puede ser un artefacto, no un hecho): "
          + " · ".join(f"{ETIQ[w]}: {art[w]}" for w in ws) + "."]
    L += ["", "«Primera» y «última» UTM son la primera y la última **observadas dentro del historial que MaKo devuelve** (los 60 eventos más recientes): si el historial está recortado, la primera observada no es necesariamente la primera real. "
          "Cuando hay hora de captura del lead (`dejo_sus_datos`) las interacciones se separan en previas y posteriores; **una UTM posterior a la captura nunca se toma como la adquisición** "
          "(clase «difiere: solo posterior» o «sin UTM previa»). Sin hora de captura se usa el día de alta del lead y lo que cae ese mismo día no se puede ordenar ni se usa. "
          "**La captura de datos y la reserva confirmada son momentos distintos:** la hora de captura sale de `dejo_sus_datos`; de la reserva MaKo solo informa el día (`fecha_reserva`, columna aparte) y nunca se usa como corte. "
          "*Coincide* = el anuncio declarado es el de la última UTM previa. *Multi-toque* = coincide con la primera o con una visita intermedia (el lead pasó por más de un anuncio). "
          "*Misma campaña / otra campaña* = ninguna UTM coincide con el declarado. Ninguna de estas categorías prueba que MaKo se haya equivocado."]
    disc = N["discrepancias"]
    if disc:
        L += ["", f"#### Las {len(disc)} diferencias de los últimos 90 días, caso por caso (IDs abreviados: …últimos 6 dígitos)", ""]
        L += tabla_md(["Lead", "Alta", "Declarado: campaña / anuncio", "Primera UTM: campaña / anuncio", "Última UTM: campaña / anuncio", "Anuncios distintos en UTM",
                       "Visitas", "Tipo", "Historial recortado", "Origen"],
                      [[d_["lead_id"], d_["alta_art"], f"{corto(d_['campana_declarada'])} / {corto(d_['anuncio_declarado'])}",
                        f"{corto(d_['utm_primera_campana'])} / {corto(d_['utm_primera_anuncio'])}", f"{corto(d_['utm_ultima_campana'])} / {corto(d_['utm_ultima_anuncio'])}",
                        d_["anuncios_utm_distintos"], d_["visitas"], d_["coincidencia_clase"], d_["historial_recortado"], d_["origen"] or "—"] for d_ in disc])
        tipos = {}
        for d_ in disc:
            tipos[d_["coincidencia_clase"]] = tipos.get(d_["coincidencia_clase"], 0) + 1
        rec = sum(1 for d_ in disc if str(d_["historial_recortado"]).startswith("sí"))
        L += ["", "Patrón: " + "; ".join(f"{k}: {v_}" for k, v_ in sorted(tipos.items())) + f". Con historial recortado por el tope de eventos: {rec}. "
              "Si el historial está recortado, el anuncio declarado puede figurar en eventos anteriores al tope de 60 que MaKo no devuelve: no se puede descartar. "
              "Con estos datos no se puede decir cuál de los dos anuncios «causó» el lead: se muestran ambos."]
    # tabla individual
    L += ["", "### Tabla individual (leads con alta en los últimos 90 días; IDs abreviados)", ""]
    filas = []
    for x in cols.get("ult90", []):
        filas.append([x["lead_id"], x["alta_art"], x["etapa"] or "sin dato", x["negocio"],
                      f"{x['visitante_vinculado']} ({x['visitas'] if x['visitas'] is not None else '—'} vis.)",
                      f"{corto(x['campana_declarada'])} / {corto(x['anuncio_declarado'])}",
                      f"{corto(x['utm_primera_anuncio'])}", f"{corto(x['utm_ultima_anuncio'])}", x["coincidencia_clase"],
                      x["plays_registrados"] if x["plays_registrados"] is not None else "—", fnum(x["retencion_max_pct"], "pct") if x["retencion_max_pct"] is not None else "—",
                      x["fecha_reserva"] or "—", x["asistencia_r1"], x["calificado"],
                      (f"{x['eventos_leidos']}/{x['eventos_tope']}" + (" recortado" if str(x["historial_recortado"]).startswith("sí") else "")) if x["eventos_leidos"] is not None else "—"])
    L += tabla_md(["Lead", "Alta (ART)", "Etapa", "Negocio", "Visitante vinculado", "Declarado: camp./anuncio", "UTM primera observada (anuncio)", "UTM última observada (anuncio)", "Comparación",
                   "Plays", "Retención máx.", "Reserva", "R1", "Calificado", "Eventos leídos"], filas)
    L += ["", "Visitante (id): no expuesto por MaKo para ningún lead. Booking UID: no expuesto. Autoplay por lead: no distinguible (solo hay plays y retención máxima). "
          "Oferta y aceptación: no se registran en MaKo."]
    D.cadena_norm = {w: len(cols[w]) for w in ws}
    return L


# ---------------------------------------------------------------- próximos vencimientos y clientes que requieren atención
def bloque_vencimientos(D):
    L = ["", "### Cuentas por cobrar y próximos vencimientos (por cliente)", ""]
    t = D.est_t("cobranza_cliente")
    filas = []
    for f in (t["filas"] if t else []):
        v_ = f["v"]
        if (n(v_.get("pendiente")) or 0) > 0 or (n(v_.get("proxima_monto")) or 0) > 0:
            dias = n(v_.get("dias"))
            filas.append([f["k"], fnum(n(v_.get("vendido")), "usd"), fnum(n(v_.get("cobrado_total")), "usd"), fnum(n(v_.get("pendiente")), "usd"),
                          fnum(n(v_.get("proxima_monto")), "usd"), fnum(dias), "vencido" if dias is not None and dias < 0 else "por vencer"])
    L += ["Una sola tabla por cliente (`cobranza_cliente`): saldo pendiente al corte, sin importar la ventana. Su total coincide con el saldo pendiente de la tabla anterior.", ""]
    L += tabla_md(["Cliente", "Vendido", "Cobrado total", "Pendiente", "Próxima cuota", "Días al vencimiento", "Estado"], filas) if filas else ["Sin vencimientos registrados en MaKo."]
    if t:
        L += ["", f"Suma de «Pendiente» de esta tabla: USD {fnum(sum(n(f['v'].get('pendiente')) or 0 for f in t['filas']), 'usd')}."]
    cp = D.est_json("cobros_pendientes") or {}
    L += ["", f"Pasarelas: {cp.get('nota') or 'sin dato'} Los cobros en efectivo, transferencia o fuera de Stripe/Mercado Pago no pasan por MaKo: **pendiente de Eva**."]
    return L


# ---------------------------------------------------------------- alertas clasificadas por evidencia
EVID = {
    "A": "A · Hecho registrado en MaKo (conteo o dato directo, base suficiente)",
    "B": "B · Tendencia sobre 28 días con base suficiente (una fuente, recalculada)",
    "C": "C · Ventana corta o base chica: solo observación",
    "D": "D · Inconsistencia entre fuentes o dato provisional",
}


def lista_alertas(D, MET, hoy, correcciones):
    A_ = []
    S_ = serie_dia(D)
    prov = dia_provisorio(S_)
    if prov:
        A_.append(["Calidad de datos", f"El día {prov} de Meta figura sin gasto ni impresiones: dato provisional", EVID["D"], "Dashboard meta por día",
                   "Releer mañana; ver si el día aparece como «RECALCULADO» en la conciliación del bloque 1.1"])
    for it in (getattr(D, "validacion", {}) or {}).get("cons", []):
        if it[2] in ("REVISAR", "NO CONCILIADO", "ALERTA"):
            A_.append(["Inconsistencia", it[0][:230], EVID["D"], "bloque 1", it[1][:160]])
    if correcciones and correcciones.get("estado") == "ok" and correcciones["dif"]:
        for r in correcciones["dif"][:10]:
            A_.append(["Corrección retroactiva", f"{r[0]}: el reporte anterior decía {r[1]} y hoy MaKo devuelve {r[2]} para {r[3]}", EVID["D"], "comparación con el reporte anterior", "Confirmar si MaKo reprocesó el día"])
    # cambios (reutiliza el ranking del bloque 9)
    for fila in getattr(D, "top5", []):
        A_.append(["Cambio", f"{fila[0]} ({fila[1]}): {fila[3]} → {fila[2]} ({fila[4]})", EVID["B"] if fila[1] == "28 días" else EVID["C"], "MaKo, recalculado",
                   "Mirar si se sostiene en los próximos reportes; no decide presupuesto por sí solo"])
    fl = banderas_pipeline(D, hoy)
    sm = rep(D, "ult28", "t", "j1_sin_marcar")
    if sm:
        A_.append(["Reuniones", f"{fnum(sm)} R1 de los últimos 28 días sin asistencia marcada", EVID["A"], "metricas_negocio y calendario CRM",
                   "Marcar asistencia en el CRM (responsable del equipo comercial)"])
    if fl["r1_vencida"]:
        A_.append(["Oportunidades", f"{len(fl['r1_vencida'])} leads abiertos con R1 pasada sin asistencia marcada: {fl['r1_vencida'][:12]}", EVID["A"], "ficha de lead", "Marcar asistencia"])
    if fl["sin_resp"]:
        A_.append(["Oportunidades", f"{len(fl['sin_resp'])} leads abiertos sin responsable: {fl['sin_resp'][:12]}", EVID["A"], "listado de leads", "Asignar closer/setter"])
    if fl["ganados"]:
        A_.append(["Oportunidades", f"{len(fl['ganados'])} leads en etapa «Calificado» (podían pagar, no cerraron); {n_etapa(D, 'Cerrados')} en etapa «Cerrados»",
                   EVID["D"], "listado de leads, etapas del funnel", "Informativo: venta cerrada = al menos un pago"])
    prox = [x for x in D.proximas if x.get("estado") == "abierto"]
    if prox:
        A_.append(["Reuniones próximas", f"{len(prox)} reuniones en los próximos 14 días: {[x['lead_id'] for x in prox][:8]}", EVID["A"], "reuniones_proximas", "Informativo"])
    # cobros y clientes
    t = D.est_t("cobranza_cliente")
    for f in (t["filas"] if t else []):
        if (n(f["v"].get("pendiente")) or 0) > 0:
            dias = n(f["v"].get("dias"))
            A_.append(["Cobros", f"{f['k']}: pendiente USD {fnum(n(f['v'].get('pendiente')), 'usd')}" + (f", {abs(int(dias))} días vencido" if dias is not None and dias < 0 else ""),
                       EVID["A"], "cobranza", "Eva: confirmar si ya se cobró fuera de MaKo"])
    tc = D.est_t("cartera_contacto")
    if tc:
        viejos = sum((n(f["v"].get("clientes")) or 0) for f in tc["filas"] if f["k"] in ("Más de 30 días", "Nunca"))
        if viejos:
            A_.append(["Clientes", f"{fnum(viejos)} clientes activos sin contacto registrado hace más de 30 días o nunca", EVID["A"], "cartera",
                       "Responsable de entrega: registrar contactos o confirmar que se hacen fuera de MaKo"])
    ag = D.est_t("agencia_cliente")
    if ag:
        sin_cal = [f["k"] for f in ag["filas"] if n(f["v"].get("clientes")) and not n(f["v"].get("calificados"))]
        if sin_cal:
            A_.append(["Clientes", f"{len(sin_cal)} clientes activos sin leads calificados en el período de la cartera", EVID["C"], "cartera_agencia", "Revisar con entrega; puede ser definición de «calificado»"])
    pg = p2p_gasto(D, "ult28")
    if pg:
        A_.append(["Separación de negocios", f"USD {fnum(pg, 'usd')} de campañas P2P en la misma cuenta publicitaria (excluidos de CI)", EVID["A"], "Dashboard meta por campaña", "Mantener excluidos; avisar si cambia el nombre de las campañas"])
    return A_


def bloque_alertas_clasificadas(D, MET, hoy, correcciones):
    L = ["", "### Alertas clasificadas por evidencia", "",
         "Ninguna alerta recomienda cambiar presupuestos, campañas ni procesos: con una semana o un día de datos solo se describe lo observado.", ""]
    for k, v_ in EVID.items():
        L.append(f"- **{v_}**")
    L.append("")
    A_ = lista_alertas(D, MET, hoy, correcciones)
    D.alertas = A_
    L += tabla_md(["Área", "Alerta", "Evidencia", "Fuente", "Qué verificar"], A_)
    return L


# ---------------------------------------------------------------- faltantes ampliados
GAPS6 = [
    ("Checklist de métricas del analista de crecimiento", "—", "El archivo adjunto no llegó a esta sesión", "No recibido (no es una limitación de MaKo)", "JuanFran",
     "Reenviar el checklist en el chat; se cruza fila por fila contra MaKo y se agrega al reporte"),
    ("Egresos, comisiones, equipo, software, edición, devoluciones, margen y beneficio neto, CAC completo, ARS/tipo de cambio, movimientos entre socios",
     "Dashboard revenue/pagos/cobranza/suscripciones, ingresos, cobros", "MaKo solo conoce ingresos registrados y el gasto de Meta", "MaKo no lo registra", "Eva",
     "Eva comparte una planilla diaria o semanal de egresos y cobros reales; se agrega como fuente y se calcula margen y CAC completo"),
    ("Ventas reales fuera del CRM, renovaciones, mantenimiento, upsells", "Dashboard revenue/pagos/suscripciones, listado de leads", "Los cierres reales no están cargados como cobros ni como monto de cierre",
     "MaKo no lo registra (hoy)", "Eva / JuanFran", "Cargar monto de cierre y cobros en MaKo, o compartir el registro real de ventas"),
    ("Outbound, referidos y orgánico (contactos, respuestas, agendas, cierres, costos)", "Dashboard leads por origen (solo Landing y Cal.com). WhatsApp NO se consultó por regla", "Esos canales viven en WhatsApp y herramientas externas",
     "Fuera del alcance acordado", "Joan", "Joan define el registro diario (planilla o campo de origen en el CRM) y se agrega al reporte"),
    ("Orgánico de Instagram", "Integraciones (Instagram conectada vía Zernio)", "`ver_rendimiento_redes` consulta Instagram en vivo con costo externo y no está en la lista cerrada del extractor",
     "Limitación de acceso (decisión pendiente)", "JuanFran decide", "Autorizar esa lectura y se agrega a la lista cerrada"),
    ("Booking UID de Cal.com y vínculo reserva ↔ anuncio", "Ficha de lead, listado de leads, calendario CRM, eventos de agenda", "Ninguna lectura expone el identificador de la reserva; los eventos AGENDA de Meta no traen UID",
     "MaKo no lo expone", "Joan / MaKo", "Pedir a MaKo exponer `booking_uid` en la ficha del lead, o exportar las reservas de Cal.com a Drive"),
    ("Visitante (identificador) ligado a cada lead", "Dashboard visitas/clics/scroll/vsl", "Las visitas son agregadas y anónimas; no hay un id de visitante en el lead", "MaKo no lo expone", "MaKo",
     "Pedir a MaKo guardar el id de visitante (cookie del snippet) en el lead al enviar el formulario"),
    ("Reprogramaciones (eventos) y cancelaciones completas", "Calendario CRM pasadas/canceladas/próximas, crm_cambios", "MaKo pisa la fecha de reunión al reagendar y `crm_cambios` no incluye cambios de fecha de reunión; las canceladas devolvieron 0",
     "MaKo no lo registra", "MaKo / Joan", "Registrar cancelaciones y reagendas desde Cal.com (webhook o export) en MaKo o en una planilla"),
    ("Oferta presentada, aceptación, objeciones, próximo paso estructurado, segmento (agentes/dueños/brokers/proyectos)", "Ficha de lead, hitos del lead, listado de leads", "No existen como campos del CRM",
     "MaKo no lo registra", "Closers / Joan", "Crear campos o etapas en el CRM y cargarlos tras cada llamada"),
    ("Valor potencial por oportunidad", "Ficha de lead, listado de leads, `crm_cambios`", "`crm_cambios` muestra que existe «Ingreso estimado», pero la ficha y el listado no lo devuelven", "Limitación de acceso de la API",
     "MaKo", "Pedir a MaKo exponer `ingreso_estimado` en la ficha del lead"),
    ("Alcance único por campaña", "Dashboard meta/audiencia, rendimiento de anuncios", "MaKo no guarda alcance único; por anuncio se estima con impresiones ÷ frecuencia", "MaKo no lo registra", "MaKo",
     "Pedir a MaKo guardar alcance diario por campaña o leerlo de la API de Meta"),
    ("Nombres reales de vendedores y clientes", "Dashboard leads por closer, cartera, cartera_agencia", "Por HTTP la API anonimiza personas («Closer 1», «Cliente N»)", "Limitación de acceso (decisión de MaKo)", "JuanFran",
     "Pasar el mapa de nombres para traducirlo en el reporte, o pedir a MaKo un token con nombres"),
    ("Entrega: tiempo pago→activación, campañas activas/pausadas por cliente, tasaciones, captaciones y ventas del cliente, renovaciones", "Dashboard cartera, entrega, cartera_agencia",
     "La cartera solo trae estado, contactos, consultas y calificados", "MaKo no lo registra", "Responsable de entrega", "Definir un registro por cliente (planilla o campos en MaKo)"),
    ("Qué significa exactamente la etapa «Cerrados» (sin pago registrado no se toma como venta)", "etapas del funnel, listado de leads", "Puede contener oportunidades abiertas", "Definición pendiente",
     "JuanFran / Joan", "Confirmar qué representa; la venta cerrada ya está definida como al menos un pago"),
    ("Conciliar los clientes de la cartera (todos de Código Inmobiliario) contra los registros de entrega", "cartera, entrega", "Nombres anonimizados; no hay clave común", "Limitación de acceso", "Joan", "Pasar la equivalencia cliente ↔ registro de entrega"),
]


def bloque_faltantes(D):
    L = ["", "## G. Datos pendientes de incorporar", ""]
    L += tabla_md(["Qué falta", "Fuentes consultadas", "Por qué no se pudo obtener", "¿MaKo no lo registra o es limitación de acceso?", "Quién puede aportarlo", "Cómo incorporarlo de forma permanente"],
                  [list(g) for g in GAPS6])
    return L


def bloque_pendientes(D):
    """Matriz de pendientes: resuelto / parcial / bloqueado por acceso / pendiente de datos externos."""
    M_ = getattr(D, "pendientes", None) or []
    L = ["", "## H. Pendientes técnicos y correcciones (matriz de estado)", "",
         "Estados: **resuelto** (recuperado o conciliado con los datos de esta corrida) · **parcial** (se recuperó una parte) · "
         "**bloqueado por acceso** (la operación es externa, de lectura en vivo, y no está autorizada, o no existe en la API) · "
         "**pendiente de datos externos** (lo tiene Eva, Joan, Cal.com o Meta Ads Manager y MaKo no lo guarda). "
         "No se modificó ninguna configuración ni se ejecutó ningún evento de prueba.", ""]
    res = PEND.resumen(M_)
    L += ["Resumen: " + " · ".join(f"{k}: {v_}" for k, v_ in res.items()) + ".", ""]
    nom = {"corr": "Correcciones de la revisión", "tec": "Pendientes técnicos", "vsl": "VSL, landing y píxel", "cierre": "Cierre técnico V4"}
    for ar in ("corr", "tec", "vsl", "cierre"):
        xs = [x for x in M_ if x["area"] == ar]
        if xs:
            L += [f"### {nom[ar]}", ""] + tabla_md(["Ítem", "Estado", "Evidencia", "Operación / fuente", "Quién"], [[x["item"], x["estado"], x["evidencia"], x["operacion"], x["responsable"]] for x in xs]) + [""]
    L += ["**Operaciones externas que NO se llamaron** (requieren autorización expresa de JuanFran; leen Meta en vivo o pueden disparar eventos): " +
          "; ".join(f"`{k}` ({v_})" for k, v_ in PEND.OPS_EXTERNAS_NO_LLAMADAS.items()) + "."]
    nc = nj = None
    if "ult90" in getattr(D, "vent", {}):
        try:
            ads = [a for a in anuncios_unidos(D, "ult90") if a["neg"] == V4.CI and (a["gasto"] or 0) > 0]
            nc, nj = len({a["campana_id"] for a in ads}), len({(a["campana_id"], a["conjunto"]) for a in ads})
        except Exception:
            nc = nj = None
    filas_m, total_m, no_pedidas = PEND.lista_accesos_meta(nc, nj)
    L += ["", "### Lectura en vivo de Meta pendiente de autorización (lista exacta; nada se ejecutó)", "",
          "Solo lecturas de clase «externo». Costo en dinero: no informado por MaKo (el OpenAPI no declara precio); consumen cuota de lectura de la API de Meta. Ninguna modifica campañas, presupuestos, públicos ni píxeles.", ""]
    L += tabla_md(["Operación", "Método y ruta", "Para qué", "Consultas", "Cierra"], [[f"`{x['operacion']}`", f"{x['metodo']} {x['ruta']}", x["para_que"], x["consultas"], x["cierra"]] for x in filas_m])
    L += ["", f"Total: **{total_m if total_m is not None else 'sin conteo'} consultas** (6 fijas + {nc if nc is not None else 'N'} campañas + 2 × {nj if nj is not None else 'M'} conjuntos de CI con gasto en 90 días), una sola vez por autorización. "
          "Operaciones que **no** se piden porque pueden disparar eventos o enviar algo, aunque sean GET: " + ", ".join(f"`{x['operacion']}`" for x in no_pedidas) + ". Detalle en `docs/11_accesos_meta_pendientes.md`."]
    return L


def bloque_indice():
    return ["", "## Estructura del reporte", "",
            "| Entregable | Dónde está |", "|---|---|",
            "| A. Resumen ejecutivo | Sección A |",
            "| B. Reporte por departamento | Marketing: 3 y 4 · Comercial: 5, 5.1 y 6, 6.1 y 6.2 · Finanzas: 7 · Entrega y clientes: 8 · Calidad de datos: 1 (1.1 a 1.4) |",
            "| C. Comparaciones temporales | Sección 2 (y por anuncio en 3) |",
            "| D. Desglose individual | Anuncios (3), reuniones (5.1), oportunidades (6), trazabilidad por lead (6.2), clientes y vencimientos (7 y 8) |",
            "| E. Alertas e inconsistencias | Sección 9 y 1 |",
            "| F. Datos pendientes | Secciones G y H (matriz de estado) |",
            "| G. Datos numéricos | `datos.csv`, `kpi.csv` y `datos.json` |"]


# ---------------------------------------------------------------- JSON
def exportar_json(D, MET, hoy, ahora, S_):
    dumpm = {k: {w: {"valor": v_[0], "numerador": v_[1], "denominador": v_[2]} for w, v_ in d.items()} for k, d in MET.items()}
    return {
        "version": VERSION, "generado": ahora.isoformat(), "hoy": hoy.isoformat(), "zona": "America/Argentina/Buenos_Aires",
        "ventanas": {k: [str(x) for x in v_] for k, v_ in D.vent.items()},
        "metricas": dumpm, "serie_diaria_meta": S_,
        "reuniones": D.reuniones, "proximas_reuniones": D.proximas,
        "oportunidades": D.pipeline, "fichas": {str(k): v_ for k, v_ in D.fichas.items()},
        "alertas": [{"area": a[0], "alerta": a[1], "evidencia": a[2], "fuente": a[3], "verificar": a[4]} for a in getattr(D, "alertas", [])],
        "faltantes": [dict(zip(("dato", "fuentes", "motivo", "tipo", "quien", "como"), g)) for g in GAPS6],
        "cobertura": D.cov.entradas, "conciliacion_leads": getattr(D, "conciliacion_leads", {}),
        "oportunidades_todas_las_bandas": getattr(D, "opor", []), "cohortes_alta": getattr(D, "cohortes", []),
        "landing_vsl": getattr(D, "landing", {}), "normalizado": {k: v_ for k, v_ in (getattr(D, "norm", None) or {}).items()},
        "metricas_rechazadas": [list(x) for x in getattr(D, "rechazos", [])], "pendientes": getattr(D, "pendientes", []),
        "tecnico": getattr(D, "tecnico", None),
        "tracking_derivado": {str(k): v_ for k, v_ in (getattr(D, "tracking", {}) or {}).items()},
        "clasificacion": {"confirmado_por": CL.confirmado_por, "campanas_sin_regla": CL.sin_regla},
    }


# ----------------------------------------------------------------------------- CSV y correcciones
# Columnas de MaKo cuyo nombre sugiere «cierre» pero cuentan la etapa «Calificado» (clave interna `ganado`): no son ventas.
RENOMBRE_COL = {"cierres": "etapa_calificado_no_es_venta", "ganados": "etapa_calificado_no_es_venta"}


def claves_unicas(filas):
    """-> [(clave, fila)]: si un nombre se repite dentro de la misma tabla (anuncios distintos con el mismo nombre), la 2.ª aparición y siguientes
    llevan el sufijo « [#n]» (la primera conserva su clave). Así la clave (ventana, fuente, tipo, clave, métrica) es única en el CSV completo."""
    visto, out = {}, []
    for f in filas:
        n = visto.get(f["k"], 0) + 1
        visto[f["k"]] = n
        out.append((f["k"] if n == 1 else f"{f['k']} [#{n}]", f))
    return out


def duplicados_resueltos(D):
    """Nombres repetidos dentro de una misma tabla: [{ventana, fuente, nombre, apariciones, campanas}] (para calidad-datos y el informe)."""
    res = []
    for w, ops in D.w.items():
        for sid, t in ops.items():
            if isinstance(t, dict) and t.get("ok") and "cols" in t:
                c = {}
                for f in t["filas"]:
                    c.setdefault(f["k"], []).append(f.get("campana_id"))
                res += [{"ventana": w, "fuente": sid, "nombre": k, "apariciones": len(v), "campana_ids": v} for k, v in c.items() if len(v) > 1]
    return res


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
                    rows.append([w, sid, "total", "(total)", RENOMBRE_COL.get(c, c), "" if vv is None else vv, "", ""])
                for k_, f in claves_unicas(t["filas"]):
                    for c, vv in f["v"].items():
                        rows.append([w, sid, "fila", k_, RENOMBRE_COL.get(c, c), "" if vv is None else vv, "", ""])
    for sid, t in D.estado.items():
        if isinstance(t, dict) and t.get("ok") and "cols" in t:
            for k_, f in claves_unicas(t["filas"]):
                for c, vv in f["v"].items():
                    rows.append(["estado", sid, "fila", k_, RENOMBRE_COL.get(c, c), "" if vv is None else vv, "", ""])
    for iso, x in sorted(serie_dia(D).items()):
        for kk, vv in x.items():
            rows.append(["serie", "serie_dia", "fila", iso, kk, "" if vv is None else vv, "", ""])
    for x in D.reuniones:
        rows.append(["estado", "reunion", "fila", f"{x['lead_id']}|{x['reunion']}|{x['fecha']}", "estado", x["estado"], "", ""])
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
VERSION = "4.0-cierre"


def bloque_historico(D):
    H = getattr(D, "historia", None) or {}
    L = ["", "### 1.1.1 Histórico diario: comparación contra el último reporte válido", ""]
    if not H or H.get("estado") == "desactivado":
        return L + ["Comparación desactivada (`--previo ninguno`)."]
    if H.get("estado") == "sin_previo":
        L += [f"**Sin reporte anterior válido:** {H['mensaje']}. Corridas con hasta {H.get('candidatos', 0)} archivos candidatos. Hoy se genera la primera línea base."]
        return L + _desc_hist(H)
    e = H["elegido"]
    L += [f"Reporte anterior usado: **{e['nombre']}** (corte {e['corte']}, extractor {e.get('extractor') or 'sin manifiesto (reporte anterior a V4)'}; selección {H['modo']}). "
          "Se busca solo el último reporte **válido** (con las fechas de sus ventanas y métricas completas) anterior al corte de hoy; no hace falta pasar `--previo`.", ""]
    if len(H["versiones"]) > 1:
        L += [f"Versiones conservadas de ese mismo corte ({len(H['versiones'])}; ninguna se sobrescribió): " + "; ".join(f"{v['nombre']} (extractor {v.get('extractor') or 'sin dato'})" for v in H["versiones"]) + ".", ""]
    if H.get("version_archivada"):
        L += [f"Hoy ya existían salidas de este corte: la versión anterior se conservó en `{Path(H['version_archivada']).relative_to(AQUI)}`.", ""]
    if H["estado"] != "ok":
        return L + [f"**No comparable:** {H['mensaje']}."] + _desc_hist(H)
    c = H["comparacion"]
    L += [f"**Se comparan solo valores que miden las mismas fechas.** Ventanas con idéntico desde/hasta: {len(c['pares_de_ventanas'])} "
          f"({', '.join(f'{p_['anterior']}→{p_['hoy']}' for p_ in c['pares_de_ventanas']) or 'ninguna'}); métricas comparadas: {c['comparadas']}, idénticas: {c['identicas']}, "
          f"con diferencia: {len(c['diferencias'])}. Serie diaria: {c['serie']['comparadas']} valores día×campo comparados, {c['serie']['identicas']} idénticos, {len(c['serie']['diferencias'])} con diferencia.", ""]
    por_clase = Counter(x["clase"] for x in c["diferencias"])
    L += ["Clasificación de las diferencias (no se mezclan): «corrección de la fuente» = misma fecha y misma definición con otro valor; «actualización esperable» = cohorte que madura o dato que se carga después; "
          "«no comparable» = cambió la definición o la versión del extractor (no es una corrección del pasado).", ""]
    L += tabla_md(["Clase", "Cantidad"], [[k, v_] for k, v_ in sorted(por_clase.items())] or [["sin diferencias", 0]])
    if c["diferencias"]:
        L += [""] + tabla_md(["Métrica", "Fechas", "Antes", "Ahora", "Clase"], [[x["metrica"], f"{x['desde']} a {x['hasta']}", fnum(x["antes"]), fnum(x["ahora"]), x["clase"]] for x in c["diferencias"][:25]])
        if len(c["diferencias"]) > 25:
            L += ["", f"({len(c['diferencias']) - 25} diferencias más en `historico-*.json`.)"]
    if c["serie"]["diferencias"]:
        L += ["", "Días de la serie que la fuente corrigió desde el reporte anterior:", ""]
        L += tabla_md(["Día", "Campo", "Antes", "Ahora", "Clase"], [[x["dia"], x["campo"], fnum(x["antes"]), fnum(x["ahora"]), x["clase"]] for x in c["serie"]["diferencias"][:25]])
    if c["serie"].get("sin_serie_previa"):
        L += ["", "El reporte anterior no trae serie diaria (formato anterior): no hay días que comparar uno a uno; todo lo posterior a su corte es información nueva, no una corrección."]
    if c["serie"]["dias_nuevos"]:
        L += ["", f"Días nuevos desde el reporte anterior (**no son correcciones**, es información que antes no existía): {len(c['serie']['dias_nuevos'])} "
              f"({c['serie']['dias_nuevos'][0]} a {c['serie']['dias_nuevos'][-1]})."]
    if c["no_comparables"]:
        tipos = Counter(x["tipo"] for x in c["no_comparables"])
        L += ["", "Métricas sin comparar por cambio de definición o de versión (no son correcciones del pasado): " + "; ".join(f"{k}: {v_}" for k, v_ in sorted(tipos.items())) + "."]
    return L + _desc_hist(H)


def _desc_hist(H):
    d = H.get("descartados") or []
    if not d:
        return []
    return ["", f"Archivos vistos y no usados como anterior ({len(d)}): " + "; ".join(f"{Path(x['ruta']).parent.name}/{x['nombre']} ({x['motivo']})" for x in d[:8]) + ("…" if len(d) > 8 else "") + "."]


def bloque_cobertura(D):
    reg = getattr(D, "registro", []) or []
    dash = [x for x in reg if x["tipo"] == "dash"]
    ops = [x for x in reg if x["tipo"] == "op"]
    err = [x for x in reg if not x.get("ok")]
    trunc = [x for x in dash if (x.get("fuera") or 0) > 0 and x["etq"] not in superadas(D)]
    r = D.cov.resumen()
    L = ["", "### 1.2 Cobertura de la extracción (qué se pidió, qué volvió, qué quedó afuera)", "",
         f"- Consultas realizadas: **{len(reg)}** (Dashboard {len(dash)} · operaciones {len(ops)}). Con error: **{len(err)}**. "
         f"Dashboard con filas fuera del límite de {LIMITE_DASH} (sin recuperar): **{len(trunc)}**.",
         "- La API del Dashboard **no tiene paginación**: el tope es 50 filas por consulta. Para recuperar el detalle se parte la consulta por campaña "
         "(y por conjunto si hace falta) con el filtro `filtros`, y se verifica que la suma de las partes dé el total. Una cantidad de consultas exitosas "
         "no prueba que la extracción esté completa: se mide por filas esperadas vs recuperadas.",
         f"- Verificaciones de completitud: {r['entradas']} (completas {r['completas']} · truncadas {r['truncadas']} · no coinciden {r['no_coinciden']} · con errores {r['con_errores']})."]
    sumas = [e for e in D.cov.entradas if "suma de campañas" in e["consulta"]]
    if sumas:
        L += ["", "Anuncios y conjuntos de Meta recuperados por partición (suma de campañas vs total de la cuenta):", ""]
        L += tabla_md(["Consulta", "Ventana", "Filas", "Duplicadas", "Estado", "Nota"],
                      [[e["consulta"].split(" · ")[0], ETIQ.get(e["ventana"], e["ventana"]), e["recuperadas"], e["duplicadas"], e["estado"], e["nota"]] for e in sumas])
    malas = [e for e in D.cov.entradas if e["estado"] not in ("completa",) and "suma de campañas" not in e["consulta"]]
    if malas:
        L += ["", "Verificaciones que NO quedaron completas:", ""]
        L += tabla_md(["Consulta", "Ventana", "Esperado", "Recuperadas", "Únicas", "Excluidas", "Truncadas", "Errores", "Estado", "Nota"],
                      [[e["consulta"], e["ventana"], fnum(e["esperado"]) if e["esperado"] is not None else "—", e["recuperadas"], e["unicas"], e["excluidas"],
                        e["truncadas"], e["errores"], e["estado"], e["nota"]] for e in malas])
    if trunc:
        L += ["", "Consultas del Dashboard truncadas que **todavía no se recuperan** (el total es correcto; el detalle por fila está incompleto):", ""]
        L += tabla_md(["Consulta", "Desde", "Hasta", "Filas", "Fuera"], [[x["etq"], x["desde"], x["hasta"], x["filas"], x["fuera"]] for x in trunc])
    if err:
        L += ["", "Consultas con error:", ""] + tabla_md(["Consulta", "Estado HTTP", "Error"], [[x.get("etq") or x.get("op"), x.get("status"), x.get("error") or ""] for x in err])
    return L


def pct_txt(a, b):
    v_ = div(a, b, 100)
    return fnum(v_, "pct") if v_ is not None else ("no calculable (den. 0)" if n(a) is not None and b == 0 else "sin dato")


def bloque_landing_v4(D):
    L = ["", "### 4.1 Auditoría de medición de landing y VSL (V4)", ""]
    # clasificación de páginas del píxel
    t = D.t("ult28", "visitas_pagina")
    if t:
        L += ["**Páginas del píxel (28 días) y su clase.** La clase sale de las reglas de `clasificacion_negocio.json`; «gracias» nunca cuenta como visitante elegible; «prueba» = vista previa; «desconocido» = sin regla.", ""]
        L += tabla_md(["Página", "Clase", "Visitas", "Visitantes únicos"], [[f["k"], CL.pagina(f["k"]), fnum(n(f["v"].get("visitas"))), fnum(n(f["v"].get("visitantes")))] for f in t["filas"][:12]])
        if t.get("fuera"):
            L += ["", f"({t['fuera']} páginas más fuera del límite de {LIMITE_DASH}: no se recuperan; los totales por clase de arriba son parciales)"]
    A = getattr(D, "landing", {}) or {}
    if not A.get("disponible"):
        return L + ["", "No se pudo auditar el VSL: " + "; ".join(A.get("notas") or ["sin datos"])]
    decl = (A.get("landings_declaradas") or {}).get("landings") or []
    vids = A.get("videos_nombrados") or {}
    cam = A.get("cambios_landing") or {}
    comp = A.get("comportamiento") or {}
    px = D.est_json("estado_pixel") or {}
    L += ["", f"**Landings declaradas en MaKo:** {', '.join(x.get('url', '') + (' (gracias)' if x.get('gracias') else '') for x in decl) or 'sin dato'}; "
          f"productos asignados: {sum(len(x.get('productos') or []) for x in decl)}. "
          f"**VSL declarado:** id `{(vids.get('vsl') or {}).get('id')}` (nombre «{(vids.get('vsl') or {}).get('nombre')}»). "
          f"**Píxel:** versión instalada {px.get('version_instalada')} vs vigente {px.get('version_actual')}. "
          f"**Piezas de la landing** (última lectura buena {str(cam.get('ultima_lectura_buena'))[:10]}): {', '.join(cam.get('piezas_en_palabras') or []) or 'sin dato'}."]
    if comp:
        L += ["", f"**Comportamiento medido hoy sobre toda la historia del píxel** (no se puede cortar por fecha): {fnum(n(comp.get('visitas')))} visitas · "
              f"{fnum(n(comp.get('visitantes_unicos')))} visitantes únicos · dieron play ellos {fnum(n(comp.get('dieron_play')))} · "
              f"**solo autoplay (no cuentan como play) {fnum(n(comp.get('solo_autoplay')))}** · llegaron al 50% {fnum(n(comp.get('llegaron_al_50')))} · "
              f"al final {fnum(n(comp.get('llegaron_al_final')))} · con llamada agendada {fnum(n(comp.get('agendaron')))} (sin verificar el orden)."]
    segs = A.get("segmentos") or []
    if segs:
        L += ["", "**Video del VSL por tramo de fechas** (cada tramo = primer a último día con plays de ese video; los tramos pueden compartir un día). "
              "«Iniciaron (todos)» incluye autoplay; «Iniciaron por play propio» no. Las tasas dividen por visitantes únicos de la landing CI en el mismo tramo.", ""]
        filas = []
        for sg in segs:
            td, dp = sg.get("todos") or {}, sg.get("dieron_play") or {}
            filas.append([sg["video"][:46], sg.get("video_id"), f"{sg['desde']} a {sg['hasta']}", sg["dias"], fnum(sg.get("duracion_s"), "d1"),
                          fnum(sg.get("visitas")), fnum(sg.get("visitantes")), fnum(n(td.get("arrancaron"))), fnum(n(dp.get("arrancaron"))),
                          pct_txt(n(td.get("arrancaron")) - n(dp.get("arrancaron")) if n(td.get("arrancaron")) is not None and n(dp.get("arrancaron")) is not None else None, td.get("arrancaron")),
                          pct_txt(td.get("arrancaron"), sg.get("visitantes")), pct_txt(dp.get("arrancaron"), sg.get("visitantes"))])
        L += tabla_md(["Video", "ID", "Tramo", "Días", "Duración (s)", "Visitas CI", "Visitantes CI", "Iniciaron (todos)", "Iniciaron por play propio",
                       "% de inicios que fueron autoplay", "Inicios ÷ visitantes", "Play propio ÷ visitantes"], filas)
        L += ["", "Retención por tramo (porcentaje de personas con avance medido que llegó a cada punto del video). Por porcentaje NO es comparable entre videos de distinta duración; "
              "por minuto absoluto sí:", ""]
        filas = []
        for sg in segs:
            for tipo, et in (("todos", "todos (con autoplay)"), ("dieron_play", "solo play propio")):
                x = sg.get(tipo) or {}
                filas.append([sg["video"][:40], et, fnum(n(x.get("medidos"))), fnum(x.get("p25"), "pct"), fnum(x.get("p50"), "pct"), fnum(x.get("p75"), "pct"),
                              fnum(x.get("p100"), "pct"), fnum(x.get("min1"), "pct"), fnum(x.get("min2"), "pct"), fnum(x.get("min3"), "pct")])
        L += tabla_md(["Video", "Población", "Medidos", "25%", "50%", "75%", "100%", "Minuto 1", "Minuto 2", "Minuto 3"], filas)
    if len(segs) >= 2:
        a, b = segs[0], segs[-1]
        L += ["", f"**Cambio de versión observado:** hasta {a['hasta']} el video con plays era «{a['video']}» ({fnum(a.get('duracion_s'), 'd1')} s); desde {b['desde']} es «{b['video']}» ({fnum(b.get('duracion_s'), 'd1')} s)."]
    L += ["", "**¿Se puede afirmar que el VSL nuevo es mejor o peor? Controles posibles con los datos de MaKo:**", ""]
    ctrl = [
        ["Cambio de versión del video", "Sí", "El ID de video con plays cambió en la fecha indicada arriba."],
        ["Duración distinta", "Sí", "Los videos duran distinto: retención por porcentaje no comparable; se muestra por minuto absoluto."],
        ["Autoplay vs play propio", "Parcial", "MaKo separa «dieron play» de «solo autoplay», pero en el comportamiento por landing no se puede cortar por fecha; "
                                              "la retención por tramo sí distingue «todos» y «play propio»."],
        ["Cambio de instrumentación del píxel", "No", "No hay registro de cuándo cambió el reproductor o el código; el píxel instalado puede ser anterior al vigente."],
        ["Problemas de carga o reproducción", "No", "MaKo no guarda eventos de carga del reproductor ni errores. Wistia (Stats API) tiene cargas y reproducciones, pero la integración de Wistia no está conectada en MaKo."],
        ["Población medida distinta", "Parcial", "Las visitas se pueden cortar por tramo, no por anuncio ni por fuente de tráfico; no se descarta que el tráfico de cada tramo sea distinto."],
        ["VSL declarado vs videos con plays", "Sí", "El VSL declarado en MaKo es un solo ID; si el video nuevo tiene otro ID, algunas medidas «del VSL» pueden estar contando solo uno de los dos."]]
    L += tabla_md(["Control", "¿Distinguible?", "Evidencia"], ctrl)
    L += ["", "**Conclusión de medición:** con estos datos no se puede afirmar que el VSL nuevo sea mejor ni peor: cambian a la vez el video, su duración y la proporción de inicios por autoplay, "
          "y MaKo no registra cargas ni errores del reproductor. La comparación válida mínima es «play propio ÷ visitantes» y retención por minuto absoluto en la misma población."]
    return L


def bloque_vsl_permanente(D, N):
    """4.0 Reproducción voluntaria del VSL en la landing de producción: indicador permanente del reporte."""
    L = ["", "### 4.0 VSL: reproducción voluntaria (indicador permanente)", "",
         "**Indicador principal = play propio ÷ visitantes elegibles** de la landing de producción (CI). *Play propio* = la persona apretó play; "
         "*autoplay* = el video arrancó solo y no se cuenta como interés. La retención se informa **por minuto absoluto** (los videos duran distinto) y **sobre quienes dieron play propio**; "
         "la retención de «todos» incluye autoplay y se muestra aparte. El play rate global de MaKo es solo un indicador técnico secundario (no filtra por landing). "
         "No se calcula ninguna conversión individual visitante → agenda: no hay vínculo individual.", ""]
    pv_all = (getattr(D, "landing", None) or {}).get("por_ventana") or {}
    ws = [w for w in ("ayer", "ult7", "ult28", "mes_actual", "ult90") if w in pv_all and (pv_all[w].get("videos") is not None)]
    if not ws:
        return L + ["No se pudo medir el VSL por ventana en esta corrida."]
    segs = (getattr(D, "landing", None) or {}).get("segmentos") or []
    seg_por_video = {s_.get("video_id"): s_ for s_ in segs}
    filas_p, filas_r = [], []
    for w in ws:
        pv = pv_all[w]
        vis = pv.get("visitantes")
        for vd in pv["videos"]:
            td, dp = vd["todos"], vd["dieron_play"]
            arr, pro = n(td.get("arrancaron")), n(dp.get("arrancaron"))
            if not arr:
                continue
            aut = None if pro is None else arr - pro
            sg = seg_por_video.get(vd.get("video_id")) or {}
            filas_p.append([ETIQ[w], recortar(vd.get("titulo") or "sin título", 34), vd.get("video_id"), fnum(vd.get("duracion_s"), "d1"),
                            fnum(vis), fnum(arr), fnum(pro), pct_txt(pro, vis), fnum(aut), pct_txt(aut, arr),
                            fnum(n(td.get("medidos"))), pct_txt(td.get("medidos"), arr), fnum(n(dp.get("medidos"))), pct_txt(dp.get("medidos"), pro),
                            sg.get("desde") or "sin dato", "no comprobada",
                            (fnum(vd.get("expuestos")) + (f" ({vd['expuestos_periodo'][0]} a {vd['expuestos_periodo'][1]})" if vd.get("expuestos_periodo") else "")) if vd.get("expuestos") is not None else "sin dato (extracción sin exposición por versión)",
                            pct_txt(pro, vd.get("expuestos")) if vd.get("expuestos") else "sin dato"])
            pm_t, pm_d = td.get("por_minuto") or {}, dp.get("por_minuto") or {}
            filas_r.append([ETIQ[w], recortar(vd.get("titulo") or "sin título", 30), "play propio"] + [fnum(pm_d.get(m), "pct") for m in (1, 2, 3, 5)] + [fnum(dp.get("p50"), "pct"), fnum(dp.get("p100"), "pct")])
            filas_r.append([ETIQ[w], recortar(vd.get("titulo") or "sin título", 30), "todos (con autoplay)"] + [fnum(pm_t.get(m), "pct") for m in (1, 2, 3, 5)] + [fnum(td.get("p50"), "pct"), fnum(td.get("p100"), "pct")])
    L += tabla_md(["Ventana", "Video", "ID de video", "Duración (s)", "Visitantes elegibles (landing CI)", "Inicios (todos)", "Play propio", "Play propio ÷ visitantes",
                   "Autoplay", "% de inicios que son autoplay", "Medidos (todos)", "Cobertura de medición (todos)", "Medidos (play propio)",
                   "Cobertura de medición (play propio)", "Primer día con plays del video (observado)", "Fecha de publicación verificada",
                   "Visitantes expuestos a esta versión (su período de uso ∩ ventana)", "Play propio ÷ expuestos a esta versión"], filas_p)
    # personas únicas: cotas, porque MaKo no cruza personas entre videos
    cot = []
    for w in ws:
        x = vsl_ventana(D, w)
        if not x:
            continue
        cot.append([ETIQ[w], fnum(x["visitantes"]), x["videos_con_inicios"], fnum(x["play_propio_min"]), fnum(x["play_propio"]),
                    pct_txt(x["play_propio_min"], x["visitantes"]), pct_txt(x["play_propio"], x["visitantes"]),
                    "exacta (un solo video con inicios)" if x["exacto"] else "APROXIMADA: entre la cota inferior y la superior"])
    L += ["", "**Personas únicas con play propio: cotas (MaKo no cruza personas entre videos).** Una persona que vio los dos videos figura en ambos; por eso las tasas por ventana no se suman como si fueran personas distintas:", ""]
    L += tabla_md(["Ventana", "Visitantes únicos (página CI)", "Videos con inicios", "Play propio: mínimo (video con más personas)", "Play propio: máximo (suma por video)",
                   "Tasa mínima", "Tasa máxima", "Lectura"], cot)
    L += ["", "Retención por minuto absoluto (% de las personas medidas que siguen viendo en ese minuto):", ""]
    L += tabla_md(["Ventana", "Video", "Población", "Minuto 1", "Minuto 2", "Minuto 3", "Minuto 5", "Llegó al 50%", "Llegó al final"], filas_r)
    L += ["", "**Cómo leerlo.** *Visitantes elegibles* = visitantes únicos de la página de producción en la ventana (Dashboard filtrado por página, una sola consulta: no se suman visitantes entre videos); "
          "una persona puede ver más de un video, así que con varios videos en la misma ventana el cociente por video es parcial y el total de personas con play propio es una **cota** (ver la tabla de cotas). "
          "*Visitantes expuestos a una versión* = visitantes únicos de la página mientras esa versión estuvo en uso (primer a último día con plays, dentro de la ventana): es la población correcta para comparar versiones, "
          "pero sigue siendo una aproximación porque no es exposición individual (no sabemos quién vio cada video) y el período de uso es el observado, no el de publicación. *Cobertura de medición* = personas con avance medido ÷ personas que arrancaron: "
          "si es baja, la retención describe solo a quienes se pudieron medir. *Primer día con plays* es la fecha observada del cambio de video en los datos; "
          "la **fecha de publicación verificada no está disponible** (MaKo no la expone y no la inventamos).", ""]
    L += ["**Qué métricas del reporte filtran por landing de producción y cuáles no:**", ""]
    L += tabla_md(["Métrica", "¿Filtra por landing de producción?", "Dónde"], [
        ["Visitas y visitantes únicos (Dashboard)", "Sí: filtro por página", "4.0, 4.1 y tablas por página"],
        ["Retención por video / por minuto (`retencion_landing`)", "Sí: parámetro `url`", "4.0 y 4.1"],
        ["Reproducciones, personas y espectadores por video (Dashboard `vsl`)", "Sí: filtro por página", "Sección 4"],
        ["Scroll y clics por página", "Sí: filtro por página", "Sección 4"],
        ["Comportamiento histórico (`comportamiento_landing`)", "Sí por URL, pero toda la historia: no se corta por fecha", "4.1"],
        ["Play rate global (`serie_vsl`, tablero)", "**No**: incluye todas las páginas (producción, pruebas, otras); indicador técnico secundario", "Sección 2"]])
    return L


def bloque_pixel(D):
    T = getattr(D, "tecnico", None) or {}
    px = T.get("pixel") or {}
    L = ["", "### 4.3 Píxel de MaKo: versión instalada vs vigente (qué cambia y qué verificar)", ""]
    if not px:
        return L + ["Sin lectura del estado del píxel en esta corrida."]
    L += [f"Versión instalada: **{px.get('instalada')}** · vigente: **{px.get('actual')}** · `codigo_viejo` según MaKo: {px.get('codigo_viejo_segun_mako')} · "
          f"recibió datos en los últimos días: {px.get('recibio_en_ultimos_dias')} · última visita registrada: {str(px.get('ultima_visita'))[:19]}.", ""]
    nov = px.get("novedades")
    if nov:
        L += ["Mejoras que MaKo informa entre la versión instalada y la vigente (`novedades_pixel`, solo lectura):", ""]
        L += [f"- {x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)[:220]}" for x in (nov if isinstance(nov, list) else [nov])[:12]]
    else:
        L += [f"MaKo no devolvió el detalle de novedades ({px.get('novedades_error') or 'sin dato'})."]
    A = getattr(D, "landing", {}) or {}
    decl_id = ((A.get("videos_nombrados") or {}).get("vsl") or {}).get("id")
    ids_con_plays = [sg.get("video_id") for sg in (A.get("segmentos") or []) if sg.get("video_id")]
    otros = [i for i in ids_con_plays if i != decl_id]
    if decl_id and otros:
        vsl_txt = (f"el VSL declarado en MaKo (id `{decl_id}`) no es el único video con plays: también hay plays de {', '.join('`' + str(i) + '`' for i in otros)}, "
                   "así que las medidas «del VSL declarado» pueden no incluirlos")
    elif decl_id:
        vsl_txt = f"el VSL declarado en MaKo (id `{decl_id}`) es el único video con plays en el historial leído"
    else:
        vsl_txt = "no hay un VSL declarado en MaKo para comparar contra los videos con plays"
    L += ["", "**Implicancias para este reporte:** (1) con un píxel anterior a la versión vigente, las mediciones de video, formularios y compras pueden tener menos cobertura que las que MaKo "
          f"ya puede captar con la versión nueva; (2) {vsl_txt}; "
          "(3) no hay registro de cuándo se instaló cada versión, de modo que no se puede cortar un período «antes/después».", "",
          "**A verificar con el responsable técnico (este reporte no modifica ninguna configuración):**", "",
          "1. Si la versión instalada es la esperada en la landing de producción y en la página de gracias.",
          "2. Si el VSL declarado en MaKo debe actualizarse al video vigente.",
          "3. Si la versión vigente agrega eventos (compra con valor, formularios con respuestas, video) que hoy no llegan.",
          "4. Fecha real de instalación de cada versión y de publicación del video nuevo."]
    return L


def bloque_cadena_v4(D):
    L = ["", "### 4.2 Cadena de trazabilidad: cobertura de cada eslabón (anuncio → visitante → lead → reunión → calificación → oferta → pago)", "",
         "Origen comercial, fuente de creación del registro y atribución a anuncio son cosas distintas: Cal.com es la fuente de la reserva, no un canal de adquisición. "
         "Un evento AGENDA de Meta no es una reserva confirmada. Sin Booking UID no hay vínculo reserva ↔ evento.", ""]
    ws = [w for w in ("ult7", "ult28", "ult90") if w in D.vent]
    cs = {w: V4.cadena(D, w, CL) for w in ws}
    if not getattr(D, "universo", None):
        return L + ["No se pudo armar: falta la lista de leads."]
    filas = []
    for i, (et, _, nivel) in enumerate(cs[ws[0]]["eslabones"]):
        fila = [et]
        for w in ws:
            x = cs[w]["eslabones"][i][1]
            fila.append("no disponible" if x is None else f"{x} ({pct_txt(x, cs[w]['leads'])})")
        fila.append(nivel)
        filas.append(fila)
    L += tabla_md(["Eslabón"] + [f"{ETIQ[w]} (n={cs[w]['leads']})" for w in ws] + ["Nivel de evidencia"], filas)
    sin = sum(1 for t_ in (getattr(D, "tracking", {}) or {}).values() if t_.get("eventos_recortados"))
    L += ["", f"Notas: `tracking_lead` devuelve los últimos 60 eventos ({sin} leads con eventos recortados: la UTM puede estar en eventos anteriores). "
          "Campos que MaKo no expone y habría que pedir: Booking UID de Cal.com y UID original en reprogramaciones, Visitor ID en el lead, ID de evento y dataset de Meta, "
          "origen navegador/servidor del evento, tipo y calidad de atribución (acá solo se infiere del origen)."]
    D.cadena = cs
    return L


def bloque_ingesta_v4(D, hoy):
    L = ["", "### 7.1 Datos cargados por Eva y por Joan (fuera de MaKo)", ""]
    ing = getattr(D, "ingesta", None) or {}
    presentes = [k for k, v_ in ing.items() if v_["estado"] == "ok"]
    ausentes = [k for k, v_ in ing.items() if v_["estado"] == "ausente"]
    if not presentes:
        return L + ["No hay archivos en `entradas/eva/` ni `entradas/joan/`: todo lo financiero, de outbound/referidos/orgánico, de resultados de clientes, de entrega y de renovaciones "
                    "figura como **no disponible**. Los esquemas y plantillas están en `docs/` y `plantillas/`. MaKo solo informa lo que tiene registrado (ventas y cobros en 0 registrados no significan 0 reales).", ""]
    L += [f"Archivos leídos: {', '.join(presentes)}. Ausentes: {', '.join(ausentes) or 'ninguno'}.", ""]
    errs = [e for k in presentes for e in ing[k]["errores"]]
    if errs:
        L += [f"**{len(errs)} filas inválidas descartadas** (no entran a ningún cálculo):", ""] + tabla_md(["Archivo", "Línea", "Errores"], [[e["archivo"], e["linea"], "; ".join(e["errores"])] for e in errs[:30]]) + [""]
    inc = ING.inconsistencias(ing)
    if inc:
        L += [f"**{len(inc)} inconsistencias entre campos o archivos** (se informan; las filas no se corrigen en silencio):", ""] + tabla_md(["Archivo", "ID", "Problema"], [[x["archivo"], x["id"], x["problema"]] for x in inc[:30]]) + [""]
    D.ingesta_inconsistencias = inc
    if ing.get("eva/contratos", {}).get("estado") == "ok" or ing.get("eva/pagos", {}).get("estado") == "ok":
        decl = ING.leer_declaracion(AQUI / "entradas")
        cuotas = ing["eva/cuotas"]["filas"] if ing.get("eva/cuotas", {}).get("estado") == "ok" else None
        entreg = ing["joan/entregables"]["filas"] if ing.get("joan/entregables", {}).get("estado") == "ok" else []
        for w in ("ult28", "mes_actual", "mes_anterior_completo"):
            if w not in D.vent:
                continue
            d, h = D.vent[w]
            completos, motivo_decl = ING.declaracion_costos(decl, d, h)
            gasto_ci_w = ci(D, w, "gasto")      # SOLO campañas de CI: el total de la cuenta incluye P2P y nunca entra al CAC/ROAS de CI
            pub_decl, _ = ING.categoria_declarada(decl, "publicidad", d, h)
            opor_f = ing["joan/oportunidades"]["filas"] if ing.get("joan/oportunidades", {}).get("estado") == "ok" else None
            conc = ING.conciliar_costos(ing["eva/costos"]["filas"], entreg, gasto_ci_w, d, h, publicidad_declarada=pub_decl)
            fin = ING.finanzas(ing["eva/contratos"]["filas"], ing["eva/pagos"]["filas"], ing["eva/costos"]["filas"], d, h, hoy,
                               gasto_meta_usd=gasto_ci_w, costos_completos=completos, directos_joan=conc["directos_joan_usados"], cuotas=cuotas,
                               publicidad_declarada=pub_decl, oportunidades=opor_f)
            L += [f"**Finanzas — {ETIQ[w]} ({d} a {h})** · costos completos habilitados para esta ventana: {'sí' if completos else 'no'} ({motivo_decl})", ""]
            for mon, r in fin.items():
                if mon == "_aviso":
                    L += [f"_{r}_", ""]
                    continue
                f_ = lambda x: (fnum(x, "usd") if isinstance(x, (int, float)) else str(x))
                L += tabla_md([f"Medida ({mon})", "Valor"], [
                    ["Ventas contratadas (todos los tipos)", f_(r["ventas_contratadas"])], ["Clientes nuevos (contratos iniciales)", r["clientes_nuevos"]],
                    ["Ticket promedio contratado", f_(r["ticket_promedio_contratado"])], ["Primer pago promedio", f_(r["primer_pago_promedio"])],
                    ["Cobrado bruto (cash)", f_(r["cobrado"])], ["Cobrado neto de comisiones", f_(r["cobrado_neto_de_comisiones"])], ["Pagos parciales", r["pagos_parciales"]],
                    ["Reembolsos", f_(r["reembolsos"])],
                    ["Saldo pendiente actual (stock)", f_(r["saldo_pendiente_total"])], ["…vencido", f_(r["vencido"])], ["…futuro programado", f_(r["futuro_programado"])],
                    ["Programado a 7 / 14 / 30 / 60 días", " / ".join(f_(r["esperado_programado"][t]) for t in (7, 14, 30, 60))],
                    ["Publicidad usada (fuente única)", f"{f_(r['publicidad_usada'])} · {r['publicidad_fuente']}"],
                    ["CAC publicitario (publicidad ÷ TODOS los clientes nuevos, cualquier canal)", f_(r["cac_publicitario"])],
                    ["CAC publicitario atribuido (÷ clientes nuevos vinculados a anuncios)", f_(r["cac_publicitario_atribuido"])], ["CAC completo", f_(r["cac_completo"])],
                    ["ROAS contratado de flujo (todos los contratos y canales del período ÷ publicidad)", f_(r["roas_contratado"])],
                    ["ROAS cobrado de flujo (todo lo cobrado en el período ÷ publicidad)", f_(r["roas_cobrado"])],
                    ["ROAS contratado de cohorte (clientes nuevos de anuncios ÷ publicidad)", f_(r["roas_contratado_cohorte"])],
                    ["ROAS cobrado de cohorte (cobrado a la fecha de esos clientes ÷ publicidad)", f_(r["roas_cobrado_cohorte"])], ["Margen de contribución", f_(r["margen_contribucion"])], ["Utilidad neta", f_(r["utilidad_neta"])],
                    ["Payback del CAC (meses)", f_(r["cac_payback_meses"])]]) + [""]
            pub = conc["publicidad"]
            if pub:
                txt = f"Publicidad: fuente única **{pub['fuente']}**"
                if "meta_usd" in pub:
                    txt += (f"; Meta informa para campañas de CI {fnum(pub['meta_usd'], 'usd')} (el total de la cuenta incluye P2P y no se usa) y Eva cargó {fnum(pub['eva_usd'], 'usd')} "
                            f"(diferencia {fnum(pub['diferencia_usd'], 'usd')}: {'dentro del 5 %' if pub['coincide'] else 'REVISAR, supera el 5 %'}). No se suman las dos fuentes")
                    if pub.get("eva_parcial_no_usada"):
                        txt += ("; **la carga de Eva no está declarada como completa para la ventana, por eso no sustituye la inversión recuperada de Meta**")
                L += [txt + ".", ""]
            if conc["directos"]:
                L += ["Costos directos por cliente (una sola fuente por cliente):", ""] + tabla_md(["Cliente", "Moneda", "Fuente usada", "Eva", "Joan", "Diferencia"],
                      [[x["cliente_id"], x["moneda"], x["fuente_usada"], x["eva"] if x["eva"] is not None else "sin dato", x["joan"], x["diferencia"] if x["diferencia"] is not None else "—"] for x in conc["directos"]]) + [""]
            if conc["duplicados_origen"]:
                L += [f"**{len(conc['duplicados_origen'])} gastos repetidos** (mismo origen e id_origen): se informan para no contarlos dos veces.", ""]
    if ing.get("joan/canales", {}).get("estado") == "ok":
        L += ["**Canales fuera de MaKo (outbound, referidos, orgánico)** — cada conversión es etapa ÷ etapa anterior; «no calculable» = falta la etapa o el denominador es 0.", ""]
        L += tabla_md(["Canal", "Responsable"] + ING.ETAPAS_CANAL, [[c["canal"], c["responsable"]] + [fnum(c[e]) for e in ING.ETAPAS_CANAL] for c in ING.canales(ing["joan/canales"]["filas"])]) + [""]
    opo_ok = ing.get("joan/oportunidades", {}).get("estado") == "ok"
    if ing.get("joan/canales", {}).get("estado") == "ok" and opo_ok and "ult28" in D.vent:
        d, h = D.vent["ult28"]
        L += ["**Canales: agregado vs CRM individual (no se suman; manda el CRM)**", ""] + tabla_md(
            ["Canal", "Oportunidades en CRM", "Fuente usada", "Etapas que difieren"],
            [[c["canal"], c["oportunidades_crm"], c["fuente_usada"], ", ".join(c["difieren"]) or "—"] for c in ING.canales_vs_crm(ing["joan/canales"]["filas"], ing["joan/oportunidades"]["filas"], d, h)]) + [""]
    if opo_ok:
        o_ = ing["joan/oportunidades"]["filas"]
        cuenta = lambda k: Counter((x[k] or "sin dato") for x in o_)
        L += [f"**Oportunidades individuales cargadas por Joan: {len(o_)}.** Se muestran separadas la etapa de MaKo, la calificación, la asistencia, la oferta y el estado; una etapa no equivale a una pérdida.", ""]
        L += tabla_md(["Dimensión", "Distribución"], [[k, ", ".join(f"{a}: {b}" for a, b in cuenta(k).most_common())] for k in ("asistencia", "calificacion", "aceptacion", "estado")]) + [""]
    if ing.get("joan/hitos_entrega", {}).get("estado") == "ok":
        hs = ING.hitos(ing["joan/hitos_entrega"]["filas"], hoy)
        L += ["**Hitos de entrega (fecha planificada vs real)**", ""] + tabla_md(["Cliente", "Hito", "Estado", "Situación", "Días de atraso"],
              [[x["cliente_id"], x["hito"], x["estado"], x["situacion"], x["dias_atraso"] if x["dias_atraso"] is not None else "sin dato"] for x in hs[:40]]) + [""]
    if ing.get("joan/renovaciones", {}).get("estado") == "ok":
        r = ING.retencion(ing["joan/renovaciones"]["filas"], hoy)
        L += ["**Retención y renovaciones** (contrato de plazo fijo ≠ suscripción recurrente real)", ""] + tabla_md(["Medida", "Valor"], [[k, v_] for k, v_ in r.items()]) + [""]
    return L


def bloque_oportunidades_v4(D, hoy):
    ops = getattr(D, "opor", None)
    L = ["", "### 6.1 Todas las oportunidades (todas las bandas, incluidos Seguimientos / Descalificado / No responde) y estados comerciales", ""]
    if not ops:
        return L + ["No se pudo armar: falta la lista completa de leads."]
    est = V4.cargar_estados()
    L += [f"Diccionario de estados: `estados_comerciales.json` — **{est.get('estado_de_aprobacion')}**. "
          "Los estados se mantienen separados: lo que MaKo no registra (oferta, aceptación, contrato) figura como «no registrado», nunca se infiere. "
          "Venta cerrada = al menos un pago registrado (JuanFran, 13/12); la etapa interna `ganado` es «Calificado» (podía pagar y no cerró) y «Cerrados» sin pago no se toma como venta.", ""]
    por = {}
    for o in ops:
        k = (o["banda"], o["etapa_mako"], o["estado_comercial_propuesto"])
        c = por.setdefault(k, {"n": 0, "cal": 0, "cobro": 0, "inm": 0})
        c["n"] += 1
        c["cal"] += o["calificacion_comercial_registrada"] == "sí"
        c["cobro"] += o["primer_pago"] != V4.NR
        c["inm"] += o["madurez_30d"] == "inmadura"
    L += tabla_md(["Banda", "Etapa en MaKo", "Estado comercial propuesto", "Leads", "Calificación registrada", "Cobro registrado sin corroborar", "Con menos de 30 días"],
                  [[*k, c["n"], c["cal"], c["cobro"], c["inm"]] for k, c in sorted(por.items())] +
                  [["**Total**", "", "", len(ops), sum(c["cal"] for c in por.values()), sum(c["cobro"] for c in por.values()), sum(c["inm"] for c in por.values())]])
    coh = getattr(D, "cohortes", [])
    if coh:
        L += ["", "**Cohortes por semana de alta** (lunes de la semana). Para cada edad T solo entran los leads con edad ≥ T: una cohorte inmadura no se compara "
              "como equivalente a una madura ni se interpreta como pérdida. «Reunión realizada en T días» cuenta la fecha de la R1 marcada como asistida.", ""]
        cab = ["Semana", "Leads", "Edad (días)"] + [f"Elegibles {t}d / con agenda / R1 hecha" for t in V4.UMBRALES]
        filas = []
        for c in coh:
            filas.append([c["semana_alta_lunes"], c["leads"], f"{c['edad_min_dias']}–{c['edad_max_dias']}"] +
                         [f"{c[f'elegibles_{t}d']} / {c[f'con_agenda_en_{t}d']} / {c[f'reunion_realizada_en_{t}d']}" if c[f'elegibles_{t}d'] else "inmadura" for t in V4.UMBRALES])
        L += tabla_md(cab, filas)
    L += ["", "Detalle por lead en `oportunidades-AAAA-MM-DD.csv` (IDs y campos operativos; sin nombre, teléfono ni email)."]
    return L


DISPONIBILIDAD = ["Verificado", "Registrado sin corroboración", "Calculado", "Estimado", "Provisional", "Desconocido", "No disponible", "No aplicable"]


def construir_cambios(D, corr, hoy, ahora):
    """Cambios retroactivos entre el reporte anterior y hoy. Nada se sobrescribe en silencio: cada diferencia queda registrada."""
    P = D.previo
    out = {"extractor": VERSION, "fecha_corte": hoy.isoformat(), "generado": ahora.isoformat(),
           "reporte_anterior": (P or {}).get("archivo"), "estado": "sin reporte anterior" if not P else "comparado",
           "cambios_serie_diaria": [], "diferencias_ayer": [], "nota": ""}
    if not P:
        return out
    corte_prev = ((P.get("ventanas") or {}).get("ayer") or {}).get("hasta")
    S_ = serie_dia(D)
    for d_ in sorted(set(P.get("serie") or {}) | set(S_)):
        a, b = (P.get("serie") or {}).get(d_, {}), S_.get(d_, {})
        for medida in ("cuenta", "ci", "p2p", "desc", "impr", "clics", "agendas"):
            try:
                ap = float(a[medida]) if a.get(medida) not in (None, "") else None
            except ValueError:
                ap = None
            bp = n(b.get(medida))
            if ap is None or bp is None or abs(ap - bp) < 0.005:
                continue
            expl = ("El reporte anterior informó este día antes de que Meta terminara de sincronizarlo (Meta llega con un día de atraso)."
                    if d_ == corte_prev else "Corrección retroactiva de la fuente (Meta/MaKo); la API no informa el motivo.")
            out["cambios_serie_diaria"].append({"fecha": d_, "medida": medida, "reportado_antes": ap, "valor_hoy": bp,
                                                "diferencia": round(bp - ap, 4), "explicacion": expl,
                                                "explicada_por_la_fuente": False})
    if corr and corr.get("estado") == "ok":
        out["diferencias_ayer"] = [{"metrica": x[0], "reportado_antes": x[1], "valor_hoy": x[2], "fecha": x[3]} for x in corr["dif"]]
    elif corr:
        out["nota"] = corr.get("msg", "")
    out["cantidad"] = len(out["cambios_serie_diaria"]) + len(out["diferencias_ayer"])
    return out


def escribir_csv(ruta, cols, filas):
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(cols)
        wr.writerows(filas)


AREAS_COBERTURA = {"marketing": ("meta_", "guion"), "landing": ("vsl", "auditoría landing", "lecturas técnicas"), "crm": ("leads", "fichas", "fecha de alta", "tracking")}


def senales_resumen(D, N, hoy):
    """Todo lo medible que el resumen necesita, en un dict plano (lo consume mako_resumen, que no toca archivos ni red)."""
    reg = getattr(D, "registro", []) or []
    cob = D.cov.resumen()
    areas = {a: {"no_coinciden": 0, "truncadas": 0, "con_errores": 0} for a in AREAS_COBERTURA}
    for e in D.cov.entradas:
        for a_, pref in AREAS_COBERTURA.items():
            if e["consulta"].startswith(pref):
                k = {"NO COINCIDE": "no_coinciden", "TRUNCADA": "truncadas", "con errores": "con_errores"}.get(e["estado"])
                if k:
                    areas[a_][k] += 1
    dm = (N or {}).get("dimensiones") or {}
    d90 = dm.get("ult90") or dm.get("ult28") or {}
    d28 = dm.get("ult28") or {}
    asi = d28.get("asistencia") or {}
    pasadas = sum(asi.get(k, 0) for k in ("asistió", "no vino", "sin marcar (la reunión ya pasó)"))
    at28 = ((N or {}).get("atribucion") or {}).get("ult28") or {}
    comp = (getattr(D, "historia", None) or {}).get("comparacion") or {}
    ing = getattr(D, "ingesta", None) or {}
    ok_ = lambda k: ing.get(k, {}).get("estado") == "ok"
    decl_ok = False
    if "ult28" in D.vent:
        decl_ok = ING.declaracion_costos(ING.leer_declaracion(AQUI / "entradas"), *D.vent["ult28"])[0]
    px = (getattr(D, "tecnico", None) or {}).get("pixel") or {}
    return {"estado": estado_extraccion(D), "cob": {**cob}, "cob_areas": areas, "consultas_con_error": sum(1 for x in reg if not x.get("ok")),
            "controles_fallas": [c["descripcion"] for c in (getattr(D, "consistencia", None) or {}).get("controles", []) if c["estado"] != "ok"],
            "rechazadas": sorted({m for m, _, _ in getattr(D, "rechazos", [])}), "campanas_sin_clasificar": len(CL.sin_regla),
            "calificados_sin_asistencia": len(d90.get("calificados_sin_asistencia_registrada") or []),
            "r1_sin_marcar_pct": (asi.get("sin marcar (la reunión ya pasó)", 0) / pasadas * 100) if pasadas else None,
            "sin_atribucion_pct": (at28.get("sin_atribucion_lista", 0) / at28["universo"] * 100) if at28.get("universo") else None,
            "tracking_recortado": sum(1 for t_ in (getattr(D, "tracking", {}) or {}).values() if t_.get("eventos_recortados")),
            "hist_correcciones_fuente": sum(1 for x in comp.get("diferencias", []) if x.get("clase") == "corrección de la fuente"),
            "eva_cargado": any(ok_(k) for k in ("eva/contratos", "eva/pagos", "eva/costos")), "declaracion_habilitada": decl_ok,
            "joan_cargado": any(ok_(k) for k in ("joan/hitos_entrega", "joan/renovaciones", "joan/resultados_clientes", "joan/entregables")),
            "pixel_desalineado": bool(px.get("instalada") and px.get("actual") and px.get("instalada") != px.get("actual")),
            "vsl_sin_doble_conteo": all((vsl_ventana(D, w_) or {"exacto": True})["exacto"] for w_ in D.vent if w_ not in ("ayer_previo",)),
            "pre_post_reserva": any("pv_compacto" in t_ for t_ in (getattr(D, "tracking", {}) or {}).values() if t_.get("visitante"))}




ETIQ_CORTA = {"gasto_ci": "Inversión CI (USD)", "leads": "Leads nuevos (por alta)", "agenda_meta_ci": "Eventos AGENDA de Meta CI (no son reservas)", "costo_agenda_meta_ci": "USD por evento AGENDA de Meta CI",
              "r1_real": "R1 realizadas (asistencia marcada)", "calif_alta": "Calificados «sí» (por alta)", "visitantes_ci": "Visitantes únicos landing CI",
              "play_propio_pct": "Play propio ÷ visitantes landing CI (cota superior, aproximada)", "cobrado": "Cobrado registrado en MaKo (USD)"}
RESUMEN_CLAVES = ["gasto_ci", "leads", "agenda_meta_ci", "costo_agenda_meta_ci", "r1_real", "calif_alta", "visitantes_ci", "play_propio_pct", "cobrado"]


def resumen_ejecutivo(D, MET, N, hoy, estado, cli, cambios):
    """UNA página: estado de la extracción, calidad por departamento, métricas principales con comparación 7/28 días, 5 incidencias de calidad,
    5 pendientes, lo no disponible y las fuentes por actualizar. Las alertas de calidad y las tendencias comerciales van en secciones separadas."""
    f = hoy.isoformat()
    sg = senales_resumen(D, N, hoy)
    por = {m_["clave"]: m_ for m_ in METRICAS}
    ctrl = getattr(D, "control", {}) or {}
    pm = PEND.resumen(getattr(D, "pendientes", []))
    cobr = sg["cob"]
    hist = getattr(D, "historia", None) or {}
    el = (hist.get("elegido") or {})
    hist_txt = (f"comparado con el corte {el.get('corte')} ({hist.get('comparacion', {}).get('comparadas', 0)} valores de las mismas fechas, "
                f"{sg['hist_correcciones_fuente']} corregidos por la fuente)") if el and hist.get("estado") == "ok" else f"sin comparación ({hist.get('mensaje') or hist.get('estado') or 'sin historial'})"
    L = [f"# Resumen ejecutivo {f} — Código Inmobiliario (extractor {VERSION})", "",
         "Una página. Detalle y tablas: `reporte-" + f + ".md`. Solo campañas de CI. Ventas y cobros = lo **registrado en MaKo**, no las ventas reales.", "",
         "## 1. Estado de la extracción", "",
         f"- Extracción **{estado}** · {len(getattr(D, 'registro', []) or [])} consultas ({sg['consultas_con_error']} con error) · {cobr['completas']}/{cobr['entradas']} verificaciones de cobertura completas.",
         f"- Controles automáticos: **{'OK' if ctrl.get('ok') else 'REVISAR'}** · historial: {hist_txt}.",
         ("- Pendientes: " + (f"{pm['resuelto']} resueltos · " if ctrl.get("ok") else "ninguno se declara resuelto mientras haya controles en falla · ")
          + f"{pm['parcial']} parciales · {pm['bloqueado por acceso']} bloqueados por acceso · {pm['pendiente de datos externos']} pendientes de datos externos."), "",
         "## 2. Calidad de los datos por departamento", ""]
    L += tabla_md(["Departamento", "Estado", "Motivo"], [[a, f"**{e}**" if e != RES.CONFIABLE else e, m] for a, e, m in RES.calidad_departamentos(sg)])
    L += ["", "## 3. Métricas principales y comparación contra el período previo", ""]
    filas = []
    for k in RESUMEN_CLAVES:
        m_ = por[k]
        g = lambda w: MET[k].get(w, (None, None, None))
        def cel(w):
            if rechazada(D, k, w):
                return "**rechazada**"
            if k == "play_propio_pct":      # personas únicas entre videos no deduplicadas: se muestra el rango, no un valor único
                lo, hi = MET["play_propio_min_pct"].get(w, (None,))[0], g(w)[0]
                return fnum(hi, "pct") if lo is None or hi is None or abs(hi - lo) < 0.05 else f"{lo:.1f}–{hi:.1f}%"
            return fnum(g(w)[0], m_["fmt"])

        def var(w, p):
            if rechazada(D, k, w):
                return "—"
            if k == "play_propio_pct" and not (vsl_ventana(D, w) or {"exacto": True})["exacto"]:
                return "no comparable (rango)"
            ev = RES.evaluar_cambio(m_["fmt"], g(w)[0], g(p)[0], g(w)[2], g(p)[2])
            return f"{ev['pct']:+.0f}%" if ev["apto"] else "base insuficiente"
        filas.append([ETIQ_CORTA.get(k, m_["etiqueta"]), cel("ayer"), cel("ult7"), var("ult7", "ult7_previos"), cel("ult28"), var("ult28", "ult28_previos")])
    L += tabla_md(["Métrica", "Ayer", "7 días", "vs 7 prev.", "28 días", "vs 28 prev."], filas)
    sp = MET.get("saldo_pendiente_corte", {}).get("corte", (None,))[0]
    L += ["", f"Stock al corte (foto de hoy): saldo pendiente de cobro registrado = {fnum(sp, 'usd')}. «base insuficiente» = el período más chico no llega a {RES.PISO_CONTEO} unidades, USD {RES.PISO_USD:g} "
          f"o un denominador de {RES.PISO_DENOMINADOR}: no se informa un porcentaje.", "",
          "## 4. Alertas de calidad (incidencias materiales; no son tendencias del negocio)", ""]
    inc = RES.incidentes(sg)
    L += [f"{i}. {t}" for i, t in enumerate(inc, 1)] if inc else ["Ninguna incidencia material de calidad."]
    L += ["", "## 5. Tendencias comerciales (solo con base suficiente)", ""]
    tops = getattr(D, "top5", [])
    L += [f"- {t[0]} ({t[1]}): {t[3]} → {t[2]} ({t[4]}; base {t[5]})" for t in tops[:5]] if tops else ["- Ningún cambio supera el umbral con base suficiente."]
    L += ["", "## 6. Cinco pendientes prioritarios", "",
          "_Orden: lo que bloquea los KPI de dinero y cierre (Eva) → embudo (Joan) → accesos y técnico; «datos externos» → «acceso» → «parcial»._", ""]
    L += [f"{i}. **{x['item']}** — {x['estado']} · {x['responsable']}" for i, x in enumerate(RES.pendientes_prioritarios(getattr(D, 'pendientes', [])), 1)]
    L += ["", "## 7. Datos no disponibles", ""]
    L += [f"- **{x['metrica']}**: {x['falta']} ({x['quien']})." for x in NORM.NO_CALCULABLES]
    ing = getattr(D, "ingesta", None) or {}
    faltan = lambda p: sum(1 for k, v_ in ing.items() if k.startswith(p) and v_["estado"] != "ok")
    L += ["", "## 8. Fuentes pendientes de actualización", ""]
    L += tabla_md(["Fuente", "Qué falta", "Estado hoy"], [
        ["Eva", "contratos, cuotas, pagos, costos y declaración de completitud", f"{faltan('eva/')} de {sum(1 for k in ing if k.startswith('eva/'))} archivos sin cargar"],
        ["Joan", "oportunidades, seguimientos, pre-call, mapa de IDs, hitos, renovaciones, canales", f"{faltan('joan/')} de {sum(1 for k in ing if k.startswith('joan/'))} archivos sin cargar"],
        ["JuanFran", "autorizar (o no) la lectura en vivo de Meta; clasificar las campañas sin regla", f"{sg['campanas_sin_clasificar']} campañas sin clasificar"],
        ["Responsable técnico", "versión del píxel, VSL declarado, Booking UID", "sin respuesta registrada"]])
    return "\n".join(L) + "\n"


def escribir_v4(out, D, MET, rows, md, hoy, ahora, estado, corr, cli):
    """Archivos diarios con fecha. Sin tokens, sin nombres, teléfonos ni emails."""
    f = hoy.isoformat()
    (out / f"reporte-{f}.md").write_text(md, encoding="utf-8")
    escribir_csv(out / f"kpi-{f}.csv", ["ventana", "fuente", "tipo", "clave", "metrica", "valor", "numerador", "denominador"],
                 [r for r in rows if r[1] in ("metrica", "ventana", "serie_dia")])
    escribir_csv(out / f"datos-completo-{f}.csv", ["ventana", "fuente", "tipo", "clave", "metrica", "valor", "numerador", "denominador"], rows)
    (out / f"historico-{f}.json").write_text(json.dumps(getattr(D, "historia", None) or {}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    # anuncios
    filas = []
    for w in [w for w in D.vent if w != "ayer_previo"]:
        for a in anuncios_unidos(D, w):
            c = a["crm"] or {}
            filas.append([w, a["id"], a["anuncio"], a["campana_id"], a["campana"], a["conjunto"], a["neg"], "sí" if a["en_meta"] else "no",
                          "sí" if a["ambiguo"] else "no", a["gasto"], a["impr"], a["frec"], a["alcance"], a["clics"], a["vistas"], a["agenda_meta"],
                          a["hook"], a["hold"], a["veredicto"], c.get("leads"), c.get("agendas"), c.get("asistencias"), c.get("calificados")])
    escribir_csv(out / f"anuncios-{f}.csv", ["ventana", "ad_id", "anuncio", "campana_id", "campana", "conjunto", "negocio", "fila_en_meta", "id_ambiguo",
                 "gasto_usd", "impresiones", "frecuencia", "alcance_estimado", "clics_enlace", "visitas_landing_meta", "eventos_agenda_meta",
                 "hook_rate_mako_pct", "hold_rate_mako_pct", "veredicto_mako", "leads_crm_registrados", "agendas_crm", "asistencias_crm", "calificados_crm"], filas)
    # reuniones (con marca de posible reprogramación: mismo lead y tipo con más de una fecha)
    cuenta = {}
    for x in D.reuniones:
        cuenta[(x["lead_id"], x["reunion"])] = cuenta.get((x["lead_id"], x["reunion"]), 0) + 1
    filas = [["pasada/agendada", x["lead_id"], x["reunion"], x["fecha"], x["hora"], x["estado"], x["estado_mako"], x["closer"], x["setter"], "", "", "",
              cuenta[(x["lead_id"], x["reunion"])], "sí" if cuenta[(x["lead_id"], x["reunion"])] > 1 else "no"] for x in D.reuniones]
    filas += [["próxima 14 días", x["lead_id"], x["reunion"], (hora_art(x["hora_utc"]) or (x["fecha"], ""))[0], (hora_art(x["hora_utc"]) or ("", ""))[1],
               x["estado"], "", "", "", x["hora_utc"], x["origen"], x["vsl_estado"], "", ""] for x in D.proximas]
    escribir_csv(out / f"reuniones-{f}.csv", ["tipo_registro", "lead_id", "reunion", "fecha", "hora_ART", "estado_normalizado", "estado_mako", "closer", "setter",
                 "hora_original_utc", "origen", "estado_vsl_previo", "n_reuniones_mismo_lead_y_tipo", "posible_reprogramacion"], filas)
    # clientes y finanzas (formato largo; MaKo entrega los nombres anonimizados)
    cli_rows, fin_rows = [], []
    for k in ("cartera_estado", "cartera_contacto", "cartera_senal", "agencia_cliente", "agencia_total", "entrega_etapa", "entrega_producto", "cobranza_cliente"):
        t = D.est_t(k)
        if t:
            for fila in t["filas"]:
                for col, val in fila["v"].items():
                    (fin_rows if k == "cobranza_cliente" else cli_rows).append([k, fila["k"], col, val, "Registrado sin corroboración", "USD según MaKo; moneda original no disponible" if col in ("inversion", "vendido", "cobrado_total", "pendiente", "proxima_monto", "deuda_vencida_usd", "costo_consulta") else ""])
    escribir_csv(out / f"clientes-{f}.csv", ["fuente", "clave_anonimizada", "campo", "valor", "disponibilidad", "nota"], cli_rows)
    N = getattr(D, "norm", None)
    for w in [w for w in D.vent if w != "ayer_previo"]:
        for col, val in ((N or {}).get("finanzas", {}).get("flujo", {}).get(w) or {}).items():
            fin_rows.append(["modelo_unico_flujo", w, col, val, "Registrado sin corroboración" if val is not None else "Desconocido",
                             "referencia de MaKo: no es el pendiente de la ventana" if col.startswith("referencia_") else "registrado en MaKo; no es la contabilidad del negocio"])
        for e in D.filas(w, "pagos_estado"):
            for col, val in e["v"].items():
                fin_rows.append(["pagos_por_vencimiento", f"{w}/{e['k']}", col, val, "Registrado sin corroboración", ""])
    escribir_csv(out / f"finanzas-{f}.csv", ["fuente", "clave", "campo", "valor", "disponibilidad", "nota"], fin_rows)
    # trazabilidad por lead (sin nombres, teléfonos ni emails), pendientes y diccionario de métricas
    N = getattr(D, "norm", None) or {}
    cols_t = ["lead_id", "alta_art", "alta_utc", "alta_fuente", "banda", "etapa", "etapa_key", "negocio", "categoria_atribucion", "origen", "campana_declarada",
              "anuncio_declarado", "visitante_vinculado", "visitante_id", "visitas", "primera_visita", "ultima_visita", "eventos_leidos", "eventos_tope",
              "historial_recortado", "cobertura_historial", "utm_primera_campana", "utm_primera_anuncio", "utm_primera_ts", "utm_ultima_campana",
              "utm_ultima_anuncio", "utm_ultima_ts", "utm_primera_previa_anuncio", "utm_primera_previa_ts", "utm_ultima_previa_anuncio", "utm_ultima_previa_ts",
              "interacciones_previas", "interacciones_mismo_dia", "interacciones_posteriores", "referencia_captura", "anuncios_utm_distintos", "pageviews_fbclid_sin_utm", "coincidencia", "coincidencia_clase",
              "plays_registrados", "autoplay", "retencion_max_pct", "video_ids", "fecha_reserva", "booking_uid", "fecha_r1", "asistencia_r1", "calificado",
              "cobrado_registrado_usd", "pago_registrado"]
    escribir_csv(out / f"trazabilidad-{f}.csv", cols_t, [[x.get(c) for c in cols_t] for x in N.get("leads", [])])
    escribir_csv(out / f"pendientes-{f}.csv", ["area", "item", "estado", "evidencia", "operacion", "responsable"],
                 [[x[c] for c in ("area", "item", "estado", "evidencia", "operacion", "responsable")] for x in getattr(D, "pendientes", [])])
    rech_k = {m for m, _, _ in getattr(D, "rechazos", [])}
    escribir_csv(out / f"diccionario-{f}.csv", ["clave", "bloque", "etiqueta", "formato", "estado_hoy", "regla"],
                 [[m_["clave"], m_["bloque"], m_["etiqueta"], m_["fmt"], "rechazada en alguna ventana" if m_["clave"] in rech_k else "vigente",
                   "valor = numerador ÷ denominador × k cuando hay ambos; «sin dato» si falta alguno; ninguna cifra se promedia entre días"] for m_ in METRICAS])
    # cambios, calidad de datos, datos
    cambios = construir_cambios(D, corr, hoy, ahora)
    (out / f"cambios-{f}.json").write_text(json.dumps(cambios, ensure_ascii=False, indent=1), encoding="utf-8")
    cal = {"extractor": VERSION, "fecha_corte": f, "estado_extraccion": estado, "cobertura": D.cov.entradas, "resumen_cobertura": D.cov.resumen(),
           "consultas_truncadas_sin_recuperar": [x["etq"] for x in D.registro if x["tipo"] == "dash" and (x.get("fuera") or 0) > 0 and x["etq"] not in superadas(D)],
           "consultas_con_error": [x for x in D.registro if not x.get("ok")], "conciliacion_leads": getattr(D, "conciliacion_leads", {}),
           "fuentes_atrasadas": V4.fuentes_vencidas(D),
           "ratios_no_reproducibles": V4.verificar_ratios({k: {w: {"valor": v_[0], "numerador": v_[1], "denominador": v_[2]} for w, v_ in d.items()} for k, d in MET.items()}),
           "campanas_sin_regla": CL.sin_regla, "clasificacion_confirmada_por": CL.confirmado_por, "alertas_internas": (D.validacion or {}).get("alertas", []),
           "disponibilidad_estados": DISPONIBILIDAD, "universo_leads": D.universo_meta,
           "control_reporte": getattr(D, "control", None),
           "consultas": N.get("consultas"), "conciliaciones": N.get("conciliaciones"), "metricas_rechazadas": [list(x) for x in getattr(D, "rechazos", [])],
           "bordes_utc_art": N.get("bordes_utc_art"), "reuniones_cobertura": N.get("reuniones"), "pendientes_resumen": PEND.resumen(getattr(D, "pendientes", [])),
           "faltantes_dependen_de_terceros": [dict(zip(("dato", "fuentes", "motivo", "tipo", "quien", "como"), g)) for g in GAPS6],
           "nombres_repetidos_en_tabla": duplicados_resueltos(D)}
    (out / f"calidad-datos-{f}.json").write_text(json.dumps(cal, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (out / f"datos-{f}.json").write_text((out / "datos.json").read_text(encoding="utf-8"), encoding="utf-8")
    # resumen ejecutivo independiente (se entiende sin abrir el reporte)
    (out / f"resumen-{f}.md").write_text(resumen_ejecutivo(D, MET, N, hoy, estado, cli, cambios), encoding="utf-8")
    man = {"extractor": VERSION, "fecha_corte": f, "generado": ahora.isoformat(), "zona_horaria": "America/Argentina/Buenos_Aires",
           "estado_extraccion": estado, "llamadas": cli.llamadas, "cobertura": D.cov.resumen(),
           "errores": [x for x in D.registro if not x.get("ok")], "consultas_truncadas_sin_recuperar": cal["consultas_truncadas_sin_recuperar"],
           "control_reporte_ok": (getattr(D, "control", None) or {}).get("ok"),
           "consultas": N.get("consultas"), "metricas_rechazadas": sorted({m for m, _, _ in getattr(D, "rechazos", [])}),
           "conciliaciones": {e: sum(1 for c in N.get("conciliaciones", []) if c["estado"] == e) for e in ("concilia", "diferencia explicada", "NO concilia", "no verificable")},
           "pendientes": PEND.resumen(getattr(D, "pendientes", [])),
           "fuentes_consultadas": sorted({x.get("op") or x["etq"].split("|")[0] for x in D.registro}),
           "archivos_generados": [], "notas": D.notas}
    return man


ARCHIVOS_V4 = ["reporte", "resumen", "kpi", "anuncios", "oportunidades", "reuniones", "clientes", "finanzas", "trazabilidad", "pendientes", "diccionario",
               "calidad-datos", "datos", "datos-completo", "cambios", "historico", "validacion", "manifest"]


def superadas(D):
    """Consultas truncadas que se reemplazaron por una versión partida/filtrada completa (el detalle sí se recuperó)."""
    out = set()
    for w, tablas in D.w.items():
        for k in ("meta_conjunto", "meta_anuncio"):
            if tablas.get(k, {}).get("particionado") and tablas[k].get("completa"):
                out.add(f"{k}|{w}")
        for k in ("guion_retencion", "guion_resultado"):
            t = tablas.get(k)
            if t and t.get("solo_negocio") and not t.get("fuera"):
                out.add(f"{k}|{w}")
    return out


def estado_extraccion(D):
    reg = getattr(D, "registro", []) or []
    err = [x for x in reg if not x.get("ok")]
    sup = superadas(D)
    trunc = [x for x in reg if x["tipo"] == "dash" and (x.get("fuera") or 0) > 0 and x["etq"] not in sup]
    r = D.cov.resumen()
    if len(err) > 20 or not D.universo:
        return "fallida"
    if err or trunc or r["truncadas"] or r["no_coinciden"] or r["con_errores"]:
        return "parcial"
    return "completa"


# ============================================================================= V4-a2: bloques sobre la capa normalizada (mako_norm)
def leads_ventana(N, D, w):
    d, h = (x.isoformat() for x in D.vent[w])
    return [f for f in N["leads"] if d <= f["alta_art"] <= h]


def dimN(D, w, dim, clave):
    """Valor de una dimensión del lead (marca, etapa, asistencia) en una ventana, desde la capa normalizada. None si no hay capa o ventana."""
    N = getattr(D, "norm", None)
    dm = ((N or {}).get("dimensiones") or {}).get(w)
    if not dm:
        return None
    return dm[dim].get(clave, 0)


def bloque_salidas(D, N):
    """Etapa actual, marca de calificación y asistencia: tres dimensiones distintas. Ninguna es venta, cliente perdido ni pérdida confirmada."""
    if not N:
        return []
    ws = [w for w in ("ult7", "ult28", "mes_actual", "ult90") if w in D.vent]
    dm = N["dimensiones"]
    L = ["", "### Etapa, calificación y asistencia (tres dimensiones distintas del lead; por fecha de alta, hora Argentina)", "",
         "La **etapa** es dónde está hoy el lead en el CRM. La **marca de calificación** es un campo individual (sí / no explícito / pendiente de marcar) y no depende de la etapa. "
         "La **asistencia** es lo registrado sobre la R1. Cada tabla suma el universo de leads de la ventana. **Ninguna es una venta ni una pérdida confirmada**: "
         "venta cerrada = al menos un pago efectivo y los cobros reales los carga Eva; la pérdida de un lead solo la confirma Joan.", ""]
    L += ["**1. Marca de calificación**", ""]
    filas = [[etq] + [fnum(dm[w]["marca"][k]) for w in ws] for etq, k in (("Calificado «sí»", "sí"), ("No calificado, marcado explícitamente «no»", "no"), ("Pendiente de marcar", "pendiente"))]
    filas.append(["**Universo (suma)**"] + [fnum(dm[w]["universo"]) for w in ws])
    L += tabla_md(["Marca"] + [ETIQ[w] for w in ws], filas)
    L += ["", "**2. Asistencia a la R1**", ""]
    filas = [[k] + [fnum(dm[w]["asistencia"][k]) for w in ws] for k in NORM.ASISTENCIA_ESTADOS]
    filas.append(["**Universo (suma)**"] + [fnum(dm[w]["universo"]) for w in ws])
    def piso(w):
        a = dm[w]["asistencia"]
        return a["asistió"], a["asistió"] + a["no vino"], a["asistió"] + a["sin marcar (la reunión ya pasó)"] + a["aún no ocurrió"], dm[w]["universo"]
    filas.append(["Asistentes ÷ leads: piso (todo lo sin marcar cuenta como «no asistió»)"] + [pct_txt(piso(w)[0], piso(w)[3]) for w in ws])
    filas.append(["Asistentes ÷ leads: techo (lo sin marcar y lo que aún no ocurrió cuentan como «asistió»)"] + [pct_txt(piso(w)[2], piso(w)[3]) for w in ws])
    filas.append(["Asistentes ÷ reuniones con resultado marcado (asistió + no vino)"] + [pct_txt(piso(w)[0], piso(w)[1]) if piso(w)[1] >= 3 else "base<3" for w in ws])
    L += tabla_md(["Asistencia"] + [ETIQ[w] for w in ws], filas)
    L += ["", "La diferencia entre agendados y asistentes **no es una pérdida confirmada**: hay reuniones sin marcar, reuniones que aún no ocurrieron, cancelaciones y reprogramaciones desconocidas "
          "(la fecha de la reunión se pisa al reagendar) y cohortes que no maduraron. Hasta que se marquen, el resultado es el rango piso–techo.", "", "**3. Etapa actual**", ""]
    etapas = sorted({e for w in ws for e in dm[w]["etapa"]}, key=lambda e: -dm["ult28"]["etapa"].get(e, 0) if "ult28" in dm else 0)
    filas = [[e] + [fnum(dm[w]["etapa"].get(e, 0)) for w in ws] for e in etapas]
    filas.append(["**Universo (suma)**"] + [fnum(dm[w]["universo"]) for w in ws])
    L += tabla_md(["Etapa actual"] + [ETIQ[w] for w in ws], filas)
    for w in [x for x in ("ult28", "ult90") if x in dm]:
        d_ = dm[w]
        L += ["", f"**4. Etapa × marca de calificación — {ETIQ[w]}**", ""]
        filas = [[e] + [fnum(d_["etapa_x_marca"].get(f"{e}|{m}", 0)) for m in NORM.MARCAS] + [fnum(d_["etapa"].get(e, 0))] for e in sorted(d_["etapa"], key=lambda e: -d_["etapa"][e])]
        filas.append(["**Total**"] + [fnum(d_["marca"][m]) for m in NORM.MARCAS] + [fnum(d_["universo"])])
        L += tabla_md(["Etapa actual", "Marca «sí»", "Marca «no»", "Pendiente", "Total"], filas)
        L += ["", f"**5. Etapa × asistencia — {ETIQ[w]}**", ""]
        filas = [[e] + [fnum(d_["etapa_x_asistencia"].get(f"{e}|{a}", 0)) for a in NORM.ASISTENCIA_ESTADOS] + [fnum(d_["etapa"].get(e, 0))] for e in sorted(d_["etapa"], key=lambda e: -d_["etapa"][e])]
        filas.append(["**Total**"] + [fnum(d_["asistencia"][a]) for a in NORM.ASISTENCIA_ESTADOS] + [fnum(d_["universo"])])
        L += tabla_md(["Etapa actual"] + list(NORM.ASISTENCIA_ESTADOS) + ["Total"], filas)
    d28 = dm.get("ult28")
    if d28:
        desc_nv = d28["etapa_x_asistencia"].get("Descalificado|no vino", 0)
        desc_n = d28["etapa"].get("Descalificado", 0)
        L += ["", f"**Lectura.** En 28 días, {fnum(desc_nv)} de los {fnum(desc_n)} leads que hoy están en la etapa «Descalificado» figuran «no vino» en la asistencia: la etapa y la asistencia pueden estar relacionadas en el CRM "
              "(no se sabe qué regla mueve al lead a esa etapa; pendiente de confirmar con Joan), por eso **«Descalificado» no se toma como descalificación comercial ni como cliente perdido**. "
              "«Seguimientos» y «No responde» son etapas actuales: no se interpretan como pérdida definitiva (sin confirmar por Joan)."]
    L += ["", "**Ventas cerradas confirmadas: no verificables** hasta incorporar los cobros de Eva. Por eso no se informa ninguna tasa «calificados → venta» ni una «pérdida» expresada como porcentaje de los calificados.", ""]
    return L


def estado_conc_txt(c):
    return {"concilia": "concilia", "diferencia explicada": "diferencia explicada", "NO concilia": "**NO concilia → métrica rechazada**",
            "no verificable": "no verificable"}[c["estado"]]


def bloque_conciliaciones(D, N):
    L = ["", "### 1.4 Conciliaciones entre secciones (identidades que deben cerrar)", "",
         "Cada celda es el residuo de una identidad (obtenido − esperado): **ok** = cierra; **Δ** = no cierra y la métrica afectada queda **rechazada** (sin valor) en esa ventana; "
         "**explicada** = hay una diferencia con causa documentada. Todas las secciones leen la misma capa de datos normalizados.", ""]
    ws = [w for w in VENTANAS_TABLERO if w in D.vent]
    fam = {}
    for c in N["conciliaciones"]:
        w = next((x for x in sorted(ws, key=len, reverse=True) if c["id"].endswith("_" + x)), None)
        t = c["titulo"][: c["titulo"].rindex(" (")] if w and " (" in c["titulo"] else c["titulo"]
        fam.setdefault(t, {})[w or "global"] = c
    def celda_c(c):
        if c is None:
            return "—"
        f_ = "usd" if c.get("unidad") == "usd" else "n"
        if c["estado"] == "concilia":
            return "ok"
        if c["estado"] == "no verificable":
            return "s/d"
        d_ = fnum(c["residuo"], f_)
        return ("explicada " if c["estado"] == "diferencia explicada" else "**Δ ") + d_ + ("" if c["estado"] == "diferencia explicada" else "**")
    filas = [[t] + [celda_c(x.get(w)) for w in ws] + [celda_c(x.get("global"))] for t, x in fam.items()]
    L += tabla_md(["Identidad"] + [ETIQ[w] for w in ws] + ["Global"], filas)
    malas = [c for c in N["conciliaciones"] if c["estado"] in ("NO concilia", "diferencia explicada")]
    if malas:
        L += ["", "Detalle de las identidades que no cierran o cierran con diferencia explicada:", ""]
        filas = []
        for c in malas:
            f_ = "usd" if c.get("unidad") == "usd" else "n"
            partes = "; ".join(f"{k}: {fnum(n(v_), f_) if v_ is not None else 'sin dato'}" for k, v_ in c["partes"])
            filas.append([c["titulo"], partes, fnum(n(c["esperado"]), f_), fnum(n(c["obtenido"]), f_), fnum(n(c["residuo"]), f_), estado_conc_txt(c), c["nota"] or ""])
        L += tabla_md(["Identidad", "Partes", "Esperado", "Obtenido", "Residuo", "Estado", "Nota"], filas)
    rech = N["rechazadas"]
    if rech:
        L += ["", "**Métricas rechazadas por no conciliar:** " + "; ".join(f"{k} ({v_[0]})" for k, v_ in rech.items())]
    else:
        L += ["", "Ninguna métrica rechazada: todas las identidades verificables cierran o tienen la diferencia explicada."]
    return L


def estado_calculo(D, MET, k, w):
    """Estado de una métrica en una ventana: calculada | rechazada | no calculable (denominador 0) | sin dato."""
    if rechazada(D, k, w):
        return "rechazada (no concilia)"
    val, num_, den = MET[k].get(w, (None, None, None))
    if val is not None:
        return "calculada"
    if num_ is not None and den == 0:
        return "no calculable (denominador 0)"
    return "sin dato (la fuente no lo devolvió)"


def bloque_estados_calculo(D, MET):
    ws = [w for w in ("ult7", "ult28", "ult90") if w in D.vent]
    estados = ["calculada", "rechazada (no concilia)", "no calculable (denominador 0)", "sin dato (la fuente no lo devolvió)"]
    L = ["", "**Estado de cálculo de las métricas del tablero.** Cuatro estados distintos que no se mezclan: *rechazada* = hay datos pero una identidad no cierra (con la conciliación que lo prueba); "
         "*no calculable (denominador 0)* = el ratio no tiene población; *sin dato* = la fuente no lo devolvió (nunca se muestra como 0). Aparte, las métricas **no calculables por falta de información** "
         "(no son inconsistencias: falta que alguien aporte los datos):", ""]
    cnt = {w: Counter(estado_calculo(D, MET, m_["clave"], w) for m_ in METRICAS if m_["clave"] not in METRICAS_STOCK) for w in ws}
    L += tabla_md(["Estado"] + [ETIQ[w] for w in ws], [[e] + [cnt[w].get(e, 0) for w in ws] for e in estados])
    L += [""] + tabla_md(["Métrica no calculable", "Motivo", "Qué falta", "Quién lo aporta"], [[x["metrica"], x["motivo"], x["falta"], x["quien"]] for x in NORM.NO_CALCULABLES])
    return L


def bloque_conciliacion_leads(D):
    N = D.norm
    ws = [w for w in ("ayer", "ult7", "ult28", "mes_actual", "ult90") if w in D.vent]
    L = ["", "### 1.3 Conciliación leads ↔ anuncios (universo, atribución y exclusiones)", "",
         "**Universo:** todos los leads de la lista de MaKo (todas las bandas, incluidos descartados), con la fecha de alta en **hora Argentina** "
         "(la lista informa solo el día UTC, sin hora; la fecha Argentina se toma del Dashboard, que agrupa por el día del negocio). "
         "La atribución sale de la ficha del lead (`anuncio_de_origen`: campaña + anuncio, último contacto declarado). Exclusiones: ninguna; los leads sin anuncio se muestran como categoría.", ""]
    cats = sorted({k for w in ws for k in N["atribucion"][w]["categorias"]})
    filas = [[k] + [N["atribucion"][w]["categorias"].get(k, 0) for w in ws] for k in cats]
    filas.append(["**Universo (suma de categorías)**"] + [N["atribucion"][w]["universo"] for w in ws])
    filas.append(["Total leads del Dashboard (por alta)"] + [fnum(N["atribucion"][w]["total_dashboard"]) for w in ws])
    filas.append(["Diferencia universo − Dashboard"] + [fnum(N["atribucion"][w]["universo"] - N["atribucion"][w]["total_dashboard"])
                                                       if N["atribucion"][w]["total_dashboard"] is not None else "sin dato" for w in ws])
    L += tabla_md(["Categoría"] + [ETIQ[w] for w in ws], filas)
    f2 = []
    for w in ws:
        a = N["atribucion"][w]
        f2.append([ETIQ[w], a["atribuidos_lista"], a["sin_atribucion_lista"], a["atribuidos_dashboard"], a["sin_dato_dashboard"],
                   "sí" if a["dashboard_truncado"] else "no", fnum(a["leads_meta_reportados"])])
    L += ["", "Atribuidos y sin atribuir, lista contra filas por anuncio del Dashboard:", ""]
    L += tabla_md(["Ventana", "Atribuidos (lista)", "Sin atribución (lista)", "Atribuidos (filas por anuncio del Dashboard)", "Fila «(sin dato)» del Dashboard",
                   "Tabla truncada", "Leads que reporta Meta (otro universo)"], f2)
    b = N["bordes_utc_art"]
    L += ["", "**UTC frente a hora Argentina.** Un lead creado entre las 21:00 y las 24:00 de Argentina figura con el día siguiente en la lista (UTC). "
          "Leads cuyo día UTC y día Argentina caen en lados distintos del borde de una ventana (así la lista en UTC daba un lead de más en 28 días frente al Dashboard):", ""]
    L += tabla_md(["Ventana", "Lead", "Día UTC (lista)", "Día Argentina (Dashboard)", "Contado por"],
                  [[ETIQ[x["ventana"]], x["lead_id"], x["alta_utc"], x["alta_art"], x["cuenta_en"]] for x in b]) if b else ["Ningún lead cambia de ventana por la diferencia horaria."]
    sin_verif = len(getattr(D, "alta_art_faltan", []) or [])
    L += ["", f"Leads con fecha Argentina verificada: {len(getattr(D, 'alta_art', {}))}; sin verificar (se usó el día UTC): {sin_verif}.",
          "Lectura: «atribuidos» no es el total de leads; la diferencia son los leads sin anuncio (Cal.com directo, landing sin identificador, carga manual). "
          "Los «leads que reporta Meta» son eventos del píxel, no registros del CRM: no se concilian con los leads de MaKo."]
    D.conciliacion_leads = {w: N["atribucion"][w] for w in ws}
    return L


def bloque_consultas(D, N):
    c = N["consultas"]
    L = ["", "### Estado de las fuentes (contador único de consultas)", "",
         f"Consultas realizadas: **{c['total']}** (Dashboard {c['dashboard']}, de ellas {c['dashboard_filtradas']} con filtro por campaña/página · operaciones {c['operaciones']}). "
         f"Con error: **{c['con_error']}**. Llamadas HTTP incluidos reintentos: {c['llamadas_http']}. Es el único contador del reporte: la cobertura (1.2), el manifest y este cierre coinciden.", ""]
    L += tabla_md(["Operación", "Consultas"], [[k, v_] for k, v_ in c["por_operacion"].items()])
    reg = getattr(D, "registro", []) or []
    mal = [r for r in reg if not r.get("ok")]
    if mal:
        L += ["", "Consultas con error:", ""] + tabla_md(["Tipo", "Consulta", "Estado HTTP", "Error"],
              [[r.get("tipo"), r.get("op") or r.get("etq"), r.get("status"), (r.get("error") or "")[:80]] for r in mal[:30]])
    todas, _ = estado_fuentes(D)
    fechas = sorted({r.get("fecha_respuesta") for _, _, r in todas if isinstance(r, dict) and r.get("fecha_respuesta")})
    if fechas:
        L += ["", f"Respuestas de MaKo fechadas entre {fechas[0]} y {fechas[-1]}."]
    dh = sorted({r.get("datos_hasta") for _, _, r in todas if isinstance(r, dict) and r.get("datos_hasta")})
    if dh:
        L += [f"Datos disponibles hasta: {dh[-1]} (Meta llega con un día de atraso)."]
    return L


def bloque_calendario(D, N):
    """Cobertura temporal real de cada fuente de reuniones, R1 y R2."""
    rc = N["reuniones"]
    L = ["", "### Cobertura temporal real de cada fuente de reuniones", "",
         f"El calendario del CRM (`llamadas_del_equipo`) devuelve {rc.get('filas')} reuniones entre **{rc.get('calendario_desde')}** y **{rc.get('calendario_hasta')}** "
         f"(tipos: {rc.get('por_tipo')}). `metricas_negocio` y el Dashboard cuentan todas las reuniones con fecha en la ventana, sin ese límite de calendario. "
         "Por eso una ventana que empieza antes del primer día del calendario NO es comparable: no es una diferencia de conteo sino de cobertura.", ""]
    ws = [w for w in VENTANAS_TABLERO if w in D.vent]
    filas = []
    for w in ws:
        d, h = (x.isoformat() for x in D.vent[w])
        sel = [x for x in D.reuniones if x["reunion"] == "R1" and d <= (x["fecha"] or "") <= h]
        cal = {e: len([x for x in sel if x["estado"] == e]) for e in ESTADOS_REUNION}
        mn = lambda k: rep(D, w, "t", k)
        filas.append([ETIQ[w], f"{d} a {h}", rc["ventanas"].get(w), len(sel), fnum(mn("j1_programadas")),
                      f"{cal['Asistió']} / {fnum(mn('j1_realizadas'))}", f"{cal['No vino']} / {fnum(mn('j1_noshow'))}", f"{cal['Sin marcar']} / {fnum(mn('j1_sin_marcar'))}",
                      "comparable" if rc["ventanas"].get(w) == "completa" else "NO comparable (cobertura parcial del calendario)"])
    L += ["**R1** (calendario / `metricas_negocio`):", ""] + tabla_md(["Ventana", "Fechas", "Cobertura del calendario", "Calendario: programadas", "metricas_negocio: programadas",
                                                                      "Asistió (cal. / m.n.)", "No vino (cal. / m.n.)", "Sin marcar (cal. / m.n.)", "Lectura"], filas)
    filas = []
    for w in ws:
        d, h = (x.isoformat() for x in D.vent[w])
        sel = [x for x in D.reuniones if x["reunion"] == "R2" and d <= (x["fecha"] or "") <= h]
        filas.append([ETIQ[w], len(sel), fnum(rep(D, w, "t", "j2_programadas")), fnum(rep(D, w, "t", "j2_realizadas")), fnum(rep(D, w, "t", "j2_noshow")), fnum(rep(D, w, "t", "j2_sin_marcar"))])
    ev = (getattr(D, "tecnico", None) or {}).get("eventos_agenda") or []
    r2 = [e for e in ev if e.get("de_integraciones") == "R2"]
    L += ["", "**R2** (el calendario no devuelve ninguna R2; `metricas_negocio` sí cuenta R2 con fecha):", ""]
    L += tabla_md(["Ventana", "R2 en el calendario", "R2 programadas (m.n.)", "R2 realizadas (m.n.)", "R2 no vino (m.n.)", "R2 sin marcar (m.n.)"], filas)
    cr0 = rc.get("contraste_rango_comun")
    p_cal, p_mn = (cr0["R2"]["programadas"] if cr0 else (None, None))
    if cr0 and p_cal == p_mn:
        diag = (f"**Diagnóstico:** en el rango común del calendario ({cr0['desde']} a {cr0['hasta']}) hay {fnum(p_cal)} R2 en el calendario y {fnum(p_mn)} en `metricas_negocio`: coinciden. "
                "Las R2 que `metricas_negocio` cuenta en ventanas más largas son anteriores al primer día del calendario: es una diferencia de **cobertura temporal**, no de conteo. "
                "Si el calendario listaría una R2 no se pudo probar, porque no hay ninguna dentro de su rango.")
    elif cr0:
        diag = (f"**Diagnóstico:** en el rango común hay {fnum(p_cal)} R2 en el calendario contra {fnum(p_mn)} en `metricas_negocio`: diferencia a investigar (R2 que el calendario no lista).")
    else:
        diag = "**Diagnóstico:** no hay rango común verificable."
    L += ["", diag,
          "Observación aparte (no probada como causa): el tipo de evento de R2 de Cal.com está designado como R2 en Integraciones pero **no está vinculado a una etapa del CRM** "
          f"(`listar_eventos_agenda`: vinculado = {r2[0]['vinculado'] if r2 else 'sin dato'}); si una R2 futura no aparece en el calendario, ese vínculo es el primer lugar donde mirar. "
          "El responsable técnico puede revisarlo; este reporte no lo modifica."]
    cr = rc.get("contraste_rango_comun")
    if cr:
        L += ["", f"**Contraste en el rango común {cr['desde']} a {cr['hasta']}** (donde el calendario sí cubre):", ""]
        filas = [[f"R1 {k.replace('_', ' ')}", c_, fnum(m_), "coincide" if c_ == m_ else "DIFIERE"] for k, (c_, m_) in cr["R1"].items()]
        p, m = cr["R2"]["programadas"]
        filas.append(["R2 programadas", p, fnum(m), "coincide" if p == m else "DIFIERE: R2 ausente del calendario"])
        L += tabla_md(["Concepto", "Calendario", "metricas_negocio", "Estado"], filas)
    return L


def construir(D, MET, hoy, ahora, correcciones):
    L = bloque_cabecera(D, hoy, ahora, VERSION)
    prov = dia_provisorio(serie_dia(D))
    if prov:
        L += ["", f"> **Dato provisional de Meta:** el día {prov} figura sin gasto ni impresiones. Todo lo que lo incluya (ayer, 7 días, mes) está incompleto hasta que Meta lo sincronice."]
    L += bloque_indice()
    L += bloque_resumen(D, MET)
    L += bloque_validacion(D, MET, hoy)
    L += bloque_conciliacion(D, MET, hoy)
    L += bloque_historico(D)
    L += bloque_cobertura(D)
    L += bloque_conciliacion_leads(D)
    L += bloque_conciliaciones(D, D.norm)
    L += bloque_estados_calculo(D, MET)
    L += bloque_tablero(D, MET)
    L += bloque_publicidad(D, MET)
    L += bloque_landing(D, MET)
    L += bloque_vsl_permanente(D, D.norm)
    L += bloque_landing_v4(D)
    L += bloque_pixel(D)
    L += bloque_funnel(D, MET)
    L += bloque_reuniones(D, MET, hoy)
    L += bloque_pipeline(D, hoy)
    L += bloque_oportunidades_v4(D, hoy)
    L += bloque_trazabilidad(D, MET, hoy)
    L += bloque_economia(D, MET)
    L += bloque_ingesta_v4(D, hoy)
    L += bloque_clientes(D)
    L += bloque_alertas(D, MET, hoy, correcciones)
    L += bloque_faltantes(D)
    L += bloque_pendientes(D)
    L += bloque_consultas(D, D.norm)
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fecha", help="YYYY-MM-DD: usar como «hoy» (zona Argentina)")
    ap.add_argument("--previo", help="CSV (kpi-AAAA-MM-DD.csv) del reporte anterior. Sin este argumento se busca solo el último reporte válido en salidas/ y salidas/_historial/; "
                    "«ninguno» desactiva la comparación")
    ap.add_argument("--solo-plan", action="store_true")
    ap.add_argument("--reusar", action="store_true", help="desarrollo: rearma los archivos desde la última extracción guardada (sin red)")
    a = ap.parse_args()
    ahora = datetime.now(TZ)
    hoy = date.fromisoformat(a.fecha) if a.fecha else ahora.date()
    vent = ventanas(hoy)
    D = Datos(vent)
    n_det = sum(1 for w in vent for k, s in SPECS.items() if not (w == "ayer_previo" and s["nivel"] != "kpi" and k != "meta_campana") and not (s["nivel"] == "solo28" and w != "ult28"))
    n_ops = sum(len(CON_RANGO) if w != "ayer_previo" else 1 for w in vent)
    total = n_det + n_ops + len(ESTADO) + len(ESTADO_DASH) + 6 + 2 * MAX_LEADS_DETALLE + 60
    if a.solo_plan:
        for k, (d, h) in vent.items():
            print(f"{k:28s} {d} -> {h}")
        print(f"\nLlamadas aproximadas: {total} (~{total * MIN_INTERVALO / 60:.1f} min)")
        return 0
    out = AQUI / "salidas" / hoy.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    cache = out / ".extraccion.pkl"   # solo local (ignorado por git): sirve para iterar sobre el armado sin volver a pedir todo
    if (a.previo or "").lower() == "ninguno":
        ruta_previo, modo_previo = None, "desactivado"
    elif a.previo:
        ruta_previo, modo_previo = a.previo, "explícito"
    else:
        _el, _vs, _ds = HIST.elegir(HIST.candidatos(AQUI / "salidas"), hoy)
        ruta_previo, modo_previo = (_el["ruta"] if _el else None), "automático"
    previo = cargar_previo(ruta_previo)
    if a.reusar and cache.exists():
        with open(cache, "rb") as fh:
            D, st_cl, cli_llamadas, cli_registro = pickle.load(fh)
        CL.id_a_nombre, CL.nombre_a_ids, CL.sin_regla = st_cl
        D.previo = previo
        cli = type("CliSim", (), {"llamadas": cli_llamadas, "registro": cli_registro})()
    else:
        D.previo = previo
        cli = Cliente()
        try:
            extraer(cli, D, hoy)
        except Acceso401 as e:
            print(f"401: {e}", file=sys.stderr)
            return 2
        with open(cache, "wb") as fh:
            pickle.dump((D, (CL.id_a_nombre, CL.nombre_a_ids, CL.sin_regla), cli.llamadas, cli.registro), fh)
    D.registro = cli.registro
    D.ingesta = ING.cargar_todo(AQUI / "entradas")
    D.opor = V4.oportunidades(D, CL, hoy, V4.cargar_estados())
    D.cohortes = V4.cohortes(D.opor, hoy)
    est_com = V4.cargar_estados()
    bandas = {k: e.get("banda") for k, e in (est_com.get("etapas") or {}).items()}
    D.norm = NORM.construir(D, CL, ci, p2p_gasto, desc_gasto, [w for w in VENTANAS_TABLERO if w in D.vent],
                            getattr(cli, "llamadas", None), bandas)
    MET = calcular_metricas(D)
    D.rechazos = NORM.rechazar(MET, D.norm, list(D.vent))
    D.pendientes = PEND.matriz(D, D.norm)
    rows = filas_csv(D, MET)
    corr = correcciones_vs_previo(ruta_previo, rows) if ruta_previo else None
    hoy_leer = HIST.datos_de_hoy(rows, {w: (d_.isoformat(), h_.isoformat()) for w, (d_, h_) in D.vent.items()})
    D.historia = (HIST.analizar(AQUI / "salidas", hoy, hoy_leer["metricas"], hoy_leer["ventanas"], hoy_leer["serie"], VERSION,
                                  ruta_previo if modo_previo == "explícito" else None)
                  if modo_previo != "desactivado" else {"modo": "desactivado", "estado": "desactivado", "mensaje": "se pidió no comparar", "elegido": None, "versiones": [], "descartados": [], "candidatos": 0})
    D.historia["modo"] = modo_previo
    met_json = {k: {w: {"valor": x[0], "numerador": x[1], "denominador": x[2]} for w, x in vs.items()} for k, vs in MET.items()}
    for _pasada in (1, 2):   # 2.ª pasada: la matriz de pendientes lee el resultado de los controles (una incidencia no se declara resuelta si un control sigue en falla)
        md = construir(D, MET, hoy, ahora, corr)
        D.control = CTRL.revisar(md, [m_["etiqueta"] for m_ in METRICAS])
        D.consistencia = CONS.verificar(md, D.norm, {w: v_ for w, v_ in D.vent.items() if w != "ayer_previo"}, out=out, metricas=met_json,
                                        etiquetas={m_["clave"]: m_["etiqueta"] for m_ in METRICAS}, no_calculables=NORM.NO_CALCULABLES)
        if _pasada == 1:
            D.pendientes = PEND.matriz(D, D.norm)
    D.control["consistencia"] = D.consistencia
    D.control["ok"] = D.control["ok"] and D.consistencia["ok"]
    md += "\n".join(["", "## I. Controles automáticos sobre este reporte", "",
                     f"**Resultado global: {'OK' if D.control['ok'] else 'REVISAR'}.** Control 1 (misma etiqueta, misma ventana): leídas {len(CTRL.tablas(md))} tablas; métricas con dos valores distintos en secciones distintas: "
                     f"**{len(D.control['conflictos_de_valores'])}** · frases que ya no son válidas: **{len(D.control['frases_prohibidas'])}** · encabezados numerados duplicados: **{len(D.control['numeracion_duplicada'])}**. "
                     "Ese control solo compara filas con la misma etiqueta; por eso se agregan los siguientes, que comparan los textos y las tablas contra la capa normalizada y los archivos de salida. "
                     "Un control que no verificó nada cuenta como falla («sin cobertura»).", ""] +
                    [f"| {c['grupo']} | {c['descripcion']} | {c['verificados']} | {c['estado']} |" for c in D.consistencia["controles"]][:0] + [""])
    fil_c = [[c["grupo"], c["descripcion"], c["verificados"], c["estado"] if c["estado"] == "ok" else f"**{c['estado']}**"] for c in D.consistencia["controles"]]
    md += "\n".join(tabla_md(["Control", "Qué verifica", "Comprobaciones", "Estado"], fil_c)) + "\n"
    for c in D.consistencia["controles"]:
        for f_ in c["fallas"]:
            md += f"- [{c['id']}] {f_}\n"
    for c in D.control["conflictos_de_valores"]:
        md += f"- {c['metrica']} ({c['ventana']}): {c['valores']}\n"
    for x in D.control["frases_prohibidas"]:
        md += f"- línea {x['linea']}: {x['motivo']}\n"
    if not a.reusar:   # nunca se sobrescribe un corte ya generado: la versión anterior pasa a versiones/
        D.historia["version_archivada"] = HIST.archivar_version_previa(out, hoy.isoformat(), VERSION)
    (out / "reporte.md").write_text(md, encoding="utf-8")
    with open(out / "datos.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["ventana", "fuente", "tipo", "clave", "metrica", "valor", "numerador", "denominador"])
        wr.writerows(rows)
    with open(out / "kpi.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["ventana", "fuente", "tipo", "clave", "metrica", "valor", "numerador", "denominador"])
        wr.writerows(r for r in rows if r[1] in ("metrica", "ventana", "serie_dia"))
    (out / "datos.json").write_text(json.dumps(exportar_json(D, MET, hoy, ahora, serie_dia(D)), ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    raw = {"extraido": ahora.isoformat(), "version": VERSION, "ventanas": {k: [str(x) for x in v_] for k, v_ in vent.items()},
           "tablas": {w: {k: r for k, r in ops.items() if isinstance(r, dict) and "cols" in r} for w, ops in D.w.items()},
           "estado": {k: r for k, r in D.estado.items() if isinstance(r, dict) and "cols" in r}, "pipeline": D.pipeline,
           "llamadas": cli.llamadas}
    (out / "raw.json").write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(out / f"oportunidades-{hoy.isoformat()}.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=V4.COLS_OPORT)
        wr.writeheader()
        wr.writerows(D.opor)
    estado = estado_extraccion(D)
    cob = {"extractor": VERSION, "cobertura": D.cov.entradas, "resumen": D.cov.resumen(),
           "consultas": D.registro, "universo_leads": D.universo_meta,
           "clasificacion": {"confirmado_por": CL.confirmado_por, "campanas_sin_regla": CL.sin_regla}}
    (out / "cobertura.json").write_text(json.dumps(cob, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (out / "conciliacion_leads.json").write_text(json.dumps(getattr(D, "conciliacion_leads", {}), ensure_ascii=False, indent=1), encoding="utf-8")
    man = escribir_v4(out, D, MET, rows, md, hoy, ahora, estado, corr, cli)
    f_ = hoy.isoformat()
    esperados = [f"{k}-{f_}" + V4.ext_de(k) for k in ARCHIVOS_V4]
    previos = [k for k in ARCHIVOS_V4 if k not in ("manifest", "validacion")]
    # 1) informe de validación: se genera con los datos reales de ESTA corrida (pruebas ejecutadas ahora, consultas, cobertura, controles)
    man["archivos_generados"] = [e for e in esperados if (out / e).exists() or e.startswith(("manifest", "validacion"))]
    man["archivos_faltantes"] = [e for e in esperados if not (out / e).exists() and not e.startswith(("manifest", "validacion"))]
    man["problemas_de_salidas"] = V4.verificar_salidas(out, f_, previos)
    man["claves_repetidas_datos_completo"] = V4.claves_repetidas_csv(out / f"datos-completo-{f_}.csv") if (out / f"datos-completo-{f_}.csv").exists() else None
    pruebas = VAL.ejecutar_pruebas(AQUI)
    man["pruebas"] = {k: pruebas[k] for k in ("ejecutadas", "ok", "fallas", "errores", "omitidas")}
    series = HIST.verificar_series(getattr(D, "historia", None), f_)
    man["series_diarias"] = {"estado": series[0], "detalle": series[1]}
    (out / f"validacion-{f_}.md").write_text(VAL.informe(f_, man, pruebas, getattr(D, "consistencia", None), getattr(D, "historia", None), series, duplicados_resueltos(D)), encoding="utf-8")
    # 2) verificación final de los archivos del manifiesto (ya con el informe de validación) y huellas para la entrega
    man["problemas_de_salidas"] = V4.verificar_salidas(out, f_, [k for k in ARCHIVOS_V4 if k != "manifest"])
    man["archivos_faltantes"] = [e for e in esperados if not (out / e).exists() and not e.startswith("manifest")]
    man["archivos_detalle"] = ENT.huellas(out, [e for e in esperados if not e.startswith("manifest")])
    if man["problemas_de_salidas"]:
        man["estado_extraccion"] = "parcial" if man["estado_extraccion"] == "completa" else man["estado_extraccion"]
    if man["archivos_faltantes"] or any(e != "manifest" and (out / e).exists() and (out / e).stat().st_size == 0 for e in man["archivos_generados"]):
        man["estado_extraccion"] = "parcial" if man["estado_extraccion"] == "completa" else man["estado_extraccion"]
        man["notas"] = list(man["notas"]) + ["Faltan archivos de salida o hay archivos vacíos"]
    if pruebas.get("ok") is False:
        man["notas"] = list(man["notas"]) + ["Las pruebas automáticas locales FALLARON durante esta corrida: ver validacion-*.md"]
    (out / f"manifest-{hoy.isoformat()}.json").write_text(json.dumps(man, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    entrega = ENT.plan(out, f_)      # ¿está TODO lo del manifiesto disponible y con la huella correcta para subir a Drive?
    man["entrega_completa"] = entrega["ok"]
    man["entrega_problemas"] = entrega["problemas"]
    (out / f"manifest-{hoy.isoformat()}.json").write_text(json.dumps(man, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    if not entrega["ok"]:
        print("ATENCIÓN: entrega incompleta: " + "; ".join(entrega["problemas"]))
    if not a.reusar:
        D.historia["copias_en_historial"] = HIST.registrar_en_historial(AQUI / "salidas", out, hoy.isoformat(), VERSION)
    print(f"Listo ({cli.llamadas} llamadas, extracción {estado}): {out}/reporte.md y datos.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
