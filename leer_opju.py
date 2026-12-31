# SPDX-License-Identifier: GPL-3.0-or-later
"""Lee las hojas y las gráficas de los .opju, el formato de Origin desde la versión 2018.

La forma en que van comprimidos los números se tomó de las notas de origin_data_rescue, de I. Radulov (licencia MIT),
https://github.com/iliya-radulov/origin_data_rescue. Las celdas de texto y las fichas de columna se descifraron
comparando archivos públicos con las miniaturas que Origin guarda en ellos. Las gráficas usan las estructuras del .opj, descritas en liborigin."""
import ast
import operator
import re
import struct

NOMBRE = re.compile(rb"[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9]+(?:@\d+)?")
CONTORNO = re.compile(rb"CS_\d+")  # coordenadas de las líneas de un contorno, no son columnas pero cuentan en su orden
MATRIZ = re.compile(rb"[A-Za-z][A-Za-z0-9]*(?:@\d+)?(?=[\x80-\x9f][\x01-\x07].[\x50\x51])", re.S)  # sus datos llevan solo el nombre del libro
TRIPLE = re.compile(rb"(?<=[\x80-\xbf])(?=(?:[\x01-\x19][A-Za-z0-9_]+)?[\xc0-\xd9][A-Za-z0-9][\x01-\x19\xc0-\xd9][A-Za-z0-9_])")
NOTA = re.compile(rb"(?=([\x01-\x19])([A-Za-z][A-Za-z0-9_]*)\0\n)")
FALTA = -1.23456789e-300
BYTES = (0, 1, 2, 3, 5, 6, 7, 8)
M64 = (1 << 64) - 1


class NoEntendido(ValueError):
    pass


def entero(b, p):
    v = s = 0
    while True:
        x = b[p]
        p += 1
        v |= (x & 127) << s
        if x < 128:
            return v, p
        s += 7
        if s > 35:
            raise NoEntendido("entero demasiado largo")


def fpc(b, p, n):
    """n números comprimidos con FPC (Burtscher y Ratanaworabhan, 2009)."""
    f, d, hf, hd, ult, sale = [0] * 4096, [0] * 4096, 0, 0, 0, []
    while len(sale) < n:
        par = b[p]
        p += 1
        for c in (par & 15, par >> 4):
            k = BYTES[c & 7]
            if p + k > len(b):
                raise NoEntendido("se acaba el archivo")
            r = int.from_bytes(b[p:p + k], "little")
            p += k
            if len(sale) == n:
                break  # relleno cuando n es impar
            v = r ^ ((d[hd] + ult) & M64 if c & 8 else f[hf])
            f[hf] = v
            hf = (hf << 6 ^ v >> 48) & 4095
            e = (v - ult) & M64
            d[hd] = e
            hd = (hd << 2 ^ e >> 40) & 4095
            ult = v
            sale.append(v)
    return list(struct.unpack(f"<{n}d", struct.pack(f"<{n}Q", *sale))), p


def tramo(b, p, tope):
    """Números. Un largo par es un valor repetido, uno impar una lista."""
    largo, p = entero(b, p)
    n, t = (largo + 1) // 2 or 1, b[p]
    p += 1
    if n > tope:
        raise NoEntendido("tramo de largo imposible")
    if t == 0x0C:
        return fpc(b, p, n)
    if t == 0x65:
        return [None] * n, p
    if t == 0x64:
        return [0.0] * n, p
    if t % 9 == 8 and t <= 80:
        k = t // 9
        return [struct.unpack("<d", bytes(8 - k) + b[p:p + k])[0]] * n, p + k
    raise NoEntendido(f"tramo de tipo {t:#x}")


class Texto(int):
    """Lugar de una celda de texto dentro del bloque de textos de la columna."""


def tramo_texto(b, p, tope, junto=False):
    """Lugares de texto, donde 0 es una celda vacía. Misma idea: par repite, impar enumera. Si va junto, ahí mismo está cada texto tras su largo."""
    largo, p = entero(b, p)
    n = (largo + 1) // 2 or 1
    if n > tope:
        raise NoEntendido("tramo de largo imposible")
    v = []
    for _ in range(n if largo % 2 else 1):
        x, p = entero(b, p)
        if junto:
            if x > 1 << 16 or p + x > len(b):
                raise NoEntendido("texto demasiado largo")
            v.append(b[p:p + x].decode("utf-8", "replace") or None)
            p += x
        else:
            v.append(Texto(x) if x else None)
    return (v if largo % 2 else v * n), p


