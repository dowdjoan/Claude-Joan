# Plantillas para Joan — oportunidades individuales, seguimientos, pre-call, mapa de identificadores, hitos de entrega, renovaciones y canales fuera de MaKo

Cómo se usa: copiá el CSV de esta carpeta (solo encabezados), completalo y dejalo con el **mismo nombre** en `reporte-diario/entradas/joan/`. La carpeta `entradas/` no se sube a git. El reporte diario lo lee solo; si una fila tiene un error, **esa fila se descarta y se informa** (nada se corrige en silencio).

Reglas generales (valen para todos los archivos):

- **Codificación:** CSV UTF-8, con coma como separador y los encabezados exactos de la plantilla. También sirve JSON con la misma estructura (lista de objetos).
- **Fechas:** `AAAA-MM-DD` (por ejemplo `2026-01-15`). Sin horas.
- **Moneda:** código de 3 letras en la columna `moneda`; cada fila en su moneda original. El reporte nunca suma monedas distintas ni convierte sin una tabla de tipos de cambio.
- **Números:** sin símbolo de moneda ni separador de miles (`1500` o `1500.50`).
- **Identificadores:** `cliente_id` es el mismo en todos los archivos y NO es el nombre. `oportunidad_id` es el ID del lead en MaKo (cuando existe). Cadena: cliente → oportunidad → contrato → pago → costo.
- **Vacío ≠ cero:** una celda vacía significa «no sé / no aplica» y el reporte lo muestra como «sin dato»; un 0 es un cero real.
- **Privacidad:** no cargar nombres, teléfonos ni emails de prospectos.
- **Ejemplos ficticios:** la carpeta `ejemplos/` muestra cómo se ve cada archivo con datos inventados (`EJ-…`); no los copies a `entradas/`.

## Cómo se relacionan los archivos

`mapa_identificadores.csv` es el único lugar donde se cruzan **lead → oportunidad → cliente → contrato** y quién es el **propietario efectivo**. `oportunidades.csv`, `seguimientos.csv` y `precall.csv` se enlazan por `oportunidad_id`; `hitos_entrega.csv`, `entregables.csv` y `renovaciones.csv` por `cliente_id` / `contrato_id`.

**Resultados individuales vs agregados (no se mezclan):** `canales.csv` es un conteo diario agregado (outbound, referidos, orgánico). `oportunidades.csv` es el resultado individual. Para las etapas desde la agenda en adelante, si hay oportunidades individuales de ese canal manda el CRM y el agregado se muestra aparte como contraste: **nunca se suman**. Por eso, en `canales.csv` completá de forma confiable solo hasta `conversaciones_calificadas`; las demás etapas déjalas vacías si ya las cargás en `oportunidades.csv`.

**Etapa ≠ calificación ≠ pérdida:** una oportunidad en la etapa «Descalificado» o «Seguimientos» de MaKo no es una pérdida. Solo cuenta como perdida si acá figura `estado` = `perdida` con su `motivo_perdida`.

**Hitos de entrega:** cada fila es un hito con fecha **planificada** y fecha **real** (no un sí/no). El atraso se calcula solo: real − planificada, o hoy − planificada si sigue sin hacerse.

**Renovaciones:** cada renovación lleva `contrato_id` (el que vence), `renovacion_contrato_id` (el nuevo) y las fechas de presentación, aceptación, pago y vigencia.

## Reglas de validación

- Una fila con un campo obligatorio vacío, una fecha mal escrita o un valor fuera de la lista **se descarta y se informa** con su número de línea.
- Un identificador que tiene que ser único (`oportunidad_id`, `seguimiento_id`, `precall_id`) y se repite: se conserva la primera aparición y se informa la repetida.
- Controles entre campos y archivos (se informan, no se corrigen): una oferta aceptada tiene oferta presentada; una oportunidad perdida tiene motivo de pérdida y una abierta tiene próxima acción con fecha; los seguimientos y pre-calls apuntan a oportunidades que existen; un hito hecho tiene fecha real y uno bloqueado explica el bloqueo; en una renovación: presentación ≤ aceptación ≤ pago; un lead u oportunidad no se asigna a dos propietarios con la misma vigencia.

## Cómo cargar

