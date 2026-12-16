"""Metadata and Chroma filters for rules used in current-season queries."""
import json
from datetime import date
from pathlib import Path

ESTADOS = {"definitivo", "referencia", "historico", "provisional"}
ESTADOS_VIGENTES = ["definitivo", "referencia"]


def _fecha_ordinal(valor: str | None, por_defecto: date) -> int:
    return (date.fromisoformat(valor) if valor is not None else por_defecto).toordinal()


def leer_metadatos_reglamento(carpeta: Path) -> dict[str, dict]:
    datos = json.loads((carpeta / "indice.json").read_text(encoding="utf-8"))
    if not isinstance(datos, dict):
        raise ValueError("Se esperaba un registro de documentos en indice.json")
    registros = {}
    for ruta, registro in datos.items():
        if not isinstance(registro, dict) or registro.get("estado") not in ESTADOS:
            raise ValueError(f"Estado de vigencia inválido para {ruta}")
        autoridad = registro.get("autoridad")
        if not isinstance(autoridad, str) or not autoridad.strip():
            raise ValueError(f"No se ha indicado la autoridad para {ruta}")
        if registro["estado"] == "definitivo" and "desde" not in registro:
            raise ValueError(f"No se ha indicado la fecha de entrada en vigor para {ruta}")
        desde = _fecha_ordinal(registro.get("desde"), date.min)
        hasta = _fecha_ordinal(registro.get("hasta"), date.max)
        if hasta < desde:
            raise ValueError(f"Intervalo de vigencia invertido para {ruta}")
        metadatos = {"estado": registro["estado"], "autoridad": autoridad,
                     "vigente_desde": desde, "vigente_hasta": hasta}
        temporada = registro.get("temporada")
        if temporada is not None:
            if not isinstance(temporada, str) or not temporada.strip():
                raise ValueError(f"Temporada inválida para {ruta}")
            metadatos["temporada"] = temporada
        registros[ruta] = metadatos
    return registros


def filtro_reglamento_vigente(where: dict | None = None, *, dia: date | None = None) -> dict:
    ordinal = (dia or date.today()).toordinal()
    filtros = [
        {"estado": {"$in": ESTADOS_VIGENTES}},
        {"vigente_desde": {"$lte": ordinal}},
        {"vigente_hasta": {"$gte": ordinal}},
    ]
    return {"$and": [where, *filtros] if where else filtros}


def reglamento_vigente(metadatos: dict, *, dia: date | None = None) -> bool:
    ordinal = (dia or date.today()).toordinal()
    return (metadatos.get("estado") in ESTADOS_VIGENTES
            and metadatos["vigente_desde"] <= ordinal <= metadatos["vigente_hasta"])
