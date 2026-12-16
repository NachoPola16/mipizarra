# Security and deployment

MiPizarra is designed for personal use on a private network. If you expose it to the Internet,
this defense-in-depth setup is recommended.

## Authentication architecture

```
Internet ──HTTPS──▶ Reverse proxy ──HTTP──▶ frontend ──HTTP + X-Internal-Secret──▶ api
```

- Django handles accounts and protects coaching tools. Access to shared card editing requires
  administrator privileges. Sign-in and public information pages remain accessible.
- Terminate HTTPS at the reverse proxy. Optional proxy authentication adds a second access check.
  Keep the development overlay on a trusted local machine.
- **`X-Internal-Secret`**: the API rejects any request without this header with `401`, so nobody
  can use it by bypassing the frontend (e.g. by hitting the API port directly from the local network).
- **Rate limiting** per endpoint in the API.

## Internal access

Set a random, private `MIPIZARRA_INTERNAL_SECRET` in the local environment before starting Compose.
Both containers require the same value. Only the API health check at `/` is anonymous.
Django supplies the header internally. Never configure a public proxy to inject it.
Route HTTPS to Django alone and restrict allowed hosts and trusted proxy headers.
Set secure cookies behind HTTPS and keep debug mode disabled. Set `DJANGO_TRUSTED_PROXIES`
to a space-separated list of exact peer IPs only if the proxy overwrites both
`X-Forwarded-Proto` and `CF-Connecting-IP` with verified values. Leave it empty for direct access.
Login and PDF quotas use the shared SQLite database and require the Django migrations.

The default Compose file publishes Django on `BIND_IP` and Ollama on loopback.
FastAPI is accessible on the Compose network only. To debug on the host, use
`docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d`.
This explicitly enables API reload and opens port 8090 on loopback only.
Keep the secret out of URLs, logs and client code. Rotate it by replacing its value in the
private environment and recreating both services.

The private play library is excluded from Docker builds. Its host directory is mounted
read-only at `/private` in Django, outside the static tree.

## Hardening and other controls

- **Per-account API limits:** the frontend sends `X-Usuario` (the account id) and the API counts the
  `slowapi` limits by it; the header is only trusted when `INTERNAL_SECRET` is active
  (`_clave_de_limite` in `api/main.py`).
- **CSP:** `script-src 'self'` (no `'unsafe-inline'`): no template carries inline JS (a test checks it).
- **Containers:** `api` and `frontend` run with `cap_drop: [ALL]` and `no-new-privileges`;
  `data/frontend` is mode 700 and `db.sqlite3` mode 600 (it holds the hashed passwords).
- **Admin routes:** `/admin/fichas` and `/admin/diagrama/vista` of the API are behind the same
  internal secret; the administrator permission is checked by the web app. See
  [Exercise administration](docs/administracion-fichas.md).
- **Backups:** `tools/backup_data.py` (accounts database, `exercises.json` as edited from the web,
  its history, sessions) with rotation; you need to schedule it (cron) and ship it off the server.
- **Dependencies:** check with `pip-audit` (`pipx run pip-audit -r <requirements>`) when rebuilding the images.

## Reporting a vulnerability

Please do not open a public issue for security problems. Use GitHub's private vulnerability
reporting ("Security" tab → "Report a vulnerability") on this repository.
