# Datos que siguen sin estar disponibles (y de quién dependen)

| Dato | Motivo | Depende de |
|---|---|---|
| Estado de entrega, presupuesto configurado vs real, estrategia de puja, evento de optimización, ventana de atribución, país/ubicación/dispositivo por anuncio, ThruPlay por anuncio, clics salientes | Solo en operaciones `externo` (consultas en vivo a Meta), excluidas | **Autorización de JuanFran** para usar operaciones externas (costo/lectura en vivo) |
| Historial de cambios de campañas (presupuesto, estado, audiencia, creativo, landing, puja) | MaKo no guarda un historial consultable | MaKo (pedido) o registro manual de Joan |
| Alcance único real por período | MaKo no lo guarda | MaKo / Meta |
| Booking UID de Cal.com, UID original en reprogramaciones, Visitor ID en el lead, ID de evento y dataset de Meta, origen navegador/servidor | No expuestos por la API | MaKo |
| Historial de fechas de reuniones (reprogramaciones) | MaKo no registra cambios de fecha | MaKo |
| Oferta presentada, precio, duración, pago inicial, cuotas, objeciones, próximo paso con fecha, aceptación, contrato | No existen como campos estructurados | Joan (carga) / MaKo (campos nuevos) |
| Ventas reales, cobros reales, costos, comisiones, márgenes, reembolsos, MRR real | Fuera de MaKo | **Eva** (`entradas/eva/`) |
| Outbound, referidos, orgánico, WhatsApp | Fuera de MaKo / WhatsApp excluido por regla | **Joan** (`entradas/joan/canales`) |
| Resultados de clientes (consultas, tasaciones, captaciones, ventas verificadas), cumplimiento del compromiso | Fuera de MaKo | **Joan** |
| Entregables y horas por cliente, costos directos | Fuera de MaKo | **Joan** |
| Renovaciones, churn, motivos de cancelación, LTV | Fuera de MaKo | **Joan** / **Eva** |
| Cargas del reproductor, errores de reproducción, tiempo medio de visionado por video | MaKo no los guarda; Wistia (Stats API) los tiene pero no está conectado | MaKo / conectar Wistia (decisión de JuanFran) |
| Vistas de sección, scroll, formularios iniciados/abandonados/rechazados | Parcial (scroll por página; formularios solo completados) | MaKo |
| Clasificación de creativos (segmento, concepto, hook, guion, formato, duración, CTA, testimonio, oferta, versión) | No se inventa: MaKo tiene `guion`, `ángulo`, `gancho`, `formato`, `avatar`, `tipo` solo si el equipo los cargó | Joan / equipo creativo |
| Nombres reales de closers y clientes | Anonimizados por HTTP | MaKo |
| Aprobación del diccionario de estados comerciales | Pendiente | **JuanFran y Joan** |
| Confirmación de qué campañas son CI / P2P (hay campañas sin regla) | Pendiente | **JuanFran y Joan** |

El estado exacto de cada ítem (resuelto · parcial · bloqueado por acceso · pendiente de datos externos) se publica en cada corrida en `pendientes-AAAA-MM-DD.csv` y en la sección H del reporte, con la operación de la API involucrada. Operaciones `externo` que **no** se llaman sin autorización: `ver_estado_meta`, `listar_anuncios_meta`, `listar_conjuntos_meta`, `ver_datos_campana_meta`, `ver_datos_conjunto_meta`, `ver_publico_conjunto_meta`, `listar_eventos_pixel_meta`, `listar_conversiones_meta`; y nunca se llaman las que disparan eventos (`probar_capi_meta`, `verificar_pagina_pixel`).
