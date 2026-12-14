#!/usr/bin/env python3
"""Genera docs/02_diccionario_metricas.md y docs/03_mapa_fuentes.md desde el código (así no se desactualizan).

Uso:  python3 reporte-diario/generar_docs.py
"""
import importlib.util
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
spec = importlib.util.spec_from_file_location("mako_extract", AQUI / "mako_extract.py")
X = importlib.util.module_from_spec(spec)
sys.modules["mako_extract"] = X
spec.loader.exec_module(X)

# clave -> (numerador, denominador, factor)
RAZONES = {
    "ctr_enlace_ci": ("clics de enlace CI", "impresiones CI", "×100"), "cpc_enlace_ci": ("inversión CI (USD)", "clics de enlace CI", "×1"),
    "cpm_ci": ("inversión CI (USD)", "impresiones CI", "×1000"), "costo_vista_meta_ci": ("inversión CI (USD)", "visitas a landing según Meta CI", "×1"),
    "costo_agenda_meta_ci": ("inversión CI (USD)", "eventos AGENDA de Meta CI", "×1"), "play_rate": ("espectadores de VSL", "personas con cualquier evento de VSL", "×100"),
    "tasa_final": ("llegaron al final", "medidos", "×100"), "costo_lead_atrib_ci": ("inversión CI (USD)", "leads atribuidos a campañas CI (por ID)", "×1"),
    "costo_lead_cota_inf_ci": ("inversión CI (USD)", "leads atribuidos a CI + leads sin campaña", "×1"),
    "costo_agenda_atrib_ci": ("inversión CI (USD)", "agendas de leads atribuidos a campañas CI (por ID)", "×1"),
    "conv_asist": ("asistieron", "agendas (por alta)", "×100"),
    "conv_calif": ("calificados", "asistieron (por alta)", "×100"), "cobertura_marcado": ("R1 realizadas + no-show marcados", "R1 programadas", "×100"),
    "show_piso": ("R1 realizadas", "R1 programadas", "×100"), "show_marcadas": ("R1 realizadas", "R1 realizadas + no-show marcados", "×100"),
}
FUENTE = {"pub": ("Dashboard · conjunto `meta`, solo campañas cuyo ID figura como CI en `clasificacion_negocio.json`", "día de gasto de Meta (zona del negocio)",
                  "Meta llega con 1 día de atraso; el último día puede ser provisorio y luego recalcularse"),
          "lan": ("Dashboard · conjuntos `visitas`, `vsl`, `retencion_vsl`, `clics`, `formularios` (píxel de MaKo)", "fecha del evento del píxel",
                  "sin corte por campaña ni anuncio; los visitantes únicos no se pueden sumar entre días ni páginas"),
          "crm": ("Dashboard · conjunto `leads`, fecha = alta", "fecha de alta del lead (cohorte)", "cohortes recientes inmaduras: no comparar con maduras"),
          "reu": ("`metricas/numeros` y calendario de llamadas", "fecha de la reunión", "sin marcar ≠ no vino; reprogramaciones sin historial"),
          "eco": ("Dashboard · conjunto `revenue`", "fecha de cierre / cobro registrada en MaKo", "es lo registrado en MaKo, no la contabilidad del negocio; sin Eva no hay verificación")}
LIM = {"visitas": "incluye página de gracias y de prueba: usar `visitas_ci` para visitantes elegibles",
       "visitantes": "no sumable; incluye todas las páginas", "play_rate": "indicador técnico SECUNDARIO: el denominador son personas con CUALQUIER evento de VSL (incluye autoplay y otras páginas) y no filtra por landing; el indicador principal es `play_propio_pct` (play propio ÷ visitantes elegibles de la landing CI)",
       "pendiente": "flujo: pendiente de las cuotas con vencimiento DENTRO de la ventana; el saldo total al corte es `saldo_pendiente_corte` (stock, no depende de la ventana)",
       "saldo_pendiente_corte": "stock actual de cobranza; igual en todas las ventanas por definición",
       "etapa_calificado_alta": "cuenta la etapa interna `ganado` («Calificado»): no es venta cerrada", "etapa_calificado_fecha": "idem: no es venta cerrada",
       "vendido": "registrado en MaKo; 0 registrado ≠ 0 real", "cobrado": "registrado en MaKo; 0 registrado ≠ 0 real"}

L = ["# Diccionario de métricas (generado desde el código)", "",
     "Cada métrica: ID (`clave`), definición, fórmula, numerador y denominador (si es ratio), unidad, fuente, fecha usada, granularidad, actualización y limitaciones. "
     "Estados de disponibilidad posibles: " + ", ".join(X.DISPONIBILIDAD) + ". Cero ≠ desconocido: un denominador 0 se informa «no calculable (den. 0)»; una fuente que no devuelve el dato, «sin dato».", "",
     "Ventanas: " + ", ".join(f"`{k}`" for k in X.VENTANAS_TABLERO) + " (+ `ayer_previo`, interna, para detectar correcciones). Zona America/Argentina/Buenos_Aires.", "",
     "| ID | Métrica | Bloque | Unidad | Fórmula | Numerador | Denominador | Fuente | Fecha usada | Granularidad | Actualización | Limitaciones |",
     "|---|---|---|---|---|---|---|---|---|---|---|---|"]
