"""COD51: una tabla vigente; auditoría y versiones conservadas localmente."""
from datetime import date, datetime, timezone
from pathlib import Path
import json
import re
import uuid
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import URL
from sqlalchemy.schema import CreateTable, CreateIndex
from historico_cod51 import BUSINESS, RULE_VERSION, digest, json_bytes, load_current, output_lock, filesystem_path

SCHEMA = 'sbox_sopben'
TABLE = 'hist_cod51_revision'
VIEW = TABLE  # Compatibilidad con cuadernos anteriores: el destino ya es la tabla.
OLD_SOURCES = 'hist_cod51_revision_fuentes'
OLD_VIEW = 'v_hist_cod51_revision_vigente'


def tables(schema=SCHEMA):
    metadata = sa.MetaData(schema=schema)
    table = sa.Table(TABLE, metadata,
        *[sa.Column(name, sa.Text, nullable=name not in {'periodo_archivo','periodo_inconsistencia','run_beneficiario','causal_codigo','beneficio_codigo'}) for name in BUSINESS],
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer, 'sqlite'), sa.Identity(), primary_key=True),
        sa.Column('fecha_solicitud', sa.Date),
        sa.Column('origen_archivo', sa.Text, nullable=False),
        sa.Column('origen_hoja', sa.Text, nullable=False),
        sa.Column('origen_fila', sa.Integer, nullable=False),
        sa.Column('revision_presencia', sa.Text, nullable=False),
        sa.Column('calidad_datos', sa.Text, nullable=False),
        sa.Column('fecha_carga_utc', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('periodo_archivo','origen_hoja','origen_fila', name='uq_cod51_revision_fila'))
    sa.Index('ix_cod51_revision_run', table.c.run_beneficiario)
    sa.Index('ix_cod51_revision_periodos', table.c.periodo_archivo, table.c.periodo_inconsistencia)
    return metadata, table


def schema_sql():
    metadata, table = tables()
    dialect = postgresql.dialect()
    chunks = ['-- Una tabla. No ejecutado en PostgreSQL.', str(CreateTable(table).compile(dialect=dialect))+';']
    chunks.extend(str(CreateIndex(i).compile(dialect=dialect))+';' for i in sorted(table.indexes, key=lambda i:i.name))
    return '\n\n'.join(chunks)+'\n'


def canonical_view(value):
    for alias, column in [('r','auditoria_version_fuente'),('f','version_fuente')]:
        value = re.sub(rf'\(\s*"?{alias}"?\s*\.\s*"?{column}"?\s*\)\s*::\s*text\b', f'{alias}.{column}', value, flags=re.I)
    value = re.sub(r'\bAS\b', '', value, flags=re.I)
    return re.sub(r'[\s"();]', '', value).lower()


def migrate_old(connection, table, periods, backup_dir):
    inspector = sa.inspect(connection)
    schema = table.schema
    if not inspector.has_table(TABLE, schema=schema):
        if inspector.has_table(OLD_SOURCES, schema=schema) or OLD_VIEW in inspector.get_view_names(schema=schema):
            raise ValueError('Hay objetos anteriores sin su tabla principal; revisar antes de migrar.')
        return
    columns = {c['name'] for c in inspector.get_columns(TABLE, schema=schema)}
    if columns == set(table.c.keys()):
        return
    legacy = set(BUSINESS) | {'id','fecha_solicitud','auditoria_version_fuente','auditoria_fila_origen',
                'auditoria_celdas_json','calidad_detalle_json','auditoria_hash_registro'}
    if columns not in (legacy, legacy | {'auditoria_hoja_origen','revision_presencia'}):
        raise ValueError('La estructura existente no corresponde al histórico conocido; no se modifica.')
    old_meta = sa.MetaData()
    old = sa.Table(TABLE, old_meta, schema=schema, autoload_with=connection)
    sources = sa.Table(OLD_SOURCES, old_meta, schema=schema, autoload_with=connection)
    sql_periods = set(connection.scalars(sa.select(old.c.periodo_archivo).distinct()))
    if not sql_periods.issubset(set(periods)):
        raise ValueError('Faltan períodos SQL en el histórico local. Preparar todas las fuentes antes de migrar.')
    definition = None
    if OLD_VIEW in inspector.get_view_names(schema=schema):
        definition = inspector.get_view_definition(OLD_VIEW, schema=schema)
        actual = re.split(r'\bAS\b', definition, maxsplit=1, flags=re.I)[-1] if connection.dialect.name == 'sqlite' else definition
        r, f = old.alias('r'), sources.alias('f')
        accepted = []
        for cols in [list(r.c), [c for c in r.c if c.name not in {'auditoria_hoja_origen','revision_presencia'}]]:
            query = sa.select(*cols).select_from(r.join(f,r.c.auditoria_version_fuente==f.c.version_fuente)).where(f.c.vigente)
            accepted.append(canonical_view(str(query.compile(dialect=connection.dialect))))
        if canonical_view(actual) not in accepted:
            raise ValueError('La vista anterior tiene una definición ajena al proceso; no se elimina.')
    if backup_dir is None:
        raise ValueError('La migración necesita una carpeta de respaldo local.')
    backup = filesystem_path(backup_dir)/('antes_tabla_unica_'+uuid.uuid4().hex[:12])
    backup.mkdir(parents=True)
    for obj in [old,sources]:
        count = 0
        with (backup/(obj.name+'.jsonl')).open('wb') as handle:
            for row in connection.execute(sa.select(obj)).mappings():
                handle.write(json_bytes(dict(row))+b'\n'); count += 1
        if count != connection.scalar(sa.select(sa.func.count()).select_from(obj)):
            raise ValueError('El respaldo no coincide con SQL; se cancela la migración.')
    (backup/'estructura.json').write_bytes(json_bytes({'vista':definition,'columnas':sorted(columns),
            'tabla_ddl':str(CreateTable(old).compile(dialect=connection.dialect)),
            'fuentes_ddl':str(CreateTable(sources).compile(dialect=connection.dialect))}))
    # Sin CASCADE: dependencias externas desconocidas provocan rollback.
    prefix = connection.dialect.identifier_preparer.quote_schema(schema)+'.' if schema else ''
    if definition is not None:
        connection.execute(sa.text(f'DROP VIEW {prefix}{OLD_VIEW}'))
    old.drop(connection)
    sources.drop(connection)


