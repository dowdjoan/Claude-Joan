# Pedidos técnicos específicos a MaKo

1. **Booking UID de Cal.com** en la ficha del lead y en `calendario/llamadas`, más el **UID original** cuando una reserva se reprograma, y el historial de fechas (hoy no hay forma de rastrear reprogramaciones).
2. **Visitor ID** en la ficha del lead (hoy `tracking_lead` solo avisa si falta), y los UTM completos (`utm_campaign`, `utm_content`, `utm_term`) como campos del lead, para no depender de los últimos 60 eventos.
3. **Paginación** (`offset` o `cursor`) en `consultar_datos_dashboard`, o un tope mayor que 50 con total esperado en la respuesta (`total_filas`). Hoy se recupera partiendo por campaña y no es posible si una sola campaña tiene más de 50 anuncios en un conjunto.
4. **IDs de campaña / conjunto / anuncio** como dimensión o filtro del Dashboard (hoy se filtra por etiqueta; anuncios con el mismo nombre se agrupan en una sola fila).
5. **Corte por fecha** en `landings/comportamiento` (hoy es toda la historia) y separación autoplay/play propio también en el Dashboard `vsl`.
6. **Eventos de carga y error del reproductor**, y duración/versión del video en cada evento; **registro de cuándo cambió el código o la versión del píxel** en una página.
7. **Campos estructurados de venta**: oferta presentada, monto ofertado, aceptación, contrato, primer pago, y «Ingreso estimado» expuesto por API.
8. **Historial de cambios de campañas** (presupuesto, estado, audiencia, creativo, evento de optimización, puja) y **alcance único** por período.
9. **Nombres reales** (o IDs estables) de closers y clientes en la API.
10. **Aclarar la semántica** de las etapas internas: `ganado` = «Calificado» (podía pagar y no cerró; no es venta); venta cerrada = al menos un pago; «Cerrados» puede tener oportunidades abiertas; carpeta «Seguimientos» clasificada como descartado.
11. **Tipo de cambio y moneda original** en pagos/inversión de clientes (hoy se devuelve en USD derivado).
12. Que el filtro `created_at` de `crm/leads` compare en la zona del negocio (hoy compara el día UTC y difiere del Dashboard en leads cercanos a medianoche).
13. Que el calendario del CRM (`calendario/llamadas`) cubra una ventana configurable: hoy devuelve solo un rango fijo de fechas, así que las ventanas más largas no son comparables con `metricas_negocio`. Además, el evento de R2 de Cal.com figura sin vincular a una etapa del CRM; confirmar si eso impediría listar R2 en el calendario.
14. Que `tracking_lead` informe el **visitor ID**, un indicador **autoplay/play propio por lead** y suba el tope de 60 eventos o informe cuántos quedaron fuera.
15. Que `ingresos` calcule meta_gasto/CAC/ROAS sobre todas las filas y que `outstanding_usd` acepte un tope superior de fecha (hoy no tiene tope y se repite idéntico en todas las ventanas).
