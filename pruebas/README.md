# Pruebas

Abren la web en un Chromium de verdad y comprueban lo que se ve, no lo que
debería verse. Cada una es un archivo suelto que se puede ejecutar solo.

## Ejecutarlas

Hace falta el sitio servido por HTTP (con `file://` el navegador no lee el JSON):

```bash
python3 -m http.server 8777          # desde la raíz del repo, en otra terminal
node pruebas/ejecutar.js             # las 22
node pruebas/ejecutar.js ranking     # solo las que contengan «ranking»
```

Tarda unos **3 minutos**. Termina con código 0 si pasan todas, 1 si falla
alguna y 2 si no encuentra el servidor.

Playwright solo hace falta para esto, no para la web:

```bash
cd pruebas && npm install
```

En los entornos de Claude Code, Chromium ya viene instalado en
`/opt/pw-browsers` y `entorno.js` lo encuentra solo. En otra máquina, si
Playwright no da con él: `CHROMIUM=/ruta/a/chrome node pruebas/ejecutar.js`.

## Comprobar lo que está publicado

Más de una vez el árbol local estaba bien y lo publicado no. Para probar contra
el sitio de verdad, se descargan sus archivos a una carpeta, se sirven en otro
puerto y se apunta ahí:

```bash
BASE=http://localhost:8778/ node pruebas/ejecutar.js
```

## Comprobar el Worker (a mano, fuera de las 22)

```bash
node pruebas/comprobar-worker.js
node pruebas/comprobar-worker.js https://aitor1393.github.io/ColeccionMangas/
```

Sale a internet de verdad y pregunta al proxy por la misma ficha dos veces, con
el id numérico de siempre y con el slug de la web nueva, para ver que `FI.traer`
—el camino que usa la web al enlazar una serie— entiende lo que le devuelve y
que las dos formas dan la misma ficha. **No está en la batería a propósito:**
serían peticiones a ListadoManga en cada ejecución, y los scrapers son educados
a conciencia. Se lanza cuando se vuelve a desplegar el Worker o cuando
ListadoManga cambia algo.

## Qué prueba cada una

| | |
|---|---|
| `humo` | que las cinco vistas pintan algo y no hay excepciones |
| `tomocero` | las series que empiezan por el tomo 0 |
| `lectura` | el filtro de leídas enteras / a medias / sin empezar |
| `filtros` | el buscador plegable de la biblioteca |
| `abandonadas` | marcarlas y filtrarlas |
| `titulos` | título y edición separados, y que se sigue pudiendo buscar por edición |
| `resumenorden` | que el resumen respeta la prioridad de Compras |
| `compras` | qué entra en Próximas compras y su orden manual |
| `precios` | estimados con descuento, precios a mano y el desglose |
| `coma` | la coma decimal en todos los campos de dinero |
| `arreglos` | el reparto de un importe entre varios tomos |
| `calendario` | próximas publicaciones (lista y rejilla) y el gasto oculto |
| `picker` | el buscador de ediciones de ListadoManga |
| `clave` | la contraseña de publicación, de punta a punta |
| `frescura` | el aviso de datos de ListadoManga sin actualizar |
| `portadas` | que cada serie usa la portada de SU edición |
| `ranking` | rúbrica, orden, duelos y alineación de las notas |
| `relectura` | releer sin perder lo ya leído |
| `capitulos` | capítulos por tomo y ediciones que juntan varios |
| `deseados` | la lista de deseos y de qué queda excluida |
| `publicar` | que no se pierdan cambios al publicar, y la copia de seguridad |
| `ficha` | que los dos parsers de ListadoManga siguen leyendo, y leen lo mismo |

## Al escribir una nueva

Cosas que ya han provocado rojos falsos:

**No fijes números que dependan de la colección.** «Espera 2 ediciones Maximum»
caduca en cuanto se añade la tercera. Comprueba la propiedad —que el orden no
suba, que los tres grupos sumen el total— y saca las cifras del propio modelo.
Cuidado también con lo que parece global y no lo es: `D.duelosPendientes()`
cuenta los de TODA la colección, así que una prueba que monta tres series
empatadas tiene que contar las parejas *de esas tres*, no las de todo el ranking,
o caduca a la siguiente nota que ponga el usuario.

**Si algo depende de la fecha, fija el reloj.** `page.clock.setFixedTime(new
Date('2026-12-05T10:00:00'))` antes del `goto` y la página se cree que es ese
día. La rejilla de Próximas se rompía solo en noviembre y en diciembre —los
meses «hoy + 1» y «hoy + 2» se salen del año—, así que una prueba que use el
día de hoy habría estado diez meses en verde mientras el fallo seguía ahí.
Recorre varias fechas, no una.

**Lo que viene de fuera, en `fijos/`.** `ficha-listadomanga.html` es una ficha de
ListadoManga recortada, con trozos de HTML de verdad: un tomo 0, uno con fecha
solo de mes, una portada censurada, una edición especial que repite número y un
pack sin número. Sirve para saber si el parseo sigue en pie sin salir a
Internet; para saber si la web ha cambiado está la Action, que sale en rojo.

**El navegador del entorno no sale a internet.** Para probar algo que pide datos
fuera, intercepta la petición con `page.route` y sírvela desde Node, que sí sale.
`puente-wikipedia.js` hace justo eso, y además guarda las respuestas en disco
porque Wikipedia corta el paso si le preguntas mucho de golpe.

Ojo con esa caché: cuando Wikipedia corta, no devuelve un error, devuelve un 200
con la lista de resultados vacía. Guardar esa respuesta deja la prueba en rojo
para siempre, diciendo que la serie no está en Wikipedia. Por eso las búsquedas
sin resultados no se cachean. Si una prueba de capítulos falla sin motivo,
`rm -rf pruebas/wkcache`.

Y el ruido de red externo —`gstatic`, `panini`, `listadomanga`— es del entorno,
no un fallo de la web: fíltralo.
