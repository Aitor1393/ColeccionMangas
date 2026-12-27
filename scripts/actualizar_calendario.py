#!/usr/bin/env python3
"""
Actualiza data/calendario.json con las fechas de publicación de ListadoManga.

ListadoManga (https://www.listadomanga.es/) es la referencia para las ediciones
españolas, pero no ofrece API pública ni cabeceras CORS, así que el navegador no
puede consultarlo desde GitHub Pages. Este script se ejecuta desde una GitHub
Action programada: descarga la ficha de cada serie que tenga "listadomangaId",
extrae los números con su fecha y precio, y deja el resultado en un JSON que la
web sí puede leer.

Uso:
    python3 scripts/actualizar_calendario.py [--dry-run] [--limite N] [--verbose]

Sin dependencias externas: solo biblioteca estándar.
"""

import argparse
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

BASE = 'https://www.listadomanga.es'
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COLECCION = os.path.join(RAIZ, 'data', 'coleccion.json')
SALIDA = os.path.join(RAIZ, 'data', 'calendario.json')

# Identificarse y no machacar el servidor: es un sitio pequeño mantenido por aficionados.
#
# SOLO ASCII, y no es manía: urllib codifica las cabeceras en latin-1, así que
# una tilde viaja como un byte suelto que no es UTF-8 válido. El servidor nuevo
# de ListadoManga lo rechaza con 400 —TODAS las peticiones, no algunas— y el
# síntoma es el de una web caída. La palabra era «ejecución».
AGENTE = ('ColeccionMangas/1.0 (+https://github.com/Aitor1393/ColeccionMangas; '
          'uso personal, una ejecucion semanal)')
PAUSA = 1.5          # segundos entre peticiones
TIEMPO_MAX = 30      # timeout por petición
REINTENTOS = 3


def reciente(fecha, dias):
    """¿La ficha se descargó hace menos de N días?"""
    if not fecha:
        return False
    try:
        cuando = time.mktime(time.strptime(fecha, '%Y-%m-%d'))
    except ValueError:
        return False
    return (time.time() - cuando) < dias * 86400


def log(mensaje):
    print(mensaje, flush=True)


def descargar(url, intentos=REINTENTOS):
    """Descarga una URL con reintentos y espera creciente."""
    peticion = urllib.request.Request(url, headers={
        'User-Agent': AGENTE,
        'Accept-Language': 'es-ES,es;q=0.9',
    })
    ultimo_error = None
    for intento in range(1, intentos + 1):
        try:
            with urllib.request.urlopen(peticion, timeout=TIEMPO_MAX) as respuesta:
                return respuesta.read().decode('utf-8', errors='replace')
        except (urllib.error.URLError, urllib.error.HTTPError, OSError) as e:
            ultimo_error = e
            if intento < intentos:
                espera = PAUSA * (2 ** intento)
                log('    reintento %d/%d en %.0fs (%s)' % (intento, intentos - 1, espera, e))
                time.sleep(espera)
    raise RuntimeError('no se pudo descargar %s: %s' % (url, ultimo_error))


def texto_plano(trozo):
    """
    Deja un trozo de HTML en texto legible.

    La web nueva escribe las tildes como entidades y además usa acentos
    combinantes —«quincean&#x303;ero»—, así que sin normalizar a NFC la ñ de una
    sinopsis son dos caracteres y cualquier comparación falla.
    """
    return unicodedata.normalize('NFC', html.unescape(trozo))


# Cada número editado es una tarjeta <li>. Partir por ella antes de leer nada es
# obligatorio: un solo regex con .*? sobre la ficha entera empareja el precio de
# un tomo con la fecha del siguiente.
TARJETA_NUMERO = '<li class="tarjeta-portada tarjeta-numero">'


