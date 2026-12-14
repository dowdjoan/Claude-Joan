"""Controles de consistencia del reporte (cierre técnico V4).

Los controles de `mako_control` comparan filas con la MISMA etiqueta. Eso no detecta una contradicción en un texto narrativo ni dos tablas
que miden lo mismo con etiquetas distintas. Acá se comparan, contra la capa normalizada `N` (y contra los archivos de salida):

  1. textos descriptivos  vs  tablas normalizadas
  2. suma de filas individuales  vs  universo (y totales de cada tabla)
  3. categorías mutuamente excluyentes (una etapa, una marca, una asistencia por lead) y dimensiones que no se mezclan
  4. identificadores únicos (leads, reuniones, anuncios, archivos entre sí)
  5. etapa ≠ calificación
  6. numeradores y denominadores compatibles (numerador ⊆ denominador, tasa = num ÷ den)
  7. cobertura temporal declarada
  8. datos faltantes tratados como desconocidos (nunca como 0)
  9. métricas rechazadas (por inconsistencia) ≠ métricas no calculables (por falta de información)

Un control que no verificó NADA cuenta como falla («sin cobertura»): evita que un patrón roto pase en silencio.
Todo trabaja sobre texto y datos ya generados (sin red) y se prueba contra el reporte congelado de la versión anterior."""
from __future__ import annotations

import csv
import re
from collections import Counter
from datetime import date
from pathlib import Path

import mako_control as CTRL

ETIQ_A_VENTANA = {"Ayer": "ayer", "7 días": "ult7", "7 previos": "ult7_previos", "28 días": "ult28", "28 previos": "ult28_previos",
                  "Mes actual": "mes_actual", "Mes ant. (mismo período)": "mes_anterior_mismo_periodo", "Mes anterior completo": "mes_anterior_completo",
                  "90 días": "ult90"}
ALIAS_VENT = {"Mes": "Mes actual", "7 prev": "7 previos", "28 prev": "28 previos", "Mes ant.": "Mes ant. (mismo período)", "Mes ant. completo": "Mes anterior completo"}

ETAPAS_MAKO = ("Descalificado", "Seguimientos", "Pre R1", "No responde", "Reprogramar", "Cerrados", "Calificado", "Seguimiento LT", "Lead entrante", "R2 Agendada")
_RX_MARCA = re.compile(r"calificado «sí»|marcado expl|pendiente de marcar|sin calificación todav|marca «(sí|no)»", re.I)

# Frases que mezclan etapa con calificación o convierten una etapa en pérdida (se suman a las de mako_control).
FRASES_DIMENSIONES = [
    (r"Descalificados comerciales", "«Descalificado» es una etapa; no se toma como descalificación comercial"),
    (r"\(pérdida de calificado\)", "estar en Seguimientos/No responde no es una pérdida confirmada"),
    (r"el lead no cumplía las condiciones comerciales", "no se sabe qué regla mueve un lead a «Descalificado»"),
    (r"Agenda ÷ leads\s*\|", "lead → agenda no es una conversión verificada"),
    (r"conv_agenda", "lead → agenda no es una métrica de conversión"),
]


def _ventana(c):
    c = ALIAS_VENT.get(c, c)
    return ETIQ_A_VENTANA.get(c)


def _num(txt):
    return CTRL.numero(re.sub(r"\*\*", "", txt))


def _res(id_, grupo, descripcion, n_verif, fallas):
    estado = "FALLA" if fallas else ("SIN COBERTURA" if n_verif == 0 else "ok")
    return {"id": id_, "grupo": grupo, "descripcion": descripcion, "verificados": n_verif, "fallas": fallas[:25], "estado": estado}


# ----------------------------------------------------------------------------- dimensiones desde los leads (para reportes viejos sin `dimensiones`)
def dimensiones(N, ventanas):
    if N.get("dimensiones"):
        return N["dimensiones"]
    ayer = (ventanas.get("ayer") or [None, None])[1]
    out = {}
    for w, (d, h) in ventanas.items():
        en = [f for f in N["leads"] if d <= f["alta_art"] <= h]
        def ast(f):
            a = f.get("asistencia_estado")
            if a:
                return a
            r = f.get("asistencia_r1")
            if r == "asistió" or r == "no vino":
                return r
            return "sin marcar (la reunión ya pasó)"
        out[w] = {"universo": len(en), "marca": dict(Counter(f["calificado"] for f in en)), "etapa": dict(Counter(f["etapa"] for f in en)),
                  "asistencia": dict(Counter(ast(f) for f in en))}
    return out


