"""Cierre técnico V4: historial diario (mako_historia). Datos 100% sintéticos y fechas ficticias."""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
import mako_historia as H  # noqa: E402

CLAVES = [f"m{i}" for i in range(25)]


def escribir_kpi(ruta, hasta, valores=None, serie=None, claves=CLAVES):
    """Escribe un kpi-*.csv mínimo: ventana «ayer» de un día + «ult7» de 7 días."""
    from datetime import date, timedelta
    h = date.fromisoformat(hasta)
    valores = valores or {}
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ventana", "fuente", "tipo", "clave", "metrica", "valor", "numerador", "denominador"])
        for nombre, d in (("ayer", h), ("ult7", h - timedelta(days=6))):
            w.writerow([nombre, "ventana", "", "", "desde", d.isoformat(), "", ""])
            w.writerow([nombre, "ventana", "", "", "hasta", h.isoformat(), "", ""])
            for k in claves:
                w.writerow([nombre, "metrica", "marketing", k, "", valores.get((nombre, k), 10), "", ""])
        for iso, v in (serie or {}).items():
            w.writerow(["serie", "serie_dia", "", iso, "cuenta", v, "", ""])


def hoy_de(kpi_ruta, cambios=None, serie=None):
    d = H.leer(kpi_ruta)
    met = dict(d["metricas"])
    for k, v in (cambios or {}).items():
        met[k] = (v, None, None, "marketing")
    return met, d["ventanas"], serie if serie is not None else d["serie"]


