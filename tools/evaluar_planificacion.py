"""Reproducible, offline review of the selection stage. No model or network."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from ejercicios import (elegir_calentamiento, elegir_fichas, espacio_pedido,
                        limitar_por_jugadores, quitar_conceptos_de_otra_edad, temas_sin_cubrir)
from plan_sesion import plan_de_tiempos


def evaluar(caso, biblioteca, semilla):
    edad = caso["edad"]
    objetivo, retirados = quitar_conceptos_de_otra_edad(caso["objetivo"], edad)
    plan = plan_de_tiempos(caso["duracion"], edad)
    # The selector annotates the cards. Isolate runs from previous cases.
    candidatas = limitar_por_jugadores([dict(f) for f in biblioteca], caso["max_jugadores"])
    azar = random.Random(semilla)
    fichas = elegir_fichas(candidatas, edad, objetivo, len(plan.duraciones), azar=azar)
    calent = elegir_calentamiento(candidatas, edad, objetivo, {f["id"] for f in fichas if f}, azar)
    bloques = [calent, *fichas]
    ids = [f["id"] for f in bloques if f]
    media = espacio_pedido(objetivo) == "media_pista"
    return {
        "caso": caso, "semilla": semilla, "retirados": retirados,
        "bloques": [f["id"] if f else None for f in bloques],
        "minutos": [plan.t_calentamiento, *plan.duraciones],
        "descanso": plan.t_descanso, "vuelta": plan.t_vuelta, "cambios": plan.t_cambios,
        "huecos": bloques.count(None),
        "repetidas": [k for k, n in Counter(ids).items() if n > 1],
        "espacio_incompatible": [f["id"] for f in bloques if f and media and f.get("espacio") == "pista_completa"],
        "temas_pendientes": [sorted(t) for t in temas_sin_cubrir(fichas, objetivo)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--biblioteca", type=Path, default=ROOT / "data/exercises.json")
    parser.add_argument("--semilla", type=int, default=42)
    parser.add_argument("--repeticiones", type=int, default=1)
    parser.add_argument("--salida", type=Path)
    args = parser.parse_args()
    if args.repeticiones < 1:
        parser.error("--repeticiones debe ser positivo")
    datos = args.biblioteca.read_bytes()
    biblioteca = json.loads(datos)
    casos = json.loads(Path(__file__).with_name("casos_pista.json").read_bytes())
    resultados = [evaluar(c, biblioteca, args.semilla + n)
                  for n in range(args.repeticiones) for c in casos]
    resumen = {"ejecuciones": len(resultados),
               "bloques": sum(len(r["bloques"]) for r in resultados),
               "huecos": sum(r["huecos"] for r in resultados),
               **{f"sesiones_con_{k}": sum(bool(r[k]) for r in resultados)
                  for k in ("huecos", "repetidas", "espacio_incompatible", "temas_pendientes")}}
    print(json.dumps(resumen, ensure_ascii=False))
    if args.salida:
        informe = {"biblioteca_sha256": hashlib.sha256(datos).hexdigest(),
                   "resumen": resumen, "resultados": resultados}
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(json.dumps(informe, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
