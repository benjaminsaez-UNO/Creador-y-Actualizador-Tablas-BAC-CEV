import sys as _sys_rutas
from pathlib import Path as _Path_rutas
_raiz_rutas = _Path_rutas(__file__).resolve().parents[1]
_sys_rutas.path.insert(0, str(_raiz_rutas))
_sys_rutas.path.insert(0, str(_raiz_rutas / 'motor'))
from rutas_proyecto import notebook_path
"""Verifica las tablas publicadas y documenta evidencia agregada del proyecto."""
from pathlib import Path
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pandas as pd
import nbformat
import historicos_pafe as h

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'outputs/historicos_pafe'
results = {}
for kind in ['pafe','modpafe']:
    folder = OUT/kind
    frame,schema,manifest,state = h.load_current(folder)
    profile = h.read_json(OUT/'inspeccion'/f'{kind}_perfil.json')
    assert len(frame)==profile['filas']
    assert len(schema['columnas_originales'])==len(profile['columnas'])
    assert len(set(schema['columnas_originales']))==len(profile['columnas'])
    assert h.sha256(Path(schema['archivo']))==schema['sha256']
    issues = h.source_validation(frame,schema)
    duplicates,dupstats = h.duplicate_report(frame,schema)
    version = folder/state['version']
    base_report = h.read_json(version/'reporte.json')
    base_report['validacion_ampliada'] = {
        'anomalias':len(issues),'filas_con_observaciones':int(issues.fila_excel.nunique()),
        'filas_sin_observaciones':len(frame)-int(issues.fila_excel.nunique()),
        'criterio':'Validaciones informativas: se conservan todas las filas Excel y fórmulas.'}
    catalog = h.read_json(version/'catalogo_origen.json') if kind=='pafe' else None
    extra = {'validaciones_excel':issues,'duplicados':duplicates,'mapeo_columnas':pd.DataFrame(schema['columnas'])}
    if catalog is not None:
        catalog,groups,similarity = h.origin_analysis(frame,catalog)
        extra.update(origen_agrupaciones=groups,origen_similitud=similarity)
    with h.output_lock(folder):
        state = h.persist(folder,kind,frame,schema,manifest,base_report,catalog,extra)
    results[kind] = {'filas':len(frame),'columnas_fuente':len(schema['columnas_originales']),
                     'tabla':str(folder/state['version']/state['tabla']),
                     'version':state['version'],'sha256_excel':schema['sha256'],
                     'sha256_tabla':state['sha256_tabla'],
                     'formulas_conservadas':len(schema['formulas']),
                     'validacion':base_report['validacion_ampliada'],'duplicados':dupstats}

profile = h.read_json(OUT/'inspeccion/pafe_perfil.json')
counts = {r['valor']:r['frecuencia'] for r in profile['origen']}
groups = [
    ('FLUJO',['FLUJO','Flujo'],'Alta confianza textual: sólo cambia el caso'),
    ('CONTROL INTEGRIDAD',['Control integridad','Control Integridad','CONTROL INTEGRIDAD'],'Alta confianza textual: sólo cambia el caso'),
    ('CONTROL DE INTEGRIDAD (propuesta semántica)',
     ['CONTROL DE INTEGRIDAD','Control integridad','Control Integridad','CONTROL INTEGRIDAD','Control integritad'],
     'Pendiente: preposición DE y posible errata; confirmar significado con responsable'),
    ('CÓDIGO 51 (propuesta de abreviación)',['CÓDIGO 51','CÓD 51'],
     'Pendiente: abreviación probable; no combinar con Consulta cod 51 o respuestas 51'),
]
semantic = [{'grupo_propuesto':g,'valores':json.dumps(v,ensure_ascii=False),
             'frecuencia_total':sum(counts.get(x,0) for x in v),'criterio':c,'estado':'pendiente'} for g,v,c in groups]
h.csv_report(pd.DataFrame(semantic),OUT/'origen_equivalencias_propuestas.csv')
h.write_json(OUT/'origen_equivalencias_propuestas.json',semantic)
provenance = {
    'fecha_utc':h.stamp(),
    'motivo':'Los archivos locales se pudieron inspeccionar al cerrarlos; volvieron a bloquearse antes de ejecutar Jupyter. Se descargaron copias de lectura de los mismos elementos de SharePoint.',
    'fuentes':[
        {'tipo':k,'copia':str(OUT/'fuentes_lectura'/h.SPECS[k]['filename']),
         'url':'https://unoafp.sharepoint.com/sites/REPOBENEFICIOS/Documentos compartidos/Archivos históricos/APS/'+h.SPECS[k]['filename'],
         'sha256':results[k]['sha256_excel']} for k in results],
    'notebooks':{k:{'celdas_codigo_ejecutadas':sum(c.cell_type=='code' and c.execution_count is not None for c in nbformat.read(notebook_path(f'historico_{k}.ipynb'),as_version=4).cells),
                     'errores':sum(o.output_type=='error' for c in nbformat.read(notebook_path(f'historico_{k}.ipynb'),as_version=4).cells for o in c.get('outputs',[]))} for k in results},
    'resultados':results,
    'txt_reales':'No se encontraron muestras PAFE/MODPAFE con nombres técnicos en las carpetas configuradas ni en la raíz del proyecto. Pruebas con fixtures sintéticos.',
    'escala_excel':'Pendiente de confirmar: se propuso factor 0.01; no se aplicó a originales ni auxiliares normalizados.'}
