# Ingesta de Eva (finanzas)

Carpeta `reporte-diario/entradas/eva/` (ignorada por git). Formato CSV (UTF-8, encabezados exactos) o JSON con la misma estructura. Plantillas vacías, ejemplos ficticios y una guía de una página (`LEEME.md`: columnas, tipos, formato de fecha, moneda, identificadores y reglas de validación) en `reporte-diario/plantillas/eva/`; se regeneran con `python3 generar_plantillas.py` desde el esquema de `mako_ingesta.py`. Validador: `mako_ingesta.py` (una fila inválida se descarta e informa; nada se corrige en silencio).

Relación: **Cliente ID → Oportunidad ID → Contrato ID → Pago ID → Costo ID**.

| Archivo | Columnas (requeridas con *) |
|---|---|
| `contratos.csv` | contrato_id*, cliente_id*, oportunidad_id, fecha_contrato*, tipo* (inicial · renovacion · upsell · mantenimiento), monto_contratado*, moneda*, descuento, duracion_meses, recurrente (si/no) |
| `pagos.csv` | pago_id*, contrato_id*, fecha_vencimiento*, fecha_pago, monto*, moneda*, tipo* (primer_pago · cuota · mantenimiento · renovacion · upsell), estado* (pagado · pendiente · reembolsado), reembolso_monto |
| `costos.csv` | costo_id*, fecha*, categoria* (publicidad · directo · fijo · variable · comision · transferencia_socio · otro), monto*, moneda*, cliente_id, contrato_id, nota |
| `tipos_cambio.csv` | fecha*, moneda*, a_usd*, fuente* (solo si se quiere convertir; sin esta tabla no se convierte nada) |
| `declaracion.json` | `{"costos_completos": true}` — Eva declara que cargó TODAS las categorías de costo del período. Sin esto, CAC completo, margen y utilidad dan «no calculable». |

Reglas: se conserva la moneda original; nunca se suman monedas distintas. Ingresos recurrentes, descuentos, reembolsos, mantenimiento, renovaciones y upsells se separan por `tipo`. Las transferencias a socios no son costo.

Fórmulas (por moneda, ventana = período del reporte; saldos = a la fecha de la corrida):
- Ventas contratadas = Σ monto_contratado con fecha_contrato en la ventana. Ticket promedio = ventas iniciales ÷ clientes nuevos.
- Cash cobrado = Σ pagos `pagado` con fecha_pago en la ventana; se informan aparte los reembolsos. Primer pago promedio = promedio de `primer_pago` pagados.
- Saldo pendiente actual = Σ `pendiente`; **vencido** = vencimiento anterior a hoy; **futuro** = desde hoy. «Programado a 7/14/30/60 días» = cuotas pendientes con vencimiento en (hoy, hoy+T] (lo programado, no una predicción).
- CAC publicitario = costos `publicidad` ÷ clientes nuevos. CAC completo = (publicidad+directo+fijo+variable+comision) ÷ clientes nuevos (solo con `costos_completos`).
- ROAS contratado = ventas ÷ publicidad; ROAS cobrado = cash ÷ publicidad.
- Margen de contribución = cash − reembolsos − (directo+variable+comision). Utilidad neta = cash − reembolsos − todos los costos salvo transferencia a socios (ambos solo con `costos_completos`).
- Payback del CAC (meses) = CAC completo ÷ margen de contribución por cliente nuevo del período (solo si ambos existen).
Cualquier medida sin sus insumos devuelve «no calculable» con el motivo; nunca 0.
