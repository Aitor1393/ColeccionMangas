/* Deja que el navegador del sandbox llegue a Wikipedia: Node hace de puente.
   Guarda en disco lo que trae, para no repetirle preguntas a Wikipedia. */
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const AGENTE = 'ColeccionMangas/1.0 (pruebas; +https://github.com/Aitor1393/ColeccionMangas)';
const DIR = path.join(__dirname, 'wkcache');
fs.mkdirSync(DIR, { recursive: true });
let ultima = 0;

module.exports = async function puente(p) {
  await p.route('**/*.wikipedia.org/w/api.php*', async route => {
    const url = route.request().url();
    const f = path.join(DIR, crypto.createHash('sha1').update(url).digest('hex') + '.json');
    if (fs.existsSync(f)) {
      return route.fulfill({ status: 200, headers: { 'content-type': 'application/json', 'access-control-allow-origin': '*' }, body: fs.readFileSync(f, 'utf8') });
    }
    const espera = Math.max(0, 1200 - (Date.now() - ultima));
    if (espera) await new Promise(r => setTimeout(r, espera));
    ultima = Date.now();
    try {
      // Wikipedia pide un contacto en el User-Agent: se le da la URL del
      // repositorio, no un correo. El repo es público y un correo ahí es una
      // dirección servida en bandeja a cualquiera que lo mire.
      const r = await fetch(url, { headers: { 'User-Agent': AGENTE } });
      const body = await r.text();
      // No se cachea una búsqueda sin resultados: Wikipedia devuelve 200 con la
      // lista vacía cuando le estás preguntando demasiado, y esa respuesta se
      // queda en disco y hace fallar la prueba en todas las ejecuciones
      // siguientes, como si la serie no estuviera en Wikipedia.
      let vacia = false;
      try {
        const j = JSON.parse(body);
        vacia = !!(j.query && Array.isArray(j.query.search) && !j.query.search.length);
      } catch (e) { vacia = true; }
      if (r.status === 200 && !vacia) fs.writeFileSync(f, body);
      route.fulfill({ status: r.status, headers: { 'content-type': 'application/json', 'access-control-allow-origin': '*' }, body });
    } catch (e) { route.abort(); }
  });
};
