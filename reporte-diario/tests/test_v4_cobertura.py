"""Pruebas sintéticas de la V4 (sin red, sin datos reales, sin eventos ni reservas).

Ejecutar:  python3 -m unittest discover -s reporte-diario/tests -v
"""
import sys
import unittest
from datetime import date
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
import mako_v4 as V4  # noqa: E402


CFG = {"campanas": {"1": {"negocio": "CI"}, "2": {"negocio": "P2P"}}}


class DatosFalsos:
    """Imita lo mínimo de Datos que usan partir_meta y conciliar_leads."""

    def __init__(self, vent, w):
        self.vent, self.w = vent, {w: {}}

    def t(self, w, spec):
        r = self.w.get(w, {}).get(spec)
        return r if isinstance(r, dict) and r.get("ok") else None

    def filas(self, w, spec):
        t = self.t(w, spec)
        return t["filas"] if t else []


def fila(k, ref, **v):
    return {"k": k, "c": k, "ref": ref, "v": v}


class ClienteFalso:
    """Un Dashboard con tope de 50 filas y sin paginación. ads: [(ad_id, nombre, campana, conjunto, gasto)]"""

    def __init__(self, ads):
        self.ads = ads
        self.llamadas = []

    def dash(self, spec, desde, hasta, etq=None):
        self.llamadas.append(etq)
        f = {x["campo"]: set(x["valores"]) for x in (spec.get("filtros") or [])}
        sel = [a for a in self.ads if ("campana" not in f or a[2] in f["campana"]) and ("conjunto" not in f or a[3] in f["conjunto"])]
        dim = spec["dim"]
        if dim == "anuncio":
            filas = [fila(a[1], a[0], gasto=a[4], anuncios=1, impresiones=100, clics=1, leads=0, agendas=0, vistas_landing=0) for a in sel]
        else:
            grupos = {}
            for a in sel:
                g = grupos.setdefault(a[3], [0.0, set()])
                g[0] += a[4]
                g[1].add(a[0])
            filas = [fila(k, "set-" + k, gasto=g[0], anuncios=len(g[1]), impresiones=0, clics=0, leads=0, agendas=0, vistas_landing=0) for k, g in grupos.items()]
        filas.sort(key=lambda r: -r["v"]["gasto"])
        return {"ok": True, "cols": V4.META7.split(","), "tot": {}, "fuera": max(0, len(filas) - V4.LIM), "filas": filas[:V4.LIM]}


class TestClasificador(unittest.TestCase):
    def test_desconocido_por_defecto(self):
        c = V4.Clasificador(CFG)
        c.registrar("9", "Campaña nueva")
        self.assertEqual(c.por_id("9"), V4.DESC)
        self.assertEqual(c.por_nombre("Campaña nueva"), V4.DESC)
        self.assertIn("9", c.sin_regla)

    def test_el_nombre_nunca_decide(self):
        c = V4.Clasificador(CFG)
        c.registrar("7", "Reto P2P nuevo")      # nombre con P2P pero ID sin regla
        self.assertEqual(c.por_id("7"), V4.DESC)
        self.assertEqual(c.pista_nombre("Reto P2P nuevo"), V4.P2P)  # pista, no decisión
        c.registrar("2", "Campaña de otro nombre")   # ID P2P con nombre sin «P2P»
        self.assertEqual(c.por_id("2"), V4.P2P)

    def test_nombre_con_dos_negocios_es_desconocido(self):
        c = V4.Clasificador(CFG)
        c.registrar("1", "Misma")
        c.registrar("2", "Misma")
        self.assertEqual(c.por_nombre("Misma"), V4.DESC)

    def test_paginas(self):
        c = V4.Clasificador({"paginas": {"gracias": ["/gracias"], "reglas": [{"contiene": "ci.example", "negocio": "CI"}]}})
        self.assertEqual(c.pagina("https://ci.example/gracias"), "gracias")
        self.assertEqual(c.pagina("https://ci.example/"), V4.CI)
        self.assertEqual(c.pagina("https://otro.example/"), V4.DESC)


