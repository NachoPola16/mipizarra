# tests/test_material.py
"""Material: qué pide cada ficha, el filtro y las frases del objetivo («sin conos»)."""
from ejercicios import cargar_ejercicios
from material import MATERIAL, leer_objetivo, limitar_por_material, material_de, mencionado, requisitos


def ficha(material, **extra):
    return {"material": material, **extra}


def test_alternativas_y_canasta():
    assert requisitos(ficha("Un balón por canasta y un cono o aro para el receptor.")) == [frozenset({"conos", "aros"})]
    assert requisitos(ficha("Un balón por pareja y un aro.")) == []                      # la canasta
    assert requisitos(ficha("Un balón por jugador; conos opcionales.")) == []
    assert requisitos(ficha("Aros planos o marcas y tres balones.")) == []
    assert requisitos(ficha("Tres conos y petos de dos colores.")) == [frozenset({"conos"}), frozenset({"petos"})]


def test_sin_campo_se_lee_la_descripcion():
    assert material_de(ficha("", descripcion="Bota entre 5 conos y corta al aro.")) == {"conos"}


def test_filtro_sobre_la_biblioteca():
    biblioteca = cargar_ejercicios()
    sin_conos = limitar_por_material(biblioteca, ["conos"])
    assert 0 < len(sin_conos) < len(biblioteca)
    assert all(not any(g == frozenset({"conos"}) for g in requisitos(f)) for f in sin_conos)
    assert limitar_por_material(biblioteca, []) == biblioteca
    assert len(limitar_por_material(biblioteca, MATERIAL)) > 50       # solo balón y canasta: sigue habiendo de sobra


def test_frases_del_objetivo():
    assert leer_objetivo("tiro sin conos") == ("tiro", {"conos"})
    assert leer_objetivo("No tengo aros ni petos, contraataque") == ("contraataque", {"aros", "petos"})
    limpio, falta = leer_objetivo("solo tengo balones y conos")
    assert limpio == "" and "conos" not in falta and "petos" in falta
    assert leer_objetivo("Defensa sin colas largas") == ("Defensa sin colas largas", set())
    assert leer_objetivo("2c1 sin defensor") == ("2c1 sin defensor", set())


def test_material_mencionado_en_lo_redactado():
    assert mencionado("Coloca cuatro conos y entra al aro.", ["conos", "aros"]) == ["conos"]
    assert mencionado("Juego sin conos.", ["conos"]) == []
