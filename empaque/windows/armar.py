#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Arma el paquete portátil para Windows desde Linux.

Necesita zig, ImageMagick, Wine y la misma versión de TeX Live que la de los ejecutables que descarga.
Uso: python armar.py CARPETA_DE_TRABAJO [--sin-comprimir]"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
import motor

PYTHON = "3.14.11"
PYSIDE = "6.12.1"
POPPLER = "26.09.0-0"
TEXLIVE = "https://mirrors.ctan.org/systems/texlive/tlnet/archive"
VERSION = motor.VERSION
trabajo = Path(sys.argv[1]).resolve()
bajadas, sal = trabajo / "bajadas", trabajo / f"orizuru-{VERSION}-windows"
SUMAS = Path(__file__).with_name("sumas.txt")


EJEMPLO = r"""\begin{document}
\begin{tikzpicture}
\begin{axis}[xmode=log, ymode=log, unbounded coords=jump, xlabel={Ángulo ñ $\alpha\varphi\Omega$ \textsuperscript{2}\textsubscript{i} \AA{} $^\circ$ $\pm\cdot\times$}, legend pos=north west]
\addplot[color={rgb,255:red,0;green,0;blue,0}, dashdotdotted, mark=asterisk] coordinates {(1,1) (10,20) (nan,nan) (100,3)}; \addlegendentry{\small a}
\addplot[mark=square*, densely dashed] coordinates {(1,2) (10,3)};
\addplot[mark=triangle*, mark options={rotate=180}, only marks] coordinates {(1,2) (10,3)};
\addplot[mark=diamond*] coordinates {(1,2) (10,3)}; \addplot[mark=x] coordinates {(1,2) (10,3)};
\end{axis}
\begin{axis}[at={(9cm,0cm)}, x dir=reverse, axis y line*=right, axis x line=none, y tick label style={/pgf/number format/fixed}]
\addplot[ybar, bar width=0.8, fill=red, fill opacity=0.5] coordinates {(1,1) (2,2)};
\addplot[fill=blue, fill opacity=0.4] coordinates {(1,1) (2,2)} \closedcycle;
\end{axis}
\begin{axis}[at={(18cm,0cm)}]\addplot[xbar, bar width=0.8] coordinates {(1,1) (2,2)};\addlegendimage{area legend, fill=red}\addlegendentry{b}\end{axis}
\node[anchor=south west, inner sep=0pt] at (0cm,9cm) {\includegraphics[width=2cm, height=1cm]{m.png}};
\begin{axis}[at={(0cm,12cm)}, xtick={1,2}, xticklabels={{a},{b}}, xticklabel style={rotate=30, anchor=north east}]
\draw[line width=.5pt, fill=red] (axis cs:1,1) rectangle (axis cs:2,2);\addplot[error bars/y dir=both, error bars/y explicit] coordinates {(1,1) +- (0,1)};
\end{axis}
\node at (9cm,12cm) {{\fboxsep=0pt\fbox{\rule{0pt}{1.1ex}\rule{1.1ex}{0pt}}}};
\node[rotate=90, font=\fontsize{11.8}{14.2}\selectfont, align=left] {uno\\dos \textbackslash{} \textasciitilde{}};
\end{tikzpicture}
\end{document}
"""


def correr(*a, **k):
    return subprocess.run([str(x) for x in a], check=True, **k)


def bajar(url, nombre=None):
    """Descarga una vez y compara con sumas.txt. Si el archivo es nuevo, anota su suma."""
    f = bajadas / (nombre or url.rsplit("/", 1)[1])
    if not f.exists():
        print("bajando", f.name)
        with urllib.request.urlopen(url, timeout=60) as r, open(f"{f}.parte", "wb") as s:
            shutil.copyfileobj(r, s)
        os.replace(f"{f}.parte", f)
    suma = hashlib.sha256(f.read_bytes()).hexdigest()
    sumas = dict(reversed(l.split()) for l in SUMAS.read_text().splitlines()) if SUMAS.exists() else {}
    if sumas.setdefault(f.name, suma) != suma:
        sys.exit(f"{f.name} no coincide con sumas.txt")
    SUMAS.write_text("".join(f"{v}  {k}\n" for k, v in sorted(sumas.items())))
    return f


def rueda(nombre):
    d = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/{nombre}/{PYSIDE}/json", timeout=60))
    return bajar(next(u["url"] for u in d["urls"] if u["filename"].endswith("win_amd64.whl")))


