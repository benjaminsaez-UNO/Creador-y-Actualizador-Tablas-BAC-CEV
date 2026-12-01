"""Preparar un inventario verificable de pruebas descartables; no elimina archivos."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SALIDAS = ROOT / 'outputs'
DIRECTORIOS = (
    'benefits_pytest_ae2a4802c28b4937b997b97a4c6e7e12', 'cod51_tests', 'credential_tests',
    'exclusion_auxiliares_qa', 'hp_test', 'pruebas_historicos', 'ptsql_0d08e8', 'ptsql_32a4bd',
    'ptsql_9c13fb', 'pytest_modpafe_20261026', 'pytest_reportes_dbee8838181146389efb47df8d53ab35',
    'q', 'rutas_portable_qa', 'ampliacion_beneficios/validacion_portable',
    'orden_beneficios/validacion_portable', 'auxiliares_legacy_beneficios/validacion_portable',
    'actualizacion_cruces/espera_qa',
    'actualizacion_cruces/jupyter_config', 'actualizacion_cruces/jupyter_runtime',
)
ARCHIVOS = (
    'conexion_env_ui.png', 'conexion_env_ui_1120.png', 'conexion_env_ui_1320.png',
    'actualizacion_cruces/gui_preferencias.json', 'actualizacion_cruces/panel.png',
    'actualizacion_cruces/revision_en_panel.png', 'actualizacion_cruces/espera_en_panel.png',
    'actualizacion_cruces/gui_consola.txt', 'actualizacion_cruces/gui_resumen.txt',
    'actualizacion_cruces/gui_resumen_espera.txt',
    'actualizacion_cruces/notebook_sintetico.ipynb',
    'sql_qa/configuracion_pafe_1120x760.png', 'sql_qa/configuracion_pafe_1320x860.png',
    'sql_qa/interfaz_pafe_1120x760.png', 'sql_qa/interfaz_pafe_1320x860.png',
)


def huella(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def dentro(path):
    if not path.resolve().is_relative_to(SALIDAS.resolve()) or path.resolve() == SALIDAS.resolve():
        raise ValueError(f'Ruta fuera del alcance: {path}')
    if path.is_symlink() or path.is_junction():
        raise ValueError(f'No se admite un enlace en la limpieza: {path}')


def motivo(path):
    relative = path.relative_to(SALIDAS).as_posix()
    if 'validacion_portable' in relative or relative == 'exclusion_auxiliares_qa':
        return 'Copia aislada del motor usada para QA; la aplicación y el empaquetador usan motor/ y procesos/ de la raíz.'
    if relative in {'q', 'rutas_portable_qa'}:
        return 'Aplicación y perfil ficticios para diagnóstico portable; Panel.exe usa distribucion/ y el perfil local del operador.'
    if relative.startswith('actualizacion_cruces/'):
        return 'Archivo generado por verificar_actualizacion_cruces_ui.py o una revisión local; los respaldos y reportes de validación se conservan.'
    if path.suffix == '.png':
        return 'Captura de pruebas de interfaz; no es un recurso de assets/ ni entrada de ningún actualizador.'
    return 'Directorio de fixtures y temporales de pytest; las pruebas generan sus propios archivos y no es una fuente operativa.'


def main():
    folder = ROOT / 'logs/MANTENIMIENTO/limpieza_outputs' / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    folder.mkdir(parents=True)
    candidates = [SALIDAS / name for name in (*DIRECTORIOS, *ARCHIVOS)]
    candidates += list((SALIDAS / 'actualizacion_cruces').glob('*.log'))
    plan = dict(raiz=str(ROOT), carpeta_informe=str(folder), candidatos=[], conservados=[], copiar_antes=[])
    for path in candidates:
        if not path.exists():
            continue
        dentro(path)
        if path.is_dir():
            for child in path.rglob('*'):
                dentro(child)
        files = [p for p in path.rglob('*') if p.is_file()] if path.is_dir() else [path]
        records = []
        for file in files:
            record = dict(ruta=str(file), bytes=file.stat().st_size, sha256=huella(file))
            records.append(record)
            if (file.suffix == '.log' or file.name.startswith(('gui_consola', 'gui_resumen', 'diagnostico'))
                    or ('logs' in file.parts and file.suffix == '.json')):
                # Mantener cortas las rutas del informe en PowerShell/OneDrive.
                nombre = f'{len(plan["copiar_antes"]) + 1:03d}_{file.stem[:16]}{file.suffix}'
                destination = folder / 'evidencias' / nombre
                plan['copiar_antes'].append(dict(**record, destino=str(destination)))
        plan['candidatos'].append(dict(ruta=str(path), directorio=path.is_dir(), archivos=records, motivo=motivo(path)))
    targets = [Path(item['ruta']) for item in plan['candidatos']]
    for file in SALIDAS.rglob('*'):
        if file.is_file() and not any(file == p or file.is_relative_to(p) for p in targets):
            plan['conservados'].append(dict(ruta=str(file), bytes=file.stat().st_size, sha256=huella(file)))
    for name in ('.env', '.sql_table_ui.json', 'Panel.exe',
                 'distribucion/Panel_SQL_Windows/entorno.zip',
                 'distribucion/Panel_SQL_Windows/aplicacion.zip',
                 'distribucion/Panel_SQL_Windows/app.version'):
        file = ROOT / name
        if file.is_file():
            plan['conservados'].append(dict(ruta=str(file), bytes=file.stat().st_size, sha256=huella(file)))
    plan['resumen'] = dict(objetivos=len(targets), archivos=sum(len(c['archivos']) for c in plan['candidatos']),
                          bytes=sum(f['bytes'] for c in plan['candidatos'] for f in c['archivos']),
                          archivos_operativos_conservados=len(plan['conservados']),
                          evidencia_a_conservar=len(plan['copiar_antes']))
    target = folder / 'plan.json'
    target.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(dict(plan=str(target), **plan['resumen']), ensure_ascii=True))


if __name__ == '__main__':
    main()
