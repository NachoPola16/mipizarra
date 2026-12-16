#!/usr/bin/env bash
# Update the code, rebuild both app images and check the services in CT102.
# Push the authorized commits before running: the server pulls with --ff-only.
set -euo pipefail
SSH="${MIPIZARRA_SSH:-proxmox}"
CT="${MIPIZARRA_CT:-102}"
DIR="${MIPIZARRA_DIR:-/root/docker/mipizarra}"

if [[ ! $CT =~ ^[0-9]+$ ]]; then
    echo "MIPIZARRA_CT debe ser numérico." >&2
    exit 1
fi

{
    printf 'DIR=%q\n' "$DIR"
    cat <<'SCRIPT'
set -euo pipefail
cd -- "$DIR"

if ! git --git-dir=.git-datos --work-tree=. ls-files --error-unmatch data/exercises.json >/dev/null ||
   ! estado=$(git --git-dir=.git-datos --work-tree=. status --porcelain -- data/exercises.json); then
    echo "No se pudo verificar el estado del catálogo privado. Despliegue cancelado." >&2
    exit 1
fi
if [[ -n $estado ]]; then
    echo "Hay cambios en las fichas del servidor. Tráelos primero siguiendo docs/administracion-fichas.md." >&2
    exit 1
fi

docker compose config --quiet </dev/null
git pull --ff-only </dev/null
docker compose config --quiet </dev/null
docker compose build api frontend </dev/null
docker compose run --rm --no-deps -T api python -c 'from main import disponibilidad; disponibilidad()' </dev/null
docker compose up -d --wait --wait-timeout 60 ollama </dev/null
docker compose up -d --no-deps --force-recreate --wait --wait-timeout 60 api frontend </dev/null

comprobar_servicio() {
    local servicio=$1 codigo=$2 intento
    for ((intento=0; intento<30; intento++)); do
        if docker compose exec -T "$servicio" python -c "$codigo" </dev/null >/dev/null 2>&1; then
            return 0
        fi
        sleep 2
    done
    echo "El servicio $servicio no responde tras el despliegue. Consulta docker compose logs $servicio." >&2
    return 1
}

comprobar_servicio api 'import os, urllib.request; urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8090/interno/listo", headers={"X-Internal-Secret": os.environ["INTERNAL_SECRET"]}), timeout=3).close()'
comprobar_servicio frontend 'import os, urllib.request; hosts = os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(); host = next((h.lstrip(".") for h in hosts if h != "*"), "127.0.0.1"); urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8000/sw.js", headers={"Host": host}), timeout=2).close()'
docker compose ps </dev/null
git log --oneline -1 </dev/null
SCRIPT
} | ssh -- "$SSH" "pct exec $CT -- bash -s"