def extraer_numeros(pagina, total=0):
    """
    Devuelve [{numero, fecha, precio, aproximada}] a partir de una ficha de colección.

    Cada número editado viene en una tarjeta así:

        <li class="tarjeta-portada tarjeta-numero">
          …<span class="insignia-numero" role="img" aria-label="nº 2">2</span>…
          <p>384 páginas en B/N</p>
          <p>16,95 €</p>
          <p><a class="fecha-dia" href="/calendario/2018/09#dia-27-panini">27</a>
             <a class="fecha-periodo" href="/novedades/2018/09"
                data-mes="9" data-anio="2018">septiembre 2018</a></p>
        </li>

    El mes y el año se leen de data-mes/data-anio, no del texto: así da igual
    que el enlace ponga «septiembre 2018» o «Septiembre 2018», y da igual la
    forma de la URL. El día va en el enlace .fecha-dia y falta cuando la fecha
    solo está anunciada por meses; entonces se ancla al día 1 y se marca
    aproximada.

    El número se lee de la insignia y no del alt de la imagen, porque cuando la
    portada está censurada el alt es «Portada censurada» y no lo lleva.

    Una misma ficha repite números en las ediciones especiales —Frieren 7 sale
    dos veces, la segunda a 23,95 € con baraja de cartas—, y la normal siempre
    va primero, así que nos quedamos con la primera aparición que traiga fecha.

    Las obras de tomo único no llevan insignia, y hay packs y estuches que
    tampoco: se recogen aparte y solo se usan como número 1 si no ha salido
    ningún otro número y la colección no declara más de un tomo.
    """
    porNumero = {}
    sinNumero = []
    for bruto in pagina.split(TARJETA_NUMERO)[1:]:
        tarjeta = texto_plano(bruto.split('</li>')[0])

        coincidencia = re.search(r'class="insignia-numero"[^>]*>\s*(\d+)\s*<', tarjeta)
        precio = re.search(r'(\d+,\d{2})\s*\u20ac', tarjeta)
        periodo = re.search(
            r'class="fecha-periodo"[^>]*data-mes="(\d+)"[^>]*data-anio="(\d+)"', tarjeta)
        dia = re.search(r'class="fecha-dia"[^>]*>\s*(\d+)\s*<', tarjeta)

        fecha, aproximada = None, False
        if periodo:
            mes, anio = int(periodo.group(1)), int(periodo.group(2))
            if dia:
                fecha = '%04d-%02d-%02d' % (anio, mes, int(dia.group(1)))
            else:
                fecha = '%04d-%02d-01' % (anio, mes)
                aproximada = True

        registro = {'numero': int(coincidencia.group(1)) if coincidencia else 1,
                    'fecha': fecha,
                    'precio': float(precio.group(1).replace(',', '.')) if precio else None,
                    'aproximada': aproximada,
                    'portada': url_de_imagen(tarjeta)}

        if not coincidencia:
            sinNumero.append(registro)
            continue

        numero = registro['numero']
        previo = porNumero.get(numero)
        if previo is None or (previo['fecha'] is None and fecha is not None):
            porNumero[numero] = registro

    if not porNumero and sinNumero and total <= 1:
        porNumero[1] = sinNumero[0]

    return sorted(porNumero.values(), key=lambda v: v['numero'])


ESTADOS = {'abierta': 'en-publicacion', 'completa': 'finalizada',
           'cancelada': 'cancelada', 'suspendida': 'pausada'}

# El campo «Colección» de la ficha es la línea editorial, y suele —no siempre—
# llevar dentro la demografía: «Shonen», «Panini Manga Shonen», «Shonen Manga»…
# Pero también hay «Biblioteca Pachinco» o «RBA Coleccionables», que no dicen
# nada de la demografía. Por eso se busca la palabra dentro del nombre y, si no
# aparece ninguna, se deja sin asignar en vez de inventarla.
DEMOGRAFIAS = [
    (('shonen', 'shounen', 'shōnen'), 'shounen'),
    (('shojo', 'shoujo', 'shōjo'), 'shoujo'),
    (('seinen',), 'seinen'),
    (('josei',), 'josei'),
    (('kodomo', 'infantil'), 'kodomo'),
]


def demografia_de(coleccion):
    """Deduce la demografía a partir del nombre de la línea editorial."""
    texto = coleccion.lower()
    texto = (texto.replace('ō', 'o').replace('á', 'a').replace('é', 'e')
                  .replace('í', 'i').replace('ó', 'o').replace('ú', 'u'))
    for variantes, valor in DEMOGRAFIAS:
        for v in variantes:
            if re.search(r'\b' + v.replace('ō', 'o') + r'\b', texto):
                return valor
    return ''


