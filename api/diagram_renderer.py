# api/diagram_renderer.py
import html
import re
import math
import logging

from posiciones import posicion_de
from solapes import separar_puntos

logger = logging.getLogger(__name__)

# Paleta compartida con el editor de jugadas (tema de impresión de jugadas.js): mismas fichas, flechas y balón.
TINTA          = "#1b1b1f"
ATAQUE         = "#e8752c"
ATAQUE_TXT     = "#15120e"
BALON          = "#ffd9a8"

ESCALA         = 45
ANCHO_M        = 15       # court width in meters
MEDIO_M        = 14       # half-court length in meters
PAD            = 70       # padding around the court in px
RADIO_JUGADOR  = 22

CATEGORIAS_MINI = ["U8", "U10", "U12", "Prebenjamín", "Benjamín", "Alevín"]

ARROW_DEFS = """<defs>
<marker id="arr"  markerWidth="8" markerHeight="8" refX="5.5" refY="3" orient="auto">
  <path d="M0,0 L0,6 L7,3 z" fill="#1b1b1f"/></marker>
<marker id="arrs" markerWidth="8" markerHeight="8" refX="5.5" refY="3" orient="auto">
  <path d="M0,0 L0,6 L7,3 z" fill="#1b1b1f"/></marker>
</defs>"""


def _bezier_ctrl_pt(x1, y1, x2, y2, curvature):
    """Quadratic bezier control point offset perpendicular to the line midpoint."""
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    dx, dy = x2 - x1, y2 - y1
    L = math.sqrt(dx**2 + dy**2)
    if L < 1:
        return mx, my
    px, py = -dy / L, dx / L   # perpendicular unit vector (left of direction)
    return mx + curvature * px, my + curvature * py


def _wavy_path(x1, y1, x2, y2, amplitude=7.0, cx=None, cy=None):
    """
    SVG path string for a sinusoidal wave from (x1,y1) to (x2,y2).
    If cx,cy given the wave follows the quadratic bezier through that control point.
    The last half-arc's control point sits on the axis so orient="auto" on
    marker-end points in the correct forward direction.
    """
    if cx is None:
        def _pos(t):
            return x1 + t * (x2 - x1), y1 + t * (y2 - y1)
        def _tang(_):
            dx, dy = x2 - x1, y2 - y1
            L = math.sqrt(dx**2 + dy**2) or 1.0
            return dx / L, dy / L
    else:
        def _pos(t):
            bx = (1 - t)**2 * x1 + 2 * (1 - t) * t * cx + t**2 * x2
            by = (1 - t)**2 * y1 + 2 * (1 - t) * t * cy + t**2 * y2
            return bx, by
        def _tang(t):
            tdx = 2 * (1 - t) * (cx - x1) + 2 * t * (x2 - cx)
            tdy = 2 * (1 - t) * (cy - y1) + 2 * t * (y2 - cy)
            L = math.sqrt(tdx**2 + tdy**2) or 1.0
            return tdx / L, tdy / L

    N_ARC = 20
    arc = sum(
        math.sqrt(
            (_pos((i + 1) / N_ARC)[0] - _pos(i / N_ARC)[0])**2 +
            (_pos((i + 1) / N_ARC)[1] - _pos(i / N_ARC)[1])**2
        )
        for i in range(N_ARC)
    )

    # los tramos cortos (slalom entre conos) llevan una onda pequeña, no el garabato de una larga
    amplitude = min(amplitude, max(2.0, arc / 7))
    n_waves = max(1 if arc < 52 else 2, round(arc / 26))
    n_segs  = n_waves * 2   # 2 quadratic half-arcs per full wave

    p0x, p0y = _pos(0)
    parts = [f"M {p0x:.1f},{p0y:.1f}"]

    for i in range(n_segs):
        t_end = (i + 1) / n_segs
        t_mid = (i + 0.5) / n_segs
        ex, ey = _pos(t_end)

        if i == n_segs - 1:
            cp_x, cp_y = _pos(t_mid)   # on-axis → arrowhead aligned with direction
        else:
            amp = amplitude if i % 2 == 0 else -amplitude
            tang_x, tang_y = _tang(t_mid)
            mx, my = _pos(t_mid)
            cp_x = mx + amp * (-tang_y)
            cp_y = my + amp * tang_x

        parts.append(f"Q {cp_x:.1f},{cp_y:.1f} {ex:.1f},{ey:.1f}")

    return " ".join(parts)


