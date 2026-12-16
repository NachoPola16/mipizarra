# api/diagramas.py
"""Diagramas: coordenadas JSON generadas por el LLM (con schema) y su validación semántica."""
import json
import logging
import re

import requests

from config import MODEL, OLLAMA_URL
from ejercicios import _extraer_conteo_nc_m, _sin_acentos
from posiciones import posicion_de
from prompts import SYSTEM_DIAGRAMA
from solapes import DISTANCIA_MINIMA, separar_puntos

logger = logging.getLogger(__name__)

def generar_diagrama_desde_texto(descripcion_ejercicio: str) -> dict | None:
    """Convierte una descripción textual en coordenadas JSON de diagrama."""
    try:
        response = requests.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model":  MODEL,
                "think":  False,
                "format": "json",
                "stream": False,
                "messages": [
                    {"role": "system", "content": SYSTEM_DIAGRAMA},
                    {"role": "user",   "content": (
                        f"Genera las coordenadas JSON del diagrama para este ejercicio.\n\n"
                        f"DESCRIPCIÓN:\n{descripcion_ejercicio}\n\n"
                        "Devuelve SOLO el JSON con: tipo, jugadores_ataque, jugadores_defensa, "
                        "balon_inicio, movimientos (con orden), conos."
                    )},
                ],
                "options": {"temperature": 0.2, "num_predict": 600},
            },
            timeout=60,
        )
        response.raise_for_status()
        texto = response.json()["message"]["content"].strip()
        diagrama = json.loads(texto)
        return diagrama
        
    except Exception as e:
        logger.warning(f"Error generando diagrama: {e}")
        return None


# JSON Schema del diagrama para "format" en /api/generate: Ollama compila esto a
# una gramática (XGrammar) que restringe la decodificación token a token, así que
# garantiza forma válida (tipos, enums de "tipo") — a diferencia de "format": "json",
# que solo garantiza JSON parseable de cualquier forma. Cada movimiento es una de tres
# variantes según su tipo (anyOf): el destino (a_pos) es obligatorio en desplazamiento,
# bote y bloqueo, y el receptor (a) en el pase. Lo que el esquema no puede expresar
# (referencias a jugadores declarados, recuento AcB del nombre) lo comprueba _validar_diagrama.
_TIPOS_CON_DESTINO = ("desplazamiento", "bote", "bloqueo")

_PUNTO_SCHEMA = {
    "type": "object",
    "properties": {
        "x": {"type": "number", "minimum": 0, "maximum": 100},
        "y": {"type": "number", "minimum": 0, "maximum": 100},
    },
    "required": ["x", "y"],
}

_DIAGRAMA_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "tipo": {"type": "string", "enum": ["media_pista", "pista_completa"]},
        "jugadores_ataque": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "x":  {"type": "number", "minimum": 0, "maximum": 100},
                    "y":  {"type": "number", "minimum": 0, "maximum": 100},
                },
                "required": ["id", "x", "y"],
            },
        },
        "jugadores_defensa": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "x":  {"type": "number", "minimum": 0, "maximum": 100},
                    "y":  {"type": "number", "minimum": 0, "maximum": 100},
                },
                "required": ["id", "x", "y"],
            },
        },
        "balon_inicio": {
            "type": "object",
            "properties": {"portador": {"type": "string"}},
            "required": ["portador"],
        },
        "movimientos": {
            "type": "array",
            # Una variante por familia de movimiento: el destino (a_pos) es obligatorio en
            # desplazamiento/bote/bloqueo y el receptor (a) en el pase. Sin esto el modelo omitía
            # a_pos con frecuencia y el diagrama entero se rechazaba.
            "items": {"anyOf": [
                {
                    "type": "object",
                    "properties": {
                        "de":    {"type": "string"},
                        "tipo":  {"type": "string", "enum": list(_TIPOS_CON_DESTINO)},
                        "a_pos": _PUNTO_SCHEMA,
                        "orden": {"type": "integer", "minimum": 1},
                        "curva": {"type": "boolean"},
                    },
                    "required": ["de", "tipo", "a_pos", "orden"],
                },
                {
                    "type": "object",
                    "properties": {
                        "de":    {"type": "string"},
                        "tipo":  {"type": "string", "enum": ["pase"]},
                        "a":     {"type": "string"},
                        "orden": {"type": "integer", "minimum": 1},
                        "curva": {"type": "boolean"},
                    },
                    "required": ["de", "tipo", "a", "orden"],
                },
                {
                    "type": "object",
                    "properties": {
                        "de":    {"type": "string"},
                        "tipo":  {"type": "string", "enum": ["tiro"]},
                        "orden": {"type": "integer", "minimum": 1},
                    },
                    "required": ["de", "tipo", "orden"],
                },
            ]},
        },
        "conos": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "x": {"type": "number", "minimum": 0, "maximum": 100},
                    "y": {"type": "number", "minimum": 0, "maximum": 100},
                },
                "required": ["x", "y"],
            },
        },
    },
    "required": ["jugadores_ataque", "jugadores_defensa", "balon_inicio", "movimientos"],
}


