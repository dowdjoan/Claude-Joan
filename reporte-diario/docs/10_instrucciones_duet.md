# Instrucciones definitivas para Duet: correr el reporte todos los días

Este documento se entiende solo. Es el procedimiento completo, de punta a punta, de una corrida diaria. Solo lectura: no se modifica ninguna campaña, presupuesto, MaKo, CRM, calendario, píxel ni automatización, y no se consulta WhatsApp.

## 0. Antes de empezar (una vez por entorno nuevo)

1. Traer la rama del código: `git pull` en `claude/busy-keller-6z32lk` (o la rama vigente que indique el dueño del proyecto).
2. Restaurar la clasificación de campañas (archivo privado, fuera de git): copiar `clasificacion_negocio.json` desde la carpeta privada «reportes» de Drive a `reporte-diario/`. Sin él, **todas** las campañas son «desconocido» y no se informa ningún dato de CI.
3. Restaurar el historial para poder comparar: bajar de la carpeta «reportes» de Drive los `kpi-*.csv` y `manifest-*.json` de los últimos días y dejarlos en `reporte-diario/salidas/_historial/` (el entorno es efímero y `salidas/` no está en git). Con al menos el kpi del último día, el reporte compara solo; si no hay ninguno, lo dice y sigue.
4. Opcional: dejar los archivos de Eva y Joan en `reporte-diario/entradas/eva/` y `reporte-diario/entradas/joan/` (plantillas, ejemplos y reglas en `reporte-diario/plantillas/`).

## 1. Verificar el código antes de correr

```bash
python3 -I -m unittest discover -s reporte-diario/tests
```

Tienen que pasar todas. Si alguna falla, **no correr**: informar la falla.

## 2. Correr

```bash
python3 -I reporte-diario/mako_extract.py
```

- Dura unos 10–13 minutos (~900 consultas de lectura a 0,55 s cada una). Correr en segundo plano y esperar a que termine; no interrumpir.
- **No hace falta `--previo`**: el extractor busca solo el último reporte válido anterior al corte en `salidas/` y `salidas/_historial/`. `--previo <archivo>` fuerza uno; `--previo ninguno` desactiva la comparación.
- Código de salida 2 = acceso rechazado (401): informar «acceso incompleto» antes que cualquier número.
- El token lo inyecta la sesión; fuera de ella, variable de entorno `MAKO_TOKEN`. Nunca se escribe en disco ni en el repositorio.

## 3. Leer, en este orden

1. `manifest-AAAA-MM-DD.json`: `estado_extraccion` (`completa`, `parcial` o `fallida`) y `problemas_de_salidas`. **Nunca presentar como completa una extracción parcial**; decir qué consultas quedaron truncadas o con error.
2. `resumen-AAAA-MM-DD.md`: una página con estado, calidad por departamento, métricas con comparación 7/28 días, incidencias de calidad, tendencias comerciales (separadas), cinco pendientes, datos no disponibles y fuentes por actualizar.
3. `validacion-AAAA-MM-DD.md`: se genera sola en cada corrida (pruebas ejecutadas en ese momento, consultas, cobertura, controles, historial y series diarias). No se edita a mano.
4. `reporte-AAAA-MM-DD.md`: detalle. Antes de analizar mirar la sección **I (controles automáticos)**: si dice REVISAR, el reporte **no puede declararse consistente** y hay que decirlo; no se declara resuelta ninguna incidencia mientras algún control falle.

## 4. Qué se entrega (todo lo que figura en el manifiesto)

En el chat: el resumen ejecutivo y, si se pide, el reporte. En la carpeta privada «reportes» de Drive se sube **todo lo que lista el manifiesto**, sin elegir a mano:

```bash
python3 -I reporte-diario/mako_entrega.py AAAA-MM-DD --sufijo rev2
```

(Sin `--sufijo` si no existe un archivo con ese nombre en Drive; el conector no sobrescribe, así que si ya hay uno se sube con sufijo `rev2`, `final`, etc.)

- Verifica que **cada** archivo de `manifest-AAAA-MM-DD.json` (`archivos_generados`) exista, no esté vacío y coincida con su huella sha256 (`archivos_detalle`). Termina con código 0 solo si la entrega está **COMPLETA**; si falta algo, lo dice: informarlo y no dar la entrega por hecha.
- Imprime una línea por archivo con el nombre para Drive y la referencia `sha256:<huella>:<ruta absoluta>` lista para pasar como `base64Content` a `create_file` (con `disableConversionToGoogleType` = true). Subir **todas** las líneas.
- Los dos marcados `[historial]` (`kpi-` y `manifest-`) son con los que se reconstruye `salidas/_historial/` al día siguiente.
- Son 18 archivos: `reporte`, `resumen`, `kpi`, `anuncios`, `oportunidades`, `reuniones`, `clientes`, `finanzas`, `trazabilidad`, `pendientes`, `diccionario`, `calidad-datos`, `datos` (json), `datos-completo`, `cambios`, `historico`, `validacion` y `manifest`. El manifiesto también dice `entrega_completa` y `entrega_problemas`.
- Después de subir, comprobar en Drive que estén los 18 (buscar por la fecha). Faltante = informarlo.

**Nunca subir ni compartir:** `raw.json`, `.extraccion.pkl`, `datos.csv` sin fecha, `clasificacion_negocio.json` fuera de la carpeta privada, tokens. `mako_entrega.py` no los incluye.

## 5. Si ya hay una corrida del mismo día

El extractor **no sobrescribe**: mueve lo anterior a `salidas/AAAA-MM-DD/versiones/vN_<extractor>/` y escribe lo nuevo. Una extracción nueva de un día ya informado se compara con la anterior por las mismas fechas y se clasifica (corrección de la fuente, actualización esperable, no comparable por cambio de definición); nunca se presenta como una corrección del pasado lo que es información nueva.

## 6. Reglas que no se negocian

- Solo `GET` sobre la lista cerrada del extractor. Ninguna operación de clase `externo`, `ia` o `dinero`; ninguna que dispare eventos aunque sea `GET` (`verificar_pagina_pixel`, `contar_eventos_prueba`, `ver_diagnostico_landing`, `probar_capi_meta`). La lectura en vivo de Meta requiere la autorización expresa de JuanFran; la lista exacta está en `docs/11_accesos_meta_pendientes.md`.
- No contactar a prospectos ni clientes. No guardar nombres, teléfonos ni emails.
- Desconocido ≠ cero. P2P y «desconocido» nunca se mezclan con CI. Ninguna etapa del CRM se interpreta como venta: **venta cerrada = al menos un pago efectivo**, y los cobros reales los carga Eva. «Descalificado» y «Seguimientos» no son pérdidas confirmadas.
- Las tasas del VSL con más de un video se informan como cota inferior y superior (MaKo no cruza personas entre videos).
- **El repositorio es público.** No commitear `salidas/`, `entradas/`, `clasificacion_negocio.json`, `tests/privado/` ni ninguna cifra del negocio, ID de campaña o nombre de campaña.

## 7. Si algo falla

- Pruebas en falla → no correr, informar.
- 401 → acceso incompleto; no inventar números.
- Extracción `parcial` → entregar igual, con la lista de lo que falta, rotulada como parcial.
- Controles en REVISAR → entregar con la advertencia al principio.
- Archivos faltantes en `manifest.archivos_faltantes` → informar cuáles.
