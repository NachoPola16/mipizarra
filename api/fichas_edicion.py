# api/fichas_edicion.py
"""Card catalogue and edit history. See docs/administracion-fichas.md for migration."""
from contextlib import closing, contextmanager
import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import threading

CARPETA = os.environ.get("FICHAS_COPIAS_DIR", "/app/data/cambios")
COPIAS_MAX = int(os.environ.get("FICHAS_COPIAS_MAX", "20"))           # 0 = no hacer copias del fichero
HISTORIAL_MAX = int(os.environ.get("FICHAS_HISTORIAL_MAX", "10"))     # 0 = no guardar versiones (sin «volver atrás»)
FICHAS_DB = os.environ.get("FICHAS_DB", "")

# Lo que el administrador puede editar. El id no cambia nunca.
CAMPOS_EDITABLES = (
    "nombre", "categoria", "subcategoria", "espacio", "edades", "duracion_min", "intensidad", "carga_cognitiva",
    "jugadores_minimos", "objetivos", "descripcion", "puntos_clave", "material", "consigna", "errores_frecuentes",
    "que_observar", "progresion", "diagrama", "diagramas", "sin_diagrama", "i18n",
)
CAMPOS_OPCIONALES = ("material", "consigna", "errores_frecuentes", "que_observar", "progresion")
# Un guardado solo sustituye el diagrama de la ficha si trae alguno de estos campos (el editor manda siempre
# `sin_diagrama`).
CAMPOS_DIAGRAMA = ("diagrama", "diagramas", "sin_diagrama")

_cerrojo = threading.Lock()


class ConflictoFicha(Exception):
    """The card changed or the editor did not provide its revision."""


