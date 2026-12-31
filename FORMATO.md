# El formato `.opju`

*[English](FORMATO.en.md)*

Notas sobre cómo guarda Origin sus proyectos desde la versión 2018. OriginLab no publica esta descripción, así que todo lo que sigue se dedujo de archivos y puede tener errores. El código que lo usa está en [`leer_opju.py`](leer_opju.py).

## De dónde sale

Este no es el primer trabajo sobre el formato:

- [origin_data_rescue](https://github.com/iliya-radulov/origin_data_rescue), de I. Radulov, describe las columnas de números. **De sus notas se tomó la compresión de los números**, incluido el uso de FPC.
- [quantized](https://github.com/pquarterman17/quantized) tiene la [descripción más amplia](https://github.com/pquarterman17/quantized/blob/main/docs/origin_project_format.md) que conocemos, de `.opj` y `.opju`, comparada en parte con Origin. **De sus notas se tomó el desfase de las curvas**, y confirman que el último renglón de una curva no se incluye. Lo demás se escribió sin consultarlas, y falta comparar las dos descripciones.
- [Altaxo](https://github.com/Altaxo/Altaxo) también lee `.opju` y [describe sus partes](https://github.com/Altaxo/Altaxo/blob/master/Altaxo/Core/Serialization/Origin/Opju/OriginOpjuFileStructure.md), sobre todo las hojas, las matrices y las notas. Tampoco se usó aquí.
- [liborigin](https://github.com/gerlachs/liborigin) describe las estructuras del `.opj`. El `.opju` usa casi las mismas, y de ahí sale el significado de la mayoría de los campos de las gráficas.

Lo demás, como las celdas de texto, la relación entre curvas y columnas, los mapas de color y las cajas, se obtuvo aquí comparando 447 archivos públicos con las miniaturas PNG que Origin guarda dentro. Algunas miniaturas son más viejas que los datos, así que una diferencia no siempre es un error.

## Piezas básicas

Los números de varios bytes van con el menos significativo primero. El archivo empieza con el texto `CPYUA` y la versión.

**Entero variable.** Siete bits por byte, primero los bajos. El bit alto indica que sigue otro byte.

**Ceros comprimidos.** Casi todas las estructuras van así:

| Byte | Significado |
|---|---|
| `00` | fin |
| `01` a `7F` | siguen esos bytes tal cual |
| `80` a `BF` | (byte − `80` + 3) ceros |
| `C0` a `FF` | el byte siguiente, repetido (byte − `C0` + 3) veces |

Por ejemplo, `03 41 42 43 82 C1 20 00` es `ABC`, cinco ceros y cuatro espacios.

**Bloques.** `80`, el largo comprimido y el contenido en ceros comprimidos, sin `00` final. O bien `81`, el largo original, el largo comprimido y el contenido en LZ4. Los largos son enteros variables.

## Datos

Primero van los conjuntos de datos y después las ventanas. Cada conjunto lleva un byte con el largo de su nombre y el nombre, `Libro_Columna` o `Libro_Columna@hoja`. Las matrices llevan solo el nombre del libro. Si el nombre tiene tres letras iguales seguidas, también va en ceros comprimidos.

Tras el nombre hay una ficha en ceros comprimidos y luego:

1. Un `00`, o 26 bytes que empiezan con `18 18` y siete ceros. En estos, el entero de 8 bytes en la posición 9 es el tamaño de lo que sigue.
2. El tipo, `04` o `05`, y el número de filas como entero variable.
3. Los valores, por grupos.

Un grupo es `FF FF`, cuántos valores tiene y su clase. Sin `FF FF` tiene un solo valor. La clase `00` es de números, la `01` de textos y la `03` de números con alguna marca que no entendemos. Si toda la columna es de números, los tramos van seguidos, sin grupos.

Las funciones, como `y = 2*x`, también van aquí. Su nombre suele ser `F1`, `F2` y así, y tras los 26 bytes está `05 01` y la fórmula, que acaba en `00`.

### Tramos de números

Un entero variable `L` y un tipo. El tramo tiene (`L` + 1) / 2 valores, sin decimales y al menos uno.

| Tipo | Contenido |
|---|---|
| `0C` | números comprimidos con FPC, con tablas de 4096 entradas |
| `64` | ceros |
| `65` | celdas vacías |
| 9k + 8 | un solo valor repetido, del que se guardan sus k bytes altos |

El valor −1.23456789 × 10⁻³⁰⁰ también es una celda vacía.

### Tramos de textos

Igual que los de números, `L` da cuántos valores hay. Si es impar van todos, si es par va uno que se repite. Cada valor es un lugar dentro del bloque de textos, contado desde 1, y 0 es una celda vacía.

El bloque viene después, tras `_MSER_STRINGS_PSET 05 01`: un entero variable con su tamaño, el largo original en 4 bytes y el contenido en LZ4. Ya descomprimido tiene un encabezado de 24 bytes que empieza con `77 11 11 11`, y los textos en UTF-8 separados por `00`. Si las celdas son fórmulas, sus resultados van antes de este bloque.

El último byte de la ficha puede avisar de otra forma. Con `9B` y `9D` cada texto va ahí mismo, tras su largo. Con `98` la columna entera es una lista de largo y texto. No siempre se cumple, y el lector prueba las otras formas si la primera falla.

## Ventanas

Cada ventana es una serie de bloques. Se distinguen por su tamaño y su contenido:

| Qué es | Tamaño | Cómo se reconoce |
|---|---|---|
| Ventana | 190 a 300 | `00 00` y su nombre |
| Capa u hoja | 350 a 460 | por lo que hay justo antes |
| Rótulo | 125 a 200 | su nombre en `46` |
| Columna | 500 a 600 | empieza con `10` |
| Eje | 500 a 600 | empieza con `11`, seis por cada eje |
| Curva | 512 a 522 | empieza con `01` |

Los tamaños están en decimal. Las posiciones, aquí y en lo que sigue, van en hexadecimal y se cuentan ya sin comprimir.

### Qué columna usa cada curva

Los conjuntos se numeran desde 1 en el orden del archivo, contando los repetidos, las matrices, las funciones y los auxiliares (`CS_…`, `VM…`). La columna lleva ese número en `04` y el de su X en `23`. La curva también, en los mismos lugares. Si la curva tiene 0 en `23` se usa la X de la columna, y si tampoco tiene, el número de renglón.

Con ese número se sabe además a qué hoja pertenece cada conjunto. El número tras la `@` no basta, porque queda con huecos cuando se borran hojas.

### Capa

| Posición | Contenido |
|---|---|
| `0F`, `17`, `1F` | mínimo, máximo y paso del eje X |
| `38` | escala del eje X |
| `3A`, `42`, `4A` | mínimo, máximo y paso del eje Y |
| `63` | escala del eje Y |
| `2B`, `52` | columnas y filas, si es una matriz |
| `68` | bit `40`: ejes X y Y intercambiados |
| `71` | rectángulo, cuatro enteros de 2 bytes |
| `AA` | dos bits bajos: 1 polar, 2 ternaria |
| `FC` | bit `40`: apilado a 100 % |

Lo de polar y ternaria se vio en muy pocos archivos.

### Curva

| Posición | Contenido |
|---|---|
| `04`, `23` | número de su columna y de su X |
| `07`, `0B` | renglón en que empieza y renglón en que acaba, desde 0 y sin incluir el último. En una función, el segundo es el número de puntos |
| `12`, `15` | estilo y grosor de la línea |
| `14` | ancho de las cajas |
| `17`, `18`, `19` | símbolo, su interior y su tamaño |
| `1C`, `1E` | si va rellena y de qué forma |
| `26` | `21` si está oculta |
| `4C` | tipo de gráfica |
| `4D` | número de la X en los contornos de puntos sueltos, donde `23` es la Y |
| `C2`, `D2`, `D0` | color de relleno, color de borde y grosor del borde |
| `132`, `16A` | color del símbolo y de la línea |
| `1BA` | siempre 1, quizá la escala de X |
| `1C2`, `1CA` | escala y desfase de Y: Origin dibuja `y` × escala + desfase |
| `1D2`, `1DA` | inicio y paso de X cuando no hay columna X |

Los grosores y tamaños son enteros de 2 bytes y se dividen entre 500. Los cinco campos desde `1BA` son números de 8 bytes. La escala de Y solo se vio distinta de 1 en dos curvas, y no sabemos qué unidad usa el desfase en un eje logarítmico.

### Rótulos

El nombre dice para qué sirven: `XB`, `YL`, `XT` y `YR` son títulos de eje, `Legend` es la leyenda, `SPECTRUM1` la barra de color, y `X1`, `X2`, `Y1` y `Y2` el rango de una matriz. Un rótulo con el nombre de una columna guarda su fórmula. El bit `10` en `28` lo oculta. Tras el rótulo van dos bloques, y el texto está en el segundo.

`__BCO2` guarda las opciones de histogramas y diagramas de caja, en su segundo bloque:

| Posición | Contenido |
|---|---|
| `0D` | bigotes: 2 = 25 a 75 %, 4 = desviación estándar, 6 = 1.5 veces la caja, 7 = mínimo a máximo, `0B` = error estándar |
| `0E` | caja: 2 = 25 a 75 % |
| `10`, `20`, `28` | ancho de los intervalos del histograma, fin e inicio |
| `30` | coeficiente de los bigotes |
| `40` | bit `04`: se ven los puntos, bit `40`: se ven los atípicos |
| `42` | bit `80`: sin caja |
| `43` | bit `02`: barra con el promedio |

### Mapas de color

Los niveles van tras la curva, en ceros comprimidos que empiezan con `01 58 80 09 98 03 40 B3`. Dentro, `76 11 11 11` marca la tabla. A `10` bytes de ahí está el número de niveles, y a `AA` empiezan registros de `40` bytes. El tercero es el color por debajo del primer nivel, el cuarto el de los huecos, y desde el quinto van los niveles, con su color en `00` y su valor en `08`.

Una hoja vista como matriz se llama `VM…`. Sus opciones están en un XML comprimido con LZ4, tras `XFTHEME_PLOTVM`.

## Lo que falta

- Gráficas 3D, polares, ternarias y de vectores.
- Cortes de eje, flechas y figuras sueltas.
- Celdas enmascaradas, que siguen en los datos y Origin puede no dibujar.
- Color distinto en cada punto y relleno entre dos curvas.
- Cajas agrupadas y otros valores de `0E`.
- Las tablas de resultados que enlazan a otras hojas con `cell://`.

Si encuentras un error o tienes un archivo que no se lea bien, abre un issue.
