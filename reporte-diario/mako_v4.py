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
from datetime import date as _date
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
                if nivel == "anuncio" and n_esp is not None and n_esp > n_ok:
                    nota.append(f"la campaña tiene {int(n_esp)} anuncios distintos pero el Dashboard devolvió {n_ok} filas: agrupa por nombre y los repetidos quedan en una sola fila (ID ambiguo)")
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


CLIENTE_CON_PAGO = "pago registrado en MaKo (sin corroboración de Eva)"
SIN_PAGO = "sin pago registrado en MaKo (no prueba que no haya pagado)"
NR = "no registrado"
COLS_OPORT = ["lead_id", "alta_art", "alta_utc", "edad_dias", "etapa_mako", "etapa_key", "banda", "estado_registrado_mako", "estado_comercial_propuesto",
              "calificacion_comercial_registrada", "oferta_presentada", "aceptacion_verificable", "contrato", "primer_pago",
              "cliente_ganado", "cliente_perdido", "oportunidad_abierta", "postergada", "resultado_desconocido",
              "negocio", "origen", "campana_id", "anuncio_id", "closer", "setter", "asistio_r1", "asistio_r2", "fecha_agenda",
              "fecha_r1", "fecha_r2", "fecha_cierre_registrada", "monto_cierre_registrado_usd", "cobrado_registrado_usd",
              "falta_cobrar_registrado_usd", "motivo_perdida", "venta_tipo", "madurez_30d"]


def _d(x):
    return (str(x)[:10]) if x else None


PERDIDA_SIN_CONFIRMAR = "sin confirmar (la etapa es un registro de MaKo; solo Joan confirma una pérdida)"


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
            "lead_id": lid, "alta_art": x.get("alta"), "alta_utc": x.get("alta_utc", x.get("alta")), "edad_dias": edad, "etapa_mako": x.get("etapa"), "etapa_key": ek, "banda": banda,
            "estado_registrado_mako": fi.get("estado") or x.get("estado"), "estado_comercial_propuesto": prop,
            "calificacion_comercial_registrada": ("sí" if fi.get("calificado") else ("no" if fi.get("calificado") is not None else "desconocido")) if fi else "sin ficha",
            "oferta_presentada": NR, "aceptacion_verificable": NR, "contrato": NR,
            "primer_pago": "registrado sin corroboración" if cobrado and cobrado > 0 else NR,
            "cliente_ganado": CLIENTE_CON_PAGO if cobrado and cobrado > 0 else SIN_PAGO,
            "cliente_perdido": PERDIDA_SIN_CONFIRMAR if ek in ("descal", "perdido") else "sin pérdida registrada",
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
            a = date.fromisoformat(o["alta_art"])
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


# ----------------------------------------------------------------------------- landing / VSL / trazabilidad
def pagina_ci(clasif):
    """Dominio de la landing de producción de CI según la configuración (regla con negocio CI y `contiene`)."""
    for r in clasif.paginas.get("reglas") or []:
        if r.get("negocio") == CI and r.get("contiene"):
            return r["contiene"].strip("/")
    return None


def _rangos(desde, hasta, tope=45):
    from datetime import timedelta
    out, d = [], desde
    while d <= hasta:
        h = min(d + timedelta(days=tope - 1), hasta)
        out.append((d, h))
        d = h + timedelta(days=1)
    return out


def _json_op(r):
    return (r.get("json") or {}).get("resultado") if r.get("ok") else None


