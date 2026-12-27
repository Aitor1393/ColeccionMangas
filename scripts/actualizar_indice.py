#!/usr/bin/env python3
"""
Genera data/listadomanga-indice.json: el catálogo completo de colecciones
de ListadoManga (id + nombre), para poder elegir la edición desde la web.

Una misma obra tiene varias ediciones españolas —Bleach está en Panini,
EDT/Glénat, Maximum, Bestseller, y en castellano y català— y cada una es
una colección distinta con sus propias fechas y precios. Con este índice
descargado, el selector de la web busca sin salir a Internet, que es lo
único que permite hacer GitHub Pages (ListadoManga no envía CORS).

Uso:
    python3 scripts/actualizar_indice.py [--dry-run]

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
import urllib.request

BASE = 'https://www.listadomanga.es'
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SALIDA = os.path.join(RAIZ, 'data', 'listadomanga-indice.json')

# SOLO ASCII: urllib manda las cabeceras en latin-1 y una tilde se convierte en
# un byte que no es UTF-8 válido. El servidor de ListadoManga contesta 400 a
# todas las peticiones y parece que la web se ha caído. Ver actualizar_calendario.py.
AGENTE = ('ColeccionMangas/1.0 (+https://github.com/Aitor1393/ColeccionMangas; '
          'uso personal, una ejecucion semanal)')
PAUSA = 1.5
TIEMPO_MAX = 45

# El catálogo va por secciones: /listado/manga, /listado/manhwa, /listado/novelas…
# La lista se saca de /listado en vez de llevarla escrita aquí, para que una
# sección nueva entre sola.
INDICE = '/listado'


def log(mensaje):
    print(mensaje, flush=True)


def descargar(url):
    peticion = urllib.request.Request(url, headers={
        'User-Agent': AGENTE,
        'Accept-Language': 'es-ES,es;q=0.9',
    })
    with urllib.request.urlopen(peticion, timeout=TIEMPO_MAX) as respuesta:
        return respuesta.read().decode('utf-8', errors='replace')


def limpiar(nombre):
    # NFC porque la web escribe algunos acentos sueltos, combinados con la letra
    # anterior: sin normalizar, la «ñ» de un título son dos caracteres y el
    # buscador de la web no la encuentra.
    texto = unicodedata.normalize('NFC', html.unescape(re.sub(r'<[^>]+>', '', nombre)))
    return re.sub(r'\s+', ' ', texto).strip()


# Cada colección aparece como <p><a href="/coleccion/SLUG">Nombre</a></p>, debajo
# de su portada. Se lee el párrafo y no el enlace de la portada, que va vacío
# (aria-hidden) y repetiría cada entrada.
ENTRADA = re.compile(r'(?is)<p><a href="/coleccion/([^"]+)">(.*?)</a></p>')
SECCION = re.compile(r'href="/listado/([a-z0-9-]+)"')


def secciones():
    """Las secciones del catálogo, leídas del propio índice."""
    pagina = descargar(BASE + INDICE)
    encontradas = sorted(set(SECCION.findall(pagina)))
    if not encontradas:
        raise RuntimeError('en %s%s no hay ninguna sección' % (BASE, INDICE))
    return encontradas


def main():
    parser = argparse.ArgumentParser(description='Descarga el catálogo de ListadoManga.')
    parser.add_argument('--dry-run', action='store_true', help='no escribe el fichero')
    args = parser.parse_args()

    colecciones = {}
    fallos = 0

    try:
        lista = secciones()
    except (urllib.error.URLError, OSError, RuntimeError) as e:
        log('No se pudo leer el índice de secciones: %s' % e)
        return 1
    log('%d secciones: %s' % (len(lista), ', '.join(lista)))
    time.sleep(PAUSA)

    for seccion in lista:
        url = '%s/listado/%s' % (BASE, seccion)
        try:
            pagina = descargar(url)
        except (urllib.error.URLError, OSError) as e:
            log('  %-18s ERROR: %s' % (seccion, e))
            fallos += 1
            time.sleep(PAUSA)
            continue

        encontrados = ENTRADA.findall(pagina)
        nuevos = 0
        for slug, nombre in encontrados:
            if slug not in colecciones:
                colecciones[slug] = limpiar(nombre)
                nuevos += 1
        log('  %-18s %5d entradas, %5d nuevas' % (seccion, len(encontrados), nuevos))
        time.sleep(PAUSA)

    if not colecciones:
        log('No se pudo descargar nada: se deja el índice anterior como está.')
        return 1

    salida = {
        'actualizado': time.strftime('%Y-%m-%d'),
        'fuente': BASE + INDICE,
        # Formato compacto [id, nombre]: 7.000 entradas ocupan bastante menos
        # que un objeto con claves repetidas.
        'colecciones': [[k, v] for k, v in sorted(colecciones.items())],
    }

    if args.dry_run:
        log('\n--dry-run: %d colecciones, no se escribe nada.' % len(colecciones))
        return 0

    with open(SALIDA, 'w', encoding='utf-8') as f:
        json.dump(salida, f, ensure_ascii=False, separators=(',', ':'))
        f.write('\n')

    tam = os.path.getsize(SALIDA) / 1024.0
    log('\nEscrito %s: %d colecciones, %.0f KB, %d fallos.'
        % (os.path.relpath(SALIDA, RAIZ), len(colecciones), tam, fallos))
    return 0


if __name__ == '__main__':
    sys.exit(main())