1. Copiá cada CSV de esta carpeta a `reporte-diario/entradas/joan/` (sin cambiar el nombre ni el orden de las columnas).
2. Completá una fila por registro. Vacío = «sin dato»; no escribas 0 si no lo sabés.
3. Cuando agregues filas nuevas, **no borres las anteriores**: el archivo es el historial completo y se vuelve a leer entero cada día.
4. Corré el reporte (o esperá al de las 07:00): en la sección «Datos cargados por Eva y por Joan» figura qué archivos se leyeron, cuántas filas entraron y cuáles se descartaron.

## `canales.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `fecha` | sí | fecha AAAA-MM-DD | Día del movimiento. |
| `canal` | sí | uno de: outbound · referido · organico | Ver valores permitidos. |
| `responsable` | sí | texto | Persona que lo gestiona (no datos de contacto de prospectos). |
| `contactados` | sí | entero | Entero acumulado del día. |
| `respuestas` | no | entero |  |
| `respuestas_positivas` | no | entero |  |
| `conversaciones_calificadas` | no | entero |  |
| `agendas` | no | entero |  |
| `asistencias` | no | entero |  |
| `ofertas` | no | entero |  |
| `cierres` | no | entero |  |
| `pagos` | no | entero |  |
| `costo` | no | número (punto o coma decimal; sin separador de miles) | Costo del canal ese día, en `moneda`. |
| `moneda` | no | texto | Código de 3 letras (USD, ARS…). Nunca se suman monedas distintas. |

Ejemplo ficticio:

```csv
fecha,canal,responsable,contactados,respuestas,respuestas_positivas,conversaciones_calificadas,agendas,asistencias,ofertas,cierres,pagos,costo,moneda
2026-01-15,outbound,EJ-Persona,40,8,3,2,1,1,1,0,0,50,USD
2026-01-15,referido,EJ-Persona,5,,,,,,,,,,
```

## `resultados_clientes.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `cliente_id` | sí | texto | ID estable del cliente, el mismo en todos los archivos (no el nombre). |
| `desde` | sí | fecha AAAA-MM-DD | Inicio del período. |
| `hasta` | sí | fecha AAAA-MM-DD | Fin del período (inclusive). |
| `inversion_publicitaria` | no | número (punto o coma decimal; sin separador de miles) |  |
| `moneda` | no | texto | Código de 3 letras (USD, ARS…). Nunca se suman monedas distintas. |
| `consultas` | no | entero |  |
| `propietarios_calificados` | no | entero |  |
| `no_calificados` | no | entero |  |
| `pendientes` | no | entero |  |
| `compradores` | no | entero |  |
| `contactados` | no | entero | Entero acumulado del día. |
| `tiempo_respuesta_horas` | no | número (punto o coma decimal; sin separador de miles) |  |
| `tasaciones` | no | entero |  |
| `captaciones` | no | entero |  |
| `exclusivas` | no | entero |  |
| `ventas_verificadas` | no | entero |  |
| `cumple_compromiso` | no | uno de: si · no · desconocido |  |

Ejemplo ficticio:

```csv
cliente_id,desde,hasta,inversion_publicitaria,moneda,consultas,propietarios_calificados,no_calificados,pendientes,compradores,contactados,tiempo_respuesta_horas,tasaciones,captaciones,exclusivas,ventas_verificadas,cumple_compromiso
EJ-CLI-001,2026-01-01,2026-01-31,600,USD,50,12,30,8,10,42,2.5,4,2,1,0,desconocido
```

## `entregables.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `cliente_id` | sí | texto | ID estable del cliente, el mismo en todos los archivos (no el nombre). |
| `servicio` | sí | texto | Texto breve del servicio. |
| `inicio_contrato` | no | fecha AAAA-MM-DD |  |
| `inicio_operativo` | no | fecha AAAA-MM-DD |  |
| `fin_esperado` | no | fecha AAAA-MM-DD |  |
| `responsable` | no | texto | Persona que lo gestiona (no datos de contacto de prospectos). |
| `estado` | no | texto | Ver valores permitidos. |
| `pago_estado` | no | texto |  |
| `formulario` | no | uno de: si · no · desconocido |  |
| `contrato_firmado` | no | uno de: si · no · desconocido |  |
| `guiones` | no | uno de: si · no · desconocido |  |
| `material_bruto` | no | uno de: si · no · desconocido |  |
| `edicion` | no | uno de: si · no · desconocido |  |
| `campana_activada` | no | uno de: si · no · desconocido |  |
| `primer_lead_calificado` | no | fecha AAAA-MM-DD |  |
| `horas_trabajo` | no | número (punto o coma decimal; sin separador de miles) |  |
| `costos_directos` | no | número (punto o coma decimal; sin separador de miles) |  |
| `moneda` | no | texto | Código de 3 letras (USD, ARS…). Nunca se suman monedas distintas. |
| `bloqueos` | no | texto |  |
| `pendientes` | no | texto |  |

