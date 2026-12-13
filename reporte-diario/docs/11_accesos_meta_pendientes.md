# Lectura en vivo de Meta: lista exacta para autorizar

**Nada de esto se ejecutó.** Son operaciones de MaKo de clase «externo» (consultan Meta en el momento) y requieren la autorización expresa de JuanFran. Ninguna modifica campañas, presupuestos, públicos, píxeles ni automatizaciones: son lecturas. Costo en dinero: no informado por MaKo (el OpenAPI no declara un precio para la clase «externo»); sí consumen cuota de lectura de la API de Meta de la cuenta.

`N_CAMPANAS` y `N_CONJUNTOS` = campañas y conjuntos de CI con gasto en los últimos 90 días; el reporte diario informa el número real.

## A. Lecturas puras (se piden)

| # | Operación | Método y ruta | Para qué | Consultas | Cierra el pendiente | Modifica algo |
|---|---|---|---|---|---|---|
| 1 | `ver_estado_meta` | GET `/api/v1/ads/estado` | Estado operativo de la cuenta y de cada campaña (activa/pausada/en revisión), objetivo y presupuesto diario | 1 | Estado de publicación y presupuestos actuales | no |
| 2 | `listar_conjuntos_meta` | GET `/api/v1/ads/conjuntos` | Estado, presupuesto diario y fase de aprendizaje de cada conjunto (una sola llamada para toda la cuenta) | 1 | Estado y presupuestos | no |
| 3 | `listar_anuncios_meta` | GET `/api/v1/ads/anuncios` | Estado efectivo de cada anuncio y problemas de entrega (una sola llamada para toda la cuenta) | 1 | Estado de publicación de anuncios | no |
| 4 | `ver_datos_campana_meta` | GET `/api/v1/ads/campanas/{campaignId}` | Objetivo, CBO/ABO y optimización real de cada campaña de CI | N_CAMPANAS | Presupuestos y objetivo de optimización | no |
| 5 | `ver_datos_conjunto_meta` | GET `/api/v1/ads/conjuntos/{adsetId}` | Meta de optimización de cada conjunto de CI | N_CONJUNTOS | Optimización por conjunto | no |
| 6 | `ver_publico_conjunto_meta` | GET `/api/v1/ads/conjuntos/{adsetId}/segmentacion` | Segmentación completa de cada conjunto de CI (lugares, edades, intereses, públicos) | N_CONJUNTOS | Segmentación | no |
| 7 | `listar_pixeles_meta` | GET `/api/v1/ads/pixeles` | Obtener el ID del píxel para poder consultar sus eventos | 1 | Prerrequisito de la lectura de eventos | no |
| 8 | `listar_eventos_pixel_meta` | GET `/api/v1/ads/pixeles/{pixel}/eventos` | Qué eventos recibió el píxel en 30 días (PageView, Lead, Schedule…) | 1 | Eventos Schedule / QualifiedLead en Meta | no |
| 9 | `listar_conversiones_meta` | GET `/api/v1/ads/conversiones` | Conversiones personalizadas y la regla de cada una (¿las «agendas» de Meta son reservas reales?) | 1 | Qué mide realmente el evento AGENDA | no |

Total de consultas = 6 fijas + N_CAMPANAS + 2 × N_CONJUNTOS. Se ejecutan una sola vez por autorización (no a diario) y al ritmo normal del extractor (≈0,55 s por consulta).

## B. Operaciones que pueden disparar eventos o enviar algo (NO se piden y NO se llaman, aunque sean GET)

| Operación | Método y ruta | Por qué no |
|---|---|---|
| `probar_capi_meta` | GET `/api/v1/integraciones/meta/prueba-capi` | ENVÍA un evento de prueba al píxel de Meta (efecto externo) |
| `verificar_pagina_pixel` | GET `/api/v1/landing/pixel/verificacion` | Verifica una página con el píxel; regla del proyecto: no se llama porque puede registrar actividad |
| `contar_eventos_prueba` | GET `/api/v1/landing/pixel/pruebas/{prueba}/eventos` | Cuenta eventos de una prueba del píxel; solo tiene sentido después de disparar una prueba |
| `ver_diagnostico_landing` | GET `/api/v1/landing/landings/diagnostico` | Diagnóstico de una landing: clase «gratis», pero lo excluyen las reglas del proyecto por si dispara un análisis de la página en el momento |

## C. Fuera de alcance siempre

Cualquier operación de clase `ia` o `dinero`, todo lo que empiece con `proponer_`, y toda escritura. WhatsApp no se consulta.

