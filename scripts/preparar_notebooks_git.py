"""Conservar la evidencia local y retirar salidas de los notebooks antes de Git."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'motor'))
from historial_logs import filesystem_path


def main():
    folder = filesystem_path(ROOT / 'logs/MANTENIMIENTO/publicacion_git' /
                             datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    folder.mkdir(parents=True)
    for path in [ROOT / 'README.md', *(ROOT / 'documentacion').glob('*')]:
        if path.is_file():
            target = filesystem_path(folder / 'manuales_anteriores' / path.name)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    records = []
    for path in sorted((ROOT / 'procesos').rglob('*.ipynb')):
        data = json.loads(path.read_text(encoding='utf-8'))
        before = [''.join(c['source']) for c in data['cells']]
        count = sum(len(c.get('outputs', [])) for c in data['cells'])
        executed = any(c.get('execution_count') is not None for c in data['cells'])
        if count or executed or 'widgets' in data.get('metadata', {}):
            target = filesystem_path(folder / 'notebooks_originales' / path.name)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            assert hashlib.sha256(target.read_bytes()).hexdigest() == digest
            data.get('metadata', {}).pop('widgets', None)
            for cell in data['cells']:
                if cell['cell_type'] == 'code':
                    cell['outputs'] = []
                    cell['execution_count'] = None
            path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
            assert [''.join(c['source']) for c in data['cells']] == before
            records.append(dict(notebook=path.relative_to(ROOT).as_posix(),
                                salidas_retiradas=count, respaldo=str(target), sha256_original=digest))
    (folder / 'inventario.json').write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(dict(respaldo=str(folder), notebooks_preparados=len(records),
                         salidas_conservadas=sum(r['salidas_retiradas'] for r in records)), ensure_ascii=True))


if __name__ == '__main__':
    main()
