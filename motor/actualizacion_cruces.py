"""Lote TXT de cruces: selección previa por período y ejecución de motores vigentes."""
from __future__ import annotations

import argparse
import ast
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sys
import traceback
import uuid
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rutas_datos import resolve_shared_path
from db_config import get_database_config
from historial_logs import RegistroEjecucion, salida_con_log


@dataclass(frozen=True)
class Proceso:
    ruta: str
    nombre: str
    sonda_o_taps: bool = False


PROCESOS = (
    Proceso('sonda/anualidad_bac_sonda.ipynb', 'Anualidad BAC SONDA', True),
    Proceso('sonda/calculo_cev_sonda.ipynb', 'Cálculo CEV SONDA', True),
    Proceso('sonda/potenciales_sonda.ipynb', 'Potenciales SONDA', True),
    Proceso('beneficios/historico_bac_txt.ipynb', 'Histórico BAC'),
    Proceso('beneficios/historico_cev_txt.ipynb', 'Histórico CEV'),
    Proceso('beneficios/historico_penspotben_txt.ipynb', 'Histórico PENSPOTBEN TXT'),
    Proceso('cotizaciones/historico_cotizaciones_informadas_txt.ipynb', 'Histórico Cotizaciones Informadas TXT'),
    Proceso('sonda/historico_cotizaciones_sonda_txt.ipynb', 'Histórico Cotizaciones SONDA TXT'),
    Proceso('beneficios/historico_no_concesiones_txt.ipynb', 'Histórico No Concesiones'),
    Proceso('beneficios/historico_taps_txt.ipynb', 'Histórico TAPS', True),
    Proceso('cod51/cod51_respuestas_txt.ipynb', 'COD51 Respuestas TXT'),
)


def validar_periodo(value):
    value = str(value).strip()
    if not re.fullmatch(r'20\d{2}(0[1-9]|1[0-2])', value):
        raise ValueError('El período debe tener formato AAAAMM, por ejemplo 202612.')
    return value


def mover_periodo(periodo, meses):
    periodo = validar_periodo(periodo)
    total = int(periodo[:4]) * 12 + int(periodo[4:]) - 1 + meses
    year, month = divmod(total, 12)
    return validar_periodo(f'{year:04d}{month + 1:02d}')


def mes_actual():
    return datetime.now(ZoneInfo('America/Santiago')).strftime('%Y%m')


def leer_estado(path, inicial=None):
    if path.exists():
        try:
            state = json.loads(path.read_text(encoding='utf-8'))
            validar_periodo(state['periodo_proceso'])
            if state.get('version') != 1 or not isinstance(state['periodos'], dict):
                raise ValueError('Estructura desconocida')
            last = state.get('ultima_ejecucion')
            if last is not None:
                validar_periodo(last['periodo'])
                if last['estado'] not in {'en_curso', 'completo', 'incompleto', 'espera_periodo'}:
                    raise ValueError('Estado de ejecución desconocido')
            return state
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f'No se pudo leer el seguimiento mensual: {path}. Conservar el archivo para revisión.') from exc
    return dict(version=1, periodo_proceso=validar_periodo(inicial or mes_actual()), periodos={})


def guardar_estado(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def huella_archivos(item):
    """Identificar exactamente los archivos de una carga ya confirmada en este ciclo."""
    digest = hashlib.sha256()
    for value in sorted(item['archivos']):
        path = Path(value)
        digest.update(str(path.resolve()).encode('utf-8'))
        digest.update(b'\0')
        with path.open('rb') as handle:
            digest.update(hashlib.file_digest(handle, 'sha256').digest())
    return digest.hexdigest()


def huella_destino(root, item):
    config = get_database_config()
    # La clave no se registra ni participa en la identificación del destino.
    destino = {key: config[key] for key in ('SQL_TABLE_DB_HOST', 'SQL_TABLE_DB_PORT',
                                           'SQL_TABLE_DB_NAME', 'SQL_TABLE_DB_USER')}
    digest = hashlib.sha256(json.dumps(destino, sort_keys=True).encode('utf-8'))
    digest.update(fuente(root / 'procesos' / item['ruta']).encode('utf-8'))
    return digest.hexdigest()


def fuente(path):
    data = json.loads(path.read_text(encoding='utf-8'))
    return '\n'.join(''.join(c['source']) for c in data['cells'] if c['cell_type'] == 'code')


def contexto_seleccion(path):
    """Leer sólo constantes y selectores; nunca importar ni conectar a SQL."""
    tree = ast.parse(fuente(path), filename=str(path))
    ns = {'Path': Path, 're': re}
    constants = {'INPUT_FOLDER', 'TXT_EXTENSIONS', 'FILE_PREFIXES', 'DEFAULT_YEAR_IF_MISSING'}
    functions = {'extract_period_from_filename', 'list_txt_files', 'list_current_period_files'}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in constants:
                    try:
                        ns[target.id] = ast.literal_eval(node.value)
                    except (ValueError, TypeError):
                        pass  # Ignorar las asignaciones dinámicas, no ejecutarlas.
        elif isinstance(node, ast.FunctionDef) and node.name in functions:
            exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), ns)
    if not constants.intersection(ns) or 'extract_period_from_filename' not in ns:
        raise ValueError('El proceso no contiene los selectores TXT esperados.')
    return ns


