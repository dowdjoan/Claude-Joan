# Instrucciones para Duet: correr el reporte todos los días

1. **Preparación (una vez):** `git pull` de la rama; copiar `clasificacion_negocio.ejemplo.json` a `clasificacion_negocio.json` y cargar los IDs de campaña reales (o restaurarlo desde la carpeta privada «reportes» de Drive). Opcional: dejar los archivos de Eva y Joan en `entradas/eva/` y `entradas/joan/`.
2. **Correr** (≈10–13 min; ~800 consultas de lectura a 0,55 s cada una):
   ```bash
   python3 -I reporte-diario/mako_extract.py --previo reporte-diario/salidas/<AYER>/kpi-<AYER>.csv
   ```
   El código de salida 2 significa acceso rechazado (401): informar «acceso incompleto» antes que cualquier número.
3. **Leer primero** `manifest-AAAA-MM-DD.json`: `estado_extraccion` puede ser `completa`, `parcial` o `fallida`. **Nunca presentar como completa una extracción parcial**; listar `consultas_truncadas_sin_recuperar` y `errores`.
4. **Archivos** (en `salidas/AAAA-MM-DD/`): `reporte`, `resumen`, `kpi` (serie para comparar mañana), `anuncios`, `oportunidades`, `reuniones`, `clientes`, `finanzas`, `calidad-datos`, `datos`, `cambios`, `manifest`. `raw.json`, `.extraccion.pkl` y `datos.csv` son locales: **no subir ni compartir**.
5. **Qué mirar antes de analizar:** `calidad-datos` (cobertura, conciliación anuncios ↔ leads, campañas sin regla de negocio), `cambios` (correcciones retroactivas: no se sobrescriben en silencio) y el bloque 1 del reporte.
6. **Reglas:** solo lectura; no consultar WhatsApp; no contactar a nadie; no ejecutar operaciones que disparen eventos; cero ≠ desconocido; P2P y «desconocido» nunca se mezclan con CI; ninguna etapa del CRM se interpreta como venta sin evidencia; sin recomendaciones estratégicas, solo datos y calidad del dato.
7. **Privacidad:** el repositorio es público. No commitear `salidas/`, `entradas/`, `clasificacion_negocio.json` ni cifras del negocio. Las salidas con cifras van solo a la carpeta privada «reportes» de Drive.
