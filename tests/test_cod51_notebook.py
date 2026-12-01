from rutas_proyecto import notebook_path, renamed_stem
"""Detección en la interfaz y ejecución secuencial de celdas sin SQL.

No requiere iniciar Jupyter ni equivale a una prueba de su kernel.
"""
import json
from pathlib import Path

import nbformat
import sqlalchemy as sa
import pytest

from test_historico_cod51 import area, source
from historial_logs import ultimo_log

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK = notebook_path('historico_cod51.ipynb')


def test_notebook_is_discovered_by_existing_interface():
    from src.sql_table_creator_ui.app import discover_notebooks
    task = next(t for t in discover_notebooks(ROOT) if t.path.name == NOTEBOOK.name)
    assert task.schema == 'sbox_sopben'
    assert task.table == 'hist_cod51_revision'
    assert task.input_folder.endswith('H_COD51_xlxs')
    assert task.log_path == ultimo_log(NOTEBOOK.stem, ROOT / 'logs' / 'historico_cod51.log')


def test_notebook_cells_run_with_sql_disabled(area, monkeypatch):
    source(area)
    output = area / 'local'
    log = area / 'notebook.log'
    monkeypatch.setenv('COD51_CARGAR_SQL', '0')
    monkeypatch.setenv('COD51_INPUT_FOLDER', str(area))
    monkeypatch.setenv('COD51_OUTPUT_FOLDER', str(output))
    monkeypatch.setenv('COD51_LOG_FILE', str(log))
    before = NOTEBOOK.read_bytes()
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    nbformat.validate(notebook)
    def no_sql(*args, **kwargs):
        raise AssertionError('La validación del notebook no puede conectar a SQL')
    monkeypatch.setattr(sa, 'create_engine', no_sql)
    monkeypatch.chdir(ROOT)
    namespace = {'__name__': '__main__'}
    for i, cell in enumerate(notebook.cells):
        if cell.cell_type == 'code':
            exec(compile(cell.source, f'{NOTEBOOK.name}:celda{i}', 'exec'), namespace)
    assert namespace['CARGAR_SQL'] is False
    text = log.read_text(encoding='utf-8')
    assert 'Fin ETL status=OK' in text
    assert 'Carga SQL desactivada' in text
    assert 'COMMIT confirmado' not in text
    report = json.loads((output / 'resumen.json').read_text(encoding='utf-8'))
    assert report['filas_vigentes'] == 1 and report['conexion_sql_ejecutada'] is False
    assert NOTEBOOK.read_bytes() == before


def test_notebook_records_failure_reason(area, monkeypatch):
    monkeypatch.setenv('COD51_LOG_FILE', str(area / 'failure.log'))
    namespace = {'__name__': '__main__'}
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    for cell in notebook.cells:
        if cell.cell_type != 'code':
            continue
        if 'class SalidaConLog' in cell.source:
            def fail(*args, **kwargs):
                raise ValueError('La vista vigente existente tiene otra definición.')
            namespace['prepare'] = fail
            with pytest.raises(ValueError, match='otra definición'):
                exec(cell.source, namespace)
            break
        exec(cell.source, namespace)
    log = (area / 'failure.log').read_text(encoding='utf-8')
    assert 'Error COD51 Excel (ValueError): La vista vigente existente tiene otra definición.' in log
    assert 'Fin ETL status=ERROR' in log
