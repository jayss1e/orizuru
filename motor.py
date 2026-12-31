# SPDX-License-Identifier: GPL-3.0-or-later
"""Convierte proyectos de Origin (.opj y .opju) a Excel, CSV, JSON y gráficas en PDF, PNG, SVG o PGFPlots."""
import argparse, ast, bisect, csv, datetime, hashlib, json, math, os, re, shutil, subprocess, sys, tempfile, threading, time, zipfile
from concurrent.futures import ThreadPoolExecutor
from itertools import islice, zip_longest
from pathlib import Path
from xml.sax.saxutils import escape

import ejes as lugares
import idioma
import leer_opju
import mapa
from idioma import di

VERSION = "0.4.0"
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
       "·": r"$\cdot$", "□": r"{\fboxsep=0pt\fbox{\rule{0pt}{1.1ex}\rule{1.1ex}{0pt}}}", "×": r"$\times$", "µ": r"$\mu$", "Å": r"\AA{}"}
TEX |= {u: f"$\\{t}$" for u, t in GRIEGAS.values()}
TEX |= {"▲": r"$\triangle$", "△": r"$\triangle$", "∆": r"$\Delta$", "Ω": r"$\Omega$", "−": "$-$", "≤": r"$\leq$", "≥": r"$\geq$", "≈": r"$\approx$",
        "∞": r"$\infty$", "→": r"$\to$", "←": r"$\leftarrow$", "⋅": r"$\cdot$", "∙": r"$\cdot$", "•": r"$\bullet$", "∂": r"$\partial$", "′": "$'$", "″": "$''$",
        "⟂": r"$\perp$", "⊥": r"$\perp$", "\u212b": r"\AA{}", "∥": r"$\parallel$", "Å": r"\AA{}", "℃": r"$^\circ$C", "‰": r"\textperthousand{}", "≠": r"$\neq$", "≡": r"$\equiv$", "∼": r"$\sim$", "↑": r"$\uparrow$", "↓": r"$\downarrow$", "↔": r"$\leftrightarrow$",
        "⇌": r"$\rightleftharpoons$", "∑": r"$\sum$", "∫": r"$\int$", "∇": r"$\nabla$", "⟨": r"$\langle$", "⟩": r"$\rangle$", "〈": r"$\langle$", "〉": r"$\rangle$", "★": r"$\star$", "●": r"$\bullet$", "○": r"$\circ$", "\u2009": r"\,", "\u202f": r"\,", "\u2002": " ", "\u2003": " ",
        "‐": "-", "‑": "-", "‒": "–", "―": "—", "ⅰ": "i", "ⅱ": "ii", "ⅲ": "iii", "ⅳ": "iv", "Ⅰ": "I", "Ⅱ": "II", "Ⅲ": "III", "Ⅳ": "IV", "Ⅴ": "V", "\u200b": "", "\ufeff": "",
        "ϕ": r"$\phi$", "ℏ": r"$\hbar$", "∝": r"$\propto$", "√": r"$\surd$", "\xa0": "~"}
TEX |= {chr(0x2080 + n): f"$_{n}$" for n in range(10)} | {chr(0x2070 + n): f"$^{n}$" for n in (0, *range(4, 10))} | {"⁻": "$^-$", "⁺": "$^+$", "₋": "$_-$", "₊": "$_+$"}


def en_tex(c):
    """Un signo que LaTeX no conoce sale como ? en lugar de echar a perder toda la gráfica."""
    if c in TEX:
        return TEX[c]
    n = ord(c)
    if 0xFF01 <= n <= 0xFF5E:  # letras y signos anchos, como los paréntesis del chino
        return en_tex(chr(n - 0xFEE0))
    if 0x400 <= n < 0x460:
        return f"\\cirilico{{{c}}}"
    if 0xAC00 <= n < 0xD7A4:
        return f"\\oriental{{mj}}{{{c}}}"
    if 0x3000 <= n < 0x3100 or 0x4E00 <= n < 0xA000:
        return f"\\oriental{{gbsn}}{{{c}}}"
    return c if n < 0x180 or c in "–—‘’“”„…€™" else "?"


ALFABETOS = {"\\cirilico{": r"\usepackage[T2A,T1]{fontenc}\newcommand\cirilico[1]{{\fontencoding{T2A}\fontfamily{cmr}\selectfont #1}}" + "\n",
             "\\oriental{": r"\usepackage{CJKutf8}\newcommand\oriental[2]{\begin{CJK*}{UTF8}{#1}#2\end{CJK*}}" + "\n"}


def sin_alfabetos(tex):
    """El mismo .tex con ? en lugar de las letras que este LaTeX no tiene, o None si no trae de esas."""
    s = tex.read_text(encoding="utf-8")
    if not any(k in s for k in ALFABETOS):
        return None
    for v in ALFABETOS.values():
        s = s.replace(v, "")
    tex.write_text(re.sub(r"\\(?:cirilico|oriental\{\w+\})\{.\}", "?", s), encoding="utf-8")
    return tex


# la fuente Symbol guardada con códigos propios de Windows, U+F020 a U+F0FF
SIMBOLOS = {0xF000 + k: v for k, v in {0x2D: "−", 0xA3: "≤", 0xA5: "∞", 0xAC: "←", 0xAD: "↑", 0xAE: "→", 0xAF: "↓", 0xB0: "°", 0xB1: "±", 0xB2: "″", 0xB3: "≥", 0xB4: "×", 0xB5: "∝",
                                      0xB6: "∂", 0xB7: "•", 0xB9: "≠", 0xBA: "≡", 0xBB: "≈", 0xD1: "∇", 0xD6: "√", 0xD7: "⋅", 0xE5: "∑", 0xF2: "∫"}.items()}
SIMBOLOS |= {0xF000 + n: GRIEGAS[chr(n)][0] if chr(n) in GRIEGAS else chr(n) for n in range(0x20, 0x7F) if n != 0x2D}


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
    s = re.sub(r"[\x03-\x08\x0b\x0c\x0e-\x1f]", "", s).translate(SIMBOLOS).replace("\x7f", "□")  # en la fuente Symbol es el cuadrado de Ω/□
    while i < len(s):
        m = re.match(r"\\\(([ax]?)([0-9A-Fa-f]+)\)", s[i:])
        if m and (m[1] == "x" or m[2].isdigit()):
            n = int(m[2], 16 if m[1] == "x" else 10)
            c = chr(n) if m[1] == "x" and 31 < n < 0x110000 else bytes([n & 255]).decode("cp1252", "replace")
            out.append(en_tex(c) if tex else c)
            i += m.end()
            continue
        m = re.match(r"\\l\(\s*O\b([^)]*)\)", s[i:])
        if m:  # una muestra de línea o de símbolo puesta a mano entre el texto
            if tex:
                tinte = re.search(r"(?:Edge|Line)Color:#([0-9A-Fa-f]{6})", m[1])
                muestra = r"\rule[.5ex]{1.8em}{1pt}" if "Style:L" in m[1] else r"$\circ$" if "Interior:Open" in m[1] else r"$\bullet$"
                out.append(f"\\textcolor[HTML]{{{tinte[1].upper()}}}{{{muestra}}}" if tinte else muestra)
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
            out.append(en_tex(c) if tex else c)
        i += 1
    return "".join(out)


# ---------- lectura ----------
OPJU = """es un .opju que este convertidor no entiende ({0}).
  Se puede convertir con Origin Viewer, el visor gratuito de Origin para Windows:
  abre ahí el archivo y usa File > Save Project As > OPJ. Ese .opj ya se puede convertir aquí."""


def version(d):
    return f"Origin {d['version']:g}" if d["version"] else di("Origin 2018 o posterior")


def leer(ruta, codificacion):
    with ruta.open("rb") as f:
        firma = f.read(5)
    if firma == b"CPYUA":
        try:
            return leer_opju.proyecto(ruta.read_bytes())
        except leer_opju.NoEntendido as e:
            raise ValueError(di(OPJU, e)) from None
    if firma[:4] != b"CPYA":
        raise ValueError(di("no parece un proyecto de Origin"))
    try:
        if WINDOWS:  # ahí el lector solo entiende rutas simples, se le da una copia con un nombre sencillo
            with tempfile.TemporaryDirectory() as t:
                shutil.copy(ruta, Path(t) / "proyecto.opj")
                r = correr([LECTOR, "proyecto.opj"], cwd=t, timeout=120)
        else:
            r = correr([LECTOR, ruta.resolve()], timeout=120)
    except subprocess.TimeoutExpired:
        raise ValueError(di("el lector tardó demasiado, el archivo puede estar dañado"))
    if r.returncode:
        raise ValueError(": ".join(map(di, r.stderr.decode(errors="replace").strip().split(": ", 1))) or di("el lector falló con código {0}", r.returncode))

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
        return con_mapas(json.loads(r.stdout.decode("utf-8")))  # lo normal, y evita recorrer todos los datos
    except UnicodeDecodeError:
        return con_mapas(arreglar(json.loads(r.stdout.decode("utf-8", "surrogateescape"))))


def con_mapas(d):
    """Pone en las curvas de un .opj que son mapas sus niveles y sus datos, como los da leer_opju."""
    columnas = {(b["nombre"] if i == 1 else f"{b['nombre']}@{i}", c["nombre"]): c["datos"] for b in d["libros"] for i, h in enumerate(b["hojas"], 1) for c in h["columnas"]}
    leer_opju.completar(d)
    planas = {}
    for m in d["matrices"]:
        planas.setdefault(m["nombre"], m)
    for cu in (cu for g in d["graficas"] for p in g["capas"] for cu in p["curvas"]):
        n, z = cu.pop("niveles", None), cu.pop("z", "")
        if not n or len(n) < 3 or any(q[0] is None for q in n):
            continue
        libro, datos = re.sub(r"^[A-Z]_", "", cu["datos"]), None
        if m := planas.get(libro):
            datos = leer_opju.de_matriz(m)
        elif all(t := [columnas.get((libro, c)) for c in (cu["x"], cu["y"], z)]):
            datos = {"puntos": [q for q in zip(*t) if all(map(es_num, q))]}
        cu["mapa"] = {"niveles": [q[0] for q in n[1:]], "colores": [q[1] for q in n[1:]], "abajo": n[0][1], "hueco": {"tipo": 0, "regular": 0},
                      "lineas": [q[2] for q in n[1:]], "rotulos": [q[3] for q in n[1:]], "color_linea": n[1][4], "grosor": n[1][5], "datos": datos}
    return d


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
    return re.sub(r'[\\/:*?"<>|\[\]\s]+', "_", s).strip("_") or di("sin_nombre")


# ---------- salidas ----------
CERO = 2440587  # el 1 de enero de 1970 a las 00:00 en la cuenta de Origin, que es el día juliano pero empezando a medianoche


