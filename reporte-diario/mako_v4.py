"""Módulos de la V4 del reporte diario de Código Inmobiliario (solo lectura).

Los usa mako_extract.py (que sigue siendo el punto de entrada). Contiene:
- Clasificador: negocio (CI / P2P / desconocido) por ID estable de campaña.
- Cobertura: registro de qué se pidió, qué volvió y qué quedó afuera.
- partir_meta(): recupera conjuntos y anuncios completos partiendo la consulta por campaña
  (la API del Dashboard no tiene paginación: el tope es 50 filas por consulta).
- universo_leads() / conciliar_leads(): conciliación anuncio ↔ leads desde la lista completa de leads.

Sin dependencias externas. Ninguna función de acá hace pedidos que no sean GET de lectura.
"""
import json
import re
from pathlib import Path

CI, P2P, DESC = "CI", "P2P", "desconocido"
AQUI = Path(__file__).resolve().parent
LIM = 50
META7 = "gasto,impresiones,clics,leads,agendas,vistas_landing,anuncios"
PISTA_P2P = re.compile(r"p2p", re.I)


def num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def suma(vals):
    v = [num(x) for x in vals if num(x) is not None]
    return sum(v) if v else None


# ----------------------------------------------------------------------------- clasificación por ID
class Clasificador:
    """Negocio por ID de campaña. El nombre solo sirve de pista (nunca decide)."""

    def __init__(self, cfg=None):
        cfg = cfg or {}
        self.version = cfg.get("version")
        self.confirmado_por = cfg.get("confirmado_por", "pendiente")
        self.camp = {str(k): (v.get("negocio") if isinstance(v, dict) else v) for k, v in (cfg.get("campanas") or {}).items()}
        self.paginas = cfg.get("paginas") or {}
        self.nombre_a_ids = {}   # nombre -> {ids}
        self.id_a_nombre = {}
        self.sin_regla = {}      # id -> nombre de campañas vistas sin regla
        self.sin_archivo = False

    @classmethod
    def desde_archivo(cls, ruta=None):
        ruta = Path(ruta) if ruta else AQUI / "clasificacion_negocio.json"
        try:
            return cls(json.loads(ruta.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            c = cls({})
            c.sin_archivo = True   # sin configuración todo queda «desconocido» y el reporte lo avisa
            return c

    def registrar(self, cid, nombre):
        if cid in (None, ""):
            return
        cid = str(cid)
        self.id_a_nombre[cid] = nombre
        self.nombre_a_ids.setdefault(nombre, set()).add(cid)
        if cid not in self.camp:
            self.sin_regla[cid] = nombre

    def por_id(self, cid):
        return self.camp.get(str(cid), DESC) if cid not in (None, "") else DESC

    def por_nombre(self, nombre):
        """Solo resuelve nombres vistos con su ID; un nombre con dos IDs de distinto negocio o desconocido -> desconocido."""
        ids = self.nombre_a_ids.get(nombre)
        if not ids:
            return DESC
        negs = {self.por_id(i) for i in ids}
        return negs.pop() if len(negs) == 1 else DESC

    def pista_nombre(self, nombre):
        return P2P if PISTA_P2P.search(nombre or "") else None

    def pagina(self, url):
        """-> 'gracias' | CI | P2P | desconocido según las reglas de paginas en la configuración."""
        u = (url or "").lower()
        if any(g in u for g in (self.paginas.get("gracias") or [])):
            return "gracias"
        for r in self.paginas.get("reglas") or []:
            if r.get("contiene") and r["contiene"].lower() in u:
                return r.get("negocio", DESC)
        return DESC


# ----------------------------------------------------------------------------- cobertura
class Cobertura:
    """Una entrada por consulta que importa para la completitud (esperado vs recuperado)."""

    def __init__(self):
        self.entradas = []

    def add(self, consulta, ventana, esperado=None, recuperadas=0, paginas=1, unicas=None, duplicadas=0,
            excluidas=0, errores=0, truncadas=0, estado=None, nota=""):
        if estado is None:
            estado = "completa"
            if errores:
                estado = "con errores"
            elif truncadas:
                estado = "TRUNCADA"
            elif esperado is not None and unicas is not None and unicas != esperado:
                estado = "NO COINCIDE"
        self.entradas.append(dict(consulta=consulta, ventana=ventana, esperado=esperado, recuperadas=recuperadas,
                                  paginas=paginas, unicas=unicas if unicas is not None else recuperadas,
                                  duplicadas=duplicadas, excluidas=excluidas, errores=errores, truncadas=truncadas,
                                  estado=estado, nota=nota))

    def resumen(self):
        e = self.entradas
        return {"entradas": len(e), "completas": sum(1 for x in e if x["estado"] == "completa"),
                "truncadas": sum(1 for x in e if x["estado"] == "TRUNCADA"),
                "no_coinciden": sum(1 for x in e if x["estado"] == "NO COINCIDE"),
                "con_errores": sum(1 for x in e if x["estado"] == "con errores")}


# ----------------------------------------------------------------------------- partición por campaña
def _spec(dim, filtros):
    return dict(c="meta", m=META7, dim=dim, nivel="det", fecha=None, lim=LIM, desde_fijo=None, des=None, filtros=filtros)


def _f_camp(nombre):
    return [{"campo": "campana", "valores": [nombre]}]


def _f_camp_conj(nombre, conj):
    return [{"campo": "campana", "valores": [nombre]}, {"campo": "conjunto", "valores": [conj]}]


def partir_meta(cli, D, cov, clasif, ventanas):
    """Reemplaza D.w[w]['meta_conjunto'] y ['meta_anuncio'] por tablas completas partidas por campaña.

    Cada fila queda con campana_id y negocio (por ID). Verifica contra el total de la campaña:
    suma de gasto, cantidad de anuncios distintos y filas que la API dejó fuera (`fuera`)."""
    for w in ventanas:
        if w == "ayer_previo":
            continue
        d, h = (x.isoformat() for x in D.vent[w])
        camp = D.t(w, "meta_campana")
        if not camp:
            cov.add("meta_campana", w, errores=1, estado="con errores", nota="no se pudo leer la tabla de campañas")
            continue
        if camp.get("fuera"):
            cov.add("meta_campana", w, recuperadas=len(camp["filas"]), truncadas=camp["fuera"], nota="campañas fuera del límite")
        for f in camp["filas"]:
            clasif.registrar(f.get("ref"), f["k"])
        tot_cuenta = num((D.t(w, "meta_total") or {}).get("tot", {}).get("gasto"))
        conj_por_camp = {}
        for nivel in ("conjunto", "anuncio"):
            filas, vistos, errores, truncadas, dup, hay_ambiguo = [], {}, 0, 0, 0, 0
            for fc in camp["filas"]:
                cid, cnom = str(fc.get("ref") or ""), fc["k"]
                neg = clasif.por_id(cid)
                t = cli.dash(_spec(nivel, _f_camp(cnom)), d, h, etq=f"meta_{nivel}|campana={cid}|{w}")
                if not t["ok"]:
                    errores += 1
                    continue
                lote = list(t["filas"])
                fuera = t.get("fuera") or 0
                if fuera and nivel == "anuncio":
                    # recupero por conjunto dentro de la campaña (sub-partición)
                    lote = []
                    for cj in conj_por_camp.get(cid, []):
                        t2 = cli.dash(_spec("anuncio", _f_camp_conj(cnom, cj["k"])), d, h, etq=f"meta_anuncio|campana={cid}|conjunto={cj.get('ref')}|{w}")
                        if not t2["ok"]:
                            errores += 1
                            continue
                        for r in t2["filas"]:
                            r["conjunto_id"] = cj.get("ref")
                        lote += t2["filas"]
                        truncadas += t2.get("fuera") or 0
                for r in lote:
                    r["campana_id"], r["campana"], r["neg"] = cid, cnom, neg
                    clave = str(r.get("ref") or ("nombre:" + str(r["k"])))
                    if clave in vistos:
                        dup += 1
                        if vistos[clave]["campana_id"] != cid:
                            r["conflicto_campana"] = True
                            vistos[clave]["conflicto_campana"] = True
                        continue
                    vistos[clave] = r
                    filas.append(r)
                    if nivel == "anuncio" and (num(r["v"].get("anuncios")) or 0) > 1:
                        hay_ambiguo += 1
                if nivel == "conjunto":
                    conj_por_camp[cid] = lote
                # verificación contra el total de la campaña
                g_f = suma(r["v"].get("gasto") for r in lote)
                g_c = num(fc["v"].get("gasto"))
                n_esp = num(fc["v"].get(("anuncios"))) if nivel == "anuncio" else None
                n_ok = len({str(r.get("ref")) for r in lote})
                dif = None if g_f is None or g_c is None else round(g_f - g_c, 2)
                nota = []
                if dif is not None and abs(dif) > 0.05:
                    nota.append(f"gasto de filas {g_f:.2f} vs campaña {g_c:.2f} (dif {dif:+.2f})")
                if fuera and nivel != "anuncio":
                    truncadas += fuera
                cov.add(f"meta_{nivel} · campaña {cid}", w, esperado=int(n_esp) if n_esp is not None else None,
                        recuperadas=len(lote), paginas=1 + (len(conj_por_camp.get(cid, [])) if (fuera and nivel == "anuncio") else 0),
                        unicas=n_ok, truncadas=(fuera if nivel != "anuncio" else 0),
                        nota="; ".join(nota), estado=("NO COINCIDE" if nota else None))
            filas.sort(key=lambda r: -(num(r["v"].get("gasto")) or 0))
            g_tot = suma(r["v"].get("gasto") for r in filas)
            orig = D.w[w].get(f"meta_{nivel}")
            completa = errores == 0 and truncadas == 0 and (tot_cuenta is None or g_tot is None or abs(g_tot - tot_cuenta) < 0.05)
            cov.add(f"meta_{nivel} · suma de campañas vs total de la cuenta", w, esperado=None,
                    recuperadas=len(filas), unicas=len(filas), duplicadas=dup, errores=errores, truncadas=truncadas,
                    estado=("completa" if completa else ("TRUNCADA" if truncadas else ("con errores" if errores else "NO COINCIDE"))),
                    nota=f"gasto filas {g_tot if g_tot is None else round(g_tot, 2)} vs cuenta {tot_cuenta if tot_cuenta is None else round(tot_cuenta, 2)}; "
                         f"consulta sin partir devolvía {len((orig or {}).get('filas', []))} filas y {(orig or {}).get('fuera', 0)} fuera"
                         + (f"; {hay_ambiguo} anuncios con nombre repetido (ID ambiguo)" if hay_ambiguo else ""))
            base = dict(orig) if orig else {"ok": True, "cols": META7.split(","), "tot": {}}
            base.update({"ok": True, "filas": filas, "fuera": 0 if completa else max(truncadas, 1), "particionado": True,
                         "completa": completa, "ambiguos": hay_ambiguo})
            D.w[w][f"meta_{nivel}"] = base
            if orig:
                D.w[w][f"meta_{nivel}_sin_partir"] = orig


# ----------------------------------------------------------------------------- guiones (creativos) por negocio
def partir_guiones(cli, D, cov, clasif, ventanas, specs):
    """Los guiones no traen campaña como columna, pero sí se pueden filtrar por campaña: se piden solo las
    campañas CI (por ID) y se reemplaza la tabla mezclada. Lo que no es CI queda afuera y documentado."""
    for w in ventanas:
        if w == "ayer_previo":
            continue
        d, h = (x.isoformat() for x in D.vent[w])
        camp = D.t(w, "meta_campana")
        if not camp:
            continue
        cis = [f for f in camp["filas"] if clasif.por_id(f.get("ref")) == CI and (num(f["v"].get("gasto")) or 0) > 0]
        for key, spec in specs.items():
            orig = D.w[w].get(key)
            filas, trunc, errores = [], 0, 0
            for fc in cis:
                sp = dict(spec, filtros=_f_camp(fc["k"]))
                t = cli.dash(sp, d, h, etq=f"{key}|campana={fc.get('ref')}|{w}")
                if not t["ok"]:
                    errores += 1
                    continue
                trunc += t.get("fuera") or 0
                for r in t["filas"]:
                    r["campana_id"], r["neg"] = str(fc.get("ref")), CI
                filas += t["filas"]
            if not cis:
                continue
            nuevo = dict(orig) if orig else {"ok": True, "cols": [], "tot": {}}
            nuevo.update({"ok": errores == 0 or bool(filas), "filas": filas, "fuera": trunc, "solo_negocio": CI})
            cov.add(f"{key} (solo campañas CI por ID)", w, recuperadas=len(filas), unicas=len({r['k'] for r in filas}),
                    errores=errores, truncadas=trunc,
                    nota=f"consulta mezclada devolvía {len((orig or {}).get('filas', []))} filas y {(orig or {}).get('fuera', 0)} fuera; "
                         "las filas de otros negocios se excluyen")
            D.w[w][key] = nuevo
            if orig:
                D.w[w][key + "_sin_filtrar"] = orig


# ----------------------------------------------------------------------------- universo de leads
def universo_leads(cli, D, hoy, cov, dias=90, tope_fichas=200):
    """Lista completa de leads (todas las bandas) + ficha de los creados en los últimos `dias`.

    Guarda solo IDs y campos operativos: nada de nombre, teléfono ni email."""
    from datetime import timedelta
    r = cli.op("leads", {"limite": "500"})
    if not r["ok"]:
        cov.add("leads (todas las bandas)", "estado", errores=1, estado="con errores", nota=str(r.get("error")))
        D.universo = {}
        return
    res = r["json"]["resultado"]
    leads = res.get("leads") or []
    omit = res.get("omitidos") or 0
    cov.add("leads (todas las bandas)", "estado", esperado=res.get("coinciden"), recuperadas=len(leads),
            unicas=len({x.get("id") for x in leads}), duplicadas=len(leads) - len({x.get("id") for x in leads}),
            excluidas=omit, truncadas=omit,
            nota=f"total_cartera={res.get('total_cartera')}; devueltos={res.get('devueltos')}")
    D.universo = {}
    for x in leads:
        D.universo[x["id"]] = {"id": x["id"], "etapa_key": x.get("etapa"), "etapa": x.get("etapa_label") or x.get("etapa"),
                               "estado": x.get("estado"), "closer": x.get("closer"), "setter": x.get("setter"),
                               "alta": (x.get("created_at") or "")[:10], "monto_cierre_usd": x.get("monto_cierre_usd"),
                               "cobrado_usd": x.get("total_cobrado_usd"), "falta_cobrar_usd": x.get("falta_cobrar_usd")}
    desde = (hoy - timedelta(days=dias + 1)).isoformat()
    ids = [i for i, x in D.universo.items() if x["alta"] >= desde]
    D.universo_meta = {"total_cartera": res.get("total_cartera"), "coinciden": res.get("coinciden"), "omitidos": omit,
                       "fichas_pedidas": len(ids), "fichas_ok": 0, "fichas_error": 0, "tope": tope_fichas, "desde_fichas": desde,
                       "nota_fecha": res.get("nota_fecha")}
    if len(ids) > tope_fichas:
        D.universo_meta["fichas_sin_leer"] = len(ids) - tope_fichas
        ids = ids[:tope_fichas]
    for i in ids:
        f = cli.op("ficha_lead", ruta_vars={"id": i})
        if f["ok"]:
            fl = (f["json"].get("resultado") or {}).get("lead") or {}
            D.universo[i]["ficha"] = _ficha_min(fl)
            D.universo_meta["fichas_ok"] += 1
        else:
            D.universo[i]["ficha"] = {"error": f.get("error")}
            D.universo_meta["fichas_error"] += 1
    cov.add("fichas de leads (últimos %d días)" % dias, "estado", esperado=D.universo_meta["fichas_pedidas"],
            recuperadas=D.universo_meta["fichas_ok"], unicas=D.universo_meta["fichas_ok"],
            errores=D.universo_meta["fichas_error"], truncadas=D.universo_meta.get("fichas_sin_leer", 0))


def _ficha_min(f):
    ad = f.get("anuncio_de_origen") if isinstance(f.get("anuncio_de_origen"), dict) else {}
    return {"origen": f.get("origen"), "campana_id": ad.get("campana_id"), "campana": ad.get("campana"),
            "anuncio_id": ad.get("anuncio_id"), "anuncio": ad.get("anuncio"), "etapa_key": f.get("etapa"),
            "estado": f.get("estado"), "calificado": f.get("calificado"), "asistio_j1": f.get("asistio_j1"),
            "asistio_j2": f.get("asistio_j2"), "fecha_agenda": f.get("fecha_agenda"), "fecha_j1": f.get("fecha_junta_1"),
            "fecha_j2": f.get("fecha_junta_2"), "fecha_cierre": f.get("fecha_cierre"),
            "motivo_perdida": f.get("motivo_perdida"), "venta_tipo": f.get("venta_tipo")}


# ----------------------------------------------------------------------------- conciliación anuncio ↔ lead
def conciliar_leads(D, w, clasif):
    """Reparte TODOS los leads de la ventana (por fecha de alta) en categorías que suman el universo.

    Universo = lista completa de leads con alta en la ventana (día UTC, como la lista de MaKo).
    Se contrasta con el total del Dashboard (por alta, zona del negocio) y con las filas por anuncio."""
    uni = getattr(D, "universo", None)
    if not uni:
        return None
    d, h = (x.isoformat() for x in D.vent[w])
    en_vent = [x for x in uni.values() if d <= x["alta"] <= h]
    meta_ads = {str(f["ref"]): f for f in D.filas(w, "meta_anuncio") if f.get("ref")}
    cat = {}

    def poner(clave, desc, x):
        c = cat.setdefault(clave, {"clave": clave, "descripcion": desc, "n": 0, "ids": []})
        c["n"] += 1
        c["ids"].append(x["id"])

    for x in en_vent:
        fi = x.get("ficha")
        if fi is None:
            poner("sin_ficha", "Ficha no leída (tope de fichas o lead fuera del rango leído)", x)
            continue
        if fi.get("error"):
            poner("sin_ficha", "Ficha no leída (tope de fichas o lead fuera del rango leído)", x)
            continue
        aid, cid, origen = fi.get("anuncio_id"), fi.get("campana_id"), str(fi.get("origen") or "")
        if aid:
            fila = meta_ads.get(str(aid))
            neg = clasif.por_id(cid) if cid else DESC
            if fila is not None:
                neg_f = fila.get("neg") or neg
                poner(f"anuncio_con_gasto_{neg_f}", f"Anuncio atribuido con gasto en la ventana — negocio {neg_f} (por ID de campaña)", x)
            else:
                poner(f"anuncio_sin_fila_{neg}", f"Anuncio atribuido pero sin fila de gasto en la ventana de Meta (sin gasto, eliminado, otra fecha o ID distinto) — negocio {neg}", x)
        elif origen.isdigit():
            poner(f"solo_campana_{clasif.por_id(origen)}", f"Campaña en el origen pero sin anuncio — negocio {clasif.por_id(origen)}", x)
        else:
            poner(f"sin_atribucion_{origen or 'sin_dato'}", f"Sin atribución a anuncio: origen «{origen or 'sin dato'}»", x)
    filas = sorted(cat.values(), key=lambda c: c["clave"])
    total_dash = num((D.t(w, "crm_total") or {}).get("tot", {}).get("leads"))
    tabla_anu = D.t(w, "crm_anuncio")
    filas_anu = {}
    if tabla_anu:
        for f in tabla_anu["filas"]:
            filas_anu[str(f["k"])] = num(f["v"].get("leads")) or 0
    sin_dato = filas_anu.get("(sin dato)", 0)
    ids_anu = {k: v for k, v in filas_anu.items() if k != "(sin dato)"}
    en_meta = sum(v for k, v in ids_anu.items() if k in meta_ads)
    fuera_meta = sum(v for k, v in ids_anu.items() if k not in meta_ads)
    return {"ventana": w, "desde": d, "hasta": h, "universo_lista": len(en_vent), "dashboard_total": total_dash,
            "dif_lista_vs_dashboard": None if total_dash is None else len(en_vent) - total_dash,
            "suma_categorias": sum(c["n"] for c in filas),
            "categorias": [{k: v for k, v in c.items() if k != "ids"} | {"ids": c["ids"][:12]} for c in filas],
            "dashboard_por_anuncio": {"filas": len(ids_anu), "leads_en_filas": sum(ids_anu.values()),
                                      "en_tabla_meta": en_meta, "fuera_de_tabla_meta": fuera_meta, "sin_dato": sin_dato,
                                      "suma_filas_mas_sin_dato": sum(ids_anu.values()) + sin_dato,
                                      "truncada": bool(tabla_anu and tabla_anu.get("fuera"))},
            "meta_leads_reportados": num((D.t(w, "meta_total") or {}).get("tot", {}).get("leads"))}


# ----------------------------------------------------------------------------- oportunidades y cohortes
def cargar_estados(ruta=None):
    ruta = Path(ruta) if ruta else AQUI / "estados_comerciales.json"
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"etapas": {}, "estado_de_aprobacion": "diccionario no encontrado"}


NR = "no registrado"
COLS_OPORT = ["lead_id", "alta_utc", "edad_dias", "etapa_mako", "etapa_key", "banda", "estado_registrado_mako", "estado_comercial_propuesto",
              "calificacion_comercial_registrada", "oferta_presentada", "aceptacion_verificable", "contrato", "primer_pago",
              "cliente_ganado", "cliente_perdido", "oportunidad_abierta", "postergada", "resultado_desconocido",
              "negocio", "origen", "campana_id", "anuncio_id", "closer", "setter", "asistio_r1", "asistio_r2", "fecha_agenda",
              "fecha_r1", "fecha_r2", "fecha_cierre_registrada", "monto_cierre_registrado_usd", "cobrado_registrado_usd",
              "falta_cobrar_registrado_usd", "motivo_perdida", "venta_tipo", "madurez_30d"]


def _d(x):
    return (str(x)[:10]) if x else None


def oportunidades(D, clasif, hoy, estados):
    """Una fila por lead (todas las bandas). Los estados comerciales se mantienen SEPARADOS y solo se marca
    lo que MaKo registra; lo que no tiene campo estructurado queda «no registrado» (nunca se infiere)."""
    from datetime import date
    et = estados.get("etapas") or {}
    out = []
    for lid, x in sorted(D.universo.items()):
        fi = x.get("ficha") or {}
        ek = fi.get("etapa_key") or x.get("etapa_key")
        e = et.get(ek) or {}
        banda = e.get("banda") or "no clasificada"
        prop = e.get("estado_comercial_propuesto") or "resultado_desconocido"
        try:
            edad = (hoy - date.fromisoformat(x["alta"])).days
        except (ValueError, TypeError, KeyError):
            edad = None
        cobrado = num(x.get("cobrado_usd"))
        cid = fi.get("campana_id") or (fi.get("origen") if str(fi.get("origen") or "").isdigit() else None)
        neg = clasif.por_id(cid) if cid else "sin atribución a campaña"
        fila = {
            "lead_id": lid, "alta_utc": x.get("alta"), "edad_dias": edad, "etapa_mako": x.get("etapa"), "etapa_key": ek, "banda": banda,
            "estado_registrado_mako": fi.get("estado") or x.get("estado"), "estado_comercial_propuesto": prop,
            "calificacion_comercial_registrada": ("sí" if fi.get("calificado") else ("no" if fi.get("calificado") is not None else "desconocido")) if fi else "sin ficha",
            "oferta_presentada": NR, "aceptacion_verificable": NR, "contrato": NR,
            "primer_pago": "registrado sin corroboración" if cobrado and cobrado > 0 else NR,
            "cliente_ganado": "no verificable",
            "cliente_perdido": "descalificado (registrado)" if ek == "descal" else ("registrado en MaKo, a confirmar" if ek == "perdido" else "no"),
            "oportunidad_abierta": "sí" if prop == "oportunidad_abierta" else "no",
            "postergada": "sí" if prop == "postergada" else "no",
            "resultado_desconocido": "sí" if prop == "resultado_desconocido" else "no",
            "negocio": neg, "origen": fi.get("origen"), "campana_id": fi.get("campana_id"), "anuncio_id": fi.get("anuncio_id"),
            "closer": x.get("closer"), "setter": x.get("setter"), "asistio_r1": fi.get("asistio_j1"), "asistio_r2": fi.get("asistio_j2"),
            "fecha_agenda": _d(fi.get("fecha_agenda")), "fecha_r1": _d(fi.get("fecha_j1")), "fecha_r2": _d(fi.get("fecha_j2")),
            "fecha_cierre_registrada": _d(fi.get("fecha_cierre")), "monto_cierre_registrado_usd": x.get("monto_cierre_usd"),
            "cobrado_registrado_usd": x.get("cobrado_usd"), "falta_cobrar_registrado_usd": x.get("falta_cobrar_usd"),
            "motivo_perdida": fi.get("motivo_perdida"), "venta_tipo": fi.get("venta_tipo"),
            "madurez_30d": "madura" if edad is not None and edad >= 30 else "inmadura",
        }
        out.append(fila)
    return out


UMBRALES = (7, 14, 30, 60, 90)


def cohortes(ops, hoy):
    """Cohortes por semana de alta (lunes). Para cada umbral T solo entran los leads con edad >= T (cohorte madura):
    una cohorte inmadura no se compara como si fuera equivalente ni se lee como pérdida."""
    from datetime import date, timedelta
    por_sem = {}
    for o in ops:
        try:
            a = date.fromisoformat(o["alta_utc"])
        except (ValueError, TypeError):
            continue
        por_sem.setdefault(a - timedelta(days=a.weekday()), []).append((a, o))
    filas = []
    for sem in sorted(por_sem):
        grupo = por_sem[sem]
        base = {"semana_alta_lunes": sem.isoformat(), "leads": len(grupo), "edad_min_dias": min((hoy - a).days for a, _ in grupo),
                "edad_max_dias": max((hoy - a).days for a, _ in grupo)}
        for t in UMBRALES:
            elig = [(a, o) for a, o in grupo if (hoy - a).days >= t]
            def en_t(a, o, campo_f, campo_ok=None):
                f = _d(o.get(campo_f))
                if not f or (campo_ok and not o.get(campo_ok)):
                    return False
                try:
                    return (date.fromisoformat(f) - a).days <= t
                except ValueError:
                    return False
            base[f"elegibles_{t}d"] = len(elig)
            base[f"con_agenda_en_{t}d"] = sum(1 for a, o in elig if en_t(a, o, "fecha_agenda"))
            base[f"reunion_realizada_en_{t}d"] = sum(1 for a, o in elig if en_t(a, o, "fecha_r1", "asistio_r1"))
            base[f"calificados_hoy_entre_elegibles_{t}d"] = sum(1 for a, o in elig if o["calificacion_comercial_registrada"] == "sí")
        filas.append(base)
    return filas
