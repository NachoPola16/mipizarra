#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Indexa los documentos propios (.md) en ChromaDB: teoría (data/teoria) y reglamento por ámbito
(data/reglamento/<ámbito>). Cada grupo es una colección.

Cada ejecución prepara un índice nuevo. La API adopta la generación publicada al reiniciar.
"""
import argparse
from collections import Counter
import math
import os
import re
import time
import logging
import uuid
from pathlib import Path

from llama_index.embeddings.ollama import OllamaEmbedding
import chromadb
import sys

# modelo_indice.py vive en api/ (en el contenedor, api/ es /app y tools/ es /app/tools)
for _base in (Path(__file__).resolve().parent.parent / "api", Path(__file__).resolve().parent.parent):
    if (_base / "modelo_indice.py").exists():
        sys.path.insert(0, str(_base))
        break
from colecciones import colecciones_a_indexar
from modelo_indice import CARPETA_GENERACIONES, escribir_marca, publicar_generacion, restaurar_generacion
from vigencia_reglamento import leer_metadatos_reglamento

# --- CONFIGURACIÓN ---
BASE_DIR      = Path(__file__).resolve().parent.parent / "data"
TEORIA_MD_DIR = Path(os.environ.get("TEORIA_MD_DIR", "/app/data/teoria" if os.path.exists("/app/data/teoria") else str(BASE_DIR / "teoria")))
REGLAMENTO_DIR = Path(os.environ.get("REGLAMENTO_DIR", "/app/data/reglamento" if os.path.exists("/app/data/reglamento") else str(BASE_DIR / "reglamento")))
CHROMA_DB_DIR = os.environ.get("CHROMA_DB_DIR", "/app/data/chroma_db" if os.path.exists("/app/data") else str(BASE_DIR / "chroma_db"))
EMBED_MODEL   = os.environ.get("EMBED_MODEL", "embeddinggemma:latest")
OLLAMA_URL    = os.environ.get("OLLAMA_URL", "http://ollama:11434")
CHUNK_SIZE    = 256
CHUNK_OVERLAP = 20
MAX_CHARS     = 6000 * 4          # ~6000 tokens × 4 chars/token
# ---------------------

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(message)s")
logger = logging.getLogger(__name__)

def texto_util(texto: str) -> str | None:
    """Devuelve el texto limpio o None si está vacío/basura."""
    limpio = texto.strip()
    if len(limpio) < 20:          # menos de 20 chars → no sirve para embedding
        return None
    return limpio[:MAX_CHARS]     # truncar si es muy largo


def generar_embeddings_seguros(nodos: list, embed_model) -> list:
    """Skip short fragments. Abort when a usable fragment cannot be embedded."""
    validos = []
    dimension = None
    total = len(nodos)

    for i, node in enumerate(nodos):
        texto = texto_util(node.text)

        if texto is None:
            continue

        try:
            embedding = embed_model.get_text_embedding(texto)
        except Exception as e:
            raise RuntimeError(f"No se pudo obtener el embedding {i+1}/{total}") from e
        if not embedding or not all(math.isfinite(valor) for valor in embedding) or not any(embedding):
            raise ValueError(f"Embedding inválido en nodo {i+1}/{total}")
        if dimension is None:
            dimension = len(embedding)
        if len(embedding) != dimension:
            raise ValueError(f"Dimensión de embedding incoherente en nodo {i+1}/{total}")

        node.text      = texto       # guardar versión truncada/limpia
        node.embedding = embedding
        validos.append(node)

        if (i + 1) % 50 == 0:
            logger.info(f"   🔄 {i+1}/{total} procesados, {len(validos)} válidos...")

    logger.info(f"   ✅ {len(validos)} válidos | {total - len(validos)} omitidos de {total}")
    return validos


def insertar_en_chroma(chroma_collection, nodos: list):
    """
    Inserta directamente en ChromaDB sin pasar por LlamaIndex.
    Así evitamos que insert_nodes revalide embeddings internamente.
    """
    ids        = []
    embeddings = []
    documents  = []
    metadatas  = []

    for node in nodos:
        ids.append(str(uuid.uuid4()))
        embeddings.append(node.embedding)
        documents.append(node.text)
        # metadata solo con tipos primitivos (ChromaDB no acepta listas)
        meta = node.metadata
        metadatas.append(meta)

    # ChromaDB acepta lotes de hasta 5000; dividir por si acaso
    batch = 500
    for start in range(0, len(ids), batch):
        end = start + batch
        chroma_collection.add(
            ids        = ids[start:end],
            embeddings = embeddings[start:end],
            documents  = documents[start:end],
            metadatas  = metadatas[start:end],
        )
        logger.info(f"   💾 Insertados {min(end, len(ids))}/{len(ids)} nodos...")


_CABECERA_SECCION = re.compile(r"^## (.+)$", re.MULTILINE)


def _secciones(texto: str) -> list[tuple[str, str]]:
    secciones = []
    inicio = 0
    titulo = "Introducción"
    for cabecera in _CABECERA_SECCION.finditer(texto):
        if cabecera.start() > inicio:
            secciones.append((titulo, texto[inicio:cabecera.start()].strip()))
        inicio = cabecera.start()
        titulo = cabecera[1].strip()
    secciones.append((titulo, texto[inicio:].strip()))
    return secciones


def _leer_documentos(nombre: str, rutas: list, metadatos_reglamento: dict | None):
    from llama_index.core import Document

    documentos = []
    for entrada in rutas:
        ruta, ambito = entrada if isinstance(entrada, tuple) else (entrada, None)
        for md in sorted(archivo for archivo in ruta.iterdir() if archivo.suffix == ".md"):
            texto = md.read_text(encoding="utf-8").strip()
            if not texto:
                raise ValueError(f"El documento {md.name} está vacío")
            meta = {
                "documento": md.name,
                "coleccion": nombre,
                "tipo": "markdown",
                **({"ambito": ambito} if ambito else {}),
            }
            if metadatos_reglamento is None:
                documentos.append(Document(text=texto, metadata=meta))
            else:
                clave = f"{ambito}/{md.name}"
                if clave not in metadatos_reglamento:
                    raise ValueError(f"Faltan metadatos en indice.json para {clave}")
                meta.update(metadatos_reglamento[clave])
                for seccion, fragmento in _secciones(texto):
                    meta_seccion = {**meta, "seccion": seccion}
                    campos = list(meta_seccion)
                    documentos.append(Document(text=fragmento, metadata=meta_seccion,
                                               excluded_embed_metadata_keys=campos,
                                               excluded_llm_metadata_keys=campos))
            logger.info(f"   📝 [MD] {md.name} ({len(texto)} caracteres)")
    return documentos


def _dividir_documentos(documentos: list) -> list:
    from llama_index.core.ingestion import IngestionPipeline
    from llama_index.core.node_parser import SentenceSplitter

    pipeline = IngestionPipeline(
        transformations=[SentenceSplitter(chunk_size=CHUNK_SIZE,
                                          chunk_overlap=CHUNK_OVERLAP)],
        disable_cache=True,
    )
    return pipeline.run(documents=documentos, show_progress=True)


def _documento(metadata: dict) -> tuple[str | None, str]:
    return metadata.get("ambito"), metadata["documento"]


def indexar_coleccion(cliente, nombre: str, rutas: list, embed_model, *,
                     permitir_vacia: bool = False, metadatos_reglamento: dict | None = None):
    """`rutas` admite Path o (Path, ambito): con ámbito, cada documento lleva ese dato en
    su metadato, para filtrar por comunidad autónoma al consultar el reglamento."""
    logger.info(f"\n📂 Colección '{nombre}' ← {[str(r) for r in rutas]}")

    documentos = _leer_documentos(nombre, rutas, metadatos_reglamento)
    if not documentos:
        if not permitir_vacia:
            raise ValueError(f"No hay documentos para la colección '{nombre}'")
        cliente.create_collection(nombre)
        return

    t0 = time.monotonic()
    nodos = _dividir_documentos(documentos)
    logger.info(f"   ✂️  {len(nodos)} chunks en {time.monotonic()-t0:.1f}s")
    validos = generar_embeddings_seguros(nodos, embed_model)
    if {_documento(nodo.metadata) for nodo in validos} != {_documento(doc.metadata) for doc in documentos}:
        raise ValueError(f"Faltan fragmentos de documentos en la colección '{nombre}'")
    esperados = Counter(frozenset(nodo.metadata.items()) for nodo in validos)

    atributos = {"metadata": {"vigencia_version": 1}} if metadatos_reglamento is not None else {}
    coleccion = cliente.create_collection(nombre, **atributos)
    insertar_en_chroma(coleccion, validos)
    insertados = Counter(frozenset(meta.items()) for meta in coleccion.get(include=["metadatas"])["metadatas"])
    if coleccion.count() != len(validos) or insertados != esperados:
        raise ValueError(f"Recuento o ámbito incoherente en la colección '{nombre}'")
    prueba = coleccion.query(query_embeddings=[validos[0].embedding], n_results=1, include=["documents"])
    if not prueba["documents"][0]:
        raise ValueError(f"No se puede consultar la colección '{nombre}'")
    logger.info(f"   🎉 '{nombre}' indexada: {len(validos)} nodos.")


def reindexar(*, permitir_teoria_vacia: bool = False) -> Path:
    ambitos = sorted(d for d in REGLAMENTO_DIR.iterdir() if d.is_dir() and any(d.glob("*.md")))
    if not any(d.name == "general" for d in ambitos):
        raise ValueError("No hay documentos de reglamento general")
    colecciones = {
        "teoria_md": [TEORIA_MD_DIR],
        "reglamento_md": [(d, d.name) for d in ambitos],
    }
    generacion = uuid.uuid4().hex
    ruta = Path(CHROMA_DB_DIR) / CARPETA_GENERACIONES / generacion
    ruta.mkdir(parents=True)
    try:
        embed_model = OllamaEmbedding(model_name=EMBED_MODEL, base_url=OLLAMA_URL)
        cliente = chromadb.PersistentClient(path=str(ruta))
        for nombre, carpetas in colecciones_a_indexar(colecciones).items():
            indexar_coleccion(cliente, nombre, carpetas, embed_model,
                              permitir_vacia=permitir_teoria_vacia and nombre == "teoria_md",
                              metadatos_reglamento=leer_metadatos_reglamento(REGLAMENTO_DIR)
                              if nombre == "reglamento_md" else None)
        escribir_marca(ruta, EMBED_MODEL)
        publicar_generacion(CHROMA_DB_DIR, generacion)
    except Exception:
        logger.error("Falló la creación de %s. Se conserva el índice publicado.", ruta)
        raise
    return ruta


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    opciones = parser.add_mutually_exclusive_group()
    opciones.add_argument("--rollback", action="store_true", help="Vuelve a publicar el índice anterior")
    opciones.add_argument("--permitir-teoria-vacia", action="store_true",
                          help="Permite una colección de teoría vacía en una instalación de muestra")
    args = parser.parse_args(argv)
    if args.rollback:
        ruta = restaurar_generacion(CHROMA_DB_DIR)
    else:
        ruta = reindexar(permitir_teoria_vacia=args.permitir_teoria_vacia)
    logger.info("Índice publicado en %s. Reinicia la API para activarlo.", ruta)
    return 0


if __name__ == "__main__":
    sys.exit(main())
