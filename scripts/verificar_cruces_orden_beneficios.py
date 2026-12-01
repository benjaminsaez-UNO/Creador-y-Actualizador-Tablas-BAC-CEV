"""Comprueba consumidores reales contra el respaldo previo y las tablas actuales."""
from pathlib import Path
import json
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'motor'))
sys.path.insert(0,str(ROOT.parent/'CRUCES_AUTOMATICOS_py'))
import pandas as pd
from sqlalchemy import create_engine,text
from sqlalchemy.engine import URL
from db_config import get_database_config
import historicos_beneficios as h
from src.pipeline import mapear_observacion_anterior,aplicar_historico_perfeccionamiento
from src.constantes import COLUMNA_PERFECCIONAMIENTO,COLUMNA_TIPO_PERFECCIONAMIENTO,COLUMNA_PERFECCIONAMIENTO_2
from src.utils import convertir_a_fechas
OUT=ROOT/'outputs/orden_beneficios'


def main():
    load=json.loads((OUT/'resultado_sql.json').read_text(encoding='utf-8'))
    cfg=get_database_config()
    engine=create_engine(URL.create('postgresql+psycopg2',username=cfg['SQL_TABLE_DB_USER'],password=cfg['SQL_TABLE_DB_PASSWORD'],host=cfg['SQL_TABLE_DB_HOST'],port=int(cfg['SQL_TABLE_DB_PORT']),database=cfg['SQL_TABLE_DB_NAME']),hide_parameters=True,connect_args={'connect_timeout':15})
    report=[]
    try:
        with engine.connect() as conn:
            conn.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
            quote=conn.dialect.identifier_preparer.quote_identifier
            columns=', '.join(quote(c) for c in h.FINAL_COLUMNS)
            for table,details in load['tablas'].items():
                schema,backup=details['respaldo'].split('.')
                old=pd.read_sql_query(text(f'SELECT {columns} FROM {quote(schema)}.{quote(backup)}'),conn)
                new=pd.read_sql_query(text(f'SELECT {columns} FROM "sbox_sopben".{quote(table)}'),conn)
                for period in details['periodos']:
                    p=period['periodo']
                    before=old.loc[old['periodo']==p].reset_index(drop=True)
                    after=new.loc[new['periodo']==p].reset_index(drop=True)
                    base=before[['id_cliente','id_persona']].copy()
                    checks={}
                    for benefit in ('BAC','CEV'):
                        column=f'Obs actual {benefit}'
                        a=mapear_observacion_anterior(base,before,column,p,table)
                        b=mapear_observacion_anterior(base,after,column,p,table)
                        checks[column]=int(a.fillna('<NULL>').ne(b.fillna('<NULL>')).sum())
                    if table=='hist_vejez':
                        base[COLUMNA_PERFECCIONAMIENTO]='Pendiente'
                        base[COLUMNA_TIPO_PERFECCIONAMIENTO]='Pendiente'
                        a=aplicar_historico_perfeccionamiento(base,before)
                        b=aplicar_historico_perfeccionamiento(base,after)
                        for column in (COLUMNA_PERFECCIONAMIENTO,COLUMNA_TIPO_PERFECCIONAMIENTO,COLUMNA_PERFECCIONAMIENTO_2):
                            sa,sb=a[column],b[column]
                            if column!=COLUMNA_TIPO_PERFECCIONAMIENTO:
                                sa,sb=convertir_a_fechas(sa).dt.strftime('%Y-%m-%d'),convertir_a_fechas(sb).dt.strftime('%Y-%m-%d')
                            checks[column]=int(sa.fillna('<NULL>').ne(sb.fillna('<NULL>')).sum())
                    item=dict(tabla=table,periodo=p,diferencias=checks)
                    report.append(item)
                    print(table,p,'diferencias',sum(checks.values()),flush=True)
        if any(any(i['diferencias'].values()) for i in report):
            raise ValueError('Se detectaron diferencias en consumidores de Cruces Automáticos')
    finally:
        engine.dispose()
        (OUT/'compatibilidad_cruces.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':
    main()
