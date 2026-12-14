"""Cierre técnico V4: resumen ejecutivo (lógica pura de mako_resumen) y lista de accesos a Meta. Datos sintéticos."""
import sys
import unittest
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
import mako_pendientes as PEND  # noqa: E402
import mako_resumen as R  # noqa: E402


def cand(etq, a, b, fam=None, fmt="n", den_a=None, den_b=None, w="ult7"):
    return {"etiqueta": etq, "ventana": w, "familia": fam or etq, "fmt": fmt, "a": a, "b": b, "den_a": den_a, "den_b": den_b}


class Cambios(unittest.TestCase):
    def test_600_por_ciento_sobre_4_visitas_no_se_prioriza(self):
        ev = R.evaluar_cambio("n", 28, 4)
        self.assertFalse(ev["apto"])
        self.assertIn("base insuficiente", ev["motivo"])
        self.assertEqual(R.top_tendencias([cand("visitas unicas", 28, 4)]), [])

    def test_el_periodo_mas_chico_manda_aunque_el_otro_sea_grande(self):
        self.assertFalse(R.evaluar_cambio("n", 400, 9)["apto"])
        self.assertFalse(R.evaluar_cambio("n", 9, 400)["apto"])
        self.assertTrue(R.evaluar_cambio("n", 12, 10)["apto"])

    def test_previo_en_cero_no_da_porcentaje(self):
        self.assertFalse(R.evaluar_cambio("n", 50, 0)["apto"])

    def test_montos_y_ratios_tienen_su_piso(self):
        self.assertFalse(R.evaluar_cambio("usd", 40, 10)["apto"])
        self.assertTrue(R.evaluar_cambio("usd", 400, 300)["apto"])
        self.assertFalse(R.evaluar_cambio("pct", 5.0, 2.0, den_a=15, den_b=300)["apto"])
        self.assertTrue(R.evaluar_cambio("pct", 5.0, 2.0, den_a=150, den_b=300)["apto"])

    def test_sin_dato_no_es_cero(self):
        self.assertFalse(R.evaluar_cambio("n", None, 100)["apto"])
        self.assertFalse(R.evaluar_cambio("n", 100, None)["apto"])

    def test_a_igual_porcentaje_gana_el_de_mayor_volumen(self):
        top = R.top_tendencias([cand("chico", 24, 12, "a"), cand("grande", 2000, 1000, "b")])
        self.assertEqual([t["etiqueta"] for t in top][0], "grande")

    def test_una_metrica_por_familia_y_maximo_cinco(self):
        cs = [cand(f"m{i}", 200 + i, 100, f"f{i}") for i in range(8)] + [cand("m_dup", 900, 100, "f0")]
        top = R.top_tendencias(cs)
        self.assertEqual(len(top), 5)
        self.assertEqual(len({t["familia"] for t in top}), 5)

    def test_cambios_menores_al_umbral_se_descartan(self):
        self.assertEqual(R.top_tendencias([cand("x", 105, 100)]), [])


SENAL = {"estado": "completa", "cob": {"entradas": 10, "completas": 10, "no_coinciden": 0, "truncadas": 0, "con_errores": 0},
         "cob_areas": {"marketing": {}, "landing": {}, "crm": {}}, "consultas_con_error": 0, "controles_fallas": [], "rechazadas": [], "campanas_sin_clasificar": 0,
         "calificados_sin_asistencia": 0, "r1_sin_marcar_pct": 5.0, "sin_atribucion_pct": 2.0, "tracking_recortado": 0, "hist_correcciones_fuente": 0,
         "eva_cargado": True, "declaracion_habilitada": True, "joan_cargado": True, "pixel_desalineado": False, "vsl_sin_doble_conteo": True, "pre_post_reserva": True}


def senal(**kw):
    return {**{k: (dict(v) if isinstance(v, dict) else v) for k, v in SENAL.items()}, **kw}


class Calidad(unittest.TestCase):
    def estados(self, s):
        return {a: e for a, e, _ in R.calidad_departamentos(s)}

    def test_todo_en_orden_es_confiable(self):
        self.assertEqual(set(self.estados(senal()).values()), {R.CONFIABLE})

    def test_cada_departamento_aparece_una_vez(self):
        nombres = [a for a, _, _ in R.calidad_departamentos(senal())]
        self.assertEqual(len(nombres), len(set(nombres)))
        self.assertEqual(len(nombres), 6)

    def test_sin_eva_ni_joan_no_disponible(self):
        e = self.estados(senal(eva_cargado=False, joan_cargado=False))
        self.assertEqual(e["Finanzas (cobros reales, costos)"], R.NO_DISPONIBLE)
        self.assertEqual(e["Clientes y entrega"], R.NO_DISPONIBLE)

    def test_cobros_sin_declaracion_es_con_reservas(self):
        self.assertEqual(self.estados(senal(declaracion_habilitada=False))["Finanzas (cobros reales, costos)"], R.RESERVAS)

    def test_vsl_aproximado_y_pre_post_no_resuelto_se_declaran(self):
        e = self.estados(senal(vsl_sin_doble_conteo=False, pre_post_reserva=False))
        self.assertEqual(e["Landing y VSL"], R.RESERVAS)
        self.assertEqual(e["Atribución"], R.RESERVAS)

    def test_cobertura_incompleta_marca_su_area(self):
        s = senal()
        s["cob_areas"]["marketing"] = {"no_coinciden": 2}
        self.assertEqual(self.estados(s)["Marketing pago (Meta)"], R.RESERVAS)
        self.assertEqual(self.estados(s)["CRM y embudo comercial"], R.CONFIABLE)


