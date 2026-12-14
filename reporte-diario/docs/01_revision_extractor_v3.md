# Fase 1 — Revisión del extractor V3

Documento técnico, sin cifras del negocio (el repositorio es público). Las cifras van en `salidas/` y en Drive.

## 1. Arquitectura

| Pieza | Qué hace |
|---|---|
| `mako_extract.py` | Punto de entrada. Cliente HTTP (solo GET), lista cerrada de operaciones, extracción por ventanas, cálculo de métricas, bloques del reporte, exportes. |
| `mako_v4.py` | Módulos V4: clasificación por ID, registro de cobertura, partición de consultas por campaña, universo de leads y conciliación anuncio ↔ lead. |
| `clasificacion_negocio.json` | Campaña (ID) → negocio (CI / P2P). Conjuntos y anuncios heredan. Lo que no figura = «desconocido». |
| `tests/` | Pruebas sintéticas (sin red ni datos reales). |
| `salidas/AAAA-MM-DD/` | Salidas locales (ignoradas por git). |

Flujo de una corrida: ventanas → consultas del Dashboard y operaciones por ventana → partición de Meta y guiones por campaña → estado actual (MRR, cobros, etapas…) → pipeline y fichas → reuniones → universo de leads → métricas calculadas desde numerador/denominador → bloques → archivos.

## 2. Endpoints y operaciones usadas

Base `https://hola-mako.com/api/v1`, cabecera `X-MaKo-Api-Version: 2026-10-08`, `User-Agent` obligatorio, token Bearer inyectado por el entorno (no se guarda). Límite del workspace: 120 pedidos/min (el cliente espera 0,55 s entre pedidos y reintenta ante 429).

- **Dashboard** `GET /metricas/dashboard/datos` — conjuntos `meta`, `guiones`, `audiencia`, `leads`, `visitas`, `vsl`, `retencion_vsl`, `clics`, `scroll`, `formularios`, `pagos`, `revenue`, `cobranza`, `suscripciones`, `cartera`, `cartera_agencia`, `entrega`, `crm_cambios`.
- **Operaciones directas (todas «gratis»)**: `metricas/numeros`, `metricas/marketing/resumen`, `metricas/ingresos`, `metricas/agendas/comparacion`, `metricas/cohortes/maduras`, `ads/estadisticas/anuncios`, `metricas/mrr`, `metricas/ciclo-venta`, `cobros/cobros`, `crm/estadisticas/leads`, `crm/etapas`, `crm/primer-contacto`, `plan/tareas/vencidas`, `integraciones/servicios`, `landing/pixel/estado`, `ads/incidentes`, `general/objetivos`, `general/capacidad`, `crm/leads`, `crm/leads/{id}`, `crm/leads/{id}/hitos`, `calendario/llamadas`, `crm/reuniones/proximas`.
- **Excluidas a propósito**: WhatsApp y conversaciones; operaciones de costo `externo` (consultas en vivo a Meta/Instagram/Panda), `ia` y `dinero`; todo lo que pueda disparar eventos.

## 3. Parámetros y filtros

- Dashboard: `conjunto`, `metricas` (máx. 8), `dimension`, `desglose`, `periodo` o `desde`/`hasta`, `fecha` (en `leads`: alta, agenda o cierre), `limite` (máx. **50**), `orden`, `filtros`, `comparar`, `formato=json`.
- `filtros` (verificado en esta revisión): lista JSON de objetos `{"campo": "<campo>", "valores": ["<etiqueta exacta>"]}` o `{"campo": "...", "texto": "<contiene>"}`. **Filtra por etiqueta (nombre), no por ID.** Varios filtros se combinan. Los campos filtrables salen de `catalogo?conjunto=X&seccion=campos`: `meta` → campana, conjunto, anuncio; `guiones` → campana, conjunto, guion, ángulo, gancho, formato…; `visitas` → pagina, origen, prueba, dia_semana, franja; `vsl` / `retencion_vsl` → pagina, video; `clics` → pagina, destino, texto, dispositivo. `leads` no ofrece filtro por ID de anuncio.
- Fechas de los conjuntos `leads`: alta, agenda y cierre. Meta llega con un día de atraso (su período termina ayer).
- Todas las consultas usan zona America/Argentina/Buenos_Aires; MaKo devuelve horas de reuniones en UTC y se conservan tal cual.