def extraer_landing(cli, D, cov, clasif):
    """Qué mide MaKo de la landing y del VSL, y qué se puede controlar para comparar versiones del video.

    Solo GET de lectura. No arma ninguna conclusión de «mejor/peor»: documenta qué controles son posibles."""
    L = {"disponible": False, "notas": []}
    D.landing = L
    dom = pagina_ci(clasif)
    L["landings_declaradas"] = _json_op(cli.op("listar_landings"))
    L["videos_nombrados"] = _json_op(cli.op("listar_videos_landing"))
    L["serie_vsl"] = _json_op(cli.op("serie_vsl"))
    if not dom:
        L["notas"].append("No hay una página CI configurada en clasificacion_negocio.json (paginas.reglas): no se audita la landing.")
        return L
    url = "https://" + dom
    L["url"] = url
    L["cambios_landing"] = _json_op(cli.op("cambios_landing", {"url": url}))
    L["comportamiento"] = _json_op(cli.op("comportamiento_landing", {"url": url}))
    # plays por día y video (Dashboard `vsl`), partido en tramos de ≤45 días por el tope de 50 filas
    d90, h90 = D.vent["ult90"]
    dias = {}
    claves = []
    errores = 0
    for d, h in _rangos(d90, h90):
        t = cli.dash(dict(c="vsl", m="reproducciones", dim="dia", nivel="det", fecha=None, lim=LIM, desde_fijo=None, des="video"),
                     d.isoformat(), h.isoformat(), etq=f"vsl_dia_video|{d}|{h}")
        if not t["ok"] or not t.get("cruce"):
            errores += 1
            continue
        cr = t["cruce"]
        claves = cr.get("claves") or claves
        for f, cel in zip(t["filas"], cr.get("celdas") or []):
            dias[f["c"] if f.get("c") else f["k"]] = (f["k"], dict(zip(cr["claves"], cel)))
        cov.add("vsl plays por día y video", f"{d}..{h}", recuperadas=len(t["filas"]), truncadas=t.get("fuera") or 0)
    # días en formato dd/mm -> se reconstruyen fechas completas a partir del rango pedido
    L["serie_dia_video"] = dias
    L["videos_con_plays"] = {}
    # primer y último día con plays por video (la clave del Dashboard es la etiqueta dd/mm del día)
    from datetime import timedelta
    fechas = []
    d = d90
    while d <= h90:
        fechas.append(d)
        d += timedelta(days=1)
    etiqueta = {f.strftime("%d/%m"): f for f in fechas}
    for etq, (k, vals) in dias.items():
        f = etiqueta.get(etq) or etiqueta.get(k)
        if not f:
            continue
        for v, n_ in vals.items():
            if (num(n_) or 0) > 0:
                x = L["videos_con_plays"].setdefault(v, {"desde": f, "hasta": f, "plays": 0, "dias_con_plays": 0})
                x["desde"], x["hasta"] = min(x["desde"], f), max(x["hasta"], f)
                x["plays"] += num(n_)
                x["dias_con_plays"] += 1
    L["segmentos"] = []
    segs = sorted(((v, x) for v, x in L["videos_con_plays"].items() if x["plays"] >= 10), key=lambda t: t[1]["desde"])
    for v, x in segs:
        d, h = x["desde"], x["hasta"]
        ret = _json_op(cli.op("retencion_landing", {"url": url, "desde": d.isoformat(), "hasta": h.isoformat()}))
        vis = cli.dash(dict(c="visitas", m="visitas,visitantes", dim=None, nivel="kpi", fecha=None, lim=None, desde_fijo=None, des=None,
                            filtros=[{"campo": "pagina", "valores": [dom]}]), d.isoformat(), h.isoformat(), etq=f"visitas_pagina_ci|{d}|{h}")
        seg = {"video": v, "desde": d.isoformat(), "hasta": h.isoformat(), "dias": (h - d).days + 1, "plays_dashboard": x["plays"],
               "visitas": num(vis["tot"].get("visitas")) if vis["ok"] else None,
               "visitantes": num(vis["tot"].get("visitantes")) if vis["ok"] else None, "retencion_medida": None}
        if ret:
            seg["retencion_medida"] = ret.get("medido")
            for vd in ret.get("videos", []):
                if (vd.get("titulo") or "").strip() == v.strip():
                    seg["video_id"], seg["duracion_s"] = vd.get("video_id"), vd.get("duracion_segundos")
                    for tipo in ("todos", "dieron_play"):
                        t_ = vd.get(tipo) or {}
                        pp = {c["corte"]: c["porcentaje"] for c in t_.get("por_porcentaje", [])}
                        pm = {c["minuto"]: c["porcentaje"] for c in t_.get("por_minuto", [])}
                        seg[tipo] = {"arrancaron": t_.get("arrancaron"), "medidos": t_.get("medidos"), "p25": pp.get(25), "p50": pp.get(50),
                                     "p75": pp.get(75), "p100": pp.get(100), "min1": pm.get(1), "min2": pm.get(2), "min3": pm.get(3),
                                     "por_minuto": {int(k_): v_ for k_, v_ in sorted(pm.items())}}
        L["segmentos"].append(seg)
    # a2: reproducción voluntaria por ventana (retención con y sin autoplay + visitantes elegibles de la página de producción)
    L["por_ventana"] = {}
    seg_por_id = {x.get("video_id"): x for x in L["segmentos"] if x.get("video_id")}
    seg_por_titulo = {(x.get("video") or "").strip(): x for x in L["segmentos"]}
    cache_exp = {}
    for w, (d, h) in D.vent.items():
        if w == "ayer_previo":
            continue
        ret = _json_op(cli.op("retencion_landing", {"url": url, "desde": d.isoformat(), "hasta": h.isoformat()}))
        vis = cli.dash(dict(c="visitas", m="visitas,visitantes", dim=None, nivel="kpi", fecha=None, lim=None, desde_fijo=None, des=None,
                            filtros=[{"campo": "pagina", "valores": [dom]}]), d.isoformat(), h.isoformat(), etq=f"visitas_pagina_ci_ventana|{w}")
        vids = []
        for vd in (ret or {}).get("videos", []):
            fila = {"video_id": vd.get("video_id"), "titulo": vd.get("titulo"), "duracion_s": vd.get("duracion_segundos")}
            # exposición por versión: visitantes únicos de la página CI SOLO durante el período en que ese video estuvo en uso (primer a último día con plays) dentro de la ventana
            sg_ = seg_por_id.get(vd.get("video_id")) or seg_por_titulo.get((vd.get("titulo") or "").strip())
            fila["expuestos"], fila["expuestos_periodo"] = None, None
            if sg_:
                d2, h2 = max(d, _date.fromisoformat(sg_["desde"])), min(h, _date.fromisoformat(sg_["hasta"]))
                if d2 > h2:
                    fila["expuestos"], fila["expuestos_periodo"] = 0, None
                else:
                    if (d2, h2) not in cache_exp:
                        ve = cli.dash(dict(c="visitas", m="visitas,visitantes", dim=None, nivel="kpi", fecha=None, lim=None, desde_fijo=None, des=None,
                                           filtros=[{"campo": "pagina", "valores": [dom]}]), d2.isoformat(), h2.isoformat(), etq=f"visitas_pagina_ci_version|{d2}|{h2}")
                        cache_exp[(d2, h2)] = num(ve["tot"].get("visitantes")) if ve["ok"] else None
                    fila["expuestos"], fila["expuestos_periodo"] = cache_exp[(d2, h2)], [d2.isoformat(), h2.isoformat()]
            for tipo in ("todos", "dieron_play"):
                t_ = vd.get(tipo) or {}
                pp = {c["corte"]: c["porcentaje"] for c in t_.get("por_porcentaje", [])}
                pm = {int(c["minuto"]): c["porcentaje"] for c in t_.get("por_minuto", [])}
                fila[tipo] = {"arrancaron": t_.get("arrancaron"), "medidos": t_.get("medidos"),
                              "p25": pp.get(25), "p50": pp.get(50), "p75": pp.get(75), "p100": pp.get(100), "por_minuto": dict(sorted(pm.items()))}
            vids.append(fila)
        L["por_ventana"][w] = {"desde": d.isoformat(), "hasta": h.isoformat(), "medido": (ret or {}).get("medido") if ret else None,
                               "visitas": num(vis["tot"].get("visitas")) if vis["ok"] else None,
                               "visitantes": num(vis["tot"].get("visitantes")) if vis["ok"] else None, "videos": vids}
    L["disponible"] = True
    cov.add("auditoría landing/VSL", "ult90", recuperadas=len(L["segmentos"]), errores=errores)
    return L


