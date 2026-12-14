"""Cierre técnico V4: controles de consistencia (mako_consistencia). Datos 100% sintéticos: cada control tiene un caso que pasa y un caso que falla."""
import csv
import sys
import tempfile
import unittest
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
import mako_consistencia as C  # noqa: E402
import mako_norm as NORM  # noqa: E402

VENT = {"ult28": ("2030-03-05", "2030-04-01"), "ult7": ("2030-03-26", "2030-04-01"), "ayer": ("2030-04-01", "2030-04-01")}


def lead(i, alta, etapa="Pre R1", marca="pendiente", asist="sin marcar (la reunión ya pasó)", cat="anuncio CI"):
    return {"lead_id": i, "alta_art": alta, "etapa": etapa, "calificado": marca, "asistencia_estado": asist, "asistencia_r1": "asistió" if asist == "asistió" else "sin marcar",
            "categoria_atribucion": cat, "fecha_reserva": alta}


def armar_N():
    leads = [lead(1, "2030-03-20", "Seguimientos", "sí", "asistió"), lead(2, "2030-03-21", "Descalificado", "pendiente", "no vino"),
             lead(3, "2030-03-30", "Pre R1", "pendiente", "aún no ocurrió", "sin anuncio: origen «calcom»"), lead(4, "2030-03-31", "Seguimientos", "no", "asistió")]
    ayer = VENT["ayer"][1]
    dm = {}
    for w, (d, h) in VENT.items():
        class Fake:
            vent = {k: (__import__("datetime").date.fromisoformat(a), __import__("datetime").date.fromisoformat(b)) for k, (a, b) in VENT.items()}
        dm[w] = NORM.dimensiones(leads, Fake, w)
    N = {"leads": leads, "dimensiones": dm, "consultas": {"total": 10, "dashboard": 6, "operaciones": 4},
         "atribucion": {w: {"universo": dm[w]["universo"], "atribuidos_lista": sum(1 for f in leads if d <= f["alta_art"] <= h and f["categoria_atribucion"] == "anuncio CI"),
                            "sin_atribucion_lista": sum(1 for f in leads if d <= f["alta_art"] <= h and f["categoria_atribucion"] != "anuncio CI"),
                            "total_dashboard": dm[w]["universo"],
                            "categorias": {c: sum(1 for f in leads if d <= f["alta_art"] <= h and f["categoria_atribucion"] == c) for c in {f["categoria_atribucion"] for f in leads}}}
                        for w, (d, h) in VENT.items()},
         "reuniones": {"ventanas": {"ult28": "completa", "ult7": "completa", "ayer": "completa"}}, "conciliaciones": [], "rechazadas": {}}
    return N


MD_OK = """### Anuncios — 28 días

Leads del CRM en la ventana (lista individual, día Argentina): 4; **con anuncio atribuido: 3; sin atribución: 1** (en el Dashboard: x).

## 5. Funnel

| Etapa | 28 días | 7 días |
|---|---|---|
| Leads nuevos (alta) | 4 | 2 |
| Con marca de calificación «sí» (alta) | 1 | 0 |

### Marca
| Marca | 28 días | 7 días |
|---|---|---|
| Calificado «sí» | 1 | 0 |
| No calificado, marcado explícitamente «no» | 1 | 1 |
| Pendiente de marcar | 2 | 1 |
| **Universo (suma)** | 4 | 2 |
"""


class TestTextosVsTablas(unittest.TestCase):
    def test_pasa_y_cuenta_comprobaciones(self):
        r = C.textos_vs_tablas(MD_OK, armar_N(), VENT)
        self.assertEqual((r["estado"], r["fallas"]), ("ok", []))
        self.assertGreater(r["verificados"], 3)

    def test_texto_viejo_con_36_y_cero_falla(self):
        md = MD_OK.replace("con anuncio atribuido: 3; sin atribución: 1", "con anuncio atribuido: 4; sin atribución: 0")
        r = C.textos_vs_tablas(md, armar_N(), VENT)
        self.assertEqual(r["estado"], "FALLA")
        self.assertIn("atribuidos 4", r["fallas"][0])

    def test_misma_cifra_con_otra_etiqueta_se_compara(self):
        md = MD_OK.replace("| Calificado «sí» | 1 |", "| Calificado «sí» | 2 |")
        self.assertEqual(C.textos_vs_tablas(md, armar_N(), VENT)["estado"], "FALLA")

    def test_sin_nada_que_verificar_es_falla_de_cobertura(self):
        self.assertEqual(C.textos_vs_tablas("texto sin tablas", armar_N(), VENT)["estado"], "SIN COBERTURA")


