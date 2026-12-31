# <img src="icono.svg" width="72" align="center" alt=""> Orizuru

*[English](README.en.md)*

Una orizuru es la grulla de papel: una hoja que se vuelve figura. Este programa convierte proyectos de Origin (`.opj` y `.opju`) a Excel, CSV y otros formatos sin tener Origin. También recupera las gráficas en PDF, PNG, SVG y **LaTeX editable** (PGFPlots). Funciona en Linux, con ventana o por comandos, en español o en inglés.

![Vista previa de una gráfica](capturas/grafica.png)

## Qué hace

- **Datos:** `xlsx`, `csv`, `txt`, `tsv`, `dat` y `json`, con nombres, unidades, fechas y fórmulas de las columnas. También matrices, notas y el registro de resultados.
- **Gráficas:** `pdf`, `png`, `svg` y `tex`, con ejes, leyendas, textos, varias capas, doble eje, mapas de color, contornos y diagramas de caja.
- **Vista previa real:** la ventana enseña los archivos que se van a crear, con su contenido y su tamaño. Las gráficas que ves son las mismas que se guardan.
- **Curvas grandes:** LaTeX recibe solo los puntos que cambian el dibujo. Los archivos de datos siempre llevan todos.

![Elegir hojas y columnas](capturas/datos.png)

## En qué se distingue

Ya hay otros programas libres que leen archivos de Origin, y según lo que necesites te puede convenir más uno de ellos:

