# Estado de la V4 — cierre técnico (sin cifras del negocio)

La V4-a2 fue aprobada como **base provisional**. Este cierre corrige las contradicciones restantes, amplía los controles y completa la ingesta; no reconstruye el sistema ni amplía el alcance.

Criterio: **no se declara definitiva** hasta que los controles pasen en una corrida real y las personas responsables confirmen lo que falta. Este archivo separa lo que pasa, lo que falla y lo que depende de terceros.

## Cambios de V4-a2 sobre V4-a1
- **Capa de datos única** (`mako_norm.py`): leads, atribución, guiones, reuniones, cobros y consultas se calculan una vez; secciones, CSV y JSON solo leen esa capa.
- **Conciliaciones explícitas** (sección 1.4): cada identidad muestra sus partes y su residuo. Si una no cierra, la métrica afectada queda **rechazada** en esa ventana.
- **Control del reporte renderizado** (`mako_control.py`, sección I): misma métrica con dos valores, frases que ya no valen (cierres/CAC/ROAS reales, desconocido asumido CI) y encabezados duplicados.
- **Definición comercial:** la clave interna `ganado` («Calificado») ya no se presenta como cierre; no se calculan close rate, CAC ni ROAS reales hasta contar con cobros reales (Eva). Se separa descalificación comercial de pérdida de calificados.
- **Fecha de alta en hora Argentina** (la lista de MaKo da el día UTC sin hora): el lead de borde se identifica por ID.
- **Cobertura temporal de reuniones** por ventana y contraste en el rango común del calendario; R2 documentada.
- **Cobros:** un solo modelo (flujo por vencimiento de la ventana vs saldo al corte); la referencia de MaKo sin tope se rotula aparte.
- **VSL permanente** (4.0): play propio ÷ visitantes elegibles, autoplay separado, retención por minuto absoluto y sobre quienes dieron play, cobertura de medición, ID de video, primer día observado; el play rate global queda como indicador técnico secundario. Píxel instalado vs vigente documentado (4.3), sin tocar configuraciones.
- **Trazabilidad por lead unificada** (6.2 + `trazabilidad-*.csv`): visitante, UTM primera/última, declarado, coincidencia (sin asumir error), VSL, reserva, asistencia, calificación, y límite de 60 eventos por lead.
- **Matriz de pendientes** (sección H + `pendientes-*.csv`): resuelto · parcial · bloqueado por acceso · pendiente de datos externos.
- **Plantillas para Eva y Joan** con ejemplos ficticios y guía (`plantillas/*/LEEME.md`).

## Pasa (verificado)
- Pruebas automáticas locales (`docs/05_pruebas.md`), todas OK.
- Corrida en vivo de solo lectura: salida 0; todas las conciliaciones entre secciones cierran; control del reporte renderizado OK; 15 archivos diarios + manifest sin problemas.
- Clasificación CI/P2P por ID en todos los bloques; lo desconocido no se asigna a CI.

## Falla / parcial
- Estado de extracción «parcial» por 2 consultas con anuncios de **mismo nombre** en una campaña (el Dashboard agrupa por nombre y no expone otro identificador).
- Estado de publicación, presupuestos, segmentación, eventos del píxel: **bloqueados por acceso** (operaciones `externo`; no se llamaron).
- Historial de cambios, ubicaciones, alcance único real, Booking UID, Event ID, pre-call, IDs estables de cliente/closer: ver la matriz de pendientes.
- Cohortes: por fecha de alta; por reunión/aceptación/pago no hay fechas registradas.

## Definiciones confirmadas por JuanFran (13/12)
- Solo se analizan campañas de Código Inmobiliario; las campañas sin ID confirmado como CI quedan «desconocido» y fuera de los ratios de CI.
- **Venta cerrada** = al menos un pago efectivo (suele ser ~50% upfront). **Calificado** = lead que podía pagar y no cerró.
- Toda la cartera de clientes es de Código Inmobiliario (sin P2P).

## Depende de terceros
- **JuanFran:** autorizar o no operaciones `externo` (lectura en vivo de Meta); clasificar las campañas sin regla.
- **Joan:** aprobar el resto de `estados_comerciales.json`; qué es la etapa «Cerrados»; equivalencia clientes de cartera ↔ registros de entrega; outbound/referidos/orgánico/pre-call (`docs/09_ingesta_joan.md`).
- **Eva:** contratos, pagos, costos y tipos de cambio (`docs/08_ingesta_eva.md`).
- **Responsable técnico:** versión del píxel y VSL declarado, vínculo del evento R2 de Cal.com, Booking UID.
- **MaKo:** pedidos técnicos en `docs/07_pedidos_a_mako.md`.

