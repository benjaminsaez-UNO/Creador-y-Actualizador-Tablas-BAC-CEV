import sys as _sys_rutas
from pathlib import Path as _Path_rutas
_raiz_rutas = _Path_rutas(__file__).resolve().parents[1]
_sys_rutas.path.insert(0, str(_raiz_rutas))
_sys_rutas.path.insert(0, str(_raiz_rutas / 'motor'))
from rutas_proyecto import notebook_path
"""Revisa encabezados reales sin conectarse a SQL ni modificar los Excel."""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from historicos_beneficios import list_excel_files, get_period_from_filename, read_period_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-folder")
    parser.add_argument("--read-period", help="Además lee las filas del período AAAAMM indicado")
    parser.add_argument("--output", type=Path, default=ROOT/"outputs/historicos_beneficios/validacion_fuentes.json")
    args = parser.parse_args()
    folder = args.input_folder
    if folder is None:
        nb = json.loads((notebook_path('hist_vejez.ipynb')).read_text(encoding="utf-8"))
        source = "\n".join("".join(c["source"]) for c in nb["cells"])
        folder = re.search(r'INPUT_FOLDER\s*=\s*r"([^"]+)"', source)[1]
    result = {"modo": "validación local sin conexión SQL", "carpeta": folder, "archivos": []}
    for path in list_excel_files(folder):
        for kind in ["vejez", "invalidez"]:
            messages = []
            item = {"archivo": path.name, "hoja": kind.upper(), "periodo": get_period_from_filename(path)}
            print(f"Revisando {path.name} | {kind.upper()}", flush=True)
            try:
                mapping = read_period_file(path, kind, messages.append, headers_only=True)
                item["columnas_origen"] = {c: i+1 for c, i in mapping.items()}
                if item["periodo"] == args.read_period:
                    frame = read_period_file(path, kind, lambda m: print(m, flush=True))
                    item["filas"] = len(frame)
                    item["valores_no_nulos"] = frame.notna().sum().to_dict()
                item["estado"] = "OK"
            except Exception as error:
                item.update(estado="ERROR", error=str(error))
            item["avisos"] = messages
            result["archivos"].append(item)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    errors = sum(item["estado"] == "ERROR" for item in result["archivos"])
    print(f"Hojas revisadas: {len(result['archivos'])}; errores: {errors}; informe: {args.output}", flush=True)
    raise SystemExit(bool(errors))


if __name__ == "__main__":
    main()