class Fecha(float):
    """Una fecha u hora de Origin: vale su número y se escribe como texto."""
    def __new__(cls, v, texto, excel, estilo):
        f = super().__new__(cls, v)
        f.texto, f.excel, f.estilo = texto, excel, estilo
        return f

    def __repr__(self):
        return self.texto
    __str__ = __repr__


def fechar(datos, valor):
    """Los datos de una columna de horas (valor 2) o fechas (valor 3), con cada número vuelto Fecha."""
    nums = [v for v in datos if es_num(v)]
    con_fecha = [v > 1e6 for v in nums]
    if valor not in (2, 3) or not nums or not (all(con_fecha) if valor == 3 or any(con_fecha) else True) or not all(-1e5 < v < 5.3e6 for v in nums):
        return datos
    seg = [v % 1 * 86400 for v in nums]
    fino = any(abs(s - round(s)) > 2e-3 for s in seg)
    solo_dia = valor == 3 and all(v == int(v) for v in nums)

    def una(v):
        ms = round(v * 86400000) if v < 1e6 else round((v - CERO) * 86400000)
        dias, resto = divmod(abs(ms) if v < 1e6 else ms, 86400000)
        s, mil = divmod(resto, 1000)
        cola = f":{s // 60 % 60:02d}:{s % 60:02d}" + (f".{mil:03d}" if fino else "")
        if v < 1e6:  # hora o duración, puede pasar de 24
            return Fecha(v, f"{'-' if ms < 0 else ''}{dias * 24 + s // 3600:02d}{cola}", v if v >= 0 else None, 5 if fino else 4)
        try:
            dia = (datetime.date(1970, 1, 1) + datetime.timedelta(dias)).isoformat()
        except OverflowError:
            return v
        serie = v - CERO + 25569
        return Fecha(v, dia if solo_dia else f"{dia} {s // 3600:02d}{cola}", serie if serie >= 61 else None, 2 if solo_dia else 3)  # Excel cuenta mal antes de marzo de 1900
    return [una(v) if es_num(v) else v for v in datos]


