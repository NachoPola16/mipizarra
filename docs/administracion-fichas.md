# Exercise administration (the "Fichas" tab)

A tab only for the administrator account (the user name set in `JUGADAS_ADMIN` in `.env`; empty means nobody is administrator; the same one as the play
library button). It lives at `/fichas/` and the tab is shown in the header only to that account. It lets
you review exercises one by one and change **any field, diagram included**, without touching git or
redeploying.

## What you can do

- List with search (name, id, text), filters by age and category and "only modified"; Previous / Next.
- All fields of the [schema](esquema-ejercicios.md): name, category, subcategory, space, ages, duration,
  intensity, cognitive load, minimum players, goals, description, key points, material, cue, mistakes,
  what to observe and progression.
- Diagram: no diagram (the AI draws one when generating), free play, one or several (with titles). The
  preview is drawn by the server (the same one that sessions will show); you drag players, cones and
  movement targets on it, and there are tables for players/cones/ball/movements plus an advanced JSON view.
- **Undo / redo** while editing (buttons or Ctrl+Z / Ctrl+Y, as in the plays): each step is a snapshot of
  the whole form (fields and diagram); consecutive typing or dragging counts as one step. It resets when
  you open another exercise or save.
- Save (button or Ctrl+S), discard changes and "Go back to the previous saved version" (needs two clicks).
- **English tab** (`i18n.en`): the same fields as the Spanish card, with the Spanish text shown above each one for
  reference and a counter for the lists (they must have the same number of items as in Spanish; the API checks it).
  If you change the Spanish text in the same session, the English tab warns you to re-check it. The diagram and the
  numbers are shared between languages.
  **Stale English across sessions:** the English block keeps `i18n.en.es_hash`, a fingerprint of the Spanish text it was
  reviewed against (set by the API, never trusted from the browser). When the Spanish changes and the English does not,
  the card is flagged "● inglés desfasado" in the list (there is a filter for it) and the English tab shows a banner with a
  button "El inglés está al día" that stamps the current Spanish and is saved with the card. Saving a change to the English
  also stamps it. A vocabulary replacement in Spanish keeps an up-to-date card up to date. Cards without a stamp are never
  flagged; `python tools/marcar_ingles_al_dia.py [--aplicar]` reports or stamps them. The stamp is never sent to the public
  `/ejercicios?lang=en`.
- **Automatic warnings** under the form (the same checks as `tools/revisar_diagramas.py`, in `api/revision_mecanica.py`):
  ball holder, players quoted in the text that are not in the diagram, defenders contradicting the text, players out of
  the court, repeated move numbers. They are hints and never block saving. They refresh while you edit.
- **Find and replace** (the panel above the list): for vocabulary changes across the whole library, in Spanish,
  English or both, optionally whole word and case sensitive. First "Ver cambios" shows every change (field, before →
  after) without touching anything; then "Aplicar a las marcadas" changes only the cards you left ticked (second click to
  confirm). It makes ONE copy of the whole file and one previous version per card, so each card can still be undone
  with "Go back to the previous saved version". Cards that would end up invalid are skipped and listed. It never touches
  numbers, ids or diagrams. Without case sensitivity the capital initial is kept («Reversa» → «Reverso»).

## Where changes are stored

By default, changes go into the server's `data/exercises.json` (the file is mounted writable in the API container).
They take effect immediately for generating sessions. Key order is preserved so `git diff` stays clean.

A **temporary** safety net (`api/fichas_edicion.py`) in case something goes wrong; once it is clearly not
needed it can be switched off with API environment variables (`FICHAS_COPIAS_MAX=0` and
`FICHAS_HISTORIAL_MAX=0`):

- Before every save: a copy of the whole `exercises.json` in `data/cambios/copias/` (the last
  `FICHAS_COPIAS_MAX` are kept, 20 by default).
- The previous version of the exercise goes to `data/cambios/ficha_historial.json` (up to
  `FICHAS_HISTORIAL_MAX`, 10 per exercise); "Go back to the previous saved version" reads from there.
  Without history (0) that button stops working.
- `tools/backup_data.py` includes `exercises.json` and the history, because the server's file can now be
  **ahead of git**.

