# tests/test_backup_data.py
"""tools/backup_data.py: copia coherente de la base de cuentas, con rotación y permisos 600."""
import datetime
import importlib.util
import sqlite3
import tarfile

import pytest

from conftest import RAIZ

_spec = importlib.util.spec_from_file_location("backup_data", RAIZ / "tools" / "backup_data.py")
backup = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(backup)


def _datos(tmp_path):
    (tmp_path / "frontend").mkdir(parents=True)
    con = sqlite3.connect(tmp_path / "frontend" / "db.sqlite3")
    con.execute("CREATE TABLE cuentas (n TEXT)")
    con.execute("INSERT INTO cuentas VALUES ('nacho')")
    con.execute("CREATE TABLE jugadas (cuenta TEXT, titulo TEXT)")
    con.execute("INSERT INTO jugadas VALUES ('nacho', 'prueba')")
    con.commit()
    con.close()
    (tmp_path / "frontend" / "secret_key.txt").write_text("fixture", encoding="utf-8")
    (tmp_path / "cambios").mkdir()
    (tmp_path / "cambios" / "ficha_historial.json").write_text("{}", encoding="utf-8")
    (tmp_path / "exercises.json").write_text("[]", encoding="utf-8")
    (tmp_path / "sessions").mkdir()
    (tmp_path / "sessions" / "sesion_20261001_101010.json").write_text("{}", encoding="utf-8")
    return tmp_path


def test_restore_in_an_empty_directory(tmp_path):
    datos = _datos(tmp_path / "datos")
    salida = backup.hacer_copia(datos, tmp_path / "copias", conservar=3)
    restaurado = tmp_path / "restaurado"
    with tarfile.open(salida) as tar:
        for entrada in tar:
            if entrada.isfile():
                destino = restaurado / entrada.name
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_bytes(tar.extractfile(entrada).read())
    con = sqlite3.connect(restaurado / "frontend" / "db.sqlite3")
    fila = con.execute("SELECT n FROM cuentas").fetchone()
    jugada = con.execute("SELECT cuenta, titulo FROM jugadas").fetchone()
    con.close()
    assert fila == ("nacho",)
    assert jugada == ("nacho", "prueba")
    for entrada in ("frontend/secret_key.txt", "cambios/ficha_historial.json", "exercises.json",
                    "sessions/sesion_20261001_101010.json"):
        assert (restaurado / entrada).read_bytes() == (datos / entrada).read_bytes()


def test_solo_se_conservan_las_ultimas(tmp_path):
    datos = _datos(tmp_path / "datos")
    for dia in range(1, 6):
        backup.hacer_copia(datos, tmp_path / "copias", conservar=3, ahora=datetime.datetime(2026, 10, dia, 3, 10))
    nombres = sorted(p.name for p in (tmp_path / "copias").iterdir())
    assert [n[15:23] for n in nombres] == ["20261003", "20261004", "20261005"]


def test_invalid_backup_preserves_previous_copy(tmp_path):
    datos = _datos(tmp_path / "datos")
    destino = tmp_path / "copias"
    anterior = backup.hacer_copia(datos, destino, conservar=1, ahora=datetime.datetime(2026, 10, 1))
    (datos / "exercises.json").write_text("[", encoding="utf-8")

    with pytest.raises(ValueError):
        backup.hacer_copia(datos, destino, conservar=1, ahora=datetime.datetime(2026, 10, 2))
    assert list(destino.iterdir()) == [anterior]
    backup.comprobar_archivo(anterior)


def test_second_backup_in_same_second_cannot_replace_first(tmp_path):
    datos = _datos(tmp_path / "datos")
    destino = tmp_path / "copias"
    ahora = datetime.datetime(2026, 10, 1)
    anterior = backup.hacer_copia(datos, destino, conservar=1, ahora=ahora)
    original = anterior.read_bytes()
    (datos / "exercises.json").write_text("[{}]", encoding="utf-8")

    with pytest.raises(FileExistsError):
        backup.hacer_copia(datos, destino, conservar=1, ahora=ahora)
    assert list(destino.iterdir()) == [anterior]
    assert anterior.read_bytes() == original


def test_truncated_gzip_is_rejected(tmp_path):
    datos = _datos(tmp_path / "datos")
    salida = backup.hacer_copia(datos, tmp_path / "copias", conservar=1)
    salida.write_bytes(salida.read_bytes()[:-4])

    with pytest.raises(EOFError):
        backup.comprobar_archivo(salida)