def marcas_fecha(a, b, valor):
    """[(número, rótulo)] para un eje de fechas u horas que va de a a b."""
    a, b = min(a, b), max(a, b)
    if valor == 3 and b - a > 60:
        f = lambda v: datetime.date(1970, 1, 1) + datetime.timedelta(v - CERO)
        meses = next((m for m in (1, 2, 3, 6, 12, 24, 60, 120, 240, 600, 1200) if (b - a) / 30.4 / m <= 8), 6000)
        y, sal = f(a).year // max(1, meses // 12) * max(1, meses // 12), []
        for k in range(0, 12 * (f(b).year - y + 1), meses):
            d = datetime.date(max(1, y + k // 12), k % 12 + 1, 1)
            v = (d - datetime.date(1970, 1, 1)).days + CERO
            if a <= v <= b:
                sal.append((v, str(d.year) if meses >= 12 else d.isoformat()[:7]))
        return sal
    paso = next((p for p in (1 / 86400, 2 / 86400, 5 / 86400, 10 / 86400, 30 / 86400, 1 / 1440, 2 / 1440, 5 / 1440, 10 / 1440, 30 / 1440, 1 / 24, 2 / 24, 3 / 24, 6 / 24, .5, 1, 2, 5, 7, 10, 20, 50, 100) if (b - a) / p <= 7), (b - a) / 5 or 1)
    nums = [k * paso for k in range(math.ceil(a / paso - 1e-6), math.floor(b / paso + 1e-6) + 1)]
    rot = [str(v) for v in fechar(nums, valor)]
    if all(r.endswith(":00") for r in rot):
        rot = [r[:-3] for r in rot]
    return list(zip(nums, rot))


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
        if isinstance(v, Fecha):
            if v.excel is not None:
                return f'<c r="{ref}" s="{v.estilo}"><v>{v.excel!r}</v></c>'
            v = v.texto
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
        z.writestr("xl/styles.xml", X + rf'<styleSheet xmlns="{M}"><numFmts count="4"><numFmt numFmtId="164" formatCode="yyyy\-mm\-dd"/><numFmt numFmtId="165" formatCode="yyyy\-mm\-dd\ hh:mm:ss"/><numFmt numFmtId="166" formatCode="[h]:mm:ss"/><numFmt numFmtId="167" formatCode="[h]:mm:ss.000"/></numFmts><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="6"><xf fontId="0"/><xf fontId="1" applyFont="1"/>' + "".join(f'<xf numFmtId="{n}" fontId="0" applyNumberFormat="1"/>' for n in (164, 165, 166, 167)) + f'</cellXfs></styleSheet>')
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
CAJA = 206
VECTOR = 218
MAPA = -1  # mapas de color, contornos y mapas de calor
COLUMNAS, BARRAS, ERROR_Y, ERROR_X = 213, 216, 231, 233  # las dos primeras van apiladas
ANCHO = 15  # cm que ocupa la página de Origin


RAROS = {1: "forma no reconocida", 206: "diagrama de caja", 101: "gráfica 3D", 103: "superficie 3D", 105: "mapa de calor", 226: "mapa de color o contornos", 243: "mapa de color o contornos"}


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


def tiene_color(c):
    return "rgb" in c or c["tipo"] == 2


def posiciones(x, y, eje):
    """(valores de X, rótulos o None). Si X es texto, o Origin lo trata como categorías, el lugar es el número de fila."""
    lim, n = [v for v in (eje["min"], eje["max"]) if v is not None], max(len(x), len(y))
    nums = [v for v in x if es_num(v)]
    if nums and len(lim) == 2 and sorted(lim) == [.5, len(y) + .5] and any(not .5 < v < len(y) + .5 for v in nums):  # un lugar justo para cada renglón
        nums = []
        x = [f"{v:g}" if es_num(v) else v for v in x]
    if nums and (len(lim) < 2 or any(min(lim) <= v <= max(lim) for v in nums) or not any(min(lim) <= k <= max(lim) for k in range(1, n + 1))):
        return x, None
    return list(range(1, n + 1)), [f"{v:g}" if es_num(v) else v or "" for v in x[:n]] if any(v not in (None, "") for v in x) else None


def nombre_leyenda(col):
    """En la leyenda Origin pone el comentario de la columna, y si no hay, su nombre."""
    c = next((p for p in col["comentario"].replace("\r", "").split("\n") if p.strip()), "")
    return texto(" ".join(c.split()), True) if c else titulo(col, True)


def cuantil(v, p):
    """Como lo calcula Origin: si cae justo entre dos datos, su promedio. v va ordenada."""
    k = len(v) * p
    i = math.ceil(k - 1e-9) - 1
    return (v[i] + v[min(i + 1, len(v) - 1)]) / 2 if abs(k - round(k)) < 1e-9 else v[i]


def dibujar_caja(datos, a, como, cu, trazo, dentro, signo, log):
    """La caja, la barra o el intervalo que resume una columna, en el lugar a del eje X."""
    v = sorted(d for d in datos if es_num(d) and (d > 0 or not log))
    if not v:
        return ""
    media = sum(v) / len(v)
    desv = math.sqrt(sum((d - media) ** 2 for d in v) / (len(v) - 1)) if len(v) > 1 else 0
    q1, q2, q3 = (cuantil(v, p) for p in (.25, .5, .75))
    if como["bigotes"] == 6:
        lejos = como["por"] * (q3 - q1)
        cerca = [d for d in v if q1 - lejos <= d <= q3 + lejos]
        abajo, arriba = min(cerca[0], q1), max(cerca[-1], q3)
    elif como["bigotes"] == 7:
        abajo, arriba = v[0], v[-1]
    elif como["bigotes"] == 2:
        abajo, arriba = q1, q3
    else:  # 4 es la desviación estándar y 11 el error estándar
        lejos = como["por"] * desv / (1 if como["bigotes"] == 4 else math.sqrt(len(v)))
        abajo, arriba = media - lejos, media + lejos
    c1, c3 = q1, q3
    if como["caja"] < 2:  # media y su desviación o su error estándar
        lejos = desv / (1 if como["caja"] else math.sqrt(len(v)))
        c1, c3 = media - lejos, media + lejos
        if log and c1 <= 0:
            c1 = v[0]
    if como["bigotes"] == 0:
        abajo, arriba = c1, c3
    if log:
        abajo = max(abajo, v[0] / 10)
    w = (cu.get("ancho") or 80) / 100 * (.95 if como["barra"] else .65) / 2
    sale = []

    def linea(x0, y0, x1, y1):
        if (x0, y0) != (x1, y1):
            sale.append(f"  \\draw[{trazo}] (axis cs:{x0!r},{y0!r}) -- (axis cs:{x1!r},{y1!r});\n")

    def bloque(y0, y1):
        sale.append(f"  \\draw[{trazo}{f', fill={dentro}' if dentro else ''}] (axis cs:{a - w!r},{y0!r}) rectangle (axis cs:{a + w!r},{y1!r});\n")
    if como.get("solo_media"):  # sin caja, Origin solo pone el signo de la media
        return f"  \\addplot[only marks, mark=*, mark size=2pt, color={signo}, forget plot] coordinates {{({a!r},{media!r})}};\n"
    if como["barra"]:
        bloque(v[0] / 10 if log else 0, media)
        abajo = arriba if arriba <= media else media
    elif como["sin_caja"]:
        linea(a - w, media, a + w, media)
    else:
        bloque(c1, c3)
        linea(a - w, q2, a + w, q2)
    if como["barra"] or como["sin_caja"]:
        linea(a, abajo, a, arriba)
    else:
        linea(a, min(abajo, c1), a, c1)
        linea(a, c3, a, max(arriba, c3))
    for y, sale_ in ((abajo, not como["barra"]), (arriba, True)):
        if sale_ and (como["barra"] or como["sin_caja"] or not c1 <= y <= c3):
            linea(a - w / 2, y, a + w / 2, y)
    pts = [] if como["barra"] else v if como["puntos"] else [d for d in v if not abajo <= d <= arriba] if como["atipicos"] and como["bigotes"] == 6 else []
    if pts:
        sale.append(f"  \\addplot[only marks, mark=*, mark size=1pt, color={signo}, forget plot] coordinates {{{' '.join(f'({a!r},{d!r})' for d in pts)}}};\n")
    return "".join(sale)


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


FUNCIONES = {"sqrt": math.sqrt, "exp": math.exp, "ln": math.log, "log": math.log10, "abs": abs, "sin": math.sin, "cos": math.cos, "tan": math.tan,
             "asin": math.asin, "acos": math.acos, "atan": math.atan, "sinh": math.sinh, "cosh": math.cosh, "tanh": math.tanh}


def evaluar(formula, xs):
    """Los valores de una función de Origin, con None donde no existe. Da [] si usa algo que aquí no se conoce."""
    def cuenta(n, x):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return float(n.value)
        if isinstance(n, ast.Name) and n.id in ("x", "pi"):
            return x if n.id == "x" else math.pi
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v = cuenta(n.operand, x)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp) and type(n.op) in leer_opju.OPERA:
            return leer_opju.OPERA[type(n.op)](cuenta(n.left, x), cuenta(n.right, x))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCIONES and len(n.args) == 1 and not n.keywords:
            return FUNCIONES[n.func.id](cuenta(n.args[0], x))
        raise SyntaxError
    try:
        arbol, sale = ast.parse(formula.lower().replace("^", "**").strip(), mode="eval").body, []
        for x in xs:
            try:
                v = cuenta(arbol, x)
                sale.append(v if isinstance(v, float) and abs(v) < 1e300 else None)
            except (ValueError, ArithmeticError):  # fuera de su dominio
                sale.append(None)
        return sale if any(v is not None for v in sale) else []
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []


def parece_apilada(capa, curvas):
    """En los .opj no se sabe el desfase de cada curva, pero Origin deja el eje mucho más alto que los datos."""
    y0, y1, x0, x1 = capa["y"]["min"], capa["y"]["max"], capa["x"]["min"], capa["x"]["max"]
    if len(curvas) < 3 or capa["y"]["escala"] or None in (y0, y1, x0, x1) or any(c["t"] != LINEA for c in curvas.values()):
        return False
    v = [b for c in curvas.values() for a, b in zip(c["x"]["datos"], c["y"]["datos"]) if es_num(a) and es_num(b) and x0 <= a <= x1]
    return bool(v) and max(v) - min(v) < .3 * abs(y1 - y0)


def acotar(pares, ejes, linea):
    """LaTeX no puede con puntos lejísimos del dibujo. Corta ahí las rectas que salen, sin cambiar lo que se ve."""
    for e in (0, 1):
        a, b, log = ejes[e]
        if log or None in (a, b) or a == b:
            continue
        lo, hi = min(a, b) - 10 * abs(b - a), max(a, b) + 10 * abs(b - a)
        if all(not es_num(p[e]) or lo <= p[e] <= hi for p in pares):
            continue

        def corte(d, f):  # d está dentro y f fuera
            tope = hi if f[e] > hi else lo
            q = [d[0] + (f[0] - d[0]) * (tope - d[e]) / (f[e] - d[e]), d[1] + (f[1] - d[1]) * (tope - d[e]) / (f[e] - d[e])]
            q[e] = tope
            return tuple(q)
        sal, previo = [], None
        for p in pares:
            if not (es_num(p[0]) and es_num(p[1])):
                p, bien = None, False
            else:
                bien = lo <= p[e] <= hi
            if linea and p and previo:
                antes = lo <= previo[e] <= hi
                if bien and not antes:
                    sal.append(corte(p, previo))
                elif antes and not bien:
                    sal.append(corte(previo, p))
                elif not bien and (previo[e] > hi) != (p[e] > hi):  # cruza todo el dibujo de un salto
                    medio = [previo[k] + (p[k] - previo[k]) * (((a + b) / 2 - previo[e]) / (p[e] - previo[e])) for k in (0, 1)]
                    sal += [corte(medio, previo), corte(medio, p)]
            if bien:
                sal.append(p)
            elif sal and sal[-1] != (None, None) and (not linea or not p or not previo or not lo <= previo[e] <= hi):
                sal.append((None, None))
            previo = p
        pares = sal
    return pares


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
        lados = [{(e, v) for e, v in enumerate(zona(p)) if v} for p, _ in t]
        queda, comun, espera = [t[0]], lados[0], None  # comun: lados en que caen todos desde el último que se quedó
        for q, l in zip(t[1:], lados[1:]):
            if not comun & l and espera:  # aquí se rodea una esquina, sin este punto la recta cruzaría el dibujo
                queda.append(espera[0])
                comun, espera = espera[1], None
            if comun & l:
                comun, espera = comun & l, (q, l)
            else:
                queda.append(q)
                comun, espera = l, None
        limpios.append(queda + ([espera[0]] if espera else []))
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


def colores_por_punto(cu, columnas, libro, n):
    """El color de cada renglón si la curva los tiene distintos, o None si no se sabe."""
    q = cu.get("pintas")
    if not q or not q["lista"]:
        return None
    if q["modo"] == "renglon":
        return [color(q["lista"][i % len(q["lista"])], i) for i in range(n)]
    datos = (columnas.get((libro, q["columna"])) or {}).get("datos")
    if not datos:
        return None
    datos = (datos + [None] * n)[:n]
    if q["modo"] == "categoria":
        orden = {v: i for i, v in enumerate(dict.fromkeys(v for v in datos if v not in (None, "")))}
        return [color(q["lista"][orden.get(v, 0) % len(q["lista"])], 0) for v in datos]
    if any(v is None for v in q["niveles"]):
        return None
    return [color(q["abajo"] if not es_num(v) or v < q["niveles"][0] - 1e-9 else q["lista"][bisect.bisect_right(q["niveles"], v + 1e-9) - 1], 0) for v in datos]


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


def tono(c):
    """Los tres números de un color, o None si es transparente."""
    if "rgb" in c:
        return tuple(c["rgb"])
    if c["tipo"] == 2 and c["regular"] < len(COLORES):
        return tuple(int(COLORES[c["regular"]][i:i + 2], 16) for i in (0, 2, 4))


def tikz(t):
    return "{rgb,255:red,%d;green,%d;blue,%d}" % t


def nivel_escrito(v):
    return texto(f"{v:.4g}" if abs(v) < 1e5 else f"{v:.2e}", True)


def dibujar_mapa(m, calor, ejes, caja, ruta):
    """Mapa de color sobre una caja (x, y, ancho, alto) en cm: escribe la imagen en ruta y devuelve el TikZ. ejes: (min, max, logarítmico) de X y de Y."""
    x0, y0, w, h = caja
    ancho, alto = (max(60, min(900, round(c * 60))) for c in (w, h))

    def lugares(eje, n):
        a, b, log = eje
        if log:
            a, b = math.log10(a), math.log10(b)
        v = [a + (b - a) * (i + .5) / n for i in range(n)]
        return [10 ** q for q in v] if log else v
    xs, ys = lugares(ejes[0], ancho), lugares(ejes[1], alto)
    niveles = m["niveles"]
    paleta = [None, tono(m["hueco"]), tono(m["abajo"]), *map(tono, m["colores"])]
    raya = tono(m["color_linea"]) or (0, 0, 0)
    if calor:  # celdas centradas en su lugar
        d = m["datos"]
        paleta.append(raya)

        def celdas(cs, v):
            orden = sorted(range(len(cs)), key=cs.__getitem__)
            c = [cs[i] for i in orden]
            medios = [(p + q) / 2 for p, q in zip(c, c[1:])]
            lados = [c[0] - (medios[0] - c[0] if medios else .5), *medios, c[-1] + (c[-1] - medios[-1] if medios else .5)]
            k = [bisect.bisect_right(lados, q) - 1 for q in v]
            return [orden[q] if 0 <= q < len(c) else -1 for q in k]
        ci, cj = celdas(d["xs"], xs), celdas(d["ys"], ys)
        z = [[d["z"][i][j] if i >= 0 <= j else math.nan for j in cj] for i in ci]
    else:
        z = mapa.valores(m["datos"], xs, ys)
        if not z:
            return ""
    fuera = 0 if not calor and "puntos" in m["datos"] else 1
    indice = [[fuera if v is None else 0 if v != v else 2 + bisect.bisect_right(niveles, v) for v in c] for c in z]
    if calor and any(m["lineas"]) and max(len(m["datos"]["xs"]), len(m["datos"]["ys"])) < 80:
        for i in range(ancho):
            for j in range(alto):
                if indice[i][j] and (i and ci[i] != ci[i - 1] or j and cj[j] != cj[j - 1]):
                    indice[i][j] = len(paleta) - 1
    ruta.write_bytes(mapa.png(ancho, alto, [list(f) for f in zip(*indice)][::-1], paleta))
    sale = [f"\\node[anchor=south west, inner sep=0pt] at ({x0:.3f}cm,{y0:.3f}cm) {{\\includegraphics[width={w:.3f}cm, height={h:.3f}cm]{{{ruta.name}}}}};\n"]
    if calor or not any(m["lineas"]):
        return sale[0]
    paso = max(1, round(max(ancho, alto) / 150))
    z = [c[::paso] for c in z[::paso]]
    kx, ky = w * paso / ancho, h * paso / alto
    for turno, (v, se_ve, rotulo) in enumerate(zip(niveles, m["lineas"], m["rotulos"])):
        if not se_ve:
            continue
        ls = [q for q in mapa.lineas(z, v) if len(q) > 2]
        for q in ls:
            q = [(x0 + (i * paso + .5) / ancho * w, y0 + (j * paso + .5) / alto * h) for i, j in q]
            camino = " -- ".join(f"({a:.3f},{b:.3f})" for a, b in q)
            sale.append(f"\\draw[line join=round, line width={max(m['grosor'] or .5, .4) / 2:g}pt, color={tikz(raya)}] {camino};\n")
        if rotulo and ls:
            q = max(ls, key=len)
            if len(q) * max(kx, ky) > .8:
                i, j = q[int(len(q) * (.15 + turno * .382 % .7))]  # repartidos, para que no queden en fila
                sale.append(f"\\node[inner sep=1pt, font=\\tiny] at ({x0 + i * kx:.3f}cm,{y0 + j * ky:.3f}cm) {{{nivel_escrito(v)}}};\n")
    return "".join(sale)


def dibujar_barra(m, rect, esc):
    """La barra de color, dentro del lugar que ocupa en Origin."""
    l, t, r, b = (v * esc for v in rect)
    n = len(m["niveles"]) - 1
    acostada = r - l > b - t
    largo = max(r - l, b - t)
    margen, grueso = .02 * largo, min(.6, .4 * min(r - l, b - t))
    a, paso, sale = (l if acostada else -b) + margen, (largo - 2 * margen) / n, []
    for i, c in enumerate(m["colores"][:n]):
        if c := tono(c):
            p, q = a + i * paso, a + (i + 1) * paso + (.01 if i < n - 1 else 0)  # se enciman un poco para que no se vean rayas
            sale.append(f"\\fill[color={tikz(c)}] " + (f"({p:.3f},{-t:.3f}) rectangle ({q:.3f},{-t - grueso:.3f});\n" if acostada else f"({l:.3f},{p:.3f}) rectangle ({l + grueso:.3f},{q:.3f});\n"))
    fin = a + n * paso
    sale.append("\\draw[line width=.3pt] " + (f"({a:.3f},{-t:.3f}) rectangle ({fin:.3f},{-t - grueso:.3f});\n" if acostada else f"({l:.3f},{a:.3f}) rectangle ({l + grueso:.3f},{fin:.3f});\n"))
    cada = max(1, math.ceil(n / max(2, min(8, int(largo / (1.1 if acostada else .55))))))
    for i in range(0, n + 1, cada):
        p, v = a + i * paso, nivel_escrito(m["niveles"][i])
        sale.append(f"\\draw[line width=.3pt] ({p:.3f},{-t - grueso:.3f}) -- +(0,-.08) node[below, inner sep=1.5pt, font=\\scriptsize] {{{v}}};\n" if acostada else
                    f"\\draw[line width=.3pt] ({l + grueso:.3f},{p:.3f}) -- +(.08,0) node[right, inner sep=1.5pt, font=\\scriptsize] {{{v}}};\n")
    return "".join(sale)


def son_dobles(error):
    return bool(error) and any(isinstance(v, tuple) for d in error.values() for v in d)


def escribir_pares(ruta, pares, girada, error=None):
    """El .dat de una curva. error: {eje: [valor, o (hacia abajo, hacia arriba)]}."""
    dobles = son_dobles(error)
    lados = [error.get(e, []) for e in "xy"][::-1 if girada else 1] if error else []

    def cola(i):
        q = [d[i] if i < len(d) else 0 for d in lados]
        return "".join(f" {v:.6g}" for p in q for v in (p or (0, 0))) if dobles else "".join(f" {v!r}" for v in q)
    with ruta.open("w") as f:
        f.write("x y" + (" ex- ex+ ey- ey+" if dobles else " ex ey" if error else "") + "\n")
        f.writelines(f"{(v, a)[not girada]!r} {(a, v)[not girada]!r}{cola(i)}\n" if es_num(a) and es_num(v) else "nan nan" + " 0" * (4 if dobles else 2 if error else 0) + "\n" for i, (a, v) in enumerate(pares))


def opciones_error(error):
    return "" if not error else "[x error minus=ex-, x error plus=ex+, y error minus=ey-, y error plus=ey+]" if son_dobles(error) else "[x error=ex, y error=ey]"


def dibujar(g, dir_, columnas, completa=False):
    """Escribe el .tex y sus .dat. Devuelve (ruta o None, avisos).

    Con completa=True los .dat llevan todos los puntos, para que la gráfica se pueda editar a gusto,
    salvo en curvas tan largas que LaTeX no podría con ellas."""
    avisos, nombre, cuerpo = [], seguro(g["nombre"]), []
    if g["es3d"]:
        return None, [di("es una gráfica 3D, no se convierte")]
    esc = ANCHO / (g["ancho"] or 6600)
    for i, capa in enumerate(g["capas"]):  # una capa encima de otra con el mismo eje también lleva su corte
        for e in "xy":
            if "cortes" in capa and not capa["cortes"][e]:
                capa["cortes"][e] = next((h["cortes"][e] for h in g["capas"][:i] if h["cortes"][e] and all(abs(a - b) < 40 for a, b in zip(h["rect"], capa["rect"])) and (h[e]["min"], h[e]["max"]) == (capa[e]["min"], capa[e]["max"])), [])
    # 1) qué curvas se pueden dibujar, y con qué estilo
    curvas = {}
    for nc, capa in enumerate(g["capas"], 1):
        for k, cu in enumerate(capa["curvas"], 1):
            if cu["oculta"]:
                continue
            libro = re.sub(r"^[A-Z]_", "", cu["datos"])
            libro_x = re.sub(r"^[A-Z]_", "", cu["datos_x"]) or libro  # X puede venir de otra hoja
            x, y, t = columnas.get((libro_x, cu["x"])), columnas.get((libro, cu["y"])), cu["tipo"]
            if m := cu.get("mapa"):
                if not m.get("datos") or not (m["datos"].get("puntos") or m["datos"].get("z")):
                    avisos.append(di("el mapa de la capa {0} no se dibuja, no se encontraron sus datos en el archivo", nc))
                    continue
                nada = {"nombre": "", "largo": "", "unidad": "", "largo_crudo": "", "unidad_cruda": "", "comentario": "", "valor": 9, "datos": []}
                curvas[nc, k] = {"x": x or nada, "y": y or nada, "t": MAPA, "est": "color=black", "error": {}, "tinte": "black", "mapa": m, "calor": t == 105}
                continue
            if t in (ERROR_Y, ERROR_X):  # va sobre la curva que dibuja esa columna, y su X es la columna de la curva
                de = [c for (n, _), c in curvas.items() if n == nc and c.get("columna") is x and x]
                if de and y:
                    de[-1]["error"]["yx"[t == ERROR_X]] = y["datos"]
                    if tiene_color(cu["color"]):
                        de[-1]["tinte"] = color(cu["color"], k - 1)
                    continue
            if fu := cu.get("funcion"):
                (ini, paso), n = (cu.get("desfase") or [1, 0, 1, 1])[2:], cu["filas"][1]
                xs = [ini + paso * i for i in range(n)] if 1 < n <= 100000 else []
                ys = evaluar(fu["formula"], xs)
                if not xs or not ys:
                    avisos.append(di("la función {0} no se pudo dibujar: {1}", fu['nombre'], fu['formula']))
                    continue
                x, y = ({"nombre": fu["nombre"], "largo": "", "unidad": "", "largo_crudo": "", "unidad_cruda": "", "comentario": "", "valor": 0, "datos": q} for q in (xs, ys))
            columna = y  # la original, para reconocerla si trae barras de error
            x, y = (q and {**q, "datos": [None if i in tapa else v for i, v in enumerate(q["datos"])]} if (tapa := set((q or {}).get("ocultas", ()))) else q for q in (x, y))
            if y and cu.get("filas") and cu["filas"][0] > cu["filas"][1] >= 0:  # Origin no le dibuja nada
                continue
            if y and cu.get("filas") and 0 <= cu["filas"][0] < cu["filas"][1] and (cu["filas"][0] or cu["filas"][1] < len(y["datos"])):  # solo usa algunos renglones
                a, b = cu["filas"]
                y = {**y, "datos": [v if a <= i < b else None for i, v in enumerate(y["datos"])]}
            if y and not x and not cu["x"]:  # sin columna X, Origin cuenta los renglones desde un inicio y con un paso
                ini, paso = (cu.get("desfase") or [1, 0, 1, 1])[2:]
                x = {"nombre": "", "largo": "", "unidad": "", "largo_crudo": "", "unidad_cruda": "", "comentario": "", "valor": 0, "datos": [ini + paso * i for i in range(len(y["datos"]))]}
                a, b = capa["x"]["min"], capa["x"]["max"]
                c, d = capa["y"]["min"], capa["y"]["max"]
                if t != CAJA and None not in (a, b, c, d) and len(x["datos"]) > 3 and sum(min(a, b) <= v <= max(a, b) and es_num(w) and min(c, d) <= w <= max(c, d) for v, w in zip(x["datos"], y["datos"])) < len(x["datos"]) / 2:
                    avisos.append(di("la curva {0} no tiene columna X, aquí va por número de renglón y casi toda queda fuera de los ejes, conviene revisarla", k))
            como = capa.get("caja")
            if t == CAJA and y and como and como["caja"] in (0, 1, 2) and como["bigotes"] in (0, 2, 4, 5, 6, 7, 11):
                if any(map(es_num, y["datos"])):
                    c = color(cu["borde"] if tiene_color(cu["borde"]) and not como["sin_caja"] else cu["color"], 0)
                    curvas[nc, k] = {"x": x, "y": y, "t": CAJA, "est": f"color={c}" + (f", fill={color(cu['relleno'], k - 1)}" if tiene_color(cu["relleno"]) else ""), "error": {}, "tinte": c, "cu": cu,
                                     "lugar": sum(q["tipo"] == CAJA for q in capa["curvas"][:k]), "signo": color(cu["color_simbolo"], 0) if tiene_color(cu["color_simbolo"]) else c,
                                     "dentro": color(cu["relleno"], k - 1) if tiene_color(cu["relleno"]) else None}
                continue
            if t == VECTOR and cu.get("punta") and x and y and all(p := [columnas.get((l_[2:], n_)) for l_, n_ in cu["punta"]]):
                curvas[nc, k] = {"x": x, "y": y, "t": VECTOR, "punta": [q["datos"] for q in p], "est": f"color={color(cu['color_simbolo'], 0)}, line width={max(cu['grosor'] or .5, .5) / 2:g}pt", "error": {}, "tinte": "black"}
                continue
            if t not in (LINEA, PUNTOS, AMBOS, COLUMNA, AREA, BARRA, HISTOGRAMA, COLUMNAS, BARRAS) or not y or not (x or t == HISTOGRAMA):
                avisos.append(di("curva {0} de la capa {1} omitida ({2}, {3} {4}/{5})", k, nc, di(RAROS[t]) if t in RAROS else di("tipo {0}", t), libro or '?', cu['x'], cu['y']))
                continue
            c = color(cu["color_simbolo"] if t == PUNTOS else cu["color"], k - 1)
            forma, _, giro = MARCAS.get(cu["simbolo"], "*").partition(", mark options=")
            signo = c if t == PUNTOS or not tiene_color(cu["color_simbolo"]) else color(cu["color_simbolo"], k - 1)
            lleno, hueco = cu.get("relleno_simbolo") or {"tipo": 1}, cu["interior"] == 1
            propio = color(lleno, k - 1) if hueco and lleno["tipo"] in (2, 3) else None  # un símbolo abierto puede llevar su propio relleno
            if propio and cu["color_simbolo"]["tipo"] == 0:
                signo = propio
            pinta = f"solid, draw={signo}, fill={propio or ('none' if lleno['tipo'] == 0 else 'white') if hueco else signo}"
            marca = f"mark={forma}, mark size={(cu['tam'] or 6) / 4:g}pt, mark options={{{', '.join(filter(None, [giro.strip('{}'), pinta]))}}}"
            dentro = color(cu["relleno"], k - 1) if tiene_color(cu["relleno"]) else None
            trazo = f"{LINEAS[cu['estilo']] if cu['estilo'] < 8 else 'solid'}, line width={max(cu['grosor'] or .5, .5) / 2:g}pt"
            est = {LINEA: f"{trazo}, no marks", PUNTOS: f"only marks, {marca}", AMBOS: f"{trazo}, {marca}",
                   AREA: f"{trazo}, no marks, fill={dentro or c}, fill opacity=0.4"}.get(t, f"no marks, fill={dentro}" if dentro else f"no marks, fill={c}, fill opacity=0.5")
            if t == LINEA and cu["area"] and cu["tipo_area"] < 0x20:
                t, est = AREA, f"{trazo}, no marks, fill={dentro or c}, fill opacity=0.4"
            elif cu["area"] and t in (LINEA, AMBOS) and cu["tipo_area"] >= 0x20 and not cu.get("hasta"):
                avisos.append(di("la curva {0} va rellena hasta otra curva, aquí sale sin relleno", k))
            if t in (COLUMNA, BARRA, COLUMNAS, BARRAS, HISTOGRAMA) and dentro and tiene_color(cu["borde"]):
                c, est = color(cu["borde"], 0), f"{est}, line width={max(min(cu['grosor_borde'] or .5, 3), .2) / 2:g}pt"
            pintas = None
            if any(q["tipo"] in (4, 5) for q in ((cu["relleno"],) if t in (COLUMNA, BARRA) else (cu["color_simbolo"], lleno) if t in (PUNTOS, AMBOS) else ())):
                pintas = colores_por_punto(cu, columnas, libro, len(y["datos"])) if len(y["datos"]) <= LIMITE else None
                if not pintas:
                    avisos.append(di("la curva {0} tiene un color por punto, aquí sale de un solo color", k))
            curvas[nc, k] = {"pintas": pintas, "repinta": (lambda q, t=t, m=(forma, giro.strip("{}")), a=hueco and lleno["tipo"] != 5:
                                                          f"color={q}, mark options={{{', '.join(filter(None, [m[1], f'solid, draw={q}, fill=' + ('white' if a else q)]))}}}" if t in (PUNTOS, AMBOS) else f"fill={q}, fill opacity=1"),
                             "x": x, "y": y, "columna": columna, "sube": (cu.get("desfase") or [1, 0])[:2], "t": t, "est": f"color={c}, {est}", "error": {}, "tinte": signo}
    if not curvas:
        return None, resumir(avisos) or [di("no tiene curvas")]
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
        especial = None
        if tipo := capa.get("coordenadas"):
            caja = (l * esc, -b * esc, (r - l) * esc, (b - t) * esc)
            tit = [texto(re.sub(r"%\(\?[XY]\)", lambda m, q=q: titulo(prim[q] or prim["y"]), capa[q]["titulo"]), True) for q in "xy"]
            especial = lugares.marco_ternario(capa, caja) if tipo == "ternaria" else lugares.marco_polar(capa, caja, tit)
            if not especial:
                avisos.append(di("la capa {0} es {1} con una escala que aquí no se dibuja", nc, di(tipo.split()[0])))
                continue
            for k in [k for k, c in mias.items() if c["t"] not in (LINEA, PUNTOS, AMBOS) or not c["x"]]:
                avisos.append(di("curva {0} de la capa {1} omitida, no se puede en una gráfica {2}", k, nc, di(tipo.split()[0])))
                del mias[k]
            if any(c["error"] for c in mias.values()):
                avisos.append(di("las barras de error no salen en una gráfica {0}", di(tipo.split()[0])))
            for k, c in mias.items():
                por, mas = c["sube"]
                ps = [especial[1](a, v * por + mas) if es_num(a) and es_num(v) else None for a, v in zip(c["x"]["datos"], c["y"]["datos"])]
                mias[k] = {**c, "sube": (1, 0), "error": {}, "x": {**c["x"], "valor": 0, "datos": [p and p[0] for p in ps]}, "y": {**c["y"], "datos": [p and p[1] for p in ps]}}
            nada = {"min": 0, "max": 1, "escala": 0, "paso": None, "etiquetas": [False, False], "factor": "", "titulo": ""}
            capa = {**capa, "x": nada, "y": nada, "cortes": {"x": [], "y": []}, "girada": False}
            cuerpo.append(especial[0])
            if not mias:
                continue
            prim = next(iter(mias.values()))
        girada = capa.get("girada") or prim["t"] in (BARRA, BARRAS)  # en las barras horizontales Origin intercambia los ejes
        cortes = capa.get("cortes") or {"x": [], "y": []}
        raros, original = {e: lugares.Eje(capa[e], cortes[e]) for e in "xy"}, capa
        sueltas = [(q["detras"], lugares.dibujar_figura(q, {**capa, "rect": [l, t, r, b]}, raros["x"], raros["y"], (g["ancho"] or 6600, g["alto"] or 1e9), esc, color, LINEAS)) for q in capa.get("figuras", ())]
        cuerpo += [q for detras, q in sueltas if detras]
        if any(c["t"] in (CAJA, MAPA, HISTOGRAMA) for c in mias.values()):
            if any(q.raro and q.huecos for q in raros.values()):
                avisos.append(di("un eje tiene un corte que aquí no sale"))
            raros = {}
        raros = {e: q for e, q in raros.items() if q.raro}
        eje_x, base, marcas = capa["x"], 0, None
        if "x" not in raros and prim["x"] and prim["x"]["valor"] in (2, 3) and not eje_x["escala"] and None not in (eje_x["min"], eje_x["max"]) and eje_x["min"] != eje_x["max"] \
                and all(-1e5 < eje_x[q] < 5.3e6 and (eje_x[q] > 1e6 or prim["x"]["valor"] == 2) for q in ("min", "max")):
            marcas = marcas_fecha(eje_x["min"], eje_x["max"], prim["x"]["valor"])
            base = math.floor(min(eje_x["min"], eje_x["max"]))  # LaTeX pierde precisión con números de millones
            capa = {**capa, "x": {**eje_x, "min": eje_x["min"] - base, "max": eje_x["max"] - base}}
        # 2) datos y curvas
        mapas = [(k, c) for k, c in mias.items() if c["t"] == MAPA]
        if mapas:  # los límites que falten salen de los datos
            d = mapas[0][1]["mapa"]["datos"]
            for e in "xy":
                if capa[e]["min"] is None or capa[e]["max"] is None or capa[e]["min"] == capa[e]["max"] or capa[e]["escala"] in (1, 7, 8) and min(capa[e]["min"], capa[e]["max"]) <= 0:
                    v = d[e + "s"] if "z" in d else [p["xy".index(e)] for p in d["puntos"]]
                    capa = {**capa, e: {**capa[e], "min": min(v), "max": max(v), "escala": 0}}
        for k, c in mapas:
            fondo = dir_ / f"{nombre if completa else 'curva'}_{nc}_{k}_mapa.png"
            cuerpo.append(dibujar_mapa(c["mapa"], c["calor"], [(capa[e]["min"], capa[e]["max"], capa[e]["escala"] in (1, 7, 8)) for e in "xy"],
                                       (l * esc, -b * esc, (r - l) * esc, (b - t) * esc), fondo))
        if capa.get("barra") and (de := mapas or [(k, c) for (_, k), c in curvas.items() if c["t"] == MAPA]):
            cuerpo.append(dibujar_barra(de[0][1]["mapa"], capa["barra"], esc))
        plots, barras, rotulos, suma, total = [], [k for k, c in mias.items() if c["t"] in (COLUMNA, BARRA)], None, {}, {}
        # si cada serie tiene su propio lugar en X no se reparten el espacio
        sitios = [{a for a, v in zip(posiciones(mias[k]["x"]["datos"], mias[k]["y"]["datos"], eje_x)[0], mias[k]["y"]["datos"]) if es_num(a) and es_num(v)} for k in barras]
        solas = len(barras) > 1 and sum(map(len, sitios)) == len(set().union(*sitios))
        if capa.get("cien"):  # Origin reparte cada barra apilada para que sume 100
            for c in mias.values():
                if c["t"] in (COLUMNAS, BARRAS):
                    for a, v in zip(posiciones(c["x"]["datos"], c["y"]["datos"], eje_x)[0], c["y"]["datos"]):
                        if es_num(a) and es_num(v):
                            total[a - base] = total.get(a - base, 0) + v
        for k, c in mias.items():
            if c["t"] == MAPA:
                continue
            if c["t"] == CAJA:
                if not rotulos and not eje_x["escala"]:
                    cajas = [q for q in capa["curvas"] if q["tipo"] == CAJA]
                    nombres = [v for v in (c["x"]["datos"] if c["x"] else []) if isinstance(v, str) and v]
                    if len(nombres) != len(cajas):
                        suyas = (columnas.get((re.sub(r"^[A-Z]_", "", q["datos"]), q["y"])) for q in cajas)
                        nombres = [q and (q["largo"] or q["nombre"]) or "" for q in suyas]
                    rotulos = nombres
                plots.append(dibujar_caja(c["y"]["datos"], c["lugar"], capa["caja"], c["cu"], f"color={c['tinte']}, line width=.5pt", c["dentro"], c["signo"], capa["y"]["escala"] in (1, 7, 8)))
                continue
            if c["t"] == VECTOR:
                if "x" in raros or "y" in raros or base:
                    avisos.append(di("los vectores de la curva {0} no salen con este tipo de eje", k))
                    continue
                dat = f"{nombre if completa else 'curva'}_{nc}_{k}.dat"
                flechas = [q for q in zip(c["x"]["datos"], c["y"]["datos"], *c["punta"]) if all(map(es_num, q))]
                (dir_ / dat).write_text("x y u v\n" + "".join(" ".join(repr(v) for v in ((p, q, r_ - p, s - q) if not girada else (q, p, s - q, r_ - p))) + "\n" for p, q, r_, s in flechas))
                plots.append(f"  \\addplot[{c['est']}, -stealth, quiver={{u=\\thisrow{{u}}, v=\\thisrow{{v}}}}, forget plot] table {{{dat}}};\n")
                continue
            y, est, error, (por, mas) = c["y"]["datos"], c["est"], None, c.get("sube") or (1, 0)
            if (por, mas) != (1, 0):
                if c["t"] not in (LINEA, PUNTOS, AMBOS, AREA) or capa["y"]["escala"]:
                    avisos.append(di("la curva {0} va desplazada en Origin, aquí sale con sus valores reales", k))
                    por, mas = 1, 0
                else:
                    y = [v * por + mas if es_num(v) else v for v in y]
            if c["t"] == HISTOGRAMA:
                if not any(map(es_num, y)):
                    avisos.append(di("histograma sin datos numéricos en la capa {0}", nc))
                    continue
                pares, w = histograma(y, capa)
                est = f"ybar, bar width={w!r}, {est}"
            else:
                lugar, letreros = posiciones(c["x"]["datos"], y, eje_x)
                if base:
                    lugar = [v - base if es_num(v) else v for v in lugar]
                rotulos = rotulos or letreros
                pares = list(zip(lugar, y))
                if c["error"]:
                    error = {e: [v * (abs(por) if e == "y" else 1) if es_num(v) else 0 for v in d] for e, d in c["error"].items()}
                    est += "".join(f", error bars/{e} dir=both, error bars/{e} explicit" for e in (error if not girada else ("yx"[e == "y"] for e in error))) + f", error bars/error bar style={{solid, draw={c['tinte']}}}"
                if c["t"] in (COLUMNAS, BARRAS):  # cada una se dibuja desde cero y las primeras quedan encima
                    for i, (a, v) in enumerate(pares):
                        if es_num(a) and es_num(v):
                            suma[a] = suma.get(a, 0) + (v / total[a] * 100 if total.get(a) else v)
                            pares[i] = a, suma[a]
                    xs = sorted({a for a, _ in pares if es_num(a)})
                    w = .7 * min((q - p for p, q in zip(xs, xs[1:])), default=1)
                    est = f"{'xbar' if girada else 'ybar'}, bar width={w!r}, bar shift=0pt, {est}"
                if k in barras:
                    xs = sorted({a for a, _ in pares if es_num(a)})
                    if solas:
                        xs = sorted(set().union(*sitios))
                    w = .8 * min((q - p for p, q in zip(xs, xs[1:])), default=1) / (1 if solas else len(barras))
                    d = 0 if solas else (barras.index(k) - (len(barras) - 1) / 2) * w
                    pares = [(a + d, v) if es_num(a) else (a, v) for a, v in pares]
                    est = f"{'xbar' if girada else 'ybar'}, bar width={w!r}, bar shift=0pt, {est}"
            ejes = [(0, 1, False) if e in raros else (capa[e]["min"], capa[e]["max"], capa[e]["escala"] in (1, 7, 8)) for e in "xy"]
            enteros = pares
            if raros:
                if error:
                    error = {e: [raros[e].error(p["xy".index(e)], v) if e in raros else (v, v) for p, v in zip(pares, d)] for e, d in error.items()}
                if "x" in raros and (m := re.search(r"bar width=([^,]+)", est)):  # el ancho también se mide en lugares
                    w = [abs(q - p) for a, _ in pares if es_num(a) and None not in (p := raros["x"].lugar(a - float(m[1]) / 2, True), q := raros["x"].lugar(a + float(m[1]) / 2, True))]
                    est = est.replace(m[0], f"bar width={sorted(w)[len(w) // 2] if w else .02:.5f}")
                for i, e in enumerate("xy"):
                    if e in raros:
                        pares, enteros = (raros[e].partir(q, i, linea) for q, linea in ((pares, not error and c["t"] in (LINEA, AMBOS)), (enteros, False)))
            if error:  # LaTeX tampoco puede con barras de error kilométricas
                for e, (a, b_, log), i in (("x", ejes[0], 0), ("y", ejes[1], 1)):
                    if log or None in (a, b_) or a == b_:
                        continue
                    tope = 10 * abs(b_ - a)
                    if e in error and not raros:
                        error[e] = [max(-tope, min(tope, v)) for v in error[e]]
                    lejos = [es_num(p[i]) and not min(a, b_) - tope <= p[i] <= max(a, b_) + tope for p in pares]
                    if any(lejos):
                        pares = [(None, None) if f else p for p, f in zip(pares, lejos)]
                        if c["t"] != PUNTOS:
                            avisos.append(di("la curva {0} tiene puntos muy lejos de los ejes, ahí se corta la línea", k))
            if c["t"] in (LINEA, PUNTOS, AMBOS) and all(None not in q[:2] for q in ejes):
                dentro_ = sum(es_num(p) and es_num(q) and min(ejes[0][:2]) <= p <= max(ejes[0][:2]) and min(ejes[1][:2]) <= q <= max(ejes[1][:2]) for p, q in pares)
                if not dentro_ and any(es_num(p) and es_num(q) for p, q in pares):
                    avisos.append(di("la curva {0} de la capa {1} queda fuera de los ejes", k, nc) + ("" if capa["curvas"][k - 1].get("desfase") else di(", en Origin puede ir con un desfase")))
            sueltos = list(enteros) if c.get("pintas") else None
            if not error and c["t"] in (LINEA, PUNTOS, AMBOS):
                pares, enteros = acotar(pares, ejes, c["t"] != PUNTOS), acotar(enteros, ejes, False) if c["t"] == AMBOS else None
            nota, solo = "", None  # solo: los símbolos, si no van en los mismos puntos que la línea
            if not error and c["t"] in (LINEA, PUNTOS, AMBOS, AREA) and (not completa or len(pares) > LIMITE):
                antes, medida = len(pares), ((r - l) * esc * 28.45, (b - t) * esc * 28.45)
                pares, desvio = aligerar(pares, ejes, medida, c["t"] != PUNTOS)
                if c["t"] == AMBOS:
                    enteros, otro = aligerar(enteros, ejes, medida, False)
                    desvio = max(desvio, otro)
                if antes > LIMITE:
                    nota = f"  % {antes} puntos en Origin, aquí van los {len(pares)} que cambian el dibujo. Los demás están en los datos.\n"
                    if desvio > .24:
                        avisos.append(di("la curva {0} tiene {1} puntos y se simplificó, con diferencias de hasta {2:.1f} pt", k, antes, desvio))
            if not error and c["t"] == AMBOS and [q for q in pares if q != (None, None)] != [q for q in enteros if None not in q]:
                solo = enteros
            dat = f"{nombre if completa else 'curva'}_{nc}_{k}.dat"
            if sueltos:  # una vez por cada color, con sus puntos
                if c["t"] == AMBOS:
                    plots.append(f"  \\addplot[{est}, forget plot, no marks] table {{{dat}}};\n")
                    escribir_pares(dir_ / dat, pares, girada)
                for i, q in enumerate(dict.fromkeys(c["pintas"]), 1):
                    suyos = [j for j, (p, r_) in enumerate(zip(sueltos, c["pintas"])) if r_ == q and None not in p and all(map(es_num, p))]
                    if not suyos:
                        continue
                    uno = dat.replace(".dat", f"_c{i}.dat")
                    escribir_pares(dir_ / uno, [sueltos[j] for j in suyos], girada, error and {e: [d[j] if j < len(d) else (0, 0) if raros else 0 for j in suyos] for e, d in error.items()})
                    plots.append(f"  \\addplot[{est}, {c['repinta'](q)}{', only marks' if c['t'] == AMBOS else ''}, forget plot] table{opciones_error(error)} {{{uno}}};\n")
                continue
            if solo is not None:
                escribir_pares(dir_ / dat.replace(".dat", "_p.dat"), [q for q in solo if all(map(es_num, q))], girada)
                plots.append(f"  \\addplot[{est}, forget plot, no marks] table {{{dat}}};\n")
                est, dat_puntos = f"{est}, only marks", dat.replace(".dat", "_p.dat")
            else:
                dat_puntos = dat
            escribir_pares(dir_ / dat, pares, girada, error)
            plots.insert(0 if c["t"] in (COLUMNAS, BARRAS) else len(plots), nota + f"  \\addplot[{est}, forget plot] table{opciones_error(error)} {{{dat_puntos}}}{chr(92) + 'closedcycle' if c['t'] == AREA else ''};\n")
        for k, c in mias.items():  # rellenos entre dos curvas, debajo de todo
            cu = capa["curvas"][k - 1]
            if not cu.get("hasta"):
                continue
            if not (otra := mias.get(k + cu["hasta"])) or not c["x"] or not otra["x"] or c["t"] not in (LINEA, AMBOS) or otra["t"] not in (LINEA, PUNTOS, AMBOS, AREA):
                avisos.append(di("la curva {0} va rellena hasta otra curva, aquí sale sin relleno", k))
                continue
            orillas = []
            for q in (c, otra):
                por, mas = q.get("sube") or (1, 0)
                ps = [(a - base, v * por + mas) for a, v in zip(posiciones(q["x"]["datos"], q["y"]["datos"], original["x"])[0], q["y"]["datos"]) if es_num(a) and es_num(v)]
                ps = [(raros["x"].lugar(a, True) if "x" in raros else a, raros["y"].lugar(v, True) if "y" in raros else v) for a, v in ps]
                lados = [(0, 1, False) if e in raros else (capa[e]["min"], capa[e]["max"], capa[e]["escala"] in (1, 7, 8)) for e in "xy"]
                ps = aligerar(acotar([p for p in ps if None not in p], lados, True), lados, ((r - l) * esc * 28.45, (b - t) * esc * 28.45), True)[0]
                orillas.append([p for p in ps if None not in p])
            if all(orillas):
                dat = f"{nombre if completa else 'curva'}_{nc}_{k}_relleno.dat"
                escribir_pares(dir_ / dat, orillas[0] + orillas[1][::-1], girada)
                tinta = f"fill={color(cu['relleno'], k - 1)}"
                if cu.get("degradado"):
                    hacia, otro = cu["degradado"]
                    uno, dos = (("top", "bottom"), ("bottom", "top"), ("left", "right"), ("right", "left"))[hacia]
                    tinta = f"{uno} color={color(cu['relleno'], k - 1)}, {dos} color={color(otro, k - 1)}"
                plots.insert(0, f"  \\addplot[draw=none, no marks, {tinta}, fill opacity={1 - cu['claro']:.3g}, forget plot] table {{{dat}}} \\closedcycle;\n")
        if capa["cascada"] or not raros and not any(q.get("desfase") for q in capa["curvas"]) and parece_apilada(original, mias):
            avisos.append(di("parece que en Origin las curvas van apiladas con un desfase, aquí salen con sus valores reales"))
        # 3) ejes
        def auto(m):
            col = prim[m[1].lower()] or prim["y"]
            return "\0" + m[1].lower() + "\0" if col else ""
        ops = [f"at={{({l * esc:.3f}cm,{-b * esc:.3f}cm)}}, anchor=south west, scale only axis, width={(r - l) * esc:.3f}cm, height={(b - t) * esc:.3f}cm"]
        for e in "xy":
            a, dest = capa[e], ({"x": "y", "y": "x"}[e] if girada else e)
            propias = None
            if e in raros:
                try:
                    factor = float(a["factor"] or 0)
                except ValueError:
                    factor = 0
                tipo = prim["x"]["valor"] if e == "x" and prim["x"] and prim["x"]["valor"] in (2, 3) and not a["escala"] else 0
                propias = [(q, texto(v, True) or "\\strut") for i, v in enumerate(rotulos, 1) if (q := raros[e].lugar(i)) is not None and 0 <= q <= 1] if e == "x" and rotulos else \
                    raros[e].marcas(factor if factor != 1 else 0, (lambda p, q: marcas_fecha(p, q, tipo)) if tipo else None)
                a = {**a, "min": 0, "max": 1, "escala": 0, "paso": None, "factor": ""}
            if a["escala"] in (1, 7, 8):
                ops.append(f"{dest}mode=log")
            elif a["escala"]:
                avisos.append(di("la escala del eje {0} (tipo {1}) sale lineal", e, a['escala']))
            tit = texto(re.sub(r"%\(\?([XY])\)", auto, a["titulo"].replace("\r", "").replace("\n", " ")), True)
            for q in "xy":
                tit = tit.replace(f"\0{q}\0", titulo(prim[q] or prim["y"], True))
            ops.append(f"{dest}label={{{tit}}}")
            letreros = rotulos if e == "x" and not propias else None
            if propias:
                ops.append(f"{dest}tick={{{','.join(f'{q:.5f}' for q, _ in propias)}}}, {dest}ticklabels={{{','.join(f'{{{v}}}' for _, v in propias)}}}")
            if mapas and mapas[0][1]["calor"]:
                letreros = mapas[0][1]["mapa"]["datos"]["letreros_" + e]
            if letreros:
                lista = ", ".join(f"{{{texto(v, True) or chr(92) + 'strut'}}}" for v in letreros)
                ops.append(f"{dest}tick={{1,...,{len(letreros)}}}, {dest}ticklabels={{{lista}}}")
                if dest == "x" and len(letreros) > 1 and max(len(v) for v in letreros) * .17 > (r - l) * esc / len(letreros):  # no caben derechos
                    ops.append("xticklabel style={rotate=30, anchor=north east, inner sep=2pt}")
            elif e == "x" and marcas:
                ops.append(f"{dest}tick={{{','.join(f'{v - base:.9g}' for v, _ in marcas)}}}, {dest}ticklabels={{{','.join(r for _, r in marcas)}}}")
            elif a["paso"] and not a["escala"] and None not in (a["min"], a["max"]) and 1 < abs((a["max"] - a["min"]) / a["paso"]) < 16:
                ops.append(f"{dest}tick distance={abs(a['paso'])!r}")
            if not a["escala"] and None not in (a["min"], a["max"]) and (grande := max(abs(a["min"]), abs(a["max"]))):
                if grande < 1e-3 or grande >= 1e6:
                    ops.append(f"{dest}ticklabel style={{/pgf/number format/sci, /pgf/number format/precision=2}}")
                elif a["paso"]:
                    ops.append(f"{dest}ticklabel style={{/pgf/number format/precision={min(6, max(0, math.ceil(-math.log10(abs(a['paso'])))) + 1)}}}")
            try:
                factor = float(a["factor"] or 0)
            except ValueError:
                factor = 0
            if factor not in (0, 1) and not a["escala"] and not letreros and not (e == "x" and marcas):
                ops.append(f"{dest}ticklabel={{\\pgfkeys{{/pgf/fpu=true}}\\pgfmathparse{{\\tick*{1 / factor:.10g}}}\\pgfmathprintnumber[precision=2]{{\\pgfmathresult}}}}")
            if not a["etiquetas"][encima and e == "y"]:
                ops.append(f"{dest}ticklabels={{}}" + (f", {dest}tick=\\empty" if encima else ""))
            if None not in (a["min"], a["max"]) and a["min"] != a["max"]:
                ops.append(f"{dest}min={min(a['min'], a['max'])!r}, {dest}max={max(a['min'], a['max'])!r}" + (f", {dest} dir=reverse" if a["min"] > a["max"] else ""))
        if especial:
            ops.append("axis lines=none, clip=false")
        elif encima:
            ops.append("axis y line*=right, axis x line=none")
        elif any(v == h["rect"] for h in g["capas"][nc:] for v in [capa["rect"]]):
            ops.append("axis y line*=left")
        # 4) leyenda: \l(2) es la curva 2 de esta capa y \l(2.1) la curva 1 de la capa 2
        ley = []
        con_leyenda = [capa["leyenda"]] + [tx["texto"] for tx in capa["textos"] if re.search(r"\\l\(\d", tx["texto"])]
        for clave, punto, tx in re.findall(r"\\l\(([\d.]+)(?:,\s*(\d+))?[^)]*\)(.*?)(?=\\l\(|[\r\n]|$)", "\n".join(con_leyenda)):
            def cual(q):
                p = [int(v) for v in q.split(".") if v]
                return curvas.get((nc, p[0]) if len(p) == 1 else tuple(p[:2]))
            c = cual(clave)
            if not c:
                continue
            if tx.count(")") > tx.count("(") and tx.rstrip().endswith(")"):  # cierra algo que abrió antes de \l(1)
                tx = tx.rstrip()[:-1]
            tx = tx.strip()
            pedidas = []  # %(1) es el nombre de la curva 1
            tx = texto(re.sub(r"%\(([\d.]+)[^)]*\)", lambda m: pedidas.append(m[1]) or "\1", tx), True)
            for p in pedidas:
                tx = tx.replace("\1", nombre_leyenda((cual(p) or c)["y"]), 1)
            forma = "area legend, " if c["t"] in (COLUMNA, BARRA, AREA, HISTOGRAMA, COLUMNAS, BARRAS, CAJA) else ""
            est = c["est"]
            if c.get("pintas"):
                est += ", " + c["repinta"](c["pintas"][min(max(int(punto or 1), 1), len(c["pintas"])) - 1])
            ley.append(f"  \\addlegendimage{{{forma}{est}}}\n  \\addlegendentry{{{tx}}}\n")
        if ley:
            ll, lt, lr, lb = capa["rect_leyenda"]
            ops.append("legend cell align=left, legend style={font=\\small, " + (
                f"at={{({(ll - l) / (r - l):.3f},{(b - lt) / (b - t):.3f})}}, anchor=north west" if lr > ll else "at={(0.03,0.97)}, anchor=north west") + "}")
        cuerpo.append("\\begin{axis}[\n  unbounded coords=jump, scaled ticks=false,\n  tick label style={/pgf/number format/fixed, /pgf/number format/precision=4, /pgf/number format/1000 sep={}},\n  "
                      + ",\n  ".join(ops) + ",\n]\n" + "".join(ley + plots) + "\\end{axis}\n")
        if raros:
            nada = lugares.Eje({"min": None, "max": None, "escala": 0, "paso": None})
            cuerpo.append(lugares.dibujar_cortes(raros.get("x", nada), raros.get("y", nada), (l * esc, -b * esc, (r - l) * esc, (b - t) * esc), girada))
        cuerpo += [q for detras, q in sueltas if not detras]
        for tx in capa["textos"]:
            tl, tt, tr, tb = tx["rect"]
            if tx["texto"] in con_leyenda or tr < 0 or tb < 0 or tl > (g["ancho"] or 6600) or tt > (g["alto"] or 1e9):
                continue  # ya está en la leyenda, o quedó fuera de la página
            giro = tx["giro"] % 360
            px, py = (tl, tb) if 45 <= giro < 135 else (tr, tt) if 225 <= giro < 315 else (tl, tt)  # la esquina donde empieza el renglón
            lineas = [texto(re.sub(r"%\(\?([XY])\)", auto, q), True) for q in tx["texto"].replace("\r", "").split("\n") if q.strip()]
            lineas = [q.replace("\0x\0", titulo(prim["x"] or prim["y"], True)).replace("\0y\0", titulo(prim["y"], True)) for q in lineas]
            if lineas:
                pt = min(max(tx["tam"] * ANCHO / 27.94, 6), 16)
                cuerpo.append(f"\\node[anchor=north west, inner sep=0pt, align=left, color={color(tx['color'], 0)}, rotate={giro}, font=\\fontsize{{{pt:.1f}}}{{{pt * 1.2:.1f}}}\\selectfont]"
                              f" at ({px * esc:.3f}cm,{-py * esc:.3f}cm) {{{(chr(92) * 2).join(lineas)}}};\n")
    tex = dir_ / f"{nombre}.tex"
    tex.write_text(PREAMBULO + "".join(v for k, v in ALFABETOS.items() if any(k in q for q in cuerpo)) + "\\begin{document}\n\\begin{tikzpicture}\n" + "".join(cuerpo) + "\\end{tikzpicture}\n\\end{document}\n", encoding="utf-8")
    return tex, resumir(avisos)


def resumir(avisos):
    """Los avisos repetidos salen una vez, y de los que solo cambian en el número de curva se muestran tres."""
    grupos, sal = {}, []
    for a in dict.fromkeys(avisos):
        grupos.setdefault(re.sub(r"\d+|\(.*", "", a), []).append(a)
    for g in grupos.values():
        sal += g if len(g) < 5 else g[:3] + [di("y {0} más como la anterior", len(g) - 3)]
    return sal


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
    cache = Path(os.environ.get("LOCALAPPDATA" if WINDOWS else "XDG_CACHE_HOME") or Path.home() / ".cache") / "orizuru"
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


RUTA_RARA = "la carpeta del programa tiene letras que LaTeX no acepta en este Windows, muévela a otra, por ejemplo C:\\orizuru"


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
            if not pdf and sin_alfabetos(tex):
                pdf, salida = compilar(tex)
                if pdf:
                    avisos.append(di("este LaTeX no tiene letras de otros alfabetos, salen como ?"))
            if not pdf:
                log = destino / f"{tex.stem}.log"
                log.write_bytes(salida)
                avisos.append(di(RUTA_RARA) if salida == RUTA_RARA.encode() else di("LaTeX falló, el detalle está en {0}", log.name))
            else:
                if "pdf" in formatos:
                    shutil.copy(pdf, destino / f"{tex.stem}.pdf")
                    hechos.append("pdf")
                cairo = herramienta("pdftocairo")
                for f, opciones, sale in (("png", ["-png", "-singlefile", "-r", str(ppp)], "grafica"), ("svg", ["-svg"], "grafica.svg")):
                    if f not in formatos:
                        continue
                    if not cairo:
                        avisos.append(di("falta pdftocairo, de Poppler, para hacer el {0}", f))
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
                if not i:
                    columnas[b["nombre"], c["nombre"]] = c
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
            raise ValueError(di("no existe {0} «{1}», usa --lista para ver lo que hay", que, p))
    return [t for t in todos if claves(t) & set(pedidos)]


def mostrar(ruta, d, tablas):
    print(f"{ruta.name} ({version(d)})")
    for t in tablas:
        if t["cols"] is None:
            print(di("  matriz {0}: {1} × {2}", t['nombre'], len(t['matriz'][0]) if t['matriz'] else 0, len(t['matriz'])))
        else:
            print(di("  hoja {0}: {1} filas", t['nombre'], max((len(c['datos']) for c in t['cols']), default=0)))
            for c in t["cols"]:
                print(f"    {c['nombre']}: {titulo(c)}" + (f"   = {c['formula']}" if c["formula"] else ""))
    for g in d["graficas"]:
        print(di("  gráfica {0}", g['nombre']))
    for n in d["notas"]:
        print(di("  nota {0}", n['nombre']))


def preguntar(a):
    print(di("¿A qué formatos lo convierto?"))
    nombres = list(FORMATOS)
    for i, f in enumerate(nombres, 1):
        print(f"  {i}. {f:5} {di(FORMATOS[f])}{'  *' if f in NORMALES else ''}")
    while True:
        r = input(di("Números o nombres separados por comas, «todo», o Enter para los marcados con *: ")).strip().lower()
        r = ",".join(nombres[int(p) - 1] if p.isdigit() and 0 < int(p) <= len(nombres) else p for p in re.split(r"[,\s]+", r) if p)
        try:
            a.formatos = leer_formatos(r) if r else set(NORMALES)
            break
        except argparse.ArgumentTypeError as e:
            print(e)


def leer_formatos(s):
    f = {p.strip().lower().lstrip(".") for p in s.split(",") if p.strip()}
    if f & {"todo", "todos", "all"}:
        return set(FORMATOS)
    if mal := f - set(FORMATOS):
        raise argparse.ArgumentTypeError(di("formato desconocido: {0}. Hay: {1}, todo", ', '.join(sorted(mal)), ', '.join(FORMATOS)))
    return f


def carpeta_nueva(raiz, nombre):
    """Nunca se escribe encima de una conversión anterior."""
    base, i = raiz / di("{0}_convertido", nombre), 2
    while base.exists():
        base, i = raiz / f"{di('{0}_convertido', nombre)}_{i}", i + 1
    return base


def tabla_final(t):
    """(encabezado de Excel, columnas de datos, títulos de una línea) de una hoja o matriz."""
    cols = t["cols"]
    if cols is None:
        return [], t["matriz"], []
    enc = [[c["nombre"] for c in cols], [c["largo"] for c in cols], [c["unidad"] for c in cols], [c["formula"] for c in cols]]
    tit = [titulo(c) for c in cols]
    tit = [f"{n} [{c['nombre']}]" if tit.count(n) > 1 else n for n, c in zip(tit, cols)]
    return enc, [fechar(c["datos"], c["valor"]) for c in cols], tit


def con_fechas(d):
    """El proyecto con las fechas y horas como texto, para el JSON. Los mapas van sin sus datos, que ya están en las hojas."""
    def col(c):
        return {**c, "datos": [v.texto if isinstance(v, Fecha) else v for v in fechar(c["datos"], c["valor"])]} if c["valor"] in (2, 3) else c
    def curva(c):
        return {**c, "mapa": {k: v for k, v in c["mapa"].items() if k != "datos"}} if "mapa" in c else c
    return {**d, "graficas": [{**g, "capas": [{**p, "curvas": [curva(c) for c in p["curvas"]]} for p in g["capas"]]} for g in d["graficas"]],
            "libros": [{**b, "hojas": [{**h, "columnas": [col(c) for c in h["columnas"]]} for h in b["hojas"]]} for b in d["libros"]]}


def texto_notas(d):
    notas = [f"== {n['nombre']} ==\n{n['texto']}\n" for n in d["notas"]]
    notas += [di("== Función {0} ==\ny = {1}, de {2} a {3}\n", f["nombre"], f["formula"], f["desde"], f["hasta"]) if f["desde"] is not None else di("== Función {0} ==\ny = {1}\n", f["nombre"], f["formula"]) for f in d["funciones"]]
    notas += [di("== Matriz {0} ==\nX de {1} a {2}, Y de {3} a {4}\n", m["nombre"], *(r.get(q, "?") for q in ("x1", "x2", "y1", "y2"))) for m in d["matrices"] if (r := m.get("rango"))]
    if d["registro"].strip("\x00\r\n "):
        notas.append(di("== Registro de resultados ==\n") + d["registro"])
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
        if any(c["valor"] in (2, 3) and any(es_num(v) and not isinstance(v, Fecha) for v in x) for c, x in zip(t["cols"] or [], datos)):
            avisar(di("  aviso: {0} tiene fechas u horas que no se entienden, salen como el número interno de Origin", t['nombre']))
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
                    h.write(" ".join("nan" if v in (None, "") else repr(v) if es_num(v) and not isinstance(v, Fecha) else '"' + str(v).replace('"', "'") + '"' for v in fila) + "\n")
    if hojas and "xlsx" in formatos:
        for n, enc, datos in hojas:
            if len(enc) + max(map(len, datos), default=0) > FILAS_EXCEL:
                avisar(di("  aviso: {0} no cabe completa en Excel ({1} filas), usa csv para tenerla toda", n, FILAS_EXCEL))
        escribir_xlsx(base / f"{nombre}.xlsx", hojas)
    if "json" in formatos:
        (base / f"{nombre}.json").write_text(json.dumps(con_fechas(d), ensure_ascii=False, indent=1), encoding="utf-8")
    if tablas:
        avisar(di("  {0} hojas: {1}", len(tablas), ', '.join(f for f in DE_DATOS if f in formatos) or di("ningún formato de datos elegido")))
    if notas and (tx := texto_notas(d)):
        (base / di("notas.txt")).write_text(tx, encoding="utf-8")
        avisar("  " + di("notas.txt"))
    if graficas and formatos & set(DE_GRAFICAS):
        dg = base / di("graficas")
        dg.mkdir(exist_ok=True)

        def una(g):
            if id(g) not in (dibujadas or {}):
                return hacer_grafica(g, dg, columnas, formatos, ppp)
            sitio, avisos = dibujadas[id(g)]
            hechos = []
            for f in DE_GRAFICAS:
                if f in formatos and (sitio / f"{seguro(g['nombre'])}.{f}").exists():
                    for p in sitio.iterdir():
                        es_mapa = p.stem.endswith("_mapa")  # el fondo que usa el .tex
                        if p.suffix == f".{f}" and not es_mapa or (f == "tex" and (p.suffix == ".dat" or es_mapa)):
                            shutil.copy(p, dg)
                    hechos.append(f)
            return hechos, avisos
        with ThreadPoolExecutor(min(8, os.cpu_count() or 2)) as ex:
            for g, (hechos, avisos) in zip(graficas, ex.map(una, graficas)):
                avisar(f"  {g['nombre']}: {', '.join(hechos) or di('no convertida')}" + "".join(di("\n    aviso: {0}", a) for a in avisos))
        if not any(dg.iterdir()):
            dg.rmdir()


def convertir(ruta, a):
    d, tablas, columnas = cargar(ruta, a.codificacion)
    if a.lista:
        return mostrar(ruta, d, tablas)
    solo_g, solo_h = a.graficas and not a.hojas, a.hojas and not a.graficas
    tablas = [] if solo_g else elegir(tablas, a.hojas, lambda t: t["claves"], di("la hoja"))
    graficas = [] if solo_h else elegir(d["graficas"], a.graficas, lambda g: {g["nombre"].lower()}, di("la gráfica"))
    letras = {p.strip().lower() for p in (a.columnas or "").split(",") if p.strip()}
    if letras:
        for t in tablas:
            if t["cols"] is not None:
                t["cols"] = [c for c in t["cols"] if {c["nombre"].lower(), c["largo"].lower()} & letras]
        tablas = [t for t in tablas if t["cols"]]
        if not tablas:
            raise ValueError(di("ninguna hoja tiene esas columnas"))
    base = carpeta_nueva(a.salida or ruta.parent, ruta.stem)
    print(f"{ruta.name} ({version(d)}) → {base}")
    for x in d.get("avisos", ()):
        print(di("  aviso: {0}", x))
    exportar(d, tablas, graficas, columnas, base, ruta.stem, a.formatos, a.coma, a.ppp, not (a.hojas or a.graficas), print)


def main():
    previo = argparse.ArgumentParser(add_help=False, allow_abbrev=False)  # el idioma se necesita antes que la ayuda
    previo.add_argument("--idioma", "--lang", choices=("es", "en"))
    if elegido := previo.parse_known_args()[0].idioma:
        idioma.usar(elegido)
    es = idioma.actual == "es"
    ejemplos = ("datos.opj -f xlsx", "datos.opj -f csv --hojas Book1,Book3 --columnas A,F", "datos.opj -f png,svg --graficas Graph1", "*.opj -f todo -o ~/salida") if es else \
               ("data.opj -f xlsx", "data.opj -f csv --sheets Book1,Book3 --columns A,F", "data.opj -f png,svg --graphs Graph1", "*.opj -f all -o ~/output")
    p = argparse.ArgumentParser(description=di("Convierte archivos .opj y .opju de Origin. Sin argumentos abre la ventana, y sin -f pregunta a qué formatos."),
                                formatter_class=argparse.RawDescriptionHelpFormatter, add_help=False,
                                epilog=di("formatos:") + "\n" + "\n".join(f"  {k:5} {di(v)}" for k, v in FORMATOS.items()) +
                                "\n\n" + di("ejemplos:") + "".join(f"\n  orizuru {e}" for e in ejemplos))

    def opcion(cortas, nombre, ingles, ayuda, **k):
        """Los dos nombres sirven siempre, la ayuda muestra el del idioma actual."""
        visible, otro = (nombre, ingles) if es else (ingles, nombre)
        destino = nombre[2:]
        p.add_argument(*cortas, visible, dest=destino, help=di(ayuda), **k)
        if otro != visible:
            p.add_argument(otro, dest=destino, help=argparse.SUPPRESS, **{**k, "default": argparse.SUPPRESS})
    lista = di("LISTA")
    p.add_argument("archivos", nargs="*", type=Path, metavar=di("archivo.opj"))
    opcion(["-h"], "--ayuda", "--help", "muestra esta ayuda", action="help")
    p.add_argument("--version", action="version", version=f"orizuru {VERSION}")
    opcion(["-g"], "--ventana", "--window", "abre el archivo en la ventana", action="store_true")
    opcion(["-f"], "--formatos", "--formats", "formatos separados por comas, o «todo»", type=leer_formatos, metavar=lista)
    opcion(["-l"], "--lista", "--list", "solo muestra lo que contiene el archivo", action="store_true")
    opcion(["-o"], "--salida", "--output", "dónde dejar el resultado (normalmente, junto al archivo)", type=Path, metavar=di("CARPETA"))
    opcion([], "--hojas", "--sheets", "solo estas hojas, por nombre o etiqueta", metavar=lista)
    opcion([], "--columnas", "--columns", "solo estas columnas, por letra o nombre", metavar=lista)
    opcion([], "--graficas", "--graphs", "solo estas gráficas", metavar=lista)
    opcion([], "--coma", "--decimal-comma", "coma decimal en csv, txt y tsv, y punto y coma como separador del csv", action="store_true")
    opcion([], "--ppp", "--dpi", "resolución de los PNG (300)", type=int, default=300, metavar="N")
    opcion([], "--codificacion", "--encoding", "de los textos viejos de Windows (cp1252, cp1251 para cirílico...)", default="cp1252", metavar="CP")
    opcion([], "--idioma", "--lang", "idioma de los mensajes, es o en (normalmente, el del sistema)", choices=("es", "en"))
    for salida in (sys.stdout, sys.stderr):
        if WINDOWS and salida:
            salida.reconfigure(encoding="utf-8", errors="replace")
    a = p.parse_args()
    if not LECTOR.exists():
        sys.exit(di("Falta compilar el lector: cd {0} && cmake -B build && cmake --build build --target leer_opj", AQUI))
    if a.ventana or not a.archivos:
        try:
            from ventana import abrir
        except ImportError as e:
            sys.exit(di("La ventana necesita PySide6 ({0}). El comando funciona sin él, mira orizuru --ayuda", e))
        sys.exit(abrir(a.archivos))
    if not a.formatos and not a.lista:
        if sys.stdin.isatty():
            try:
                preguntar(a)
            except (EOFError, KeyboardInterrupt):
                sys.exit(di("\nCancelado"))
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

