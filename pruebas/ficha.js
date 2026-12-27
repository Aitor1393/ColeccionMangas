/* ============================================================
   ficha.js — que los dos parsers de ListadoManga sigan leyendo

   Hay dos: assets/js/ficha.js, que lee la ficha en el navegador a
   través del proxy, y scripts/actualizar_calendario.py, que la lee
   en la Action. Tienen que devolver lo mismo, y en diciembre de
   2026 ListadoManga rehízo la web entera y los dejó mudos a la vez:
   ni fechas, ni precios, ni portadas, y nada lo decía.

   Esta prueba les da la misma ficha guardada en fijos/ y compara
   las dos salidas entre sí y con lo que debe salir. No sale a
   Internet, así que vale para saber si el parseo sigue en pie,
   no si la web ha cambiado: de eso avisa la Action al salir en rojo.
   ============================================================ */
const { chromium } = require('playwright');
const { execFileSync } = require('child_process');
const path = require('path');
const { CHROMIUM } = require('./entorno.js');

const BASE = process.env.BASE || 'http://localhost:8777/';
const FIJO = 'pruebas/fijos/ficha-listadomanga.html';
const RAIZ = path.join(__dirname, '..');

(async () => {
  const b = await chromium.launch({ executablePath: CHROMIUM });
  const p = await b.newPage();
  const errores = [];
  p.on('pageerror', e => errores.push('EXCEPCIÓN: ' + e.message));
  const paso = async (n, fn) => {
    try { await fn(); console.log('✓ ' + n); }
    catch (e) { console.log('✗ ' + n + ' → ' + e.message); errores.push(n); }
  };

  await p.goto(BASE, { waitUntil: 'networkidle' });

  // La ficha, leída por el navegador con el mismo código que usa la web.
  const web = await p.evaluate(async (fijo) => {
    const r = await fetch(fijo);
    return FI.analizar(await r.text(), 'prueba-0test');
  }, FIJO);

  // Y leída por el script de la Action, sobre el mismo fichero.
  const py = JSON.parse(execFileSync('python3',
    ['-I', 'scripts/actualizar_calendario.py', '--analizar', FIJO],
    { cwd: RAIZ, encoding: 'utf-8', maxBuffer: 8 << 20 }));

  const igual = (a, b) => JSON.stringify(a) === JSON.stringify(b);

  await paso('saca los números que hay, sin colarse las ediciones especiales', async () => {
    const nums = web.numeros.map(n => n.numero);
    console.log('      → ' + JSON.stringify(nums));
    if (!igual(nums, [0, 1, 2, 15])) throw new Error('esperaba 0, 1, 2 y 15; salen ' + nums);
  });

  await paso('el tomo 0 existe y no se cuenta como el 1', async () => {
    const cero = web.numeros.find(n => n.numero === 0);
    if (!cero) throw new Error('no hay tomo 0');
    if (cero.fecha !== '2020-10-09') throw new Error('fecha del tomo 0: ' + cero.fecha);
  });

  await paso('la fecha sale del día y del mes, y se marca aproximada sin día', async () => {
    const dos = web.numeros.find(n => n.numero === 2);
    const uno = web.numeros.find(n => n.numero === 1);
    if (dos.fecha !== '2018-09-27' || dos.aproximada) {
      throw new Error('con día debería ser exacta: ' + dos.fecha + ' aprox=' + dos.aproximada);
    }
    if (uno.fecha !== '2018-08-01' || !uno.aproximada) {
      throw new Error('solo con mes debería anclarse al 1 y ser aproximada: ' +
        uno.fecha + ' aprox=' + uno.aproximada);
    }
  });

  await paso('de un número repetido se queda la edición normal, no la especial', async () => {
    // El 15 sale dos veces en la ficha: a 9,00 € la de siempre y a 19,95 € la
    // Edición Especial con novela. La cara iría a Próximas compras y mentiría.
    const quince = web.numeros.find(n => n.numero === 15);
    console.log('      → ' + quince.precio + ' €');
    if (quince.precio !== 9) throw new Error('precio del 15: ' + quince.precio + ' (esperaba 9)');
  });

  await paso('el precio con coma se lee como número', async () => {
    const dos = web.numeros.find(n => n.numero === 2);
    if (dos.precio !== 16.95) throw new Error('16,95 € se ha leído como ' + dos.precio);
  });

  await paso('una portada censurada también trae su imagen', async () => {
    const cero = web.numeros.find(n => n.numero === 0);
    if (!/^https:\/\/cdn\.listadomanga\.es\/\w+\.jpg$/.test(cero.portada)) {
      throw new Error('portada del tomo 0: ' + cero.portada);
    }
  });

  await paso('los puntos del título no lo parten', async () => {
    // «D·N·Angel» llevaba el mismo carácter con el que el <title> separa el
    // nombre del sitio, y de ahí salía la serie llamada «Angel».
    console.log('      → ' + web.titulo);
    if (web.titulo !== 'D·N·Angel (Edición Kanzenban)') {
      throw new Error('título: ' + web.titulo);
    }
  });

  await paso('lee la cabecera: editorial, sello, formato y total', async () => {
    if (web.editorial !== 'Panini Manga') throw new Error('editorial: ' + web.editorial);
    if (web.coleccion !== 'Panini Manga Shonen') throw new Error('sello: ' + web.coleccion);
    if (web.totalNumeros !== 37) throw new Error('totalNumeros: ' + web.totalNumeros);
    if (web.estado !== 'finalizada') throw new Error('estado: ' + web.estado);
    if (!/rústica/.test(web.formato)) throw new Error('formato: ' + web.formato);
  });

  await paso('la demografía sale de su propio campo', async () => {
    // Antes había que adivinarla del nombre del sello; ahora la ficha la dice.
    if (web.demografia !== 'shounen') throw new Error('demografía: ' + web.demografia);
  });

  await paso('la sinopsis llega entera y con las tildes bien', async () => {
    console.log('      → ' + web.sinopsis.slice(0, 60) + '…');
    // La web escribe algunos acentos sueltos: sin normalizar, «quinceañero»
    // son doce caracteres y una tilde suelta detrás de la n.
    if (!web.sinopsis.includes('quinceañero')) throw new Error('la ñ no está normalizada');
    if (!web.sinopsis.includes('MAXIMUM BLEACH')) throw new Error('la sinopsis se corta');
    if (/<|&#/.test(web.sinopsis)) throw new Error('quedan etiquetas o entidades');
  });

  await paso('el navegador y la Action leen exactamente lo mismo', async () => {
    const campos = ['titulo', 'editorial', 'coleccion', 'demografia', 'formato',
      'autor', 'totalNumeros', 'estado', 'sinopsis', 'portada'];
    const distintos = campos.filter(c => web[c] !== py[c]);
    if (distintos.length) {
      throw new Error(distintos.map(c =>
        c + ': web=' + JSON.stringify(web[c]) + ' python=' + JSON.stringify(py[c])).join(' · '));
    }
    if (!igual(web.numeros, py.numeros)) {
      throw new Error('los números no coinciden:\n  web=' + JSON.stringify(web.numeros) +
        '\n  python=' + JSON.stringify(py.numeros));
    }
    console.log('      → ' + web.numeros.length + ' números idénticos en los dos');
  });

  await paso('el id puede ser el número de antes o el slug de ahora', async () => {
    const urls = await p.evaluate(() => [FI.urlFicha('3000'), FI.urlFicha('bleach-maximum-3sp86')]);
    console.log('      → ' + urls.join('\n      → '));
    if (urls[0] !== 'https://www.listadomanga.es/coleccion.php?id=3000') {
      throw new Error('id numérico: ' + urls[0]);
    }
    if (urls[1] !== 'https://www.listadomanga.es/coleccion/bleach-maximum-3sp86') {
      throw new Error('slug: ' + urls[1]);
    }
  });

  await b.close();
  if (errores.length) { console.log('\nFALLAN ' + errores.length + ': ' + errores.join(', ')); process.exit(1); }
  console.log('\nTodo bien.');
})();
