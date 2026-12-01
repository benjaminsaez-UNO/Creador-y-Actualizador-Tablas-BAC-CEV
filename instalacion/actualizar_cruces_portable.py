"""Actualizar el apartado de cruces en el paquete usado por Panel.exe."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'distribucion/Panel_SQL_Windows'
FILES = ('motor/actualizacion_cruces.py', 'motor/historial_logs.py',
         'motor/historicos_cli.py', 'motor/historicos_beneficios.py',
         'src/sql_table_creator_ui/app.py') + tuple(
             p.relative_to(ROOT).as_posix() for p in sorted((ROOT / 'procesos').rglob('*.ipynb'))
             if not p.stem.endswith('_ejecutado'))


def main():
    archive = PACKAGE / 'aplicacion.zip'
    original = hashlib.sha256(archive.read_bytes()).hexdigest()
    if (PACKAGE / 'app.version').read_text(encoding='ascii').strip() != original:
        raise ValueError('La huella del paquete actual no coincide con app.version.')
    backup = ROOT / 'outputs/actualizacion_cruces/respaldo_portable' / original[:16]
    backup.mkdir(parents=True, exist_ok=True)
    for name in ('aplicacion.zip', 'app.version', 'paquete_compacto.json'):
        if not (backup / name).exists():
            shutil.copy2(PACKAGE / name, backup / name)
    sources = {name: (ROOT / name).read_bytes() for name in FILES}
    for name, data in list(sources.items()):
        if name.endswith('.ipynb'):
            notebook = json.loads(data)
            notebook.get('metadata', {}).pop('widgets', None)
            for cell in notebook['cells']:
                if cell['cell_type'] == 'code':
                    compile(''.join(cell['source']), name, 'exec')
                    cell['outputs'] = []
                    cell['execution_count'] = None
            sources[name] = (json.dumps(notebook, ensure_ascii=False, indent=1) + '\n').encode('utf-8')
        else:
            compile(data, name, 'exec')
    temporary = archive.with_suffix('.cruces.tmp')
    with zipfile.ZipFile(archive) as old, zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as new:
        if len(old.namelist()) != len(set(old.namelist())):
            raise ValueError('Hay entradas duplicadas en el paquete actual.')
        for entry in old.infolist():
            if entry.filename not in sources:
                new.writestr(entry, old.read(entry))
        for name, data in sources.items():
            new.writestr(name, data)
    with zipfile.ZipFile(temporary) as check:
        if check.testzip() is not None:
            raise ValueError('Falló la integridad del paquete actualizado.')
        for name, data in sources.items():
            if check.read(name) != data:
                raise ValueError('El paquete no coincide con el código: ' + name)
        info = dict(archivos=len(check.infolist()),
                    bytes_extraidos=sum(i.file_size for i in check.infolist()),
                    bytes_comprimidos=temporary.stat().st_size,
                    sha256=hashlib.sha256(temporary.read_bytes()).hexdigest())
    os.replace(temporary, archive)
    report = json.loads((PACKAGE / 'paquete_compacto.json').read_text(encoding='utf-8'))
    report['app'] = info
    (PACKAGE / 'paquete_compacto.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    # Publicar la nueva versión después del ZIP: el launcher verifica la huella.
    (PACKAGE / 'app.version').write_text(info['sha256'], encoding='ascii')
    print(json.dumps(dict(archivos_actualizados=FILES, respaldo=str(backup), **info), ensure_ascii=False))


if __name__ == '__main__':
    main()
