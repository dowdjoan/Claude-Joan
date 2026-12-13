# Estado de la V4 (sin cifras del negocio)

Criterio: no se declara terminada. Este archivo separa lo que pasa, lo que falla y lo que depende de terceros.

## Pasa (verificado)
- 40 pruebas automáticas locales (`docs/05_pruebas.md`).
- Corridas en vivo de solo lectura: salida 0; cobertura de consultas 88/90 completas (las 2 restantes: «ID ambiguo», ver abajo).
- Clasificación CI/P2P por ID en todos los bloques; lo desconocido no se asigna a CI.
- Partición de consultas truncadas (>50 filas) con verificación de suma contra totales de campaña y de cuenta.
- Ratios recalculados desde numerador/denominador; verificación de reproducibilidad (0 irreproducibles).
- 12 archivos diarios + manifest generados y verificados (`problemas_de_salidas` vacío).
- Regresión contra V3 (corte 13/12): coincide.

## Falla / parcial
- Estado de extracción «parcial»: 2 consultas con anuncios de **mismo nombre** en una campaña (el Dashboard agrupa por nombre y no expone otro identificador): recuento esperado ≠ filas únicas.
- Presupuesto, estado, puja, evento de optimización, historial de cambios y clasificación creativa por anuncio: **no disponibles** (requieren operaciones `externo`, excluidas hasta que JuanFran las autorice).
- Pre-llamada, tiempo reserva→reunión, tiempo al primer contacto, seguimiento de hitos: solo cobertura parcial.
- Reconciliación 9 clientes de cartera vs 12 registros de entrega: pendiente.
- Cohortes: calculadas por fecha de alta; por reunión/aceptación/pago no hay fechas registradas.

## Definiciones confirmadas por JuanFran (13/12)
- Solo se analizan campañas de Código Inmobiliario; las campañas sin ID confirmado como CI quedan «desconocido» y fuera de los ratios de CI.
- **Venta cerrada** = al menos un pago registrado (suele ser ~50% upfront). **Calificado** = lead que podía pagar y no cerró.
- Toda la cartera de clientes es de Código Inmobiliario (sin P2P).

## Depende de terceros
- **JuanFran / Joan:** aprobar el resto de `estados_comerciales.json` (Joan); confirmar qué es la etapa «Cerrados»; equivalencia 9 clientes de cartera ↔ 12 registros de entrega; nombres reales de closers; autorizar operaciones externas / conectar Wistia; reenviar la checklist del analista de crecimiento.
- **Joan:** WhatsApp / outbound / referidos / orgánico / ofertas / resultados de clientes (`docs/09_ingesta_joan.md`).
- **Eva:** contratos, pagos, costos y tipos de cambio (`docs/08_ingesta_eva.md`).
- **MaKo:** pedidos técnicos en `docs/07_pedidos_a_mako.md`.
