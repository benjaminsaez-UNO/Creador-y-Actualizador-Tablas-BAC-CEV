"""Publicar la corrección de rutas sin reconstruir el entorno ni incluir datos."""
from pathlib import Path
import hashlib
import json
import os
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = ('motor/rutas_datos.py', 'motor/historicos_cli.py',
         'src/sql_table_creator_ui/app.py')


def main():
    folder = ROOT/'distribucion/Panel_SQL_Windows'
    target = folder/'aplicacion.zip'
    temporary = folder/'aplicacion.rutas.tmp'
    sources = {name: (ROOT/name).read_bytes() for name in FILES}
    for name, data in sources.items():
        compile(data, name, 'exec')
    with zipfile.ZipFile(target) as old, zipfile.ZipFile(
            temporary, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as new:
        names = old.namelist()
        if not set(FILES).issubset(names) or len(names) != len(set(names)):
            raise RuntimeError('Estructura del paquete inesperada.')
        for entry in old.infolist():
            new.writestr(entry, sources.get(entry.filename, old.read(entry)))
    with zipfile.ZipFile(temporary) as check:
        if check.testzip() is not None:
            raise RuntimeError('Falló la integridad del paquete actualizado.')
        for name, data in sources.items():
            assert check.read(name) == data
        info = {'archivos': len(check.infolist()),
                'bytes_extraidos': sum(item.file_size for item in check.infolist()),
                'bytes_comprimidos': temporary.stat().st_size,
                'sha256': hashlib.sha256(temporary.read_bytes()).hexdigest()}
    os.replace(temporary, target)
    report_path = folder/'paquete_compacto.json'
    report = json.loads(report_path.read_text(encoding='utf-8'))
    report['app'] = info
    report_path.write_text(json.dumps(report, indent=2), encoding='utf-8')
    # Publicar la versión al final: el launcher comprueba el hash antes de extraer.
    (folder/'app.version').write_text(info['sha256'], encoding='ascii')
    print('Código de rutas publicado; entorno y datos conservados.', info)


if __name__ == '__main__':
    main()