# ----------------------------------------------------------------------------- 1. textos vs tablas
def _ventana_de_seccion(L, i, rx=r"(?:Anuncios|Campañas|Conjuntos) — (.+)$"):
    for j in range(i, max(i - 400, -1), -1):
        m = re.match(r"^###\s+" + rx, L[j])
        if m:
            return _ventana(m.group(1).strip())
    return None


def textos_vs_tablas(md, N, ventanas):
    L, fallas, n_ok = md.split("\n"), [], 0
    dm = dimensiones(N, ventanas)
    # a) «Leads del CRM en la ventana … atribuido … sin atribución» (sección de anuncios)
    rx = re.compile(r"Leads del CRM en la ventana[^:]*: (\d+)[^\n]*?atribuid[oa]s? a un anuncio con nombre: (\d+|sin dato); sin anuncio atribuido: (\d+|sin dato)"
                    r"|Leads del CRM en la ventana[^:]*: (\d+); \*\*con anuncio atribuido: (\d+); sin atribución: (\d+)\*\*")
    for i, ln in enumerate(L):
        m = rx.search(ln)
        if not m:
            continue
        w = _ventana_de_seccion(L, i)
        a = (N.get("atribucion") or {}).get(w)
        if not a:
            fallas.append(f"línea {i + 1}: no se pudo asociar el texto de atribución a una ventana")
            continue
        uni, atr, sin = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(4), m.group(5), m.group(6))
        esp = (str(a["universo"]), str(a["atribuidos_lista"]), str(a["sin_atribucion_lista"]))
        n_ok += 1
        if (uni, atr, sin) != esp:
            fallas.append(f"línea {i + 1} ({w}): el texto dice universo {uni}, atribuidos {atr}, sin atribución {sin}; la conciliación individual da {esp[0]}, {esp[1]}, {esp[2]}")
    # b) lectura de «Descalificado»
    for i, ln in enumerate(L):
        m = re.search(r"En 28 días, (\d+) de los (\d+) leads que hoy están en la etapa «Descalificado» figuran «no vino»", ln)
        if m and "ult28" in dm and "etapa_x_asistencia" in dm["ult28"]:
            d = dm["ult28"]
            esp = (d.get("etapa_x_asistencia", {}).get("Descalificado|no vino", 0), d["etapa"].get("Descalificado", 0))
            n_ok += 1
            if (int(m.group(1)), int(m.group(2))) != esp:
                fallas.append(f"línea {i + 1}: «{m.group(1)} de {m.group(2)}» ≠ capa normalizada {esp}")
    # c) fechas de reserva
    for i, ln in enumerate(L):
        m = re.search(r"En 28 días (\d+) de (\d+) leads tienen fecha de reserva", ln)
        if m:
            en = [f for f in N["leads"] if ventanas["ult28"][0] <= f["alta_art"] <= ventanas["ult28"][1]]
            esp = (sum(1 for f in en if f.get("fecha_reserva")), len(en))
            n_ok += 1
            if (int(m.group(1)), int(m.group(2))) != esp:
                fallas.append(f"línea {i + 1}: «{m.group(1)} de {m.group(2)}» ≠ lista individual {esp}")
    # d) contador único de consultas
    c = N.get("consultas") or {}
    for i, ln in enumerate(L):
        m = re.search(r"Consultas realizadas: \*\*(\d+)\*\* \(Dashboard (\d+) · operaciones (\d+)\)", ln)
        if m:
            n_ok += 1
            if (int(m.group(1)), int(m.group(2)), int(m.group(3))) != (c.get("total"), c.get("dashboard"), c.get("operaciones")):
                fallas.append(f"línea {i + 1}: consultas {m.groups()} ≠ contador único {(c.get('total'), c.get('dashboard'), c.get('operaciones'))}")
    # e) mismo concepto con etiquetas distintas en tablas distintas
    conceptos = [
        (r"^(Leads nuevos \(alta\)|Leads de la ventana|\*\*Universo \(suma( de categorías)?\)\*\*|Leads con alta en la ventana.*)$", lambda w: dm[w]["universo"], "universo de leads"),
        (r"^(Con marca de calificación «sí» \(alta\)|Calificado «sí»)$", lambda w: dm[w]["marca"].get("sí", 0), "calificados «sí»"),
        (r"^(Con marca de calificación «no» explícita \(alta\)|No calificado, marcado explícitamente «no»)$", lambda w: dm[w]["marca"].get("no", 0), "calificados «no» explícitos"),
        (r"^(Calificación pendiente de marcar \(alta\)|Pendiente de marcar)$", lambda w: dm[w]["marca"].get("pendiente", 0), "calificación pendiente"),
        (r"^(Atribuidos \(lista\)|anuncio CI)$", lambda w: N["atribucion"][w]["categorias"].get("anuncio CI", 0) if w in N.get("atribucion", {}) else None, "atribuidos a anuncio CI"),
    ]
    for titulo, cab, filas in CTRL.tablas(md):
        cols = [(i, _ventana(c)) for i, c in enumerate(cab) if _ventana(c)]
        if not cols:
            continue
        for f in filas:
            for rx_, fn, nom in conceptos:
                if f and re.match(rx_, f[0]):
                    for i, w in cols:
                        if w not in dm or i >= len(f):
                            continue
                        v = _num(f[i])
                        esp = fn(w)
                        if v is None or esp is None:
                            continue
                        n_ok += 1
                        if abs(v - esp) > 0.5:
                            fallas.append(f"«{f[0]}» ({w}) en «{titulo}»: la tabla dice {f[i]}, la capa normalizada da {esp} ({nom})")
    return _res("textos_vs_tablas", "textos descriptivos vs tablas normalizadas",
                "frases con cifras y filas con etiquetas distintas coinciden con la capa normalizada", n_ok, fallas)


