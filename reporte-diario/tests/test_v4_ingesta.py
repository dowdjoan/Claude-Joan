"""Pruebas de la ingesta de Eva y Joan con datos sintéticos (no hay datos reales)."""
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
import mako_ingesta as I  # noqa: E402

HOY = date(2026, 6, 15)
D0, H0 = date(2026, 6, 1), date(2026, 6, 30)


def contrato(i, f, monto, m="USD", tipo="inicial"):
    return {"contrato_id": f"c{i}", "cliente_id": f"cl{i}", "oportunidad_id": None, "fecha_contrato": f, "tipo": tipo, "monto_contratado": monto,
            "moneda": m, "descuento": None, "duracion_meses": None, "recurrente": None}


def pago(i, venc, monto, estado, pagado=None, tipo="cuota", m="USD", reemb=None):
    return {"pago_id": f"p{i}", "contrato_id": "c1", "fecha_vencimiento": venc, "fecha_pago": pagado, "monto": monto, "moneda": m, "tipo": tipo,
            "estado": estado, "reembolso_monto": reemb}


def costo(i, f, cat, monto, m="USD"):
    return {"costo_id": f"k{i}", "fecha": f, "categoria": cat, "monto": monto, "moneda": m, "cliente_id": None, "contrato_id": None, "nota": None}


class TestValidacion(unittest.TestCase):
    def test_fila_invalida_no_entra_y_se_informa(self):
        filas = [{"pago_id": "1", "contrato_id": "c", "fecha_vencimiento": "2026-13-45", "monto": "10", "moneda": "USD", "tipo": "cuota", "estado": "pagado"},
                 {"pago_id": "2", "contrato_id": "c", "fecha_vencimiento": "2026-06-01", "monto": "10,5", "moneda": "ARS", "tipo": "otro", "estado": "pagado"},
                 {"pago_id": "3", "contrato_id": "c", "fecha_vencimiento": "2026-06-01", "monto": "10", "moneda": "USD", "tipo": "cuota", "estado": "pendiente"}]
        ok, err = I.validar("eva/pagos", filas)
        self.assertEqual([x["pago_id"] for x in ok], ["3"])
        self.assertEqual(len(err), 2)

    def test_archivo_ausente_no_es_cero(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(I.cargar(t, "eva/pagos")["estado"], "ausente")

    def test_plantillas_y_lectura_csv(self):
        with tempfile.TemporaryDirectory() as t:
            I.plantillas(t)
            r = I.cargar(t, "eva/costos")
            self.assertEqual((r["estado"], r["filas"], r["errores"]), ("ok", [], []))


class TestFinanzas(unittest.TestCase):
    def test_no_mezcla_monedas(self):
        c = [contrato(1, date(2026, 6, 3), 1000.0), contrato(2, date(2026, 6, 4), 500000.0, "ARS")]
        r = I.finanzas(c, [], [], D0, H0, HOY)
        self.assertEqual(r["USD"]["ventas_contratadas"], 1000.0)
        self.assertEqual(r["ARS"]["ventas_contratadas"], 500000.0)
        self.assertIn("_aviso", r)

    def test_flujo_y_stock(self):
        c = [contrato(1, date(2026, 6, 3), 1200.0)]
        p = [pago(1, date(2026, 6, 3), 400.0, "pagado", date(2026, 6, 3), "primer_pago"),
             pago(2, date(2026, 6, 10), 400.0, "pendiente"),         # vencida (antes de HOY)
             pago(3, date(2026, 6, 20), 400.0, "pendiente"),         # a 5 días
             pago(4, date(2026, 7, 30), 100.0, "pendiente"),         # a 45 días
             pago(5, date(2026, 6, 5), 50.0, "reembolsado", date(2026, 6, 6), reemb=50.0)]
        r = I.finanzas(c, p, [costo(1, date(2026, 6, 2), "publicidad", 300.0)], D0, H0, HOY)["USD"]
        self.assertEqual(r["cobrado"], 400.0)
        self.assertEqual(r["reembolsos"], 50.0)
        self.assertEqual(r["vencido"], 400.0)
        self.assertEqual(r["futuro_programado"], 500.0)
        self.assertEqual(r["esperado_programado"], {7: 400.0, 14: 400.0, 30: 400.0, 60: 500.0})
        self.assertEqual(r["saldo_pendiente_total"], 900.0)
        self.assertEqual(r["ticket_promedio_contratado"], 1200.0)
        self.assertEqual(r["primer_pago_promedio"], 400.0)
        self.assertAlmostEqual(r["roas_contratado"], 4.0)
        self.assertAlmostEqual(r["roas_cobrado"], 400.0 / 300.0)
        self.assertAlmostEqual(r["cac_publicitario"], 300.0)

    def test_sin_declaracion_de_costos_completos_no_inventa(self):
        c = [contrato(1, date(2026, 6, 3), 1200.0)]
        r = I.finanzas(c, [], [costo(1, date(2026, 6, 2), "publicidad", 300.0)], D0, H0, HOY)["USD"]
        self.assertTrue(str(r["cac_completo"]).startswith(I.NC))
        self.assertTrue(str(r["utilidad_neta"]).startswith(I.NC))
        self.assertEqual(r["cac_payback_meses"], I.NC)

    def test_sin_publicidad_roas_no_calculable(self):
        r = I.finanzas([contrato(1, date(2026, 6, 3), 100.0)], [], [], D0, H0, HOY)["USD"]
        self.assertEqual(r["roas_contratado"], I.NC)
        self.assertEqual(r["cac_publicitario"], I.NC)

    def test_con_costos_completos(self):
        c = [contrato(1, date(2026, 6, 3), 1000.0)]
        p = [pago(1, date(2026, 6, 3), 1000.0, "pagado", date(2026, 6, 3), "primer_pago")]
        k = [costo(1, date(2026, 6, 2), "publicidad", 200.0), costo(2, date(2026, 6, 2), "directo", 100.0), costo(3, date(2026, 6, 2), "fijo", 50.0),
             costo(4, date(2026, 6, 2), "transferencia_socio", 70.0)]
        r = I.finanzas(c, p, k, D0, H0, HOY, costos_completos=True)["USD"]
        self.assertEqual(r["margen_contribucion"], 900.0)
        self.assertEqual(r["utilidad_neta"], 650.0)   # la transferencia a socios no es costo
        self.assertEqual(r["cac_completo"], 350.0)
        self.assertAlmostEqual(r["cac_payback_meses"], 350.0 / 900.0)


class TestCanalesYRetencion(unittest.TestCase):
    def test_etapa_faltante_no_es_cero(self):
        filas = [{"fecha": date(2026, 6, 1), "canal": "outbound", "responsable": "r1", "contactados": 100, "respuestas": 20, "respuestas_positivas": None,
                  "conversaciones_calificadas": None, "agendas": 5, "asistencias": 0, "ofertas": None, "cierres": None, "pagos": None, "costo": None, "moneda": None}]
        r = I.canales(filas)[0]
        self.assertAlmostEqual(r["conversiones"]["respuestas_sobre_contactados"], 0.2)
        self.assertEqual(r["conversiones"]["respuestas_positivas_sobre_respuestas"], I.NC)
        self.assertEqual(r["conversiones"]["asistencias_sobre_agendas"], 0.0)       # 0 asistencias de 5 agendas es 0 real
        self.assertEqual(r["conversiones"]["ofertas_sobre_asistencias"], I.NC)        # denominador 0

    def test_plazo_fijo_no_es_mrr(self):
        f = [{"cliente_id": "a", "tipo_contrato": "plazo_fijo", "fecha_inicio": date(2026, 1, 1), "fecha_fin": date(2026, 12, 1), "elegible_renovacion": "si",
              "renovacion_presentada": "si", "renovacion_aceptada": "si", "renovacion_cobrada": "no", "mrr": 500.0, "moneda": "USD",
              "motivo_cancelacion": None, "pausa_estacional": None},
             {"cliente_id": "b", "tipo_contrato": "suscripcion", "fecha_inicio": date(2026, 1, 1), "fecha_fin": None, "elegible_renovacion": "no",
              "renovacion_presentada": None, "renovacion_aceptada": None, "renovacion_cobrada": None, "mrr": 100.0, "moneda": "USD",
              "motivo_cancelacion": None, "pausa_estacional": None}]
        r = I.retencion(f, HOY)
        self.assertEqual(r["mrr_por_moneda"], {"USD": 100.0})
        self.assertEqual(r["plazo_fijo_activos"], 1)
        self.assertEqual(r["tasa_renovacion"], 0.0)


if __name__ == "__main__":
    unittest.main()
