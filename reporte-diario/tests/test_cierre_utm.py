"""Cierre técnico V4: la UTM se separa en interacciones previas y posteriores a la captura; una interacción posterior nunca explica la adquisición. Datos sintéticos."""
import sys
import unittest
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
import mako_norm as N  # noqa: E402


def pv(ts, a=None, c="CAMP-1"):
    return {"ts": ts, "u": bool(a), "c": c if a else None, "a": a}


def tr(pvs, dejo="2030-03-10T12:00:00+00:00"):
    return {"visitante": True, "dejo_datos_ts": dejo, "pv_compacto": pvs, "anuncios_utm": sorted({p["a"] for p in pvs if p["a"]}),
            "utm_primera": None, "utm_ultima": None}


class PrePost(unittest.TestCase):
    def test_con_hora_de_captura_separa_previas_y_posteriores(self):
        t = tr([pv("2030-03-10T11:00:00+00:00", "A1"), pv("2030-03-10T11:50:00+00:00", "A2"), pv("2030-03-10T12:00:30+00:00", "A3")])
        i = N.interacciones_vs_captura(t)
        self.assertEqual([p["a"] for p in i["previas"]], ["A1", "A2"])
        self.assertEqual([p["a"] for p in i["posteriores"]], ["A3"])
        self.assertTrue(i["determinable"])

    def test_la_ultima_utm_previa_es_la_que_cuenta_no_la_posterior(self):
        t = tr([pv("2030-03-10T11:00:00+00:00", "A1"), pv("2030-03-11T09:00:00+00:00", "A9")])
        i = N.interacciones_vs_captura(t)
        txt, clase = N.coincidencia("A1", "CAMP-1", t, i)
        self.assertEqual(clase, "coincide")
        self.assertIn("previa", txt)

    def test_si_el_declarado_solo_aparece_despues_de_la_captura_no_se_atribuye(self):
        t = tr([pv("2030-03-10T11:00:00+00:00", "A1"), pv("2030-03-12T09:00:00+00:00", "A9")])
        txt, clase = N.coincidencia("A9", "CAMP-1", t, N.interacciones_vs_captura(t))
        self.assertEqual(clase, "difiere: solo posterior")
        self.assertIn("no se atribuye", txt)

    def test_todas_las_utm_posteriores_no_dan_adquisicion(self):
        t = tr([pv("2030-03-10T13:00:00+00:00", "A9")])
        _, clase = N.coincidencia("A9", "CAMP-1", t, N.interacciones_vs_captura(t))
        self.assertEqual(clase, "sin UTM previa")

    def test_con_dia_de_alta_solo_lo_del_mismo_dia_no_se_ordena_ni_se_usa(self):
        t = tr([pv("2030-03-09T10:00:00+00:00", "A1"), pv("2030-03-10T08:00:00+00:00", "A2"), pv("2030-03-11T08:00:00+00:00", "A3")], dejo=None)
        i = N.interacciones_vs_captura(t, "2030-03-10")
        self.assertEqual([p["a"] for p in i["previas"]], ["A1"])
        self.assertEqual([p["a"] for p in i["mismo_dia"]], ["A2"])
        self.assertEqual([p["a"] for p in i["posteriores"]], ["A3"])
        _, clase = N.coincidencia("A2", "CAMP-1", t, i)
        self.assertNotEqual(clase, "coincide")

    def test_sin_referencia_alguna_es_no_determinable(self):
        t = tr([pv("2030-03-09T10:00:00+00:00", "A1")], dejo=None)
        i = N.interacciones_vs_captura(t, None)
        self.assertFalse(i["determinable"])
        self.assertEqual(i["previas"], [])

    def test_extraccion_vieja_sin_lista_de_eventos_cae_al_comportamiento_anterior(self):
        t = {"visitante": True, "dejo_datos_ts": "2030-03-10T12:00:00+00:00", "anuncios_utm": ["A1"], "utm_ultima": {"utm": {"anuncio_id": "A1", "campana_id": "C"}},
             "utm_primera": {"utm": {"anuncio_id": "A1", "campana_id": "C"}}}
        i = N.interacciones_vs_captura(t)
        self.assertFalse(i["determinable"])
        self.assertIn("no determinable", i["referencia"])
        self.assertEqual(N.coincidencia("A1", "C", t, i)[1], "coincide")

    def test_sin_visitante(self):
        self.assertEqual(N.coincidencia("A1", "C", {"visitante": False}, None)[1], "sin visitante")

    def test_multitoque_previo(self):
        t = tr([pv("2030-03-10T10:00:00+00:00", "A1"), pv("2030-03-10T11:00:00+00:00", "A2")])
        _, clase = N.coincidencia("A1", "CAMP-1", t, N.interacciones_vs_captura(t))
        self.assertEqual(clase, "difiere: multi-toque")


if __name__ == "__main__":
    unittest.main()