Ejemplo ficticio:

```csv
cliente_id,servicio,inicio_contrato,inicio_operativo,fin_esperado,responsable,estado,pago_estado,formulario,contrato_firmado,guiones,material_bruto,edicion,campana_activada,primer_lead_calificado,horas_trabajo,costos_directos,moneda,bloqueos,pendientes
EJ-CLI-001,campañas,2026-01-15,2026-01-25,2026-04-15,EJ-Persona,operaciones,al día,si,si,si,si,no,si,2026-02-02,30,300,USD,,ejemplo: falta edición
```

## `renovaciones.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `cliente_id` | sí | texto | ID estable del cliente, el mismo en todos los archivos (no el nombre). |
| `tipo_contrato` | sí | uno de: plazo_fijo · suscripcion |  |
| `fecha_inicio` | sí | fecha AAAA-MM-DD |  |
| `fecha_fin` | no | fecha AAAA-MM-DD |  |
| `elegible_renovacion` | no | uno de: si · no |  |
| `renovacion_presentada` | no | uno de: si · no |  |
| `renovacion_aceptada` | no | uno de: si · no |  |
| `renovacion_cobrada` | no | uno de: si · no |  |
| `mrr` | no | número (punto o coma decimal; sin separador de miles) |  |
| `moneda` | no | texto | Código de 3 letras (USD, ARS…). Nunca se suman monedas distintas. |
| `motivo_cancelacion` | no | texto |  |
| `pausa_estacional` | no | uno de: si · no |  |
| `contrato_id` | no | texto | ID único del contrato (el que use Eva). En renovaciones y hitos enlaza con el contrato. |
| `renovacion_contrato_id` | no | texto | `contrato_id` del contrato nuevo que nace de la renovación. |
| `fecha_presentacion` | no | fecha AAAA-MM-DD | Día en que se presentó la renovación. |
| `fecha_aceptacion` | no | fecha AAAA-MM-DD | Día en que el cliente aceptó. |
| `fecha_pago` | no | fecha AAAA-MM-DD | Día en que se cobró (vacío si está pendiente). |
| `vigencia_desde` | no | fecha AAAA-MM-DD | Inicio de la vigencia del contrato / renovación. |
| `vigencia_hasta` | no | fecha AAAA-MM-DD | Fin de la vigencia (vacío si no tiene fin). |

Ejemplo ficticio:

```csv
cliente_id,tipo_contrato,fecha_inicio,fecha_fin,elegible_renovacion,renovacion_presentada,renovacion_aceptada,renovacion_cobrada,mrr,moneda,motivo_cancelacion,pausa_estacional,contrato_id,renovacion_contrato_id,fecha_presentacion,fecha_aceptacion,fecha_pago,vigencia_desde,vigencia_hasta
EJ-CLI-001,plazo_fijo,2026-01-15,2026-04-15,si,si,si,si,,,,no,EJ-CTR-001,EJ-CTR-002,2026-04-05,2026-04-12,2026-04-20,2026-04-20,2026-07-20
```

## `mapa_identificadores.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `lead_id` | sí | texto | ID del lead en MaKo. |
| `oportunidad_id` | no | texto | ID de la oportunidad (única). Es el que une MaKo, Joan y Eva. |
| `cliente_id` | no | texto | ID estable del cliente, el mismo en todos los archivos (no el nombre). |
| `contrato_id` | no | texto | ID único del contrato (el que use Eva). En renovaciones y hitos enlaza con el contrato. |
| `propietario_efectivo` | sí | texto | Persona que realmente lleva la oportunidad hoy (no el que figura por defecto). |
| `vigente_desde` | no | fecha AAAA-MM-DD | Desde cuándo rige esta asignación. |
| `vigente_hasta` | no | fecha AAAA-MM-DD | Hasta cuándo (vacío = sigue vigente). |
| `fuente_mapeo` | no | texto | De dónde sale el cruce de IDs. |

