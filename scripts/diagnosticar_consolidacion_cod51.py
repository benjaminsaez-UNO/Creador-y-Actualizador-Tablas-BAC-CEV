"""Comparación de hojas sin publicar histórico ni conectar a PostgreSQL."""
from pathlib import Path
import sys
import json
import re
sys.path[:0] = [str(Path(__file__).resolve().parents[1]/'motor')]
import historico_cod51 as h
from openpyxl import load_workbook

result = []
for path in h.discover(h.DEFAULT_INPUT):
    base, meta = h._read_single_source(path)
    data = {'archivo': path.name, 'hoja_base': meta['hoja'], 'filas_base': len(base)}
    book = load_workbook(path, read_only=True, data_only=True)
    names = [(h.sheet_rank(name), name) for name in book.sheetnames if h.sheet_rank(name) in {0, 1}]
    book.close()
    if h.sheet_rank(meta['hoja']) == 2 and names:
        priority = max(rank for rank, _ in names)
        selected = [name for rank, name in names if rank == priority]
        if len(selected) != 1:
            raise ValueError('Primera revisión ambigua')
        first, _ = h._read_single_source(path, selected[0])
        try:
            _, _, stats = h.merge_observations(base, first, selected[0], meta['hoja'])
            data.update(stats)
            numeric = {'periodo_inconsistencia','run_beneficiario','dv_beneficiario','fecha_solicitud_original',
                       'rut_afp','dv_afp','causal_codigo','beneficio_codigo'}
            def comparison(row):
                out = []
                for key in h.MATCH_FIELDS:
                    value = row[key]
                    value = value.strip() if isinstance(value, str) else value
                    if key in numeric and isinstance(value, str) and re.fullmatch('[0-9]+', value):
                        value = str(int(value))
                    out.append(value)
                return tuple(out)
            proposed_keys = {comparison(row) for row in first}
            data['coincidencias_propuesta_sin_espacios_borde_ni_ceros_numericos'] = sum(comparison(row) in proposed_keys for row in base)
            differences = {}
            date_examples = set()
            for field in h.MATCH_FIELDS:
                others = [k for k in h.MATCH_FIELDS if k != field]
                index = {}
                for row in first:
                    index.setdefault(tuple(row[k] for k in others), []).append(row)
                count = 0
                for row in base:
                    candidates = index.get(tuple(row[k] for k in others), [])
                    if any(r[field] != row[field] for r in candidates):
                        count += 1
                        if field == 'fecha_solicitud_original':
                            date_examples.update((r[field], row[field]) for r in candidates if r[field] != row[field])
                if count:
                    differences[field] = count
            data['filas_que_difieren_solo_en_un_campo'] = differences
            data['formatos_fecha_diferentes'] = sorted(date_examples, key=str)
        except ValueError as error:
            data['error_revision'] = str(error)
    result.append(data)
    print(json.dumps(data, ensure_ascii=True), flush=True)
output = h.filesystem_path(h.DEFAULT_OUTPUT/'consolidacion_diagnostico.json')
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
