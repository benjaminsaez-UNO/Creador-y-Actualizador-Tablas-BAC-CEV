import sys as _sys_rutas
from pathlib import Path as _Path_rutas
_raiz_rutas = _Path_rutas(__file__).resolve().parents[1]
_sys_rutas.path.insert(0, str(_raiz_rutas))
_sys_rutas.path.insert(0, str(_raiz_rutas / 'motor'))
from rutas_proyecto import notebook_path
"""Ejecuta los notebooks reales con kernels limpios y conserva outputs agregados."""
from pathlib import Path
import argparse
import os
import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description='Verificación de notebooks; SQL desactivado por defecto.')
parser.add_argument('--con-sql',action='store_true',help='Ejecutar también la carga real PostgreSQL configurada.')
args = parser.parse_args()
os.environ['HISTORICOS_CARGAR_SQL'] = '1' if args.con_sql else '0'
for kind in ['pafe','modpafe']:
    path = notebook_path(f'historico_{kind}.ipynb')
    notebook = nbformat.read(path,as_version=4)
    print(f'Ejecutando {path.name} desde kernel limpio...',flush=True)
    try:
        NotebookClient(notebook,timeout=900,kernel_name='python3',resources={'metadata':{'path':str(ROOT)}}).execute()
    finally:
        nbformat.write(notebook,path)
    print(f'OK: {path.name}',flush=True)
