# Public code, private library

The code in this repository is open source under the [AGPL-3.0](../LICENSE). The **training library is not
part of it** and is not covered by that license:

| Path (git-ignored here) | Content |
|---|---|
| `data/exercises.json` | The curated exercise library (cards with diagrams) |
| `data/teoria/*.md` | The theory documents indexed by the RAG |
| `frontend/pizarra/static/pizarra/data/jugadas.json` | The play library |

What the repository does ship: `data/muestra_ejercicios.json` (5 sample cards), `data/reglamento/` (our own
summaries of the rules) and `data/teoria/.gitkeep`.

**Why.** The code is generic; the library is the part that took the work and the part that could be copied
into a competing service. It also contains material adapted from third-party sources that should not be
redistributed. Running MiPizarra against your own library is the intended way to use the open code: write
your own cards following [the exercise schema](esquema-ejercicios.md).

## Running without the library

Follow the [quick start](../README.md#quick-start) to copy the sample into the path mounted
by Compose before creating containers. A missing `jugadas.json` gives an empty play library.
With no theory documents, pass `--permitir-teoria-vacia` when creating the sample index.
Tests that require private cards skip automatically.

## Maintainer setup

Review all paths in the private repository before checkout. Use a second Git directory over the same working tree. Start with a fresh checkout,
before creating any sample data. If library files already exist, back them up separately
and reconcile them before writing anything into the shared tree.

```bash
git clone --bare <private-url> .git-datos
git --git-dir=.git-datos config core.bare false
git --git-dir=.git-datos config core.worktree "$(pwd)"
git --git-dir=.git-datos config status.showUntrackedFiles no
bash tools/gitd read-tree HEAD
bash tools/gitd checkout-index --all
```

`.git-datos/` is ignored by the public repository. Review `bash tools/gitd status` and stage
explicit paths with `bash tools/gitd add -- <path>`. Check `bash tools/gitd diff --cached --stat`
before committing. Keep private notes, backups and exports out of the public tree.

### The server

The server can receive a private Git bundle without keeping remote credentials.
Treat the bundle as confidential because it contains history. Transfer it over a
protected channel and store it outside the web root and build contexts.

```bash
# Maintainer machine, after committing the reviewed library
bash tools/gitd bundle create /secure/path/datos.bundle main

# Server, with an existing private checkout and a verified backup
bash tools/gitd bundle verify /secure/path/datos.bundle
bash tools/gitd fetch /secure/path/datos.bundle main:refs/remotes/bundle/main
bash tools/gitd status --short
bash tools/gitd diff --stat HEAD bundle/main
```

Pause edits and reconcile any local changes before updating. Check both the public and
private working trees, including files copied during a manual deployment. Preserve new
[web edits](administracion-fichas.md) and review all incoming paths. From a clean checkout
run `bash tools/gitd merge --ff-only bundle/main`. For a code update follow
[the deployment checks](administracion-fichas.md#bringing-json-edits-into-git-important-when-deploying).

- Compose mounts `data/exercises.json` as a file. After replacing it on the host recreate
  the API with `docker compose up -d --no-deps --force-recreate api` so it reads the new file.
  With SQLite enabled, follow the database migration procedure instead.
- Django reads `/private/jugadas.json` from a read-only directory mount. The file stays
  outside the image and collected static assets. Personal boards live in the account database.
- After theory or rules changes, [rebuild the index](actualizar_reglamento.md) and restart
  the API. Check readiness and sign in to verify the updated library.

## History rewrite (2026-10-30)

When the library was taken out of the public repository, the history of `main` was rewritten with
`git filter-repo` to remove those paths (and local agent/design files) from every commit. Consequences:
commit hashes changed, anyone with an old clone must re-clone, and GitHub may keep unreachable old objects
for a while (a repository fork or a cached view could still expose them; if that matters, ask GitHub Support to
run garbage collection). A full pre-rewrite backup exists only on the maintainer's machine.
