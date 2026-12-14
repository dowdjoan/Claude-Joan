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

## Declaración de completitud de costos (`declaracion.json`)

Sin esta declaración **no se calcula** CAC completo, margen de contribución ni utilidad neta (figuran como «no calculables» con el motivo). Una declaración genérica (`{"costos_completos": true}`) **no alcanza**: tiene que decir qué período cubre, qué categorías están completas y de qué fuentes salen. El reporte la evalúa ventana por ventana: si la ventana (28 días, mes) no está dentro del período declarado, esa ventana queda sin utilidad neta.

```json
{
  "costos_completos": true,
  "cubre_desde": "2026-01-01",
  "cubre_hasta": "2026-03-31",
  "categorias_completas": [
    "publicidad",
    "directo",
    "fijo",
    "variable",
    "comision"
  ],
  "fuentes": [
    "ejemplo: extracto bancario",
    "ejemplo: facturas de proveedores"
  ]
}
```

Categorías que deben figurar como completas: `publicidad`, `directo`, `fijo`, `variable`, `comision`.

## Conciliación Meta · Eva · Joan (para no duplicar costos)

1. **Publicidad:** una sola fuente. La inversión que recupera la API de Meta (solo campañas de CI) es la base. **Tu carga de `publicidad` la reemplaza solo si en `declaracion.json` declarás la publicidad completa para el período** (`costos_completos`, `cubre_desde`/`cubre_hasta`, `publicidad` en `categorias_completas` y `fuentes`). Si cargás solo algunas filas sin esa declaración, se muestran como contraste («carga parcial no usada») y NO sustituyen ni se suman a Meta. Nunca se suma Meta + Eva. Una fila tuya con `origen` = `meta` es el mismo gasto que informa la API: va una vez. Dos filas con el mismo `origen` e `id_origen` cuentan una sola vez.
2. **Costos directos por cliente:** si cargás filas `directo` para un cliente, esa es la fuente y el `costos_directos` que cargue Joan en `entregables.csv` queda como contraste. Si no cargaste nada para ese cliente y Joan sí, se usa el de Joan una sola vez (rotulado «fuente Joan»).
3. **Mismo gasto, dos filas:** dos filas con igual `origen` + `id_origen` (o igual `costo_id`) son el mismo gasto: se conserva la primera y se informa la repetida.
4. **Cobros:** `referencia_transaccion` repetida = mismo cobro: se conserva el primero. Un pago parcial se carga como un pago con `pago_parcial` = `si` y el mismo `cuota_id`; el saldo de la cuota es `monto_programado` − lo cobrado. Si cargás `cuotas.csv`, las filas `pendiente` de `pagos.csv` que tengan `cuota_id` NO se vuelven a sumar.
5. **Imputación:** un costo con `periodo_desde` y `periodo_hasta` se reparte por días entre las ventanas que toque; sin período se asigna a la fecha del movimiento.

## Reglas de validación

- Una fila con un campo obligatorio vacío, una fecha mal escrita o un valor fuera de la lista **se descarta y se informa** con su número de línea.
- Un identificador que tiene que ser único (`contrato_id`, `pago_id`, `referencia_transaccion`, `costo_id`, `cuota_id`) y se repite: se conserva la primera aparición y se informa la repetida.
- Controles entre campos y archivos (se informan, no se corrigen): bruto − comisión = neto; el reembolso no supera lo cobrado y lleva fecha de reembolso; los pagos y cuotas apuntan a contratos que existen; lo cobrado en una cuota no supera lo programado; un contrato recurrente tiene frecuencia e importe recurrente; la vigencia termina después de empezar.

## Cómo cargar

1. Copiá cada CSV de esta carpeta a `reporte-diario/entradas/eva/` (sin cambiar el nombre ni el orden de las columnas).
2. Completá una fila por registro. Vacío = «sin dato»; no escribas 0 si no lo sabés.
3. Cuando agregues filas nuevas, **no borres las anteriores**: el archivo es el historial completo y se vuelve a leer entero cada día.
4. Corré el reporte (o esperá al de las 07:00): en la sección «Datos cargados por Eva y por Joan» figura qué archivos se leyeron, cuántas filas entraron y cuáles se descartaron.

