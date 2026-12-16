import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

import contexto
from modelo_indice import NOMBRE_ESTADO, escribir_marca, leer_marca, ruta_activa
from tools import indexar_colecciones as indexador


class ColeccionFalsa:
    def __init__(self, defecto):
        self.defecto = defecto
        self.nodos = []

    def add(self, *, metadatas, documents, **kwargs):
        if self.defecto == "insercion":
            raise RuntimeError("Falló la inserción")
        for meta, texto in zip(metadatas, documents):
            if self.defecto == "ambito":
                meta = {**meta, "ambito": "otro"}
            self.nodos.append((meta, texto))

    def count(self):
        return len(self.nodos)

    def get(self, *, include):
        return {"metadatas": [meta for meta, _ in self.nodos]}

    def query(self, **kwargs):
        return {"documents": [[self.nodos[0][1]]]}


@pytest.fixture
def escenario(tmp_path, monkeypatch):
    base = tmp_path / "chroma"
    escribir_marca(base, "modelo:antiguo")
    (base / "chroma.sqlite3").write_bytes(b"fixture")
    teoria = tmp_path / "teoria"
    reglamento = tmp_path / "reglamento"
    teoria.mkdir()
    (reglamento / "general").mkdir(parents=True)
    (reglamento / "aragon").mkdir()
    (teoria / "teoria.md").write_text("Descripción extensa del entrenamiento.", encoding="utf-8")
    (reglamento / "general" / "normas.md").write_text("Reglamento general de la competición.", encoding="utf-8")
    (reglamento / "aragon" / "normas.md").write_text("Reglamento específico de la competición.", encoding="utf-8")
    (reglamento / "indice.json").write_text(json.dumps({
        "general/normas.md": {"estado": "referencia", "autoridad": "FEB"},
        "aragon/normas.md": {"estado": "provisional", "autoridad": "FAB"},
    }), encoding="utf-8")
    estado = SimpleNamespace(base=base, teoria=teoria, reglamento=reglamento, defecto=None, colecciones={})

    def crear_coleccion(nombre, **kwargs):
        defecto = estado.defecto if nombre == "reglamento_md" else None
        coleccion = ColeccionFalsa(defecto)
        estado.colecciones[nombre] = coleccion
        return coleccion

    def cliente(*, path):
        (Path(path) / "chroma.sqlite3").write_bytes(b"fixture")
        return SimpleNamespace(create_collection=crear_coleccion)

    def embedding(texto):
        if texto.startswith("Reglamento"):
            if estado.defecto == "embeddings":
                raise RuntimeError("Modelo desconectado")
            if estado.defecto == "embedding_vacio":
                return []
        return [1.0, 0.1]

    monkeypatch.setattr(indexador, "CHROMA_DB_DIR", str(base))
    monkeypatch.setattr(indexador, "TEORIA_MD_DIR", teoria)
    monkeypatch.setattr(indexador, "REGLAMENTO_DIR", reglamento)
    monkeypatch.setattr(indexador, "EMBED_MODEL", "modelo:nuevo")
    monkeypatch.setattr(indexador.chromadb, "PersistentClient", cliente)
    monkeypatch.setattr(indexador, "OllamaEmbedding",
                        lambda **kwargs: SimpleNamespace(get_text_embedding=embedding))
    # Exercise the actual filesystem and indexing flow with lightweight text objects.
    core = ModuleType("llama_index.core")
    core.Document = SimpleNamespace
    monkeypatch.setitem(sys.modules, "llama_index.core", core)
    monkeypatch.setattr(indexador, "_dividir_documentos", lambda docs: docs)
    return estado


def test_publica_ambas_colecciones_y_permite_rollback(escenario, monkeypatch):
    base = escenario.base
    primera = indexador.reindexar()
    assert ruta_activa(base) == primera
    assert leer_marca(primera) == "modelo:nuevo"
    assert leer_marca(base) == "modelo:antiguo"
    assert set(escenario.colecciones) == {"teoria_md", "reglamento_md"}
    assert {meta["ambito"] for meta, _ in escenario.colecciones["reglamento_md"].nodos} == {"aragon", "general"}
    abiertas = []
    monkeypatch.setattr(contexto.chromadb, "PersistentClient", lambda *, path: abiertas.append(Path(path)))
    contexto._abrir_indice(str(base), "modelo:nuevo")
    contexto._abrir_indice(str(base), "modelo:antiguo")
    assert abiertas == [primera]

    assert indexador.main(["--rollback"]) == 0
    assert ruta_activa(base) == base
    assert indexador.main(["--rollback"]) == 0
    assert ruta_activa(base) == primera


@pytest.mark.parametrize("defecto", ["lectura", "embeddings", "embedding_vacio", "insercion", "ambito"])
def test_fallo_en_segunda_coleccion_conserva_indice_activo(escenario, defecto):
    activa = indexador.reindexar()
    puntero = escenario.base / NOMBRE_ESTADO
    estado_previo = puntero.read_bytes()
    escenario.defecto = defecto
    if defecto == "lectura":
        (escenario.reglamento / "general" / "normas.md").write_bytes(b"\xff")
    with pytest.raises((ValueError, RuntimeError)):
        indexador.reindexar()
    assert puntero.read_bytes() == estado_previo
    assert ruta_activa(escenario.base) == activa
    assert leer_marca(activa) == "modelo:nuevo"


def test_fuente_de_teoria_vacia_solo_se_acepta_de_forma_explicita(escenario):
    (escenario.teoria / "teoria.md").unlink()
    with pytest.raises(ValueError, match="teoria_md"):
        indexador.reindexar()
    assert ruta_activa(escenario.base) == escenario.base
    publicada = indexador.reindexar(permitir_teoria_vacia=True)
    assert ruta_activa(escenario.base) == publicada
    assert escenario.colecciones["teoria_md"].count() == 0


def test_rechaza_puntero_fuera_del_directorio(escenario):
    (escenario.base / NOMBRE_ESTADO).write_text(
        '{"activa": "../otro", "anterior": null}', encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Identificador"):
        ruta_activa(escenario.base)
