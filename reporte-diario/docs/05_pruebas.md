# 05 · Pruebas automáticas V4 (Fase 6)

Se ejecutan con datos sintéticos locales (nunca contra producción) y, para la regresión, con un fixture privado.

```bash
python3 -I -m unittest discover -s reporte-diario/tests -v
```

Resultado de la última corrida: ver «V4-a2» al final de este archivo (todas OK) (la de regresión se omite si no existe el fixture privado o la extracción de la misma fecha).

| Caso exigido en la Fase 6 | Prueba | Archivo |
|---|---|---|
| P2P mezclado con CI | `test_ci_suma_solo_ids_confirmados`, `test_nombre_p2p_no_decide`, `test_el_nombre_nunca_decide`, `test_campana_desconocida_no_es_ci` | calculos / cobertura |
| Duplicados y paginación incompleta | `test_recupera_mas_de_50_anuncios_y_clasifica_por_id`, `test_si_no_se_puede_recuperar_no_se_declara_completa` | cobertura |
| Subtotales inconsistentes | partición verifica suma contra campaña y cuenta (`TestParticionMeta`) | cobertura |
| Ratios mal calculados | `test_ratio_mal_calculado`, `test_promedio_de_porcentajes_diarios_no_pasa`, `test_denominador_cero_con_valor_es_error`, `test_ratios_reproducibles` | calidad |
| Unidades / monedas mezcladas | `test_no_mezcla_monedas`, `test_flujo_y_stock` | ingesta |
| Fechas / ventanas incorrectas | `test_ventanas_de_V4`, `test_primer_dia_del_mes` | calculos |
| Cohortes inmaduras | `test_cohorte_inmadura_no_da_tasa` | calculos |
| Desconocido tratado como cero | `test_desconocido_no_se_suma_como_cero`, `test_denominador_cero_no_es_cero_ni_sin_dato`, `test_archivo_ausente_no_es_cero`, `test_etapa_faltante_no_es_cero` | calculos / ingesta |
| Ganados sin evidencia | `test_ganado_y_cerrados_no_son_venta` | calculos |
| Conciliación anuncios-leads | `test_categorias_suman_el_universo` | cobertura |
| Fuentes atrasadas | `test_detecta_fuente_con_datos_viejos` | calidad |
| Archivos de salida incompletos | `test_archivos_incompletos` | calidad |
| Regresión contra V3 (corte 13/12) | `test_valores_de_v3`, `test_show_rate_y_cobertura` | calidad |
| Plazo fijo ≠ MRR; costos incompletos no inventan CAC | `test_plazo_fijo_no_es_mrr`, `test_sin_declaracion_de_costos_completos_no_inventa` | ingesta |

## Casos de la Fase 6 SIN prueba automática todavía

- Reservas duplicadas por reprogramación: solo se marca `posible_reprogramacion` en `reuniones-*.csv`; no hay prueba dedicada.
- Denominadores de VSL (autoplay vs. play manual): documentados, sin prueba sintética.
- Cambios retroactivos sin explicación: `cambios-*.csv` se genera, pero con una sola serie previa no puede probarse en vivo.

## V4-a2: pruebas agregadas

Archivos `tests/test_a2_norm.py` y `tests/test_a2_plantillas.py` (datos 100% sintéticos; ninguna cifra del negocio).

| Control | Prueba |
|---|---|
| Un solo contador de consultas | `TestConsultas.test_un_solo_contador` |
| Lead en el borde UTC/Argentina cae en ventanas distintas | `TestLeadsYBordes.test_lead_de_borde_utc_art_cae_en_ventanas_distintas` |
| No se guardan nombres ni contactos; visitante y autoplay por lead «no expuesto» | `test_no_guarda_nombres_ni_contactos` |
| Declarado vs UTM: coincide / multi-toque / misma campaña / otra campaña / sin dato (no se asume error) | `TestCoincidencia.test_clases` |
| Residuo de guiones explícito; cuenta = CI + P2P + desconocido; lista vs Dashboard | `TestConciliaciones` |
| Una identidad que no cierra rechaza la métrica solo en su ventana | `test_rechazo_borra_el_valor_solo_en_su_ventana` |
| Flujo por ventana y saldo al corte no se mezclan | `TestFinanzasModeloUnico` |
| Estados de la matriz de pendientes; ninguna operación externa ni que dispare eventos está en la lista cerrada | `TestPendientes` |
| Reporte renderizado: misma métrica con dos valores, frases prohibidas (cierres/CAC/ROAS reales, desconocido = CI), numeración duplicada | `TestControlDelReporte` |
| Plantillas de Eva y Joan coinciden con el esquema; ejemplos ficticios válidos y sin datos reales; guías documentan todas las columnas | `test_a2_plantillas.py` |

El mismo control del reporte renderizado corre en cada extracción (`calidad-datos` → `control_reporte`, y sección I del reporte).

## Cierre técnico V4 (4.0-cierre): pruebas agregadas

Archivos `tests/test_cierre_*.py` (datos 100% sintéticos; ninguna cifra del negocio). Total de la suite: 192 pruebas.

| Archivo | Qué cubre |
|---|---|
| `test_cierre_consistencia.py` | Controles sobre el reporte renderizado: mismo dato en todas las secciones, universo = suma de partes, categorías excluyentes, etapa ≠ calificación, ninguna etapa como pérdida confirmada, numerador ⊂ denominador, cobertura parcial declarada, «sin dato» ≠ 0. Una incidencia no se declara resuelta si algún control falla (`est_corr`). |
| `test_cierre_historia.py` | Búsqueda automática del último reporte válido, versiones del mismo corte, comparación de las mismas fechas, no sobrescribir, archivos viejos sin serie = información nueva (no corrección), descartados con motivo. |
| `test_cierre_vsl.py` | Reproducción voluntaria vs autoplay por separado, no sumar espectadores de dos videos, cota inferior/superior, expuestos por versión vs ventana completa. |
| `test_cierre_utm.py` | Primera/última UTM observada dentro del historial disponible; interacciones previas / mismo día / posteriores a la reserva; una interacción posterior nunca atribuye la adquisición. |
| `test_cierre_ingesta.py` | Plantillas de Eva y Joan (esquemas nuevos), declaración de costos con período y categorías, conciliación Meta/Eva/Joan sin duplicar, pagos parciales y cuotas, IDs repetidos, inconsistencias entre archivos, CRM individual vs agregados. |
| `test_cierre_resumen.py` | Resumen ejecutivo: base insuficiente (no priorizar +600 % sobre base 4), alertas de calidad separadas de tendencias comerciales, puntaje por departamento. |

Pruebas privadas (no se publican; usan archivos reales del negocio): `tests/privado/`.

## Mantenimiento: pruebas agregadas

`tests/test_mantenimiento.py` (sintético): claves únicas del CSV completo, costo por lead atribuido (cota inferior, tabla truncada ≠ 0), captura vs reserva, series diarias (mismos días, corrección de la fuente, día nuevo, reporte previo sin serie, más días nuevos que días transcurridos), publicidad parcial de Eva vs Meta, cohortes de CAC/ROAS compatibles con la atribución, informe de validación generado y entrega completa del manifiesto. Total de la suite: ver `validacion-AAAA-MM-DD.md` de cada corrida (se mide en el momento).