## `contratos.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `contrato_id` | sí | texto | ID único del contrato (el que use Eva). En renovaciones y hitos enlaza con el contrato. |
| `cliente_id` | sí | texto | ID estable del cliente, el mismo en todos los archivos (no el nombre). |
| `oportunidad_id` | no | texto | ID de la oportunidad (única). Es el que une MaKo, Joan y Eva. |
| `fecha_contrato` | sí | fecha AAAA-MM-DD | Día de firma/aceptación. |
| `tipo` | sí | uno de: inicial · renovacion · upsell · mantenimiento | Ver valores permitidos. |
| `monto_contratado` | sí | número (punto o coma decimal; sin separador de miles) | Monto total del contrato en su moneda original (sin descontar). |
| `moneda` | sí | texto | Código de 3 letras (USD, ARS…). Nunca se suman monedas distintas. |
| `descuento` | no | número (punto o coma decimal; sin separador de miles) | Monto del descuento en la misma moneda. |
| `duracion_meses` | no | entero | Entero. |
| `recurrente` | no | uno de: si · no | si/no. Un plazo fijo NO es recurrente. |
| `oferta` | no | texto | Nombre de la oferta vendida (texto corto). |
| `modalidad` | no | uno de: pago_unico · cuotas · recurrente · mixto | Cómo se cobra: pago único, en cuotas, recurrente o mixto. |
| `vigencia_desde` | no | fecha AAAA-MM-DD | Inicio de la vigencia del contrato / renovación. |
| `vigencia_hasta` | no | fecha AAAA-MM-DD | Fin de la vigencia (vacío si no tiene fin). |
| `estado_contrato` | no | uno de: vigente · vencido · cancelado · pausado · renovado | Situación contractual a hoy. |
| `frecuencia_recurrente` | no | uno de: mensual · trimestral · semestral · anual | Solo si es recurrente. |
| `importe_recurrente` | no | número (punto o coma decimal; sin separador de miles) | Importe de cada cobro recurrente (moneda del contrato). |

Ejemplo ficticio:

```csv
contrato_id,cliente_id,oportunidad_id,fecha_contrato,tipo,monto_contratado,moneda,descuento,duracion_meses,recurrente,oferta,modalidad,vigencia_desde,vigencia_hasta,estado_contrato,frecuencia_recurrente,importe_recurrente
EJ-CTR-001,EJ-CLI-001,EJ-OPO-001,2026-01-15,inicial,2000,USD,0,3,no,EJ-Oferta captación 3 meses,cuotas,2026-01-15,2026-04-15,vigente,,
EJ-CTR-002,EJ-CLI-001,,2026-04-20,renovacion,1500,USD,100,3,no,EJ-Oferta renovación,pago_unico,2026-04-20,2026-07-20,vigente,,
EJ-CTR-003,EJ-CLI-002,EJ-OPO-002,2026-02-01,inicial,600,USD,0,,si,EJ-Oferta mantenimiento mensual,recurrente,2026-02-01,,vigente,mensual,200
```

## `cuotas.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `cuota_id` | sí | texto | ID único de la cuota programada. En `pagos.csv`, la cuota a la que se aplica el pago (permite varios pagos parciales por cuota). |
| `contrato_id` | sí | texto | ID único del contrato (el que use Eva). En renovaciones y hitos enlaza con el contrato. |
| `numero_cuota` | sí | entero | 1, 2, 3… dentro del contrato. |
| `fecha_vencimiento` | sí | fecha AAAA-MM-DD | Día en que vence la cuota. |
| `monto_programado` | sí | número (punto o coma decimal; sin separador de miles) | Lo que debería cobrarse en esa cuota. |
| `moneda` | sí | texto | Código de 3 letras (USD, ARS…). Nunca se suman monedas distintas. |

Ejemplo ficticio:

```csv
cuota_id,contrato_id,numero_cuota,fecha_vencimiento,monto_programado,moneda
EJ-CUO-001,EJ-CTR-001,1,2026-01-15,1000,USD
EJ-CUO-002,EJ-CTR-001,2,2026-02-15,1000,USD
```

