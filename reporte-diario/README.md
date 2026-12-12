# Reporte diario — Código Inmobiliario

Extractor de **solo lectura** para la API de MaKo. Genera un reporte Markdown con estructura fija (cabecera, A, bloques 1 a 9 y G) y un CSV largo con todos los números.

## Estado (v2.0)

- Probado contra datos reales de MaKo (corrida del 2026-12-12, ~370 llamadas, ~4 minutos).
- Fuente principal: el Dashboard de MaKo (`/api/v1/metricas/dashboard/datos`) más las lecturas fijas `metricas_negocio`, `resumen_marketing`, `ingresos`, etc.
- Los ratios se recalculan siempre desde numerador y denominador. El bloque 1 los contrasta con lo que informa MaKo.
- Las campañas con «P2P» en el nombre comparten la cuenta publicitaria y se **excluyen** de todo ratio de Código Inmobiliario.

## Uso

```bash
python3 -I reporte-diario/mako_extract.py --solo-plan                       # ventanas y cantidad de llamadas, sin red
python3 -I reporte-diario/mako_extract.py                                   # corrida real (hoy, hora Argentina)
python3 -I reporte-diario/mako_extract.py --previo datos-AAAA-MM-DD.csv     # además detecta correcciones vs. el reporte anterior
```

- Solo `GET`, sobre una lista cerrada (`OPS` y `SPECS`). Cualquier otra operación lanza error antes de enviar nada. WhatsApp y conversaciones están bloqueados.
- Envía siempre `User-Agent` y `X-MaKo-Api-Version`. Respeta el límite de 120 pedidos por minuto y el `retry-after`.
- Token: en las sesiones de Claude lo inyecta el proxy de red; fuera de ellas, variable `MAKO_TOKEN`. Nunca se escribe en disco.
- Salidas en `salidas/AAAA-MM-DD/` (`reporte.md`, `datos.csv`, `raw.json`). Esa carpeta está en `.gitignore`. `raw.json` incluye datos de leads: **no se sube ni a Drive ni al repositorio**.
- El pipeline guarda solo IDs y campos operativos; nunca nombres, teléfonos ni emails.
- Este repositorio es público: no se commitean números del negocio.

Ver `COBERTURA.md` para qué cubre cada bloque y qué datos faltan.
