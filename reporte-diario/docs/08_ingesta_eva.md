# Ingesta de Eva (finanzas)

Carpeta `reporte-diario/entradas/eva/` (ignorada por git). Formato CSV (UTF-8, encabezados exactos) o JSON con la misma estructura. Plantillas vacías, ejemplos ficticios y una guía (`LEEME.md`: columnas, tipos, reglas de validación, cómo cargar y conciliación) en `reporte-diario/plantillas/eva/`; se regeneran con `python3 generar_plantillas.py`.

Relación: **Cliente ID → Oportunidad ID → Contrato ID → Cuota ID → Pago ID → Costo ID**.

| Archivo | Columnas (obligatorias con *; tipos y valores permitidos en `plantillas/eva/LEEME.md`) |
|---|---|
| `contratos.csv` | contrato_id*, cliente_id*, oportunidad_id, fecha_contrato*, tipo*, monto_contratado*, moneda*, descuento, duracion_meses, recurrente, oferta, modalidad, vigencia_desde, vigencia_hasta, estado_contrato, frecuencia_recurrente, importe_recurrente |
| `cuotas.csv` | cuota_id*, contrato_id*, numero_cuota*, fecha_vencimiento*, monto_programado*, moneda* |
| `pagos.csv` | pago_id*, contrato_id*, fecha_vencimiento*, fecha_pago, monto*, moneda*, tipo*, estado*, reembolso_monto, cuota_id, pago_parcial, medio_pago, referencia_transaccion, comision, monto_neto, fecha_reembolso |
| `costos.csv` | costo_id*, fecha*, categoria*, monto*, moneda*, cliente_id, contrato_id, nota, subcategoria, periodo_desde, periodo_hasta, origen, id_origen |
| `tipos_cambio.csv` | fecha*, moneda*, a_usd*, fuente* |

`declaracion.json` (completitud de costos). Sin una declaración **con período, categorías y fuentes** que cubra la ventana, el CAC completo, el margen de contribución y la utilidad neta dan «no calculable»; una declaración genérica (`{"costos_completos": true}`) no habilita nada:

```json
{"costos_completos": true, "cubre_desde": "AAAA-MM-DD", "cubre_hasta": "AAAA-MM-DD", "categorias_completas": ["publicidad", "directo", "fijo", "variable", "comision"], "fuentes": ["extracto bancario", "facturas"]}
```

## Reglas

- Se conserva la moneda original; nunca se suman monedas distintas. Recurrentes, descuentos, reembolsos, mantenimiento, renovaciones y upsells se separan por `tipo`. Las transferencias a socios no son costo.
- `pagos.monto` es el **bruto**; `comision` y `monto_neto` completan bruto → neto (el reporte verifica que cierren). Un pago parcial lleva `pago_parcial` = `si` y el `cuota_id` de la cuota que paga; el saldo de la cuota = `monto_programado` − cobrado. Con `cuotas.csv` cargado, las filas `pendiente` de `pagos.csv` con `cuota_id` no se vuelven a sumar.
- Un costo con `periodo_desde`/`periodo_hasta` se **imputa por días** a las ventanas que toca; sin período se asigna a la fecha del movimiento.
- IDs que no se pueden repetir: `contrato_id`, `pago_id`, `referencia_transaccion`, `costo_id`, `cuota_id`. La repetida se descarta y se informa (no se cuenta dos veces).

## Conciliación Meta · Eva · Joan (para no duplicar costos)

1. **Publicidad:** una sola fuente. La inversión de Meta (solo campañas de CI) es la base; la carga de Eva la **reemplaza solo si `declaracion.json` declara la publicidad completa para la ventana**. Una carga parcial no sustituye a Meta: se muestra como contraste y no se suma. Sin Meta, Eva es la única fuente y se rotula «parcial». Una fila con `origen` = `meta` es el mismo gasto que la API; dos filas con el mismo `origen` + `id_origen` cuentan una sola vez.
2. **Costos directos por cliente:** si Eva cargó `directo` para ese cliente, esa es la fuente y `costos_directos` de Joan (`entregables.csv`) queda como contraste; si Eva no cargó nada para ese cliente y Joan sí, se usa el de Joan una sola vez, rotulado «fuente Joan».
3. Dos filas con igual `origen` + `id_origen` son el mismo gasto: se cuenta una vez.

## Fórmulas (por moneda, ventana = período del reporte; saldos = a la fecha de la corrida)

- Ventas contratadas = Σ `monto_contratado` con `fecha_contrato` en la ventana. Ticket promedio = ventas iniciales ÷ clientes nuevos.
- Cobrado = Σ pagos `pagado` con `fecha_pago` en la ventana (bruto); se informa aparte el neto de comisiones (solo si todos los pagos lo traen) y los reembolsos.
- Saldo pendiente = por cuota (con `cuotas.csv`) o Σ `pendiente`; **vencido** = vencimiento anterior a hoy; «Programado a 7/14/30/60 días» = lo programado, no una predicción de cobro.
- CAC publicitario = publicidad ÷ **todos** los clientes nuevos del período (cualquier canal). **CAC publicitario atribuido** = publicidad ÷ clientes nuevos cuyo `oportunidad_id` figura en `joan/oportunidades.csv` con canal `anuncio` (misma cohorte que el gasto); si algún cliente nuevo no tiene oportunidad vinculada, queda «no calculable» y dice cuántos faltan. CAC completo = (publicidad+directo+fijo+variable+comision) ÷ clientes nuevos (solo con declaración válida para la ventana).
- ROAS contratado / cobrado **de flujo** = todo lo contratado / cobrado en el período (cualquier tipo de contrato y canal) ÷ publicidad. **ROAS de cohorte** = solo los clientes nuevos de anuncios: contratado (contratos iniciales) y cobrado (a la fecha de corte, aunque el pago caiga después de la ventana) ÷ publicidad. Margen de contribución = cobrado − reembolsos − (directo+variable+comision). Utilidad neta = cobrado − reembolsos − todos los costos salvo transferencias a socios (ambos solo con declaración válida).
Cualquier medida sin sus insumos devuelve «no calculable» con el motivo; nunca 0.
