"""Prepara y concilia todos los cortes sin modificar SQL ni los Excel."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import argparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'motor'))
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from db_config import get_database_config
import historicos_beneficios as h

OUT = ROOT / 'outputs/ampliacion_beneficios'


def fingerprint(frame):
    payload = json.dumps([list(frame.columns), sorted(json.dumps(row, ensure_ascii=False) for row in frame.itertuples(index=False, name=None))], ensure_ascii=False)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reuse-prepared', action='store_true')
    args = parser.parse_args()
    inventory = json.loads((OUT / 'inventario.json').read_text(encoding='utf-8'))
    previous = json.loads((OUT / 'preparacion.json').read_text(encoding='utf-8')) if (OUT / 'preparacion.json').exists() else {'archivos': []}
    cfg = get_database_config()
    engine = create_engine(URL.create('postgresql+psycopg2', username=cfg['SQL_TABLE_DB_USER'],
        password=cfg['SQL_TABLE_DB_PASSWORD'], host=cfg['SQL_TABLE_DB_HOST'],
        port=int(cfg['SQL_TABLE_DB_PORT']), database=cfg['SQL_TABLE_DB_NAME']),
        connect_args={'connect_timeout': 15}, hide_parameters=True)
    report = {'modo': 'preparación local y conciliación SQL de solo lectura', 'archivos': []}
    try:
        with engine.connect() as conn:
            conn.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
            for path in h.list_excel_files(inventory['carpeta']):
                with path.open('rb') as handle:
                    digest = hashlib.file_digest(handle, 'sha256').hexdigest()
                for kind in ('vejez', 'invalidez'):
                    period = h.get_period_from_filename(path)
                    print(f'Preparando {kind} {period}', flush=True)
                    messages = []
                    cache = OUT / f'{kind}_{period}.parquet'
                    previous_item = next((i for i in previous['archivos'] if i['tipo'] == kind and i['periodo'] == period), None)
                    reusable = args.reuse_prepared and cache.exists() and previous_item and previous_item['sha256'] == digest
                    frame = pd.read_parquet(cache) if reusable else None
                    if reusable:
                        messages = list(previous_item.get('avisos', []))
                    # Los cachés anteriores a la recuperación OOXML deben
                    # releerse si contienen #VALUE! en columnas del origen.
                    numeric_errors = {}
                    if frame is not None:
                        for column, index in frame.attrs.get('columnas_origen', {}).items():
                            if column in frame:
                                for row_index in frame.index[frame[column] == '#VALUE!']:
                                    from openpyxl.utils import get_column_letter
                                    numeric_errors[f'{get_column_letter(index+1)}{row_index+2}'] = True
                    needs_recovery = numeric_errors and h.recover_numeric_date_errors(path, kind.upper(), numeric_errors)
                    if frame is None or needs_recovery:
                        frame = h.read_period_file(path, kind, messages.append)
                    frame = h.normalize_frame(frame, kind)
                    old = pd.read_sql_query(text(f'SELECT * FROM sbox_sopben.hist_{kind} WHERE periodo=:period'), conn, params={'period': period})
                    old_columns = list(old.columns)
                    comparable = frame.reindex(columns=old_columns)
                    sql_rows = Counter(old.itertuples(index=False, name=None))
                    excel_rows = Counter(comparable.itertuples(index=False, name=None))
                    item = dict(archivo=path.name, sha256=digest, tipo=kind, periodo=period,
                                filas_excel=len(frame), filas_sql=len(old), columnas=len(frame.columns),
                                filas_anteriores_no_identicas=sum((sql_rows-excel_rows).values()),
                                filas_excel_sin_identica_anterior=sum((excel_rows-sql_rows).values()),
                                sql_sha256=fingerprint(old), parquet_sha256=fingerprint(frame),
                                diferencias_por_columna={c: sum((Counter(old[c])-Counter(comparable[c])).values()) for c in old_columns},
                                no_nulos=frame.notna().sum().to_dict(),
                                mapeo=frame.attrs['columnas_origen'], avisos=messages)
                    frame.to_parquet(cache, index=False)
                    report['archivos'].append(item)
                    print(json.dumps({k: v for k, v in item.items() if k not in ('no_nulos', 'mapeo', 'avisos')}, ensure_ascii=False), flush=True)
    finally:
        engine.dispose()
        (OUT / 'preparacion.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