UN = {"n": "cantidad", "usd": "USD", "pct": "%", "d1": "decimal", "x": "veces"}
for m in X.METRICAS:
    f, fecha, lim = FUENTE[m["bloque"]]
    rz = RAZONES.get(m["clave"])
    formula = f"numerador ÷ denominador {rz[2]}" if rz else "valor directo de la fuente"
    L.append("| " + " | ".join(str(x).replace("|", "/") for x in (
        m["clave"], m["etiqueta"], X.ETIQ_BLOQUE[m["bloque"]], UN.get(m["fmt"], m["fmt"]), formula, rz[0] if rz else "—", rz[1] if rz else "—", f, fecha,
        "por ventana (agregado)", "diaria (una corrida a las 07:00)", (LIM.get(m["clave"]) or lim))) + " |")
L += ["", "## Métricas fuera del tablero (en bloques específicos)", "",
      "- **Hook rate / hold rate**: se muestran los de MaKo (`ads/estadisticas/anuncios`: `hook_rate_pct`, `hold_rate_pct`) y, en guiones, plays de 3 s ÷ impresiones (hook) y ThruPlays ÷ plays de 3 s. "
      "Fórmula exacta de MaKo no documentada en la API: se informa como «registrada por MaKo».",
      "- **Retención de VSL**: por porcentaje y por minuto absoluto (`landing/landings/retencion`), separando «todos» (con autoplay) y «solo play propio».",
      "- **Conciliación anuncios ↔ leads**: cada lead en una sola categoría (bloque 2.2). **Cadena de trazabilidad**: cobertura por eslabón (bloque 4.2).",
      "- **Alcance único**: no se informa; MaKo no lo guarda. Alcance por anuncio = impresiones ÷ frecuencia, marcado «estimado».",
      "- **Finanzas ingresadas por Eva** y **canales de Joan**: `mako_ingesta.py` (fórmulas en `docs/08_ingesta_eva.md`)."]
(AQUI / "docs" / "02_diccionario_metricas.md").write_text("\n".join(L) + "\n", encoding="utf-8")

M = ["# Mapa de fuentes y endpoints (generado desde el código)", "", "Base `https://hola-mako.com/api/v1`. Solo GET, costo «gratis». WhatsApp y operaciones `externo`/`ia`/`dinero` excluidas.", "",
     "## Operaciones directas", "", "| ID interno | Ruta | Parámetros fijos | Con rango de fechas |", "|---|---|---|---|"]
for k, (ruta, fijos) in X.OPS.items():
    M.append(f"| `{k}` | `{ruta}` | {fijos or '—'} | {'sí' if k in X.CON_RANGO else 'no'} |")
M += ["", "## Consultas del Dashboard (`/metricas/dashboard/datos`)", "", "| ID | Conjunto | Métricas | Dimensión | Desglose | Fecha | Nivel |", "|---|---|---|---|---|---|---|"]
for k, sp in {**X.SPECS, **X.ESTADO_DASH}.items():
    M.append(f"| `{k}` | {sp['c']} | {sp['m']} | {sp.get('dim') or '—'} | {sp.get('des') or '—'} | {sp.get('fecha') or '—'} | {sp['nivel']} |")
M += ["", "Además, V4 pide por campaña (filtro `campana`): `meta` por conjunto y por anuncio, y `guiones` (solo campañas CI); `vsl` por día y video; `visitas` filtrado por página. "
      "No hay paginación: el detalle se recupera partiendo la consulta por filtros (ver `docs/01_revision_extractor_v3.md`)."]
(AQUI / "docs" / "03_mapa_fuentes.md").write_text("\n".join(M) + "\n", encoding="utf-8")
print("docs generados")


# ---------------------------------------------------------------- 11: lectura en vivo de Meta pendiente de autorización
import mako_pendientes as _P
_f, _t, _no = _P.lista_accesos_meta()
_L = ["# Lectura en vivo de Meta: lista exacta para autorizar", "",
      "**Nada de esto se ejecutó.** Son operaciones de MaKo de clase «externo» (consultan Meta en el momento) y requieren la autorización expresa de JuanFran. "
      "Ninguna modifica campañas, presupuestos, públicos, píxeles ni automatizaciones: son lecturas. Costo en dinero: no informado por MaKo (el OpenAPI no declara un precio para la clase «externo»); "
      "sí consumen cuota de lectura de la API de Meta de la cuenta.", "",
      "`N_CAMPANAS` y `N_CONJUNTOS` = campañas y conjuntos de CI con gasto en los últimos 90 días; el reporte diario informa el número real.", "",
      "## A. Lecturas puras (se piden)", "", "| # | Operación | Método y ruta | Para qué | Consultas | Cierra el pendiente | Modifica algo |", "|---|---|---|---|---|---|---|"]
for _i, _x in enumerate(_f, 1):
    _L.append(f"| {_i} | `{_x['operacion']}` | {_x['metodo']} `{_x['ruta']}` | {_x['para_que']} | {_x['consultas']} | {_x['cierra']} | {_x['modifica_algo']} |")
_L += ["", "Total de consultas = 6 fijas + N_CAMPANAS + 2 × N_CONJUNTOS. Se ejecutan una sola vez por autorización (no a diario) y al ritmo normal del extractor (≈0,55 s por consulta).", "",
       "## B. Operaciones que pueden disparar eventos o enviar algo (NO se piden y NO se llaman, aunque sean GET)", "", "| Operación | Método y ruta | Por qué no |", "|---|---|---|"]
for _x in _no:
    _L.append(f"| `{_x['operacion']}` | {_x['metodo']} `{_x['ruta']}` | {_x['motivo']} |")
_L += ["", "## C. Fuera de alcance siempre", "", "Cualquier operación de clase `ia` o `dinero`, todo lo que empiece con `proponer_`, y toda escritura. WhatsApp no se consulta.", ""]
(AQUI / "docs" / "11_accesos_meta_pendientes.md").write_text("\n".join(_L) + "\n", encoding="utf-8")