def _qs(url):
    from urllib.parse import urlparse, parse_qs
    try:
        return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    except ValueError:
        return {}


def _host(u):
    from urllib.parse import urlparse
    try:
        return urlparse(u).hostname
    except ValueError:
        return None


def extraer_tracking(cli, D, cov, clasif, dias=90):
    """Cadena anuncio → visitante → lead usando `tracking_lead` (solo lectura). Guarda solo derivados:
    nunca el nombre del lead, ni la URL completa, ni identificadores de clic.

    MaKo no expone el visitor_id: solo informa si hay un visitante vinculado y sus eventos (los 60 más recientes)."""
    D.tracking = {}
    ids = [i for i, x in D.universo.items() if x.get("ficha") and not x["ficha"].get("error")]
    err = 0
    for i in ids:
        r = cli.op("tracking_lead", ruta_vars={"id": i})
        if not r["ok"]:
            err += 1
            continue
        res = (r["json"].get("resultado") or {})
        if res.get("sin_datos"):
            D.tracking[i] = {"visitante": False}
            continue
        evs = res.get("eventos") or []
        tope = res.get("eventos_tope") or 60
        pv = []   # pageviews con su UTM (más reciente primero, tal como los devuelve MaKo)
        for e in evs:
            if e.get("tipo") == "pageview" and e.get("landing_url"):
                q = _qs(e["landing_url"])
                u = None
                if q.get("utm_campaign"):
                    u = {"campana_id": q.get("utm_campaign"), "anuncio_id": q.get("utm_content"), "conjunto_id": q.get("utm_term"),
                         "fuente": q.get("utm_source"), "medio": q.get("utm_medium")}
                pv.append({"ts": e.get("ts"), "utm": u, "fbclid": bool(q.get("fbclid")), "origen": _host(e.get("referrer") or "")})
        con_utm = [p for p in pv if p["utm"]]
        utm_ultima = con_utm[0] if con_utm else None            # el más reciente
        utm_primera = con_utm[-1] if con_utm else None          # el más antiguo dentro de los eventos devueltos
        vis = res.get("visitas") or {}
        v = res.get("vsl") or {}
        n_ev = len(evs)
        recortado = bool(res.get("eventos_recortados")) or n_ev >= tope
        visitas_total = vis.get("total")
        D.tracking[i] = {
            "visitante": True, "visitas": visitas_total, "dias_distintos": vis.get("dias_distintos"),
            "primera_visita": vis.get("primera"), "ultima_visita": vis.get("ultima"),
            "min_hasta_datos": res.get("minutos_desde_la_primera_visita"), "dejo_datos": bool(res.get("dejo_sus_datos")),
            "dejo_datos_ts": res.get("dejo_sus_datos") if isinstance(res.get("dejo_sus_datos"), str) else None,
            "eventos_n": n_ev, "eventos_tope": tope, "eventos_recortados": recortado,
            "pageviews_en_eventos": len(pv), "pageviews_con_utm": len(con_utm), "pageviews_con_fbclid_sin_utm": sum(1 for p in pv if p["fbclid"] and not p["utm"]),
            "cobertura_historial": ("completa" if (not recortado and (visitas_total is None or len(pv) >= visitas_total)) else
                                    f"parcial: {len(pv)} de {visitas_total} visitas en los últimos {n_ev} eventos"),
            "utm": utm_ultima["utm"] if utm_ultima else None,          # compatibilidad: UTM más reciente
            "utm_ultima": utm_ultima, "utm_primera": utm_primera,
            # lista compacta de páginas vistas (solo marca de tiempo y los IDs de campaña/anuncio de la UTM; sin URL, sin fbclid) para separar antes/después de la captura
            "pv_compacto": [{"ts": p_["ts"], "u": bool(p_["utm"]), "c": (p_["utm"] or {}).get("campana_id"), "a": (p_["utm"] or {}).get("anuncio_id")} for p_ in pv],
            "anuncios_utm": sorted({p["utm"]["anuncio_id"] for p in con_utm if p["utm"].get("anuncio_id")}),
            "origenes": sorted({p["origen"] for p in pv if p["origen"]}),
            "plays": v.get("plays"), "max_pct": v.get("max_pct"),
            "eventos_play": sum(1 for e in evs if e.get("tipo") == "play"),
            "eventos_retencion": sum(1 for e in evs if e.get("tipo") == "retencion"),
            "videos": [{"id": x.get("videoId"), "titulo": x.get("titulo"), "plays": x.get("plays"), "max_pct": x.get("maxPct")}
                       for x in v.get("por_video") or [] if (x.get("plays") or 0) > 0]}
    cov.add("tracking_lead (landing/VSL por lead)", "ult90", esperado=len(ids), recuperadas=len(D.tracking), unicas=len(D.tracking), errores=err,
            nota=f"{sum(1 for t_ in D.tracking.values() if t_.get('eventos_recortados'))} leads con historial recortado por el límite de eventos")