def _orden_movimiento(mov: dict) -> float:
    """Clave de orden de un movimiento; un 'orden' ausente o no numérico cuenta como 0."""
    orden = mov.get("orden", 0)
    return orden if isinstance(orden, (int, float)) and not isinstance(orden, bool) else 0


def _punto_xy(punto, tipo_pista: str) -> dict | None:
    """{"x", "y"} de un punto ({x, y}, {pos} o nombre), o None si no se puede resolver."""
    try:
        x, y = posicion_de(punto, tipo_pista)
    except ValueError:
        return None
    return {"x": x, "y": y}


def _reparar_a_pos(diagrama: dict, ids_defensa: set, tipo_pista: str) -> list[str]:
    """Rellena el a_pos que falta en desplazamientos, botes y bloqueos solo cuando el
    propio diagrama lo dice sin ambigüedad (nunca se inventan coordenadas):
      1. 'a' es una posición ({x, y} o nombre de la tabla de posiciones canónicas);
      2. bloqueo con 'a' = id de un defensor → donde está ese defensor en ese momento;
      3. el siguiente movimiento del mismo jugador (por 'orden') indica dónde empieza
         ('desde', con {x, y} o nombre).
    Modifica el diagrama y devuelve la descripción de cada reparación."""
    movimientos = diagrama.get("movimientos") or []
    secuencia = [m for _, m in sorted(enumerate(movimientos), key=lambda t: (_orden_movimiento(t[1]), t[0]))
                 if isinstance(m, dict)]
    actuales = {}
    for j in (diagrama.get("jugadores_ataque") or []) + (diagrama.get("jugadores_defensa") or []):
        actuales[j.get("id")] = _punto_xy(j, tipo_pista)

    reparaciones = []
    for i, mov in enumerate(secuencia):
        tipo, de = mov.get("tipo"), mov.get("de")
        if tipo not in _TIPOS_CON_DESTINO:
            continue
        if "a_pos" not in mov:
            destino, origen = None, ""
            a = mov.get("a")
            if isinstance(a, dict):
                destino, origen = _punto_xy(a, tipo_pista), "'a' con coordenadas"
            elif isinstance(a, str) and a in actuales:
                if tipo == "bloqueo" and a in ids_defensa:
                    destino, origen = actuales[a], f"posición de {a}"
            elif isinstance(a, str):
                destino, origen = _punto_xy(a, tipo_pista), f"'a'='{a}'"
            if destino is None:
                siguiente = next((m for m in secuencia[i + 1:] if m.get("de") == de), None)
                if siguiente is not None and "desde" in siguiente:
                    destino, origen = _punto_xy(siguiente["desde"], tipo_pista), "inicio del siguiente movimiento"
            if destino is not None:
                mov["a_pos"] = dict(destino)
                if origen.startswith("'a'"):
                    mov.pop("a", None)
                reparaciones.append(f"a_pos de '{tipo}' de {de} tomado de {origen}")
        if "a_pos" in mov and de in actuales:
            actuales[de] = _punto_xy(mov["a_pos"], tipo_pista)
    return reparaciones


