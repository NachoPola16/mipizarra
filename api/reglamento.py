# api/reglamento.py
"""Modo 3: dudas de reglamento y fundamentos técnicos, por ámbito (general o comunidad autónoma)."""
import logging
import re

import requests
from cliente_modelo import FalloModelo, pedir_texto

from config import AMBITO_GENERAL, MODEL_REGLAMENTO, MODEL_SESION, OLLAMA_URL
from contexto import consultar_coleccion, nombre_ambito, normalizar_ambito
from prompts import SYSTEM_REGLAMENTO

logger = logging.getLogger(__name__)

# ── Modo 3: Reglamento y dudas técnicas ─────────────────────────────────────

# SYSTEM_REGLAMENTO importado de api/prompts.py


# Vocabulario de la calle → vocabulario del reglamento. La búsqueda por significado se desorienta con «cuartos» o
# «niños» cuando el texto dice «periodos» y «jugadores»: se añaden los términos del reglamento a la consulta
# (solo a la que se busca; el modelo recibe la pregunta tal como se escribió).
_SINONIMOS_REGLAMENTO = (
    (r"\bcuartos?\b|\bparte[s]? del partido\b", "periodos"),
    (r"\bni[ñn]os?\b|\bni[ñn]as?\b|\bcr[ií]os?\b|\bchavales?\b|\bchic[oa]s?\b|\bpeques?\b|\bcrios?\b", "jugadores"),
    (r"\bbenjam[ií]n(?:es)?\b|\balev[ií]n(?:es)?\b|\bmini\b|\bminibasqu?et\b|\bminibasket\b|\bu-?(?:10|12)\b",
     "minibasket benjamín alevín"),
    (r"\bminutos? (?:jugados?|de juego)\b|\btiempo de juego\b|\bjuegan?\b|\bjugar\b|\bjugad[oa]s?\b|\bparticip\w+\b",
     "participación mínima periodos"),
    (r"\breloj de (?:posesi[oó]n|ataque)\b|\bposesi[oó]n de(?:l)? bal[oó]n\b|\bcu[aá]nto dura la posesi[oó]n\b",
     "24 segundos efectuar un tiro a canasta"),
    (r"\binterferencia\b|\bt[aá]pon(?:es|ar)?\b|\btapar\b|\btocar el bal[oó]n (?:cuando |al )?(?:baja|bajar|cae)\b",
     "goaltending interferencia trayectoria descendente"),
    (r"\bacta\b|\bapunt\w+\b|\binscrib\w+\b|\binscrit\w+\b|\bm[ií]nimo de jugadores\b|\bcon cu[aá]ntos\b",
     "mínimo de jugadores en el acta"),
    (r"\bcambios?\b|\bsustituci\w+\b", "sustituciones cambios"),
    (r"\bfaltas?\b", "faltas personales"),
    (r"\bpelota\b|\bbola\b", "balón"),
    (r"\bcruzar el campo\b|\bmedio campo\b|\bsubir (?:la bola|el bal[oó]n)\b|\bpista delantera\b",
     "8 segundos para avanzar a pista delantera"),
    (r"\bbonus\b|\bbono\b|\bpenalizaci[oó]n\b", "faltas de equipo tiros libres"),
    (r"\bespacio vertical\b|\bcilindro\b", "cilindro"),
    (r"\bdos manos\b|\bdoble bote\b|\bbotar dos veces\b|\bbotado dos veces\b", "doble regate ambas manos"),
    (r"\bsin esperar al [aá]rbitro\b|\bsin que el [aá]rbitro\b|\bsaque r[aá]pido\b", "saque rápido"),
    (r"\bgestos?\b|\bse[ñn]al(?:es)?\b|\bse[ñn]ala\w*\b|\bbrazos? del [aá]rbitro\b", "señales arbitrales"),
)


def consulta_ampliada(pregunta: str) -> str:
    """La pregunta más los términos del reglamento que equivalen a lo que se ha escrito, sin repetir."""
    texto = pregunta.lower()
    extra: list[str] = []
    for patron, termino in _SINONIMOS_REGLAMENTO:
        if re.search(patron, texto) and termino not in extra:
            extra.append(termino)
    return f"{pregunta} {' '.join(extra)}".strip() if extra else pregunta


