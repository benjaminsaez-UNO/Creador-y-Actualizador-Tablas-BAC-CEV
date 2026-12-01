from rutas_proyecto import notebook_path, renamed_stem
"""Escala confirmada: TXT 000007 y Excel 7 representan ambos 0.07 UF."""
from decimal import Decimal
import pandas as pd
import pytest
import sqlalchemy as sa

import historicos_pafe as h
import historicos_sql as sql
from test_historicos_pafe import area, source, record


@pytest.mark.parametrize('kind',['pafe','modpafe'])
@pytest.mark.parametrize('tipo',['EXCEL','TXT'])
@pytest.mark.parametrize('raw',['7','7.00','700','700.00'])
def test_cent_esimas_una_sola_conversion_y_auxiliares_consistentes(area,kind,tipo,raw):
    path=source(kind,area)
    frame,schema=h.read_excel_source(kind,path)
    expected=Decimal(raw)/100
    if tipo=='TXT':
        txt=area/('aV_pafe202610.txt' if kind=='pafe' else 'aIII_modpafe202610.txt')
        text=record(kind,pafe=str(int(Decimal(raw))).zfill(6))
        txt.write_bytes((text+'\r\n').encode('latin-1'))
        frame,rejected,stats=h.read_txt_file(kind,txt,schema)
        assert rejected.empty and stats['validos']==1
        assert frame.iloc[0]['__registro_txt']==text
    else:
        frame.loc[0,schema['mapeo_txt']['pafe']]=raw
    preserved=frame[schema['columnas_originales']+h.AUDIT].copy(deep=True)
    factors={'pafe':'0.01',('anios' if kind=='pafe' else 'anualidad'):'0.01'}
    schema['factores_excel']=factors
    frame=h.enrich_types(frame,schema,factors)
    mapping=sql.column_mapping(frame,schema)
    rows=sql.prepare_rows(frame,schema,mapping,'test',emit=lambda m:None)
    principal='pafe_en_uf' if kind=='pafe' else 'monto_pafe_uf'
    assert rows[0][principal]==expected
    assert rows[0]['derivado_pafe_decimal']==expected
    assert rows[0]['auditoria_valor_original_pafe']==frame.iloc[0][schema['mapeo_txt']['pafe']]
    pd.testing.assert_frame_equal(preserved,frame[preserved.columns])
    engine=sa.create_engine('sqlite:///'+str(area/'escala.db'))
    try:
        report=sql.sync_frame(engine,frame,schema,{'version':'test','sha256_tabla':'0'*64},emit=lambda m:None)
        repeat=sql.sync_frame(engine,frame,schema,{'version':'test','sha256_tabla':'0'*64},emit=lambda m:None)
        assert report['insertadas']==1 and repeat['omitidas']==1 and repeat['actualizadas']==0
        with engine.connect() as c:
            values=c.execute(sa.text(f'SELECT {principal},derivado_pafe_decimal FROM {sql.TARGETS[kind]}')).one()
            assert all(Decimal(str(v))==expected for v in values)
    finally:
        engine.dispose()


def test_sin_recrear_actualiza_derivado_antiguo_y_no_modifica_auditoria(area):
    frame,schema=h.read_excel_source('pafe',source('pafe',area))
    frame.loc[0,schema['mapeo_txt']['pafe']]='7'
    schema['factores_excel']={'pafe':'0.01','anios':'0.01'}
    frame=h.enrich_types(frame,schema,schema['factores_excel'])
    mapping=sql.column_mapping(frame,schema)
    # Simula exactamente la exportación antigua: el auxiliar tomaba el raw.
    legacy=[{k:v for k,v in entry.items() if k not in ('valor_desde','unidad')} for entry in mapping]
    old_rows=sql.prepare_rows(frame,schema,legacy,'antigua',emit=lambda m:None)
    assert old_rows[0]['pafe_en_uf']==Decimal('0.07')
    assert old_rows[0]['derivado_pafe_decimal']==Decimal('7.00')
    engine=sa.create_engine('sqlite:///'+str(area/'migracion.db'))
    try:
        metadata,table,_=sql.tables_for('hist_pafe',None,legacy)
        # Se carga con mapeo anterior, conservando el mismo esquema SQL.
        from unittest.mock import patch
        with patch.object(sql,'column_mapping',return_value=legacy):
            sql.sync_frame(engine,frame,schema,{'version':'antigua','sha256_tabla':'0'*64},emit=lambda m:None)
        with engine.connect() as c:
            before=c.execute(sa.text('SELECT id,auditoria_clave_origen,auditoria_hash_original,auditoria_valor_original_pafe FROM hist_pafe')).one()
        updated=sql.sync_frame(engine,frame,schema,{'version':'corregida','sha256_tabla':'0'*64},emit=lambda m:None)
        assert updated['actualizadas']==1 and updated['insertadas']==0
        with engine.connect() as c:
            after=c.execute(sa.text('SELECT id,auditoria_clave_origen,auditoria_hash_original,auditoria_valor_original_pafe FROM hist_pafe')).one()
            assert tuple(before)==tuple(after)
            assert Decimal(str(c.scalar(sa.text('SELECT derivado_pafe_decimal FROM hist_pafe'))))==Decimal('0.07')
    finally:
        engine.dispose()
