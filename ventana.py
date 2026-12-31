# SPDX-License-Identifier: GPL-3.0-or-later
"""Ventana del convertidor: elegir qué, ver cómo queda y cuánto ocupa antes de convertir."""
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

from PySide6.QtCore import (QAbstractTableModel, QLibraryInfo, QObject, QRunnable, QSettings, QStandardPaths, Qt, QThreadPool, QTimer,
                            QTranslator, QUrl, Signal)
from PySide6.QtGui import QAction, QDesktopServices, QFont, QFontDatabase, QFontInfo, QIcon, QKeySequence, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QFileDialog, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMainWindow, QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QSplitter, QStackedWidget, QTabBar,
                               QTableView, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import idioma
import motor
from idioma import di

DATO = Qt.ItemDataRole.UserRole
ICONO = motor.AQUI / "icono.svg"


def tam(n):
    for u in ("B", "KB", "MB"):
        if n < 1000 or u == "MB":
            return f"{n:.0f} {u}" if u == "B" or n >= 100 else f"{n:.1f} {u}"
        n /= 1000


def plural(n, uno, varios):
    return f"{n} {di(uno if n == 1 else varios)}"


class Tarea(QRunnable):
    """Corre una función en otro hilo y avisa al terminar con (resultado, error)."""
    class Senales(QObject):
        fin = Signal(object, object)

    def __init__(self, f, al_terminar):
        super().__init__()
        self.f, self.s = f, Tarea.Senales()
        self.s.fin.connect(al_terminar)

    def run(self):
        try:
            r, e = self.f(), None
        except Exception as ex:
            if not isinstance(ex, (ValueError, OSError)):
                traceback.print_exc()
            r, e = None, ex
        try:
            self.s.fin.emit(r, e)
        except RuntimeError:
            pass  # la ventana ya se cerró


class Tabla(QAbstractTableModel):
    """La hoja tal como queda en Excel: encabezados arriba y datos abajo."""
    def __init__(self, enc, datos):
        super().__init__()
        self.enc, self.datos = enc, datos
        self.filas = len(enc) + max(map(len, datos), default=0)

    def rowCount(self, _=None):
        return self.filas

    def columnCount(self, _=None):
        return len(self.datos)

    def data(self, i, rol):
        f, c = i.row(), i.column()
        cab = f < len(self.enc)
        v = self.enc[f][c] if cab else self.datos[c][f - len(self.enc)] if f - len(self.enc) < len(self.datos[c]) else None
        if rol == Qt.ItemDataRole.DisplayRole:
            return "" if v is None else f"{v:.10g}" if isinstance(v, float) else str(v)
        if rol == Qt.ItemDataRole.ToolTipRole and v not in (None, ""):
            return str(v)
        if rol == Qt.ItemDataRole.FontRole and cab:
            n = QFont()
            n.setBold(True)
            return n
        if rol == Qt.ItemDataRole.TextAlignmentRole and motor.es_num(v):
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def headerData(self, n, orientacion, rol):
        if rol == Qt.ItemDataRole.DisplayRole:
            return motor.letra(n) if orientacion == Qt.Orientation.Horizontal else n + 1


