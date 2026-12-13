# Ingesta de Joan (canales, resultados de clientes, entrega, renovaciones)

Carpeta `reporte-diario/entradas/joan/` (ignorada por git). Plantillas vacías, ejemplos ficticios y una guía de una página (`LEEME.md`: columnas, tipos, formato de fecha, moneda, identificadores y reglas de validación) en `reporte-diario/plantillas/joan/`; se regeneran con `python3 generar_plantillas.py`. No se consulta WhatsApp: Joan carga los totales.

| Archivo | Columnas (requeridas con *) |
|---|---|
| `canales.csv` | fecha*, canal* (outbound · referido · organico), responsable*, contactados*, respuestas, respuestas_positivas, conversaciones_calificadas, agendas, asistencias, ofertas, cierres, pagos, costo, moneda |
| `resultados_clientes.csv` | cliente_id*, desde*, hasta*, inversion_publicitaria, moneda, consultas, propietarios_calificados, no_calificados, pendientes, compradores, contactados, tiempo_respuesta_horas, tasaciones, captaciones, exclusivas, ventas_verificadas, cumple_compromiso (si · no · desconocido). **Propietarios y compradores se cargan separados.** |
| `entregables.csv` | cliente_id*, servicio*, inicio_contrato, inicio_operativo, fin_esperado, responsable, estado, pago_estado, formulario, contrato_firmado, guiones, material_bruto, edicion, campana_activada (si/no/desconocido), primer_lead_calificado, horas_trabajo, costos_directos, moneda, bloqueos, pendientes |
| `renovaciones.csv` | cliente_id*, tipo_contrato* (plazo_fijo · suscripcion), fecha_inicio*, fecha_fin, elegible_renovacion, renovacion_presentada, renovacion_aceptada, renovacion_cobrada, mrr, moneda, motivo_cancelacion, pausa_estacional |

Cálculos: conversión de cada etapa = etapa ÷ etapa anterior del canal; si falta una etapa o el denominador es 0 → «no calculable» (no 0). Un contrato de plazo fijo no es una suscripción recurrente: el MRR solo suma `suscripcion`. Para conciliar los clientes de la cartera con los registros de entrega (el reporte calcula ambas cantidades en cada corrida) hace falta un `cliente_id` común (MaKo los anonimiza): Joan debe indicar la equivalencia y cuáles son clientes de CI vs otros negocios.
