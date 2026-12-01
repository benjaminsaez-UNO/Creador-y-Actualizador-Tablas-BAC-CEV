import sys as _sys_rutas
from pathlib import Path as _Path_rutas
_raiz_rutas = _Path_rutas(__file__).resolve().parents[1]
_sys_rutas.path.insert(0, str(_raiz_rutas))
_sys_rutas.path.insert(0, str(_raiz_rutas / 'motor'))
from rutas_proyecto import notebook_path
"""Exporta el diseño SQL para revisión; no se conecta a la base."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pandas as pd
from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import postgresql
import historicos_pafe as h
import historicos_sql as sql

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'outputs/sql_qa'
OUT.mkdir(exist_ok=True)
for kind in ['pafe','modpafe']:
    frame,schema,_,state = h.load_current(ROOT/'outputs/historicos_pafe'/kind)
    mapping = sql.column_mapping(frame,schema)
    _,table,_ = sql.tables_for(sql.TARGETS[kind],sql.DEFAULT_SCHEMA,mapping)
    ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))+';\n'
    (OUT/f'crear_{sql.TARGETS[kind]}_propuesto.sql').write_text(ddl,encoding='utf-8')
    by_sql = {c['sql']:c for c in mapping}
    rows = []
    for i,c in enumerate(table.columns,1):
        origin = by_sql.get(c.name)
        rows.append({'orden_sql':i,'columna_sql':c.name,'encabezado_excel':origin['encabezado_excel'] if origin else None,
                     'campo_local':origin['original'] if origin else None,'tipo_sql':str(c.type),
                     'clase':'principal' if origin and origin['principal'] else 'id numérico' if c.name=='id' else 'auxiliar o auditoría'})
    h.csv_report(pd.DataFrame(rows),OUT/f'mapeo_{sql.TARGETS[kind]}_propuesto.csv')
    h.write_json(OUT/f'mapeo_{sql.TARGETS[kind]}_propuesto.json',rows)
    print(kind,':',len(frame),'filas;',len(sql.export_source_columns(schema)),'columnas principales; A/B no exportadas; PK numérica id.')
    if kind=='pafe':
        assert [c.name for c in list(table.columns)[:23]]==list(sql.PAFE_SQL_NAMES.values())+['q','origen']
        assert list(table.columns)[23].name=='id'
    else:
        assert [c.name for c in list(table.columns)[:27]]==list(sql.MODPAFE_SQL_NAMES.values())+['id']
