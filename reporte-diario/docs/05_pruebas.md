# 05 · Pruebas automáticas V4 (Fase 6)

Se ejecutan con datos sintéticos locales (nunca contra producción) y, para la regresión, con un fixture privado.

```bash
python3 -I -m unittest discover -s reporte-diario/tests -v
```

Resultado de la última corrida: **40 pruebas, todas OK** (la de regresión se omite si no existe el fixture privado o la extracción de la misma fecha).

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
