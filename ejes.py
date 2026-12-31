# SPDX-License-Identifier: GPL-3.0-or-later
"""Ejes que LaTeX no tiene, con cortes o con escala recíproca, de probabilidad o logit, y las figuras sueltas de una gráfica.

En esos ejes cada dato se cambia por su lugar, de 0 a 1 a lo largo del eje, y las marcas se escriben a mano."""
import math
from statistics import NormalDist

LOG = (1, 7, 8)
ESCALAS = {2: "de probabilidad", 3: "probit", 4: "recíproca", 5: "recíproca con desfase", 6: "logit"}
HUECO = .02  # lo que ocupa un corte
REDONDOS = [.01, .1, 1, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 99, 99.9, 99.99]  # marcas en por ciento


def estirar(escala):
    """La función que vuelve lineal la escala. Da None donde no existe."""
    if escala in LOG:
        return lambda v: math.log10(v) if v > 0 else None
    if escala in (2, 3):
        return lambda v: NormalDist().inv_cdf(v / 100) if 0 < v < 100 else None
    if escala in (4, 5):
        mas = 273.14 if escala == 5 else 0
        return lambda v: 1 / (v + mas) if v + mas > 0 else None
    if escala == 6:
        return lambda v: math.log(v / (100 - v)) if 0 < v < 100 else None
    return lambda v: v


