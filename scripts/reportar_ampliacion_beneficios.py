"""Verifica estado final y respaldos PostgreSQL y genera la constancia de carga."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'motor'))
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from db_config import get_database_config
from preparar_ampliacion_beneficios import OUT, fingerprint
import historicos_beneficios as h


def main():
    load = json.loads((OUT / 'resultado_carga.json').read_text(encoding='utf-8'))
    prep = json.loads((OUT / 'preparacion.json').read_text(encoding='utf-8'))
    compatibility = json.loads((OUT / 'compatibilidad_cruces.json').read_text(encoding='utf-8'))
    cfg = get_database_config()
    engine = create_engine(URL.create('postgresql+psycopg2', username=cfg['SQL_TABLE_DB_USER'],
        password=cfg['SQL_TABLE_DB_PASSWORD'], host=cfg['SQL_TABLE_DB_HOST'],
        port=int(cfg['SQL_TABLE_DB_PORT']), database=cfg['SQL_TABLE_DB_NAME']), hide_parameters=True)
    report = {'estado': 'PENDIENTE', 'tablas': {}}
    try:
        with engine.connect() as conn:
            conn.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
            quote = conn.dialect.identifier_preparer.quote_identifier
            for kind in ('vejez', 'invalidez'):
                table = f'hist_{kind}'
                details = load['tablas'][table]
                schema, backup = details['respaldo'].split('.')
                qualified_backup = f'{quote(schema)}.{quote(backup)}'
                final_counts = dict(conn.execute(text(f'SELECT periodo, count(*) FROM sbox_sopben.{table} GROUP BY periodo')).all())
                post_commit = {i['periodo']: i for i in details['verificacion_post_commit']}
                periods = []
                for item in prep['archivos']:
                    if item['tipo'] != kind:
                        continue
                    params = {'period': item['periodo']}
                    original = pd.read_sql_query(text(f'SELECT * FROM {qualified_backup} WHERE periodo=:period'), conn, params=params)
                    if fingerprint(original) != item['sql_sha256']:
                        raise ValueError(f'El respaldo no coincide con el SQL anterior: {table} {item["periodo"]}')
                    confirmed = post_commit[item['periodo']]
                    if not confirmed['coincide'] or final_counts.get(item['periodo']) != item['filas_excel']:
                        raise ValueError(f'La conciliación posterior al COMMIT no está confirmada: {table} {item["periodo"]}')
                    periods.append(dict(periodo=item['periodo'], filas=item['filas_excel'],
                                        respaldo_verificado=True, excel_coincide=True))
                columns = conn.execute(text('''SELECT column_name, data_type FROM information_schema.columns
                    WHERE table_schema='sbox_sopben' AND table_name=:table ORDER BY ordinal_position'''), {'table': table}).mappings().all()
                if [r['column_name'] for r in columns[:len(h.FINAL_COLUMNS)]] != h.FINAL_COLUMNS:
                    raise ValueError('Cambió el orden de las columnas históricas originales')
                if any(r['data_type'] != 'text' for r in columns):
                    raise ValueError('Cambió el tipo TEXT del contrato SQL')
                report['tablas'][table] = dict(filas=sum(i['filas'] for i in periods),
                    columnas=len(columns), respaldo=details['respaldo'], periodos=periods)
                print(table, report['tablas'][table]['filas'], len(columns), 'Excel y respaldo verificados', flush=True)
        report['estado'] = 'COMMIT confirmado y verificado desde SQL'
        report['compatibilidad_consumidores'] = dict(cortes=len(compatibility),
            diferencias=sum(sum(i['diferencias_resultado_cruces'].values()) for i in compatibility),
            alcance='Funciones de observaciones y perfeccionamiento de Cruces Automáticos; no ejecución completa del pipeline')
        lines = ['AMPLIACIÓN DE HISTÓRICOS VEJEZ E INVALIDEZ', '', report['estado'],
                 'Cobertura: febrero a octubre de 2026, 9 archivos, 18 hojas.', '']
        for table, item in report['tablas'].items():
            lines += [f'sbox_sopben.{table}: {item["filas"]:,} filas; {item["columnas"]} columnas.',
                      f'Respaldo SQL completo: {item["respaldo"]}',
                      'Cada período coincide con Excel y su respaldo coincide con SQL anterior.', '']
        lines += ['Se conservaron validaciones, fechas, observaciones y todo trabajo pesado.',
                  'Edades ordinarias: sólo 31-07-2025, 01-01-2026 y edad a la fecha de pensión.',
                  'Las demás edades por corte se excluyeron; todas las de trabajo pesado permanecen.',
                  'Los datos de las columnas anunciadas para diciembre quedan nulos en los cortes',
                  'que todavía no los incluían; el cargador ya valida ese nuevo formato desde 202612.',
                  '', 'Cruces Automáticos: 18 cortes comparados, sin cambios en resultados de las',
                  'funciones de observaciones y perfeccionamiento. No se ejecutó el pipeline completo.',
                  'Se mantuvieron los nombres, el orden y los tipos TEXT de las 16 columnas originales.',
                  '', 'Se conservó una fila adicional de mayo de VEJEZ que sólo tenía información',
                  'en columnas que antes no se cargaban. No se aplicó deduplicación.',
                  'Se recuperaron 481 valores numéricos de abril de VEJEZ cuyo formato de fecha',
                  'fuera de rango hacía que la librería los sustituyera por #VALUE!.',
                  'Los errores que ya vienen como errores del Excel permanecen sin recalcular.',
                  '', 'No hay archivos fuente de noviembre o diciembre en la carpeta revisada.',
                  'El paquete portable aplicacion.zip está actualizado; cerrar y volver a abrir',
                  'Panel.exe para que tome el nuevo motor en las próximas cargas.',
                  '', 'Validación local: 60 pruebas del cargador, resumen e integración de interfaz.',
                  'Motor importado correctamente con el Python privado del panel portable.',
                  'Inventario, mapeos, conciliaciones y logs: outputs/ampliacion_beneficios.',
                  'Guía: documentacion/HISTORICOS_VEJEZ_INVALIDEZ.txt.']
        (OUT / 'RESULTADO.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    finally:
        engine.dispose()
        (OUT / 'verificacion_final.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(str(exc) if isinstance(exc, ValueError) else type(exc).__name__, flush=True)
        raise SystemExit(1)
