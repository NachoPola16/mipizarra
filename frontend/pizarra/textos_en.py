"""Catálogo ES→EN de la interfaz. La clave es el texto en español tal como está en la plantilla (`{% t "..." %}`) o en
el JavaScript (`tr('...')`); lo que no está aquí se muestra en español. Inglés americano.

Alcance de esta primera fase: cabecera, página principal (sesión y reglamento) y pantalla de entrada. Siguen en
español: Jugadas, Fichas, las páginas legales, los ejemplos (chips) y todo lo que genera el servidor (sesiones,
respuestas de reglamento, textos de las fichas)."""

TEXTOS_EN = {
    # cabecera
    "Saltar al contenido": "Skip to content",
    "Ir al inicio de MiPizarra": "Go to the MiPizarra home page",
    "MiPizarra, ir al inicio": "MiPizarra, go to the home page",
    "Secciones": "Sections",
    "Sesión": "Session",
    "Reglamento": "Rules",
    "Categoría: U16 por defecto": "Age group: U16 by default",
    "U16 por defecto": "U16 by default",
    "Duración: 90 min por defecto": "Duration: 90 min by default",
    "90 min por defecto": "90 min by default",
    "Jugadas": "Plays",
    "Crear ejercicio": "Create drill",
    "Fichas": "Cards",
    "Entrar": "Sign in",
    "Salir": "Sign out",
    "Cerrar sesión de": "Sign out of",
    "Idioma": "Language",
    # página principal: metadatos
    "MiPizarra — Asistente de entrenamiento": "MiPizarra — Training assistant",
    "Genera sesiones de entrenamiento de baloncesto y diagramas tácticos con IA local, a partir de la categoría, la duración y el objetivo del entrenamiento.":
        "Generate basketball practice sessions and tactical diagrams with local AI, based on the age group, the duration and the goal of the practice.",
    "Genera sesiones de entrenamiento de baloncesto y diagramas tácticos con IA local.":
        "Generate basketball practice sessions and tactical diagrams with local AI.",
    # sesión
    "¿Qué quieres trabajar hoy?": "What do you want to work on today?",
    "Escribe tus pautas o deja el campo vacío para que MiPizarra elija un objetivo para el grupo.":
        "Enter instructions or leave the field blank for MiPizarra to choose a goal for your group.",
    "Categoría": "Age group",
    "Categoría: sin especificar": "Age group: any",
    "Sin especificar": "Any",
    "Prebenjamín (U8)": "U8",
    "Benjamín (U10)": "U10",
    "Alevín (U12)": "U12",
    "Infantil (U14)": "U14",
    "Cadete (U16)": "U16",
    "Junior (U18)": "U18",
    "Duración": "Duration",
    "Duración: flexible": "Duration: flexible",
    "Flexible": "Flexible",
    "Jugadores": "Players",
    "Jugadores: sin límite": "Players: no limit",
    "Sin límite": "No limit",
    "Hasta 4": "Up to 4", "Hasta 6": "Up to 6", "Hasta 8": "Up to 8", "Hasta 10": "Up to 10",
    "Hasta 12": "Up to 12", "Hasta 14": "Up to 14", "Hasta 16": "Up to 16",
    "Número máximo de jugadores": "Maximum number of players",
    "Descripción del entrenamiento": "Practice description",
    "Opcional. Por ejemplo, tiro tras recepción y rebote.": "Optional. For example, catch-and-shoot and rebounding.",
    "Generar diagramas": "Generate diagrams",
    "Generar sesión": "Generate session",
    "Enter para generar · Shift+Enter para nueva línea": "Enter to generate · Shift+Enter for a new line",
    "De momento las sesiones, las respuestas del reglamento y los ejercicios se generan en español: escribe el objetivo en español. El inglés llegará por fases.":
        "For now, sessions, rules answers and drills are generated in Spanish: write the goal in Spanish. English will arrive in stages.",
    # reglamento
    "¿Qué quieres saber del reglamento?": "What do you want to know about the rules?",
    "Pregunta sobre reglas, tiempos, categorías o cualquier duda arbitral.":
        "Ask about rules, timing, age groups or any officiating question.",
    "Ámbito": "Scope",
    "Ámbito del reglamento": "Rules scope",
    "Tu pregunta sobre el reglamento": "Your question about the rules",
    "Ej: ¿Es falta técnica si el entrenador entra a la pista?": "E.g.: Is it a technical foul if the coach steps onto the court?",
    "Consultar": "Ask",
    "Enter para consultar · Shift+Enter para nueva línea": "Enter to ask · Shift+Enter for a new line",
    "Respuestas sobre el reglamento": "Answers about the rules",
    "Respuestas": "Answers",
    "Limpiar": "Clear",
    # estados y resultado
    "Generando sesión… (puede tardar hasta 2 minutos)": "Generating session… (it can take up to 2 minutes)",
    "Sesión lista": "Session ready",
    "Ver en la web": "View on the web",
    "Descargar PDF": "Download PDF",
    "PDF de pista": "Courtside PDF",
    "Resultado": "Result",
    "Nueva sesión": "New session",
    "Ejercicios consultados": "Drills consulted",
    "Descargar .txt": "Download .txt",
    "¿Usaste esta sesión en un entrenamiento real?": "Did you use this session in a real practice?",
    "Ej: Quité el 3c2 porque solo había 8 jugadores.": "E.g.: I removed the 3-on-2 because there were only 8 players.",
    "Cambios realizados sobre la sesión": "Changes made to the session",
    "Valoración de la sesión": "Session rating",
    "1 de 5": "1 of 5", "2 de 5": "2 of 5", "3 de 5": "3 of 5", "4 de 5": "4 of 5", "5 de 5": "5 of 5",
    "Guardar sesión usada": "Save the session as used",
    "0 ejercicios seleccionados": "0 drills selected",
    "Qué quieres cambiar de los ejercicios seleccionados": "What you want to change in the selected drills",
    "¿Qué quieres cambiar? Ej: sin defensor, más dinámico…": "What do you want to change? E.g.: no defender, more dynamic…",
    "Aplicar cambio": "Apply change",
    # pie
    "Política de privacidad": "Privacy policy (in Spanish)",
    "Aviso legal": "Legal notice (in Spanish)",
    "Código fuente (AGPL-3.0)": "Source code (AGPL-3.0)",
    # entrar
    "Entrar — MiPizarra": "Sign in — MiPizarra",
    "Acceso privado: entra con tu cuenta para usar MiPizarra.": "Private access: sign in with your account to use MiPizarra.",
    "Usuario": "Username",
    "Contraseña": "Password",
    "Mostrar": "Show",
}