def _separar_jugadores(jugadores: list, tipo_pista: str) -> list[str]:
    """Separa lo mínimo los jugadores a menos de DISTANCIA_MINIMA (solapes.separar_puntos;
    el primero declarado se queda, el siguiente se aparta). Solo modifica el diagrama si
    todos caben; si alguno no tiene hueco cerca no toca nada y el validador lo rechaza."""
    puntos = [posicion_de(j, tipo_pista) for j in jugadores]
    nuevos, sin_sitio = separar_puntos(puntos)
    if sin_sitio:
        return []
    reparaciones = []
    for j, antes, despues in zip(jugadores, puntos, nuevos):
        if despues is not antes:
            j["x"], j["y"] = despues
            j.pop("pos", None)
            reparaciones.append(f"{j.get('id')} separado de ({antes[0]}, {antes[1]}) a ({despues[0]}, {despues[1]})")
    return reparaciones


def _recortar_al_conteo(diagrama: dict, conteo: tuple[int, int]) -> list[str]:
    """Si el nombre dice AcB y el diagrama trae jugadores de MÁS (el modelo dibuja la fila de espera o un
    segundo atacante en un 1c1), quita los sobrantes y los movimientos que los nombran. Se quedan los que
    más se mueven (empate: el portador del balón, luego el declarado antes). Nunca añade jugadores: si
    faltan, el validador rechaza. Si el portador se quita, el balón pasa al primer atacante que queda. Si
    quitar a los sobrantes dejaría sin ningún movimiento a los atacantes que quedan, no toca nada (el
    validador rechaza y se reintenta). Modifica el diagrama y devuelve la descripción de cada recorte."""
    movimientos = [m for m in (diagrama.get("movimientos") or []) if isinstance(m, dict)]
    portador = (diagrama.get("balon_inicio") or {}).get("portador")

    def actividad(jugador_id) -> int:
        return sum(1 for m in movimientos if m.get("de") == jugador_id)

    nuevos, quitados = {}, []
    for clave, cuantos in (("jugadores_ataque", conteo[0]), ("jugadores_defensa", conteo[1])):
        jugadores = diagrama.get(clave) or []
        if len(jugadores) <= cuantos:
            continue
        orden = sorted(range(len(jugadores)),
                       key=lambda i: (-actividad(jugadores[i].get("id")), jugadores[i].get("id") != portador, i))
        se_quedan = set(orden[:cuantos])
        quitados += [j.get("id") for i, j in enumerate(jugadores) if i not in se_quedan]
        nuevos[clave] = [j for i, j in enumerate(jugadores) if i in se_quedan]
    if not quitados:
        return []
    restantes = [m for m in movimientos if m.get("de") not in quitados and m.get("a") not in quitados]
    atacantes = {j.get("id") for j in nuevos.get("jugadores_ataque", diagrama.get("jugadores_ataque") or [])}
    if movimientos and not any(m.get("de") in atacantes for m in restantes):
        return []          # el recorte dejaría el diagrama sin acción: mejor reintentar que dibujar eso
    diagrama.update(nuevos)
    diagrama["movimientos"] = restantes
    if portador in quitados and atacantes:
        primero = next(j.get("id") for j in diagrama["jugadores_ataque"])
        diagrama["balon_inicio"] = {**(diagrama.get("balon_inicio") or {}), "portador": primero}
    return [f"sobran jugadores para {conteo[0]}c{conteo[1]}: quitados {', '.join(map(str, quitados))}"]


