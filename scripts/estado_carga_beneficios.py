"""Estado de la carga sin mostrar consultas ni valores de registros."""
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'motor'))
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from db_config import get_database_config

c = get_database_config()
engine = create_engine(URL.create('postgresql+psycopg2', username=c['SQL_TABLE_DB_USER'],
    password=c['SQL_TABLE_DB_PASSWORD'], host=c['SQL_TABLE_DB_HOST'],
    port=int(c['SQL_TABLE_DB_PORT']), database=c['SQL_TABLE_DB_NAME']),
    hide_parameters=True, connect_args={'connect_timeout': 15})
try:
    with engine.connect() as conn:
        conn.execute(text('SET TRANSACTION READ ONLY'))
        rows = conn.execute(text('''SELECT pid, application_name, state,
            wait_event_type, wait_event, pg_blocking_pids(pid) AS bloqueadores,
            now()-query_start AS duracion
            FROM pg_stat_activity WHERE usename=current_user AND pid<>pg_backend_pid()
            AND (query LIKE '%hist_vejez%' OR query LIKE '%hist_invalidez%')''')).mappings().all()
        print(json.dumps([dict(r) for r in rows], default=str, ensure_ascii=False))
finally:
    engine.dispose()