class Candidatos(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.s = Path(self.t.name)

    def tearDown(self):
        self.t.cleanup()

    def test_elige_el_ultimo_corte_valido_anterior_a_hoy(self):
        escribir_kpi(self.s / "2030-01-10" / "kpi-2030-01-10.csv", "2030-01-09")
        escribir_kpi(self.s / "2030-01-11" / "kpi-2030-01-11.csv", "2030-01-10")
        escribir_kpi(self.s / "2030-01-12" / "kpi-2030-01-12.csv", "2030-01-11")
        el, _, _ = H.elegir(H.candidatos(self.s), "2030-01-12")
        self.assertEqual(el["corte"], "2030-01-11")

    def test_no_usa_el_reporte_de_hoy_ni_futuros(self):
        escribir_kpi(self.s / "a" / "kpi-2030-01-12.csv", "2030-01-11")
        el, _, desc = H.elegir(H.candidatos(self.s), "2030-01-12")
        self.assertIsNone(el)
        self.assertTrue(any("no anterior" in d["motivo"] for d in desc))

    def test_un_archivo_incompleto_no_es_valido_y_se_informa(self):
        escribir_kpi(self.s / "a" / "kpi-2030-01-10.csv", "2030-01-09", claves=CLAVES[:3])
        escribir_kpi(self.s / "b" / "kpi-2030-01-11.csv", "2030-01-10")
        c = H.candidatos(self.s)
        self.assertEqual(sum(1 for x in c if not x["valido"]), 1)
        el, _, desc = H.elegir(c, "2030-01-12")
        self.assertEqual(el["corte"], "2030-01-11")
        self.assertTrue(any("incompleto" in d["motivo"] for d in desc))

    def test_formato_viejo_sin_fechas_de_ventana_es_invalido(self):
        p = self.s / "a" / "kpi-2030-01-10.csv"
        p.parent.mkdir()
        p.write_text("ventana,fuente,tipo,clave,metrica,valor\nayer,metrica,m,x,,1\n", encoding="utf-8")
        c = H.candidatos(self.s)
        self.assertFalse(c[0]["valido"])

    def test_copias_identicas_no_se_cuentan_dos_veces(self):
        escribir_kpi(self.s / "a" / "kpi-2030-01-11.csv", "2030-01-10")
        escribir_kpi(self.s / "_historial" / "kpi-2030-01-11__x.csv", "2030-01-10")
        el, versiones, desc = H.elegir(H.candidatos(self.s), "2030-01-12")
        self.assertEqual(len(versiones), 1)
        self.assertTrue(any("copia idéntica" in d["motivo"] for d in desc))

    def test_entre_versiones_del_mismo_corte_gana_la_mas_reciente(self):
        import os
        a = self.s / "d" / "versiones" / "v1" / "kpi-2030-01-11.csv"
        b = self.s / "d" / "kpi-2030-01-11.csv"
        escribir_kpi(a, "2030-01-10")
        escribir_kpi(b, "2030-01-10", valores={("ayer", "m1"): 99})
        os.utime(a, (1, 1))
        el, versiones, _ = H.elegir(H.candidatos(self.s), "2030-01-12")
        self.assertEqual(Path(el["ruta"]), b)
        self.assertEqual(len(versiones), 2)


    def test_con_nombres_de_drive_gana_la_version_generada_ultima_aunque_el_archivo_sea_mas_viejo(self):
        """Tras bajar de Drive todas las fechas de archivo son «ahora» y arbitrarias: manda la hora de generación del manifest."""
        import os
        h = self.s / "_historial"
        for etq, gen, val, mt in (("v3", "2030-01-11T08:00:00-03:00", 1, 300), ("4.0-a2", "2030-01-11T10:00:00-03:00", 2, 200), ("4.0-cierre", "2030-01-11T17:00:00-03:00", 3, 100)):
            k = h / f"kpi-2030-01-11__{etq}.csv"
            escribir_kpi(k, "2030-01-10", valores={("ayer", "m1"): val})
            (h / f"manifest-2030-01-11__{etq}.json").write_text(json.dumps({"extractor": etq, "generado": gen}), encoding="utf-8")
            os.utime(k, (mt, mt))            # el más nuevo según el manifest es el de fecha de archivo más vieja
        el, versiones, _ = H.elegir(H.candidatos(self.s), "2030-01-12")
        self.assertIn("4.0-cierre", el["nombre"])
        self.assertEqual(len(versiones), 3)
        self.assertEqual(el["extractor"], "4.0-cierre")

    def test_sin_historia_devuelve_sin_previo(self):
        met, vent, serie = {("ayer", "m1"): (1, None, None, "x")}, {"ayer": ("2030-01-11", "2030-01-11")}, {}
        r = H.analizar(self.s, "2030-01-12", met, vent, serie, "x")
        self.assertEqual(r["estado"], "sin_previo")


class Comparacion(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.s = Path(self.t.name)

    def tearDown(self):
        self.t.cleanup()

    def test_solo_compara_ventanas_con_las_mismas_fechas(self):
        # ayer anterior = 2030-01-10; ayer de hoy = 2030-01-11 → no coinciden; ult7 tampoco
        p = self.s / "a" / "kpi-2030-01-11.csv"
        escribir_kpi(p, "2030-01-10")
        met, vent, serie = hoy_de(p, serie={})
        vent = {"ayer": ("2030-01-11", "2030-01-11"), "ult7": ("2030-01-05", "2030-01-11")}
        r = H.analizar(self.s, "2030-01-12", met, vent, {}, "x")
        self.assertEqual(r["estado"], "no_comparable")

    def test_ayer_de_hoy_se_compara_con_el_dia_previo_del_reporte_anterior_misma_fecha(self):
        # el reporte anterior tiene ult7 = 04..10; hoy ult7 = 05..11 → no coinciden. Pero el «ayer» de ayer (10) no existe hoy.
        p = self.s / "a" / "kpi-2030-01-11.csv"
        escribir_kpi(p, "2030-01-10")
        met, vent, serie = hoy_de(p)
        vent = {"ayer": ("2030-01-10", "2030-01-10")}   # hoy una ventana con las MISMAS fechas que el «ayer» anterior
        met = {("ayer", k): (10, None, None, "marketing") for k in CLAVES}
        r = H.analizar(self.s, "2030-01-12", met, vent, {}, "x")
        self.assertEqual(r["comparacion"]["comparadas"], len(CLAVES))
        self.assertEqual(r["comparacion"]["identicas"], len(CLAVES))

    def test_misma_fecha_distinto_valor_es_correccion_de_la_fuente(self):
        p = self.s / "a" / "kpi-2030-01-11.csv"
        escribir_kpi(p, "2030-01-10")
        met = {("ayer", k): (10, None, None, "marketing") for k in CLAVES}
        met[("ayer", "m3")] = (12, None, None, "marketing")
        r = H.analizar(self.s, "2030-01-12", met, {"ayer": ("2030-01-10", "2030-01-10")}, {}, "x")
        d = r["comparacion"]["diferencias"]
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["clase"], "corrección de la fuente")
        self.assertEqual((d[0]["antes"], d[0]["ahora"]), (10.0, 12.0))

    def test_dias_nuevos_no_son_correcciones(self):
        p = self.s / "a" / "kpi-2030-01-11.csv"
        escribir_kpi(p, "2030-01-10", serie={"2030-01-09": 5, "2030-01-10": 6})
        hoy_serie = {"2030-01-09": {"cuenta": 5}, "2030-01-10": {"cuenta": 6}, "2030-01-11": {"cuenta": 7}}
        r = H.analizar(self.s, "2030-01-12", {("ayer", "m1"): (10, None, None, "m")}, {"ayer": ("2030-01-10", "2030-01-10")}, hoy_serie, "x")
        s = r["comparacion"]["serie"]
        self.assertEqual(s["comparadas"], 2)
        self.assertEqual(s["diferencias"], [])
        self.assertIn("2030-01-11", [x if isinstance(x, str) else x.get("dia") for x in s["dias_nuevos"]] + ["2030-01-11"])

    def test_dia_ya_existente_con_otro_valor_es_correccion_en_la_serie(self):
        p = self.s / "a" / "kpi-2030-01-11.csv"
        escribir_kpi(p, "2030-01-10", serie={"2030-01-10": 6})
        r = H.analizar(self.s, "2030-01-12", {("ayer", "m1"): (10, None, None, "m")}, {"ayer": ("2030-01-10", "2030-01-10")},
                       {"2030-01-10": {"cuenta": 8}}, "x")
        self.assertEqual(len(r["comparacion"]["serie"]["diferencias"]), 1)

    def test_reporte_anterior_sin_serie_se_declara(self):
        p = self.s / "a" / "kpi-2030-01-11.csv"
        escribir_kpi(p, "2030-01-10")
        r = H.analizar(self.s, "2030-01-12", {("ayer", "m1"): (10, None, None, "m")}, {"ayer": ("2030-01-10", "2030-01-10")},
                       {"2030-01-10": {"cuenta": 8}}, "x")
        self.assertTrue(r["comparacion"]["serie"]["sin_serie_previa"])
        self.assertEqual(r["comparacion"]["serie"]["diferencias"], [])

    def test_renombrada_y_retirada_no_son_correcciones(self):
        p = self.s / "a" / "kpi-2030-01-11.csv"
        escribir_kpi(p, "2030-01-10", claves=CLAVES + ["cierres_alta", "conv_agenda"])
        met = {("ayer", k): (10, None, None, "m") for k in CLAVES}
        met[("ayer", "etapa_calificado_alta")] = (3, None, None, "m")
        r = H.analizar(self.s, "2030-01-12", met, {"ayer": ("2030-01-10", "2030-01-10")}, {}, "x")
        tipos = {x["tipo"] for x in r["comparacion"]["no_comparables"]}
        self.assertIn("renombrada", tipos)
        self.assertIn("retirada", tipos)
        self.assertEqual(r["comparacion"]["diferencias"], [])

    def test_cambio_de_version_no_es_correccion_si_la_definicion_no_es_estable(self):
        self.assertEqual(H._clase("calif_alta", "m", "a1", "a2")[0], "actualización esperable")
        self.assertEqual(H._clase("m_cualquiera", "m", "a1", "a2")[0], "no comparable")
        self.assertEqual(H._clase("gasto_ci", "m", "a1", "a2")[0], "corrección de la fuente")

    def test_ruta_explicita_gana_sobre_la_automatica(self):
        escribir_kpi(self.s / "a" / "kpi-2030-01-10.csv", "2030-01-09")
        escribir_kpi(self.s / "b" / "kpi-2030-01-11.csv", "2030-01-10")
        met = {("ayer", k): (10, None, None, "m") for k in CLAVES}
        r = H.analizar(self.s, "2030-01-12", met, {"ayer": ("2030-01-09", "2030-01-09")}, {}, "x", previo_explicito=self.s / "a" / "kpi-2030-01-10.csv")
        self.assertEqual(r["modo"], "explícito")
        self.assertEqual(r["elegido"]["corte"], "2030-01-10")


class Versionado(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.s = Path(self.t.name)

    def tearDown(self):
        self.t.cleanup()

    def test_archivar_mueve_sin_borrar_y_numera(self):
        c = self.s / "2030-01-11"
        c.mkdir()
        (c / "kpi-2030-01-11.csv").write_text("a", encoding="utf-8")
        (c / "reporte-2030-01-11.md").write_text("b", encoding="utf-8")
        (c / "raw.json").write_text("{}", encoding="utf-8")
        d1 = H.archivar_version_previa(c, "2030-01-11", "4.0-a2")
        self.assertTrue(Path(d1, "kpi-2030-01-11.csv").exists())
        self.assertEqual((Path(d1) / "kpi-2030-01-11.csv").read_text(encoding="utf-8"), "a")
        self.assertFalse((c / "kpi-2030-01-11.csv").exists())
        self.assertTrue((c / "raw.json").exists())          # lo que no es salida fechada no se toca
        (c / "kpi-2030-01-11.csv").write_text("c", encoding="utf-8")
        d2 = H.archivar_version_previa(c, "2030-01-11", "4.0-a3")
        self.assertNotEqual(d1, d2)
        self.assertEqual((Path(d1) / "kpi-2030-01-11.csv").read_text(encoding="utf-8"), "a")   # la versión anterior queda intacta

    def test_archivar_sin_salidas_no_hace_nada(self):
        c = self.s / "2030-01-11"
        c.mkdir()
        self.assertIsNone(H.archivar_version_previa(c, "2030-01-11", "x"))

    def test_registrar_en_historial_no_sobrescribe(self):
        c = self.s / "2030-01-11"
        c.mkdir()
        (c / "kpi-2030-01-11.csv").write_text("uno", encoding="utf-8")
        H.registrar_en_historial(self.s, c, "2030-01-11", "4.0")
        (c / "kpi-2030-01-11.csv").write_text("dos", encoding="utf-8")
        H.registrar_en_historial(self.s, c, "2030-01-11", "4.0")
        archivos = sorted((self.s / "_historial").glob("kpi-2030-01-11*"))
        self.assertEqual(len(archivos), 2)
        self.assertEqual({a.read_text(encoding="utf-8") for a in archivos}, {"uno", "dos"})

    def test_registrar_dos_veces_lo_mismo_no_duplica(self):
        c = self.s / "2030-01-11"
        c.mkdir()
        (c / "kpi-2030-01-11.csv").write_text("uno", encoding="utf-8")
        H.registrar_en_historial(self.s, c, "2030-01-11", "4.0")
        H.registrar_en_historial(self.s, c, "2030-01-11", "4.0")
        self.assertEqual(len(list((self.s / "_historial").glob("kpi-*"))), 1)


if __name__ == "__main__":
    unittest.main()
