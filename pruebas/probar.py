#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas del motor. Uso: python pruebas/probar.py [ruta de leer_opj]. Las de LaTeX se saltan si no está instalado."""
import ast
import csv
import math
import os
import random
import re
import shutil
import sys
import tempfile
import struct
import unittest
import unittest.mock
import zipfile
import zlib
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
import idioma
import mapa
import motor

if len(sys.argv) > 1:
    motor.LECTOR = Path(sys.argv.pop(1)).resolve()
idioma.usar("es")
RAIZ = AQUI.parent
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
        self.assertEqual(d["avisos"], [])

    def test_nombre_comprimido(self):
        """Con letras repetidas, como en Au111New999_A, el nombre va comprimido."""
        b = b"\x0a\x00\x10\x95\x02Au\xc01\x03New\xc09\x02_A\x87\x02\xc8\x10" + bytes(40)
        self.assertIn(b"Au111New999_A", [n for _, n, _ in motor.leer_opju.nombres(b)])

    def test_nota(self):
        b = b"\x10\x80\x01\x10\xa0\x06Notes\0\n\x0dmuestra 1: Ag\0\n\0"
        self.assertEqual(motor.leer_opju.notas(b, 0), [("Notes", "muestra 1: Ag")])

    def test_ventana_con_guion(self):
        """El nombre de una gráfica puede empezar con número, y lo que hay dentro de una miniatura no cuenta."""
        def bloque(nombre):
            c, falta = b"\x02\0\0" + bytes([len(nombre)]) + nombre, 193 - len(nombre)
            while falta:
                n = min(falta, 66)
                n -= 3 if 0 < falta - n < 3 else 0
                c, falta = c + bytes([0x80 + n - 3]), falta - n
            return b"\x80" + bytes([len(c)]) + c
        png = b"\x89PNG\r\n\x1a\n" + bloque(b"Falsa") + b"IEND\xaeB`\x82"
        v = [motor.leer_opju.cadena(r, 2, 25) for q, r, _ in motor.leer_opju.bloques(png + bloque(b"211-3"), 0) if q == "ventana"]
        self.assertEqual(v, ["211-3"])

    def test_matriz_de_hoja(self):
        d = motor.leer_opju.de_matriz({"filas": 2, "cols": 3, "rango": {"x1": "0", "x2": "10", "y1": "5", "y2": "6"}, "datos": [1., 2., 3., 4., 5., 6.]})
        self.assertEqual((d["xs"], d["ys"], d["z"]), ([0, 5, 10], [5, 6], [[1, 4], [2, 5], [3, 6]]))

    def test_mapa_interpola(self):
        """Un plano se recupera exacto de una matriz, de una cuadrícula incompleta y de puntos sueltos."""
        azar, plano, lugares = random.Random(2), lambda x, y: 2 * x - 3 * y + 1, [.7, 2.5, 3.9]
        matriz = {"xs": [0, 2, 5], "ys": [4, 1, 0], "z": [[plano(x, y) for y in (4, 1, 0)] for x in (0, 2, 5)]}
        cuadros = {"puntos": [(x, y, plano(x, y)) for x in range(6) for y in range(6) if (x, y) != (5, 5)]}
        sueltos = {"puntos": [(x, y, plano(x, y)) for x, y in ((azar.uniform(-1, 6), azar.uniform(-1, 6)) for _ in range(300))]}
        for d in (matriz, cuadros, sueltos):
            for x, c in zip(lugares, mapa.valores(d, lugares, lugares)):
                for y, z in zip(lugares, c):
                    self.assertAlmostEqual(z, plano(x, y))
        self.assertIsNone(mapa.valores(cuadros, [4.9], [4.9])[0][0])

    def test_lineas_de_nivel(self):
        z = [[math.hypot(i - 20, j - 20) for j in range(41)] for i in range(41)]
        linea, = mapa.lineas(z, 10)
        self.assertEqual(linea[0], linea[-1])
        self.assertTrue(all(abs(math.hypot(x - 20, y - 20) - 10) < .02 for x, y in linea))

    def test_dibujar_mapa(self):
        c = lambda *t: {"tipo": 3, "regular": 0, "rgb": list(t)}
        m = {"niveles": [0., 1., 2.], "colores": [c(255, 0, 0), c(0, 255, 0), c(0, 0, 255)], "abajo": c(0, 0, 0), "hueco": c(9, 9, 9), "lineas": [False, True, False],
             "rotulos": [False] * 3, "color_linea": c(0, 0, 0), "grosor": .5, "datos": {"xs": [0., 1.], "ys": [0., 1.], "z": [[0., 0.], [2., 2.]]}}
        t = motor.dibujar_mapa(m, False, [(0, 1, False)] * 2, (0, 0, 2, 1), self.tmp / "a_mapa.png")
        self.assertEqual((t.count("includegraphics"), t.count("\\draw")), (1, 1))
        b = (self.tmp / "a_mapa.png").read_bytes()
        self.assertEqual((b[:8], int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")), (b"\x89PNG\r\n\x1a\n", 120, 60))
        i = b.index(b"IDAT")
        fila = zlib.decompress(b[i + 4:i + 4 + int.from_bytes(b[i - 4:i], "big")])[1:121]
        self.assertEqual((fila[5], fila[115]), (3, 4))  # rojo a la izquierda, verde a la derecha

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

    def test_apiladas_a_100(self):
        d, _, columnas = motor.cargar(MUESTRAS / "puntos-y-errores.opju", "cp1252")
        capa = d["graficas"][0]["capas"][0]
        capa["cien"] = True
        for c in capa["curvas"]:
            c.update(tipo=motor.COLUMNAS, x="A")
        motor.dibujar(d["graficas"][0], self.tmp, columnas)
        ultima = (self.tmp / f"curva_1_{len(capa['curvas'])}.dat").read_text().split("\n")[2].split()[1]
        self.assertAlmostEqual(float(ultima), 100)

    def test_cuantil(self):
        """Valores comprobados contra una caja dibujada por Origin."""
        v = [11, 14, 16, 16, 17, 18, 28, 32]
        self.assertEqual([motor.cuantil(v, p) for p in (.25, .5, .75)], [15, 16.5, 23])
        self.assertEqual(motor.cuantil([9, 10, 11, 11, 13], .25), 10)

    def test_caja(self):
        como = {"bigotes": 4, "caja": 2, "por": 1.0, "puntos": False, "atipicos": False, "sin_caja": True, "barra": False}
        dibujo = motor.dibujar_caja([1., 2., 3., None], 1, como, {"ancho": 80}, "color=black", None, "black", False)
        self.assertIn("(axis cs:1,1.0) -- (axis cs:1,3.0)", dibujo)  # el promedio más y menos una desviación estándar
        self.assertEqual(motor.dibujar_caja([None, "a"], 1, como, {}, "", None, "", False), "")

    def test_no_toma_otra_hoja(self):
        d = motor.leer(MUESTRAS / "textos-y-hojas.opju", "cp1252")
        _, _, columnas = motor.cargar(MUESTRAS / "textos-y-hojas.opju", "cp1252")
        for b in d["libros"]:
            primera = {c["nombre"] for c in b["hojas"][0]["columnas"]}
            for h in b["hojas"][1:]:
                for c in h["columnas"]:
                    self.assertEqual((b["nombre"], c["nombre"]) in columnas, c["nombre"] in primera)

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

    def test_traducciones(self):
        """Todo texto que pasa por di() tiene traducción, con los mismos datos, y no sobra ninguna."""
        usadas = set(motor.FORMATOS.values()) | set(motor.RAROS.values()) | {motor.OPJU, motor.RUTA_RARA, "polar", "ternaria", "liborigin falló", "liborigin no pudo leer el archivo", "Datos"}
        for f in ("motor.py", "leer_opju.py", "ventana.py"):
            for n in ast.walk(ast.parse((RAIZ / f).read_text(encoding="utf-8"))):
                if isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("di", "plural", "opcion"):
                    usadas |= {a.value for a in n.args[{"di": 0, "plural": 1, "opcion": 3}[n.func.id]:][:2 if n.func.id == "plural" else 1] if isinstance(a, ast.Constant)}
        self.assertEqual((usadas - set(idioma.EN), set(idioma.EN) - usadas), (set(), set()))
        for es, en in idioma.EN.items():
            self.assertEqual(sorted(re.findall(r"{.*?}", es)), sorted(re.findall(r"{.*?}", en)), es)

    def test_ingles(self):
        self.addCleanup(idioma.usar, idioma.actual)
        idioma.usar("en")
        d, tablas, columnas = motor.cargar(MUESTRAS / "puntos-y-errores.opju", "cp1252")
        dichos = []
        motor.exportar(d, tablas, [], columnas, self.tmp / "s", "x", {"csv"}, avisar=dichos.append)
        self.assertIn("  sheets (1): csv", dichos)
        self.assertEqual(motor.carpeta_nueva(self.tmp, "a").name, "a_converted")
        (self.tmp / "malo.opj").write_bytes(b"hola")
        with self.assertRaisesRegex(ValueError, "does not look like"):
            motor.cargar(self.tmp / "malo.opj", "cp1252")

    def test_idioma_del_sistema(self):
        for v, sale in (({"LANG": "es_MX.UTF-8"}, "es"), ({"LANG": "de_DE.UTF-8"}, "en"), ({"LANG": "es_ES", "LC_ALL": "C"}, "en"), ({"LANG": "en_US", "LANGUAGE": "es:en"}, "es"),
                        ({"LANG": "es_MX", "ORIZURU_LANG": "en"}, "en")):
            with unittest.mock.patch.dict(os.environ, v, clear=True):
                self.assertEqual(idioma.del_sistema(), sale, v)

    def test_no_pisa(self):
        motor.carpeta_nueva(self.tmp, "a").mkdir()
        self.assertEqual(motor.carpeta_nueva(self.tmp, "a").name, "a_convertido_2")

    def test_texto(self):
        self.assertEqual(motor.texto(r"\b(\g(a))\+(1/2) \(x197)"), "α^1/2 " + chr(0x197))
        self.assertEqual(motor.texto(r"\g(a)\+(2)\-(i)", True), r"$\alpha$\textsuperscript{2}\textsubscript{i}")
        self.assertEqual(motor.texto("k\x04A\x7f"), "kA□")
        self.assertNotIn("?", motor.texto("\x7f", True))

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

    def test_aligerar_rodea_la_esquina(self):
        """Una curva que sale por abajo y vuelve por la derecha no debe cruzar el dibujo."""
        pares = [(i / 10, -3.) for i in range(121)] + [(12., -3 + i / 10) for i in range(80)] + [(12 - i / 10, 5.) for i in range(121)]
        sal, _ = motor.aligerar(pares, [(1, 10, False), (0, 10, False)], (290, 236), True)
        for (x0, y0), (x1, y1) in zip(sal, sal[1:]):
            for i in range(101):
                x, y = x0 + (x1 - x0) * i / 100, y0 + (y1 - y0) * i / 100
                self.assertTrue(not (1 < x < 10 and 0 < y < 10) or abs(y - 5) < .1, (x, y))

    def test_funciones(self):
        self.assertEqual(motor.evaluar("-2*X^2 + sqrt(4)", [0., 1., 2.]), [2, 0, -6])
        self.assertEqual(motor.evaluar("ln(x)", [0., 1.]), [None, 0])
        self.assertEqual(motor.evaluar("log(x)", [100.]), [2])
        for f in ("__import__('os')", "nada(x)", "x.real", "x y", ""):
            self.assertEqual(motor.evaluar(f, [1.]), [])
        b = b"\x02F1\x94\x04\xc8\x10\x04#\x9b\x18\x18" + bytes(7) + b'"' * 16 + b"\n\x05\x01-2*x\0"
        self.assertEqual([f[2:] for f in motor.leer_opju.funciones(b"\0" + b)], [("F1", "-2*x")])

    def test_desfase(self):
        r = bytearray(519)
        struct.pack_into("<5d", r, 0x1BA, 1, .5, 50, -10, .1)
        self.assertEqual(motor.leer_opju.subida(bytes(r)), [.5, 50, -10, .1])
        self.assertIsNone(motor.leer_opju.subida(bytes(519)))

    def test_renglones_y_desfase_en_la_grafica(self):
        """El último renglón no se incluye, y el desfase solo cambia el dibujo."""
        d, _, columnas = motor.cargar(MUESTRAS / "puntos-y-errores.opju", "cp1252")
        g = d["graficas"][0]
        cu = next(c for p in g["capas"] for c in p["curvas"] if c["tipo"] in (200, 201, 202))
        antes = {k: list(c["datos"]) for k, c in columnas.items()}

        def puntos(filas, desfase):
            cu["filas"], cu["desfase"] = filas, desfase
            motor.dibujar(g, self.tmp, columnas, True)
            f = sorted(self.tmp.glob("*_1_1.dat"))[0]
            return [[float(v) for v in l.split()[:2]] for l in f.read_text().splitlines()[1:] if not l.startswith("nan")]
        todos = puntos([0, 10 ** 6], [1, 0, 1, 1])
        self.assertEqual(puntos([0, 3], [1, 0, 1, 1]), todos[:3])
        self.assertEqual([y for _, y in puntos([0, 3], [2, 5, 1, 1])], [2 * y + 5 for _, y in todos[:3]])
        self.assertEqual(antes, {k: c["datos"] for k, c in columnas.items()})

    def test_mascara(self):
        """Tres bloques tras los valores: agregados, textos y la máscara con un byte por renglón."""
        r = bytes(4) + (44 + 6).to_bytes(4, "little") + bytes(32) + bytes([0, 1, 1, 0, 0, 1]) + bytes(4)
        junto = b"\x32" + r  # un tramo sin comprimir de 50 bytes
        b = b"??" + b"\0\0" + bytes([len(junto)]) + junto + b"\n\0"
        self.assertEqual(motor.leer_opju.ocultas(b, 0), [1, 2, 5])
        self.assertEqual(motor.leer_opju.ocultas(b.replace(b"\x32\0\0\0", b"\x33\0\0\0"), 0), [])
        self.assertEqual(motor.leer_opju.ocultas(b"??\0\0\0\0", 0), [])

    def test_ocultas_no_se_dibujan(self):
        """Una celda enmascarada sigue en las tablas, pero no en la gráfica."""
        d, _, columnas = motor.cargar(MUESTRAS / "puntos-y-errores.opju", "cp1252")
        g = d["graficas"][0]
        cu = next(c for p in g["capas"] for c in p["curvas"] if c["tipo"] in (200, 201, 202))
        col = columnas[cu["datos"][2:], cu["y"]]
        antes, col["ocultas"] = list(col["datos"]), [1]
        motor.dibujar(g, self.tmp, columnas, True)
        t = sorted(self.tmp.glob("*_1_1.dat"))[0].read_text().splitlines()
        self.assertTrue(t[2].startswith("nan nan"))
        self.assertFalse(t[1].startswith("nan"))
        self.assertEqual(col["datos"], antes)

    def test_ejes(self):
        e = lambda a, b, escala=0, cortes=(), paso=None: motor.lugares.Eje({"min": a, "max": b, "escala": escala, "paso": paso}, cortes)
        x = e(0, 150, 0, [[20, 50, 20, 40]], 10)
        self.assertAlmostEqual(x.lugar(10), .2)
        self.assertAlmostEqual(x.lugar(50), .42)
        self.assertAlmostEqual(x.lugar(150), 1)
        self.assertIsNone(x.lugar(30))
        self.assertAlmostEqual(x.lugar(30, True), .42)
        self.assertEqual([r for _, r in x.marcas()], ["0", "10", "60", "80", "100", "120", "140"])
        # una línea que cruza el corte se interrumpe justo en sus orillas
        self.assertEqual([None if a is None else round(a, 6) for a, _ in x.partir([(10, 0), (100, 9)], 0, True)], [.2, .4, None, .42, .71])
        self.assertEqual([None if a is None else round(a, 6) for a, _ in x.partir([(100, 0), (10, 9)], 0, True)], [.71, .42, None, .4, .2])
        self.assertAlmostEqual(e(0, 100, 0, [[20, 50, 20, 50]]).lugar(20), 20 / 70)  # 50 es repartir en proporción
        al_reves = e(4000, 800, 0, [[2600, 1800, -200, 40]])
        self.assertAlmostEqual(al_reves.lugar(3300), .2)
        self.assertAlmostEqual(al_reves.lugar(800), 1)
        self.assertFalse(e(0, 10, 0, [[20, 50, 20, 40]]).raro)  # el corte cae fuera
        self.assertAlmostEqual(e(1, 5, 4).lugar(2), .625)
        self.assertAlmostEqual(e(1, 99, 2).lugar(50), .5)
        self.assertAlmostEqual(e(1, 99, 6).lugar(50), .5)
        self.assertFalse(e(None, 5, 4).raro)

    def test_figuras(self):
        capa = {"rect": [1000, 1000, 5000, 3000], "girada": False}
        x, y = (motor.lugares.Eje({"min": 0, "max": 10, "escala": 0, "paso": 1}) for _ in "xy")
        negro = {"tipo": 2, "regular": 0}
        f = {"clase": "linea", "detras": False, "color": negro, "claro": 0, "rect": [0] * 4, "grosor": 1, "estilo": 0, "en": "datos", "puntas": [[0, 0, 0], [1, 6, 9]], "puntos": [[0, 0], [10, 10]]}
        dibuja = lambda f: motor.lugares.dibujar_figura(f, capa, x, y, (6000, 4000), .001, motor.color, motor.LINEAS)
        t = dibuja(f)
        self.assertIn("(1.000cm,-3.000cm)", t)
        self.assertIn("\\fill", t)
        self.assertIn("(5.000cm,-1.000cm)", t)
        self.assertEqual(dibuja({**f, "puntos": [[1000, 1000], [1001, 1000]]}), "")  # fuera de la página
        self.assertNotIn("\\fill", dibuja({**f, "puntos": [[0, 0], [1000, 0]]}))  # la punta queda fuera
        caja = {**f, "clase": "rect", "relleno": negro, "rect": [1000, 1000, 2000, 2000]}
        self.assertIn("draw=none", dibuja({**caja, "grosor": 0}))
        self.assertIn("draw opacity=0.1", dibuja({**caja, "claro": 90}))
        self.assertIn("ellipse", dibuja({**f, "clase": "elipse", "relleno": negro, "rect": [1000, 1000, 2000, 2000]}))

    def test_colores_por_punto(self):
        rgb = lambda *c: {"tipo": 3, "regular": 0, "rgb": list(c)}
        lista = [rgb(255, 0, 0), rgb(0, 0, 255)]
        cols = {("L", "B"): {"datos": ["x", "y", "x"]}, ("L", "C"): {"datos": [.5, 1.5, 9.]}}
        q = lambda p: motor.colores_por_punto({"pintas": p}, cols, "L", 3)
        rojo, azul = (motor.color(c, 0) for c in lista)
        self.assertEqual(q({"modo": "renglon", "lista": lista}), [rojo, azul, rojo])
        self.assertEqual(q({"modo": "categoria", "lista": lista, "columna": "B"}), [rojo, azul, rojo])
        self.assertEqual(q({"modo": "mapa", "lista": lista, "columna": "C", "niveles": [0, 1], "abajo": rgb(0, 0, 0)}), [rojo, azul, azul])
        self.assertIsNone(q({"modo": "categoria", "lista": lista, "columna": "Z"}))

    def test_forma_de_caja(self):
        """Sin caja puede quedar el intervalo, los puntos o solo la media."""
        dos = bytearray(400)
        self.assertTrue(motor.leer_opju.forma_de_caja(dos)["solo_media"])
        dos[0x0D] = 4
        self.assertFalse(motor.leer_opju.forma_de_caja(dos)["solo_media"])
        dos[0x0D], dos[330] = 0, 1
        self.assertFalse(motor.leer_opju.forma_de_caja(dos)["solo_media"])

    def test_errores_en_eje_cortado(self):
        """Las columnas del .dat y las que pide PGFPlots siempre son las mismas."""
        for error in ({"y": [(1, 2)]}, {"y": [1]}, {"y": []}):
            motor.escribir_pares(self.tmp / "e.dat", [(0, 0)], False, error)
            columnas = (self.tmp / "e.dat").read_text().split("\n")[0].split()
            for c in motor.re.findall(r"=(e[xy][+-]?)", motor.opciones_error(error)):
                self.assertIn(c, columnas)

    def test_alfabetos(self):
        self.assertEqual(motor.texto("磁（", True), "\\oriental{gbsn}{磁}(")
        self.assertEqual(motor.texto("Ж", True), "\\cirilico{Ж}")
        self.assertEqual(motor.texto("Ж"), "Ж")
        self.assertEqual(motor.texto("300\\g(\uf0b0)C \uf06d"), "300°C μ")
        self.assertEqual(motor.texto("\u212b", True), "\\AA{}")
        f = self.tmp / "a.tex"
        f.write_text("a \\oriental{gbsn}{磁}\\cirilico{Ж} b", encoding="utf-8")
        self.assertEqual(motor.sin_alfabetos(f).read_text(encoding="utf-8"), "a ?? b")
        self.assertIsNone(motor.sin_alfabetos(f))

    def test_polar_y_ternaria(self):
        eje = lambda a, b: {"min": a, "max": b, "paso": None, "escala": 0, "etiquetas": [True, True]}
        capa = {"coordenadas": "polar", "x": eje(0, 360), "y": eje(0, 10)}
        ve = lambda f, *p: [round(v, 6) for v in f(*p)]
        lugar = motor.lugares.marco_polar(capa, (0, 0, 8, 4), ["", ""])[1]  # el círculo cabe en el lado corto
        self.assertEqual(ve(lugar, 0, 10), [.75, .5])
        self.assertEqual(ve(lugar, 90, 10), [.5, 1])
        self.assertIsNone(lugar(0, -1))
        lugar = motor.lugares.marco_polar({**capa, "coordenadas": "polar desde arriba"}, (0, 0, 4, 4), ["", ""])[1]
        self.assertEqual(ve(lugar, 0, 10), [.5, 1])
        self.assertEqual(ve(lugar, 90, 10), [1, .5])
        self.assertIsNone(motor.lugares.marco_polar({**capa, "x": eje(None, 1)}, (0, 0, 4, 4), ["", ""]))
        lugar = motor.lugares.marco_ternario({"x": eje(0, 1), "y": eje(0, 1)}, (0, 0, 4, 4))[1]
        self.assertEqual(ve(lugar, 0, 1)[0], 0)
        self.assertEqual(ve(lugar, 0, 0)[0], 1)
        self.assertEqual(ve(lugar, 1, 0)[0], .5)

    @unittest.skipUnless(HAY_LATEX, "sin LaTeX")
    def test_graficas(self):
        for f in ("data+graph-7.0.opj", "reciprocal-scale-x.opj", "puntos-y-errores.opju"):
            d, _, columnas = motor.cargar(MUESTRAS / f, "cp1252")
            hechos, avisos = motor.hacer_grafica(d["graficas"][0], self.tmp, columnas, set(motor.DE_GRAFICAS), 100)
            self.assertEqual(set(hechos), set(motor.DE_GRAFICAS))
            self.assertEqual(avisos, [])


if __name__ == "__main__":
    unittest.main()