def metadatos(pagina):
    """
    Datos de cabecera de la ficha, que van en una lista de definiciones:
    <dt>Editorial española</dt><dd>Panini Manga</dd>.

    La web nueva trae un campo «Demografía» propio —«Shōnen (少年)»—, así que ya
    no hay que adivinarla del nombre del sello. Se deja la deducción como
    respaldo porque no todas las fichas lo llevan.
    """
    cabecera = pagina.split('>Números editados<')[0].split('>N&#xFA;meros editados<')[0]
    campos = {}
    for etiqueta, valor in re.findall(r'(?is)<dt>(.*?)</dt>\s*<dd>(.*?)</dd>', cabecera):
        clave = texto_plano(re.sub(r'<[^>]+>', '', etiqueta)).strip().lower()
        texto = texto_plano(re.sub(r'<[^>]+>', ' ', valor))
        if clave not in campos:
            campos[clave] = re.sub(r'\s+', ' ', texto).strip()

    numeros_es = campos.get('números en castellano', '') or campos.get('números en catalán', '')
    total = re.search(r'(\d+)', numeros_es)
    estado = None
    for palabra, valor in ESTADOS.items():
        if palabra in numeros_es.lower():
            estado = valor
            break

    # «Sello editorial» es lo que antes se llamaba «Colección»: la línea dentro
    # de la editorial («Panini Manga Shonen», «Biblioteca Pachinco»).
    coleccion = campos.get('sello editorial', '') or campos.get('colección', '')

    return {
        'editorial': campos.get('editorial española', ''),
        'coleccion': coleccion,
        'demografia': demografia_de(campos.get('demografía', '')) or demografia_de(coleccion),
        'formato': campos.get('formato', ''),
        # Las novelas no llevan «Guion» ni «Dibujo»: su autor va en «Novela», y
        # «Historia original» es quien firmó el manga del que salen.
        'autor': (campos.get('guion', '') or campos.get('dibujo', '')
                  or campos.get('novela', '') or campos.get('historia original', '')),
        'totalNumeros': int(total.group(1)) if total else 0,
        'estado': estado or '',
    }


def extraer_sinopsis(pagina):
    """La sinopsis en castellano que ListadoManga publica al pie de la ficha."""
    corte = re.split(r'(?is)<section class="bloque sinopsis">', pagina)
    if len(corte) < 2:
        return ''
    trozo = corte[1].split('</section>')[0]
    trozo = re.sub(r'(?is)<h2>.*?</h2>', '', trozo)
    texto = texto_plano(re.sub(r'(?i)<br\s*/?>', '\n', trozo))
    texto = re.sub(r'<[^>]+>', '', texto)
    return re.sub(r'\n{3,}', '\n\n', texto).strip()


CDN = 'https://cdn.listadomanga.es/'


def url_de_imagen(trozo):
    """
    URL de la portada dentro de una tarjeta.

    Si está censurada no hay <img>: ListadoManga pinta un marcador y deja el
    nombre del fichero real en data-imagen, que sigue sirviéndose desde su CDN.
    """
    img = re.search(r'<img class="portada"[^>]*?src="([^"]+)"', trozo)
    if img:
        return img.group(1)
    censurada = re.search(r'data-imagen="([^"]+)"', trozo)
    if censurada:
        return CDN + censurada.group(1)
    return ''


def extraer_portada(pagina):
    """URL de la portada del primer número que tenga imagen."""
    for bruto in pagina.split(TARJETA_NUMERO)[1:]:
        url = url_de_imagen(bruto.split('</li>')[0])
        if url:
            return url
    return None


PAUSA_IMAGEN = 0.2   # las imágenes salen de un CDN estático, no de la web