def _unir_botes_seguidos(movimientos: list) -> list:
    """Los botes consecutivos de un mismo jugador (un slalom entre conos, p. ej.) se dibujan como UNA onda continua
    con una sola flecha, no como trozos sueltos. No se une si algún pase le llega al jugador entre medias (su posición
    intermedia importa). No modifica los datos de entrada."""
    resultado: list = []
    ultimo: dict = {}
    recibe_pase: set = set()
    for m in movimientos:
        de = m.get("de")
        previo = resultado[ultimo[de]] if de in ultimo else None
        if (m.get("tipo") == "bote" and "a_pos" in m and previo is not None and previo.get("tipo") == "bote"
                and "a_pos" in previo and de not in recibe_pase and not m.get("curva") and not previo.get("curva")):
            previo.setdefault("_ruta", [previo["a_pos"]]).append(m["a_pos"])
            previo["a_pos"] = m["a_pos"]
            continue
        resultado.append(dict(m))
        ultimo[de] = len(resultado) - 1
        recibe_pase.discard(de)
        if m.get("tipo") == "pase" and m.get("a"):
            recibe_pase.add(m["a"])
    return resultado


def _apartar_de_conos(ruta: list, conos: list, distancia: float = 26.0) -> list:
    """Un slalom pasa por el lado de los conos, no por encima: los puntos intermedios que caen sobre un cono se
    apartan en perpendicular, alternando de lado."""
    resultado, lado = list(ruta), 1
    for i in range(1, len(ruta) - 1):
        if any(math.hypot(ruta[i][0] - c[0], ruta[i][1] - c[1]) < 20 for c in conos):
            dx, dy = ruta[i + 1][0] - ruta[i - 1][0], ruta[i + 1][1] - ruta[i - 1][1]
            d = math.hypot(dx, dy) or 1.0
            resultado[i] = (ruta[i][0] - dy / d * distancia * lado, ruta[i][1] + dx / d * distancia * lado)
            lado = -lado
    return resultado


