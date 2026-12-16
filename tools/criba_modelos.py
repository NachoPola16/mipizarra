"""Isolated GPU screening. Run in a disposable API container sharing a dedicated Ollama loopback."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import requests

import regresion

OLLAMA = "http://127.0.0.1:11434"
API = "http://127.0.0.1:18091"
CASOS = ["oro_ej_u12_conos", "oro_rep_quitar_defensor", "reg_rebote_ofensivo", "oro_ses_hueco_2"]


def cribar(modelo, salida, casos, repeticiones):
    info = {"modelo": modelo, "residente": False}
    def guardar():
        temporal = salida.with_suffix(".tmp")
        temporal.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
        temporal.replace(salida)

    servidor = None
    try:
        # Allocate the longest session retry context before testing short prompts.
        inicio = time.monotonic()
        r = requests.post(OLLAMA + "/api/generate", json={
            "model": modelo, "stream": False, "think": False, "prompt": "Responde solo con el número 1.",
            "options": {"num_ctx": 15200, "num_predict": 8, "temperature": 0},
        }, timeout=180)
        r.raise_for_status()
        info["carga_s"] = round(time.monotonic() - inicio, 2)
        activos = requests.get(OLLAMA + "/api/ps", timeout=10).json()["models"]
        actual = next(m for m in activos if m["name"] == modelo)
        info.update({k: actual.get(k) for k in ("digest", "size", "size_vram", "context_length", "details")})
        info["residente"] = actual["size_vram"] >= actual["size"] > 0 and actual.get("context_length", 0) >= 15200
        guardar()
        if not info["residente"]:
            return
        env = {**os.environ, "OLLAMA_URL": OLLAMA, "OLLAMA_MODEL": modelo,
               "OLLAMA_MODEL_SESION": modelo, "OLLAMA_MODEL_REGLAMENTO": modelo}
        servidor = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1",
                                     "--port", "18091", "--no-access-log"], env=env)
        for _ in range(90):
            if servidor.poll() is not None:
                raise RuntimeError("API startup failed")
            try:
                if requests.get(API + "/", timeout=2).ok:
                    break
            except requests.RequestException:
                pass
            time.sleep(1)
        else:
            raise TimeoutError("API readiness timeout")
        info["resultados"] = []
        validador = regresion._cargar_validador()
        if validador is None:
            raise RuntimeError("The benchmark requires the diagram validator")
        for caso in casos:
            resultados = regresion.ejecutar(API, None, validador, repeticiones, "todo", [caso])
            if not resultados:
                raise ValueError(f"Unknown test ID {caso}")
            info["resultados"].extend(resultados)
            info["resumen"] = regresion.resumir(info["resultados"])
            guardar()
    except Exception as exc:
        info["error"] = str(exc)[:300]
    finally:
        if servidor is not None:
            servidor.terminate()
            try:
                servidor.wait(timeout=15)
            except subprocess.TimeoutExpired:
                servidor.kill()
                servidor.wait()
        guardar()
        try:
            requests.post(OLLAMA + "/api/generate", json={"model": modelo, "keep_alive": 0}, timeout=30)
        except requests.RequestException:
            pass


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--salida", required=True, type=Path)
    p.add_argument("--caso", action="append")
    p.add_argument("--repeticiones", type=int, default=1)
    p.add_argument("modelos", nargs="+")
    args = p.parse_args()
    if args.repeticiones < 1:
        p.error("Expected positive repetitions")
    args.salida.mkdir(parents=True, exist_ok=False)
    huella = hashlib.sha256(Path(os.environ["EXERCISES_PATH"]).read_bytes()).hexdigest()
    (args.salida / "biblioteca.sha256").write_text(huella, encoding="ascii")
    for n, modelo in enumerate(args.modelos):
        print(f"Evaluando {modelo}", flush=True)
        cribar(modelo, args.salida / f"{n:02}.json", args.caso or CASOS, args.repeticiones)
    print("FIN", flush=True)
