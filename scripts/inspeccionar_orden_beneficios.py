"""Inventario SQL de columnas y dependencias sin modificar datos."""
from pathlib import Path
import json
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'motor'))
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from db_config import get_database_config

def main():
    cfg = get_database_config()
    engine = create_engine(URL.create('postgresql+psycopg2', username=cfg['SQL_TABLE_DB_USER'], password=cfg['SQL_TABLE_DB_PASSWORD'], host=cfg['SQL_TABLE_DB_HOST'], port=int(cfg['SQL_TABLE_DB_PORT']), database=cfg['SQL_TABLE_DB_NAME']), hide_parameters=True, connect_args={'connect_timeout': 15})
    report = {}
    try:
        with engine.connect() as conn:
            conn.execute(text('SET TRANSACTION READ ONLY'))
            for table in ('hist_vejez', 'hist_invalidez'):
                params = {'table': 'sbox_sopben.' + table}
                queries = {
                    'tabla': "SELECT c.oid, c.relkind, pg_get_userbyid(c.relowner) AS owner, c.relacl::text AS acl, c.relrowsecurity, c.relforcerowsecurity, obj_description(c.oid) AS comentario FROM pg_class c WHERE c.oid=to_regclass(:table)",
                    'columnas': "SELECT attname, attnum, format_type(atttypid,atttypmod) AS tipo, attnotnull, attidentity, attgenerated FROM pg_attribute WHERE attrelid=to_regclass(:table) AND attnum>0 AND NOT attisdropped ORDER BY attnum",
                    'dependencias': "SELECT pg_describe_object(d.classid,d.objid,d.objsubid) AS objeto, d.deptype FROM pg_depend d WHERE d.refobjid=to_regclass(:table) ORDER BY 1",
                    'constraints': "SELECT conname, contype, pg_get_constraintdef(oid) AS definicion FROM pg_constraint WHERE conrelid=to_regclass(:table) OR confrelid=to_regclass(:table)",
                    'indices': "SELECT indexdef FROM pg_indexes WHERE schemaname='sbox_sopben' AND tablename=split_part(:table,'.',2)",
                    'triggers': "SELECT tgname FROM pg_trigger WHERE tgrelid=to_regclass(:table) AND NOT tgisinternal",
                    'grants': "SELECT grantee, privilege_type, is_grantable FROM information_schema.role_table_grants WHERE table_schema='sbox_sopben' AND table_name=split_part(:table,'.',2)",
                    'periodos': f'SELECT periodo, count(*) AS filas FROM sbox_sopben.{table} GROUP BY periodo ORDER BY periodo',
                }
                report[table] = {name: [dict(r) for r in conn.execute(text(sql), params).mappings()] for name, sql in queries.items()}
                print(table, json.dumps(report[table], ensure_ascii=False), flush=True)
    finally:
        engine.dispose()
        out=ROOT/'outputs/orden_beneficios'
        out.mkdir(parents=True, exist_ok=True)
        (out/'estructura_previa.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

if __name__ == '__main__':
    main()