def guardar_portada(url, idlm, numero=None):
    """
    Descarga una portada una sola vez y la deja en data/portadas/<coleccion>/.
    Se sirven desde el propio repositorio para no cargar el ancho de banda de
    ListadoManga cada vez que alguien abre la web.
    Devuelve la ruta relativa, o None si no se pudo.
    """
    if not url:
        return None
    EXTENSIONES = ('.jpg', '.jpeg', '.png', '.webp', '.gif')
    extension = os.path.splitext(url.split('?')[0])[1].lower()
    if extension not in EXTENSIONES:
        extension = '.jpg'

    nombre = ('%d' % numero) if numero is not None else 'serie'
    carpeta = os.path.join(RAIZ, 'data', 'portadas', idlm)

    # Si ya está bajada, da igual con qué extensión: se queda la que haya. La
    # portada de un tomo que salió hace años no cambia, y cuando ListadoManga
    # movió su CDN empezó a servir algunas como .gif; sin esto se volverían a
    # bajar todas y quedarían las dos copias, la .jpg vieja huérfana.
    if os.path.isdir(carpeta):
        for ext in (extension,) + EXTENSIONES:
            if os.path.exists(os.path.join(carpeta, nombre + ext)):
                return 'data/portadas/' + idlm + '/' + nombre + ext

    destino = os.path.join(carpeta, nombre + extension)
    relativa = 'data/portadas/' + idlm + '/' + nombre + extension

    try:
        peticion = urllib.request.Request(url, headers={'User-Agent': AGENTE})
        with urllib.request.urlopen(peticion, timeout=TIEMPO_MAX) as respuesta:
            datos = respuesta.read()
    except (urllib.error.URLError, OSError) as e:
        log('    no se pudo bajar la portada: %s' % e)
        return None

    if len(datos) > 2 * 1024 * 1024:
        log('    portada descartada por tamaño (%.1f MB)' % (len(datos) / 1048576.0))
        return None

    if not os.path.isdir(carpeta):
        os.makedirs(carpeta)
    with open(destino, 'wb') as f:
        f.write(datos)
    time.sleep(PAUSA_IMAGEN)
    return relativa


def titulo_de(pagina):
    """El nombre de la colección, que es el <h1> de la ficha."""
    coincidencia = re.search(r'(?is)<h1[^>]*>(.*?)</h1>', pagina)
    if coincidencia:
        return re.sub(r'\s+', ' ', texto_plano(re.sub(r'<[^>]+>', '', coincidencia.group(1)))).strip()
    # El <title> sirve de respaldo, pero lleva pegado « · Listado Manga».
    coincidencia = re.search(r'<title>([^<]+)</title>', pagina)
    if not coincidencia:
        return ''
    return texto_plano(coincidencia.group(1)).split('·')[0].strip()


# Tanto el buscador como el listado enumeran cada colección con su nombre en un
# párrafo propio, debajo de la portada: <p><a href="/coleccion/SLUG">Nombre</a></p>
ENTRADA = re.compile(r'(?is)<p><a href="/coleccion/([^"]+)">(.*?)</a></p>')


def buscar(texto):
    """Busca colecciones por título. Devuelve [{id, nombre}]."""
    url = BASE + '/buscar?q=' + urllib.parse.quote(texto)
    try:
        pagina = descargar(url, intentos=2)
    except RuntimeError as e:
        log('    no se pudo buscar «%s»: %s' % (texto, e))
        return []
    vistos, salida = set(), []
    for slug, nombre in ENTRADA.findall(pagina):
        if slug in vistos:
            continue
        vistos.add(slug)
        salida.append({'id': slug,
                       'nombre': re.sub(r'\s+', ' ', texto_plano(re.sub(r'<[^>]+>', '', nombre))).strip()})
    return salida[:5]


def url_ficha(idlm):
    """
    URL de una ficha a partir de su «listadomangaId».

    En diciembre de 2026 ListadoManga se rehizo entera y pasó de
    «coleccion.php?id=3000» a «/coleccion/bleach-maximum-3sp86». Los ids
    numéricos de siempre siguen redirigiendo a su slug, así que las series ya
    enlazadas no hay que tocarlas; las nuevas se guardan con el slug, porque en
    la web nueva el número no aparece por ningún sitio.

    De ahí que «listadomangaId» sea una clave opaca: dígitos = id de antes,
    cualquier otra cosa = slug. Las dos resuelven.
    """
    idlm = str(idlm)
    if idlm.isdigit():
        return '%s/coleccion.php?id=%s' % (BASE, idlm)
    return '%s/coleccion/%s' % (BASE, idlm)


def cargar_json(ruta, por_defecto):
    try:
        with open(ruta, encoding='utf-8') as f:
            return json.load(f)
    except (IOError, ValueError):
        return por_defecto


def analizar_fichero(ruta):
    """
    Analiza una ficha guardada en disco y escribe el resultado como JSON.

    Es la puerta para probar el parseo sin salir a Internet: pruebas/ficha.js
    le pasa el mismo fichero que le da a ficha.js y compara las dos salidas, que
    tienen que coincidir. Sirve además para depurar un cambio de la web: se baja
    la ficha, se guarda y se mira qué saca.
    """
    with open(ruta, encoding='utf-8', errors='replace') as f:
        pagina = f.read()
    meta = metadatos(pagina)
    ficha = {'titulo': titulo_de(pagina)}
    ficha.update(meta)
    ficha['sinopsis'] = extraer_sinopsis(pagina)
    ficha['portada'] = extraer_portada(pagina) or ''
    ficha['numeros'] = extraer_numeros(pagina, meta['totalNumeros'])
    print(json.dumps(ficha, ensure_ascii=False, indent=2))
    return 0