# ----------------------------------------------------------------------------- 2. sumas
def suma_filas_vs_universo(md, N, ventanas, out=None):
    fallas, n_ok = [], 0
    for titulo, cab, filas in CTRL.tablas(md):
        idx_tot = next((k for k, f in enumerate(filas) if re.match(r"^\*\*(Universo|Total)", f[0])), None)
        if idx_tot is not None and idx_tot > 0 and len(cab) > 1:
            previas = filas[:idx_tot]
            for ci in range(1, len(cab)):
                vals = [_num(f[ci]) if ci < len(f) else None for f in previas]
                tot = _num(filas[idx_tot][ci]) if ci < len(filas[idx_tot]) else None
                if tot is None or any(v is None for v in vals):
                    continue
                n_ok += 1
                if abs(sum(vals) - tot) > 0.5:
                    fallas.append(f"«{titulo}», columna «{cab[ci]}»: las filas suman {sum(vals):g} y el total dice {tot:g}")
        # total por fila (última columna «Total»)
        if cab and cab[-1] == "Total":
            for f in filas:
                v = [_num(x) for x in f[1:-1]]
                t = _num(f[-1])
                if t is None or any(x is None for x in v) or f[0].startswith("**"):
                    continue
                n_ok += 1
                if abs(sum(v) - t) > 0.5:
                    fallas.append(f"«{titulo}», fila «{f[0]}»: las columnas suman {sum(v):g} y el total dice {t:g}")
    # capa normalizada: filas individuales = universo en cada ventana
    for w, (d, h) in ventanas.items():
        a = (N.get("atribucion") or {}).get(w)
        if not a:
            continue
        en = [f for f in N["leads"] if d <= f["alta_art"] <= h]
        n_ok += 1
        if len(en) != a["universo"] or sum(a["categorias"].values()) != a["universo"]:
            fallas.append(f"{w}: {len(en)} filas individuales, universo {a['universo']}, suma de categorías {sum(a['categorias'].values())}")
        t = a.get("total_dashboard")
        if t is not None:
            n_ok += 1
            if int(t) != a["universo"]:
                fallas.append(f"{w}: universo individual {a['universo']} ≠ Dashboard {t}")
    # tabla individual del reporte vs leads de 90 días
    for titulo, cab, filas in CTRL.tablas(md):
        if titulo.startswith("Tabla individual") and "ult90" in ventanas:
            d, h = ventanas["ult90"]
            esp = sum(1 for f in N["leads"] if d <= f["alta_art"] <= h)
            n_ok += 1
            if len(filas) != esp:
                fallas.append(f"tabla individual: {len(filas)} filas en el reporte y {esp} leads de 90 días en la capa normalizada")
    if out:
        for nombre in ("oportunidades", "trazabilidad"):
            p = next(iter(sorted(Path(out).glob(f"{nombre}-*.csv"))), None)
            if p:
                with open(p, newline="", encoding="utf-8") as fh:
                    n_f = sum(1 for _ in csv.DictReader(fh))
                n_ok += 1
                if nombre == "oportunidades" and n_f != len(N["leads"]):
                    fallas.append(f"{p.name}: {n_f} filas y {len(N['leads'])} leads en la capa normalizada")
    return _res("suma_vs_universo", "suma de filas individuales vs universo", "las filas suman el universo y cada total de tabla es la suma de sus partes", n_ok, fallas)


