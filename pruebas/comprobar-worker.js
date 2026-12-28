/*
 * comprobar-worker.js — ¿funciona el proxy de las fichas?
 * ------------------------------------------------------
 * NO forma parte de las 22: se lanza a mano, cuando se vuelve a desplegar el
 * Worker o cuando ListadoManga cambia algo. Sale a internet de verdad, así que
 * no conviene meterlo en la batería: serían tres peticiones a ListadoManga en
 * cada ejecución y los scrapers son educados a propósito.
 *
 *   node pruebas/comprobar-worker.js            (sobre el árbol local)
 *   node pruebas/comprobar-worker.js https://aitor1393.github.io/ColeccionMangas/
 *
 * Comprueba lo que de verdad importa: que FI.traer() —el camino que usa la web
 * cuando enlazas una serie— entiende lo que devuelve el Worker, con el id
 * numérico de antes y con el slug de ahora, y que las dos formas dan la misma
 * ficha. El navegador del entorno no sale a internet, así que la llamada al
 * Worker se intercepta y la hace Node.
 */
const { chromium } = require('playwright');

const BASE = process.argv[2] || 'http://localhost:8777/';

// Bleach vale de piedra de toque: está enlazada por id, su slug es conocido y
// la sinopsis lleva una «ñ» escrita con la tilde suelta, que es lo que destapa
// si falta el normalize('NFC').
const CASOS = [
  { id: '3000', que: 'el id numérico de siempre' },
  { id: 'bleach-maximum-3sp86', que: 'el slug de la web nueva' },
];

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  const errores = [];

  await p.route('**://*.workers.dev/**', async (route) => {
    try {
      const r = await fetch(route.request().url());
      route.fulfill({ status: r.status, contentType: 'text/html; charset=utf-8', body: await r.text() });
    } catch (e) {
      route.abort();
    }
  });

  await p.goto(BASE, { waitUntil: 'networkidle' });

  const proxy = await p.evaluate(() => FI.proxy());
  console.log('Proxy configurado: ' + (proxy || '(ninguno)') + '\n');
  if (!proxy) {
    console.log('❌ No hay proxy en los ajustes: la web no puede leer fichas en directo.');
    await b.close();
    process.exit(1);
  }

  const fichas = [];
  for (const caso of CASOS) {
    const r = await p.evaluate(async (id) => {
      try { return { ok: true, f: await FI.traer(id) }; }
      catch (e) { return { ok: false, error: e.message }; }
    }, caso.id);

    if (!r.ok) {
      console.log('❌ ' + caso.que + ' (' + caso.id + '): ' + r.error);
      errores.push(caso.id);
      continue;
    }
    const f = r.f;
    fichas.push(f);
    console.log('✓ ' + caso.que + ' → ' + caso.id);
    console.log('   «' + f.titulo + '» · ' + f.editorial + ' · ' + f.autor);
    console.log('   ' + f.numeros.length + ' tomos · ' +
      f.numeros.filter(n => n.fecha).length + ' con fecha · ' +
      f.numeros.filter(n => n.portada).length + ' con portada');
    console.log('   ' + f.url);

    if (!f.titulo) { console.log('   ❌ sin título'); errores.push(caso.id + ': título'); }
    if (!f.numeros.length) { console.log('   ❌ sin tomos'); errores.push(caso.id + ': tomos'); }
    // Si la «ñ» viajara descompuesta, esta comparación fallaría.
    if (f.sinopsis && f.sinopsis !== f.sinopsis.normalize('NFC')) {
      console.log('   ❌ la sinopsis no está normalizada a NFC');
      errores.push(caso.id + ': NFC');
    }
  }

  if (fichas.length === 2) {
    // El id y el slug son la misma ficha: lo único que puede cambiar es la URL.
    const a = Object.assign({}, fichas[0], { url: '', descargado: '' });
    const z = Object.assign({}, fichas[1], { url: '', descargado: '' });
    if (JSON.stringify(a) !== JSON.stringify(z)) {
      console.log('\n❌ el id y el slug no devuelven la misma ficha');
      errores.push('id ≠ slug');
    } else {
      console.log('\n✓ el id y el slug devuelven exactamente la misma ficha');
    }
  }

  console.log(errores.length
    ? '\n❌ ' + errores.join(', ')
    : '\n✅ El Worker está bien desplegado y la web puede leer fichas en directo.');
  await b.close();
  process.exit(errores.length ? 1 : 0);
})();
