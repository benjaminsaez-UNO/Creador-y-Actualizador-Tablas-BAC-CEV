from rutas_proyecto import notebook_path, renamed_stem
"""Ejecuta los main reales con inserción simulada; nunca conecta a PostgreSQL."""
import ast
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import uuid

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
LEGACY = ['anualidad_bac_sonda', 'calculocev_sonda', 'potenciales_sonda',
          'cotizaciones', 'cotizaciones revision', 'hist_cotizaciones_sonda',
          'hist_bac', 'hist_cev', 'hist_penspotben', 'no_concesiones', 'hist_taps', 'reportcod51']


def main_function(name):
    notebook = json.loads((notebook_path(name)).read_text(encoding='utf-8'))
    for cell in notebook['cells']:
        if cell['cell_type'] != 'code':
            continue
        tree = ast.parse(''.join(cell['source']))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == 'main':
                return ast.Module(body=[node], type_ignores=[])
    raise AssertionError(name)


@pytest.mark.parametrize('name', LEGACY)
@pytest.mark.parametrize('fail_commit', [False, True])
def test_each_notebook_reports_actual_file_outcomes(name, fail_commit, monkeypatch):
    import sqlalchemy as sa
    def no_network(*args, **kwargs):
        raise AssertionError('No se permite conexión real')
    monkeypatch.setattr(sa, 'create_engine', no_network)
    messages = []
    class Handler(logging.Handler):
        def emit(self, record):
            messages.append(record.getMessage())
    logger = logging.Logger('test-summary')
    logger.addHandler(Handler())
    old, new, empty = [Path(f'archivo{p}.txt') for p in ['202601', '202602', '202603']]
    files = [old, new, empty]
    periods = {old.name: '202601', new.name: '202602', empty.name: '202603'}
    def transform(path, *args):
        if path == empty:
            return pd.DataFrame(), 0, 0
        return pd.DataFrame({'source_file': [path.name], 'run_limpio': ['123K']}), 1, 1
    def insert(engine, table, frame):
        if fail_commit:
            raise RuntimeError('Fallo simulado antes de COMMIT')
        return len(frame)
    ns = dict(uuid=uuid, datetime=datetime, timezone=timezone, Path=Path,
              pd=pd, logger=logger, LOAD_ALL_PERIODS=True, INPUT_FOLDER='ficticio',
              DB_SCHEMA='pruebas', TARGET_TABLE='destino', HIST_TABLE='destino',
              TXT_FIXED_FIELDS=[], FIXED_WIDTH_TOTAL=0, FINAL_COLUMN_ORDER=['source_file', 'run_limpio'],
              build_engine=lambda: object(), list_txt_files=lambda folder: files,
              list_all_period_files=lambda folder: [(periods[p.name], p) for p in files],
              list_selected_period_files=lambda folder: ('202602', [new]),
              get_loaded_source_files=lambda engine: {old.name},
              get_loaded_periods=lambda engine: {'202601'}, loaded_periods=lambda engine: {'202601'},
              filter_new_files=lambda items, loaded: (
                  [(p, f) for p, f in items if f.name not in loaded],
                  [(p, f) for p, f in items if f.name in loaded]),
              extract_period_from_filename=lambda name: periods[name], transform_file=transform,
              ensure_table=lambda *args: object(), add_missing_columns=lambda *args: None,
              run_validations=lambda *args: None, delete_period_rows=lambda *args: 1,
              delete_existing_rows=lambda *args: 1, insert_rows=insert)
    exec(compile(main_function(name), name, 'exec'), ns)
    ns['main']()
    payload = next(m.removeprefix('ARCHIVOS_RESULTADO ') for m in messages if m.startswith('ARCHIVOS_RESULTADO '))
    outcomes = {x['archivo']: x for x in json.loads(payload)}
    assert set(outcomes) == {p.name for p in files}
    assert outcomes[new.name]['estado'] == ('pendiente' if fail_commit else 'cargado')
    if fail_commit:
        assert not any(x['estado'] == 'cargado' for x in outcomes.values())
    assert outcomes[empty.name]['estado'] == 'omitido'
    if name != 'cotizaciones revision':
        assert outcomes[old.name]['estado'] == 'omitido'
    if name == 'reportcod51':
        assert 'fuera de selec' in outcomes[old.name]['motivo']
    elif not fail_commit:
        assert 'sin filas' in outcomes[empty.name]['motivo']


def test_report_summary_keeps_errors_separate_from_omissions():
    from resumen_archivos import ResumenArchivos
    lines = []
    report = ResumenArchivos(lines.append)
    report.encontrados([Path('pendiente.txt'), Path('fallo.txt')])
    report.fallo('fallo.txt')
    report.mostrar()
    assert report.archivos['fallo.txt'][0] == 'error'
    assert report.archivos['pendiente.txt'][0] == 'pendiente'
    assert 'Archivos Cargados (COMMIT): 0' in lines
