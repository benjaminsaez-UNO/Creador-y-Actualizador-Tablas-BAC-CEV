"""Comprobar rutas reales tras reorganizar, sin iniciar cargas ni conexiones."""
import ast
import json
from pathlib import Path

import pytest

from rutas_proyecto import CATALOG, PROJECT_ROOT, notebook_path
from src.sql_table_creator_ui.app import discover_notebooks
from test_historicos_ui import window, select
from test_historicos_pafe import area
from historial_logs import raiz_logs


def test_catalog_and_discovery_match_without_duplicates():
    tasks = discover_notebooks(PROJECT_ROOT)
    expected = {notebook_path(old).resolve() for old in CATALOG}
    assert len(tasks) == len(expected) == 17
    assert {task.path.resolve() for task in tasks} == expected
    assert len({task.title for task in tasks}) == len(tasks)
    for task in tasks:
        assert task.log_path.is_relative_to(raiz_logs())
        assert task.table != '-'
        notebook = json.loads(task.path.read_text(encoding='utf-8'))
        for cell in notebook['cells']:
            if cell['cell_type'] == 'code':
                ast.parse(''.join(cell['source']))


@pytest.mark.parametrize('old_name', list(CATALOG))
def test_every_panel_task_uses_existing_process_paths(window, monkeypatch, old_name):
    select(window, Path(old_name).stem)
    captured = []
    monkeypatch.setattr(window.runner, 'start', lambda *args: captured.append(args))
    window.run_selected()
    assert len(captured) == 1
    _, args = captured[0]
    if '--execute' in args:
        path = Path(args[args.index('--execute') + 1])
        assert path.resolve() == notebook_path(old_name).resolve()
    else:
        path = Path(args[1])
        assert path.is_file() and path.parent == PROJECT_ROOT / 'motor'
    assert str(PROJECT_ROOT / 'motor') in window.runner.processEnvironment().value('PYTHONPATH')
