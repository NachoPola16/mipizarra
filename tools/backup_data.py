#!/usr/bin/env python3
"""Copia de seguridad de lo que NO está en git: la base de las cuentas (data/frontend/db.sqlite3: cuentas, jugadas
guardadas y cambios de la biblioteca del botón de administrador), las fichas editadas desde la web (data/exercises.json
y su historial), la clave secreta si vive en el volumen y las
sesiones guardadas. Solo biblioteca estándar; se puede ejecutar con la web en marcha (la base se copia con la API de
copias de SQLite, que es coherente aunque alguien esté escribiendo).

Genera `mipizarra-data-AAAAMMDD-HHMMSS.tar.gz` con permisos 600. El destino debe admitir enlaces duros,
que permiten publicar la copia validada conservando cualquier archivo del mismo nombre. Tras publicarla
se retienen las últimas `--conservar` copias.

Uso (en el servidor, desde la carpeta del proyecto):
  python3 tools/backup_data.py --destino /root/backups/mipizarra
  python3 tools/backup_data.py --datos ./data --destino /mnt/copias --conservar 30
Cron diario a las 03:10:
  10 3 * * * cd /root/docker/mipizarra && python3 tools/backup_data.py --destino /root/backups/mipizarra >> /var/log/mipizarra-backup.log 2>&1
Ensaya la restauración extrayendo una copia de confianza en un directorio vacío con permisos restringidos.
En producción, para la API y el frontend antes de restaurar los archivos en sus ubicaciones relativas a
`data/`. Aparta la base anterior y sus archivos journal, WAL y SHM antes de instalar la base restaurada.
Recrea los servicios para volver a abrir los montajes. Conserva la configuración externa por separado.
Para una copia conjuntamente coherente de fichas e historial, pausa sus ediciones durante la captura.
"""
import argparse
import contextlib
import datetime
import gzip
import json
import os
import sqlite3
import sys
import tarfile
import tempfile
from pathlib import Path

PREFIJO = "mipizarra-data-"


def copiar_base(origen: Path, destino: Path) -> None:
    """Copia coherente de una base SQLite en uso (no basta con copiar el fichero)."""
    with contextlib.closing(sqlite3.connect(f"{origen.resolve().as_uri()}?mode=ro", uri=True)) as src, \
            contextlib.closing(sqlite3.connect(destino)) as dst:
        src.backup(dst)
        if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError(f"La copia de {origen.name} no pasa integrity_check")


def comprobar_archivo(archivo: Path) -> None:
    """Verify tar entries, JSON syntax and the gzip checksum before publication."""
    with gzip.open(archivo, "rb") as comprimido:
        with tarfile.open(fileobj=comprimido, mode="r:") as tar:
            for entrada in tar:
                if entrada.isdir():
                    continue
                if not entrada.isfile():
                    raise ValueError(f"Entrada no regular en la copia: {entrada.name}")
                if entrada.name.endswith(".json"):
                    with tar.extractfile(entrada) as contenido:
                        json.load(contenido)
            if not tar.getmember("frontend/db.sqlite3").isfile():
                raise ValueError("La copia no contiene la base de datos de cuentas")
        # Tar parsing stops at its end marker. Read through the gzip trailer to verify its CRC.
        while comprimido.read(1024 * 1024):
            pass


def hacer_copia(datos: Path, destino: Path, conservar: int, ahora: datetime.datetime | None = None) -> Path:
    base = datos / "frontend" / "db.sqlite3"
    if not base.is_file():
        raise SystemExit(f"No encuentro la base de datos: {base}")
    ahora = ahora or datetime.datetime.now()
    destino.mkdir(parents=True, exist_ok=True)
    salida = destino / f"{PREFIJO}{ahora:%Y%m%d-%H%M%S}.tar.gz"
    with tempfile.TemporaryDirectory(prefix=".mipizarra-backup-", dir=destino) as tmp:
        copia = Path(tmp) / "db.sqlite3"
        archivo = Path(tmp) / "backup.tar.gz"
        copiar_base(base, copia)
        nombre_catalogo = "cambios/fichas.sqlite3"
        origen_catalogo = datos / nombre_catalogo
        copia_catalogo = Path(tmp) / "fichas.sqlite3"
        if origen_catalogo.is_file():
            copiar_base(origen_catalogo, copia_catalogo)
        fd = os.open(archivo, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            with tarfile.open(fileobj=f, mode="w:gz") as tar:
                tar.add(copia, arcname="frontend/db.sqlite3")
                if copia_catalogo.is_file():
                    tar.add(copia_catalogo, arcname=nombre_catalogo)
                for nombre in ("frontend/secret_key.txt", "exercises.json", "cambios/ficha_historial.json"):
                    if (datos / nombre).is_file():
                        tar.add(datos / nombre, arcname=nombre)
                sesiones = datos / "sessions"
                if sesiones.is_dir():
                    tar.add(sesiones, arcname="sessions")
            f.flush()
            os.fsync(f.fileno())
        comprobar_archivo(archivo)
        os.link(archivo, salida)
    antiguas = sorted(destino.glob(f"{PREFIJO}*.tar.gz"))[:-conservar] if conservar > 0 else []
    for vieja in antiguas:
        vieja.unlink()
    return salida


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--datos", type=Path, default=Path(__file__).resolve().parent.parent / "data")
    ap.add_argument("--destino", type=Path, required=True)
    ap.add_argument("--conservar", type=int, default=14, help="cuántas copias se guardan (por defecto 14)")
    a = ap.parse_args()
    salida = hacer_copia(a.datos, a.destino, a.conservar)
    print(f"{datetime.datetime.now():%F %T} copia creada: {salida} ({salida.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
