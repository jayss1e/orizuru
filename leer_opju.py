# SPDX-License-Identifier: GPL-3.0-or-later
"""Lee las hojas y las gráficas de los .opju, el formato de Origin desde la versión 2018.

La forma en que van comprimidos los números se tomó de las notas de origin_data_rescue, de I. Radulov (licencia MIT),
https://github.com/iliya-radulov/origin_data_rescue. Las celdas de texto y las fichas de columna se descifraron
comparando archivos públicos con las miniaturas que Origin guarda en ellos. Las gráficas usan las estructuras del .opj, descritas en liborigin, y el desfase
de cada curva está donde indica quantized, https://github.com/pquarterman17/quantized (licencia Apache 2.0)."""
import ast
import operator
import re
import struct

from idioma import di

NOMBRE = re.compile(rb"[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9]+(?:@\d+)?")
CONTORNO = re.compile(rb"CS_\d+|VM\d+(?:__[01])?")  # coordenadas de las líneas de un contorno, y hojas vistas como matriz: no son columnas pero cuentan en su orden
VIRTUAL = re.compile(rb"VM\d+(?:__[01])?(?=[\x80-\x9f][\x01-\x07].[\x10\x11])", re.S)
MATRIZ = re.compile(rb"[A-Za-z][A-Za-z0-9]*(?:@\d+)?(?=[\x80-\x9f][\x01-\x07].[\x50\x51])", re.S)  # sus datos llevan solo el nombre del libro
TRIPLE = re.compile(rb"(?<=[\x80-\xbf])(?=(?:[\x01-\x19][A-Za-z0-9_]+)?[\xc0-\xd9][A-Za-z0-9][\x01-\x19\xc0-\xd9][A-Za-z0-9_])")
FUNCION = re.compile(rb"([\x01-\x19])([A-Za-z][A-Za-z0-9_]*)[\x80-\xff][^\n]{3,14}?\x18\x18\0{7}\x22{16}\n\x05\x01([^\0]{0,2000})\0")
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
            raise NoEntendido(di("entero demasiado largo"))


def fpc(b, p, n):
    """n números comprimidos con FPC (Burtscher y Ratanaworabhan, 2009)."""
    f, d, hf, hd, ult, sale = [0] * 4096, [0] * 4096, 0, 0, 0, []
    while len(sale) < n:
        par = b[p]
        p += 1
        for c in (par & 15, par >> 4):
            k = BYTES[c & 7]
            if p + k > len(b):
                raise NoEntendido(di("se acaba el archivo"))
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
        raise NoEntendido(di("tramo de largo imposible"))
    if t == 0x0C:
        return fpc(b, p, n)
    if t == 0x65:
        return [None] * n, p
    if t == 0x64:
        return [0.0] * n, p
    if t % 9 == 8 and t <= 80:
        k = t // 9
        return [struct.unpack("<d", bytes(8 - k) + b[p:p + k])[0]] * n, p + k
    raise NoEntendido(di("tramo de tipo {0:#x}", t))


class Texto(int):
    """Lugar de una celda de texto dentro del bloque de textos de la columna."""


def tramo_texto(b, p, tope, junto=False):
    """Lugares de texto, donde 0 es una celda vacía. Misma idea: par repite, impar enumera. Si va junto, ahí mismo está cada texto tras su largo."""
    largo, p = entero(b, p)
    n = (largo + 1) // 2 or 1
    if n > tope:
        raise NoEntendido(di("tramo de largo imposible"))
    v = []
    for _ in range(n if largo % 2 else 1):
        x, p = entero(b, p)
        if junto:
            if x > 1 << 16 or p + x > len(b):
                raise NoEntendido(di("texto demasiado largo"))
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
            raise NoEntendido(di("texto comprimido dañado"))
        for _ in range(n):
            sale.append(sale[-d])
    if len(sale) != largo:
        raise NoEntendido(di("texto de otro largo"))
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
        raise NoEntendido(di("sin registro"))
    try:
        categorias, junto = categorias or b[p - 1] == 0x98, (b[p - 1] in (0x9B, 0x9D)) != otra
        peso = int.from_bytes(b[p + 9:p + 17], "little") if b[p] else 0  # cuántos bytes debe ocupar
        acaba = p + 26 + peso if 0 < peso < len(b) else 0
        p += 1 if b[p] == 0 else 26
        tipo = b[p]
        if tipo not in (4, 5):
            raise NoEntendido(di("columna de tipo {0}", tipo))
        filas, p = entero(b, p + 1)
        sale = []
        while len(sale) < filas:
            if categorias:  # cada celda es su largo y su texto
                n, p = entero(b, p)
                if n > 4096 or n and min(b[p:p + n]) < 9:
                    raise NoEntendido(di("texto demasiado largo"))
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
                raise NoEntendido(di("grupo de clase {0} en la fila {1} de {2}", clase, len(sale), filas))
            p += 1
            van = []
            if n > filas - len(sale):
                raise NoEntendido(di("más valores que filas"))
            while len(van) < n:
                x, p = tramo_texto(b, p, n, junto) if clase == 1 else tramo(b, p, n)
                van += x
            if len(van) != n:
                raise NoEntendido(di("el grupo no suma"))
            sale += van
        if acaba and p not in (acaba, acaba - 2):
            raise NoEntendido(di("el tamaño no coincide"))
        while sale and sale[-1] is None:
            sale.pop()
        return sale, p
    except (IndexError, struct.error) as e:
        raise NoEntendido(str(e)) from None


