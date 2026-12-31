# <img src="icono.svg" width="72" align="center" alt=""> Orizuru

*[Español](README.md)*

An orizuru is the paper crane: a sheet that becomes a figure. This program converts Origin projects (`.opj` and `.opju`) to Excel, CSV and other formats without Origin. It also recovers the graphs as PDF, PNG, SVG and **editable LaTeX** (PGFPlots). It runs on Linux, with a window or from the command line. The interface is in English or Spanish, depending on your system.

![Graph preview](capturas/graph.png)

## Features

- **Data:** `xlsx`, `csv`, `txt`, `tsv`, `dat` and `json`, with column names, units, dates and formulas. Matrices, notes and the results log are included too.
- **Graphs:** `pdf`, `png`, `svg` and `tex`, with axes, legends, text labels, multiple layers, double axes, colour maps, contours and box charts.
- **Real preview:** the window shows the files that will be created, with their content and size. The graphs you see are the ones that get saved.
- **Large curves:** LaTeX only receives the points that change the drawing. Data files always contain all of them.

![Choosing sheets and columns](capturas/data.png)

## How it differs

Other free programs read Origin files, and one of them may suit you better:

- [LabPlot](https://labplot.org) imports Origin projects, graphs included. It is the best choice if you want to keep analysing the data there.
- [Exodus](https://github.com/john-athan/exodus) opens, edits and saves `.opj` and `.opju` projects, graphs included, on Mac, Windows and in the browser. It is the best choice if you want to keep working on the same file.
- [Altaxo](https://github.com/Altaxo/Altaxo) is an analysis program for Windows that imports the data of `.opj` and `.opju` files.
- [quantized](https://github.com/pquarterman17/quantized) is an analysis program that reads `.opj` and `.opju` files, graphs included, and converts the data to CSV and Excel. It also documents the format.
- [origin_data_rescue](https://github.com/iliya-radulov/origin_data_rescue) extracts the numbers to CSV, also from `.opju` files and from graphs embedded in Word or PowerPoint.
- [Ropj](https://github.com/aitap/Ropj) reads the data from R.

This one is a direct converter: open the file, choose sheets, columns, graphs and formats, see the result and save it. What I did not find elsewhere is recovering the graphs as PGFPlots code, ready to edit and use in a thesis or paper.

## Installation

You need Python 3.10 or later, CMake and a C++17 compiler. Optional: PySide6 for the window, and TeX Live with PGFPlots plus Poppler (`pdftocairo`) for the graphs.

These commands install everything, including the optional parts.

**Arch Linux**

```bash
sudo pacman -S --needed git cmake gcc python pyside6 poppler texlive-latexextra texlive-pictures texlive-fontsrecommended
```

**Ubuntu 26.04 and Debian 13**

```bash
sudo apt install git build-essential cmake python3 python3-pyside6.qtwidgets poppler-utils lmodern texlive-latex-extra texlive-pictures texlive-fonts-recommended
```

**Ubuntu 24.04**

```bash
sudo apt install git build-essential cmake python3 python3-pip libxcb-cursor0 poppler-utils lmodern texlive-latex-extra texlive-pictures texlive-fonts-recommended
pip install --user --break-system-packages PySide6
```

Ubuntu 24.04 does not package PySide6, so it is installed with `pip`, only for your user. Skip that step if you do not need the window.

**Fedora**

```bash
sudo dnf install git cmake gcc-c++ python3 python3-pyside6 poppler-utils texlive-latex texlive-standalone texlive-pgfplots texlive-lm texlive-collection-fontsrecommended
```

**openSUSE Tumbleweed**

```bash
sudo zypper install git cmake gcc-c++ python3 python3-pyside6 poppler-tools texlive-latex texlive-standalone texlive-pgfplots texlive-lm
```

Then, on any distribution, download, build and install it in your home folder:

```bash
git clone https://github.com/jayss1e/orizuru
cd orizuru
cmake -B build
cmake --build build
ctest --test-dir build
cmake --install build --prefix ~/.local
```

`~/.local/bin` must be in your `PATH`. If the `orizuru` command is not found, log out and back in. To open `.opj` files with a double click:

```bash
update-mime-database ~/.local/share/mime
update-desktop-database ~/.local/share/applications
```

## Usage

```bash
orizuru                       # open the window
orizuru data.opj -l           # list the contents
orizuru -g data.opj           # open the file in the window
orizuru data.opj              # ask for the formats
orizuru data.opj -f xlsx,pdf
orizuru data.opj -f csv --sheets Book1,Book3 --columns A,F
orizuru *.opj -f all -o ~/output
```

Output goes to `data_converted/`. Earlier conversions are never overwritten. All the options are in `orizuru --help`.

The language is taken from the system. To choose it, use `--lang en` or `--lang es`, or set the `ORIZURU_LANG` variable, which also applies to the window. The options work in both languages. The keys inside the `json` file are always in Spanish.

## Limitations

- OriginLab does not document the `.opju` format. It is read here using what was worked out by comparing files, described in [FORMATO.en.md](FORMATO.en.md). It has been tested with 447 public files of that format, but check your data. If something is missing, the free [Origin Viewer](https://www.originlab.com/viewer) for Windows can save the file as `.opj`.
- 3D graphs are skipped, with a warning.
- There were very few files to compare polar, ternary and vector graphs, or box charts showing the mean and its deviation, so check those. Vectors are only drawn from `.opju` files.
- Fills between two curves are drawn from `.opju` files, and from `.opj` files depending on the file. If it cannot be done, there is a warning.
- If an axis has two breaks, only one may be drawn.
- A single point whose look was changed by hand is drawn like the rest of its curve.
- Third and fourth Y axes overlap the others.
- Pictures pasted inside a graph are left out.
- Chinese, Japanese, Korean or Cyrillic text needs the LaTeX fonts for those scripts. Without them it is written as `?`, with a warning.
- Scatter plots with more than 5000 points are simplified, and the warning says by how much.

Tested with `.opj` files from Origin 7 to 9.95 and `.opju` files from Origin 2018 onwards. If you have a file that fails, or one with a feature from this list, please open an issue. Sample files you are allowed to share help the most.

## Credits and license

Files are read by [liborigin](https://github.com/gerlachs/liborigin), bundled in `liborigin/` (commit `b848dc5`, without its tests), with small changes to also read masked cells, some dates and the records of each graph. The `.opj` files in `pruebas/muestras/` come from the same project.

`.opju` files are read by `leer_opju.py`, and [FORMATO.en.md](FORMATO.en.md) describes the format. How the numbers are compressed was taken from the notes of [origin_data_rescue](https://github.com/iliya-radulov/origin_data_rescue) by I. Radulov (MIT license), and the notes of [quantized](https://github.com/pquarterman17/quantized) (Apache 2.0 license) gave the location of the curve offset, the masked cells, the fill between curves and the columns of vector graphs. Graph settings are read from the same positions liborigin describes for `.opj` files.

In `pruebas/muestras/`, `textos-y-hojas.opju` is by Sikora et al., [10.5281/zenodo.7622612](https://doi.org/10.5281/zenodo.7622612), and `puntos-y-errores.opju` is by Meyer et al., [10.5281/zenodo.5091658](https://doi.org/10.5281/zenodo.5091658). Both are licensed CC BY 4.0 and unchanged except for their names.

The logo is by jayss1e, under the same license.

GPL 3 or later. Origin is a trademark of OriginLab Corporation. This project is not affiliated with it.