## 4. Límites y paginación

- El Dashboard **no tiene paginación** (no hay `offset` ni `pagina`). Tope: 50 filas; el resto se informa en `fuera`.
- V3 solo marcaba `fuera > 0` como «detalle incompleto». V4 recupera el detalle partiendo la consulta por campaña (y por conjunto si hace falta), verifica que la suma de las partes dé el total de la campaña y de la cuenta, y deja constancia en el registro de cobertura. Si no se puede completar, la extracción queda **parcial**, nunca «completa».
- `ads/estadisticas/anuncios`: máx. 100 y solo anuncios CON gasto. `crm/leads`: máx. 500 (devuelve `coinciden`, `devueltos`, `omitidos`, `total_cartera`; el filtro `created_at` compara el día en UTC).
- 429: espera `retry-after` y reintenta (hasta 3 veces).

## 5. Frecuencia, caché, dependencias

- Una corrida diaria a las 07:00 (hora Argentina). Sin caché entre corridas: cada corrida vuelve a pedir todo (para poder detectar correcciones retroactivas). Dentro de una corrida, fichas e hitos de leads se leen una sola vez (memo).
- Dependencias: solo biblioteca estándar de Python 3.11+. Sin base de datos ni servicios nuevos.
- Una corrida completa son ~600 pedidos (~6–9 min a 0,55 s por pedido).

## 6. Fórmulas

Cada ratio se recalcula de numerador y denominador (`div`); si el denominador es 0 o falta, se informa «sin dato / no calculable», nunca 0. Los ratios de MaKo (hook rate, hold rate, CPC de resumen) se contrastan, no se reemplazan. Ver `docs/02_diccionario_metricas.md`.

## 7. Limitaciones de acceso

- Por HTTP los nombres de personas salen anonimizados («Closer 1», «Cliente N») y no se puede filtrar por ellos.
- Sin acceso a: WhatsApp (excluido), conversiones/píxeles/eventos de Meta (operaciones `externo`), métricas de video del alojador (Panda), cobros por Stripe/Mercado Pago (la cuenta no los tiene conectados), grabación de eventos de agenda (solo admin).

## 8. Datos que MaKo registra pero la API no expone (a pedir)

- «Ingreso estimado» del lead (aparece en el historial de cambios, no en ficha ni lista).
- Booking UID de Cal.com y UID original en reprogramaciones; ID de visitante en el lead (hay `visitor_id` interno: la operación `tracking_lead` informa si falta, pero no lo devuelve).
- Fechas de reunión anteriores (no hay historial de cambios de fecha: las reprogramaciones no son trazables).
- Nombres reales de closers/clientes.

## 9. Datos que MaKo no registra (según lo visto)

- Alcance único real por período (solo impresiones ÷ frecuencia, estimado).
- Oferta presentada, aceptación, contrato, precio, objeciones, próximos pasos con fecha (no hay campos estructurados).
- Costos, gastos, comisiones, márgenes, reembolsos, recurrencia real (lo cargan Eva y Joan).
- Canales fuera de Meta (outbound, referidos, orgánico) y WhatsApp.
- Resultados de clientes (consultas, tasaciones, captaciones, ventas verificadas).

## 10. Errores de V3 detectados en esta revisión

1. Clasificación CI/P2P por regex sobre el nombre → reemplazada por ID (`clasificacion_negocio.json`).
2. Anuncios sin campaña conocida se sumaban a CI → ahora «desconocido».
3. Detalle por fila truncado a 50 sin recuperar → partición por campaña con verificación de totales.
4. «36 leads con anuncio» vs filas que suman 30: el 36 era el **total de leads**; las filas por anuncio suman los leads con anuncio atribuido y la diferencia es la fila «(sin dato)» (leads sin anuncio). Cuadra exacto (ver 2.2 del reporte).
5. Guiones/creativos mezclaban campañas de otros negocios → ahora se piden solo las campañas CI por ID.
6. El pipeline solo cubría las bandas activo y nutrición → V4 lista todas las bandas.
7. Ratios con denominador 0 mostraban «sin dato» → V4 distingue «no calculable (denominador 0)».
8. Visitas de landing incluían la página de gracias y páginas de prueba → se separan.