h.write_json(OUT/'verificacion_entrega.json',provenance)

lines = ['# Análisis de ORIGEN PAFE','',
         f'Fuente: hoja `PAFE actualizado`; {sum(counts.values()):,} registros. Se identificaron {len(counts)-1} textos distintos y {counts.get(None,0):,} nulos.',
         '', '## Valores originales y frecuencias','', '| Original exacto (JSON) | Registros |','|---|---:|']
for item in profile['origen']:
    lines.append(f'| `{json.dumps(item["valor"],ensure_ascii=False)}` | {item["frecuencia"]} |')
lines += ['','## Agrupaciones propuestas','', '| Grupo | Registros involucrados | Criterio |','|---|---:|---|']
for r in semantic:
    lines.append(f'| {r["grupo_propuesto"]} | {r["frecuencia_total"]} | {r["criterio"]} |')
lines += ['',
    'Las propuestas semánticas se superponen con las agrupaciones textuales: sus frecuencias no se suman entre sí.',
    'El catálogo administrable propone el representante más frecuente dentro de cada grupo textual. Todas sus decisiones iniciales están pendientes y ninguna sustituye ORIGEN.',
    '', '## Estrategia de homologación y límites','',
    '1. Comparar mediante normalización de espacios, caso, tildes y puntuación. Conservar el original exacto como clave, incluido null. Esta operación crea candidatos, no equivalencias aprobadas.',
    '2. Revisar las agrupaciones textuales y aprobar las correspondencias exactas verificadas. El representante propuesto proviene de los datos reales.',
    '3. Usar similitud textual sólo para revisar candidatos en `origen_similitud.csv`; las abreviaciones y erratas requieren evidencia o confirmación.',
    '4. Mantener por separado los calificadores EDAD, INVA, NUEVOS, NUEVOS_1, NUEVOS_2, períodos y nombres de procesos. No hay evidencia para declararlos un mismo origen.',
    '5. No unir automáticamente FLUJO con FLUJO/MES ANTERIOR, FLUJO/PENDIENTE PROCESOS ANTERIORES o correcciones: pueden representar etapas o tratamientos diferentes.',
    '6. No unir CÓDIGO 51 con Consulta cod 51, Agregado Resp51 y Agregados Resp51 sin aclarar si describen solicitud, respuesta o incorporación. Tampoco asumir que CORREO, CORREO CAMI y CORREO ET OMAR sean el mismo origen.',
    '7. Revisar manualmente agregados de PINV, oficios, correcciones, procesos anteriores y etiquetas muy poco frecuentes. Conservar números de oficio y referencias que distinguen procedencias.',
    '', '## Mantenimiento auditable','',
    'Editar `pafe/catalogo_origen.json`: conservar ORIGEN_ORIGINAL y completar ORIGEN_HOMOLOGADO, ESTADO_REVISION, CRITERIO_HOMOLOGACION y OBSERVACIONES. Sólo aprobado se aplica. El JSON distingue null, cadena vacía y texto literal. Los CSV son vistas complementarias y no la fuente editable.',
    'Ejecutar nuevamente historico_pafe.ipynb con modo auto o actualizar. Se usa el Parquet actual y se publica otra versión, sin releer Excel. Cambiar a rechazado o pendiente retira la homologación auxiliar en la siguiente ejecución.',
    'Documentar responsable, fecha y evidencia en OBSERVACIONES. Las versiones conservan copia del catálogo aplicado y permiten reconstruir la decisión; el valor original jamás se cambia.',
    '', '## Ausencia de información','',
    f'Hay {counts.get(None,0):,} valores nulos. No se convierten a una categoría de negocio. Se distinguen de cadenas vacías o marcadores como N/A, si aparecen en cargas futuras. Ningún TXT informa ORIGEN: sus nuevas filas llevan ORIGEN nulo y estado pendiente.',
]
(OUT/'ANALISIS_ORIGEN.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
print(json.dumps(results,ensure_ascii=True,indent=2))
