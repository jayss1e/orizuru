# SPDX-License-Identifier: GPL-3.0-or-later
"""Convierte proyectos de Origin (.opj y .opju) a Excel, CSV, JSON y gráficas en PDF, PNG, SVG o PGFPlots."""
import argparse, csv, hashlib, json, math, os, re, shutil, subprocess, sys, tempfile, threading, time, zipfile
from concurrent.futures import ThreadPoolExecutor
from itertools import islice, zip_longest
from pathlib import Path
from xml.sax.saxutils import escape

import leer_opju

VERSION = "0.1.0"
AQUI = Path(__file__).resolve().parent
WINDOWS = sys.platform == "win32"
EXE = ".exe" if WINDOWS else ""
LECTOR = next((p for p in (AQUI / f"leer_opj{EXE}", AQUI / "build" / f"leer_opj{EXE}") if p.exists()), AQUI / "build" / f"leer_opj{EXE}")
TEX_PROPIO = AQUI / "tex"  # solo en el paquete de Windows, que trae un LaTeX mínimo


def herramienta(nombre):
    """Ruta de un programa: el que viene en el paquete o el instalado en el sistema. None si no hay."""
    for p in (TEX_PROPIO / "bin" / "windows", AQUI / "poppler"):
        if (p / f"{nombre}{EXE}").exists():
            return str(p / f"{nombre}{EXE}")
    return shutil.which(nombre)


def correr(orden, **k):
    """subprocess.run sin que en Windows aparezca una consola por cada programa."""
    if WINDOWS:
        k["creationflags"] = subprocess.CREATE_NO_WINDOW
    return subprocess.run(orden, stdin=subprocess.DEVNULL, capture_output=True, **k)

# ---------- texto con formato de Origin ----------
GRIEGAS = dict(zip("abgdezhqiklmnxoprstufcywGDQLXPSFYWjJV", [
    ("α", "alpha"), ("β", "beta"), ("γ", "gamma"), ("δ", "delta"), ("ε", "varepsilon"), ("ζ", "zeta"),
    ("η", "eta"), ("θ", "theta"), ("ι", "iota"), ("κ", "kappa"), ("λ", "lambda"), ("μ", "mu"), ("ν", "nu"),
    ("ξ", "xi"), ("ο", "mathrm{o}"), ("π", "pi"), ("ρ", "rho"), ("σ", "sigma"), ("τ", "tau"), ("υ", "upsilon"),
    ("φ", "phi"), ("χ", "chi"), ("ψ", "psi"), ("ω", "omega"), ("Γ", "Gamma"), ("Δ", "Delta"), ("Θ", "Theta"),
    ("Λ", "Lambda"), ("Ξ", "Xi"), ("Π", "Pi"), ("Σ", "Sigma"), ("Φ", "Phi"), ("Ψ", "Psi"), ("Ω", "Omega"),
    ("φ", "varphi"), ("ϑ", "vartheta"), ("ς", "varsigma")]))
TEX = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "%": r"\%", "&": r"\&", "#": r"\#", "_": r"\_", "$": r"\$",
       "^": r"\^{}", "~": r"\textasciitilde{}", "°": r"$^\circ$", "²": r"$^2$", "³": r"$^3$", "¹": r"$^1$", "±": r"$\pm$",
       "·": r"$\cdot$", "×": r"$\times$", "µ": r"$\mu$", "Å": r"\AA{}"}
TEX |= {u: f"$\\{t}$" for u, t in GRIEGAS.values()}


def cierre(s, i):
    """Posición del paréntesis que cierra al que está en i, o -1."""
    n = 0
    for j in range(i, len(s)):
        n += (s[j] == "(") - (s[j] == ")")
        if n == 0:
            return j
    return -1


def texto(s, tex=False, griega=False):
    out, i = [], 0
    while i < len(s):
        m = re.match(r"\\\(([ax]?)([0-9A-Fa-f]+)\)", s[i:])
        if m and (m[1] == "x" or m[2].isdigit()):
            n = int(m[2], 16 if m[1] == "x" else 10)
            c = chr(n) if m[1] == "x" and 31 < n < 0x110000 else bytes([n & 255]).decode("cp1252", "replace")
            out.append(TEX.get(c, c) if tex else c)
            i += m.end()
            continue
        m = re.match(r"\\([a-zA-Z+\-=]\d*|f:[^(]*|c\d+|p\d+)\(", s[i:])
        if m and (j := cierre(s, i + m.end() - 1)) > 0:
            dentro = texto(s[i + m.end():j], tex, griega or m[1] == "g")
            if tex and m[1] == "+":
                dentro = r"\textsuperscript{" + dentro + "}"
            elif tex and m[1] == "-":
                dentro = r"\textsubscript{" + dentro + "}"
            elif not tex and m[1] == "+":
                dentro = "^" + dentro
            elif not tex and m[1] == "-":
                dentro = "_" + dentro
            out.append(dentro)
            i = j + 1
            continue
        c = s[i]
        if griega and c in GRIEGAS:
            out.append(f"$\\{GRIEGAS[c][1]}$" if tex else GRIEGAS[c][0])
        else:
            out.append(TEX.get(c, c) if tex else c)
        i += 1
    return "".join(out)


# ---------- lectura ----------
OPJU = """es un .opju que este convertidor no entiende ({}).
  Se puede convertir con Origin Viewer, el visor gratuito de Origin para Windows:
  abre ahí el archivo y usa File > Save Project As > OPJ. Ese .opj ya se puede convertir aquí."""


def version(d):
    return f"Origin {d['version']:g}" if d["version"] else "Origin 2018 o posterior"


