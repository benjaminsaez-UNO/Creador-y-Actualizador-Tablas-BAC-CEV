"""Persistencia COD51: versiones inmutables y vista vigente. No conecta al importar."""
from __future__ import annotations

from datetime import date, datetime, timezone
import re

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import URL
from sqlalchemy.schema import CreateIndex, CreateTable

from historico_cod51 import BUSINESS, RULE_VERSION, digest, json_bytes, load_current, output_lock
from resumen_archivos import ResumenArchivos

SCHEMA = 'sbox_sopben'
TABLE = 'hist_cod51_revision'
SOURCES = 'hist_cod51_revision_fuentes'
VIEW = 'v_hist_cod51_revision_vigente'


def tables(schema=SCHEMA):
    metadata = sa.MetaData(schema=schema)
    sources = sa.Table(SOURCES, metadata,
        sa.Column('version_fuente', sa.String(64), primary_key=True),
        sa.Column('periodo_archivo', sa.String(6), nullable=False),
        sa.Column('archivo', sa.Text, nullable=False),
        sa.Column('hoja', sa.Text, nullable=False),
        sa.Column('sha256_archivo', sa.String(64), nullable=False),
        sa.Column('sha256_registros', sa.String(64), nullable=False),
        sa.Column('filas', sa.Integer, nullable=False),
        sa.Column('metadatos_json', sa.Text, nullable=False),
        sa.Column('vigente', sa.Boolean, nullable=False),
        sa.Column('carga_sql_utc', sa.DateTime(timezone=True), nullable=False))
    sa.Index('uq_cod51_revision_periodo_vigente', sources.c.periodo_archivo, unique=True,
             postgresql_where=sources.c.vigente, sqlite_where=sources.c.vigente)
    fk = f'{schema + "." if schema else ""}{SOURCES}.version_fuente'
    records = sa.Table(TABLE, metadata,
        *[sa.Column(name, sa.Text, nullable=name not in {'periodo_archivo', 'periodo_inconsistencia',
                                                       'run_beneficiario', 'causal_codigo', 'beneficio_codigo'})
          for name in BUSINESS],
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer, 'sqlite'), sa.Identity(), primary_key=True),
        sa.Column('fecha_solicitud', sa.Date),
        sa.Column('auditoria_version_fuente', sa.String(64), sa.ForeignKey(fk), nullable=False),
        sa.Column('auditoria_fila_origen', sa.Integer, nullable=False),
        sa.Column('auditoria_celdas_json', sa.Text, nullable=False),
        sa.Column('calidad_detalle_json', sa.Text, nullable=False),
        sa.Column('auditoria_hash_registro', sa.String(64), nullable=False),
        sa.Column('auditoria_hoja_origen', sa.Text, nullable=False),
        sa.Column('revision_presencia', sa.Text, nullable=False),
        sa.UniqueConstraint('auditoria_version_fuente', 'auditoria_hoja_origen', 'auditoria_fila_origen', name='uq_cod51_revision_origen'))
    sa.Index('ix_cod51_revision_run', records.c.run_beneficiario)
    sa.Index('ix_cod51_revision_periodos', records.c.periodo_archivo, records.c.periodo_inconsistencia)
    return metadata, records, sources


def view_query(records, sources, legacy=False):
    r, f = records.alias('r'), sources.alias('f')
    # Columnas explícitas para poder comprobar que una vista existente sea la nuestra.
    columns = [c for c in r.c if not legacy or c.name not in {'auditoria_hoja_origen', 'revision_presencia'}]
    return sa.select(*columns).select_from(r.join(f, r.c.auditoria_version_fuente == f.c.version_fuente)).where(f.c.vigente)


def schema_sql():
    metadata, records, sources = tables()
    dialect = postgresql.dialect()
    chunks = ['-- PROPUESTA: no se ha ejecutado contra PostgreSQL.',
              '-- Requiere el esquema sbox_sopben existente. No modifica hist_cod51.', 'BEGIN;']
    for table in metadata.sorted_tables:
        chunks.append(str(CreateTable(table).compile(dialect=dialect)) + ';')
        for index in sorted(table.indexes, key=lambda i: i.name):
            chunks.append(str(CreateIndex(index).compile(dialect=dialect)) + ';')
    query = view_query(records, sources).compile(dialect=dialect)
    chunks.append(f'CREATE VIEW {SCHEMA}.{VIEW} AS {query};')
    chunks.append('COMMIT;')
    return '\n\n'.join(chunks) + '\n'


