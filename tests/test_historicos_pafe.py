from rutas_proyecto import notebook_path, renamed_stem
"""Pruebas de integridad con datos inventados; no usa archivos de producción."""
from pathlib import Path
from decimal import Decimal
import json
import shutil
import uuid

import openpyxl
import pandas as pd
import pytest

import historicos_pafe as h


@pytest.fixture
def area():
    # Evita los problemas de ACL del tmp_path de pytest en el entorno Windows.
    folder = Path(__file__).resolve().parents[1]/'outputs/hp_test'/uuid.uuid4().hex[:8]
    folder.mkdir(parents=True)
    yield folder
    # Sólo archivos sintéticos, ruta verificada dentro de esta carpeta de pruebas.
    root = Path(__file__).resolve().parents[1]/'outputs/hp_test'
    assert folder.resolve().is_relative_to(root.resolve())
    shutil.rmtree(folder)


def record(kind,**changes):
    values = {f:'0'*w for f,w in h.SPECS[kind]['fields']}
    values.update(periodo='202610',rut_afp='76960424',dv_afp='3',run='00123456',dv='K',
                  paterno='PRUEBA'.ljust(20),materno='CONTROL'.ljust(20),
                  nombres='NOMBRE  DOBLE'.ljust(30),tipo_afiliado='1',
                  pafe='001234',signo='-',vigencia='20261001',causal='1',saldo_agotado='2')
    if kind=='pafe':
        values.update(nacimiento='19600101',sexo='M',solicitud='20260915',origen_pafe='2',anios='00575')
    else:
        values.update(tipo_info='01',recalculo='5',reevaluacion='20260930')
    values.update(changes)
    return ''.join(values[f] for f,_ in h.SPECS[kind]['fields'])


def source(kind,folder):
    headers = ['RUN Afiliado','DV']+h.PAFE_HEADERS+['Q','ORIGEN','Consulta pafe','Consulta pafe',None]
    if kind=='modpafe':
        headers = ['rut','Dv']+h.MODPAFE_HEADERS+['x',None,None,'adicional']
    mapping = h.mapping_for(kind,headers)
    names = h.unique_headers(headers)
    parsed,err = h.parse_record(kind,record(kind))
    assert not err
    row = [None]*len(headers)
    for field,column in mapping.items():
        raw = parsed[field]
        row[names.index(column)] = int(raw) if raw.isdigit() else raw.rstrip(' ')
    row[0],row[1] = 123456,'K'
    row[-1] = 'CONSERVAR'
    if kind=='pafe':
        row[names.index('ORIGEN')] = 'Flujo'
        row[names.index('Q')] = 1
    book = openpyxl.Workbook()
    ws = book.active
    ws.title = h.SPECS[kind]['sheet']
    ws.append(headers)
    ws.append(row)
    path = folder/f'{kind}.xlsx'
    book.save(path)
    book.close()
    return path


@pytest.mark.parametrize('kind,width',[('pafe',141),('modpafe',180)])
def test_layout_and_precision(kind,width,area):
    raw = record(kind)
    assert len(raw)==width
    parsed,errors = h.parse_record(kind,raw)
    assert not errors
    assert raw[15:23]=='00123456'
    assert parsed['nombres']=='NOMBRE  DOBLE'.ljust(30)
    assert parsed['pafe']=='001234' and parsed['signo']=='-'
    assert h.parse_record(kind,raw+' ')[0] is None
    assert h.parse_record(kind,raw[:-1])[0] is None
    excel = source(kind,area)
    frame,schema = h.read_excel_source(kind,excel)
    txt = area/('aV_pafe202610.uno' if kind=='pafe' else 'aIII_modpafe202610.uno')
    txt.write_bytes((raw+'\r\n').encode('latin-1'))
    rows,rejected,stats = h.read_txt_file(kind,txt,schema)
    assert stats['validos']==1 and rejected.empty
    assert rows.loc[0,schema['mapeo_txt']['run']]=='00123456'
    assert Decimal(rows.loc[0,schema['mapeo_txt']['pafe']])==Decimal('12.34')
    assert rows.loc[0,'__registro_txt']==raw
    assert rows.iloc[0][schema['columnas_originales'][-1]] is pd.NA
    assert rows.iloc[0][schema['columnas_originales'][0]] is pd.NA
    typed = h.enrich_types(rows.copy(),schema)
    assert typed.loc[0,'__pafe_normalizado_decimal']==Decimal('12.34')
    assert typed.loc[0,schema['mapeo_txt']['signo']]=='-'


