"""Exercise selection and document readiness, without a model or private content."""
import importlib.util
import json
from pathlib import Path

from fastapi.testclient import TestClient

import main
from ejercicios import _cubrir_temas

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('offline_eval', ROOT / 'tools/evaluar_planificacion.py')
offline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(offline)


def test_pista50():
    casos = json.loads((ROOT / "tools/casos_pista.json").read_bytes())
    biblioteca = json.loads((ROOT / "data/muestra_ejercicios.json").read_bytes())
    assert len(casos) == len({c["id"] for c in casos}) == 50
    assert {c["edad"] for c in casos} == {"U8", "U10", "U12", "U14", "U16", "U18", "Senior"}
    for c in casos:
        main.SesionRequest.model_validate({k: v for k, v in c.items() if k != "id"})
        r = offline.evaluar(c, biblioteca, 42)
        assert r == offline.evaluar(c, biblioteca, 42)
        assert len(r["bloques"]) == len(r["minutos"])
        assert r["huecos"] == r["bloques"].count(None)
        assert not r["repetidas"] and not r["espacio_incompatible"]


def test_later_topic_covered_after_missing_one():
    tiro = {"nombre": "Tiro", "categoria": "tiro", "objetivos": {}}
    assert _cubrir_temas([None], [tiro], [tiro], "esgrima y tiro") == [tiro]


def test_readiness_is_private_and_checks_both_stores(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_SECRET", "test")
    client = TestClient(main.app)
    assert client.get("/interno/listo").status_code == 401
    client.headers.update({"X-Internal-Secret": "test"})
    monkeypatch.setattr(main, "_base_ejercicios", lambda: [])
    assert client.get("/interno/listo").status_code == 503
    monkeypatch.setattr(main, "_base_ejercicios", lambda: [{"id": "test"}])

    def unavailable():
        raise main.FalloRecuperacion("internal")

    monkeypatch.setattr(main, "comprobar_indice", unavailable)
    assert client.get("/interno/listo").status_code == 503
    monkeypatch.setattr(main, "comprobar_indice", lambda: None)
    assert client.get("/interno/listo").status_code == 200