def revision(ficha: dict) -> str:
    texto = json.dumps(ficha, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def _comprobar_revision(ficha: dict, esperada: str | None) -> None:
    if (FICHAS_DB or esperada is not None) and revision(ficha) != esperada:
        raise ConflictoFicha(ficha["id"])


def _leer_json(ruta: str) -> list:
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def leer(ruta: str) -> list:
    if FICHAS_DB:
        return _leer_sqlite()[0]
    with _cerrojo:
        return _leer_json(ruta)


def _abrir_sqlite(ruta: str, mode: str) -> sqlite3.Connection:
    return sqlite3.connect(f"{Path(ruta).resolve().as_uri()}?mode={mode}", uri=True)


def _leer_snapshot(db: sqlite3.Connection) -> tuple[list, dict]:
    fila = db.execute("SELECT fichas, historial FROM catalogo WHERE singleton = 1").fetchone()
    if fila is None:
        raise ValueError("Missing card catalogue")
    return json.loads(fila[0]), json.loads(fila[1])


def _leer_sqlite() -> tuple[list, dict]:
    with closing(_abrir_sqlite(FICHAS_DB, "ro")) as db:
        return _leer_snapshot(db)


def _codificar(lista: list, historial: dict) -> tuple[str, str]:
    return tuple(json.dumps(x, ensure_ascii=False, allow_nan=False) for x in (lista, historial))


def importar_sqlite(ruta: str, lista: list, historial: dict) -> None:
    """Initialise a new catalogue, preserving card order and every history entry."""
    if not isinstance(lista, list) or not lista or not all(isinstance(f, dict) for f in lista):
        raise ValueError("Expected a non-empty JSON list of cards")
    ids = [f.get("id") for f in lista]
    if not all(isinstance(i, str) and i for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("Missing or repeated card identifier")
    if not isinstance(historial, dict):
        raise ValueError("Expected a JSON history object")
    for id_, versiones in historial.items():
        if id_ not in ids or not isinstance(versiones, list) or any(
                not isinstance(v, dict) or not isinstance(v.get("fecha"), str)
                or not isinstance(v.get("ficha"), dict) or v["ficha"].get("id") != id_
                for v in versiones):
            raise ValueError(f"Invalid history for {id_!r}")
    documentos = _codificar(lista, historial)
    os.close(os.open(ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    try:
        with closing(_abrir_sqlite(ruta, "rw")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE catalogo (singleton INTEGER PRIMARY KEY CHECK (singleton = 1), "
                       "fichas TEXT NOT NULL, historial TEXT NOT NULL)")
            db.execute("INSERT INTO catalogo VALUES (1, ?, ?)", documentos)
            if _leer_snapshot(db) != (lista, historial):
                raise ValueError("Catalogue changed during import")
    except BaseException:
        Path(ruta).unlink(missing_ok=True)
        raise


def exportar_sqlite(ruta: str) -> tuple[list, dict]:
    with closing(_abrir_sqlite(ruta, "ro")) as db:
        return _leer_snapshot(db)


@contextmanager
def _editar(ruta: str):
    if FICHAS_DB:
        with closing(_abrir_sqlite(FICHAS_DB, "rw")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            lista, historial = _leer_snapshot(db)

            def persistir():
                db.execute("UPDATE catalogo SET fichas = ?, historial = ? WHERE singleton = 1",
                           _codificar(lista, historial))

            yield lista, historial, persistir
    else:
        with _cerrojo:
            lista, historial = _leer_json(ruta), _leer_historial()

            def persistir():
                _instantanea(ruta)
                _escribir_en_sitio(ruta, lista)
                if historial or os.path.isfile(_ruta_historial()):
                    _escribir_historial(historial)

            yield lista, historial, persistir


def combinar(viejo: dict, campos: dict) -> dict:
    """La ficha `viejo` con los `campos` editados encima, conservando el orden de las claves (diff limpio en git).
    El diagrama solo cambia si `campos` lo trae."""
    toca_diagrama = any(k in campos for k in CAMPOS_DIAGRAMA)
    propios = {k for k in CAMPOS_EDITABLES if toca_diagrama or k not in CAMPOS_DIAGRAMA}
    nueva = {}
    for k, v in viejo.items():
        if k not in propios:
            nueva[k] = v
        elif k in campos:
            nueva[k] = campos[k]
    for k in CAMPOS_EDITABLES:
        if k in campos and k in propios and k not in nueva:
            nueva[k] = campos[k]
    if not nueva.get("sin_diagrama"):
        nueva.pop("sin_diagrama", None)
    return nueva


def _escribir_en_sitio(ruta: str, lista: list) -> None:
    """Escribe exercises.json en su sitio (en Docker es un fichero montado: no se puede reemplazar por renombrado).
    El texto se genera y se comprueba antes de abrir el fichero, así un fallo no lo deja a medias."""
    texto = json.dumps(lista, ensure_ascii=False, indent=2)
    json.loads(texto)
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(texto)


def _instantanea(ruta: str) -> None:
    if COPIAS_MAX <= 0:
        return
    carpeta = os.path.join(CARPETA, "copias")
    os.makedirs(carpeta, exist_ok=True)
    nombre = f"exercises-{datetime.datetime.now():%Y%m%d-%H%M%S-%f}.json"
    with open(ruta, "rb") as origen, open(os.path.join(carpeta, nombre), "wb") as destino:
        destino.write(origen.read())
    for vieja in sorted(os.listdir(carpeta))[:-COPIAS_MAX]:
        os.unlink(os.path.join(carpeta, vieja))


def _ruta_historial() -> str:
    return os.path.join(CARPETA, "ficha_historial.json")


def _leer_historial() -> dict:
    try:
        with open(_ruta_historial(), encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _escribir_historial(historial: dict) -> None:
    os.makedirs(CARPETA, exist_ok=True)
    with open(_ruta_historial(), "w", encoding="utf-8") as f:
        json.dump(historial, f, ensure_ascii=False, indent=1)


def estado(ruta: str) -> tuple[list, list]:
    if FICHAS_DB:
        lista, historial = _leer_sqlite()
    else:
        with _cerrojo:
            lista, historial = _leer_json(ruta), _leer_historial()
    return lista, [i for i, versiones in historial.items() if versiones]


def _anotar(historial: dict, vieja: dict, fecha: str) -> None:
    if HISTORIAL_MAX > 0:
        versiones = historial.setdefault(vieja["id"], [])
        versiones.append({"fecha": fecha, "ficha": vieja})
        historial[vieja["id"]] = versiones[-HISTORIAL_MAX:]


def guardar(ruta: str, ficha_id: str, campos: dict, esperada: str | None = None,
            *, base: list | None = None) -> dict | None:
    with _editar(ruta) as (lista, historial, persistir):
        if base is not None and lista != base:
            raise ConflictoFicha(ficha_id)
        i = next((n for n, f in enumerate(lista) if f.get("id") == ficha_id), None)
        if i is None:
            return None
        viejo = lista[i]
        _comprobar_revision(viejo, esperada)
        nueva = combinar(viejo, campos)
        if nueva == viejo:
            return nueva
        _anotar(historial, viejo, f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}")
        lista[i] = nueva
        persistir()
        return nueva


def guardar_lote(ruta: str, nuevas: dict, esperadas: dict | None = None, *, base: list | None = None) -> list:
    """Apply validated changes together, including all requested revision checks."""
    with _editar(ruta) as (lista, historial, persistir):
        if base is not None and lista != base:
            raise ConflictoFicha("lote")
        actuales = {f["id"]: f for f in lista}
        esperadas = esperadas or {}
        for id_ in nuevas.keys() | esperadas.keys():
            ficha = actuales.get(id_)
            if ficha is None:
                raise ConflictoFicha(id_)
            _comprobar_revision(ficha, esperadas.get(id_))
        cambios = [(n, f) for n, f in enumerate(lista) if f.get("id") in nuevas and nuevas[f["id"]] != f]
        if not cambios:
            return []
        fecha = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}"
        for n, viejo in cambios:
            _anotar(historial, viejo, fecha)
            lista[n] = nuevas[viejo["id"]]
        persistir()
        return [viejo["id"] for _, viejo in cambios]


def volver_atras(ruta: str, ficha_id: str, esperada: str | None = None) -> dict | None:
    """Devuelve la ficha a su versión anterior (la última guardada en el historial). None si no hay ninguna."""
    with _editar(ruta) as (lista, historial, persistir):
        i = next((n for n, f in enumerate(lista) if f.get("id") == ficha_id), None)
        if i is None:
            return None
        _comprobar_revision(lista[i], esperada)
        versiones = historial.get(ficha_id) or []
        if not versiones:
            return None
        anterior = versiones.pop()["ficha"]
        lista[i] = anterior
        historial[ficha_id] = versiones
        persistir()
        return anterior