def verify_existing(connection, metadata):
    inspector = sa.inspect(connection)
    for table in metadata.tables.values():
        if not inspector.has_table(table.name, schema=table.schema):
            continue
        columns = inspector.get_columns(table.name, schema=table.schema)
        if {c['name'] for c in columns} != set(table.c.keys()):
            raise ValueError(f'{table.fullname}: estructura existente incompatible. No se recreará.')
        expected_types = {c.name: str(c.type.compile(dialect=connection.dialect)).upper() for c in table.c}
        for column in columns:
            if str(column['type'].compile(dialect=connection.dialect)).upper() != expected_types[column['name']]:
                raise ValueError(f'{table.fullname}: tipo incompatible en {column["name"]}')
            if column['nullable'] and not table.c[column['name']].nullable:
                raise ValueError(f'{table.fullname}: nulabilidad incompatible en {column["name"]}')
        if inspector.get_pk_constraint(table.name, schema=table.schema)['constrained_columns'] != [c.name for c in table.primary_key]:
            raise ValueError(f'{table.fullname}: clave primaria incompatible')
        unique_columns = {tuple(c['column_names']) for c in inspector.get_unique_constraints(table.name, schema=table.schema)}
        for constraint in table.constraints:
            if isinstance(constraint, sa.UniqueConstraint) and tuple(c.name for c in constraint.columns) not in unique_columns:
                raise ValueError(f'{table.fullname}: falta la restricción de unicidad {constraint.name}')
        indexes = {index['name']: index for index in inspector.get_indexes(table.name, schema=table.schema)}
        for index in table.indexes:
            if not index.unique:
                continue
            found = indexes.get(index.name)
            if not found or not found['unique'] or found['column_names'] != [c.name for c in index.columns]:
                raise ValueError(f'{table.fullname}: índice único incompatible {index.name}')
            where = found.get('dialect_options', {}).get(connection.dialect.name + '_where')
            if where is None or canonical_view(str(where)) != 'vigente':
                raise ValueError(f'{table.fullname}: el índice vigente necesita el filtro esperado')


def canonical_view(text):
    return re.sub(r'[\s"();]', '', re.sub(r'\bAS\b', '', text, flags=re.IGNORECASE)).lower()


def canonical_revision_view(text):
    # PostgreSQL explicita VARCHAR -> TEXT al comparar estas claves. Sólo
    # normalizamos esas dos conversiones conocidas, no casts de otras columnas.
    for alias, column in [('r', 'auditoria_version_fuente'), ('f', 'version_fuente')]:
        text = re.sub(
            rf'\(\s*"?{alias}"?\s*\.\s*"?{column}"?\s*\)\s*::\s*text\b',
            f'{alias}.{column}', text, flags=re.IGNORECASE)
    return canonical_view(text)


def ensure_view(connection, records, sources, schema):
    inspector = sa.inspect(connection)
    query = str(view_query(records, sources).compile(dialect=connection.dialect))
    if VIEW in inspector.get_view_names(schema=schema):
        existing = inspector.get_view_definition(VIEW, schema=schema)
        if connection.dialect.name == 'sqlite':
            existing = re.split(r'\bAS\b', existing, maxsplit=1, flags=re.IGNORECASE)[-1]
        if canonical_revision_view(existing) != canonical_revision_view(query):
            old = str(view_query(records, sources, legacy=True).compile(dialect=connection.dialect))
            if connection.dialect.name != 'postgresql' or canonical_revision_view(existing) != canonical_revision_view(old):
                raise ValueError('La vista vigente existente tiene otra definición. Se conserva sin reemplazar.')
            connection.execute(sa.text(f'CREATE OR REPLACE VIEW {schema}.{VIEW} AS {query}'))
    else:
        qualified = f'{schema}.{VIEW}' if schema else VIEW
        connection.execute(sa.text(f'CREATE VIEW {qualified} AS {query}'))