def _ruta_ondulada(puntos: list, hueco_ini: float, hueco_fin: float, amp: float = 5.0, lam: float = 24.0):
    """Onda continua que sigue una curva suave (Catmull-Rom) por los puntos en píxeles. Devuelve (path, x, y, dx, dy):
    el trazo y dónde y hacia dónde va su punta. La onda se aplana en los últimos píxeles para que la flecha encaje."""
    n = len(puntos)
    densos = [puntos[0]]
    for i in range(n - 1):
        p0, p1, p2, p3 = puntos[max(i - 1, 0)], puntos[i], puntos[i + 1], puntos[min(i + 2, n - 1)]
        for k in range(1, 13):
            t = k / 12
            densos.append(tuple(
                0.5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t * t
                       + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t ** 3) for j in (0, 1)))
    acum = [0.0]
    for a, b in zip(densos, densos[1:]):
        acum.append(acum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    total = acum[-1]
    s_fin = total - hueco_fin
    if s_fin - hueco_ini < 12:
        hueco_ini = 0.0
        s_fin = max(total - min(hueco_fin, total * 0.3), 6.0)

    def base(s):
        j = max(1, next((k for k, v in enumerate(acum) if v >= s), len(acum) - 1))
        a, b, f = densos[j - 1], densos[j], (s - acum[j - 1]) / ((acum[j] - acum[j - 1]) or 1.0)
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        return (a[0] + dx * f, a[1] + dy * f), (dx / d, dy / d)

    partes, s = [], hueco_ini
    while s < s_fin:
        (x, y), (ux, uy) = base(s)
        cola = min(1.0, max(0.0, (s_fin - s) / 14))          # amplitud 0 al llegar a la flecha
        desvio = amp * cola * min(1.0, (s - hueco_ini) / 8 + 0.15) * math.sin(2 * math.pi * (s - hueco_ini) / lam)
        partes.append((x - uy * desvio, y + ux * desvio))
        s += 2.5
    (xf, yf), (ux, uy) = base(s_fin)
    partes.append((xf, yf))
    path = "M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in partes)
    return path, xf, yf, ux, uy


def _punta_de_flecha(x, y, dx, dy):
    """Triángulo de punta de flecha en (x, y) apuntando en la dirección (dx, dy); mismo tamaño que el marcador «arr»."""
    L = math.sqrt(dx**2 + dy**2) or 1.0
    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux
    punta = (x + ux * 4.5, y + uy * 4.5)
    bx, by = x - ux * 16.5, y - uy * 16.5
    return (f'<path class="punta" d="M{punta[0]:.1f},{punta[1]:.1f} L{bx + nx * 9:.1f},{by + ny * 9:.1f} '
            f'L{bx - nx * 9:.1f},{by - ny * 9:.1f} Z" fill="#1b1b1f"/>')


def _avanza(x1, y1, x2, y2, r):
    """Mueve el origen (x1, y1) `r` píxeles hacia (x2, y2) (si queda recorrido): el trazo no nace dentro del jugador."""
    dx, dy = x2 - x1, y2 - y1
    L = math.sqrt(dx**2 + dy**2)
    if L < r + 20:
        return x1, y1
    return x1 + dx / L * r, y1 + dy / L * r


def _half_court_elements(svg: list, cx: float, base_y: float, pad_x: float,
                          width: float, edad: str, flip: bool = False) -> None:
    """Añade los elementos de media pista al SVG (zona, TL, triple, aro).
    flip=True dibuja el extremo superior (defensa) con eje Y invertido."""
    s = -1 if flip else 1   # sign for vertical offsets from baseline

    zona_w = 4.9 * ESCALA
    zona_h = 5.8 * ESCALA
    zona_x = cx - zona_w / 2
    zona_y = base_y - s * zona_h
    tl_y   = zona_y

    # Zona pintada: va de la línea de fondo a la línea de TL, en el extremo que sea
    svg.append(f'<rect x="{zona_x:.1f}" y="{min(base_y, zona_y):.1f}" width="{zona_w:.1f}" '
               f'height="{zona_h:.1f}" fill="none" stroke="#666666" stroke-width="2.5"/>')

    # Línea TL
    svg.append(f'<line x1="{zona_x:.1f}" y1="{tl_y:.1f}" '
               f'x2="{zona_x+zona_w:.1f}" y2="{tl_y:.1f}" stroke="#666666" stroke-width="2.5"/>')

    # Semicírculos TL
    r_tl = 1.8 * ESCALA
    # sw0 (continuo) es el arco del lado de la pista; sw1 (discontinuo), el que queda dentro de la zona
    sw0, sw1 = ("0 0 1", "0 0 0") if not flip else ("0 0 0", "0 0 1")
    # el círculo mide 3,6 m de diámetro, menos que la zona (4,9 m): no toca sus esquinas
    c_ini, c_fin = cx - r_tl, cx + r_tl
    svg.append(f'<path d="M {c_ini:.1f},{tl_y:.1f} A {r_tl:.1f},{r_tl:.1f} {sw0} {c_fin:.1f},{tl_y:.1f}" '
               f'fill="none" stroke="#666666" stroke-width="2.5"/>')
    svg.append(f'<path d="M {c_ini:.1f},{tl_y:.1f} A {r_tl:.1f},{r_tl:.1f} {sw1} {c_fin:.1f},{tl_y:.1f}" '
               f'fill="none" stroke="#666666" stroke-width="2" stroke-dasharray="6,4"/>')

    # Canasta
    canasta_y = base_y - s * 1.575 * ESCALA
    # s es la orientación (+1/-1): con -1 el tablero va por debajo de la línea de fondo, y una altura negativa no es válida en SVG
    svg.append(f'<rect x="{cx-40:.1f}" y="{min(base_y, base_y - s*6):.1f}" width="80" height="{abs(s*6):.1f}" fill="{TINTA}"/>')
    svg.append(f'<circle cx="{cx:.1f}" cy="{canasta_y:.1f}" r="13" fill="none" stroke="{ATAQUE}" stroke-width="3.5"/>')

    # Tacos rebote — simétricos: ambos pegados al exterior de la línea del área
    for d in [0.85, 1.70, 2.55]:
        ty = base_y - s * d * ESCALA
        svg.append(f'<rect x="{zona_x-5:.1f}" y="{ty-12:.1f}" width="5" height="24" fill="#666666"/>')
        svg.append(f'<rect x="{zona_x+zona_w:.1f}" y="{ty-12:.1f}" width="5" height="24" fill="#666666"/>')

    # Triple FIBA (siempre, todas las categorías)
    r3  = 6.75 * ESCALA
    ex  = 0.9 * ESCALA
    exl = pad_x + ex
    exr = pad_x + width - ex
    dx  = width / 2 - ex
    dy  = math.sqrt(max(0, r3**2 - dx**2))
    ey  = canasta_y - s * dy
    arc_sw = "0 0 1" if not flip else "0 0 0"
    svg.append(f'<path d="M {exl:.1f},{ey:.1f} A {r3:.1f},{r3:.1f} {arc_sw} {exr:.1f},{ey:.1f}" '
               f'fill="none" stroke="#666666" stroke-width="2.5"/>')
    svg.append(f'<line x1="{exl:.1f}" y1="{ey:.1f}" x2="{exl:.1f}" y2="{base_y:.1f}" stroke="#666666" stroke-width="2.5"/>')
    svg.append(f'<line x1="{exr:.1f}" y1="{ey:.1f}" x2="{exr:.1f}" y2="{base_y:.1f}" stroke="#666666" stroke-width="2.5"/>')
    logger.info("  → Triple FIBA 6.75m")

    # Triple Minibasket (solo Alevín e inferiores: U8, U10, U12)
    # Rectángulo, no arco: línea de tiro libre (4m) prolongada 4m a cada lado
    # hasta unir con la línea de fondo (regla FEB). No hay curva.
    if edad in CATEGORIAS_MINI:
        hw    = 4.0 * ESCALA
        ml_x  = cx - hw
        mr_x  = cx + hw
        svg.append(f'<line x1="{ml_x:.0f}" y1="{base_y:.0f}" x2="{ml_x:.0f}" y2="{tl_y:.0f}" '
                   f'stroke="#666666" stroke-width="2.5"/>')
        svg.append(f'<line x1="{mr_x:.0f}" y1="{base_y:.0f}" x2="{mr_x:.0f}" y2="{tl_y:.0f}" '
                   f'stroke="#666666" stroke-width="2.5"/>')
        svg.append(f'<line x1="{ml_x:.0f}" y1="{tl_y:.0f}" x2="{mr_x:.0f}" y2="{tl_y:.0f}" '
                   f'stroke="#666666" stroke-width="2.5"/>')
        logger.info("  → Triple MINIBASKET (rectángulo, 4m cada lado hasta línea de tiro libre)")


def _posiciones_dibujo(data: dict, tipo_pista: str) -> tuple[list, list, list]:
    """Posiciones (x, y) con las que se dibujan atacantes, defensores y conos.
    Si dos marcadores (jugador-jugador o jugador-cono) quedan a menos de 8 unidades,
    se separan lo mínimo (solapes.separar_puntos) solo en el dibujo: el JSON no cambia.
    Orden de prioridad: atacantes, defensores y conos (el último en llegar se aparta)."""
    ataque  = [posicion_de(j, tipo_pista) for j in data.get("jugadores_ataque", [])]
    defensa = [posicion_de(j, tipo_pista) for j in data.get("jugadores_defensa", [])]
    conos   = [posicion_de(c, tipo_pista) for c in data.get("conos", [])]
    es_cono = [False] * (len(ataque) + len(defensa)) + [True] * len(conos)
    puntos, sin_sitio = separar_puntos(ataque + defensa + conos, es_cono)
    if sin_sitio:
        logger.info(f"  → {len(sin_sitio)} marcador(es) solapado(s) sin hueco cercano; se dibujan donde están")
    n_a, n_d = len(ataque), len(defensa)
    return puntos[:n_a], puntos[n_a:n_a + n_d], puntos[n_a + n_d:]


def _etiqueta(jid, defensor: bool) -> str:
    """Mismo rótulo que el editor de jugadas: el atacante, su número; el defensor, X + número."""
    num = "".join(ch for ch in str(jid) if ch.isdigit()) or str(jid)
    return "X" + num if defensor else num


TIPOS_MARCA = ("escalera", "churro", "pivote", "aro")
COLORES_ARO = {"azul": "#2264a6", "rojo": "#b32b37", "verde": "#257449", "amarillo": "#967000"}


def _draw_mark(svg: list, marca: dict, to_px) -> None:
    x, y = to_px(marca["x"], marca["y"])
    tipo = marca["tipo"]
    if tipo == "escalera":
        svg.append(f'<rect class="escalera" x="{x-17:.1f}" y="{y-72:.1f}" width="34" height="144" '
                   f'fill="#ffffff" stroke="{TINTA}" stroke-width="3"/>')
        for paso in range(-48, 49, 24):
            svg.append(f'<path d="M {x-17:.1f},{y+paso:.1f} h 34" stroke="{TINTA}" stroke-width="3"/>')
    elif tipo == "churro":
        svg.append(f'<path class="churro" d="M {x-18:.1f},{y+22:.1f} l 36,-44" '
                   'stroke="#2264a6" stroke-width="10" stroke-linecap="round"/>')
    elif tipo == "pivote":
        svg.append(f'<path class="pivote" d="M {x+32:.1f},{y+8:.1f} A 33,33 0 1 1 {x-32:.1f},{y+8:.1f}" '
                   'fill="none" stroke="#1b1b1f" stroke-width="3" marker-end="url(#arr)"/>')
    elif tipo == "aro":
        color = marca.get("color")
        pintado = color if isinstance(color, str) and color in COLORES_ARO else None
        titulo = f"Aro de suelo {pintado}" if pintado else "Aro de suelo"
        trazo = COLORES_ARO[pintado] if pintado else TINTA
        svg.append(f'<circle class="aro-suelo" cx="{x:.1f}" cy="{y:.1f}" r="32" fill="none" '
                   f'stroke="{trazo}" stroke-width="5" aria-label="{titulo}"/>')


def _draw_players_and_moves(svg: list, data: dict, to_px) -> None:
    tipo_pista = data.get("tipo", "media_pista")
    pos_ataque, pos_defensa, pos_conos = _posiciones_dibujo(data, tipo_pista)
    posiciones = {}

    for marca in data.get("marcas", []):
        _draw_mark(svg, marca, to_px)

    for j, p in zip(data.get("jugadores_ataque", []), pos_ataque):
        jid = j["id"]
        posiciones[jid] = p
        x, y = to_px(*p)
        svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{RADIO_JUGADOR}" fill="{ATAQUE}" stroke="{ATAQUE_TXT}" stroke-width="2"/>')
        svg.append(f'<text x="{x:.1f}" y="{y+7:.1f}" text-anchor="middle" font-family="Inter, Arial, sans-serif" font-size="19" font-weight="bold" fill="{ATAQUE_TXT}">{html.escape(_etiqueta(jid, False))}</text>')

    for j, p in zip(data.get("jugadores_defensa", []), pos_defensa):
        jid = j["id"]
        posiciones[jid] = p
        x, y = to_px(*p)
        svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{RADIO_JUGADOR}" fill="#ffffff" stroke="{TINTA}" stroke-width="3"/>')
        svg.append(f'<text x="{x:.1f}" y="{y+6.5:.1f}" text-anchor="middle" font-family="Inter, Arial, sans-serif" font-size="18" font-weight="bold" fill="{TINTA}">{html.escape(_etiqueta(jid, True))}</text>')

    inicio = data.get("balon_inicio") or {}
    cantidad = inicio.get("por_jugador")
    portadores = set(posiciones) if cantidad else set(inicio.get("portadores", [inicio.get("portador")]))
    for jugador, pos in posiciones.items():
        if jugador not in portadores:
            continue
        x, y = to_px(*pos)
        for dx in ((28, -28) if cantidad == 2 else (28,)):
            bx, by = x + dx, y - 28
            svg.append(f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="13" fill="{BALON}" stroke="{TINTA}" stroke-width="2"/>')
            svg.append(f'<path d="M{bx-13:.1f} {by:.1f} H{bx+13:.1f} M{bx:.1f} {by-13:.1f} V{by+13:.1f} '
                       f'M{bx-9.2:.1f} {by-9.2:.1f} Q{bx-4.3:.1f} {by:.1f} {bx-9.2:.1f} {by+9.2:.1f} '
                       f'M{bx+9.2:.1f} {by-9.2:.1f} Q{bx+4.3:.1f} {by:.1f} {bx+9.2:.1f} {by+9.2:.1f}" '
                       f'stroke="{TINTA}" stroke-width="1.3" fill="none" stroke-linecap="round"/>')

    for p in pos_conos:
        cx, cy = to_px(*p)
        svg.append(f'<polygon points="{cx:.0f},{cy-16:.0f} {cx-10:.0f},{cy+10:.0f} {cx+10:.0f},{cy+10:.0f}" '
                   f'fill="{ATAQUE}" stroke="{ATAQUE_TXT}" stroke-width="2"/>')

    def shorten(x1, y1, x2, y2, d):
        dx, dy = x2-x1, y2-y1
        L = math.sqrt(dx**2+dy**2)
        if L < d:
            return x1, y1, x2, y2
        r = (L-d)/L
        return x1, y1, x1+dx*r, y1+dy*r

    movimientos = _unir_botes_seguidos(sorted(data.get("movimientos", []), key=lambda m: m.get("orden", 0)))
    for mov in movimientos:
        tipo      = mov.get("tipo", "desplazamiento")
        de        = mov.get("de")
        curva_raw = mov.get("curva", False)
        if not de or de not in posiciones:
            continue

        curvature = None
        if curva_raw is True:
            curvature = 50.0
        elif curva_raw and isinstance(curva_raw, (int, float)):
            curvature = float(curva_raw)

        x1, y1 = to_px(*posiciones[de])

        if tipo == "bote" and "_ruta" in mov:
            # slalom: varios botes seguidos del mismo jugador, una sola onda continua con una flecha
            ruta = _apartar_de_conos([(x1, y1)] + [to_px(*posicion_de(p, tipo_pista)) for p in mov["_ruta"]],
                                     [to_px(*p) for p in pos_conos])
            path_d, xf, yf, ux, uy = _ruta_ondulada(ruta, RADIO_JUGADOR + (32 if de in portadores else 6), 26)
            svg.append(f'<path d="{path_d}" fill="none" stroke="#ffffff" stroke-width="8" opacity="0.9" '
                       f'stroke-linecap="round" stroke-linejoin="round"/>')
            svg.append(f'<path d="{path_d}" fill="none" stroke="#1b1b1f" stroke-width="3" '
                       f'stroke-linecap="round" stroke-linejoin="round"/>')
            svg.append(_punta_de_flecha(xf, yf, ux, uy))
            posiciones[de] = posicion_de(mov["a_pos"], tipo_pista)
            continue

        if tipo in ("desplazamiento", "bote") and "a_pos" in mov:
            p = posicion_de(mov["a_pos"], tipo_pista)
            x2, y2 = to_px(*p)
            a, b, c, d2 = shorten(x1, y1, x2, y2, 26)
            if tipo == "bote":
                # el bote arranca fuera del jugador (y del balón si lo lleva en la mano) para no pisarlos
                a, b = _avanza(a, b, c, d2, RADIO_JUGADOR + (32 if de in portadores else 6))
                if curvature is not None:
                    cx_ctrl, cy_ctrl = _bezier_ctrl_pt(a, b, c, d2, curvature)
                    path_d = _wavy_path(a, b, c, d2, cx=cx_ctrl, cy=cy_ctrl)
                else:
                    path_d = _wavy_path(a, b, c, d2)
                # funda blanca debajo: la onda no se mezcla con las líneas de la pista que cruza
                svg.append(f'<path d="{path_d}" fill="none" stroke="#ffffff" stroke-width="8" opacity="0.9" '
                           f'stroke-linecap="round" stroke-linejoin="round"/>')
                svg.append(f'<path d="{path_d}" fill="none" stroke="#1b1b1f" stroke-width="3" '
                           f'stroke-linecap="round" stroke-linejoin="round"/>')
                # Punta dibujada a mano: con marker-end, el conversor a PNG (PDF) orientaba la punta de las ondas
                # según su primer tramo y salía girada («mirando al otro lado»).
                if curvature is not None:
                    punta_dx, punta_dy = c - cx_ctrl, d2 - cy_ctrl
                else:
                    punta_dx, punta_dy = c - a, d2 - b
                svg.append(_punta_de_flecha(c, d2, punta_dx, punta_dy))
            else:  # desplazamiento — solid line
                if curvature is not None:
                    cx_ctrl, cy_ctrl = _bezier_ctrl_pt(a, b, c, d2, curvature)
                    path_d = f"M {a:.1f},{b:.1f} Q {cx_ctrl:.1f},{cy_ctrl:.1f} {c:.1f},{d2:.1f}"
                    svg.append(f'<path d="{path_d}" fill="none" stroke="#1b1b1f" stroke-width="3" '
                               f'marker-end="url(#arr)"/>')
                else:
                    svg.append(f'<line x1="{a:.1f}" y1="{b:.1f}" x2="{c:.1f}" y2="{d2:.1f}" '
                               f'stroke="#1b1b1f" stroke-width="3" marker-end="url(#arr)"/>')
            posiciones[de] = p

        elif tipo == "pase":
            a2 = mov.get("a")
            if a2 in posiciones:
                x2, y2 = to_px(*posiciones[a2])
                a, b, c, d2 = shorten(x1, y1, x2, y2, 26)
                if curvature is not None:
                    cx_ctrl, cy_ctrl = _bezier_ctrl_pt(a, b, c, d2, curvature)
                    path_d = f"M {a:.1f},{b:.1f} Q {cx_ctrl:.1f},{cy_ctrl:.1f} {c:.1f},{d2:.1f}"
                    svg.append(f'<path d="{path_d}" fill="none" stroke="#1b1b1f" stroke-width="3" '
                               f'stroke-dasharray="9,7" marker-end="url(#arr)"/>')
                else:
                    svg.append(f'<line x1="{a:.1f}" y1="{b:.1f}" x2="{c:.1f}" y2="{d2:.1f}" '
                               f'stroke="#1b1b1f" stroke-width="3" stroke-dasharray="9,7" '
                               f'marker-end="url(#arr)"/>')

        elif tipo == "tiro":
            # En pista_completa hay dos aros; el tiro va al más cercano al jugador
            # según en qué mitad esté (canasta lejana = espejo de (50,11): (50,89)).
            # En media_pista solo hay un aro en (50,11) sea cual sea la y del jugador.
            if tipo_pista == "pista_completa" and posiciones[de][1] > 50:
                x2, y2 = to_px(50, 89)
            else:
                x2, y2 = to_px(50, 11)
            a, b, c, d2 = shorten(x1, y1, x2, y2, 14)
            if curvature is not None:
                cx_ctrl, cy_ctrl = _bezier_ctrl_pt(a, b, c, d2, curvature)
                path_d = f"M {a:.1f},{b:.1f} Q {cx_ctrl:.1f},{cy_ctrl:.1f} {c:.1f},{d2:.1f}"
                svg.append(f'<path d="{path_d}" fill="none" stroke="#1b1b1f" stroke-width="3.5" '
                           f'marker-end="url(#arrs)"/>')
            else:
                svg.append(f'<line x1="{a:.1f}" y1="{b:.1f}" x2="{c:.1f}" y2="{d2:.1f}" '
                           f'stroke="#1b1b1f" stroke-width="3.5" marker-end="url(#arrs)"/>')

        elif tipo == "bloqueo" and "a_pos" in mov:
            p = posicion_de(mov["a_pos"], tipo_pista)
            x2, y2 = to_px(*p)
            # Línea de recorrido del bloqueador: acortada para que termine en el borde
            # del símbolo del defensor, no en su centro
            a, b, c, d2 = shorten(x1, y1, x2, y2, RADIO_JUGADOR)
            # Línea recta del borde de la ficha a la marca (la T); nada por detrás de la ficha
            dx, dy = x2 - x1, y2 - y1
            L = math.sqrt(dx**2 + dy**2) or 1.0
            if L > RADIO_JUGADOR + 6:
                sx, sy = x1 + dx / L * RADIO_JUGADOR, y1 + dy / L * RADIO_JUGADOR
                svg.append(f'<line class="bloqueo" x1="{sx:.1f}" y1="{sy:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                           f'stroke="{TINTA}" stroke-width="3"/>')
            px_u, py_u = -dy / L, dx / L   # perpendicular al movimiento
            bar = 20                        # semilongitud de la T
            svg.append(f'<line class="bloqueo" x1="{x2 - bar*px_u:.1f}" y1="{y2 - bar*py_u:.1f}" '
                       f'x2="{x2 + bar*px_u:.1f}" y2="{y2 + bar*py_u:.1f}" '
                       f'stroke="{TINTA}" stroke-width="5" stroke-linecap="round"/>')
            # El bloqueador queda en a_pos para movimientos posteriores (rol a canasta, etc.)
            posiciones[de] = p


def render_diagram(data: dict, edad: str = "U16") -> str:
    tipo = data.get("tipo", "media_pista")
    if tipo == "pista_completa":
        return _marca_agua(_render_pista_completa(data, edad))
    return _marca_agua(_render_media_pista(data, edad))


def _marca_agua(svg: str) -> str:
    """Marca de agua discreta abajo a la derecha, igual que en las exportaciones de /jugadas/."""
    m = re.search(r'viewBox="0 0 (\d+(?:\.\d+)?) (\d+(?:\.\d+)?)"', svg)
    if not m:
        return svg
    w, h = float(m.group(1)), float(m.group(2))
    texto = (f'<text x="{w - 14:.0f}" y="{h - 10:.0f}" text-anchor="end" font-family="Inter, Arial, sans-serif" '
             f'font-size="13" font-weight="600" fill="{TINTA}" opacity="0.55">MiPizarra · Nacho Pola</text>')
    return svg.replace("</svg>", texto + "</svg>")


def render_all_diagrams(ejercicio: dict, edad: str = "U16") -> list:
    """
    Devuelve una lista de dicts {titulo, svg} para un ejercicio.
    Soporta tanto 'diagrama' (objeto único) como 'diagramas' (array, cada uno con 'titulo').
    """
    if "diagramas" in ejercicio:
        result = []
        for d in ejercicio["diagramas"]:
            titulo = d.get("titulo", "")
            svg = render_diagram({k: v for k, v in d.items() if k != "titulo"}, edad)
            result.append({"titulo": titulo, "svg": svg})
        return result
    if "diagrama" in ejercicio:
        return [{"titulo": "", "svg": render_diagram(ejercicio["diagrama"], edad)}]
    return []


def _render_media_pista(data: dict, edad: str) -> str:
    pad = 30          # margen ajustado para media pista
    W = int(ANCHO_M * ESCALA)
    H = int(MEDIO_M * ESCALA)
    SVG_W = W + 2 * pad
    SVG_H = H + 2 * pad

    baseline_y = pad + H
    cx         = pad + W / 2

    def to_px(xp, yp):
        return pad + (xp/100)*W, SVG_H - pad - (yp/100)*H

    r_centro = 1.8 * ESCALA
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SVG_W} {SVG_H}">',
        ARROW_DEFS,
        f'<rect width="{SVG_W}" height="{SVG_H}" fill="#ffffff"/>',
        f'<rect x="{pad}" y="{pad}" width="{W}" height="{H}" fill="none" stroke="#666666" stroke-width="3.5"/>',
        # Solo el semiciclo inferior del centro (la mitad que queda dentro de la media pista)
        f'<path d="M {cx-r_centro:.1f},{pad} A {r_centro:.1f},{r_centro:.1f} 0 0 0 {cx+r_centro:.1f},{pad}" '
        f'fill="none" stroke="#666666" stroke-width="2.5"/>',
    ]

    _half_court_elements(svg, cx, baseline_y, pad, W, edad, flip=False)
    _draw_players_and_moves(svg, data, to_px)

    svg.append('</svg>')
    return "\n".join(svg)


def _render_pista_completa(data: dict, edad: str) -> str:
    W  = int(ANCHO_M * ESCALA)
    H  = int(MEDIO_M * ESCALA * 2)   # 28m full court
    SVG_W = W + 2 * PAD
    SVG_H = H + 2 * PAD

    base_bot = PAD + H       # bottom baseline (attack)
    base_top = PAD           # top baseline (defense)
    mid_y    = PAD + H // 2  # mid-court
    cx       = PAD + W / 2

    # For full court: y=0 → attack basket (bottom), y=100 → defense basket (top)
    def to_px(xp, yp):
        return PAD + (xp/100)*W, SVG_H - PAD - (yp/100)*H

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SVG_W} {SVG_H}">',
        ARROW_DEFS,
        f'<rect width="{SVG_W}" height="{SVG_H}" fill="#ffffff"/>',
        # Perímetro
        f'<rect x="{PAD}" y="{PAD}" width="{W}" height="{H}" fill="none" stroke="#666666" stroke-width="3.5"/>',
        # Línea de medio campo
        f'<line x1="{PAD}" y1="{mid_y}" x2="{PAD+W}" y2="{mid_y}" stroke="#666666" stroke-width="3"/>',
        # Círculo central
        f'<circle cx="{cx:.1f}" cy="{mid_y}" r="{1.8*ESCALA:.1f}" fill="none" stroke="#666666" stroke-width="2.5"/>',
    ]

    # Attack half (bottom, y ≈ 0–50%)
    _half_court_elements(svg, cx, base_bot, PAD, W, edad, flip=False)
    # Defense half (top, y ≈ 50–100%) — mirrored
    _half_court_elements(svg, cx, base_top, PAD, W, edad, flip=True)

    _draw_players_and_moves(svg, data, to_px)

    svg.append('</svg>')
    return "\n".join(svg)


