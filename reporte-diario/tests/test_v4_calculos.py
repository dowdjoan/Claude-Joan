"""Pruebas sintéticas de cálculos, clasificación y estados comerciales (sin red ni datos reales)."""
import importlib.util
import sys
import unittest
from datetime import date
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
import mako_v4 as V4  # noqa: E402

_spec = importlib.util.spec_from_file_location("mako_extract", AQUI / "mako_extract.py")
X = importlib.util.module_from_spec(_spec)
sys.modules["mako_extract"] = X
_spec.loader.exec_module(X)

CFG = {"campanas": {"1": {"negocio": "CI"}, "2": {"negocio": "P2P"}}}


def tabla(filas, tot=None):
    return {"ok": True, "cols": [], "tot": tot or {}, "fuera": 0, "filas": filas}


def fila(k, ref, **v):
    return {"k": k, "c": k, "ref": ref, "v": v}


class TestRatios(unittest.TestCase):
    def test_denominador_cero_no_es_cero_ni_sin_dato(self):
        self.assertIsNone(X.div(5, 0))
        self.assertEqual(X.ratio_txt(None, 5, 0, "usd"), "no calculable (den. 0)")
        self.assertEqual(X.ratio_txt(None, None, None, "usd"), "sin dato")
        self.assertEqual(X.ratio_txt(2.5, 5, 2, "usd"), "2.50")

    def test_ratio_se_recalcula_de_numerador_y_denominador(self):
        val, num, den = X.r_(500.0, 400, 1)
        self.assertAlmostEqual(val, 1.25)
        self.assertEqual((num, den), (500.0, 400))

    def test_desconocido_no_se_suma_como_cero(self):
        self.assertIsNone(X.suma([None, None]))
        self.assertEqual(X.fnum(None), "sin dato")
        self.assertEqual(X.fnum(0), "0")

    def test_delta_con_base_chica_no_da_porcentaje(self):
        self.assertEqual(X.delta(5, 2, "n")[1], "base<3")


class TestVentanas(unittest.TestCase):
    def test_ventanas_de_V4(self):
        v = X.ventanas(date(2026, 12, 13))
        self.assertEqual(v["mes_anterior_completo"], (date(2026, 11, 1), date(2026, 11, 30)))
        d, h = v["ult90"]
        self.assertEqual((h - d).days + 1, 90)
        self.assertEqual(h, date(2026, 12, 12))
        for k, (d, h) in v.items():
            if k != "ayer_previo":
                self.assertLessEqual(h, date(2026, 12, 12), k)
            self.assertLessEqual(d, h, k)
        self.assertEqual(v["ult28_previos"][1] + (v["ult28"][0] - v["ult28_previos"][1]), v["ult28"][0])
        self.assertEqual((v["ult28_previos"][1] - v["ult28_previos"][0]).days, 27)

    def test_primer_dia_del_mes(self):
        v = X.ventanas(date(2027, 1, 1))
        self.assertNotIn("mes_actual", v)
        self.assertEqual(v["mes_anterior_completo"], (date(2026, 12, 1), date(2026, 12, 31)))


class TestClasificacionEnMetricas(unittest.TestCase):
    def setUp(self):
        self.antes = X.CL
        X.CL = V4.Clasificador(CFG)
        self.D = X.Datos({"ult28": (date(2026, 1, 1), date(2026, 1, 28))})
        self.D.w["ult28"] = {"meta_campana": tabla([
            fila("Camp CI", "1", gasto=100.0, impresiones=1000, clics=10),
            fila("Camp P2P", "2", gasto=30.0, impresiones=500, clics=5),
            fila("Reto P2P nuevo (sin regla)", "9", gasto=7.0, impresiones=50, clics=1)])}

    def tearDown(self):
        X.CL = self.antes

    def test_ci_suma_solo_ids_confirmados(self):
        self.assertEqual(X.ci(self.D, "ult28", "gasto"), 100.0)
        self.assertEqual(X.p2p_gasto(self.D, "ult28"), 30.0)
        self.assertEqual(X.desc_gasto(self.D, "ult28"), 7.0)   # P2P por nombre pero sin ID confirmado: no entra a P2P ni a CI

    def test_nombre_p2p_no_decide(self):
        self.assertEqual(X.neg_fila(self.D.filas("ult28", "meta_campana")[2]), V4.DESC)

    def test_crm_ci_usa_id_de_campana(self):
        self.D.w["ult28"]["crm_campana"] = tabla([fila("1", None, leads=10, agendas=9), fila("2", None, leads=3, agendas=3), fila("(sin dato)", None, leads=4, agendas=4)])
        self.assertEqual(X.crm_ci(self.D, "ult28", "leads"), 10)
        self.D.w["ult28"]["crm_campana"]["fuera"] = 2
        self.assertIsNone(X.crm_ci(self.D, "ult28", "leads"))   # tabla truncada: no se informa un número parcial como si fuera total


