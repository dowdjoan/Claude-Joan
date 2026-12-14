#!/usr/bin/env python3
"""Plan de entrega de una corrida: verifica que TODOS los archivos del manifiesto existan, no estén vacíos y coincidan con su huella (sha256),
y lista, uno por uno, qué subir a la carpeta privada «reportes» de Drive y con qué referencia.

Uso:  python3 -I mako_entrega.py [AAAA-MM-DD] [--sufijo final] [--carpeta ruta/a/salidas/AAAA-MM-DD]
Código de salida 0 = entrega completa; 1 = falta algo (la lista dice qué). No sube nada por sí mismo: solo lectura local.

Nunca aparecen en el plan: raw.json, .extraccion.pkl, datos.csv sin fecha ni la clasificación del negocio."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
NUNCA_SUBIR = {"raw.json", ".extraccion.pkl", "datos.csv", "datos.json", "kpi.csv", "reporte.md", "manifest.json", "cobertura.json", "conciliacion_leads.json", "clasificacion_negocio.json"}


def sha256_de(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as fh:
        for bloque in iter(lambda: fh.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def huellas(carpeta, nombres):
    """-> [{nombre, bytes, sha256}] de cada archivo existente."""
    out = []
    for n in nombres:
        r = Path(carpeta) / n
        if r.exists():
            out.append({"nombre": n, "bytes": r.stat().st_size, "sha256": sha256_de(r)})
    return out


def plan(carpeta, fecha, sufijo=""):
    """-> {"ok": bool, "problemas": [...], "archivos": [{nombre, nombre_drive, ruta, bytes, sha256, referencia, historial}]}.
    `historial` marca los dos archivos (kpi y manifiesto) con los que se reconstruye `salidas/_historial/` al día siguiente."""
    carpeta = Path(carpeta).resolve()
    ruta_man = carpeta / f"manifest-{fecha}.json"
    if not ruta_man.exists():
        return {"ok": False, "problemas": [f"falta {ruta_man.name}: la corrida no terminó"], "archivos": []}
    try:
        man = json.loads(ruta_man.read_text(encoding="utf-8"))
    except ValueError:
        return {"ok": False, "problemas": [f"{ruta_man.name} no es un JSON válido"], "archivos": []}
    problemas = [f"el manifiesto declara faltante: {x}" for x in man.get("archivos_faltantes") or []]
    problemas += [f"el manifiesto declara un problema: {x}" for x in man.get("problemas_de_salidas") or []]
    declarados = {d["nombre"]: d for d in man.get("archivos_detalle") or []}
    archivos = []
    for n in man.get("archivos_generados") or []:
        if n in NUNCA_SUBIR:
            problemas.append(f"{n} figura entre los archivos a entregar pero es de uso interno")
            continue
        r = carpeta / n
        if not r.exists():
            problemas.append(f"falta {n}")
            continue
        if r.stat().st_size == 0:
            problemas.append(f"{n} está vacío")
            continue
        sha = sha256_de(r)
        d = declarados.get(n)
        if d and d.get("sha256") != sha:
            problemas.append(f"{n} cambió después de generarse el manifiesto (huella distinta)")
        elif not d and n != ruta_man.name:
            problemas.append(f"{n} no tiene huella en el manifiesto (`archivos_detalle`)")
        base, _, ext = n.rpartition(".")
        nombre_drive = f"{base}-{sufijo.lstrip('-')}.{ext}" if sufijo else n
        archivos.append({"nombre": n, "nombre_drive": nombre_drive, "ruta": str(r), "bytes": r.stat().st_size, "sha256": sha,
                         "referencia": f"sha256:{sha}:{r}", "historial": n.startswith(("kpi-", "manifest-"))})
    return {"ok": not problemas, "problemas": problemas, "archivos": archivos}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("fecha", nargs="?", help="AAAA-MM-DD (por defecto, la carpeta más reciente de salidas/)")
    ap.add_argument("--sufijo", default="", help="sufijo para el nombre en Drive (el conector no sobrescribe), p. ej. rev2 o final")
    ap.add_argument("--carpeta", help="carpeta de la corrida (por defecto salidas/<fecha>)")
    a = ap.parse_args(argv)
    salidas = AQUI / "salidas"
    fecha = a.fecha
    if not fecha and not a.carpeta:
        cand = sorted(p.name for p in salidas.glob("????-??-??") if (p / f"manifest-{p.name}.json").exists())
        if not cand:
            print("No hay ninguna corrida con manifiesto en salidas/.")
            return 1
        fecha = cand[-1]
    carpeta = Path(a.carpeta) if a.carpeta else salidas / fecha
    fecha = fecha or carpeta.name
    p = plan(carpeta, fecha, a.sufijo)
    print(f"Entrega de la corrida {fecha}: {'COMPLETA' if p['ok'] else 'INCOMPLETA'} · {len(p['archivos'])} archivos para subir")
    for x in p["archivos"]:
        print(f"  {'[historial] ' if x['historial'] else '            '}{x['nombre_drive']}  ({x['bytes']} bytes)  {x['referencia']}")
    for m in p["problemas"]:
        print(f"  PROBLEMA: {m}")
    return 0 if p["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
