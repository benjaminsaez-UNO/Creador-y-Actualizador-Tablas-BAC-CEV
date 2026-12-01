from rutas_proyecto import notebook_path, renamed_stem
"""Reglas COD51 con XLSX sintéticos y SQL aislado; no usa red ni credenciales."""
import json
from pathlib import Path
import shutil
import uuid
from xml.sax.saxutils import escape
from zipfile import ZipFile

import pytest
import sqlalchemy as sa

import historico_cod51 as h
import cod51_sql as sql


HEADERS = ['Periodo', 'RUN beneficiario', 'DV', 'Fecha de solicitud', 'Ap. Paterno',
           'Ap. Materno', 'Nombres ', 'Rut AFP', 'DV', 'Causal Inconsistencia',
           'Tipo de beneficio ', 'Causal Inconsistencia 2', 'Tipo de beneficio 2',
           'Alertas', 'Obs', 'Obs_2', 'Reproceso']
ROW = ['202609', '00123456', 'K', '0', 'PRUEBA', 'CONTROL', 'NOMBRE', '00112233', '3',
       74, 10, 'Descripción causal', 'BAC', 1, 'Solo alerta', None, 'NO']


@pytest.fixture
def area():
    root = h.filesystem_path(Path(__file__).resolve().parents[1] / 'outputs' / 'cod51_tests')
    folder = root / uuid.uuid4().hex[:8]
    folder.mkdir(parents=True)
    yield folder
    assert folder.resolve().is_relative_to(root.resolve())
    shutil.rmtree(folder)


def xlsx(path, sheets):
    """Contenedor OOXML mínimo de pruebas, sin Excel ni macros."""
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    with ZipFile(path, 'w') as z:
        types = '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        types += ''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, len(sheets) + 1)) + '</Types>'
        z.writestr('[Content_Types].xml', types)
        z.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="' + rel + '/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        book = f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets>'
        links = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        for i, (title, rows) in enumerate(sheets.items(), 1):
            book += f'<sheet name="{escape(title)}" sheetId="{i}" r:id="rId{i}"/>'
            links += f'<Relationship Id="rId{i}" Type="{rel}/worksheet" Target="worksheets/sheet{i}.xml"/>'
            body = ''
            for number, row in enumerate(rows, 1):
                body += f'<row r="{number}">'
                for c, value in enumerate(row, 1):
                    column, n = '', c
                    while n:
                        n, rem = divmod(n - 1, 26)
                        column = chr(65 + rem) + column
                    address = f'{column}{number}'
                    if value is None:
                        continue
                    if isinstance(value, tuple):
                        formula, cached, kind = value
                        cache = '' if cached is None else escape(str(cached))
                        body += f'<c r="{address}" t="{kind}"><f>{escape(formula)}</f><v>{cache}</v></c>'
                    elif isinstance(value, (int, float)):
                        body += f'<c r="{address}"><v>{value}</v></c>'
                    else:
                        body += f'<c r="{address}" t="inlineStr"><is><t xml:space="preserve">{escape(value)}</t></is></c>'
                body += '</row>'
            z.writestr(f'xl/worksheets/sheet{i}.xml', f'<worksheet xmlns="{ns}"><sheetData>{body}</sheetData></worksheet>')
        z.writestr('xl/workbook.xml', book + '</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', links + '</Relationships>')
    return path


def source(area, sheets=None, period='202610'):
    return xlsx(area / f'reportcod51{period}.xlsx', sheets or {'Revisión': [HEADERS, ROW]})


def test_last_sheet_separate_periods_and_duplicate_runs(area):
    second = ROW.copy()
    second[9], second[14] = 67, 'Corregido  '
    path = source(area, {'Revisión': [HEADERS, ROW], 'Revisión 1°Archivo (1)': [HEADERS, ROW],
                         'Revisión 2°Archivo (2)': [HEADERS, ROW, second, ROW]})
    before = path.read_bytes()
    rows, meta = h.read_source(path)
    assert len(rows) == 3 and meta['beneficiarios_distintos'] == 1
    assert rows[0]['periodo_archivo'] == '202610' and rows[0]['periodo_inconsistencia'] == '202609'
    assert rows[0]['run_beneficiario'] == '00123456'
    assert rows[0]['causal_descripcion'] == 'Descripción causal'
    assert rows[1]['obs'] == 'Corregido  '
    assert len({row['auditoria_fila_origen'] for row in rows}) == 3
    assert path.read_bytes() == before