def ocultas(b, p):
    """Renglones enmascarados de la columna cuyos valores acaban en p. Origin guarda su valor pero no los dibuja ni los usa en las cuentas.
    Tras los valores van tres bloques: agregados, textos y la máscara, con un byte por renglón. Así lo describe quantized (F-1912)."""
    r, p = b"", p + 2
    try:
        for _ in range(3):
            n, p = entero(b, p)
            r, p = b[p:p + n], p + n
            if n:
                if b[p] != 10:
                    return []
                p += 1
        r = ceros(r + b"\0", 0, 1 << 24)[0] if len(r) > 4 else b""
    except (NoEntendido, IndexError):
        return []
    if len(r) <= 44 or struct.unpack_from("<I", r, 4)[0] != len(r) or max(r[40:-4]) > 1:
        return []
    return [i for i, x in enumerate(r[40:-4]) if x]


def textos(b, p, v):
    """Cambia cada lugar de texto por su texto, que está en un bloque comprimido tras la columna."""
    marca = b"_MSER_STRINGS_PSET\x05\x01"
    k = b.find(marca, p, p + 1000 + 12 * len(v))  # si las celdas son fórmulas, en medio van sus resultados
    if k < 0:
        raise NoEntendido(di("sin bloque de textos"))
    k += len(marca)
    try:
        n, k = entero(b, k)
        r = lz4(b, k + 5, k + 1 + n, int.from_bytes(b[k + 1:k + 5], "little"))
    except IndexError:
        raise NoEntendido(di("texto comprimido dañado")) from None
    if r[:4] != b"\x77\x11\x11\x11":
        raise NoEntendido(di("bloque de textos desconocido"))
    r = r[24:]

    def uno(x):
        if not isinstance(x, Texto):
            return x
        f = r.find(b"\0", x - 1)
        if f < 0 or x > 1 and r[x - 2]:
            raise NoEntendido(di("lugar de texto imposible"))
        return r[x - 1:f].decode("utf-8", "replace")
    return [uno(x) for x in v]


def nombres(b):
    """[(posición, nombre, posición donde acaba)] de lo que parece el nombre de un conjunto de datos."""
    ms = {m.end(): (m.start(), m[0]) for r in (MATRIZ, NOMBRE, VIRTUAL) for m in r.finditer(b) if m.start() and b[m.start() - 1] == len(m[0])}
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
    """(tipo, letra, filas, clase de valor, posición, número de sus datos) si ahí empieza la ficha de una columna."""
    try:
        r, q = ceros(b, p, 503)
    except IndexError:
        return None
    n = r[18:30].split(b"\0")[0]
    if len(r) < 300 or r[0] != 0x10 or r[17] > 8 or not re.fullmatch(rb"[A-Za-z][A-Za-z0-9]*", n):
        return None
    return r[17], n.decode(), int.from_bytes(r[11:15], "little"), (r[0x1E] & 15, r[0x1F]), q, corto(r, 4)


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
    """{(libro, hoja, letra): (tipo, rótulo, filas, clase, número de sus datos)} y {(libro, hoja): nombre}."""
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
        for k, (p, tipo, c, largo, clase, q, cual) in enumerate(ms):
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
            cols[l, num, c] = (tipo, rotulo(b, q, z), largo, clase, cual)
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
NOMBRE_RARO = re.compile(rb"\0\0[A-Za-z0-9][^\0-\x1f\x7f-\xff]{0,23}\0")  # los de las gráficas pueden llevar guiones o empezar con número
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
    imagen = b.find(PNG, p)
    while (p := b.find(b"\x80", p)) >= 0:
        if 0 <= imagen < p:  # dentro de las miniaturas hay de todo, se saltan
            fin = b.find(b"IEND\xaeB`\x82", imagen)
            p, imagen = max(p, fin), b.find(PNG, max(p, fin, imagen + 8))
            continue
        r, fin = bloque(b, p) or (b"", 0)
        n, que = len(r), ""
        if 190 < n < 300 and (NOMBRE_VENTANA.match(r) or n == 195 and NOMBRE_RARO.match(r)):
            que = "ventana"
        elif 350 < n < 460 and (0x0A in (b[p - 1], b[p - 1] or b[p - 2]) or b[p - 3:p] in (b"\0\0\0", b"\n\0\0")):
            que = "capa"
        elif 125 < n < 200 and NOMBRE_ROTULO.match(r, 0x46):
            que = "rotulo"
        elif n == 45 and r[2] in (2, 4) and not any(r[:2] + r[3:11]):
            que = "corte"
        elif 500 < n < 600:
            que = {0x10: "columna", 0x11: "eje", 1: "curva" if 512 < n < 522 else ""}.get(r[0], "")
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


MAPAS = {105, 226, 243}
EN_3D = {101, 103, 183, 184, 185, 210, 211, 212, 236, 237, 238, 239, 240, 241, 242}


