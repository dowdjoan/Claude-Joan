"""V4-a2: capa normalizada (mako_norm), conciliaciones, rechazo de métricas y control del reporte renderizado. Datos 100% sintéticos."""
import importlib.util
import sys
import unittest
from datetime import date
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
import mako_control as CTRL  # noqa: E402
import mako_norm as NORM  # noqa: E402
import mako_pendientes as PEND  # noqa: E402
import mako_v4 as V4  # noqa: E402

_spec = importlib.util.spec_from_file_location("mako_extract", AQUI / "mako_extract.py")
X = importlib.util.module_from_spec(_spec)
sys.modules["mako_extract"] = X
_spec.loader.exec_module(X)


class Clasif:
    def por_id(self, i):
        return {"100": "CI", "200": "P2P"}.get(str(i), "desconocido")


def tabla(filas, tot=None, fuera=0):
    return {"ok": True, "cols": [], "tot": tot or {}, "fuera": fuera, "filas": filas}


def fila(k, **v):
    return {"k": k, "c": k, "ref": k, "v": v}


class FakeD:
    def __init__(self):
        self.vent = {"ult28": (date(2030, 3, 5), date(2030, 4, 1)), "ult7": (date(2030, 3, 26), date(2030, 4, 1))}
        self.w = {"ult28": {}, "ult7": {}}
        self.estado = {}
        self.registro = [{"tipo": "dash", "etq": "a|x", "ok": True}, {"tipo": "dash", "etq": "b|x", "ok": True, "filtrada": True},
                         {"tipo": "op", "op": "ficha_lead", "ok": True}, {"tipo": "op", "op": "ficha_lead", "ok": False}]
        self.universo, self.tracking, self.reuniones = {}, {}, []
        self.cov = V4.Cobertura()

    def t(self, w, spec):
        r = self.w.get(w, {}).get(spec)
        return r if isinstance(r, dict) and r.get("ok") else None

    def tot(self, w, spec, col):
        t = self.t(w, spec)
        return X.n(t["tot"].get(col)) if t else None

    def op_json(self, w, op):
        return None

    def est_t(self, spec):
        return self.estado.get(spec)


def lead(i, alta, alta_utc=None, camp="100", ad="a1", calificado=True, etapa="ganado", cobrado=None):
    return {"id": i, "alta": alta, "alta_utc": alta_utc or alta, "etapa": etapa, "etapa_key": etapa, "estado": "abierto", "cobrado_usd": cobrado,
            "ficha": {"campana_id": camp, "anuncio_id": ad, "origen": camp, "calificado": calificado, "asistio_j1": True,
                      "fecha_agenda": "2030-03-01", "fecha_j1": "2030-03-02"}}


class TestConsultas(unittest.TestCase):
    def test_un_solo_contador(self):
        c = NORM.consultas(FakeD(), llamadas_http=6)
        self.assertEqual((c["total"], c["dashboard"], c["operaciones"], c["con_error"]), (4, 2, 2, 1))
        self.assertEqual(c["dashboard_filtradas"], 1)
        self.assertEqual(c["reintentos_http"], 2)
        self.assertEqual(c["por_operacion"], {"ficha_lead": 2})


class TestLeadsYBordes(unittest.TestCase):
    def test_lead_de_borde_utc_art_cae_en_ventanas_distintas(self):
        D = FakeD()
        D.universo = {1: lead(1, "2030-03-04", "2030-03-05"), 2: lead(2, "2030-03-10")}
        filas = NORM.leads(D, Clasif())
        b = NORM.bordes_utc_art(filas, D, ["ult28"])
        self.assertEqual([x["lead_id"] for x in b], [1])
        self.assertEqual(b[0]["cuenta_en"], "lista (UTC)")
        self.assertEqual([f["lead_id"] for f in NORM.leads_en(filas, D, "ult28")], [2])

    def test_no_guarda_nombres_ni_contactos(self):
        D = FakeD()
        D.universo = {1: lead(1, "2030-03-20")}
        D.tracking = {1: {"visitante": True, "visitas": 2, "eventos_n": 60, "eventos_tope": 60, "eventos_recortados": True, "anuncios_utm": ["a1"],
                          "utm_ultima": {"ts": "t", "utm": {"campana_id": "100", "anuncio_id": "a1"}}, "utm_primera": {"ts": "t0", "utm": {"campana_id": "100", "anuncio_id": "a1"}}}}
        f = NORM.leads(D, Clasif())[0]
        self.assertTrue(f["historial_recortado"].startswith("sí"))
        for k in f:
            self.assertNotIn(k, ("nombre", "email", "telefono"))
        self.assertEqual(f["visitante_id"], "no expuesto por MaKo")
        self.assertIn("no distinguible", f["autoplay"])


