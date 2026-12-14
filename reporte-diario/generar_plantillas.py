#!/usr/bin/env python3
"""Genera las plantillas para Eva y Joan a partir del esquema de `mako_ingesta.py` (única fuente de verdad):

  plantillas/<persona>/<archivo>.csv            solo encabezados: es el archivo que se completa y se deja en entradas/<persona>/
  plantillas/<persona>/ejemplos/<archivo>.csv   ejemplo FICTICIO (no son datos del negocio) que pasa la validación
  plantillas/<persona>/LEEME.md                 guía de una página: columnas, tipos, valores permitidos, formato de fechas, moneda y reglas

Uso: python3 generar_plantillas.py
"""
import csv
import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import mako_ingesta as ING  # noqa: E402

# Ejemplos FICTICIOS (identificadores «EJ-…», montos redondos). No representan ningún cliente ni venta real.
# Los ejemplos de un mismo archivo se relacionan entre sí (mismos IDs) para que se vea la cadena lead → oportunidad → cliente → contrato → pago → costo.
EJEMPLOS = {
    "eva/contratos": [
        {"contrato_id": "EJ-CTR-001", "cliente_id": "EJ-CLI-001", "oportunidad_id": "EJ-OPO-001", "fecha_contrato": "2026-01-15", "tipo": "inicial",
         "monto_contratado": "2000", "moneda": "USD", "descuento": "0", "duracion_meses": "3", "recurrente": "no", "oferta": "EJ-Oferta captación 3 meses",
         "modalidad": "cuotas", "vigencia_desde": "2026-01-15", "vigencia_hasta": "2026-04-15", "estado_contrato": "vigente", "frecuencia_recurrente": "", "importe_recurrente": ""},
        {"contrato_id": "EJ-CTR-002", "cliente_id": "EJ-CLI-001", "oportunidad_id": "", "fecha_contrato": "2026-04-20", "tipo": "renovacion",
         "monto_contratado": "1500", "moneda": "USD", "descuento": "100", "duracion_meses": "3", "recurrente": "no", "oferta": "EJ-Oferta renovación",
         "modalidad": "pago_unico", "vigencia_desde": "2026-04-20", "vigencia_hasta": "2026-07-20", "estado_contrato": "vigente", "frecuencia_recurrente": "", "importe_recurrente": ""},
        {"contrato_id": "EJ-CTR-003", "cliente_id": "EJ-CLI-002", "oportunidad_id": "EJ-OPO-002", "fecha_contrato": "2026-02-01", "tipo": "inicial",
         "monto_contratado": "600", "moneda": "USD", "descuento": "0", "duracion_meses": "", "recurrente": "si", "oferta": "EJ-Oferta mantenimiento mensual",
         "modalidad": "recurrente", "vigencia_desde": "2026-02-01", "vigencia_hasta": "", "estado_contrato": "vigente", "frecuencia_recurrente": "mensual", "importe_recurrente": "200"}],
    "eva/cuotas": [
        {"cuota_id": "EJ-CUO-001", "contrato_id": "EJ-CTR-001", "numero_cuota": "1", "fecha_vencimiento": "2026-01-15", "monto_programado": "1000", "moneda": "USD"},
        {"cuota_id": "EJ-CUO-002", "contrato_id": "EJ-CTR-001", "numero_cuota": "2", "fecha_vencimiento": "2026-02-15", "monto_programado": "1000", "moneda": "USD"}],
    "eva/pagos": [
        {"pago_id": "EJ-PAG-001", "contrato_id": "EJ-CTR-001", "fecha_vencimiento": "2026-01-15", "fecha_pago": "2026-01-15", "monto": "1000", "moneda": "USD",
         "tipo": "primer_pago", "estado": "pagado", "reembolso_monto": "", "cuota_id": "EJ-CUO-001", "pago_parcial": "no", "medio_pago": "transferencia",
         "referencia_transaccion": "EJ-TRX-0001", "comision": "20", "monto_neto": "980", "fecha_reembolso": ""},
        {"pago_id": "EJ-PAG-002", "contrato_id": "EJ-CTR-001", "fecha_vencimiento": "2026-02-15", "fecha_pago": "2026-02-15", "monto": "400", "moneda": "USD",
         "tipo": "cuota", "estado": "pagado", "reembolso_monto": "", "cuota_id": "EJ-CUO-002", "pago_parcial": "si", "medio_pago": "tarjeta",
         "referencia_transaccion": "EJ-TRX-0002", "comision": "12", "monto_neto": "388", "fecha_reembolso": ""},
        {"pago_id": "EJ-PAG-003", "contrato_id": "EJ-CTR-003", "fecha_vencimiento": "2026-02-01", "fecha_pago": "2026-02-01", "monto": "200", "moneda": "USD",
         "tipo": "mantenimiento", "estado": "reembolsado", "reembolso_monto": "200", "cuota_id": "", "pago_parcial": "no", "medio_pago": "plataforma",
         "referencia_transaccion": "EJ-TRX-0003", "comision": "6", "monto_neto": "194", "fecha_reembolso": "2026-02-05"}],
    "eva/costos": [
        {"costo_id": "EJ-COS-001", "fecha": "2026-01-31", "categoria": "publicidad", "monto": "800", "moneda": "USD", "cliente_id": "", "contrato_id": "", "nota": "ejemplo: inversión de enero",
         "subcategoria": "meta_ads", "periodo_desde": "2026-01-01", "periodo_hasta": "2026-01-31", "origen": "eva", "id_origen": "EJ-FAC-001"},
        {"costo_id": "EJ-COS-002", "fecha": "2026-01-31", "categoria": "directo", "monto": "300", "moneda": "USD", "cliente_id": "EJ-CLI-001", "contrato_id": "EJ-CTR-001",
         "nota": "ejemplo: edición", "subcategoria": "edicion_video", "periodo_desde": "2026-01-15", "periodo_hasta": "2026-02-14", "origen": "eva", "id_origen": "EJ-FAC-002"},
        {"costo_id": "EJ-COS-003", "fecha": "2026-01-31", "categoria": "fijo", "monto": "150", "moneda": "USD", "cliente_id": "", "contrato_id": "", "nota": "ejemplo: herramientas",
         "subcategoria": "software", "periodo_desde": "2026-01-01", "periodo_hasta": "2026-01-31", "origen": "eva", "id_origen": "EJ-FAC-003"}],
    "eva/tipos_cambio": [
        {"fecha": "2026-01-15", "moneda": "ARS", "a_usd": "0.001", "fuente": "ejemplo: cotización que use Eva"}],
    "joan/canales": [
        {"fecha": "2026-01-15", "canal": "outbound", "responsable": "EJ-Persona", "contactados": "40", "respuestas": "8", "respuestas_positivas": "3",
         "conversaciones_calificadas": "2", "agendas": "1", "asistencias": "1", "ofertas": "1", "cierres": "0", "pagos": "0", "costo": "50", "moneda": "USD"},
        {"fecha": "2026-01-15", "canal": "referido", "responsable": "EJ-Persona", "contactados": "5", "respuestas": "", "respuestas_positivas": "", "conversaciones_calificadas": "",
         "agendas": "", "asistencias": "", "ofertas": "", "cierres": "", "pagos": "", "costo": "", "moneda": ""}],
    "joan/resultados_clientes": [
        {"cliente_id": "EJ-CLI-001", "desde": "2026-01-01", "hasta": "2026-01-31", "inversion_publicitaria": "600", "moneda": "USD", "consultas": "50",
         "propietarios_calificados": "12", "no_calificados": "30", "pendientes": "8", "compradores": "10", "contactados": "42", "tiempo_respuesta_horas": "2.5",
         "tasaciones": "4", "captaciones": "2", "exclusivas": "1", "ventas_verificadas": "0", "cumple_compromiso": "desconocido"}],
    "joan/entregables": [
        {"cliente_id": "EJ-CLI-001", "servicio": "campañas", "inicio_contrato": "2026-01-15", "inicio_operativo": "2026-01-25", "fin_esperado": "2026-04-15",
         "responsable": "EJ-Persona", "estado": "operaciones", "pago_estado": "al día", "formulario": "si", "contrato_firmado": "si", "guiones": "si",
         "material_bruto": "si", "edicion": "no", "campana_activada": "si", "primer_lead_calificado": "2026-02-02", "horas_trabajo": "30", "costos_directos": "300",
         "moneda": "USD", "bloqueos": "", "pendientes": "ejemplo: falta edición"}],
    "joan/renovaciones": [
        {"cliente_id": "EJ-CLI-001", "tipo_contrato": "plazo_fijo", "fecha_inicio": "2026-01-15", "fecha_fin": "2026-04-15", "elegible_renovacion": "si",
         "renovacion_presentada": "si", "renovacion_aceptada": "si", "renovacion_cobrada": "si", "mrr": "", "moneda": "", "motivo_cancelacion": "", "pausa_estacional": "no",
         "contrato_id": "EJ-CTR-001", "renovacion_contrato_id": "EJ-CTR-002", "fecha_presentacion": "2026-04-05", "fecha_aceptacion": "2026-04-12", "fecha_pago": "2026-04-20",
         "vigencia_desde": "2026-04-20", "vigencia_hasta": "2026-07-20"}],
    "joan/mapa_identificadores": [
        {"lead_id": "EJ-LEAD-001", "oportunidad_id": "EJ-OPO-001", "cliente_id": "EJ-CLI-001", "contrato_id": "EJ-CTR-001", "propietario_efectivo": "EJ-Persona",
         "vigente_desde": "2026-01-02", "vigente_hasta": "", "fuente_mapeo": "ejemplo: CRM"},
        {"lead_id": "EJ-LEAD-002", "oportunidad_id": "EJ-OPO-002", "cliente_id": "EJ-CLI-002", "contrato_id": "EJ-CTR-003", "propietario_efectivo": "EJ-Persona-2",
         "vigente_desde": "2026-01-10", "vigente_hasta": "", "fuente_mapeo": "ejemplo: CRM"},
        {"lead_id": "EJ-LEAD-003", "oportunidad_id": "EJ-OPO-003", "cliente_id": "", "contrato_id": "", "propietario_efectivo": "EJ-Persona",
         "vigente_desde": "2026-01-20", "vigente_hasta": "", "fuente_mapeo": "ejemplo: oportunidad abierta, todavía sin cliente ni contrato"}],
    "joan/oportunidades": [
        {"oportunidad_id": "EJ-OPO-001", "lead_id": "EJ-LEAD-001", "propietario_efectivo": "EJ-Persona", "canal": "anuncio", "fecha_alta": "2026-01-02", "fecha_agenda": "2026-01-08",
         "asistencia": "asistio", "calificacion": "si", "oferta_presentada": "si", "fecha_oferta": "2026-01-08", "oferta_monto": "2000", "oferta_moneda": "USD",
         "condiciones_pago": "50% al firmar, 50% a 30 días", "aceptacion": "aceptada", "objecion": "precio", "estado": "ganada", "motivo_perdida": "",
         "fecha_ultimo_seguimiento": "2026-01-14", "proxima_accion": "", "fecha_proxima_accion": ""},
        {"oportunidad_id": "EJ-OPO-002", "lead_id": "EJ-LEAD-002", "propietario_efectivo": "EJ-Persona-2", "canal": "outbound", "fecha_alta": "2026-01-10", "fecha_agenda": "2026-01-15",
         "asistencia": "no_vino", "calificacion": "pendiente", "oferta_presentada": "no", "fecha_oferta": "", "oferta_monto": "", "oferta_moneda": "",
         "condiciones_pago": "", "aceptacion": "sin_oferta", "objecion": "", "estado": "perdida", "motivo_perdida": "ejemplo: no volvió a responder",
         "fecha_ultimo_seguimiento": "2026-01-22", "proxima_accion": "", "fecha_proxima_accion": ""},
        {"oportunidad_id": "EJ-OPO-003", "lead_id": "EJ-LEAD-003", "propietario_efectivo": "EJ-Persona", "canal": "referido", "fecha_alta": "2026-01-20", "fecha_agenda": "2026-01-27",
         "asistencia": "aun_no_ocurrio", "calificacion": "pendiente", "oferta_presentada": "no", "fecha_oferta": "", "oferta_monto": "", "oferta_moneda": "",
         "condiciones_pago": "", "aceptacion": "sin_oferta", "objecion": "", "estado": "abierta", "motivo_perdida": "",
         "fecha_ultimo_seguimiento": "2026-01-21", "proxima_accion": "confirmar reunión", "fecha_proxima_accion": "2026-01-26"}],
    "joan/seguimientos": [
        {"seguimiento_id": "EJ-SEG-001", "oportunidad_id": "EJ-OPO-001", "fecha": "2026-01-14", "tipo": "llamada", "responsable": "EJ-Persona",
         "resultado": "ejemplo: acepta condiciones", "proxima_accion": "enviar contrato", "fecha_proxima_accion": "2026-01-15"},
        {"seguimiento_id": "EJ-SEG-002", "oportunidad_id": "EJ-OPO-003", "fecha": "2026-01-21", "tipo": "mensaje", "responsable": "EJ-Persona",
         "resultado": "ejemplo: confirma interés", "proxima_accion": "confirmar reunión", "fecha_proxima_accion": "2026-01-26"}],
    "joan/precall": [
        {"precall_id": "EJ-PRE-001", "oportunidad_id": "EJ-OPO-001", "fecha_precall": "2026-01-07", "realizado": "si", "responsable": "EJ-Persona", "resultado": "apto",
         "motivo": "", "fecha_r1_programada": "2026-01-08"},
        {"precall_id": "EJ-PRE-002", "oportunidad_id": "EJ-OPO-002", "fecha_precall": "", "realizado": "no", "responsable": "EJ-Persona-2", "resultado": "sin_respuesta",
         "motivo": "ejemplo: no atendió", "fecha_r1_programada": "2026-01-15"}],
    "joan/hitos_entrega": [
        {"cliente_id": "EJ-CLI-001", "contrato_id": "EJ-CTR-001", "hito": "contrato_firmado", "fecha_planificada": "2026-01-16", "fecha_real": "2026-01-15",
         "estado": "hecho", "responsable": "EJ-Persona", "bloqueo": ""},
        {"cliente_id": "EJ-CLI-001", "contrato_id": "EJ-CTR-001", "hito": "edicion", "fecha_planificada": "2026-01-30", "fecha_real": "",
         "estado": "bloqueado", "responsable": "EJ-Persona", "bloqueo": "ejemplo: falta material bruto"},
        {"cliente_id": "EJ-CLI-001", "contrato_id": "EJ-CTR-001", "hito": "campana_activada", "fecha_planificada": "2026-01-25", "fecha_real": "2026-01-27",
         "estado": "hecho", "responsable": "EJ-Persona", "bloqueo": ""}],
}