def extraer_alta_art(cli, D, hoy, cov, dias=91):
    """Fecha de alta en HORA ARGENTINA de cada lead.

    `crm/leads` entrega created_at como fecha UTC (sin hora); el Dashboard agrupa por día del negocio (Argentina).
    Se consulta el Dashboard día por día con dimensión «lead» y se guarda solo el ID de cada fila (nunca el nombre)."""
    from datetime import timedelta
    D.alta_art = {}
    spec = dict(c="leads", m="leads", dim="lead", nivel="det", fecha="alta", lim=50, desde_fijo=None, des=None)
    errores = trunc = 0
    d = hoy - timedelta(days=dias)
    while d <= hoy:
        t = cli.dash(spec, d.isoformat(), d.isoformat(), etq=f"leads_por_dia_art|{d}")
        if not t["ok"]:
            errores += 1
        else:
            trunc += t.get("fuera") or 0
            for f in t["filas"]:
                try:
                    D.alta_art[int(f["ref"])] = d.isoformat()
                except (TypeError, ValueError):
                    errores += 1
        d += timedelta(days=1)
    desde = (hoy - timedelta(days=dias)).isoformat()
    faltan = [i for i, x in (getattr(D, "universo", {}) or {}).items() if x["alta"] >= desde and i not in D.alta_art]
    D.alta_art_faltan = faltan
    # La fecha de alta oficial del reporte es la de Argentina; se conserva la fecha UTC original de la lista.
    for i, x in D.universo.items():
        x["alta_utc"] = x["alta"]
        if i in D.alta_art:
            x["alta"], x["alta_fuente"] = D.alta_art[i], "Dashboard (día Argentina)"
        else:
            x["alta_fuente"] = "lista (día UTC, sin verificar)"
    for l in getattr(D, "pipeline", []) or []:
        if l.get("id") in D.alta_art:
            l["alta_utc"], l["alta"] = l.get("alta"), D.alta_art[l["id"]]
    cov.add("fecha de alta en hora Argentina (Dashboard leads por día)", f"{desde}..{hoy}", esperado=len([1 for x in D.universo.values() if x['alta'] >= desde]),
            recuperadas=len(D.alta_art), unicas=len(D.alta_art), errores=errores, truncadas=trunc,
            nota=f"{len(faltan)} leads sin fecha Argentina verificada (se usa la fecha UTC y se marca)")


