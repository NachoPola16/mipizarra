"""Material de entrenamiento: qué pide cada ficha y qué dice el entrenador que no tiene.

El campo `material` de las fichas es texto libre; aquí se traduce a un vocabulario cerrado. Balones y canastas
se dan por supuestos. Cada ficha pide una lista de grupos: de cada grupo basta con tener uno («cono o aro»)."""
import re
import unicodedata

# id -> expresión sobre el texto sin acentos
MATERIAL = {
    "conos": r"\bconos?\b",
    "aros": r"\baros?\b",
    "petos": r"\b(?:petos?|chalecos?|camisetas? de color(?:es)?)\b",
    "picas": r"\b(?:picas?|churros?)\b",
    "escudos": r"\b(?:escudos?|colchonetas?)\b",
    "escalera": r"\bescaleras? de (?:agilidad|coordinacion)\b|\bescaleras? (?:o|y) (?:cinta|cuerda)",
    "cuerdas": r"\b(?:cuerdas?|cintas?)\b",
    "panuelos": r"\b(?:panuelos?|trozos? de tela|cintas? de tela)\b",
    "tenis": r"\bpelotas? de tenis\b",
    "globos": r"\bglobos?\b",
    "sillas": r"\bsillas?\b",
}

# «un aro» a secas es la canasta: el aro de suelo va en plural o con apellido
_ARO_DE_SUELO = re.compile(r"\baros\b|\baro (?:plano|de plastico|de gimnasia|de referencia|de colores|en el suelo)")
# alternativas que no son material: si valen, no se exige nada
_SIN_MATERIAL_VALE = re.compile(r"\bo (?:un |una |unas )?(?:marcas?|linea|companero)|\bo dos companeros|\bmarcas? o\b"
                                r"|obstaculo humano|opcional|variante")
_TROZOS = re.compile(r"[;.]|,| y (?!cuerdas en)")