class Departamentos(unittest.TestCase):
    def test_una_metrica_rechazada_del_crm_no_se_carga_a_marketing(self):
        e = {a: (st, m) for a, st, m in R.calidad_departamentos(senal(rechazadas=["conv_calif"]))}
        self.assertEqual(e["Marketing pago (Meta)"][0], R.CONFIABLE)
        self.assertEqual(e["CRM y embudo comercial"][0], R.RESERVAS)
        self.assertIn("conv_calif", e["CRM y embudo comercial"][1])

    def test_rechazadas_de_gasto_y_de_cobros_van_a_su_area(self):
        self.assertEqual(R.depto_de_metrica("cpc_enlace_ci"), "Marketing pago (Meta)")
        self.assertEqual(R.depto_de_metrica("saldo_pendiente_corte"), "Finanzas (cobros reales, costos)")
        self.assertEqual(R.depto_de_metrica("play_propio_pct"), "Landing y VSL")
        self.assertEqual(R.depto_de_metrica("r1_real"), "CRM y embudo comercial")


class Incidentes(unittest.TestCase):
    def test_sin_problemas_no_hay_incidentes(self):
        self.assertEqual(R.incidentes(senal()), [])

    def test_maximo_cinco_y_los_controles_en_falla_van_primero(self):
        s = senal(controles_fallas=["texto vs tabla"], rechazadas=["conv_calif"], cob={"entradas": 9, "no_coinciden": 2}, consultas_con_error=3,
                  calificados_sin_asistencia=1, campanas_sin_clasificar=5, sin_atribucion_pct=17.0, hist_correcciones_fuente=4)
        inc = R.incidentes(s)
        self.assertEqual(len(inc), 5)
        self.assertIn("Control automático en falla", inc[0])

    def test_una_incidencia_no_se_marca_resuelta(self):
        for t in R.incidentes(senal(controles_fallas=["x"], rechazadas=["y"])):
            self.assertNotIn("resuelt", t.lower())


class Pendientes(unittest.TestCase):
    def test_orden_eva_antes_que_joan_antes_que_accesos_y_resueltos_fuera(self):
        p = [{"item": "tec", "estado": "pendiente de datos externos", "responsable": "Responsable técnico: x"},
             {"item": "acc", "estado": "bloqueado por acceso", "responsable": "JuanFran: autorizar"},
             {"item": "joan", "estado": "parcial", "responsable": "Joan: mapa"},
             {"item": "eva", "estado": "parcial", "responsable": "Eva: cobros"},
             {"item": "ok", "estado": "resuelto", "responsable": "Eva"}]
        self.assertEqual([x["item"] for x in R.pendientes_prioritarios(p)], ["eva", "joan", "acc", "tec"])

    def test_maximo_cinco(self):
        p = [{"item": str(i), "estado": "parcial", "responsable": "Joan"} for i in range(9)]
        self.assertEqual(len(R.pendientes_prioritarios(p)), 5)


class AccesosMeta(unittest.TestCase):
    def test_conteo_total_con_campanas_y_conjuntos_conocidos(self):
        filas, total, _ = PEND.lista_accesos_meta(3, 7)
        self.assertEqual(total, 6 + 3 + 2 * 7)
        self.assertEqual(sum(f["consultas"] for f in filas), total)

    def test_sin_conteo_no_inventa_total(self):
        _, total, _ = PEND.lista_accesos_meta(None, None)
        self.assertIsNone(total)

    def test_lo_que_dispara_eventos_no_esta_en_las_lecturas(self):
        puras = {x[0] for x in PEND.LECTURA_PURA}
        no = {x[0] for x in PEND.PUEDEN_DISPARAR_EVENTOS}
        self.assertEqual(puras & no, set())
        for op in ("probar_capi_meta", "verificar_pagina_pixel", "contar_eventos_prueba", "ver_diagnostico_landing"):
            self.assertIn(op, no)

    def test_ninguna_lectura_pedida_escribe_ni_propone(self):
        for op, metodo, *_ in PEND.LECTURA_PURA:
            self.assertEqual(metodo, "GET")
            self.assertFalse(op.startswith(("proponer_", "enviar_", "borrar_", "editar_", "elegir_", "probar_")), op)

    def test_el_extractor_no_llama_ninguna_de_estas_operaciones(self):
        """Importa el módulo y compara las RUTAS de la lista cerrada de operaciones contra las rutas de las operaciones externas / que disparan eventos."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("mako_extract_t", AQUI / "mako_extract.py")
        X = importlib.util.module_from_spec(spec)
        sys.modules["mako_extract_t"] = X
        spec.loader.exec_module(X)
        usadas = {ruta for ruta, _ in X.OPS.values()}
        self.assertGreater(len(usadas), 10)           # el recorrido no es vacío
        prohibidas = {x[2] for x in PEND.LECTURA_PURA if x[2].startswith("/")} | {x[2] for x in PEND.PUEDEN_DISPARAR_EVENTOS}
        self.assertGreater(len(prohibidas), 8)
        self.assertEqual(usadas & prohibidas, set())
        self.assertFalse([r for r in usadas if "/ads/estado" in r or "prueba-capi" in r or "/pixel/verificacion" in r or "pixeles" in r])


if __name__ == "__main__":
    unittest.main()
