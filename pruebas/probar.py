#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas del motor. Uso: python pruebas/probar.py [ruta de leer_opj]. Las de LaTeX se saltan si no está instalado."""
import csv
import math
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
        b = (MUESTRAS / "textos-y-hojas.opju").read_bytes()
        for n in range(0, len(b), 97):
            try:
                motor.leer_opju.proyecto(b[:n])
            except ValueError:
                pass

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
        for f in ("data+graph-7.0.opj", "reciprocal-scale-x.opj"):
            d, _, columnas = motor.cargar(MUESTRAS / f, "cp1252")
            hechos, avisos = motor.hacer_grafica(d["graficas"][0], self.tmp, columnas, set(motor.DE_GRAFICAS), 100)
            self.assertEqual(set(hechos), set(motor.DE_GRAFICAS))
            self.assertEqual(bool(avisos), f.startswith("recip"))


if __name__ == "__main__":
    unittest.main()
