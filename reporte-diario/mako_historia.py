"""Histórico diario del reporte (cierre técnico V4).

Qué hace:
  * encuentra solo el último reporte VÁLIDO anterior al corte de hoy (carpeta `salidas/` + `salidas/_historial/`), sin que nadie pase `--previo`;
  * conserva todas las versiones de un mismo corte (nunca sobrescribe: la versión anterior pasa a `versiones/` y cada corrida se archiva en `_historial/`);
  * compara SOLO valores que miden las mismas fechas (misma ventana desde/hasta, o el mismo día de la serie diaria), y separa tres cosas que no deben confundirse:
      - corrección retroactiva de la fuente (mismas fechas, misma definición, otro valor),
      - actualización esperable de una cohorte (asistencia marcada después, cobros que entran, etc.),
      - cambio de definición o de versión del extractor (no es una corrección del pasado: no comparable),
    y aparte los días nuevos (una extracción nueva no es una corrección).

Solo lee archivos locales; no usa red."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# Métricas cuyo significado no cambió entre versiones del extractor: si cambia su valor con las mismas fechas, es la fuente la que corrigió.
DEFINICION_ESTABLE = {"gasto_ci", "impr_ci", "clics_enlace_ci", "gasto_p2p", "gasto_cuenta", "visitas_ci", "visitantes_ci"}
# Renombres/retiros de definiciones entre versiones (no es una corrección del pasado).
RENOMBRES = {"cierres_alta": "etapa_calificado_alta", "ganados": "etapa_calificado_fecha"}
RETIRADAS = {"cierres_rev", "conv_agenda"}
# Valores que cambian por naturaleza al madurar la cohorte o al cargarse datos: se informan como actualización esperable, no como error de la fuente.
EVOLUCION_ESPERABLE = {"calif_alta", "asist_alta", "conv_asist", "conv_calif", "etapa_calificado_alta", "etapa_calificado_fecha", "r1_real", "r1_noshow",
                       "r1_sinmarcar", "show_piso", "show_marcadas", "cobertura_marcado", "vendido", "cobrado", "pendiente", "primeros_pagos"}
SERIE_CAMPOS = ("cuenta", "ci", "p2p", "impr", "clics", "agendas")
MIN_METRICAS_VALIDAS = 20


def _f(x):
    try:
        return None if x in (None, "") else float(x)
    except (TypeError, ValueError):
        return None


# ----------------------------------------------------------------------------- lectura
def leer(ruta):
    """-> {"ruta", "ventanas": {w: (desde, hasta)}, "metricas": {(w, clave): (valor, num, den, bloque)}, "serie": {iso: {campo: valor}}} o None si no es un reporte legible."""
    ruta = Path(ruta)
    try:
        fh = open(ruta, newline="", encoding="utf-8")
    except OSError:
        return None
    vent, met, serie = {}, {}, {}
    with fh:
        for r in csv.reader(fh):
            if len(r) < 6:
                continue
            if r[1] == "ventana":
                vent.setdefault(r[0], {})[r[4]] = r[5]
            elif r[1] == "metrica":
                met[(r[0], r[3])] = (_f(r[5]), _f(r[6]) if len(r) > 6 else None, _f(r[7]) if len(r) > 7 else None, r[2])
            elif r[0] == "serie" and r[1] == "serie_dia":
                serie.setdefault(r[3], {})[r[4]] = _f(r[5])
    ventanas = {w: (v["desde"], v["hasta"]) for w, v in vent.items() if "desde" in v and "hasta" in v}
    return {"ruta": str(ruta), "ventanas": ventanas, "metricas": met, "serie": serie}


def _extractor_de(carpeta, corte):
    for nombre in (f"manifest-{corte}.json", "manifest.json"):
        p = Path(carpeta) / nombre
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8")).get("extractor")
            except (OSError, ValueError):
                return None
    return None


def candidatos(salidas, extras=()):
    """Todos los kpi-*.csv que parecen reportes, con su validez. No descarta nada en silencio: los inválidos vuelven con el motivo."""
    salidas = Path(salidas)
    rutas = set(salidas.glob("*/kpi-*.csv")) | set(salidas.glob("_historial/**/kpi-*.csv")) | set(salidas.glob("*/versiones/**/kpi-*.csv"))
    for e in extras:
        if e and Path(e).exists():
            rutas.add(Path(e))
    out = []
    vistos = {}
    for p in sorted(rutas):
        d = leer(p)
        c = {"ruta": str(p), "nombre": p.name, "valido": False, "motivo": None, "corte": None, "extractor": None, "etiqueta": None, "mtime": p.stat().st_mtime}
        if d is None:
            c["motivo"] = "no se pudo leer"
        elif "ayer" not in d["ventanas"]:
            c["motivo"] = "no trae las fechas de la ventana «ayer» (formato viejo)"
        elif sum(1 for k in d["metricas"] if k[0] == "ayer") < MIN_METRICAS_VALIDAS // 2 or len(d["metricas"]) < MIN_METRICAS_VALIDAS:
            c["motivo"] = "casi sin métricas (archivo incompleto)"
        else:
            hasta = date.fromisoformat(d["ventanas"]["ayer"][1])
            c["corte"] = (hasta + timedelta(days=1)).isoformat()
            m = re.match(r"kpi-(\d{4}-\d{2}-\d{2})(?:__(.+?))?(?:-(v\d+|rev\d+|a\d+))?(?:__(\d+))?\.csv$", p.name)
            c["etiqueta"] = (m.group(3) or m.group(2)) if m else None
            exacto = p.name == f"kpi-{c['corte']}.csv"
            c["extractor"] = _extractor_de(p.parent, c["corte"]) if (exacto and p.parent.name != "_historial") else c["etiqueta"]
            sidecar = p.with_name(p.name.replace("kpi-", "manifest-", 1).replace(".csv", ".json"))
            if sidecar.exists():
                try:
                    mf = json.loads(sidecar.read_text(encoding="utf-8"))
                    c["extractor"] = mf.get("extractor") or c["extractor"]
                    c["generado"] = mf.get("generado")
                except (OSError, ValueError):
                    pass
            c["valido"] = True
            h = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
            c["huella"] = h
            if h in vistos:
                c["motivo"] = f"copia idéntica de {vistos[h]}"
            else:
                vistos[h] = p.name
        out.append(c)
    return out


def _clave_generado(c):
    """Instante de generación según el manifest (no depende de la fecha del archivo, que cambia al bajarlo de Drive). Sin manifest → el más antiguo posible."""
    g = c.get("generado")
    try:
        t = datetime.fromisoformat(str(g))
        return (1, (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp(), c["mtime"])
    except (TypeError, ValueError):
        return (0, 0.0, c["mtime"])


def elegir(cands, hoy):
    """El último corte válido ANTERIOR a hoy. Entre versiones del mismo corte, la más reciente. -> (elegido|None, versiones_de_ese_corte, descartados)."""
    hoy = hoy.isoformat() if isinstance(hoy, date) else hoy
    validos = [c for c in cands if c["valido"] and not (c["motivo"] or "").startswith("copia idéntica")]
    previos = [c for c in validos if c["corte"] < hoy]
    descartados = [{"nombre": c["nombre"], "ruta": c["ruta"], "motivo": c["motivo"] or ("corte no anterior a hoy: " + str(c["corte"]))} for c in cands
                   if not c["valido"] or c["corte"] is None or c["corte"] >= hoy or (c["motivo"] or "").startswith("copia idéntica")]
    if not previos:
        return None, [], descartados
    corte = max(c["corte"] for c in previos)
    # Orden de versiones del mismo corte: primero la hora de generación que declara su manifest (no cambia al bajar el archivo de Drive); sin manifest, la fecha del archivo.
    versiones = sorted((c for c in previos if c["corte"] == corte), key=_clave_generado)
    return versiones[-1], versiones, descartados


# ----------------------------------------------------------------------------- comparación por las mismas fechas
def _clase(clave, bloque, ext_prev, ext_hoy):
    if clave in RETIRADAS:
        return "cambio de definición", "métrica retirada: ya no se calcula en la versión nueva"
    if clave in EVOLUCION_ESPERABLE:
        return "actualización esperable", "cohorte que madura o dato que se carga después (asistencia, cobros, calificación)"
    if ext_prev and ext_hoy and ext_prev != ext_hoy and clave not in DEFINICION_ESTABLE:
        return "no comparable", f"cambió la versión del extractor ({ext_prev} → {ext_hoy}) y la definición de la métrica pudo cambiar"
    return "corrección de la fuente", "mismas fechas y misma definición: la fuente devolvió otro valor"


def comparar(prev, hoy_metricas, hoy_ventanas, hoy_serie, ext_prev=None, ext_hoy=None, tol=0.005):
    """prev: salida de leer(); hoy_*: lo mismo para la corrida de hoy. -> dict con identicas, diferencias clasificadas, días nuevos y no comparables."""
    pv, ph = prev["ventanas"], hoy_ventanas
    comp, ident, difs, nocomp = 0, 0, [], []
    pares = []
    for wp, rango_p in pv.items():
        for wh, rango_h in ph.items():
            if tuple(rango_p) == tuple(rango_h):
                pares.append((wp, wh, rango_p))
    vistos_nocomp = set()
    for wp, wh, rng in pares:
        claves_p = {k[1]: v for k, v in prev["metricas"].items() if k[0] == wp}
        claves_h = {k[1]: v for k, v in hoy_metricas.items() if k[0] == wh}
        for k, vp in claves_p.items():
            if k in claves_h:
                vh = claves_h[k]
                comp += 1
                a, b = vp[0], vh[0]
                if a == b or (a is not None and b is not None and abs(a - b) <= tol):
                    ident += 1
                    continue
                cl, why = _clase(k, vp[3], ext_prev, ext_hoy)
                difs.append({"metrica": k, "ventana_anterior": wp, "ventana_hoy": wh, "desde": rng[0], "hasta": rng[1], "antes": a, "ahora": b, "clase": cl, "motivo": why})
            else:
                destino = RENOMBRES.get(k)
                tipo = "renombrada" if destino and destino in claves_h else ("retirada" if k in RETIRADAS else "ya no está en la versión nueva")
                if (k, tipo) not in vistos_nocomp:
                    vistos_nocomp.add((k, tipo))
                    nocomp.append({"metrica": k, "tipo": tipo, "ahora": destino if tipo == "renombrada" else None, "motivo": "no es una corrección del pasado: cambió la definición o la versión"})
        for k in claves_h:
            if k not in claves_p and ("nueva", k) not in vistos_nocomp:
                vistos_nocomp.add(("nueva", k))
                nocomp.append({"metrica": k, "tipo": "nueva", "ahora": None, "motivo": "no existía en el reporte anterior: no hay con qué comparar"})
    # serie diaria: mismo día, mismo campo
    s_comp = s_ident = 0
    s_difs, s_nuevos = [], []
    sin_serie_previa = not prev["serie"]
    for iso, campos in sorted(hoy_serie.items()):
        if sin_serie_previa:
            break
        if iso not in prev["serie"]:
            s_nuevos.append(iso)
            continue
        for c in SERIE_CAMPOS:
            a, b = prev["serie"][iso].get(c), campos.get(c)
            if a is None and b is None:
                continue
            s_comp += 1
            if a == b or (a is not None and b is not None and abs(a - b) <= max(tol, 0.005)):
                s_ident += 1
            else:
                s_difs.append({"dia": iso, "campo": c, "antes": a, "ahora": b, "clase": "corrección de la fuente" if (a is not None) else "dato que antes no estaba",
                               "motivo": "el día ya estaba en el reporte anterior: la fuente (Meta/MaKo) lo corrigió con retraso"})
    return {"comparadas": comp, "identicas": ident, "diferencias": difs, "no_comparables": nocomp,
            "serie": {"comparadas": s_comp, "identicas": s_ident, "diferencias": s_difs, "dias_nuevos": s_nuevos, "sin_serie_previa": sin_serie_previa},
            "pares_de_ventanas": [{"anterior": a, "hoy": b, "desde": r[0], "hasta": r[1]} for a, b, r in pares]}


def analizar(salidas, hoy, hoy_metricas, hoy_ventanas, hoy_serie, extractor_hoy, previo_explicito=None):
    """Punto de entrada. `previo_explicito`: ruta pasada por el usuario (gana sobre la búsqueda automática). `hoy_*` en el formato de leer()."""
    extras = [previo_explicito] if previo_explicito else []
    cands = candidatos(salidas, extras)
    if previo_explicito and Path(previo_explicito).exists():
        elegido = next((c for c in cands if Path(c["ruta"]) == Path(previo_explicito)), None)
        versiones = [c for c in cands if elegido and c["valido"] and c["corte"] == elegido["corte"]] if elegido else []
        descartados = [{"nombre": c["nombre"], "ruta": c["ruta"], "motivo": "no elegido: se pidió un archivo explícito"} for c in cands if c is not elegido]
        modo = "explícito"
        if elegido is not None and not elegido["valido"]:
            return {"modo": modo, "estado": "no_comparable", "mensaje": f"el archivo pedido no es un reporte válido: {elegido['motivo']}", "elegido": elegido, "versiones": [], "descartados": descartados,
                    "candidatos": len(cands)}
    else:
        elegido, versiones, descartados = elegir(cands, hoy)
        modo = "automático"
    if elegido is None:
        return {"modo": modo, "estado": "sin_previo", "mensaje": "no hay un reporte válido anterior a hoy en `salidas/` ni en `salidas/_historial/`", "elegido": None,
                "versiones": [], "descartados": descartados, "candidatos": len(cands)}
    prev = leer(elegido["ruta"])
    cmp = comparar(prev, hoy_metricas, hoy_ventanas, hoy_serie, elegido.get("extractor"), extractor_hoy)
    estado = "ok" if (cmp["comparadas"] or cmp["serie"]["comparadas"]) else "no_comparable"
    msg = "" if estado == "ok" else "ninguna ventana ni día del reporte anterior coincide en fechas con los de hoy"
    return {"modo": modo, "estado": estado, "mensaje": msg, "elegido": {k: elegido.get(k) for k in ("nombre", "ruta", "corte", "extractor", "etiqueta")},
            "versiones": [{k: c.get(k) for k in ("nombre", "ruta", "corte", "extractor", "etiqueta")} for c in versiones], "descartados": descartados,
            "candidatos": len(cands), "comparacion": cmp, "extractor_hoy": extractor_hoy}


def verificar_series(historia, corte_hoy):
    """Verifica la comparación de series diarias contra el reporte anterior. -> (estado, texto) con estado «ok», «n/a» o «REVISAR».
    Esperado: los días que ya estaban se comparan campo a campo (idénticos o «corrección de la fuente»); solo son nuevos los días posteriores al corte anterior."""
    h = historia or {}
    if not h.get("comparacion"):
        return "n/a", "sin reporte previo comparable: la serie diaria no se pudo comparar hoy"
    sr = h["comparacion"]["serie"]
    if sr.get("sin_serie_previa"):
        return "n/a", "el reporte anterior no trae serie diaria (es anterior a V4-cierre): sus días se tratan como información nueva, no como correcciones"
    corte_prev = (h.get("elegido") or {}).get("corte")
    if sr["comparadas"] == 0:
        return "REVISAR", "el reporte anterior trae serie diaria pero ningún día coincide con los de hoy"
    try:
        hueco = (date.fromisoformat(str(corte_hoy)) - date.fromisoformat(str(corte_prev))).days
    except (TypeError, ValueError):
        hueco = None
    nuevos = sr["dias_nuevos"]
    if hueco is not None and len(nuevos) > max(hueco, 0):
        return "REVISAR", f"hay {len(nuevos)} días nuevos y entre los cortes solo pasaron {hueco}: faltan días en la serie de uno de los dos reportes"
    if hueco is not None and nuevos and any(d < str(corte_prev) for d in nuevos):
        return "REVISAR", "hay días «nuevos» que son anteriores al corte previo: el reporte anterior no los tenía"
    return "ok", (f"{sr['comparadas']} valores de días que ya estaban: {sr['identicas']} idénticos, {len(sr['diferencias'])} corregidos por la fuente; "
                  f"{len(nuevos)} día(s) nuevo(s) (información posterior al corte anterior, no correcciones)")


# ----------------------------------------------------------------------------- versiones (nunca sobrescribir)
ARCHIVOS_VERSIONABLES = ("reporte-", "resumen-", "kpi-", "datos-", "anuncios-", "oportunidades-", "reuniones-", "clientes-", "finanzas-", "trazabilidad-", "pendientes-",
                         "diccionario-", "calidad-datos-", "cambios-", "manifest-", "historico-")


def archivar_version_previa(carpeta, corte, extractor_nuevo):
    """Si la carpeta del corte ya tiene salidas fechadas, las MUEVE a `versiones/vN_<extractor>/` antes de escribir las nuevas.
    -> ruta de la versión archivada o None si no había nada. Nunca borra."""
    carpeta = Path(carpeta)
    previos = [p for p in carpeta.glob(f"*-{corte}*.*") if p.is_file() and p.name.startswith(ARCHIVOS_VERSIONABLES)]
    if not previos:
        return None
    base = carpeta / "versiones"
    base.mkdir(exist_ok=True)
    n = len([d for d in base.iterdir() if d.is_dir()]) + 1
    ext = _extractor_de(carpeta, corte) or "desconocido"
    destino = base / f"v{n}_{re.sub(r'[^A-Za-z0-9.]+', '-', str(ext))}"
    destino.mkdir()
    for p in previos:
        shutil.move(str(p), str(destino / p.name))
    return str(destino)


def registrar_en_historial(salidas, carpeta, corte, extractor):
    """Copia inmutable de lo mínimo para comparar mañana (kpi + manifest) en `salidas/_historial/`. Si el nombre existe, agrega un sufijo numérico."""
    hist = Path(salidas) / "_historial"
    hist.mkdir(parents=True, exist_ok=True)
    etq = re.sub(r"[^A-Za-z0-9.]+", "-", str(extractor))
    copiados = []
    for pref, ext in (("kpi", "csv"), ("manifest", "json")):
        origen = Path(carpeta) / f"{pref}-{corte}.{ext}"
        if not origen.exists():
            continue
        k, destino = 0, hist / f"{pref}-{corte}__{etq}.{ext}"
        while destino.exists():
            if destino.read_bytes() == origen.read_bytes():
                break
            k += 1
            destino = hist / f"{pref}-{corte}__{etq}__{k}.{ext}"
        else:
            shutil.copy2(origen, destino)
        copiados.append(destino.name)
    return copiados


def a_filas(d_leer):
    return d_leer


def datos_de_hoy(rows, ventanas_hoy):
    """Convierte las filas de `filas_csv` de hoy al mismo formato que leer(). rows: [ventana, fuente, tipo, clave, metrica, valor, numerador, denominador]."""
    met, serie = {}, {}
    for r in rows:
        if r[1] == "metrica":
            met[(r[0], r[3])] = (_f(r[5]), _f(r[6]), _f(r[7]), r[2])
        elif r[0] == "serie" and r[1] == "serie_dia":
            serie.setdefault(r[3], {})[r[4]] = _f(r[5])
    return {"ventanas": ventanas_hoy, "metricas": met, "serie": serie}


if __name__ == "__main__":   # inspección: qué reportes ve el extractor
    import sys
    base = Path(__file__).resolve().parent / "salidas"
    hoy = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
    cs = candidatos(base)
    el, vs, ds = elegir(cs, hoy)
    print(json.dumps({"elegido": el, "versiones": vs, "descartados": ds}, ensure_ascii=False, indent=1, default=str))
