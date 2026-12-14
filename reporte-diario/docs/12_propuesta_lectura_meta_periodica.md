# Propuesta: recuperar periódicamente estado, presupuesto, optimización, segmentación y eventos de Meta (solo lectura)

**Estado: PROPUESTA. No se ejecutó nada y no se ejecuta sin la autorización expresa de JuanFran.** Se mantiene la versión actual del extractor; esto se agregaría como un módulo opcional, apagado por defecto, sin tocar nada de lo existente.

## 1. Costo monetario

- **MaKo no declara ningún precio** para estas 9 operaciones: su clase es «externo» (consulta Meta en el momento) y el permiso que piden es `ads=read` (lectura). Ni el OpenAPI ni la documentación de cada operación informan un cobro por llamada, y no hay una operación gratuita de MaKo que muestre un saldo o consumo de la clase «externo». **Por eso el costo en dinero no se puede confirmar desde los documentos disponibles**: hay que confirmarlo con MaKo o en las condiciones del plan antes de autorizar.
- Del lado de Meta, la lectura de estos datos consume **cuota de lectura de la API** de la cuenta (límite por tasa), no dinero; a este volumen (decenas de consultas) no se espera acercarse al límite.
- No se usa ninguna operación de clase `ia` ni `dinero`, ni se contrata ningún servicio.

## 2. Qué se recuperaría y con qué operación (todas GET, ninguna modifica nada)

| Dato | Operación | Consultas por vez |
|---|---|---|
| Estado de cuenta y campañas, presupuesto diario, objetivo | `ver_estado_meta` | 1 |
| Estado, presupuesto diario y fase de aprendizaje de **todos** los conjuntos | `listar_conjuntos_meta` | 1 |
| Estado efectivo de **todos** los anuncios y sus problemas de entrega | `listar_anuncios_meta` | 1 |
| Objetivo, CBO/ABO y optimización de cada campaña de CI | `ver_datos_campana_meta` | `N_CAMPAÑAS` |
| Meta de optimización de cada conjunto de CI | `ver_datos_conjunto_meta` | `N_CONJUNTOS` |
| Segmentación de cada conjunto de CI | `ver_publico_conjunto_meta` | `N_CONJUNTOS` |
| ID del píxel | `listar_pixeles_meta` | 1 |
| Eventos que recibió el píxel en 30 días | `listar_eventos_pixel_meta` | 1 |
| Qué mide cada conversión personalizada (¿las «agendas» son reservas?) | `listar_conversiones_meta` | 1 |

No se incluyen `probar_capi_meta`, `verificar_pagina_pixel`, `contar_eventos_prueba` ni `ver_diagnostico_landing`: aunque sean GET pueden disparar eventos o análisis (ver `docs/11`).

## 3. Frecuencia propuesta y cantidad de consultas

| Cuándo | Qué | Consultas |
|---|---|---|
| **Una vez, al autorizar** (línea de base) | las 9 operaciones, con `N_CAMPAÑAS` y `N_CONJUNTOS` = campañas y conjuntos de CI con gasto en 90 días | 6 + `N_CAMPAÑAS` + 2 × `N_CONJUNTOS` |
| **Diario** (dentro de la corrida de las 7:00) | estado, conjuntos y anuncios de la cuenta entera | **3** |
| **Semanal** (el lunes) | campaña, optimización y segmentación **solo de lo que tuvo gasto en los últimos 7 días**, más píxel, eventos y conversiones | 3 + `N_CAMPAÑAS_7d` + 2 × `N_CONJUNTOS_7d` |

Consumo mensual aproximado = 3 × 30 + 4,3 × (3 + `N_CAMPAÑAS_7d` + 2 × `N_CONJUNTOS_7d`) consultas, al ritmo normal del extractor (≈0,55 s cada una): unos minutos por mes en total. El reporte diario informa los `N` reales de cada día.

## 4. Cómo se guardaría (sin pisar nada)

- Una **foto diaria** `meta_estado-AAAA-MM-DD.json` por corrida (estado, presupuesto, optimización, segmentación, eventos), sin tokens ni datos personales, que entra al manifiesto y a la entrega como cualquier otro archivo.
- Se informan **cambios respecto de la foto anterior** (presupuesto, estado, segmentación, optimización): «cambió X de A a B entre el día 1 y el día 2». Que cambie algo no es un error ni una recomendación.
- Una lista de eventos vacía **no** prueba que falte el evento (MaKo avisa que la lectura devuelve vacío también cuando Meta no contesta): se informa como «sin dato».
- Los presupuestos y estados son los del momento de la lectura; no reconstruyen el pasado.

## 5. Condiciones para activarlo

1. Autorización expresa de JuanFran para exactamente las 9 operaciones de la sección 2.
2. Confirmación del costo con MaKo (sección 1).
3. Una corrida de línea de base supervisada; recién después, la lectura diaria y semanal.
4. Cualquier otra operación (en especial las 4 excluidas, `ia`, `dinero` o cualquier escritura) queda fuera de esta autorización.