def periodo_archivo(ns, path):
    return str(ns['extract_period_from_filename'](path.name) or '').replace('-', '')


def revisar(root, sonda, historicos, carpetas=None):
    sonda, historicos = validar_periodo(sonda), validar_periodo(historicos)
    resultados = []
    for proceso in PROCESOS:
        item = dict(proceso=proceso.nombre, ruta=proceso.ruta,
                    periodo=sonda if proceso.sonda_o_taps else historicos,
                    carpeta='', archivos=[], reciente='', estado='faltante', motivo='')
        try:
            path = root / 'procesos' / proceso.ruta
            ns = contexto_seleccion(path)
            override = (carpetas or {}).get(path.stem)
            folder = resolve_shared_path(override or ns['INPUT_FOLDER'], anchor=root)
            item['carpeta'] = str(folder)
            if not folder.is_dir():
                raise FileNotFoundError(f'Carpeta no disponible: {folder}')
            # Usar las extensiones y los nombres admitidos por el proceso original.
            if 'list_current_period_files' in ns:
                files = ns['list_current_period_files'](str(folder), item['periodo'])
            else:
                files = [p for p in ns['list_txt_files'](str(folder))
                         if periodo_archivo(ns, p) == item['periodo']]
            item['archivos'] = [str(p) for p in files]
            recientes = [p for p in folder.iterdir() if p.is_file()
                         and p.suffix.lower() in ns['TXT_EXTENSIONS']
                         and not p.name.startswith('~$') and periodo_archivo(ns, p)]
            if recientes:
                recent = max(recientes, key=lambda p: p.stat().st_mtime)
                item['reciente'] = f'{recent.name} (período {periodo_archivo(ns, recent)})'
            if not files:
                raise FileNotFoundError(f'No hay TXT compatible del período {item["periodo"]}')
            empty = [p.name for p in files if p.stat().st_size == 0]
            if empty:
                raise ValueError('Archivos vacíos: ' + ', '.join(empty))
            item.update(estado='disponible', motivo='Archivos del período encontrados')
        except Exception as exc:
            item['motivo'] = str(exc)
        resultados.append(item)
    return resultados


class Errores(logging.Handler):
    def __init__(self):
        super().__init__(logging.ERROR)
        self.mensajes = []

    def emit(self, record):
        self.mensajes.append(record.getMessage())


def cargar_motor(path):
    """Cargar definiciones del notebook, sin invocar automáticamente su ETL."""
    tree = ast.parse(fuente(path), filename=str(path))
    # Dos notebooks tienen main() sin guardia. Los otros usan __name__.
    tree.body = [n for n in tree.body if not (
        isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
        and isinstance(n.value.func, ast.Name) and n.value.func.id == 'main')]
    ns = {'__name__': 'lote_cruces', '__file__': str(path)}
    exec(compile(tree, str(path), 'exec'), ns)
    return ns


def _ejecutar_proceso(root, item):
    """Reusar el código del notebook sin ejecutar su llamada automática a main."""
    import resumen_archivos

    path = root / 'procesos' / item['ruta']
    previous = {key: os.environ.get(key) for key in ('PANEL_INPUT_FOLDER', 'COD51_INPUT_FOLDER')}
    base = resumen_archivos.ResumenArchivos
    summaries = []

    class Seguimiento(base):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            summaries.append(self)

    handler = Errores()
    logger = None
    try:
        for key in previous:
            os.environ[key] = item['carpeta']
        ns = cargar_motor(path)
        ns.update(CURRENT_PERIOD_OVERRIDE=item['periodo'], LOAD_ALL_PERIODS=False)
        allowed = {Path(p).resolve() for p in item['archivos']}
        if 'list_txt_files' in ns:
            original = ns['list_txt_files']
            ns['list_txt_files'] = lambda folder: [p for p in original(folder)
                                                  if p.resolve() in allowed and periodo_archivo(ns, p) == item['periodo']]
        if 'list_current_period_files' in ns:
            original_current = ns['list_current_period_files']
            ns['list_current_period_files'] = lambda folder, period: [p for p in original_current(folder, period)
                                                                      if p.resolve() in allowed]
        logger = ns['logger']
        logger.addHandler(handler)
        resumen_archivos.ResumenArchivos = Seguimiento
        ns['main']()
        files = {name: value for summary in summaries for name, value in summary.archivos.items()}
        if handler.mensajes:
            raise RuntimeError('; '.join(handler.mensajes))
        if not files or any(state in {'error', 'pendiente'} or reason == 'sin filas válidas'
                            for state, reason in files.values()):
            raise RuntimeError('Hay archivos sin carga confirmada; revisar el detalle del proceso.')
        if not any(state == 'cargado' or 'existente en SQL' in reason
                   for state, reason in files.values()):
            raise RuntimeError('No hay carga confirmada ni período previamente cargado en SQL.')
        return dict(estado='correcto', motivo='; '.join(f'{name}: {state} ({reason})'
                                                     for name, (state, reason) in files.items()))
    finally:
        resumen_archivos.ResumenArchivos = base
        if logger is not None:
            logger.removeHandler(handler)
            for log_handler in logger.handlers[:]:
                log_handler.close()
                logger.removeHandler(log_handler)
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def ejecutar_proceso(root, item):
    record = RegistroEjecucion.crear(Path(item['ruta']).stem, periodo=item['periodo'],
                                    entrada=item['carpeta'], modo='componente_cruces')
    previous = {key: os.environ.get(key) for key in ('PANEL_LOG_FILE', 'COD51_LOG_FILE')}
    print(f'Log individual: {record.log}', flush=True)
    try:
        for key in previous:
            os.environ[key] = str(record.log)
        with salida_con_log(record.consola):
            result = _ejecutar_proceso(root, item)
        record.finalizar(result['estado'], result['motivo'])
        return result
    except BaseException as exc:
        record.finalizar('INTERRUMPIDO' if isinstance(exc, (KeyboardInterrupt, SystemExit)) else 'ERROR', str(exc))
        raise
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class Tee:
    def __init__(self, console, log):
        self.console, self.log = console, log

    def write(self, value):
        self.console.write(value)
        self.log.write(value)
        self.flush()
        return len(value)

    def flush(self):
        self.console.flush()
        self.log.flush()


def ejecutar_lote(root, sonda, historicos, carpetas=None, solo_revisar=False, ejecutar=ejecutar_proceso,
                  estado_path=None, hoy=None):
    state = leer_estado(estado_path, sonda) if estado_path is not None else None
    if state is not None:
        sonda = state['periodo_proceso']
        historicos = mover_periodo(sonda, -1)
    actual = validar_periodo(hoy or mes_actual())
    espera = sonda > actual
    items = revisar(root, sonda, historicos, carpetas)
    print(f'Actualización para cruces | SONDA y TAPS {sonda} | Otros históricos y COD51 {historicos}', flush=True)
    mensaje = ''
    siguiente = None
    if espera:
        mensaje = (f'Aún no es el período para actualizar {sonda}. Mes actual en Chile: {actual}. '
                   'No se ejecutó SQL. Se conserva el mes pendiente; revisar los archivos faltantes.')
        if not any(i['estado'] == 'disponible' for i in items):
            mensaje += ' No hay archivos nuevos disponibles para cargar en el período pendiente.'
        print(mensaje, flush=True)
    for item in items:
        print(f'[{item["estado"].upper()}] {item["proceso"]} | {item["periodo"]} | {item["motivo"]}')
        print(f'  Carpeta: {item["carpeta"]}')
        if item['reciente']:
            print(f'  Archivo reciente de referencia: {item["reciente"]}')
        for path in item['archivos']:
            print(f'  Seleccionado: {Path(path).name}')
    ciclo = None
    if state is not None and not solo_revisar:
        ciclo = state['periodos'].setdefault(sonda, dict(historicos=historicos, procesos={}))
        state['ultima_ejecucion'] = dict(periodo=sonda, estado='espera_periodo' if espera else 'en_curso',
                                         fecha=datetime.now(ZoneInfo('America/Santiago')).isoformat(timespec='seconds'))
        guardar_estado(estado_path, state)
    if not solo_revisar and not espera:
        for index, item in enumerate(items, 1):
            if item['estado'] == 'disponible':
                print(f'\nEjecutando {index}/{len(items)}: {item["proceso"]} | {item["periodo"]}', flush=True)
                try:
                    # Revalidar los archivos antes de pasar al motor.
                    if any(not Path(p).is_file() or Path(p).stat().st_size == 0 for p in item['archivos']):
                        raise FileNotFoundError('Un archivo seleccionado ya no está disponible o está vacío.')
                    signature = None
                    destino = None
                    if ciclo is not None:
                        print(f'Comprobando archivos nuevos: {item["proceso"]}', flush=True)
                        signature = huella_archivos(item)
                        destino = huella_destino(root, item)
                    anterior = ciclo['procesos'].get(item['ruta']) if ciclo is not None else None
                    if anterior and anterior.get('huella') == signature and anterior.get('destino') == destino:
                        item.update(estado='correcto', motivo='Sin archivos nuevos; carga confirmada en una ejecución anterior de este mes.')
                    else:
                        item.update(ejecutar(root, item))
                    if ciclo is not None and item['estado'] == 'correcto':
                        ciclo['procesos'][item['ruta']] = dict(huella=signature, destino=destino, motivo=item['motivo'])
                        guardar_estado(estado_path, state)
                except Exception as exc:
                    item.update(estado='error', motivo=str(exc))
                    traceback.print_exc()
            print(f'PROGRESO_CRUCES {index} {len(items)}', flush=True)
    correcto = not espera and all(i['estado'] == ('disponible' if solo_revisar else 'correcto') for i in items)
    if state is not None and not solo_revisar:
        if correcto:
            ciclo['completo'] = True
            siguiente = mover_periodo(sonda, 1)
            state['periodo_proceso'] = siguiente
            mensaje = (f'Las 11 tablas del proceso {sonda} están completas. '
                       f'Próximo mes: {siguiente}; históricos y COD51: {mover_periodo(siguiente, -1)}.')
            print(mensaje)
        state['ultima_ejecucion']['estado'] = 'completo' if correcto else ('espera_periodo' if espera else 'incompleto')
        guardar_estado(estado_path, state)
    print('\nRESUMEN DE ACTUALIZACIÓN PARA CRUCES')
    print('Revisión de archivos; no se ejecutó SQL.' if solo_revisar else 'Cargas finalizadas; revisar resultados por proceso.')
    for item in items:
        print(f'[{item["estado"].upper()}] {item["proceso"]} | {item["periodo"]} | {item["motivo"]}')
    print('Resultado: ' + ('EN ESPERA DEL PERÍODO' if espera else ('COMPLETO' if correcto else 'INCOMPLETO: hay faltantes o errores')))
    print('CRUCES_RESULTADO ' + json.dumps(dict(correcto=correcto, solo_revisar=solo_revisar, procesos=items,
          periodo_proceso=sonda, siguiente_periodo=siguiente, espera_periodo=espera, mensaje=mensaje), ensure_ascii=False), flush=True)
    if espera:
        return 0
    return 0 if correcto else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--sonda', required=True, type=validar_periodo)
    parser.add_argument('--historicos', required=True, type=validar_periodo)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--log', type=Path, required=True)
    parser.add_argument('--estado', type=Path, help='Seguimiento mensual: avanzar después de completar las 11 tablas.')
    parser.add_argument('--revisar', action='store_true')
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding='utf-8')) if args.config and args.config.exists() else {}
    args.root = args.root.resolve()
    os.chdir(args.root)
    args.log.parent.mkdir(parents=True, exist_ok=True)
    with args.log.open('a', encoding='utf-8') as log:
        with redirect_stdout(Tee(sys.stdout, log)), redirect_stderr(Tee(sys.stderr, log)):
            print(f'\nInicio: {datetime.now().isoformat(timespec="seconds")}')
            return ejecutar_lote(args.root, args.sonda, args.historicos,
                                 config.get('input_folders', {}), args.revisar, estado_path=args.estado)


if __name__ == '__main__':
    raise SystemExit(main())
