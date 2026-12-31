# SPDX-License-Identifier: GPL-3.0-or-later
"""Mapas de color, contornos y mapas de calor: de los datos a una imagen PNG y sus líneas de nivel."""
import math
import struct
import zlib
from bisect import bisect_right

TOPE = 6000  # con más puntos dispersos la triangulación tarda demasiado


def png(ancho, alto, filas, paleta):
    """PNG con paleta. filas: listas de índices, de arriba abajo. En la paleta, None es transparente."""
    def trozo(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    if len(paleta) <= 256:
        cab = trozo(b"IHDR", struct.pack(">2I5B", ancho, alto, 8, 3, 0, 0, 0)) + trozo(b"PLTE", b"".join(bytes(c or (255, 255, 255)) for c in paleta))
        if None in paleta:
            cab += trozo(b"tRNS", bytes(0 if c is None else 255 for c in paleta))
        crudo = b"".join(b"\0" + bytes(f) for f in filas)
    else:
        cab = trozo(b"IHDR", struct.pack(">2I5B", ancho, alto, 8, 6, 0, 0, 0))
        tonos = [bytes(c) + b"\xff" if c else b"\xff\xff\xff\0" for c in paleta]
        crudo = b"".join(b"\0" + b"".join([tonos[i] for i in f]) for f in filas)
    return b"\x89PNG\r\n\x1a\n" + cab + trozo(b"IDAT", zlib.compress(crudo, 6)) + trozo(b"IEND", b"")


def interpolar(bs, zs, donde):
    """Los valores de una franja en cada lugar. Fuera de ella vale su extremo, y junto a un hueco no hay valor."""
    sale, n = [], len(bs)
    for b in donde:
        i = bisect_right(bs, b)
        if i == 0:
            sale.append(zs[0])
        elif i == n:
            sale.append(zs[-1])
        else:
            p, q = zs[i - 1], zs[i]
            sale.append(None if p is None or q is None else p + (q - p) * (b - bs[i - 1]) / (bs[i] - bs[i - 1]))
    return sale


def por_franjas(franjas, as_, bs):
    """z[a][b] a partir de franjas (a, [b...], [z...]) ordenadas, uniendo cada una con la siguiente."""
    lugares = [f[0] for f in franjas]
    listas, sale, n, vacia = {}, [], len(franjas), [None] * len(bs)

    def franja(i):
        if i not in listas:
            listas[i] = interpolar(franjas[i][1], franjas[i][2], bs)
        return listas[i]
    for a in as_:
        i = min(bisect_right(lugares, a), n - 1)
        if n < 2 or not lugares[0] <= a <= lugares[-1]:
            sale.append(vacia)
            continue
        t = (a - lugares[i - 1]) / (lugares[i] - lugares[i - 1])
        p, q = franjas[i - 1][1], franjas[i][1]
        lo, hi = p[0] + (q[0] - p[0]) * t, p[-1] + (q[-1] - p[-1]) * t
        eps = 1e-9 * (abs(hi) + abs(lo))
        lo, hi = lo - eps, hi + eps
        sale.append([u + (v - u) * t if lo <= b <= hi and u is not None and v is not None else None for b, u, v in zip(bs, franja(i - 1), franja(i))])
    return sale


def por_celdas(puntos, xs, ys):
    """z[x][y] de una cuadrícula incompleta. Se llenan las celdas con sus cuatro esquinas, y la mitad de las que tienen tres."""
    z = {(x, y): v for x, y, v in puntos}
    cx, cy = (sorted({p[e] for p in puntos}) for e in (0, 1))

    def lugar(c, v):
        i = min(bisect_right(c, v), len(c) - 1)
        return (c[i - 1], c[i], (v - c[i - 1]) / (c[i] - c[i - 1])) if c[0] <= v <= c[-1] else None
    alturas, sale = [lugar(cy, y) for y in ys], []
    for x in xs:
        if not (u := lugar(cx, x)):
            sale.append([None] * len(ys))
            continue
        x0, x1, s = u
        fila, antes, esquinas = [], None, ()
        for w in alturas:
            v = None
            if w:
                if w[0] != antes:
                    antes, esquinas = w[0], (z.get((x0, w[0])), z.get((x1, w[0])), z.get((x0, w[1])), z.get((x1, w[1])))
                (a, b, c, d), t = esquinas, w[2]
                faltan = esquinas.count(None)
                if not faltan:
                    v = (a + (b - a) * s) * (1 - t) + (c + (d - c) * s) * t
                elif faltan == 1:
                    if d is None:
                        v = a + (b - a) * s + (c - a) * t if s + t <= 1 else None
                    elif a is None:
                        v = d + (c - d) * (1 - s) + (b - d) * (1 - t) if s + t >= 1 else None
                    elif b is None:
                        v = c + (d - c) * s + (a - c) * (1 - t) if s <= t else None
                    else:
                        v = b + (a - b) * (1 - s) + (d - b) * t if s >= t else None
            fila.append(v)
        sale.append(fila)
    return sale


def triangular(pts):
    """Triangulación de Delaunay (Bowyer y Watson). Devuelve ternas de índices."""
    n = len(pts)
    pts = [*pts, (-50.0, -50.0), (60.0, -50.0), (0.0, 70.0)]  # los puntos vienen entre 0 y 1

    def circulo(a, b, c):
        (ax, ay), (bx, by), (cx, cy) = pts[a], pts[b], pts[c]
        d = 2 * ((bx - ax) * (cy - ay) - (by - ay) * (cx - ax))
        if not d:
            return 0.0, 0.0, math.inf
        p, q = (bx - ax) ** 2 + (by - ay) ** 2, (cx - ax) ** 2 + (cy - ay) ** 2
        ux, uy = ((cy - ay) * p - (by - ay) * q) / d, ((bx - ax) * q - (cx - ax) * p) / d
        return ax + ux, ay + uy, ux * ux + uy * uy
    vivos, hechos = {(n, n + 1, n + 2): circulo(n, n + 1, n + 2)}, []
    for i in sorted(range(n), key=lambda i: pts[i]):  # de izquierda a derecha, y se apartan los que ya no cambian
        x, y = pts[i]
        orilla = {}
        for t, (cx, cy, r) in list(vivos.items()):
            if x > cx and (x - cx) ** 2 > r:
                hechos.append(t)
                del vivos[t]
            elif (x - cx) ** 2 + (y - cy) ** 2 < r * (1 + 1e-12):
                del vivos[t]
                for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                    if (e[1], e[0]) in orilla:
                        del orilla[e[1], e[0]]
                    else:
                        orilla[e] = None
        for a, b in orilla:
            vivos[a, b, i] = circulo(a, b, i)
    return [t for t in [*hechos, *vivos] if max(t) < n]


def por_triangulos(puntos, xs, ys):
    """z[x][y] de puntos dispersos."""
    x0, x1, y0, y1 = (f(p[k] for p in puntos) for k in (0, 1) for f in (min, max))
    dx, dy = x1 - x0 or 1, y1 - y0 or 1
    p = [((x - x0) / dx, (y - y0) / dy) for x, y, _ in puntos]
    us, vs = [(x - x0) / dx for x in xs], [(y - y0) / dy for y in ys]
    al_u, al_v = us[0] > us[-1], vs[0] > vs[-1]
    us, vs = us[::-1] if al_u else us, vs[::-1] if al_v else vs
    sale = [[None] * len(ys) for _ in xs]
    for a, b, c in triangular(p):
        (ax, ay), (bx, by), (cx, cy) = p[a], p[b], p[c]
        d = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        if abs(d) < 1e-14:
            continue
        za, zb, zc = puntos[a][2], puntos[b][2], puntos[c][2]
        j0, j1 = bisect_right(vs, min(ay, by, cy) - 1e-9), bisect_right(vs, max(ay, by, cy) + 1e-9)
        for i in range(bisect_right(us, min(ax, bx, cx) - 1e-9), bisect_right(us, max(ax, bx, cx) + 1e-9)):
            for j in range(j0, j1):
                s = ((us[i] - ax) * (cy - ay) - (vs[j] - ay) * (cx - ax)) / d
                t = ((bx - ax) * (vs[j] - ay) - (by - ay) * (us[i] - ax)) / d
                if s >= -1e-9 and t >= -1e-9 and s + t <= 1 + 1e-9:
                    sale[i][j] = za + s * (zb - za) + t * (zc - za)
    sale = sale[::-1] if al_u else sale
    return [f[::-1] for f in sale] if al_v else sale


def valores(d, xs, ys):
    """z[x][y] en los lugares pedidos. d: una matriz con sus coordenadas, o puntos sueltos."""
    if "z" in d:  # z va por columnas
        franjas = sorted(((x, *map(list, zip(*sorted(zip(d["ys"], c), key=lambda q: q[0])))) for x, c in zip(d["xs"], d["z"])), key=lambda f: f[0])
        return por_franjas([f for i, f in enumerate(franjas) if not i or f[0] > franjas[i - 1][0]], xs, ys)
    puntos = list({(x, y): (x, y, z) for x, y, z in d["puntos"]}.values())
    grupos = [{}, {}]
    for p in puntos:
        for e in (0, 1):
            grupos[e].setdefault(p[e], []).append((p[1 - e], p[2]))
    e = len(grupos[1]) < len(grupos[0])
    if len(puntos) < 3 or len(grupos[e]) < 2:
        return None
    nx, ny = map(len, grupos)
    if len(puntos) < nx * ny <= 3 * len(puntos):  # una cuadrícula a la que le faltan lugares
        return por_celdas(puntos, xs, ys)
    if len(puntos) >= 3 * len(grupos[e]):  # casi siempre van en renglones o columnas
        franjas = [(a, *map(list, zip(*sorted(g)))) for a, g in sorted(grupos[e].items())]
        normal = sorted(len(f[1]) for f in franjas)[len(franjas) // 2]
        franjas = [f for f in franjas if len(f[1]) * 10 >= normal]  # con unos cuantos puntos sueltos dejaría un hueco
        if not e:
            return por_franjas(franjas, xs, ys)
        return [list(c) for c in zip(*por_franjas(franjas, ys, xs))]
    if len(puntos) > TOPE:
        puntos = puntos[::-(-len(puntos) // TOPE)]
    return por_triangulos(puntos, xs, ys)


def lineas(z, nivel):
    """Líneas de nivel de z[i][j], en unidades de la cuadrícula. Cada una es una lista de puntos."""
    vecinos, lugar = {}, {}

    def corte(i, j, k, l):
        a, b = z[i][j], z[k][l]
        t = (nivel - a) / (b - a)
        return i + (k - i) * t, j + (l - j) * t
    for i in range(len(z) - 1):
        c0, c1 = z[i], z[i + 1]
        for j in range(len(c0) - 1):
            a, b, c, d = c0[j], c1[j], c1[j + 1], c0[j + 1]
            if None in (a, b, c, d):
                continue
            s = (a >= nivel) + 2 * (b >= nivel) + 4 * (c >= nivel) + 8 * (d >= nivel)
            if s in (0, 15):
                continue
            cruces = []
            for si, clave, q in (((s ^ s >> 1) & 1, (i, j, 0), (i, j, i + 1, j)), ((s >> 1 ^ s >> 2) & 1, (i + 1, j, 1), (i + 1, j, i + 1, j + 1)),
                                 ((s >> 2 ^ s >> 3) & 1, (i, j + 1, 0), (i, j + 1, i + 1, j + 1)), ((s >> 3 ^ s) & 1, (i, j, 1), (i, j, i, j + 1))):
                if si:
                    cruces.append(clave)
                    if clave not in lugar:
                        lugar[clave] = corte(*q)
            if len(cruces) == 4 and (s == 5) == ((a + b + c + d) / 4 >= nivel):  # silla, se decide con el centro
                cruces = cruces[1:] + cruces[:1]
            for p, q in zip(cruces[::2], cruces[1::2]):
                vecinos.setdefault(p, []).append(q)
                vecinos.setdefault(q, []).append(p)
    sale, vistos = [], set()
    for ini in sorted(vecinos, key=lambda k: len(vecinos[k])):  # primero las que tienen punta, luego las cerradas
        if ini in vistos:
            continue
        cadena, k = [], ini
        while k is not None:
            vistos.add(k)
            cadena.append(lugar[k])
            sig = next((v for v in vecinos[k] if v not in vistos), None)
            if sig is None and len(cadena) > 2 and ini in vecinos[k] and k != ini:
                cadena.append(lugar[ini])
            k = sig
        if len(cadena) > 1:
            sale.append(cadena)
    return sale
