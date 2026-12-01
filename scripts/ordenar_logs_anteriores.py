"""Trasladar los logs acumulados al historial, verificando SHA-256 sin perder ninguno."""
from datetime import datetime
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'motor'), str(ROOT)]
from historial_logs import carpeta_logs


def digest(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def main():
    logroot = ROOT / 'logs'
    mapping = {}
    for path in (ROOT / 'procesos').rglob('*.ipynb'):
        nb = json.loads(path.read_text(encoding='utf-8'))
        for cell in nb['cells']:
            if cell['cell_type'] != 'code':
                continue
            for node in ast.parse(''.join(cell['source'])).body:
                if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'LOG_FILE' for t in node.targets):
                    try:
                        name = Path(ast.literal_eval(node.value)).name
                    except (ValueError, TypeError):
                        continue
                    mapping[name] = path.stem
    mapping['actualizacion_cruces.log'] = 'actualizacion_cruces'
    mapping['hist_penspotben_txt.log'] = 'historico_penspotben_txt'
    changes = []
    for source in sorted(logroot.glob('*.log')):
        proceso = mapping.get(source.name)
        folder = carpeta_logs(proceso) / 'ANTERIORES' if proceso else logroot / 'SIN_CLASIFICAR' / 'ANTERIORES'
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / source.name
        if target.exists():
            target = folder / f'{source.stem}_{uuid.uuid4().hex[:6]}.log'
        if not source.resolve().is_relative_to(logroot.resolve()) or not target.resolve().is_relative_to(logroot.resolve()):
            raise ValueError('El movimiento debe permanecer dentro de logs.')
        expected = digest(source)
        source.rename(target)
        if digest(target) != expected:
            raise RuntimeError('No coincide el log trasladado.')
        changes.append(dict(origen=str(source), destino=str(target), sha256=expected, bytes=target.stat().st_size))
    local = Path(os.environ.get('LOCALAPPDATA', '.')) / 'UnoAFP/PanelSQL/trabajo/logs'
    if local.is_dir() and local.resolve() != logroot.resolve():
        for source in sorted(local.glob('*.log')):
            proceso = mapping.get(source.name)
            folder = carpeta_logs(proceso) / 'ANTERIORES' if proceso else logroot / 'SIN_CLASIFICAR' / 'ANTERIORES'
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f'portatil_{source.name}'
            expected = digest(source)
            if target.exists():
                if digest(target) == expected:
                    continue
                target = folder / f'portatil_{source.stem}_{uuid.uuid4().hex[:6]}.log'
            if not target.resolve().is_relative_to(logroot.resolve()):
                raise ValueError('La copia debe permanecer dentro de logs.')
            shutil.copy2(source, target)
            if digest(target) != expected:
                raise RuntimeError('No coincide el log copiado del portable.')
            changes.append(dict(origen=str(source), destino=str(target), sha256=expected,
                                bytes=target.stat().st_size, accion='copiado; original local conservado'))
    report = logroot / 'MANTENIMIENTO' / 'organizacion_logs'
    report.mkdir(parents=True, exist_ok=True)
    path = report / (datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.json')
    path.write_text(json.dumps(dict(estado='OK', trasladados=changes), ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(dict(estado='OK', logs_trasladados=len(changes), informe=str(path)), ensure_ascii=True))


if __name__ == '__main__':
    main()
