# SPDX-License-Identifier: GPL-3.0-or-later
"""Lee las hojas de los .opju, el formato de Origin desde la versión 2018.

La forma en que van comprimidos los números se tomó de las notas de origin_data_rescue, de I. Radulov (licencia MIT),
https://github.com/iliya-radulov/origin_data_rescue. Las celdas de texto y las fichas de columna se descifraron
comparando archivos públicos con las miniaturas que Origin guarda en ellos."""
import re
import struct

NOMBRE = re.compile(rb"[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9]+(?:@\d+)?")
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


def tramo_texto(b, p, tope):
    """Lugares de texto, donde 0 es una celda vacía. Misma idea: par repite, impar enumera."""
    largo, p = entero(b, p)
    n = (largo + 1) // 2 or 1
    if n > tope:
        raise NoEntendido("tramo de largo imposible")
    v = []
    for _ in range(n if largo % 2 else 1):
        x, p = entero(b, p)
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
    """(valores, posición donde acaba). El tipo va tras un 00, o tras 26 bytes que empiezan con 18 18."""
    p = b.find(b"\x18\x18" + bytes(7), ini + 4, min(ini + 33, fin))
    if p < 0:
        p = next((i for i in range(ini + 4, min(ini + 24, fin)) if b[i] == 0 and b[i + 1] in (4, 5) and b[i - 1] > 0x8F), 0)
    if not p:
        raise NoEntendido("sin registro")
    try:
        categorias = b[p - 1] == 0x98
        p += 1 if b[p] == 0 else 26
        tipo = b[p]
        if tipo not in (4, 5):
            raise NoEntendido(f"columna de tipo {tipo}")
        filas, p = entero(b, p + 1)
        sale = []
        while len(sale) < filas:
            if categorias:  # cada celda es su largo y su texto
                n, p = entero(b, p)
                if n > 4096:
                    raise NoEntendido("texto demasiado largo")
                sale.append(b[p:p + n].decode("utf-8", "replace") or None)
                p += n
                continue
            n = 1
            if b[p:p + 2] == b"\xff\xff":
                n, p = entero(b, p + 2)
            clase = b[p]
            if clase > 1 and not sale and n == 1:  # columna corta, un solo tramo sin encabezado
                sale, p = tramo(b, p, filas)
                if len(sale) > filas:
                    raise NoEntendido("más valores que filas")
                break
            if clase > 1:
                raise NoEntendido(f"grupo de clase {clase} en la fila {len(sale)} de {filas}")
            p += 1
            van = []
            if n > filas - len(sale):
                raise NoEntendido("más valores que filas")
            while len(van) < n:
                x, p = (tramo_texto if clase else tramo)(b, p, n)
                van += x
            if len(van) != n:
                raise NoEntendido("el grupo no suma")
            sale += van
        while sale and sale[-1] is None:
            sale.pop()
        return sale, p
    except (IndexError, struct.error) as e:
        raise NoEntendido(str(e)) from None


def textos(b, p, fin, v):
    """Cambia cada lugar de texto por su texto, que está en un bloque comprimido tras la columna."""
    marca = b"_MSER_STRINGS_PSET\x05\x01"
    k = b.find(marca, p, fin)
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


def conjuntos(b):
    """Va dando (posición, nombre, valores o None, motivo, posición donde acaban)."""
    ms = [m for m in NOMBRE.finditer(b) if m.start() and b[m.start() - 1] == len(m[0])]
    for i, m in enumerate(ms):
        fin = ms[i + 1].start() if i + 1 < len(ms) else len(b)
        try:
            v, p = columna(b, m.end(), fin)
            v = [None if x == FALTA else x for x in v]
            if any(isinstance(x, Texto) for x in v):
                v = textos(b, p, fin, v)
            malos = any(x is not None and not abs(x) < 1e300 for x in v if not isinstance(x, str))
            yield m.start(), m[0].decode(), None if malos else v, "números imposibles" if malos else "", p
        except NoEntendido as e:
            yield m.start(), m[0].decode(), None, str(e), 0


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
    """(tipo, letra, posición) si ahí empieza la ficha de una columna."""
    try:
        r, q = ceros(b, p, 503)
    except IndexError:
        return None
    n = r[18:30].split(b"\0")[0]
    if len(r) < 300 or r[0] != 0x10 or r[17] > 8 or not re.fullmatch(rb"[A-Za-z][A-Za-z0-9]*", n):
        return None
    return r[17], n.decode(), int.from_bytes(r[11:15], "little"), q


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
    vent = sorted((m.start(1), l) for l in libros
                  for m in re.finditer(rb"\x80.{1,4}?\0\0(" + re.escape(l.encode()) + rb")(?![A-Za-z0-9_@])", b, re.S))
    cols, hojas = {}, {}
    for i, (ini, l) in enumerate(vent):
        fin = vent[i + 1][0] if i + 1 < len(vent) else len(b)
        ms = [(m.start(), *f) for m in FICHA.finditer(b, ini, fin) if (f := ficha(b, m.start()))]
        sep = [m.start() for m in HOJA.finditer(b, ini, fin)]
        num = 0 if sep else 1
        vistas, js = set(), 0
        if any(k[0] == l for k in cols):
            continue
        for k, (p, tipo, c, largo, q) in enumerate(ms):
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
            cols[l, num, c] = (tipo, rotulo(b, q, z), largo)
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


def proyecto(b):
    """Lo mismo que da leer_opj, sin gráficas. Falla si no hay ninguna columna que se entienda."""
    try:
        return armar(b)
    except IndexError:
        raise NoEntendido("el archivo está cortado o dañado") from None


def armar(b):
    datos, extra, malas = {}, {}, {}
    for pos, nombre, v, motivo, p in conjuntos(b):
        l, c = nombre.rsplit("_", 1)
        c, _, h = c.partition("@")
        k = l, int(h or 1), c
        if v is None:
            if motivo != "sin registro":  # eso son letras al azar que parecen un nombre
                malas[k] = motivo
        elif k not in datos:
            while v and v[-1] in (None, ""):
                v.pop()
            datos[k], extra[k] = v, etiquetas(b, p, len(b))
    if not datos:
        raise NoEntendido("no se encontró ninguna columna que se pueda leer")
    cols, hojas = fichas(b, {k[0] for k in datos})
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
        hoja["columnas"].append({"nombre": c, "dataset": f"{l}_{c}", "tipo": TIPOS.get(f[0], 6) if f else 1, "valor": 9, "formato": 0, "hoja": h - 1,
                                 "largo": largo, "unidad": unidad, "comentario": com, "formula": "", "datos": v})
    for l in libros.values():
        l["hojas"] = list(l["hojas"].values())
        if len(l["hojas"]) == 1 and re.fullmatch(r"Sheet\d+", l["hojas"][0]["nombre"]):
            l["hojas"][0]["nombre"] = ""
    malas = [f"{l}_{c}" + (f"@{h}" if h > 1 else "") for l, h, c in malas if (l, h, c) not in datos]
    if malas:
        avisos.append(f"no se pudieron leer {len(malas)} columnas: {', '.join(malas[:8])}{'...' if len(malas) > 8 else ''}")
    avisos.append("de los .opju todavía solo se leen las hojas, no las gráficas ni las notas")
    return {"version": 0, "libros": list(libros.values()), "matrices": [], "funciones": [], "notas": [], "graficas": [], "registro": "", "avisos": avisos}
