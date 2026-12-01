"""Lectura y carga incremental compartida por hist_vejez e hist_invalidez.

Los alias son explícitos; no se adivinan columnas por semejanza.
Cada archivo nuevo se confirma en una transacción independiente.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import unicodedata
import warnings
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import posixpath

import openpyxl
import pandas as pd
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL
from sqlalchemy.types import Text

from db_config import get_database_config
from beneficios_esquema import canonical_column, heavy_cutoff, normalize_frame, ordered_columns
from historial_logs import ruta_log_ejecucion


RAW_COLUMNS = [
    "id_cliente", "id_persona",
    "perfeccionamiento selección (fecha de pensión)", "tipo perfeccionamiento",
    "perfeccionamiento selección (fecha de pensión 2)",
    "Obs actual BAC", "Obs actual CEV", "Tipo de stock/flujo BAC",
    "Mes de envío BAC", "Grupo BAC", "Obs BAC", "Tipo de stock/flujo CEV",
    "Mes de envío CEV", "Grupo CEV", "Obs CEV",
]
MONTHS = dict(zip(
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split(),
    range(1, 13),
))
MONTHS["setiembre"] = 9


def normalize_text(value):
    value = unicodedata.normalize("NFKD", str(value).lower().strip())
    value = "".join(c for c in value if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def normalize_column_name(value):
    return normalize_text(value).replace(" ", "_")


COLUMNS = [normalize_column_name(c) for c in RAW_COLUMNS]
FINAL_COLUMNS = ["periodo", *COLUMNS]
ALIASES = {
    "tipo stock flujo bac": "tipo_de_stock_flujo_bac",
    "tipo stock flujo cev": "tipo_de_stock_flujo_cev",
}
# Estas tres columnas de vejez nunca estuvieron en las hojas INVALIDEZ revisadas.
INVALIDEZ_ABSENT = set(COLUMNS[2:5])

# Contrato de diciembre aportado por el usuario. Las columnas nuevas son opcionales
# en cortes anteriores, no datos que deban inventarse retroactivamente.
DECEMBER_HEADERS = json.loads(Path(__file__).with_name('beneficios_columnas.json').read_text(encoding='utf-8'))


def age_cutoff(header):
    """Sólo un encabezado fecha o 'Edad al ...' representa una edad por corte."""
    if isinstance(header, (date, datetime)):
        return header.strftime('%Y-%m-%d')
    value = str(header).strip()
    value = re.sub(r'^edad\s+(?:al?|a la fecha del?)\s+', '', value, flags=re.I)
    for fmt in ('%d-%m-%Y', '%d/%m/%Y', '%Y-%m-%d', '%Y-%m-%d %H:%M:%S'):
        try:
            return datetime.strptime(value, fmt).strftime('%Y-%m-%d')
        except ValueError:
            pass
    return None


def included_header(header):
    normalized = normalize_text(header)
    if 'trabajo pesado' in normalized or 'trabajos pesados' in normalized:
        return True
    cutoff = age_cutoff(header)
    return cutoff is None or cutoff in {'2025-07-31', '2026-01-01'}


def sql_column(header, kind):
    cutoff = age_cutoff(header)
    target = 'edad_al_' + datetime.strptime(cutoff, '%Y-%m-%d').strftime('%d_%m_%Y') if cutoff else normalize_column_name(header)
    target = ALIASES.get(normalize_text(header), target)
    if kind == 'invalidez' and normalize_text(header) == 'grupo de personas':
        target = 'grupo_bac'
    if not target or target == 'periodo':
        raise ValueError(f'Encabezado vacío o reservado: {header!r}')
    # PostgreSQL trunca identificadores a 63 bytes. No permitir colisiones mudas.
    if len(target) > 63:
        target = target[:50] + '_' + hashlib.sha256(target.encode()).hexdigest()[:12]
    return target


def expected_columns(kind):
    columns = []
    for column in [*COLUMNS, *(sql_column(c, kind) for c in DECEMBER_HEADERS[kind] if included_header(c))]:
        columns.append(canonical_column(column))
        info = heavy_cutoff(column)
        if info and info[1] != '2025-07-31':
            columns.append(f'fecha_corte_edad_trabajo_pesado_{info[0]}')
    return ordered_columns(list(dict.fromkeys(columns)), kind)


def get_period_from_filename(path):
    name = normalize_text(Path(path).stem)
    compact = re.search(r"\b(20\d{2})(0[1-9]|1[0-2])\b", name)
    if compact:
        return compact[1] + compact[2]
    year = re.search(r"\b(20\d{2})\b", name)
    if year:
        for month, number in MONTHS.items():
            if re.search(rf"\b{month}\b", name):
                return f"{year[1]}{number:02d}"
        month = re.search(r"\b(0?[1-9]|1[0-2])\b", name)
        if month:
            return f"{year[1]}{int(month[1]):02d}"
    raise ValueError(f"No se pudo identificar período en {Path(path).name}")


def list_excel_files(folder):
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError(f"No existe la carpeta: {folder}")
    files = [p for p in folder.iterdir() if p.is_file()
             and p.suffix.lower() in {".xlsx", ".xlsm", ".xls"}
             and not p.name.startswith("~$")]
    if not files:
        raise ValueError(f"No se encontraron archivos Excel en {folder}")
    return sorted(files, key=lambda p: (get_period_from_filename(p), p.name))


def column_mapping(headers, kind, emit, period=None):
    mapping = {}
    originals = {}
    for index, header in enumerate(headers):
        if header is None or not str(header).strip():
            continue
        normalized = normalize_text(header)
        if not included_header(header):
            emit(f'Edad por corte excluida: {header}')
            continue
        target = sql_column(header, kind)
        if target in mapping:
            if normalized != originals[target] or (target in COLUMNS and target != 'id_persona'):
                raise ValueError(f"Encabezados ambiguos para {target}: columnas {mapping[target]+1} y {index+1}")
            # Conservar ambas apariciones; no inferir que una es 'con límite',
            # una fecha convertida o un beneficio distinto sólo por su posición.
            base = target
            number = 2
            while target in mapping:
                target = sql_column(f'{base}_repetida_{number}', kind)
                number += 1
            emit(f'Encabezado {header} repetido: se conserva la primera aparición y la adicional en {target}.')
        mapping[target] = index
        originals[target] = normalized
        if normalized != normalize_text(target):
            emit(f"Encabezado homologado: {header} -> {target}")
    optional = INVALIDEZ_ABSENT if kind == "invalidez" else set()
    missing = set(COLUMNS) - mapping.keys()
    if missing - optional:
        raise ValueError("Faltan columnas requeridas: " + ", ".join(sorted(missing - optional)))
    if missing:
        emit("Columnas de vejez ausentes en INVALIDEZ; se conservan nulas: " + ", ".join(sorted(missing)))
    if period and period >= '202612':
        missing_new = {canonical_column(sql_column(c, kind)) for c in DECEMBER_HEADERS[kind] if included_header(c)} - {canonical_column(c) for c in mapping}
        if missing_new:
            raise ValueError('Faltan columnas del formato desde diciembre: ' + ', '.join(sorted(missing_new)))
    return mapping


def clean_cell(value):
    if pd.isna(value):
        return None
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.strftime("%Y-%m-%d")
    value = str(value).strip()
    return None if not value or value.lower() == "nan" else value


def recover_numeric_date_errors(path, sheet_name, candidates):
    """Recupera números OOXML que Excel marcó como fechas fuera de rango.

    openpyxl devuelve #VALUE! para esos números. Conservar el valor almacenado,
    sin inferir una fecha, evita sustituir información del origen por un error.
    Los errores reales de Excel (t=e) no se modifican.
    """
    ns = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    recovered = {}
    with ZipFile(path) as archive:
        wb = ET.fromstring(archive.read('xl/workbook.xml'))
        sheet = next(s for s in wb.findall('s:sheets/s:sheet', ns) if s.attrib['name'] == sheet_name)
        rid = sheet.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']
        rels = ET.fromstring(archive.read('xl/_rels/workbook.xml.rels'))
        target = next(r.attrib['Target'] for r in rels if r.attrib['Id'] == rid)
        member = target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/' + target)
        with archive.open(member) as stream:
            for event, element in ET.iterparse(stream, events=('end',)):
                if element.tag == '{' + ns['s'] + '}c':
                    address = element.attrib.get('r')
                    if address in candidates and element.attrib.get('t', 'n') == 'n':
                        value = element.find('s:v', ns)
                        if value is not None and value.text:
                            recovered[address] = value.text
                    element.clear()
                elif element.tag == '{' + ns['s'] + '}row':
                    element.clear()
    return recovered


def read_period_file(path, kind, emit=lambda message: None, headers_only=False):
    path = Path(path)
    book = None
    try:
        if path.suffix.lower() in {".xlsx", ".xlsm"}:
            book = openpyxl.load_workbook(path, read_only=True, data_only=True)
            names = book.sheetnames
        else:
            book = pd.ExcelFile(path)
            names = book.sheet_names
        sheets = [name for name in names if normalize_text(name) == kind]
        if len(sheets) != 1:
            raise ValueError(f"{path.name}: hoja {kind.upper()} no encontrada o ambigua; hojas: {names}")
        if path.suffix.lower() in {".xlsx", ".xlsm"}:
            rows = book[sheets[0]].iter_rows(values_only=True)
            headers = next(rows, ())
        else:
            frame = pd.read_excel(book, sheet_name=sheets[0], header=None, dtype=object,
                                  nrows=1 if headers_only else None)
            headers = frame.iloc[0].tolist()
            rows = frame.iloc[1:].itertuples(index=False, name=None)
        mapping = column_mapping(headers, kind, emit, get_period_from_filename(path))
        if headers_only:
            return mapping
        unnamed = [i for i, h in enumerate(headers) if h is None or not str(h).strip()]
        for index in unnamed:
            mapping[f'columna_sin_encabezado_{index+1}'] = index
        records = []
        numeric_errors = {}
        columns = list(dict.fromkeys([*expected_columns(kind), *mapping]))
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore', message=r'Cell .* is marked as a date but the serial value .* is outside the limits for dates.*', category=UserWarning)
            for number, row in enumerate(rows, 1):
                record = [clean_cell(row[mapping[c]]) if c in mapping else None for c in columns]
                if any(value is not None for value in record):
                    for position, column in enumerate(columns):
                        if record[position] == '#VALUE!' and column in mapping:
                            address = f'{openpyxl.utils.get_column_letter(mapping[column]+1)}{number+1}'
                            numeric_errors[address] = (len(records), position)
                    records.append(record)
                if number % 5000 == 0:
                    emit(f"Leyendo {path.name} | hoja {kind.upper()} | filas revisadas: {number}")
        if numeric_errors and path.suffix.lower() in {'.xlsx', '.xlsm'}:
            recovered = recover_numeric_date_errors(path, sheets[0], numeric_errors)
            for address, value in recovered.items():
                row_index, column_index = numeric_errors[address]
                records[row_index][column_index] = value
            if recovered:
                emit(f'Valores numéricos preservados desde Excel pese a formato de fecha fuera de rango: {len(recovered)} celdas.')
        frame = pd.DataFrame(records, columns=columns)
        for index in unnamed:
            column = f'columna_sin_encabezado_{index+1}'
            if frame[column].notna().any():
                emit(f'Columna Excel {index+1} sin encabezado: se conservan sus datos en {column}.')
            else:
                frame = frame.drop(columns=column)
                del mapping[column]
        frame.insert(0, "periodo", get_period_from_filename(path))
        if frame.empty:
            raise ValueError(f"{path.name}: hoja {kind.upper()} sin datos para cargar")
        emit(f"Lectura completa: {path.name} | filas: {len(frame)}")
        frame.attrs['columnas_origen'] = mapping
        return normalize_frame(frame, kind)
    finally:
        if book is not None:
            book.close()


def make_logger(path):
    logger = logging.Logger(f"beneficios.{Path(path).stem}", level=logging.INFO)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s | %(message)s"))
    logger.addHandler(handler)
    return logger


def compare_period(conn, qualified, frame):
    """Comparación completa, incluyendo multiplicidad de filas y nulos."""
    columns = list(frame.columns)
    quote = conn.dialect.identifier_preparer.quote_identifier
    names = ', '.join(quote(c) for c in columns)
    actual = pd.read_sql_query(text(f'SELECT {names} FROM {qualified} WHERE "periodo"=:period'),
                               conn, params={'period': frame.iloc[0]['periodo']})
    from collections import Counter
    def rows(data):
        # pandas 3 usa NaN en columnas de texto mixtas; SQL devuelve NULL.
        # Comparar el significado de ausencia, no la identidad de objetos NaN.
        return Counter(tuple(None if pd.isna(v) else v for v in row)
                       for row in data.itertuples(index=False, name=None))
    return rows(actual) == rows(frame)


def run_history(kind, input_folder, schema="sbox_sopben", table=None,
                log_file=None, chunk_size=500, engine=None, refresh_existing=False,
                prepared_frames=None):
    if kind not in {"vejez", "invalidez"}:
        raise ValueError(f"Tipo no reconocido: {kind}")
    table = table or f"hist_{kind}"
    logger = make_logger(ruta_log_ejecucion(f'historico_{kind}_excel', log_file or os.environ.get('PANEL_LOG_FILE')))

    def emit(message):
        logger.info(message)
        print(message, flush=True)

    own_engine = engine is None
    loaded, skipped, inserted = [], [], 0
    backup = None
    active_path = None
    from resumen_archivos import ResumenArchivos
    resumen = ResumenArchivos(emit)
    try:
        emit(f"Inicio ETL {kind.upper()} | destino {schema}.{table}")
        files = list_excel_files(input_folder)
        resumen.encontrados(files)
        emit(f"Archivos encontrados: {len(files)}")
        periods = [get_period_from_filename(p) for p in files]
        if len(periods) != len(set(periods)):
            raise ValueError("Hay más de un archivo para el mismo período; resolver antes de cargar: "
                             + repr([p.name for p in files]))
        if engine is None:
            cfg = get_database_config()
            engine = create_engine(URL.create(
                "postgresql+psycopg2", username=cfg["SQL_TABLE_DB_USER"],
                password=cfg["SQL_TABLE_DB_PASSWORD"], host=cfg["SQL_TABLE_DB_HOST"],
                port=int(cfg["SQL_TABLE_DB_PORT"]), database=cfg["SQL_TABLE_DB_NAME"],
            ), future=True, hide_parameters=True, connect_args={'connect_timeout': 15})
        for index, path in enumerate(files, 1):
            active_path = path
            period = get_period_from_filename(path)
            emit(f"Archivo {index}/{len(files)}: {path.name} | período {period}")
            # La consulta, inserción y COMMIT del período usan la misma conexión.
            with engine.begin() as conn:
                conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:target))"),
                             {"target": f"{schema}.{table}"})
                inspector = inspect(conn)
                if not inspector.has_schema(schema):
                    raise ValueError(f"Schema no accesible: {schema}")
                exists = inspector.has_table(table, schema=schema)
                quote = conn.dialect.identifier_preparer.quote_identifier
                qualified = f"{quote(schema)}.{quote(table)}"
                current = {c["name"] for c in inspector.get_columns(table, schema=schema)} if exists else set()
                if exists and "periodo" not in current:
                    raise ValueError(f"{schema}.{table} no tiene la columna periodo")
                already_loaded = exists and conn.execute(text(
                    f'SELECT 1 FROM {qualified} WHERE "periodo" = :period LIMIT 1'
                ), {"period": period}).first() is not None
                if already_loaded and not refresh_existing:
                    skipped.append(path.name)
                    resumen.omitir([path], 'período ya existente en SQL')
                    emit(f"Omitido: {path.name} | período {period} ya existente en SQL")
                else:
                    resumen.iniciar(path)
                    emit(f"Leyendo {path.name} | hoja {kind.upper()}")
                    frame = (prepared_frames[path.name].copy() if prepared_frames is not None
                             else read_period_file(path, kind, emit))
                    frame = normalize_frame(frame, kind)
                    if exists:
                        # Reponer únicamente períodos con fuente disponible. El
                        # respaldo se crea antes del primer ALTER/DELETE y se
                        # confirma en la misma transacción que el primer corte.
                        if refresh_existing and backup is None:
                            conn.execute(text(f'LOCK TABLE {qualified} IN SHARE ROW EXCLUSIVE MODE'))
                            backup = sql_column(f'{table}_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}', kind)
                            conn.execute(text(f'CREATE TABLE {quote(schema)}.{quote(backup)} AS TABLE {qualified}'))
                            emit(f'Respaldo creado (pendiente COMMIT): {schema}.{backup}')
                        for column in frame.columns:
                            if column not in current:
                                conn.execute(text(f"ALTER TABLE {qualified} ADD COLUMN {quote(column)} TEXT"))
                        if already_loaded:
                            # No descartar columnas que este cargador no conoce.
                            extra = current - set(frame.columns)
                            if extra:
                                has_value = ' OR '.join(f'{quote(c)} IS NOT NULL' for c in sorted(extra))
                                populated = conn.execute(text(f'SELECT 1 FROM {qualified} WHERE "periodo"=:period AND ({has_value}) LIMIT 1'), {'period': period}).first()
                                if populated is not None:
                                    raise ValueError('Columnas SQL con datos sin representación en el archivo; revisar antes de reponer: ' + ', '.join(sorted(extra)))
                                for column in sorted(extra):
                                    frame[column] = None
                            conn.execute(text(f'DELETE FROM {qualified} WHERE "periodo"=:period'), {'period': period})
                    block_size = min(chunk_size, max(1, 60000 // len(frame.columns)))
                    for start in range(0, len(frame), block_size):
                        block = frame.iloc[start:start + block_size]
                        block.to_sql(table, conn, schema=schema, if_exists="append", index=False,
                                     chunksize=block_size, method="multi",
                                     dtype={c: Text() for c in frame.columns})
                        emit(f"Insertando {path.name} | filas {min(start+block_size, len(frame))}/{len(frame)} (pendiente COMMIT)")
                    if not compare_period(conn, qualified, frame):
                        raise ValueError(f'La comparación completa contra Excel falló para {period}; se revierte el archivo')
                    emit(f'Verificación SQL contra Excel: {period} | {len(frame)} filas | {len(frame.columns)} columnas | coincidencia completa')
            if not already_loaded or refresh_existing:
                loaded.append(path.name)
                inserted += len(frame)
                resumen.archivos[path.name] = ('cargado', f'COMMIT confirmado; {len(frame)} filas')
                emit(f"COMMIT confirmado: {path.name} | período {period} | filas {len(frame)}")
                if backup:
                    emit(f'Respaldo confirmado: {schema}.{backup}')
            emit(f"PROGRESO_SQL {index} {len(files)}")
            active_path = None
        if not loaded:
            emit("Sin periodos nuevos para cargar.")
        emit("Fin ETL status=OK")
        return {'cargados': loaded, 'omitidos': skipped, 'filas': inserted,
                'respaldo': f'{schema}.{backup}' if backup else None}
    except Exception as error:
        if active_path is not None:
            resumen.fallo(active_path)
        # No incluir valores de las filas ni parámetros SQL en los logs.
        detail = str(error) if isinstance(error, (ValueError, FileNotFoundError)) else type(error).__name__
        emit(f"Error de carga: {detail}")
        emit("Fin ETL status=ERROR | El archivo en curso no se confirmó. Los COMMIT anteriores se conservan.")
        raise
    finally:
        resumen.mostrar()
        emit(f"Archivos procesados: {len(loaded)}")
        emit(f"Archivos omitidos: {len(skipped)}")
        emit(f"Filas insertadas: {inserted}")
        emit(f"Archivos cargados (COMMIT): {loaded!r}")
        emit(f"Archivos omitidos (ya existentes): {skipped!r}")
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)
        if own_engine and engine is not None:
            engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=["vejez", "invalidez"], required=True)
    parser.add_argument("--input-folder", required=True)
    parser.add_argument("--schema", default="sbox_sopben")
    parser.add_argument("--table")
    parser.add_argument("--log-file")
    parser.add_argument('--refresh-existing', action='store_true',
                        help='Repone los períodos disponibles desde Excel, con respaldo SQL previo y comparación completa.')
    args = parser.parse_args()
    try:
        run_history(**vars(args))
    except Exception as error:
        # Las excepciones de SQLAlchemy pueden contener datos de filas o secretos.
        detail = str(error) if isinstance(error, (ValueError, FileNotFoundError)) else type(error).__name__
        print(f"Error de carga: {detail}", flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
