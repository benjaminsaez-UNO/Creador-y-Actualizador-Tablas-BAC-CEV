"""Quita columnas auxiliares excluidas; respaldo y validación íntegra del resto."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'motor'))
from sqlalchemy import create_engine,text
from sqlalchemy.engine import URL
from db_config import get_database_config
from beneficios_esquema import EXCLUDED_COLUMNS


def different_rows(conn,left,right):
    return conn.execute(text(f'''SELECT EXISTS(SELECT 1 FROM (
        ({left} EXCEPT ALL {right}) UNION ALL ({right} EXCEPT ALL {left})
        ) AS diferencias LIMIT 1)''')).scalar_one()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--aplicar',action='store_true')
    args=parser.parse_args()
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    out=ROOT/'outputs/columnas_auxiliares_beneficios'/stamp
    out.mkdir(parents=True,exist_ok=True)
    cfg=get_database_config()
    engine=create_engine(URL.create('postgresql+psycopg2',username=cfg['SQL_TABLE_DB_USER'],password=cfg['SQL_TABLE_DB_PASSWORD'],host=cfg['SQL_TABLE_DB_HOST'],port=int(cfg['SQL_TABLE_DB_PORT']),database=cfg['SQL_TABLE_DB_NAME']),hide_parameters=True,connect_args={'connect_timeout':15})
    report={'modo':'aplicar' if args.aplicar else 'solo lectura','estado':'pendiente','tablas':{}}
    try:
        with engine.begin() as conn:
            if args.aplicar:
                conn.execute(text("SET LOCAL lock_timeout='30s'"))
                for table in ('hist_invalidez','hist_vejez'):
                    conn.execute(text('SELECT pg_advisory_xact_lock(hashtext(:target))'),{'target':'sbox_sopben.'+table})
                for table in ('hist_invalidez','hist_vejez'):
                    conn.execute(text(f'LOCK TABLE "sbox_sopben"."{table}" IN SHARE ROW EXCLUSIVE MODE'))
            else:
                conn.execute(text('SET TRANSACTION READ ONLY'))
            quote=conn.dialect.identifier_preparer.quote_identifier
            for table in ('hist_vejez','hist_invalidez'):
                qualified=f'"sbox_sopben".{quote(table)}'
                columns=[dict(r) for r in conn.execute(text('''SELECT attname,format_type(atttypid,atttypmod) AS tipo
                    FROM pg_attribute WHERE attrelid=to_regclass(:table) AND attnum>0 AND NOT attisdropped ORDER BY attnum'''),{'table':'sbox_sopben.'+table}).mappings()]
                if not columns:
                    raise ValueError('Tabla no encontrada: '+table)
                drop=[c['attname'] for c in columns if c['attname'] in EXCLUDED_COLUMNS]
                remaining=[c for c in columns if c['attname'] not in EXCLUDED_COLUMNS]
                if 'id_persona' not in {c['attname'] for c in remaining}:
                    raise ValueError('No se encontró la id_persona principal: '+table)
                periods=[dict(r) for r in conn.execute(text(f'SELECT periodo,count(*) AS filas FROM {qualified} GROUP BY periodo ORDER BY periodo')).mappings()]
                permissions=conn.execute(text('SELECT relacl::text FROM pg_class WHERE oid=to_regclass(:table)'),{'table':'sbox_sopben.'+table}).scalar_one()
                item=dict(columnas_antes=len(columns),columnas_despues=len(remaining),eliminadas=drop,
                          filas=sum(i['filas'] for i in periods),periodos=periods,
                          columnas_restantes=remaining,permisos_antes=permissions)
                report['tablas'][table]=item
                print(table,json.dumps({k:item[k] for k in ('columnas_antes','columnas_despues','eliminadas','filas')},ensure_ascii=False),flush=True)
                if not args.aplicar or not drop:
                    continue
                backup=f'{table}_respaldo_aux_{stamp}'
                conn.execute(text(f'CREATE TABLE "sbox_sopben".{quote(backup)} AS TABLE {qualified}'))
                item['respaldo']='sbox_sopben.'+backup
                conn.execute(text(f'ALTER TABLE {qualified} '+', '.join(f'DROP COLUMN {quote(c)} RESTRICT' for c in drop)))
                actual=[dict(r) for r in conn.execute(text('''SELECT attname,format_type(atttypid,atttypmod) AS tipo
                    FROM pg_attribute WHERE attrelid=to_regclass(:table) AND attnum>0 AND NOT attisdropped ORDER BY attnum'''),{'table':'sbox_sopben.'+table}).mappings()]
                if actual!=remaining:
                    raise ValueError('Cambió otra columna o su orden/tipo: '+table)
                current_permissions=conn.execute(text('SELECT relacl::text FROM pg_class WHERE oid=to_regclass(:table)'),{'table':'sbox_sopben.'+table}).scalar_one()
                if current_permissions!=permissions:
                    raise ValueError('Cambiaron los permisos: '+table)
                current_periods=[dict(r) for r in conn.execute(text(f'SELECT periodo,count(*) AS filas FROM {qualified} GROUP BY periodo ORDER BY periodo')).mappings()]
                if current_periods!=periods:
                    raise ValueError('Cambió el número de filas: '+table)
        if not args.aplicar:
            report['estado']='diagnóstico de solo lectura OK'
            return
        report['estado']='COMMIT confirmado'
        print('COMMIT confirmado: columnas auxiliares eliminadas de ambas tablas',flush=True)
        with engine.connect() as conn:
            conn.execute(text('SET TRANSACTION READ ONLY'))
            quote=conn.dialect.identifier_preparer.quote_identifier
            for table,item in report['tablas'].items():
                if not item.get('respaldo'):
                    item['ya_ausentes']=True
                    continue
                names=', '.join(quote(c['attname']) for c in item['columnas_restantes'])
                schema,backup=item['respaldo'].split('.')
                if different_rows(conn,f'SELECT {names} FROM {quote(schema)}.{quote(backup)}',f'SELECT {names} FROM "sbox_sopben".{quote(table)}'):
                    raise ValueError('Cambió el contenido de las columnas conservadas: '+table)
                active={r[0] for r in conn.execute(text('''SELECT column_name FROM information_schema.columns WHERE table_schema='sbox_sopben'
                    AND table_name=:table'''),{'table':table})}
                if active & EXCLUDED_COLUMNS:
                    raise ValueError('Persisten columnas que debían eliminarse: '+table)
                item['contenido_restante_verificado']=True
                print(table+': resto de columnas y todas las filas coinciden con el respaldo',flush=True)
        report['estado']='COMMIT confirmado y verificación completa OK'
    finally:
        engine.dispose()
        (out/'resultado_sql.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('Informe:',out/'resultado_sql.json',flush=True)


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print(str(exc) if isinstance(exc,ValueError) else type(exc).__name__,flush=True)
        raise SystemExit(1)