AYUDA = {
    "contrato_id": "ID único del contrato (el que use Eva). En renovaciones y hitos enlaza con el contrato.", "cliente_id": "ID estable del cliente, el mismo en todos los archivos (no el nombre).",
    "oportunidad_id": "ID de la oportunidad (única). Es el que une MaKo, Joan y Eva.", "fecha_contrato": "Día de firma/aceptación.", "tipo": "Ver valores permitidos.",
    "monto_contratado": "Monto total del contrato en su moneda original (sin descontar).", "moneda": "Código de 3 letras (USD, ARS…). Nunca se suman monedas distintas.",
    "descuento": "Monto del descuento en la misma moneda.", "duracion_meses": "Entero.", "recurrente": "si/no. Un plazo fijo NO es recurrente.",
    "oferta": "Nombre de la oferta vendida (texto corto).", "modalidad": "Cómo se cobra: pago único, en cuotas, recurrente o mixto.",
    "vigencia_desde": "Inicio de la vigencia del contrato / renovación.", "vigencia_hasta": "Fin de la vigencia (vacío si no tiene fin).",
    "estado_contrato": "Situación contractual a hoy.", "frecuencia_recurrente": "Solo si es recurrente.", "importe_recurrente": "Importe de cada cobro recurrente (moneda del contrato).",
    "cuota_id": "ID único de la cuota programada. En `pagos.csv`, la cuota a la que se aplica el pago (permite varios pagos parciales por cuota).",
    "numero_cuota": "1, 2, 3… dentro del contrato.", "monto_programado": "Lo que debería cobrarse en esa cuota.",
    "pago_id": "ID único del pago/cuota.", "fecha_vencimiento": "Día en que vence la cuota.", "fecha_pago": "Día en que se cobró (vacío si está pendiente).",
    "monto": "En `pagos.csv`: monto **bruto** cobrado al cliente. En `costos.csv`: monto del costo.", "estado": "Ver valores permitidos.", "reembolso_monto": "Monto devuelto, si lo hubo.",
    "pago_parcial": "si = cobró menos que el monto programado de la cuota; el resto queda como saldo de la cuota.", "medio_pago": "Cómo entró el dinero.",
    "referencia_transaccion": "ID de la transacción en el banco/plataforma. Único: si se repite, la fila repetida se descarta (evita contar dos veces el mismo cobro).",
    "comision": "Comisión de la plataforma/banco descontada (misma moneda).", "monto_neto": "Bruto − comisión. Si se cargan los tres, el reporte verifica que cierren.",
    "fecha_reembolso": "Día en que se devolvió el dinero.",
    "costo_id": "ID único del costo.", "fecha": "Día del movimiento.", "categoria": "Ver valores permitidos. Las transferencias a socios NO son costo.",
    "subcategoria": "Detalle libre dentro de la categoría (por ejemplo `meta_ads`, `edicion_video`, `software`).",
    "periodo_desde": "Período al que se IMPUTA el costo (puede diferir de la fecha de pago). Si se completan ambos, el costo se prorratea por días.", "periodo_hasta": "Fin del período de imputación.",
    "origen": "Quién registró el gasto: eva, joan, meta u otro. Sirve para no duplicar (ver «Conciliación»).",
    "id_origen": "ID del gasto en su sistema de origen (factura, ID de campaña de Meta, planilla). Dos filas con igual origen + id_origen son el mismo gasto.",
    "nota": "Texto libre breve.", "a_usd": "Cuántos USD vale 1 unidad de la moneda ese día (solo si se quiere convertir).", "fuente": "De dónde sale la cotización.",
    "canal": "Ver valores permitidos.", "responsable": "Persona que lo gestiona (no datos de contacto de prospectos).",
    "contactados": "Entero acumulado del día.", "costo": "Costo del canal ese día, en `moneda`.",
    "desde": "Inicio del período.", "hasta": "Fin del período (inclusive).", "servicio": "Texto breve del servicio.",
    "renovacion_contrato_id": "`contrato_id` del contrato nuevo que nace de la renovación.", "fecha_presentacion": "Día en que se presentó la renovación.",
    "fecha_aceptacion": "Día en que el cliente aceptó.", "lead_id": "ID del lead en MaKo.", "propietario_efectivo": "Persona que realmente lleva la oportunidad hoy (no el que figura por defecto).",
    "vigente_desde": "Desde cuándo rige esta asignación.", "vigente_hasta": "Hasta cuándo (vacío = sigue vigente).", "fuente_mapeo": "De dónde sale el cruce de IDs.",
    "fecha_alta": "Día en que el lead entró.", "fecha_agenda": "Día de la reunión agendada (R1).", "asistencia": "Si asistió a la reunión.",
    "calificacion": "Marca de calificación individual (sí/no/pendiente); es distinta de la etapa.", "oferta_presentada": "Si se presentó una oferta.", "fecha_oferta": "Día de la oferta.",
    "oferta_monto": "Monto ofrecido.", "oferta_moneda": "Moneda de la oferta.", "condiciones_pago": "Texto corto con las condiciones de pago ofrecidas.",
    "aceptacion": "Respuesta a la oferta.", "objecion": "Objeción principal (texto corto, sin datos personales).", "motivo_perdida": "Solo si el estado es «perdida». La etapa «Descalificado» o «Seguimientos» NO es una pérdida hasta que se confirme acá.",
    "fecha_ultimo_seguimiento": "Último contacto de seguimiento.", "proxima_accion": "Qué se hará (texto corto).", "fecha_proxima_accion": "Para cuándo.",
    "seguimiento_id": "ID único del seguimiento.", "resultado": "Resultado en pocas palabras (sin transcribir conversaciones).",
    "precall_id": "ID único del pre-call.", "realizado": "Si el pre-call se hizo.", "fecha_precall": "Día del pre-call.", "motivo": "Motivo si no fue apto / no se hizo.",
    "fecha_r1_programada": "Día de la reunión R1 que se programó.", "hito": "Qué paso de la entrega.", "fecha_planificada": "Cuándo debía estar hecho.",
    "fecha_real": "Cuándo se hizo de verdad (vacío si no se hizo).", "bloqueo": "Qué lo frena (obligatorio si está bloqueado).",
}

