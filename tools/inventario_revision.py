"""Private, read-only review sheets. Regeneration preserves decisions for unchanged records."""
import base64
import csv
import hashlib
from html import escape
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from diagram_renderer import render_diagram
from revision_mecanica import revisar

COLUMNAS = ["id", "tipo", "sha256", "fases", "avisos", "faltantes", "estado", "observaciones"]
OPCIONALES = ("material", "consigna", "errores_frecuentes", "que_observar", "progresion")


def inventario(fichas, jugadas, previas):
    vistos = set()
    for tipo, items in (("ejercicio", fichas), ("jugada", jugadas)):
        for f in items:
            clave = f["id"]
            if clave in vistos:
                raise ValueError(f"ID duplicado: {clave}")
            vistos.add(clave)
            firma = hashlib.sha256(json.dumps(f, sort_keys=True).encode()).hexdigest()
            anterior = previas.get(clave, {})
            avisos = []
            faltan = []
            if tipo == "ejercicio":
                avisos = [f"{k}: {v}" for k, v in revisar(f, fichas)]
                faltan = [k for k in OPCIONALES if not f.get(k)]
                fases = f.get("diagramas") or ([f["diagrama"]] if f.get("diagrama") else [])
            else:
                fases = f["fases"]
                for n, fase in enumerate(fases, 1):
                    ids = [p["id"] for p in fase["piezas"]]
                    if len(set(ids)) != len(ids):
                        avisos.append(f"Fase {n}: identificador repetido")
                    for flecha in fase["flechas"]:
                        if flecha.get("de") not in ids or ("aId" in flecha and flecha["aId"] not in ids):
                            avisos.append(f"Fase {n}: referencia de flecha sin pieza")
            estado = anterior.get("estado", "pendiente")
            if anterior and anterior["sha256"] != firma:
                estado = "revisar cambio"
            yield dict(zip(COLUMNAS, (clave, tipo, firma, len(fases), " | ".join(avisos),
                                      ", ".join(faltan), estado, anterior.get("observaciones", "")))), f, fases


def hoja(fila, item, fases):
    titulo = escape(f'{item["id"]} · {item["nombre"]}')
    info = {k: v for k, v in item.items() if k not in ("diagrama", "diagramas", "fases", "origen", "i18n")}
    texto = escape(json.dumps(info, ensure_ascii=False, indent=2))
    traduccion = escape(json.dumps(item.get("i18n", {}), ensure_ascii=False, indent=2))
    dibujos = []
    for n, fase in enumerate(fases, 1):
        if fila["tipo"] == "ejercicio":
            svg = render_diagram(fase)
            contenido = base64.b64encode(svg.encode()).decode()
            dibujos.append(f'<figure><img alt="Fase {n}" src="data:image/svg+xml;base64,{contenido}">'
                           f'<figcaption>{n}. {escape(fase.get("titulo", ""))}</figcaption></figure>')
        else:
            datos = escape(json.dumps({"etiquetas": item.get("etiquetas"), "fase": fase}), quote=True)
            dibujos.append(f'<figure><svg viewBox="-10 -10 520 490" data-fase="{datos}"></svg>'
                           f'<figcaption>Fase {n}</figcaption></figure>')
    return (f'<article id="{escape(item["id"])}"><h2>{titulo}</h2><strong>{escape(fila["avisos"])}</strong>'
            f'<section>{"".join(dibujos)}</section><pre>{texto}</pre>'
            f'<details><summary>Traducción</summary><pre>{traduccion}</pre></details></article>')


def main():
    destino = ROOT / "notas/revision"
    destino.mkdir(parents=True, exist_ok=True)
    js = ROOT / "frontend/pizarra/static/pizarra"
    fichas = json.loads((ROOT / "data/exercises.json").read_bytes())
    jugadas = json.loads((js / "data/jugadas.json").read_bytes())
    ruta = destino / "inventario.csv"
    previas = {}
    if ruta.exists():
        with ruta.open(encoding="utf-8-sig", newline="") as f:
            previas = {r["id"]: r for r in csv.DictReader(f)}
    filas = list(inventario(fichas, jugadas, previas))
    if previas.keys() - {r["id"] for r, _, _ in filas}:
        raise ValueError("El inventario anterior contiene IDs ausentes. Revisar antes de regenerar.")
    renderer = (js / "js/jugadas.js").read_text(encoding="utf-8")
    renderer, sep, _ = renderer.partition("var notaTexto =")
    if not sep or "function renderEn(" not in renderer:
        raise ValueError("Revisar el punto de entrada del editor de jugadas")
    script = renderer + """
    document.querySelectorAll('svg[data-fase]').forEach(function(svg) {
        const dato = JSON.parse(svg.dataset.fase);
        estado = {etiquetas: dato.etiquetas};
        renderEn(svg, dato.fase, IMPRESION, false);
    });
    })();"""
    estilo = """<!doctype html><meta charset="utf-8"><title>MiPizarra · Revisión privada</title>
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
    <style>body{margin:2em auto;max-width:1100px;font:16px system-ui;color:#222}
    article{border-top:2px solid #444;padding:1em;break-before:page}
    section{display:flex;flex-wrap:wrap}figure{margin:1%;width:min(46%,470px)}
    svg,img{width:100%}strong{color:#982300}pre{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.55}</style>"""
    for tipo in ("ejercicio", "jugada"):
        grupo = [x for x in filas if x[0]["tipo"] == tipo]
        for i in range(0, len(grupo), 20):
            paginas = "".join(hoja(*x) for x in grupo[i:i+20])
            contenido = estilo + paginas + (f"<script>{script}</script>" if tipo == "jugada" else "")
            (destino / f"{tipo}-{i//20+1:02}.html").write_text(contenido, encoding="utf-8")
    temporal = ruta.with_suffix(".tmp")
    with temporal.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNAS)
        writer.writeheader()
        writer.writerows(r for r, _, _ in filas)
    temporal.replace(ruta)
    print(f"{len(filas)} registros, {sum(x[0]['fases'] for x in filas)} dibujos")


if __name__ == "__main__":
    main()