@pytest.mark.parametrize('changes',[
    {'sexo':'X'}, {'nacimiento':'20260230'}, {'periodo':'202613'},
    {'dv':'?'}, {'signo':'0'}, {'origen_pafe':'3'}, {'saldo_agotado':'1'},
    {'tipo_afiliado':'0','solicitud':'20260101'}, {'tipo_afiliado':'9'},
])
def test_pafe_invalid_business(changes):
    assert h.parse_record('pafe',record('pafe',**changes))[1]


def test_modpafe_conditional_validation():
    assert not h.parse_record('modpafe',record('modpafe'))[1]
    assert h.parse_record('modpafe',record('modpafe',reevaluacion='00000000'))[1]
    assert h.parse_record('modpafe',record('modpafe',tipo_info='09',causal='7'))[1]
    assert h.parse_record('modpafe',record('modpafe',tipo_info='10'))[1]
    assert not h.parse_record('modpafe',record('modpafe',tipo_info='09',causal='7',recalculo='0',reevaluacion='00000000'))[1]


def test_duplicate_headers_never_collide():
    assert len(set(h.unique_headers(['Dv','Dv','Dv__2',None,None])))==5


@pytest.mark.parametrize('kind',['pafe','modpafe'])
def test_incremental_idempotence_and_rollback(kind,area):
    excel = source(kind,area)
    before_hash = h.sha256(excel)
    out = area/'salida'/kind
    args = dict(kind=kind,excel=excel,txt_folder=area/'txt',output=out,selected=[])
    initial = h.run_history(**args)
    assert initial['filas']==1
    frame,schema,_,_ = h.load_current(out)
    assert frame[schema['columnas_originales']].iloc[0,-1]=='CONSERVAR'
    assert pd.isna(frame.loc[0,'__pafe_normalizado_decimal'])
    txt = area/('aV_pafe202610.txt' if kind=='pafe' else 'aIII_modpafe202610.txt')
    txt.write_bytes((record(kind)+'\n'+record(kind,run='00123457')+'\n').encode('latin-1'))
    args.update(mode='actualizar',selected=[txt])
    result = h.run_history(**args)
    assert result['filas']==3
    frame,schema,manifest,_ = h.load_current(out)
    assert len(manifest)==2
    assert frame.loc[1:,'__registro_txt'].notna().all()
    assert frame.loc[1:,schema['columnas_originales'][-1]].isna().all()
    assert frame.loc[0,schema['columnas_originales'][-1]]=='CONSERVAR'
    assert h.run_history(**args)['filas']==3
    renamed = txt.with_suffix('.uno')
    renamed.write_bytes(txt.read_bytes())
    args['selected'] = [renamed]
    assert h.run_history(**args)['cargas'][0]['estado']=='omitido_sha256'
    pointer_before = (out/'CURRENT.json').read_bytes()
    txt.write_bytes((record(kind)+'\nMALFORMADO\n').encode('latin-1'))
    args['selected'] = [txt]
    with pytest.raises(ValueError,match='Lote TXT cancelado'):
        h.run_history(**args)
    assert (out/'CURRENT.json').read_bytes()==pointer_before
    assert h.sha256(excel)==before_hash
    assert h.load_current(out)[0].shape[0]==3
    assert list((out/'intentos').glob('*/rechazados.csv'))


def test_catalog_reversible_without_excel(area):
    excel = source('pafe',area)
    args = dict(kind='pafe',excel=excel,txt_folder=area/'txt',output=area/'out/pafe',selected=[])
    h.run_history(**args)
    path = args['output']/'catalogo_origen.json'
    catalog = h.read_json(path)
    catalog[0].update(ESTADO_REVISION='aprobado',ORIGEN_HOMOLOGADO='FLUJO')
    h.write_json(path,catalog)
    excel.unlink()
    result = h.run_history(**args)
    frame = pd.read_parquet(result['tabla'])
    assert frame.loc[0,'ORIGEN']=='Flujo'
    assert frame.loc[0,'ORIGEN_HOMOLOGADO']=='FLUJO'
    catalog[0]['ESTADO_REVISION']='rechazado'
    h.write_json(path,catalog)
    result = h.run_history(**args)
    assert pd.isna(pd.read_parquet(result['tabla']).loc[0,'ORIGEN_HOMOLOGADO'])


