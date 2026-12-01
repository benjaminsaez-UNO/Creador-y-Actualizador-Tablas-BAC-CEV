"""Construir distribución Windows con Python privado; no ejecutar cargas SQL."""
from pathlib import Path
import hashlib
import json
import ast
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'motor'))
def filesystem_path(path):
    path = os.path.abspath(path)
    return Path('\\\\?\\' + path) if os.name == 'nt' and not path.startswith('\\\\?\\') else Path(path)

OUT = filesystem_path(ROOT / 'distribucion' / 'Panel_SQL_Windows')
PYTHON_VERSION = '3.14.6'
URL = f'https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip'


def configure_notebook(path, clean=False):
    data = json.loads(path.read_text(encoding='utf-8'))
    if clean:
        data.get('metadata', {}).pop('widgets', None)
    for cell in data['cells']:
        if cell['cell_type'] != 'code':
            continue
        if clean:
            cell['execution_count'] = None
            cell['outputs'] = []
        source = ''.join(cell['source'])
        source = source.replace("INPUT_FOLDER = os.environ.get('PANEL_INPUT_FOLDER', INPUT_FOLDER)",
                                "from rutas_datos import resolve_shared_path\nINPUT_FOLDER = str(resolve_shared_path(os.environ.get('PANEL_INPUT_FOLDER', INPUT_FOLDER)))")
        source = source.replace('BASE_PROYECTO / "entradas/pafe"', 'source_project_root() / "entradas/pafe"')
        source = source.replace('BASE_PROYECTO / "entradas/modpafe"', 'source_project_root() / "entradas/modpafe"')
        if 'RUTA_HISTORICOS =' in source:
            source = 'from rutas_datos import resolve_shared_path, source_project_root\n' + source
            tree = ast.parse(source)
            lines = source.splitlines(keepends=True)
            names = {'RUTA_HISTORICOS','ARCHIVO_HISTORICO_PAFE','ARCHIVO_HISTORICO_MODPAFE','RUTA_TXT_PAFE','RUTA_TXT_MODPAFE'}
            for node in reversed(tree.body):
                if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in node.targets):
                    name = node.targets[0].id
                    if name+' = resolve_shared_path('+name+')' not in source:
                        lines.insert(node.end_lineno, name+' = resolve_shared_path('+name+')\n')
            source = ''.join(lines)
        cell['source'] = source.splitlines(keepends=True)
        if 'INPUT_FOLDER = str(resolve_shared_path(' in source:
            continue
        if "os.environ.get('PANEL_INPUT_FOLDER', INPUT_FOLDER)" in source:
            continue
        tree = ast.parse(source)
        lines = source.splitlines(keepends=True)
        positions = [node.end_lineno for node in tree.body if isinstance(node, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == 'INPUT_FOLDER' for t in node.targets)]
        for position in reversed(positions):
            lines.insert(position, "INPUT_FOLDER = os.environ.get('PANEL_INPUT_FOLDER', INPUT_FOLDER)\n")
        cell['source'] = lines
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    archive = OUT.parent / f'python-{PYTHON_VERSION}-embed-amd64.zip'
    runtime = OUT / 'runtime'
    if not runtime.exists() and (OUT/'entorno.zip').exists():
        import tempfile
        runtime = filesystem_path(Path(tempfile.gettempdir())/'PanelSQL_build_runtime314')
        if not (runtime/'python.exe').exists():
            runtime.mkdir(parents=True,exist_ok=True)
            with zipfile.ZipFile(OUT/'entorno.zip') as z:
                z.extractall(runtime)
    if not (runtime/'python.exe').exists() and not archive.exists():
        print('Descargando Python oficial:', URL, flush=True)
        urllib.request.urlretrieve(URL, archive)
    runtime.mkdir(exist_ok=True)
    if not (runtime / 'python.exe').exists():
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                target = (runtime / name).resolve()
                if not target.is_relative_to(runtime.resolve()):
                    raise ValueError('Ruta inválida en runtime')
            z.extractall(runtime)
    (runtime / 'python314._pth').write_text('python314.zip\n.\nLib/site-packages\n../app\n../app/motor\nimport site\n', encoding='utf-8')
    packages = runtime / 'Lib' / 'site-packages'
    packages.mkdir(parents=True, exist_ok=True)
    if not (OUT / 'dependencias.json').exists():
        lock = ROOT/'instalacion/requirements_portable.lock.txt'
        requirements = lock if lock.exists() else ROOT/'instalacion/requirements_portable.txt'
        subprocess.run([sys.executable, '-m', 'pip', 'install', '--only-binary=:all:',
                        '--target', str(packages), '-r', str(requirements)], check=True)
        result = subprocess.check_output([sys.executable, '-m', 'pip', 'list', '--path', str(packages), '--format=json'])
        (OUT / 'dependencias.json').write_bytes(result)
    app = OUT / 'app'
    from rutas_datos import find_shared_root
    shared = find_shared_root(ROOT)
    app.mkdir(exist_ok=True)
    (app/'ubicaciones.json').write_text(json.dumps({'proyecto_relativo': ROOT.relative_to(shared).as_posix()}, ensure_ascii=False), encoding='utf-8')
    for directory in ['motor', 'src', 'procesos', 'assets']:
        shutil.copytree(ROOT / directory, app / directory, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*_ejecutado.ipynb', '*.log'))
    for filename in ['run_gui.py', 'iniciar_portable.py']:
        shutil.copy2(ROOT/'scripts'/filename if filename == 'run_gui.py' else ROOT/'instalacion'/filename, app / filename)
    # La copia distribuida no retiene resultados de ejecución de los cuadernos.
    for path in (app/'procesos').rglob('*.ipynb'):
        configure_notebook(path, clean=True)
    (packages/'sitecustomize.py').write_text(
        'import os,sys\nfrom pathlib import Path\np=os.environ.get("PANEL_PROJECT_ROOT")\n'
        'if p and (Path(p)/"motor"/"db_config.py").is_file():\n'
        '    sys.path[:0]=[str(Path(p)/"motor"),p]\n', encoding='utf-8')
    compiler = Path('C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe')
    # El compilador .NET clásico necesita una ruta corta convencional.
    import tempfile
    with tempfile.TemporaryDirectory(prefix='panel_sql_exe_') as temp:
        executable = Path(temp)/'Panel.exe'
        subprocess.run([str(compiler), '/nologo', '/target:winexe', '/platform:x64',
                    '/reference:System.Windows.Forms.dll', '/reference:System.IO.Compression.dll',
                    '/reference:System.IO.Compression.FileSystem.dll', f'/out:{executable}',
                    str(ROOT/'instalacion/PanelLauncher.cs')], check=True)
        shutil.copy2(executable, ROOT/'Panel.exe')
    # Un solo acceso de usuario en la raíz. El runtime queda en su carpeta técnica.
    (OUT/'Panel.exe').unlink(missing_ok=True)
    (OUT/'archivos.sha256').unlink(missing_ok=True)  # Manifiesto del ZIP anterior.
    previous = json.loads((OUT/'paquete.json').read_text(encoding='utf-8')) if (OUT/'paquete.json').exists() else {}
    if archive.exists():
        with archive.open('rb') as handle:
            runtime_sha = hashlib.file_digest(handle, 'sha256').hexdigest()
    else:
        runtime_sha = previous.get('sha256_runtime_zip')
    metadata = {'python': PYTHON_VERSION, 'fuente_python': URL,
                'sha256_runtime_zip': runtime_sha,
                'procesos': len(list((app/'procesos').rglob('*.ipynb'))),
                'incluye_credenciales': False}
    (OUT/'paquete.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
    shutil.copy2(ROOT/'instalacion/LEEME_PORTABLE.txt', OUT/'LEEME.txt')
    from compactar_paquete import main as compact
    os.environ['PANEL_BUILD_RUNTIME']=str(runtime)
    compact()
    # Los paquetes comprimidos son la distribución operativa. Evitar miles de
    # archivos sueltos que OneDrive descargaría otra vez en cada equipo.
    for name in ['entorno.zip','aplicacion.zip']:
        with zipfile.ZipFile(OUT/name) as z:
            if z.testzip() is not None:
                raise RuntimeError('Paquete compacto dañado: no se retiran los archivos fuente.')
    from retirar_descomprimidos import main as retirar
    retirar()
    print('Paquete construido:', OUT, flush=True)


if __name__ == '__main__':
    main()