def lz4(b, p, fin, largo):
    sale = bytearray()
    while p < fin:
        t = b[p]
        p += 1
        n = t >> 4
        if n == 15:
            while True:
                n += b[p]
                p += 1
                if b[p - 1] != 255:
                    break
        sale += b[p:p + n]
        p += n
        if p >= fin:
            break
        d = b[p] | b[p + 1] << 8
        p += 2
        n = (t & 15) + 4
        if n == 19:
            while True:
                n += b[p]
                p += 1
                if b[p - 1] != 255:
                    break
        if not 0 < d <= len(sale):
            raise NoEntendido("texto comprimido dañado")
        for _ in range(n):
            sale.append(sale[-d])
    if len(sale) != largo:
        raise NoEntendido("texto de otro largo")
    return bytes(sale)


def columna(b, ini, fin):
    """(valores, posición donde acaba). La marca no siempre dice cómo van los textos, así que se prueban las otras formas."""
    try:
        return valores(b, ini, fin)
    except NoEntendido as e:
        if str(e) == "sin registro":
            raise
        for forma in ({"otra": True}, {"categorias": True}):
            try:
                return valores(b, ini, fin, **forma)
            except NoEntendido:
                pass
        raise


def valores(b, ini, fin, otra=False, categorias=False):
    """(valores, posición donde acaba). El tipo va tras un 00, o tras 26 bytes que empiezan con 18 18."""
    p, fin = ini, min(ini + 40, fin, len(b) - 27)
    while p < fin and b[p] and b[p:p + 9] != b"\x18\x18" + bytes(7):  # lo que queda de la ficha, como en ceros()
        p += b[p] + 1 if b[p] < 0x80 else 1 if b[p] < 0xC0 else 2
    if not ini + 4 <= p < fin or b[p - 1] < 0x80 or b[p] == 0 and b[p + 1] not in (4, 5):
        raise NoEntendido("sin registro")
    try:
        categorias, junto = categorias or b[p - 1] == 0x98, (b[p - 1] in (0x9B, 0x9D)) != otra
        peso = int.from_bytes(b[p + 9:p + 17], "little") if b[p] else 0  # cuántos bytes debe ocupar
        acaba = p + 26 + peso if 0 < peso < len(b) else 0
        p += 1 if b[p] == 0 else 26
        tipo = b[p]
        if tipo not in (4, 5):
            raise NoEntendido(f"columna de tipo {tipo}")
        filas, p = entero(b, p + 1)
        sale = []
        while len(sale) < filas:
            if categorias:  # cada celda es su largo y su texto
                n, p = entero(b, p)
                if n > 4096 or n and min(b[p:p + n]) < 9:
                    raise NoEntendido("texto demasiado largo")
                sale.append(b[p:p + n].decode("utf-8", "replace") or None)
                p += n
                continue
            n = 1
            if b[p:p + 2] == b"\xff\xff":
                n, p = entero(b, p + 2)
            clase = b[p]
            if clase > 1 and not sale and n == 1:  # puros números, los tramos van seguidos y sin encabezado
                while len(sale) < filas:
                    x, p = tramo(b, p, filas - len(sale))
                    sale += x
                break
            if clase > 1 and clase != 3:  # el 3 es un número con alguna marca
                raise NoEntendido(f"grupo de clase {clase} en la fila {len(sale)} de {filas}")
            p += 1
            van = []
            if n > filas - len(sale):
                raise NoEntendido("más valores que filas")
            while len(van) < n:
                x, p = tramo_texto(b, p, n, junto) if clase == 1 else tramo(b, p, n)
                van += x
            if len(van) != n:
                raise NoEntendido("el grupo no suma")
            sale += van
        if acaba and p not in (acaba, acaba - 2):
            raise NoEntendido("el tamaño no coincide")
        while sale and sale[-1] is None:
            sale.pop()
        return sale, p
    except (IndexError, struct.error) as e:
        raise NoEntendido(str(e)) from None


def textos(b, p, v):
    """Cambia cada lugar de texto por su texto, que está en un bloque comprimido tras la columna."""
    marca = b"_MSER_STRINGS_PSET\x05\x01"
    k = b.find(marca, p, p + 1000)
    if k < 0:
        raise NoEntendido("sin bloque de textos")
    k += len(marca)
    try:
        n, k = entero(b, k)
        r = lz4(b, k + 5, k + 1 + n, int.from_bytes(b[k + 1:k + 5], "little"))
    except IndexError:
        raise NoEntendido("texto comprimido dañado") from None
    if r[:4] != b"\x77\x11\x11\x11":
        raise NoEntendido("bloque de textos desconocido")
    r = r[24:]

    def uno(x):
        if not isinstance(x, Texto):
            return x
        f = r.find(b"\0", x - 1)
        if f < 0 or x > 1 and r[x - 2]:
            raise NoEntendido("lugar de texto imposible")
        return r[x - 1:f].decode("utf-8", "replace")
    return [uno(x) for x in v]