def sync_frame(engine, rows, sources, schema=SCHEMA, emit=print, backup_dir=None):
    metadata, table = tables(schema)
    by_version = {s['version_fuente']:s for s in sources}
    periods = [s['periodo_archivo'] for s in sources]
    if not sources or len(set(periods)) != len(periods) or len(by_version) != len(sources):
        raise ValueError('Debe existir una fuente vigente por período.')
    batches = {p:[] for p in periods}
    identities = set()
    for row in rows:
        source = by_version.get(row['auditoria_version_fuente'])
        if source is None or source['regla_version'] != RULE_VERSION or row['periodo_archivo'] != source['periodo_archivo']:
            raise ValueError('Fuente o regla incompatible con el histórico local.')
        if digest(json_bytes({k:v for k,v in row.items() if k != 'auditoria_hash_registro'})) != row['auditoria_hash_registro']:
            raise ValueError('Integridad local incorrecta.')
        key = (row['periodo_archivo'],row['auditoria_hoja_origen'],row['auditoria_fila_origen'])
        if key in identities:
            raise ValueError('Identidad de fila duplicada.')
        identities.add(key)
        batches[row['periodo_archivo']].append({k:row[k] for k in BUSINESS} | {
            'fecha_solicitud':date.fromisoformat(row['fecha_solicitud']) if row['fecha_solicitud'] else None,
            'origen_archivo':source['archivo'],'origen_hoja':row['auditoria_hoja_origen'],
            'origen_fila':row['auditoria_fila_origen'],'revision_presencia':row['revision_presencia'],
            'calidad_datos':'; '.join(json.loads(row['calidad_detalle_json']))})
    for source in sources:
        if len(batches[source['periodo_archivo']]) != source['filas']:
            raise ValueError('Los conteos no coinciden con la fuente.')
    inserted = skipped = removed = 0
    try:
        with engine.begin() as connection:
            if connection.dialect.name == 'postgresql':
                connection.execute(sa.text('SELECT pg_advisory_xact_lock(5100272026)'))
                connection.execute(sa.text(f'LOCK TABLE {SCHEMA}.{TABLE} IN ACCESS EXCLUSIVE MODE')) if sa.inspect(connection).has_table(TABLE,schema=schema) else None
            migrate_old(connection, table, periods, backup_dir)
            metadata.create_all(connection)
            actual = sa.inspect(connection).get_columns(TABLE,schema=schema)
            if {c['name'] for c in actual} != set(table.c.keys()):
                raise ValueError('Estructura incompatible con la tabla única.')
            for period,batch in batches.items():
                query = sa.select(table).where(table.c.periodo_archivo==period)
                stored = [{k:v for k,v in row.items() if k not in {'id','fecha_carga_utc'}} for row in connection.execute(query).mappings()]
                ordered = lambda data: sorted(json_bytes(r) for r in data)
                if ordered(stored) == ordered(batch):
                    skipped += len(batch); emit(f'Archivo omitido (período {period}): sin cambios.'); continue
                removed += connection.execute(table.delete().where(table.c.periodo_archivo==period)).rowcount
                now = datetime.now(timezone.utc)
                for offset in range(0,len(batch),1000):
                    connection.execute(table.insert(), [r|{'fecha_carga_utc':now} for r in batch[offset:offset+1000]])
                inserted += len(batch)
            total = connection.scalar(sa.select(sa.func.count()).select_from(table).where(table.c.periodo_archivo.in_(periods)))
            if total != len(rows):
                raise ValueError('El conteo SQL no coincide. Se cancela el lote.')
        emit(f'COMMIT confirmado: {inserted} insertadas; {skipped} omitidas; {removed} reemplazadas.')
        return {'insertadas':inserted,'omitidas':skipped,'reemplazadas':removed,'filas_vigentes_lote':total}
    except sa.exc.SQLAlchemyError as error:
        raise RuntimeError(f'Error SQL ({type(error).__name__}). COMMIT no confirmado; datos y credenciales omitidos.') from None


def sync_history(folder, emit=print):
    from db_config import get_database_config, validate_database_config
    with output_lock(folder):
        rows,sources,_ = load_current(folder)
        config = get_database_config(); validate_database_config(config)
        url = URL.create('postgresql+psycopg2',host=config['SQL_TABLE_DB_HOST'],port=int(config['SQL_TABLE_DB_PORT']),
            database=config['SQL_TABLE_DB_NAME'],username=config['SQL_TABLE_DB_USER'],password=config['SQL_TABLE_DB_PASSWORD'])
        engine = sa.create_engine(url,hide_parameters=True,connect_args={'connect_timeout':15,'application_name':'cod51_tabla_unica'})
        try:
            return sync_frame(engine,rows,sources,emit=emit,backup_dir=Path(folder)/'respaldos_sql')
        finally:
            engine.dispose()
