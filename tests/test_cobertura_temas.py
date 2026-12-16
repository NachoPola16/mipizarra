# tests/test_cobertura_temas.py
"""Cada tema que pide el entrenador («bote» y «bomba sobre un pie» son dos) se trabaja de verdad en la sesión, sin que
uno acapare los huecos; «técnica individual» es el género, no un tema."""
import random

import pytest

from ejercicios import (
    _centrada_en, elegir_calentamiento, elegir_fichas, temas_del_objetivo, temas_sin_cubrir,
)

OBJETIVO = "técnica individual: bote y bomba sobre un pie"


@pytest.mark.parametrize("pedido,incorrecta,correcta", [
    ("saque de fondo con cinco segundos", "Saque de banda", "Saque de fondo con corte"),
    ("ataque contra zona 2-3", "Defensa en zona 2-3", "Ataque a la zona"),
])
def test_tactical_intent_needs_more_than_a_shared_word(pedido, incorrecta, correcta):
    assert temas_sin_cubrir([{"nombre": incorrecta}], pedido)
    assert not temas_sin_cubrir([{"nombre": correcta}], pedido)


def test_baseline_request_excludes_sideline_and_reserves_a_proposal():
    cards = [{"id": str(i), "nombre": nombre, "edades": ["Senior"], "categoria": "juego_equipo"}
             for i, nombre in enumerate(["Saque de banda", "Saque rápido", "Saque tras canasta"])]
    elegidas = elegir_fichas(cards, "Senior", "saque de fondo", 2)
    assert None in elegidas
    assert cards[0] not in elegidas


def test_el_objetivo_se_separa_en_temas_y_el_genero_no_cuenta():
    assert temas_del_objetivo(OBJETIVO) == [{"bote"}, {"bomb"}]
    assert temas_del_objetivo("tiro en suspensión y defensa del bloqueo") == [{"tiro", "suspens"}, {"defe", "bloq"}]


@pytest.mark.parametrize("edad,n", [("U10", 7), ("U12", 7), ("U14", 6), ("U16", 5)])
def test_cada_tema_pedido_tiene_una_ficha_centrada(ejercicios, edad, n):
    for semilla in range(5):
        fichas = elegir_fichas(ejercicios, edad, OBJETIVO, n, azar=random.Random(semilla))
        assert temas_sin_cubrir(fichas, OBJETIVO) == [], (edad, semilla)


@pytest.mark.parametrize("edad", ["U10", "U12"])
def test_ningun_tema_acapara_la_sesion(ejercicios, edad):
    for semilla in range(5):
        fichas = [f for f in elegir_fichas(ejercicios, edad, OBJETIVO, 7, azar=random.Random(semilla)) if f]
        bote = sum(_centrada_en(f, {"bote"}, True) for f in fichas)
        bomba = sum(_centrada_en(f, {"bomb"}, True) for f in fichas)
        assert abs(bote - bomba) <= 2 and bote >= 2 and bomba >= 2, (edad, semilla, bote, bomba)


def test_el_calentamiento_prefiere_el_que_trata_el_tema(ejercicios):
    for semilla in range(8):
        cal = elegir_calentamiento(ejercicios, "U10", "bote", azar=random.Random(semilla))
        assert _centrada_en(cal, {"bote"}) or "bote" in cal["descripcion"].lower()


def test_u10_balance_progression(ejercicios, monkeypatch):
    import sesion
    monkeypatch.setattr(sesion, "cargar_ejercicios", lambda: ejercicios)
    objetivo = "Entrenamiento para mejorar técnica individual y balance defensivo"
    d = sesion.generar_sesion("U10", 75, objetivo, semilla=2415336901)
    assert d["cobertura_min"] == {"técnica individual": 30, "balance defensivo": 30}
    assert not d["avisos"] and not d["redaccion_modelo"]
    fichas = d["ejercicios_usados"]
    assert len({f["id"] for f in fichas}) == 6
    assert all(_centrada_en(f, {"balance defensivo"}) for f in fichas[-3:])
    assert "4c4" in fichas[-1]["nombre"]
    d = sesion.generar_sesion("U10", 75, objetivo + " a media pista", max_jugadores=6, semilla=2415336901)
    assert all(f.get("espacio") != "pista_completa" for f in d["ejercicios_usados"])
    assert any("Cobertura parcial" in a for a in d["avisos"])


def test_balance_requires_transition():
    from ejercicios import pide_balance
    assert not pide_balance("balance corporal")
    assert not _centrada_en({"nombre": "1c1 defensor del balón"}, {"balance defensivo"})