class TestOportunidades(unittest.TestCase):
    def armar(self):
        D = X.Datos({"ult28": (date(2026, 1, 1), date(2026, 1, 28))})
        D.universo = {
            1: {"id": 1, "alta": "2026-01-02", "etapa": "Calificado", "etapa_key": "ganado", "estado": "ganado", "closer": "Closer 1", "cobrado_usd": None,
                "ficha": {"etapa_key": "ganado", "estado": "ganado", "calificado": True, "asistio_j1": True, "fecha_agenda": "2026-01-03",
                          "fecha_j1": "2026-01-05T15:00:00Z", "campana_id": "1", "origen": "1"}},
            2: {"id": 2, "alta": "2026-01-20", "etapa": "Cerrados", "etapa_key": "st1", "estado": "abierto", "cobrado_usd": None,
                "ficha": {"etapa_key": "st1", "estado": "abierto", "calificado": None, "origen": "calcom"}},
            3: {"id": 3, "alta": "2026-01-10", "etapa": "Seguimientos", "etapa_key": "perdido", "estado": "perdido", "cobrado_usd": 500,
                "ficha": {"etapa_key": "perdido", "estado": "perdido", "calificado": False, "origen": "2"}},
        }
        return D

    def test_ganado_y_cerrados_no_son_venta(self):
        D = self.armar()
        ops = {o["lead_id"]: o for o in V4.oportunidades(D, V4.Clasificador(CFG), date(2026, 2, 1), V4.cargar_estados())}
        self.assertEqual(ops[1]["cliente_ganado"], V4.SIN_PAGO)
        self.assertEqual(ops[1]["estado_comercial_propuesto"], "calificacion_comercial_registrada")
        self.assertEqual(ops[1]["oferta_presentada"], V4.NR)
        self.assertEqual(ops[1]["primer_pago"], V4.NR)
        self.assertEqual(ops[2]["estado_comercial_propuesto"], "resultado_desconocido")
        self.assertEqual(ops[2]["cliente_ganado"], V4.SIN_PAGO)
        self.assertEqual(ops[3]["cliente_ganado"], V4.CLIENTE_CON_PAGO)
        self.assertEqual(ops[2]["negocio"], "sin atribución a campaña")
        self.assertEqual(ops[3]["primer_pago"], "registrado sin corroboración")
        self.assertEqual(ops[3]["negocio"], V4.P2P)

    def test_se_incluyen_todas_las_bandas(self):
        D = self.armar()
        ops = V4.oportunidades(D, V4.Clasificador(CFG), date(2026, 2, 1), V4.cargar_estados())
        self.assertEqual({o["banda"] for o in ops}, {"activo", "descartado"})
        self.assertEqual(len(ops), 3)

    def test_cohorte_inmadura_no_da_tasa(self):
        D = self.armar()
        hoy = date(2026, 1, 25)
        ops = V4.oportunidades(D, V4.Clasificador(CFG), hoy, V4.cargar_estados())
        coh = {c["semana_alta_lunes"]: c for c in V4.cohortes(ops, hoy)}
        joven = coh["2026-01-19"]            # lead 2: alta 20/01 -> 5 días de edad
        self.assertEqual(joven["elegibles_7d"], 0)
        self.assertEqual(joven["elegibles_90d"], 0)
        viejo = coh["2025-12-29"]            # lead 1: alta 02/01 -> 23 días
        self.assertEqual(viejo["elegibles_14d"], 1)
        self.assertEqual(viejo["elegibles_30d"], 0)
        self.assertEqual(viejo["reunion_realizada_en_7d"], 1)


class TestSalidas(unittest.TestCase):
    def test_diccionario_de_estados_separa_los_11_estados(self):
        est = V4.cargar_estados()
        self.assertEqual(len(est["estados_separados"]), 11)
        self.assertIn("PENDIENTE", est["estado_de_aprobacion"])
        self.assertEqual(est["etapas"]["ganado"]["etiqueta_mako"], "Calificado")
        self.assertNotEqual(est["etapas"]["st1"]["estado_comercial_propuesto"], "cliente_ganado")


if __name__ == "__main__":
    unittest.main()
