"""Verify the structured result, compatibility Markdown and block-based diagram matching."""
import random

import pytest
from fastapi.testclient import TestClient

import main
import sesion
from plan_sesion import PlanDeTiempos


@pytest.fixture
def seleccion(monkeypatch):
    def dibujo(posicion):
        return {
            "tipo": "media_pista",
            "jugadores_ataque": [{"id": "A1", "x": posicion, "y": 45}],
            "jugadores_defensa": [],
            "balon_inicio": {"portador": "A1"},
            "movimientos": [],
        }

    def ficha(id_ficha, x):
        return {
            "id": id_ficha, "nombre": "Rueda de pase",
            "descripcion": "ORGANIZACIÓN: Dos jugadores se pasan el balón.",
            "objetivos": {"tacticos": ["pase"]}, "puntos_clave": ["Mirar al receptor."],
            "diagrama": dibujo(x),
        }

    primera, segunda = ficha("t_a", 20), ficha("t_b", 60)
    primera["progresion"] = {"complicar": "Añadir un defensor pasivo."}
    valores_azar = []

    def elegir(biblioteca, edad, objetivo, numero, *, azar):
        valores_azar.append(azar.getrandbits(32))
        return [primera, segunda]

    monkeypatch.setattr(sesion, "plan_de_tiempos", lambda *a: PlanDeTiempos(10, 5, 3, (25, 12)))
    monkeypatch.setattr(sesion, "cargar_ejercicios", lambda: [])
    monkeypatch.setattr(sesion, "_elegir_fichas", elegir)
    monkeypatch.setattr(sesion, "_elegir_calentamiento", lambda *a: None)
    monkeypatch.setattr(sesion, "construir_contexto_teoria", lambda *a: "")
    monkeypatch.setattr(sesion, "_redactar_piezas", lambda *a: ({
        "calentamiento": "Juego: Rueda.\nReglas: Pases por parejas.",
        "vuelta": "Juego: Círculo.\nReglas: Caminar despacio.",
        "fundamentos": "Pase y recepción.",
    }, {}))
    return valores_azar, dibujo


def test_complete_cards_skip_both_retrieval_and_generation(seleccion, monkeypatch):
    def unused(*args, **kwargs):
        pytest.fail("A complete curated session should not need a model")

    monkeypatch.setattr(sesion, "plan_de_tiempos", lambda *a: PlanDeTiempos(10, 0, 3, (20, 12)))
    monkeypatch.setattr(sesion, "_elegir_calentamiento", lambda *a: {
        "id": "warm", "nombre": "Rueda", "descripcion": "Pases por parejas.", "puntos_clave": []})
    monkeypatch.setattr(sesion, "_fundamentos_de_las_fichas", lambda *a: "pase.")
    monkeypatch.setattr(sesion, "construir_contexto_teoria", unused)
    monkeypatch.setattr(sesion, "_redactar_piezas", unused)
    salida = sesion.generar_sesion("U16", 45, "pase", semilla=0)
    assert not salida["redaccion_modelo"] and not salida["teoria_usada"]
    assert "En esta sesión se trabajan pase." in salida["texto"]


def test_seed_replays_selection_and_markdown_is_a_projection(seleccion):
    valores_azar, _ = seleccion
    primero = sesion.generar_sesion("U16", 55, "pase", semilla=0)
    segundo = sesion.generar_sesion("U16", 55, "pase", semilla=0)
    assert valores_azar == [random.Random(0).getrandbits(32)] * 2
    assert primero["semilla"] == segundo["semilla"] == 0
    assert primero["bloques"] == segundo["bloques"]
    assert [b.bloque for b in primero["bloques"]] == [
        "calentamiento", "principal", "1.1", "1.2", "descanso", "2",
        "vuelta_a_la_calma", "fundamentos",
    ]
    assert sum(b.minutos for b in primero["bloques"]) == 55
    assert primero["texto"] == "\n\n".join(b.texto for b in primero["bloques"])


def test_api_keeps_homonymous_cards_and_variant_diagrams_attached_to_their_blocks(monkeypatch, seleccion):
    _, dibujo = seleccion
    peticiones = []

    def proponer(texto, nombre):
        peticiones.append((texto, nombre))
        return dibujo(80)

    main.limiter.reset()
    monkeypatch.setattr(main, "INTERNAL_SECRET", "")
    monkeypatch.setattr(main, "generar_coordenadas_ejercicio", proponer)
    try:
        respuesta = TestClient(main.app).post("/generar", json={
            "edad": "U16", "duracion": 55, "objetivo": "pase", "semilla": 0,
        })
    finally:
        main.limiter.reset()
    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert datos["semilla"] == 0
    assert datos["sesion"] == "\n\n".join(b["texto"] for b in datos["bloques"])
    ejercicios = {b["bloque"]: b for b in datos["bloques"] if b["tipo"] in {"ejercicio", "variante"}}
    assert [b["ficha_id"] for b in ejercicios.values()] == ["t_a", "t_a", "t_b"]
    diagramas = [d for d in datos["diagramas"] if d.get("bloque") in ejercicios]
    assert [(d["bloque"], d["id"], d["origen"]) for d in diagramas] == [
        ("1.1", "t_a", "biblioteca"), ("1.2", "t_a_variante", "modelo"),
        ("2", "t_b", "biblioteca"),
    ]
    assert len({d["svg"] for d in diagramas}) == 3
    assert [texto for texto, nombre in peticiones if nombre == "Rueda de pase"] == [
        next(texto for texto, nombre in peticiones if "defensor pasivo" in texto)
    ]
