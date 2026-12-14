"""Ajustes de mantenimiento posteriores al cierre V4: claves únicas del CSV completo, costo por lead atribuido, captura vs reserva, series diarias,
publicidad parcial de Eva vs Meta, cohortes de CAC/ROAS, informe de validación y entrega completa del manifiesto. Datos 100 % sintéticos."""
import csv
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
import mako_entrega as ENT  # noqa: E402
import mako_extract as X  # noqa: E402
import mako_historia as H  # noqa: E402
import mako_ingesta as ING  # noqa: E402
import mako_norm as N  # noqa: E402
import mako_v4 as V4  # noqa: E402
import mako_validacion as VAL  # noqa: E402

D0, H0, HOY = date(2026, 6, 1), date(2026, 6, 30), date(2026, 7, 5)


def contrato(i, f, monto, tipo="inicial", opo=None):
    return {"contrato_id": f"c{i}", "cliente_id": f"cl{i}", "oportunidad_id": opo, "fecha_contrato": f, "tipo": tipo, "monto_contratado": monto, "moneda": "USD",
            "descuento": None, "duracion_meses": None, "recurrente": None}


def pago(i, cid, monto, f, estado="pagado"):
    return {"pago_id": f"p{i}", "contrato_id": cid, "fecha_vencimiento": f, "fecha_pago": f if estado == "pagado" else None, "monto": monto, "moneda": "USD",
            "tipo": "primer_pago", "estado": estado, "reembolso_monto": None}


def costo(i, f, cat, monto, origen=None, id_origen=None):
    return {"costo_id": f"k{i}", "fecha": f, "categoria": cat, "monto": monto, "moneda": "USD", "cliente_id": None, "contrato_id": None, "nota": None,
            "origen": origen, "id_origen": id_origen}


def opo(i, canal):
    return {"oportunidad_id": f"o{i}", "canal": canal}


# --------------------------------------------------------------------------------------------- claves únicas en el CSV completo
class ClavesUnicas(unittest.TestCase):
    def test_nombres_repetidos_reciben_sufijo_y_la_primera_conserva_su_clave(self):
        filas = [{"k": "A"}, {"k": "B"}, {"k": "A"}, {"k": "A"}]
        self.assertEqual([k for k, _ in X.claves_unicas(filas)], ["A", "B", "A [#2]", "A [#3]"])

    def test_el_csv_con_claves_repetidas_se_detecta(self):
        with tempfile.TemporaryDirectory() as t:
            r = Path(t) / "datos-completo-2030-01-01.csv"
            with open(r, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["ventana", "fuente", "tipo", "clave", "metrica", "valor", "numerador", "denominador"])
                w.writerow(["ult90", "meta_anuncio", "fila", "X", "gasto", 1, "", ""])
                w.writerow(["ult90", "meta_anuncio", "fila", "X", "gasto", 2, "", ""])
                w.writerow(["ult90", "meta_anuncio", "fila", "Y", "gasto", 2, "", ""])
            self.assertEqual(V4.claves_repetidas_csv(r), 1)
            self.assertTrue(any("repetidas" in p for p in V4.verificar_salidas(t, "2030-01-01", ["datos-completo"])))

    def test_el_csv_generado_no_tiene_claves_repetidas_con_anuncios_homonimos(self):
        class T(dict):
            pass
        D = type("D", (), {})()
        D.vent = {}
        D.w = {"ult90": {"meta_anuncio": {"ok": True, "cols": ["gasto"], "tot": {"gasto": 3}, "filas": [{"k": "Mismo", "v": {"gasto": 1}}, {"k": "Mismo", "v": {"gasto": 2}}]}}}
        D.estado, D.reuniones, D.pipeline = {}, [], []
        X_serie = X.serie_dia
        X.serie_dia = lambda _D: {}
        try:
            with tempfile.TemporaryDirectory() as t:
                r = Path(t) / "datos-completo-2030-01-01.csv"
                with open(r, "w", newline="", encoding="utf-8") as fh:
                    w = csv.writer(fh)
                    w.writerow(["ventana", "fuente", "tipo", "clave", "metrica", "valor", "numerador", "denominador"])
                    w.writerows(x for x in X.filas_csv(D, {m["clave"]: {} for m in X.METRICAS}))
                self.assertEqual(V4.claves_repetidas_csv(r), 0)
        finally:
            X.serie_dia = X_serie
        self.assertEqual(X.duplicados_resueltos(D)[0]["apariciones"], 2)


