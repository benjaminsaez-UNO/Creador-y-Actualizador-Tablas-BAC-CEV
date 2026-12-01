"""Prueba de paquete reubicado con PATH sin Python y fuentes sintéticas, sin SQL."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile

from construir_portable import OUT, ROOT, filesystem_path


def main():
    test = Path(os.environ['PANEL_QA_ROOT']) if os.environ.get('PANEL_QA_ROOT') else Path(tempfile.mkdtemp(prefix='PanelSQL_QA_'))
    relocated = test/'Panel SQL prueba ñ'
    user = test/'usuario_local'
    if os.environ.get('PANEL_QA_RECUPERAR') == '1' and (user/'diagnostico.json').exists():
        save_report(user, relocated)
        return
    print('Reubicando paquete en:', relocated, flush=True)
    # En el mismo volumen, enlaces físicos aceleran la copia de las bibliotecas.
    # Son archivos regulares con nuevas rutas; no se depende de enlaces simbólicos.
    def copy_file(source, destination):
        if Path(destination).exists():
            if 'app' in Path(source).parts and not Path(source).samefile(destination):
                shutil.copy2(source, destination)
            return destination
        try:
            os.link(source, destination)
        except OSError:
            shutil.copy2(source, destination)
        return destination
    shutil.copytree(OUT, filesystem_path(relocated), dirs_exist_ok=True, copy_function=copy_file,
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    shutil.copy2(ROOT/'Panel.exe', filesystem_path(relocated/'Panel.exe'))
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PYTHON', 'SQL_TABLE_DB_', 'PANEL_'))}
    env.update(PATH=str(Path(os.environ['WINDIR'])/'System32'), PANEL_USER_DIR=str(user), QT_QPA_PLATFORM='offscreen')
    result = subprocess.run([str(relocated/'Panel.exe'), '--diagnostico'], env=env, timeout=90)
    if result.returncode:
        raise RuntimeError(f'Diagnóstico EXE fallido: revisar {user}')
    print('Lanzador EXE y entorno privado OK.', flush=True)
    root_env = env | {'PANEL_USER_DIR': str(test/'usuario_acceso_raiz')}
    root_result = subprocess.run([str(ROOT/'Panel.exe'), '--diagnostico'], env=root_env, timeout=90)
    if root_result.returncode:
        raise RuntimeError('El acceso único de la raíz no pudo iniciar su entorno privado.')
    root_report = json.loads((test/'usuario_acceso_raiz'/'diagnostico.json').read_text(encoding='utf-8'))
    assert root_report['procesos'] == 17 and root_report['conexion_sql_ejecutada'] is False
    assert (test/'usuario_acceso_raiz'/'runtime'/'python.exe').samefile(root_report['python_detectado'])
    print('Acceso único Panel.exe en la raíz OK.', flush=True)
    args = [str(relocated/'runtime/python.exe'), str(relocated/'app/iniciar_portable.py'),
            '--diagnostico', '--prueba-kernel', '--prueba-interfaz']
    result = subprocess.run(args, env=env, timeout=180, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if result.returncode:
        print(result.stdout[-2500:])
        print(result.stderr[-2500:])
        error = user/'error_arranque.log'
        if error.exists():
            print(error.read_text(encoding='utf-8')[-5000:])
        raise RuntimeError(f'Validación runtime fallida. Evidencia conservada en {test}')
    save_report(user, relocated)


def save_report(user, relocated):
    report = json.loads((user/'diagnostico.json').read_text(encoding='utf-8'))
    assert report['procesos'] == report['interfaz_procesos'] == 17
    assert report['kernel_y_motor_sintetico'] == 'OK'
    assert report['conexion_sql_ejecutada'] is False
    assert (user/'runtime/python.exe').samefile(report['python_detectado'])
    assert Path(report['credenciales']).is_relative_to(user)
    assert not (user/'.env').exists()
    report['paquete_reubicado'] = str(relocated)
    report['path_sin_python_instalado'] = True
    output = ROOT/'distribucion'
    (output/'verificacion_portable.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    shutil.copy2(user/'panel.png', output/'panel_portable.png')
    print('Verificación completa OK. Evidencia:', output/'verificacion_portable.json', flush=True)


if __name__ == '__main__':
    main()
