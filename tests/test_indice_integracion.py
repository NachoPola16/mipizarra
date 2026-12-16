"""Run against the actual Chroma/LlamaIndex packages in a separate Python environment."""
import os
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not os.environ.get("MIPIZARRA_PYTHON_INDEX"), reason="Requires API environment")
def test_real_chroma_publish_filter_rollback(tmp_path):
    teoria = tmp_path / "teoria"
    teoria.mkdir()
    (teoria / "test.md").write_text("Pase de pecho y recepción en movimiento. " * 12, encoding="utf-8")
    env = {**os.environ, "PYTHONUTF8": "1", "ANONYMIZED_TELEMETRY": "False",
           "CHROMA_DB_DIR": str(tmp_path / "indice"), "TEORIA_MD_DIR": str(teoria),
           "REGLAMENTO_DIR": str(ROOT / "data/reglamento"), "EMBED_MODEL": "test-vector"}
    script = """
import sys
sys.path.insert(0, "tools")
import indexar_colecciones as index
from modelo_indice import ruta_activa, restaurar_generacion

class Local:
    def __init__(self, **kwargs):
        pass
    def get_text_embedding(self, text):
        return [1.0, 0.3, 0.5]

index.OllamaEmbedding = Local
a = index.reindexar()
b = index.reindexar()
assert a != b and ruta_activa(index.CHROMA_DB_DIR) == b
assert restaurar_generacion(index.CHROMA_DB_DIR) == a
import contexto
contexto._embed_model = Local()
contexto.comprobar_indice()
assert contexto.consultar_coleccion("teoria_md", "test")
assert contexto.consultar_coleccion("reglamento_md", "test", where={"ambito": "general"})
assert not contexto.consultar_coleccion("reglamento_md", "test", where={"ambito": "aragon"})
"""
    result = subprocess.run([env["MIPIZARRA_PYTHON_INDEX"], "-c", script], cwd=ROOT, env=env,
                            text=True, encoding="utf-8", errors="replace", timeout=180, capture_output=True)
    assert result.returncode == 0, result.stderr[-2500:]
