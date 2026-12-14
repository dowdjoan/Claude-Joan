# Reporte diario — Código Inmobiliario

Extractor de **solo lectura** para la API de MaKo. Genera un reporte Markdown con estructura fija (cabecera, índice, A, bloques 1 a 9 y G), un CSV largo, un CSV chico de KPI para comparar días y un JSON con identificadores.

## Estado (V4.0-a2, en validación — ver `docs/ESTADO_V4.md`)

V4-a2 agrega una **capa de datos normalizada única** (`mako_norm.py`): todas las secciones, el CSV y el JSON leen los mismos datos; las identidades entre secciones se concilian y, si una no cierra, la métrica queda **rechazada** (`mako_control.py` revisa además el reporte ya renderizado). Los pendientes técnicos viven en una matriz de estados (`mako_pendientes.py`); las plantillas de Eva y Joan se generan con `generar_plantillas.py`. V4 amplía la V3 (no la reemplaza): clasificación CI/P2P por ID, cobertura por consulta, conciliación de leads, oportunidades de todas las bandas, landing/VSL, cadena de trazabilidad, ingesta de Eva y Joan y 12 archivos diarios con `manifest`. Documentación en `docs/`; plantillas en `plantillas/`; configuración local de campañas en `clasificacion_negocio.json` (ignorada por git; modelo en `clasificacion_negocio.ejemplo.json`).

### Estado de la V3 (base)

- Probado contra datos reales de MaKo (corrida del 2026-12-12, ~370 llamadas, ~4 minutos).
- Fuente principal: el Dashboard de MaKo (`/api/v1/metricas/dashboard/datos`) más las lecturas fijas `metricas_negocio`, `resumen_marketing`, `ingresos`, etc.
- Los ratios se recalculan siempre desde numerador y denominador. El bloque 1 los contrasta con lo que informa MaKo.
- Las campañas con «P2P» en el nombre comparten la cuenta publicitaria y se **excluyen** de todo ratio de Código Inmobiliario.

## Uso

```bash
python3 -I reporte-diario/mako_extract.py --solo-plan                       # ventanas y cantidad de llamadas, sin red
python3 -I reporte-diario/mako_extract.py                                   # corrida real (hoy, hora Argentina)
python3 -I reporte-diario/mako_extract.py                                   # compara solo contra el último reporte válido (salidas/ y salidas/_historial/); `--previo <kpi.csv>` fuerza uno, `--previo ninguno` lo desactiva
```

- Solo `GET`, sobre una lista cerrada (`OPS` y `SPECS`). Cualquier otra operación lanza error antes de enviar nada. WhatsApp y conversaciones están bloqueados.
- Envía siempre `User-Agent` y `X-MaKo-Api-Version`. Respeta el límite de 120 pedidos por minuto y el `retry-after`.
- Token: en las sesiones de Claude lo inyecta el proxy de red; fuera de ellas, variable `MAKO_TOKEN`. Nunca se escribe en disco.
- Salidas en `salidas/AAAA-MM-DD/` (`reporte.md`, `datos.csv`, `kpi.csv`, `datos.json`, `raw.json`). `kpi.csv` trae las métricas y la serie diaria de gasto: es el archivo que se pasa a `--previo` al día siguiente. Esa carpeta está en `.gitignore`. `raw.json` incluye datos de leads: **no se sube ni a Drive ni al repositorio**.
- El pipeline guarda solo IDs y campos operativos; nunca nombres, teléfonos ni emails.
- Este repositorio es público: no se commitean números del negocio.

Ver `COBERTURA.md` para qué cubre cada bloque y qué datos faltan.

## Novedades de la v3

- Conciliación día por día del gasto contra el reporte anterior (detecta días que Meta recalcula y el día provisional sin sincronizar).
- Reuniones R1/R2 del calendario del CRM separadas en asistió, no vino, sin marcar, cancelada y futura, contrastadas con `metricas_negocio`.
- Trazabilidad por lead (anuncio, campaña, reunión, asistencia, calificación, aceptación) con calidad de atribución.
- Alertas clasificadas por nivel de evidencia y tabla de datos pendientes con fuentes consultadas, motivo, responsable y cómo incorporarlos.