class TestCoincidencia(unittest.TestCase):
    def tr(self, pri, ult, ads):
        u = lambda a, c="100": {"ts": "t", "utm": {"anuncio_id": a, "campana_id": c}}
        return {"visitante": True, "utm_primera": u(pri), "utm_ultima": u(ult), "anuncios_utm": ads}

    def test_clases(self):
        c = NORM.coincidencia
        self.assertEqual(c("a1", "100", self.tr("a1", "a1", ["a1"]))[1], "coincide")
        self.assertEqual(c("a1", "100", self.tr("a1", "a2", ["a1", "a2"]))[1], "difiere: multi-toque")
        self.assertEqual(c("a3", "100", self.tr("a1", "a2", ["a1", "a2"]))[1], "difiere: misma campaña")
        self.assertEqual(c("a3", "999", self.tr("a1", "a2", ["a1", "a2"]))[1], "difiere: otra campaña")
        self.assertEqual(c("a3", "100", {"visitante": False})[1], "sin visitante")
        self.assertEqual(c(None, None, self.tr("a1", "a1", ["a1"]))[1], "sin declarado")


class TestConciliaciones(unittest.TestCase):
    def armar(self, gasto_ci=100.0, guion=90.0, lista_leads=2, dash_leads=2):
        D = FakeD()
        D.w["ult28"]["meta_total"] = tabla([], {"gasto": 150.0})
        D.w["ult28"]["meta_campana"] = tabla([fila("100", gasto=gasto_ci, campana="x"), fila("200", gasto=30.0), fila("300", gasto=20.0)])
        D.w["ult28"]["guion_retencion"] = tabla([fila("g1", gasto=guion)])
        D.w["ult28"]["crm_total"] = tabla([], {"leads": dash_leads})
        D.w["ult28"]["crm_anuncio"] = tabla([fila("a1", leads=1), fila("(sin dato)", leads=1)])
        D.universo = {1: lead(1, "2030-03-20"), 2: lead(2, "2030-03-21", camp=None, ad=None)}
        if lista_leads == 3:
            D.universo[3] = lead(3, "2030-03-22")
        D.cal = {}
        D.cov = V4.Cobertura()
        D.estado = {}
        ci = lambda D_, w, c: 100.0 if w == "ult28" else None
        N = {"consultas": NORM.consultas(D, 4)}
        N["leads"] = NORM.leads(D, Clasif())
        N["atribucion"] = {"ult28": NORM.atribucion(N["leads"], D, "ult28")}
        N["dimensiones"] = {"ult28": NORM.dimensiones(N["leads"], D, "ult28")}
        N["reuniones"] = NORM.reuniones_cobertura(D)
        N["finanzas"] = {"flujo": {}, "stock": {"pendiente_total": 321.5, "por_cliente_pendiente": 321.5, "por_urgencia": {}}}
        return D, N, ci

    def test_residuo_de_guiones_se_explicita(self):
        D, N, ci = self.armar()
        g = NORM.guiones(D, "ult28", 100.0)
        self.assertEqual(g["residuo_sin_guion"], 10.0)
        c = NORM.conciliaciones(D, N, ci, lambda D_, w: 30.0, lambda D_, w: 20.0, ["ult28"])
        ids = {x["id"]: x for x in c}
        self.assertEqual(ids["guion_ult28"]["estado"], "concilia")
        self.assertEqual(ids["cuenta_ult28"]["estado"], "concilia")

    def test_cuenta_que_no_cierra_se_rechaza(self):
        D, N, ci = self.armar()
        c = NORM.conciliaciones(D, N, ci, lambda D_, w: 30.0, lambda D_, w: 0.0, ["ult28"])
        x = {y["id"]: y for y in c}["cuenta_ult28"]
        self.assertEqual(x["estado"], "NO concilia")
        self.assertEqual(x["residuo"], -20.0)
        self.assertIn("gasto_ci", NORM.rechazadas(c))

    def test_lista_vs_dashboard_detecta_lead_de_mas(self):
        D, N, ci = self.armar(lista_leads=3)
        N["atribucion"] = {"ult28": NORM.atribucion(N["leads"], D, "ult28")}
        N["dimensiones"] = {"ult28": NORM.dimensiones(N["leads"], D, "ult28")}
        c = NORM.conciliaciones(D, N, ci, lambda D_, w: 30.0, lambda D_, w: 20.0, ["ult28"])
        x = {y["id"]: y for y in c}["leads_ult28"]
        self.assertEqual((x["estado"], x["residuo"]), ("NO concilia", 1))

    def test_rechazo_borra_el_valor_solo_en_su_ventana(self):
        D, N, ci = self.armar(lista_leads=3)
        N["atribucion"] = {"ult28": NORM.atribucion(N["leads"], D, "ult28")}
        N["dimensiones"] = {"ult28": NORM.dimensiones(N["leads"], D, "ult28")}
        N["conciliaciones"] = NORM.conciliaciones(D, N, ci, lambda D_, w: 30.0, lambda D_, w: 20.0, ["ult28"])
        MET = {"leads": {"ult28": (3, None, None), "ult7": (1, None, None)}}
        aplicado = NORM.rechazar(MET, N, list(D.vent))
        self.assertEqual(MET["leads"]["ult28"], (None, None, None))
        self.assertEqual(MET["leads"]["ult7"], (1, None, None))
        self.assertEqual(aplicado[0][:2], ("leads", "ult28"))


