from rutas_proyecto import notebook_path, renamed_stem
"""Integración transaccional aislada; no utiliza credenciales ni red."""
from decimal import Decimal
import json

import pandas as pd
import pytest
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

import historicos_pafe as h
import historicos_sql as sql
from test_historicos_pafe import area,source


@pytest.fixture
def sample(area):
    path = source('pafe',area)
    frame,schema = h.read_excel_source('pafe',path)
    schema['factores_excel']={'pafe':'0.01','anios':'0.01'}
    frame = h.enrich_types(frame,schema,schema['factores_excel'])
    catalog,_,_ = h.origin_analysis(frame)
    frame = h.apply_origins(frame,catalog)
    return frame,schema,{'version':'versiones/prueba','sha256_tabla':'0'*64}


def sqlite_engine(area):
    return sa.create_engine('sqlite:///'+str(area/'prueba.db'))


def sync(engine,sample,**kwargs):
    return sql.sync_frame(engine,*sample,emit=lambda text:None,**kwargs)


def test_initial_repeat_legacy_duplicates_and_subset(area,sample):
    engine = sqlite_engine(area)
    frame,schema,state = sample
    # Dos filas técnicamente idénticas de la fuente: distinta fila física.
    frame = pd.concat([frame,frame],ignore_index=True)
    frame.loc[1,'__fila']='3'
    report = sync(engine,(frame,schema,state),chunk_size=1)
    assert report['insertadas']==2 and report['filas_despues']==2
    repeated = sync(engine,(frame,schema,state))
    assert repeated['insertadas']==0 and repeated['omitidas']==2
    subset = sync(engine,(frame.iloc[:1],schema,state))
    assert subset['filas_despues']==2  # Nunca borra lo que no venga en la versión local.
    with engine.connect() as c:
        stored = c.execute(sa.text('SELECT run,auditoria_valor_original_pafe,pafe_en_uf,id FROM hist_pafe ORDER BY id')).all()
        assert len(stored)==2
        assert all(r[0]=='123456' and r[1]=='1234' and Decimal(str(r[2]))==Decimal('12.34') for r in stored)
        assert [r[3] for r in stored]==[1,2]
        assert c.scalar(sa.text('SELECT COUNT(*) FROM hist_pafe_modpafe_cargas'))==3
    engine.dispose()


def test_only_derived_columns_are_updated(area,sample):
    engine = sqlite_engine(area)
    sync(engine,sample)
    frame,schema,state = sample
    changed = frame.copy()
    changed['ORIGEN_HOMOLOGADO']='FLUJO'
    changed['ORIGEN_ESTADO_REVISION']='aprobado'
    changed['ORIGEN_DETALLE']='Sin calificador'
    result = sync(engine,(changed,schema,state|{'version':'versiones/aprobada'}))
    assert result['actualizadas']==1 and result['insertadas']==0
    with engine.connect() as c:
        row = c.execute(sa.text('SELECT origen,homologacion_origen,homologacion_detalle_origen,auditoria_version_local FROM hist_pafe')).one()
        assert tuple(row)==('Flujo','FLUJO','Sin calificador','versiones/aprobada')
    engine.dispose()


def test_changed_original_aborts_without_overwriting(area,sample):
    engine = sqlite_engine(area)
    sync(engine,sample)
    frame,schema,state = sample
    changed = frame.copy()
    changed.loc[0,schema['mapeo_txt']['nombres']]='CAMBIO NO AUTORIZADO'
    with pytest.raises(ValueError,match='contenido original distinto'):
        sync(engine,(changed,schema,state))
    with engine.connect() as c:
        assert c.scalar(sa.text('SELECT nombre FROM hist_pafe'))=='NOMBRE  DOBLE'
        assert c.scalar(sa.text('SELECT COUNT(*) FROM hist_pafe_modpafe_cargas'))==1
    engine.dispose()


def test_failed_second_chunk_rolls_back_first_chunk_and_audit(area,sample):
    engine = sqlite_engine(area)
    sync(engine,sample)
    frame,schema,state = sample
    new = pd.concat([frame]*4,ignore_index=True)
    new['__fila']=pd.Series(['2','3','4','5'],dtype='string')
    calls = []
    def fail_second(conn,cursor,statement,parameters,context,executemany):
        if statement.startswith('INSERT INTO hist_pafe ('):
            calls.append(statement)
            if len(calls)==2:
                raise RuntimeError('fallo simulado en segundo lote')
    sa.event.listen(engine,'before_cursor_execute',fail_second)
    with pytest.raises(RuntimeError,match='segundo lote'):
        sync(engine,(new,schema,state),chunk_size=1)
    sa.event.remove(engine,'before_cursor_execute',fail_second)
    with engine.connect() as c:
        assert c.scalar(sa.text('SELECT COUNT(*) FROM hist_pafe'))==1
        assert c.scalar(sa.text('SELECT COUNT(*) FROM hist_pafe_modpafe_cargas'))==1
    assert len(calls)==2
    engine.dispose()