def leer(ruta, codificacion):
    with ruta.open("rb") as f:
        firma = f.read(5)
    if firma == b"CPYUA":
        try:
            return leer_opju.proyecto(ruta.read_bytes())
        except leer_opju.NoEntendido as e:
            raise ValueError(OPJU.format(e)) from None
    if firma[:4] != b"CPYA":
        raise ValueError("no parece un proyecto de Origin")
    try:
        if WINDOWS:  # ahí el lector solo entiende rutas simples, se le da una copia con un nombre sencillo
            with tempfile.TemporaryDirectory() as t:
                shutil.copy(ruta, Path(t) / "proyecto.opj")
                r = correr([LECTOR, "proyecto.opj"], cwd=t, timeout=120)
        else:
            r = correr([LECTOR, ruta.resolve()], timeout=120)
    except subprocess.TimeoutExpired:
        raise ValueError("el lector tardó demasiado, el archivo puede estar dañado")
    if r.returncode:
        raise ValueError(r.stderr.decode(errors="replace").strip() or f"el lector falló con código {r.returncode}")

    def arreglar(v):  # cada texto puede venir en UTF-8 o en la codificación de Windows
        if isinstance(v, str):
            try:
                v.encode("utf-8")
                return v
            except UnicodeEncodeError:
                return v.encode("utf-8", "surrogateescape").decode(codificacion, "replace")
        if isinstance(v, list):
            return [arreglar(x) for x in v]
        if isinstance(v, dict):
            return {k: arreglar(x) for k, x in v.items()}
        return v
    try:
        return json.loads(r.stdout.decode("utf-8"))  # lo normal, y evita recorrer todos los datos
    except UnicodeDecodeError:
        return arreglar(json.loads(r.stdout.decode("utf-8", "surrogateescape")))


def preparar(col):
    partes = col["comentario"].replace("\r", "").split("\n")
    if not col["largo"] and not col["unidad"] and partes[0]:
        col["largo"], col["unidad"] = partes[0], partes[1] if len(partes) > 1 else ""
    col["largo_crudo"], col["unidad_cruda"] = (" ".join(col[k].split()) for k in ("largo", "unidad"))
    col["largo"], col["unidad"] = texto(col["largo_crudo"]), texto(col["unidad_cruda"])
    while col["datos"] and col["datos"][-1] in (None, ""):
        col["datos"].pop()


def titulo(col, tex=False):
    n = texto(col["largo_crudo"], tex) or col["nombre"]
    u = texto(col["unidad_cruda"], tex)
    if u[:1] + u[-1:] in ("()", "[]"):  # ya venía entre paréntesis
        u = u[1:-1].strip()
    return f"{n} ({u})" if u and f"({u})" not in n else n


def seguro(s):
    return re.sub(r'[\\/:*?"<>|\[\]\s]+', "_", s).strip("_") or "sin_nombre"


# ---------- salidas ----------
def escribir_texto(ruta, encabezado, cols, sep, coma):
    def v(x):
        if x is None:
            return ""
        return repr(x).replace(".", ",") if coma and isinstance(x, float) else x
    with ruta.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=sep, lineterminator="\n")
        if encabezado:
            w.writerow(encabezado)
        filas = zip_longest(*cols)  # csv ya escribe None como vacío
        w.writerows([v(x) for x in fila] for fila in filas) if coma else w.writerows(filas)


def escribir_alineado(ruta, encabezado, cols, coma):
    """Columnas alineadas a la derecha con espacios, para leerlas a simple vista."""
    def v(x):
        if x is None:
            return ""
        if isinstance(x, float):
            return repr(x).replace(".", ",") if coma else repr(x)
        return " ".join(str(x).split())
    enc = encabezado or [""] * len(cols)
    anchos = [max(len(e), max((len(v(x)) for x in c), default=0)) for e, c in zip(enc, cols)]
    with ruta.open("w", encoding="utf-8") as f:
        if encabezado:
            f.write("    ".join(e.rjust(a) for e, a in zip(enc, anchos)) + "\n")
        f.writelines("    ".join([v(x).rjust(a) for x, a in zip(fila, anchos)]).rstrip() + "\n" for fila in zip_longest(*cols))


def letra(n):
    s = ""
    while n >= 0:
        s, n = chr(65 + n % 26) + s, n // 26 - 1
    return s


FILAS_EXCEL = 1_048_576  # máximo de Excel