class TestSumas(unittest.TestCase):
    def test_total_que_no_suma_falla(self):
        md = MD_OK.replace("| **Universo (suma)** | 4 | 2 |", "| **Universo (suma)** | 5 | 2 |")
        r = C.suma_filas_vs_universo(md, armar_N(), VENT)
        self.assertEqual(r["estado"], "FALLA")

    def test_universo_individual_distinto_del_dashboard_falla(self):
        N = armar_N()
        N["atribucion"]["ult28"]["total_dashboard"] = 5
        self.assertEqual(C.suma_filas_vs_universo(MD_OK, N, VENT)["estado"], "FALLA")

    def test_pasa_con_datos_consistentes(self):
        self.assertEqual(C.suma_filas_vs_universo(MD_OK, armar_N(), VENT)["estado"], "ok")


class TestExclusionMutua(unittest.TestCase):
    def test_particiones_suman_el_universo(self):
        self.assertEqual(C.exclusion_mutua(MD_OK, armar_N(), VENT)["estado"], "ok")

    def test_tabla_que_mezcla_etapa_y_marca_con_total_falla(self):
        md = """### Mala
| Concepto | 28 días |
|---|---|
| Calificado «sí» | 1 |
| Descalificado | 1 |
| **Universo (suma)** | 4 |
"""
        r = C.exclusion_mutua(md, armar_N(), VENT)
        self.assertEqual(r["estado"], "FALLA")

    def test_categorias_superpuestas_bajo_el_universo_fallan(self):
        md = """### Salidas
| Concepto | 28 días |
|---|---|
| Leads de la ventana | 4 |
| Con marca de calificación comercial (calificado = sí) | 3 |
| Descalificados (etapa «Descalificado», sin marca de calificación) | 2 |
| Sin calificación todavía (pendiente de marcar) | 2 |
"""
        self.assertEqual(C.exclusion_mutua(md, armar_N(), VENT)["estado"], "FALLA")

    def test_dimension_que_no_es_particion_falla(self):
        N = armar_N()
        N["dimensiones"]["ult28"]["etapa"]["Seguimientos"] += 1
        self.assertEqual(C.exclusion_mutua(MD_OK, N, VENT)["estado"], "FALLA")


class TestIdsUnicos(unittest.TestCase):
    def test_lead_repetido_falla(self):
        N = armar_N()
        N["leads"].append(dict(N["leads"][0]))
        self.assertEqual(C.ids_unicos(N)["estado"], "FALLA")

    def test_archivos_con_ids_repetidos_o_ajenos_fallan(self):
        N = armar_N()
        with tempfile.TemporaryDirectory() as d:
            for nombre, ids in (("oportunidades", [1, 2, 3, 4]), ("trazabilidad", [1, 2, 99])):
                with open(Path(d) / f"{nombre}-2030-04-02.csv", "w", newline="") as fh:
                    w = csv.writer(fh)
                    w.writerow(["lead_id"])
                    w.writerows([[i] for i in ids])
            r = C.ids_unicos(N, d)
            self.assertEqual(r["estado"], "FALLA")
            self.assertIn("trazabilidad tiene", r["fallas"][0])

    def test_pasa(self):
        self.assertEqual(C.ids_unicos(armar_N())["estado"], "ok")