# ----------------------------------------------------------------------------- 3. exclusión mutua
def exclusion_mutua(md, N, ventanas):
    fallas, n_ok = [], 0
    dm = dimensiones(N, ventanas)
    por_lead = Counter(f["lead_id"] for f in N["leads"])
    for w, d in dm.items():
        for dim in ("marca", "etapa", "asistencia"):
            if dim not in d:
                continue
            n_ok += 1
            if sum(d[dim].values()) != d["universo"]:
                fallas.append(f"{w}: las categorías de «{dim}» suman {sum(d[dim].values())} y el universo es {d['universo']} (no son una partición)")
    # una categoría de atribución por lead
    n_ok += 1
    sin_cat = [f["lead_id"] for f in N["leads"] if not f.get("categoria_atribucion")]
    if sin_cat:
        fallas.append(f"leads sin categoría de atribución: {sin_cat[:10]}")
    # un lead no puede estar dos veces
    n_ok += 1
    dup = [i for i, c in por_lead.items() if c > 1]
    if dup:
        fallas.append(f"leads repetidos en la capa normalizada: {dup[:10]}")
    # una tabla que arranca con el universo y sigue con categorías «de primer nivel» de calificación no puede superarlo (categorías superpuestas)
    for titulo, cab, filas in CTRL.tablas(md):
        if not filas or not re.match(r"^(Leads de la ventana|Leads nuevos \(alta\))", filas[0][0]):
            continue
        for ci in range(1, len(cab)):
            uni = _num(filas[0][ci]) if ci < len(filas[0]) else None
            partes = [_num(f[ci]) for f in filas[1:] if not f[0].startswith("…") and re.search(r"calificaci|descalific|pendiente", f[0], re.I) and ci < len(f)]
            partes = [p for p in partes if p is not None]
            if uni is None or len(partes) < 2:
                continue
            n_ok += 1
            if sum(partes) > uni + 0.5:
                fallas.append(f"«{titulo}», {cab[ci]}: las categorías de calificación/etapa suman {sum(partes):g} y el universo es {uni:g} (se superponen)")
    # tablas que dicen ser una partición (tienen fila de total) no mezclan etapa y calificación
    for titulo, cab, filas in CTRL.tablas(md):
        if not any(re.match(r"^\*\*(Universo|Total)", f[0]) for f in filas):
            continue
        primeras = [f[0] for f in filas if not f[0].startswith("**")]
        hay_marca = any(_RX_MARCA.search(x) for x in primeras)
        hay_etapa = any(re.search(r"etapa «|^(%s)$" % "|".join(ETAPAS_MAKO), x) for x in primeras)
        n_ok += 1
        if hay_marca and hay_etapa:
            fallas.append(f"«{titulo}»: una misma tabla con total mezcla filas de etapa y de marca de calificación (no son excluyentes)")
    return _res("exclusion_mutua", "categorías mutuamente excluyentes", "cada lead cae en una sola categoría por dimensión y ninguna tabla con total mezcla dimensiones", n_ok, fallas)


