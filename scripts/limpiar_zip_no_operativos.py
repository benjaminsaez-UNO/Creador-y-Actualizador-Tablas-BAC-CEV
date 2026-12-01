"""Retirar ZIP auxiliares; preservar respaldo verificado y biblioteca de Python."""
from pathlib import Path
import hashlib
import zipfile
import os

ROOT = Path(__file__).resolve().parents[1]


def checked(relative):
    path = ROOT/relative
    if not path.resolve().is_relative_to(ROOT.resolve()):
        raise ValueError('Ruta fuera del proyecto')
    text = os.path.abspath(path)
    return Path('\\\\?\\'+text) if os.name=='nt' and not text.startswith('\\\\?\\') else Path(text)


archive = checked('archivo_no_operativo/respaldo_antes_de_ordenar.zip')
destination = checked('archivo_no_operativo/respaldo_antes_de_ordenar')
if archive.exists():
    with zipfile.ZipFile(archive) as z:
        for entry in z.infolist():
            relative = Path(entry.filename)
            if relative.is_absolute() or relative.drive or '..' in relative.parts:
                raise ValueError('Entrada insegura en respaldo')
            target = destination/relative
            if entry.is_dir():
                target.mkdir(parents=True,exist_ok=True)
                continue
            data=z.read(entry)
            target.parent.mkdir(parents=True,exist_ok=True)
            if target.exists() and target.read_bytes()!=data:
                raise ValueError('Ya existe un respaldo distinto: no se sobrescribe')
            target.write_bytes(data)
            if hashlib.sha256(target.read_bytes()).digest()!=hashlib.sha256(data).digest():
                raise ValueError('El respaldo extraído no coincide')
    archive.unlink()
    print('Respaldo extraído y verificado; ZIP eliminado.')

for name in ['distribucion/Panel_SQL_Windows_x64.zip',
             'distribucion/Panel_SQL_Windows_x64.zip.sha256',
             'distribucion/python-3.14.6-embed-amd64.zip']:
    path=checked(name)
    if path.exists():
        size=path.stat().st_size
        path.unlink()
        print(f'Eliminado: {name} ({size} bytes)')
library=checked('distribucion/Panel_SQL_Windows/runtime/python314.zip')
assert library.is_file()
with zipfile.ZipFile(library) as z:
    assert z.testzip() is None
print('Biblioteca python314.zip conservada y verificada.')
