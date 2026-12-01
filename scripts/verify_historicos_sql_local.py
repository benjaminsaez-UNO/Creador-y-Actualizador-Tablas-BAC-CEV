import sys as _sys_rutas
from pathlib import Path as _Path_rutas
_raiz_rutas = _Path_rutas(__file__).resolve().parents[1]
_sys_rutas.path.insert(0, str(_raiz_rutas))
_sys_rutas.path.insert(0, str(_raiz_rutas / 'motor'))
from rutas_proyecto import notebook_path
"""Carga tablas completas en SQLite temporal. No se conecta a PostgreSQL."""
from pathlib import Path
import sys
import uuid
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import sqlalchemy as sa
import historicos_pafe as h
import historicos_sql as sql

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'outputs/sql_qa'
OUT.mkdir(parents=True,exist_ok=True)
folder = OUT/uuid.uuid4().hex[:8]
folder.mkdir()
database = folder/'prueba.db'
engine = sa.create_engine('sqlite:///'+str(database))
reports = {}
try:
    for kind in ['pafe','modpafe']:
        frame,schema,_,state = h.load_current(ROOT/'outputs/historicos_pafe'/kind)
        initial = sql.sync_frame(engine,frame,schema,state,emit=print)
        repeated = sql.sync_frame(engine,frame,schema,state,emit=lambda message:None)
        assert initial['insertadas']==len(frame)
        assert repeated['insertadas']==0 and repeated['actualizadas']==0 and repeated['omitidas']==len(frame)
        with engine.connect() as connection:
            table_name = sql.TARGETS[kind]
            minimum,maximum,total = connection.execute(sa.text(f'SELECT MIN(id),MAX(id),COUNT(DISTINCT id) FROM {table_name}')).one()
            assert minimum==1 and maximum==len(frame) and total==len(frame)
            actual_columns = [c['name'] for c in sa.inspect(connection).get_columns(table_name)]
            if kind=='pafe':
                assert actual_columns[:24]==list(sql.PAFE_SQL_NAMES.values())+['q','origen','id']
            else:
                assert actual_columns[:27]==list(sql.MODPAFE_SQL_NAMES.values())+['id']
        reports[kind] = {'filas_fuente':len(frame),'insertadas_primera':initial['insertadas'],
                         'insertadas_segunda':repeated['insertadas'],'omitidas_segunda':repeated['omitidas'],
                         'filas_sql':repeated['filas_despues'],'version_local':state['version'],
                         'id_minimo':minimum,'id_maximo':maximum,'columnas_sql':actual_columns}
finally:
    engine.dispose()
    # Únicamente la base temporal creada por este script en su carpeta propia.
    assert database.resolve().is_relative_to(OUT.resolve())
    database.unlink(missing_ok=True)
    folder.rmdir()
h.write_json(OUT/'verificacion_sql_local.json',{'motor':'SQLite temporal','conexion_postgresql':False,
    'resultado':reports,'limite':'No valida permisos, conectividad ni ejecución contra el servidor PostgreSQL real.'})
print('Tablas completas verificadas en motor temporal; no hubo conexión PostgreSQL.')
