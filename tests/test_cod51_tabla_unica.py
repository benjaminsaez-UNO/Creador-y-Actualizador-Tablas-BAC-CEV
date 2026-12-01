import importlib.util
from pathlib import Path
import pytest
import sqlalchemy as sa
import historico_cod51 as h
import cod51_sql as sql
from test_historico_cod51 import area, source


def test_migrate_old_tables_to_one_with_local_backup(area):
    path=Path(__file__).resolve().parent/'fixtures/cod51_sql_versionado.py'
    spec=importlib.util.spec_from_file_location('legacy_cod51',path)
    old=importlib.util.module_from_spec(spec); spec.loader.exec_module(old)
    rows,meta=h.read_source(source(area))
    engine=sa.create_engine(sa.URL.create('sqlite',database=str(area/'prueba.db')))
    try:
        old.sync_frame(engine,rows,[meta],schema=None,emit=lambda _:None)
        with pytest.raises(ValueError,match='respaldo'):
            sql.sync_frame(engine,rows,[meta],schema=None,emit=lambda _:None)
        assert len(sa.inspect(engine).get_table_names()) == 2
        sql.sync_frame(engine,rows,[meta],schema=None,backup_dir=area/'respaldo',emit=lambda _:None)
        assert sa.inspect(engine).get_table_names()==['hist_cod51_revision']
        assert sa.inspect(engine).get_view_names()==[]
        assert list((area/'respaldo').rglob('hist_cod51_revision.jsonl'))
        assert list((area/'respaldo').rglob('hist_cod51_revision_fuentes.jsonl'))
        assert sql.sync_frame(engine,rows,[meta],schema=None,emit=lambda _:None)['insertadas']==0
    finally:
        engine.dispose()


def test_replacing_one_period_preserves_other_periods(area):
    from test_historico_cod51 import ROW, HEADERS
    engine=sa.create_engine(sa.URL.create('sqlite',database=str(area/'periodos.db')))
    try:
        rows,meta=h.read_source(source(area,period='202610'))
        sql.sync_frame(engine,rows,[meta],schema=None,emit=lambda _:None)
        rows,meta=h.read_source(source(area,period='202611'))
        sql.sync_frame(engine,rows,[meta],schema=None,emit=lambda _:None)
        changed=ROW.copy(); changed[14]='Corregido'
        rows,meta=h.read_source(source(area,{'REVISION':[HEADERS,changed]},period='202610'))
        sql.sync_frame(engine,rows,[meta],schema=None,emit=lambda _:None)
        with engine.connect() as c:
            assert c.scalar(sa.text('SELECT count(*) FROM hist_cod51_revision'))==2
            assert c.scalar(sa.text("SELECT obs FROM hist_cod51_revision WHERE periodo_archivo='202610'"))=='Corregido'
            assert c.scalar(sa.text("SELECT obs FROM hist_cod51_revision WHERE periodo_archivo='202611'"))=='Solo alerta'
    finally:
        engine.dispose()