def main():
    parser = argparse.ArgumentParser(description='Actualiza las fechas desde ListadoManga.')
    parser.add_argument('--analizar', metavar='FICHERO',
                        help='analiza una ficha guardada en disco y saca el JSON por pantalla')
    parser.add_argument('--dry-run', action='store_true', help='no escribe el fichero de salida')
    parser.add_argument('--limite', type=int, default=0, help='procesa como mucho N series')
    parser.add_argument('--verbose', action='store_true', help='muestra cada número encontrado')
    parser.add_argument('--dias', type=int, default=7,
                        help='reutiliza las fichas descargadas hace menos de N días (0 = todas)')
    parser.add_argument('--extra', default='',
                        help='ids de colección sueltos, separados por comas, que no están '
                             'todavía en la colección. Sirve para dejar la ficha lista antes '
                             'de añadir la serie desde la web, que no puede pedirla por CORS.')
    args = parser.parse_args()

    if args.analizar:
        return analizar_fichero(args.analizar)

    coleccion = cargar_json(COLECCION, {'series': []})
    series = coleccion.get('series', [])
    if not series:
        log('La colección está vacía: nada que actualizar.')
        return 0

    previo = cargar_json(SALIDA, {})
    colecciones = {}
    sugerencias = {}
    fallos = 0
    # Solo las fichas bajadas en esta ejecución valen para saber si el parseo
    # sigue funcionando: las reutilizadas traen los datos de hace semanas y
    # taparían un parser roto detrás de una media que parece normal.
    frescas = []

    conId = [s for s in series if s.get('listadomangaId')]
    sinId = [s for s in series if not s.get('listadomangaId')]

    # Los ids sueltos van como si fueran series, para reutilizar el mismo camino.
    ya = {str(s['listadomangaId']) for s in conId}
    for idlm in [x.strip() for x in args.extra.split(',') if x.strip()]:
        if idlm not in ya:
            conId.append({'titulo': '(suelta)', 'listadomangaId': idlm})
    if args.limite:
        conId, sinId = conId[:args.limite], sinId[:args.limite]

    log('%d series con ID de ListadoManga, %d sin ID.' % (len(conId), len(sinId)))

    # 1) Series enlazadas: descargamos su ficha y sacamos las fechas.
    for serie in conId:
        idlm = str(serie['listadomangaId'])
        url = url_ficha(idlm)
        log('· %s (id %s)' % (serie.get('titulo', '?'), idlm))

        # Este workflow también corre al publicar la colección, así que sin
        # esta comprobación se volvería a descargar todo cada vez que añades
        # una serie. Solo se baja lo que falte o esté caducado.
        anterior = previo.get('colecciones', {}).get(idlm)
        # Una ficha guardada antes de que existiera la portada por tomo no vale:
        # hay que volver a bajarla aunque su fecha sea reciente.
        completa = anterior and all('portada' in n for n in anterior.get('numeros', []))
        if anterior and completa and args.dias > 0 and reciente(anterior.get('descargado'), args.dias):
            colecciones[idlm] = anterior
            log('    ya descargada el %s: se reutiliza' % anterior.get('descargado', '?'))
            continue

        try:
            pagina = descargar(url)
        except RuntimeError as e:
            log('    ERROR: %s' % e)
            fallos += 1
            # Conservamos lo que ya teníamos para no perder fechas por un fallo puntual.
            anterior = previo.get('colecciones', {}).get(idlm)
            if anterior:
                colecciones[idlm] = anterior
                log('    se conservan los datos de la ejecución anterior')
            time.sleep(PAUSA)
            continue

        meta = metadatos(pagina)
        numeros = extraer_numeros(pagina, meta['totalNumeros'])
        conFecha = [n for n in numeros if n['fecha']]
        ficha = {'titulo': titulo_de(pagina), 'url': url, 'numeros': numeros}
        ficha.update(meta)
        ficha['descargado'] = time.strftime('%Y-%m-%d')
        ficha['sinopsis'] = extraer_sinopsis(pagina)
        frescas.append(ficha)

        # Una portada por tomo, para que la cuadrícula se vea de verdad.
        bajadas = 0
        for n in numeros:
            if not n.get('portada'):
                continue
            local = guardar_portada(n['portada'], idlm, n['numero'])
            if local:
                if not os.path.exists(os.path.join(RAIZ, local.replace('/', os.sep))):
                    bajadas += 1
                n['portada'] = local
            else:
                n['portada'] = ''

        # La de la serie es la del primer número que tenga imagen.
        conPortada = [n['portada'] for n in numeros if n.get('portada')]
        ficha['portada'] = conPortada[0] if conPortada else ''
        log('    %d portadas de tomo' % len(conPortada))
        colecciones[idlm] = ficha
        log('    %d números (%d con fecha) · %s · %s' % (
            len(numeros), len(conFecha), ficha['editorial'] or 'editorial ?',
            ('%d tomos' % ficha['totalNumeros']) if ficha['totalNumeros'] else 'total ?'))
        if args.verbose:
            for n in numeros:
                log('      nº%-4d %-12s %s' % (n['numero'], n['fecha'] or '—',
                                               ('%.2f €' % n['precio']) if n['precio'] else ''))
        time.sleep(PAUSA)

    # 2) Series sin enlazar: proponemos candidatos para que sea fácil rellenar el ID.
    for serie in sinId:
        # La edición va en su propio campo, pero para buscar en ListadoManga
        # interesa el nombre entero: allí las colecciones se llaman
        # «Bleach (Maximum)», no «Bleach» a secas.
        titulo = serie.get('titulo', '').strip()
        if not titulo:
            continue
        edicion = (serie.get('edicion') or '').strip()
        candidatos = buscar('%s %s' % (titulo, edicion) if edicion else titulo)
        if candidatos:
            sugerencias[serie['id']] = candidatos
            log('· %s → sugerencias: %s' % (titulo, ', '.join(
                '%s (id %s)' % (c['nombre'], c['id']) for c in candidatos)))
        time.sleep(PAUSA)

    salida = {
        'actualizado': time.strftime('%Y-%m-%d'),
        'fuente': BASE + '/',
        'colecciones': colecciones,
        'sugerencias': sugerencias,
    }

    if args.dry_run:
        log('\n--dry-run: no se escribe nada. Resumen:')
        log(json.dumps({k: len(v) for k, v in
                        [('colecciones', colecciones), ('sugerencias', sugerencias)]}, indent=2))
        return 1 if fallos and not colecciones else 0

    with open(SALIDA, 'w', encoding='utf-8') as f:
        json.dump(salida, f, ensure_ascii=False, indent=2)
        f.write('\n')
    log('\nEscrito %s (%d colecciones, %d sugerencias, %d fallos).'
        % (os.path.relpath(SALIDA, RAIZ), len(colecciones), len(sugerencias), fallos))

    # Parsear la ficha y no sacar nada es la forma silenciosa de romperse: la
    # web se queda sin Próximas compras ni Próximas publicaciones y nada lo
    # dice. Ya ha pasado dos veces —en agosto de 2026 por una barra de más en
    # los enlaces, en diciembre porque rehicieron el sitio entero—, así que se
    # mira sobre las fichas bajadas AHORA: una colección con tomos y sin una
    # sola fecha no es una colección sin novedades, es un parser roto.
    con_numeros = sum(1 for c in frescas if c.get('numeros'))
    con_fecha = sum(1 for c in frescas for n in c.get('numeros', []) if n.get('fecha'))
    if frescas and not con_numeros:
        log('\n¡AVISO! %d fichas bajadas y NINGUNA con tomos. '
            'Lo normal es que ListadoManga haya cambiado la ficha.' % len(frescas))
        return 1
    if con_numeros and not con_fecha:
        log('\n¡AVISO! %d fichas con tomos y NINGUNA con fecha. '
            'Lo normal es que ListadoManga haya cambiado la ficha.' % con_numeros)
        return 1
    log('  %d fichas nuevas, %d tomos con fecha' % (len(frescas), con_fecha))

    # Solo es un error si no se pudo traer absolutamente nada.
    return 1 if fallos and not colecciones else 0


if __name__ == '__main__':
    sys.exit(main())