def migrate_legacy(connection, records, sources):
    inspector = sa.inspect(connection)
    if not inspector.has_table(records.name, schema=records.schema):
        return
    actual = {c['name'] for c in inspector.get_columns(records.name, schema=records.schema)}
    expected = set(records.c.keys())
    if actual == expected:
        return
    if actual != expected - {'auditoria_hoja_origen', 'revision_presencia'}:
        raise ValueError('Estructura anterior desconocida: no se modifica automáticamente')
    if connection.dialect.name != 'postgresql':
        raise ValueError('La migración de la tabla anterior sólo está implementada para PostgreSQL')
    # DDL y backfill dentro de la misma transacción. Conserva IDs, filas y fuentes.
    target, origin = records.fullname, sources.fullname
    connection.execute(sa.text(f'ALTER TABLE {target} ADD COLUMN auditoria_hoja_origen TEXT, ADD COLUMN revision_presencia TEXT'))
    connection.execute(sa.text(f"UPDATE {target} r SET auditoria_hoja_origen=f.hoja, revision_presencia='sin_consolidar' FROM {origin} f WHERE r.auditoria_version_fuente=f.version_fuente"))
    connection.execute(sa.text(f'ALTER TABLE {target} ALTER COLUMN auditoria_hoja_origen SET NOT NULL, ALTER COLUMN revision_presencia SET NOT NULL'))
    connection.execute(sa.text(f'ALTER TABLE {target} DROP CONSTRAINT uq_cod51_revision_origen, ADD CONSTRAINT uq_cod51_revision_origen UNIQUE (auditoria_version_fuente,auditoria_hoja_origen,auditoria_fila_origen)'))