def escribir_xlsx(ruta, hojas):
    """hojas: lista de (nombre, filas de encabezado, columnas de datos)."""
    def celda(ref, v, est=""):
        if v is None or v == "":
            return ""
        if isinstance(v, (int, float)):
            return f'<c r="{ref}"{est}><v>{v!r}</v></c>'
        v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v)
        return f'<c r="{ref}"{est} t="inlineStr"><is><t xml:space="preserve">{escape(v)}</t></is></c>'
    usados, nombres = set(), []
    for n, _, _ in hojas:
        base = k = re.sub(r"[\[\]:*?/\\]", "_", n).strip("' ")[:31] or "Hoja"
        i = 2
        while k.lower() in usados:
            k = f"{base[:27]}_{i}"
            i += 1
        usados.add(k.lower())
        nombres.append(k)
    X = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    PK = "http://schemas.openxmlformats.org/package/2006"
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        z.writestr("[Content_Types].xml", X + f'<Types xmlns="{PK}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>' + "".join(f'<Override PartName="/xl/worksheets/sheet{i+1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(len(hojas))) + "</Types>")
        z.writestr("_rels/.rels", X + f'<Relationships xmlns="{PK}/relationships"><Relationship Id="rId1" Type="{R}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", X + f'<workbook xmlns="{M}" xmlns:r="{R}"><sheets>' + "".join(f'<sheet name="{escape(n, {chr(34): "&quot;"})}" sheetId="{i+1}" r:id="rId{i+1}"/>' for i, n in enumerate(nombres)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", X + f'<Relationships xmlns="{PK}/relationships">' + "".join(f'<Relationship Id="rId{i+1}" Type="{R}/worksheet" Target="worksheets/sheet{i+1}.xml"/>' for i in range(len(hojas))) + f'<Relationship Id="rId{len(hojas)+1}" Type="{R}/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", X + f'<styleSheet xmlns="{M}"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="2"><xf fontId="0"/><xf fontId="1" applyFont="1"/></cellXfs></styleSheet>')
        for i, (_, enc, cols) in enumerate(hojas):
            h, letras = len(enc), [letra(c) for c in range(len(cols))]
            fijo = f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="{h}" topLeftCell="A{h+1}" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><sheetFormatPr defaultRowHeight="15"/><cols><col min="1" max="{max(len(cols), 1)}" width="20" customWidth="1"/></cols>' if h else ""
            # se escribe por partes para no tener toda la hoja en memoria
            with z.open(f"xl/worksheets/sheet{i+1}.xml", "w", force_zip64=True) as f:
                f.write((X + f'<worksheet xmlns="{M}">{fijo}<sheetData>').encode())
                f.write("".join(f'<row r="{k}">' + "".join(celda(f"{a}{k}", v, ' s="1"') for a, v in zip(letras, e)) + "</row>" for k, e in enumerate(enc, 1)).encode())
                filas = enumerate(islice(zip_longest(*cols), FILAS_EXCEL - h), h + 1)
                while parte := "".join(f'<row r="{k}">' + "".join([celda(f"{a}{k}", v) for a, v in zip(letras, fila)]) + "</row>" for k, fila in islice(filas, 2000)):
                    f.write(parte.encode())
                f.write(b"</sheetData></worksheet>")


# ---------- gráficas ----------
COLORES = ["000000", "FF0000", "00FF00", "0000FF", "00FFFF", "FF00FF", "FFFF00", "808000", "000080", "800080", "800000",
           "008000", "008080", "0000A0", "FF8000", "8000FF", "FF0080", "FFFFFF", "C0C0C0", "808080", "FFFF80", "80FFFF", "FF80FF", "404040"]
LINEAS = ["solid", "dashed", "dotted", "dashdotted", "dashdotdotted", "densely dashed", "densely dotted", "densely dashdotted"]
MARCAS = {1: "square*", 2: "*", 3: "triangle*", 4: "triangle*, mark options={rotate=180}", 5: "diamond*", 6: "+", 7: "x", 8: "asterisk"}
LINEA, PUNTOS, AMBOS, COLUMNA, AREA, BARRA, HISTOGRAMA = 200, 201, 202, 203, 204, 215, 219
ANCHO = 15  # cm que ocupa la página de Origin


def color(c, k):
    if "rgb" in c:
        h = "%02X%02X%02X" % tuple(c["rgb"])
    elif c["tipo"] == 2 and c["regular"] < len(COLORES):
        h = COLORES[c["regular"]]
    else:
        h = COLORES[k % 4]
    return "{rgb,255:red,%d;green,%d;blue,%d}" % tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def es_num(v):
    return isinstance(v, (int, float))


def histograma(datos, capa):
    d = [v for v in datos if es_num(v)]
    paso, ini, fin = capa["hist"]
    if not paso or not fin or fin <= ini:
        ini, fin = min(d), max(d)
        paso = (fin - ini) / 10 or 1
    n = max(1, math.ceil((fin - ini) / paso - 1e-9))
    cuenta = [0] * n
    for v in d:
        k = math.floor((v - ini) / paso + 1e-9)
        if k == n and v <= fin:
            k -= 1
        if 0 <= k < n:
            cuenta[k] += 1
    return [(ini + (k + .5) * paso, c) for k, c in enumerate(cuenta)], paso


def parece_apilada(capa, curvas):
    """Origin no guarda el desfase donde se pueda leer, pero deja el eje mucho más alto que los datos."""
    y0, y1, x0, x1 = capa["y"]["min"], capa["y"]["max"], capa["x"]["min"], capa["x"]["max"]
    if len(curvas) < 3 or capa["y"]["escala"] or None in (y0, y1, x0, x1) or any(c["t"] != LINEA for c in curvas.values()):
        return False
    v = [b for c in curvas.values() for a, b in zip(c["x"]["datos"], c["y"]["datos"]) if es_num(a) and es_num(b) and x0 <= a <= x1]
    return bool(v) and max(v) - min(v) < .3 * abs(y1 - y0)


LIMITE = 5000  # puntos por curva, con más LaTeX puede quedarse sin memoria


def aligerar(pares, ejes, medida, linea):
    """Quita los puntos que no cambian el dibujo. Devuelve (pares, error máximo en pt).

    ejes: (mín, máx, si es logarítmico) de x y de y. medida: tamaño del dibujo en pt.
    Se trabaja en posiciones sobre el papel: 0.02 pt es la doceava parte de un pixel a 300 ppp."""
    lim, esc = [], []
    for (a, b, log), m, vs in zip(ejes, medida, zip(*pares) if pares else ((), ())):
        if a is None or b is None or a == b:
            v = [x for x in vs if es_num(x) and (x > 0 or not log)]
            if not v:
                return pares, 0
            a, b = min(v), max(v)
            lim.append(None)
        else:
            lim.append(m)
        if log and min(a, b) <= 0:
            return pares, 0
        f = math.log if log else float
        a, b = sorted((f(a), f(b)))
        esc.append((f, a, m / ((b - a) or 1), log))
    (fx, x0, kx, lx), (fy, y0, ky, ly) = esc

    def zona(p):  # de qué lado de la gráfica cae: si varios seguidos caen del mismo, no se ven
        return tuple(0 if m is None else -1 if v < -5 else 1 if v > m + 5 else 0 for v, m in zip(p, lim))
    tramos, act = [], []
    for par in pares:
        a, b = par
        if es_num(a) and es_num(b) and (a > 0 or not lx) and (b > 0 or not ly):
            act.append((((fx(a) - x0) * kx, (fy(b) - y0) * ky), par))
        elif act:
            tramos.append(act)
            act = []
    if act:
        tramos.append(act)
    if not linea:  # con marcas: solo sobran las que no se ven y las que caen exactamente encima de otra
        eps = .02
        while True:
            vistos, sal = set(), []
            for t in tramos:
                for p, par in t:
                    k = (round(p[0] / eps), round(p[1] / eps))
                    if not any(zona(p)) and k not in vistos:
                        vistos.add(k)
                        sal.append(par)
            if len(sal) <= LIMITE:
                return sal, eps
            eps *= 1.1 if len(sal) < 2 * LIMITE else 1.5
    limpios = []
    for t in tramos:
        z = [zona(p) for p, _ in t]
        limpios.append([q for i, q in enumerate(t) if i in (0, len(t) - 1) or not any(
            z[i][e] and z[i - 1][e] == z[i][e] == z[i + 1][e] for e in (0, 1))])
    eps = .02
    while True:
        sal = []
        for t in limpios:
            if sal:
                sal.append((None, None))
            sal += [par for _, par in simplificar(columnar(t, eps), eps)]
        if len(sal) <= LIMITE or eps > 20:
            return sal, eps
        eps *= 1.6


def columnar(t, eps):
    """De los puntos seguidos que caen en la misma columna de ancho eps basta el primero, los extremos y el último."""
    sal, i, n = [], 0, len(t)
    while i < n:
        c, j = math.floor(t[i][0][0] / eps), i + 1
        while j < n and math.floor(t[j][0][0] / eps) == c:
            j += 1
        if j - i > 4:
            ys = [t[k][0][1] for k in range(i, j)]
            sal += [t[k] for k in sorted({i, i + ys.index(min(ys)), i + ys.index(max(ys)), j - 1})]
        else:
            sal += t[i:j]
        i = j
    return sal


def simplificar(t, eps):
    """Une con una recta los puntos seguidos que quedan a menos de eps de ella. Es lineal en el número de puntos."""
    if len(t) < 3:
        return t
    sal, (ax, ay) = [t[0]], t[0][0]
    bajo, alto, dist, base = -math.inf, math.inf, 0, None
    for i in range(1, len(t)):
        (x, y), previo = t[i][0], t[i - 1]
        for _ in (0, 1):
            dx, dy = x - ax, y - ay
            d = math.hypot(dx, dy)
            if d <= eps and dist <= eps:
                break  # todavía encima del punto de partida
            ang = math.atan2(dy, dx)
            if base is None:
                base = ang
            rel = (ang - base + math.pi) % (2 * math.pi) - math.pi
            if bajo <= rel <= alto and d >= dist:
                w = math.asin(min(eps / d, 1))
                bajo, alto, dist = max(bajo, rel - w), min(alto, rel + w), d
                break
            sal.append(previo)  # aquí se dobla: se empieza otra recta desde el punto anterior
            (ax, ay), bajo, alto, dist, base = previo[0], -math.inf, math.inf, 0, None
    sal.append(t[-1])
    return sal


def dibujar(g, dir_, columnas, completa=False):
    """Escribe el .tex y sus .dat. Devuelve (ruta o None, avisos).

    Con completa=True los .dat llevan todos los puntos, para que la gráfica se pueda editar a gusto,
    salvo en curvas tan largas que LaTeX no podría con ellas."""
    avisos, nombre, cuerpo = [], seguro(g["nombre"]), []
    if g["es3d"]:
        return None, ["es una gráfica 3D, no se convierte"]
    esc = ANCHO / (g["ancho"] or 6600)
    # 1) qué curvas se pueden dibujar, y con qué estilo
    curvas = {}
    for nc, capa in enumerate(g["capas"], 1):
        for k, cu in enumerate(capa["curvas"], 1):
            if cu["oculta"]:
                continue
            libro = re.sub(r"^[A-Z]_", "", cu["datos"])
            x, y, t = columnas.get((libro, cu["x"])), columnas.get((libro, cu["y"])), cu["tipo"]
            if t not in (LINEA, PUNTOS, AMBOS, COLUMNA, AREA, BARRA, HISTOGRAMA) or not y or not (x or t == HISTOGRAMA):
                avisos.append(f"curva {k} de la capa {nc} omitida (tipo {t}, {libro or '?'} {cu['x']}/{cu['y']})")
                continue
            c = color(cu["color_simbolo"] if t == PUNTOS else cu["color"], k - 1)
            marca = f"mark={MARCAS.get(cu['simbolo'], '*')}, mark size={(cu['tam'] or 6) / 4:g}pt"
            trazo = f"{LINEAS[cu['estilo']] if cu['estilo'] < 8 else 'solid'}, line width={max(cu['grosor'] or .5, .5) / 2:g}pt"
            est = {LINEA: f"{trazo}, no marks", PUNTOS: f"only marks, {marca}", AMBOS: f"{trazo}, {marca}",
                   AREA: f"{trazo}, no marks, fill={c}, fill opacity=0.4"}.get(t, f"no marks, fill={c}, fill opacity=0.5")
            curvas[nc, k] = {"x": x, "y": y, "t": t, "est": f"color={c}, {est}"}
    if not curvas:
        return None, avisos or ["no tiene curvas"]
    vistos = []
    for nc, capa in enumerate(g["capas"], 1):
        mias = {k: c for (n, k), c in curvas.items() if n == nc}
        l, t, r, b = capa["rect"]
        if r <= l or b <= t:
            l, t, r, b = 1181, 592, 5682, 4253
        encima = any(abs(l - v[0]) + abs(t - v[1]) + abs(r - v[2]) + abs(b - v[3]) < 40 for v in vistos)
        vistos.append((l, t, r, b))
        if not mias:
            continue
        prim = next(iter(mias.values()))
        girada = prim["t"] == BARRA  # en las barras horizontales Origin intercambia los ejes
        # 2) datos y curvas
        plots, barras = [], [k for k, c in mias.items() if c["t"] in (COLUMNA, BARRA)]
        for k, c in mias.items():
            y, est = c["y"]["datos"], c["est"]
            if c["t"] == HISTOGRAMA:
                if not any(map(es_num, y)):
                    avisos.append(f"histograma sin datos numéricos en la capa {nc}")
                    continue
                pares, w = histograma(y, capa)
                est = f"ybar, bar width={w!r}, {est}"
            else:
                pares = list(zip(c["x"]["datos"], y))
                if k in barras:
                    xs = sorted({a for a, _ in pares if es_num(a)})
                    w = .8 * min((q - p for p, q in zip(xs, xs[1:])), default=1) / len(barras)
                    d = (barras.index(k) - (len(barras) - 1) / 2) * w
                    pares = [(a + d, v) if es_num(a) else (a, v) for a, v in pares]
                    est = f"{'xbar' if girada else 'ybar'}, bar width={w!r}, {est}"
            if c["t"] in (LINEA, PUNTOS, AMBOS, AREA) and (not completa or len(pares) > LIMITE):
                ejes = [(capa[e]["min"], capa[e]["max"], capa[e]["escala"] in (1, 7, 8)) for e in "xy"]
                antes = len(pares)
                pares, error = aligerar(pares, ejes, ((r - l) * esc * 28.45, (b - t) * esc * 28.45), c["t"] in (LINEA, AREA))
                if antes > LIMITE:
                    nota = f"  % {antes} puntos en Origin, aquí van los {len(pares)} que cambian el dibujo. Los demás están en los datos.\n"
                    if error > .24:
                        avisos.append(f"la curva {k} tiene {antes} puntos y se simplificó, con diferencias de hasta {error:.1f} pt")
                else:
                    nota = ""
            else:
                nota = ""
            dat = f"{nombre if completa else 'curva'}_{nc}_{k}.dat"
            with (dir_ / dat).open("w") as f:
                f.write("x y\n" + "".join(f"{(v, a)[not girada]!r} {(a, v)[not girada]!r}\n" if es_num(a) and es_num(v) else "nan nan\n" for a, v in pares))
            plots.append(nota + f"  \\addplot[{est}, forget plot] table {{{dat}}}{chr(92) + 'closedcycle' if c['t'] == AREA else ''};\n")
        if capa["cascada"] or parece_apilada(capa, mias):
            avisos.append("parece que en Origin las curvas van apiladas con un desfase, aquí salen con sus valores reales")
        # 3) ejes
        def auto(m):
            col = prim[m[1].lower()] or prim["y"]
            return "\0" + m[1].lower() + "\0" if col else ""
        ops = [f"at={{({l * esc:.3f}cm,{-b * esc:.3f}cm)}}, anchor=south west, scale only axis, width={(r - l) * esc:.3f}cm, height={(b - t) * esc:.3f}cm"]
        for e in "xy":
            a, dest = capa[e], ({"x": "y", "y": "x"}[e] if girada else e)
            if a["escala"] in (1, 7, 8):
                ops.append(f"{dest}mode=log")
            elif a["escala"]:
                avisos.append(f"la escala del eje {e} (tipo {a['escala']}) sale lineal")
            tit = texto(re.sub(r"%\(\?([XY])\)", auto, a["titulo"].replace("\r", "").replace("\n", " ")), True)
            for q in "xy":
                tit = tit.replace(f"\0{q}\0", titulo(prim[q] or prim["y"], True))
            ops.append(f"{dest}label={{{tit}}}")
            if None not in (a["min"], a["max"]) and a["min"] != a["max"]:
                ops.append(f"{dest}min={min(a['min'], a['max'])!r}, {dest}max={max(a['min'], a['max'])!r}" + (f", {dest} dir=reverse" if a["min"] > a["max"] else ""))
        if encima:
            ops.append("axis y line*=right, axis x line=none")
        elif any(v == h["rect"] for h in g["capas"][nc:] for v in [capa["rect"]]):
            ops.append("axis y line*=left")
        # 4) leyenda: \l(2) es la curva 2 de esta capa y \l(2.1) la curva 1 de la capa 2
        ley = []
        for clave, tx in re.findall(r"\\l\(([\d.]+)[^)]*\)([^\r\n]*)", capa["leyenda"]):
            def cual(q):
                p = [int(v) for v in q.split(".") if v]
                return curvas.get((nc, p[0]) if len(p) == 1 else tuple(p[:2]))
            c = cual(clave)
            if not c:
                continue
            tx = re.sub(r"^\s*\\b\((.*)\)\s*$", r"\1", tx).strip()
            trozos = re.split(r"%\(([\d.]+)[^)]*\)", tx)
            tx = "".join(texto(p, True) if i % 2 == 0 else titulo((cual(p) or c)["y"], True) for i, p in enumerate(trozos))
            forma = "area legend, " if c["t"] in (COLUMNA, BARRA, AREA, HISTOGRAMA) else ""
            ley.append(f"  \\addlegendimage{{{forma}{c['est']}}}\n  \\addlegendentry{{{tx}}}\n")
        if ley:
            ll, lt, lr, lb = capa["rect_leyenda"]
            ops.append("legend cell align=left, legend style={font=\\small, " + (
                f"at={{({(ll - l) / (r - l):.3f},{(b - lt) / (b - t):.3f})}}, anchor=north west" if lr > ll else "at={(0.03,0.97)}, anchor=north west") + "}")
        cuerpo.append("\\begin{axis}[\n  unbounded coords=jump, scaled ticks=false,\n  tick label style={/pgf/number format/fixed, /pgf/number format/precision=4},\n  "
                      + ",\n  ".join(ops) + ",\n]\n" + "".join(ley + plots) + "\\end{axis}\n")
        for tx in capa["textos"]:
            lineas = [texto(q, True) for q in tx["texto"].replace("\r", "").split("\n") if q.strip()]
            if lineas:
                pt = min(max(tx["tam"] * ANCHO / 27.94, 6), 16)
                cuerpo.append(f"\\node[anchor=north west, inner sep=0pt, align=left, color={color(tx['color'], 0)}, rotate={tx['giro'] % 360}, font=\\fontsize{{{pt:.1f}}}{{{pt * 1.2:.1f}}}\\selectfont]"
                              f" at ({tx['rect'][0] * esc:.3f}cm,{-tx['rect'][1] * esc:.3f}cm) {{{(chr(92) * 2).join(lineas)}}};\n")
    tex = dir_ / f"{nombre}.tex"
    tex.write_text(PREAMBULO + "\\begin{document}\n\\begin{tikzpicture}\n" + "".join(cuerpo) + "\\end{tikzpicture}\n\\end{document}\n", encoding="utf-8")
    return tex, avisos


PREAMBULO = "\\documentclass[border=4pt]{standalone}\n\\usepackage[T1]{fontenc}\n\\usepackage{lmodern, amsmath}\n\\usepackage{pgfplots}\n\\pgfplotsset{compat=1.18}\n"
CANDADO = threading.Lock()


def precompilado():
    """Ruta (sin extensión) del preámbulo ya cargado, o None. Ahorra leer PGFPlots en cada gráfica."""
    if (TEX_PROPIO / "pre.fmt").exists():
        return TEX_PROPIO / "pre"
    tex = shutil.which("pdflatex")
    if not tex:
        return None
    real = Path(tex).resolve()
    clave = hashlib.sha1(f"{PREAMBULO}{real}{real.stat().st_mtime}".encode()).hexdigest()[:12]
    cache = Path(os.environ.get("LOCALAPPDATA" if WINDOWS else "XDG_CACHE_HOME") or Path.home() / ".cache") / "convertidor-origin"
    fmt = cache / f"pre-{clave}.fmt"
    with CANDADO:
        try:
            if fmt.exists() and time.time() - fmt.stat().st_mtime < 30 * 86400:
                return fmt.with_suffix("")
            cache.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=cache) as t:
                (Path(t) / "pre.tex").write_text(PREAMBULO + "\\dump\n", encoding="utf-8")
                correr([tex, "-ini", "-interaction=batchmode", "-jobname=pre", "&pdflatex", "pre.tex"], cwd=t, timeout=60)
                for viejo in cache.glob("pre-*.fmt"):
                    viejo.unlink(missing_ok=True)
                os.replace(Path(t) / "pre.fmt", fmt)
            return fmt.with_suffix("")
        except (OSError, subprocess.SubprocessError):
            return None  # se compila de la forma normal


RUTA_RARA = "la carpeta del programa tiene letras que LaTeX no acepta en este Windows, muévela a otra, por ejemplo C:\\convertidor"


def ruta_apta(ruta):
    """El pdfTeX de Windows solo abre si su propia ruta cabe en el alfabeto configurado en la PC."""
    try:
        str(ruta).encode("mbcs" if WINDOWS else "utf-8")
        return True
    except UnicodeEncodeError:
        return False


def compilar(tex):
    """Compila el .tex en su carpeta. Devuelve (ruta del PDF o None, salida de LaTeX)."""
    programa = herramienta("pdftex" if TEX_PROPIO.exists() else "pdflatex")
    pdf, orden = tex.with_name("grafica.pdf"), [programa, "-interaction=nonstopmode", "-halt-on-error", "-jobname=grafica"]
    if not programa:
        return None, "No está instalado pdflatex, hace falta TeX Live con PGFPlots para las gráficas.".encode()
    if TEX_PROPIO.exists() and not ruta_apta(TEX_PROPIO):
        return None, RUTA_RARA.encode()
    entorno = {**os.environ, "extra_mem_top": "8000000", "extra_mem_bot": "8000000"}
    pre = precompilado()
    if pre:
        corto = tex.with_name("grafica-pre.tex")
        corto.write_text(tex.read_text(encoding="utf-8").removeprefix(PREAMBULO), encoding="utf-8")
        formato = pre
        if WINDOWS:  # con un nombre relativo no importa qué letras tenga la ruta
            formato = "pre"
            shutil.copy(pre.with_suffix(".fmt"), tex.parent / "pre.fmt")
        r = correr([*orden, f"-fmt={formato}", corto.name], cwd=tex.parent, env=entorno)
        corto.unlink()
        if r.returncode == 0 and pdf.exists():
            return pdf, r.stdout
        if TEX_PROPIO.exists():
            return None, r.stdout  # el LaTeX mínimo solo trabaja con el preámbulo precompilado
    r = correr([*orden, tex.name], cwd=tex.parent, env=entorno)
    return (pdf if r.returncode == 0 and pdf.exists() else None), r.stdout


def hacer_grafica(g, destino, columnas, formatos, ppp):
    """Escribe la gráfica en los formatos pedidos. Devuelve (formatos hechos, avisos)."""
    with tempfile.TemporaryDirectory() as tmp:
        ligera, completa = Path(tmp) / "ligera", Path(tmp) / "completa"
        ligera.mkdir()
        completa.mkdir()
        tex, avisos = dibujar(g, ligera, columnas)
        if not tex:
            return [], avisos
        hechos = []
        if "tex" in formatos:
            dibujar(g, completa, columnas, True)
            for f in completa.iterdir():
                shutil.copy(f, destino)
            hechos.append("tex")
        if formatos & {"pdf", "png", "svg"}:
            pdf, salida = compilar(tex)
            if not pdf:
                log = destino / f"{tex.stem}.log"
                log.write_bytes(salida)
                avisos.append(RUTA_RARA if salida == RUTA_RARA.encode() else f"LaTeX falló, el detalle está en {log.name}")
            else:
                if "pdf" in formatos:
                    shutil.copy(pdf, destino / f"{tex.stem}.pdf")
                    hechos.append("pdf")
                cairo = herramienta("pdftocairo")
                for f, opciones, sale in (("png", ["-png", "-singlefile", "-r", str(ppp)], "grafica"), ("svg", ["-svg"], "grafica.svg")):
                    if f not in formatos:
                        continue
                    if not cairo:
                        avisos.append(f"falta pdftocairo, de Poppler, para hacer el {f}")
                        continue
                    correr([cairo, *opciones, pdf.name, sale], cwd=ligera, check=True)
                    shutil.copy(ligera / f"grafica.{f}", destino / f"{tex.stem}.{f}")
                    hechos.append(f)
        return hechos, avisos


# ---------- principal ----------
DE_DATOS = {"xlsx": "Excel, una pestaña por hoja", "csv": "texto separado por comas", "txt": "texto con las columnas alineadas, para leerlo",
            "tsv": "texto separado por tabuladores, para otros programas",
            "dat": "columnas separadas por espacios, para gnuplot, PGFPlots o C", "json": "todo el proyecto, para programar"}
DE_GRAFICAS = {"pdf": "gráficas en PDF", "png": "gráficas como imagen", "svg": "gráficas vectoriales para web o Inkscape", "tex": "gráficas en PGFPlots, editables"}
FORMATOS = DE_DATOS | DE_GRAFICAS
NORMALES = ["xlsx", "csv", "pdf", "tex"]


def cargar(ruta, codificacion):
    """Devuelve (proyecto, tablas, columnas). Cada tabla: nombre, claves para elegirla y sus columnas."""
    d = leer(ruta, codificacion)
    tablas, columnas = [], {}
    for b in d["libros"]:
        for i, h in enumerate(b["hojas"]):
            for c in h["columnas"]:
                preparar(c)
                columnas.setdefault((b["nombre"], c["nombre"]), c)
                columnas[f"{b['nombre']}@{i + 1}", c["nombre"]] = c
            et = b["etiqueta"].strip()
            nombre = " ".join(" ".join(p for p in (b["nombre"], et if et != b["nombre"] else "", h["nombre"]) if p).split())
            tablas.append({"nombre": nombre, "claves": {b["nombre"].lower(), et.lower(), h["nombre"].lower(), nombre.lower()} - {""}, "cols": h["columnas"]})
    for m in d["matrices"]:
        n = m["cols"] or 1
        filas = [m["datos"][i:i + n] for i in range(0, len(m["datos"]), n)]
        nombre = f"{m['nombre']} {m['hoja']}".strip()
        tablas.append({"nombre": nombre, "claves": {m["nombre"].lower(), nombre.lower()}, "cols": None, "matriz": [list(c) for c in zip(*filas)]})
    return d, tablas, columnas


def elegir(todos, pedidos, claves, que):
    if not pedidos:
        return todos
    pedidos = [p.strip().lower() for p in pedidos.split(",") if p.strip()]
    for p in pedidos:
        if not any(p in claves(t) for t in todos):
            raise ValueError(f"no existe {que} «{p}», usa --lista para ver lo que hay")
    return [t for t in todos if claves(t) & set(pedidos)]


def mostrar(ruta, d, tablas):
    print(f"{ruta.name} ({version(d)})")
    for t in tablas:
        if t["cols"] is None:
            print(f"  matriz {t['nombre']}: {len(t['matriz'][0]) if t['matriz'] else 0} × {len(t['matriz'])}")
        else:
            print(f"  hoja {t['nombre']}: {max((len(c['datos']) for c in t['cols']), default=0)} filas")
            for c in t["cols"]:
                print(f"    {c['nombre']}: {titulo(c)}" + (f"   = {c['formula']}" if c["formula"] else ""))
    for g in d["graficas"]:
        print(f"  gráfica {g['nombre']}")
    for n in d["notas"]:
        print(f"  nota {n['nombre']}")


def preguntar(a):
    print("¿A qué formatos lo convierto?")
    nombres = list(FORMATOS)
    for i, f in enumerate(nombres, 1):
        print(f"  {i}. {f:5} {FORMATOS[f]}{'  *' if f in NORMALES else ''}")
    while True:
        r = input("Números o nombres separados por comas, «todo», o Enter para los marcados con *: ").strip().lower()
        r = ",".join(nombres[int(p) - 1] if p.isdigit() and 0 < int(p) <= len(nombres) else p for p in re.split(r"[,\s]+", r) if p)
        try:
            a.formatos = leer_formatos(r) if r else set(NORMALES)
            break
        except argparse.ArgumentTypeError as e:
            print(e)


def leer_formatos(s):
    f = {p.strip().lower().lstrip(".") for p in s.split(",") if p.strip()}
    if f & {"todo", "todos"}:
        return set(FORMATOS)
    if mal := f - set(FORMATOS):
        raise argparse.ArgumentTypeError(f"formato desconocido: {', '.join(sorted(mal))}. Hay: {', '.join(FORMATOS)}, todo")
    return f


def carpeta_nueva(raiz, nombre):
    """Nunca se escribe encima de una conversión anterior."""
    base, i = raiz / f"{nombre}_convertido", 2
    while base.exists():
        base, i = raiz / f"{nombre}_convertido_{i}", i + 1
    return base


def tabla_final(t):
    """(encabezado de Excel, columnas de datos, títulos de una línea) de una hoja o matriz."""
    cols = t["cols"]
    if cols is None:
        return [], t["matriz"], []
    enc = [[c["nombre"] for c in cols], [c["largo"] for c in cols], [c["unidad"] for c in cols], [c["formula"] for c in cols]]
    tit = [titulo(c) for c in cols]
    tit = [f"{n} [{c['nombre']}]" if tit.count(n) > 1 else n for n, c in zip(tit, cols)]
    return enc, [c["datos"] for c in cols], tit


def texto_notas(d):
    notas = [f"== {n['nombre']} ==\n{n['texto']}\n" for n in d["notas"]]
    notas += [f"== Función {f['nombre']} ==\ny = {f['formula']}, de {f['desde']} a {f['hasta']}\n" for f in d["funciones"]]
    if d["registro"].strip("\x00\r\n "):
        notas.append("== Registro de resultados ==\n" + d["registro"])
    return "\n".join(notas).replace("\r", "").replace("\x00", "")


def exportar(d, tablas, graficas, columnas, base, nombre, formatos, coma=False, ppp=300, notas=True, avisar=print, dibujadas=None):
    """Escribe en la carpeta base todo lo elegido. avisar recibe una línea por cada paso.

    dibujadas: gráficas que ya se hicieron con los mismos ajustes, {id(gráfica): (carpeta, avisos)}, para solo copiarlas."""
    base.mkdir(parents=True, exist_ok=True)
    usados, hojas = set(), []
    for t in tablas:
        nom, k = seguro(t["nombre"]), 2
        while nom.lower() in usados:
            nom, k = f"{seguro(t['nombre'])}_{k}", k + 1
        usados.add(nom.lower())
        enc, datos, tit = tabla_final(t)
        if any(c["valor"] in (2, 3, 4, 5) for c in t["cols"] or []):
            avisar(f"  aviso: {t['nombre']} tiene fechas u horas, salen como el número interno de Origin")
        hojas.append((t["nombre"], enc, datos))
        for f, sep in (("csv", ";" if coma else ","), ("tsv", "\t")):
            if f in formatos:
                (base / f).mkdir(exist_ok=True)
                escribir_texto(base / f / f"{nom}.{f}", tit, datos, sep, coma)
        if "txt" in formatos:
            (base / "txt").mkdir(exist_ok=True)
            escribir_alineado(base / "txt" / f"{nom}.txt", tit, datos, coma)
        if "dat" in formatos:
            (base / "dat").mkdir(exist_ok=True)
            with (base / "dat" / f"{nom}.dat").open("w", encoding="utf-8") as h:
                h.write("".join(f"# {i}: {n}\n" for i, n in enumerate(tit, 1)))
                for fila in zip_longest(*datos):
                    h.write(" ".join("nan" if v in (None, "") else repr(v) if es_num(v) else '"' + v.replace('"', "'") + '"' for v in fila) + "\n")
    if hojas and "xlsx" in formatos:
        for n, enc, datos in hojas:
            if len(enc) + max(map(len, datos), default=0) > FILAS_EXCEL:
                avisar(f"  aviso: {n} no cabe completa en Excel ({FILAS_EXCEL} filas), usa csv para tenerla toda")
        escribir_xlsx(base / f"{nombre}.xlsx", hojas)
    if "json" in formatos:
        (base / f"{nombre}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    if tablas:
        avisar(f"  {len(tablas)} hojas: {', '.join(f for f in DE_DATOS if f in formatos) or 'ningún formato de datos elegido'}")
    if notas and (tx := texto_notas(d)):
        (base / "notas.txt").write_text(tx, encoding="utf-8")
        avisar("  notas.txt")
    if graficas and formatos & set(DE_GRAFICAS):
        dg = base / "graficas"
        dg.mkdir(exist_ok=True)

        def una(g):
            if id(g) not in (dibujadas or {}):
                return hacer_grafica(g, dg, columnas, formatos, ppp)
            sitio, avisos = dibujadas[id(g)]
            hechos = []
            for f in DE_GRAFICAS:
                if f in formatos and (sitio / f"{seguro(g['nombre'])}.{f}").exists():
                    for p in sitio.iterdir():
                        if p.suffix == f".{f}" or (f == "tex" and p.suffix == ".dat"):
                            shutil.copy(p, dg)
                    hechos.append(f)
            return hechos, avisos
        with ThreadPoolExecutor(min(8, os.cpu_count() or 2)) as ex:
            for g, (hechos, avisos) in zip(graficas, ex.map(una, graficas)):
                avisar(f"  {g['nombre']}: {', '.join(hechos) or 'no convertida'}" + "".join(f"\n    aviso: {a}" for a in avisos))
        if not any(dg.iterdir()):
            dg.rmdir()


def convertir(ruta, a):
    d, tablas, columnas = cargar(ruta, a.codificacion)
    if a.lista:
        return mostrar(ruta, d, tablas)
    solo_g, solo_h = a.graficas and not a.hojas, a.hojas and not a.graficas
    tablas = [] if solo_g else elegir(tablas, a.hojas, lambda t: t["claves"], "la hoja")
    graficas = [] if solo_h else elegir(d["graficas"], a.graficas, lambda g: {g["nombre"].lower()}, "la gráfica")
    letras = {p.strip().lower() for p in (a.columnas or "").split(",") if p.strip()}
    if letras:
        for t in tablas:
            if t["cols"] is not None:
                t["cols"] = [c for c in t["cols"] if {c["nombre"].lower(), c["largo"].lower()} & letras]
        tablas = [t for t in tablas if t["cols"]]
        if not tablas:
            raise ValueError("ninguna hoja tiene esas columnas")
    base = carpeta_nueva(a.salida or ruta.parent, ruta.stem)
    print(f"{ruta.name} ({version(d)}) → {base}")
    for x in d.get("avisos", ()):
        print(f"  aviso: {x}")
    exportar(d, tablas, graficas, columnas, base, ruta.stem, a.formatos, a.coma, a.ppp, not (a.hojas or a.graficas), print)


def main():
    p = argparse.ArgumentParser(description="Convierte archivos .opj y .opju de Origin. Sin argumentos abre la ventana, y sin -f pregunta a qué formatos.",
                                formatter_class=argparse.RawDescriptionHelpFormatter, add_help=False,
                                epilog="formatos:\n" + "\n".join(f"  {k:5} {v}" for k, v in FORMATOS.items()) +
                                "\n\nejemplos:\n  convertir-opj datos.opj -f xlsx\n  convertir-opj datos.opj -f csv --hojas Book1,Book3 --columnas A,F\n  convertir-opj datos.opj -f png,svg --graficas Graph1\n  convertir-opj *.opj -f todo -o ~/salida")
    p.add_argument("archivos", nargs="*", type=Path, metavar="archivo.opj")
    p.add_argument("-h", "--help", "--ayuda", action="help", help="muestra esta ayuda")
    p.add_argument("--version", action="version", version=f"convertir-opj {VERSION}")
    p.add_argument("-g", "--ventana", action="store_true", help="abre el archivo en la ventana")
    p.add_argument("-f", "--formatos", type=leer_formatos, metavar="LISTA", help="formatos separados por comas, o «todo»")
    p.add_argument("-l", "--lista", action="store_true", help="solo muestra lo que contiene el archivo")
    p.add_argument("-o", "--salida", type=Path, metavar="CARPETA", help="dónde dejar el resultado (normalmente, junto al archivo)")
    p.add_argument("--hojas", metavar="LISTA", help="solo estas hojas, por nombre o etiqueta")
    p.add_argument("--columnas", metavar="LISTA", help="solo estas columnas, por letra o nombre")
    p.add_argument("--graficas", metavar="LISTA", help="solo estas gráficas")
    p.add_argument("--coma", action="store_true", help="coma decimal en csv, txt y tsv, y punto y coma como separador del csv")
    p.add_argument("--ppp", type=int, default=300, help="resolución de los PNG (300)")
    p.add_argument("--codificacion", default="cp1252", help="de los textos viejos de Windows (cp1252, cp1251 para cirílico...)")
    for salida in (sys.stdout, sys.stderr):
        if WINDOWS and salida:
            salida.reconfigure(encoding="utf-8", errors="replace")
    a = p.parse_args()
    if not LECTOR.exists():
        sys.exit(f"Falta compilar el lector: cd {AQUI} && cmake -B build && cmake --build build --target leer_opj")
    if a.ventana or not a.archivos:
        try:
            from ventana import abrir
        except ImportError as e:
            sys.exit(f"La ventana necesita PySide6 ({e}). El comando funciona sin él, mira convertir-opj --ayuda")
        sys.exit(abrir(a.archivos))
    if not a.formatos and not a.lista:
        if sys.stdin.isatty():
            try:
                preguntar(a)
            except (EOFError, KeyboardInterrupt):
                sys.exit("\nCancelado")
        else:
            a.formatos = set(NORMALES)
    mal = 0
    for r in a.archivos:
        try:
            convertir(r, a)
        except (OSError, ValueError, LookupError, subprocess.CalledProcessError) as e:
            print(f"{r}: {e}", file=sys.stderr)
            mal = 1
    sys.exit(mal)

