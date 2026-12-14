"""Informe de validación de la corrida, generado SIEMPRE desde los datos reales de esa corrida (nunca escrito a mano):
llamadas, errores, cobertura, pruebas automáticas ejecutadas en ese momento, controles de consistencia, métricas rechazadas, conciliaciones, historial y pendientes."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path


def ejecutar_pruebas(aqui, timeout=300):
    """Corre la suite local (`tests/`) y devuelve {"ejecutadas", "fallas", "errores", "omitidas", "ok", "salida"}. Sin carpeta de pruebas -> {"ejecutadas": None, ...}."""
    aqui = Path(aqui)
    if not (aqui / "tests").is_dir():
        return {"ejecutadas": None, "ok": None, "fallas": None, "errores": None, "omitidas": None, "salida": "no hay carpeta `tests/`: las pruebas no se ejecutaron"}
    try:
        r = subprocess.run([sys.executable, "-I", "-m", "unittest", "discover", "-s", "tests"], cwd=str(aqui), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"ejecutadas": None, "ok": None, "fallas": None, "errores": None, "omitidas": None, "salida": f"no se pudieron ejecutar las pruebas: {e}"}
    return analizar_salida_pruebas(r.stderr + r.stdout)


def analizar_salida_pruebas(texto):
    m = re.search(r"Ran (\d+) tests?", texto)
    if not m:
        return {"ejecutadas": None, "ok": False, "fallas": None, "errores": None, "omitidas": None, "salida": texto[-400:]}
    n = int(m.group(1))
    cola = texto.strip().splitlines()[-1] if texto.strip() else ""
    num = lambda k: int(re.search(rf"{k}=(\d+)", cola).group(1)) if re.search(rf"{k}=(\d+)", cola) else 0
    ok = cola.startswith("OK")
    return {"ejecutadas": n, "ok": ok, "fallas": num("failures"), "errores": num("errors"), "omitidas": num("skipped"), "salida": cola}


def informe(fecha, man, pruebas, consistencia=None, historia=None, series=None, duplicados=None, entrega=None):
    """Markdown del informe de validación. Todo número sale de los argumentos."""
    cob = man.get("cobertura") or {}
    con = man.get("consultas") or {}
    concil = man.get("conciliaciones") or {}
    pend = man.get("pendientes") or {}
    L = [f"# Informe de validación (corte {fecha}, extractor {man.get('extractor')})", "",
         f"Generado automáticamente por la corrida ({man.get('generado')}). **Estado de la extracción: {man.get('estado_extraccion')}.**", ""]
    ok_global = (pruebas.get("ok") is True) and not man.get("errores") and man.get("control_reporte_ok") is not False
    L += [f"**Resultado: {'sin hallazgos bloqueantes' if ok_global and man.get('estado_extraccion') == 'completa' else 'con limitaciones declaradas (ver abajo)'}.**", "", "## Resultados medidos en esta corrida", ""]
    L += ["| Control | Resultado |", "|---|---|"]
    if pruebas.get("ejecutadas") is None:
        L.append(f"| Pruebas automáticas | no ejecutadas: {pruebas.get('salida')} |")
    else:
        L.append(f"| Pruebas automáticas (ejecutadas durante la corrida) | {pruebas['ejecutadas']} ejecutadas · {'todas OK' if pruebas['ok'] else 'HAY FALLAS'} "
                 f"· fallas {pruebas['fallas']} · errores {pruebas['errores']} · omitidas {pruebas['omitidas']} |")
    L.append(f"| Consultas a MaKo | {man.get('llamadas')} llamadas · {len(man.get('errores') or [])} con error · "
             f"{con.get('dashboard')} del Dashboard + {con.get('dashboard_filtradas')} filtradas + {con.get('operaciones')} operaciones |")
    L.append(f"| Cobertura de verificaciones | {cob.get('completas')} de {cob.get('entradas')} completas · {cob.get('truncadas')} truncadas · {cob.get('no_coinciden')} no coinciden · {cob.get('con_errores')} con errores |")
    L.append(f"| Consultas truncadas sin recuperar | {len(man.get('consultas_truncadas_sin_recuperar') or [])} |")
    L.append(f"| Control del reporte renderizado | {'OK' if man.get('control_reporte_ok') else 'REVISAR'} |")
    if consistencia:
        malos = [c for c in consistencia.get("controles", []) if c["estado"] != "ok"]
        tot = sum(c["verificados"] for c in consistencia.get("controles", []))
        L.append(f"| Controles de consistencia | {len(consistencia.get('controles', []))} controles · {tot} comprobaciones · {'todos OK' if not malos else str(len(malos)) + ' EN REVISIÓN'} |")
    L.append(f"| Conciliaciones | concilia {concil.get('concilia', 0)} · diferencia explicada {concil.get('diferencia explicada', 0)} · NO concilia {concil.get('NO concilia', 0)} · no verificable {concil.get('no verificable', 0)} |")
    L.append(f"| Métricas rechazadas (no concilian) | {', '.join(man.get('metricas_rechazadas') or []) or 'ninguna'} |")
    L.append(f"| Archivos del manifiesto | {len(man.get('archivos_generados') or [])} generados · faltantes {len(man.get('archivos_faltantes') or [])} · problemas {len(man.get('problemas_de_salidas') or [])} |")
    if entrega is not None:
        L.append(f"| Entrega a Drive (plan de `mako_entrega.py`) | {'completa' if entrega.get('ok') else 'INCOMPLETA: ' + '; '.join(entrega.get('problemas') or [])} · {len(entrega.get('archivos') or [])} archivos |")
    L.append(f"| Claves repetidas en `datos-completo` | {man.get('claves_repetidas_datos_completo', 0)} |")
    if historia is not None:
        h = historia
        L.append(f"| Historial | {h.get('estado')}{' · comparado con el corte ' + str((h.get('elegido') or {}).get('corte')) if h.get('elegido') else ''}{' · ' + h['mensaje'] if h.get('mensaje') else ''} |")
    if series:
        L.append(f"| Series diarias | {series[0]}: {series[1]} |")
    L += ["", "## Pendientes", "", f"Resueltos {pend.get('resuelto', 0)} · parciales {pend.get('parcial', 0)} · bloqueados por acceso {pend.get('bloqueado por acceso', 0)} · pendientes de datos externos {pend.get('pendiente de datos externos', 0)}. Detalle: `pendientes-{fecha}.csv`.", ""]
    if duplicados:
        L += ["## Nombres repetidos dentro de una misma tabla", "", "Dos anuncios distintos con el mismo nombre se agrupan por nombre en el Dashboard. En `datos-completo` la segunda aparición lleva el sufijo « [#2]» y la clave de cada fila es única:", ""]
        L += [f"- {d['ventana']} · `{d['fuente']}` · «{d['nombre']}» ×{d['apariciones']}" for d in duplicados[:20]]
        L.append("")
    if man.get("notas"):
        L += ["## Notas de la corrida", ""] + [f"- {n}" for n in man["notas"]] + [""]
    L += ["## Qué NO prueba este informe", "",
          "- Que las cifras coincidan con la realidad del negocio: solo que son coherentes entre sí y con lo que MaKo devuelve.",
          "- Datos de Eva (finanzas) ni de Joan (WhatsApp, outbound, ofertas): mientras no los carguen, aparecen como «no disponible».",
          "- Lecturas en vivo de Meta: pendientes de autorización (`docs/11_accesos_meta_pendientes.md`).", ""]
    return "\n".join(L)
