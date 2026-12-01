"""Actualiza sólo el motor de beneficios y sus notebooks en el ZIP operativo."""
from pathlib import Path
import hashlib
import json
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'distribucion/Panel_SQL_Windows'
FILES = ['motor/historicos_beneficios.py', 'motor/beneficios_columnas.json',
         'motor/beneficios_esquema.py', 'motor/beneficios_orden_agosto.json',
         'procesos/beneficios/historico_vejez_excel.ipynb',
         'procesos/beneficios/historico_invalidez_excel.ipynb']


def main():
    archive = PACKAGE / 'aplicacion.zip'
    original = hashlib.sha256(archive.read_bytes()).hexdigest()
    if (PACKAGE / 'app.version').read_text(encoding='ascii').strip() != original:
        raise ValueError('La huella del paquete actual no coincide con app.version')
    backup = ROOT / 'outputs/ampliacion_beneficios/respaldo_portable' / original[:16]
    backup.mkdir(parents=True, exist_ok=True)
    for name in ('aplicacion.zip', 'app.version', 'paquete_compacto.json'):
        target = backup / name
        if not target.exists():
            shutil.copy2(PACKAGE / name, target)
    temporary = archive.with_suffix('.beneficios.tmp')
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as destination:
        for info in source.infolist():
            if info.filename not in FILES:
                destination.writestr(info, source.read(info.filename))
        for name in FILES:
            destination.write(ROOT / name, name)
    with zipfile.ZipFile(temporary) as check:
        if check.testzip() is not None:
            raise ValueError('Falló la comprobación del ZIP actualizado')
        for name in FILES:
            if check.read(name) != (ROOT / name).read_bytes():
                raise ValueError('El paquete no coincide con el código validado: ' + name)
        count = len(check.infolist())
        size = sum(i.file_size for i in check.infolist())
    digest = hashlib.sha256(temporary.read_bytes()).hexdigest()
    temporary.replace(archive)
    (PACKAGE / 'app.version').write_text(digest, encoding='ascii')
    report = json.loads((PACKAGE / 'paquete_compacto.json').read_text(encoding='utf-8'))
    report['app'] = dict(archivos=count, bytes_extraidos=size, bytes_comprimidos=archive.stat().st_size, sha256=digest)
    (PACKAGE / 'paquete_compacto.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(dict(archivos_actualizados=FILES, sha256=digest, respaldo=str(backup)), ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