def nombres(b):
    """[(posición, nombre, posición donde acaba)] de lo que parece el nombre de un conjunto de datos."""
    ms = {m.end(): (m.start(), m[0]) for r in (MATRIZ, NOMBRE) for m in r.finditer(b) if m.start() and b[m.start() - 1] == len(m[0])}
    for m in TRIPLE.finditer(b):  # con tres letras iguales seguidas el nombre va comprimido, como en ceros()
        p, n = m.start(), b""
        while p < len(b) - 2 and len(n) < 60 and (b[p] < 0x40 and b[p] or b[p] >= 0xC0):
            n, p = (n + b[p + 1:p + 1 + b[p]], p + 1 + b[p]) if b[p] < 0x40 else (n + b[p + 1:p + 2] * (b[p] - 0xC0 + 3), p + 2)
        if NOMBRE.fullmatch(n):
            ms[p] = m.start(), n
    return sorted((p, n, fin) for fin, (p, n) in ms.items())


def conjuntos(b):
    """Va dando (posición, nombre, valores o None, motivo, posición donde acaban)."""
    ms = nombres(b)
    for i, (ini, nombre, sigue) in enumerate(ms):
        fin = ms[i + 1][0] if i + 1 < len(ms) else len(b)
        if CONTORNO.fullmatch(nombre):
            yield ini, nombre.decode(), None, "contorno", sigue
            continue
        try:
            v, p = columna(b, sigue, fin)
            v = [None if x == FALTA else x for x in v]
            if any(isinstance(x, Texto) for x in v):
                v = textos(b, p, v)
            malos = any(x is not None and not abs(x) < 1e300 for x in v if not isinstance(x, str))
            yield ini, nombre.decode(), None if malos else v, "números imposibles" if malos else "", p
        except NoEntendido as e:
            yield ini, nombre.decode(), None, str(e), 0


FICHA = re.compile(rb"\x01\x10\x80[\x01-\x07]|[\x05-\x09]\x10[\x00-\xff]{2}\0")


def ceros(b, p, tope):
    """Descomprime una estructura: n y n bytes tal cual, 80 + n son n + 3 ceros, c0 + n repite n + 3 veces lo que sigue."""
    sale = bytearray()
    while len(sale) < tope:
        c = b[p]
        p += 1
        if c == 0:
            break
        if c < 0x80:
            sale += b[p:p + c]
            p += c
        elif c < 0xC0:
            sale += bytes(c - 0x80 + 3)
        else:
            sale += b[p:p + 1] * (c - 0xC0 + 3)
            p += 1
    return bytes(sale), p


def ficha(b, p):
    """(tipo, letra, filas, clase de valor, posición) si ahí empieza la ficha de una columna."""
    try:
        r, q = ceros(b, p, 503)
    except IndexError:
        return None
    n = r[18:30].split(b"\0")[0]
    if len(r) < 300 or r[0] != 0x10 or r[17] > 8 or not re.fullmatch(rb"[A-Za-z][A-Za-z0-9]*", n):
        return None
    return r[17], n.decode(), int.from_bytes(r[11:15], "little"), (r[0x1E] & 15, r[0x1F]), q


HOJA = re.compile(rb"\x0a\x00\x10\x01\x09_SEPD")


def rotulo(b, p, fin):
    """Último texto de la ficha: largo + 1, largo y el texto, que acaba en 00 o en una tira de espacios."""
    mejor = ""
    while p < fin - 2:
        try:
            fuera, q = entero(b, p)
            dentro, q2 = entero(b, q)
        except (NoEntendido, IndexError):
            p += 1
            continue
        p += 1
        z = q + fuera
        if not 1 <= dentro < fuera <= dentro + 6 or z > fin:
            continue
        t, cola = b[q2:q2 + dentro], b[q2 + dentro:z]
        if not cola and t[-1:] == b"\0":
            t = t[:-1]
        elif not (len(cola) == 4 and cola[0] == 0xC1 and cola[1] == 32 and cola[3] == 0):
            continue
        if all(c > 31 or c in (9, 10, 13) for c in t):
            try:
                mejor = t.decode("utf-8") or mejor
            except UnicodeDecodeError:
                continue
            if t:
                p = z
    return mejor


