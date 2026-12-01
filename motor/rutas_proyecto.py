"""Ubicaciones compartidas y equivalencias de nombres de procesos."""
from pathlib import Path
import json
import os

PROJECT_ROOT = Path(os.environ.get('PANEL_PROJECT_ROOT', str(Path(__file__).resolve().parents[1])))
CATALOG = json.loads((PROJECT_ROOT / 'procesos' / 'catalogo.json').read_text(encoding='utf-8'))


def notebook_path(name, root=PROJECT_ROOT):
    name = name if name.endswith('.ipynb') else name + '.ipynb'
    return root / 'procesos' / CATALOG[name]


def renamed_stem(name):
    return Path(CATALOG[name + '.ipynb']).stem
