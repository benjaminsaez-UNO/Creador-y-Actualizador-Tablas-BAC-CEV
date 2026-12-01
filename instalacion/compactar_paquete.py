"""Crear dos paquetes internos: entorno mínimo y código, sin datos personales."""
from pathlib import Path
import csv
import hashlib
import json
import os
import zipfile
from construir_portable import ROOT, OUT


def compress(folder, target, excluded=None):
    excluded = excluded or set()
    count = size = 0
    temp = target.with_suffix('.tmp')
    with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for path in folder.rglob('*'):
            if not path.is_file() or '__pycache__' in path.parts or path.suffix=='.pyc':
                continue
            name = path.relative_to(folder).as_posix()
            if name.casefold() in excluded or '/bin/' in '/'+name:
                continue
            z.write(path,name)
            count+=1; size+=path.stat().st_size
    os.replace(temp,target)
    with target.open('rb') as f:
        sha=hashlib.file_digest(f,'sha256').hexdigest()
    return {'archivos':count,'bytes_extraidos':size,'bytes_comprimidos':target.stat().st_size,'sha256':sha}


def main():
    runtime = Path(os.environ.get('PANEL_BUILD_RUNTIME', str(OUT/'runtime')))
    site=runtime/'Lib/site-packages'
    excluded=set(); protected=set()
    for record in site.glob('*.dist-info/RECORD'):
        name=record.parent.name.lower()
        extra=name.startswith(('pyside6_addons-','pyside6_webengine-','pyside6_pdf-','pyside6-'))
        essential=name.startswith(('pyside6_essentials-','shiboken6-'))
        if not(extra or essential):
            continue
        for row in csv.reader(record.read_text(encoding='utf-8').splitlines()):
            path=(site/row[0]).resolve()
            if path.is_relative_to(runtime.resolve()):
                key=path.relative_to(runtime.resolve()).as_posix().casefold()
                (excluded if extra else protected).add(key)
    excluded-=protected
    previous = OUT/'paquete_compacto.json'
    cached = json.loads(previous.read_text(encoding='utf-8')) if previous.exists() else {}
    info = cached.get('runtime') if (OUT/'entorno.zip').exists() else None
    report={'runtime':info or compress(runtime,OUT/'entorno.zip',excluded),
            'app':compress(OUT/'app',OUT/'aplicacion.zip')}
    (OUT/'runtime.version').write_text(report['runtime']['sha256'],encoding='ascii')
    (OUT/'app.version').write_text(report['app']['sha256'],encoding='ascii')
    legacy=hashlib.sha256((OUT/'dependencias.json').read_bytes()).hexdigest()
    (OUT/'runtime.legacy-version').write_text(legacy,encoding='ascii')
    (OUT/'runtime.python-version').write_text('3.14.6',encoding='ascii')
    (OUT/'paquete_compacto.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__':
    main()
