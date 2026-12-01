from rutas_proyecto import notebook_path, renamed_stem
"""Pruebas con filas sintéticas y conexiones dobles; no acceden a PostgreSQL."""
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest

import historicos_beneficios as h
from test_historicos_pafe import area


@pytest.mark.parametrize("kind", ["vejez", "invalidez"])
@pytest.mark.parametrize("october", [False, True])
def test_headers_preserve_stock_and_group(kind, october):
    headers = list(h.RAW_COLUMNS)
    if kind == "invalidez":
        headers = headers[:2] + headers[5:]
        if not october:
            headers[headers.index("Grupo BAC")] = "Grupo de personas"
    if october:
        headers = [c.replace("Tipo de stock/flujo", "Tipo Stock/Flujo") for c in headers]
    mapping = h.column_mapping(headers, kind, lambda message: None)
    assert headers[mapping["grupo_bac"]] == ("Grupo de personas" if kind == "invalidez" and not october else "Grupo BAC")
    assert "tipo_de_stock_flujo_bac" in mapping
    assert "tipo_de_stock_flujo_cev" in mapping


def test_unknown_and_ambiguous_headers_fail():
    with pytest.raises(ValueError, match="Faltan columnas"):
        h.column_mapping(["id_cliente"], "vejez", print)
    with pytest.raises(ValueError, match="ambiguos"):
        h.column_mapping(h.RAW_COLUMNS + ["Tipo Stock/Flujo BAC"], "vejez", print)


def test_legacy_first_person_column_is_retained():
    headers = ["id_persona", *h.RAW_COLUMNS]
    messages = []
    assert h.column_mapping(headers, "vejez", messages.append)["id_persona"] == 0
    assert "primera" in messages[0]


@pytest.mark.parametrize("name,period", [
    ("BASE_DE_DATOS_OCTUBRE_2026.xlsx", "202610"),
    ("BASE DE DATOS_SEPTIEMBRE_2026.xlsx", "202609"),
    ("BASE_202610.xlsx", "202610"),
])
def test_period(name, period):
    assert h.get_period_from_filename(Path(name)) == period


def test_read_values_and_nulls_in_invalidez(monkeypatch):
    headers = [c for c in h.RAW_COLUMNS if h.normalize_column_name(c) not in h.INVALIDEZ_ABSENT]
    headers = [c.replace("Tipo de stock/flujo", "Tipo Stock/Flujo") for c in headers]
    values = ["STOCK" if "Stock/Flujo" in c else "0" for c in headers]
    book = MagicMock()
    book.sheetnames = ["INVALIDEZ"]
    book.__getitem__.return_value.iter_rows.return_value = iter([headers, values, [None]*len(headers)])
    monkeypatch.setattr(h.openpyxl, "load_workbook", lambda *a, **k: book)
    frame = h.read_period_file(Path("BASE_OCTUBRE_2026.xlsx"), "invalidez")
    assert len(frame) == 1
    assert frame.iloc[0]["tipo_de_stock_flujo_bac"] == "STOCK"
    assert frame.iloc[0]["id_cliente"] == "0"
    assert frame.iloc[0]["tipo_perfeccionamiento"] is None
    book.close.assert_called_once()


def fake_engine(monkeypatch, existing=False, fail=False):
    engine, conn = MagicMock(), MagicMock()
    inspector = MagicMock()
    inspector.has_schema.return_value = True
    inspector.has_table.return_value = existing
    inspector.get_columns.return_value = [{"name": c} for c in h.FINAL_COLUMNS]
    conn.execute.return_value.first.return_value = (1,) if existing else None
    conn.dialect.identifier_preparer.quote_identifier.side_effect = lambda value: f'"{value}"'
    @contextmanager
    def begin():
        yield conn
        if fail:
            raise RuntimeError("commit failed")
    engine.begin = begin
    monkeypatch.setattr(h, "inspect", lambda c: inspector)
    return engine


