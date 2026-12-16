# System architecture

## Components

```
Browser ──▶ frontend (Django) ──▶ api (FastAPI) ──▶ ollama (LLM + embeddings)
                                      │
                                      ├──▶ ChromaDB (theory and rules collections)
                                      └──▶ data/exercises.json (exercise library)
```

| Component | Responsibility |
|---|---|
| `frontend/` | Web interface: session form, rules mode, PDF export, exercise correction. |
| `api/main.py` | HTTP endpoints (`/generar`, `/ejercicio`, `/reprompt_ejercicio`, `/reglamento`, `/ambitos_reglamento`, ...), rate limiting and internal authentication. |
| `api/rag_engine.py` | Facade: re-exports the public names of the modules below (used by `main.py`, the tools and the tests). No logic of its own. |
| `api/config.py` | Environment variables, models, paths, category mapping and rules-scope names. No heavy dependencies. |
| `api/ejercicios.py` | Exercise library: loading, filtering by age and goal, selection of the n exercises of the main part (opposition arc ending in even matchups), relevance threshold and exercise context for the prompt. |
| `api/contexto.py` | Retrieval (RAG): queries the ChromaDB collections, context budget per collection and rules scopes. |
| `api/sesion.py` | Selects a goal when omitted, chooses cards, drafts missing content and assembles blocks. |
| `api/plan_sesion.py` | Allocates practice time by age and duration, including breaks and setup. |
| `api/cliente_modelo.py` | Shared local model calls and error handling. |
| `api/vigencia_reglamento.py` | Document status and validity dates for rules retrieval. |
| `api/bloques.py` | Session blocks composed by code: the full curated card (description and key points from `exercises.json`), variant from the card's progression (if present) and splitting of the model's answer. |
| `api/lineas_rojas.py` | Lexical guard of age "red lines" for any model-generated text, and the equivalent instruction for the prompt. |
| `api/diagramas.py` | JSON coordinates of the diagrams (JSON Schema + semantic validator + retry). |
| `api/ejercicio_unico.py` | Mode 2: single exercise and reprompt (correction requested by the coach). |
| `api/reglamento.py` | Mode 3: rules questions and technical fundamentals, by scope. |
| `api/prompts.py` | System prompts shared by inference and training. |
| `api/diagram_renderer.py` | Turns a diagram's JSON into SVG deterministically. When drawing, it separates overlapping markers without changing the JSON. |
| `api/posiciones.py` | Single dictionary of named positions (`codo_derecho`, `poste_bajo_izquierdo`...) and reading of any diagram point (`x`/`y` or name). |
| `api/solapes.py` | Minimal, deterministic separation of markers closer than 8 units. Used by the renderer and the validator. |
| `api/plantillas.py` | Warm-up and cool-down diagram templates (rondo, four corners, cone zigzag...) generated without a model. |
| `tools/` | Collection indexing, regression harness and editable export/import of the library. |
| `experimental/` | Fine-tuning, export and model evaluation. Not part of the current flow (see `experimental/README.md`). |

### Session contract and availability

`POST /generar` accepts `{}`. Defaults are U16, 90 minutes and no player cap. Use
`duracion` from 30 to 180 and optional `max_jugadores` from 2 to 40. An omitted,
empty or whitespace-only `objetivo` selects an automatic goal. The response exposes
`objetivo_automatico`, `objetivo_resumen` and any `avisos`.

The request accepts an optional unsigned 32-bit `semilla` for repeatable library selection.
The response includes the seed, ordered `bloques`, and the legacy Markdown in `sesion`.
Each block carries its stable `bloque` key, type, minutes, display text and optional card ID.
Variants have independent keys (for example `2.1` and `2.2`). Multiple phases share a key.
The editor replaces only the selected block. The PDF associates drawings by key and keeps
a compatibility path for older sessions.

When all parts can be composed from reviewed cards and their technical goals, the session
skips both document retrieval and model drafting. In this case `redaccion_modelo` and
`teoria_usada` are false. Diagram generation and long-goal summarization can still call Ollama.
A busy GPU returns 503 with Retry-After. A model transport failure returns 503 and malformed
output returns 502. A protected `GET /interno/listo` checks the library and index format.

Development uses an explicit Compose overlay. Production images contain the application
code and start without auto-reload. See [deployment security](../SECURITY.md) and the
[card migration](administracion-fichas.md) before upgrading.

## Selecting library cards

The planner filters the library for the group and considers the goal, space and
opposition. For an automatic goal, `_plan_automatico` shuffles age-specific options
using the seed. It ranks candidates by uncovered topics first, then missing cards
(including the warm-up). The first complete match wins. To reproduce selection,
keep the library, planner version, inputs and seed fixed. Model output may vary.

`cobertura_min` reports supported topic minutes from selected cards. Generated proposals
need separate review. Use the [offline planning evaluation](../README.md#regression-tests)
to compare coverage across seeds and inspect the resulting sessions on court.

## Retrieval and rules

`tools/indexar_colecciones.py` builds `teoria_md` from private coaching notes and
`reglamento_md` from the distributed rule summaries and their dated manifest.
The [indexing guide](actualizar_reglamento.md) covers publication and rollback.
Session context can also query optional `teoria` and `planificacion` collections.

Rules requests retrieve regional and general summaries separately. Missing current
regional evidence triggers a warning. Simple timeout allocation questions use the
reviewed FIBA section and distinguish halves from quarters. Keep its document and
section identifiers aligned with `api/reglamento.py` when editing the summaries.