def fichas(b, libros):
    """{(libro, hoja, letra): (tipo, rótulo)} y {(libro, hoja): nombre}."""
    vent = sorted((m.start(1), l) for l in libros  # el nombre puede diferir en mayúsculas
                  for m in re.finditer(rb"\x80.{1,4}?\0\0(" + re.escape(l.encode()) + rb")(?![A-Za-z0-9_@])", b, re.S | re.I))
    cols, hojas = {}, {}
    for i, (ini, l) in enumerate(vent):
        fin = vent[i + 1][0] if i + 1 < len(vent) else len(b)
        ms = [(m.start(), *f) for m in FICHA.finditer(b, ini, fin) if (f := ficha(b, m.start()))]
        sep = [m.start() for m in HOJA.finditer(b, ini, fin)]
        num = 0 if sep else 1
        vistas, js = set(), 0
        if any(k[0] == l for k in cols):
            continue
        for k, (p, tipo, c, largo, clase, q) in enumerate(ms):
            while js < len(sep) and sep[js] < p:
                num, js, vistas = num + 1, js + 1, set()
                e = sep[js - 1]
                n = next((n for n in range(1, 120) if b[e - n - 1] == n and min(b[e - n:e]) > 31), 0)
                hojas[l, num] = b[e - n:e].decode("utf-8", "replace") if n else ""
            if c in vistas:
                if sep:
                    continue
                num, vistas = num + 1, set()
            vistas.add(c)
            z = min(ms[k + 1][0] if k + 1 < len(ms) else fin, q + 3000, next((s for s in sep if s > p), fin))
            cols[l, num, c] = (tipo, rotulo(b, q, z), largo, clase)
    return cols, hojas


def emparejar(datos, cols):
    """Hoja del libro que toca a cada (libro, número interno). Los números tienen huecos si se borraron hojas,
    así que se comparan las columnas y sus filas. Lo dudoso se queda sin pareja."""
    de, fichas_de, res = {}, {}, {}
    for (l, h, c), v in datos.items():
        de.setdefault(l, {}).setdefault(h, {})[c] = len(v)
    for (l, h, c), f in cols.items():
        fichas_de.setdefault(l, {})[h, c] = f[2]
    for l, hojas in de.items():
        fs = {}
        for (h, c), n in fichas_de.get(l, {}).items():
            fs.setdefault(h, {})[c] = n

        def puntos(h, n):  # -1 si no puede ser, si no cuántas columnas tienen justo esas filas
            a, f = hojas[h], fs.get(n)
            if not f or any(c not in f or a[c] > f[c] + 1 for c in a):
                return -1
            return sum(a[c] == f[c] for c in a)
        mejor = {h: max((puntos(h, n) for n in fs), default=-1) for h in hojas}
        if all(0 <= mejor[h] == puntos(h, h) for h in hojas):
            res.update({(l, h): h for h in hojas})
            continue
        libres = sorted(fs)
        for h in sorted(hojas):
            n = next((n for n in libres if 0 < mejor[h] == puntos(h, n)), None)
            if n:
                res[l, h] = n
                libres.remove(n)
    return res


# ---------- gráficas ----------
# Son las estructuras del .opj (ventana, capa, rótulo, curva, eje), cada una en un bloque 80, largo y contenido sin sus ceros.
# Qué hay en cada lugar de ellas se tomó de liborigin.
NOMBRE_VENTANA = re.compile(rb"\0\0([A-Za-z][A-Za-z0-9_]{0,23})\0")
NOMBRE_ROTULO = re.compile(rb"[A-Za-z_&0-9][\x20-\x7e]*\0")


def bloque(b, p):
    """(contenido, posición donde acaba) del bloque que empieza en p, o None si ahí no hay uno."""
    try:
        n, p = entero(b, p + 1)
        fin, sale = p + n, bytearray()
        if not 2 < n < 5000 or fin > len(b):
            return None
        while p < fin:
            c = b[p]
            p += 1
            if c == 0:
                return None
            if c < 0x80:
                sale += b[p:p + c]
                p += c
            elif c < 0xC0:
                sale += bytes(c - 0x80 + 3)
            else:
                sale += b[p:p + 1] * (c - 0xC0 + 3)
                p += 1
        return (bytes(sale), p) if p == fin else None
    except (NoEntendido, IndexError):
        return None


def bloques(b, p):
    """Va dando (qué es, contenido, posición donde acaba) de los bloques que se reconocen por su tamaño y forma."""
    while (p := b.find(b"\x80", p)) >= 0:
        r, fin = bloque(b, p) or (b"", 0)
        n, que = len(r), ""
        if 190 < n < 300 and NOMBRE_VENTANA.match(r):
            que = "ventana"
        elif 350 < n < 460 and 0x0A in (b[p - 1], b[p - 1] or b[p - 2]):
            que = "capa"
        elif 125 < n < 200 and NOMBRE_ROTULO.match(r, 0x46):
            que = "rotulo"
        elif 500 < n < 600:
            que = {0x10: "columna", 0x11: "eje"}.get(r[0], "curva")
        if que:
            yield que, r, fin
        p = fin if que else p + 1


