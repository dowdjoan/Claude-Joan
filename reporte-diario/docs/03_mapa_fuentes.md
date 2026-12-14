# Mapa de fuentes y endpoints (generado desde el código)

Base `https://hola-mako.com/api/v1`. Solo GET, costo «gratis». WhatsApp y operaciones `externo`/`ia`/`dinero` excluidas.

## Operaciones directas

| ID interno | Ruta | Parámetros fijos | Con rango de fechas |
|---|---|---|---|
| `metricas_negocio` | `/api/v1/metricas/numeros` | {'grano': 'dia', 'formato': 'json'} | sí |
| `resumen_marketing` | `/api/v1/metricas/marketing/resumen` | — | sí |
| `ingresos` | `/api/v1/metricas/ingresos` | — | sí |
| `agendas_meta_crm` | `/api/v1/metricas/agendas/comparacion` | — | sí |
| `embudo_maduro` | `/api/v1/metricas/cohortes/maduras` | — | sí |
| `rendimiento_anuncios` | `/api/v1/ads/estadisticas/anuncios` | {'limite': '100'} | sí |
| `mrr` | `/api/v1/metricas/mrr` | — | no |
| `ciclo_venta` | `/api/v1/metricas/ciclo-venta` | — | no |
| `cobros_pendientes` | `/api/v1/cobros/cobros` | {'estado': 'pendiente', 'limite': '100'} | no |
| `estado_leads` | `/api/v1/crm/estadisticas/leads` | — | no |
| `etapas_funnel` | `/api/v1/crm/etapas` | — | no |
| `primer_contacto` | `/api/v1/crm/primer-contacto` | {'dias': '28'} | no |
| `tareas_vencidas` | `/api/v1/plan/tareas/vencidas` | {'dias': '0'} | no |
| `integraciones` | `/api/v1/integraciones/servicios` | — | no |
| `estado_pixel` | `/api/v1/landing/pixel/estado` | — | no |
| `incidentes_meta` | `/api/v1/ads/incidentes` | {'limite': '50'} | no |
| `objetivos` | `/api/v1/general/objetivos` | — | no |
| `capacidad` | `/api/v1/general/capacidad` | — | no |
| `leads` | `/api/v1/crm/leads` | — | no |
| `ficha_lead` | `/api/v1/crm/leads/{id}` | — | no |
| `hitos_lead` | `/api/v1/crm/leads/{id}/hitos` | — | no |
| `llamadas` | `/api/v1/calendario/llamadas` | — | no |
| `reuniones_prox` | `/api/v1/crm/reuniones/proximas` | — | no |
| `listar_landings` | `/api/v1/landing/landings` | — | no |
| `listar_videos_landing` | `/api/v1/landing/videos` | — | no |
| `cambios_landing` | `/api/v1/landing/landings/cambios` | — | no |
| `comportamiento_landing` | `/api/v1/landing/landings/comportamiento` | — | no |
| `retencion_landing` | `/api/v1/landing/landings/retencion` | — | no |
| `serie_vsl` | `/api/v1/metricas/vsl/plays` | {'dias': '56'} | no |
| `tracking_lead` | `/api/v1/crm/leads/{id}/visitas` | — | no |
| `novedades_pixel` | `/api/v1/landing/pixel/novedades` | — | no |
| `publicaciones_meta_mako` | `/api/v1/ads/publicaciones` | — | no |
| `eventos_agenda` | `/api/v1/crm/eventos-agenda` | — | no |
| `cobertura_guiones` | `/api/v1/ads/estadisticas/cobertura-guiones` | — | no |

## Consultas del Dashboard (`/metricas/dashboard/datos`)

