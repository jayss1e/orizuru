# SPDX-License-Identifier: GPL-3.0-or-later
"""Idioma de los mensajes. El texto en español es la clave, y EN tiene su traducción.

Se usa el idioma del sistema: español si está en español, y si no, inglés. Se cambia con --idioma o --lang, o con ORIZURU_LANG=es o en."""
import os
import sys


def del_sistema():
    for v in ("ORIZURU_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        if x := os.environ.get(v):
            if v in ("LC_ALL", "LC_MESSAGES", "LANG") and x.split(".")[0] not in ("C", "POSIX") and os.environ.get("LANGUAGE"):
                x = os.environ["LANGUAGE"]  # la lista de preferencia manda sobre las demás
            return "es" if x.lower().startswith("es") else "en"
    if os.name == "nt":
        import ctypes
        return "es" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x0A else "en"
    if sys.platform == "darwin":
        import subprocess
        try:
            r = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=5).stdout
            return "es" if r.strip(' ("\n').startswith("es") else "en"
        except (OSError, subprocess.SubprocessError):
            pass
    return "en"


actual = del_sistema()


def usar(idioma):
    global actual
    actual = idioma


def di(s, *datos):
    """El texto en el idioma actual, con los datos en sus lugares {0}, {1}..."""
    if actual == "en":
        s = EN.get(s, s)
    return s.format(*datos) if datos else s


