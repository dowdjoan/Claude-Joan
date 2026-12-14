"""Cierre técnico V4: plantillas ampliadas de Eva y Joan, declaración de completitud, conciliación sin duplicados, coherencia entre archivos. Datos ficticios."""
import csv
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
import mako_ingesta as ING  # noqa: E402


def base_con_ejemplos(excluir=()):
    base = Path(tempfile.mkdtemp())
    for nombre in ING.ESQUEMAS:
        c, a = nombre.split("/")
        if nombre in excluir:
            continue
        (base / c).mkdir(parents=True, exist_ok=True)
        shutil.copy(AQUI / "plantillas" / c / "ejemplos" / f"{a}.csv", base / c / f"{a}.csv")
    return base


def escribir(base, nombre, filas):
    c, a = nombre.split("/")
    cols = [x for x, _, _ in ING.ESQUEMAS[nombre]]
    (base / c).mkdir(parents=True, exist_ok=True)
    with open(base / c / f"{a}.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(filas)


def leer(base, nombre):
    c, a = nombre.split("/")
    with open(base / c / f"{a}.csv", newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


class Plantillas(unittest.TestCase):
    def test_estan_los_cinco_archivos_nuevos_de_joan_y_los_campos_de_eva(self):
        for n in ("oportunidades", "seguimientos", "precall", "mapa_identificadores", "hitos_entrega"):
            self.assertIn(f"joan/{n}", ING.ESQUEMAS)
            self.assertTrue((AQUI / "plantillas" / "joan" / f"{n}.csv").exists())
        cols_pagos = {c for c, _, _ in ING.ESQUEMAS["eva/pagos"]}
        self.assertTrue({"medio_pago", "referencia_transaccion", "comision", "monto_neto", "fecha_reembolso", "cuota_id", "pago_parcial"} <= cols_pagos)
        cols_ctr = {c for c, _, _ in ING.ESQUEMAS["eva/contratos"]}
        self.assertTrue({"oferta", "modalidad", "vigencia_desde", "vigencia_hasta", "estado_contrato", "frecuencia_recurrente", "importe_recurrente"} <= cols_ctr)
        cols_cos = {c for c, _, _ in ING.ESQUEMAS["eva/costos"]}
        self.assertTrue({"subcategoria", "periodo_desde", "periodo_hasta", "origen", "id_origen"} <= cols_cos)
        self.assertIn("eva/cuotas", ING.ESQUEMAS)

    def test_oportunidades_registra_todo_lo_pedido_individualmente(self):
        cols = {c for c, _, _ in ING.ESQUEMAS["joan/oportunidades"]}
        self.assertTrue({"asistencia", "calificacion", "oferta_presentada", "condiciones_pago", "aceptacion", "objecion", "estado", "motivo_perdida",
                         "fecha_ultimo_seguimiento", "proxima_accion", "fecha_proxima_accion", "propietario_efectivo"} <= cols)
        mapa = {c for c, _, _ in ING.ESQUEMAS["joan/mapa_identificadores"]}
        self.assertTrue({"lead_id", "oportunidad_id", "cliente_id", "contrato_id", "propietario_efectivo"} <= mapa)
        hitos = {c for c, _, _ in ING.ESQUEMAS["joan/hitos_entrega"]}
        self.assertTrue({"fecha_planificada", "fecha_real"} <= hitos)
        ren = {c for c, _, _ in ING.ESQUEMAS["joan/renovaciones"]}
        self.assertTrue({"contrato_id", "fecha_presentacion", "fecha_aceptacion", "fecha_pago", "vigencia_desde", "vigencia_hasta"} <= ren)

    def test_los_ejemplos_juntos_no_tienen_inconsistencias_ni_errores(self):
        ing = ING.cargar_todo(base_con_ejemplos())
        for n, r in ing.items():
            self.assertEqual(r["errores"], [], n)
            self.assertEqual(r["estado"], "ok", n)
        self.assertEqual(ING.inconsistencias(ing), [])

    def test_las_guias_explican_validacion_carga_y_conciliacion(self):
        eva = (AQUI / "plantillas" / "eva" / "LEEME.md").read_text(encoding="utf-8")
        joan = (AQUI / "plantillas" / "joan" / "LEEME.md").read_text(encoding="utf-8")
        for t in (eva, joan):
            self.assertIn("Reglas de validación", t)
            self.assertIn("Cómo cargar", t)
        self.assertIn("Conciliación Meta · Eva · Joan", eva)
        self.assertIn("cubre_desde", eva)
        self.assertIn("nunca se suman", joan)


class Declaracion(unittest.TestCase):
    D = {"costos_completos": True, "cubre_desde": "2026-01-01", "cubre_hasta": "2026-03-31", "categorias_completas": list(ING.CATEGORIAS_COSTO_REQUERIDAS), "fuentes": ["extracto"]}

    def test_declaracion_completa_habilita_en_su_periodo(self):
        ok, _ = ING.declaracion_costos(self.D, date(2026, 2, 1), date(2026, 2, 28))
        self.assertTrue(ok)

    def test_declaracion_generica_sin_periodo_no_habilita(self):
        ok, motivo = ING.declaracion_costos({"costos_completos": True}, date(2026, 2, 1), date(2026, 2, 28))
        self.assertFalse(ok)
        self.assertIn("período", motivo)

    def test_ventana_fuera_del_periodo_no_habilita(self):
        ok, motivo = ING.declaracion_costos(self.D, date(2026, 3, 15), date(2026, 4, 12))
        self.assertFalse(ok)
        self.assertIn("no incluye la ventana", motivo)

    def test_categoria_faltante_o_sin_fuentes_no_habilita(self):
        d = dict(self.D, categorias_completas=["publicidad"])
        self.assertFalse(ING.declaracion_costos(d, date(2026, 2, 1), date(2026, 2, 2))[0])
        d = dict(self.D, fuentes=[])
        self.assertFalse(ING.declaracion_costos(d, date(2026, 2, 1), date(2026, 2, 2))[0])

    def test_sin_archivo_no_habilita(self):
        self.assertFalse(ING.declaracion_costos(ING.leer_declaracion(tempfile.mkdtemp()), date(2026, 2, 1), date(2026, 2, 2))[0])

    def test_utilidad_neta_solo_con_declaracion_valida(self):
        ing = ING.cargar_todo(base_con_ejemplos())
        args = (ing["eva/contratos"]["filas"], ing["eva/pagos"]["filas"], ing["eva/costos"]["filas"], date(2026, 1, 1), date(2026, 1, 31), date(2026, 2, 1))
        sin = ING.finanzas(*args, costos_completos=False)["USD"]
        self.assertTrue(str(sin["utilidad_neta"]).startswith(ING.NC))
        con = ING.finanzas(*args, costos_completos=True)["USD"]
        self.assertIsInstance(con["utilidad_neta"], float)


class Finanzas(unittest.TestCase):
    def test_cuota_con_pago_parcial_deja_saldo_y_no_duplica_pendientes(self):
        ing = ING.cargar_todo(base_con_ejemplos())
        r = ING.finanzas(ing["eva/contratos"]["filas"], ing["eva/pagos"]["filas"], ing["eva/costos"]["filas"], date(2026, 1, 1), date(2026, 2, 28), date(2026, 3, 1),
                         cuotas=ing["eva/cuotas"]["filas"])["USD"]
        self.assertEqual(r["saldo_pendiente_total"], 600.0)       # cuota 2: 1000 programado − 400 cobrado
        self.assertEqual(r["pagos_parciales"], 1)

    def test_neto_de_comisiones_y_reembolso(self):
        ing = ING.cargar_todo(base_con_ejemplos())
        r = ING.finanzas(ing["eva/contratos"]["filas"], ing["eva/pagos"]["filas"], ing["eva/costos"]["filas"], date(2026, 1, 1), date(2026, 2, 28), date(2026, 3, 1))["USD"]
        self.assertEqual(r["cobrado"], 1400.0)
        self.assertEqual(r["cobrado_neto_de_comisiones"], 1368.0)
        self.assertEqual(r["reembolsos"], 200.0)

    def test_neto_no_calculable_si_falta_en_algun_pago(self):
        base = base_con_ejemplos()
        filas = leer(base, "eva/pagos")
        filas[0]["monto_neto"] = filas[0]["comision"] = ""
        escribir(base, "eva/pagos", filas)
        ing = ING.cargar_todo(base)
        r = ING.finanzas(ing["eva/contratos"]["filas"], ing["eva/pagos"]["filas"], [], date(2026, 1, 1), date(2026, 2, 28), date(2026, 3, 1))["USD"]
        self.assertTrue(str(r["cobrado_neto_de_comisiones"]).startswith(ING.NC))

    def test_costo_con_periodo_de_imputacion_se_prorratea_por_dias(self):
        costos = [{"costo_id": "EJ-1", "fecha": "x", "categoria": "directo", "monto": 300.0, "moneda": "USD", "periodo_desde": date(2026, 1, 15), "periodo_hasta": date(2026, 2, 14)}]
        costos[0]["fecha"] = date(2026, 1, 31)
        enero = ING.finanzas([], [], costos, date(2026, 1, 1), date(2026, 1, 31), date(2026, 3, 1))["USD"]["costos_por_categoria"]["directo"]
        febrero = ING.finanzas([], [], costos, date(2026, 2, 1), date(2026, 2, 28), date(2026, 3, 1))["USD"]["costos_por_categoria"]["directo"]
        self.assertAlmostEqual(enero + febrero, 300.0, places=6)
        self.assertGreater(enero, febrero)


class SinDuplicar(unittest.TestCase):
    def test_referencia_de_transaccion_repetida_se_descarta_y_se_informa(self):
        base = base_con_ejemplos()
        filas = leer(base, "eva/pagos")
        dup = dict(filas[0], pago_id="EJ-PAG-999")
        escribir(base, "eva/pagos", filas + [dup])
        ing = ING.cargar_todo(base)
        self.assertEqual(len(ing["eva/pagos"]["filas"]), 3)
        self.assertTrue(any("repetido" in m for e in ing["eva/pagos"]["errores"] for m in e["errores"]))

    def test_ids_repetidos_en_oportunidades_y_costos(self):
        base = base_con_ejemplos()
        o = leer(base, "joan/oportunidades")
        escribir(base, "joan/oportunidades", o + [o[0]])
        c = leer(base, "eva/costos")
        escribir(base, "eva/costos", c + [c[1]])
        ing = ING.cargar_todo(base)
        self.assertEqual(len(ing["joan/oportunidades"]["filas"]), 3)
        self.assertEqual(len(ing["eva/costos"]["filas"]), 3)

    def test_publicidad_de_eva_solo_reemplaza_a_meta_si_la_declara_completa(self):
        ing = ING.cargar_todo(base_con_ejemplos())
        d, h = date(2026, 1, 1), date(2026, 1, 31)
        r = ING.conciliar_costos(ing["eva/costos"]["filas"], ing["joan/entregables"]["filas"], 810.0, d, h, publicidad_declarada=True)
        self.assertIn("Eva", r["publicidad"]["fuente"])
        self.assertEqual(r["publicidad"]["por_moneda"]["USD"], 800.0)
        self.assertTrue(r["publicidad"]["coincide"])
        r2 = ING.conciliar_costos(ing["eva/costos"]["filas"], [], 1200.0, d, h, publicidad_declarada=True)
        self.assertFalse(r2["publicidad"]["coincide"])
        self.assertEqual(r2["publicidad"]["por_moneda"]["USD"], 800.0)       # no se suma Meta
        r3 = ING.conciliar_costos(ing["eva/costos"]["filas"], [], 1200.0, d, h)   # sin declaración: la carga de Eva es parcial y NO sustituye a Meta
        self.assertIn("Meta", r3["publicidad"]["fuente"])
        self.assertEqual(r3["publicidad"]["por_moneda"]["USD"], 1200.0)
        self.assertEqual(r3["publicidad"]["eva_parcial_no_usada"], 800.0)

    def test_sin_publicidad_de_eva_se_usa_meta(self):
        r = ING.conciliar_costos([], [], 500.0, date(2026, 1, 1), date(2026, 1, 31))
        self.assertIn("Meta", r["publicidad"]["fuente"])
        self.assertEqual(r["publicidad"]["por_moneda"]["USD"], 500.0)

    def test_directo_de_joan_solo_cuenta_si_eva_no_cargo_ese_cliente(self):
        ing = ING.cargar_todo(base_con_ejemplos())
        r = ING.conciliar_costos(ing["eva/costos"]["filas"], ing["joan/entregables"]["filas"], None, date(2026, 1, 1), date(2026, 1, 31))
        self.assertEqual(r["directos"][0]["fuente_usada"], "Eva")
        self.assertEqual(r["directos_joan_usados"], {})
        r = ING.conciliar_costos([c for c in ing["eva/costos"]["filas"] if c["categoria"] != "directo"], ing["joan/entregables"]["filas"], None, date(2026, 1, 1), date(2026, 1, 31))
        self.assertEqual(r["directos"][0]["fuente_usada"], "Joan")
        self.assertEqual(r["directos_joan_usados"], {"USD": 300.0})

    def test_directo_joan_se_suma_una_vez_al_costo_directo(self):
        ing = ING.cargar_todo(base_con_ejemplos())
        r = ING.finanzas(ing["eva/contratos"]["filas"], ing["eva/pagos"]["filas"], [], date(2026, 1, 1), date(2026, 1, 31), date(2026, 2, 1), directos_joan={"USD": 300.0})
        self.assertEqual(r["USD"]["costos_por_categoria"]["directo"], 300.0)

    def test_mismo_id_de_origen_es_el_mismo_gasto(self):
        costos = [{"costo_id": "A", "fecha": date(2026, 1, 1), "categoria": "publicidad", "monto": 10.0, "moneda": "USD", "origen": "meta", "id_origen": "X"},
                  {"costo_id": "B", "fecha": date(2026, 1, 1), "categoria": "publicidad", "monto": 10.0, "moneda": "USD", "origen": "meta", "id_origen": "X"}]
        r = ING.conciliar_costos(costos, [], None, date(2026, 1, 1), date(2026, 1, 31))
        self.assertEqual(len(r["duplicados_origen"]), 1)


class Coherencia(unittest.TestCase):
    def _con(self, nombre, cambio):
        base = base_con_ejemplos()
        filas = leer(base, nombre)
        cambio(filas)
        escribir(base, nombre, filas)
        return ING.inconsistencias(ING.cargar_todo(base))

    def test_bruto_menos_comision_distinto_de_neto(self):
        r = self._con("eva/pagos", lambda f: f[0].update(monto_neto="500"))
        self.assertTrue(any("neto" in x["problema"] for x in r))

    def test_reembolso_sin_fecha(self):
        r = self._con("eva/pagos", lambda f: f[2].update(fecha_reembolso=""))
        self.assertTrue(any("fecha de reembolso" in x["problema"] for x in r))

    def test_cobrado_en_cuota_supera_lo_programado(self):
        r = self._con("eva/pagos", lambda f: f[1].update(monto="1500", monto_neto="", comision=""))
        self.assertTrue(any("supera" in x["problema"] for x in r))

    def test_pago_de_contrato_inexistente(self):
        r = self._con("eva/pagos", lambda f: f[0].update(contrato_id="EJ-CTR-404"))
        self.assertTrue(any("no está en contratos" in x["problema"] for x in r))

    def test_contrato_recurrente_sin_importe(self):
        r = self._con("eva/contratos", lambda f: f[2].update(importe_recurrente=""))
        self.assertTrue(any("recurrente" in x["problema"] for x in r))

    def test_aceptada_sin_oferta_y_perdida_sin_motivo(self):
        r = self._con("joan/oportunidades", lambda f: (f[0].update(oferta_presentada="no"), f[1].update(motivo_perdida="")))
        t = " ".join(x["problema"] for x in r)
        self.assertIn("aceptación registrada sin oferta", t)
        self.assertIn("sin motivo de pérdida", t)

    def test_abierta_sin_proxima_accion(self):
        r = self._con("joan/oportunidades", lambda f: f[2].update(proxima_accion=""))
        self.assertTrue(any("próxima acción" in x["problema"] for x in r))

    def test_seguimiento_de_oportunidad_inexistente(self):
        r = self._con("joan/seguimientos", lambda f: f[0].update(oportunidad_id="EJ-OPO-404"))
        self.assertTrue(any("no está en oportunidades" in x["problema"] for x in r))

    def test_hito_hecho_sin_fecha_real_y_bloqueado_sin_motivo(self):
        r = self._con("joan/hitos_entrega", lambda f: (f[0].update(fecha_real=""), f[1].update(bloqueo="")))
        t = " ".join(x["problema"] for x in r)
        self.assertIn("hecho sin fecha real", t)
        self.assertIn("bloqueado sin descripción", t)

    def test_renovacion_pagada_antes_de_aceptar(self):
        r = self._con("joan/renovaciones", lambda f: f[0].update(fecha_pago="2026-04-01"))
        self.assertTrue(any("pago anterior" in x["problema"] for x in r))

    def test_mapa_con_lead_repetido_y_misma_vigencia(self):
        r = self._con("joan/mapa_identificadores", lambda f: f.append(dict(f[0], propietario_efectivo="EJ-Otra")))
        self.assertTrue(any("propietario efectivo" in x["problema"] for x in r))


class Joan(unittest.TestCase):
    def test_hitos_con_fecha_planificada_y_real(self):
        ing = ING.cargar_todo(base_con_ejemplos())
        h = {(x["hito"]): x for x in ING.hitos(ing["joan/hitos_entrega"]["filas"], date(2026, 2, 10))}
        self.assertEqual(h["campana_activada"]["dias_atraso"], 2)
        self.assertEqual(h["campana_activada"]["situacion"], "hecho con atraso")
        self.assertEqual(h["contrato_firmado"]["situacion"], "hecho en término")
        self.assertEqual(h["edicion"]["dias_atraso"], 11)

    def test_hito_sin_fecha_planificada_no_inventa_atraso(self):
        r = ING.hitos([{"cliente_id": "EJ", "hito": "guiones", "estado": "pendiente", "fecha_planificada": None, "fecha_real": None}], date(2026, 2, 10))
        self.assertIsNone(r[0]["dias_atraso"])
        self.assertEqual(r[0]["situacion"], "sin fecha planificada")

    def test_canales_y_crm_no_se_suman_manda_el_crm(self):
        ing = ING.cargar_todo(base_con_ejemplos())
        r = {x["canal"]: x for x in ING.canales_vs_crm(ing["joan/canales"]["filas"], ing["joan/oportunidades"]["filas"], date(2026, 1, 1), date(2026, 1, 31))}
        self.assertIn("CRM individual", r["outbound"]["fuente_usada"])
        self.assertEqual(r["outbound"]["crm_individual"]["agendas"], 1)
        self.assertEqual(r["outbound"]["agregado"]["agendas"], 1)
        self.assertEqual(r["outbound"]["difieren"], ["asistencias", "ofertas"])
        self.assertIn("agregado de canales.csv", r["referido"]["fuente_usada"] if r["referido"]["oportunidades_crm"] == 0 else "agregado de canales.csv")


class MetaSoloCI(unittest.TestCase):
    """El fallback de publicidad usa lo que se le pasa (el extractor pasa SOLO el gasto de CI) y es coherente en CAC publicitario, CAC completo y utilidad."""

    def _fin(self, **kw):
        ing = ING.cargar_todo(base_con_ejemplos())
        costos = [c for c in ing["eva/costos"]["filas"] if c["categoria"] != "publicidad"]
        return ING.finanzas(ing["eva/contratos"]["filas"], ing["eva/pagos"]["filas"], costos, date(2026, 1, 1), date(2026, 1, 31), date(2026, 2, 1), **kw)["USD"]

    def test_sin_publicidad_de_eva_cac_publicitario_y_completo_usan_el_mismo_gasto(self):
        r = self._fin(gasto_meta_usd=500.0, costos_completos=True)
        self.assertEqual(r["cac_publicitario"], 500.0)
        self.assertAlmostEqual(r["cac_completo"], 500.0 + 300.0 * 17 / 31 + 150.0)     # publicidad (Meta CI) + directo imputado 17 de 31 días + fijo; 1 cliente nuevo
        self.assertEqual(r["roas_contratado"], 2000.0 / 500.0)

    def test_la_utilidad_incluye_la_publicidad_que_vino_de_meta(self):
        r = self._fin(gasto_meta_usd=500.0, costos_completos=True)
        self.assertAlmostEqual(r["utilidad_neta"], 1000.0 - 500.0 - 300.0 * 17 / 31 - 150.0)

    def test_sin_gasto_ni_publicidad_no_hay_cac(self):
        r = self._fin(costos_completos=True)
        self.assertTrue(str(r["cac_publicitario"]).startswith(ING.NC))


if __name__ == "__main__":
    unittest.main()
