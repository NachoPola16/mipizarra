"""Validación de lo que llega a /pdf/ (entrada del navegador, no confiable).

Solo biblioteca estándar. Rechaza tipos erróneos y tamaños desmedidos (un cuerpo de ~2 MB tumbaba un worker de 128 MB)
y deja pasar únicamente los SVG que dibuja `api/diagram_renderer.py`: sin DOCTYPE/entidades, sin referencias externas
(`href`), sin scripts ni estilos y con un tope de elementos (un `<use>` anidado tardaba 14 s en renderizarse).
"""
import math
import re
import xml.etree.ElementTree as _ET          # solo para la excepción ParseError

try:                                           # en el contenedor viene con cairosvg
    from defusedxml import ElementTree as ET
except ImportError:                            # el filtro de «<!» de svg_permitido ya impide entidades
    ET = _ET

MAX_SESION = 60_000
MAX_CAMPO = 500
MAX_DIAGRAMAS = 30
MAX_SVG = 150_000
MAX_ELEMENTOS = 1_500
MAX_DIMENSION = 5_000

_ETIQUETAS = {'svg', 'g', 'defs', 'marker', 'rect', 'line', 'path', 'circle', 'ellipse', 'polygon', 'polyline',
              'text', 'tspan'}
_NUMERO = re.compile(r'^\s*(\d+(?:\.\d+)?)\s*(?:px)?\s*$')
_CLAVE_BLOQUE = re.compile(r'(?:[0-9]+(?:\.[0-9]+)?|calentamiento|vuelta_a_la_calma)')
MAX_LADO_PNG = 900


def _local(nombre):
    return nombre.rsplit('}', 1)[-1]


def _dimensiones_svg_permitido(svg):
    """Return the dimensions of an SVG accepted by the PDF export."""
    if not isinstance(svg, str) or not svg or len(svg) > MAX_SVG:
        return None
    if '<!' in svg.replace('<!--', ''):          # DOCTYPE, ENTITY, CDATA: ninguno hace falta
        return None
    try:
        raiz = ET.fromstring(svg)
    except (_ET.ParseError, ValueError):       # defusedxml avisa con ValueError (entidades, DTD)
        return None
    if _local(raiz.tag) != 'svg':
        return None
    n = 0
    for el in raiz.iter():
        n += 1
        if n > MAX_ELEMENTOS or not isinstance(el.tag, str) or _local(el.tag) not in _ETIQUETAS:
            return None
        for atributo in el.attrib:
            nombre = _local(atributo).lower()
            if nombre == 'href' or nombre.startswith('on') or nombre == 'style':
                return None
    caja = raiz.attrib.get('viewBox')
    if caja is not None:
        try:
            x, y, ancho, alto = map(float, re.split(r'[\s,]+', caja.strip()))
        except ValueError:
            return None
        if not all(math.isfinite(v) for v in (x, y, ancho, alto)):
            return None
        if not (1 <= ancho <= MAX_DIMENSION and 1 <= alto <= MAX_DIMENSION):
            return None
    else:
        ancho = alto = None
    dimensiones = []
    for dim, defecto in (('width', ancho), ('height', alto)):
        valor = raiz.attrib.get(dim)
        if valor is not None:
            m = _NUMERO.fullmatch(valor)
            if not m or not 1 <= float(m.group(1)) <= MAX_DIMENSION:
                return None
            defecto = float(m.group(1))
        if defecto is None:
            return None
        dimensiones.append(defecto)
    return tuple(dimensiones)


def svg_permitido(svg):
    """True if the SVG is accepted by the PDF export."""
    return _dimensiones_svg_permitido(svg) is not None


def dimensiones_png(ancho, alto):
    """Bound allocation to 900 × 900 pixels and preserve aspect ratio to the nearest pixel."""
    escala = MAX_LADO_PNG / max(ancho, alto)
    return max(1, round(ancho * escala)), max(1, round(alto * escala))


def _texto(valor, defecto, maximo):
    if valor is None:
        return defecto
    if not isinstance(valor, str):
        raise ValueError('campo de texto no válido')
    if len(valor) > maximo:
        raise ValueError('campo demasiado largo')
    return valor


def limpiar_entrada_pdf(data):
    """Cuerpo JSON de /pdf/ → (sesion, edad, objetivo, duracion, diagramas) ya saneados. ValueError si no vale.
    Un diagrama que no pasa `svg_permitido` se omite (el PDF sale igualmente, sin ese dibujo)."""
    if not isinstance(data, dict):
        raise ValueError('cuerpo no válido')
    sesion = _texto(data.get('sesion'), '', MAX_SESION)
    edad = _texto(data.get('edad'), 'General', 32) or 'General'
    objetivo = _texto(data.get('objetivo'), '', MAX_CAMPO)
    duracion = data.get('duracion', 0)
    if isinstance(duracion, bool) or not isinstance(duracion, (int, float)):
        duracion = 0
    elif isinstance(duracion, float) and not math.isfinite(duracion):
        raise ValueError('duración no válida')
    duracion = max(0, min(int(duracion), 300))
    crudos = data.get('diagramas') or []
    if not isinstance(crudos, list) or len(crudos) > MAX_DIAGRAMAS:
        raise ValueError('diagramas no válidos')
    diagramas = []
    for d in crudos:
        if not isinstance(d, dict):
            raise ValueError('diagrama no válido')
        dimensiones = _dimensiones_svg_permitido(d.get('svg'))
        if dimensiones is None:
            continue
        bloque = _texto(d.get('bloque'), '', 24)
        diagramas.append({
            'id': _texto(d.get('id'), '', 80),
            'nombre': _texto(d.get('nombre'), '', 200),
            'titulo': _texto(d.get('titulo'), '', 200),
            'bloque': bloque if _CLAVE_BLOQUE.fullmatch(bloque) else '',
            'svg': d['svg'],
            'dimensiones': dimensiones,
        })
    return sesion, edad, objetivo, duracion, diagramas


def opciones_pdf(data):
    formato = data.get('formato', 'completo')
    if formato not in ('completo', 'pista'):
        raise ValueError('formato PDF no válido')
    avisos = data.get('avisos', [])
    if not isinstance(avisos, list) or len(avisos) > 40:
        raise ValueError('avisos no válidos')
    return formato, list(dict.fromkeys(_texto(a, '', 1000).strip() for a in avisos if a is not None))
