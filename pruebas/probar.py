#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas del motor. Uso: python pruebas/probar.py [ruta de leer_opj]. Las de LaTeX se saltan si no está instalado."""
import csv
import math
import random
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
import motor

if len(sys.argv) > 1:
    motor.LECTOR = Path(sys.argv.pop(1)).resolve()
MUESTRAS = AQUI / "muestras"
HAY_LATEX = shutil.which("pdflatex") and shutil.which("pdftocairo")
callar = lambda _: None


class Pruebas(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = Path(t.name)

    def test_datos(self):
        d, tablas, columnas = motor.cargar(MUESTRAS / "data+graph-7.0.opj", "cp1252")
        self.assertEqual([c["datos"][:3] for c in tablas[0]["cols"]], [[1, 2, 3], [2, 4, 5]])
        motor.exportar(d, tablas, [], columnas, self.tmp / "s", "x", set(motor.DE_DATOS), avisar=callar)
        filas = list(csv.reader(next((self.tmp / "s/csv").iterdir()).open()))
        self.assertEqual(filas[:2], [["A", "B"], ["1", "2"]])
        self.assertEqual(next((self.tmp / "s/txt").iterdir()).read_text().split("\n")[:2], ["A    B", "1    2"])
        with zipfile.ZipFile(self.tmp / "s/x.xlsx") as z:
            self.assertIn(b'<c r="A5"><v>1</v></c>', z.read("xl/worksheets/sheet1.xml"))

    def test_nombres_largos(self):
        _, tablas, _ = motor.cargar(MUESTRAS / "column-dataid-collision.opj", "cp1252")
        self.assertEqual(tablas[0]["cols"][1]["datos"][:3], [2, 4, 5])

    def test_opju(self):
        d, tablas, _ = motor.cargar(MUESTRAS / "textos-y-hojas.opju", "cp1252")
        self.assertEqual([t["nombre"] for t in tablas], ["Book1 Compressive strength", "Book1 Pulsement early compressive strength",
                                                         "Book1 Percentage rise in density"])
        a, b = tablas[0]["cols"][:2]
        self.assertEqual(a["datos"], ["NM0", "NM5", "NM10", "NM15", "NM20", "NM30"])
        self.assertEqual(b["datos"], [50, 49, 43.3, 42.3, 34.8, 35.9])
        self.assertEqual(motor.titulo(b), "7 d Compressive strength")
        self.assertTrue(any("gráficas" in x for x in d["avisos"]))

    def test_opju_danado(self):
        azar = random.Random(1)
        for f in ("textos-y-hojas.opju", "puntos-y-errores.opju"):
            b = (MUESTRAS / f).read_bytes()
            casos = [b[:n] for n in range(0, len(b), 97)]
            for _ in range(200):
                x = bytearray(b)
                for _ in range(5):
                    x[azar.randrange(95, len(x))] = azar.randrange(256)
                casos.append(bytes(x))
            for x in casos:
                try:
                    motor.leer_opju.proyecto(x)
                except ValueError:
                    pass

    def test_opju_grafica(self):
        d, _, columnas = motor.cargar(MUESTRAS / "puntos-y-errores.opju", "cp1252")
        capa = d["graficas"][0]["capas"][0]
        self.assertEqual([(c["tipo"], c["datos"], c["x"], c["y"]) for c in capa["curvas"]], [(201, "T_Book1", "A", "B"), (motor.ERROR_Y, "T_Book1", "B", "C")])
        self.assertEqual((capa["y"]["min"], capa["y"]["max"]), (-1, 101))
        tex, avisos = motor.dibujar(d["graficas"][0], self.tmp, columnas)
        self.assertEqual(avisos, [])
        self.assertIn("error bars/y explicit", tex.read_text())
        self.assertEqual((self.tmp / "curva_1_1.dat").read_text().split("\n")[:3], ["x y ex ey", "1.0 100.0 0 0.0", "0.5 49.4 0 3.8561"])

    def test_apiladas(self):
        d, _, columnas = motor.cargar(MUESTRAS / "puntos-y-errores.opju", "cp1252")
        curvas = d["graficas"][0]["capas"][0]["curvas"]
        for c in curvas:
            c.update(tipo=motor.COLUMNAS, x="A")
        motor.dibujar(d["graficas"][0], self.tmp, columnas)
        altura = lambda k: float((self.tmp / f"curva_1_{k}.dat").read_text().split("\n")[2].split()[1])
        self.assertAlmostEqual(altura(1), 49.4)
        self.assertAlmostEqual(altura(2), 49.4 + 3.8561)

    def test_categorias(self):
        self.assertEqual(motor.posiciones(["a", "b"], [5, 6], {"min": .5, "max": 2.5})[0], [1, 2])

    def test_fechas(self):
        """2444239 y 2461771 son los límites de un eje que Origin muestra de 1980 a 2028."""
        f = motor.fechar([2444239.0, None, 2461771.0], 3)
        self.assertEqual([str(x) for x in f], ["1980-01-01", "None", "2028-01-01"])
        self.assertEqual((f[0], f[0].excel), (2444239.0, 29221.0))
        self.assertEqual(str(motor.fechar([2444239.0, 2444239.75], 3)[1]), "1980-01-01 18:00:00")
        self.assertEqual([str(x) for x in motor.fechar([0.5, 1.25], 2)], ["12:00:00", "30:00:00"])
        self.assertEqual(str(motor.fechar([0, 0.1 / 86400], 2)[1]), "00:00:00.100")
        self.assertEqual(motor.fechar([1.0, 2.0], 3), [1.0, 2.0])  # no parecen fechas, se quedan como están
        self.assertEqual(motor.marcas_fecha(2444239, 2461771, 3)[0], (2444239, "1980"))
        motor.escribir_xlsx(self.tmp / "f.xlsx", [("x", [], [f])])
        with zipfile.ZipFile(self.tmp / "f.xlsx") as z:
            self.assertIn(b'<c r="A1" s="2"><v>29221.0</v></c>', z.read("xl/worksheets/sheet1.xml"))

    def test_celdas_con_formula(self):
        cols = [{"nombre": "A", "datos": [2.0, "=A1^2", "=A4", "=A3", "=sin(A1)"]}, {"nombre": "B", "datos": ["=-A2/(1+$A$1*0.5)", "=A9", "=1/0"]}]
        self.assertEqual(motor.leer_opju.calcular(cols), 2)
        self.assertEqual(cols[0]["datos"], [2.0, 4.0, "=A4", "=A3", "=sin(A1)"])
        self.assertEqual(cols[1]["datos"], [-2.0, "=A9", "=1/0"])

    def test_acotar(self):
        """Una recta que se va lejísimos se corta sin cambiar su inclinación."""
        ejes = [(0, 1, False), (0, 1, False)]
        self.assertEqual(motor.acotar([(0, 0), (1, 1e6)], ejes, True), [(0, 0), (1.1e-5, 11)])
        self.assertEqual(motor.acotar([(0, 0), (1, 1e6), (1, 1)], ejes, False), [(0, 0), (None, None), (1, 1)])

    def test_rechaza(self):
        for contenido, dice in ((b"CPYUA 4.3380 #\n", "opju"), (b"hola", "no parece"), (b"CPYA 4.2673 552#\nbasura", "")):
            f = self.tmp / "malo.opj"
            f.write_bytes(contenido)
            with self.assertRaises(ValueError) as e:
                motor.cargar(f, "cp1252")
            self.assertIn(dice, str(e.exception))

    def test_no_pisa(self):
        motor.carpeta_nueva(self.tmp, "a").mkdir()
        self.assertEqual(motor.carpeta_nueva(self.tmp, "a").name, "a_convertido_2")

    def test_texto(self):
        self.assertEqual(motor.texto(r"\b(\g(a))\+(1/2) \(x197)"), "α^1/2 " + chr(0x197))
        self.assertEqual(motor.texto(r"\g(a)\+(2)\-(i)", True), r"$\alpha$\textsuperscript{2}\textsubscript{i}")

    def test_aligerar_respeta_el_error(self):
        """Ningún punto original queda más lejos del trazo que el error anunciado."""
        pares = [(i / 2000 * 10, math.sin(i / 100) * math.exp(-i / 1500)) for i in range(2001)]
        sal, eps = motor.aligerar(pares, [(0, 10, False), (-1, 1, False)], (290, 236), True)
        self.assertLess(len(sal), 600)
        pt = [(x * 29, (y + 1) * 118) for x, y in sal]

        def dist(p, a, b):
            dx, dy = b[0] - a[0], b[1] - a[1]
            t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy or 1)))
            return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)
        peor = max(min(dist((x * 29, (y + 1) * 118), a, b) for a, b in zip(pt, pt[1:])) for x, y in pares)
        self.assertLessEqual(peor, 2 * eps)

    @unittest.skipUnless(HAY_LATEX, "sin LaTeX")
    def test_graficas(self):
        for f in ("data+graph-7.0.opj", "reciprocal-scale-x.opj", "puntos-y-errores.opju"):
            d, _, columnas = motor.cargar(MUESTRAS / f, "cp1252")
            hechos, avisos = motor.hacer_grafica(d["graficas"][0], self.tmp, columnas, set(motor.DE_GRAFICAS), 100)
            self.assertEqual(set(hechos), set(motor.DE_GRAFICAS))
            self.assertEqual(bool(avisos), f.startswith("recip"))


if __name__ == "__main__":
    unittest.main()