def recuperar_contexto_reglamento(pregunta: str, ambito: str = AMBITO_GENERAL) -> list[str]:
    """Fragmentos de reglamento que recibe el modelo para esa pregunta y ámbito, ya con su presupuesto de
    caracteres por colección. Es lo que de verdad llega al prompt: tools/evaluar_reglamento_coloquial.py mide
    sobre esto, no sobre la búsqueda suelta."""
    ambito = normalizar_ambito(ambito)
    especifico = ambito != AMBITO_GENERAL
    nombre = nombre_ambito(ambito)
    filtro_general = {"ambito": AMBITO_GENERAL}
    filtro_ccaa = {"ambito": ambito}
    consulta = consulta_ampliada(pregunta)      # solo para buscar; al modelo le llega la pregunta original

    # Keep a separate prompt budget for local rules, general rules and coaching material.
    contexto_ccaa = ""
    if especifico:
        contexto_ccaa = consultar_coleccion("reglamento_md", consulta, n_resultados=6, where=filtro_ccaa)[:2800]
    if _consulta_cupo(pregunta):
        filtro_general = {"$and": [filtro_general, {"documento": "reglamento_fiba_normas_clave.md"},
                                   {"seccion": "Estructura del partido (FIBA senior)"}]}
    contexto_general = consultar_coleccion("reglamento_md", consulta, n_resultados=6, where=filtro_general)[:3600]
    contexto_curado = "" if _consulta_cupo(pregunta) else consultar_coleccion("teoria_md", consulta, n_resultados=2)

    partes = []
    if contexto_ccaa:
        partes.append(f"--- NORMATIVA DE {nombre.upper()} (prevalece sobre la general) ---\n{contexto_ccaa}")
    if contexto_general:
        partes.append(f"--- REGLAMENTO GENERAL (FIBA / federación española) ---\n{contexto_general}")
    if contexto_curado:
        partes.append(f"--- MATERIAL PROPIO ---\n{contexto_curado[:1000]}")
    return partes


def _reloj_tras_rebote(pregunta: str, partes: list[str]) -> str | None:
    """Return the reviewed rule verbatim for a simple shot-clock question after rim contact."""
    texto = pregunta.casefold()
    if not (re.search(r"\b(?:rebote|rebotea|recupera\w*)\b", texto)
            and re.search(r"\b(?:segundos?|reloj|posesi[oó]n)\b", texto)
            and re.search(r"\b(?:toca|tocado|toc[oó]|golpea|da en) (?:el )?aro\b", texto)):
        return None
    if re.search(r"\b(?:no|sin|libres?|falta|saque|mini\w*|u-?\d+|nba|pr[oó]rroga|periodo|cuarto)\b", texto):
        return None
    for parte in partes:
        if parte.startswith("--- REGLAMENTO GENERAL"):
            encontrado = re.search(r"^### Reloj de posesión tras un rebote \(Art\. [0-9.]+\)\s*\n([^\n]+)$",
                                   parte, re.MULTILINE)
            if encontrado and encontrado[1].endswith("."):
                return encontrado[1]
    return "No encuentro la regla verificada del reloj de posesión tras el rebote en los extractos disponibles."


def _consulta_cupo(pregunta: str) -> bool:
    texto = " ".join(pregunta.casefold().split())
    return bool(
        re.search(r"\b(?:tiempos? muertos?|time[ -]?outs?)\b", texto)
        and re.search(r"\b(?:cu[aá]nt[oa]s|n[uú]mero|cantidad|m[aá]ximo|cupo|total|reparten)\b", texto)
        and not re.search(r"\b(?:dura\w*|segundos|minutos de duraci[oó]n)\b", texto)
    )


def _cupo_tiempos(pregunta: str, partes: list[str], nombre: str, especifico: bool) -> str:
    """Keep local uncertainty separate from the verified FIBA allowance."""
    local = any(p.startswith("--- NORMATIVA DE ") for p in partes)
    aviso = ""
    if especifico:
        aviso = (f"No puedo confirmar el cupo de esta competición de {nombre} con los extractos disponibles."
                 if local else f"No encuentro normativa vigente verificada de {nombre} para esta consulta.")
        aviso += "\n\n"
    if re.search(r"\b(?:mini\w*|benjam[ií]n\w*|prebenjam[ií]n\w*|alev[ií]n\w*|infantil\w*|cadete\w*|"
                 r"escolar\w*|j[uú]nior\w*|formaci[oó]n|u[ -]?\d+|nba|wnba|3\s*[cx×]\s*3|ncaa)\b", pregunta, re.I):
        return aviso + "Para confirmar el cupo necesito las bases vigentes de esa categoría y competición."
    general = next((p for p in partes if p.startswith("--- REGLAMENTO GENERAL")), "")
    regla = " ".join(general.split())
    evidencia = (
        "Cada equipo tiene 2 tiempos muertos en la primera parte y 3 en la segunda parte",
        "un máximo de 2 de esos 3 cuando el reloj marca 2:00 minutos o menos del cuarto cuarto",
        "1 tiempo muerto en cada prórroga",
        "Los tiempos muertos no usados no se acumulan",
    )
    if not all(frase in regla for frase in evidencia):
        return aviso + "No encuentro información suficiente para confirmar el número de tiempos muertos."
    return aviso + (
        "En FIBA 5 contra 5, cada equipo dispone de **5 tiempos muertos** en el tiempo reglamentario "
        "(10 entre ambos equipos).\n\n"
        "• **Primera parte** (cuartos 1 y 2 juntos) — 2 por equipo.\n"
        "• **Segunda parte** (cuartos 3 y 4 juntos) — 3 por equipo. De esos tres, como máximo dos "
        "pueden usarse cuando quedan 2:00 o menos del último cuarto.\n"
        "• **Cada prórroga** — 1 adicional por equipo.\n\n"
        "Los que sobren no se trasladan a la siguiente parte ni a una prórroga."
    )