def test_existing_period_skips_excel_and_logs_reason(area, monkeypatch):
    (area/"BASE_OCTUBRE_2026.xlsx").touch()
    read = MagicMock(side_effect=AssertionError("No debe leer"))
    monkeypatch.setattr(h, "read_period_file", read)
    log = area/"hist.log"
    h.run_history("vejez", area, log_file=log, engine=fake_engine(monkeypatch, existing=True))
    output = log.read_text(encoding="utf-8")
    assert "ya existente en SQL" in output
    assert "Archivos procesados: 0" in output
    assert "Archivos omitidos: 1" in output
    read.assert_not_called()


@pytest.mark.parametrize("fail", [False, True])
def test_loaded_only_after_commit(area, monkeypatch, fail):
    (area/"BASE_OCTUBRE_2026.xlsx").touch()
    frame = pd.DataFrame([["202610"] + ["dato"]*len(h.COLUMNS)], columns=h.FINAL_COLUMNS)
    monkeypatch.setattr(h, "read_period_file", lambda *args: frame)
    monkeypatch.setattr(pd.DataFrame, "to_sql", lambda *a, **k: None)
    monkeypatch.setattr(h, 'compare_period', lambda *a: True)
    log = area/"hist.log"
    engine = fake_engine(monkeypatch, fail=fail)
    if fail:
        with pytest.raises(RuntimeError):
            h.run_history("vejez", area, log_file=log, engine=engine)
    else:
        h.run_history("vejez", area, log_file=log, engine=engine)
    output = log.read_text(encoding="utf-8")
    assert ("COMMIT confirmado:" in output) == (not fail)
    assert f"Archivos procesados: {0 if fail else 1}" in output
    assert f"Fin ETL status={'ERROR' if fail else 'OK'}" in output


def test_two_sources_same_period_fail_before_connection(area):
    for name in ["A_OCTUBRE_2026.xlsx", "B_OCTUBRE_2026.xlsx"]:
        (area/name).touch()
    with pytest.raises(ValueError, match="mismo período"):
        h.run_history("vejez", area, log_file=area/"hist.log")


def test_age_exclusions_preserve_real_dates_and_all_heavy_work():
    from datetime import datetime
    headers = [*h.RAW_COLUMNS, datetime(2025, 7, 31), '01-01-2026', '30-11-2026',
               datetime(2026, 9, 30), 'Edad al 31-10-2026', 'Edad a la fecha de pensión',
               'Edad al 31-10-2026 con trabajo pesado BAC', 'fec_nacimiento',
               'fec_cumplimiento_edad_legal', 'validación fec_edad_legal',
               'VALIDACIÓN % ASIGNACIÓN CEV', 'Traspaso de prima acr']
    mapping = h.column_mapping(headers, 'vejez', lambda m: None)
    assert {'edad_al_31_07_2025', 'edad_al_01_01_2026', 'edad_a_la_fecha_de_pension',
            'edad_al_31_10_2026_con_trabajo_pesado_bac', 'fec_nacimiento',
            'fec_cumplimiento_edad_legal', 'validacion_fec_edad_legal',
            'validacion_asignacion_cev', 'traspaso_de_prima_acr'} <= mapping.keys()
    assert not any('30_11_2026' in c or '30_09_2026' in c for c in mapping)
    assert 'edad_al_31_10_2026' not in mapping


@pytest.mark.parametrize('kind', ['vejez', 'invalidez'])
def test_december_contract_and_missing_required_validation(kind):
    headers = h.DECEMBER_HEADERS[kind]
    mapping = h.column_mapping(headers, kind, lambda m: None, '202612')
    assert 'validacion_fec_edad_legal' in mapping
    assert 'validacion_asignacion_cev' in mapping
    assert 'cambio_clasificacion_bac_por_trabajo_pesado' in mapping
    assert 'edad_al_31_10_2026_con_trabajo_pesado_cev' in mapping
    assert not any(c.startswith(('30_', '31_')) for c in mapping)
    with pytest.raises(ValueError, match='desde diciembre'):
        h.column_mapping([c for c in headers if 'validación fec' not in c], kind, lambda m: None, '202612')


def test_repeated_source_columns_are_preserved_without_inventing_meaning():
    headers = [*h.RAW_COLUMNS, 'id_persona', 'fec_nacimiento', 'fec_nacimiento',
               'TP_2_BAC', 'TP_2_BAC']
    mapping = h.column_mapping(headers, 'vejez', lambda m: None)
    assert mapping['id_persona'] == 1
    assert mapping['id_persona_repetida_2'] == len(h.RAW_COLUMNS)
    assert 'fec_nacimiento_repetida_2' in mapping
    assert 'tp_2_bac_repetida_2' in mapping
    assert 'tp_2_bac_con_limite' not in mapping