def contenido(b, p):
    """Lo que sigue a un rótulo: 80 sin ceros, 81 comprimido con LZ4, o su largo y tal cual."""
    try:
        if b[p] == 0x80 and (r := bloque(b, p)):
            return r[0]
        if b[p] == 0x81:
            largo, q = entero(b, p + 1)
            n, q = entero(b, q)
            if n <= largo < 1 << 20 and q + n <= len(b):
                try:
                    return lz4(b, q, q + n, largo)
                except (NoEntendido, IndexError):
                    pass
        n, q = entero(b, p)
        return b[q:q + n]
    except (NoEntendido, IndexError):
        return b""


def cadena(r, p=0, n=None):
    return r[p:None if n is None else p + n].split(b"\0")[0].decode("utf-8", "replace")


def tinta(r, p):
    a, z, c, d = r[p:p + 4] if len(r) >= p + 4 else (0, 0, 0, 0)
    if d == 1:
        return {"tipo": 3, "regular": 0, "rgb": [a, z, c]}
    if d == 0 and a >= 0x64:
        return {"tipo": 5, "regular": 0}
    if d == 0x20:
        return {"tipo": 4, "regular": 0}
    if d == 0xFF and a in (0xFC, 0xF7):
        return {"tipo": 0 if a == 0xFC else 1, "regular": 0}
    return {"tipo": 2, "regular": a}


def real(r, p):
    v = struct.unpack_from("<d", r, p)[0]
    return v if abs(v) < 1e300 and v != FALTA else None


def corto(r, p):
    return struct.unpack_from("<H", r, p)[0]


EN_3D = {101, 103, 183, 184, 185, 210, 211, 212, 236, 237, 238, 239, 240, 241, 242}


def rotular(capa, r, uno, dos):
    """Pone en la capa un rótulo: título de eje, leyenda, texto suelto o ajuste."""
    n, texto, rect = cadena(r, 0x46, 41), cadena(dos), list(struct.unpack_from("<4h", r, 3))
    oculto = r[0x28] & 0x10
    if n in ("XB", "YL"):
        capa[n[0].lower()]["titulo"] = "" if oculto else texto
    elif n in ("XT", "YR"):  # el eje del otro lado, vale si el normal no tiene título
        capa["otros"][n[0].lower()] = "" if oculto else texto
    elif n in ("OB", "OL"):  # entre cuánto se dividen los números del eje
        capa["xy"[n == "OL"]]["factor"] = cadena(uno)
    elif n.lower() == "legend":
        capa["leyenda"], capa["rect_leyenda"] = texto, rect
    elif n == "__BCO2" and len(dos) >= 0x30:
        capa["hist"] = [real(dos, 0x10), real(dos, 0x28), real(dos, 0x20)]
    elif n == "&0":
        capa["cascada"] = True
    elif n == "ZCOLORS":
        capa["es3d"] = True
    elif n == "SPECTRUM1":
        capa["es3d"] = False
    elif r[2] == 0 and texto and not oculto and len(uno) > 4 and n not in ("DelData", "ZF", "ZB", "3D"):
        giro = struct.unpack_from("<h", uno, 2)[0] // 10
        capa["textos"].append({"texto": texto, "rect": rect, "tam": uno[4], "giro": giro, "color": tinta(r, 0x33)})


