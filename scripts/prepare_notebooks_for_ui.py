from __future__ import annotations
import sys as _sys_rutas
from pathlib import Path as _Path_rutas
_raiz_rutas = _Path_rutas(__file__).resolve().parents[1]
_sys_rutas.path.insert(0, str(_raiz_rutas))
_sys_rutas.path.insert(0, str(_raiz_rutas / 'motor'))
from rutas_proyecto import notebook_path

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def update_notebook(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    original = text
    for name in ("DB_USER", "DB_PASSWORD"):
        text = text.replace(f"{name} if not {name}.startswith",
                            f"{name} if {name} and not {name}.startswith")
    data = json.loads(text)
    for cell in data.get("cells", []):
        if cell.get("cell_type") != "code":
            continue
        source = "".join(cell.get("source", []))
        if not re.search(r"^DB_HOST\s*=", source, flags=re.MULTILINE):
            continue
        updated = source
        for name in ("HOST", "PORT", "NAME", "USER", "PASSWORD"):
            value = f'_db_connection["SQL_TABLE_DB_{name}"]'
            if name == "PORT":
                value = f"int({value})"
            updated = re.sub(rf"^DB_{name}\s*=.*$", f"DB_{name} = {value}", updated, flags=re.MULTILINE)
        if "from db_config import get_database_config" not in updated:
            updated = re.sub(r"^DB_HOST", "from db_config import get_database_config\n\n_db_connection = get_database_config()\nDB_HOST", updated, count=1, flags=re.MULTILINE)
        updated = "\n".join(line for line in updated.split("\n") if 'REEMPLAZAR_*' not in line)
        if updated != source:
            # Reemplazar solo source; conservar outputs, metadatos y cambios locales.
            old_lines = cell["source"]
            new_lines = updated.splitlines(keepends=True)
            # Localizar la lista source con el formato original del notebook.
            pattern = r'("source"\s*:\s*)(\[(?:\s*"(?:[^"\\]|\\.)*"\s*,?)*\s*\])'
            def replace_source(match):
                if json.loads(match.group(2)) != old_lines:
                    return match.group(0)
                indent = re.search(r"\n( +)\"", match.group(2))
                pad = indent.group(1) if indent else "    "
                lines = [json.dumps(line, ensure_ascii=False) for line in new_lines]
                body = "[\n" + ",\n".join(pad + line for line in lines) + "\n" + pad[:-1] + "]"
                return match.group(1) + body
            text = re.sub(pattern, replace_source, text)
    if text != original:
        path.write_text(text, encoding="utf-8")
        return True
    return False


def main() -> None:
    updated = sum(update_notebook(path) for path in (ROOT / "procesos").rglob("*.ipynb"))
    print(f"notebooks_actualizados={updated}")


if __name__ == "__main__":
    main()