def _validar_diagrama(diagrama: dict, nombre_ejercicio: str = "") -> str | None:
    """Valida coherencia semántica del diagrama que el JSON Schema no puede expresar:
    referencias de movimientos a jugadores realmente declarados, posiciones con nombre
    conocidas, y que el nº de jugadores coincide con lo que dice el nombre (p.ej. "1c1"
    = 1 atacante + 1 defensor). Devuelve None si es válido, o una descripción del error
    (para reintentar con el modelo señalándoselo) si no lo es.

    Antes de rechazar, repara en el propio diagrama lo que tiene arreglo determinista:
    jugadores de más respecto al AcB del nombre (_recortar_al_conteo), a_pos que se deduce
    del diagrama (_reparar_a_pos) y jugadores demasiado cerca que caben separándolos un
    poco (_separar_jugadores). OJO: MUTA el diagrama que recibe, también si al final lo
    rechaza; quien quiera conservar el original debe pasar una copia profunda."""
    ataque  = diagrama.get("jugadores_ataque") or []
    defensa = diagrama.get("jugadores_defensa") or []
    if not ataque:
        return "jugadores_ataque no puede estar vacío"

    ids = [j.get("id") for j in ataque] + [j.get("id") for j in defensa]
    if len(set(ids)) != len(ids):
        return "hay ids de jugador repetidos entre jugadores_ataque y jugadores_defensa"
    ids = set(ids)
    # El id se escribe tal cual en el SVG que la web inserta en la página: solo etiquetas cortas (A1, D3, E2…).
    malo = next((i for i in ids if not isinstance(i, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,6}", i)), None)
    if malo is not None:
        return f"id de jugador no válido {malo!r}: usa etiquetas cortas como A1 o D1"

    # Toda posición (x/y o nombre de la tabla de posiciones canónicas) tiene que resolverse.
    tipo_pista = diagrama.get("tipo", "media_pista")
    for j in ataque + defensa:
        try:
            posicion_de(j, tipo_pista)
        except ValueError as e:
            return f"jugador '{j.get('id')}': {e}"
    for n, cono in enumerate(diagrama.get("conos") or [], start=1):
        try:
            posicion_de(cono, tipo_pista)
        except ValueError as e:
            return f"cono {n}: {e}"
    for mov in diagrama.get("movimientos") or []:
        if "a_pos" in mov:
            try:
                posicion_de(mov["a_pos"], tipo_pista)
            except ValueError as e:
                return f"movimiento '{mov.get('tipo')}' de '{mov.get('de')}': {e}"

    # Jugadores de más respecto al nombre (AcB): se recortan antes de reparar el resto, que ya no los ve.
    conteo = _extraer_conteo_nc_m(nombre_ejercicio)
    recortes = _recortar_al_conteo(diagrama, conteo) if conteo else []
    if recortes:
        ataque  = diagrama.get("jugadores_ataque") or []
        defensa = diagrama.get("jugadores_defensa") or []
        if not ataque:
            return "jugadores_ataque no puede estar vacío"
        ids = {j.get("id") for j in ataque + defensa}      # tras recortar, los ids válidos son los que quedan

    reparaciones = recortes + _reparar_a_pos(diagrama, {j.get("id") for j in defensa}, tipo_pista)

    # Distancia mínima entre jugadores: en ejercicios "cara a cara muy cerca"
    # (p.ej. 1c1 de protección) el modelo a veces coloca atacante y defensor casi
    # en la misma coordenada — sus círculos se solapan en el render y uno queda
    # ilegible. 8 unidades (sistema 0-100) da un margen visible sin impedir
    # emparejamientos realmente pegados (un defensor presionando de cerca).
    # Si hay sitio, se separan lo mínimo; si no, se rechaza.
    MIN_DIST_JUGADORES = DISTANCIA_MINIMA
    todos = ataque + defensa
    reparaciones += _separar_jugadores(todos, tipo_pista)
    for i in range(len(todos)):
        for j in range(i + 1, len(todos)):
            p1, p2 = todos[i], todos[j]
            (x1, y1), (x2, y2) = posicion_de(p1, tipo_pista), posicion_de(p2, tipo_pista)
            dist = ((x1 - x2) ** 2 + (y1 - y2) ** 2) ** 0.5
            if dist < MIN_DIST_JUGADORES:
                return (
                    f"jugadores '{p1.get('id')}' y '{p2.get('id')}' están demasiado cerca "
                    f"({dist:.1f} unidades, mínimo {MIN_DIST_JUGADORES}) — sus círculos se solaparían "
                    "en el diagrama, sepáralos aunque el ejercicio sea de marca cercana"
                )
    if reparaciones:
        logger.info(f"  ↺ Diagrama reparado: {'; '.join(reparaciones)}")

    if conteo:
        n_ataque, n_defensa = conteo
        if len(ataque) != n_ataque or len(defensa) != n_defensa:
            return (
                f"el nombre del ejercicio indica {n_ataque}c{n_defensa} pero el diagrama "
                f"tiene {len(ataque)} atacante(s) y {len(defensa)} defensor(es)"
            )

    portador = (diagrama.get("balon_inicio") or {}).get("portador")
    inicio = diagrama.get("balon_inicio") or {}
    if "portadores" in inicio:
        varios = inicio["portadores"]
        if (portador or "por_jugador" in inicio or not isinstance(varios, list) or not varios
                or not all(isinstance(j, str) and j in ids for j in varios) or len(set(varios)) != len(varios)):
            return "Los portadores deben ser jugadores distintos del dibujo y usar un solo modo de balón"
    if "marcas" in diagrama:
        from diagram_renderer import COLORES_ARO, TIPOS_MARCA
        marcas = diagrama["marcas"]
        if not isinstance(marcas, list) or len(marcas) > 24:
            return "Se admiten hasta 24 marcas"
        for m in marcas:
            if (not isinstance(m, dict) or m.get("tipo") not in TIPOS_MARCA
                    or not all(type(m.get(k)) in (int, float) and 0 <= m[k] <= 100 for k in ("x", "y"))):
                return "Marca de pista no válida"
            if "color" in m and (m["tipo"] != "aro" or not isinstance(m["color"], str)
                                 or m["color"] not in COLORES_ARO):
                return "Color de aro de suelo no válido"
    if "por_jugador" in inicio:
        cantidad = inicio["por_jugador"]
        if type(cantidad) is not int or cantidad not in (1, 2) or portador:
            return "Elige un portador o uno o dos balones por jugador"
    if portador and portador not in ids:
        return f"balon_inicio.portador='{portador}' no es un jugador declarado"

    for mov in diagrama.get("movimientos") or []:
        de = mov.get("de")
        if de not in ids:
            return f"movimiento con de='{de}' no coincide con ningún jugador declarado"
        tipo = mov.get("tipo")
        if tipo == "pase":
            a = mov.get("a")
            if a not in ids:
                return f"movimiento 'pase' con a='{a}' no coincide con ningún jugador declarado"
        elif tipo in ("desplazamiento", "bote", "bloqueo") and "a_pos" not in mov:
            return f"movimiento '{tipo}' sin 'a_pos'"
        elif tipo not in ("desplazamiento", "bote", "bloqueo", "tiro", "pase"):
            return f"tipo de movimiento desconocido: '{tipo}'"

    return None


_SIN_DEFENSORES = re.compile(r"\bsin\s+(?:defensor(?:es)?|defensa|oposicion|rivales?|adversarios?)\b|\b\dc0\b")
_CON_DEFENSORES = re.compile(r"\bcon\s+(?:un\s+|dos\s+)?defensor(?:es)?\b|\bdefensor(?:es)?\s+(?:activo|que\s+)|\b\dc[1-9]\b")


_CONTEO = re.compile(r"\b([1-9])\s*c(?:ontra)?\s*([0-9])\b", re.I)
_AUSENCIA = re.compile(r"\b(?:no hay|sin|ausencia de) (?:defensa|defensores?|defensor|oposicion)\b")
_OPOSICION_ACTIVA = re.compile(
    r"\b(?:defensor(?:es)?|defiend\w*|rival\w*|adversari\w*|con (?:la )?(?:defensa|oposicion)|"
    r"defensa (?:real|activa|pasiva)|(?:introduc\w*|anad\w*|agreg\w*) (?:una )?(?:defensa|oposicion))\b"
)


def nombre_sin_oposicion(nombre: str, descripcion: str) -> str:
    """Reconcile a stale score in an explicitly unopposed drill, preserving progressions."""
    conteos = list(_CONTEO.finditer(nombre))
    if len(conteos) != 1 or conteos[0][2] == "0":
        return nombre
    titulo = _sin_acentos(_CONTEO.sub("", nombre))
    if re.search(r"\b(?:primero|luego|despues|progresion|a)\s*$", _sin_acentos(nombre[:conteos[0].start()]).strip()):
        return nombre
    texto = _sin_acentos(descripcion)
    if not (_SIN_DEFENSORES.search(titulo) and _AUSENCIA.search(texto)):
        return nombre
    resto = _AUSENCIA.sub("", titulo + " " + texto)
    if _OPOSICION_ACTIVA.search(resto) or _CONTEO.search(resto):
        return nombre
    return _CONTEO.sub(r"\g<1>c0", nombre)


def _sin_defensores_si_no_hay(diagrama: dict, nombre: str, descripcion: str) -> dict:
    """El modelo pequeño a veces dibuja un defensor en un ejercicio que el texto declara sin oposición («sin defensor»,
    «1c0»). Si el nombre lo dice, o la descripción lo dice y no menciona defensores en ningún otro momento, se quitan
    los defensores del dibujo y los movimientos que salen de ellos o les apuntan."""
    nombre_n, desc_n = _sin_acentos(nombre), _sin_acentos(descripcion)
    if any(m[2] != "0" for m in _CONTEO.finditer(nombre_n)):
        return diagrama
    sin_oposicion = _SIN_DEFENSORES.search(nombre_n) or (
        _SIN_DEFENSORES.search(desc_n) and not _CON_DEFENSORES.search(f"{nombre_n} {desc_n}"))
    if not sin_oposicion or not diagrama.get("jugadores_defensa"):
        return diagrama
    ids = {j.get("id") for j in diagrama["jugadores_defensa"]}
    limpio = dict(diagrama, jugadores_defensa=[])
    limpio["movimientos"] = [m for m in diagrama.get("movimientos", [])
                             if m.get("de") not in ids and m.get("a") not in ids]
    logger.info("Defensores quitados del diagrama sin oposición")
    return limpio


def generar_coordenadas_ejercicio(descripcion: str, nombre: str) -> dict | None:
    """Genera coordenadas precisas basadas en la descripción del ejercicio.
    JSON Schema restringe la forma (Ollama/XGrammar); _validar_diagrama comprueba
    lo que el schema no puede (conteo de jugadores, referencias cruzadas). Si el
    primer intento no pasa la validación semántica, reintenta una vez señalando el
    error concreto; si sigue sin ser válido, no hay diagrama — preferible a uno que
    contradice el texto."""

    # Ejemplos más variados para que el modelo aprenda patrones
    ejemplos = [
        {
            "tipo": "media_pista",
            "jugadores_ataque": [
                {"id": "A1", "rol": "base", "x": 6, "y": 22},
                {"id": "A2", "rol": "ala", "x": 35, "y": 41},
                {"id": "A3", "rol": "alero", "x": 65, "y": 41},
                {"id": "A4", "rol": "pivot", "x": 94, "y": 22}
            ],
            "jugadores_defensa": [],
            "balon_inicio": {"portador": "A1"},
            "movimientos": [
                {"de": "A1", "a_pos": {"x": 35, "y": 41}, "tipo": "desplazamiento", "orden": 1},
                {"de": "A1", "tipo": "tiro", "orden": 2}
            ],
            "conos": [{"x": 25, "y": 50}, {"x": 75, "y": 50}]
        },
        {
            "tipo": "media_pista",
            "jugadores_ataque": [
                {"id": "A1", "rol": "base", "x": 50, "y": 65},
                {"id": "A2", "rol": "escolta", "x": 75, "y": 50}
            ],
            "jugadores_defensa": [
                {"id": "D1", "rol": "defensor", "x": 50, "y": 55}
            ],
            "balon_inicio": {"portador": "A1"},
            "movimientos": [
                {"de": "A1", "a": "A2", "tipo": "pase", "orden": 1},
                {"de": "A2", "tipo": "tiro", "orden": 2}
            ],
            "conos": []
        },
        {
            "tipo": "media_pista",
            "jugadores_ataque": [
                {"id": "A1", "rol": "base", "x": 50, "y": 65},
                {"id": "A2", "rol": "alero", "x": 78, "y": 50}
            ],
            "jugadores_defensa": [
                {"id": "D2", "rol": "defensor", "x": 74, "y": 43}
            ],
            "balon_inicio": {"portador": "A1"},
            "movimientos": [
                {"de": "A1", "a": "A2", "tipo": "pase", "orden": 1},
                {"de": "A2", "a_pos": {"x": 62, "y": 28}, "tipo": "bote", "curva": True, "orden": 2},
                {"de": "A2", "tipo": "tiro", "orden": 3}
            ],
            "conos": []
        }
    ]

    # Si el nombre indica la situación numérica (1c1, 2c1, 3c0...), el recuento exacto de jugadores es un dato
    # del ejercicio, no una regla más entre otras once: así se le da al modelo, de forma destacada.
    conteo = _extraer_conteo_nc_m(nombre)
    recuento = (
        f"\nNÚMERO DE JUGADORES (obligatorio, lo dice el nombre «{nombre}»): jugadores_ataque debe tener "
        f"EXACTAMENTE {conteo[0]} y jugadores_defensa debe tener EXACTAMENTE {conteo[1]}.\n"
        if conteo else ""
    )

    prompt = f"""Genera coordenadas JSON para este ejercicio de baloncesto.

EJERCICIO: {nombre}
DESCRIPCIÓN: {descripcion}
{recuento}
SISTEMA DE COORDENADAS (media pista, 0-100):
- X=0 lateral izquierdo, X=100 lateral derecho, X=50 centro
- Y=0 baseline (bajo el aro), Y=100 línea de medio campo

POSICIONES CANÓNICAS:
- Canasta: (50, 11)
- Baseline centro: (50, 5)
- Poste bajo derecho: (38, 18), poste bajo izquierdo: (62, 18)
- Esquina triple derecha: (6, 22), esquina triple izquierda: (94, 22)
- Poste alto derecho: (38, 36), poste alto izquierdo: (62, 36)
- Codo TL derecho: (35, 41), codo TL izquierdo: (65, 41), línea TL centro: (50, 41)
- Ala derecha: (15, 50), ala izquierda: (85, 50)
- 45° derecho: (25, 50), 45° izquierdo: (75, 50)
- Arco triple top: (50, 60)
- Cabecera triple: (50, 65)
- Centro medio campo: (50, 100)

TIPOS DE MOVIMIENTO:
- desplazamiento: jugador se mueve SIN balón (de + a_pos). Línea continua.
- pase: jugador pasa el balón a otro (de + a id). Línea punteada.
- bote: jugador avanza BOTANDO (de + a_pos). Línea ondulada. Actualiza su posición.
- tiro: jugador lanza al aro (solo de). Flecha verde.
- bloqueo: jugador planta bloqueo en a_pos (de + a_pos). Línea roja + barra perpendicular.

Campo opcional "curva" (en cualquier movimiento): true o número de píxeles.
Usar "curva" cuando el jugador rodea a un defensor o el trayecto no es recto.

REGLAS CRÍTICAS:
1. jugadores_ataque = TODOS los jugadores atacantes/pasadores/tiradores (personas)
2. jugadores_defensa = TODOS los jugadores defensores (personas)
3. conos = SOLO pylons/conos físicos en el suelo para delimitar zonas, NO jugadores
4. El número de jugadores_ataque y jugadores_defensa tiene que coincidir con lo que diga
   el NOMBRE o la DESCRIPCIÓN (ej. "1c1" o "1 contra 1" = 1 atacante y 1 defensor exactos,
   nunca añadas un segundo atacante; "3c0" = 3 atacantes, 0 defensores; "2c1" = 2 atacantes,
   1 defensor). Si describe a UN SOLO jugador entrenando individualmente (bote, tiro,
   técnica en solitario, circuito de conos) → usa exactamente 1 jugador_ataque, NUNCA
   inventes un intercambio de pases entre varios jugadores si la descripción no menciona
   pase explícitamente. Solo usa 2+ jugadores si el texto describe interacción real entre
   ellos (pase, defensa, competición por parejas). Ante la duda entre "inventar más
   jugadores" o "menos", elige siempre menos.
5. Si la descripción menciona "esquinas y alas" → coloca jugadores en (6,22), (25,50), (75,50), (94,22)
6. Si dice "codo TL" → usa (35,41) o (65,41)
7. Si un jugador tira, añade movimiento tipo "tiro" desde ese jugador
8. Si hay pase, añade movimiento tipo "pase"
9. Si un jugador bota hacia delante, usa "bote" (no "desplazamiento")
10. Si el jugador rodea un defensor al botar, añade "curva": true al bote
11. NUNCA uses conos para representar jugadores en espera

EJEMPLOS:
{json.dumps(ejemplos[0], indent=2, ensure_ascii=False)}

{json.dumps(ejemplos[1], indent=2, ensure_ascii=False)}

Genera SOLO el JSON (sin explicaciones):"""

    def _pedir(prompt_txt: str) -> dict | None:
        try:
            response = requests.post(
                f"{OLLAMA_URL}/api/generate",
                json={
                    "model":   MODEL,
                    "prompt":  prompt_txt,
                    "format":  _DIAGRAMA_JSON_SCHEMA,
                    "think":   False,          # Qwen3: sin thinking para JSON estructurado
                    "stream":  False,
                    "options": {
                        "temperature": 0.2,
                        "num_predict": 800,
                        "top_k": 40,
                    },
                },
                timeout=120,
            )
            response.raise_for_status()
            return json.loads(response.json()["response"].strip())
        except Exception as e:
            logger.warning(f"  ✗ Error generando coordenadas: {e}")
            return None

    diagrama = _pedir(prompt)
    if diagrama is None:
        return None

    error = _validar_diagrama(diagrama, nombre)
    if error:
        logger.warning("Diagrama inválido. Reintentando...")
        prompt_retry = (
            prompt
            + f"\n\nTu intento anterior tenía este error, corrígelo: {error}\n"
              f"Diagrama anterior (no lo repitas igual):\n{json.dumps(diagrama, ensure_ascii=False)}\n\n"
              "Genera SOLO el JSON corregido:"
        )
        diagrama = _pedir(prompt_retry)
        if diagrama is None:
            return None
        error = _validar_diagrama(diagrama, nombre)
        if error:
            logger.warning("Diagrama inválido tras el reintento")
            return None

    diagrama = _sin_defensores_si_no_hay(diagrama, nombre, descripcion)
    logger.info(
        f"  ✓ Coordenadas generadas: {len(diagrama.get('jugadores_ataque', []))} atacantes, "
        f"{len(diagrama.get('jugadores_defensa', []))} defensores"
    )
    return diagrama
