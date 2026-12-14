"""Control del reporte ya renderizado (V4-a2).

No mira los datos sino el texto final: lee las tablas de Markdown, arma «(métrica, ventana) → valor» y falla si una misma
métrica aparece con dos valores distintos en secciones distintas; además busca frases que ya no deben aparecer
(por ejemplo, presentar la etapa interna `ganado` como cierre real o asumir que un anuncio desconocido es de CI).
Corre en cada extracción y en los tests, con los mismos criterios."""
from __future__ import annotations

import re

# Frases que dejaron de ser válidas (definiciones de JuanFran del 13/12 y revisión V4-a2).
FRASES_PROHIBIDAS = [
    (r"se asumen de CI", "un anuncio de campaña sin clasificar no se asume CI"),
    (r"la que MaKo cuenta como cierre", "la etapa interna `ganado` no es una venta cerrada"),
    (r"Cierres? (confirmados?|reales?|ganados?)\s*[:=|]", "no hay cierres reales verificables sin los cobros de Eva"),
    (r"\bCAC\s+(real|publicitario|completo)?\s*[:=]\s*(USD\s*)?\d", "no se calcula CAC hasta tener cobros reales"),
    (r"\bROAS\s+(real|contratado|cobrado)?\s*[:=]\s*\d", "no se calcula ROAS hasta tener cobros reales"),
    (r"close rate[^.|\n]{0,40}\d+(\.\d+)?\s?%", "no se informa tasa de cierre real"),
    (r"Calificados\s*→\s*cierres[^.\n]*\d+(\.\d+)?\s?%", "no se informa pérdida entre calificados y cierres"),
]

VENTANAS = {"Ayer", "7 días", "7 prev", "7 previos", "28 días", "28 prev", "28 previos", "Mes", "Mes actual", "Mes ant.", "Mes ant. (mismo período)",
            "Mes ant. completo", "Mes anterior completo", "90 días"}
_ALIAS = {"Mes": "Mes actual", "7 prev": "7 previos", "28 prev": "28 previos", "Mes ant.": "Mes ant. (mismo período)",
          "Mes ant. completo": "Mes anterior completo"}

_NUM = re.compile(r"^\*{0,2}(-?[\d.,]+)\s?(%|x)?\*{0,2}$")


def tablas(md: str):
    """-> lista de (titulo, encabezado, filas) de cada tabla Markdown."""
    out, titulo, i, L = [], "", 0, md.split("\n")
    while i < len(L):
        ln = L[i]
        if ln.startswith("#"):
            titulo = ln.lstrip("# ").strip()
        if ln.startswith("|") and i + 1 < len(L) and re.match(r"^\|(\s*:?-+:?\s*\|)+\s*$", L[i + 1]):
            cab = [c.strip() for c in ln.strip().strip("|").split("|")]
            filas, j = [], i + 2
            while j < len(L) and L[j].startswith("|"):
                filas.append([c.strip() for c in L[j].strip().strip("|").split("|")])
                j += 1
            out.append((titulo, cab, filas))
            i = j
            continue
        i += 1
    return out


def numero(txt: str):
    """«1,242.12» → 1242.12 ; «12.5%» → 12.5 ; «sin dato» → None. Solo formato del reporte (coma de miles, punto decimal)."""
    m = _NUM.match(txt.strip())
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def valores(md: str, etiquetas_canonicas):
    """-> {(etiqueta, ventana): [(valor, titulo_tabla)]} solo para filas cuya etiqueta es una métrica canónica del tablero."""
    canon = set(etiquetas_canonicas)
    out = {}
    for titulo, cab, filas in tablas(md):
        cols = [(i, _ALIAS.get(c, c)) for i, c in enumerate(cab) if c in VENTANAS]
        if not cols:
            continue
        for f in filas:
            if not f or f[0] not in canon:
                continue
            for i, w in cols:
                if i < len(f):
                    v = numero(f[i])
                    if v is not None:
                        out.setdefault((f[0], w), []).append((v, titulo))
    return out


def conflictos(md: str, etiquetas_canonicas, tol=0.005):
    """Misma métrica y misma ventana con valores distintos en dos tablas."""
    bad = []
    for (et, w), xs in valores(md, etiquetas_canonicas).items():
        base = xs[0][0]
        for v, titulo in xs[1:]:
            if abs(v - base) > max(tol, abs(base) * 1e-6):
                bad.append({"metrica": et, "ventana": w, "valores": [(x[0], x[1]) for x in xs]})
                break
    return bad


def frases(md: str):
    """Frases prohibidas presentes en el texto (con su motivo y la línea)."""
    out = []
    for n_, ln in enumerate(md.split("\n"), 1):
        for pat, motivo in FRASES_PROHIBIDAS:
            if re.search(pat, ln, flags=re.I):
                out.append({"linea": n_, "patron": pat, "motivo": motivo, "texto": ln[:160]})
    return out


def numeracion(md: str):
    """Encabezados duplicados de sección numerada (p. ej. dos «## 6.1»). -> lista de duplicados."""
    vistos, dup = {}, []
    for ln in md.split("\n"):
        m = re.match(r"^(#{2,3})\s+(\d+(?:\.\d+)*)[\s.]", ln)
        if m:
            k = m.group(2)
            if k in vistos and vistos[k] == m.group(1):
                dup.append(k)
            vistos[k] = m.group(1)
    return dup


def revisar(md: str, etiquetas_canonicas):
    c, f, d = conflictos(md, etiquetas_canonicas), frases(md), numeracion(md)
    return {"conflictos_de_valores": c, "frases_prohibidas": f, "numeracion_duplicada": d,
            "ok": not (c or f or d)}
