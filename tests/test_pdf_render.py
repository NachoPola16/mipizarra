"""Exercise matching, section preservation and raster size in the PDF export."""
import io

import pytest

from conftest import RAIZ


SESION = '''**CALENTAMIENTO (10 min)**
Juego: activar
**PARTE PRINCIPAL**
Ejercicio 1: Sin dibujo
Organización: Bote por parejas.
**Ejercicio 2.1: Pase**
**Puntos clave**: extender los brazos
Ejercicio 2.2 (variante de "Pase"): Pase
Organización: Añadir un defensor.
**VUELTA A LA CALMA (5 min)**
Juego: respiración
**Fundamentos**: Bote protegido.
'''


def _diagrama(identificador, nombre, bloque='', titulo=''):
    return {
        'id': identificador, 'nombre': nombre, 'bloque': bloque, 'titulo': titulo,
        'svg': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2 3"><rect width="2" height="3"/></svg>',
    }


@pytest.fixture
def views(monkeypatch):
    pytest.importorskip('django')
    monkeypatch.syspath_prepend(str(RAIZ / 'frontend'))
    from pizarra import views
    return views


def test_pdf_preserva_actividades_y_fundamentos(views):
    bloques = views._parsear_sesion_para_pdf(SESION)
    por_clave = {b['clave']: b for b in bloques if 'clave' in b}
    assert por_clave['2.1']['lineas'] == ['**Puntos clave**: extender los brazos']
    assert por_clave['2.2']['lineas'] == ['Organización: Añadir un defensor.']
    assert por_clave['vuelta_a_la_calma']['lineas'] == ['Juego: respiración']
    assert bloques[-2:] == [
        {'tipo': 'seccion', 'titulo': 'Fundamentos'},
        {'tipo': 'texto', 'texto': 'Bote protegido.'},
    ]


def test_pdf_asigna_fases_por_clave_aunque_haya_huecos_y_homonimos(views):
    bloques = views._parsear_sesion_para_pdf(SESION)
    base = _diagrama('pase', 'Pase', '2.1')
    variante = [_diagrama('pase', 'Pase', '2.2', titulo) for titulo in ('Inicio', 'Continuación')]
    vuelta = [_diagrama('vuelta_a_la_calma', 'Vuelta a la calma')]
    assert views._diagramas_por_bloque(bloques, [*variante, *vuelta, base]) == {
        '2.1': [base], '2.2': variante, 'vuelta_a_la_calma': vuelta,
    }


def test_pdf_legado_usa_nombres_y_evitar_asignaciones_ambiguas(views):
    bloques = views._parsear_sesion_para_pdf(SESION)
    pase = _diagrama('pase', 'Pase')
    assert views._diagramas_por_bloque(bloques, [pase]) == {}
    variante = _diagrama('pase_variante', 'Pase')
    assert views._diagramas_por_bloque(bloques, [pase, variante]) == {
        '2.1': [pase], '2.2': [variante],
    }


def test_pdf_real_incluye_texto_y_diagrama_de_vuelta(views):
    pytest.importorskip('fpdf')
    pypdf = pytest.importorskip('pypdf')
    try:
        import cairosvg  # noqa: F401
    except (ImportError, OSError):
        pytest.skip('Native Cairo library is unavailable')

    parametros = views.limpiar_entrada_pdf({
        'sesion': SESION, 'edad': 'U12', 'duracion': 60,
        'diagramas': [_diagrama('vuelta_a_la_calma', 'Vuelta a la calma', 'vuelta_a_la_calma', 'Fase de calma')],
    })
    pdf = pypdf.PdfReader(io.BytesIO(views._generar_pdf(*parametros)))
    texto = '\n'.join(pagina.extract_text() for pagina in pdf.pages).casefold()
    assert 'respiración' in texto and 'bote protegido.' in texto
    assert 'fase de calma' in texto
    imagenes = [imagen for pagina in pdf.pages for imagen in pagina.images]
    assert [imagen.image.size for imagen in imagenes] == [(600, 900)]


def test_court_pdf_keeps_practice_and_warnings(views):
    pytest.importorskip("fpdf")
    reader = pytest.importorskip("pypdf").PdfReader
    sesion = SESION.replace("**Puntos clave**", "Organización: Pasar por parejas.\n**Puntos clave**")
    args = views.limpiar_entrada_pdf({"sesion": sesion, "edad": "U10", "duracion": 75})
    pdf = reader(io.BytesIO(views._generar_pdf(*args, formato="pista", avisos=["Cobertura parcial"])))
    texto = " ".join(p.extract_text() for p in pdf.pages)
    assert "Pasar por parejas" in texto and "Cobertura parcial" in texto
    assert "extender los brazos" not in texto