class Eje:
    """Lugar de cada valor en el eje. Los límites van de 0 a 1 aunque el eje esté al revés."""

    def __init__(self, eje, cortes=()):
        self.a, self.b, self.escala, self.paso = eje["min"], eje["max"], eje["escala"], eje["paso"]
        self.f = estirar(self.escala)
        self.sirve = None not in (self.a, self.b) and None not in (fa := self.f(self.a), fb := self.f(self.b)) and fa != fb
        self.tramos, self.pasos = [(0, 1, 0, 1)], [self.paso]
        if not self.sirve:
            return
        self.fa, self.largo = fa, fb - fa
        antes = lugar = 0
        partes, pasos = [], [self.paso]
        lados = [(sorted((self.crudo(d), self.crudo(h))), paso, por) for d, h, paso, por in cortes if None not in (self.crudo(d), self.crudo(h))]
        lados = sorted((q for q in lados if 0 < q[0][0] < q[0][1] < 1), key=lambda q: q[0])
        visto = 1 - sum(h - d for (d, h), _, _ in lados)
        for (d, h), paso, por in lados:
            # 50 es lo que Origin trae puesto, y entonces reparte según lo que se ve de cada lado
            por = (d - sum(z - y for (y, z), _, _ in lados if z <= d)) / visto if por == 50 else por / 100
            if antes < d < h < 1 and lugar < por < 1 - HUECO:
                partes.append((antes, d, lugar, por))
                pasos.append(paso)
                antes, lugar = h, por + HUECO
        self.tramos, self.pasos = partes + [(antes, 1, lugar, 1)], pasos
        self.huecos = [(p[3], q[2]) for p, q in zip(self.tramos, self.tramos[1:])]

    @property
    def raro(self):
        return self.sirve and (len(self.tramos) > 1 or self.escala in ESCALAS)

    def crudo(self, v):
        t = self.f(v)
        return None if t is None else (t - self.fa) / self.largo

    def lugar(self, v, orilla=False):
        """None si v cae dentro de un corte, o la orilla del corte si así se pide."""
        if not isinstance(v, (int, float)) or (g := self.crudo(v)) is None:
            return None
        for i, (g0, g1, p0, p1) in enumerate(self.tramos):
            if g < g0 and i:
                return p0 if orilla else None
            if g <= g1 or i == len(self.tramos) - 1:
                return p0 + (g - g0) / (g1 - g0) * (p1 - p0)

    def partir(self, pares, e, linea):
        """Pone los pares en su lugar a lo largo del eje e. Las líneas que cruzan un corte se interrumpen en sus orillas."""
        sale, previo = [], None
        for p in pares:
            g = self.crudo(p[e]) if all(isinstance(v, (int, float)) for v in p) else None
            if linea and g is not None and previo:
                q, h = previo
                cruces = [((t[k] - h) / (g - h), t[k + 2], sale_ == (g > h)) for t, k, sale_ in
                          [(t, 1, True) for t in self.tramos[:-1]] + [(t, 0, False) for t in self.tramos[1:]] if min(g, h) < t[k] < max(g, h)] if g != h else []
                for s, donde, entra in sorted(cruces):
                    m = [q[0] + (p[0] - q[0]) * s, q[1] + (p[1] - q[1]) * s]
                    m[e] = donde
                    if not entra and sale[-1:] != [(None, None)]:
                        sale.append((None, None))
                    sale.append(tuple(m))
                    if entra:
                        sale.append((None, None))
            v = None if g is None else self.lugar(p[e])
            sale.append((None, None) if v is None else (v, p[1]) if e == 0 else (p[0], v))
            previo = None if g is None else (p, g)
        return sale

    def error(self, v, d):
        """(hacia el inicio, hacia el final) de una barra de error, ya en lugares."""
        c, x, y = (self.lugar(q, True) if isinstance(q, (int, float)) else None for q in ((v, v - d, v + d) if isinstance(v, (int, float)) and isinstance(d, (int, float)) else (None,) * 3))
        if c is None:
            return 0, 0
        x, y = sorted((c if x is None else x, c if y is None else y))
        return min(max(c - x, 0), 10), min(max(y - c, 0), 10)

    def marcas(self, factor=0, rotular=None):
        """[(lugar, rótulo)]. rotular(a, b) da las de un eje de fechas."""
        sale = []
        for (g0, g1, p0, p1), paso in zip(self.tramos, self.pasos):
            x, y = sorted((self.valor(g0), self.valor(g1)))
            if rotular:
                nums = rotular(x, y)
            elif self.escala in LOG:
                base = {1: 10, 7: math.e, 8: 2}[self.escala]
                k = range(math.ceil(math.log(x, base) - 1e-9), math.floor(math.log(y, base) + 1e-9) + 1)
                nums = [(base ** i, f"${'e' if base == math.e else base}^{{{i}}}$") for i in k]
            elif self.escala in (2, 3, 6):
                nums = [(v, None) for v in REDONDOS if x <= v <= y]
            else:
                cuantos = abs((y - x) / paso) if paso else 99
                if not (.3 if len(self.tramos) > 1 else 1) <= cuantos <= 15:
                    crudo = (y - x) / max(2, round(6 * (p1 - p0)))
                    diez = 10 ** math.floor(math.log10(crudo))
                    paso = next(m * diez for m in (1, 2, 5, 10) if m * diez >= crudo)
                paso = abs(paso)
                nums = [(round(i * paso, 12), None) for i in range(math.ceil(x / paso - 1e-6), math.floor(y / paso + 1e-6) + 1)]
            sale += [(lugar, r if r is not None else f"{v / factor if factor else v:.6g}".replace("-", "$-$")) for v, r in nums if (lugar := self.lugar(v, True)) is not None and p0 - 1e-6 + .01 * (p0 > 0) <= lugar <= p1 + 1e-6 - .01 * (p1 < 1)]
        cerca, limpio = -1, []
        for lugar, r in sorted(sale):  # en las escalas raras las marcas se amontonan de un lado
            if lugar - cerca > (.05 if self.escala in ESCALAS or rotular else .012):
                limpio.append((lugar, r))
                cerca = lugar
        return limpio

    def valor(self, g):
        """El valor que va en la fracción g del eje, sin contar los cortes."""
        t = self.fa + g * self.largo
        if self.escala in LOG:
            return 10 ** t
        if self.escala in (2, 3):
            return NormalDist().cdf(t) * 100
        if self.escala in (4, 5):
            return 1 / t - (273.14 if self.escala == 5 else 0)
        return 100 / (1 + math.exp(-t)) if self.escala == 6 else t


