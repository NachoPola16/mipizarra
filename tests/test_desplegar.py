"""Exercise deployment preflight and ordering with local shell stubs."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import RAIZ


@pytest.fixture
def despliegue(tmp_path):
    bash = shutil.which("bash")
    if os.name == "nt":
        git = shutil.which("git")
        git_bash = Path(git).parent.parent / "bin" / "bash.exe" if git else None
        bash = git_bash if git_bash and git_bash.is_file() else None
    if not bash:
        pytest.skip("Bash is required to exercise the deployment script")

    stubs = tmp_path / "bin"
    stubs.mkdir()
    scripts = {
        "ssh": """if [[ $TEST_PRECHECK == ssh_error ]]; then exit 255; fi
bash -s
""",
        "git": """echo "git $*" >> calls
if [[ $* == *' status '* ]]; then
    case $TEST_PRECHECK in
        status_error) exit 128 ;;
        dirty) echo ' M data/exercises.json' ;;
    esac
fi
""",
        "docker": """echo "docker $*" >> calls
if [[ $* == 'compose config --quiet' && $TEST_PRECHECK == config_error ]]; then exit 1; fi
""",
    }
    for nombre, contenido in scripts.items():
        stub = stubs / nombre
        stub.write_bytes(f"#!/usr/bin/env bash\nset -e\n{contenido}".encode())
        stub.chmod(0o755)

    proyecto = tmp_path / "test project"
    proyecto.mkdir()

    def lanzar(estado):
        resultado = subprocess.run(
            [bash, "-c", 'export PATH="$PWD/bin:$PATH"; exec bash "$1"', "test", str(RAIZ / "tools" / "desplegar.sh")],
            cwd=tmp_path,
            env={**os.environ, "MIPIZARRA_SSH": "deploy-script-test.invalid", "MIPIZARRA_CT": "102",
                 "MIPIZARRA_DIR": proyecto.as_posix(), "TEST_PRECHECK": estado},
            capture_output=True, text=True, timeout=15,
        )
        registro = proyecto / "calls"
        return resultado, registro.read_text().splitlines() if registro.is_file() else []

    return lanzar


@pytest.mark.parametrize("estado", ["ssh_error", "status_error", "dirty", "config_error"])
def test_failure_aborts_before_pull_or_restart(despliegue, estado):
    resultado, acciones = despliegue(estado)
    assert resultado.returncode != 0
    assert not any("pull" in accion or " up " in accion for accion in acciones)
    if estado != "ssh_error":
        assert any(" status " in accion for accion in acciones), resultado.stderr
    if estado == "config_error":
        assert acciones[-1] == "docker compose config --quiet"


def test_clean_checkout_rebuilds_and_checks_both_services(despliegue):
    resultado, acciones = despliegue("clean")
    assert resultado.returncode == 0, resultado.stderr
    assert acciones[2:9] == [
        "docker compose config --quiet",
        "git pull --ff-only",
        "docker compose config --quiet",
        "docker compose build api frontend",
        "docker compose run --rm --no-deps -T api python -c from main import disponibilidad; disponibilidad()",
        "docker compose up -d --wait --wait-timeout 60 ollama",
        "docker compose up -d --no-deps --force-recreate --wait --wait-timeout 60 api frontend",
    ]
    assert acciones[9].startswith("docker compose exec -T api python -c ")
    assert "/interno/listo" in acciones[9]
    assert acciones[10].startswith("docker compose exec -T frontend python -c ")
