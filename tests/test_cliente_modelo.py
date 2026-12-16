"""Exercise the API's error contract with fake Ollama HTTP responses."""
import json

import pytest
import requests
from fastapi.testclient import TestClient

import cliente_modelo
import main
import reglamento
import sesion


@pytest.mark.parametrize(("endpoint", "entrada"), [
    ("/ejercicio", {"objetivo": "pase"}),
    ("/reprompt_ejercicio", {"nombre": "Rueda", "instruccion": "Añade un pase"}),
    ("/generar", {"objetivo": "pase"}),
    ("/reglamento", {"pregunta": "¿Cuántas faltas personales puede cometer un jugador?"}),
])
@pytest.mark.parametrize(("fallo", "estado"), [
    ("timeout", 503), ("upstream", 503), ("json_roto", 502), ("texto_vacio", 502),
])
def test_model_failures_use_http_errors_without_leaking_details(monkeypatch, endpoint, entrada, fallo, estado, caplog):
    caplog.set_level("INFO", logger="main")
    def post(url, json=None, timeout=None):
        if fallo == "timeout":
            raise requests.Timeout("private upstream diagnostic")
        respuesta = requests.Response()
        respuesta.status_code = 500 if fallo == "upstream" else 200
        respuesta.url = url
        respuesta._content = {
            "upstream": b"private upstream diagnostic",
            "json_roto": b"{private upstream diagnostic",
            "texto_vacio": b'{"response": " ", "message": {"content": " "}}',
        }[fallo]
        return respuesta

    monkeypatch.setattr(main, "INTERNAL_SECRET", "")
    monkeypatch.setattr(cliente_modelo.requests, "post", post)
    monkeypatch.setattr(sesion, "cargar_ejercicios", lambda: [])
    monkeypatch.setattr(sesion, "construir_contexto_teoria", lambda *a: "")
    monkeypatch.setattr(reglamento, "recuperar_contexto_reglamento", lambda *a: ["Verified context"])
    main.limiter.reset()
    try:
        respuesta = TestClient(main.app).post(endpoint, json=entrada)
    finally:
        main.limiter.reset()
    assert respuesta.status_code == estado
    assert "private upstream diagnostic" not in respuesta.text
    assert all(value not in record.getMessage() for record in caplog.records
               if record.name == "main" for value in entrada.values())
    assert list(respuesta.json()) == ["detail"]


def test_continuation_can_be_empty_when_ollama_reaches_a_stop_marker(monkeypatch):
    respuesta = requests.Response()
    respuesta.status_code = 200
    respuesta._content = json.dumps({"response": "", "done_reason": "stop"}).encode()
    monkeypatch.setattr(cliente_modelo.requests, "post", lambda *a, **k: respuesta)
    assert sesion._pedir_texto_sesion("prompt", 10, 100, ("stop",)) == ("", "stop")