EN = {
    # lectura
    "es un .opju que este convertidor no entiende ({0}).\n  Se puede convertir con Origin Viewer, el visor gratuito de Origin para Windows:\n  abre ahí el archivo y usa File > Save Project As > OPJ. Ese .opj ya se puede convertir aquí.":
        "this .opju file could not be understood ({0}).\n  Origin Viewer, the free viewer for Windows, can convert it:\n  open the file there and use File > Save Project As > OPJ. That .opj can be converted here.",
    "Origin 2018 o posterior": "Origin 2018 or later",
    "no parece un proyecto de Origin": "this does not look like an Origin project",
    "el lector tardó demasiado, el archivo puede estar dañado": "the reader took too long, the file may be damaged",
    "el lector falló con código {0}": "the reader failed with code {0}",
    "liborigin no pudo leer el archivo": "liborigin could not read the file",
    "liborigin falló": "liborigin failed",
    "entero demasiado largo": "integer too long",
    "se acaba el archivo": "unexpected end of file",
    "tramo de largo imposible": "run with an impossible length",
    "tramo de tipo {0:#x}": "run of type {0:#x}",
    "texto demasiado largo": "text too long",
    "texto comprimido dañado": "damaged compressed text",
    "texto de otro largo": "text of the wrong length",
    "sin registro": "missing record",
    "columna de tipo {0}": "column of type {0}",
    "grupo de clase {0} en la fila {1} de {2}": "group of class {0} at row {1} of {2}",
    "más valores que filas": "more values than rows",
    "el grupo no suma": "group does not add up",
    "el tamaño no coincide": "size mismatch",
    "sin bloque de textos": "missing text block",
    "bloque de textos desconocido": "unknown text block",
    "lugar de texto imposible": "impossible text position",
    "el archivo está cortado o dañado": "the file is truncated or damaged",
    "no se encontró ninguna columna que se pueda leer": "no readable columns were found",
    "{0} celdas están enmascaradas en Origin, sus valores van en las tablas pero no en las gráficas: {1}{2}":
        "{0} masked cells in Origin, their values are kept in the tables but not drawn in the graphs: {1}{2}",
    "{0} hojas tienen tablas de resultados de Origin que solo enlazan a otras hojas, esas columnas se omiten":
        "{0} sheets with Origin result tables that only link to other sheets, those columns are skipped",
    "{0} celdas tenían una fórmula sin su resultado, se calcularon aquí": "{0} cells had a formula without its result, they were calculated here",
    "las gráficas están dañadas y no se pudieron leer": "the graphs are damaged and could not be read",
    "los datos de {0} vienen de un archivo externo y Origin no los guardó en el proyecto": "the data of {0} comes from an external file and Origin did not save it in the project",
    "no se pudieron leer {0} columnas: {1}{2}": "{0} columns could not be read: {1}{2}",
    # gráficas
    "forma no reconocida": "unknown shape",
    "diagrama de caja": "box chart",
    "gráfica 3D": "3D graph",
    "superficie 3D": "3D surface",
    "mapa de calor": "heat map",
    "mapa de color o contornos": "colour map or contour",
    "tipo {0}": "type {0}",
    "polar": "polar",
    "ternaria": "ternary",
    "es una gráfica 3D, no se convierte": "3D graphs are not converted",
    "no tiene curvas": "it has no curves",
    "el mapa de la capa {0} no se dibuja, no se encontraron sus datos en el archivo": "the map in layer {0} is not drawn, its data was not found in the file",
    "la función {0} no se pudo dibujar: {1}": "function {0} could not be drawn: {1}",
    "la curva {0} no tiene columna X, aquí va por número de renglón y casi toda queda fuera de los ejes, conviene revisarla":
        "curve {0} has no X column, so row numbers are used and most of it falls outside the axes, please check it",
    "curva {0} de la capa {1} omitida ({2}, {3} {4}/{5})": "curve {0} in layer {1} skipped ({2}, {3} {4}/{5})",
    "la curva {0} va rellena hasta otra curva, aquí sale sin relleno": "curve {0} is filled down to another curve, here it has no fill",
    "la curva {0} tiene un color por punto, aquí sale de un solo color": "curve {0} has one colour per point, here it has a single colour",
    "la capa {0} es {1} con una escala que aquí no se dibuja": "layer {0} is {1}, with a scale that cannot be drawn here",
    "curva {0} de la capa {1} omitida, no se puede en una gráfica {2}": "curve {0} in layer {1} skipped, its type is not supported in a {2} graph",
    "las barras de error no salen en una gráfica {0}": "error bars are not drawn in a {0} graph",
    "un eje tiene un corte que aquí no sale": "an axis has a break that is not drawn here",
    "los vectores de la curva {0} no salen con este tipo de eje": "the vectors of curve {0} are not drawn with this type of axis",
    "la curva {0} va desplazada en Origin, aquí sale con sus valores reales": "curve {0} is offset in Origin, here it has its real values",
    "histograma sin datos numéricos en la capa {0}": "histogram without numeric data in layer {0}",
    "la curva {0} tiene puntos muy lejos de los ejes, ahí se corta la línea": "curve {0} has points very far from the axes, the line is cut there",
    "la curva {0} de la capa {1} queda fuera de los ejes": "curve {0} in layer {1} falls outside the axes",
    ", en Origin puede ir con un desfase": ", it may have an offset in Origin",
    "la curva {0} tiene {1} puntos y se simplificó, con diferencias de hasta {2:.1f} pt": "curve {0} has {1} points and was simplified, with differences of up to {2:.1f} pt",
    "parece que en Origin las curvas van apiladas con un desfase, aquí salen con sus valores reales": "the curves seem to be stacked with an offset in Origin, here they have their real values",
    "la escala del eje {0} (tipo {1}) sale lineal": "the scale of the {0} axis (type {1}) is drawn as linear",
    "y {0} más como la anterior": "and {0} more like the previous one",
    "la carpeta del programa tiene letras que LaTeX no acepta en este Windows, muévela a otra, por ejemplo C:\\orizuru":
        "the program folder has characters that LaTeX cannot use on this Windows, move it somewhere else, such as C:\\orizuru",
    "este LaTeX no tiene letras de otros alfabetos, salen como ?": "this LaTeX has no fonts for other alphabets, those letters appear as ?",
    "LaTeX falló, el detalle está en {0}": "LaTeX failed, see {0} for details",
    "falta pdftocairo, de Poppler, para hacer el {0}": "pdftocairo, from Poppler, is needed to create the {0}",
    # formatos
    "Excel, una pestaña por hoja": "Excel, one tab per sheet",
    "texto separado por comas": "comma-separated text",
    "texto con las columnas alineadas, para leerlo": "text with aligned columns, easy to read",
    "texto separado por tabuladores, para otros programas": "tab-separated text, for other programs",
    "columnas separadas por espacios, para gnuplot, PGFPlots o C": "space-separated columns, for gnuplot, PGFPlots or C",
    "todo el proyecto, para programar": "the whole project, for scripting",
    "gráficas en PDF": "graphs as PDF",
    "gráficas como imagen": "graphs as images",
    "gráficas vectoriales para web o Inkscape": "vector graphs for the web or Inkscape",
    "gráficas en PGFPlots, editables": "graphs in PGFPlots, editable",
    # lo que se crea
    "{0}_convertido": "{0}_converted",
    "graficas": "graphs",
    "notas.txt": "notes.txt",
    "sin_nombre": "unnamed",
    "== Función {0} ==\ny = {1}, de {2} a {3}\n": "== Function {0} ==\ny = {1}, from {2} to {3}\n",
    "== Función {0} ==\ny = {1}\n": "== Function {0} ==\ny = {1}\n",
    "== Matriz {0} ==\nX de {1} a {2}, Y de {3} a {4}\n": "== Matrix {0} ==\nX from {1} to {2}, Y from {3} to {4}\n",
    "== Registro de resultados ==\n": "== Results log ==\n",
    # terminal
    "la hoja": "sheet",
    "la gráfica": "graph",
    "no existe {0} «{1}», usa --lista para ver lo que hay": "there is no {0} named \"{1}\", use --list to see what the file contains",
    "  matriz {0}: {1} × {2}": "  matrix {0}: {1} × {2}",
    "  hoja {0}: {1} filas": "  sheet {0}: {1} rows",
    "  gráfica {0}": "  graph {0}",
    "  nota {0}": "  note {0}",
    "¿A qué formatos lo convierto?": "Which formats do you want?",
    "Números o nombres separados por comas, «todo», o Enter para los marcados con *: ": "Numbers or names separated by commas, \"all\", or Enter for those marked with *: ",
    "formato desconocido: {0}. Hay: {1}, todo": "unknown format: {0}. Available: {1}, all",
    "aviso:": "warning:",
    "  aviso: {0}": "  warning: {0}",
    "\n    aviso: {0}": "\n    warning: {0}",
    "  aviso: {0} tiene fechas u horas que no se entienden, salen como el número interno de Origin": "  warning: {0} has dates or times that could not be understood, they appear as Origin's internal number",
    "  aviso: {0} no cabe completa en Excel ({1} filas), usa csv para tenerla toda": "  warning: {0} does not fit in Excel ({1} rows), use csv to get all of it",
    "  {0} hojas: {1}": "  sheets ({0}): {1}",
    "ningún formato de datos elegido": "no data format chosen",
    "no convertida": "not converted",
    "ninguna hoja tiene esas columnas": "no sheet has those columns",
    "Falta compilar el lector: cd {0} && cmake -B build && cmake --build build --target leer_opj": "The reader is not built yet: cd {0} && cmake -B build && cmake --build build --target leer_opj",
    "La ventana necesita PySide6 ({0}). El comando funciona sin él, mira orizuru --ayuda": "The window needs PySide6 ({0}). The command works without it, see orizuru --help",
    "\nCancelado": "\nCancelled",
    "Convierte archivos .opj y .opju de Origin. Sin argumentos abre la ventana, y sin -f pregunta a qué formatos.":
        "Convert Origin .opj and .opju files. Without arguments it opens the window, and without -f it asks for the formats.",
    "formatos:": "formats:",
    "ejemplos:": "examples:",
    "archivo.opj": "file.opj",
    "LISTA": "LIST",
    "CARPETA": "FOLDER",
    "muestra esta ayuda": "show this help",
    "abre el archivo en la ventana": "open the file in the window",
    "formatos separados por comas, o «todo»": "formats separated by commas, or \"all\"",
    "solo muestra lo que contiene el archivo": "only list the contents of the file",
    "dónde dejar el resultado (normalmente, junto al archivo)": "where to save the result (next to the file by default)",
    "solo estas hojas, por nombre o etiqueta": "only these sheets, by name or label",
    "solo estas columnas, por letra o nombre": "only these columns, by letter or name",
    "solo estas gráficas": "only these graphs",
    "coma decimal en csv, txt y tsv, y punto y coma como separador del csv": "decimal comma in csv, txt and tsv, with semicolons as the csv separator",
    "resolución de los PNG (300)": "resolution of the PNG files (300)",
    "de los textos viejos de Windows (cp1252, cp1251 para cirílico...)": "encoding of old Windows texts (cp1252, cp1251 for Cyrillic...)",
    "idioma de los mensajes, es o en (normalmente, el del sistema)": "language of the messages, es or en (the system language by default)",
    # ventana
    "Abrir…": "Open…",
    "Ningún archivo abierto": "No file open",
    "Qué convertir": "What to convert",
    "Cuánto": "Size",
    "Arrastra aquí un archivo .opj o .opju\no ábrelo con el botón de arriba": "Drop an .opj or .opju file here\nor open it with the button above",
    "Datos": "Data",
    "Gráficas": "Graphs",
    "Todo el proyecto, para programar. Incluye también lo que no esté marcado a la izquierda.": "The whole project, for scripting. It also includes whatever is unchecked on the left.",
    "Coma decimal en CSV, TXT y TSV": "Decimal comma in CSV, TXT and TSV",
    " ppp": " dpi",
    "Resolución de los PNG": "PNG resolution",
    "Se va a crear": "Files to create",
    "Tamaño": "Size",
    "Junto al archivo original": "Next to the original file",
    "Cambiar…": "Change…",
    "Guardar en": "Save in",
    "Convertir": "Convert",
    "Abrir carpeta": "Open folder",
    "Proyectos de Origin (*.opj *.OPJ *.opju)": "Origin projects (*.opj *.OPJ *.opju)",
    "Todos (*)": "All files (*)",
    "Abrir proyecto de Origin": "Open Origin project",
    "Leyendo…": "Reading…",
    "No se pudo abrir {0}\n\n{1}": "Could not open {0}\n\n{1}",
    "<br>Aviso: {0}": "<br>Warning: {0}",
    "Hojas de datos": "Data sheets",
    "{0}\nFórmula: {1}": "{0}\nFormula: {1}",
    "Notas": "Notes",
    "El archivo se leyó, pero no tiene hojas ni gráficas.": "The file was read, but it has no sheets or graphs.",
    "No se pudo preparar la vista: {0}": "Could not prepare the preview: {0}",
    " · dibujando {0}…": " · drawing {0}…",
    "No hay nada que crear: marca algo a la izquierda y un formato.": "Nothing to create: check something on the left and a format.",
    "Elige un elemento de la lista para verlo.": "Choose an item from the list to see it.",
    "No hay columnas marcadas, esta hoja no se va a convertir.": "No columns are checked, this sheet will not be converted.",
    "Dibujando…": "Drawing…",
    "Esta gráfica no se puede convertir:\n": "This graph cannot be converted:\n",
    "\n… (el archivo sigue, aquí solo se ve el principio)": "\n… (the file continues, only the beginning is shown here)",
    "Convirtiendo…": "Converting…",
    "No se pudo convertir: {0}": "Could not convert: {0}",
    "Listo: {0} ({1}) en {2}": "Done: {0} ({1}) in {2}",
    ", con {0}": ", with {0}",
    "hoja": "sheet", "hojas": "sheets",
    "gráfica": "graph", "gráficas": "graphs",
    "fila": "row", "filas": "rows",
    "curva": "curve", "curvas": "curves",
    "archivo": "file", "archivos": "files",
    "aviso": "warning", "avisos": "warnings",
}
