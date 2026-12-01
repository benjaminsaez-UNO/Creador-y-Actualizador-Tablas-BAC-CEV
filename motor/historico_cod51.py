"""Histórico de revisiones COD51. Por defecto sólo lee Excel y prepara archivos locales.

La carga SQL es una acción separada y explícita. Nunca modifica los Excel ni hist_cod51.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timezone
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import unicodedata
import uuid

from openpyxl import load_workbook

ROOT = Path(os.environ.get('PANEL_PROJECT_ROOT', str(Path(__file__).resolve().parents[1])))
DEFAULT_INPUT = (Path.home() / 'OneDrive - UNO AFP' / 'REPO BENEFICIOS - Documentos'
                 / 'Carpetas personales' / 'Benjamín Sáez' / 'REFORMA' / 'HISTORICOS' / 'H_COD51_xlxs')
from rutas_datos import resolve_shared_path
DEFAULT_INPUT = resolve_shared_path(DEFAULT_INPUT)
DEFAULT_OUTPUT = ROOT / 'outputs' / 'historico_cod51'
RULE_VERSION = 'cod51_revision_v2_2_consolidado'
MATCH_FIELDS = ['periodo_inconsistencia', 'run_beneficiario', 'dv_beneficiario',
                'fecha_solicitud_original', 'apellido_paterno', 'apellido_materno', 'nombres',
                'rut_afp', 'dv_afp', 'causal_codigo', 'beneficio_codigo']
NUMERIC_MATCH_FIELDS = set(MATCH_FIELDS) - {'apellido_paterno', 'apellido_materno', 'nombres'}


def match_key(row):
    values = []
    for field in MATCH_FIELDS:
        value = row[field]
        value = value.strip() if isinstance(value, str) else value
        if field in NUMERIC_MATCH_FIELDS and isinstance(value, str) and re.fullmatch('[0-9]+', value):
            value = str(int(value))
        values.append(value)
    return tuple(values)
FIELDS = {
    'periodo': 'periodo_inconsistencia',
    'run beneficiario': 'run_beneficiario',
    'fecha de solicitud': 'fecha_solicitud_original',
    'ap. paterno': 'apellido_paterno', 'ap. materno': 'apellido_materno', 'nombres': 'nombres',
    'rut afp': 'rut_afp', 'causal inconsistencia': 'causal_codigo',
    'tipo de beneficio': 'beneficio_codigo', 'causal inconsistencia 2': 'causal_descripcion',
    'tipo de beneficio 2': 'beneficio_descripcion', 'alertas': 'alertas_original',
    'obs': 'obs', 'obs_2': 'obs_2', 'reproceso': 'reproceso_original',
}
BUSINESS = ['periodo_archivo', 'periodo_inconsistencia', 'run_beneficiario', 'dv_beneficiario',
            'fecha_solicitud_original', 'apellido_paterno', 'apellido_materno', 'nombres',
            'rut_afp', 'dv_afp', 'causal_codigo', 'beneficio_codigo', 'causal_descripcion',
            'beneficio_descripcion', 'alertas_original', 'obs', 'obs_2', 'reproceso_original']
OPTIONAL_HEADERS = {'alertas', 'obs_2', 'reproceso'}
REQUIRED_VALUES = ['periodo_inconsistencia', 'run_beneficiario', 'causal_codigo', 'beneficio_codigo']


def normalized(value):
    text = ''.join(c for c in unicodedata.normalize('NFKD', str(value or ''))
                   if not unicodedata.combining(c))
    return ' '.join(text.lower().split())


def present(value):
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def as_text(value):
    if value is None:
        return None
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)  # No strip, relleno de ceros ni clasificación del texto original.


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str,
                      separators=(',', ':')).encode('utf-8')


def file_digest(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def filesystem_path(path):
    """Prefijo nativo Windows para rutas largas; no cambia el destino ni permisos."""
    text = os.path.abspath(path)
    if os.name == 'nt' and not text.startswith('\\\\?\\'):
        text = '\\\\?\\UNC\\' + text[2:] if text.startswith('\\\\') else '\\\\?\\' + text
    return Path(text)


def valid_period(value):
    return bool(re.fullmatch(r'[12][0-9]{3}(0[1-9]|1[0-2])', str(value)))


def period_from_name(path):
    match = re.fullmatch(r'reportcod51([0-9]{6})', path.stem, re.IGNORECASE)
    if not match or not valid_period(match[1]):
        raise ValueError(f'Nombre de archivo no reconocido: {path.name}')
    return match[1]


def header_map(sheet):
    # Consumir el tramo acotado también cierra el lector XML antes de retornar.
    for number, row in enumerate(list(sheet.iter_rows(max_row=20)), 1):
        headers = [normalized(cell.value) for cell in row]
        if 'periodo' not in headers or 'run beneficiario' not in headers:
            continue
        mapping = {}
        for label, target in FIELDS.items():
            positions = [i for i, value in enumerate(headers) if value == label]
            if len(positions) > 1:
                raise ValueError(f'{sheet.title}: encabezado ambiguo {label!r}')
            if positions:
                mapping[target] = positions[0]
            elif label not in OPTIONAL_HEADERS:
                raise ValueError(f'{sheet.title}: falta el encabezado {label!r}')
        dv_positions = [i for i, value in enumerate(headers) if value == 'dv']
        expected = [headers.index('run beneficiario') + 1, headers.index('rut afp') + 1]
        if dv_positions != sorted(expected) or len(set(expected)) != 2:
            raise ValueError(f'{sheet.title}: los dos DV no siguen a RUN beneficiario y Rut AFP')
        mapping['dv_beneficiario'], mapping['dv_afp'] = expected
        return number, mapping
    raise ValueError(f'{sheet.title}: no se encontró un encabezado reconocible')


def sheet_rank(name):
    name = normalized(name)
    if name == 'revision':
        return 0
    # Acepta diferencias de espacios, acentos y los símbolos ordinales habituales.
    match = re.fullmatch(r'revision\s*([12])\s*[°ºo]?\s*archivo\s*(?:\([^)]*\))?', name)
    return int(match[1]) if match else None


def has_records(sheet, row_number, mapping):
    # La presencia se decide por datos solicitados, no por formato, fórmulas auxiliares o max_row.
    rows = sheet.iter_rows(min_row=row_number + 1, max_col=max(mapping.values()) + 1, values_only=True)
    try:
        return any(any(present(row[i]) for i in mapping.values()) for row in rows)
    finally:
        rows.close()


def choose_sheet(workbook, period):
    candidates = []
    for sheet in workbook:
        rank = sheet_rank(sheet.title)
        if rank is not None:
            candidates.append((rank, sheet))
    if not candidates:
        if period == '202601' and 'DETALLE' in workbook.sheetnames:
            sheet = workbook['DETALLE']
            row_number, mapping = header_map(sheet)
            return sheet, row_number, mapping, 'Excepción aprobada: enero usa DETALLE'
        raise ValueError(f'{period}: ninguna hoja de revisión reconocida')
    notes = []
    for rank in sorted({rank for rank, _ in candidates}, reverse=True):
        same_rank = [sheet for value, sheet in candidates if value == rank]
        if len(same_rank) != 1:
            raise ValueError(f'{period}: varias hojas de prioridad {rank}; se requiere revisión')
        sheet = same_rank[0]
        row_number, mapping = header_map(sheet)
        if has_records(sheet, row_number, mapping):
            if notes and period != '202611':
                raise ValueError(f'{period}: revisión superior vacía; excepción no aprobada')
            return sheet, row_number, mapping, '; '.join(notes) or 'Mayor prioridad disponible'
        notes.append(f'Hoja sin registros: {sheet.title}')
    raise ValueError(f'{period}: todas las revisiones están vacías')


def derived_date(raw):
    if raw is None or not str(raw).strip() or str(raw).strip() in {'0', '00000000'}:
        return None
    value = str(raw).strip()
    try:
        if re.fullmatch(r'[0-9]{8}', value):
            return datetime.strptime(value, '%Y%m%d').date().isoformat()
        # Fechas Excel reales ya fueron convertidas a ISO. No interpreta seriales numéricos.
        if re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}(?:T.*)?', value):
            return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        pass
    return None


def _read_single_source(path, sheet_name=None):
    period = period_from_name(path)
    sha = file_digest(path)
    version = digest(json_bytes([RULE_VERSION, period, path.name, sha]))
    # Dos lecturas: valores guardados por Excel y fórmulas para auditar errores/cachés ausentes.
    values = load_workbook(path, read_only=True, data_only=True)
    formulas = None
    source_rows = formula_rows = None
    try:
        if sheet_name is None:
            sheet, header_row, mapping, selection = choose_sheet(values, period)
        else:
            sheet = values[sheet_name]
            header_row, mapping = header_map(sheet)
            selection = 'Lectura para consolidación'
        formulas = load_workbook(path, read_only=True, data_only=False)
        raw_sheet = formulas[sheet.title]
        rows = []
        exclusions = []
        skipped = 0
        error_counts = Counter()
        missing_cache_counts = Counter()
        width = max(mapping.values()) + 1
        source_rows = sheet.iter_rows(min_row=header_row + 1, max_col=width)
        formula_rows = raw_sheet.iter_rows(min_row=header_row + 1, max_col=width)
        for number, (cells, originals) in enumerate(zip(source_rows, formula_rows, strict=True), header_row + 1):
            source = {field: cells[i].value for field, i in mapping.items()}
            if not any(present(v) for v in source.values()):
                skipped += 1
                continue
            business = {field: as_text(source.get(field)) for field in BUSINESS if field != 'periodo_archivo'}
            business['periodo_archivo'] = period
            only_identity = (present(business['run_beneficiario']) and
                        all(not present(v) for k, v in business.items()
                            if k not in {'run_beneficiario', 'dv_beneficiario', 'periodo_archivo'}))
            if only_identity and period == '202602':
                # No se retienen valores personales de las filas excluidas.
                exclusions.append(number)
                continue
            missing = [key for key in REQUIRED_VALUES if not present(business[key])]
            if missing:
                raise ValueError(f'{path.name}/{sheet.title}, fila {number}: faltan {missing}')
            if not valid_period(business['periodo_inconsistencia']):
                raise ValueError(f'{path.name}, fila {number}: período de inconsistencia inválido')
            issues = []
            source_details = {}
            for field, i in mapping.items():
                cell, original = cells[i], originals[i]
                entry = {'valor': cell.value, 'tipo': cell.data_type}
                if original.data_type == 'f':
                    entry['formula'] = original.value
                    if cell.value is None:
                        issues.append(f'SIN_CACHE_FORMULA:{field}')
                        missing_cache_counts[field] += 1
                if cell.data_type == 'e':
                    issues.append(f'ERROR_EXCEL:{field}')
                    error_counts[field] += 1
                source_details[field] = entry
            raw_date = business['fecha_solicitud_original']
            date_value = derived_date(raw_date)
            if date_value is None and present(raw_date) and str(raw_date).strip() not in {'0', '00000000'}:
                issues.append('FECHA_NO_INTERPRETADA')
            record = business | {
                'fecha_solicitud': date_value,
                'auditoria_version_fuente': version, 'auditoria_fila_origen': number,
                'auditoria_celdas_json': json_bytes(source_details).decode('utf-8'),
                'calidad_detalle_json': json_bytes(issues).decode('utf-8'),
            }
            record['auditoria_hash_registro'] = digest(json_bytes(record))
            rows.append(record)
        if not rows:
            raise ValueError(f'{path.name}: no quedaron registros para cargar')
        if period == '202602' and len(exclusions) not in {0, 11}:
            raise ValueError(f'{path.name}: las exclusiones difieren de las 11 aprobadas; revisar antes de publicar')
        if file_digest(path) != sha:
            raise ValueError(f'{path.name}: el archivo cambió durante la lectura; repetir revisión')
        runs = Counter(row['run_beneficiario'] for row in rows)
        meta = {
            'version_fuente': version, 'regla_version': RULE_VERSION,
            'periodo_archivo': period, 'archivo': path.name, 'sha256_archivo': sha,
            'hoja': sheet.title, 'fila_encabezado': header_row, 'seleccion': selection,
            'mapeo_columnas': {k: i + 1 for k, i in mapping.items()},
            'columnas_ausentes': [k for k in BUSINESS if k != 'periodo_archivo' and k not in mapping],
            'filas': len(rows), 'filas_excluidas_sin_inconsistencia': len(exclusions),
            'numeros_filas_excluidas': exclusions, 'filas_sin_datos_solicitados': skipped,
            'periodos_inconsistencia': dict(Counter(r['periodo_inconsistencia'] for r in rows)),
            'beneficiarios_distintos': len(runs), 'run_con_mas_de_una_fila': sum(v > 1 for v in runs.values()),
            'errores_excel': dict(error_counts), 'formulas_sin_cache': dict(missing_cache_counts),
            'reproceso': dict(Counter(r['reproceso_original'] or '(sin dato)' for r in rows)),
            'fecha_preparacion_utc': datetime.now(timezone.utc).isoformat(),
        }
        return rows, meta
    finally:
        if source_rows is not None:
            source_rows.close()
        if formula_rows is not None:
            formula_rows.close()
        values.close()
        if formulas is not None:
            formulas.close()


def merge_observations(base, first, first_sheet, base_sheet):
    """Cruce exacto sin multiplicar filas; conserva los originales en auditoría."""
    groups = {}
    for row in first:
        key = match_key(row)
        groups.setdefault(key, []).append(row)
    base_keys = {match_key(row) for row in base}
    first_only = [row for row in first if match_key(row) not in base_keys]
    stats = {'filas_coincidentes': 0, 'campos_obs_recuperados': 0,
             'filas_solo_primera': len(first_only), 'filas_solo_segunda': 0}
    for row in base:
        candidates = groups.get(match_key(row), [])
        original_cells = json.loads(row['auditoria_celdas_json'])
        provenance = {'hoja_base': base_sheet, 'fila_base': row['auditoria_fila_origen'],
                      'obs_segunda_original': row['obs'], 'obs_2_segunda_original': row['obs_2'],
                      'hoja_primera': first_sheet, 'filas_primera': [], 'obs_desde_primera': []}
        if candidates:
            row['revision_presencia'] = 'ambas'
            stats['filas_coincidentes'] += 1
            provenance['filas_primera'] = [r['auditoria_fila_origen'] for r in candidates]
            provenance['celdas_primera'] = [json.loads(r['auditoria_celdas_json']) for r in candidates]
            for field in ['obs', 'obs_2']:
                options = {r[field] for r in candidates if present(r[field])}
                if len(options) > 1:
                    raise ValueError(f'{first_sheet}: observaciones contradictorias en {field}, filas {provenance["filas_primera"]}')
                if options:
                    value = options.pop()
                    if value != row[field]:
                        stats['campos_obs_recuperados'] += 1
                    row[field] = value
                    provenance['obs_desde_primera'].append(field)
                    if value in {'#N/A', '#REF!', '#VALUE!', '#DIV/0!', '#NUM!', '#NAME?', '#NULL!'}:
                        issues = json.loads(row['calidad_detalle_json'])
                        issues.append('ERROR_EXCEL_PRIMERA:'+field)
                        row['calidad_detalle_json'] = json_bytes(issues).decode('utf-8')
        else:
            row['revision_presencia'] = 'solo_segunda'
            stats['filas_solo_segunda'] += 1
        original_cells['consolidacion_revisiones'] = provenance
        row['auditoria_hoja_origen'] = base_sheet
        row['auditoria_celdas_json'] = json_bytes(original_cells).decode('utf-8')
        row['auditoria_hash_registro'] = digest(json_bytes({k: v for k, v in row.items() if k != 'auditoria_hash_registro'}))
    return base, first_only, stats


def read_source(path):
    rows, meta = _read_single_source(path)
    if sheet_rank(meta['hoja']) != 2:
        meta['consolidacion'] = {'estado': 'Una sola revisión con registros'}
        stamp_rows(rows, meta['hoja'], 'unica')
        return rows, meta
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        candidates = [(sheet_rank(name), name) for name in book.sheetnames if sheet_rank(name) in {0, 1}]
    finally:
        book.close()
    if not candidates:
        meta['consolidacion'] = {'estado': 'Sin primera revisión'}
        stamp_rows(rows, meta['hoja'], 'solo_segunda')
        return rows, meta
    priority = max(rank for rank, _ in candidates)
    names = [name for rank, name in candidates if rank == priority]
    if len(names) != 1:
        raise ValueError('Varias primeras revisiones: no se elige una arbitrariamente')
    first, first_meta = _read_single_source(path, names[0])
    if first_meta['sha256_archivo'] != meta['sha256_archivo']:
        raise ValueError('El archivo cambió entre la lectura de ambas revisiones')
    rows, first_only, stats = merge_observations(rows, first, names[0], meta['hoja'])
    meta['consolidacion'] = stats | {'hoja_primera': names[0], 'hoja_segunda': meta['hoja'],
                                    'clave': MATCH_FIELDS, 'regla_obs': 'Primera no vacía; si falta, segunda',
                                    'regla_reproceso': 'Segunda revisión',
                                    'comparacion': 'Sin ceros iniciales numéricos ni espacios de borde; originales intactos'}
    stamp_rows(first_only, names[0], 'solo_primera')
    rows.extend(first_only)
    meta['filas'] = len(rows)
    meta['beneficiarios_distintos'] = len({r['run_beneficiario'] for r in rows})
    runs = Counter(r['run_beneficiario'] for r in rows)
    meta['run_con_mas_de_una_fila'] = sum(v > 1 for v in runs.values())
    meta['periodos_inconsistencia'] = dict(Counter(r['periodo_inconsistencia'] for r in rows))
    meta['reproceso'] = dict(Counter(r['reproceso_original'] or '(sin dato)' for r in rows))
    meta['hojas_leidas'] = [names[0], meta['hoja']]
    meta['primera_revision'] = {k: v for k, v in first_meta.items() if k != 'fecha_preparacion_utc'}
    meta['columnas_ausentes_por_hoja'] = {meta['hoja']: meta['columnas_ausentes'], names[0]: first_meta['columnas_ausentes']}
    meta['columnas_ausentes'] = sorted(set(meta['columnas_ausentes']) & set(first_meta['columnas_ausentes']))
    meta['seleccion'] = 'Segunda revisión con observaciones de primera por coincidencia exacta en 11 columnas'
    return rows, meta


def stamp_rows(rows, sheet, presence):
    for row in rows:
        row.update(auditoria_hoja_origen=sheet, revision_presencia=presence)
        row['auditoria_hash_registro'] = digest(json_bytes({k: v for k, v in row.items() if k != 'auditoria_hash_registro'}))


def discover(folder):
    if not folder.is_dir():
        raise FileNotFoundError(f'No existe la carpeta de Excel: {folder}')
    paths = sorted(p for p in folder.iterdir() if p.suffix.lower() == '.xlsx' and not p.name.startswith('~$'))
    if not paths:
        raise ValueError('No se encontraron archivos XLSX')
    periods = [period_from_name(path) for path in paths]
    if len(periods) != len(set(periods)):
        raise ValueError('Hay varios archivos para el mismo período; no se elige por fecha automáticamente')
    return paths


def atomic_write(path, content):
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temp.write_bytes(content)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def output_lock(folder):
    folder = filesystem_path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / '.carga.lock'
    try:
        handle = path.open('x', encoding='utf-8')
    except FileExistsError:
        raise RuntimeError('Otra preparación usa esta salida o dejó .carga.lock. Revisar antes de repetir.') from None
    try:
        with handle:
            handle.write(str(os.getpid()))
        yield
    finally:
        path.unlink(missing_ok=True)


def load_current(folder):
    folder = filesystem_path(folder)
    state = json.loads((folder / 'actual.json').read_text(encoding='utf-8'))
    rows, sources = [], []
    for period, entry in sorted(state['fuentes'].items()):
        version = entry['version_fuente']
        if not re.fullmatch(r'[a-f0-9]{64}', version):
            raise ValueError('Identificador de versión local inválido')
        version_dir = folder / 'versiones' / version
        meta_bytes = (version_dir / 'fuente.json').read_bytes()
        data = (version_dir / 'registros.jsonl').read_bytes()
        if digest(data) != entry['sha256_registros'] or digest(meta_bytes) != entry['sha256_metadatos']:
            raise ValueError(f'Integridad local inválida para el período {period}')
        meta = json.loads(meta_bytes)
        records = [json.loads(line) for line in data.splitlines()]
        if meta['periodo_archivo'] != period or meta['version_fuente'] != version or len(records) != meta['filas']:
            raise ValueError('La versión local no coincide con su manifiesto')
        for row in records:
            check = {k: v for k, v in row.items() if k != 'auditoria_hash_registro'}
            if row['auditoria_hash_registro'] != digest(json_bytes(check)):
                raise ValueError('Hash de fila local inválido')
            if row['auditoria_version_fuente'] != version or row['periodo_archivo'] != period:
                raise ValueError('Trazabilidad local inválida')
        rows.extend(records)
        sources.append(meta)
    return rows, sources, state


def prepare(folder, output, emit=print):
    output = filesystem_path(output)
    paths = discover(folder)
    with output_lock(output):
        state_path = output / 'actual.json'
        previous = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {'fuentes': {}}
        if state_path.exists():
            load_current(output)  # Verificar antes de avanzar el manifiesto.
        entries = dict(previous['fuentes'])  # Conservar meses ausentes de la carpeta de entrada.
        for i, path in enumerate(paths, 1):
            emit(f'Lectura {i}/{len(paths)}: {path.name}')
            rows, meta = read_source(path)
            version_dir = output / 'versiones' / meta['version_fuente']
            data = b''.join(json_bytes(row) + b'\n' for row in rows)
            if version_dir.exists():
                saved = (version_dir / 'registros.jsonl').read_bytes()
                if saved != data:
                    raise ValueError(f'{path.name}: misma versión con datos distintos')
                meta_bytes = (version_dir / 'fuente.json').read_bytes()
                saved_meta = json.loads(meta_bytes)
                # La hora de preparación puede variar; el contenido y reglas no.
                expected = {k: v for k, v in meta.items() if k != 'fecha_preparacion_utc'}
                actual = {k: v for k, v in saved_meta.items() if k != 'fecha_preparacion_utc'}
                if expected != actual:
                    raise ValueError(f'{path.name}: metadatos locales incompatibles')
            else:
                version_dir.mkdir(parents=True)
                meta_bytes = json_bytes(meta)
                atomic_write(version_dir / 'registros.jsonl', data)
                atomic_write(version_dir / 'fuente.json', meta_bytes)
            entries[meta['periodo_archivo']] = {
                'version_fuente': meta['version_fuente'], 'sha256_registros': digest(data),
                'sha256_metadatos': digest(meta_bytes),
            }
            emit(f"  {meta['hoja']}: {meta['filas']} filas; excluidas={meta['filas_excluidas_sin_inconsistencia']}")
        # Las versiones son inmutables. El manifiesto es el único punto de publicación.
        state = {'regla_version': RULE_VERSION, 'fuentes': entries}
        atomic_write(state_path, json_bytes(state))
        rows, sources, _ = load_current(output)
        report = {'destino_sql': 'sbox_sopben.hist_cod51_revision', 'conexion_sql_ejecutada': False,
                  'filas_vigentes': len(rows), 'archivos_vigentes': len(sources),
                  'filas_excluidas': sum(s['filas_excluidas_sin_inconsistencia'] for s in sources),
                  'fuentes': sources}
        atomic_write(output / 'resumen.json', json_bytes(report))
        # CSV auxiliar para revisión. El histórico fiel está en JSONL, no se importa desde este CSV.
        buffer = io.StringIO(newline='')
        columns = BUSINESS + ['revision_presencia', 'fecha_solicitud', 'auditoria_version_fuente', 'auditoria_hoja_origen', 'auditoria_fila_origen', 'calidad_detalle_json']
        writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction='ignore')
        writer.writeheader()
        for row in rows:
            # Neutralizar texto interpretado como fórmula al abrir el auxiliar en Excel.
            safe = {k: "'" + v if isinstance(v, str) and v.startswith(('=', '+', '-', '@')) else v
                    for k, v in row.items()}
            writer.writerow(safe)
        atomic_write(output / 'revision_vigente.csv', buffer.getvalue().encode('utf-8-sig'))
        from cod51_sql import schema_sql
        atomic_write(output / 'estructura_propuesta.sql', schema_sql().encode('utf-8'))
        emit(f'Preparación local OK: {len(rows)} filas vigentes. Sin conexión SQL.')
        return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--carpeta', type=Path, default=DEFAULT_INPUT)
    parser.add_argument('--salida', type=Path, default=DEFAULT_OUTPUT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--solo-local', action='store_true', help='Preparar localmente (modo predeterminado).')
    mode.add_argument('--validar-sin-conexion', action='store_true', help='Verificar el histórico local existente sin escribir ni conectar.')
    mode.add_argument('--cargar-sql', action='store_true', help='Cargar exclusivamente el histórico local ya revisado en PostgreSQL.')
    mode.add_argument('--generar-esquema-sql', action='store_true', help='Escribir sólo el DDL propuesto, sin leer Excel ni conectar.')
    args = parser.parse_args(argv)
    try:
        if args.generar_esquema_sql:
            from cod51_sql import schema_sql
            output = filesystem_path(args.salida)
            with output_lock(output):
                atomic_write(output / 'estructura_propuesta.sql', schema_sql().encode('utf-8'))
            print('Esquema SQL propuesto generado. No se ejecutó ni se conectó a PostgreSQL.')
        elif args.validar_sin_conexion:
            rows, sources, _ = load_current(args.salida)
            print(f'Integridad local OK: {len(rows)} filas; {len(sources)} archivos. Sin conexión SQL.')
        elif args.cargar_sql:
            from cod51_sql import sync_history
            sync_history(args.salida)
        else:
            prepare(args.carpeta, args.salida)
        return 0
    except (ValueError, RuntimeError, OSError) as exc:
        print(f'Error COD51: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