class TestEtapaVsCalificacion(unittest.TestCase):
    def test_frases_que_mezclan_dimensiones_fallan(self):
        for frase in ("Descalificados comerciales (etapa «Descalificado»)", "hoy en Seguimientos (pérdida de calificado)", "el lead no cumplía las condiciones comerciales"):
            r = C.etapa_vs_calificacion(MD_OK + "\n" + frase, armar_N(), VENT)
            self.assertEqual(r["estado"], "FALLA", frase)

    def test_cliente_perdido_por_etapa_en_el_csv_falla(self):
        with tempfile.TemporaryDirectory() as d:
            with open(Path(d) / "oportunidades-2030-04-02.csv", "w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["lead_id", "cliente_perdido"])
                w.writerow([1, "descalificado (registrado)"])
            self.assertEqual(C.etapa_vs_calificacion(MD_OK, armar_N(), VENT, d)["estado"], "FALLA")

    def test_la_capa_separa_etapa_marca_y_asistencia(self):
        dm = armar_N()["dimensiones"]["ult28"]
        self.assertEqual(dm["marca"], {"sí": 1, "no": 1, "pendiente": 2})
        self.assertEqual(dm["etapa"]["Descalificado"], 1)
        self.assertEqual(dm["etapa_x_marca"]["Descalificado|pendiente"], 1)   # una etapa no implica una marca
        self.assertEqual(dm["calificado_si_y_asistio"], 1)


class TestNumDen(unittest.TestCase):
    def tabla(self, num, den, tasa):
        return f"""### Conversiones con numerador, denominador y base
| Conversión | Ventana | Numerador | Denominador | Tasa | Base |
|---|---|---|---|---|---|
| Calificados «sí» ÷ asistieron | 28 días | {num} | {den} | {tasa} | x |
"""

    def N(self, estado):
        N = armar_N()
        N["conciliaciones"] = [{"id": "califsubconj_ult28", "estado": estado}]
        return N

    def test_tasa_mal_calculada_falla(self):
        self.assertEqual(C.num_den(self.tabla(3, 4, "90.0%"), self.N("concilia"), VENT)["estado"], "FALLA")

    def test_numerador_mayor_que_denominador_falla(self):
        self.assertEqual(C.num_den(self.tabla(5, 4, "125.0%"), self.N("concilia"), VENT)["estado"], "FALLA")

    def test_numerador_fuera_del_denominador_exige_tasa_rechazada(self):
        self.assertEqual(C.num_den(self.tabla(3, 4, "75.0%"), self.N("NO concilia"), VENT)["estado"], "FALLA")
        self.assertEqual(C.num_den(self.tabla(3, 4, "**rechazada (numerador no es subconjunto del denominador)**"), self.N("NO concilia"), VENT)["estado"], "ok")

    def test_pasa(self):
        self.assertEqual(C.num_den(self.tabla(3, 4, "75.0%"), self.N("concilia"), VENT)["estado"], "ok")

    def test_denominador_cero_con_tasa_falla(self):
        self.assertEqual(C.num_den(self.tabla(0, 0, "0.0%"), self.N("concilia"), VENT)["estado"], "FALLA")


class TestCobertura(unittest.TestCase):
    TAB = """### Cobertura temporal real de cada fuente de reuniones
| Ventana | Fechas | Cobertura del calendario | Lectura |
|---|---|---|---|
| 28 días | a | {cob} | {lec} |
"""

    def test_ventana_parcial_debe_declararse_no_comparable(self):
        N = armar_N()
        N["reuniones"]["ventanas"]["ult28"] = "parcial: el calendario empieza el 2030-03-10"
        md_mal = self.TAB.format(cob="completa", lec="comparable") + "\nel calendario es parcial"
        md_bien = self.TAB.format(cob="parcial: el calendario empieza el 2030-03-10", lec="NO comparable (cobertura parcial del calendario)") + "\nel calendario es parcial"
        self.assertEqual(C.cobertura_temporal(md_mal, N, VENT)["estado"], "FALLA")
        self.assertEqual(C.cobertura_temporal(md_bien, N, VENT)["estado"], "ok")


class TestFaltantes(unittest.TestCase):
    def test_dato_sin_valor_mostrado_como_cero_falla(self):
        md = """### Landing y VSL
| Métrica | 28 días |
|---|---|
| Visitas | 0 |
"""
        met = {"visitas": {"ult28": {"valor": None, "numerador": None, "denominador": None}}}
        self.assertEqual(C.desconocidos_no_cero(md, met, {"visitas": "Visitas"})["estado"], "FALLA")
        self.assertEqual(C.desconocidos_no_cero(md.replace("| 0 |", "| sin dato |"), met, {"visitas": "Visitas"})["estado"], "ok")


class TestRechazadaVsNoCalculable(unittest.TestCase):
    NC = [{"metrica": "CAC real", "motivo": "falta información", "falta": "x", "quien": "Eva"}]

    def test_pasa(self):
        N = armar_N()
        N["rechazadas"] = {"gasto_ci": ["x"]}
        N["conciliaciones"] = [{"id": "cuenta_ult28", "estado": "NO concilia"}]
        self.assertEqual(C.rechazada_vs_no_calculable("texto", N, self.NC)["estado"], "ok")

    def test_rechazada_sin_conciliacion_que_falle_es_falla(self):
        N = armar_N()
        N["rechazadas"] = {"gasto_ci": ["x"]}
        self.assertEqual(C.rechazada_vs_no_calculable("texto", N, self.NC)["estado"], "FALLA")

    def test_no_calculable_sin_responsable_falla(self):
        nc = [{"metrica": "CAC real", "motivo": "falta información", "falta": "", "quien": ""}]
        self.assertEqual(C.rechazada_vs_no_calculable("texto", armar_N(), nc)["estado"], "FALLA")

    def test_no_calculable_marcado_como_rechazado_falla(self):
        self.assertEqual(C.rechazada_vs_no_calculable("CAC real: rechazada (no concilia)", armar_N(), self.NC)["estado"], "FALLA")

    def test_registro_real_tiene_motivo_falta_y_responsable(self):
        for x in NORM.NO_CALCULABLES:
            self.assertTrue(x["motivo"] and x["falta"] and x["quien"], x["metrica"])
        self.assertEqual(C.rechazada_vs_no_calculable("texto", armar_N(), NORM.NO_CALCULABLES)["estado"], "ok")


if __name__ == "__main__":
    unittest.main()
