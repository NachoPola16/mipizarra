"""Import and export the private card catalogue and its history."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
from fichas_edicion import exportar_sqlite, importar_sqlite


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    ordenes = parser.add_subparsers(dest="orden", required=True)
    importar = ordenes.add_parser("importar")
    importar.add_argument("--db", type=Path, required=True)
    importar.add_argument("--biblioteca", type=Path, required=True)
    importar.add_argument("--historial", type=Path, help="Omit only when there is no history to import")
    exportar = ordenes.add_parser("exportar")
    exportar.add_argument("--db", type=Path, required=True)
    exportar.add_argument("--destino", type=Path, required=True, help="A new directory outside the public repository")
    args = parser.parse_args(argv)
    if args.orden == "importar":
        fichas = json.loads(args.biblioteca.read_bytes())
        historial = json.loads(args.historial.read_bytes()) if args.historial else {}
        importar_sqlite(str(args.db), fichas, historial)
        if exportar_sqlite(str(args.db)) != (fichas, historial):
            raise RuntimeError("The catalogue changed during import")
    else:
        fichas, historial = exportar_sqlite(str(args.db))
        args.destino.mkdir(mode=0o700)
        for nombre, datos in (("exercises.json", fichas), ("ficha_historial.json", historial)):
            ruta = args.destino / nombre
            with ruta.open("x", encoding="utf-8") as archivo:
                json.dump(datos, archivo, ensure_ascii=False, indent=2, allow_nan=False)
                archivo.write("\n")
            if json.loads(ruta.read_bytes()) != datos:
                raise RuntimeError(f"The export differs from the snapshot: {nombre}")
    print(f"{len(fichas)} fichas, {sum(map(len, historial.values()))} versiones anteriores")


if __name__ == "__main__":
    main()