def dibujar_cortes(x, y, caja, girada):
    """Las dos rayitas de cada corte, en los dos lados del cuadro. caja: (izquierda, abajo, ancho, alto) en cm."""
    l, b, an, al = caja
    sale = []
    for eje, acostado in ((x, not girada), (y, girada)):
        for p0, p1 in eje.huecos if eje.raro else ():
            for lado in (0, 1):
                (c0, c1), (dx, dy) = ((l + p0 * an, l + p1 * an), (.05, .12)) if acostado else ((b + p0 * al, b + p1 * al), (.12, .05))
                fijo = b + lado * al if acostado else l + lado * an
                en = (lambda c, d=0: f"({c:.3f}cm,{fijo + d:.3f}cm)") if acostado else (lambda c, d=0: f"({fijo + d:.3f}cm,{c:.3f}cm)")
                sale.append(f"\\draw[white, line width=2pt] {en(c0)} -- {en(c1)};\n")
                for c in (c0, c1):
                    m = (c, fijo) if acostado else (fijo, c)
                    sale.append(f"\\draw[line width=.5pt] ({m[0] - dx:.3f}cm,{m[1] - dy:.3f}cm) -- ({m[0] + dx:.3f}cm,{m[1] + dy:.3f}cm);\n")
    return "".join(sale)


def recortar(p, q, ancho, alto):
    """El pedazo de la recta p-q que queda dentro de la página y si se cortó cada punta, o None."""
    t0, t1, d = 0, 1, (q[0] - p[0], q[1] - p[1])
    for k, tope in ((0, ancho), (1, alto)):
        for s, c in ((-d[k], p[k]), (d[k], tope - p[k])):
            if s == 0:
                if c < 0:
                    return None
            elif s < 0:
                t0 = max(t0, c / s)
            else:
                t1 = min(t1, c / s)
    if t0 > t1:
        return None
    return (p[0] + d[0] * t0, p[1] + d[1] * t0), (p[0] + d[0] * t1, p[1] + d[1] * t1), t0 > 0, t1 < 1


def dibujar_figura(f, capa, x, y, pagina, esc, color, lineas):
    """El TikZ de una línea, flecha, rectángulo o elipse, en su lugar de la página."""
    (ancho, alto), (l, t, r, b) = pagina, capa["rect"]
    con = lambda c: c.get("tipo") not in (0, 1)  # 0 y 1 son sin color y automático
    trazo = f"line width={max(f['grosor'], .4) / 2:g}pt, {lineas[f['estilo']] if f['estilo'] < len(lineas) else 'solid'}"
    if f["clase"] != "linea":
        l, t, r, b = f["rect"]
        if r <= 0 or b <= 0 or l >= ancho or t >= alto or r <= l or b <= t:
            return ""
        borde = con(f["color"]) and f["grosor"] > 0
        ops = [f"draw={color(f['color'], 0)}, {trazo}" + (f", draw opacity={1 - f['claro'] / 100:g}" if f["claro"] else "") if borde else "draw=none"]
        if con(f["relleno"]):
            ops.append(f"fill={color(f['relleno'], 0)}" + (f", fill opacity={1 - f['claro'] / 100:g}" if f["claro"] else ""))
        elif not borde:
            return ""
        if f["clase"] == "rect":
            return f"\\draw[{', '.join(ops)}] ({l * esc:.3f}cm,{-t * esc:.3f}cm) rectangle ({r * esc:.3f}cm,{-b * esc:.3f}cm);\n"
        return f"\\draw[{', '.join(ops)}] ({(l + r) / 2 * esc:.3f}cm,{-(t + b) / 2 * esc:.3f}cm) ellipse [x radius={(r - l) / 2 * esc:.3f}cm, y radius={(b - t) / 2 * esc:.3f}cm];\n"
    ps = []
    for u, v in f["puntos"]:
        if None in (u, v):
            return ""
        if f["en"] == "datos":
            if not (x.sirve and y.sirve):
                return ""
            u, v = (y.lugar(u, True), x.lugar(v, True)) if capa.get("girada") else (x.lugar(u, True), y.lugar(v, True))
            if None in (u, v):
                return ""
            ps.append((l + u * (r - l), b - v * (b - t)))
        elif f["en"] == "capa":
            ps.append((l + u * (r - l), t + v * (b - t)))
        else:
            ps.append((u * ancho, v * alto))
    puntas = [list(p) for p in f["puntas"]]
    if len(ps) == 2:
        if not (rec := recortar(*ps, ancho, alto)):
            return ""
        ps = [rec[0], rec[1]]
        for p, cortada in zip(puntas, rec[2:]):
            if cortada:
                p[0] = 0
    elif not all(-ancho < u < 2 * ancho and -alto < v < 2 * alto for u, v in ps):
        return ""
    c, sale = color(f["color"], 0), []
    ps = [(u * esc, -v * esc) for u, v in ps]
    for i, vecino in ((0, 1), (-1, -2)):
        forma, an, la = puntas[i]
        dx, dy = ps[vecino][0] - ps[i][0], ps[vecino][1] - ps[i][1]
        if not forma or not (n := math.hypot(dx, dy)):
            continue
        # de pt a cm, a la escala de la página. Con líneas gruesas Origin agranda la punta, más o menos esto, medido en sus miniaturas
        an, la = ((max(v, 2) + 3 * max(f["grosor"] - .5, 0)) / 2 / 28.45 for v in (an, la))
        dx, dy, (px, py) = dx / n, dy / n, ps[i]
        base = px + dx * la, py + dy * la
        sale.append(f"\\fill[color={c}] ({px:.3f}cm,{py:.3f}cm) -- ({base[0] - dy * an / 2:.3f}cm,{base[1] + dx * an / 2:.3f}cm) -- ({base[0] + dy * an / 2:.3f}cm,{base[1] - dx * an / 2:.3f}cm) -- cycle;\n")
        if n > la:
            ps[i] = px + dx * la * .9, py + dy * la * .9
    q = [f"({u:.3f}cm,{v:.3f}cm)" for u, v in ps]
    claro = f", draw opacity={1 - f['claro'] / 100:g}" if f["claro"] else ""
    camino = f"{q[0]} .. controls {q[1]} and {q[2]} .. {q[3]}" if len(q) == 4 else f"{q[0]} -- {q[1]}"
    return f"\\draw[color={c}, {trazo}{claro}] {camino};\n" + "".join(sale)