def test_origin_preserves_exact_and_nulls():
    frame = pd.DataFrame({'ORIGEN':['FLUJO','Flujo',' flujo ',None,'','N/A','CONTROL DE INTEGRIDAD EDAD','CONTROL DE INTEGRIDAD']})
    catalog,groups,similarity = h.origin_analysis(frame)
    assert sum(row['FRECUENCIA'] for row in catalog)==8
    assert len(catalog)==8
    assert groups.loc[groups.ORIGEN_NORMALIZADO=='FLUJO','registros_afectados'].iloc[0]==3
    assert all(row['ESTADO_REVISION']=='pendiente' for row in catalog)
    assert h.apply_origins(frame.copy(),catalog).ORIGEN_HOMOLOGADO.isna().all()


def test_failed_publish_retains_current(area,monkeypatch):
    excel = source('modpafe',area)
    out = area/'out/modpafe'
    args = dict(kind='modpafe',excel=excel,txt_folder=area/'txt',output=out,selected=[])
    h.run_history(**args)
    before = (out/'CURRENT.json').read_bytes()
    txt = area/'aIII_modpafe202610.txt'
    txt.write_text(record('modpafe'),encoding='latin-1')
    def fail(*args):
        raise OSError('fallo simulado antes de publicar')
    monkeypatch.setattr(h.os,'replace',fail)
    args['selected']=[txt]
    with pytest.raises(OSError,match='fallo simulado'):
        h.run_history(**args)
    assert before==(out/'CURRENT.json').read_bytes()
    assert len(h.load_current(out)[0])==1


def test_schema_change_and_period_mismatch(area):
    excel = source('pafe',area)
    frame,schema = h.read_excel_source('pafe',excel)
    txt = area/'aV_pafe202611.txt'
    txt.write_text(record('pafe'),encoding='latin-1')
    part,bad,stats = h.read_txt_file('pafe',txt,schema)
    assert stats['rechazados']==1 and part.empty and 'difiere' in bad.loc[0,'errores']
    book = openpyxl.load_workbook(excel)
    book.active['C1']='Periodo NUEVO'
    book.save(excel)
    book.close()
    with pytest.raises(ValueError,match='bloque técnico'):
        h.read_excel_source('pafe',excel)


@pytest.mark.parametrize('kind',['pafe','modpafe'])
def test_excel_increment_new_period_causal_and_conflict(kind,area):
    excel = source(kind,area)
    out = area/'out'/kind
    args = dict(kind=kind,excel=excel,txt_folder=area/'txt',output=out,selected=[])
    h.run_history(**args)
    initial = (out/'CURRENT.json').read_bytes()
    args['mode']='actualizar_excel'
    assert h.run_history(**args)['cargas'][0]['estado']=='omitido_sha256'
    assert initial==(out/'CURRENT.json').read_bytes()
    book = openpyxl.load_workbook(excel)
    ws = book.active
    names = h.unique_headers([c.value for c in ws[1]])
    mapping = h.mapping_for(kind,[c.value for c in ws[1]])
    original = [c.value for c in ws[2]]
    period = list(original)
    period[names.index(mapping['periodo'])]=202611
    ws.append(period)
    ws.append(period)  # Copia nueva exacta: incorporar sólo una.
    causal = list(original)
    causal[names.index(mapping['causal'])]=2
    ws.append(causal)
    changed = list(original)
    changed[names.index(mapping['pafe'])]=999
    ws.append(changed)  # Mismo evento, importe distinto: revisión, no anexo.
    book.save(excel)
    book.close()
    result = h.run_history(**args)
    assert result['filas']==3
    info = result['cargas'][0]
    assert info['incorporados']==2
    assert info['comparacion_excel']['existentes']==1
    assert info['comparacion_excel']['duplicados_en_excel']==1
    assert info['comparacion_excel']['modificaciones_pendientes']==1
    base,schema,_,state = h.load_current(out)
    assert base.loc[0,mapping['pafe']]=='1234'
    assert (out/state['version']/'excel_pendientes.csv').is_file()
    before = (out/'CURRENT.json').read_bytes()
    assert h.run_history(**args)['filas']==3
    assert before==(out/'CURRENT.json').read_bytes()