def sync_frame(engine, rows, sources, schema=SCHEMA, emit=print):
    """Una transacción por lote. SQLite únicamente permite probar la lógica sin red."""
    metadata, records, source_table = tables(schema)
    versions = [source['version_fuente'] for source in sources]
    periods = [source['periodo_archivo'] for source in sources]
    if not sources or len(set(versions)) != len(versions) or len(set(periods)) != len(periods):
        raise ValueError('El lote necesita exactamente una versión vigente por período')
    grouped = {version: [] for version in versions}
    keys = set()
    for row in rows:
        version = row['auditoria_version_fuente']
        key = (version, row['auditoria_hoja_origen'], row['auditoria_fila_origen'])
        if version not in grouped or key in keys:
            raise ValueError('Identidad de fila duplicada o versión fuera del lote')
        keys.add(key)
        if digest(json_bytes({k: v for k, v in row.items() if k != 'auditoria_hash_registro'})) != row['auditoria_hash_registro']:
            raise ValueError('Hash de registro incorrecto')
        grouped[version].append(row)
    for source in sources:
        if source['regla_version'] != RULE_VERSION or len(grouped[source['version_fuente']]) != source['filas']:
            raise ValueError('El lote no coincide con sus metadatos')
        if any(r['periodo_archivo'] != source['periodo_archivo'] for r in grouped[source['version_fuente']]):
            raise ValueError('Período de fila incompatible con su fuente')
    inserted = skipped = 0
    unchanged_files = []
    committed_files = []
    resumen = ResumenArchivos(emit)
    resumen.encontrados(source['archivo'] for source in sources)
    try:
        with engine.begin() as connection:
            if connection.dialect.name == 'postgresql':
                if schema not in sa.inspect(connection).get_schema_names():
                    raise ValueError('No existe el esquema de destino; no se creará automáticamente')
                connection.execute(sa.text('SELECT pg_advisory_xact_lock(5100272026)'))
            migrate_legacy(connection, records, source_table)
            verify_existing(connection, metadata)
            metadata.create_all(connection)
            for source in sources:
                version = source['version_fuente']
                batch = grouped[version]
                payload_hash = digest(b''.join(json_bytes(row) + b'\n' for row in batch))
                old = connection.execute(sa.select(source_table).where(source_table.c.version_fuente == version)).mappings().first()
                if old:
                    stored_rows = connection.execute(sa.select(records.c.auditoria_hoja_origen, records.c.auditoria_fila_origen,
                                                               records.c.auditoria_hash_registro)
                                                      .where(records.c.auditoria_version_fuente == version)).all()
                    stored = {(sheet, number): value for sheet, number, value in stored_rows}
                    expected = {(row['auditoria_hoja_origen'], row['auditoria_fila_origen']): row['auditoria_hash_registro'] for row in batch}
                    if old['sha256_registros'] != payload_hash or stored != expected:
                        raise ValueError('La versión SQL existente no coincide con la fuente local')
                    skipped += len(batch)
                    unchanged_files.append(source['archivo'])
                    if old['vigente']:
                        # Ya está activa y verificada: no insertar ni actualizar.
                        continue
                else:
                    connection.execute(source_table.insert().values(
                        version_fuente=version, periodo_archivo=source['periodo_archivo'],
                        archivo=source['archivo'], hoja=source['hoja'], sha256_archivo=source['sha256_archivo'],
                        sha256_registros=payload_hash, filas=len(batch), metadatos_json=json_bytes(source).decode('utf-8'),
                        vigente=False, carga_sql_utc=datetime.now(timezone.utc)))
                    for offset in range(0, len(batch), 1000):
                        typed = [row | {'fecha_solicitud': date.fromisoformat(row['fecha_solicitud'])
                                        if row['fecha_solicitud'] else None}
                                 for row in batch[offset:offset + 1000]]
                        connection.execute(records.insert(), typed)
                    inserted += len(batch)
                # Desactiva versiones previas sólo para este período, sin borrar registros.
                connection.execute(source_table.update().where(source_table.c.periodo_archivo == source['periodo_archivo'])
                                   .values(vigente=False))
                connection.execute(source_table.update().where(source_table.c.version_fuente == version).values(vigente=True))
                committed_files.append((source['archivo'], len(batch), bool(old)))
            ensure_view(connection, records, source_table, schema)
            active_count = connection.scalar(sa.select(sa.func.count()).select_from(
                records.join(source_table, records.c.auditoria_version_fuente == source_table.c.version_fuente))
                .where(source_table.c.vigente, source_table.c.periodo_archivo.in_(periods)))
            if active_count != len(rows):
                raise ValueError('El conteo vigente no coincide con el lote; se cancela la transacción')
        emit(f'COMMIT confirmado: {inserted} insertadas; {skipped} ya existentes; {active_count} vigentes en los períodos del lote.')
        for filename in unchanged_files:
            emit(f'Archivo omitido (versión ya cargada y verificada): {filename}')
        resumen.omitir(unchanged_files, 'versión ya cargada y verificada')
        for filename, count, reactivated in committed_files:
            resumen.archivos[filename] = ('cargado',
                'COMMIT confirmado; versión histórica reactivada sin insertar filas' if reactivated
                else f'COMMIT confirmado; {count} filas insertadas')
        resumen.mostrar()
        return {'insertadas': inserted, 'omitidas': skipped, 'filas_vigentes_lote': active_count}
    except (ValueError, RuntimeError):
        resumen.mostrar()
        raise
    except sa.exc.SQLAlchemyError as exc:
        resumen.mostrar()
        raise RuntimeError(f'Error SQL ({type(exc).__name__}). COMMIT no confirmado; no se muestran parámetros ni credenciales.') from None


def sync_history(folder, emit=print):
    from db_config import get_database_config, validate_database_config
    with output_lock(folder):
        rows, sources, _ = load_current(folder)
        config = get_database_config()
        validate_database_config(config)
        url = URL.create('postgresql+psycopg2', host=config['SQL_TABLE_DB_HOST'], port=int(config['SQL_TABLE_DB_PORT']),
                         database=config['SQL_TABLE_DB_NAME'], username=config['SQL_TABLE_DB_USER'],
                         password=config['SQL_TABLE_DB_PASSWORD'])
        engine = sa.create_engine(url, hide_parameters=True, pool_pre_ping=True,
                                 connect_args={'connect_timeout': 15, 'application_name': 'historico_cod51_revision'})
        try:
            emit(f'Destino: {SCHEMA}.{TABLE}. Inicio de transacción; todavía sin COMMIT.')
            return sync_frame(engine, rows, sources, emit=emit)
        finally:
            engine.dispose()
