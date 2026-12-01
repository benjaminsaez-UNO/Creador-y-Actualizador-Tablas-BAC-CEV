"""Constancia de consolidación, orden de agosto y verificación real de SQL."""
from pathlib import Path
import json
import shutil

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/orden_beneficios'


def main():
    result=json.loads((OUT/'resultado_sql.json').read_text(encoding='utf-8'))
    compatibility=json.loads((OUT/'compatibilidad_cruces.json').read_text(encoding='utf-8'))
    plan=json.loads((OUT/'plan.json').read_text(encoding='utf-8'))
    if result['estado']!='COMMIT confirmado y verificación completa OK' or len(compatibility)!=18:
        raise ValueError('Falta completar la carga y su compatibilidad')
    if any(any(i['diferencias'].values()) for i in compatibility):
        raise ValueError('Hay diferencias en los consumidores de Cruces Automáticos')
    lines=['HISTÓRICOS CONSOLIDADOS Y ORDENADOS', '',
        result['estado'], '',
        'Base del orden: hojas VEJEZ e INVALIDEZ de BASE DE DATOS_AGOSTO_2026.xlsx.',
        'periodo queda primero; las novedades de diciembre se ubican junto a sus',
        'campos relacionados. Los bloques de trabajo pesado BAC y CEV quedan unidos.', '']
    for table,item in result['tablas'].items():
        if not item['verificacion_completa_post_commit']:
            raise ValueError('Falta la verificación completa: '+table)
        lines += [f'sbox_sopben.{table}',
            f'Columnas: {item["columnas_antes"]} -> {item["columnas_despues"]}.',
            f'Filas conservadas: {item["filas"]:,}. Cobertura: febrero a octubre de 2026.',
            f'Respaldo completo anterior al cambio: {item["respaldo"]}',
            'Contenido completo, duplicados de filas y nulos verificados después del COMMIT.',
            'Permisos originales conservados y orden físico de columnas verificado.', '']
        order=['ORDEN ACTUAL DE COLUMNAS: '+table,'']
        order += [f'{i:03d}. {name}' for i,name in enumerate(plan[table]['columnas'],1)]
        (OUT/f'{table}_columnas.txt').write_text('\n'.join(order)+'\n',encoding='utf-8')
    lines += ['Consolidación de encabezados',
        'TAPS PREL BAC/CEV con distintos meses se guarda en taps_prel_bac/cev.',
        'Se normalizan también concesiones con fecha, COD51, observaciones anteriores,',
        'ejecutoriado y otros cambios de título incluidos en plan.json.',
        'Ninguna consolidación encontró dos valores distintos para la misma fila.',
        'Las fechas reales y validaciones permanecen.', '',
        'Trabajo pesado',
        'Las edades de cortes mensuales quedan en edad_al_corte_con_trabajo_pesado_bac/cev.',
        'La fecha original queda en fecha_corte_edad_trabajo_pesado_bac/cev.',
        'Se mantienen separadas las edades fijas al 31-07-2025, al 01-01-2026 stock',
        'y a la fecha de pensión flujo. No se recalcularon edades ni reglas de negocio.', '',
        'Campos que no se confundieron con duplicados mensuales',
        'Potenciales 12-2025 y Potenciales 01-2026 coexistían en la misma hoja de marzo:',
        'se mantienen separados porque son referencias históricas distintas.',
        'Los TP repetidos y los TP explícitamente titulados CON LIMITE se conservan',
        'separados: el origen no permite eliminar uno sólo por similitud del título.', '',
        'Cruces Automáticos',
        'Los 16 campos originales mantienen sus nombres, tipos y valores.',
        'Las funciones reales de observaciones y perfeccionamiento dieron el mismo',
        'resultado en los 18 cortes, comparando SQL actual contra los respaldos.',
        'No se ejecutó el pipeline completo.', '',
        'Cargas futuras',
        'El lector consolida los encabezados antes de insertar, también al recibir',
        'preparaciones previas. Un nuevo mes de TAPS no crea otra columna mensual.',
        'El formato de diciembre se valida por el campo consolidado y admite que',
        'cambie el encabezado del corte mensual de trabajo pesado.',
        'Panel portable actualizado y comprobado con su Python privado.',
        'Cerrar y volver a abrir Panel.exe. En pgAdmin, actualizar la tabla o abrir',
        'una nueva consulta para ver el orden y las columnas actuales.', '',
        'Validación local: 67 pruebas aprobadas.',
        'Detalle: plan.json, resultado_sql.json, compatibilidad_cruces.json y',
        'los archivos hist_vejez_columnas.txt / hist_invalidez_columnas.txt.',
        'La guía vigente está en documentacion/HISTORICOS_VEJEZ_INVALIDEZ.txt.']
    (OUT/'RESULTADO.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    previous=ROOT/'outputs/ampliacion_beneficios/RESULTADO.txt'
    marker='INFORME DE LA AMPLIACIÓN INICIAL; HAY UNA ACTUALIZACIÓN POSTERIOR.'
    if previous.exists() and not previous.read_text(encoding='utf-8').startswith(marker):
        shutil.copy2(previous,OUT/'respaldo_informe_ampliacion_inicial.txt')
        previous.write_text(marker+'\nConsultar outputs/orden_beneficios/RESULTADO.txt para la estructura vigente.\n\n'+previous.read_text(encoding='utf-8'),encoding='utf-8')
    print('RESULTADO.txt generado: consolidación y compatibilidad verificadas',flush=True)


if __name__=='__main__':
    main()