def responder_duda_reglamento(pregunta: str, ambito: str = AMBITO_GENERAL) -> str:
    """Modo 3: responde una duda de reglamento o fundamento técnico.

    `ambito` es "general" (FIBA / federación española) o una comunidad autónoma
    (carpeta de data/reglamento/). Con una comunidad se recupera primero su normativa
    y se completa con la general: la específica prevalece cuando ambas difieren.

    Consult current rules by scope and add coaching theory when available."""
    ambito = normalizar_ambito(ambito)
    especifico = ambito != AMBITO_GENERAL
    nombre = nombre_ambito(ambito)
    pregunta = " ".join(pregunta.split())
    partes = recuperar_contexto_reglamento(pregunta, ambito)
    if not partes:
        return "No encuentro información para responder a esta consulta en la biblioteca documental."
    if _consulta_cupo(pregunta):
        return _cupo_tiempos(pregunta, partes, nombre, especifico)
    if not especifico:
        regla = _reloj_tras_rebote(pregunta, partes)
        if regla:
            return regla

    sin_norma_local = especifico and not any(p.startswith("--- NORMATIVA DE ") for p in partes)
    if especifico and not sin_norma_local:
        instruccion_ambito = (
            f"ÁMBITO DE LA CONSULTA: {nombre}. Responde con la normativa de {nombre} cuando exista y "
            f"complétala con el reglamento general; si ambas difieren, indica cuál se aplica en {nombre}. "
            f"Si no hay norma específica de {nombre} sobre el asunto, no confirmes qué rige en la competición local. "
            f"Las reglas de juego que no dependen de la comunidad (violaciones, faltas, tiempos, material, "
            f"señales) se responden con el reglamento general de FIBA y de la federación española como en "
            f"cualquier otra consulta: no hace falta que {nombre} las regule para contestarlas.\n"
        )
    else:
        instruccion_ambito = (
            "ÁMBITO DE LA CONSULTA: general (FIBA y federación española). No apliques normas de una "
            "comunidad autónoma concreta; si la respuesta puede variar por comunidad, avísalo.\n"
        )

    mensaje_usuario = f"{instruccion_ambito}\nPREGUNTA: {pregunta}"
    if partes:
        mensaje_usuario = (
            f"{instruccion_ambito}\n"
            f"EXTRACTOS DE REGLAMENTO (si los extractos no respaldan una respuesta normativa, "
            f"indica que no encuentras información suficiente):\n"
            f"{chr(10).join(partes)}\n\nPREGUNTA: {pregunta}"
        )
    # Ollama falla a veces al cargar gemma4 (el proceso muere y devuelve 500 a los ~35 s) y a la segunda carga
    # funciona: se reintenta una vez con el mismo modelo y, si sigue fallando, responde el modelo de sesión
    # (más pequeño, menos preciso en reglamento) avisándolo, antes que dar un error.
    modelos = [MODEL_REGLAMENTO, MODEL_REGLAMENTO]
    if MODEL_SESION != MODEL_REGLAMENTO:
        modelos.append(MODEL_SESION)
    for intento, modelo in enumerate(modelos, start=1):
        try:
            texto = _chat_reglamento(modelo, mensaje_usuario)
        except FalloModelo as e:
            if intento == len(modelos):
                raise
            logger.warning(f"Error en reglamento (intento {intento}, {modelo}): {e}")
            continue
        if modelo != MODEL_REGLAMENTO:
            texto += ("\n\n*(Respuesta generada con el modelo reducido porque el principal no respondió: "
                      "contrástala con el reglamento.)*")
        if sin_norma_local:
            texto = f"No encuentro normativa vigente verificada de {nombre} para esta consulta.\n\n{texto}"
        return texto



def _chat_reglamento(modelo: str, mensaje_usuario: str) -> str:
    texto, _ = pedir_texto(
        f"{OLLAMA_URL}/api/chat",
        json={
            "model": modelo,
            "messages": [
                {"role": "system", "content": SYSTEM_REGLAMENTO},
                {"role": "user", "content": mensaje_usuario},
            ],
            "stream": False,
            "think": False,    # modelos con razonamiento por defecto no deben gastar el presupuesto pensando
            "keep_alive": "30m",   # tras un rato inactivo, cargar el modelo en la GPU tarda 35-100 s: se mantiene cargado
            "options": {"temperature": 0.3, "num_predict": 500, "num_ctx": 6144},
        },
        timeout=180,
    )
    return texto.strip()
