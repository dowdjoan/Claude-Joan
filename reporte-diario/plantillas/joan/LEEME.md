# Plantillas para Joan — canales fuera de MaKo, resultados y entrega de clientes, renovaciones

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

Ejemplo ficticio:

```csv
cliente_id,tipo_contrato,fecha_inicio,fecha_fin,elegible_renovacion,renovacion_presentada,renovacion_aceptada,renovacion_cobrada,mrr,moneda,motivo_cancelacion,pausa_estacional
EJ-CLI-001,plazo_fijo,2026-01-15,2026-04-15,si,si,no,no,,,,no
```

