import sys as _sys_rutas
from pathlib import Path as _Path_rutas
_raiz_rutas = _Path_rutas(__file__).resolve().parents[1]
_sys_rutas.path.insert(0, str(_raiz_rutas))
_sys_rutas.path.insert(0, str(_raiz_rutas / 'motor'))
from rutas_proyecto import notebook_path
"""Análisis agregado de claves de evento; no publica ni modifica históricos."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pandas as pd
import historicos_pafe as h

OUT = Path(__file__).resolve().parents[1]/'outputs/historicos_pafe'
result = {}
for kind in ['pafe','modpafe']:
    frame,schema,_,_ = h.load_current(OUT/kind)
    m = schema['mapeo_txt']
    fields = ['run','dv','periodo','causal','vigencia']
    if kind=='modpafe':
        fields += ['tipo_info','recalculo','vigencia_anual','inicio_financiamiento','saldo_insuficiente','termino_pension','cambio_entidad','reevaluacion']
    d = frame[[m[f] for f in fields]].copy()
    d.columns = fields
    for col in d:
        d[col] = d[col].fillna('<NULL>').str.strip().map(lambda v:str(int(v)) if v.isascii() and v.isdigit() else v)
    keys = [['run','dv'],['run','dv','periodo'],['run','dv','periodo','causal'],['run','dv','periodo','causal','vigencia']]
    if kind=='modpafe':
        keys += [keys[-1]+['tipo_info','recalculo'],fields]
    tests = []
    for key in keys:
        groups = d.groupby(key,dropna=False).size()
        tests.append({'campos':key,'claves_distintas':len(groups),'filas_en_claves_repetidas':int(groups[groups>1].sum()),'grupos_repetidos':int((groups>1).sum())})
    person = d.groupby(['run','dv'],dropna=False)
    result[kind] = {'filas':len(frame),'personas':len(person),'personas_multiples_periodos':int((person.periodo.nunique()>1).sum()),
                    'personas_multiples_causales':int((person.causal.nunique()>1).sum()),
                    'personas_con_multiples_registros':int((person.size()>1).sum()),'evaluacion_claves':tests,
                    'filas_en_coincidencia_tecnica':h.duplicate_report(frame,schema)[1]['filas_coincidencia_tecnica']}
    _,_,_,_,repeat = h.plan_excel_increment(kind,frame,frame.copy(),schema)
    assert repeat['incorporados']==0 and repeat['existentes']==len(frame)
    result[kind]['simulacion_recarga_mismas_filas'] = repeat
    print(kind,result[kind],flush=True)
h.write_json(OUT/'analisis_claves_eventos.json',result)