def subida(r):
    """[escala, desfase, inicio de X, paso de X] con que Origin dibuja una curva. Los dos últimos solo cuentan si no tiene columna X.
    El lugar del desfase se tomó de las notas de quantized."""
    if len(r) < 0x1E2:
        return None
    v = struct.unpack_from("<5d", r, 0x1BA)
    return list(v[1:]) if v[0] == 1 and all(abs(x) < 1e300 for x in v) and v[1] and v[4] else None


GUIAS = {"vline", "hline", "sline", "zoomrect"}  # marcas de las herramientas de Origin, no son parte del dibujo


def figura(r, uno, rect):
    """Una línea, flecha, rectángulo o elipse. El 0x10 del tipo dice que va detrás de los datos."""
    f = {"detras": bool(r[2] & 0x10), "color": tinta(r, 0x6B), "claro": min(r[0x6F], 100), "rect": rect}
    if r[2] & 1:
        return f | {"clase": "elipse" if uno[0] in (2, 3) else "rect", "grosor": corto(uno, 5) / 500, "estilo": uno[8], "relleno": tinta(uno, 0x42)}
    n = 4 if uno[0] & 15 == 4 else 2  # con cuatro es una curva de Bézier
    puntas = [[uno[k], corto(uno, k + 4) / 500, corto(uno, k + 8) / 500] for k in (0x60, 0x6C)]  # forma, ancho y largo
    return f | {"clase": "linea", "grosor": corto(uno, 0x13) / 500, "estilo": uno[0x12], "en": ("capa", "pagina", "datos", "datos")[r[0x28] & 3], "puntas": puntas,
                "puntos": [[real(uno, 0x20 + 8 * i), real(uno, 0x40 + 8 * i)] for i in range(n)]}


def suelta(capa, r, uno):
    """Agrega una línea o figura si se ve y es parte del dibujo."""
    n = cadena(r, 0x46, 41)
    if len(r) > 0x6F and not r[0x28] & 0x10 and n.lower() not in GUIAS and not n.startswith("Digitize") and len(uno) >= (0x5A if r[2] & 1 else 0x78):
        capa["figuras"].append(figura(r, uno, list(struct.unpack_from("<4h", r, 3))))


def forma_de_caja(dos):
    """Cómo son los diagramas de caja de una capa."""
    return {"bigotes": dos[0x0D], "caja": dos[0x0E], "por": real(dos, 0x30), "puntos": bool(dos[0x40] & 4), "atipicos": bool(dos[0x40] & 0x40),
            "sin_caja": bool(dos[0x42] & 0x80), "barra": bool(dos[0x43] & 2), "solo_media": len(dos) > 330 and dos[330] == 0 and dos[0x0D] == 0 and not dos[0x42] & 0x80}


def rotular(capa, r, uno, dos):
    """Pone en la capa un rótulo: título de eje, leyenda, texto suelto, figura o ajuste."""
    n, texto, rect = cadena(r, 0x46, 41), cadena(dos), list(struct.unpack_from("<4h", r, 3))
    oculto = r[0x28] & 0x10
    if r[2] & 0xEF in (0x21, 0x22):
        suelta(capa, r, uno)
        return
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
        if len(dos) >= 0x44:
            capa["caja"] = forma_de_caja(dos)
    elif n == "&0":
        capa["cascada"] = True
    elif n == "ZCOLORS":
        capa["es3d"] = True
    elif n == "SPECTRUM1":
        capa["es3d"] = False
        capa["barra"] = None if oculto else rect
    elif r[2] == 0 and texto and not oculto and len(uno) > 4 and n not in ("DelData", "ZF", "ZB", "3D"):
        giro = struct.unpack_from("<h", uno, 2)[0] // 10
        capa["textos"].append({"texto": texto, "rect": rect, "tam": uno[4], "giro": giro, "color": tinta(r, 0x33)})


PNG = b"\x89PNG\r\n\x1a\n"
NIVELES = b"\x01\x58\x80\x09\x98\x03\x40\xb3"  # así empieza lo que sigue a una curva con colores por nivel


def niveles(b, p):
    """Los niveles y colores de un mapa, que van tras su curva, o None."""
    return niveles_de(detras(b, p))


def detras(b, p):
    """Lo que Origin guarda después de una curva, ya descomprimido."""
    q = b.find(NIVELES, p, p + 600)
    return ceros(b, q, 1 << 20)[0] if q >= 0 else b""


def niveles_de(s):
    i = s.find(b"\x76\x11\x11\x11", 0x100)
    if i < 0:
        return None
    n, (total, paso) = struct.unpack_from("<I", s, i + 0x10)[0], struct.unpack_from("<2I", s, i + 0xA2)
    if not 0 < n <= total - 5 or total > 5000 or paso != 0x40 or i + 0xAA + total * paso > len(s):
        return None
    reg = [s[i + 0xAA + k * paso:i + 0xAA + (k + 1) * paso] for k in range(n + 5)]  # el 2 va por debajo, el 3 en los huecos y luego los niveles
    return {"niveles": [real(r, 8) for r in reg[4:]], "colores": [tinta(r, 0) for r in reg[4:]], "abajo": tinta(reg[2], 0), "hueco": tinta(reg[3], 0),
            "lineas": [not r[42] & 2 for r in reg[4:]], "rotulos": [bool(r[42] & 1) for r in reg[4:]], "color_linea": tinta(reg[4], 36), "grosor": corto(reg[4], 34) / 500}