def test_january_detail_and_optional_missing_headers(area):
    missing = {13, 15, 16}  # Alertas, Obs_2, Reproceso.
    headers = [v for i, v in enumerate(HEADERS) if i not in missing]
    row = [v for i, v in enumerate(ROW) if i not in missing]
    rows, meta = h.read_source(source(area, {'DETALLE': [headers, row]}, '202601'))
    assert meta['hoja'] == 'DETALLE'
    assert set(meta['columnas_ausentes']) == {'alertas_original', 'obs_2', 'reproceso_original'}
    assert rows[0]['alertas_original'] is None


def test_november_fallback_ignores_auxiliary_rows(area):
    headers = HEADERS + ['Auxiliar']
    empty_aux = [None] * len(HEADERS) + ['valor auxiliar']
    rows, meta = h.read_source(source(area, {'Revisión 1°Archivo (32)': [headers, ROW],
                                           'Revisión 2°Archivo ()': [headers, empty_aux]}, '202611'))
    assert len(rows) == 1 and meta['hoja'] == 'Revisión 1°Archivo (32)'
    with pytest.raises(ValueError, match='no aprobada'):
        h.read_source(source(area, {'Revisión 1°Archivo': [headers, ROW],
                                   'Revisión 2°Archivo': [headers, empty_aux]}, '202612'))


def test_february_exclusion_keeps_no_personal_values(area):
    incomplete = [None] * len(HEADERS)
    incomplete[1] = '99999999'
    incomplete[2] = 'K'
    rows, meta = h.read_source(source(area, {'REVISION': [HEADERS, ROW] + [incomplete] * 11}, '202602'))
    assert len(rows) == 1 and meta['filas_excluidas_sin_inconsistencia'] == 11
    assert '99999999' not in json.dumps([rows, meta])
    other = incomplete.copy()
    other[14] = 'Hay una observación'
    with pytest.raises(ValueError, match='faltan'):
        h.read_source(source(area, {'REVISION': [HEADERS, ROW, other]}, '202602'))


def test_errors_formula_cache_and_date_zero_are_preserved(area):
    row = ROW.copy()
    row[11] = ('NA()', '#N/A', 'e')
    row[13] = ('NA()', '#N/A', 'e')
    row[15] = ('1+1', None, 'n')
    rows, meta = h.read_source(source(area, {'REVISION': [HEADERS, row]}))
    assert rows[0]['causal_descripcion'] == '#N/A'
    assert rows[0]['fecha_solicitud_original'] == '0' and rows[0]['fecha_solicitud'] is None
    assert meta['errores_excel'] == {'causal_descripcion': 1, 'alertas_original': 1}
    assert meta['formulas_sin_cache'] == {'obs_2': 1}
    assert 'NA()' in rows[0]['auditoria_celdas_json']


@pytest.mark.parametrize('raw,expected', [('20260930', '2026-09-30'), ('20260230', None),
                                         ('0', None), ('00000000', None), ('46000', None)])
def test_dates(raw, expected):
    assert h.derived_date(raw) == expected


def test_ambiguous_sheet_and_bad_dv_block_loading(area):
    with pytest.raises(ValueError, match='varias hojas'):
        h.read_source(source(area, {'REVISION 2°Archivo (1)': [HEADERS, ROW],
                                   'REVISION 2°Archivo (2)': [HEADERS, ROW]}))
    headers = HEADERS.copy()
    headers[2], headers[3] = headers[3], headers[2]
    with pytest.raises(ValueError, match='dos DV'):
        h.read_source(source(area, {'REVISION': [headers, ROW]}))


def test_local_repeat_changed_version_missing_month_and_tamper(area, monkeypatch):
    output = area / 'hist'
    path = source(area)
    monkeypatch.setattr(sql, 'sync_history', lambda *a, **k: pytest.fail('No debe conectar'))
    monkeypatch.setattr(sa, 'create_engine', lambda *a, **k: pytest.fail('No debe crear motor SQL'))
    h.prepare(area, output, emit=lambda _: None)
    state = (output / 'actual.json').read_bytes()
    h.prepare(area, output, emit=lambda _: None)
    assert (output / 'actual.json').read_bytes() == state
    changed = ROW.copy()
    changed[14] = 'Resuelto'
    xlsx(path, {'REVISION': [HEADERS, changed]})
    h.prepare(area, output, emit=lambda _: None)
    assert len(list((output / 'versiones').iterdir())) == 2
    assert h.load_current(output)[0][0]['obs'] == 'Resuelto'
    path.unlink()
    source(area, period='202611')
    h.prepare(area, output, emit=lambda _: None)
    assert len(h.load_current(output)[1]) == 2  # Conserva octubre aunque ya no esté en entrada.
    current = json.loads((output / 'actual.json').read_text(encoding='utf-8'))
    entry = current['fuentes']['202610']
    artifact = output / 'versiones' / entry['version_fuente'] / 'registros.jsonl'
    artifact.write_bytes(artifact.read_bytes() + b'\n')
    with pytest.raises(ValueError, match='Integridad'):
        h.load_current(output)


