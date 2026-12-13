"""V4-a2: las plantillas para Eva y Joan existen, coinciden con el esquema y los ejemplos ficticios pasan la validación."""
import csv
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
import generar_plantillas as GP  # noqa: E402
import mako_ingesta as ING  # noqa: E402


class TestPlantillas(unittest.TestCase):
    def test_plantillas_del_repo_coinciden_con_el_esquema(self):
        for nombre, esq in ING.ESQUEMAS.items():
            carpeta, archivo = nombre.split("/")
            with open(AQUI / "plantillas" / carpeta / f"{archivo}.csv", newline="", encoding="utf-8") as fh:
                self.assertEqual(next(csv.reader(fh)), [c for c, _, _ in esq], nombre)
            self.assertTrue((AQUI / "plantillas" / carpeta / "ejemplos" / f"{archivo}.csv").exists(), nombre)

    def test_ejemplos_ficticios_pasan_la_validacion(self):
        for nombre in ING.ESQUEMAS:
            carpeta, archivo = nombre.split("/")
            with open(AQUI / "plantillas" / carpeta / "ejemplos" / f"{archivo}.csv", newline="", encoding="utf-8") as fh:
                filas = list(csv.DictReader(fh))
            ok, err = ING.validar(nombre, filas)
            self.assertEqual(err, [], nombre)
            self.assertEqual(len(ok), len(filas), nombre)

    def test_ejemplos_no_parecen_datos_reales(self):
        for nombre, filas in GP.EJEMPLOS.items():
            texto = " ".join(str(v) for f in filas for v in f.values())
            self.assertNotRegex(texto, r"@|\d{9,}")      # sin emails ni números largos (teléfonos/IDs reales)

    def test_guias_documentan_todas_las_columnas(self):
        for p in ("eva", "joan"):
            guia = (AQUI / "plantillas" / p / "LEEME.md").read_text(encoding="utf-8")
            for nombre, esq in ING.ESQUEMAS.items():
                if nombre.startswith(p + "/"):
                    for col, _, _ in esq:
                        self.assertIn(f"`{col}`", guia, f"{nombre}.{col}")
            for palabra in ("AAAA-MM-DD", "moneda", "UTF-8", "descarta"):
                self.assertIn(palabra, guia)

    def test_ejemplo_de_eva_calcula_finanzas_sin_inventar(self):
        base = Path(tempfile.mkdtemp())
        for nombre in ("eva/contratos", "eva/pagos", "eva/costos"):
            carpeta, archivo = nombre.split("/")
            (base / carpeta).mkdir(parents=True, exist_ok=True)
            (base / carpeta / f"{archivo}.csv").write_text((AQUI / "plantillas" / carpeta / "ejemplos" / f"{archivo}.csv").read_text(encoding="utf-8"), encoding="utf-8")
        d = ING.cargar_todo(base)
        fin = ING.finanzas(d["eva/contratos"]["filas"], d["eva/pagos"]["filas"], d["eva/costos"]["filas"], date(2026, 1, 1), date(2026, 1, 31), date(2026, 2, 1))
        r = fin["USD"]
        self.assertEqual(r["cobrado"], 1000.0)
        self.assertEqual(r["clientes_nuevos"], 1)
        self.assertTrue(str(r["cac_completo"]).startswith(ING.NC))   # sin declaración de costos completos no se inventa


if __name__ == "__main__":
    unittest.main()