# ----------------------------------------------------------------------------- 4. ids únicos
def ids_unicos(N, out=None, md=None):
    fallas, n_ok = [], 0
    ids = [f["lead_id"] for f in N["leads"]]
    n_ok += 1
    if len(ids) != len(set(ids)):
        fallas.append("lead_id repetido en la capa normalizada")
    if md:
        for titulo, cab, filas in CTRL.tablas(md):
            if titulo.startswith("Tabla individual"):
                c = Counter(f[0] for f in filas)
                n_ok += 1
                rep = [k for k, v in c.items() if v > 1]
                if rep:
                    fallas.append(f"tabla individual: leads repetidos {rep[:10]}")
    if out:
        out = Path(out)
        def leer(nombre):
            p = next(iter(sorted(out.glob(f"{nombre}-*.csv"))), None)
            if not p:
                return None, None
            with open(p, newline="", encoding="utf-8") as fh:
                return p.name, list(csv.DictReader(fh))
        for nombre, clave in (("oportunidades", ("lead_id",)), ("trazabilidad", ("lead_id",)), ("anuncios", ("anuncio_id",))):
            nom, filas = leer(nombre)
            if filas is None:
                continue
            k = [c for c in clave if filas and c in filas[0]]
            if not k:
                continue
            c = Counter(tuple(f[x] for x in k) for f in filas)
            n_ok += 1
            rep = [a for a, b in c.items() if b > 1]
            if rep:
                fallas.append(f"{nom}: clave {k} repetida {rep[:5]}")
        nom, filas = leer("reuniones")
        if filas:
            c = Counter((f["tipo_registro"], f["lead_id"], f["reunion"], f["fecha"], f.get("hora_ART")) for f in filas)
            n_ok += 1
            rep = [a for a, b in c.items() if b > 1]
            if rep:
                fallas.append(f"{nom}: reunión repetida {rep[:5]}")
        # los mismos leads en todos los archivos individuales
        _, op = leer("oportunidades")
        _, tz = leer("trazabilidad")
        if op and tz:
            n_ok += 1
            a, b = {str(f["lead_id"]) for f in op}, {str(f["lead_id"]) for f in tz}
            if not b <= a:
                fallas.append(f"trazabilidad tiene {len(b - a)} leads que no están en oportunidades")
    return _res("ids_unicos", "identificadores únicos", "un registro por lead / reunión / anuncio y los archivos coinciden entre sí", n_ok, fallas)


# ----------------------------------------------------------------------------- 5. etapa ≠ calificación
def etapa_vs_calificacion(md, N, ventanas, out=None):
    fallas, n_ok = [], 0
    for n_, ln in enumerate(md.split("\n"), 1):
        for pat, motivo in FRASES_DIMENSIONES:
            if re.search(pat, ln):
                fallas.append(f"línea {n_}: {motivo}")
    n_ok += 1
    dm = dimensiones(N, ventanas)
    # la capa tiene que poder responder las dos dimensiones por separado
    for w, d in dm.items():
        n_ok += 1
        if "marca" not in d or "etapa" not in d:
            fallas.append(f"{w}: falta la dimensión marca o etapa en la capa normalizada")
    if out:
        p = next(iter(sorted(Path(out).glob("oportunidades-*.csv"))), None)
        if p:
            with open(p, newline="", encoding="utf-8") as fh:
                for f in csv.DictReader(fh):
                    n_ok += 1
                    if f.get("cliente_perdido", "").startswith("descalificado (registrado)") or f.get("cliente_perdido") == "registrado en MaKo, a confirmar":
                        fallas.append(f"oportunidades: lead {f['lead_id']} marcado como cliente perdido por su etapa")
                        break
    return _res("etapa_vs_calificacion", "etapa distinta de calificación", "etapa, marca de calificación y asistencia se informan por separado; ninguna etapa se toma como pérdida confirmada", n_ok, fallas)


