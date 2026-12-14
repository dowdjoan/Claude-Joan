"""Controles de calidad de la V4: ratios, archivos de salida, fuentes atrasadas y regresión contra los valores de V3."""
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
import mako_v4 as V4  # noqa: E402

ARCHIVOS = ["reporte", "resumen", "kpi", "anuncios", "oportunidades", "reuniones", "clientes", "finanzas", "calidad-datos", "datos", "cambios", "manifest"]


class TestVerificarRatios(unittest.TestCase):
    def test_ratio_correcto(self):
        m = {"ctr": {"ult28": {"valor": 1.3, "numerador": 13, "denominador": 1000}}}
        self.assertEqual(V4.verificar_ratios(m), [])

    def test_ratio_mal_calculado(self):
        m = {"ctr": {"ult28": {"valor": 9.9, "numerador": 13, "denominador": 1000}}}
        self.assertEqual(len(V4.verificar_ratios(m)), 1)

    def test_promedio_de_porcentajes_diarios_no_pasa(self):
        # 10% (1/10) y 50% (50/100): el promedio de porcentajes (30) no es el ratio del total (51/110 = 46.4)
        m = {"x": {"sem": {"valor": 30.0, "numerador": 51, "denominador": 110}}}
        self.assertEqual(len(V4.verificar_ratios(m)), 1)

    def test_denominador_cero_con_valor_es_error(self):
        m = {"x": {"w": {"valor": 0.0, "numerador": 5, "denominador": 0}}}
        self.assertEqual(len(V4.verificar_ratios(m)), 1)
        m = {"x": {"w": {"valor": None, "numerador": 5, "denominador": 0}}}
        self.assertEqual(V4.verificar_ratios(m), [])


class TestSalidas(unittest.TestCase):
    def test_archivos_incompletos(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            for k in ARCHIVOS:
                ext = ".md" if k in ("reporte", "resumen") else ".json" if k in ("calidad-datos", "datos", "cambios", "manifest") else ".csv"
                (t / f"{k}-2026-01-01{ext}").write_text("{}" if ext == ".json" else "a,b\n1,2\n" if ext == ".csv" else "x", encoding="utf-8")
            self.assertEqual(V4.verificar_salidas(t, "2026-01-01", ARCHIVOS), [])
            (t / "kpi-2026-01-01.csv").write_text("")
            (t / "datos-2026-01-01.json").write_text("{no es json")
            (t / "clientes-2026-01-01.csv").unlink()
            p = V4.verificar_salidas(t, "2026-01-01", ARCHIVOS)
            self.assertEqual(len(p), 3)


class TestFuentesAtrasadas(unittest.TestCase):
    def test_detecta_fuente_con_datos_viejos(self):
        class D:
            vent = {"ayer": (date(2026, 1, 9), date(2026, 1, 9))}
            w = {"ayer": {"meta_total": {"datos_hasta": "2026-01-08"}, "crm_total": {"datos_hasta": "2026-01-09"}}}
        r = V4.fuentes_vencidas(D)
        self.assertEqual([x["fuente"] for x in r], ["meta_total"])


class TestRegresionV3(unittest.TestCase):
    """Compara contra los valores que informó V3 solo si la extracción es del mismo corte. Un corte distinto se documenta, no se fuerza."""

    def setUp(self):
        fx = AQUI / "tests" / "privado" / "regresion_v3.json"
        if not fx.exists():
            self.skipTest("sin fixture privado de regresión")
        self.fx = json.loads(fx.read_text(encoding="utf-8"))
        ruta = AQUI / "salidas" / self.fx["fecha_corte"] / f"datos-{self.fx['fecha_corte']}.json"
        if not ruta.exists():
            self.skipTest("sin extracción del corte de referencia")
        self.datos = json.loads(ruta.read_text(encoding="utf-8"))

    def test_valores_de_v3(self):
        m = self.datos["metricas"]
        for clave, ventanas in self.fx["metricas"].items():
            for w, esperado in ventanas.items():
                with self.subTest(clave=clave, ventana=w):
                    self.assertAlmostEqual(m[clave][w]["valor"], esperado, places=2)

    def test_show_rate_y_cobertura(self):
        m = self.datos["metricas"]
        for clave, fx in (("show_marcadas", "show_rate_sobre_marcadas"), ("cobertura_marcado", "cobertura_asistencia_marcada")):
            num, den = self.fx[fx]["ult28"]
            with self.subTest(clave=clave):
                self.assertEqual((m[clave]["ult28"]["numerador"], m[clave]["ult28"]["denominador"]), (num, den))

    def test_ratios_reproducibles(self):
        self.assertEqual(V4.verificar_ratios(self.datos["metricas"]), [])


if __name__ == "__main__":
    unittest.main()
