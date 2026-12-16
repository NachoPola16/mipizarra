import json
import sqlite3
import subprocess
import sys
import tarfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from conftest import RAIZ
import ejercicios
import fichas_edicion
import main


@pytest.fixture
def catalogo(tmp_path, monkeypatch):
    ruta = tmp_path / "cambios" / "fichas.sqlite3"
    ruta.parent.mkdir()
    lista = json.loads((RAIZ / "data/muestra_ejercicios.json").read_bytes())
    fichas_edicion.importar_sqlite(str(ruta), lista, {})
    monkeypatch.setattr(fichas_edicion, "FICHAS_DB", str(ruta))
    monkeypatch.setattr(main, "EXERCISES_PATH", str(tmp_path / "missing.json"))
    monkeypatch.setattr(ejercicios, "EXERCISES_PATH", main.EXERCISES_PATH)
    monkeypatch.setattr(main, "INTERNAL_SECRET", "")
    main.limiter.reset()
    yield ruta, lista
    main.limiter.reset()


def test_editores_concurrentes_comparten_la_revision(catalogo):
    ruta, lista = catalogo
    vieja = lista[0]
    revision = fichas_edicion.revision(vieja)

    def cambia(nombre):
        try:
            return fichas_edicion.guardar("", vieja["id"], {**vieja, "nombre": nombre}, revision)
        except fichas_edicion.ConflictoFicha:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        resultados = list(pool.map(cambia, ["A", "B"]))
    assert sum(r is not None for r in resultados) == 1
    actual, historial = fichas_edicion.exportar_sqlite(str(ruta))
    assert actual[0]["nombre"] in {"A", "B"}
    assert [v["ficha"] for v in historial[vieja["id"]]] == [vieja]
    assert ejercicios.cargar_ejercicios() == actual


def test_fallo_al_persistir_conserva_catalogo_e_historial(catalogo):
    ruta, lista = catalogo
    with closing(sqlite3.connect(ruta)) as db, db:
        db.execute("CREATE TRIGGER disco BEFORE UPDATE ON catalogo BEGIN SELECT RAISE(ABORT, 'fixture'); END")
    vieja = lista[0]
    with pytest.raises(sqlite3.IntegrityError):
        fichas_edicion.guardar("", vieja["id"], {**vieja, "nombre": "Prueba"}, fichas_edicion.revision(vieja))
    assert fichas_edicion.exportar_sqlite(str(ruta)) == (lista, {})


def test_edicion_y_lote_rechazan_vistas_obsoletas(catalogo):
    ruta, lista = catalogo
    api = TestClient(main.app)
    ruta_ficha = "/admin/fichas/ej_004"
    fichas = api.get("/admin/fichas").json()
    revision = fichas["revisiones"]["ej_004"]
    vieja = next(f for f in lista if f["id"] == "ej_004")
    busqueda = {"buscar": "Pases", "reemplazar": "Pase"}
    vista = api.post("/admin/reemplazar", json=busqueda).json()["fichas"]
    revisiones = {f["id"]: f["revision"] for f in vista}
    assert revisiones["ej_004"] == revision
    cuerpo = {"ficha": {**vieja, "nombre": vieja["nombre"] + " (revisión)"}, "revision": revision}
    assert api.put(ruta_ficha, json={"ficha": vieja}).status_code == 409
    r = api.put(ruta_ficha, json=cuerpo)
    assert r.status_code == 200, r.text
    assert api.put(ruta_ficha, json=cuerpo).status_code == 409
    assert api.delete(ruta_ficha, params={"revision": revision}).status_code == 409
    antes = fichas_edicion.exportar_sqlite(str(ruta))
    lote = api.post("/admin/reemplazar", json={**busqueda, "aplicar": True,
                                               "ids": list(revisiones), "revisiones": revisiones})
    assert lote.status_code == 409
    assert fichas_edicion.exportar_sqlite(str(ruta)) == antes
    assert api.delete(ruta_ficha, params={"revision": r.json()["revision"]}).status_code == 200
    assert api.get("/ejercicios").json() == lista


def test_lote_vigente_conserva_la_version_anterior(catalogo):
    ruta, lista = catalogo
    api = TestClient(main.app)
    busqueda = {"buscar": "Pases", "reemplazar": "Pase", "palabra": True}
    vista = api.post("/admin/reemplazar", json=busqueda).json()["fichas"]
    revision = next(f["revision"] for f in vista if f["id"] == "ej_004")
    r = api.post("/admin/reemplazar", json={**busqueda, "aplicar": True, "ids": ["ej_004"],
                                           "revisiones": {"ej_004": revision}})
    assert r.status_code == 200 and r.json()["guardadas"] == ["ej_004"], r.text
    fichas, historial = fichas_edicion.exportar_sqlite(str(ruta))
    antigua = next(f for f in lista if f["id"] == "ej_004")
    reciente = next(f for f in fichas if f["id"] == "ej_004")
    assert reciente["nombre"] == antigua["nombre"].replace("Pases", "Pase")
    assert reciente["diagramas"] == antigua["diagramas"]
    assert [v["ficha"] for v in historial["ej_004"]] == [antigua]


def test_cli_y_copia_conservan_catalogo_e_historial(catalogo, tmp_path):
    ruta, lista = catalogo
    from test_backup_data import backup, _datos
    datos = _datos(tmp_path / "datos")
    vieja = lista[0]
    fichas_edicion.guardar("", vieja["id"], {**vieja, "nombre": "Prueba"}, fichas_edicion.revision(vieja))
    backup.copiar_base(ruta, datos / "cambios/fichas.sqlite3")
    salida = backup.hacer_copia(datos, tmp_path / "copias", conservar=1)
    restaurada = tmp_path / "restaurada.sqlite3"
    with tarfile.open(salida) as tar:
        restaurada.write_bytes(tar.extractfile("cambios/fichas.sqlite3").read())
    comando = [sys.executable, str(RAIZ / "tools/fichas_sqlite.py")]
    destino = tmp_path / "exportacion"
    otra_db = tmp_path / "importada.sqlite3"
    subprocess.run([*comando, "exportar", "--db", str(restaurada), "--destino", str(destino)], check=True)
    subprocess.run([*comando, "importar", "--db", str(otra_db), "--biblioteca", str(destino / "exercises.json"),
                    "--historial", str(destino / "ficha_historial.json")], check=True)
    assert fichas_edicion.exportar_sqlite(str(otra_db)) == fichas_edicion.exportar_sqlite(str(ruta))
    with pytest.raises(FileExistsError):
        fichas_edicion.importar_sqlite(str(otra_db), lista, {})
