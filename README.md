# MiPizarra

MiPizarra helps basketball coaches plan practices, draw drills and look up rules.
The interface supports Spanish and English. Session planning and rules answers use Spanish.
Ollama and ChromaDB run locally. The public checkout includes a small sample library.

## How it works

1. Choose an age group, duration and optional player limit. Enter a goal or leave it blank.
2. The planner allocates time and selects compatible drills. With a blank goal it tries
   several age-appropriate topics and favors those the available cards can cover.
3. The app assembles reviewed content directly and asks the local model to fill gaps.
   A complete session can skip model drafting. Some diagrams and summaries still need inference.
4. Review the blocks, adjust individual drills and export the full or courtside PDF.

You can also [design a drill, animate a play or check a rule](docs/coach-guide.md).

## Stack

- **LLM:** Qwen3 family (4B) served with Ollama (LoRA fine-tuning is experimental, see `experimental/`)
- **Embeddings:** `embeddinggemma:latest` via Ollama
- **RAG:** structured exercise library and ChromaDB for rules and theory
- **Diagrams:** deterministic SVG renderer (pure Python, no graphics dependencies)
- **API:** FastAPI + rate limiting
- **Frontend:** Django
- **Infra:** Docker Compose with an NVIDIA GPU

## Quick start

Requires Docker with NVIDIA support.

```bash
cp .env.example .env
# Set MIPIZARRA_INTERNAL_SECRET to a unique random value in .env.
# On a fresh checkout only, initialize the sample library without overwriting existing cards.
test -e data/exercises.json || cp data/muestra_ejercicios.json data/exercises.json
docker compose up -d
docker exec -it mipizarra-ollama ollama pull qwen3:4b-instruct
docker exec -it mipizarra-ollama ollama pull embeddinggemma:latest
docker compose exec api python tools/indexar_colecciones.py --permitir-teoria-vacia
docker compose restart api
# Once Django has applied its migrations, create the first administrator.
docker compose exec frontend python manage.py createsuperuser
```

Django listens at http://localhost:8501. See [private data](docs/datos-privados.md) and
[indexing](docs/actualizar_reglamento.md) before testing retrieval.

## Using the API

The API has no published port by default. Run this example inside the API container.
Use the [local development overlay](SECURITY.md) for host-side debugging.

```bash
docker compose exec api python -c 'import os, requests; print(requests.post("http://127.0.0.1:8090/generar", headers={"X-Internal-Secret": os.environ["INTERNAL_SECRET"]}, json={"edad":"U16","duracion":90,"objetivo":"bloqueo directo"}, timeout=900).status_code)'
```

## Regression tests

Two levels, to detect whether a model or prompt change makes quality worse:

**Offline tests** (`tests/`, no Ollama and no network): diagram validator, exercise filtering and
selection, session parsing (including N.1/N.2 variants), the SVG renderer over the whole library
and the invariants of `data/exercises.json`.

```bash
pip install -r requirements-dev.txt
pytest
```

Library-specific checks skip automatically on a public checkout. For browser tests set
`MIPIZARRA_TEST_BROWSER=1` and make Playwright available to Node. Set `MIPIZARRA_TEST_CHROMIUM`
to use an installed Chromium executable. For index integration tests set `MIPIZARRA_PYTHON_INDEX`
to a Python executable with the API dependencies installed. PDF rendering needs native Cairo.

**Live harness** (`tools/regresion.py`) checks sessions, individual exercises, diagrams and
rules answers against a running API with Ollama. Run it on a test instance.

```bash
docker compose exec api python tools/regresion.py --api http://127.0.0.1:8090 --conjunto fijo
```

The independent `pista` set covers 50 session requests. To measure selection without inference,
run `python tools/evaluar_planificacion.py --repeticiones 6 --salida data/regresion/pista.json`.
This measures library coverage only. Review age fit, participation, progression, clarity and actual
court feasibility separately. Use the same cases and seeds when comparing versions.

For a model comparison, run `tools/criba_modelos.py` inside a disposable API container
sharing a dedicated Ollama instance on loopback. Preload the candidate tags, set
`EXERCISES_PATH` to a read-only copy of the same catalogue, prepare a separate index and
mount a private output directory. The script starts its own API on port 18091 and unloads
each candidate afterwards. Keep this workload separate from the live service.

```bash
python tools/criba_modelos.py --salida /results/run-01 qwen3:4b-instruct qwen3.5:4b-q4_K_M
```

The four default cases are a smoke test. Inspect the complete answers for contradictions,
compare repeated runs with the same inputs and measure actual device usage independently.
The reported allocation is Ollama's estimate. The output includes private material.

For a private checkout, `python tools/inventario_revision.py` builds individual review sheets and a
CSV under `notas/revision/`. Keep these local. A changed record reopens its previous review.

## Documentation

- [Coach guide](docs/coach-guide.md)
- [Architecture](docs/arquitectura.md)
- [Model training](MODEL_TRAINING.md) (experimental, not part of the current flow)
- [Exercise schema](docs/esquema-ejercicios.md)
- [Exercise administration](docs/administracion-fichas.md) (the "Fichas" tab for editing exercises and diagrams)
- [Diagram coordinates](docs/coordenadas.md)
- [Security and deployment](SECURITY.md)
- [Roadmap](docs/fases.md)

## License

The code is licensed under the [GNU AGPL-3.0](LICENSE): if you run a modified version as a network service, you must offer its source to your users.

The training library (exercises, plays and theory documents) is **not** part of this repository and is not covered by that license; see [Public code, private library](docs/datos-privados.md).