class TestFinanzasModeloUnico(unittest.TestCase):
    def test_flujo_y_stock_separados(self):
        D = FakeD()
        D.w["ult7"]["pagos_estado"] = tabla([fila("pendiente", monto=321.5, cobrado=0.0, pendiente=321.5, pagos=1, clientes=1)])
        D.w["ult7"]["revenue_total"] = tabla([], {"cuotas_cobradas": 0, "cuotas_pendientes": 1, "pendiente": 321.5})
        D.w["ult28"]["pagos_estado"] = tabla([])
        D.w["ult28"]["revenue_total"] = tabla([], {"cuotas_cobradas": 0, "cuotas_pendientes": 0, "pendiente": 0.0})
        D.estado = {"cobranza_urgencia": {"ok": True, "cols": [], "tot": {"pendiente": 321.5, "clientes": 1}, "filas": [fila("Vencida", pendiente=321.5, clientes=1)]},
                    "cobranza_cliente": {"ok": True, "cols": [], "tot": {}, "filas": [fila("c1", pendiente=321.5)]}}
        F = NORM.finanzas(D, ["ult7", "ult28"])
        self.assertEqual(F["flujo"]["ult7"]["pendiente_de_cuotas_de_la_ventana"], 321.5)
        self.assertEqual(F["flujo"]["ult28"]["pendiente_de_cuotas_de_la_ventana"], 0.0)   # ventana sin cuotas: el stock no se cuela
        self.assertEqual(F["stock"]["pendiente_total"], 321.5)
        self.assertEqual(F["stock"]["por_cliente_pendiente"], 321.5)


class TestPendientes(unittest.TestCase):
    def test_estados_validos_y_sin_operaciones_externas_llamadas(self):
        D = FakeD()
        N = {"conciliaciones": []}
        m = PEND.matriz(D, N)
        self.assertTrue(m)
        for x in m:
            self.assertIn(x["estado"], PEND.ESTADOS)
        textos = " ".join(x["operacion"] for x in m if x["estado"] == PEND.ACCESO)
        self.assertIn("ver_estado_meta", textos)
        self.assertIn("probar_capi_meta", PEND.OPS_EXTERNAS_NO_LLAMADAS)
        # ninguna operación externa ni que dispare eventos está en la lista cerrada del extractor
        for op in PEND.OPS_EXTERNAS_NO_LLAMADAS:
            self.assertNotIn(op, X.OPS)
        self.assertNotIn("verificar_pagina_pixel", X.OPS)