def python_y_qt():
    py = sal / "python"
    with zipfile.ZipFile(bajar(f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip")) as z:
        z.extractall(py)
    pth = next(py.glob("python*._pth"))
    pth.write_text(f"{pth.stem}.zip\n.\nLib\\site-packages\n..\\app\n")
    sitio = py / "Lib" / "site-packages"
    modulos = ("QtCore", "QtGui", "QtWidgets")
    dll = {f"Qt6{m[2:]}.dll" for m in modulos} | {"Qt6Svg.dll", "opengl32sw.dll"}
    for r in ("shiboken6", "pyside6_essentials"):
        with zipfile.ZipFile(rueda(r)) as z:
            for n in z.namelist():
                p = Path(n)
                dentro = n.split("/")[1:]
                if r == "pyside6_essentials" and p.parts[0] == "PySide6":
                    ok = (len(dentro) == 1 and (p.stem in modulos and p.suffix == ".pyd" or p.name in dll or p.suffix == ".py"
                                                or re.match(r"(pyside6\.|msvcp|vcruntime|concrt)", p.name)) or
                          dentro[0] == "plugins" and dentro[1] in ("platforms", "styles", "imageformats", "iconengines") or
                          n.endswith("translations/qtbase_es.qm") or dentro[0] == "support")
                    if not ok or p.name in ("qwebp.dll", "qtiff.dll", "qpdf.dll", "opengl32sw.dll"):
                        continue
                elif p.suffix in (".lib", ".pyi", ".h"):
                    continue
                z.extract(n, sitio)


def poppler():
    """pdftocairo y solo las bibliotecas que de verdad carga."""
    dest = sal / "app" / "poppler"
    dest.mkdir(parents=True)
    with zipfile.ZipFile(bajar(f"https://github.com/oschwartz10612/poppler-windows/releases/download/v{POPPLER}/Release-{POPPLER}.zip")) as z:
        esta = {Path(n).name.lower(): n for n in z.namelist() if "/bin/" in n and not n.endswith("/")}
        faltan, hechas = ["pdftocairo.exe"], set()
        while faltan:
            n = faltan.pop()
            if n in hechas or n not in esta:
                continue
            hechas.add(n)
            datos = z.read(esta[n])
            (dest / Path(esta[n]).name).write_bytes(datos)
            faltan += [m.decode().lower() for m in set(re.findall(rb"[A-Za-z0-9_+.\-]+\.dll", datos, re.I))]


def latex():
    """Un TeX mínimo: el motor, el preámbulo ya cargado y los archivos que leen las gráficas."""
    tex = sal / "app" / "tex"
    dist = tex / "texmf-dist"
    bin_ = tex / "bin" / "windows"
    bin_.mkdir(parents=True)
    for n in ("pdftex", "kpathsea"):
        with tarfile.open(bajar(f"{TEXLIVE}/{n}.windows.tar.xz")) as t:
            for m in t.getmembers():
                if Path(m.name).name in ("pdftex.exe", "pdftex.dll", "kpathsealibw64.dll", "msvcp140.dll", "msvcr100.dll"):
                    (bin_ / Path(m.name).name).write_bytes(t.extractfile(m).read())
    def donde(n):
        return Path(subprocess.run(["kpsewhich", n], capture_output=True, text=True).stdout.strip())

    # PGF y PGFPlots completos, porque cargan piezas según lo que tenga la gráfica
    for ancla, sube in (("pgfplots.code.tex", "pgfplots"), ("pgfcore.code.tex", "pgf")):
        d = donde(ancla)
        while d.name != sube:
            d = d.parent
        shutil.copytree(d, dist / "tex" / "generic" / sube, dirs_exist_ok=True)
    dist_tex = dist / "tex" / "latex"
    dist_tex.mkdir(parents=True)
    for d in ("base", "lm", "amsfonts"):
        for f in donde({"base": "article.cls", "lm": "lmodern.sty", "amsfonts": "umsa.fd"}[d]).parent.glob("*.fd"):
            shutil.copy(f, dist_tex)
    # letras: Latin Modern en las codificaciones que se usan, y los símbolos de Computer Modern
    fuentes = set()
    lm = donde("ec-lmr10.tfm").parent
    fuentes |= {f for f in lm.glob("*.tfm") if re.match(r"(ec|ts1|rm|lmmi|lmsy|lmex)", f.name)}
    for d in ("cmr10.tfm", "msam10.tfm"):
        fuentes |= set(donde(d).parent.glob("*.tfm"))
    # el mapa se reduce a esas letras, y de él salen los .pfb y .enc
    nombres, lineas, pedidas = {f.stem for f in fuentes}, [], set()
    for l in donde("pdftex.map").read_text(errors="replace").splitlines():
        if l and l.split()[0] in nombres:
            lineas.append(l)
            pedidas |= set(re.findall(r"[\w\-]+\.(?:pfb|enc)", l))
    fuentes |= {Path(x) for x in subprocess.run(["kpsewhich", *sorted(pedidas)], capture_output=True, text=True).stdout.splitlines()}
    (dist / "fonts").mkdir()
    for f in fuentes:
        if f.is_file():
            shutil.copy(f, dist / "fonts")
    (dist / "fonts" / "pdftex.map").write_text("\n".join(lineas) + "\n")
    # y lo que LaTeX lee al empezar el documento, según un ejemplo con de todo
    gen = trabajo / "generado" / "ejemplo"
    shutil.rmtree(gen, ignore_errors=True)
    gen.mkdir(parents=True)
    (gen / "m.png").write_bytes(motor.mapa.png(2, 1, [[0, 1]], [(255, 0, 0), (0, 0, 255)]))
    (gen / "e.tex").write_text(motor.PREAMBULO + "\n" + EJEMPLO, encoding="utf-8")
    correr("pdflatex", "-recorder", "-interaction=batchmode", "-halt-on-error", "e.tex", cwd=gen, stdout=subprocess.DEVNULL)
    for l in (gen / "e.fls").read_text().splitlines():
        p = Path(l[6:])
        if l.startswith("INPUT /") and p.suffix not in (".fmt", ".cnf", ".map", ".tfm", ".pfb", ".enc", ".vf"):
            if not any((dist / "tex").rglob(p.name)):
                print("  además", p.name)
                shutil.copy(p, dist_tex)
    (dist / "web2c").mkdir()
    (dist / "web2c" / "texmf.cnf").write_text("""\
TEXMFROOT = $SELFAUTOPARENT
TEXMFDIST = $TEXMFROOT/texmf-dist
TEXMF = $TEXMFDIST
TEXINPUTS = .;$TEXMFDIST/tex//
TEXFORMATS = .;$TEXMFROOT
TFMFONTS = .;$TEXMFDIST/fonts//
T1FONTS = .;$TEXMFDIST/fonts//
ENCFONTS = .;$TEXMFDIST/fonts//
TEXFONTMAPS = .;$TEXMFDIST/fonts//
VFFONTS = .;$TEXMFDIST/fonts//
TEXPOOL = .;$TEXMFDIST/web2c
WEB2C = $TEXMFDIST/web2c
MKTEXTFM = 0
MKTEXPK = 0
command_line_encoding = utf-8
shell_escape = f
openout_any = p
openin_any = a
parse_first_line = f
file_line_error_style = t
main_memory = 5000000
font_mem_size = 8000000
font_max = 9000
hash_extra = 600000
pool_size = 6250000
string_vacancies = 90000
max_strings = 500000
pool_free = 47500
buf_size = 200000
trie_size = 1100000
hyph_size = 8191
nest_size = 1000
max_in_open = 15
param_size = 20000
save_size = 200000
stack_size = 10000
""")
    preambulo(tex)


def preambulo(tex):
    """Precarga el preámbulo con el pdfTeX de Windows en Wine, porque no lee los que se hacen en Linux."""
    gen = trabajo / "generado" / "tex"
    shutil.rmtree(gen, ignore_errors=True)
    for d in ("linux", "archivos", "windows"):
        (gen / d).mkdir(parents=True)
    # primero en Linux, solo para saber qué archivos se leen
    (gen / "linux" / "pre.tex").write_text(motor.PREAMBULO + "\\dump\n", encoding="utf-8")
    pasos = (["-ini", "-etex", "-jobname=pdflatex", "pdflatex.ini"], ["-ini", "-jobname=pre", "&pdflatex", "pre.tex"])
    for a in pasos:
        correr("pdftex", "-progname=pdflatex", "-recorder", "-interaction=batchmode", *a, cwd=gen / "linux", stdout=subprocess.DEVNULL)
    for fls in (gen / "linux").glob("*.fls"):
        for l in fls.read_text().splitlines():
            if l.startswith("INPUT /") and not l.endswith((".fmt", ".cnf")):
                shutil.copy(l[6:], gen / "archivos")
    shutil.copy(gen / "linux" / "pre.tex", gen / "windows")
    entorno = {**os.environ, "WINEPREFIX": str(trabajo / "wine"), "WINEDEBUG": "-all", "WINEDLLOVERRIDES": "mscoree,mshtml=", "DISPLAY": "", "WAYLAND_DISPLAY": "",
               "TEXINPUTS": ".;../archivos", "TFMFONTS": ".;../archivos", "TEXFONTMAPS": ".;../archivos", "TEXFORMATS": "."}
    for a in pasos:
        r = subprocess.run(["wine", tex / "bin" / "windows" / "pdftex.exe", "-progname=pdflatex", "-interaction=batchmode", *a], cwd=gen / "windows", env=entorno,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
    if not (gen / "windows" / "pre.fmt").exists():
        sys.exit("No se pudo precargar el preámbulo:\n" + r.stdout.decode(errors="replace")[-2000:])
    shutil.copy(gen / "windows" / "pre.fmt", tex)


def compilar():
    app = sal / "app"
    zig = shutil.which("zig")
    zig = [zig] if zig else [sys.executable, "-m", "ziglang"]
    destino = ["-target", "x86_64-windows-gnu", "-O2", "-s"]
    gen = trabajo / "generado"
    gen.mkdir(exist_ok=True)
    texto = (RAIZ / "liborigin" / "config.h.in").read_text()
    for k, v in {"PROJECT_VERSION_MAJOR": 3, "PROJECT_VERSION_MINOR": 0, "PROJECT_VERSION_PATCH": 4, "PROJECT_VERSION": "3.0.4"}.items():
        texto = re.sub(rf"[@$]\{{?(?:liborigin_|LIBORIGIN_)?{k}\}}?@?", str(v), texto)
    texto = re.sub(r"#cmakedefine\s+(\w+).*", r"/* #undef \1 */", texto)
    if re.search(r"@\w+@|\$\{", texto):
        sys.exit("config.h.in cambió, revisa compilar()")
    (gen / "config.h").write_text(texto)
    lib = RAIZ / "liborigin"
    correr(*zig, "c++", *destino, "-std=c++17", f"-I{gen}", f"-I{lib}", RAIZ / "leer_opj.cpp",
           *(lib / f"{n}.cpp" for n in ("OriginFile", "OriginParser", "OriginAnyParser")), "-o", app / "leer_opj.exe", stderr=subprocess.DEVNULL)
    correr("magick", "-background", "none", "-density", "384", RAIZ / "icono.svg", "-define", "icon:auto-resize=256,64,48,32,16", gen / "icono.ico")
    (gen / "icono.rc").write_text('1 ICON "icono.ico"\n')
    correr(*zig, "rc", "icono.rc", "icono.res", cwd=gen)
    c = Path(__file__).with_name("lanzador.c")
    correr(*zig, "cc", *destino, "-DVENTANA", "-Wl,--subsystem,windows", c, gen / "icono.res", "-o", sal / "Orizuru.exe")
    correr(*zig, "cc", *destino, c, gen / "icono.res", "-o", sal / "orizuru-consola.exe")
    for basura in [*sal.glob("*.pdb"), *app.glob("*.pdb")]:
        basura.unlink()


def principal():
    bajadas.mkdir(parents=True, exist_ok=True)
    if sal.exists():
        shutil.rmtree(sal)
    (sal / "app").mkdir(parents=True)
    for f in ("motor.py", "idioma.py", "leer_opju.py", "mapa.py", "ejes.py", "ventana.py", "orizuru", "icono.svg"):
        shutil.copy(RAIZ / f, sal / "app")
    shutil.copy(RAIZ / "LICENSE", sal / "LICENSE.txt")
    # con fin de línea de Windows
    for f in ("LEEME.txt", "README.txt"):
        (sal / f).write_text(Path(__file__).with_name(f).read_text(encoding="utf-8"), encoding="utf-8-sig", newline="\r\n")
    for paso in (compilar, python_y_qt, poppler, latex):
        print(paso.__name__)
        paso()
    for d in sorted(sal.iterdir()) + sorted((sal / "app").iterdir()):
        print(f"{sum(f.stat().st_size for f in ([d] if d.is_file() else d.rglob('*')) if f.is_file()) / 1e6:7.1f} MB  {d.relative_to(sal)}")
    if "--sin-comprimir" not in sys.argv:
        z = shutil.make_archive(str(sal), "zip", sal.parent, sal.name)
        print(f"{os.path.getsize(z) / 1e6:7.1f} MB  {z}")


if __name__ == "__main__":
    principal()