DECLARACION_EJEMPLO = {"costos_completos": True, "cubre_desde": "2026-01-01", "cubre_hasta": "2026-03-31",
                       "categorias_completas": list(ING.CATEGORIAS_COSTO_REQUERIDAS), "fuentes": ["ejemplo: extracto bancario", "ejemplo: facturas de proveedores"]}

REGLAS = {"eva": ["bruto − comisión = neto", "el reembolso no supera lo cobrado y lleva fecha de reembolso", "los pagos y cuotas apuntan a contratos que existen",
                  "lo cobrado en una cuota no supera lo programado", "un contrato recurrente tiene frecuencia e importe recurrente", "la vigencia termina después de empezar"],
          "joan": ["una oferta aceptada tiene oferta presentada", "una oportunidad perdida tiene motivo de pérdida y una abierta tiene próxima acción con fecha",
                   "los seguimientos y pre-calls apuntan a oportunidades que existen", "un hito hecho tiene fecha real y uno bloqueado explica el bloqueo",
                   "en una renovación: presentación ≤ aceptación ≤ pago", "un lead u oportunidad no se asigna a dos propietarios con la misma vigencia"]}

PERSONAS = {"eva": ("Eva", "finanzas: contratos, pagos reales, costos y tipos de cambio"),
            "joan": ("Joan", "oportunidades individuales, seguimientos, pre-call, mapa de identificadores, hitos de entrega, renovaciones y canales fuera de MaKo")}