if __name__ == "__main__":
    import sys

    # Bloqueo directo:
    # A5 sube a bloquear a D1 que defiende a A1.
    # A1 bota hacia la derecha usando el bloqueo.
    # A5 cae hacia canasta tras plantar el bloqueo.
    # A1 pasa a A5 que recibe en el poste bajo.
    _test = {
        "tipo": "media_pista",
        "jugadores_ataque": [
            {"id": "A1", "x": 50, "y": 65},   # base, cabecera con balón
            {"id": "A2", "x": 25, "y": 50},   # alero izquierdo, abre espacio
            {"id": "A5", "x": 62, "y": 36},   # pívot, poste alto izquierdo
        ],
        "jugadores_defensa": [
            {"id": "D1", "x": 48, "y": 62},   # defiende a A1
            {"id": "D5", "x": 64, "y": 34},   # defiende a A5
        ],
        "balon_inicio": {"portador": "A1"},
        "movimientos": [
            # A5 sube a plantar bloqueo sobre D1 (línea fina roja + barra perpendicular)
            {"de": "A5", "a_pos": {"x": 48, "y": 62}, "tipo": "bloqueo", "orden": 1},
            # A1 bota hacia la derecha usando el bloqueo (curva que rodea la pantalla)
            {"de": "A1", "a_pos": {"x": 65, "y": 50}, "tipo": "bote", "curva": -40, "orden": 2},
            # A5 cae hacia canasta tras plantar el bloqueo (desde a_pos del bloqueo)
            {"de": "A5", "a_pos": {"x": 62, "y": 18}, "tipo": "desplazamiento", "orden": 3},
            # A1 pasa a A5 que cae hacia canasta (pase)
            {"de": "A1", "a": "A5", "tipo": "pase", "orden": 4},
        ],
    }

    sys.stdout.write(render_diagram(_test, edad="U16") + "\n")