LISTA = b"\x63\x11\x11\x11"  # una lista de colores: marca, 4 bytes, cuántos y los colores
RELLENO = bytes.fromhex("41000000fcfffffffcffffffe2e2e201d00700009a99993e")


def aparte(r, s):
    """Lo que una curva guarda aparte de su estructura: un color por punto y hasta qué curva va rellena."""
    sale = {}
    if len(r) < 0x136:
        return sale
    if r[0x1C] & 2 and r[0x1E] & 0x40 and len(r) > 0x11E and r[0x55] & 8:  # como en las notas de quantized (F-951 y F-1361)
        i = s.find(RELLENO)
        sale["hasta"] = max(1, s[i + 42] if 0 <= i < len(s) - 42 else 1)
        sale["claro"] = r[0x11E] / 255 if r[0x9D] & 2 else 0
        if r[0xC8] & 0x60 == 0x40 and r[0xC8] & 31 < 4:  # degradado: hacia dónde y su segundo color
            sale["degradado"] = [r[0xC8] & 31, tinta(r, 0xDA)]
    sale["relleno_simbolo"] = tinta(r, 0x12E)
    k = 0xC2 if r[0x4C] in (203, 215) else 0x12E if sale["relleno_simbolo"]["tipo"] == 5 else 0x132
    a, _, como, tipo = r[k:k + 4]
    if tipo == 0x20 and not a or tipo == 0 and a >= 0x64 and a != 0xFF and como & 0x48:
        listas = []
        i = s.find(LISTA)
        while i >= 0:
            n = min(int.from_bytes(s[i + 8:i + 12], "little"), 10000, (len(s) - i - 12) // 4)
            listas.append([tinta(s, i + 12 + 4 * j) for j in range(n)])
            i = s.find(LISTA, i + 12)
        propias = [t for t in listas if t != [{"tipo": 2, "regular": j} for j in range(len(t))]]  # la de siempre es la paleta en orden
        sale["pintas"] = {"modo": "renglon" if tipo else "mapa" if como & 0x40 else "categoria", "lista": next(iter(propias + listas), []),
                          "mueve": 0 if tipo else (a - 0x64) * (1 if como & 0x40 else -1)}
        if como & 0x40 and not tipo and (m := niveles_de(s)):
            sale["pintas"] |= {"niveles": m["niveles"], "lista": m["colores"], "abajo": m["abajo"]}
    return sale


PAREJAS = b"\x46\x11\x11\x11"  # las otras columnas que usa una curva: marca, 4 bytes, largo, cuántas y (papel, número de columna)


def papeles(s):
    """{papel: número de columna}. En los vectores, 13 y 14 son la X y la Y de la punta."""
    i = s.find(PAREJAS)
    if not 0 <= i <= len(s) - 16:
        return {}
    n = min(int.from_bytes(s[i + 12:i + 16], "little"), (len(s) - i - 16) // 8, 50)
    return dict(struct.unpack_from("<II", s, i + 16 + 8 * j) for j in range(n))


def de_que_columna(cu, columnas):
    cs = [c["nombre"] for c in columnas]
    i = cs.index(cu["y"]) + cu["pintas"].pop("mueve") if cu["y"] in cs else -1
    cu["pintas"]["columna"] = cs[i] if 0 <= i < len(cs) else ""


def corte(r):
    """(eje, [desde, hasta, paso de después, en qué por ciento del eje va]) o None."""
    d = [real(r, k) for k in (0x0B, 0x13, 0x1B, 0x23)] if len(r) >= 0x2B and r[2] in (2, 4) else [None]
    return None if None in d else ("x" if r[2] == 2 else "y", d)


def completar(d):
    """A un proyecto .opj le agrega lo que liborigin no interpreta. Los registros son los mismos del .opju, sin comprimir."""
    hojas, van = {}, []
    for l in d["libros"]:
        for i, h in enumerate(l["hojas"], 1):
            hojas[l["nombre"] if i == 1 else f"{l['nombre']}@{i}"] = h["columnas"]
    for g in d["graficas"]:  # liborigin recorta los nombres largos en las hojas, pero no en las curvas
        for cu in (cu for p in g["capas"] for cu in p["curvas"]):
            cs = hojas.get(re.sub(r"^[A-Z]_", "", cu["datos"]), [])
            for e in "xy":
                if len(cu[e]) > 9 and not any(c["nombre"] == cu[e] for c in cs):
                    cortas = [c for c in cs if len(c["nombre"]) > 8 and cu[e].startswith(c["nombre"])]
                    if len(cortas) == 1:
                        cortas[0]["nombre"] = cu[e]
    funs = {f["nombre"]: f for f in d["funciones"]}
    tapadas = {n: m for n, m in d.pop("mascaras", [])}
    for libro, cs in hojas.items():
        for c in cs:
            l, _, h = libro.partition("@")
            n = f"{l}_{c['nombre']}" + (f"@{h}" if h else "")
            if m := [i for i in tapadas.get(n, ()) if i < len(c["datos"]) and c["datos"][i] not in (None, "")]:
                c["ocultas"] = m
                van.append((n, len(m)))
    for p in (p for g in d["graficas"] for p in g["capas"]):
        r = bytes.fromhex(p.pop("crudo", ""))
        p |= {"cortes": {"x": [], "y": []}, "figuras": [], "girada": len(r) > 0x68 and bool(r[0x68] & 0x40), "cien": len(r) > 0xFC and bool(r[0xFC] & 0x40),
              "coordenadas": ("", "polar desde arriba" if r[0xAA] & 0x20 else "polar", "ternaria", "")[r[0xAA] & 3] if len(r) > 0xAA else ""}
        caja, barra = bytes.fromhex(p.pop("caja_cruda", "")), bytes.fromhex(p.pop("barra_cruda", ""))
        if len(caja) >= 0x44:
            p["caja"] = forma_de_caja(caja)
        p["barra"] = list(struct.unpack_from("<4h", barra, 3)) if len(barra) > 0x28 and not barra[0x28] & 0x10 else None
        for q in p.pop("cortes_crudos", ()):
            if (x := corte(bytes.fromhex(q))) and x[1] not in p["cortes"][x[0]]:
                p["cortes"][x[0]].append(x[1])
        for q in p.pop("figuras_crudas", ()):
            suelta(p, *map(bytes.fromhex, q))
        for cu in p["curvas"]:
            r, s = bytes.fromhex(cu.pop("crudo", "")), bytes.fromhex(cu.pop("aparte", ""))
            if len(r) > 0x0F:
                cu["filas"] = list(struct.unpack_from("<ii", r, 7))
            if f := subida(r):
                cu["desfase"] = f
            cu |= aparte(r, s)
            if cu["datos"].startswith("F_") and (f := funs.get(cu["y"])) and "desfase" not in cu and None not in (f["desde"], f["hasta"]):
                n = max(2, min(cu.get("filas", [0, 0])[1], 1000)) if cu.get("filas", [0, 0])[1] > 1 else 200
                cu["filas"], cu["desfase"] = [0, n], [1, 0, f["desde"], (f["hasta"] - f["desde"]) / (n - 1)]
            if cu["datos"].startswith("F_") and cu["y"] in funs:
                cu["funcion"] = {"nombre": cu["y"], "formula": funs[cu["y"]]["formula"]}
            if "pintas" in cu:
                de_que_columna(cu, hojas.get(re.sub(r"^[A-Z]_", "", cu["datos"]), []))
    if van:
        d.setdefault("avisos", []).append(aviso_ocultas(van))
    return d


def aviso_ocultas(van):
    n = [k for k, _ in van]
    return di("{0} celdas están enmascaradas en Origin, sus valores van en las tablas pero no en las gráficas: {1}{2}", sum(c for _, c in van), ", ".join(n[:8]), "..." if len(n) > 8 else "")


def virtuales(b, libros):
    """{nombre: datos} de las hojas que se dibujan como matriz. Sus opciones van en un XML."""
    sale = {}
    for m in re.finditer(rb"\x1bXFTHEME_PLOTVM\x04\x01", b):
        try:
            n, q = entero(b, m.end())
            x = lz4(b, q + 5, q + n, int.from_bytes(b[q + 1:q + 5], "little")).decode("utf-8", "replace")
        except (NoEntendido, IndexError):
            continue
        op = dict(re.findall(r"<(\w+) [^>]*>([^<]*)</", x))
        r = re.fullmatch(r"\[([^\]]+)\]([^!]*)(?:!(\w+)[^:]*(?::(\w+).*)?)?", op.get("irng", "").replace("&quot;", '"'))
        libro = r and next((l for n, l in libros.items() if n.lower() == r[1].lower()), None)
        hojas = list(libro["hojas"].values()) if libro else []
        hoja = next((h for h in hojas if h["nombre"] == r[2]), hojas[0] if len(hojas) == 1 else None)
        if not hoja:
            continue
        cols = hoja["columnas"]
        lugar = {c["nombre"]: i for i, c in enumerate(cols)} | {str(i + 1): i for i in range(len(cols))}
        cols = cols[lugar.get(r[3], 0):lugar.get(r[4], len(cols) - 1) + 1]
        primera, eje = op.get("rowpos", "0"), []
        if op.get("colpos") == "1" and cols:
            eje, cols = cols[0]["datos"], cols[1:]
        corta = primera in ("1", "2")  # el otro eje está en el primer renglón de los datos
        filas = max((len(c["datos"]) for c in cols), default=0) - corta
        if filas < 1:
            continue
        arriba = [(c["datos"] or [None])[0] for c in cols] if corta else [c["largo"] for c in cols] if primera == "3" else []
        z = [[v if isinstance(v, float) else None for v in (c["datos"] + [None] * (filas + corta))[corta:filas + corta]] for c in cols]
        d = {"arriba": arriba, "eje": (eje + [None] * (filas + corta))[corta:filas + corta], "z": z}
        if op.get("format") == "0":
            d = {"arriba": d["eje"], "eje": arriba, "z": [list(c) for c in zip(*z)]}
        sale[op.get("vmname", "")] = rejilla(d["z"], d["arriba"], d["eje"])
    return sale


def rejilla(z, xs, ys):
    """z por columnas con sus coordenadas. Si no son números se usa el lugar, y si son textos se guardan como letreros."""
    d = {"z": z}
    for e, v, n in (("x", xs, len(z)), ("y", ys, len(z[0]) if z else 0)):
        bien = len(v) == n and all(isinstance(q, float) for q in v)
        d[e + "s"], d["letreros_" + e] = v if bien else [i + 1.0 for i in range(n)], [q if isinstance(q, str) else "" for q in (v + [""] * n)[:n]] if not bien else None
    return d


def de_matriz(m):
    nc, nf, r = m["cols"], m["filas"], m["rango"]
    try:
        x1, x2, y1, y2 = (float(r[k]) for k in ("x1", "x2", "y1", "y2"))
    except (KeyError, ValueError):
        x1, x2, y1, y2 = 1.0, float(nc), 1.0, float(nf)
    d = m["datos"]
    return rejilla([d[c::nc] for c in range(nc)], [x1 + (x2 - x1) * i / (nc - 1 or 1) for i in range(nc)], [y1 + (y2 - y1) * i / (nf - 1 or 1) for i in range(nf)])


def graficas(b, p, donde, equis, fuentes):
    """Gráficas que hay desde p. donde: {número de columna: (libro, columna)}. equis: {número: número de su X en la hoja}.
    fuentes: {número: datos de una matriz, o los valores de una columna}, para los mapas."""
    sale, g, capa = [], None, None
    for que, r, fin in bloques(b, p):
        if que == "ventana":
            g, capa = {"nombre": cadena(r, 2, 25), "etiqueta": cadena(r, 0xC3), "ancho": corto(r, 0x23), "alto": corto(r, 0x25), "es3d": False, "capas": []}, None
            sale.append(g)
        elif not g:
            continue
        elif que == "capa":
            capa = {e: {"min": real(r, k), "max": real(r, k + 8), "paso": real(r, k + 16), "escala": r[k + 0x29], "etiquetas": [True, True], "factor": "", "titulo": ""} for e, k in (("x", 0x0F), ("y", 0x3A))}
            capa |= {"rect": list(struct.unpack_from("<4h", r, 0x71)), "rect_leyenda": [0] * 4, "cascada": False, "cien": bool(r[0xFC] & 0x40), "girada": bool(r[0x68] & 0x40), "coordenadas": ("", "polar desde arriba" if r[0xAA] & 0x20 else "polar", "ternaria", "")[r[0xAA] & 3], "desfase": [0, 0], "hist": [None] * 3,
                     "leyenda": "", "textos": [], "figuras": [], "cortes": {"x": [], "y": []}, "curvas": [], "otros": {}, "barra": None, "es3d": False, "hoja": False, "ejes": 0}
            g["capas"].append(capa)
        elif capa and que == "rotulo":
            q = fin + (b[fin:fin + 1] == b"\0")
            uno, q = b[q:q + 1] == b"\x80" and bloque(b, q) or (b"", q)
            rotular(capa, r, uno, contenido(b, q))
        elif capa and que == "corte":  # desde, hasta, paso de después y en qué por ciento del eje va
            if (x := corte(r)) and x[1] not in capa["cortes"][x[0]]:
                capa["cortes"][x[0]].append(x[1])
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
                                   "simbolo": r[0x17], "tam": corto(r, 0x19) / 500, "ancho": r[0x14], "desfase": subida(r), "filas": list(struct.unpack_from("<ii", r, 7))})
            capa["curvas"][-1] |= aparte(r, detras(b, fin))
            if r[0x4C] == 218 and {13, 14} <= (ps := papeles(detras(b, fin))).keys() and ps[13] in donde and ps[14] in donde:
                capa["curvas"][-1]["punta"] = [["T_" + donde[ps[q]][0], donde[ps[q]][1]] for q in (13, 14)]
            if isinstance(f := fuentes.get(ny), tuple):
                capa["curvas"][-1]["funcion"] = {"nombre": f[0], "formula": f[1]}
            if r[0x4C] in MAPAS and (m := niveles(b, fin)):
                z = fuentes.get(ny)
                if isinstance(z, dict):
                    m["datos"] = z
                elif isinstance(z, list) and z and r[0x4C] == 243 and isinstance(xs := fuentes.get(corto(r, 0x4D)), list) and isinstance(ys := fuentes.get(corto(r, 0x23)), list):
                    m["datos"] = {"puntos": [t for t in zip(xs, ys, z) if all(isinstance(v, float) for v in t)]}
                    capa["curvas"][-1]["x"] = donde.get(corto(r, 0x4D), ("", ""))[1]
                capa["curvas"][-1]["mapa"] = m
    buenas = []
    for g in sale:
        if not g["capas"] or any([c.pop("hoja") for c in g["capas"]]):
            continue  # es un libro
        for c in g["capas"]:
            del c["ejes"]
            for e, t in c.pop("otros").items():
                c[e]["titulo"] = c[e]["titulo"] or t
            plano = any("mapa" in cu for cu in c["curvas"])
            g["es3d"] |= c.pop("es3d") and not plano or any(cu["tipo"] in EN_3D for cu in c["curvas"])
        buenas.append(g)
    return buenas


