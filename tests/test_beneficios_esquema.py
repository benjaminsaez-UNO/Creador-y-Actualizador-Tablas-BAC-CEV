"""La consolidación conserva valores por fila y detiene mezclas ambiguas."""
import pandas as pd
import pytest
from beneficios_esquema import normalize_frame, canonical_column, ordered_columns
import historicos_beneficios as h


def test_monthly_taps_and_concessions_share_one_column_per_benefit():
    source = pd.DataFrame({'periodo':['202602','202603','202610'],
        'taps_prel_bac_02_2026':['FEB',None,None],
        'taps_prel_bac_03_2026':[None,'MAR',None], 'taps_prel_bac':[None,None,'OCT'],
        'no_concesion_cev_02_2026':['A',None,None],
        'no_concesion_cev_03_2026':[None,'B',None]})
    result=normalize_frame(source,'vejez')
    assert result['taps_prel_bac'].tolist()==['FEB','MAR','OCT']
    assert result['no_concesion_cev'].iloc[:2].tolist()==['A','B']
    assert not any(c.endswith(('_02_2026','_03_2026')) for c in result)


def test_conflicting_values_are_not_overwritten():
    with pytest.raises(ValueError,match='Valores distintos'):
        normalize_frame(pd.DataFrame({'taps_prel_bac':['A'],'taps_prel_bac_02_2026':['B']}),'vejez')


def test_heavy_work_keeps_each_age_and_its_original_cutoff():
    source=pd.DataFrame({'edad_al_31_07_2026_con_trabajo_pesado':['65',None],
        'edad_al_31_08_2026_con_trabajo_pesado':[None,'66'],
        'edad_al_31_07_2026_con_trabajo_pesado_repetida_2':['60',None],
        'edad_al_31_08_2026_con_trabajo_pesado_repetida_2':[None,'61'],
        'edad_al_01_01_2026_con_trabajo_pesado_stock_bac':['64','65'],
        'edad_al_31_07_2025_con_trabajo_pesado_bac':['63','64']})
    result=normalize_frame(source,'vejez')
    assert result['edad_al_corte_con_trabajo_pesado_bac'].tolist()==['65','66']
    assert result['edad_al_corte_con_trabajo_pesado_cev'].tolist()==['60','61']
    assert result['fecha_corte_edad_trabajo_pesado_bac'].tolist()==['2026-07-31','2026-08-31']
    assert result['fecha_corte_edad_trabajo_pesado_cev'].tolist()==['2026-07-31','2026-08-31']
    assert 'edad_al_01_01_2026_con_trabajo_pesado_stock_bac' in result
    assert 'edad_al_31_07_2025_con_trabajo_pesado_bac' in result


def test_different_cutoffs_in_same_row_are_not_collapsed_silently():
    with pytest.raises(ValueError,match='fecha_corte_edad'):
        normalize_frame(pd.DataFrame({'edad_al_31_07_2026_con_trabajo_pesado':['65'],
            'edad_al_31_08_2026_con_trabajo_pesado':['65']}),'vejez')


def test_legacy_consumed_fields_are_unchanged_and_rows_are_not_deduplicated():
    source=pd.DataFrame([['202608']+['dato']*len(h.COLUMNS)]*2,columns=h.FINAL_COLUMNS)
    result=normalize_frame(source,'vejez')
    pd.testing.assert_frame_equal(source,result[h.FINAL_COLUMNS])
    assert len(result)==2


def test_order_uses_august_core_sequence():
    core=['id_persona','id_cliente','num_tramite_pension','fec_nacimiento','sexo',
          'traspaso_de_prima_acr','perfeccionamiento_seleccion_fecha_de_pension',
          'taps_prel_cev','taps_prel_bac','no_concesion_cev','cod51_cev','obs_actual_bac']
    order=ordered_columns(['periodo',*reversed(core)],'vejez')
    assert order==['periodo',*core]


def test_future_heavy_work_cutoff_does_not_require_october_heading():
    headers=[c.replace('31-10-2026 con trabajo pesado','30-11-2026 con trabajo pesado') for c in h.DECEMBER_HEADERS['vejez']]
    h.column_mapping(headers,'vejez',lambda m:None,'202701')
    assert canonical_column('fec_cumplimiento_edad_legal')=='fec_cumplimiento_edad_legal'


def test_requested_auxiliary_columns_are_removed_without_losing_rows_or_primary_id():
    source=pd.DataFrame({'periodo':['202608','202608'], 'id_persona':['001','002'],
        'query_id_cliente':['auxiliar','auxiliar'], 'query_num_tramite':['1','2'],
        'id_persona_repetida_2':['otro1','otro2'], 'obs_actual_bac':['A','B']})
    result=normalize_frame(source,'vejez')
    assert len(result)==len(source)
    assert result['id_persona'].tolist()==['001','002']
    assert result['obs_actual_bac'].tolist()==['A','B']
    assert not {'query_id_cliente','query_num_tramite','id_persona_repetida_2'} & set(result)
    assert ordered_columns(list(source),'invalidez')==['periodo','id_persona','obs_actual_bac']


@pytest.mark.parametrize('kind',['vejez','invalidez'])
def test_legacy_auxiliary_block_and_old_aliases_are_excluded(kind):
    removed=['valida_semo','potenciales_salida','info_adicional_bac','info_adicional_cev',
        'seraps_cev','seraps_bac','columna_sin_encabezado_87','envio',
        'potenciales_12_2025','potenciales_01_2026','potencial_periodo',
        'potencial_historico_completo','potencial_historico','periodo_potencial_historico',
        'potencial_historico_cev','potenciales_salida_01_2026','potencial_02_2026']
    source=pd.DataFrame({c:['dato','otro'] for c in removed})
    source['periodo']=['202602','202603']
    source['id_persona']=['001','002']
    source['validacion_fec_edad_legal']=['OK','REVISAR']
    source['validacion_asignacion_cev']=['SI','NO']
    source['potencial_sonda']=['A','B']
    source['historico_bac']=['H1','H2']
    result=normalize_frame(source,kind)
    assert not set(removed) & set(result)
    pd.testing.assert_frame_equal(result[source.columns[-6:]],source[source.columns[-6:]])
    assert len(result)==2


def test_conflicting_removed_aliases_do_not_block_a_future_load():
    source=pd.DataFrame({'periodo':['202603'],'potencial_periodo':['A'],
        'potencial_02_2026':['B'],'id_persona':['001']})
    result=normalize_frame(source,'vejez')
    assert list(result)==['periodo','id_persona']
