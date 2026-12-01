"""Consolida columnas y ordena ambas tablas en una transacción respaldada."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'motor'))
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from db_config import get_database_config
import historicos_beneficios as h
from planificar_orden_beneficios import OUT, make_projection, conflict_expressions


def different_rows(conn, left, right):
    return conn.execute(text(f'''SELECT EXISTS(SELECT 1 FROM (
        ({left} EXCEPT ALL {right}) UNION ALL ({right} EXCEPT ALL {left})
        ) AS diferencias LIMIT 1)''')).scalar_one()


def grants(conn, qualified):
    return [dict(r) for r in conn.execute(text('''SELECT
        CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END AS grantee,
        a.privilege_type, a.is_grantable
        FROM pg_class c CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl,acldefault('r',c.relowner))) a
        WHERE c.oid=to_regclass(:table) ORDER BY 1,2,3'''),{'table':qualified}).mappings()]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--aplicar',action='store_true',required=True)
    parser.parse_args()
    plan=json.loads((OUT/'plan.json').read_text(encoding='utf-8'))
    original=json.loads((OUT/'estructura_previa.json').read_text(encoding='utf-8'))
    cfg=get_database_config()
    engine=create_engine(URL.create('postgresql+psycopg2',username=cfg['SQL_TABLE_DB_USER'],password=cfg['SQL_TABLE_DB_PASSWORD'],host=cfg['SQL_TABLE_DB_HOST'],port=int(cfg['SQL_TABLE_DB_PORT']),database=cfg['SQL_TABLE_DB_NAME']),hide_parameters=True,connect_args={'connect_timeout':15})
    report={'estado':'pendiente de COMMIT','tablas':{}}
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    try:
        with engine.begin() as conn:
            conn.execute(text("SET LOCAL lock_timeout='30s'"))
            quote=conn.dialect.identifier_preparer.quote_identifier
            for table in sorted(plan):
                conn.execute(text('SELECT pg_advisory_xact_lock(hashtext(:target))'),{'target':'sbox_sopben.'+table})
            for table in sorted(plan):
                conn.execute(text(f'LOCK TABLE "sbox_sopben".{quote(table)} IN SHARE ROW EXCLUSIVE MODE'))
            for table, item in plan.items():
                kind=table.removeprefix('hist_')
                qualified=f'"sbox_sopben".{quote(table)}'
                columns=[r[0] for r in conn.execute(text('SELECT attname FROM pg_attribute WHERE attrelid=to_regclass(:table) AND attnum>0 AND NOT attisdropped ORDER BY attnum'),{'table':'sbox_sopben.'+table})]
                if columns != [c['attname'] for c in original[table]['columnas']]:
                    raise ValueError('Cambió la estructura desde el inventario: '+table)
                meta=conn.execute(text('''SELECT c.oid, pg_get_userbyid(c.relowner) AS owner,
                    c.relkind,c.relrowsecurity,c.relforcerowsecurity,c.relreplident,
                    c.reloptions,c.reltablespace,c.relpersistence,obj_description(c.oid) AS comentario
                    FROM pg_class c WHERE c.oid=to_regclass(:table)'''),{'table':'sbox_sopben.'+table}).mappings().one()
                if meta['oid'] != original[table]['tabla'][0]['oid']:
                    raise ValueError('La tabla fue reemplazada desde el inventario: '+table)
                if meta['relkind']!='r' or meta['relrowsecurity'] or meta['relforcerowsecurity'] or meta['reloptions'] or meta['reltablespace'] or meta['relpersistence']!='p' or meta['relreplident']!='d':
                    raise ValueError('La tabla requiere preservar una configuración adicional: '+table)
                unsafe=conn.execute(text('''SELECT count(*) FROM pg_depend WHERE refobjid=to_regclass(:table) AND deptype<>'i' '''),{'table':'sbox_sopben.'+table}).scalar_one()
                structures=conn.execute(text('''SELECT
                    (SELECT count(*) FROM pg_constraint WHERE conrelid=to_regclass(:table) OR confrelid=to_regclass(:table))+
                    (SELECT count(*) FROM pg_index WHERE indrelid=to_regclass(:table))+
                    (SELECT count(*) FROM pg_trigger WHERE tgrelid=to_regclass(:table) AND NOT tgisinternal)+
                    (SELECT count(*) FROM pg_attribute WHERE attrelid=to_regclass(:table) AND attnum>0 AND NOT attisdropped AND (attnotnull OR attidentity<>'' OR attgenerated<>'' OR attacl IS NOT NULL))+
                    (SELECT count(*) FROM pg_attrdef WHERE adrelid=to_regclass(:table))'''),{'table':'sbox_sopben.'+table}).scalar_one()
                if unsafe or structures:
                    raise ValueError('Existen dependencias o restricciones que requieren tratamiento especial: '+table)
                groups,cutoffs,order,projection=make_projection(columns,kind,quote)
                if order!=item['columnas']:
                    raise ValueError('Cambió el orden validado: '+table)
                predicates=conflict_expressions(groups,cutoffs,quote)
                conflict=conn.execute(text(f'SELECT count(*) FROM {qualified} WHERE '+ ' OR '.join('('+v+')' for v in predicates.values()))).scalar_one()
                if conflict:
                    raise ValueError(f'Conflictos antes de consolidar {table}: {conflict}')
                previous_grants=grants(conn,'sbox_sopben.'+table)
                backup=f'{table}_respaldo_orden_{stamp}'
                temporary=f'{table}_ordenando_{stamp}'
                new=f'"sbox_sopben".{quote(temporary)}'
                before=[dict(r) for r in conn.execute(text(f'SELECT periodo,count(*) AS filas FROM {qualified} GROUP BY periodo ORDER BY periodo')).mappings()]
                print(f'Construyendo {table}: {len(columns)} -> {len(order)} columnas',flush=True)
                conn.execute(text(f'CREATE TABLE {new} AS SELECT {projection} FROM {qualified}'))
                after=[dict(r) for r in conn.execute(text(f'SELECT periodo,count(*) AS filas FROM {new} GROUP BY periodo ORDER BY periodo')).mappings()]
                if before!=after:
                    raise ValueError('Cambió la cantidad de filas por período: '+table)
                legacy=', '.join(quote(c) for c in h.FINAL_COLUMNS)
                if different_rows(conn,f'SELECT {legacy} FROM {qualified}',f'SELECT {legacy} FROM {new}'):
                    raise ValueError('Cambió el contrato de datos de Cruces Automáticos: '+table)
                # Eliminar los privilegios por defecto de la nueva tabla y copiar
                # exactamente los permisos efectivos de la tabla original.
                for role in {r['grantee'] for r in grants(conn,'sbox_sopben.'+temporary)}:
                    if role != meta['owner']:
                        target='PUBLIC' if role=='PUBLIC' else quote(role)
                        conn.execute(text(f'REVOKE ALL PRIVILEGES ON TABLE {new} FROM {target}'))
                for grant in previous_grants:
                    if grant['grantee']==meta['owner']:
                        continue
                    privilege=grant['privilege_type']
                    if privilege not in {'SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER','MAINTAIN'}:
                        raise ValueError('Privilegio no contemplado: '+privilege)
                    role='PUBLIC' if grant['grantee']=='PUBLIC' else quote(grant['grantee'])
                    option=' WITH GRANT OPTION' if grant['is_grantable'] else ''
                    conn.execute(text(f'GRANT {privilege} ON TABLE {new} TO {role}{option}'))
                conn.execute(text(f'ALTER TABLE {new} OWNER TO {quote(meta["owner"])}'))
                if meta['comentario']:
                    conn.execute(text(f'COMMENT ON TABLE {new} IS :comment'),{'comment':meta['comentario']})
                conn.execute(text(f'ALTER TABLE {qualified} RENAME TO {quote(backup)}'))
                conn.execute(text(f'ALTER TABLE {new} RENAME TO {quote(table)}'))
                if grants(conn,'sbox_sopben.'+table)!=previous_grants:
                    raise ValueError('No coinciden los permisos originales: '+table)
                report['tablas'][table]=dict(respaldo='sbox_sopben.'+backup,filas=sum(i['filas'] for i in before),periodos=before,columnas_antes=len(columns),columnas_despues=len(order),permisos_preservados=True,contrato_cruces_sin_cambios=True)
                print(f'{table}: reconstruida y verificada; pendiente COMMIT',flush=True)
        report['estado']='COMMIT confirmado'
        print('COMMIT confirmado: ambas tablas consolidadas y ordenadas',flush=True)
        with engine.connect() as conn:
            conn.execute(text('SET TRANSACTION READ ONLY'))
            quote=conn.dialect.identifier_preparer.quote_identifier
            for table,details in report['tablas'].items():
                kind=table.removeprefix('hist_')
                old_columns=[c['attname'] for c in original[table]['columnas']]
                _,_,order,projection=make_projection(old_columns,kind,quote)
                schema,backup=details['respaldo'].split('.')
                source=f'SELECT {projection} FROM {quote(schema)}.{quote(backup)}'
                current=f'SELECT '+', '.join(quote(c) for c in order)+f' FROM "sbox_sopben".{quote(table)}'
                if different_rows(conn,source,current):
                    raise ValueError('La comparación completa posterior al COMMIT falló: '+table)
                actual_order=[r[0] for r in conn.execute(text('SELECT column_name FROM information_schema.columns WHERE table_schema=\'sbox_sopben\' AND table_name=:table ORDER BY ordinal_position'),{'table':table})]
                if actual_order!=order:
                    raise ValueError('No coincide el orden físico: '+table)
                details['verificacion_completa_post_commit']=True
                print(table+': comparación completa posterior al COMMIT y orden físico OK',flush=True)
        report['estado']='COMMIT confirmado y verificación completa OK'
    finally:
        engine.dispose()
        (OUT/'resultado_sql.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print(str(exc) if isinstance(exc,ValueError) else type(exc).__name__,flush=True)
        raise SystemExit(1)
