"""Compara el comportamiento real de los consumidores antes de la ampliación."""
from pathlib import Path
from collections import Counter
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'motor'))
sys.path.insert(0, str(ROOT.parent / 'CRUCES_AUTOMATICOS_py'))
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from db_config import get_database_config
from src.pipeline import mapear_observacion_anterior, aplicar_historico_perfeccionamiento
from src.constantes import COLUMNA_PERFECCIONAMIENTO, COLUMNA_TIPO_PERFECCIONAMIENTO, COLUMNA_PERFECCIONAMIENTO_2
from src.utils import convertir_a_fechas

OUT = ROOT / 'outputs/ampliacion_beneficios'


def main():
    cfg = get_database_config()
    engine = create_engine(URL.create('postgresql+psycopg2', username=cfg['SQL_TABLE_DB_USER'],
        password=cfg['SQL_TABLE_DB_PASSWORD'], host=cfg['SQL_TABLE_DB_HOST'],
        port=int(cfg['SQL_TABLE_DB_PORT']), database=cfg['SQL_TABLE_DB_NAME']), hide_parameters=True)
    report = []
    try:
        with engine.connect() as conn:
            conn.execute(text('SET TRANSACTION READ ONLY'))
            for path in sorted(OUT.glob('*.parquet')):
                kind, period = path.stem.split('_')
                table = f'hist_{kind}'
                old = pd.read_sql_query(text(f'SELECT * FROM sbox_sopben.{table} WHERE periodo=:p'), conn, params={'p': period})
                new = pd.read_parquet(path)
                columns = list(old.columns)
                comparable = new.reindex(columns=columns)
                differences = {c: sum((Counter(old[c])-Counter(comparable[c])).values()) for c in columns}
                base = new[['id_cliente', 'id_persona']].copy()
                checks = {}
                for benefit in ('BAC', 'CEV'):
                    name = f'Obs actual {benefit}'
                    a = mapear_observacion_anterior(base, old, name, period, table)
                    b = mapear_observacion_anterior(base, new, name, period, table)
                    checks[name] = int((a.fillna('<NULL>') != b.fillna('<NULL>')).sum())
                if kind == 'vejez':
                    base[COLUMNA_PERFECCIONAMIENTO] = 'Pendiente'
                    base[COLUMNA_TIPO_PERFECCIONAMIENTO] = 'Pendiente'
                    a = aplicar_historico_perfeccionamiento(base, old)
                    b = aplicar_historico_perfeccionamiento(base, new)
                    for c in (COLUMNA_PERFECCIONAMIENTO, COLUMNA_TIPO_PERFECCIONAMIENTO, COLUMNA_PERFECCIONAMIENTO_2):
                        sa, sb = a[c], b[c]
                        if c != COLUMNA_TIPO_PERFECCIONAMIENTO:
                            sa, sb = convertir_a_fechas(sa).dt.strftime('%Y-%m-%d'), convertir_a_fechas(sb).dt.strftime('%Y-%m-%d')
                        checks[c] = int((sa.fillna('<NULL>') != sb.fillna('<NULL>')).sum())
                item = dict(tipo=kind, periodo=period, filas_excel=len(new), filas_sql=len(old),
                            diferencias_por_columna=differences, diferencias_resultado_cruces=checks)
                report.append(item)
                print(json.dumps(item, ensure_ascii=False), flush=True)
    finally:
        engine.dispose()
        (OUT / 'compatibilidad_cruces.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
