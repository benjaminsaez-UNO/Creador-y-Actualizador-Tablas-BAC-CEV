"""Inventario de fuentes y SQL de solo lectura; nunca muestra valores personales."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'motor'))
import openpyxl
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from db_config import get_database_config
from historicos_beneficios import list_excel_files, get_period_from_filename


def main():
    nb = json.loads((ROOT / 'procesos/beneficios/historico_vejez_excel.ipynb').read_text(encoding='utf-8'))
    source = '\n'.join(''.join(c['source']) for c in nb['cells'])
    import re
    folder = re.search(r'INPUT_FOLDER\s*=\s*r"([^"]+)"', source)[1]
    result = {'carpeta': folder, 'fuentes': [], 'sql': {}}
    for path in list_excel_files(folder):
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            for kind in ('vejez', 'invalidez'):
                sheet = next(s for s in book if s.title.strip().lower() == kind)
                headers = next(sheet.iter_rows(values_only=True))
                item = dict(archivo=path.name, periodo=get_period_from_filename(path), hoja=kind,
                            filas_estimadas=sheet.max_row - 1,
                            encabezados=[str(h) if h is not None else None for h in headers])
                result['fuentes'].append(item)
                print(path.name, kind, sheet.max_row - 1, len(headers), flush=True)
        finally:
            book.close()
    cfg = get_database_config()
    engine = create_engine(URL.create('postgresql+psycopg2', username=cfg['SQL_TABLE_DB_USER'],
        password=cfg['SQL_TABLE_DB_PASSWORD'], host=cfg['SQL_TABLE_DB_HOST'],
        port=int(cfg['SQL_TABLE_DB_PORT']), database=cfg['SQL_TABLE_DB_NAME']),
        connect_args={'connect_timeout': 15}, hide_parameters=True)
    try:
        with engine.connect() as conn:
            conn.execute(text('SET TRANSACTION READ ONLY'))
            for table in ('hist_vejez', 'hist_invalidez'):
                columns = conn.execute(text('''SELECT column_name, data_type FROM information_schema.columns
                    WHERE table_schema='sbox_sopben' AND table_name=:table ORDER BY ordinal_position'''), {'table': table}).mappings().all()
                periods = conn.execute(text(f'SELECT periodo, count(*) AS filas FROM sbox_sopben.{table} GROUP BY periodo ORDER BY periodo')).mappings().all()
                result['sql'][table] = dict(columnas=[dict(r) for r in columns], periodos=[dict(r) for r in periods])
                print(table, json.dumps(result['sql'][table], ensure_ascii=False), flush=True)
    except Exception as exc:
        result['error_sql'] = type(exc).__name__
        print('SQL:', type(exc).__name__, flush=True)
    finally:
        engine.dispose()
        out = ROOT / 'outputs/ampliacion_beneficios/inventario.json'
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