### Opt in to transactional storage

SQLite keeps the cards and their edit history in one transaction. The catalogue still feeds the editor,
session selection and `/ejercicios`. A stale save, undo or batch preview returns HTTP 409. Refresh
the card or generate a new preview before applying edits again.

Start from the live private catalogue and its history, including any edits ahead of Git. Pause editing
while taking the backup and importing. Run this from the installation directory, first on a restored
copy and then during the planned migration.

```bash
python tools/fichas_sqlite.py importar --db data/cambios/fichas.sqlite3 \
  --biblioteca data/exercises.json --historial data/cambios/ficha_historial.json
python tools/fichas_sqlite.py exportar --db data/cambios/fichas.sqlite3 \
  --destino /path/to/private/new-export
```

Omit `--historial` when the installation has no history file. Import requires a new database path
and preserves the order, diagrams, translations and history. Compare the exported JSON with the
live inputs before setting `FICHAS_DB=/app/data/cambios/fichas.sqlite3` and recreating the API.
The backup script includes this SQLite file using SQLite's snapshot API. Keep using the documented
path so the backup can find it.

With SQLite active, Git and the JSON editing tools work with exports. They do not update the live
catalogue. For a batch edit, export the latest catalogue, review and validate the changes in isolation,
then repeat the migration into a new database using the accompanying history. Pause edits during the
export and cutover. Stop the API before moving the validated database into the canonical backup path
`data/cambios/fichas.sqlite3`, and retain the previous database until the new one is verified. For a rollback to
JSON, export the latest SQLite snapshot while edits are paused, replace both JSON files from that
export, clear `FICHAS_DB` and recreate the API so it mounts the current JSON file. Never publish the
database, exports or edit history in the public repository.

### Bringing JSON edits into git (important when deploying)

Before deploying, back up live data and check `bash tools/gitd status --short -- data/exercises.json`
on the server. Copy any changed file to a separate private location, compare cards by ID,
merge reviewed edits and commit only the intended paths in the private repository.
Follow the [library deployment procedure](datos-privados.md#the-server) to reconcile both copies.

`bash tools/desplegar.sh` checks the tracked exercise JSON against the server's private
checkout. It cannot verify that commits reached the private remote. It fast-forwards
the public checkout, builds both app images, checks the candidate library and index,
recreates the API and frontend and probes both services. When using SQLite, also
back up and reconcile the active database according to the migration steps above.

## Validation

Before saving, the API runs the exercise through `validar_ficha` (schema, age red lines, repeated names and
ids, duration/intensity limits…) and each diagram through diagram validation, which also repairs what is
deterministic (separating overlapping players, deducing `a_pos`): what is saved is what is drawn. If
anything fails nothing is saved and the response (422) carries the list of `problemas`. Saving without
changes writes nothing.

## API (internal secret only)

| Route | Purpose |
|---|---|
| `GET /admin/fichas` | All exercises, revision hashes and IDs with a previous version (`modificadas`) |
| `PUT /admin/fichas/{id}` | `{ficha, revision}` saves the exercise. It returns 422 with `problemas` if invalid |
| `DELETE /admin/fichas/{id}?revision=…` | Goes back to the previous version (404 if there is none) |
| `POST /admin/reemplazar` | Previews changes with revisions. Applying sends `revisiones` for exactly the selected IDs |
| `POST /admin/diagrama/vista` | `{diagrama}` → `{svg, diagrama}` or 422 with `problemas` |

The API has no users: the web app checks the permission (`frontend/pizarra/fichas_admin.py`: 404 on the page
and 403 on the data for other accounts; CSRF required when saving) and the API only accepts calls with
`X-Internal-Secret`.

## Batch diagrams (`tools/diagramas_lote.py`)

To draw or review several diagrams at once without going through the web: `listar ej_XXX ...` prints the
exercises, `comprobar PATCH.json` validates a `{id: {"diagrama": ...}}` patch, `hoja PATCH.json SHEET.html`
generates a contact sheet and `aplicar PATCH.json` writes it to `data/exercises.json` (with LF, leaving the
rest untouched). An exercise does not carry both `diagrama` and `diagramas`; with `diagramas`, each one has
a `titulo`.
