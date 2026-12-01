"""Arranque por usuario del paquete Windows, sin instalar Python en el sistema."""
from pathlib import Path
import json
import os
import shutil
import sys
import traceback
import subprocess
import hashlib


def main():
    bundled = Path(__file__).resolve().parent
    package = Path(os.environ.get('PANEL_DISTRIBUTION_ROOT', str(bundled.parent)))
    sys.path.insert(0, str(bundled/'motor'))
    from rutas_datos import find_shared_root
    shared = find_shared_root(package)
    os.environ['PANEL_SHARED_ROOT'] = str(shared)
    location = json.loads((bundled/'ubicaciones.json').read_text(encoding='utf-8'))
    os.environ['PANEL_SOURCE_PROJECT_ROOT'] = str(shared/location['proyecto_relativo'])
    user = Path(os.environ.get('PANEL_USER_DIR', str(Path(os.environ['LOCALAPPDATA'])/'UnoAFP'/'PanelSQL')))
    workspace = user/'trabajo'
    user.mkdir(parents=True, exist_ok=True)
    workspace.mkdir(exist_ok=True)
    runtime = Path(os.environ.get('PANEL_RUNTIME_DIR', str(Path(sys.executable).parent)))
    if not (runtime/'python.exe').is_file():
        raise RuntimeError('Abrir el Panel.exe de la carpeta compartida.')
    # Sólo código/recursos: conservar logs, credenciales y resultados del operador.
    for directory in ['motor', 'src', 'procesos', 'assets']:
        shutil.copytree(bundled/directory, workspace/directory, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*_ejecutado.ipynb', '*.log'))
    shutil.copy2(bundled/'run_gui.py', workspace/'run_gui.py')
    for name in ['logs', 'outputs']:
        (workspace/name).mkdir(exist_ok=True)
    python = runtime/'python.exe'
    kernels = user/'jupyter'/'kernels'/'python3'
    kernels.mkdir(parents=True, exist_ok=True)
    spec = {'argv': [str(python), '-m', 'ipykernel_launcher', '-f', '{connection_file}'],
            'display_name': 'Python (Panel SQL)', 'language': 'python'}
    (kernels/'kernel.json').write_text(json.dumps(spec), encoding='utf-8')
    os.environ.update(PANEL_USER_DIR=str(user), PANEL_PROJECT_ROOT=str(workspace),
                      PANEL_PYTHON=str(python), JUPYTER_PATH=str(user/'jupyter'),
                      JUPYTER_CONFIG_DIR=str(user/'jupyter_config'),
                      JUPYTER_RUNTIME_DIR=str(user/'jupyter_runtime'), PYTHONNOUSERSITE='1')
    os.chdir(workspace)
    sys.path[:0] = [str(workspace/'motor'), str(workspace)]
    if '--diagnostico' in sys.argv:
        import sqlalchemy as sa
        def no_sql(*args, **kwargs):
            raise RuntimeError('El diagnóstico no permite conectar a SQL')
        sa.create_engine = no_sql
        from src.sql_table_creator_ui.app import discover_notebooks, DEFAULT_PYTHON, CONFIG_FILE
        from db_config import ENV_FILE
        import pandas, psycopg2, openpyxl, xlrd, pyarrow, nbconvert, nbclient, ipykernel, PySide6
        report = {'estado': 'OK', 'python': str(python), 'python_detectado': str(DEFAULT_PYTHON),
                  'version_python': sys.version, 'procesos': len(discover_notebooks(workspace)),
                  'preferencias': str(CONFIG_FILE), 'credenciales': str(ENV_FILE),
                  'directorio_trabajo': str(workspace), 'conexion_sql_ejecutada': False}
        report['biblioteca_compartida'] = str(shared)
        if '--prueba-kernel' in sys.argv:
            from nbclient import NotebookClient
            import nbformat
            test_code = '''import sqlalchemy as sa
def no_sql(*args, **kwargs):
    raise RuntimeError('La prueba no permite SQL')
sa.create_engine = no_sql
from pathlib import Path
from openpyxl import Workbook
from historico_cod51 import prepare
folder = Path('prueba_sintetica')
folder.mkdir(exist_ok=True)
w = Workbook()
s = w.active
s.title = 'REVISION'
s.append(['Periodo','RUN beneficiario','DV','Fecha de solicitud','Ap. Paterno','Ap. Materno','Nombres','Rut AFP','DV','Causal Inconsistencia','Tipo de beneficio','Causal Inconsistencia 2','Tipo de beneficio 2','Alertas','Obs','Obs_2','Reproceso'])
s.append(['202609','123456','K','0','PRUEBA','CONTROL','DEMO','112233','3',74,10,'Descripción','BAC',1,'Solo alerta',None,'NO'])
w.save(folder/'reportcod51202610.xlsx')
w.close()
result = prepare(folder, folder/'salida')
assert result['filas_vigentes'] == 1 and result['conexion_sql_ejecutada'] is False
print('KERNEL_Y_MOTOR_LOCAL_OK')
'''
            notebook = nbformat.v4.new_notebook(cells=[nbformat.v4.new_code_cell(test_code)])
            NotebookClient(notebook, kernel_name='python3', timeout=90,
                           resources={'metadata': {'path': str(workspace)}}).execute()
            report['kernel_y_motor_sintetico'] = 'OK'
        if '--prueba-interfaz' in sys.argv:
            from PySide6.QtWidgets import QApplication
            from PySide6.QtGui import QFontDatabase
            from src.sql_table_creator_ui.app import MainWindow
            app = QApplication.instance() or QApplication([])
            if 'Segoe UI' not in QFontDatabase.families():
                for name in ['segoeui.ttf', 'segoeuib.ttf', 'consola.ttf']:
                    QFontDatabase.addApplicationFont(str(Path(os.environ['WINDIR'])/'Fonts'/name))
            window = MainWindow()
            window.show()
            app.processEvents()
            window.grab().save(str(user/'panel.png'))
            report['interfaz_procesos'] = window.task_list.count()
            window.log_timer.stop()
            window.close()
            app.processEvents()
        (user/'diagnostico.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        return 0
    from src.sql_table_creator_ui.app import main as gui
    gui()
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception:
        user = Path(os.environ.get('PANEL_USER_DIR', str(Path(os.environ['LOCALAPPDATA'])/'UnoAFP'/'PanelSQL')))
        user.mkdir(parents=True, exist_ok=True)
        (user/'error_arranque.log').write_text(traceback.format_exc(), encoding='utf-8')
        # No muestra credenciales ni errores SQL: sólo la ubicación del diagnóstico.
        if '--diagnostico' not in sys.argv:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, f'No se pudo iniciar el panel. Revisar {user / "error_arranque.log"}', 'Panel SQL', 16)
        raise SystemExit(1)