Ejemplo ficticio:

```csv
lead_id,oportunidad_id,cliente_id,contrato_id,propietario_efectivo,vigente_desde,vigente_hasta,fuente_mapeo
EJ-LEAD-001,EJ-OPO-001,EJ-CLI-001,EJ-CTR-001,EJ-Persona,2026-01-02,,ejemplo: CRM
EJ-LEAD-002,EJ-OPO-002,EJ-CLI-002,EJ-CTR-003,EJ-Persona-2,2026-01-10,,ejemplo: CRM
EJ-LEAD-003,EJ-OPO-003,,,EJ-Persona,2026-01-20,,"ejemplo: oportunidad abierta, todavía sin cliente ni contrato"
```

## `oportunidades.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `oportunidad_id` | sí | texto | ID de la oportunidad (única). Es el que une MaKo, Joan y Eva. |
| `lead_id` | sí | texto | ID del lead en MaKo. |
| `propietario_efectivo` | sí | texto | Persona que realmente lleva la oportunidad hoy (no el que figura por defecto). |
| `canal` | sí | uno de: outbound · referido · organico · anuncio · otro | Ver valores permitidos. |
| `fecha_alta` | sí | fecha AAAA-MM-DD | Día en que el lead entró. |
| `fecha_agenda` | no | fecha AAAA-MM-DD | Día de la reunión agendada (R1). |
| `asistencia` | no | uno de: asistio · no_vino · sin_marcar · reprogramada · aun_no_ocurrio | Si asistió a la reunión. |
| `calificacion` | no | uno de: si · no · pendiente | Marca de calificación individual (sí/no/pendiente); es distinta de la etapa. |
| `oferta_presentada` | no | uno de: si · no | Si se presentó una oferta. |
| `fecha_oferta` | no | fecha AAAA-MM-DD | Día de la oferta. |
| `oferta_monto` | no | número (punto o coma decimal; sin separador de miles) | Monto ofrecido. |
| `oferta_moneda` | no | texto | Moneda de la oferta. |
| `condiciones_pago` | no | texto | Texto corto con las condiciones de pago ofrecidas. |
| `aceptacion` | no | uno de: aceptada · rechazada · pendiente · sin_oferta | Respuesta a la oferta. |
| `objecion` | no | texto | Objeción principal (texto corto, sin datos personales). |
| `estado` | no | uno de: abierta · ganada · perdida · pausada | Ver valores permitidos. |
| `motivo_perdida` | no | texto | Solo si el estado es «perdida». La etapa «Descalificado» o «Seguimientos» NO es una pérdida hasta que se confirme acá. |
| `fecha_ultimo_seguimiento` | no | fecha AAAA-MM-DD | Último contacto de seguimiento. |
| `proxima_accion` | no | texto | Qué se hará (texto corto). |
| `fecha_proxima_accion` | no | fecha AAAA-MM-DD | Para cuándo. |

Ejemplo ficticio:

```csv
oportunidad_id,lead_id,propietario_efectivo,canal,fecha_alta,fecha_agenda,asistencia,calificacion,oferta_presentada,fecha_oferta,oferta_monto,oferta_moneda,condiciones_pago,aceptacion,objecion,estado,motivo_perdida,fecha_ultimo_seguimiento,proxima_accion,fecha_proxima_accion
EJ-OPO-001,EJ-LEAD-001,EJ-Persona,anuncio,2026-01-02,2026-01-08,asistio,si,si,2026-01-08,2000,USD,"50% al firmar, 50% a 30 días",aceptada,precio,ganada,,2026-01-14,,
EJ-OPO-002,EJ-LEAD-002,EJ-Persona-2,outbound,2026-01-10,2026-01-15,no_vino,pendiente,no,,,,,sin_oferta,,perdida,ejemplo: no volvió a responder,2026-01-22,,
EJ-OPO-003,EJ-LEAD-003,EJ-Persona,referido,2026-01-20,2026-01-27,aun_no_ocurrio,pendiente,no,,,,,sin_oferta,,abierta,,2026-01-21,confirmar reunión,2026-01-26
```

