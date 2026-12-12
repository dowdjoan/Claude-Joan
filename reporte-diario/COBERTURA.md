# Cobertura: qué parte del reporte puede dar la API de MaKo

Generado leyendo `mako-api.openapi.json` (versión de API 2026-10-08, 735 rutas, 383 lecturas).
Criterio: solo lecturas con costo `gratis`. Las `externo` (consultan Meta o Instagram en vivo), `ia` y `dinero` quedan fuera de la lista cerrada del extractor.

Leyenda de rango: **R** = acepta `desde`/`hasta` (sirve para las 8 ventanas del tablero) · **P** = período prefijado (`dias`, `meses`, 30 días fijos) · **E** = estado actual, sin historia.

## Lo que sí está cubierto

| Sección | Operación (permiso) | Rango | Qué aporta |
|---|---|---|---|
| 01, 02, 06 | `metricas_negocio` (`metricas=read`) | R, `grano=dia` | Por día: inversión, impresiones, clics, formularios, visitas y visitantes de landing, plays VSL, leads, agendas, R1/R2 programadas/realizadas/no-show/**sin marcar**, cierres e ingreso, con cobertura por fuente y advertencias |
| 02 | `resumir_marketing_periodo` | R | CTR, CPC, CPM, costo por landing view, CAC de la ventana |
| 02 | `ver_rendimiento_anuncios` (`ads=read`) | R | Por anuncio con gasto: gasto, `leads_meta` vs `leads_crm`, `agendas_meta`, cierres y cash del CRM, hook/hold rate, CTR, CPL, CPM, frecuencia, impresiones, veredicto |
| 02 | `ver_cuadrante_retencion` | R | Gancho contra retención |
| 02, 12 | `comparar_agendas_meta_crm` | R | Agendas de Meta frente a las del CRM, sin sumarlas: es la conciliación AGENDA vs reservas |
| 02 | `listar_campanas_meta` | P (30 días fijos) | Campañas con gasto. No sirve para ventanas |
| 02 | `detectar_fatiga_adsets` | R (`hasta`) | Fatiga de creativo por conjunto |
| 01, 07, 08 | `ver_revenue_periodo` | R | Tres números separados: **sold** (contratado), **cash** cobrado y **outstanding**; gasto Meta, CAC y ROAS sobre cash y sobre sold; `a_quien_cobrar` y `cuotas_pendientes` |
| 08 | `listar_cobros` (`cobros=read`) | sin fechas | Cobros por estado (pendiente, pagado, fallido, reembolsado). Se filtra por fecha en el extractor |
| 06 | `embudo_closing`, `metricas_closers`, `factores_cierre` (`closing=read`) | R | Embudo R1/R2/cierre y ranking por closer |
| 06 | `ver_embudo_comercial_maduro`, `listar_cohortes_semanales/mensuales`, `ver_ciclo_venta` | R / P / E | Cohortes maduras (R1 hace 14 días o más), ciclo de venta promedio y P90 |
| 06 | `diagnosticar_funnel`, `contar_leads_por_etapa`, `ver_distribucion_pipeline` | R / E / E | Etapas del embudo y pipeline abierto |
| 03 | `ver_serie_vsl`, `ver_comportamiento_landing`, `ver_retencion_video_landing`, `ver_analitica_landing` | P / por URL | Plays diarios del VSL; retención del video por minuto; visitas y leads por landing. Las de landing piden la URL: se agregan cuando se conozcan las URL |
| 05 | `reuniones_proximas`, `llamadas_del_equipo` (`calendario=read`), `tiempo_primer_contacto` | P | Llamadas próximas, por persona; tiempo hasta el primer contacto |
| 11 | `ver_mrr_activo`, `ver_suscripcion_lead` | E | MRR vigente de suscripciones activas |
| 01 | `ver_tablero_kpis`, `listar_objetivos`, `ver_objetivo_principal` (`general=read`) | E | Avance contra el objetivo del trimestre |
| 12 | `ver_integraciones`, `ver_estado_pixel`, `listar_incidentes_meta` | E | Integraciones desconectadas, estado del Pixel, problemas de Meta |
| 02, 06, 08 | `consultar_datos_dashboard` + `ver_catalogo_dashboard` | R, `dimension=dia/campana/...` | Consulta genérica con filtros y desglose. Es la mejor vía para cortes que las operaciones fijas no traen; primero hay que leer el catálogo en vivo |

## Lo que la API no da (hoy sale como "sin dato" y quién puede aportarlo)

| Dato | Motivo | Quién |
|---|---|---|
| Egresos: comisiones, equipo, software, edición, agentes de voz, devoluciones; beneficio neto y margen de contribución completos | MaKo solo conoce el gasto de Meta; no hay libro de egresos | Eva |
| ARS, tipo de cambio, movimientos entre socios | No existe operación | Eva |
| Outbound, referidos y orgánico | MaKo no registra contactos fríos; WhatsApp está excluido por la regla | Joan |
| Orgánico de Instagram | `ver_rendimiento_redes` consulta Instagram en vivo (costo `externo`). Se puede habilitar si lo aprobás | JuanFran |
| Booking UID de Cal.com | La agenda de MaKo usa Calendly y Google Calendar | Joan |
| Cancelaciones y reprogramaciones por fecha | Solo `cuales=canceladas` por persona, sin rango | MaKo |
| Resultados por vendedor con nombre real | Por HTTP, `consultar_datos_dashboard` anonimiza personas («Closer 1») y no filtra por nombre. Se verifica en la primera corrida si `metricas_closers` trae nombres reales | MaKo / JuanFran |
| Alcance único y frecuencia por campaña | No están en las operaciones de rango; verificar en el catálogo del Dashboard | MaKo |
| Métricas por conjunto de anuncios | `listar_conjuntos_meta` es en vivo (`externo`) y solo trae estado | decidir |
| Entrega y operaciones (sección 09) | Fuera de la API comercial | Responsable de entrega |
| Rendimiento de clientes (sección 10) | Cada token cubre un solo workspace: hace falta un token por cliente | JuanFran |
| Churn, renovaciones, LTV | Hay MRR actual, pero no historial de altas y bajas | MaKo / Eva |
| Seguimientos vencidos y oportunidades sin próximo paso | Existe por lead (`ficha_lead`, `journey_lead`) pero implica leer datos personales lead por lead | decidir |

## Reglas del reporte que el extractor cumple por diseño

- Nunca promedia porcentajes diarios: toma los totales que devuelve MaKo para cada ventana y compara totales.
- Un valor `null` se muestra como "sin dato", jamás como 0. MaKo ya distingue `null` (no hay de dónde leer) de `0` (de verdad no hubo).
- Las advertencias que MaKo trae arriba de `metricas_negocio` y `analisis_negocio` se copian a la sección F.
- Las correcciones se detectan volviendo a pedir el día anterior y comparándolo con lo que dijo el reporte de ayer; no se pisa el histórico (cada día queda en `salidas/AAAA-MM-DD/raw.json`).
- Estado actual (MRR, pipeline, cobros pendientes) va aparte de las ventanas, porque no se suma por día.