# Mensajes del JavaScript. Los huecos se escriben {nombre} y los rellena tr(clave, {nombre: valor}).
JS_EN = {
    "Has hecho muchas peticiones seguidas. Podrás volver a probar en {t}.": "You have made too many requests in a row. You can try again in {t}.",
    "Error del servidor ({status})": "Server error ({status})",
    "Escribe una pregunta.": "Type a question.",
    "Consultando el reglamento…": "Checking the rules…",
    "Consultando el reglamento… {seg} s (la primera consulta puede tardar hasta 2 minutos)":
        "Checking the rules… {seg} s (the first query can take up to 2 minutes)",
    "Demasiadas consultas seguidas: espera a que termine la cuenta atrás.": "Too many queries in a row: wait for the countdown to finish.",
    "El reglamento no devolvió una respuesta. Prueba a reformular la pregunta.": "The rules assistant returned no answer. Try rephrasing the question.",
    "La consulta tardó demasiado. Inténtalo de nuevo.": "The query took too long. Try again.",
    "Objetivo sugerido": "Suggested goal",
    "Error: {msg}": "Error: {msg}",
    "Reglamento general": "General rules",
    "{nombre} y reglamento general": "{nombre} and general rules",
    "Se responde con la normativa de {nombre} y, en todo lo que no regule, con el reglamento general de FIBA y de la federación española.":
        "Answers use the {nombre} rules and, for anything they do not cover, the general FIBA and Spanish federation rules.",
    "Reglamento de FIBA y de la federación española, válido en todas las comunidades.":
        "FIBA and Spanish federation rules, valid in every region.",
    "1 ejercicio seleccionado": "1 drill selected",
    "{n} ejercicios seleccionados": "{n} drills selected",
    "Describe qué quieres cambiar.": "Describe what you want to change.",
    "Corrigiendo {i}/{n}…": "Editing {i}/{n}…",
    "Error corrigiendo \"{nombre}\": {msg}": "Error editing \"{nombre}\": {msg}",
    "Aplicar cambio": "Apply change",
    "No hay sesión": "No session",
    "Generando PDF…": "Generating PDF…",
    "Error generando PDF": "Error generating the PDF",
    "Error generando PDF: {msg}": "Error generating the PDF: {msg}",
    "PDF descargado. También puedes ver la sesión en la web.": "PDF downloaded. You can also view the session on the web.",
    "Describe brevemente qué cambiaste.": "Briefly describe what you changed.",
    "✓ Sesión guardada. ¡Gracias!": "✓ Session saved. Thank you!",
    "Error guardando. Inténtalo de nuevo.": "Error saving. Try again.",
    "Generando sesión… (puede tardar hasta 2 minutos)": "Generating session… (it can take up to 2 minutes)",
    # waiting messages (MENSAJES_ESPERA in index.js); FIBA figures stay metric
    "Colocando los conos… que luego nadie recogerá.": "Setting out the cones… that nobody will pick up afterwards.",
    "Dato: el baloncesto lo inventó James Naismith en 1891, con una cesta de melocotones como canasta.":
        "Fact: James Naismith invented basketball in 1891, with a peach basket as the hoop.",
    "Revisando que ningún ejercicio deje a nadie en una fila esperando.": "Checking that no drill leaves anyone waiting in line.",
    "Dato: al principio había que sacar el balón de la cesta a mano, porque no tenía el fondo abierto.":
        "Fact: at first the ball had to be taken out of the basket by hand, because the bottom was closed.",
    "Contando los pasos del pívot… y esta vez no hay pasos.": "Counting the center's steps… and this time it's not a travel.",
    "Dato: el tablero se creó para que el público de las gradas no desviara los tiros.":
        "Fact: the backboard was introduced to stop spectators in the stands from deflecting shots.",
    "Ajustando la intensidad a la edad de cada grupo.": "Matching the intensity to each age group.",
    "Dato: el aro mide 45 cm de diámetro y está a 3,05 m del suelo, en todas las categorías de FIBA.":
        "Fact: the rim is 45 cm across and 3.05 m above the floor, in every FIBA category.",
    "Buscando el balón que siempre falta en la bolsa.": "Looking for the ball that is always missing from the bag.",
    "Dato: el minibasket se juega con balón de talla 5, de unos 70 cm de perímetro.":
        "Fact: mini-basketball is played with a size 5 ball, about 70 cm around.",
    "Pensando en las progresiones: de más fácil a más difícil.": "Thinking through the progressions: from easier to harder.",
    "Dato: la línea de tres puntos llegó a las competiciones FIBA en 1984.": "Fact: the three-point line came to FIBA competitions in 1984.",
    "Pases horizontales, peligros verticales.": "Horizontal passes, vertical threats.",
    "Hojeando el reglamento…": "Leafing through the rulebook…",
    "Buscando el artículo exacto, no uno parecido.": "Finding the exact article, not a similar one.",
    "Comprobando si la norma cambia en tu categoría.": "Checking whether the rule changes in your age group.",
    "Dato: el aro mide 45 cm de diámetro y está a 3,05 m del suelo.": "Fact: the rim is 45 cm across and 3.05 m above the floor.",
    "Contrastando la respuesta con el texto del reglamento.": "Checking the answer against the text of the rules.",
}