def _tipo_txt(t):
    return {"str": "texto", "int": "entero", "num": "número (punto o coma decimal; sin separador de miles)", "fecha": "fecha AAAA-MM-DD"}.get(t) if isinstance(t, str) else "uno de: " + " · ".join(t)


def escribir(destino=None):
    destino = Path(destino or AQUI / "plantillas")
    ING.plantillas(destino)
    for nombre, esq in ING.ESQUEMAS.items():
        carpeta, archivo = nombre.split("/")
        (destino / carpeta / "ejemplos").mkdir(parents=True, exist_ok=True)
        cols = [c for c, _, _ in esq]
        with open(destino / carpeta / "ejemplos" / f"{archivo}.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(EJEMPLOS[nombre])
    (destino / "eva" / "ejemplos" / "declaracion.json").write_text(json.dumps(DECLARACION_EJEMPLO, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for p, (nom, desc) in PERSONAS.items():
        L = [f"# Plantillas para {nom} — {desc}", "",
             "Cómo se usa: copiá el CSV de esta carpeta (solo encabezados), completalo y dejalo con el **mismo nombre** en `reporte-diario/entradas/" + p + "/`. "
             "La carpeta `entradas/` no se sube a git. El reporte diario lo lee solo; si una fila tiene un error, **esa fila se descarta y se informa** (nada se corrige en silencio).", "",
             "Reglas generales (valen para todos los archivos):", "",
             "- **Codificación:** CSV UTF-8, con coma como separador y los encabezados exactos de la plantilla. También sirve JSON con la misma estructura (lista de objetos).",
             "- **Fechas:** `AAAA-MM-DD` (por ejemplo `2026-01-15`). Sin horas.",
             "- **Moneda:** código de 3 letras en la columna `moneda`; cada fila en su moneda original. El reporte nunca suma monedas distintas ni convierte sin una tabla de tipos de cambio.",
             "- **Números:** sin símbolo de moneda ni separador de miles (`1500` o `1500.50`).",
             "- **Identificadores:** `cliente_id` es el mismo en todos los archivos y NO es el nombre. `oportunidad_id` es el ID del lead en MaKo (cuando existe). "
             "Cadena: cliente → oportunidad → contrato → pago → costo.",
             "- **Vacío ≠ cero:** una celda vacía significa «no sé / no aplica» y el reporte lo muestra como «sin dato»; un 0 es un cero real.",
             "- **Privacidad:** no cargar nombres, teléfonos ni emails de prospectos.",
             "- **Ejemplos ficticios:** la carpeta `ejemplos/` muestra cómo se ve cada archivo con datos inventados (`EJ-…`); no los copies a `entradas/`.", ""]
        if p == "eva":
            L += ["## Declaración de completitud de costos (`declaracion.json`)", "",
                  "Sin esta declaración **no se calcula** CAC completo, margen de contribución ni utilidad neta (figuran como «no calculables» con el motivo). "
                  "Una declaración genérica (`{\"costos_completos\": true}`) **no alcanza**: tiene que decir qué período cubre, qué categorías están completas y de qué fuentes salen. "
                  "El reporte la evalúa ventana por ventana: si la ventana (28 días, mes) no está dentro del período declarado, esa ventana queda sin utilidad neta.", "",
                  "```json", json.dumps(DECLARACION_EJEMPLO, ensure_ascii=False, indent=2), "```", "",
                  "Categorías que deben figurar como completas: " + ", ".join(f"`{c}`" for c in ING.CATEGORIAS_COSTO_REQUERIDAS) + ".", "",
                  "## Conciliación Meta · Eva · Joan (para no duplicar costos)", "",
                  "1. **Publicidad:** una sola fuente. La inversión que recupera la API de Meta (solo campañas de CI) es la base. **Tu carga de `publicidad` la reemplaza solo si en `declaracion.json` declarás la publicidad completa para el período** "
                  "(`costos_completos`, `cubre_desde`/`cubre_hasta`, `publicidad` en `categorias_completas` y `fuentes`). Si cargás solo algunas filas sin esa declaración, se muestran como contraste («carga parcial no usada») y NO sustituyen ni se suman a Meta. "
                  "Nunca se suma Meta + Eva. Una fila tuya con `origen` = `meta` es el mismo gasto que informa la API: va una vez. Dos filas con el mismo `origen` e `id_origen` cuentan una sola vez.",
                  "2. **Costos directos por cliente:** si cargás filas `directo` para un cliente, esa es la fuente y el `costos_directos` que cargue Joan en `entregables.csv` queda como contraste. "
                  "Si no cargaste nada para ese cliente y Joan sí, se usa el de Joan una sola vez (rotulado «fuente Joan»).",
                  "3. **Mismo gasto, dos filas:** dos filas con igual `origen` + `id_origen` (o igual `costo_id`) son el mismo gasto: se conserva la primera y se informa la repetida.",
                  "4. **Cobros:** `referencia_transaccion` repetida = mismo cobro: se conserva el primero. Un pago parcial se carga como un pago con `pago_parcial` = `si` y el mismo `cuota_id`; "
                  "el saldo de la cuota es `monto_programado` − lo cobrado. Si cargás `cuotas.csv`, las filas `pendiente` de `pagos.csv` que tengan `cuota_id` NO se vuelven a sumar.",
                  "5. **Imputación:** un costo con `periodo_desde` y `periodo_hasta` se reparte por días entre las ventanas que toque; sin período se asigna a la fecha del movimiento.", ""]
        else:
            L += ["## Cómo se relacionan los archivos", "",
                  "`mapa_identificadores.csv` es el único lugar donde se cruzan **lead → oportunidad → cliente → contrato** y quién es el **propietario efectivo**. "
                  "`oportunidades.csv`, `seguimientos.csv` y `precall.csv` se enlazan por `oportunidad_id`; `hitos_entrega.csv`, `entregables.csv` y `renovaciones.csv` por `cliente_id` / `contrato_id`.", "",
                  "**Resultados individuales vs agregados (no se mezclan):** `canales.csv` es un conteo diario agregado (outbound, referidos, orgánico). `oportunidades.csv` es el resultado individual. "
                  "Para las etapas desde la agenda en adelante, si hay oportunidades individuales de ese canal manda el CRM y el agregado se muestra aparte como contraste: **nunca se suman**. "
                  "Por eso, en `canales.csv` completá de forma confiable solo hasta `conversaciones_calificadas`; las demás etapas déjalas vacías si ya las cargás en `oportunidades.csv`.", "",
                  "**Etapa ≠ calificación ≠ pérdida:** una oportunidad en la etapa «Descalificado» o «Seguimientos» de MaKo no es una pérdida. Solo cuenta como perdida si acá figura `estado` = `perdida` con su `motivo_perdida`.", "",
                  "**Hitos de entrega:** cada fila es un hito con fecha **planificada** y fecha **real** (no un sí/no). El atraso se calcula solo: real − planificada, o hoy − planificada si sigue sin hacerse.", "",
                  "**Renovaciones:** cada renovación lleva `contrato_id` (el que vence), `renovacion_contrato_id` (el nuevo) y las fechas de presentación, aceptación, pago y vigencia.", ""]
        L += ["## Reglas de validación", "",
              "- Una fila con un campo obligatorio vacío, una fecha mal escrita o un valor fuera de la lista **se descarta y se informa** con su número de línea.",
              "- Un identificador que tiene que ser único (" + ", ".join(f"`{c}`" for n_, cs in ING.IDS_UNICOS.items() if n_.startswith(p + "/") for c in cs) + ") y se repite: se conserva la primera aparición y se informa la repetida.",
              "- Controles entre campos y archivos (se informan, no se corrigen): " + "; ".join(REGLAS[p]) + ".", "",
              "## Cómo cargar", "",
              f"1. Copiá cada CSV de esta carpeta a `reporte-diario/entradas/{p}/` (sin cambiar el nombre ni el orden de las columnas).",
              "2. Completá una fila por registro. Vacío = «sin dato»; no escribas 0 si no lo sabés.",
              "3. Cuando agregues filas nuevas, **no borres las anteriores**: el archivo es el historial completo y se vuelve a leer entero cada día.",
              "4. Corré el reporte (o esperá al de las 07:00): en la sección «Datos cargados por Eva y por Joan» figura qué archivos se leyeron, cuántas filas entraron y cuáles se descartaron.", ""]
        for nombre, esq in ING.ESQUEMAS.items():
            if not nombre.startswith(p + "/"):
                continue
            archivo = nombre.split("/")[1]
            L += [f"## `{archivo}.csv`", "", "| Columna | ¿Obligatoria? | Tipo / valores permitidos | Qué va |", "|---|---|---|---|"]
            for col, tipo, req in esq:
                L.append(f"| `{col}` | {'sí' if req else 'no'} | {_tipo_txt(tipo)} | {AYUDA.get(col, '')} |")
            L += ["", "Ejemplo ficticio:", "", "```csv"]
            ej = destino / p / "ejemplos" / f"{archivo}.csv"
            L += ej.read_text(encoding="utf-8").strip().split("\n")
            L += ["```", ""]
        (destino / p / "LEEME.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    escribir()
    print("Plantillas escritas en", AQUI / "plantillas")
