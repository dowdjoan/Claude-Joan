# Ingesta de Joan (oportunidades, seguimientos, entrega, renovaciones, canales)

Carpeta `reporte-diario/entradas/joan/` (ignorada por git). Plantillas vacías, ejemplos ficticios y guía (`LEEME.md`: columnas, tipos, reglas de validación, cómo cargar) en `reporte-diario/plantillas/joan/`; se regeneran con `python3 generar_plantillas.py`.

| Archivo | Columnas (obligatorias con *; tipos y valores permitidos en `plantillas/joan/LEEME.md`) |
|---|---|
| `canales.csv` | fecha*, canal*, responsable*, contactados*, respuestas, respuestas_positivas, conversaciones_calificadas, agendas, asistencias, ofertas, cierres, pagos, costo, moneda |
| `resultados_clientes.csv` | cliente_id*, desde*, hasta*, inversion_publicitaria, moneda, consultas, propietarios_calificados, no_calificados, pendientes, compradores, contactados, tiempo_respuesta_horas, tasaciones, captaciones, exclusivas, ventas_verificadas, cumple_compromiso |
| `entregables.csv` | cliente_id*, servicio*, inicio_contrato, inicio_operativo, fin_esperado, responsable, estado, pago_estado, formulario, contrato_firmado, guiones, material_bruto, edicion, campana_activada, primer_lead_calificado, horas_trabajo, costos_directos, moneda, bloqueos, pendientes |
| `renovaciones.csv` | cliente_id*, tipo_contrato*, fecha_inicio*, fecha_fin, elegible_renovacion, renovacion_presentada, renovacion_aceptada, renovacion_cobrada, mrr, moneda, motivo_cancelacion, pausa_estacional, contrato_id, renovacion_contrato_id, fecha_presentacion, fecha_aceptacion, fecha_pago, vigencia_desde, vigencia_hasta |
| `mapa_identificadores.csv` | lead_id*, oportunidad_id, cliente_id, contrato_id, propietario_efectivo*, vigente_desde, vigente_hasta, fuente_mapeo |
| `oportunidades.csv` | oportunidad_id*, lead_id*, propietario_efectivo*, canal*, fecha_alta*, fecha_agenda, asistencia, calificacion, oferta_presentada, fecha_oferta, oferta_monto, oferta_moneda, condiciones_pago, aceptacion, objecion, estado, motivo_perdida, fecha_ultimo_seguimiento, proxima_accion, fecha_proxima_accion |
| `seguimientos.csv` | seguimiento_id*, oportunidad_id*, fecha*, tipo*, responsable*, resultado, proxima_accion, fecha_proxima_accion |
| `precall.csv` | precall_id*, oportunidad_id*, fecha_precall, realizado*, responsable, resultado, motivo, fecha_r1_programada |
| `hitos_entrega.csv` | cliente_id*, contrato_id, hito*, fecha_planificada, fecha_real, estado*, responsable, bloqueo |

## Cómo se relacionan

- `mapa_identificadores.csv` es el único lugar donde se cruzan **lead → oportunidad → cliente → contrato** y quién es el **propietario efectivo** (con vigencia). `oportunidades`, `seguimientos` y `precall` se enlazan por `oportunidad_id`; `hitos_entrega`, `entregables` y `renovaciones` por `cliente_id`/`contrato_id`.
- `oportunidades.csv` guarda individualmente asistencia, calificación, oferta, condiciones de pago, aceptación, objeción, estado, motivo de pérdida, último seguimiento y próxima acción con fecha. La etapa de MaKo («Descalificado», «Seguimientos») **no** es una pérdida: solo lo es `estado` = `perdida` con su motivo.
- `hitos_entrega.csv`: un hito por fila con fecha **planificada** y **real**; el atraso se calcula (real − planificada, o hoy − planificada si sigue pendiente). Sin fecha planificada → «sin dato», no atraso 0.
- `renovaciones.csv`: `contrato_id` (el que vence), `renovacion_contrato_id` (el nuevo) y fechas de presentación, aceptación, pago y vigencia; se controla presentación ≤ aceptación ≤ pago.

## Agregados vs resultados individuales (no se mezclan ni se duplican)

`canales.csv` es un conteo diario agregado. `oportunidades.csv` es el resultado individual. Para las etapas desde la agenda en adelante, si hay oportunidades individuales de ese canal manda el CRM y el agregado queda como contraste; **nunca se suman**. Conviene completar `canales.csv` de forma confiable solo hasta `conversaciones_calificadas`.

## Cálculos

Conversión de cada etapa = etapa ÷ etapa anterior del canal; si falta una etapa o el denominador es 0 → «no calculable» (no 0). Un contrato de plazo fijo no es una suscripción recurrente: el MRR solo suma `suscripcion`. IDs únicos (`oportunidad_id`, `seguimiento_id`, `precall_id`): la repetida se descarta y se informa. Controles entre campos y archivos (se informan, no se corrigen): oferta aceptada sin oferta, perdida sin motivo, abierta sin próxima acción, seguimiento/pre-call de una oportunidad inexistente, hito hecho sin fecha real, bloqueado sin descripción, renovación con fechas fuera de orden, un lead asignado a dos propietarios con la misma vigencia.