class TestParticionMeta(unittest.TestCase):
    def armar(self, ads, camp_rows):
        vent = {"ult28": (date(2026, 1, 1), date(2026, 1, 28))}
        D = DatosFalsos(vent, "ult28")
        gasto = sum(a[4] for a in ads)
        D.w["ult28"]["meta_total"] = {"ok": True, "tot": {"gasto": gasto}, "filas": [], "fuera": 0}
        D.w["ult28"]["meta_campana"] = {"ok": True, "tot": {}, "fuera": 0, "filas": camp_rows}
        return D

    def test_recupera_mas_de_50_anuncios_y_clasifica_por_id(self):
        ads = [(f"a{i}", f"anuncio {i}", "Camp CI", f"cj{i % 3}", 10.0 + i * 0.01) for i in range(120)]
        ads += [("p1", "anuncio p2p", "Camp P2P", "cjp", 5.0)]
        camp = [fila("Camp CI", "1", gasto=sum(a[4] for a in ads if a[2] == "Camp CI"), anuncios=120),
                fila("Camp P2P", "2", gasto=5.0, anuncios=1)]
        D = self.armar(ads, camp)
        cov, cl = V4.Cobertura(), V4.Clasificador(CFG)
        V4.partir_meta(ClienteFalso(ads), D, cov, cl, ["ult28"])
        filas = D.filas("ult28", "meta_anuncio")
        self.assertEqual(len(filas), 121)
        self.assertEqual(len({f["ref"] for f in filas}), 121)
        self.assertTrue(D.t("ult28", "meta_anuncio")["completa"])
        self.assertEqual(D.t("ult28", "meta_anuncio")["fuera"], 0)
        self.assertEqual(sum(1 for f in filas if f["neg"] == V4.P2P), 1)
        self.assertEqual(sum(1 for f in filas if f["neg"] == V4.CI), 120)
        self.assertEqual(cov.resumen()["truncadas"], 0)

    def test_si_no_se_puede_recuperar_no_se_declara_completa(self):
        ads = [(f"a{i}", f"anuncio {i}", "Camp CI", "cj", 10.0) for i in range(80)]   # un solo conjunto de 80 anuncios
        camp = [fila("Camp CI", "1", gasto=800.0, anuncios=80)]
        D = self.armar(ads, camp)
        cov, cl = V4.Cobertura(), V4.Clasificador(CFG)
        V4.partir_meta(ClienteFalso(ads), D, cov, cl, ["ult28"])
        t = D.t("ult28", "meta_anuncio")
        self.assertFalse(t["completa"])
        self.assertGreater(t["fuera"], 0)
        self.assertGreater(cov.resumen()["truncadas"] + cov.resumen()["no_coinciden"], 0)

    def test_campana_desconocida_no_es_ci(self):
        ads = [("x1", "anuncio x", "Camp nueva", "cj", 7.0)]
        camp = [fila("Camp nueva", "99", gasto=7.0, anuncios=1)]
        D = self.armar(ads, camp)
        V4.partir_meta(ClienteFalso(ads), D, V4.Cobertura(), V4.Clasificador(CFG), ["ult28"])
        self.assertEqual(D.filas("ult28", "meta_anuncio")[0]["neg"], V4.DESC)


class TestConciliacion(unittest.TestCase):
    def test_categorias_suman_el_universo(self):
        vent = {"ult7": (date(2026, 1, 1), date(2026, 1, 7))}
        D = DatosFalsos(vent, "ult7")
        cl = V4.Clasificador(CFG)
        D.w["ult7"]["meta_anuncio"] = {"ok": True, "tot": {}, "fuera": 0, "filas": [
            dict(fila("ad con gasto", "A1", gasto=10), neg=V4.CI), dict(fila("ad p2p", "A2", gasto=3), neg=V4.P2P)]}
        D.w["ult7"]["crm_total"] = {"ok": True, "tot": {"leads": 7}, "filas": [], "fuera": 0}
        D.w["ult7"]["crm_anuncio"] = {"ok": True, "tot": {}, "fuera": 0, "filas": [
            fila("A1", None, leads=2), fila("A9", None, leads=1), fila("(sin dato)", None, leads=4)]}
        D.universo = {
            1: {"id": 1, "alta": "2026-01-02", "ficha": {"anuncio_id": "A1", "campana_id": "1", "origen": "1"}},
            2: {"id": 2, "alta": "2026-01-03", "ficha": {"anuncio_id": "A1", "campana_id": "1", "origen": "1"}},
            3: {"id": 3, "alta": "2026-01-03", "ficha": {"anuncio_id": "A2", "campana_id": "2", "origen": "2"}},
            4: {"id": 4, "alta": "2026-01-04", "ficha": {"anuncio_id": "A9", "campana_id": "1", "origen": "1"}},
            5: {"id": 5, "alta": "2026-01-05", "ficha": {"origen": "calcom"}},
            6: {"id": 6, "alta": "2026-01-05", "ficha": {"origen": "landing"}},
            7: {"id": 7, "alta": "2026-01-06", "ficha": {"origen": "123"}},
            8: {"id": 8, "alta": "2025-12-01", "ficha": {"origen": "calcom"}},   # fuera de la ventana
        }
        c = V4.conciliar_leads(D, "ult7", cl)
        self.assertEqual(c["universo_lista"], 7)
        self.assertEqual(c["suma_categorias"], 7)
        claves = {x["clave"]: x["n"] for x in c["categorias"]}
        self.assertEqual(claves["anuncio_con_gasto_CI"], 2)
        self.assertEqual(claves["anuncio_con_gasto_P2P"], 1)
        self.assertEqual(claves["anuncio_sin_fila_CI"], 1)
        self.assertEqual(claves["sin_atribucion_calcom"], 1)
        self.assertEqual(c["dashboard_por_anuncio"]["suma_filas_mas_sin_dato"], 7)
        self.assertEqual(c["dif_lista_vs_dashboard"], 0)


if __name__ == "__main__":
    unittest.main()