class TestControlDelReporte(unittest.TestCase):
    def md(self, a, b):
        return ("## A. Resumen\n\n| Métrica | Ayer | 7 días | 28 días | Mes actual |\n|---|---|---|---|---|\n| Leads nuevos | 2 | 7 | %s | 11 |\n\n"
                "## 2. Tablero\n\n| Métrica | Ayer | 7 días | 7 prev | Δ7 | %%7 | 28 días | Mes |\n|---|---|---|---|---|---|---|---|\n| Leads nuevos | 2 | 7 | 9 | -2 | -22.2%% | %s | 11 |\n" % (a, b))

    def test_misma_metrica_con_dos_valores_se_detecta(self):
        malo = CTRL.conflictos(self.md("17", "16"), ["Leads nuevos"])
        self.assertEqual(len(malo), 1)
        self.assertEqual(malo[0]["ventana"], "28 días")
        self.assertEqual(CTRL.conflictos(self.md("16", "16"), ["Leads nuevos"]), [])

    def test_frases_prohibidas(self):
        self.assertTrue(CTRL.frases("Los anuncios sin campaña conocida se asumen de CI"))
        self.assertTrue(CTRL.frases("la que MaKo cuenta como cierre"))
        self.assertTrue(CTRL.frases("CAC real: USD 120"))
        self.assertTrue(CTRL.frases("close rate real 12.5%"))
        self.assertFalse(CTRL.frases("CAC, ROAS y close rate reales: no calculables (rechazados)."))
        self.assertFalse(CTRL.frases("2026-10-14 · «Cierre ganado» (texto de MaKo)"))

    def test_numeracion_duplicada(self):
        self.assertEqual(CTRL.numeracion("## 6.1 A\n\n## 6.1 B\n"), ["6.1"])
        self.assertEqual(CTRL.numeracion("### 6.1 A\n\n## 6.2 B\n"), [])

    def test_numero_formato_del_reporte(self):
        self.assertEqual(CTRL.numero("1,242.12"), 1242.12)
        self.assertEqual(CTRL.numero("**12.5%**"), 12.5)
        self.assertIsNone(CTRL.numero("sin dato"))



class TestMapaDeRechazo(unittest.TestCase):
    def test_todo_nombre_afectado_se_resuelve_a_metricas_del_tablero(self):
        import re
        fuente = (AQUI / "mako_norm.py").read_text(encoding="utf-8")
        nombres = set()
        for m in re.finditer(r'metricas=\[([^\]]*)\]', fuente):
            nombres |= set(re.findall(r'"([a-z0-9_]+)"', m.group(1)))
        nombres.discard("r1_")
        nombres |= {"r1_programadas", "r1_realizadas", "r1_no_vino", "r1_sin_marcar"}   # los arma el bucle de R1 con "r1_" + clave
        claves_met = {m_["clave"] for m_ in X.METRICAS}
        for nombre in nombres:
            self.assertIn(nombre, NORM.MAPA_METRICAS, f"«{nombre}» no está en MAPA_METRICAS")
            for k in NORM.MAPA_METRICAS[nombre]:
                self.assertIn(k, claves_met, f"«{nombre}» apunta a una métrica inexistente: {k}")

    def test_rechazo_alcanza_los_ratios_derivados(self):
        MET = {k: {"ult28": (5, 1, 1)} for k in ("gasto_ci", "cpc_enlace_ci", "cpm_ci", "leads", "calif_alta", "conv_calif")}
        N = {"conciliaciones": [{"id": "cuenta_ult28", "titulo": "t", "estado": "NO concilia", "residuo": 3.0, "metricas_afectadas": ["gasto_ci"]},
                                {"id": "leads_ult28", "titulo": "t", "estado": "NO concilia", "residuo": 1, "metricas_afectadas": ["leads"]}]}
        NORM.rechazar(MET, N, ["ult28", "ult7"])
        for k in ("gasto_ci", "cpc_enlace_ci", "cpm_ci", "leads"):
            self.assertEqual(MET[k]["ult28"], (None, None, None), k)
        for k in ("calif_alta", "conv_calif"):   # no afectadas por estas dos identidades
            self.assertEqual(MET[k]["ult28"], (5, 1, 1), k)


if __name__ == "__main__":
    unittest.main()