def test_incompatible_table_is_not_replaced(area,sample):
    engine = sqlite_engine(area)
    with engine.begin() as c:
        c.execute(sa.text('CREATE TABLE hist_pafe (original TEXT)'))
        c.execute(sa.text("INSERT INTO hist_pafe VALUES ('conservar')"))
    with pytest.raises(ValueError,match='estructura SQL incompatible'):
        sync(engine,sample)
    with engine.connect() as c:
        assert c.scalar(sa.text('SELECT original FROM hist_pafe'))=='conservar'
    engine.dispose()


def test_mapping_covers_all_columns_and_postgres_types(sample):
    frame,schema,state = sample
    mapping = sql.column_mapping(frame,schema)
    assert len([r for r in mapping if r['principal']])==23
    assert [r['sql'] for r in mapping[:23]]==list(sql.PAFE_SQL_NAMES.values())+['q','origen']
    assert all(r['original'] not in schema['columnas_originales'][:2] for r in mapping)
    assert all(r['original'] not in schema['columnas_originales'][25:] for r in mapping)
    assert len({r['sql'] for r in mapping})==len(mapping)
    assert all(len(r['sql'].encode('utf-8'))<=63 for r in mapping)
    metadata,table,audit = sql.tables_for('hist_pafe','sbox_sopben',mapping)
    ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert 'NUMERIC(12, 2)' in ddl and 'PRIMARY KEY (id)' in ddl
    assert 'BIGINT GENERATED BY DEFAULT AS IDENTITY' in ddl
    assert 'pafe_en_uf NUMERIC' in ddl
    assert list(table.columns.keys())[:24]==list(sql.PAFE_SQL_NAMES.values())+['q','origen','id']
    assert table.c.derivado_vigencia_fecha.type.__class__ is sa.Date


def test_modpafe_business_order_dv_amounts_and_repeat(area):
    frame,schema = h.read_excel_source('modpafe',source('modpafe',area))
    fields = schema['mapeo_txt']
    frame.loc[0,fields['anualidad']]='5678'
    frame.loc[0,fields['dv_entidad']]='8'
    frame = h.enrich_types(frame,schema,{'pafe':'0.01','anualidad':'0.01'})
    mapping = sql.column_mapping(frame,schema)
    expected = ['periodo','rut_afp','dv_afp','rut_beneficiario','dv_beneficiario',
                'apellido_paterno','apellido_materno','nombre','tipo_afiliado','tipo_informacion',
                'monto_pafe_uf','signo_pafe','fecha_vigencia_pafe','monto_anualidad_uf',
                'fecha_vigencia_anualidad','fecha_inicio_financiamiento_saldo',
                'fecha_saldo_insuficiente','fecha_termino_pension','fecha_cambio_entidad',
                'rut_nueva_entidad','dv_nueva_entidad','tipo_entidad','indicador_saldo_agotado',
                'indicador_causal_recalculo_pafe','fecha_reevaluacion_invalidez','indicador_causal_pafe']
    assert [r['sql'] for r in mapping if r['principal']]==expected
    excluded = schema['columnas_originales'][:2]+schema['columnas_originales'][28:]
    assert not any(r['original'] in excluded for r in mapping)
    _,table,_ = sql.tables_for('hist_modpafe','sbox_sopben',mapping)
    ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert 'monto_pafe_uf NUMERIC(12, 2)' in ddl
    assert 'monto_anualidad_uf NUMERIC(12, 2)' in ddl
    engine = sqlite_engine(area)
    sample = frame,schema,{'version':'versiones/mod','sha256_tabla':'0'*64}
    try:
        assert sync(engine,sample)['insertadas']==1
        assert sync(engine,sample)['omitidas']==1
        with engine.connect() as c:
            assert [r['name'] for r in sa.inspect(c).get_columns('hist_modpafe')][:27]==expected+['id']
            row = c.execute(sa.text('SELECT dv_afp,dv_beneficiario,dv_nueva_entidad,'
                'monto_pafe_uf,monto_anualidad_uf,auditoria_valor_original_pafe,'
                'auditoria_valor_original_anualidad,id FROM hist_modpafe')).one()
            assert tuple(row[:3])==('3','K','8')
            assert Decimal(str(row[3]))==Decimal('12.34')
            assert Decimal(str(row[4]))==Decimal('56.78')
            assert tuple(row[5:])==('1234','5678',1)
    finally:
        engine.dispose()


@pytest.mark.parametrize('value',['public;DROP TABLE x','Con Espacio','A'*64,'x.y'])
def test_invalid_identifiers_fail_before_sql(value):
    with pytest.raises(ValueError,match='Identificador SQL inválido'):
        sql.validate_identifier(value)