def _plano(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFD", str(texto or "").lower())
    return "".join(c for c in descompuesto if unicodedata.category(c) != "Mn")


def _en(texto: str) -> set[str]:
    return {nombre for nombre, patron in MATERIAL.items() if re.search(patron, texto)}


def requisitos(ficha: dict) -> list[frozenset]:
    """Grupos de material que la ficha necesita. Sin campo `material`, se lee la descripción."""
    texto = _plano(ficha.get("material"))
    ingles = _plano(((ficha.get("i18n") or {}).get("en") or {}).get("material"))
    es_campo = bool(texto)
    if not es_campo:
        texto = _plano(f"{ficha.get('descripcion', '')} {' '.join(ficha.get('puntos_clave') or [])}")
    grupos: list[frozenset] = []
    for trozo in _TROZOS.split(texto):
        if _SIN_MATERIAL_VALE.search(trozo):
            continue
        hay = _en(trozo)
        if "aros" in hay:
            canasta = (es_campo and ingles and "hoop" not in ingles) or not (
                _ARO_DE_SUELO.search(trozo) or "conos" in hay and re.search(r"\bcono o aro\b", trozo))
            if canasta:
                hay.discard("aros")
        if not hay:
            continue
        alternativas = [frozenset(hay)] if re.search(r"\bo\b|/", trozo) else [frozenset([x]) for x in hay]
        grupos.extend(g for g in alternativas if g not in grupos)
    return grupos


def material_de(ficha: dict) -> set[str]:
    """Todo el material que la ficha nombra (para buscar fichas por material)."""
    return set().union(*requisitos(ficha))


def limitar_por_material(ejercicios: list, sin_material) -> list:
    """Solo las fichas que se pueden hacer sin lo que falta."""
    falta = set(sin_material or ()) & set(MATERIAL)
    if not falta:
        return ejercicios
    return [e for e in ejercicios if all(grupo - falta for grupo in requisitos(e))]


def mencionado(texto: str, sin_material) -> list[str]:
    """Material que falta y aun así aparece en un texto redactado."""
    plano = _plano(texto)
    plano = re.sub(r"\bsin (?:\w+ ){0,1}(?:conos?|aros|petos?)\b", " ", plano)      # «sin conos» no es usarlos
    hallados = {x for x in _en(plano) if x in set(sin_material or ())}
    if "aros" in hallados and not _ARO_DE_SUELO.search(plano):
        hallados.discard("aros")
    return sorted(hallados)


# ── Lo que el entrenador escribe en el objetivo ──────────────────────────────
_NOMBRES = dict(MATERIAL, escalera=r"\bescaleras?\b", tenis=r"\b(?:pelotas? de )?tenis\b")
_COSA = (r"(?:conos?|aros?(?: de suelo)?|petos?|chalecos?|picas?|churros?|escudos?|colchonetas?|escaleras?(?: de agilidad)?"
         r"|cuerdas?|cintas?|panuelos?|pelotas? de tenis|globos?|sillas?|balones|balon|canastas?|colas)")
_LISTA = rf"(?:(?:el |la |los |las |de |ningun[oa]? |mas )*{_COSA}(?:\s*(?:,|y|ni|o|e)\s*)?)+"
_NIEGA = re.compile(rf"\b(?:sin|no (?:tengo|tenemos|hay|dispongo de|disponemos de|contamos con|cuento con))\s+{_LISTA}")
_SOLO = re.compile(rf"\b(?:solo|solamente|unicamente)\s+(?:(?:tengo|tenemos|hay|dispongo de|disponemos de|contamos con|cuento con|con)\s+){_LISTA}")
_SIN_NADA = re.compile(r"\bsin (?:ningun |nada de )?material\b|\bno (?:tengo|tenemos|hay) (?:nada de )?material\b")


def _nombrados(frase: str) -> set[str]:
    hay = {nombre for nombre, patron in _NOMBRES.items() if re.search(patron, frase)}
    if re.search(r"\bcolas\b", frase) and re.search(r"\b(?:tengo|tenemos|hay|dispongo|contamos|cuento)\b", frase):
        hay.add("panuelos")        # «sin colas» a secas es sin filas de espera
    return hay


def leer_objetivo(objetivo: str) -> tuple[str, set[str]]:
    """(objetivo sin las frases sobre material, material que falta según esas frases)."""
    plano = _plano(objetivo)
    falta: set[str] = set()
    tramos = []
    for hallazgo in _SIN_NADA.finditer(plano):
        falta |= set(MATERIAL)
        tramos.append(hallazgo.span())
    for hallazgo in _SOLO.finditer(plano):
        falta |= set(MATERIAL) - _nombrados(hallazgo.group(0))
        tramos.append(hallazgo.span())
    for hallazgo in _NIEGA.finditer(plano):
        nombrados = _nombrados(hallazgo.group(0))
        if nombrados:
            falta |= nombrados
            tramos.append(hallazgo.span())
    # sin acentos la cadena NFC conserva la longitud, así que los tramos valen para el original
    limpio = unicodedata.normalize("NFC", objetivo)
    for ini, fin in sorted(tramos, reverse=True):
        limpio = limpio[:ini] + " " + limpio[fin:]
    limpio = re.sub(r"\s+", " ", limpio).strip(" ,;.:")
    return limpio if re.search(r"\w{3,}", limpio) else "", falta


def frase_prompt(falta) -> str:
    nombres = {"panuelos": "pañuelos ni colas", "tenis": "pelotas de tenis", "picas": "picas ni churros",
               "escudos": "escudos ni colchonetas", "escalera": "escalera de agilidad", "cuerdas": "cuerdas ni cinta",
               "aros": "aros de suelo"}
    lista = ", ".join(nombres.get(x, x) for x in sorted(set(falta) & set(MATERIAL)))
    return (f"MATERIAL: no hay {lista}. No lo uses en ningún ejercicio ni juego; si hace falta marcar algo, "
            f"usa las líneas de la pista o a un compañero.\n\n") if lista else ""
