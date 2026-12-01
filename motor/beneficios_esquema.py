"""Nombres estables para columnas mensuales y orden basado en agosto de 2026."""
from collections import OrderedDict
from datetime import datetime
import json
from pathlib import Path
import re

EXCLUDED_COLUMNS = frozenset({
    'query_id_cliente', 'query_num_tramite', 'id_persona_repetida_2',
    # Bloque auxiliar de Excel de febrero-abril, retirado el 01-12-2026.
    'valida_semo', 'potenciales_salida', 'info_adicional_bac', 'info_adicional_cev',
    'seraps_cev', 'seraps_bac', 'columna_sin_encabezado_87', 'envio',
    'potenciales_12_2025', 'potenciales_01_2026', 'potencial_periodo',
    'potencial_historico_completo', 'potencial_historico',
    'periodo_potencial_historico', 'potencial_historico_cev',
})

ALIASES_ESTABLES = {
    'cod_51_bac': 'cod51_bac', 'cod_51_cev': 'cod51_cev',
    'obs_bac_anterior': 'obs_anterior_bac', 'obs_cev_anterior': 'obs_anterior_cev',
    'fecha_ejecutoriado': 'fecha_de_ejecutoriado',
    'fec_nacimiento_repetida_2': 'fec_nacimiento_2',
    'fec_afiliacion_sistema_repetida_2': 'fec_afiliacion_sist_2',
    'fecha_nac_rebaja_trabajo_pesado': 'fecha_nac_rebaja_trabajo_pesado_bac',
    'fecha_nac_rebaja_trabajo_pesado_repetida_2': 'fecha_nac_rebaja_trabajo_pesado_cev',
    'edad_al_01_01_2026_con_trabajo_pesado_stock': 'edad_al_01_01_2026_con_trabajo_pesado_stock_bac',
    'edad_al_01_01_2026_con_trabajo_pesado_stock_repetida_2': 'edad_al_01_01_2026_con_trabajo_pesado_stock_cev',
    'edad_a_la_edad_de_pension_trabajo_pesado_flujo': 'edad_a_la_edad_de_pension_trabajo_pesado_flujo_bac',
    'edad_a_la_edad_de_pension_trabajo_pesado_flujo_repetida_2': 'edad_a_la_edad_de_pension_trabajo_pesado_flujo_cev',
}


def canonical_column(column):
    if column in ALIASES_ESTABLES:
        return ALIASES_ESTABLES[column]
    match = re.fullmatch(r'(taps_prel_(?:bac|cev)|no_concesion_(?:bac|cev)|cod51_(?:bac|cev))_(?:\d{2}_\d{4}|\d{2}_\d{2}_\d{4}|\d{4}_\d{2})', column)
    if match:
        return match[1]
    if re.fullmatch(r'potencial_\d{2}_\d{4}_sonda', column):
        return 'potencial_sonda'
    if re.fullmatch(r'potencial_\d{2}_\d{4}', column):
        return 'potencial_periodo'
    if re.fullmatch(r'potenciales_salida_\d{2}_\d{4}', column):
        return 'potenciales_salida'
    info = heavy_cutoff(column)
    if info:
        benefit, cutoff = info
        if cutoff == '2025-07-31':
            return f'edad_al_31_07_2025_con_trabajo_pesado_{benefit}'
        return f'edad_al_corte_con_trabajo_pesado_{benefit}'
    return column


def heavy_cutoff(column):
    match = re.fullmatch(r'edad_al_(\d{2}_\d{2}_\d{4})_con_trabajo_pesado(?:_(bac|cev|repetida_2))?', column)
    if not match:
        return None
    # En los Excel antiguos estos campos están en los bloques rotulados
    # TP_2_BAC/TP_4_BAC y TP_2_CEV/TP_4_CEV. No son dos edades del mismo bloque.
    benefit = 'cev' if match[2] in {'cev', 'repetida_2'} else 'bac'
    cutoff = datetime.strptime(match[1], '%d_%m_%Y').strftime('%Y-%m-%d')
    return benefit, cutoff


def source_groups(columns):
    groups = OrderedDict()
    for column in columns:
        target = canonical_column(column)
        if column in EXCLUDED_COLUMNS or target in EXCLUDED_COLUMNS:
            continue
        groups.setdefault(target, []).append(column)
    return groups


def ordered_columns(columns, kind):
    columns = [c for c in columns if c not in EXCLUDED_COLUMNS and canonical_column(c) not in EXCLUDED_COLUMNS]
    path = Path(__file__).with_name('beneficios_orden_agosto.json')
    preferred = json.loads(path.read_text(encoding='utf-8'))[kind] if path.exists() else []
    return list(dict.fromkeys([c for c in ['periodo', *preferred] if c in columns] + list(columns)))


def normalize_frame(frame, kind):
    """Coalesce sólo cuando cada fila tiene como máximo un valor distinto."""
    import pandas as pd
    result = {}

    def merge(target, value):
        if target not in result:
            result[target] = value.copy()
            return
        previous = result[target]
        conflict = previous.notna() & value.notna() & previous.ne(value).fillna(False)
        if conflict.any():
            raise ValueError(f'Valores distintos al consolidar {target}: {int(conflict.sum())} filas; no se descartan datos')
        result[target] = previous.where(previous.notna(), value)

    for column in frame.columns:
        target = canonical_column(column)
        if column in EXCLUDED_COLUMNS or target in EXCLUDED_COLUMNS:
            continue
        value = frame[column]
        merge(target, value)
        info = heavy_cutoff(column)
        if info and info[1] != '2025-07-31':
            benefit, cutoff = info
            merge(f'fecha_corte_edad_trabajo_pesado_{benefit}', pd.Series(cutoff, index=frame.index).where(value.notna(), None))
    normalized = pd.DataFrame(result, index=frame.index)
    normalized = normalized[ordered_columns(list(normalized), kind)]
    normalized.attrs = dict(frame.attrs)
    return normalized