def test_duplicate_source_identity_is_not_silently_deduplicated(area,sample):
    engine = sqlite_engine(area)
    frame,schema,state = sample
    duplicate = pd.concat([frame,frame],ignore_index=True)
    with pytest.raises(ValueError,match='identidad de origen repetida'):
        sync(engine,(duplicate,schema,state))
    assert sa.inspect(engine).get_table_names()==[]
    engine.dispose()


def test_recreation_preserves_old_table_and_restarts_numeric_ids(area,sample):
    engine = sqlite_engine(area)
    sync(engine,sample)
    report = sync(engine,sample,recreate=True)
    assert report['tabla_respaldo'] and report['insertadas']==1
    backup = report['tabla_respaldo']
    assert backup in sa.inspect(engine).get_table_names()
    with engine.connect() as c:
        assert c.scalar(sa.text('SELECT id FROM hist_pafe'))==1
        assert c.scalar(sa.text(f'SELECT COUNT(*) FROM "{backup}"'))==1
        assert c.scalar(sa.text('SELECT COUNT(*) FROM hist_pafe_modpafe_cargas'))==2
    engine.dispose()


def test_recreation_failure_restores_previous_table(area,sample):
    engine = sqlite_engine(area)
    sync(engine,sample)
    def fail(conn,cursor,statement,parameters,context,executemany):
        if statement.startswith('INSERT INTO hist_pafe ('):
            raise RuntimeError('fallo de recreacion simulado')
    sa.event.listen(engine,'before_cursor_execute',fail)
    with pytest.raises(RuntimeError,match='recreacion simulado'):
        sync(engine,sample,recreate=True)
    sa.event.remove(engine,'before_cursor_execute',fail)
    assert not any('respaldo' in name for name in sa.inspect(engine).get_table_names())
    with engine.connect() as c:
        assert c.scalar(sa.text('SELECT id FROM hist_pafe'))==1
        assert c.scalar(sa.text('SELECT COUNT(*) FROM hist_pafe_modpafe_cargas'))==1
    engine.dispose()


def test_recreation_accepts_legacy_managed_table_only(area,sample):
    engine = sqlite_engine(area)
    with engine.begin() as c:
        c.execute(sa.text('CREATE TABLE hist_pafe (_registro_id TEXT PRIMARY KEY, _original_hash TEXT, _derivado_hash TEXT)'))
        c.execute(sa.text("INSERT INTO hist_pafe VALUES ('clave_larga','h1','h2')"))
    report = sync(engine,sample,recreate=True)
    with engine.connect() as c:
        assert c.scalar(sa.text('SELECT id FROM hist_pafe'))==1
        assert c.scalar(sa.text(f'SELECT _registro_id FROM "{report["tabla_respaldo"]}"'))=='clave_larga'
    engine.dispose()


def test_recreation_refuses_unrelated_table(area,sample):
    engine = sqlite_engine(area)
    with engine.begin() as c:
        c.execute(sa.text('CREATE TABLE hist_pafe (dato TEXT)'))
        c.execute(sa.text("INSERT INTO hist_pafe VALUES ('conservar')"))
    with pytest.raises(ValueError,match='tabla ajena'):
        sync(engine,sample,recreate=True)
    with engine.connect() as c:
        assert c.scalar(sa.text('SELECT dato FROM hist_pafe'))=='conservar'
    assert not any('respaldo' in name for name in sa.inspect(engine).get_table_names())
    engine.dispose()


def test_modifications_in_excluded_excel_columns_do_not_change_sql_data(area,sample):
    engine = sqlite_engine(area)
    sync(engine,sample)
    frame,schema,state = sample
    changed = frame.copy()
    changed.loc[0,schema['columnas_originales'][0]]='AUXILIAR DISTINTO'
    changed.loc[0,schema['columnas_originales'][1]]='X'
    changed.loc[0,schema['columnas_originales'][-1]]='OTRA COLUMNA AUXILIAR'
    report = sync(engine,(changed,schema,state))
    assert report['insertadas']==0 and report['actualizadas']==0 and report['omitidas']==1
    engine.dispose()


def test_commit_message_is_after_transaction_success(area,sample):
    engine = sqlite_engine(area)
    messages = []
    sql.sync_frame(engine,*sample,emit=messages.append)
    assert messages.index('COMMIT SQLite (pruebas) confirmado: sbox_sopben.hist_pafe') > next(i for i,x in enumerate(messages) if 'pendiente COMMIT' in x)
    assert messages[-1].startswith('SQL_RESULTADO ')
    payload = json.loads(messages[-1].split(' ',1)[1])
    assert payload['estado']=='COMMIT' and payload['insertadas']==1
    engine.dispose()