def extraer_tecnico(cli, D, cov, hoy):
    """Lecturas gratuitas y de solo lectura que documentan qué se puede y qué no recuperar de Meta/píxel/agenda."""
    T = {}
    ep = D.est_json("estado_pixel") or {}
    inst = ep.get("version_instalada")
    T["pixel"] = {"instalada": inst, "actual": ep.get("version_actual"), "codigo_viejo_segun_mako": ep.get("codigo_viejo"),
                  "recibio_en_ultimos_dias": ep.get("recibio_en_ultimos_dias"), "ultima_visita": ep.get("ultima_visita")}
    if inst:
        r = cli.op("novedades_pixel", {"instalada": str(inst)})
        T["pixel"]["novedades"] = ((r["json"].get("resultado") or {}).get("novedades") if r["ok"] else None)
        T["pixel"]["novedades_error"] = None if r["ok"] else r.get("error")
    r = cli.op("publicaciones_meta_mako")
    pubs = (r["json"].get("resultado") or {}).get("publicaciones") if r["ok"] else None
    T["publicaciones_mako"] = ([{"id": p.get("id"), "status": p.get("status"), "objetivo": p.get("objetivo"), "creada": (p.get("creada") or "")[:10],
                                 "meta_campaign_id": p.get("meta_campaign_id"), "n_adsets": len(p.get("meta_adset_ids") or []),
                                 "n_ads": len(p.get("meta_ad_ids") or [])} for p in pubs] if pubs is not None else None)
    r = cli.op("eventos_agenda")
    ev = (r["json"].get("resultado") or {}) if r["ok"] else {}
    T["eventos_agenda"] = [{"proveedor": e.get("proveedor"), "evento": e.get("evento"), "duracion_min": e.get("duracion_min"),
                            "de_integraciones": e.get("de_integraciones"), "vinculado": bool(e.get("vinculado_a"))}
                           for e in ev.get("eventos", [])] if r["ok"] else None
    d28, h28 = D.vent["ult28"]
    r = cli.op("cobertura_guiones", {"desde": d28.isoformat(), "hasta": h28.isoformat()})
    T["cobertura_guiones"] = (r["json"].get("resultado") if r["ok"] else None)
    D.tecnico = T
    cov.add("lecturas técnicas (píxel, publicaciones, agenda, guiones)", "estado", recuperadas=sum(1 for k in ("publicaciones_mako", "eventos_agenda", "cobertura_guiones") if T.get(k) is not None))