def _num(v):
    return f"{v:.6g}".replace("-", "$-$")


def marco_polar(capa, caja, titulos):
    """Marco de una gráfica polar. caja: (x, y, ancho, alto) en cm.
    Devuelve (TikZ, función que lleva ángulo y radio a su lugar en la caja, de 0 a 1) o None si le faltan los límites."""
    a0, a1, r0, r1 = (capa[e][k] for e in "xy" for k in ("min", "max"))
    if None in (a0, a1, r0, r1) or a0 == a1 or r0 == r1 or capa["x"]["escala"] or capa["y"]["escala"]:
        return None
    vuelta = 2 * math.pi if abs(abs(a1 - a0) - 2 * math.pi) < .01 else 360
    entera, reloj = abs(a1 - a0) >= vuelta * .999, capa["coordenadas"] == "polar desde arriba"

    def hacia(a):
        a *= 360 / vuelta
        return math.radians(90 - a if reloj else a)
    x, y, w, h = caja
    cx, cy, radio = w / 2, h / 2, min(w, h) / 2  # un arco parcial se queda en su lugar del círculo completo

    def lugar(a, r):
        r = (r - r0) / (r1 - r0)
        if r < -1e-9 or not entera and not min(a0, a1) - 1e-9 <= a <= max(a0, a1) + 1e-9:
            return None
        return (cx + radio * r * math.cos(hacia(a))) / w, (cy + radio * r * math.sin(hacia(a))) / h

    def punto(a, r, mas=0):
        t = hacia(a)
        k = radio * (r - r0) / (r1 - r0) + mas
        return f"({x + cx + k * math.cos(t):.3f}cm,{y + cy + k * math.sin(t):.3f}cm)"

    def pasos(desde, hasta, paso):
        paso = abs(paso or 0)
        if not paso or abs(hasta - desde) / paso > 60:
            paso = abs(hasta - desde) / 6
        i, fin, sale = math.ceil(min(desde, hasta) / paso - 1e-9), max(desde, hasta), []
        while i * paso <= fin + paso * 1e-9:
            sale.append(i * paso)
            i += 1
        return sale
    sale = []
    for r in dict.fromkeys(pasos(r0, r1, capa["y"]["paso"]) + [r1]):
        k = radio * (r - r0) / (r1 - r0)
        if k > 1e-6:
            u, v = math.degrees(hacia(a0)), math.degrees(hacia(a1))
            sale.append(f"\\draw[{'line width=.5pt' if r == r1 else 'gray!50, line width=.3pt'}] {punto(a0, r)} arc[start angle={u:.3f}, end angle={v:.3f}, radius={k:.3f}cm];\n")
    for a in pasos(a0, a1, capa["x"]["paso"]):
        if entera and abs(a - max(a0, a1)) < 1e-9:
            continue
        orilla = not entera and (abs(a - a0) < 1e-9 or abs(a - a1) < 1e-9)
        sale.append(f"\\draw[{'line width=.5pt' if orilla else 'gray!50, line width=.3pt'}] {punto(a, r0)} -- {punto(a, r1)};\n")
        if any(capa["x"]["etiquetas"]):
            sale.append(f"\\node[font=\\small] at {punto(a, r1, .4)} {{{_num(a)}{'$^\\circ$' if vuelta == 360 else ''}}};\n")
    eje = a0 if not entera else 0 if reloj else vuelta / 4  # los radios se leen en la línea vertical
    lado = "east" if math.cos(hacia(eje)) < .7 else "north"
    if any(capa["y"]["etiquetas"]):
        for r in pasos(r0, r1, capa["y"]["paso"]):
            sale.append(f"\\node[font=\\footnotesize, anchor={lado}, inner sep=2pt] at {punto(eje, r)} {{{_num(r)}}};\n")
    if titulos[1]:
        sale.append(f"\\node[rotate=90, anchor=south] at ({x - .7:.3f}cm,{y + h / 2:.3f}cm) {{{titulos[1]}}};\n")
    if titulos[0]:
        sale.append(f"\\node[anchor=north] at ({x + w / 2:.3f}cm,{y - .5:.3f}cm) {{{titulos[0]}}};\n")
    return "".join(sale), lugar