def graficas(b, p, donde, equis):
    """Gráficas que hay desde p. donde: {número de columna: (libro, columna)}. equis: {número: número de su X en la hoja}."""
    sale, g, capa = [], None, None
    for que, r, fin in bloques(b, p):
        if que == "ventana":
            g, capa = {"nombre": cadena(r, 2, 25), "etiqueta": cadena(r, 0xC3), "ancho": corto(r, 0x23), "alto": corto(r, 0x25), "es3d": False, "capas": []}, None
            sale.append(g)
        elif not g:
            continue
        elif que == "capa":
            capa = {e: {"min": real(r, k), "max": real(r, k + 8), "paso": real(r, k + 16), "escala": r[k + 0x29], "etiquetas": [True, True], "factor": "", "titulo": ""} for e, k in (("x", 0x0F), ("y", 0x3A))}
            capa |= {"rect": list(struct.unpack_from("<4h", r, 0x71)), "rect_leyenda": [0] * 4, "cascada": bool(r[0xFC] & 0x10), "desfase": [0, 0], "hist": [None] * 3,
                     "leyenda": "", "textos": [], "curvas": [], "otros": {}, "es3d": False, "hoja": False, "ejes": 0}
            g["capas"].append(capa)
        elif capa and que == "rotulo":
            q = fin + (b[fin:fin + 1] == b"\0")
            uno, q = b[q:q + 1] == b"\x80" and bloque(b, q) or (b"", q)
            rotular(capa, r, uno, contenido(b, q))
        elif capa and que == "eje":  # son seis por eje, la tercera y la quinta dicen si se ven los números
            n, capa["ejes"] = capa["ejes"], capa["ejes"] + 1
            if n < 12 and n % 6 in (2, 4):
                capa["xy"[n // 6]]["etiquetas"][n % 6 // 4] = bool(r[0x26] & 0x40)
        elif capa and que == "columna":
            capa["hoja"] = True
        elif capa and que == "curva":
            ny = corto(r, 4)
            (dy, y), (dx, x) = donde.get(ny, ("", "")), donde.get(corto(r, 0x23) or equis.get(ny), ("", ""))
            capa["curvas"].append({"tipo": r[0x4C], "oculta": r[0x26] == 33, "datos": "T_" + dy, "datos_x": "T_" + dx if dx not in ("", dy) else "", "x": x, "y": y,
                                   "estilo": r[0x12], "grosor": corto(r, 0x15) / 500, "color": tinta(r, 0x16A), "color_simbolo": tinta(r, 0x132), "relleno": tinta(r, 0xC2), "area": r[0x1C] == 2, "tipo_area": r[0x1E],
                                   "borde": tinta(r, 0xD2), "grosor_borde": corto(r, 0xD0) / 500, "interior": r[0x18],
                                   "simbolo": r[0x17], "tam": corto(r, 0x19) / 500})
    buenas = []
    for g in sale:
        if not g["capas"] or any([c.pop("hoja") for c in g["capas"]]):
            continue  # es un libro
        for c in g["capas"]:
            del c["ejes"]
            for e, t in c.pop("otros").items():
                c[e]["titulo"] = c[e]["titulo"] or t
            g["es3d"] |= c.pop("es3d") or any(cu["tipo"] in EN_3D for cu in c["curvas"])
        buenas.append(g)
    return buenas


def numeros(b, p, orden):
    """{número: clave} y {número: número de su X}. El número es su orden en el archivo, y las fichas de las hojas lo confirman o corrigen."""
    por, libro = {n: k for n, k in enumerate(orden, 1)}, ""
    ancla, equis = {}, {}
    for que, r, _ in bloques(b, p):
        if que == "ventana":
            libro = cadena(r, 2, 25)
        elif que == "columna":
            ancla[corto(r, 4)], equis[corto(r, 4)] = (libro.lower(), cadena(r, 18, 12)), corto(r, 0x23)
    if all((k := por.get(n)) and k[2] == a[1] and a[0] in ("", k[0].lower()) for n, a in ancla.items()):
        return por, equis
    libres, por = list(orden), {}
    for n in sorted(ancla):
        k = next((k for k in libres if (k[0].lower(), k[2]) == ancla[n]), None)
        if k:
            por[n] = k
            libres.remove(k)
    return por, equis


def ajuste(b, fin):
    """El texto que guarda un rótulo de los que no se ven."""
    q = fin + (b[fin:fin + 1] == b"\0")
    if b[q:q + 1] == b"\x80":
        return cadena((bloque(b, q) or (b"", 0))[0]).strip()
    n = int.from_bytes(b[q + 1:q + 5], "little")  # 00, su largo en cuatro bytes, 0A y el texto
    return cadena(b[q + 6:q + 6 + n]).strip() if b[q:q + 1] == b"\0" and b[q + 5:q + 6] == b"\n" and n < 1 << 16 else ""


def matrices(b, p, datos):
    """datos: {(nombre en minúsculas, hoja): valores}. El tamaño está en la capa y el rango en los rótulos X1, X2, Y1 y Y2."""
    libro, hoja, sale = "", 0, {}
    for que, r, fin in bloques(b, p):
        if que == "ventana":
            libro, hoja = cadena(r, 2, 25), 0
        elif que == "capa":
            hoja += 1
            v = datos.get((libro.lower(), hoja))
            nc, nf = corto(r, 0x2B), corto(r, 0x52)
            if v is not None and 0 < nc and len(v) <= nc * nf <= max(4 * len(v), 1 << 20):
                sale[libro, hoja] = {"nombre": libro, "hoja": "" if hoja == 1 else f"hoja {hoja}", "filas": nf, "cols": nc, "rango": {},
                                     "datos": v + [None] * (nc * nf - len(v))}
        elif que == "rotulo" and (libro, hoja) in sale and (n := cadena(r, 0x46, 41)) in ("X1", "X2", "Y1", "Y2"):
            sale[libro, hoja]["rango"][n.lower()] = ajuste(b, fin)
    return list(sale.values())


def notas(b, p):
    """[(nombre, texto)] de las notas y del registro de resultados, que van tras las ventanas."""
    sale = []
    for m in NOTA.finditer(b, p):
        n, nombre = m[1][0], m[2]
        q = m.start() + n + 2  # el largo cuenta el cero
        if n != len(nombre) + 1 or not 0 < b.rfind(b"\x80", max(0, m.start() - 24), m.start()):
            continue
        try:
            if b[q + 4] == 10 and (largo := int.from_bytes(b[q:q + 4], "little")) > 4 and q + 5 + largo <= len(b):
                t = lz4(b, q + 9, q + 5 + largo, int.from_bytes(b[q + 5:q + 9], "little"))
            else:
                largo, q = entero(b, q)
                t = b[q:q + largo]
                if q + largo > len(b) or b[q + largo:q + largo + 1] not in (b"\0", b"\n"):
                    continue
        except (NoEntendido, IndexError):
            continue
        t = t.split(b"\0")[0].decode("utf-8", "replace")
        if t.strip() and all(c > " " or c in " \t\r\n\f" for c in t):
            sale.append((nombre.decode(), t))
    return sale


def formulas(b, p):
    """{(libro en minúsculas, hoja, columna): fórmula}. Va en un rótulo que se llama como su columna."""
    libro, hoja, sale, hay = "", 0, {}, set()
    for que, r, fin in bloques(b, p):
        if que == "ventana":
            libro, hoja = cadena(r, 2, 25).lower(), 0
        elif que == "capa":
            hoja += 1
        elif que == "columna":
            hay.add((libro, hoja, cadena(r, 18, 12)))
        elif que == "rotulo":
            if t := ajuste(b, fin):
                sale[libro, hoja, cadena(r, 0x46, 41)] = t
    return {k: t for k, t in sale.items() if k in hay}


ETIQUETAS = {0xA6: "largo", 0xA8: "unidad", 0xAA: "comentario", 0xB0: "columna", 0xC8: "libro", 0xCA: "titulo", 0xCC: "hoja"}
TIPOS = {3: 0, 0: 1, 5: 2, 6: 3, 2: 4, 4: 5}  # los mismos números que da leer_opj


def etiquetas(b, p, fin):
    """Rótulos que acompañan a los datos, sirven cuando la hoja ya no está en el archivo."""
    sale, k = {}, b.find(b"\x0bSYSTEM\x03\0", p, min(fin, p + 600))
    p = k + 9
    while 0 < k and p < fin and p - k < 2000:
        if b[p] in ETIQUETAS and b[p + 1:p + 3] == b"\x02\x03":
            n, q = entero(b, p + 3)
            sale[ETIQUETAS[b[p]]] = b[q:q + n].decode("utf-8", "replace")
            p = q + n
        elif b[p] == 0:
            break
        else:
            p += 1
    return sale


CELDA = re.compile(r"\$?([A-Z]{1,3})\$?(\d+)$")
OPERA = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow}


def calcular(cols):
    """Las celdas como =4*B1/3 se guardan sin su resultado. Calcula las de operaciones sencillas y devuelve cuántas fueron."""
    v, sabidas = {c["nombre"]: c["datos"] for c in cols}, {}

    def celda(c, i, hondo):
        x = v[c][i]
        if isinstance(x, str) and x.startswith("="):
            if (c, i) not in sabidas:  # queda en None mientras se calcula, así una vuelta en círculo no sigue
                sabidas[c, i] = None
                sabidas[c, i] = cuenta(ast.parse(x[1:].replace("^", "**").replace("$", "").strip(), mode="eval").body, hondo + 1)
            return sabidas[c, i]
        return x

    def cuenta(n, hondo):
        if hondo > 40:
            raise ValueError
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return float(n.value)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            x = cuenta(n.operand, hondo + 1)
            return -x if isinstance(n.op, ast.USub) else x
        if isinstance(n, ast.BinOp) and type(n.op) in OPERA:
            return OPERA[type(n.op)](cuenta(n.left, hondo + 1), cuenta(n.right, hondo + 1))
        if isinstance(n, ast.Name) and (m := CELDA.match(n.id)) and int(m[2]):
            x = celda(m[1], int(m[2]) - 1, hondo)
            if isinstance(x, (int, float)):
                return x
        raise ValueError
    nuevas = {}
    for c, d in v.items():
        for i, x in enumerate(d):
            if isinstance(x, str) and x.startswith("=") and len(x) < 500:
                try:
                    r = celda(c, i, 0)
                    if isinstance(r, float) and abs(r) < 1e300:
                        nuevas[c, i] = r
                except (ValueError, SyntaxError, KeyError, IndexError, ArithmeticError, TypeError, RecursionError, MemoryError):
                    pass
    for (c, i), r in nuevas.items():
        v[c][i] = r
    return len(nuevas)


def proyecto(b):
    """Lo mismo que da leer_opj. Falla si no hay ninguna columna que se entienda."""
    try:
        return armar(b)
    except IndexError:
        raise NoEntendido("el archivo está cortado o dañado") from None


def armar(b):
    datos, extra, malas, orden, tras, sueltos = {}, {}, {}, [], 0, {}  # orden lleva también los repetidos
    for pos, nombre, v, motivo, p in conjuntos(b):
        if "_" not in nombre:
            if v is not None:
                l, _, h = nombre.partition("@")
                sueltos[l.lower(), int(h or 1)], tras = v, max(tras, p)
                orden.append((l, int(h or 1), ""))
            continue
        l, c = nombre.rsplit("_", 1)
        c, _, h = c.partition("@")
        k = l, int(h or 1), c
        if v is not None or motivo != "sin registro":
            tras = max(tras, p)
            orden.append(k)
        if v is None:
            if motivo not in ("sin registro", "contorno"):  # lo primero son letras al azar que parecen un nombre
                malas[k] = motivo
        elif k not in datos:
            while v and v[-1] in (None, ""):
                v.pop()
            datos[k], extra[k] = v, etiquetas(b, p, len(b))
    mats, textos_ = matrices(b, tras, sueltos) if sueltos else [], notas(b, tras)
    if not datos and not mats:
        raise NoEntendido("no se encontró ninguna columna que se pueda leer")
    cols, hojas = fichas(b, {k[0] for k in datos})
    cuentas = formulas(b, tras)
    par, libros, avisos = emparejar(datos, cols), {}, []
    lugar = {k: i for i, k in enumerate(cols)}  # las columnas van como se ven en la hoja
    for k in sorted(datos, key=lambda k: (k[:2], lugar.get((k[0], par.get(k[:2]), k[2]), 0))):
        l, h, c = k
        v, e = datos[k], extra[k]
        if v and all(x is None or isinstance(x, str) and x.startswith("cell://") for x in v):
            continue  # tablas de resultados, solo traen referencias
        f = cols.get((l, par.get((l, h)), c))
        if not v and not f:
            continue
        largo, unidad, com = e.get("largo", ""), e.get("unidad", ""), e.get("comentario", "")
        if f and f[1]:
            largo, unidad, com = (f[1].split("\r\n", 2) + ["", ""])[:3]
        libro = libros.setdefault(l, {"nombre": l, "etiqueta": e.get("titulo", ""), "hojas": {}})
        hoja = libro["hojas"].setdefault(h, {"nombre": hojas.get((l, par.get((l, h)))) or e.get("hoja", ""), "columnas": []})
        hoja["columnas"].append({"nombre": c, "dataset": f"{l}_{c}", "tipo": TIPOS.get(f[0], 6) if f else 1, "valor": f[3][0] if f and f[3][0] in (2, 3, 4, 5) else 9, "formato": 0, "hoja": h - 1,
                                 "largo": largo, "unidad": unidad, "comentario": com, "formula": cuentas.get((l.lower(), par.get((l, h), h), c), ""), "datos": v})
    if n := sum(calcular(h["columnas"]) for l in libros.values() for h in l["hojas"].values()):
        avisos.append(f"{n} celdas tenían una fórmula sin su resultado, se calcularon aquí")
    sitio = {(l["nombre"], h): i for l in libros.values() for i, h in enumerate(l["hojas"], 1)}
    num, equis = numeros(b, tras, orden)
    donde = {n: (f"{k[0]}@{sitio[k[:2]]}" if sitio[k[:2]] > 1 else k[0], k[2]) for n, k in num.items() if k[:2] in sitio}
    try:
        dibujos = graficas(b, tras, donde, equis)
    except (IndexError, struct.error):  # los datos valen aunque una gráfica venga dañada
        dibujos = []
        avisos.append("las gráficas están dañadas y no se pudieron leer")
    for l in libros.values():
        l["hojas"] = list(l["hojas"].values())
        if len(l["hojas"]) == 1 and re.fullmatch(r"Sheet\d+", l["hojas"][0]["nombre"]):
            l["hojas"][0]["nombre"] = ""
    if b"_Connector" in b and (vacios := [l["nombre"] for l in libros.values() if all(len(c["datos"]) < 2 for h in l["hojas"] for c in h["columnas"])]):
        avisos.append(f"los datos de {', '.join(vacios)} vienen de un archivo externo y Origin no los guardó en el proyecto")
    malas = [f"{l}_{c}" + (f"@{h}" if h > 1 else "") for l, h, c in malas if (l, h, c) not in datos]
    if malas:
        avisos.append(f"no se pudieron leer {len(malas)} columnas: {', '.join(malas[:8])}{'...' if len(malas) > 8 else ''}")
    return {"version": 0, "libros": list(libros.values()), "matrices": mats, "funciones": [], "graficas": dibujos,
            "notas": [{"nombre": n, "texto": t} for n, t in textos_ if n != "ResultsLog"], "registro": "\n".join(t for n, t in textos_ if n == "ResultsLog"), "avisos": avisos}