def extraer_calendario_cmp(cli, D, hoy):
    """Cobertura temporal real del calendario de reuniones contra metricas_negocio en el mismo rango."""
    from datetime import date as _d, timedelta
    fechas = sorted(x["fecha"] for x in D.reuniones if x.get("fecha"))
    D.cal = {"min": fechas[0] if fechas else None, "max": fechas[-1] if fechas else None, "n": len(fechas),
             "por_tipo": {k: sum(1 for x in D.reuniones if x.get("reunion") == k) for k in sorted({x.get("reunion") for x in D.reuniones})}}
    if fechas:
        desde = fechas[0]
        hasta = (hoy - timedelta(days=1)).isoformat()
        r = cli.op("metricas_negocio", {"desde": desde, "hasta": hasta})
        D.cal["cmp_desde"], D.cal["cmp_hasta"] = desde, hasta
        D.cal["cmp"] = ((r["json"].get("resultado") or {}).get("totales") if r["ok"] else None)


def cadena(D, w, clasif):
    """Cobertura de cada eslabón de la cadena para los leads con alta en la ventana."""
    uni = getattr(D, "universo", {}) or {}
    d, h = (x.isoformat() for x in D.vent[w])
    leads = [x for x in uni.values() if d <= x["alta"] <= h]
    tr = getattr(D, "tracking", {}) or {}
    n_ = len(leads)

    def cuenta(f):
        return sum(1 for x in leads if f(x))
    con_ficha = cuenta(lambda x: x.get("ficha") and not x["ficha"].get("error"))
    con_anuncio = cuenta(lambda x: (x.get("ficha") or {}).get("anuncio_id"))
    con_vis = cuenta(lambda x: tr.get(x["id"], {}).get("visitante"))
    con_utm = cuenta(lambda x: (tr.get(x["id"]) or {}).get("utm"))
    concuerda = cuenta(lambda x: (tr.get(x["id"]) or {}).get("utm") and (x.get("ficha") or {}).get("anuncio_id")
                       and str(tr[x["id"]]["utm"].get("anuncio_id")) == str((x["ficha"]).get("anuncio_id")))
    difiere = cuenta(lambda x: (tr.get(x["id"]) or {}).get("utm") and (x.get("ficha") or {}).get("anuncio_id")
                     and str(tr[x["id"]]["utm"].get("anuncio_id")) != str(x["ficha"].get("anuncio_id")))
    con_play = cuenta(lambda x: (tr.get(x["id"]) or {}).get("plays"))
    con_agenda = cuenta(lambda x: (x.get("ficha") or {}).get("fecha_agenda"))
    con_r1 = cuenta(lambda x: (x.get("ficha") or {}).get("asistio_j1"))
    cal = cuenta(lambda x: (x.get("ficha") or {}).get("calificado"))
    pago = cuenta(lambda x: (num(x.get("cobrado_usd")) or 0) > 0)
    return {"ventana": w, "leads": n_, "eslabones": [
        ("Lead con ficha leída", con_ficha, "verificado"),
        ("Lead con anuncio de origen declarado por MaKo (campaña + anuncio)", con_anuncio, "registrado sin corroboración"),
        ("Lead con visitante registrado (visitor_id → landing/VSL)", con_vis, "registrado"),
        ("…con UTM de anuncio en alguna visita (campaña + anuncio)", con_utm, "registrado (solo los últimos 60 eventos)"),
        ("…UTM coincide con el anuncio declarado en la ficha", concuerda, "calculado"),
        ("…UTM difiere del anuncio declarado en la ficha", difiere, "calculado: investigar"),
        ("Lead con play de VSL", con_play, "registrado"),
        ("Lead con reunión agendada (fecha de agenda; sin Booking UID)", con_agenda, "registrado: el UID de Cal.com no se expone"),
        ("Lead con R1 marcada como asistida", con_r1, "registrado"),
        ("Lead con calificación comercial registrada", cal, "registrado"),
        ("Lead con oferta presentada", None, "no disponible: MaKo no tiene el campo"),
        ("Lead con aceptación verificable", None, "no disponible: MaKo no tiene el campo"),
        ("Lead con cobro registrado (sin corroboración de Eva)", pago, "registrado sin corroboración")]}