def marco_ternario(capa, caja):
    """Marco de una gráfica ternaria, con X completa arriba, Y abajo a la izquierda y Z abajo a la derecha."""
    if any((capa[e]["min"], capa[e]["max"]) != (0, 1) for e in "xy"):
        return None
    x, y, w, h = caja
    lado = min(w, h / (alto := math.sqrt(3) / 2))
    cx, cy = (w - lado) / 2, (h - lado * alto) / 2

    def lugar(a, b):
        return (cx + lado * (1 - b - a / 2)) / w, (cy + lado * a * alto) / h
    sale, paso = [], capa["x"]["paso"] or .25

    def punto(a, b):
        u, v = lugar(a, b)
        return f"({x + u * w:.3f}cm,{y + v * h:.3f}cm)"
    if any(capa["x"]["etiquetas"]) and .02 < paso < 1:
        for i in range(1, round(1 / paso + .499)):
            v = i * paso
            sale += [f"\\draw[gray!50, line width=.3pt] {punto(*p)} -- {punto(*q)};\n" for p, q in (((v, 0), (v, 1 - v)), ((0, v), (1 - v, v)), ((1 - v, 0), (0, 1 - v)))]
            sale.append(f"\\node[font=\\footnotesize, anchor=north] at {punto(v, 0)} {{{_num(v)}}};\n\\node[font=\\footnotesize, anchor=west] at {punto(1 - v, v)} {{{_num(v)}}};\n"
                        f"\\node[font=\\footnotesize, anchor=east] at {punto(0, 1 - v)} {{{_num(v)}}};\n")
    sale.append(f"\\draw[line width=.5pt] {punto(0, 0)} -- {punto(1, 0)} -- {punto(0, 1)} -- cycle;\n")
    return "".join(sale), lugar
