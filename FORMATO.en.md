# The `.opju` format

*[Español](FORMATO.md)*

Notes on how Origin has stored its projects since version 2018. OriginLab does not publish this description, so everything below was worked out from files and may contain mistakes. The code that uses it is in [`leer_opju.py`](leer_opju.py).

## Where this comes from

This is not the first work on the format:

- [origin_data_rescue](https://github.com/iliya-radulov/origin_data_rescue), by I. Radulov, describes the numeric columns. **The number compression was taken from its notes**, including the use of FPC.
- [quantized](https://github.com/pquarterman17/quantized) has the [most extensive description](https://github.com/pquarterman17/quantized/blob/main/docs/origin_project_format.md) we know of, for `.opj` and `.opju`, partly checked against Origin. **The curve offset, masked cells, fill between curves and vector columns were taken from its notes**, which also confirm that the last row of a curve is not included. The rest of the two descriptions has yet to be compared.
- [Altaxo](https://github.com/Altaxo/Altaxo) also reads `.opju` files and [describes their parts](https://github.com/Altaxo/Altaxo/blob/master/Altaxo/Core/Serialization/Origin/Opju/OriginOpjuFileStructure.md), mainly worksheets, matrices and notes. It was not used here either.
- [liborigin](https://github.com/gerlachs/liborigin) describes the `.opj` structures. The `.opju` format uses almost the same ones, and the meaning of most graph fields comes from there.

The rest, such as text cells, how curves relate to columns, colour maps and box charts, was obtained here by comparing 447 public files with the PNG thumbnails Origin stores in them. Some thumbnails are older than the data, so a difference is not always a mistake.

## Building blocks

Multi-byte numbers are little-endian. The file starts with the text `CPYUA` and the version.

**Variable-length integer.** Seven bits per byte, low bits first. The high bit means another byte follows.

**Compressed zeros.** Almost every structure is stored this way:

| Byte | Meaning |
|---|---|
| `00` | end |
| `01` to `7F` | that many bytes follow as they are |
| `80` to `BF` | (byte − `80` + 3) zeros |
| `C0` to `FF` | the next byte, repeated (byte − `C0` + 3) times |

For example, `03 41 42 43 82 C1 20 00` is `ABC`, five zeros and four spaces.

**Blocks.** `80`, the compressed length and the contents as compressed zeros, without the final `00`. Or `81`, the original length, the compressed length and the contents in LZ4. The lengths are variable-length integers.

## Data

Datasets come first, then the windows. Each dataset has one byte with the length of its name, and the name: `Book_Column` or `Book_Column@sheet`. Matrices only carry the book name. If the name has three equal letters in a row, it is also stored as compressed zeros.

After the name there is a header in compressed zeros, and then:

1. One `00`, or 26 bytes starting with `18 18` and seven zeros. In the latter, the 8-byte integer at position 9 is the size of what follows.
2. The type, `04` or `05`, and the number of rows as a variable-length integer.
3. The values, in groups.

A group is `FF FF`, how many values it has, and its class. Without `FF FF` it has a single value. Class `00` is numbers, `01` is text and `03` is numbers with some mark we do not understand. If the whole column is numeric, the runs follow one another without groups.

Functions, such as `y = 2*x`, are stored here too. They are usually named `F1`, `F2` and so on, and after the 26 bytes come `05 01` and the formula, ending in `00`.

### Runs of numbers

A variable-length integer `L` and a type. The run has (`L` + 1) / 2 values, rounded down and at least one.

| Type | Contents |
|---|---|
| `0C` | numbers compressed with FPC, with tables of 4096 entries |
| `64` | zeros |
| `65` | empty cells |
| 9k + 8 | a single repeated value, of which the k high bytes are stored |

The value −1.23456789 × 10⁻³⁰⁰ is also an empty cell.

### Runs of text

As with numbers, `L` gives the number of values. If it is odd all of them follow, if it is even there is one, repeated. Each value is a position in the text block, counted from 1, and 0 is an empty cell.

The block comes later, after `_MSER_STRINGS_PSET 05 01`: a variable-length integer with its size, the original length in 4 bytes and the contents in LZ4. Once decompressed it has a 24-byte header starting with `77 11 11 11`, and the texts in UTF-8 separated by `00`. If the cells are formulas, their results come before this block.

The last byte of the header can announce another layout. With `9B` and `9D` each text is stored in place, after its length. With `98` the whole column is a list of lengths and texts. This does not always hold, so the reader tries the other layouts if the first one fails.

### Masked cells

Three blocks follow the values, each with its length as a variable-length integer and a closing `0A`: additions, texts and mask. Once decompressed, the mask holds its own size at `04`, and from `28` one byte per row, which is 1 if the cell is masked. Origin keeps the value but does not draw it, and breaks the line there.

## Windows

Each window is a series of blocks, told apart by their size and contents:

| What it is | Size | How it is recognised |
|---|---|---|
| Window | 190 to 300 | `00 00` and its name |
| Layer or sheet | 350 to 460 | by what comes right before it |
| Label | 125 to 200 | its name at `46` |
| Column | 500 to 600 | starts with `10` |
| Axis | 500 to 600 | starts with `11`, six per axis |
| Curve | 512 to 522 | starts with `01` |

Sizes are decimal. Positions, here and below, are hexadecimal and refer to the uncompressed contents.

### Which column each curve uses

Datasets are numbered from 1 in file order, counting repeated ones, matrices, functions and auxiliary ones (`CS_…`, `VM…`). A column stores that number at `04` and the number of its X at `23`. So does a curve, in the same places. If a curve has 0 at `23`, the X of its column is used, and if there is none either, the row number.

That number also tells which sheet each dataset belongs to. The number after the `@` is not enough, because deleting sheets leaves gaps in it.

### Layer

| Position | Contents |
|---|---|
| `0F`, `17`, `1F` | minimum, maximum and step of the X axis |
| `38` | X axis scale |
| `3A`, `42`, `4A` | minimum, maximum and step of the Y axis |
| `63` | Y axis scale |
| `2B`, `52` | columns and rows, for a matrix |
| `68` | bit `40`: X and Y axes swapped |
| `71` | rectangle, four 2-byte integers |
| `AA` | two low bits: 1 polar, 2 ternary. Bit `20`: the angle starts at the top and grows clockwise |
| `FC` | bit `40`: stacked to 100 % |

Polar and ternary were seen in very few files. In a ternary graph, full X is at the top, full Y at the bottom left and full Z at the bottom right.

### Axis break

It is a 45-byte block. At `02` it holds 2 for the X axis and 4 for the Y axis, and bit `10` turns it off. Four 8-byte numbers follow: where it starts at `0B`, where it ends at `13`, the step after the break at `1B`, and at `23` the position of the break as a percentage of the axis length. A value of 50 there means the axis is shared in proportion to what is visible on each side.

### Curve

| Position | Contents |
|---|---|
| `04`, `23` | number of its column and of its X |
| `07`, `0B` | row where it starts and row where it ends, from 0 and excluding the last one. In a function, the second is the number of points |
| `12`, `15` | line style and width |
| `14` | box width |
| `17`, `18`, `19` | symbol, its interior and its size |
| `1C`, `1E` | whether it is filled, and how |
| `26` | `21` if hidden |
| `4C` | plot type |
| `4D` | number of the X in contours of scattered points, where `23` is the Y |
| `C2`, `D2`, `D0` | fill colour, border colour and border width |
| `C8`, `DA` | gradient direction, if the fill has one, and its second colour |
| `12E` | fill of an open symbol |
| `132`, `16A` | symbol colour and line colour |
| `9D`, `11E` | bit `02`: the fill has its own transparency, and how much, from 0 to 255 |
| `1BA` | always 1, perhaps the X scale factor |
| `1C2`, `1CA` | Y scale factor and offset: Origin draws `y` × factor + offset |
| `1D2`, `1DA` | start and step of X when there is no X column |

Widths and sizes are 2-byte integers divided by 500. The five fields from `1BA` are 8-byte numbers. The Y scale factor was other than 1 in only two curves, and we do not know the unit of the offset on a logarithmic axis.

A colour takes 4 bytes. If the last one is 1, the other three are red, green and blue. Colours that change with each point are recognised like this:

| Bytes | Colour of each point |
|---|---|
| `XX 00 40 00` | from the colour map and the column `XX` − `64` to the right of Y |
| `XX 00 08 00` | from the category in the column `XX` − `64` to the left of Y |
| `00 00 00 20` | one from the list per row |

After the curve there is a block of compressed zeros with whatever does not fit in it:

- `63 11 11 11`: a list of colours, with the count at `08` and the colours from `0C`. There can be several. One holding the numbers 0, 1, 2… is Origin's default.
- `46 11 11 11`: the other columns it uses, with the count at `0C` and then pairs of role and column number. In vector graphs, 13 and 14 are the X and Y of the arrow tip.
- The run `41 00 00 00 FC FF FF FF FC FF FF FF E2 E2 E2 01 D0 07 00 00 9A 99 99 3E`: at `2A` from its start, how many curves ahead the other edge of a fill is. Without this run it is the next one.

### Labels

The name tells what they are for: `XB`, `YL`, `XT` and `YR` are axis titles, `Legend` is the legend, `SPECTRUM1` the colour bar, and `X1`, `X2`, `Y1` and `Y2` the range of a matrix. A label named after a column holds its formula. Bit `10` at `28` hides it. Two blocks follow the label, and the text is in the second.

Lines and shapes are labels too. At `02`, ignoring bit `10`, they hold `21` for a rectangle or ellipse and `22` for a line. That bit means they go behind the data. At `28`, the two low bits tell what they are attached to: 0 the layer, 1 the page and 2 the data. The colour is at `6B` and the transparency, as a percentage, at `6F`. In the first block, a line has its points at `20` (X) and `40` (Y), and its arrowheads at `60` and `6C`.

`__BCO2` holds the options of histograms and box charts, in its second block:

| Position | Contents |
|---|---|
| `0D` | whiskers: 0 = none, 2 = 25 to 75 %, 4 = standard deviation, 6 = 1.5 times the box, 7 = minimum to maximum, `0B` = standard error |
| `0E` | box: 0 = standard error, 1 = standard deviation, 2 = 25 to 75 % |
| `10`, `20`, `28` | histogram bin width, end and start |
| `30` | whisker coefficient |
| `40` | bit `04`: points shown, bit `40`: outliers shown |
| `42` | bit `80`: no box |
| `43` | bit `02`: bar with the mean |
| `14A` | 0 = no box. Without whiskers either, only the mean is drawn |

### Colour maps

The levels come after the curve, as compressed zeros starting with `01 58 80 09 98 03 40 B3`. Inside, `76 11 11 11` marks the table. The number of levels is `10` bytes from there, and records of `40` bytes start at `AA`. The third is the colour below the first level, the fourth is the colour of gaps, and the levels start at the fifth, with their colour at `00` and their value at `08`.

A sheet viewed as a matrix is named `VM…`. Its options are in an XML compressed with LZ4, after `XFTHEME_PLOTVM`.

## What is missing

- 3D graphs.
- Where the second break of an axis is stored.
- Single points with their own look, embedded pictures and reference lines.
- Other values of `0D` and `0E`.
- Result tables that link to other sheets with `cell://`.

If you find a mistake or have a file that is not read correctly, please open an issue.