# ----------------------------------------------------------------------------- controles de calidad (Fase 6)
def fuentes_vencidas(D):
    """Tablas del Dashboard cuyos datos terminan antes que la ventana pedida (fuente atrasada)."""
    out = []
    for w, (d, h) in D.vent.items():
        for k, t in (D.w.get(w) or {}).items():
            dh = t.get("datos_hasta") if isinstance(t, dict) else None
            if dh and dh < h.isoformat():
                out.append({"ventana": w, "fuente": k, "datos_hasta": dh, "ventana_hasta": h.isoformat()})
    return out


def verificar_ratios(metricas, tolerancia=0.011):
    """Recalcula cada ratio de `datos.json` (valor ≈ numerador ÷ denominador × k, con k en 1, 100, 1000).
    -> lista de métricas/ventanas cuyo valor no se puede reproducir desde su numerador y denominador."""
    malos = []
    for clave, por_ventana in metricas.items():
        for w, x in por_ventana.items():
            v, nu, de = x.get("valor"), x.get("numerador"), x.get("denominador")
            if nu is None or de is None:
                continue
            if de == 0:
                if v is not None:
                    malos.append({"metrica": clave, "ventana": w, "motivo": "denominador 0 con valor informado"})
                continue
            if v is None:
                malos.append({"metrica": clave, "ventana": w, "motivo": "tiene numerador y denominador pero no valor"})
                continue
            if not any(abs(v - nu / de * k) <= max(tolerancia, abs(v) * 1e-6) for k in (1, 100, 1000)):
                malos.append({"metrica": clave, "ventana": w, "motivo": f"valor {v} no sale de {nu}/{de}"})
    return malos


def ext_de(clave):
    """Extensión de cada archivo diario con fecha."""
    return ".md" if clave in ("reporte", "resumen", "validacion") else ".json" if clave in ("calidad-datos", "datos", "cambios", "manifest", "historico") else ".csv"


def verificar_salidas(carpeta, fecha, requeridos):
    """Archivos del día: existen, no están vacíos, los CSV tienen encabezado y los JSON parsean. -> lista de problemas."""
    carpeta = Path(carpeta)
    problemas = []
    for r in requeridos:
        ext = ext_de(r)
        ruta = carpeta / f"{r}-{fecha}{ext}"
        if not ruta.exists():
            problemas.append(f"falta {ruta.name}")
        elif ruta.stat().st_size == 0:
            problemas.append(f"vacío {ruta.name}")
        elif ext == ".json":
            try:
                json.loads(ruta.read_text(encoding="utf-8"))
            except ValueError:
                problemas.append(f"JSON inválido {ruta.name}")
        elif ext == ".csv" and not ruta.read_text(encoding="utf-8").strip():
            problemas.append(f"CSV sin encabezado {ruta.name}")
        elif r in ("datos-completo", "kpi"):
            dup = claves_repetidas_csv(ruta)
            if dup:
                problemas.append(f"{ruta.name}: {dup} claves (ventana, fuente, tipo, clave, métrica) repetidas")
    return problemas


def claves_repetidas_csv(ruta):
    """Cantidad de claves (5 primeras columnas) que aparecen más de una vez en un CSV de datos."""
    import csv as _csv
    vistas, dup = set(), set()
    with open(ruta, newline="", encoding="utf-8") as fh:
        lector = _csv.reader(fh)
        next(lector, None)
        for fila in lector:
            k = tuple(fila[:5])
            (dup if k in vistas else vistas).add(k)
    return len(dup)
