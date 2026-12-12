# Reporte diario — Código Inmobiliario

Extractor de solo lectura para la API de MaKo. Genera un reporte con estructura fija A–G y un CSV con todos los números.

## Estado

- Construido a partir del OpenAPI y la referencia de MaKo. **Todavía no se corrió contra datos reales**: la credencial de `hola-mako.com` llega al servidor como `Basic` en vez de `Bearer` y responde 401.
- Los nombres de campos de las respuestas no están documentados (el OpenAPI las declara como `Lectura` genérica). Por eso el tablero B muestra todas las hojas numéricas tal como llegan, y el resumen A busca por patrón y **muestra la ruta que usó**. Tras la primera corrida real se fijan los campos exactos.

## Uso

```bash
python3 reporte-diario/mako_extract.py --solo-plan   # ventanas y cantidad de llamadas, sin red
python3 reporte-diario/mako_extract.py               # corrida real
```

- Solo `GET`, sobre una lista cerrada (`ALLOWED` en el script). Cualquier otra operación lanza error antes de enviar nada.
- Envía siempre `User-Agent` y `X-MaKo-Api-Version`. Respeta el límite de 120 pedidos por minuto y el `retry-after`.
- Fechas en `America/Argentina/Buenos_Aires`, días completos hasta ayer.
- Token: variable `MAKO_TOKEN` fuera de las sesiones de Claude (en las sesiones lo inyecta el proxy). Nunca se escribe en disco.
- Salidas en `salidas/AAAA-MM-DD/` (`raw.json`, `reporte.md`, `datos.csv`). Esa carpeta está en `.gitignore` porque puede traer nombres de leads.

## Token recomendado

Un token **detallado** (`mako_pat_…`) con **Solo lectura** en todas las áreas, creado por el administrador del workspace en **API → Tokens**. Así el modo solo lectura queda garantizado por la propia API. Varias de las lecturas son solo para administradores.

Ver `COBERTURA.md` para qué cubre cada sección y qué datos faltan.
