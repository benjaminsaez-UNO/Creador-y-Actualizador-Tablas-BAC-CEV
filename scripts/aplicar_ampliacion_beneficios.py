"""Aplica la preparación conciliada y verifica los COMMIT desde otra conexión."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'motor'))
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from db_config import get_database_config
import historicos_beneficios as h
from preparar_ampliacion_beneficios import fingerprint, OUT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--aplicar', action='store_true', required=True)
    parser.parse_args()
    preparation = json.loads((OUT / 'preparacion.json').read_text(encoding='utf-8'))
    inventory = json.loads((OUT / 'inventario.json').read_text(encoding='utf-8'))
    compatibility = json.loads((OUT / 'compatibilidad_cruces.json').read_text(encoding='utf-8'))
    files = h.list_excel_files(inventory['carpeta'])
    expected = {(k, h.get_period_from_filename(p)) for p in files for k in ('vejez', 'invalidez')}
    if {(i['tipo'], i['periodo']) for i in preparation['archivos']} != expected:
        raise ValueError('La preparación no cubre todos los períodos de ambas hojas')
    if {(i['tipo'], i['periodo']) for i in compatibility} != expected:
        raise ValueError('Falta comprobar compatibilidad en todos los períodos')
    if any(any(i['diferencias_resultado_cruces'].values()) for i in compatibility):
        raise ValueError('Hay cambios de comportamiento de Cruces Automáticos pendientes de revisar')
    for path in files:
        with path.open('rb') as handle:
            digest = hashlib.file_digest(handle, 'sha256').hexdigest()
        if any(i['sha256'] != digest for i in preparation['archivos'] if i['archivo'] == path.name):
            raise ValueError(f'El Excel cambió desde la preparación: {path.name}')
    cfg = get_database_config()
    engine = create_engine(URL.create('postgresql+psycopg2', username=cfg['SQL_TABLE_DB_USER'],
        password=cfg['SQL_TABLE_DB_PASSWORD'], host=cfg['SQL_TABLE_DB_HOST'],
        port=int(cfg['SQL_TABLE_DB_PORT']), database=cfg['SQL_TABLE_DB_NAME']),
        hide_parameters=True, connect_args={'connect_timeout': 15})
    report = {'modo': 'PostgreSQL real', 'tablas': {}}
    try:
        # No escribir nada si fuentes, preparación o SQL previo cambiaron.
        frames = {'vejez': {}, 'invalidez': {}}
        with engine.connect() as conn:
            conn.execute(text('SET TRANSACTION READ ONLY'))
            for item in preparation['archivos']:
                kind, period = item['tipo'], item['periodo']
                old = pd.read_sql_query(text(f'SELECT * FROM sbox_sopben.hist_{kind} WHERE periodo=:p'), conn, params={'p': period})
                frame = pd.read_parquet(OUT / f'{kind}_{period}.parquet')
                if fingerprint(old) != item['sql_sha256'] or fingerprint(frame) != item['parquet_sha256']:
                    raise ValueError(f'Cambió SQL o la preparación de {kind} {period}')
                frames[kind][item['archivo']] = frame
        for kind in ('vejez', 'invalidez'):
            result = h.run_history(kind, inventory['carpeta'], engine=engine,
                log_file=OUT / f'carga_{kind}.log', refresh_existing=True, prepared_frames=frames[kind])
            # Lectura posterior al COMMIT, independiente de la conexión escritora.
            checks = []
            with engine.connect() as conn:
                conn.execute(text('SET TRANSACTION READ ONLY'))
                for item in preparation['archivos']:
                    if item['tipo'] != kind:
                        continue
                    frame = frames[kind][item['archivo']]
                    match = h.compare_period(conn, f'sbox_sopben.hist_{kind}', frame)
                    checks.append(dict(periodo=item['periodo'], filas=len(frame), coincide=match))
                    if not match:
                        raise ValueError(f'Verificación posterior al COMMIT falló: {kind} {item["periodo"]}')
            report['tablas'][f'hist_{kind}'] = dict(**result, verificacion_post_commit=checks)
            print(f'POST COMMIT: hist_{kind} | {len(checks)} períodos coinciden con Excel', flush=True)
    finally:
        engine.dispose()
        (OUT / 'resultado_carga.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(str(exc) if isinstance(exc, ValueError) else type(exc).__name__, flush=True)
        raise SystemExit(1)