| ID | Conjunto | Métricas | Dimensión | Desglose | Fecha | Nivel |
|---|---|---|---|---|---|---|
| `meta_total` | meta | gasto,impresiones,clics,leads,agendas,vistas_landing | — | — | — | kpi |
| `meta_campana` | meta | gasto,impresiones,clics,leads,agendas,vistas_landing,anuncios | campana | — | — | det |
| `meta_conjunto` | meta | gasto,impresiones,clics,leads,agendas,vistas_landing | conjunto | — | — | det |
| `meta_anuncio` | meta | gasto,impresiones,clics,leads,agendas,vistas_landing | anuncio | — | — | det |
| `audiencia_plat` | audiencia | alcance,impresiones,gasto | plataforma | — | — | det |
| `guion_retencion` | guiones | gasto,impresiones,plays_3s,thruplays,p25,p50,p75,p100 | guion | — | — | det |
| `guion_resultado` | guiones | hook_rate,retencion_final,ret_cta,thruplay_rate,clics,agendas,cierres | guion | — | — | det |
| `crm_total` | leads | leads,agendas,asistencias,calificados,cierres,vendido,cobrado | — | — | alta | kpi |
| `crm_anuncio` | leads | leads,agendas,asistencias,calificados,cierres,vendido,cobrado | anuncio | — | alta | det |
| `crm_campana` | leads | leads,agendas,asistencias,calificados,cierres,vendido,cobrado | campana | — | alta | det |
| `crm_origen` | leads | leads,agendas,asistencias,calificados,cierres | origen | — | alta | det |
| `crm_etapa` | leads | leads,agendas,asistencias,calificados,cierres | etapa | — | alta | det |
| `crm_producto` | leads | leads,agendas,asistencias,calificados,cierres,vendido | producto | — | alta | det |
| `crm_motivo` | leads | leads,cierres | motivo | — | alta | det |
| `crm_closer` | leads | leads,agendas,asistencias,calificados,cierres,vendido,cobrado | closer | — | agenda | det |
| `crm_total_ag` | leads | agendas,asistencias,calificados,cierres,no_show | — | — | agenda | kpi |
| `crm_cambios` | crm_cambios | cambios,leads | campo | — | — | det |
| `formularios` | formularios | respuestas,leads | formulario | — | — | kpi |
| `visitas_total` | visitas | visitas,visitantes | — | — | — | kpi |
| `visitas_pagina` | visitas | visitas,visitantes | pagina | — | — | det |
| `visitas_origen` | visitas | visitas,visitantes | origen | — | — | det |
| `vsl_total` | vsl | reproducciones,personas,espectadores,agendaron | — | — | — | kpi |
| `vsl_video` | vsl | eventos,reproducciones,personas,espectadores,agendaron | video | — | — | det |
| `ret_vsl_total` | retencion_vsl | arrancaron,medidos,pasaron_25,pasaron_50,pasaron_75,llegaron_final | — | — | — | kpi |
| `ret_vsl_video` | retencion_vsl | arrancaron,medidos,pasaron_25,pasaron_50,pasaron_75,llegaron_final | video | — | — | det |
| `ret_vsl_corte` | retencion_vsl | pasaron_corte,medidos_corte | corte | — | — | det |
| `clics_total` | clics | clics,personas | — | — | — | kpi |
| `clics_disp` | clics | clics,personas | dispositivo | — | — | det |
| `clics_destino` | clics | clics,personas | destino | — | — | det |
| `scroll_pagina` | scroll | medidos,llegaron_25,llegaron_50,llegaron_75,llegaron_100 | pagina | — | — | det |
| `revenue_total` | revenue | vendido,cobrado,pendiente,cierres,cuotas_cobradas,cuotas_pendientes | — | — | — | kpi |
| `meta_dia` | meta | gasto,impresiones,clics,vistas_landing,agendas | dia | — | — | solo28 |
| `meta_dia_camp` | meta | gasto | dia | campana | — | solo28 |
| `pagos_estado` | pagos | monto,cobrado,pendiente,pagos,clientes | estado | — | vencimiento | det |
| `cobranza_cliente` | cobranza | vendido,cobrado_total,pendiente,proxima_monto,dias | cliente | — | — | det |
| `cobranza_urgencia` | cobranza | pendiente,clientes | urgencia | — | — | det |
| `suscripciones` | suscripciones | mrr,activas | — | — | — | det |
| `cartera_estado` | cartera | clientes,atencion,cuotas_vencidas,deuda_vencida_usd,sesiones | estado | — | — | det |
| `cartera_contacto` | cartera | clientes,atencion | tramo_contacto | — | — | det |
| `cartera_senal` | cartera | clientes,atencion | senal | — | — | det |
| `agencia_cliente` | cartera_agencia | clientes,inversion,consultas,costo_consulta,calificados,contactos_humanos | cliente | — | — | det |
| `agencia_total` | cartera_agencia | clientes,consultas,calificados,contactos_humanos | — | — | — | det |
| `entrega_etapa` | entrega | clientes | etapa | — | — | det |
| `entrega_producto` | entrega | clientes | producto | — | — | det |

Además, V4 pide por campaña (filtro `campana`): `meta` por conjunto y por anuncio, y `guiones` (solo campañas CI); `vsl` por día y video; `visitas` filtrado por página. No hay paginación: el detalle se recupera partiendo la consulta por filtros (ver `docs/01_revision_extractor_v3.md`).
