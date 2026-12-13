# Esquema de datos V4 (13 entidades)

Convenciones: zona America/Argentina/Buenos_Aires; se conserva la marca de tiempo original de la fuente (MaKo entrega algunas horas en UTC). IDs estables de Meta como texto (no números). Moneda original conservada; si MaKo ya convirtió a USD se indica. Disponibilidad: Verificado · Registrado sin corroboración · Calculado · Estimado · Provisional · Desconocido · No disponible · No aplicable. Cero ≠ desconocido.

| # | Entidad | Clave | Campos principales | Fuente | Salida diaria |
|---|---|---|---|---|---|
| 1 | Campañas y anuncios | campaña_id, conjunto_id, anuncio_id | nombre, negocio (por ID), estado de entrega, fecha de lanzamiento, presupuesto, estrategia de puja, evento de optimización | Meta vía MaKo (`meta`); estado/presupuesto: **no disponible** (operaciones externas excluidas) | `anuncios-*.csv` |
| 2 | Rendimiento publicitario diario | fecha + anuncio_id | gasto, impresiones, frecuencia, clics de enlace, visitas Meta, eventos Lead/AGENDA, hook/hold | Dashboard `meta` (día) | `kpi-*.csv` (serie), `anuncios-*.csv` |
| 3 | Versiones de landing y VSL | url, video_id | dominio, clase (CI/gracias/prueba), duración, tramo con plays, inicios (todos / play propio), retención | píxel de MaKo | `datos-*.json` → `landing_vsl` |
| 4 | Prospectos y oportunidades | lead_id | alta, etapa, banda, estados comerciales separados, atribución (campaña/anuncio), closer/setter | `crm/leads`, ficha | `oportunidades-*.csv` |
| 5 | Reservas y reuniones | lead_id + tipo + fecha | R1/R2, estado, hora original UTC, posible reprogramación | `calendario/llamadas`, `crm/reuniones/proximas` | `reuniones-*.csv` |
| 6 | Actividades comerciales | lead_id + hito | hitos registrados (no son acciones realizadas si son tareas planificadas) | `crm/leads/{id}/hitos` | `datos-*.json` |
| 7 | Ofertas y contratos | contrato_id | monto, moneda, tipo, fecha | **Eva** (`entradas/eva/contratos`) | `finanzas-*.csv` |
| 8 | Pagos y costos | pago_id / costo_id | vencimiento, pago, estado, categoría de costo | **Eva** (`pagos`, `costos`) | `finanzas-*.csv` |
| 9 | Clientes y entregables | cliente_id | servicio, inicios, estado, bloqueos | **Joan** (`entregables`); MaKo `cartera`/`entrega` (anonimizados) | `clientes-*.csv` |
| 10 | Resultados de clientes | cliente_id + ventana | consultas, propietarios calificados, tasaciones, captaciones | **Joan** (`resultados_clientes`) | `clientes-*.csv` |
| 11 | Renovaciones | cliente_id | tipo de contrato (plazo fijo ≠ suscripción), renovación presentada/aceptada/cobrada, MRR | **Joan** (`renovaciones`) | `finanzas-*.csv` |
| 12 | Cambios y experimentos | fecha + entidad | cambios de presupuesto/estado/audiencia/creativo/landing/evento/puja | **No disponible** en MaKo (solo historial de campos del CRM); a registrar por el equipo | `cambios-*.json` registra cambios retroactivos de DATOS, no de campañas |
| 13 | Alertas de calidad | id | consulta, esperado, recuperado, estado | extractor | `calidad-datos-*.json` |

Cada métrica documenta nombre, ID, definición, fórmula, numerador, denominador, unidad, fuente, fecha usada, filtros, granularidad, actualización, cobertura y limitaciones en `02_diccionario_metricas.md`.

## Archivos diarios agregados en V4-a2

| Archivo | Contenido |
|---|---|
| `trazabilidad-AAAA-MM-DD.csv` | Una fila por lead (sin nombre, teléfono ni email): fecha de alta en hora Argentina y en UTC, etapa, banda, atribución declarada (campaña/anuncio), visitante vinculado (el ID del visitante no lo expone MaKo), UTM de la primera y de la última interacción, coincidencia declarado ↔ UTM, plays, retención máxima, reserva, R1, asistencia, calificación, pago registrado, y cobertura del historial (límite de 60 eventos). |
| `pendientes-AAAA-MM-DD.csv` | Matriz de pendientes: ítem, estado (resuelto · parcial · bloqueado por acceso · pendiente de datos externos), evidencia, operación y responsable. |
| `diccionario-AAAA-MM-DD.csv` | Diccionario de métricas del día (clave, bloque, etiqueta, formato, si fue rechazada en alguna ventana, regla). |
| `calidad-datos-AAAA-MM-DD.json` | Ahora incluye el contador único de consultas, las conciliaciones (partes, esperado, obtenido, residuo, estado), las métricas rechazadas, los leads de borde UTC/Argentina, la cobertura del calendario y el control del reporte renderizado. |
| `manifest-AAAA-MM-DD.json` | Ahora incluye consultas, métricas rechazadas, conteo de conciliaciones y de pendientes. |

Capa normalizada: `D.norm` (en memoria; se exporta en `datos-*.json` → `normalizado`).
