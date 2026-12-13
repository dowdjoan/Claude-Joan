#!/usr/bin/env python3
"""Genera las plantillas para Eva y Joan a partir del esquema de `mako_ingesta.py` (única fuente de verdad):

  plantillas/<persona>/<archivo>.csv            solo encabezados: es el archivo que se completa y se deja en entradas/<persona>/
  plantillas/<persona>/ejemplos/<archivo>.csv   ejemplo FICTICIO (no son datos del negocio) que pasa la validación
  plantillas/<persona>/LEEME.md                 guía de una página: columnas, tipos, valores permitidos, formato de fechas, moneda y reglas

Uso: python3 generar_plantillas.py
"""
import csv
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import mako_ingesta as ING  # noqa: E402

# Ejemplos FICTICIOS (identificadores «EJ-…», montos redondos). No representan ningún cliente ni venta real.
EJEMPLOS = {
    "eva/contratos": [
        {"contrato_id": "EJ-CTR-001", "cliente_id": "EJ-CLI-001", "oportunidad_id": "EJ-OPO-001", "fecha_contrato": "2026-01-15", "tipo": "inicial",
         "monto_contratado": "2000", "moneda": "USD", "descuento": "0", "duracion_meses": "3", "recurrente": "no"},
        {"contrato_id": "EJ-CTR-002", "cliente_id": "EJ-CLI-001", "oportunidad_id": "", "fecha_contrato": "2026-04-20", "tipo": "renovacion",
         "monto_contratado": "1500", "moneda": "USD", "descuento": "100", "duracion_meses": "3", "recurrente": "no"}],
    "eva/pagos": [
        {"pago_id": "EJ-PAG-001", "contrato_id": "EJ-CTR-001", "fecha_vencimiento": "2026-01-15", "fecha_pago": "2026-01-15", "monto": "1000", "moneda": "USD",
         "tipo": "primer_pago", "estado": "pagado", "reembolso_monto": ""},
        {"pago_id": "EJ-PAG-002", "contrato_id": "EJ-CTR-001", "fecha_vencimiento": "2026-02-15", "fecha_pago": "", "monto": "1000", "moneda": "USD",
         "tipo": "cuota", "estado": "pendiente", "reembolso_monto": ""}],
    "eva/costos": [
        {"costo_id": "EJ-COS-001", "fecha": "2026-01-31", "categoria": "publicidad", "monto": "800", "moneda": "USD", "cliente_id": "", "contrato_id": "", "nota": "ejemplo: inversión de enero"},
        {"costo_id": "EJ-COS-002", "fecha": "2026-01-31", "categoria": "directo", "monto": "300", "moneda": "USD", "cliente_id": "EJ-CLI-001", "contrato_id": "EJ-CTR-001", "nota": "ejemplo: edición"}],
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
         "renovacion_presentada": "si", "renovacion_aceptada": "no", "renovacion_cobrada": "no", "mrr": "", "moneda": "", "motivo_cancelacion": "", "pausa_estacional": "no"}],
}

AYUDA = {
    "contrato_id": "ID único del contrato (el que use Eva).", "cliente_id": "ID estable del cliente, el mismo en todos los archivos (no el nombre).",
    "oportunidad_id": "ID del lead/oportunidad en MaKo, si se conoce.", "fecha_contrato": "Día de firma/aceptación.", "tipo": "Ver valores permitidos.",
    "monto_contratado": "Monto total del contrato en su moneda original (sin descontar).", "moneda": "Código de 3 letras (USD, ARS…). Nunca se suman monedas distintas.",
    "descuento": "Monto del descuento en la misma moneda.", "duracion_meses": "Entero.", "recurrente": "si/no. Un plazo fijo NO es recurrente.",
    "pago_id": "ID único del pago/cuota.", "fecha_vencimiento": "Día en que vence la cuota.", "fecha_pago": "Día en que se cobró (vacío si está pendiente).",
    "monto": "Monto de la cuota o del costo.", "estado": "Ver valores permitidos.", "reembolso_monto": "Monto devuelto, si lo hubo.",
    "costo_id": "ID único del costo.", "fecha": "Día del movimiento.", "categoria": "Ver valores permitidos. Las transferencias a socios NO son costo.",
    "nota": "Texto libre breve.", "a_usd": "Cuántos USD vale 1 unidad de la moneda ese día (solo si se quiere convertir).", "fuente": "De dónde sale la cotización.",
    "canal": "Ver valores permitidos.", "responsable": "Persona que lo gestiona (no datos de contacto de prospectos).",
    "contactados": "Entero acumulado del día.", "costo": "Costo del canal ese día, en `moneda`.",
    "desde": "Inicio del período.", "hasta": "Fin del período (inclusive).", "servicio": "Texto breve del servicio.",
}

PERSONAS = {"eva": ("Eva", "finanzas: contratos, pagos reales, costos y tipos de cambio"),
            "joan": ("Joan", "canales fuera de MaKo, resultados y entrega de clientes, renovaciones")}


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
            L += ["- **`declaracion.json`** (opcional): `{\"costos_completos\": true}` solo si cargaste TODAS las categorías de costo del período. Sin esa declaración, CAC completo, margen y utilidad figuran como «no calculables».", ""]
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