# --------------------------------------------------------------------------------------------- costo por lead atribuido
class CostoPorLeadAtribuido(unittest.TestCase):
    def test_la_etiqueta_advierte_que_puede_sobreestimar(self):
        et = {m["clave"]: m["etiqueta"] for m in X.METRICAS}
        self.assertIn("SOBREESTIMAR", et["costo_lead_atrib_ci"])
        self.assertIn("sin atribución", et["costo_lead_atrib_ci"])
        self.assertIn("cota inferior", et["costo_lead_cota_inf_ci"])

    def test_la_cota_inferior_suma_los_leads_sin_campana_al_denominador(self):
        class D:
            def t(self, w, spec):
                return {"fuera": 0, "filas": [{"k": "CAMP-CI", "v": {"leads": 30}}, {"k": "(sin dato)", "v": {"leads": 6}}]}
        self.assertEqual(X.crm_sin_campana(D(), "ult28", "leads"), 6)
        self.assertEqual(X.sum_n(30, 6), 36)
        self.assertIsNone(X.sum_n(30, None))     # desconocido ≠ cero
        # con inversión 360: atribuido 360/30 = 12 (sobreestima), cota inferior 360/36 = 10
        self.assertEqual(X.r_(360.0, 30)[0], 12.0)
        self.assertEqual(X.r_(360.0, X.sum_n(30, 6))[0], 10.0)

    def test_tabla_truncada_no_da_cero(self):
        class D:
            def t(self, w, spec):
                return {"fuera": 5, "filas": []}
        self.assertIsNone(X.crm_sin_campana(D(), "ult28", "leads"))


# --------------------------------------------------------------------------------------------- captura de datos vs reserva confirmada
def pv(ts, a):
    return {"ts": ts, "u": True, "c": "C1", "a": a}