- [LabPlot](https://labplot.org) importa proyectos de Origin, con gráficas. Es lo mejor si quieres seguir analizando los datos ahí.
- [Exodus](https://github.com/john-athan/exodus) abre, edita y guarda proyectos `.opj` y `.opju`, con gráficas, en Mac, Windows y el navegador. Es lo mejor si quieres seguir trabajando en el mismo archivo.
- [Altaxo](https://github.com/Altaxo/Altaxo) es un programa de análisis para Windows que importa los datos de `.opj` y `.opju`.
- [quantized](https://github.com/pquarterman17/quantized) es un programa de análisis que lee `.opj` y `.opju`, con gráficas, y convierte los datos a CSV y Excel. Está en inglés y también documenta el formato.
- [origin_data_rescue](https://github.com/iliya-radulov/origin_data_rescue) saca los números a CSV, también de `.opju` y de gráficas pegadas en Word o PowerPoint.
- [Ropj](https://github.com/aitap/Ropj) lee los datos desde R.

Este es un convertidor directo: abres el archivo, eliges hojas, columnas, gráficas y formatos, ves cómo queda y lo guardas. Lo que no encontré en otro es que recupere las gráficas como código de PGFPlots, listo para editar y meter en una tesis o un artículo.

## Instalación

Hace falta Python 3.10 o posterior, CMake y un compilador de C++17. Lo demás es opcional:

- **PySide6**, para la ventana.
- **TeX Live con PGFPlots** (`pdflatex`) y **Poppler** (`pdftocairo`), para las gráficas.

Estos comandos instalan todo, también lo opcional.

**Arch Linux**

```bash
sudo pacman -S --needed git cmake gcc python pyside6 poppler texlive-latexextra texlive-pictures texlive-fontsrecommended
```

**Ubuntu 26.04 y Debian 13**

```bash
sudo apt install git build-essential cmake python3 python3-pyside6.qtwidgets poppler-utils lmodern texlive-latex-extra texlive-pictures texlive-fonts-recommended
```

**Ubuntu 24.04**

```bash
sudo apt install git build-essential cmake python3 python3-pip libxcb-cursor0 poppler-utils lmodern texlive-latex-extra texlive-pictures texlive-fonts-recommended
pip install --user --break-system-packages PySide6
```

Ubuntu 24.04 no tiene PySide6 en sus paquetes, por eso se instala con `pip`, solo para tu usuario. Si no necesitas la ventana, sáltate ese paso.

**Fedora**

```bash
sudo dnf install git cmake gcc-c++ python3 python3-pyside6 poppler-utils texlive-latex texlive-standalone texlive-pgfplots texlive-lm texlive-collection-fontsrecommended
```

**openSUSE Tumbleweed**

```bash
sudo zypper install git cmake gcc-c++ python3 python3-pyside6 poppler-tools texlive-latex texlive-standalone texlive-pgfplots texlive-lm
```

Después, en cualquier distribución, para descargar, compilar e instalar en tu carpeta personal:

```bash
git clone https://github.com/jayss1e/orizuru
cd orizuru
cmake -B build
cmake --build build
ctest --test-dir build
cmake --install build --prefix ~/.local
```

`~/.local/bin` debe estar en tu `PATH`. Si el comando `orizuru` no aparece, cierra sesión y vuelve a entrar. Para abrir los `.opj` con doble clic:

```bash
update-mime-database ~/.local/share/mime
update-desktop-database ~/.local/share/applications
```

## Uso

```bash
orizuru                       # abre la ventana
orizuru -g datos.opj          # abre el archivo en la ventana
orizuru datos.opj             # pregunta a qué formatos
orizuru datos.opj -l          # muestra lo que contiene
orizuru datos.opj -f xlsx,pdf
orizuru datos.opj -f csv --hojas Book1,Book3 --columnas A,F
orizuru *.opj -f todo -o ~/salida
```

El resultado queda en `datos_convertido/`. Nunca se escribe encima de una conversión anterior. Todas las opciones están en `orizuru --ayuda`. El comando anterior, `convertir-opj`, sigue funcionando.

El idioma es el del sistema: español si está en español, y si no, inglés. Para elegirlo se usa `--idioma es` o `--idioma en`, o la variable `ORIZURU_LANG`. Los nombres de las opciones sirven en los dos idiomas.

## Límites

- OriginLab no documenta el formato `.opju`, y aquí se lee con lo que se dedujo comparando archivos, descrito en [FORMATO.md](FORMATO.md). Se ha probado con 447 archivos públicos de ese formato, pero conviene revisar los datos. Si algo no sale, [Origin Viewer](https://www.originlab.com/viewer), gratuito y para Windows, puede guardar el archivo como `.opj`.
- Las gráficas 3D se omiten, con un aviso.
- De las polares, ternarias, vectores y cajas de media con su desviación hay muy pocos archivos para comparar, conviene revisarlas. Los vectores solo salen en los `.opju`.
- Los rellenos entre dos curvas salen en los `.opju`, y en los `.opj` según el archivo. Si no se puede, se avisa.
- Si un eje tiene dos cortes, puede salir solo uno.
- Un punto suelto al que se le cambió el aspecto a mano sale como los demás de su curva.
- El tercer y el cuarto eje Y se enciman con los otros.
- Las imágenes pegadas dentro de una gráfica no salen.
- El texto en chino, japonés, coreano o cirílico necesita las fuentes de esos idiomas en LaTeX. Sin ellas sale `?`, con un aviso.
- En nubes de más de 5000 puntos la gráfica se simplifica y se avisa cuánto.

Se ha probado con archivos `.opj` de Origin 7 a 9.95 y con `.opju` de Origin 2018 en adelante. **Si tienes un archivo que falle o que tenga algo de esta lista, abre un issue.** Los archivos de muestra son lo que más ayuda, siempre que puedas compartirlos.

## Créditos y licencia

La lectura de los archivos es de [liborigin](https://github.com/gerlachs/liborigin), incluida en `liborigin/` (versión `b848dc5`, sin sus pruebas), con cambios pequeños para leer también las celdas enmascaradas, algunas fechas y los registros de cada gráfica. Los archivos `.opj` de `pruebas/muestras/` vienen del mismo proyecto.

La lectura de los `.opju` está en `leer_opju.py`, y el formato se describe en [FORMATO.md](FORMATO.md). La forma en que van comprimidos los números se tomó de las notas de [origin_data_rescue](https://github.com/iliya-radulov/origin_data_rescue), de I. Radulov (licencia MIT), y de las de [quantized](https://github.com/pquarterman17/quantized) (licencia Apache 2.0) salió dónde están el desfase de las curvas, las celdas enmascaradas, el relleno entre curvas y las columnas de los vectores. Lo que se guarda de cada gráfica se lee en los mismos lugares que describe liborigin para los `.opj`.

En `pruebas/muestras/`, `textos-y-hojas.opju` es de Sikora y otros, [10.5281/zenodo.7622612](https://doi.org/10.5281/zenodo.7622612), y `puntos-y-errores.opju` es de Meyer y otros, [10.5281/zenodo.5091658](https://doi.org/10.5281/zenodo.5091658). Los dos tienen licencia CC BY 4.0 y van sin cambios salvo el nombre.

El logo es de jayss1e y va con la misma licencia.

Licencia GPL 3 o posterior. Origin es una marca de OriginLab Corporation. Este proyecto no tiene relación con esa empresa.
