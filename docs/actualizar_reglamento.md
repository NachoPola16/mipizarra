# How to update the rules

The API retrieves original Markdown summaries from `reglamento_md`. Official PDFs are
reference material for human reviewers. Compose keeps them outside the API container.
Dropping a PDF into a local folder has no effect on answers.

## First upgrade to a versioned index

Add each rules document to `data/reglamento/indice.json` with its relative path, authority,
status and effective dates. Use `historico` for past seasons and `provisional` for drafts.
Only `definitivo` and `referencia` records within their date range are retrieved.
Without current local evidence the answer must explicitly distinguish general rules.

The previous index lacks these fields. Before replacing the API, build the candidate image
and run the indexer in a one-off container with the new code and the intended private volumes.
Keep the existing service and a verified backup available during the upgrade.

```bash
docker compose build api
docker compose run --rm --no-deps api python /app/tools/indexar_colecciones.py
docker compose run --rm --no-deps api python -c 'from main import disponibilidad; disponibilidad()'
```

The deployment check fails closed until the catalogue and new index are readable. Returning
to a legacy index also requires the previous API image. Reverting the pointer alone cannot
add missing validity metadata.

## Scopes: general or an autonomous community

The rules mode has a **scope** selector:

- **General** (`data/reglamento/general/`): FIBA and Spanish federation rules. Always used.
- **An autonomous community** (`data/reglamento/<community>/`, e.g. `aragon`): its regulations
  (school competitions, competition rules…). When chosen, the AI answers with that community's rules
  **and completes them with the general ones**. Where both differ, the community's prevail.

The selector is built automatically from the folders: **adding a community means creating its folder**
with at least one `.md`. The displayed name comes from `NOMBRES_AMBITO` in `api/config.py` (e.g.
`"aragon": "Aragón"`); if missing, it is derived from the folder name.

### Adding an autonomous community

1. Create `data/reglamento/<community>/` (lowercase, no accents or spaces: `castilla_y_leon`).
2. Write one or more `.md` files in it with its rules, in your own words. Always state in the text which
   season it covers and remind readers that rules are updated every year.
3. Add the document to `data/reglamento/indice.json` and optionally add a display name to `NOMBRES_AMBITO`.
4. Reindex and restart. Check the selector and test a question against the new scope.

## Steps when a new version of the rules comes out

1. Check the official document, applicable competition, age group and effective dates.
2. Update the original summary under `data/reglamento/<scope>/`. Keep the FIBA timeout
   section and other identifiers used by `api/reglamento.py` in sync with the code.
3. Update the manifest. Retire superseded documents and check the new status and dates.
4. Review the answer guards and prompts for any obsolete wording.
5. **Reindex:** run `docker exec mipizarra-api python /app/tools/indexar_colecciones.py`.
   The command builds and validates both collections in a new directory inside the Chroma volume.
   Restart the API after successful publication. The running process continues using the generation
   it opened at startup. To roll back, run the same command with `--rollback`, then restart the API.
   Use the embedding model recorded for the published generation. A fresh sample installation
   without private theory documents can use `--permitir-teoria-vacia`.
6. **Protect the change with a test:** add a question to `CASOS_REGLAMENTO` in `tools/regresion.py` (with
   `"ambito"` if it belongs to a community) and adjust the counts in `tests/test_regresion_arnes.py`.

## What to keep and what not

- Keep only your own summaries in the repository. Do not copy literal paragraphs from the official rulebook.
- The PDFs are local: if you do not have them, the AI keeps working with the `.md` files.
- Always state the effective date in the text, so the model can tell the current rule from the previous one.
