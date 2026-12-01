"""Emparejamiento de revisiones: claves completas, duplicados y observaciones."""
from copy import deepcopy
import json
import pytest
import historico_cod51 as h
from test_historico_cod51 import area, source, HEADERS, ROW


def row(**changes):
    value = {key: 'x' for key in h.BUSINESS}
    value.update(obs=None, obs_2=None, reproceso_original='SI', auditoria_fila_origen=2,
                 auditoria_celdas_json='{}', calidad_detalle_json='[]')
    value.update(changes)
    return value


def test_obs_from_first_reproceso_from_second_and_originals_preserved():
    base = row(obs='Agregado', obs_2=None)
    first = row(obs='Se corrigió la tasa de interés', obs_2='Validado con IPS', reproceso_original=None)
    result, missing, stats = h.merge_observations([base], [first], 'Primera', 'Segunda')
    assert not missing and stats['campos_obs_recuperados'] == 2
    assert result[0]['obs'] == first['obs'] and result[0]['obs_2'] == first['obs_2']
    assert result[0]['reproceso_original'] == 'SI'
    audit = json.loads(result[0]['auditoria_celdas_json'])['consolidacion_revisiones']
    assert audit['obs_segunda_original'] == 'Agregado' and audit['filas_primera'] == [2]


@pytest.mark.parametrize('field', h.MATCH_FIELDS)
def test_any_different_key_column_prevents_copy(field):
    base = row(obs='Agregado')
    first = row(obs='Detalle primera')
    first[field] = 'otro valor'
    result, missing, stats = h.merge_observations([base], [first], 'Primera', 'Segunda')
    assert result[0]['obs'] == 'Agregado' and len(missing) == 1
    assert stats['filas_coincidentes'] == 0


def test_blank_first_uses_second_and_duplicates_do_not_multiply():
    first = row(obs=None)
    base = row(obs='Detalle segunda')
    result, _, _ = h.merge_observations([base, deepcopy(base)], [first, deepcopy(first)], 'R1', 'R2')
    assert len(result) == 2 and all(r['obs'] == 'Detalle segunda' for r in result)
    conflicting = row(obs='Distinta')
    with pytest.raises(ValueError, match='contradictorias'):
        h.merge_observations([base], [row(obs='Original'), conflicting], 'R1', 'R2')


def test_read_two_sheets_and_hash_integrity(area):
    first, second = ROW.copy(), ROW.copy()
    first[14:17] = ['Detalle primera', 'Comprobado', None]
    second[14:17] = ['Agregado', None, 'SI']
    path = source(area, {'REVISION 1° Archivo': [HEADERS, first], 'REVISION 2° Archivo': [HEADERS, second]})
    records, meta = h.read_source(path)
    assert records[0]['obs'] == 'Detalle primera'
    assert meta['consolidacion']['filas_coincidentes'] == 1
    check = {k: v for k, v in records[0].items() if k != 'auditoria_hash_registro'}
    assert h.digest(h.json_bytes(check)) == records[0]['auditoria_hash_registro']


def test_approved_format_equivalence_does_not_change_originals():
    base = row(run_beneficiario='123', fecha_solicitud_original='0', nombres='NOMBRE', obs='Agregado')
    first = row(run_beneficiario='000123', fecha_solicitud_original='00000000', nombres='NOMBRE  ', obs='Detallada')
    result, missing, _ = h.merge_observations([base], [first], 'R1', 'R2')
    assert not missing and result[0]['obs'] == 'Detallada'
    assert result[0]['run_beneficiario'] == '123' and result[0]['fecha_solicitud_original'] == '0'
    assert first['run_beneficiario'] == '000123' and first['nombres'] == 'NOMBRE  '


def test_union_keeps_first_only_with_same_row_number_and_sql_is_idempotent(area):
    import sqlalchemy as sa
    import cod51_sql as sql
    one, two = ROW.copy(), ROW.copy()
    one[9] = 67
    path = source(area, {'REVISION 1° Archivo': [HEADERS, one], 'REVISION 2° Archivo': [HEADERS, two]})
    records, meta = h.read_source(path)
    assert len(records) == 2
    assert {r['revision_presencia'] for r in records} == {'solo_primera', 'solo_segunda'}
    assert [r['auditoria_fila_origen'] for r in records] == [2, 2]
    engine = sa.create_engine(sa.URL.create('sqlite', database=str(area/'consolidado.db')))
    try:
        assert sql.sync_frame(engine, records, [meta], schema=None, emit=lambda _: None)['insertadas'] == 2
        assert sql.sync_frame(engine, records, [meta], schema=None, emit=lambda _: None)['omitidas'] == 2
    finally:
        engine.dispose()
    output = area/'versiones_locales'
    h.prepare(area, output, emit=lambda _: None)
    previous = (output/'actual.json').read_bytes()
    h.prepare(area, output, emit=lambda _: None)
    assert (output/'actual.json').read_bytes() == previous