# ----------------------------------------------------------------------------- 6. numeradores y denominadores
def num_den(md, N, ventanas):
    fallas, n_ok = [], 0
    for titulo, cab, filas in CTRL.tablas(md):
        if cab[:5] == ["Conversión", "Ventana", "Numerador", "Denominador", "Tasa"]:
            for f in filas:
                num, den = _num(f[2]), _num(f[3])
                if num is None or den is None:
                    continue
                w = _ventana(f[1])
                tasa_txt = f[4]
                n_ok += 1
                if "rechazada" in tasa_txt:
                    continue
                if den == 0:
                    if _num(tasa_txt) is not None:
                        fallas.append(f"«{f[0]}» ({f[1]}): denominador 0 con una tasa numérica")
                    continue
                t = _num(tasa_txt)
                if t is not None and abs(num / den * 100 - t) > 0.06:
                    fallas.append(f"«{f[0]}» ({f[1]}): {num:g}/{den:g} = {num / den * 100:.1f}% y la tabla dice {tasa_txt}")
                if "÷ asistieron" in f[0] and num > den:
                    fallas.append(f"«{f[0]}» ({f[1]}): el numerador {num:g} supera al denominador {den:g}")
                if "Calificados" in f[0] and w:
                    c = next((c for c in N.get("conciliaciones", []) if c["id"] == f"califsubconj_{w}"), None)
                    n_ok += 1
                    if c is None:
                        fallas.append(f"«{f[0]}» ({f[1]}): no existe la conciliación de numerador ⊆ denominador")
                    elif c["estado"] == "NO concilia" and _num(tasa_txt) is not None:
                        fallas.append(f"«{f[0]}» ({f[1]}): el numerador no es subconjunto del denominador y la tasa no está rechazada")
        if titulo.startswith("Numeradores y denominadores"):
            for f in filas:
                num, den, res = _num(f[2]), _num(f[3]), _num(f[4])
                if None in (num, den, res) or den == 0:
                    continue
                n_ok += 1
                if not any(abs(num / den * k - res) <= max(0.06, abs(res) * 0.002) for k in (1, 100, 1000)):
                    fallas.append(f"«{f[0]}» ({f[1]}): {num:g}/{den:g} no da {f[4]}")
    return _res("num_den", "numeradores y denominadores", "cada tasa se recalcula desde su numerador y denominador, y el numerador pertenece a la población del denominador", n_ok, fallas)


# ----------------------------------------------------------------------------- 7. cobertura temporal
def cobertura_temporal(md, N, ventanas):
    fallas, n_ok = [], 0
    rv = (N.get("reuniones") or {}).get("ventanas") or {}
    parciales = [w for w, e in rv.items() if str(e).startswith("parcial")]
    for titulo, cab, filas in CTRL.tablas(md):
        if len(cab) > 3 and cab[0] == "Ventana" and "Cobertura del calendario" in cab and "Lectura" in cab:
            ic = cab.index("Cobertura del calendario")
            il = cab.index("Lectura")
            for f in filas:
                w = _ventana(f[0])
                if w in rv:
                    n_ok += 1
                    if str(rv[w]).startswith("parcial") and not (f[ic].startswith("parcial") and "NO comparable" in f[il]):
                        fallas.append(f"{f[0]}: el calendario cubre la ventana solo en parte y la fila no lo marca como no comparable")
                    if not str(rv[w]).startswith("parcial") and f[ic].startswith("parcial"):
                        fallas.append(f"{f[0]}: la fila dice parcial y la capa normalizada dice completa")
    n_ok += 1 if not parciales else 0
    if parciales and not any("parcial" in ln and "calendario" in ln.lower() for ln in md.split("\n")):
        fallas.append("hay ventanas con cobertura parcial del calendario y el reporte no lo dice")
    # ninguna conversión de R1 usa una ventana parcial sin avisar
    for titulo, cab, filas in CTRL.tablas(md):
        if cab[:2] == ["Conversión", "Ventana"]:
            for f in filas:
                w = _ventana(f[1])
                n_ok += 1
                if w in parciales and "R1" in f[0]:
                    fallas.append(f"«{f[0]}» ({f[1]}): usa una ventana con cobertura parcial del calendario")
    return _res("cobertura_temporal", "cobertura temporal", "toda ventana con cobertura parcial se declara y no alimenta una conversión", n_ok, fallas)


# ----------------------------------------------------------------------------- 8. faltantes = desconocidos
CELDA_NO_NUMERICA = re.compile(r"sin dato|rechazada|no calculable|base<3|—|s/d", re.I)


