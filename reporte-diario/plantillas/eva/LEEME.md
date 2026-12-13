# Plantillas para Eva — finanzas: contratos, pagos reales, costos y tipos de cambio

Cómo se usa: copiá el CSV de esta carpeta (solo encabezados), completalo y dejalo con el **mismo nombre** en `reporte-diario/entradas/eva/`. La carpeta `entradas/` no se sube a git. El reporte diario lo lee solo; si una fila tiene un error, **esa fila se descarta y se informa** (nada se corrige en silencio).

Reglas generales (valen para todos los archivos):

- **Codificación:** CSV UTF-8, con coma como separador y los encabezados exactos de la plantilla. También sirve JSON con la misma estructura (lista de objetos).
- **Fechas:** `AAAA-MM-DD` (por ejemplo `2026-01-15`). Sin horas.
- **Moneda:** código de 3 letras en la columna `moneda`; cada fila en su moneda original. El reporte nunca suma monedas distintas ni convierte sin una tabla de tipos de cambio.
- **Números:** sin símbolo de moneda ni separador de miles (`1500` o `1500.50`).
- **Identificadores:** `cliente_id` es el mismo en todos los archivos y NO es el nombre. `oportunidad_id` es el ID del lead en MaKo (cuando existe). Cadena: cliente → oportunidad → contrato → pago → costo.
- **Vacío ≠ cero:** una celda vacía significa «no sé / no aplica» y el reporte lo muestra como «sin dato»; un 0 es un cero real.
- **Privacidad:** no cargar nombres, teléfonos ni emails de prospectos.
- **Ejemplos ficticios:** la carpeta `ejemplos/` muestra cómo se ve cada archivo con datos inventados (`EJ-…`); no los copies a `entradas/`.

- **`declaracion.json`** (opcional): `{"costos_completos": true}` solo si cargaste TODAS las categorías de costo del período. Sin esa declaración, CAC completo, margen y utilidad figuran como «no calculables».

## `contratos.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `contrato_id` | sí | texto | ID único del contrato (el que use Eva). |
| `cliente_id` | sí | texto | ID estable del cliente, el mismo en todos los archivos (no el nombre). |
| `oportunidad_id` | no | texto | ID del lead/oportunidad en MaKo, si se conoce. |
| `fecha_contrato` | sí | fecha AAAA-MM-DD | Día de firma/aceptación. |
| `tipo` | sí | uno de: inicial · renovacion · upsell · mantenimiento | Ver valores permitidos. |
| `monto_contratado` | sí | número (punto o coma decimal; sin separador de miles) | Monto total del contrato en su moneda original (sin descontar). |
| `moneda` | sí | texto | Código de 3 letras (USD, ARS…). Nunca se suman monedas distintas. |
| `descuento` | no | número (punto o coma decimal; sin separador de miles) | Monto del descuento en la misma moneda. |
| `duracion_meses` | no | entero | Entero. |
| `recurrente` | no | uno de: si · no | si/no. Un plazo fijo NO es recurrente. |

Ejemplo ficticio:

```csv
contrato_id,cliente_id,oportunidad_id,fecha_contrato,tipo,monto_contratado,moneda,descuento,duracion_meses,recurrente
EJ-CTR-001,EJ-CLI-001,EJ-OPO-001,2026-01-15,inicial,2000,USD,0,3,no
EJ-CTR-002,EJ-CLI-001,,2026-04-20,renovacion,1500,USD,100,3,no
```

## `pagos.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `pago_id` | sí | texto | ID único del pago/cuota. |
| `contrato_id` | sí | texto | ID único del contrato (el que use Eva). |
| `fecha_vencimiento` | sí | fecha AAAA-MM-DD | Día en que vence la cuota. |
| `fecha_pago` | no | fecha AAAA-MM-DD | Día en que se cobró (vacío si está pendiente). |
| `monto` | sí | número (punto o coma decimal; sin separador de miles) | Monto de la cuota o del costo. |
| `moneda` | sí | texto | Código de 3 letras (USD, ARS…). Nunca se suman monedas distintas. |
| `tipo` | sí | uno de: primer_pago · cuota · mantenimiento · renovacion · upsell | Ver valores permitidos. |
| `estado` | sí | uno de: pagado · pendiente · reembolsado | Ver valores permitidos. |
| `reembolso_monto` | no | número (punto o coma decimal; sin separador de miles) | Monto devuelto, si lo hubo. |

Ejemplo ficticio:

```csv
pago_id,contrato_id,fecha_vencimiento,fecha_pago,monto,moneda,tipo,estado,reembolso_monto
EJ-PAG-001,EJ-CTR-001,2026-01-15,2026-01-15,1000,USD,primer_pago,pagado,
EJ-PAG-002,EJ-CTR-001,2026-02-15,,1000,USD,cuota,pendiente,
```

## `costos.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `costo_id` | sí | texto | ID único del costo. |
| `fecha` | sí | fecha AAAA-MM-DD | Día del movimiento. |
| `categoria` | sí | uno de: publicidad · directo · fijo · variable · comision · transferencia_socio · otro | Ver valores permitidos. Las transferencias a socios NO son costo. |
| `monto` | sí | número (punto o coma decimal; sin separador de miles) | Monto de la cuota o del costo. |
| `moneda` | sí | texto | Código de 3 letras (USD, ARS…). Nunca se suman monedas distintas. |
| `cliente_id` | no | texto | ID estable del cliente, el mismo en todos los archivos (no el nombre). |
| `contrato_id` | no | texto | ID único del contrato (el que use Eva). |
| `nota` | no | texto | Texto libre breve. |

Ejemplo ficticio:

```csv
costo_id,fecha,categoria,monto,moneda,cliente_id,contrato_id,nota
EJ-COS-001,2026-01-31,publicidad,800,USD,,,ejemplo: inversión de enero
EJ-COS-002,2026-01-31,directo,300,USD,EJ-CLI-001,EJ-CTR-001,ejemplo: edición
```

## `tipos_cambio.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `fecha` | sí | fecha AAAA-MM-DD | Día del movimiento. |
| `moneda` | sí | texto | Código de 3 letras (USD, ARS…). Nunca se suman monedas distintas. |
| `a_usd` | sí | número (punto o coma decimal; sin separador de miles) | Cuántos USD vale 1 unidad de la moneda ese día (solo si se quiere convertir). |
| `fuente` | sí | texto | De dónde sale la cotización. |

Ejemplo ficticio:

```csv
fecha,moneda,a_usd,fuente
2026-01-15,ARS,0.001,ejemplo: cotización que use Eva
```