def test_postgres_identifier_limit_does_not_merge_long_headers():
    a = h.sql_column('dato ' * 20 + ' BAC', 'vejez')
    b = h.sql_column('dato ' * 20 + ' CEV', 'vejez')
    assert len(a) <= 63 and len(b) <= 63 and a != b


def test_full_sql_comparison_includes_duplicates_and_nulls(monkeypatch):
    conn = MagicMock()
    conn.dialect.identifier_preparer.quote_identifier.side_effect = lambda c: f'"{c}"'
    source = pd.DataFrame([['202610', None], ['202610', 'A'], ['202610', 'A']], columns=['periodo', 'dato'])
    monkeypatch.setattr(pd, 'read_sql_query', lambda *a, **k: source.iloc[::-1])
    assert h.compare_period(conn, 'tabla', source)
    monkeypatch.setattr(pd, 'read_sql_query', lambda *a, **k: source.iloc[:2])
    assert not h.compare_period(conn, 'tabla', source)
    sql_nulls = source.astype(object).where(source.notna(), None)
    mixed = source.copy()
    mixed.loc[0, 'dato'] = float('nan')
    monkeypatch.setattr(pd, 'read_sql_query', lambda *a, **k: sql_nulls)
    assert h.compare_period(conn, 'tabla', mixed)


def test_numeric_date_recovery_preserves_original_number_and_real_excel_error(area):
    from zipfile import ZipFile
    path = area/'fuente.xlsx'
    with ZipFile(path, 'w') as z:
        z.writestr('xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="VEJEZ" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="2"><c r="A2" s="1" t="n"><v>19651010</v></c><c r="B2" t="e"><v>#VALUE!</v></c></row></sheetData></worksheet>')
    assert h.recover_numeric_date_errors(path, 'VEJEZ', {'A2': True, 'B2': True}) == {'A2': '19651010'}


def test_unnamed_column_values_are_retained(monkeypatch):
    headers = [*h.RAW_COLUMNS, None]
    values = ['dato'] * len(headers)
    book = MagicMock()
    book.sheetnames = ['VEJEZ']
    book.__getitem__.return_value.iter_rows.return_value = iter([headers, values])
    monkeypatch.setattr(h.openpyxl, 'load_workbook', lambda *a, **k: book)
    frame = h.read_period_file(Path('BASE_OCTUBRE_2026.xlsx'), 'vejez')
    assert frame.iloc[0][f'columna_sin_encabezado_{len(headers)}'] == 'dato'


@pytest.mark.parametrize('valid', [False, True])
def test_refresh_backs_up_before_delete_and_only_confirms_verified_commit(area, monkeypatch, valid):
    (area/'BASE_OCTUBRE_2026.xlsx').touch()
    engine = fake_engine(monkeypatch, existing=True)
    with engine.begin() as conn:
        pass
    frame = pd.DataFrame([['202610'] + ['dato'] * len(h.COLUMNS)], columns=h.FINAL_COLUMNS)
    monkeypatch.setattr(h, 'read_period_file', lambda *a: frame)
    monkeypatch.setattr(pd.DataFrame, 'to_sql', lambda *a, **k: None)
    monkeypatch.setattr(h, 'compare_period', lambda *a: valid)
    kwargs = dict(log_file=area/'hist.log', engine=engine, refresh_existing=True)
    if valid:
        result = h.run_history('vejez', area, **kwargs)
        assert result['respaldo'].startswith('sbox_sopben.hist_vejez_respaldo_')
    else:
        with pytest.raises(ValueError, match='comparación completa'):
            h.run_history('vejez', area, **kwargs)
    sql = [str(c.args[0]) for c in conn.execute.call_args_list]
    assert next(i for i, s in enumerate(sql) if s.startswith('CREATE TABLE')) < next(i for i, s in enumerate(sql) if s.startswith('DELETE'))
    assert ('COMMIT confirmado:' in (area/'hist.log').read_text(encoding='utf-8')) == valid