def numeros(b, p, orden):
    """{número: clave}, {número: número de su X} {(libro, número interno de la hoja): lugar en que se ve} y si todo cuadró.
    El número es su orden en el archivo, y las fichas de las hojas lo confirman o corrigen."""
    por, libro, hoja = {n: k for n, k in enumerate(orden, 1)}, "", 0
    ancla, equis, capas = {}, {}, {}
    for que, r, _ in bloques(b, p):
        if que == "ventana":
            libro, hoja = cadena(r, 2, 25), 0
        elif que == "capa":
            hoja += 1
        elif que == "columna":
            capas[corto(r, 4)] = hoja
            ancla[corto(r, 4)], equis[corto(r, 4)] = (libro.lower(), cadena(r, 18, 12)), corto(r, 0x23)
    if all((k := por.get(n)) and k[2] == a[1] and a[0] in ("", k[0].lower()) for n, a in ancla.items()):
        lugares = {}
        for n, h in capas.items():
            lugares.setdefault(por[n][:2], set()).add(h)
        return por, equis, {k: min(h) for k, h in lugares.items() if len(h) == 1}, True
    libres, por = list(orden), {}
    for n in sorted(ancla):
        k = next((k for k in libres if (k[0].lower(), k[2]) == ancla[n]), None)
        if k:
            por[n] = k
            libres.remove(k)
    for n, k in enumerate(orden, 1):  # las matrices no tienen ficha, y las virtuales van al principio
        if k[2]:
            break
        por.setdefault(n, k)
    return por, equis, {}, False