class Imagen(QWidget):
    """Dibuja una imagen ajustada al espacio disponible."""
    def __init__(self):
        super().__init__()
        self.pix = QPixmap()

    def poner(self, ruta):
        self.pix = QPixmap(str(ruta))
        self.update()

    def paintEvent(self, _):
        if self.pix.isNull():
            return
        p = QPainter(self)
        r = self.devicePixelRatioF()
        q = self.pix.scaled(self.size() * r, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        q.setDevicePixelRatio(r)
        w, h = q.width() / r, q.height() / r
        p.drawPixmap(int((self.width() - w) / 2), int((self.height() - h) / 2), q)


class Ventana(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Orizuru")
        self.setWindowIcon(QIcon(str(ICONO)))
        self.setAcceptDrops(True)
        self.resize(1280, 780)
        self.ajustes = QSettings("orizuru", "ventana")
        self.hilos = QThreadPool(self)
        self.tareas = set()
        self.ruta = self.d = self.ultima = None
        self.tablas, self.columnas, self.g_listas = [], {}, {}
        self.vez = self.vez_g = 0
        self.ocupada = False
        self.tmp = Path(tempfile.mkdtemp(prefix="orizuru-"))
        self.espera = QTimer(self, singleShot=True, interval=250)
        self.espera.timeout.connect(self.ensayar)
        self.espera_g = QTimer(self, singleShot=True, interval=700)
        self.espera_g.timeout.connect(self.dibujar_todas)
        self.armar()
        self.actualizar_botones()

    # ---------- construcción ----------
    def armar(self):
        abrir = QPushButton(QIcon.fromTheme("document-open"), di("Abrir…"))
        abrir.clicked.connect(self.pedir_archivo)
        ac = QAction(self)
        ac.setShortcut(QKeySequence.StandardKey.Open)
        ac.triggered.connect(self.pedir_archivo)
        self.addAction(ac)
        self.nombre = QLabel(di("Ningún archivo abierto"))
        arriba = QHBoxLayout()
        arriba.addWidget(abrir)
        arriba.addWidget(self.nombre, 1)

        # izquierda: qué contiene
        self.arbol = QTreeWidget()
        self.arbol.setHeaderLabels([di("Qué convertir"), di("Cuánto")])
        self.arbol.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.arbol.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.arbol.header().setStretchLastSection(False)
        self.arbol.itemChanged.connect(lambda *_: self.espera.start())
        self.arbol.currentItemChanged.connect(lambda i, _: self.ver_contenido(i))

        # centro: cómo queda
        self.titulo = QLabel()
        self.titulo.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.mensaje = QLabel(di("Arrastra aquí un archivo .opj o .opju\no ábrelo con el botón de arriba"))
        self.mensaje.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mensaje.setWordWrap(True)
        self.tabla = QTableView()
        self.tabla.horizontalHeader().setDefaultSectionSize(150)
        self.tabla.verticalHeader().setDefaultSectionSize(24)
        self.pestanas = QTabBar()
        self.pestanas.setShape(QTabBar.Shape.RoundedSouth)
        self.pestanas.setExpanding(False)
        self.pestanas.currentChanged.connect(self.cambiar_pestana)
        caja = QWidget()
        v = QVBoxLayout(caja)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.tabla)
        v.addWidget(self.pestanas)
        self.caja_tabla = caja
        self.imagen = Imagen()
        self.texto = QPlainTextEdit(readOnly=True)
        self.texto.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        letra = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        if not QFontInfo(letra).fixedPitch():
            letra.setFamily("monospace")
            letra.setStyleHint(QFont.StyleHint.Monospace)
        self.texto.setFont(letra)
        self.vista = QStackedWidget()
        for w in (self.mensaje, caja, self.imagen, self.texto):
            self.vista.addWidget(w)
        centro = QWidget()
        v = QVBoxLayout(centro)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.titulo)
        v.addWidget(self.vista, 1)

        # derecha: a qué, cuánto y convertir
        guardados = str(self.ajustes.value("formatos", ",".join(motor.NORMALES))).split(",")
        self.casillas = {}
        derecha = QWidget()
        v = QVBoxLayout(derecha)
        v.setContentsMargins(0, 0, 0, 0)
        for tit, grupo in (("Datos", motor.DE_DATOS), ("Gráficas", motor.DE_GRAFICAS)):
            g = QGroupBox(di(tit))
            r = QGridLayout(g)
            for i, (f, explica) in enumerate(grupo.items()):
                explica = di(explica)
                c = self.casillas[f] = QCheckBox({"xlsx": "Excel", "tex": "LaTeX", "dat": "DAT"}.get(f, f.upper()))
                c.setToolTip(f"{explica[0].upper()}{explica[1:]}")
                c.setChecked(f in guardados)
                c.toggled.connect(lambda *_: self.espera.start())
                r.addWidget(c, i // 3, i % 3)
            v.addWidget(g)
        self.casillas["json"].setToolTip(di("Todo el proyecto, para programar. Incluye también lo que no esté marcado a la izquierda."))
        self.coma = QCheckBox(di("Coma decimal en CSV, TXT y TSV"))
        self.coma.setChecked(self.ajustes.value("coma", False, bool))
        self.coma.toggled.connect(lambda *_: self.espera.start())
        self.ppp = QSpinBox(minimum=50, maximum=1200, singleStep=50, suffix=di(" ppp"))
        self.ppp.setValue(self.ajustes.value("ppp", 300, int))
        self.ppp.valueChanged.connect(lambda *_: self.espera_g.start())
        r = QHBoxLayout()
        r.addWidget(QLabel(di("Resolución de los PNG")))
        r.addWidget(self.ppp)
        v.addWidget(self.coma)
        v.addLayout(r)
        self.archivos = QTreeWidget()
        self.archivos.setHeaderLabels([di("Se va a crear"), di("Tamaño")])
        self.archivos.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.archivos.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.archivos.header().setStretchLastSection(False)
        self.archivos.currentItemChanged.connect(lambda i, _: self.ver_archivo(i))
        self.arbol.itemClicked.connect(lambda i, _: self.ver_contenido(i))
        self.archivos.itemClicked.connect(lambda i, _: self.ver_archivo(i))
        v.addWidget(self.archivos, 1)
        self.total = QLabel()
        v.addWidget(self.total)
        self.destino = QLineEdit(placeholderText=di("Junto al archivo original"))
        self.destino.setClearButtonEnabled(True)
        otro = QPushButton(di("Cambiar…"))
        otro.clicked.connect(self.pedir_destino)
        r = QHBoxLayout()
        r.addWidget(QLabel(di("Guardar en")))
        r.addWidget(self.destino, 1)
        r.addWidget(otro)
        v.addLayout(r)
        self.boton = QPushButton(di("Convertir"))
        self.boton.setDefault(True)
        self.boton.setMinimumHeight(40)
        self.boton.clicked.connect(self.convertir)
        v.addWidget(self.boton)

        medio = QSplitter()
        for w, n in ((self.arbol, 310), (centro, 620), (derecha, 350)):
            medio.addWidget(w)
            medio.setStretchFactor(medio.count() - 1, 1 if w is centro else 0)
        medio.setSizes([310, 620, 350])
        medio.setChildrenCollapsible(False)

        self.estado = QLabel()
        self.estado.setWordWrap(True)
        self.barra = QProgressBar(maximum=0, textVisible=False)
        self.barra.setFixedWidth(140)
        self.barra.hide()
        self.ver_carpeta = QPushButton(QIcon.fromTheme("folder-open"), di("Abrir carpeta"))
        self.ver_carpeta.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.ultima))))
        self.ver_carpeta.hide()
        abajo = QHBoxLayout()
        abajo.addWidget(self.estado, 1)
        abajo.addWidget(self.barra)
        abajo.addWidget(self.ver_carpeta)

        todo = QWidget()
        v = QVBoxLayout(todo)
        v.addLayout(arriba)
        v.addWidget(medio, 1)
        v.addLayout(abajo)
        self.setCentralWidget(todo)

    def lanzar(self, f, al_terminar):
        def fin(r, e):
            self.tareas.discard(t)
            al_terminar(r, e)
        t = Tarea(f, fin)
        t.setAutoDelete(False)
        self.tareas.add(t)
        self.hilos.start(t)

    # ---------- abrir ----------
    def selector(self, titulo, carpeta, solo_carpetas=False):
        """Selector propio de Qt. El del sistema puede tardar segundos, porque a veces arranca otro programa."""
        if not self.dialogo:
            self.dialogo = QFileDialog(self)
            self.dialogo.setOption(QFileDialog.Option.DontUseNativeDialog, not motor.WINDOWS)
            self.dialogo.resize(860, 520)
            for x in self.dialogo.findChildren(QSplitter):
                x.setSizes([150, 700])
            L = QStandardPaths.StandardLocation
            sitios = [QStandardPaths.writableLocation(x) for x in (L.HomeLocation, L.DesktopLocation, L.DocumentsLocation, L.DownloadLocation)]
            self.dialogo.setSidebarUrls([QUrl.fromLocalFile(x) for x in dict.fromkeys(sitios) if x and Path(x).is_dir()])
        d = self.dialogo
        d.setWindowTitle(titulo)
        d.setOption(QFileDialog.Option.ShowDirsOnly, solo_carpetas)
        d.setFileMode(QFileDialog.FileMode.Directory if solo_carpetas else QFileDialog.FileMode.ExistingFile)
        if not solo_carpetas:
            d.setNameFilters([di("Proyectos de Origin (*.opj *.OPJ *.opju)"), di("Todos (*)")])
        d.setDirectory(carpeta)
        return d.selectedFiles()[0] if d.exec() and d.selectedFiles() else ""

    dialogo = None

    def pedir_archivo(self):
        inicio = str(self.ruta.parent if self.ruta else self.ajustes.value("carpeta", str(Path.home())))
        if r := self.selector(di("Abrir proyecto de Origin"), inicio):
            self.abrir(Path(r))

    def pedir_destino(self):
        if r := self.selector(di("Guardar en"), self.destino.text() or str(self.ruta.parent if self.ruta else Path.home()), True):
            self.destino.setText(r)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and not self.ocupada:
            e.acceptProposedAction()

    def dropEvent(self, e):
        rutas = [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        if rutas:
            self.abrir(rutas[0])

    def abrir(self, ruta):
        self.vez += 1
        self.vez_g += 1
        vez = self.vez
        self.ruta = self.d = None
        self.tablas, self.columnas, self.g_listas = [], {}, {}
        self.arbol.clear()
        self.archivos.clear()
        self.total.clear()
        self.titulo.clear()
        self.ver_carpeta.hide()
        self.nombre.setText(ruta.name)
        self.decir(di("Leyendo…"))
        self.estado.setText("")
        self.actualizar_botones()

        def listo(r, e):
            if vez != self.vez:
                return
            if e:
                self.decir(di("No se pudo abrir {0}\n\n{1}", ruta.name, e))
                return
            self.ruta = ruta.resolve()
            self.ajustes.setValue("carpeta", str(self.ruta.parent))
            self.d, self.tablas, self.columnas = r
            self.nombre.setText(f"<b>{ruta.name}</b> · {motor.version(self.d)} · {plural(len(self.tablas), 'hoja', 'hojas')}, {plural(len(self.d['graficas']), 'gráfica', 'gráficas')}"
                                + "".join(di("<br>Aviso: {0}", x) for x in self.d.get("avisos", ())))
            self.llenar()
            self.dibujar_todas()
        self.lanzar(lambda: motor.cargar(ruta, "cp1252"), listo)

    def llenar(self):
        self.arbol.blockSignals(True)
        marcable = Qt.ItemFlag.ItemIsUserCheckable

        def nodo(padre, textos, dato, grupo=False):
            i = QTreeWidgetItem(padre, textos)
            i.setFlags(i.flags() | marcable | (Qt.ItemFlag.ItemIsAutoTristate if grupo else Qt.ItemFlag(0)))
            i.setData(0, DATO, dato)
            i.setToolTip(0, textos[0])
            if not grupo:
                i.setCheckState(0, Qt.CheckState.Checked)
            return i
        if self.tablas:
            g = nodo(self.arbol, [di("Hojas de datos"), str(len(self.tablas))], None, True)
            for n, t in enumerate(self.tablas):
                if t["cols"] is None:
                    nodo(g, [t["nombre"], f"{len(t['matriz'][0]) if t['matriz'] else 0} × {len(t['matriz'])}"], ("hoja", n))
                    continue
                filas = max((len(c["datos"]) for c in t["cols"]), default=0)
                h = nodo(g, [t["nombre"], plural(filas, "fila", "filas")], ("hoja", n), bool(t["cols"]))
                for k, c in enumerate(t["cols"]):
                    i = nodo(h, [f"{c['nombre']}: {motor.titulo(c)}", ""], ("col", n, k))
                    if c["formula"]:
                        i.setToolTip(0, di("{0}\nFórmula: {1}", motor.titulo(c), c['formula']))
            g.setExpanded(True)
        if self.d["graficas"]:
            g = nodo(self.arbol, [di("Gráficas"), str(len(self.d["graficas"]))], None, True)
            for n, x in enumerate(self.d["graficas"]):
                nodo(g, [x["nombre"], plural(sum(len(c["curvas"]) for c in x["capas"]), "curva", "curvas")], ("graf", n))
            g.setExpanded(True)
        if motor.texto_notas(self.d):
            nodo(self.arbol, [di("Notas"), str(len(self.d["notas"]) or "")], ("notas",))
        self.arbol.blockSignals(False)
        primero = self.arbol.topLevelItem(0)
        if primero:
            self.arbol.setCurrentItem(primero.child(0) or primero)
        else:
            self.decir(di("El archivo se leyó, pero no tiene hojas ni gráficas."))

    # ---------- lo elegido ----------
    def nodos(self):
        pila = [self.arbol.topLevelItem(i) for i in range(self.arbol.topLevelItemCount())]
        while pila:
            i = pila.pop(0)
            yield i
            pila = [i.child(k) for k in range(i.childCount())] + pila

    def eleccion(self):
        hojas, cols, graf, notas = set(), {}, [], False
        for i in self.nodos():
            dato = i.data(0, DATO)
            if not dato or i.checkState(0) == Qt.CheckState.Unchecked:
                continue
            if dato[0] == "hoja":
                hojas.add(dato[1])
            elif dato[0] == "col":
                cols.setdefault(dato[1], []).append(dato[2])
            elif dato[0] == "graf":
                graf.append(self.d["graficas"][dato[1]])
            else:
                notas = True
        tablas = []
        for n in sorted(hojas):
            t = self.tablas[n]
            if t["cols"]:
                t = {**t, "cols": [t["cols"][k] for k in cols.get(n, [])]}
            tablas.append(t)
        return tablas, graf, notas, {f for f, c in self.casillas.items() if c.isChecked()}

    # ---------- ensayo: se hace de verdad en una carpeta temporal ----------
    def dibujar_todas(self):
        """Dibuja todas las gráficas en todos los formatos, para verlas y saber cuánto pesan."""
        if not self.d:
            return
        self.vez_g += 1
        vez, ppp = self.vez_g, self.ppp.value()
        self.ppp_listas = ppp
        self.g_listas = {}
        for n, g in enumerate(self.d["graficas"]):
            sitio = self.tmp / f"g{vez}_{n}"
            sitio.mkdir()

            def listo(r, e, n=n, sitio=sitio):
                if vez != self.vez_g:
                    shutil.rmtree(sitio, ignore_errors=True)
                    return
                hechos, avisos = r or ([], [str(e)])
                self.g_listas[n] = (sitio, hechos, avisos)
                actual = self.arbol.currentItem()
                if actual and actual.data(0, DATO) == ("graf", n) and self.mirando == "contenido":
                    self.ver_contenido(actual)
                self.espera.start()
            self.lanzar(lambda g=g, sitio=sitio: motor.hacer_grafica(g, sitio, self.columnas, set(motor.DE_GRAFICAS), ppp), listo)
        self.espera.start()

    def ensayar(self):
        if not self.d:
            return
        self.vez += 1
        vez = self.vez
        tablas, graf, notas, formatos = self.eleccion()
        d, columnas, stem, coma = self.d, self.columnas, self.ruta.stem, self.coma.isChecked()
        sitio = self.tmp / f"d{vez}"
        self.lanzar(lambda: motor.exportar(d, tablas, [], columnas, sitio, stem, formatos, coma, notas=notas, avisar=lambda _: None),
                    lambda _, e: self.mostrar_archivos(sitio, graf, formatos, e) if vez == self.vez else shutil.rmtree(sitio, ignore_errors=True))

    def mostrar_archivos(self, sitio, graf, formatos, error):
        if error:
            self.estado.setText(di("No se pudo preparar la vista: {0}", error))
            return
        previo = self.archivos.currentItem()
        previo = previo.data(0, DATO + 1) if previo else None
        plegadas = {self.archivos.topLevelItem(i).text(0) for i in range(self.archivos.topLevelItemCount()) if not self.archivos.topLevelItem(i).isExpanded()}
        lista = [(str(p.relative_to(sitio)), p) for p in sorted(sitio.rglob("*")) if p.is_file()]
        faltan = 0
        quiere = formatos & set(motor.DE_GRAFICAS)
        for n, g in enumerate(self.d["graficas"]):
            if g not in graf or not quiere:
                continue
            if n not in self.g_listas:
                faltan += 1
                continue
            for p in sorted(self.g_listas[n][0].iterdir()):
                ext = p.suffix[1:]
                if ext in quiere or (ext == "dat" and "tex" in quiere):
                    lista.append((f"{di('graficas')}/{p.name}", p))
        self.archivos.blockSignals(True)
        self.archivos.clear()
        grupos, suma = {}, 0
        for rel, p in lista:
            n = p.stat().st_size
            suma += n
            carpeta, _, nombre = rel.rpartition("/")
            padre = self.archivos
            if carpeta:
                if carpeta not in grupos:
                    grupos[carpeta] = QTreeWidgetItem(self.archivos, [f"{carpeta}/", ""])
                    grupos[carpeta].setExpanded(f"{carpeta}/" not in plegadas)
                padre = grupos[carpeta]
            i = QTreeWidgetItem(padre, [nombre, tam(n)])
            i.setTextAlignment(1, Qt.AlignmentFlag.AlignRight)
            i.setData(0, DATO, str(p))
            i.setData(0, DATO + 1, rel)
            if rel == previo:
                self.archivos.setCurrentItem(i)
        for c, i in grupos.items():
            i.setText(1, str(i.childCount()))
            i.setTextAlignment(1, Qt.AlignmentFlag.AlignRight)
        self.archivos.blockSignals(False)
        self.n_archivos = len(lista) + faltan
        self.total.setText(f"<b>{plural(len(lista), 'archivo', 'archivos')}, {tam(suma)}</b>" + (di(" · dibujando {0}…", plural(faltan, 'gráfica', 'gráficas')) if faltan else "")
                           if lista or faltan else di("No hay nada que crear: marca algo a la izquierda y un formato."))
        for v in self.tmp.glob("d*"):  # ensayos viejos
            if v != sitio:
                shutil.rmtree(v, ignore_errors=True)
        i = self.arbol.currentItem()
        if self.mirando == "archivo" and self.archivos.currentItem():
            self.ver_archivo(self.archivos.currentItem())
        elif i:
            self.ver_contenido(i)
        self.actualizar_botones()

    n_archivos = 0
    ppp_listas = None
    mirando = "contenido"

    def actualizar_botones(self):
        self.boton.setEnabled(bool(self.d) and self.n_archivos > 0 and not self.ocupada)

    # ---------- vista previa ----------
    def decir(self, t):
        self.mensaje.setText(t)
        self.vista.setCurrentWidget(self.mensaje)

    def poner_tabla(self, t, col=None):
        enc, datos, _ = motor.tabla_final(t)
        pos = self.tabla.verticalScrollBar().value(), self.tabla.horizontalScrollBar().value()
        viejo = self.tabla.model()
        self.modelo = Tabla(enc, datos)
        self.tabla.setModel(self.modelo)
        if viejo:
            viejo.deleteLater()
        if col is not None:
            self.tabla.selectColumn(col)
            self.tabla.scrollTo(self.modelo.index(0, col))
        else:
            self.tabla.verticalScrollBar().setValue(pos[0])
            self.tabla.horizontalScrollBar().setValue(pos[1])
        self.vista.setCurrentWidget(self.caja_tabla)

    def cambiar_pestana(self, n):
        if self.pestanas.isVisible() and 0 <= n < len(self.en_excel):
            self.poner_tabla(self.en_excel[n])

    def ver_contenido(self, i):
        if not i or not self.d:
            return
        self.mirando = "contenido"
        dato = i.data(0, DATO)
        self.pestanas.hide()
        if not dato:
            self.titulo.setText(f"<b>{i.text(0)}</b>")
            return self.decir(di("Elige un elemento de la lista para verlo."))
        if dato[0] in ("hoja", "col"):
            t = self.tablas[dato[1]]
            self.titulo.setText(f"<b>{t['nombre']}</b>")
            col = None
            if t["cols"]:
                hoja = i if dato[0] == "hoja" else i.parent()
                elegidas = [k for k in range(hoja.childCount()) if hoja.child(k).checkState(0) == Qt.CheckState.Checked]
                if not elegidas:
                    return self.decir(di("No hay columnas marcadas, esta hoja no se va a convertir."))
                if dato[0] == "col" and dato[2] in elegidas:
                    col = elegidas.index(dato[2])
                t = {**t, "cols": [t["cols"][k] for k in elegidas]}
            self.poner_tabla(t, col)
        elif dato[0] == "graf":
            self.ver_grafica(dato[1])
        else:
            self.titulo.setText(f"<b>{di('Notas')}</b>")
            self.poner_texto(motor.texto_notas(self.d))

    def ver_grafica(self, n):
        nombre = self.d["graficas"][n]["nombre"]
        if n not in self.g_listas:
            self.titulo.setText(f"<b>{nombre}</b>")
            return self.decir(di("Dibujando…"))
        sitio, _, avisos = self.g_listas[n]
        png = next((p for p in sitio.glob("*.png") if not p.stem.endswith("_mapa")), None)
        self.titulo.setText(f"<b>{nombre}</b>" + (f" · {'. '.join(avisos)}" if avisos and png else ""))
        self.titulo.setWordWrap(True)
        if png:
            self.imagen.poner(png)
            self.vista.setCurrentWidget(self.imagen)
        else:
            self.decir(di("Esta gráfica no se puede convertir:\n") + "\n".join(avisos))

    def poner_texto(self, t):
        self.texto.setPlainText(t)
        self.vista.setCurrentWidget(self.texto)

    def ver_archivo(self, i):
        if not i or not i.data(0, DATO):
            return
        self.mirando = "archivo"
        p = Path(i.data(0, DATO))
        self.pestanas.hide()
        self.titulo.setText(f"<b>{p.name}</b>")
        if not p.exists():
            return
        if p.suffix == ".xlsx":
            self.en_excel = self.eleccion()[0]
            self.pestanas.blockSignals(True)
            n = max(self.pestanas.currentIndex(), 0)
            while self.pestanas.count():
                self.pestanas.removeTab(0)
            for t in self.en_excel:
                self.pestanas.addTab(t["nombre"])
            n = min(n, len(self.en_excel) - 1)
            self.pestanas.setCurrentIndex(n)
            self.pestanas.blockSignals(False)
            self.pestanas.show()
            self.poner_tabla(self.en_excel[n])
        elif p.suffix in (".png", ".pdf", ".svg"):
            self.imagen.poner(next((q for q in p.parent.glob("*.png") if not q.stem.endswith("_mapa")), p))
            self.vista.setCurrentWidget(self.imagen)
        else:
            with p.open(encoding="utf-8", errors="replace") as f:
                t = f.read(200_000)
                sigue = bool(f.read(1))
            self.poner_texto(t + (di("\n… (el archivo sigue, aquí solo se ve el principio)") if sigue else ""))

    en_excel = []

    # ---------- convertir ----------
    def convertir(self):
        tablas, graf, notas, formatos = self.eleccion()
        raiz = Path(self.destino.text()).expanduser() if self.destino.text().strip() else self.ruta.parent
        base = motor.carpeta_nueva(raiz, self.ruta.stem)
        self.ajustes.setValue("formatos", ",".join(sorted(formatos)))
        self.ajustes.setValue("coma", self.coma.isChecked())
        self.ajustes.setValue("ppp", self.ppp.value())
        d, columnas, stem, coma, ppp = self.d, self.columnas, self.ruta.stem, self.coma.isChecked(), self.ppp.value()
        # lo que ya se dibujó para la vista previa se copia tal cual: es exactamente lo que se vio
        listas = {id(d["graficas"][n]): (sitio, av) for n, (sitio, hechos, av) in self.g_listas.items() if hechos} if ppp == self.ppp_listas else {}
        avisos = []
        self.ocupada = True
        self.actualizar_botones()
        self.barra.show()
        self.ver_carpeta.hide()
        self.estado.setText(di("Convirtiendo…"))

        def listo(_, e):
            self.ocupada = False
            self.barra.hide()
            self.actualizar_botones()
            if e:
                self.estado.setText(di("No se pudo convertir: {0}", e))
                return
            hechos = [p for p in base.rglob("*") if p.is_file()]
            n_av = sum(a.count(di("aviso:")) for a in avisos)
            self.ultima = base
            self.estado.setText(di("Listo: {0} ({1}) en {2}", plural(len(hechos), 'archivo', 'archivos'), tam(sum(p.stat().st_size for p in hechos)), base)
                                + (di(", con {0}", plural(n_av, 'aviso', 'avisos')) if n_av else ""))
            self.estado.setToolTip("\n".join(avisos))
            self.ver_carpeta.show()
        self.lanzar(lambda: motor.exportar(d, tablas, graf, columnas, base, stem, formatos, coma, ppp, notas, avisos.append, listas), listo)

    def closeEvent(self, e):
        self.hilos.clear()
        self.hilos.waitForDone(5000)
        shutil.rmtree(self.tmp, ignore_errors=True)
        super().closeEvent(e)


def en_espanol(app):
    """Los textos propios de Qt, como los del selector de archivos."""
    t = QTranslator(app)
    if t.load("qtbase_es", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(t)


def abrir(archivos):
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Orizuru")
    app.setDesktopFileName("orizuru")
    if idioma.actual == "es":
        en_espanol(app)
    ventanas = []
    for a in archivos or [None]:
        v = Ventana()
        v.show()
        if a:
            v.abrir(a)
        ventanas.append(v)
    return app.exec()