def test_excel_plan_ambiguous_auxiliary_new_vigencia_and_new_info(area):
    for kind in ['pafe','modpafe']:
        excel = source(kind,area)
        base,schema = h.read_excel_source(kind,excel)
        mapping = schema['mapeo_txt']
        rows = pd.concat([base]*4,ignore_index=True)
        rows['__fila'] = pd.Series(['2','3','4','5'],dtype='string')
        rows.loc[0,schema['columnas_originales'][-1]]='OTRA NOTA'
        rows.loc[1,mapping['vigencia']]='20261002'
        rows.loc[2,mapping['periodo']]='202611'
        rows.loc[3,mapping['periodo']]='202611'
        rows.loc[3,mapping['pafe']]='5678'
        part,details,pending,_,stats = h.plan_excel_increment(kind,base,rows,schema)
        assert len(part)==1  # Sólo nueva vigencia; no escoger una versión del período conflictivo.
        assert stats['cambios_auxiliares']==1 and stats['conflictos_nuevos']==2
        assert len(pending)==3
        if kind=='modpafe':
            rows = base.copy()
            rows.loc[0,mapping['tipo_info']]='2'
            rows.loc[0,mapping['recalculo']]='0'
            assert len(h.plan_excel_increment(kind,base,rows,schema)[0])==1


def test_excel_increment_preserves_old_txt_and_schema_failure(area):
    excel = source('pafe',area)
    out = area/'out/pafe'
    txt = area/'aV_pafe202610.txt'
    txt.write_text(record('pafe',run='00123457'),encoding='latin-1')
    args = dict(kind='pafe',excel=excel,txt_folder=area/'txt',output=out,selected=[txt])
    h.run_history(**args)
    args.update(mode='actualizar_excel',selected=[])
    book = openpyxl.load_workbook(excel)
    ws = book.active
    values = [c.value for c in ws[2]]
    values[2]=202611
    ws.append(values)
    book.save(excel)
    book.close()
    result = h.run_history(**args)
    frame = pd.read_parquet(result['tabla'])
    assert len(frame)==3 and (frame.__tipo_fuente=='TXT').sum()==1
    before = (out/'CURRENT.json').read_bytes()
    book = openpyxl.load_workbook(excel)
    book.active.cell(1,book.active.max_column+1,'Nueva columna')
    book.save(excel)
    book.close()
    with pytest.raises(ValueError,match='estructura'):
        h.run_history(**args)
    assert before==(out/'CURRENT.json').read_bytes()


def test_excel_optional_date_zero_null_and_invalid_new_event(area):
    excel = source('modpafe',area)
    base,schema = h.read_excel_source('modpafe',excel)
    mapping = schema['mapeo_txt']
    incoming = base.copy()
    incoming.loc[0,mapping['vigencia_anual']]=pd.NA
    assert h.plan_excel_increment('modpafe',base,incoming,schema)[4]['incorporados']==0
    incoming = base.copy()
    incoming.loc[0,mapping['periodo']]='202613'
    plan = h.plan_excel_increment('modpafe',base,incoming,schema)
    assert plan[4]['incorporados']==0 and plan[4]['invalidos_pendientes']==1


def test_excel_and_failed_txt_do_not_publish_partial_batch(area):
    excel = source('pafe',area)
    out = area/'out/pafe'
    args = dict(kind='pafe',excel=excel,txt_folder=area/'txt',output=out,selected=[])
    h.run_history(**args)
    before = (out/'CURRENT.json').read_bytes()
    book = openpyxl.load_workbook(excel)
    values = [c.value for c in book.active[2]]
    values[2]=202611
    book.active.append(values)
    book.save(excel)
    book.close()
    bad = area/'aV_pafe202610.txt'
    bad.write_text('MALFORMADO',encoding='latin-1')
    args.update(mode='actualizar_excel',selected=[bad])
    with pytest.raises(ValueError,match='Lote TXT cancelado'):
        h.run_history(**args)
    assert before==(out/'CURRENT.json').read_bytes()
    args['selected']=[]
    assert h.run_history(**args)['filas']==2