class CapturaVsReserva(unittest.TestCase):
    def test_la_hora_de_captura_manda_aunque_la_reserva_sea_un_dia_despues(self):
        t = {"visitante": True, "dejo_datos_ts": "2030-03-10T12:00:00+00:00",
             "pv_compacto": [pv("2030-03-10T11:00:00+00:00", "A1"), pv("2030-03-10T18:00:00+00:00", "A2"), pv("2030-03-11T09:00:00+00:00", "A3")]}
        i = N.interacciones_vs_captura(t, "2030-03-11")      # día de alta posterior: no se usa porque hay hora exacta de captura
        self.assertEqual([p["a"] for p in i["previas"]], ["A1"])
        self.assertEqual([p["a"] for p in i["posteriores"]], ["A2", "A3"])    # entre la captura y la reserva ya es posterior: no explica la adquisición
        self.assertEqual(i["tipo_referencia"], "captura con hora")
        self.assertIn("no es el momento de la reserva", i["referencia"])

    def test_sin_hora_de_captura_se_usa_el_dia_de_alta_y_el_mismo_dia_no_se_ordena(self):
        t = {"visitante": True, "dejo_datos_ts": None,
             "pv_compacto": [pv("2030-03-09T10:00:00+00:00", "A1"), pv("2030-03-10T08:00:00+00:00", "A2"), pv("2030-03-11T08:00:00+00:00", "A3")]}
        i = N.interacciones_vs_captura(t, "2030-03-10")
        self.assertEqual(i["tipo_referencia"], "día de alta")
        self.assertEqual([p["a"] for p in i["previas"]], ["A1"])
        self.assertEqual([p["a"] for p in i["mismo_dia"]], ["A2"])

    def test_sin_captura_ni_alta_no_se_usa_la_reserva_como_corte(self):
        t = {"visitante": True, "dejo_datos_ts": None, "pv_compacto": [pv("2030-03-09T10:00:00+00:00", "A1")]}
        i = N.interacciones_vs_captura(t, None)
        self.assertFalse(i["determinable"])

    def test_la_columna_de_trazabilidad_se_llama_referencia_captura(self):
        self.assertIn("referencia_captura", Path(AQUI / "mako_extract.py").read_text(encoding="utf-8"))
        self.assertNotIn("referencia_reserva", Path(AQUI / "mako_extract.py").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------------------------- series diarias en la próxima ejecución
def kpi_con_serie(ruta, serie, ayer="2030-02-02"):
    """kpi mínimo pero válido para el historial: ventana «ayer» + 30 métricas + serie diaria."""
    with open(ruta, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ventana", "fuente", "tipo", "clave", "metrica", "valor", "numerador", "denominador"])
        w.writerow(["ayer", "ventana", "fechas", "periodo", "desde", ayer, "", ""])
        w.writerow(["ayer", "ventana", "fechas", "periodo", "hasta", ayer, "", ""])
        for i in range(30):
            w.writerow(["ayer", "metrica", "bloque", f"m{i}", "valor", i, "", ""])
        for iso, campos in sorted(serie.items()):
            for c, v in campos.items():
                w.writerow(["serie", "serie_dia", "fila", iso, c, v, "", ""])


class SeriesDiarias(unittest.TestCase):
    def _hist(self, previa, hoy, corte_previo="2030-02-03", corte_hoy=date(2030, 2, 4)):
        with tempfile.TemporaryDirectory() as t:
            c = Path(t) / corte_previo
            c.mkdir()
            kpi_con_serie(c / f"kpi-{corte_previo}.csv", previa)
            (c / f"manifest-{corte_previo}.json").write_text(json.dumps({"extractor": "4.0-cierre", "fecha_corte": corte_previo, "generado": f"{corte_previo}T07:00:00-03:00"}), encoding="utf-8")
            ventanas = {"ayer": (date(2030, 2, 3), date(2030, 2, 3))}
            return H.analizar(Path(t), corte_hoy, {}, ventanas, hoy, "4.0-cierre")

    def test_mismos_dias_se_comparan_y_el_dia_posterior_es_informacion_nueva(self):
        previa = {f"2030-02-0{d}": {"cuenta": 10.0 + d} for d in (1, 2)}
        hoy = {"2030-02-01": {"cuenta": 11.0}, "2030-02-02": {"cuenta": 12.0}, "2030-02-03": {"cuenta": 99.0}}
        h = self._hist(previa, hoy)
        s = h["comparacion"]["serie"]
        self.assertEqual((s["comparadas"], s["identicas"], s["dias_nuevos"], s["diferencias"]), (2, 2, ["2030-02-03"], []))
        self.assertEqual(H.verificar_series(h, "2030-02-04")[0], "ok")

    def test_un_dia_corregido_por_la_fuente_se_clasifica_y_no_es_dia_nuevo(self):
        previa = {"2030-02-01": {"cuenta": 10.0}, "2030-02-02": {"cuenta": 20.0}}
        hoy = {"2030-02-01": {"cuenta": 10.0}, "2030-02-02": {"cuenta": 25.0}, "2030-02-03": {"cuenta": 5.0}}
        h = self._hist(previa, hoy)
        d = h["comparacion"]["serie"]["diferencias"]
        self.assertEqual([(x["dia"], x["clase"]) for x in d], [("2030-02-02", "corrección de la fuente")])
        self.assertEqual(h["comparacion"]["serie"]["dias_nuevos"], ["2030-02-03"])

    def test_reporte_anterior_sin_serie_no_inventa_correcciones(self):
        h = self._hist({}, {"2030-02-01": {"cuenta": 10.0}})
        estado, txt = H.verificar_series(h, "2030-02-04")
        self.assertEqual(estado, "n/a")
        self.assertIn("información nueva", txt)

    def test_mas_dias_nuevos_que_dias_entre_cortes_es_REVISAR(self):
        previa = {"2030-02-01": {"cuenta": 1.0}}
        hoy = {"2030-02-01": {"cuenta": 1.0}, "2030-02-02": {"cuenta": 2.0}, "2030-02-03": {"cuenta": 3.0}, "2030-02-04": {"cuenta": 4.0}}
        h = self._hist(previa, hoy)
        self.assertEqual(H.verificar_series(h, "2030-02-04")[0], "REVISAR")

    def test_sin_previo_no_aplica(self):
        self.assertEqual(H.verificar_series({"estado": "sin_previo"}, "2030-02-04")[0], "n/a")


# --------------------------------------------------------------------------------------------- publicidad: carga parcial de Eva vs Meta
class PublicidadParcialDeEva(unittest.TestCase):
    def _r(self, costos, meta, declarada=False, completos=False):
        return ING.finanzas([contrato(1, date(2026, 6, 3), 1000.0)], [pago(1, "c1", 500.0, date(2026, 6, 3))], costos, D0, H0, HOY,
                            gasto_meta_usd=meta, costos_completos=completos, publicidad_declarada=declarada)["USD"]

    def test_una_carga_parcial_de_eva_no_sustituye_la_inversion_de_meta(self):
        r = self._r([costo(1, date(2026, 6, 10), "publicidad", 100.0)], 1000.0)
        self.assertEqual(r["publicidad_usada"], 1000.0)
        self.assertIn("Meta", r["publicidad_fuente"])
        self.assertEqual(r["publicidad_eva_parcial_no_usada"], 100.0)
        self.assertEqual(r["cac_publicitario"], 1000.0)
        self.assertEqual(r["roas_cobrado"], 0.5)

    def test_nunca_se_suman_eva_y_meta(self):
        r = self._r([costo(1, date(2026, 6, 10), "publicidad", 100.0)], 1000.0)
        self.assertNotEqual(r["publicidad_usada"], 1100.0)

    def test_si_eva_declara_la_publicidad_completa_reemplaza_a_meta(self):
        r = self._r([costo(1, date(2026, 6, 10), "publicidad", 900.0)], 1000.0, declarada=True)
        self.assertEqual(r["publicidad_usada"], 900.0)
        self.assertIn("Eva", r["publicidad_fuente"])
        self.assertEqual(r["diferencia_publicidad_eva_vs_meta"], -100.0)

    def test_costos_completos_implican_publicidad_declarada(self):
        r = self._r([costo(1, date(2026, 6, 10), "publicidad", 900.0)], 1000.0, completos=True)
        self.assertEqual(r["publicidad_usada"], 900.0)

    def test_sin_meta_eva_es_la_unica_fuente_y_se_rotula_parcial(self):
        r = self._r([costo(1, date(2026, 6, 10), "publicidad", 100.0)], None)
        self.assertEqual(r["publicidad_usada"], 100.0)
        self.assertIn("parcial", r["publicidad_fuente"])

    def test_filas_repetidas_por_origen_cuentan_una_vez(self):
        r = self._r([costo(1, date(2026, 6, 10), "publicidad", 900.0, "meta", "X1"), costo(2, date(2026, 6, 10), "publicidad", 900.0, "meta", "X1")], None, declarada=True)
        self.assertEqual(r["publicidad_usada"], 900.0)

    def test_el_margen_y_la_utilidad_usan_la_misma_publicidad_que_el_cac(self):
        r = self._r([costo(1, date(2026, 6, 10), "publicidad", 100.0), costo(2, date(2026, 6, 10), "fijo", 50.0)], 1000.0, completos=False)
        self.assertEqual(r["costos_por_categoria"]["publicidad"], 1000.0)


# --------------------------------------------------------------------------------------------- CAC y ROAS con cohortes y atribuciones compatibles
class CohortesCacRoas(unittest.TestCase):
    def _fin(self, contratos, pagos, oportunidades, publicidad=1000.0):
        return ING.finanzas(contratos, pagos, [costo(1, date(2026, 6, 10), "publicidad", publicidad)], D0, H0, HOY, costos_completos=False, publicidad_declarada=True,
                            oportunidades=oportunidades)["USD"]

    def test_cac_atribuido_solo_divide_por_clientes_de_anuncios(self):
        c = [contrato(1, date(2026, 6, 3), 1000.0, opo="o1"), contrato(2, date(2026, 6, 4), 1000.0, opo="o2"), contrato(3, date(2026, 6, 5), 1000.0, opo="o3")]
        r = self._fin(c, [], [opo(1, "anuncio"), opo(2, "anuncio"), opo(3, "outbound")])
        self.assertEqual(r["cac_publicitario"], 1000.0 / 3)               # todos los clientes (cualquier canal)
        self.assertEqual(r["cac_publicitario_atribuido"], 500.0)           # solo los 2 de anuncios
        self.assertEqual(r["clientes_nuevos_anuncio"], 2)

    def test_roas_de_cohorte_excluye_renovaciones_y_otros_canales(self):
        c = [contrato(1, date(2026, 6, 3), 1000.0, opo="o1"), contrato(2, date(2026, 6, 4), 5000.0, opo="o2"), contrato(3, date(2026, 6, 5), 9000.0, tipo="renovacion", opo="o1")]
        p = [pago(1, "c1", 500.0, date(2026, 6, 3)), pago(2, "c2", 2500.0, date(2026, 6, 4)), pago(3, "c3", 4000.0, date(2026, 6, 5))]
        r = self._fin(c, p, [opo(1, "anuncio"), opo(2, "outbound")])
        self.assertEqual(r["roas_contratado"], (1000 + 5000 + 9000) / 1000.0)    # flujo: todo lo contratado del período
        self.assertEqual(r["roas_contratado_cohorte"], 1000.0 / 1000.0)            # cohorte: solo el cliente nuevo que viene de anuncio
        self.assertEqual(r["roas_cobrado_cohorte"], 500.0 / 1000.0)                # solo lo cobrado de ESE cliente
        self.assertEqual(r["roas_cobrado"], (500 + 2500 + 4000) / 1000.0)

    def test_cobrado_de_la_cohorte_incluye_pagos_posteriores_a_la_ventana_hasta_hoy(self):
        c = [contrato(1, date(2026, 6, 3), 1000.0, opo="o1")]
        p = [pago(1, "c1", 500.0, date(2026, 6, 3)), pago(2, "c1", 500.0, date(2026, 7, 2))]    # el segundo pago es de julio (fuera de la ventana) y ≤ hoy
        r = self._fin(c, p, [opo(1, "anuncio")])
        self.assertEqual(r["roas_cobrado_cohorte"], 1.0)
        self.assertEqual(r["roas_cobrado"], 0.5)                                    # el flujo del período solo ve junio

    def test_cliente_sin_oportunidad_vinculada_no_inventa_el_canal(self):
        c = [contrato(1, date(2026, 6, 3), 1000.0, opo="o1"), contrato(2, date(2026, 6, 4), 1000.0, opo=None)]
        r = self._fin(c, [], [opo(1, "anuncio")])
        self.assertTrue(str(r["cac_publicitario_atribuido"]).startswith(ING.NC))
        self.assertIn("1 de 2", r["cac_publicitario_atribuido"])
        self.assertTrue(str(r["roas_contratado_cohorte"]).startswith(ING.NC))

    def test_sin_oportunidades_de_joan_no_hay_cac_atribuido(self):
        r = self._fin([contrato(1, date(2026, 6, 3), 1000.0, opo="o1")], [], None)
        self.assertIn("Joan no cargó", r["cac_publicitario_atribuido"])
        self.assertIsNone(r["clientes_nuevos_anuncio"])

    def test_ningun_cliente_nuevo_de_anuncios(self):
        r = self._fin([contrato(1, date(2026, 6, 3), 1000.0, opo="o1")], [], [opo(1, "referido")])
        self.assertIn("ningún cliente nuevo", r["roas_contratado_cohorte"])


# --------------------------------------------------------------------------------------------- informe de validación y entrega
class InformeDeValidacion(unittest.TestCase):
    MAN = {"extractor": "9.9-test", "generado": "2030-01-01T07:00:00-03:00", "estado_extraccion": "parcial", "llamadas": 1234, "errores": [], "control_reporte_ok": True,
           "cobertura": {"entradas": 50, "completas": 48, "truncadas": 0, "no_coinciden": 2, "con_errores": 0}, "consultas": {"dashboard": 600, "dashboard_filtradas": 50, "operaciones": 584},
           "consultas_truncadas_sin_recuperar": [], "conciliaciones": {"concilia": 9, "diferencia explicada": 0, "NO concilia": 1, "no verificable": 0}, "metricas_rechazadas": ["x"],
           "archivos_generados": ["a", "b"], "archivos_faltantes": [], "problemas_de_salidas": [], "pendientes": {"resuelto": 3, "parcial": 2}, "notas": []}

    def test_los_numeros_salen_de_los_datos_de_la_corrida(self):
        t = VAL.informe("2030-01-01", self.MAN, {"ejecutadas": 77, "ok": True, "fallas": 0, "errores": 0, "omitidas": 1, "salida": "OK"})
        self.assertIn("1234 llamadas", t)
        self.assertIn("77 ejecutadas", t)
        self.assertIn("48 de 50 completas", t)
        self.assertNotIn("776", t)
        self.assertNotIn("40/40", t)

    def test_pruebas_con_fallas_se_dicen(self):
        t = VAL.informe("2030-01-01", self.MAN, {"ejecutadas": 10, "ok": False, "fallas": 2, "errores": 0, "omitidas": 0, "salida": "FAILED"})
        self.assertIn("HAY FALLAS", t)

    def test_sin_carpeta_de_pruebas_se_informa_no_ejecutadas(self):
        with tempfile.TemporaryDirectory() as t:
            r = VAL.ejecutar_pruebas(t)
        self.assertIsNone(r["ejecutadas"])
        self.assertIn("no se ejecutaron", VAL.informe("2030-01-01", self.MAN, r))

    def test_analiza_la_salida_de_unittest(self):
        r = VAL.analizar_salida_pruebas("....\n----\nRan 12 tests in 0.1s\n\nOK (skipped=2)\n")
        self.assertEqual((r["ejecutadas"], r["ok"], r["omitidas"]), (12, True, 2))
        r = VAL.analizar_salida_pruebas("Ran 5 tests in 0.1s\n\nFAILED (failures=1, errors=2)\n")
        self.assertEqual((r["ok"], r["fallas"], r["errores"]), (False, 1, 2))


class EntregaDelManifiesto(unittest.TestCase):
    def _corrida(self, t, fecha="2030-01-01", extras=()):
        c = Path(t) / fecha
        c.mkdir()
        nombres = [f"{k}-{fecha}{V4.ext_de(k)}" for k in X.ARCHIVOS_V4]
        for n in nombres:
            if not n.startswith("manifest"):
                (c / n).write_text("x,y\n1,2\n" if n.endswith(".csv") else ("{}" if n.endswith(".json") else "texto"), encoding="utf-8")
        man = {"archivos_generados": nombres, "archivos_faltantes": [], "problemas_de_salidas": [],
               "archivos_detalle": ENT.huellas(c, [n for n in nombres if not n.startswith("manifest")])}
        (c / f"manifest-{fecha}.json").write_text(json.dumps(man), encoding="utf-8")
        return c, nombres

    def test_el_validacion_forma_parte_de_los_archivos_del_manifiesto(self):
        self.assertIn("validacion", X.ARCHIVOS_V4)
        self.assertEqual(V4.ext_de("validacion"), ".md")

    def test_entrega_completa_lista_todos_los_archivos_con_su_referencia(self):
        with tempfile.TemporaryDirectory() as t:
            c, nombres = self._corrida(t)
            p = ENT.plan(c, "2030-01-01", "final")
            self.assertTrue(p["ok"], p["problemas"])
            self.assertEqual(sorted(x["nombre"] for x in p["archivos"]), sorted(nombres))
            self.assertTrue(all(x["referencia"].startswith("sha256:") for x in p["archivos"]))
            self.assertIn("kpi-2030-01-01-final.csv", [x["nombre_drive"] for x in p["archivos"]])
            self.assertEqual(sorted(x["nombre"] for x in p["archivos"] if x["historial"]), ["kpi-2030-01-01.csv", "manifest-2030-01-01.json"])

    def test_falta_un_archivo_la_entrega_es_incompleta(self):
        with tempfile.TemporaryDirectory() as t:
            c, _ = self._corrida(t)
            (c / "finanzas-2030-01-01.csv").unlink()
            p = ENT.plan(c, "2030-01-01")
            self.assertFalse(p["ok"])
            self.assertTrue(any("finanzas" in m for m in p["problemas"]))

    def test_archivo_modificado_despues_del_manifiesto_se_detecta(self):
        with tempfile.TemporaryDirectory() as t:
            c, _ = self._corrida(t)
            (c / "kpi-2030-01-01.csv").write_text("otra,cosa\n", encoding="utf-8")
            self.assertTrue(any("huella" in m for m in ENT.plan(c, "2030-01-01")["problemas"]))

    def test_archivo_vacio_no_se_entrega(self):
        with tempfile.TemporaryDirectory() as t:
            c, _ = self._corrida(t)
            (c / "resumen-2030-01-01.md").write_text("", encoding="utf-8")
            self.assertFalse(ENT.plan(c, "2030-01-01")["ok"])

    def test_el_plan_nunca_incluye_archivos_internos(self):
        with tempfile.TemporaryDirectory() as t:
            c, _ = self._corrida(t)
            (c / "raw.json").write_text("{}")
            p = ENT.plan(c, "2030-01-01")
            self.assertNotIn("raw.json", [x["nombre"] for x in p["archivos"]])
            self.assertNotIn("datos.csv", [x["nombre"] for x in p["archivos"]])

    def test_sin_manifiesto_no_hay_entrega(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertFalse(ENT.plan(Path(t), "2030-01-01")["ok"])


if __name__ == "__main__":
    unittest.main()