## Cierre técnico (sobre V4-a2)
- **Contradicciones corregidas:** atribuidos/sin atribución consistentes en todas las secciones; etapa, calificación y asistencia como tres dimensiones separadas; la diferencia agendadas ↔ asistentes no se presenta como pérdida; «lead → agenda» ya no es una conversión; «Descalificado» y «Seguimientos» no son pérdidas confirmadas; el saldo pendiente se muestra como stock al corte; próximas reuniones en hora Argentina (UTC original conservado).
- **Controles de consistencia** (`mako_consistencia.py`, sección I): textos vs tablas, suma de filas vs universo, categorías excluyentes, IDs únicos, etapa vs calificación, numeradores ⊆ denominadores, cobertura temporal, faltantes tratados como desconocidos, métricas rechazadas (inconsistencia) vs no calculables (falta información). Un control que no verificó nada cuenta como falla.
- **Histórico diario** (`mako_historia.py`): busca solo el último reporte válido, conserva versiones (`versiones/`, `_historial/`), compara por las mismas fechas y separa corrección de la fuente / actualización esperable / no comparable.
- **VSL:** play propio y autoplay separados; con más de un video las personas únicas se informan como cota inferior y superior; exposición por versión (período de uso ∩ ventana); tasas rotuladas como aproximadas cuando no hay deduplicación individual.
- **UTM:** primera/última **observadas dentro del historial disponible** (60 eventos); interacciones separadas en previas y posteriores a la captura del lead; una UTM posterior nunca explica la adquisición.
- **Plantillas completas** para Eva (cuotas, pagos parciales, bruto/comisión/neto, reembolsos, categorías, imputación, declaración con período) y Joan (oportunidades, seguimientos, pre-call, mapa de identificadores, hitos con fecha planificada y real, renovaciones con contrato), con reglas de conciliación Meta · Eva · Joan.
- **Resumen ejecutivo de una página** con calidad y tendencias separadas y piso de base para variaciones; **lista exacta de lecturas en vivo de Meta** pendiente de autorización (`docs/11_accesos_meta_pendientes.md`).

## Mantenimiento posterior al cierre (incremental, sin cambiar el alcance)
- **Informe de validación generado** (`validacion-AAAA-MM-DD.md`, `mako_validacion.py`): cifras de la corrida real (pruebas ejecutadas en ese momento, consultas, cobertura, controles); ya no se escribe a mano.
- **Claves únicas en `datos-completo`:** los anuncios con el mismo nombre en una misma tabla llevan el sufijo « [#n]» a partir de la segunda aparición; `calidad-datos` lista los nombres repetidos y la verificación de salidas falla si reaparece una clave repetida.
- **Costo por lead atribuido:** se rotula como posible sobreestimación (los leads sin atribución no están en el denominador) y se agrega la **cota inferior teórica** (inversión ÷ atribuidos + leads sin campaña) y los leads sin campaña como métrica.
- **Captura de datos ≠ reserva confirmada:** la UTM previa/posterior se mide contra la hora de captura (`dejo_sus_datos`) o, sin ella, el día de alta; la fecha de reserva es una columna aparte y nunca es el corte (columna `referencia_captura`).
- **Series diarias:** `verificar_series` comprueba en cada corrida que los días ya informados se comparen campo a campo y que solo sean nuevos los posteriores al corte previo; el resultado va al manifiesto y a la validación. La primera comparación real ocurre en la corrida siguiente a la V4-cierre (hasta entonces el previo no trae serie).
- **Publicidad de Eva vs Meta:** una carga parcial de Eva no sustituye la inversión de Meta; la reemplaza solo si `declaracion.json` declara la publicidad completa para la ventana. Filas con el mismo `origen`+`id_origen` cuentan una vez.
- **CAC y ROAS con cohortes compatibles:** además del CAC/ROAS de flujo (todo el período, todos los canales) se informan CAC atribuido y ROAS de cohorte solo con clientes nuevos vinculados a anuncios (`contratos.oportunidad_id` → `oportunidades.canal`); sin vínculo, «no calculable» con el motivo.
- **Entrega completa:** `mako_entrega.py` verifica y lista todos los archivos del manifiesto (huellas sha256); el manifiesto trae `archivos_detalle`, `entrega_completa` y `entrega_problemas`.
- **Propuesta de lectura periódica de Meta:** `docs/12_propuesta_lectura_meta_periodica.md` (no ejecutada; requiere autorización expresa y confirmar el costo con MaKo).