## `seguimientos.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `seguimiento_id` | sí | texto | ID único del seguimiento. |
| `oportunidad_id` | sí | texto | ID de la oportunidad (única). Es el que une MaKo, Joan y Eva. |
| `fecha` | sí | fecha AAAA-MM-DD | Día del movimiento. |
| `tipo` | sí | uno de: llamada · mensaje · email · reunion · otro | Ver valores permitidos. |
| `responsable` | sí | texto | Persona que lo gestiona (no datos de contacto de prospectos). |
| `resultado` | no | texto | Resultado en pocas palabras (sin transcribir conversaciones). |
| `proxima_accion` | no | texto | Qué se hará (texto corto). |
| `fecha_proxima_accion` | no | fecha AAAA-MM-DD | Para cuándo. |

Ejemplo ficticio:

```csv
seguimiento_id,oportunidad_id,fecha,tipo,responsable,resultado,proxima_accion,fecha_proxima_accion
EJ-SEG-001,EJ-OPO-001,2026-01-14,llamada,EJ-Persona,ejemplo: acepta condiciones,enviar contrato,2026-01-15
EJ-SEG-002,EJ-OPO-003,2026-01-21,mensaje,EJ-Persona,ejemplo: confirma interés,confirmar reunión,2026-01-26
```

## `precall.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `precall_id` | sí | texto | ID único del pre-call. |
| `oportunidad_id` | sí | texto | ID de la oportunidad (única). Es el que une MaKo, Joan y Eva. |
| `fecha_precall` | no | fecha AAAA-MM-DD | Día del pre-call. |
| `realizado` | sí | uno de: si · no · no_aplica | Si el pre-call se hizo. |
| `responsable` | no | texto | Persona que lo gestiona (no datos de contacto de prospectos). |
| `resultado` | no | uno de: apto · no_apto · sin_respuesta · reprogramado · pendiente | Resultado en pocas palabras (sin transcribir conversaciones). |
| `motivo` | no | texto | Motivo si no fue apto / no se hizo. |
| `fecha_r1_programada` | no | fecha AAAA-MM-DD | Día de la reunión R1 que se programó. |

Ejemplo ficticio:

```csv
precall_id,oportunidad_id,fecha_precall,realizado,responsable,resultado,motivo,fecha_r1_programada
EJ-PRE-001,EJ-OPO-001,2026-01-07,si,EJ-Persona,apto,,2026-01-08
EJ-PRE-002,EJ-OPO-002,,no,EJ-Persona-2,sin_respuesta,ejemplo: no atendió,2026-01-15
```

## `hitos_entrega.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `cliente_id` | sí | texto | ID estable del cliente, el mismo en todos los archivos (no el nombre). |
| `contrato_id` | no | texto | ID único del contrato (el que use Eva). En renovaciones y hitos enlaza con el contrato. |
| `hito` | sí | uno de: formulario · contrato_firmado · guiones · material_bruto · edicion · campana_activada · primer_lead_calificado · otro | Qué paso de la entrega. |
| `fecha_planificada` | no | fecha AAAA-MM-DD | Cuándo debía estar hecho. |
| `fecha_real` | no | fecha AAAA-MM-DD | Cuándo se hizo de verdad (vacío si no se hizo). |
| `estado` | sí | uno de: pendiente · hecho · bloqueado · no_aplica | Ver valores permitidos. |
| `responsable` | no | texto | Persona que lo gestiona (no datos de contacto de prospectos). |
| `bloqueo` | no | texto | Qué lo frena (obligatorio si está bloqueado). |

Ejemplo ficticio:

```csv
cliente_id,contrato_id,hito,fecha_planificada,fecha_real,estado,responsable,bloqueo
EJ-CLI-001,EJ-CTR-001,contrato_firmado,2026-01-16,2026-01-15,hecho,EJ-Persona,
EJ-CLI-001,EJ-CTR-001,edicion,2026-01-30,,bloqueado,EJ-Persona,ejemplo: falta material bruto
EJ-CLI-001,EJ-CTR-001,campana_activada,2026-01-25,2026-01-27,hecho,EJ-Persona,
```

