from rutas_proyecto import notebook_path, renamed_stem
import json
import os
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import pytest

from db_config import DB_DEFAULTS, get_database_config, save_database_config
from test_historicos_pafe import area


@pytest.fixture
def tmp_path(area):
    # Directorio sintético controlado; evita ACL de temporales de pytest en Windows.
    return area


def connection():
    return {**DB_DEFAULTS, "SQL_TABLE_DB_USER": "usuario_prueba",
            "SQL_TABLE_DB_PASSWORD": " clave '$#\\ y ${VARIABLE} á\nfin "}


def test_save_roundtrip_preserves_other_variables(tmp_path):
    target = tmp_path / ".env"
    target.write_text("# Otra configuracion\nOTRA_VARIABLE=valor\n", encoding="utf-8")
    values = connection()
    save_database_config(values, target)
    with patch.dict(os.environ, {}, clear=True):
        assert get_database_config(target) == values
    assert "OTRA_VARIABLE=valor" in target.read_text(encoding="utf-8")
    assert not list(tmp_path.glob(".env-*.tmp"))


def test_execution_environment_overrides_saved_values(tmp_path):
    target = tmp_path / ".env"
    save_database_config(connection(), target)
    with patch.dict(os.environ, {"SQL_TABLE_DB_PASSWORD": "solo_ejecucion"}, clear=True):
        assert get_database_config(target)["SQL_TABLE_DB_PASSWORD"] == "solo_ejecucion"
    assert "solo_ejecucion" not in target.read_text(encoding="utf-8")


@pytest.mark.parametrize("port", ["", "abc", "0", "65536"])
def test_invalid_port_does_not_overwrite_file(tmp_path, port):
    target = tmp_path / ".env"
    target.write_text("# conservar\n", encoding="utf-8")
    with pytest.raises(ValueError):
        save_database_config({**connection(), "SQL_TABLE_DB_PORT": port}, target)
    assert target.read_text(encoding="utf-8") == "# conservar\n"


def test_all_notebooks_load_shared_config_without_connecting():
    root = Path(__file__).resolve().parents[1]
    for notebook in (root / "procesos").rglob("*.ipynb"):
        cells = json.loads(notebook.read_text(encoding="utf-8"))["cells"]
        blocks = ["".join(c["source"]) for c in cells
                  if c["cell_type"] == "code" and "DB_HOST =" in "".join(c["source"])]
        if notebook.stem == renamed_stem('historico_cod51'):
            # Este notebook delega la conexión al motor, sin asignaciones DB_HOST.
            from cod51_sql import sync_history
            assert any('from cod51_sql import' in ''.join(c.get('source', []))
                       and 'sync_history' in ''.join(c.get('source', [])) for c in cells)
            class ConnectionCaptured(Exception):
                pass
            with patch.dict(os.environ, connection(), clear=True), \
                    patch('cod51_sql.output_lock', return_value=nullcontext()), \
                    patch('cod51_sql.load_current', return_value=([], [], {})), \
                    patch('sqlalchemy.create_engine', side_effect=ConnectionCaptured) as create:
                with pytest.raises(ConnectionCaptured):
                    sync_history(root / 'outputs' / 'historico_cod51')
                url = create.call_args.args[0]
                assert url.password == connection()['SQL_TABLE_DB_PASSWORD']
                assert url.port == 5432
            continue
        assert blocks, notebook.name
        with patch.dict(os.environ, connection(), clear=True):
            for block in blocks:
                # Ejecutar solo las asignaciones de conexión, sin ETL ni SQL.
                start = block.index("from db_config import get_database_config")
                lines = block[start:].splitlines()
                code = "\n".join(line for line in lines if line.startswith(
                    ("from db_config", "_db_connection =", "DB_HOST =", "DB_PORT =",
                     "DB_NAME =", "DB_USER =", "DB_PASSWORD =")))
                scope = {}
                exec(code, scope)
                assert scope["DB_PASSWORD"] == connection()["SQL_TABLE_DB_PASSWORD"]
                assert scope["DB_PORT"] == 5432