def desconocidos_no_cero(md, metricas, etiquetas):
    """metricas: {clave: {ventana: {valor, numerador, denominador}}}; etiquetas: {clave: etiqueta del tablero}.
    Si la métrica no tiene valor (None) y no es un ratio con denominador 0, la celda del tablero no puede ser un número."""
    fallas, n_ok = [], 0
    por_etq = {v: k for k, v in etiquetas.items()}
    for titulo, cab, filas in CTRL.tablas(md):
        cols = [(i, _ventana(c)) for i, c in enumerate(cab) if _ventana(c)]
        if not cols or not titulo.startswith(("Publicidad", "Landing y VSL", "Funnel por fecha", "Reuniones por fecha", "Economía registrada")):
            continue
        for f in filas:
            k = por_etq.get(f[0])
            if not k or k not in metricas:
                continue
            for i, w in cols:
                m = metricas[k].get(w)
                if m is None or i >= len(f):
                    continue
                if m.get("valor") is None:
                    n_ok += 1
                    if _num(f[i]) is not None and not CELDA_NO_NUMERICA.search(f[i]):
                        fallas.append(f"«{f[0]}» ({w}): sin valor en los datos y el reporte muestra {f[i]}")
                elif _num(f[i]) is None and not CELDA_NO_NUMERICA.search(f[i]):
                    pass
    return _res("faltantes_desconocidos", "datos faltantes", "un dato que MaKo no devolvió se muestra como «sin dato», nunca como 0", n_ok, fallas)


# ----------------------------------------------------------------------------- 9. rechazada ≠ no calculable
def rechazada_vs_no_calculable(md, N, no_calculables):
    """rechazada = hay datos pero una identidad no cierra (con la conciliación que lo prueba); no calculable = falta información externa (con quién la aporta)."""
    fallas, n_ok = [], 0
    rech = set((N.get("rechazadas") or {}).keys())
    nc = {x["metrica"] for x in no_calculables}
    n_ok += 1
    if rech & nc:
        fallas.append(f"métricas que figuran a la vez como rechazadas y no calculables: {sorted(rech & nc)}")
    for x in no_calculables:
        n_ok += 1
        if not (x.get("falta") and x.get("quien") and x.get("motivo")):
            fallas.append(f"«{x['metrica']}» no calculable sin decir qué falta y quién lo aporta")
    ids_malos = {c["id"] for c in N.get("conciliaciones", []) if c["estado"] == "NO concilia"}
    for m, motivos in (N.get("rechazadas") or {}).items():
        n_ok += 1
        if not ids_malos:
            fallas.append(f"«{m}» está rechazada y ninguna conciliación falla")
    for ln_n, ln in enumerate(md.split("\n"), 1):
        for x in no_calculables:
            if x["metrica"] in ln and "rechazada (no concilia)" in ln:
                fallas.append(f"línea {ln_n}: «{x['metrica']}» es no calculable por falta de información y aparece como «rechazada (no concilia)»")
    return _res("rechazada_vs_no_calculable", "métricas rechazadas vs no calculables", "rechazada = inconsistencia comprobada; no calculable = falta información externa; nunca ambas", n_ok, fallas)


# ----------------------------------------------------------------------------- orquestador
def verificar(md, N, ventanas, out=None, metricas=None, etiquetas=None, no_calculables=None):
    """-> {"controles": [...], "ok": bool}. `ventanas`: {w: (desde, hasta)} con fechas ISO (str) o date."""
    vi = {w: (d.isoformat() if isinstance(d, date) else d, h.isoformat() if isinstance(h, date) else h) for w, (d, h) in ventanas.items()}
    r = [textos_vs_tablas(md, N, vi), suma_filas_vs_universo(md, N, vi, out), exclusion_mutua(md, N, vi), ids_unicos(N, out, md),
         etapa_vs_calificacion(md, N, vi, out), num_den(md, N, vi), cobertura_temporal(md, N, vi)]
    if metricas is not None and etiquetas is not None:
        r.append(desconocidos_no_cero(md, metricas, etiquetas))
    if no_calculables is not None:
        r.append(rechazada_vs_no_calculable(md, N, no_calculables))
    return {"controles": r, "ok": all(x["estado"] == "ok" for x in r)}
