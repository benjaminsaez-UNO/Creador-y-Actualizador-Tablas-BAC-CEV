"""Prepara orden de agosto y proyección SQL; audita conflictos sin escribir SQL."""
from pathlib import Path
from collections import OrderedDict
import json
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'motor'))
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from db_config import get_database_config
import historicos_beneficios as h
from beneficios_esquema import canonical_column, heavy_cutoff, source_groups, ordered_columns, normalize_frame

OUT = ROOT / 'outputs/orden_beneficios'


def make_order():
    inventory = json.loads((ROOT/'outputs/ampliacion_beneficios/inventario.json').read_text(encoding='utf-8'))
    result = {}
    for kind in ('vejez', 'invalidez'):
        august = next(i for i in inventory['fuentes'] if i['hoja'] == kind and i['periodo'] == '202608')
        mapping = h.column_mapping(august['encabezados'], kind, lambda m: None)
        order = ['periodo']
        for column, index in sorted(mapping.items(), key=lambda i: i[1]):
            order.append(canonical_column(column))
            info = heavy_cutoff(column)
            if info and info[1] != '2025-07-31':
                order.append(f'fecha_corte_edad_trabajo_pesado_{info[0]}')
        # Insertar las novedades de diciembre cerca de su antecedente, sin
        # alterar el orden relativo de las columnas presentes en agosto.
        order = list(dict.fromkeys(order))
        previous = 'id_persona'
        for header in h.DECEMBER_HEADERS[kind]:
            if not h.included_header(header):
                continue
            column = canonical_column(h.sql_column(header, kind))
            if column not in order:
                order.insert(order.index(previous)+1, column)
            previous = column
        order.extend(c for c in h.COLUMNS if c not in order)
        # Mantener cada bloque BAC/CEV unido, como en agosto. Las nuevas columnas
        # con beneficio explícito no deben quedar intercaladas en el otro bloque.
        def belongs(column, benefit):
            return (column.startswith((f'tp_2_{benefit}', f'tp_4_{benefit}'))
                    or column in {f'total_tp_{benefit}', f'origen_clasificacion_{benefit}'}
                    or ('trabajo_pesado' in column and column.endswith('_'+benefit)))
        start = next(i for i,c in enumerate(order) if belongs(c, 'bac'))
        normal = [c for c in order if not belongs(c, 'bac') and not belongs(c, 'cev')]
        blocks = []
        for b in ('bac', 'cev'):
            desired = [f'tp_2_{b}', f'tp_4_{b}', f'tp_2_{b}_repetida_2', f'tp_4_{b}_repetida_2',
                f'tp_2_{b}_con_limite', f'tp_4_{b}_con_limite', f'total_tp_{b}',
                f'fecha_nac_rebaja_trabajo_pesado_{b}', f'edad_al_31_07_2025_con_trabajo_pesado_{b}',
                f'edad_al_corte_con_trabajo_pesado_{b}', f'fecha_corte_edad_trabajo_pesado_{b}',
                f'edad_al_01_01_2026_con_trabajo_pesado_stock_{b}', f'edad_a_la_edad_de_pension_trabajo_pesado_flujo_{b}',
                f'tipo_stock_flujo_{b}_con_trabajo_pesado', f'mes_de_envio_{b}_con_trabajo_pesado',
                f'grupo_{b}_con_trabajo_pesado', f'obs_{b}_con_trabajo_pesado',
                f'cambio_clasificacion_{b}_por_trabajo_pesado', f'origen_clasificacion_{b}']
            blocks.extend(c for c in desired if c in order)
            blocks.extend(c for c in order if belongs(c,b) and c not in blocks)
        order = normal[:start] + blocks + normal[start:]
        result[kind] = order
    (ROOT/'motor/beneficios_orden_agosto.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def make_projection(columns, kind, quote):
    groups = source_groups(columns)
    expressions = {target: ('COALESCE('+', '.join(quote(c) for c in sources)+')' if len(sources)>1 else quote(sources[0])) for target, sources in groups.items()}
    cutoffs = OrderedDict()
    for source in columns:
        info = heavy_cutoff(source)
        if info and info[1] != '2025-07-31':
            target = f'fecha_corte_edad_trabajo_pesado_{info[0]}'
            cutoffs.setdefault(target, []).append((source, info[1]))
    for target, sources in cutoffs.items():
        pieces = [f"CASE WHEN {quote(source)} IS NOT NULL THEN '{cutoff}'::text END" for source, cutoff in sources]
        expressions[target] = 'COALESCE('+', '.join(pieces)+')' if len(pieces)>1 else pieces[0]
    order = ordered_columns(list(expressions), kind)
    return groups, cutoffs, order, ',\n'.join(f'{expressions[c]} AS {quote(c)}' for c in order)


def conflict_expressions(groups, cutoffs, quote):
    tests = {}
    for target, sources in groups.items():
        if len(sources)>1:
            coalesce = 'COALESCE('+', '.join(quote(c) for c in sources)+')'
            tests[target] = ' OR '.join(f'({quote(c)} IS NOT NULL AND {quote(c)} IS DISTINCT FROM {coalesce})' for c in sources)
    for target, sources in cutoffs.items():
        clauses = [f'({quote(a)} IS NOT NULL AND {quote(b)} IS NOT NULL)' for i,(a,da) in enumerate(sources) for b,db in sources[i+1:] if da!=db]
        if clauses:
            tests[target] = ' OR '.join(clauses)
    return tests


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    make_order()
    snapshot = json.loads((OUT/'estructura_previa.json').read_text(encoding='utf-8'))
    cfg = get_database_config()
    engine = create_engine(URL.create('postgresql+psycopg2', username=cfg['SQL_TABLE_DB_USER'], password=cfg['SQL_TABLE_DB_PASSWORD'], host=cfg['SQL_TABLE_DB_HOST'], port=int(cfg['SQL_TABLE_DB_PORT']), database=cfg['SQL_TABLE_DB_NAME']), hide_parameters=True, connect_args={'connect_timeout': 15})
    result = {}
    try:
        with engine.connect() as conn:
            conn.execute(text('SET TRANSACTION READ ONLY'))
            quote = conn.dialect.identifier_preparer.quote_identifier
            for kind in ('vejez', 'invalidez'):
                table = 'hist_'+kind
                columns = [c['attname'] for c in snapshot[table]['columnas']]
                groups, cutoffs, order, projection = make_projection(columns, kind, quote)
                tests = conflict_expressions(groups, cutoffs, quote)
                counts = conn.execute(text('SELECT '+', '.join(f'count(*) FILTER (WHERE {predicate}) AS {quote(name)}' for name,predicate in tests.items())+f' FROM sbox_sopben.{table}')).mappings().one()
                if any(counts.values()):
                    raise ValueError(f'Conflictos de consolidación en {table}: '+repr({k:v for k,v in counts.items() if v}))
                (OUT/f'{table}_proyeccion.sql').write_text(projection, encoding='utf-8')
                frames = []
                for path in sorted((ROOT/'outputs/ampliacion_beneficios').glob(kind+'_*.parquet')):
                    frame = normalize_frame(pd.read_parquet(path), kind).reindex(columns=order)
                    frame.to_parquet(OUT/path.name, index=False)
                    frames.append({'periodo': path.stem.split('_')[1], 'filas': len(frame)})
                result[table] = dict(columnas_antes=len(columns), columnas_despues=len(order),
                    columnas=order, consolidaciones={k:v for k,v in groups.items() if len(v)>1 or v[0]!=k},
                    cortes={k:v for k,v in cutoffs.items()}, conflictos=dict(counts), periodos=frames)
                print(table, len(columns), '->', len(order), 'sin conflictos', flush=True)
        (OUT/'plan.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
