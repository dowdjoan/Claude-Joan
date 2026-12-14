> **V4:** el mapa actualizado de fuentes está en `docs/03_mapa_fuentes.md` y lo no disponible en `docs/06_datos_no_disponibles.md`. Lo de abajo es la base V3; la clasificación P2P ya no es por nombre sino por ID.

# Cobertura: qué parte del reporte puede dar la API de MaKo

Verificado con datos reales (corrida 2026-12-12). Solo lecturas con costo `gratis`; las `externo`, `ia` y `dinero` quedan fuera de la lista cerrada.

## Qué fuente alimenta cada bloque

| Bloque | Fuente en MaKo | Notas |
|---|---|---|
| 1 Validación matemática | `meta`, `resumen_marketing`, `metricas_negocio`, `agendas_meta_crm` | Recalcula ratios y cruza fuentes. `resumen_marketing.cpc_usd` usa clics **totales**; el Dashboard usa clics **de enlace** |
| 2 Comparación temporal | Dashboard + `metricas_negocio` en 7 ventanas | Ayer, 7, 7 previos, 28, 28 previos, mes actual, mismo período del mes anterior |
| 3 Publicidad | Dashboard `meta` (campaña/conjunto/anuncio), `guiones`, `leads` por anuncio, `ver_rendimiento_anuncios` | Alcance por anuncio = impresiones ÷ frecuencia (estimado). Sin Booking UID no hay vínculo anuncio → reserva |
| 4 Landing y VSL | Dashboard `visitas`, `vsl`, `retencion_vsl`, `clics`, `scroll`, `formularios` | Sin sesiones, duración de VSL, tiempo promedio de reproducción, formularios iniciados ni visitas por dispositivo |
| 5.1 Reuniones | `llamadas_del_equipo` (pasadas, canceladas, próximas) y `reuniones_proximas` | Estados asistió / no vino / sin marcar / cancelada / futura. Sin eventos de reprogramación |
| 6.1 Trazabilidad | `ficha_lead` (`anuncio_de_origen`: anuncio_id y campaña_id) | Sin visitante ni Booking UID |
| 5 Funnel | `metricas_negocio` (por fecha de reunión) y Dashboard `leads` (por fecha de alta) | Sin cancelaciones, reprogramaciones, ofertas ni aceptaciones |
| 6 Pipeline | `listar_leads`, `ficha_lead`, `hitos_lead` | Solo IDs. Sin objeción, oferta ni valor potencial como campos |
| 7 Economía | Dashboard `revenue`, `pagos`, `cobranza`, `suscripciones`; `ingresos` | Es lo **registrado** en MaKo. Cero registrado ≠ cero ventas reales |
| 8 Entrega y retención | Dashboard `cartera`, `cartera_agencia`, `entrega` | Los clientes existen en este workspace pero salen anonimizados («Cliente N») y con inversión en monedas mezcladas |
| 9 Alertas | Calculado sobre los bloques anteriores | Con reglas de base mínima; no declara causas |

## Hallazgos que condicionan la lectura

- **P2P comparte la cuenta publicitaria.** Dos campañas P2P estaban dentro del total de inversión. El extractor las separa por nombre; si aparece una campaña de CI sin ese patrón, hay que revisarlo.
- **Leads = agendas.** El CRM solo parece crear el lead al agendar, así que «agenda ÷ lead» siempre da 100% y el tope real del embudo está en visitas y formularios.
- **AGENDA de Meta ≠ reservas.** Meta mide eventos del píxel y el CRM mide reuniones; sin Booking UID de Cal.com no se concilian aunque los totales se parezcan.
- **«Ganado» sin monto.** Hay leads con estado «ganado» y sin monto de cierre cargado: MaKo no los cuenta como venta.
- **No-show.** El Dashboard junta «sin marcar» dentro de no-show; `metricas_negocio` los separa. El reporte usa la separación.
- **Dos bases de fecha** (alta del lead vs. fecha de reunión): nunca se dividen entre sí.
- **Cal.com** aparece como origen de leads además de la landing.
- **Vendedores** salen como «Closer 1» y «(sin dato)»: la API los anonimiza por HTTP.

## Lo que la API no da (sale como «sin dato») y quién puede aportarlo

| Dato | Quién |
|---|---|
| Egresos, comisiones, equipo, software, edición, devoluciones; margen y beneficio neto; ARS y tipo de cambio; movimientos entre socios | Eva |
| Ventas reales fuera del CRM, renovaciones, mantenimiento, upsells | Eva / JuanFran |
| Outbound, referidos y orgánico (WhatsApp no se consulta) | Joan |
| Orgánico de Instagram (`ver_rendimiento_redes` es en vivo y tiene costo externo) | JuanFran decide |
| Booking UID de Cal.com | Joan / MaKo |
| Cancelaciones y reprogramaciones | MaKo |
| Ofertas, aceptaciones, objeciones, próximo paso estructurado, valor potencial, segmento | Closers / Joan |
| Alcance único por campaña | MaKo |
| Pago → activación, campañas activas por cliente, tasaciones, captaciones, ventas del cliente, renovaciones | Responsable de entrega |
| Si la cartera de clientes incluye clientes de P2P | Joan |

## Reglas que el extractor cumple por diseño

- Los ratios salen de numerador ÷ denominador de la ventana; nunca se promedian porcentajes diarios.
- Un valor ausente se muestra como «sin dato», jamás como 0.
- Con base menor a 3 en conteos solo se informa la cifra, sin porcentaje de cambio.
- Estado actual (cartera, cobros pendientes, MRR) va aparte de las ventanas: no se suma por día.
- Las correcciones se detectan comparando el «ayer» del reporte anterior (`--previo`) con el mismo día vuelto a pedir hoy; no se pisa el histórico.