def test_approved_origin_details_survive_catalog_refresh():
    frame = pd.DataFrame({'ORIGEN':['CONTROL DE INTEGRIDAD EDAD','Agregado Resp51','INTEGRIDAD PAFE','PAFE TP','ET']})
    mappings = [('CONTROL DE INTEGRIDAD','Edad'),('respcod51','Respuesta al código 51'),
                ('INTEGRIDAD PAFE','Proceso distinto'),('TRABAJO PESADO','PAFE por trabajo pesado')]
    catalog,_,_ = h.origin_analysis(frame)
    for row,(category,detail) in zip(catalog[:4],mappings):
        row.update(ORIGEN_HOMOLOGADO=category,DETALLE_ORIGEN=detail,ESTADO_REVISION='aprobado')
    refreshed,_,_ = h.origin_analysis(frame,catalog)
    result = h.apply_origins(frame.copy(),refreshed)
    assert result.ORIGEN.equals(frame.ORIGEN)
    assert result.ORIGEN_HOMOLOGADO.iloc[:4].tolist()==[p[0] for p in mappings]
    assert result.ORIGEN_DETALLE.iloc[:4].tolist()==[p[1] for p in mappings]
    assert pd.isna(result.ORIGEN_HOMOLOGADO.iloc[4]) and pd.isna(result.ORIGEN_DETALLE.iloc[4])


def test_confirmed_scale_and_excel_float_residue():
    assert h.normalized_amount('568','EXCEL','0.01')==Decimal('5.68')
    assert h.normalized_amount('575','EXCEL','0.01')==Decimal('5.75')
    assert h.normalized_amount('5.68','TXT','0.01')==Decimal('5.68')
    assert h.normalized_amount('28.999999999999996','EXCEL','0.01')==Decimal('0.29')
    assert h.normalized_amount('28.000000000000004','EXCEL','0.01')==Decimal('0.28')
    assert h.normalized_amount('568.1','EXCEL','0.01') is None
    assert h.normalized_amount('568','EXCEL',None) is None


def test_known_scale_compares_excel_and_txt_in_same_units(area):
    excel = source('pafe',area)
    base,schema = h.read_excel_source('pafe',excel)
    schema['factores_excel']={'pafe':'0.01','anios':'0.01'}
    txt = area/'aV_pafe202610.txt'
    txt.write_text(record('pafe'),encoding='latin-1')
    incoming,_,_ = h.read_txt_file('pafe',txt,schema)
    m = schema['mapeo_txt']
    assert h.technical_signature(base.iloc[0],m,schema['factores_excel'])==h.technical_signature(incoming.iloc[0],m,schema['factores_excel'])
    part,details,_,_,stats = h.plan_excel_increment('pafe',base,incoming,schema)
    assert part.empty and stats['cambios_auxiliares']==1
    assert stats['modificaciones_pendientes']==0


def test_flow_spelling_homologation_preserves_meaning_and_rows():
    values=['FLUJO','Flujo','FLUJO/MES ANTERIOR','FLUJO/PENDIENTE MES ANTERIOR']
    frame = pd.DataFrame({'ORIGEN':values})
    catalog,_,_ = h.origin_analysis(frame)
    for row in catalog:
        category = 'FLUJO' if h.normalized(row['ORIGEN_ORIGINAL'])=='FLUJO' else row['ORIGEN_ORIGINAL']
        row.update(ORIGEN_HOMOLOGADO=category,ESTADO_REVISION='aprobado')
    applied = h.apply_origins(frame.copy(),catalog)
    assert applied.ORIGEN_HOMOLOGADO.tolist()==['FLUJO','FLUJO','FLUJO/MES ANTERIOR','FLUJO/PENDIENTE MES ANTERIOR']
    assert applied.ORIGEN.tolist()==values and len(applied)==len(frame)
