/* ============================================================
   ficha.js — lee una ficha de ListadoManga desde el navegador
   ------------------------------------------------------------
   Hace lo mismo que scripts/actualizar_calendario.py, pero en
   directo y sobre el DOM, para poder rellenar el formulario en
   cuanto eliges la edición, sin esperar a publicar.

   Necesita un proxy que añada las cabeceras CORS que ListadoManga
   no envía (ver workers/listadomanga-proxy.js). Sin proxy
   configurado, todo sigue funcionando como antes: los datos llegan
   con la actualización automática.

   Ambas implementaciones deben devolver la misma estructura. Si
   tocas una, revisa la otra.
   ============================================================ */
(function (global) {
  'use strict';

  var FI = {};
  var CLAVE_PROXY = 'cm:proxy';
  var CLAVE_CACHE = 'cm:fichas';

  /* ---------- Configuración del proxy ---------- */

  /**
   * URL del proxy. Manda la de este navegador, y si no hay, la que lleve la
   * colección: así puedes tener una distinta en un dispositivo concreto sin
   * perder la que viaja con la colección.
   */
  FI.proxy = function () {
    var local = U.leerLocal(CLAVE_PROXY, '') || '';
    if (local) return local;
    return (global.D && D.coleccion.ajustes && D.coleccion.ajustes.proxy) || '';
  };
  FI.guardarProxy = function (url) {
    if (url) U.guardarLocal(CLAVE_PROXY, url); else U.borrarLocal(CLAVE_PROXY);
  };
  FI.hayProxy = function () { return !!FI.proxy(); };

  /**
   * URL pública de una ficha. En diciembre de 2026 ListadoManga se rehizo y
   * pasó de «coleccion.php?id=3000» a «/coleccion/bleach-maximum-3sp86». Los
   * ids numéricos siguen redirigiendo, así que «listadomangaId» es una clave
   * opaca: dígitos = id de antes, cualquier otra cosa = slug.
   */
  FI.urlFicha = function (idlm) {
    var id = String(idlm);
    return /^\d+$/.test(id)
      ? 'https://www.listadomanga.es/coleccion.php?id=' + id
      : 'https://www.listadomanga.es/coleccion/' + encodeURIComponent(id);
  };

  /** Sustituye {id} en la plantilla, o lo añade como parámetro. */
  function urlDe(idlm) {
    var plantilla = FI.proxy();
    if (plantilla.indexOf('{id}') !== -1) return plantilla.replace('{id}', encodeURIComponent(idlm));
    return plantilla + (plantilla.indexOf('?') === -1 ? '?' : '&') + 'id=' + encodeURIComponent(idlm);
  }

  /* ---------- Caché local de fichas ---------- */

  /**
   * Las fichas que traes en directo se guardan aquí y se superponen a
   * data/calendario.json, para que sus fechas y precios se vean ya. Cuando el
   * Action las publique, quedarán también para quien visite la web.
   */
  FI.cacheLocal = function () { return U.leerLocal(CLAVE_CACHE, {}) || {}; };

  FI.guardarEnCache = function (idlm, ficha) {
    var cache = FI.cacheLocal();
    cache[idlm] = ficha;
    U.guardarLocal(CLAVE_CACHE, cache);
  };

  FI.limpiarCache = function () { U.borrarLocal(CLAVE_CACHE); };

  /* ---------- Análisis de la ficha ---------- */

  var ESTADOS = {
    abierta: 'en-publicacion', completa: 'finalizada',
    cancelada: 'cancelada', suspendida: 'pausada'
  };

  var DEMOGRAFIAS = [
    [['shonen', 'shounen'], 'shounen'],
    [['shojo', 'shoujo'], 'shoujo'],
    [['seinen'], 'seinen'],
    [['josei'], 'josei'],
    [['kodomo', 'infantil'], 'kodomo']
  ];

  /** El campo «Colección» es la línea editorial y a veces lleva la demografía. */
  function demografiaDe(coleccion) {
    var texto = U.normalizar(coleccion);
    for (var i = 0; i < DEMOGRAFIAS.length; i++) {
      for (var j = 0; j < DEMOGRAFIAS[i][0].length; j++) {
        if (new RegExp('\\b' + DEMOGRAFIAS[i][0][j] + '\\b').test(texto)) return DEMOGRAFIAS[i][1];
      }
    }
    return '';
  }

  /** Campos de cabecera, que van en una lista <dt>Etiqueta</dt><dd>Valor</dd>. */
  function metadatos(doc) {
    var campos = {};
    U.$$('dt', doc).forEach(function (dt) {
      var etiqueta = U.normalizar(dt.textContent).replace(':', '').trim();
      var dd = dt.nextElementSibling;
      if (!etiqueta || !dd || dd.tagName !== 'DD') return;
      if (!campos[etiqueta]) {
        campos[etiqueta] = dd.textContent.normalize('NFC').replace(/\s+/g, ' ').trim();
      }
    });
    return campos;
  }

  /**
   * Números con su fecha y precio, del mismo modo que el script de Python.
   *
   * Cada número es una tarjeta li.tarjeta-numero con su insignia, su precio y
   * su fecha en a.fecha-periodo (mes y año en data-) más a.fecha-dia (el día,
   * que falta cuando solo está anunciado el mes).
   *
   * Las ediciones especiales repiten el número de la normal, y van después, así
   * que nos quedamos con la primera aparición. Los packs y las obras de tomo
   * único no llevan insignia: se recogen aparte y solo valen como número 1 si
   * no ha salido ningún otro.
   */
  function numeros(doc, total) {
    var porNumero = {};
    var sinNumero = [];

    U.$$('li.tarjeta-numero', doc).forEach(function (tarjeta) {
      var insignia = tarjeta.querySelector('.insignia-numero');
      var m = insignia && (insignia.textContent || '').match(/(\d+)/);

      var precio = (tarjeta.textContent || '').match(/(\d+),(\d{2})\s*€/);
      var periodo = tarjeta.querySelector('a.fecha-periodo');
      var dia = tarjeta.querySelector('a.fecha-dia');

      var fecha = null, aproximada = false;
      if (periodo) {
        var mes = Number(periodo.getAttribute('data-mes'));
        var anio = Number(periodo.getAttribute('data-anio'));
        if (mes && anio) {
          if (dia) {
            fecha = anio + '-' + U.pad(mes) + '-' + U.pad(Number(dia.textContent));
          } else {
            fecha = anio + '-' + U.pad(mes) + '-01';
            aproximada = true;
          }
        }
      }

      var registro = {
        numero: m ? Number(m[1]) : 1,
        fecha: fecha,
        precio: precio ? Number(precio[1] + '.' + precio[2]) : null,
        aproximada: aproximada,
        // En directo se apunta a la imagen de ListadoManga; cuando el Action
        // la publique, pasará a ser la copia de data/portadas/.
        portada: urlDeImagen(tarjeta)
      };

      if (!m) { sinNumero.push(registro); return; }

      var previoReg = porNumero[registro.numero];
      if (!previoReg || (!previoReg.fecha && fecha)) porNumero[registro.numero] = registro;
    });

    if (!Object.keys(porNumero).length && sinNumero.length && (total || 0) <= 1) {
      porNumero[1] = sinNumero[0];
    }

    return Object.keys(porNumero)
      .map(function (k) { return porNumero[k]; })
      .sort(function (a, b) { return a.numero - b.numero; });
  }

  function sinopsis(doc) {
    var bloque = doc.querySelector('section.sinopsis');
    if (!bloque) return '';
    var copia = bloque.cloneNode(true);
    U.$$('h2', copia).forEach(function (n) { n.remove(); });
    // Los <br> hay que convertirlos en salto antes de leer el texto: textContent
    // se los come y los dos párrafos de la sinopsis quedan pegados.
    U.$$('br', copia).forEach(function (br) {
      br.parentNode.replaceChild(copia.ownerDocument.createTextNode('\n'), br);
    });
    // NFC porque ListadoManga escribe algunos acentos sueltos detrás de la
    // letra: sin esto la «ñ» son dos caracteres y no la encuentra ni un buscador.
    return copia.textContent.normalize('NFC').replace(/\n{3,}/g, '\n\n').trim();
  }

  /**
   * URL de la portada dentro de una tarjeta. Si está censurada no hay <img>:
   * ListadoManga pinta un marcador y deja el fichero real en data-imagen.
   */
  function urlDeImagen(tarjeta) {
    if (!tarjeta) return '';
    var img = tarjeta.querySelector('img.portada');
    if (img) return img.getAttribute('src') || '';
    var censurada = tarjeta.querySelector('[data-imagen]');
    if (censurada) return 'https://cdn.listadomanga.es/' + censurada.getAttribute('data-imagen');
    return '';
  }

  function portada(doc) {
    return urlDeImagen(doc.querySelector('li.tarjeta-numero'));
  }

  /** Convierte el HTML de una ficha en la misma estructura que calendario.json. */
  FI.analizar = function (htmlTexto, idlm) {
    var doc = new DOMParser().parseFromString(htmlTexto, 'text/html');
    var campos = metadatos(doc);

    var numerosEs = campos['numeros en castellano'] || campos['numeros en catalan'] || '';
    var total = numerosEs.match(/(\d+)/);

    var estado = '';
    Object.keys(ESTADOS).forEach(function (palabra) {
      if (!estado && U.normalizar(numerosEs).indexOf(palabra) !== -1) estado = ESTADOS[palabra];
    });

    // «Sello editorial» es lo que la web llamaba «Colección»: la línea dentro
    // de la editorial. Y ahora hay un campo «Demografía» propio, así que la
    // deducción a partir del sello se queda solo de respaldo.
    var coleccion = campos['sello editorial'] || campos['coleccion'] || '';
    var cabecera = doc.querySelector('h1');
    var titulo = cabecera ? cabecera.textContent
                          : ((doc.querySelector('title') || {}).textContent || '').split('·')[0];

    return {
      titulo: (titulo || '').normalize('NFC').replace(/\s+/g, ' ').trim(),
      url: FI.urlFicha(idlm),
      editorial: campos['editorial espanola'] || '',
      coleccion: coleccion,
      demografia: demografiaDe(campos['demografia'] || '') || demografiaDe(coleccion),
      formato: campos['formato'] || '',
      // Las novelas no llevan «Guion» ni «Dibujo»: su autor va en «Novela», y
      // «Historia original» es quien firmó el manga del que salen.
      autor: campos['guion'] || campos['dibujo'] || campos['novela'] ||
             campos['historia original'] || '',
      totalNumeros: total ? Number(total[1]) : 0,
      estado: estado,
      descargado: U.isoHoy(),
      sinopsis: sinopsis(doc),
      portada: portada(doc),
      numeros: numeros(doc, total ? Number(total[1]) : 0)
    };
  };

  /**
   * Descarga y analiza la ficha de una colección a través del proxy.
   * Los errores intentan decir qué revisar, porque las causas posibles
   * (URL mal escrita, CORS, Worker sin desplegar) dan síntomas parecidos.
   */
  FI.traer = function (idlm) {
    if (!FI.hayProxy()) return Promise.reject(new Error('No hay proxy configurado.'));

    var url = urlDe(idlm);

    return fetch(url, { headers: { Accept: 'text/html' } })
      .catch(function () {
        // fetch solo rechaza por red o por CORS; nunca por un código de error.
        throw new Error(
          'no se pudo conectar con ' + url + '. Comprueba que la URL es correcta y que ' +
          'el Worker está desplegado. Si al abrirla en el navegador sí funciona, entonces ' +
          'es el CORS: revisa que ORIGENES incluya ' + location.origin + '.');
      })
      .then(function (r) {
        if (r.status === 400) {
          // El Worker anterior a diciembre de 2026 solo aceptaba el id numérico,
          // y las colecciones nuevas van con el nombre de la URL.
          throw new Error(/^\d+$/.test(String(idlm))
            ? 'el proxy dice que falta el id. ¿Has puesto {id} en la URL?'
            : 'el proxy no admite «' + idlm + '». Si lo desplegaste antes de diciembre ' +
              'de 2026, vuelve a pegar workers/listadomanga-proxy.js y despliégalo otra vez.');
        }
        if (!r.ok) throw new Error('el proxy respondió ' + r.status + ' ' + r.statusText);
        return r.text();
      })
      .then(function (texto) {
        var ficha = FI.analizar(texto, idlm);
        if (!ficha.numeros.length && !ficha.editorial) {
          var pista = /hello world/i.test(texto)
            ? 'el Worker sigue con el código de ejemplo: falta pegar listadomanga-proxy.js y volver a desplegar'
            : 'la respuesta no parece una ficha de ListadoManga (empieza por «' +
              texto.slice(0, 40).replace(/\s+/g, ' ') + '…»)';
          throw new Error(pista);
        }
        FI.guardarEnCache(idlm, ficha);
        D.calendario.colecciones[idlm] = ficha;
        return ficha;
      });
  };

  global.FI = FI;
})(window);