## `pagos.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `pago_id` | sí | texto | ID único del pago/cuota. |
| `contrato_id` | sí | texto | ID único del contrato (el que use Eva). En renovaciones y hitos enlaza con el contrato. |
| `fecha_vencimiento` | sí | fecha AAAA-MM-DD | Día en que vence la cuota. |
| `fecha_pago` | no | fecha AAAA-MM-DD | Día en que se cobró (vacío si está pendiente). |
| `monto` | sí | número (punto o coma decimal; sin separador de miles) | En `pagos.csv`: monto **bruto** cobrado al cliente. En `costos.csv`: monto del costo. |
| `moneda` | sí | texto | Código de 3 letras (USD, ARS…). Nunca se suman monedas distintas. |
| `tipo` | sí | uno de: primer_pago · cuota · mantenimiento · renovacion · upsell | Ver valores permitidos. |
| `estado` | sí | uno de: pagado · pendiente · reembolsado | Ver valores permitidos. |
| `reembolso_monto` | no | número (punto o coma decimal; sin separador de miles) | Monto devuelto, si lo hubo. |
| `cuota_id` | no | texto | ID único de la cuota programada. En `pagos.csv`, la cuota a la que se aplica el pago (permite varios pagos parciales por cuota). |
| `pago_parcial` | no | uno de: si · no | si = cobró menos que el monto programado de la cuota; el resto queda como saldo de la cuota. |
| `medio_pago` | no | uno de: transferencia · tarjeta · efectivo · plataforma · otro | Cómo entró el dinero. |
| `referencia_transaccion` | no | texto | ID de la transacción en el banco/plataforma. Único: si se repite, la fila repetida se descarta (evita contar dos veces el mismo cobro). |
| `comision` | no | número (punto o coma decimal; sin separador de miles) | Comisión de la plataforma/banco descontada (misma moneda). |
| `monto_neto` | no | número (punto o coma decimal; sin separador de miles) | Bruto − comisión. Si se cargan los tres, el reporte verifica que cierren. |
| `fecha_reembolso` | no | fecha AAAA-MM-DD | Día en que se devolvió el dinero. |

Ejemplo ficticio:

```csv
pago_id,contrato_id,fecha_vencimiento,fecha_pago,monto,moneda,tipo,estado,reembolso_monto,cuota_id,pago_parcial,medio_pago,referencia_transaccion,comision,monto_neto,fecha_reembolso
EJ-PAG-001,EJ-CTR-001,2026-01-15,2026-01-15,1000,USD,primer_pago,pagado,,EJ-CUO-001,no,transferencia,EJ-TRX-0001,20,980,
EJ-PAG-002,EJ-CTR-001,2026-02-15,2026-02-15,400,USD,cuota,pagado,,EJ-CUO-002,si,tarjeta,EJ-TRX-0002,12,388,
EJ-PAG-003,EJ-CTR-003,2026-02-01,2026-02-01,200,USD,mantenimiento,reembolsado,200,,no,plataforma,EJ-TRX-0003,6,194,2026-02-05
```

## `costos.csv`

| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |
|---|---|---|---|
| `costo_id` | sí | texto | ID único del costo. |
| `fecha` | sí | fecha AAAA-MM-DD | Día del movimiento. |
| `categoria` | sí | uno de: publicidad · directo · fijo · variable · comision · transferencia_socio · otro | Ver valores permitidos. Las transferencias a socios NO son costo. |
| `monto` | sí | número (punto o coma decimal; sin separador de miles) | En `pagos.csv`: monto **bruto** cobrado al cliente. En `costos.csv`: monto del costo. |
| `moneda` | sí | texto | Código de 3 letras (USD, ARS…). Nunca se suman monedas distintas. |
| `cliente_id` | no | texto | ID estable del cliente, el mismo en todos los archivos (no el nombre). |
| `contrato_id` | no | texto | ID único del contrato (el que use Eva). En renovaciones y hitos enlaza con el contrato. |
| `nota` | no | texto | Texto libre breve. |
| `subcategoria` | no | texto | Detalle libre dentro de la categoría (por ejemplo `meta_ads`, `edicion_video`, `software`). |
| `periodo_desde` | no | fecha AAAA-MM-DD | Período al que se IMPUTA el costo (puede diferir de la fecha de pago). Si se completan ambos, el costo se prorratea por días. |
| `periodo_hasta` | no | fecha AAAA-MM-DD | Fin del período de imputación. |
| `origen` | no | uno de: eva · joan · meta · otro | Quién registró el gasto: eva, joan, meta u otro. Sirve para no duplicar (ver «Conciliación»). |
| `id_origen` | no | texto | ID del gasto en su sistema de origen (factura, ID de campaña de Meta, planilla). Dos filas con igual origen + id_origen son el mismo gasto. |

Ejemplo ficticio:

```csv
costo_id,fecha,categoria,monto,moneda,cliente_id,contrato_id,nota,subcategoria,periodo_desde,periodo_hasta,origen,id_origen
EJ-COS-001,2026-01-31,publicidad,800,USD,,,ejemplo: inversión de enero,meta_ads,2026-01-01,2026-01-31,eva,EJ-FAC-001
EJ-COS-002,2026-01-31,directo,300,USD,EJ-CLI-001,EJ-CTR-001,ejemplo: edición,edicion_video,2026-01-15,2026-02-14,eva,EJ-FAC-002
EJ-COS-003,2026-01-31,fijo,150,USD,,,ejemplo: herramientas,software,2026-01-01,2026-01-31,eva,EJ-FAC-003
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