def ajuste(b, fin):
    """El texto que guarda un rótulo de los que no se ven."""
    q = fin + (b[fin:fin + 1] == b"\0")
    if b[q:q + 1] == b"\x80":
        return cadena((bloque(b, q) or (b"", 0))[0]).strip()
    n = int.from_bytes(b[q + 1:q + 5], "little")  # 00, su largo en cuatro bytes, 0A y el texto
    return cadena(b[q + 6:q + 6 + n]).strip() if b[q:q + 1] == b"\0" and b[q + 5:q + 6] == b"\n" and n < 1 << 16 else ""


def matrices(b, p, datos):
    """datos: {(nombre en minúsculas, lugar de la hoja): valores}. El tamaño está en la capa y el rango en los rótulos X1, X2, Y1 y Y2."""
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


def funciones(b):
    """[(posición, posición donde acaba, nombre, fórmula)] de las funciones, como y = 2*x. Cuentan en el orden de los datos."""
    return [(m.start(), m.end(), m[2].decode(), m[3].decode("utf-8", "replace")) for m in FUNCION.finditer(b)
            if m[1][0] == len(m[2]) and not CONTORNO.fullmatch(m[2]) and min(m[3], default=0) > 31]


def etiquetas(b, p, fin):
    """Rótulos que acompañan a los datos, sirven cuando la hoja ya no está en el archivo."""
    sale, k = {}, b.find(b"\x0bSYSTEM\x03\0", p, min(fin, p + 600))
    p = k + 9
    while 0 < k and p < fin and p - k < 2000:
        if b[p] in ETIQUETAS and b[p + 1:p + 3] == b"\x02\x03":
            n, q = entero(b, p + 3)
            t = b[q:q + n].decode("utf-8", "replace")
            if '="' in t:  # es un pedazo del XML que sigue
                break
            sale[ETIQUETAS[b[p]]] = t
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
        raise NoEntendido(di("el archivo está cortado o dañado")) from None


