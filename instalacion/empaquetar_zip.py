"""Crear ZIP de distribución; excluir cachés y configuración de usuarios."""
from construir_portable import OUT, ROOT
from pathlib import Path
import hashlib
import json
import zipfile

report = ROOT/'distribucion/verificacion_portable.json'
if not report.exists() or json.loads(report.read_text(encoding='utf-8')).get('kernel_y_motor_sintetico') != 'OK':
    raise RuntimeError('Falta completar la validación del runtime antes de distribuir.')
files = [p for p in OUT.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc' and p.name != 'archivos.sha256']
for p in files:
    if p.name in {'.env', '.sql_table_ui.json'}:
        raise RuntimeError('El paquete contiene configuración personal')
manifest = []
with (ROOT/'Panel.exe').open('rb') as h:
    manifest.append(hashlib.file_digest(h, 'sha256').hexdigest()+'  Panel.exe')
for p in files:
    with p.open('rb') as h:
        manifest.append(hashlib.file_digest(h, 'sha256').hexdigest()+'  '+p.relative_to(OUT).as_posix())
(OUT/'archivos.sha256').write_text('\n'.join(manifest)+'\n', encoding='utf-8')
target = OUT.parent/'Panel_SQL_Windows_x64.zip'
with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=1) as z:
    z.write(ROOT/'Panel.exe', 'Panel_SQL_Windows/Panel.exe')
    for p in files + [OUT/'archivos.sha256']:
        z.write(p, 'Panel_SQL_Windows/'+p.relative_to(OUT).as_posix())
with target.open('rb') as h:
    checksum = hashlib.file_digest(h, 'sha256').hexdigest()
(OUT.parent/'Panel_SQL_Windows_x64.zip.sha256').write_text(checksum+'  '+target.name+'\n', encoding='utf-8')
print('ZIP listo:', target, '| MB:', round(target.stat().st_size/1024**2,1), flush=True)
