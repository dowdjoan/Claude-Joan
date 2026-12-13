"""Cierre técnico V4: VSL sin doble conteo de personas entre videos y exposición por versión. Datos sintéticos."""
import importlib.util
import sys
import unittest
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
_spec = importlib.util.spec_from_file_location("mako_extract", AQUI / "mako_extract.py")
X = importlib.util.module_from_spec(_spec)
sys.modules["mako_extract"] = X
_spec.loader.exec_module(X)


def video(vid, arrancaron, propio, expuestos=None, periodo=None):
    return {"video_id": vid, "titulo": f"EJ-{vid}", "duracion_s": 600, "todos": {"arrancaron": arrancaron, "medidos": arrancaron},
            "dieron_play": {"arrancaron": propio, "medidos": propio}, "expuestos": expuestos, "expuestos_periodo": periodo}


class D:
    def __init__(self, ventana):
        self.landing = {"por_ventana": {"w": ventana}}


def vent(videos, visitantes=1000):
    return D({"medido": True, "visitas": 1500, "visitantes": visitantes, "videos": videos})


class Vsl(unittest.TestCase):
    def test_dos_videos_se_acotan_no_se_suman_como_personas_distintas(self):
        x = X.vsl_ventana(vent([video("A", 300, 80, 600, ["2030-01-01", "2030-01-20"]), video("B", 250, 60, 500, ["2030-01-20", "2030-01-28"])]), "w")
        self.assertEqual(x["play_propio_min"], 80)      # el video con más personas
        self.assertEqual(x["play_propio_max"], 140)     # suma
        self.assertFalse(x["exacto"])
        self.assertLessEqual(x["play_propio_min"], x["play_propio_max"])

    def test_un_solo_video_es_exacto(self):
        x = X.vsl_ventana(vent([video("A", 300, 80), video("B", 0, 0)]), "w")
        self.assertTrue(x["exacto"])
        self.assertEqual(x["play_propio_min"], x["play_propio_max"])
        self.assertEqual(x["videos_con_inicios"], 1)

    def test_la_cota_superior_no_supera_a_los_visitantes(self):
        x = X.vsl_ventana(vent([video("A", 300, 80), video("B", 250, 60)], visitantes=100), "w")
        self.assertEqual(x["play_propio_max"], 100)

    def test_autoplay_y_play_propio_se_mantienen_separados(self):
        x = X.vsl_ventana(vent([video("A", 300, 80)]), "w")
        self.assertEqual(x["autoplay"], 220)
        self.assertEqual(x["play_propio"], 80)

    def test_tasa_por_version_usa_los_expuestos_de_su_periodo_no_los_de_toda_la_ventana(self):
        x = X.vsl_ventana(vent([video("A", 300, 80, 400, ["2030-01-01", "2030-01-10"]), video("B", 250, 60, 600, ["2030-01-10", "2030-01-28"])], visitantes=1000), "w")
        por = {v["video_id"]: v for v in x["por_video"]}
        self.assertAlmostEqual(por["A"]["tasa_version"], 20.0)
        self.assertAlmostEqual(por["B"]["tasa_version"], 10.0)
        self.assertEqual(por["A"]["expuestos_periodo"], ["2030-01-01", "2030-01-10"])

    def test_sin_exposicion_por_version_no_inventa_la_tasa(self):
        x = X.vsl_ventana(vent([video("A", 300, 80)]), "w")
        self.assertIsNone(x["por_video"][0]["tasa_version"])

    def test_ventana_sin_medicion_devuelve_none(self):
        d = D({"medido": False, "videos": []})
        self.assertIsNone(X.vsl_ventana(d, "w"))

    def test_las_metricas_de_play_propio_se_rotulan_como_cota_o_aproximadas(self):
        et = {m["clave"]: m["etiqueta"] for m in X.METRICAS}
        self.assertIn("cota superior", et["play_propio_pct"])
        self.assertIn("cota inferior", et["play_propio_min_pct"])
        self.assertIn("aproximado", et["autoplay_personas"])


if __name__ == "__main__":
    unittest.main()