def test_failed_prepare_keeps_previous_manifest(area):
    output = area / 'hist'
    source(area)
    h.prepare(area, output, emit=lambda _: None)
    before = (output / 'actual.json').read_bytes()
    source(area, {'NO ES REVISION': [HEADERS, ROW]}, '202611')
    with pytest.raises(ValueError, match='ninguna hoja'):
        h.prepare(area, output, emit=lambda _: None)
    assert (output / 'actual.json').read_bytes() == before
    assert not (output / '.carga.lock').exists()
    assert len(h.load_current(output)[0]) == 1


def test_sql_repeat_versions_and_rollback_are_local_only(area):
    engine = sa.create_engine(sa.URL.create('sqlite', database=str(area / 'aislado.db')))
    path = source(area, {'REVISION': [HEADERS, ROW, ROW]})
    rows, meta = h.read_source(path)
    result = sql.sync_frame(engine, rows, [meta], schema=None, emit=lambda _: None)
    assert result['insertadas'] == 2
    statements, messages = [], []
    def capture(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement)
    sa.event.listen(engine, 'before_cursor_execute', capture)
    result = sql.sync_frame(engine, rows, [meta], schema=None, emit=messages.append)
    sa.event.remove(engine, 'before_cursor_execute', capture)
    assert result['insertadas'] == 0
    assert result['omitidas'] == 2
    assert not any(s.lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE ')) for s in statements)
    assert any('Archivo omitido' in message for message in messages)
    changed = ROW.copy()
    changed[14] = 'Actualizado'
    xlsx(path, {'REVISION': [HEADERS, changed]})
    new_rows, new_meta = h.read_source(path)
    sql.sync_frame(engine, new_rows, [new_meta], schema=None, emit=lambda _: None)
    with engine.connect() as c:
        assert c.scalar(sa.text('SELECT count(*) FROM hist_cod51_revision')) == 1
        assert c.scalar(sa.text('SELECT count(*) FROM hist_cod51_revision')) == 1
        assert c.scalar(sa.text('SELECT obs FROM hist_cod51_revision')) == 'Actualizado'
    # Un fallo después de insertar debe restaurar fuente, filas y versión vigente.
    newer = ROW.copy()
    newer[14] = 'No debe persistir'
    xlsx(path, {'REVISION': [HEADERS, newer]})
    bad_rows, bad_meta = h.read_source(path)
    def fail_view(*args, **kwargs):
        raise ValueError('Fallo simulado antes del COMMIT')
    from unittest.mock import patch
    def fail_insert(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith('INSERT'):
            raise ValueError('Fallo simulado después del DELETE')
    sa.event.listen(engine, 'before_cursor_execute', fail_insert)
    with pytest.raises(ValueError, match='simulado'):
        sql.sync_frame(engine, bad_rows, [bad_meta], schema=None, emit=lambda _: None)
    sa.event.remove(engine, 'before_cursor_execute', fail_insert)
    with engine.connect() as c:
        assert c.scalar(sa.text('SELECT count(*) FROM hist_cod51_revision')) == 1
        assert c.scalar(sa.text('SELECT obs FROM hist_cod51_revision')) == 'Actualizado'
    engine.dispose()


def test_postgres_ddl_has_identity_uniqueness_and_no_txt_modification():
    ddl = sql.schema_sql()
    assert 'GENERATED BY DEFAULT AS IDENTITY' in ddl
    assert 'uq_cod51_revision_fila' in ddl
    assert 'hist_cod51_revision_fuentes' not in ddl
    assert 'CREATE VIEW' not in ddl and ddl.count('CREATE TABLE') == 1
    assert 'DROP ' not in ddl and 'CREATE TABLE sbox_sopben.hist_cod51 (' not in ddl
