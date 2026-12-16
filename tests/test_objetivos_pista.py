"""Reproduce the observed planning gaps with the same cases and seeds."""
import json
import random

import pytest

from conftest import BIBLIOTECA_COMPLETA, RAIZ
from ejercicios import elegir_fichas, limitar_por_jugadores, temas_del_objetivo, temas_sin_cubrir
from plan_sesion import plan_de_tiempos


CASOS = {caso["id"]: caso for caso in json.loads((RAIZ / "tools/casos_pista.json").read_bytes())}
requiere_biblioteca = pytest.mark.skipif(
    not BIBLIOTECA_COMPLETA, reason="Requires the private exercise library",
)


@pytest.fixture(params=range(42, 48))
def planificar(ejercicios, request):
    def seleccionar(caso_id):
        caso = CASOS[caso_id]
        fichas = limitar_por_jugadores([dict(ficha) for ficha in ejercicios], caso["max_jugadores"])
        duraciones = plan_de_tiempos(caso["duracion"], caso["edad"]).duraciones
        seleccion = elegir_fichas(
            fichas, caso["edad"], caso["objetivo"], len(duraciones), azar=random.Random(request.param),
        )
        return seleccion, caso["objetivo"]

    return seleccionar


@requiere_biblioteca
def test_u8_entradas_ambas_manos_incluye_practica_y_oposicion(planificar):
    fichas, objetivo = planificar("pista_04")
    ids = [ficha["id"] for ficha in fichas if ficha]
    assert {"ej_087", "ej_106"} <= set(ids)
    assert ids.index("ej_087") < ids.index("ej_106")
    assert not temas_sin_cubrir(fichas, objetivo)


@requiere_biblioteca
def test_u8_coordinacion_y_cambios_de_direccion(planificar):
    fichas, objetivo = planificar("pista_05")
    coordinacion = {
        f["id"] for f in fichas if f and "coordinación" in f["objetivos"]["fisicos"]
    }
    cambios = {
        f["id"] for f in fichas if f
        and {"cambio de dirección", "cambios de dirección"}.intersection(f["objetivos"]["tecnicos"])
    }
    assert any(una != otra for una in coordinacion for otra in cambios)
    assert not temas_sin_cubrir(fichas, objetivo)


@requiere_biblioteca
def test_u14_principiantes_es_una_caracteristica_del_grupo(planificar):
    fichas, objetivo = planificar("pista_28")
    assert temas_del_objetivo(objetivo) == temas_del_objetivo("tiro tras recepción")
    assert not temas_sin_cubrir(fichas, objetivo)


@requiere_biblioteca
def test_u16_ataque_zonal_con_ocho_incluye_apoyos_y_reserva_una_propuesta(planificar):
    fichas, objetivo = planificar("pista_35")
    ids = {ficha["id"] for ficha in fichas if ficha}
    assert {"ej_031", "ej_035"} <= ids
    assert not ids.intersection({"ej_034", "ej_057", "ej_250"})
    assert None in fichas
    assert temas_sin_cubrir(fichas, objetivo) == [{"ataque contra zona"}]


@requiere_biblioteca
def test_u14_bloqueo_directo_descarta_cortina_indirecta(planificar):
    fichas, _ = planificar("pista_23")
    ids = {ficha["id"] for ficha in fichas if ficha}
    assert "ej_021" in ids
    assert "ej_167" not in ids


def test_cambio_de_mano_no_cubre_cambio_de_direccion():
    cambio_mano = {"nombre": "Cambio de mano en el sitio", "objetivos": {"tecnicos": ["cambio de mano"]}}
    cambio_direccion = {"nombre": "Espejo", "objetivos": {"tecnicos": ["cambios de dirección"]}}
    assert temas_sin_cubrir([cambio_mano], "cambio de dirección")
    assert not temas_sin_cubrir([cambio_direccion], "cambio de dirección")


@requiere_biblioteca
@pytest.mark.parametrize("caso_id,esperado", [
    ("pista_04", "entradas por ambos lados"),
    ("pista_05", "coordinación, cambios de dirección"),
    ("pista_28", "acorta la distancia al aro"),
])
def test_coach_summary(caso_id, esperado, ejercicios, monkeypatch):
    import sesion
    monkeypatch.setattr(sesion, "cargar_ejercicios", lambda: ejercicios)
    pedido = {k: v for k, v in CASOS[caso_id].items() if k != "id"}
    resultado = sesion.generar_sesion(**pedido, semilla=42)
    assert esperado in resultado["texto"].split("**Fundamentos**:")[-1]
    assert sum(b.minutos for b in resultado["bloques"]) == pedido["duracion"]
    assert "min en total para cambiar de ejercicio" in resultado["texto"]
    assert not resultado["avisos"]


def test_zone_prompt_for_small_group():
    from sesion import _prompt_sesion
    prompt = _prompt_sesion("U16", 60, "ataque contra zona 2-3", "", "", "", "", max_jugadores=8)
    assert "sector de la zona" in prompt and "sin exigir un 5c5" in prompt
    assert "sector de la zona" not in _prompt_sesion("U16", 60, "tiro", "", "", "", "", max_jugadores=8)


@requiere_biblioteca
@pytest.mark.parametrize("edad", ["U8", "U10", "U12", "U14", "U16", "U18", "Senior"])
def test_automatic_goal_fits_group(edad, ejercicios, monkeypatch):
    import sesion
    monkeypatch.setattr(sesion, "cargar_ejercicios", lambda: ejercicios)
    resultado = sesion.generar_sesion(edad, 60, "  ", max_jugadores=4, semilla=42)
    assert resultado["objetivo"].strip() and not resultado["avisos"]
    assert all(f["jugadores_minimos"] <= 4 for f in resultado["ejercicios_usados"])
    assert not temas_sin_cubrir(resultado["ejercicios_usados"], resultado["objetivo"])


@requiere_biblioteca
@pytest.mark.parametrize("minutos", [45, 90, 120])
def test_automatic_small_group_reserves_warmup(minutos, ejercicios, monkeypatch):
    import sesion
    monkeypatch.setattr(sesion, "cargar_ejercicios", lambda: ejercicios)
    d = sesion.generar_sesion("U8", minutos, "", max_jugadores=4, semilla=0)
    assert not d["redaccion_modelo"] and not d["avisos"]
    assert d["calentamiento_ficha"]["id"] not in {f["id"] for f in d["ejercicios_usados"]}
    assert sum(b.minutos for b in d["bloques"]) == minutos


@requiere_biblioteca
def test_api_can_generate_without_instructions(monkeypatch):
    from fastapi.testclient import TestClient
    import main
    monkeypatch.setattr(main, "INTERNAL_SECRET", "")
    main.limiter.reset()
    try:
        client = TestClient(main.app)
        resultados = [client.post("/generar", json={"semilla": 42, **c}).json()
                      for c in ({}, {"objetivo": ""}, {"objetivo": "   "})]
        assert all(r["objetivo_automatico"] and r["objetivo"] and r["objetivo_resumen"] for r in resultados)
        assert len({r["sesion"] for r in resultados}) == 1
        assert resultados[0]["edad"] == "U16" and resultados[0]["duracion"] == 90
    finally:
        main.limiter.reset()