def armar(b):
    datos, extra, malas, orden, tras, sueltos = {}, {}, {}, [], 0, {}  # orden lleva también los repetidos
    funs, espera, tapadas = {}, funciones(b), {}

    def contar(hasta):
        nonlocal tras
        while espera and espera[0][0] < hasta:
            _, fin, n, f = espera.pop(0)
            orden.append((n, 1, ""))
            funs[len(orden)], tras = (n, f), max(tras, fin)
    for pos, nombre, v, motivo, p in conjuntos(b):
        if motivo != "sin registro":
            contar(pos)
        if "_" not in nombre or CONTORNO.fullmatch(nombre.encode()):
            if motivo == "contorno":
                tras = max(tras, p)
                orden.append((nombre, 1, ""))
            elif v is not None:
                l, _, h = nombre.partition("@")
                sueltos[l, int(h or 1)], tras = v, max(tras, p)
                orden.append((l, int(h or 1), ""))
            continue
        l, c = nombre.rsplit("_", 1)
        c, _, h = c.partition("@")
        k = l, int(h or 1), c
        if v is not None or motivo != "sin registro":
            tras = max(tras, p)
            orden.append(k)
        if v is None:
            if motivo != "sin registro":  # lo primero son letras al azar que parecen un nombre
                malas[k] = motivo
        elif k not in datos:
            while v and v[-1] in (None, ""):
                v.pop()
            datos[k], extra[k] = v, etiquetas(b, p, len(b))
            if m := [i for i in ocultas(b, p) if i < len(v) and v[i] not in (None, "")]:
                tapadas[k] = m
    contar(len(b))
    num, equis, lugares, exacta = numeros(b, tras, orden)
    mats, textos_ = matrices(b, tras, {(k[0].lower(), lugares.get(k, k[1])): v for k, v in sueltos.items()}) if sueltos else [], notas(b, tras)
    if not datos and not mats:
        raise NoEntendido(di("no se encontró ninguna columna que se pueda leer"))
    cols, hojas = fichas(b, {k[0] for k in datos})
    cuentas = formulas(b, tras)
    seguras = {}
    if exacta:  # cada ficha dice el número de sus datos
        for (l, h, c), f in cols.items():
            if (k := num.get(f[4])) and (k[0], k[2]) == (l, c):
                seguras.setdefault(k[:2], set()).add(h)
    par, libros, avisos = emparejar(datos, cols) | {k: min(h) for k, h in seguras.items() if len(h) == 1}, {}, []
    enlaces = set()
    lugar = {k: i for i, k in enumerate(cols)}  # las columnas van como se ven en la hoja
    for k in sorted(datos, key=lambda k: (k[0], par.get(k[:2], k[1]), k[1], lugar.get((k[0], par.get(k[:2]), k[2]), 0))):
        l, h, c = k
        v, e = datos[k], extra[k]
        if v and all(x is None or isinstance(x, str) and x.startswith("cell://") for x in v):
            enlaces.add((l, h))  # tablas de resultados, solo traen referencias
            continue
        f = cols.get((l, par.get((l, h)), c))
        if not v and not f:
            continue
        largo, unidad, com = e.get("largo", ""), e.get("unidad", ""), e.get("comentario", "")
        if f and f[1]:
            largo, unidad, com = (f[1].split("\r\n", 2) + ["", ""])[:3]
        libro = libros.setdefault(l, {"nombre": l, "etiqueta": e.get("titulo", ""), "hojas": {}})
        hoja = libro["hojas"].setdefault(h, {"nombre": hojas.get((l, par.get((l, h)))) or e.get("hoja", ""), "columnas": []})
        hoja["columnas"].append({"nombre": c, "dataset": f"{l}_{c}", "tipo": TIPOS.get(f[0], 6) if f else 1, "valor": f[3][0] if f and f[3][0] in (2, 3, 4, 5) else 9, "formato": 0, "hoja": h - 1,
                                 "largo": largo, "unidad": unidad, "comentario": com, "formula": cuentas.get((l.lower(), lugares.get((l, h), par.get((l, h))), c), ""), "datos": v})
        if k in tapadas:
            hoja["columnas"][-1]["ocultas"] = tapadas[k]
    if tapadas:
        avisos.append(aviso_ocultas([(f"{l}_{c}" + (f"@{h}" if h > 1 else ""), len(m)) for (l, h, c), m in tapadas.items()]))
    if enlaces:
        avisos.append(di("{0} hojas tienen tablas de resultados de Origin que solo enlazan a otras hojas, esas columnas se omiten", len(enlaces)))
    if n := sum(calcular(h["columnas"]) for l in libros.values() for h in l["hojas"].values()):
        avisos.append(di("{0} celdas tenían una fórmula sin su resultado, se calcularon aquí", n))
    sitio = {(l["nombre"], h): i for l in libros.values() for i, h in enumerate(l["hojas"], 1)}
    donde = {n: (f"{k[0]}@{sitio[k[:2]]}" if sitio[k[:2]] > 1 else k[0], k[2]) for n, k in num.items() if k[:2] in sitio}
    try:
        fuentes, planas, hechas = {}, {(m["nombre"].lower(), int(m["hoja"][5:] or 1)): m for m in mats}, virtuales(b, libros)
        for n, k in num.items():
            if n in funs and k[0] == funs[n][0]:
                fuentes[n] = funs[n]
            elif k in datos:
                fuentes[n] = datos[k]
            elif k[0] in hechas:
                fuentes[n] = hechas[k[0]]
            elif m := planas.get((k[0].lower(), lugares.get(k[:2], k[1]))):
                fuentes[n] = de_matriz(m)
        dibujos = graficas(b, tras, donde, equis, fuentes)
        for cu in (cu for g in dibujos for p in g["capas"] for cu in p["curvas"] if "pintas" in cu):
            libro, _, h = cu["datos"][2:].partition("@")
            hs = list(libros[libro]["hojas"].values()) if libro in libros else []
            de_que_columna(cu, hs[int(h or 1) - 1]["columnas"] if len(hs) >= int(h or 1) else [])
    except (IndexError, struct.error):  # los datos valen aunque una gráfica venga dañada
        dibujos = []
        avisos.append(di("las gráficas están dañadas y no se pudieron leer"))
    for l in libros.values():
        l["hojas"] = list(l["hojas"].values())
        if len(l["hojas"]) == 1 and re.fullmatch(r"Sheet\d+", l["hojas"][0]["nombre"]):
            l["hojas"][0]["nombre"] = ""
    if b"_Connector" in b and (vacios := [l["nombre"] for l in libros.values() if all(len(c["datos"]) < 2 for h in l["hojas"] for c in h["columnas"])]):
        avisos.append(di("los datos de {0} vienen de un archivo externo y Origin no los guardó en el proyecto", ', '.join(vacios)))
    malas = [f"{l}_{c}" + (f"@{h}" if h > 1 else "") for l, h, c in malas if (l, h, c) not in datos]
    if malas:
        avisos.append(di("no se pudieron leer {0} columnas: {1}{2}", len(malas), ', '.join(malas[:8]), '...' if len(malas) > 8 else ''))
    return {"version": 0, "libros": list(libros.values()), "matrices": mats, "funciones": [{"nombre": n, "formula": f, "desde": None, "hasta": None} for n, f in funs.values()], "graficas": dibujos,
            "notas": [{"nombre": n, "texto": t} for n, t in textos_ if n != "ResultsLog"], "registro": "\n".join(t for n, t in textos_ if n == "ResultsLog"), "avisos": avisos}
