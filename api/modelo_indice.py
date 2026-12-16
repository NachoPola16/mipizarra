# api/modelo_indice.py
"""Marca del modelo de embeddings con el que se indexó la base de ChromaDB.

Consultar con un modelo distinto del que indexó da vectores incomparables: la búsqueda devuelve
fragmentos sin relación y no lanza ningún error. El indexador escribe aquí el modelo y la API
comprueba al arrancar que coincide. No tiene dependencias: lo usan la API y las herramientas."""
import json
import os
import re
import tempfile
from pathlib import Path

NOMBRE_MARCA = "modelo_embeddings.txt"
NOMBRE_ESTADO = "generaciones.json"
CARPETA_GENERACIONES = "generaciones"
LEGADO = "legacy"
_GENERACION = re.compile(r"[0-9a-f]{32}")


def _ruta_generacion(raiz: Path, nombre: str) -> Path:
    if nombre == LEGADO:
        return raiz
    if not isinstance(nombre, str) or not _GENERACION.fullmatch(nombre):
        raise ValueError("Identificador de generación inválido")
    ruta = raiz / CARPETA_GENERACIONES / nombre
    if not (ruta / "chroma.sqlite3").is_file() or leer_marca(ruta) is None:
        raise ValueError("La generación del índice está incompleta")
    return ruta


def _leer_estado(raiz: Path) -> tuple[str, str | None]:
    try:
        estado = json.loads((raiz / NOMBRE_ESTADO).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return LEGADO, None
    if not isinstance(estado, dict) or set(estado) != {"activa", "anterior"}:
        raise ValueError("El estado del índice no es válido")
    if not isinstance(estado["activa"], str) or (
        estado["anterior"] is not None and not isinstance(estado["anterior"], str)
    ):
        raise ValueError("El estado del índice no es válido")
    return estado["activa"], estado["anterior"]


def ruta_activa(ruta_db) -> Path:
    raiz = Path(ruta_db)
    activa, _ = _leer_estado(raiz)
    return _ruta_generacion(raiz, activa)


def _escribir_estado(raiz: Path, activa: str, anterior: str | None) -> None:
    # Keep both pointers in one atomic replacement on the mounted filesystem.
    fd, nombre = tempfile.mkstemp(prefix=".generaciones-", dir=raiz)
    temporal = Path(nombre)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as archivo:
            json.dump({"activa": activa, "anterior": anterior}, archivo)
            archivo.flush()
            os.fsync(archivo.fileno())
        os.replace(temporal, raiz / NOMBRE_ESTADO)
    finally:
        temporal.unlink(missing_ok=True)


def publicar_generacion(ruta_db, generacion: str) -> None:
    raiz = Path(ruta_db)
    _ruta_generacion(raiz, generacion)
    activa, _ = _leer_estado(raiz)
    if activa == LEGADO and not (raiz / "chroma.sqlite3").is_file():
        activa = None
    if activa != generacion:
        _escribir_estado(raiz, generacion, activa)


def restaurar_generacion(ruta_db) -> Path:
    raiz = Path(ruta_db)
    activa, anterior = _leer_estado(raiz)
    if anterior is None:
        raise ValueError("No hay una generación anterior")
    ruta = _ruta_generacion(raiz, anterior)
    if not (ruta / "chroma.sqlite3").is_file():
        raise ValueError("No se encuentra la base anterior")
    _escribir_estado(raiz, anterior, activa)
    return ruta


def escribir_marca(ruta_db, modelo: str) -> None:
    carpeta = Path(ruta_db)
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / NOMBRE_MARCA).write_text(modelo + "\n", encoding="utf-8")


def leer_marca(ruta_db) -> str | None:
    try:
        return (Path(ruta_db) / NOMBRE_MARCA).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def desajuste(ruta_db, modelo: str) -> str | None:
    """Texto de aviso si la base no se indexó con `modelo` (o no se sabe), None si todo coincide."""
    marca = leer_marca(ruta_db)
    if marca is None:
        return (f"La base {ruta_db} no tiene marca del modelo de embeddings: no se sabe con cuál se indexó. "
                f"Si no fue '{modelo}', la búsqueda no funcionará; reindexa con tools/indexar_colecciones.py.")
    if marca != modelo:
        return (f"La base {ruta_db} se indexó con '{marca}' pero la API consulta con '{modelo}': la búsqueda "
                f"devolverá resultados sin sentido. Reindexa con tools/indexar_colecciones.py.")
    return None
