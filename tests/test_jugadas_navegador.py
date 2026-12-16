"""Opt-in browser coverage. Requires Node, Playwright and Chromium."""
import os
import shutil
import subprocess
import sys

import pytest

from conftest import RAIZ


@pytest.mark.skipif(os.environ.get("MIPIZARRA_TEST_BROWSER") != "1", reason="Opt-in browser tests")
def test_saque_visible_y_edicion_protegida(tmp_path):
    node = shutil.which("node")
    assert node, "Install Node before enabling browser tests"
    frontend = RAIZ / "frontend"
    html = tmp_path / "jugadas.html"
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "mipizarra_cfg.settings",
        "DJANGO_SECRET_KEY": "play-editor-test",
        "DJANGO_DEBUG": "True",
        "DJANGO_DB_PATH": ":memory:",
        "PYTHONPATH": str(frontend),
        "PYTHONUTF8": "1",
    }
    script = (
        "import django; django.setup(); "
        "from django.template.loader import render_to_string; "
        "print(render_to_string('pizarra/jugadas.html', {'usuario': 'entrenador', 'modo': 'ejercicio'}))"
    )
    page = subprocess.run(
        [sys.executable, "-c", script], env=env, capture_output=True, timeout=30, check=True,
    )
    html.write_bytes(page.stdout)
    test = RAIZ / "tests" / "frontend_play_editor.cjs"
    result = subprocess.run(
        [node, str(test), str(html), str(frontend / "pizarra" / "static")],
        capture_output=True, text=True, encoding="utf-8", timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr
