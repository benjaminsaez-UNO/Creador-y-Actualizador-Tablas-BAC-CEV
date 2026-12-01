"""Rutas únicas por ejecución y registro persistente de consola y resultado."""
from dataclasses import dataclass
from contextlib import contextmanager, redirect_stdout, redirect_stderr
from datetime import datetime
import getpass
import json
import os
from pathlib import Path
import re
import sys
import traceback
import uuid
from zoneinfo import ZoneInfo

from rutas_datos import source_project_root


EXCEL = {'historico_vejez_excel', 'historico_invalidez_excel', 'cod51_revision_observaciones_excel'}
MIXTOS = {'historico_pafe_excel_txt', 'historico_modpafe_excel_txt'}
CARPETAS = {
    'historico_bac_txt': 'BAC', 'historico_cev_txt': 'CEV',
    'historico_penspotben_txt': 'PENSPOTBEN', 'historico_taps_txt': 'TAPS',
    'historico_no_concesiones_txt': 'NO_CONCESIONES',
    'cod51_respuestas_txt': 'COD51_RESPUESTAS',
    'anualidad_bac_sonda': 'ANUALIDAD_BAC_SONDA', 'calculo_cev_sonda': 'CALCULO_CEV_SONDA',
    'potenciales_sonda': 'POTENCIALES_SONDA',
    'historico_cotizaciones_informadas_txt': 'COTIZACIONES_INFORMADAS',
    'historico_cotizaciones_sonda_txt': 'COTIZACIONES_SONDA',
    'revision_cotizaciones_pruebas_txt': 'REVISION_COTIZACIONES',
    'historico_vejez_excel': 'VEJEZ', 'historico_invalidez_excel': 'INVALIDEZ',
    'cod51_revision_observaciones_excel': 'COD51_REVISION',
    'historico_pafe_excel_txt': 'PAFE', 'historico_modpafe_excel_txt': 'MODPAFE',
    'actualizacion_cruces': 'ACTUALIZACION_CRUCES',
}


def raiz_logs():
    return Path(os.environ.get('PANEL_LOGS_ROOT', str(source_project_root() / 'logs')))


def filesystem_path(path):
    value = os.path.abspath(path)
    if os.name == 'nt' and len(value) > 230 and not value.startswith('\\\\?\\'):
        return Path('\\\\?\\' + value)
    return Path(value)


def carpeta_logs(proceso):
    if not re.fullmatch(r'[a-zA-Z0-9_\-]+', proceso):
        raise ValueError('Nombre de proceso inválido para el historial.')
    tipo = 'EXCEL' if proceso in EXCEL else ('EXCEL_Y_TXT' if proceso in MIXTOS else 'TXT')
    return raiz_logs() / tipo / CARPETAS.get(proceso, proceso)


def ruta_log_ejecucion(proceso, log_file=None):
    """Respetar una ruta explícita reservada por el panel; de otro modo crear una nueva."""
    if log_file:
        path = filesystem_path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    folder = filesystem_path(carpeta_logs(proceso))
    folder.mkdir(parents=True, exist_ok=True)
    while True:
        stamp = datetime.now(ZoneInfo('America/Santiago')).strftime('%Y%m%d_%H%M%S_%f')
        path = filesystem_path(folder / f'{stamp}_{uuid.uuid4().hex[:6]}.log')
        try:
            path.touch(exist_ok=False)
            return path
        except FileExistsError:
            continue


def ultimo_log(proceso, anterior=None):
    folder = filesystem_path(carpeta_logs(proceso))
    files = [p for p in folder.glob('*.log') if not p.name.endswith('.consola.log')]
    if not files:
        files = list((folder / 'ANTERIORES').glob('*.log'))
    return filesystem_path(max(files, key=lambda p: p.name)) if files else (Path(anterior) if anterior else folder)


class Tee:
    def __init__(self, consola, archivo):
        self.consola, self.archivo = consola, archivo

    def write(self, texto):
        self.consola.write(texto)
        self.archivo.write(texto)
        self.flush()
        return len(texto)

    def flush(self):
        self.consola.flush()
        self.archivo.flush()


@contextmanager
def salida_con_log(path):
    with Path(path).open('a', encoding='utf-8') as handle:
        with redirect_stdout(Tee(sys.stdout, handle)), redirect_stderr(Tee(sys.stderr, handle)):
            try:
                yield
            except BaseException:
                traceback.print_exc()
                raise


@dataclass
class RegistroEjecucion:
    log: Path
    datos: dict

    @classmethod
    def crear(cls, proceso, **datos):
        log = ruta_log_ejecucion(proceso)
        record = cls(log, dict(proceso=proceso, inicio=datetime.now(ZoneInfo('America/Santiago')).isoformat(),
                               operador=getpass.getuser(), estado='EN_CURSO', **datos))
        record.guardar()
        return record

    @property
    def consola(self):
        return self.log.with_suffix('.consola.log')

    def escribir(self, texto):
        with self.consola.open('a', encoding='utf-8') as handle:
            handle.write(texto)

    def guardar(self):
        target = self.log.with_suffix('.json')
        temp = target.with_suffix('.json.tmp')
        temp.write_text(json.dumps(self.datos, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(temp, target)

    def finalizar(self, estado, resumen, **datos):
        self.datos.update(estado=estado, fin=datetime.now(ZoneInfo('America/Santiago')).isoformat(), **datos)
        self.log.with_suffix('.resumen.txt').write_text(resumen, encoding='utf-8')
        self.guardar()
