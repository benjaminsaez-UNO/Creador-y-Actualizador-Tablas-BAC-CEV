"""Motor local auditable de PAFE/MODPAFE. No modifica las fuentes ni usa SQL.

Los notebooks son puntos de entrada independientes a este módulo compartido.
Las columnas fuente se conservan como texto nullable; las conversiones tipadas
son auxiliares. CURRENT.json publica atómicamente una versión completa.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, date, timezone
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from pathlib import Path
import hashlib
import json
import os
import re
import unicodedata
import uuid

import openpyxl
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq


PAFE_FIELDS = [
    ('periodo',6), ('rut_afp',8), ('dv_afp',1), ('run',8), ('dv',1),
    ('paterno',20), ('materno',20), ('nombres',30), ('nacimiento',8),
    ('sexo',1), ('solicitud',8), ('tipo_afiliado',1), ('saldo_agotado',1),
    ('pafe',6), ('signo',1), ('meses',3), ('anios',5), ('rebaja',3),
    ('causal',1), ('vigencia',8), ('origen_pafe',1),
]
MODPAFE_FIELDS = [
    ('periodo',6), ('rut_afp',8), ('dv_afp',1), ('run',8), ('dv',1),
    ('paterno',20), ('materno',20), ('nombres',30), ('tipo_afiliado',1),
    ('tipo_info',2), ('pafe',6), ('signo',1), ('vigencia',8), ('anualidad',6),
    ('vigencia_anual',8), ('inicio_financiamiento',8), ('saldo_insuficiente',8),
    ('termino_pension',8), ('cambio_entidad',8), ('rut_entidad',8),
    ('dv_entidad',1), ('tipo_entidad',2), ('saldo_agotado',1), ('recalculo',1),
    ('reevaluacion',8), ('causal',1),
]
PAFE_HEADERS = [
    'Periodo','RUT AFP','DV AFP','RUN','DV','Apellido Paterno','Apellido Materno',
    'Nombre','Fecha de nacimiento','Sexo','Fecha de solicitud de pensión',
    'Tipo de afiliado','Indicador de saldo agotado al 01.07.2008','PAFE en UF',
    'Signo PAFE','Número de meses cotizados en el Sistema de AFP',
    'Años cotizados en el antiguo sistema',
    'Número de meses de rebaja de edad legal por trabajo pesado',
    'Indicador Causal de PAFE','Fecha de inicio vigencia de PAFE',
    'Indicador origen de la PAFE',
]
MODPAFE_HEADERS = [
    'Periodo','Rut','Dv','Rut Benef','Dv','Pater','Mater','Nombre','Tip Afil',
    'Tip Infor','Monto pafe','Signo','Fec Vige Pafe','Monto Anuali',
    'Fec Vigen Anual','Fec Ini Finan Sal','Fec Sal Insu','Fec Term Pens',
    'Fec Cam Ent','Rut Ent','Dv','Tip Ent','Ind Sal Agot',
    'Ind Cau Recal Pafe','Fec Reeva Inval','Ind Caus Pafe',
]
SPECS = {
    'pafe': {'fields':PAFE_FIELDS,'width':141,'sheet':'PAFE actualizado',
             'headers':PAFE_HEADERS,'start':3,'filename':'Histórico PAFE.xlsx'},
    'modpafe': {'fields':MODPAFE_FIELDS,'width':180,'sheet':'HISTÓRICO ACTUALIZADO',
                'headers':MODPAFE_HEADERS,'start':3,'filename':'Histórico MODPAFE.xlsx'},
}
DATE_FIELDS = {'nacimiento','solicitud','vigencia','vigencia_anual',
               'inicio_financiamiento','saldo_insuficiente','termino_pension',
               'cambio_entidad','reevaluacion'}
DECIMAL_FIELDS = {'pafe','anios','anualidad'}
TEXT_FIELDS = {'paterno','materno','nombres'}
AUDIT = ['__archivo','__sha256','__fila','__tipo_fuente','__registro_txt','__carga_utc']


def stamp():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding='utf-8')


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def normalized(value):
    if value is None or pd.isna(value):
        return ''
    text = ''.join(c for c in unicodedata.normalize('NFKD', str(value).upper()) if not unicodedata.combining(c))
    return ' '.join(re.sub(r'[^\w\s]', ' ', text).split())


def unique_headers(headers):
    """Nunca descarta una columna, ni colisiona con un sufijo ya existente."""
    used = set()
    result = []
    for position, original in enumerate(headers, 1):
        base = str(original) if original is not None else f'SIN_ENCABEZADO_{position:02d}'
        name = base
        suffix = 2
        while name in used:
            name = f'{base}__{suffix}'
            suffix += 1
        used.add(name)
        result.append(name)
    return result


def mapping_for(kind, headers):
    """Mapeo por bloque técnico y posición, comprobado contra cada encabezado."""
    spec = SPECS[kind]
    start = spec['start'] - 1
    actual = headers[start:start + len(spec['headers'])]
    if actual != spec['headers']:
        differences = [{'columna':start+i+1,'esperado':e,'recibido':a}
                       for i,(e,a) in enumerate(zip(spec['headers'], actual)) if e != a]
        raise ValueError(f'{kind}: cambió el bloque técnico de Excel. No se acepta evolución silenciosa: {differences}; columnas={len(headers)}')
    if kind == 'pafe' and not all(c in headers for c in ['Q','ORIGEN']):
        raise ValueError('PAFE: faltan Q u ORIGEN; no se crearán columnas vacías para ocultarlo.')
    internal = unique_headers(headers)
    return {field:internal[start+i] for i,(field,_) in enumerate(spec['fields'])}


def inspect_inputs(kind, excel, txt_folder, selected=None):
    spec = SPECS[kind]
    excel, txt_folder = Path(excel), Path(txt_folder)
    # Una actualización no depende de que el Excel permanezca disponible.
    if selected is not None:
        files = [Path(p) for p in selected]
        missing = [str(p) for p in files if not p.is_file()]
        if missing:
            raise FileNotFoundError(f'TXT seleccionados inexistentes: {missing}')
    elif txt_folder.exists():
        pattern = r'aV_pafe\d{6}\.[^.]+$' if kind == 'pafe' else r'aIII_modpafe\d{6}\.[^.]+$'
        files = sorted(p for p in txt_folder.iterdir() if p.is_file() and re.fullmatch(pattern, p.name, re.I))
    else:
        files = []
        print(f'Sin carpeta TXT todavía: {txt_folder}. Carga inicial disponible.')
    print(f'{kind.upper()}: Excel={excel.name} (existe={excel.is_file()}); hoja={spec["sheet"]}; TXT={len(files)}')
    return files


def excel_text(cell):
    value = cell.value
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    # Respeta ceros que sí están definidos por un formato Excel explícito.
    if isinstance(value, int) and re.fullmatch(r'0+', cell.number_format or ''):
        return str(value).zfill(len(cell.number_format))
    return str(value)


def read_excel_source(kind, path):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f'No existe Excel inicial {path}. Configure ARCHIVO_HISTORICO_{kind.upper()}.')
    digest = sha256(path)
    print(f'Leyendo {path.name}, exclusivamente {SPECS[kind]["sheet"]}...', flush=True)
    book = openpyxl.load_workbook(path, read_only=True, data_only=False)
    try:
        sheet = SPECS[kind]['sheet']
        if sheet not in book.sheetnames:
            raise ValueError(f'{path.name}: falta hoja exacta {sheet!r}. Disponibles: {book.sheetnames}')
        ws = book[sheet]
        rows = ws.iter_rows()
        headers = [c.value for c in next(rows)]
        names = unique_headers(headers)
        if any(n.startswith('__') or n in ['ORIGEN_HOMOLOGADO','ORIGEN_ESTADO_REVISION','ORIGEN_DETALLE'] for n in names):
            raise ValueError('Encabezado fuente invade el espacio de columnas auxiliares.')
        mapping = mapping_for(kind, headers)
        values, formulas = [], []
        types = [Counter() for _ in names]
        for rownum, row in enumerate(rows, 2):
            values.append([excel_text(c) for c in row])
            for j,c in enumerate(row):
                types[j][c.data_type + ':' + type(c.value).__name__] += 1
                if c.data_type == 'f':
                    formulas.append({'fila':rownum,'columna':j+1,'formula':c.value})
            if (rownum-1) % 10000 == 0:
                print(f'Excel: {rownum-1:,}/{ws.max_row-1:,} filas leídas', flush=True)
        frame = pd.DataFrame(values, columns=names, dtype='string')
        frame['__archivo'] = path.name
        frame['__sha256'] = digest
        frame['__fila'] = pd.Series(range(2,len(frame)+2), dtype='string')
        frame['__tipo_fuente'] = 'EXCEL'
        frame['__registro_txt'] = pd.Series(pd.NA, index=frame.index, dtype='string')
        frame['__carga_utc'] = stamp()
        schema = {'version_esquema':1,'tipo':kind,'archivo':str(path),'sha256':digest,
                  'hoja':sheet,'encabezados_originales':headers,'columnas_originales':names,
                  'mapeo_txt':mapping,'filas_excel':len(frame),
                  'filas_completamente_vacias':int(frame[names].isna().all(axis=1).sum()),
                  'columnas':[{'posicion':i+1,'original':h,'interno':names[i],
                               'campo_txt':next((f for f,n in mapping.items() if n==names[i]),None),
                               'tipos_excel':dict(types[i]),'nulos':int(frame[names[i]].isna().sum())}
                              for i,h in enumerate(headers)],
                  'formulas':formulas}
    finally:
        book.close()
    if sha256(path) != digest:
        raise ValueError('El Excel cambió durante la lectura. Carga cancelada.')
    return frame, schema


def valid_period(value):
    return bool(re.fullmatch(r'[0-9]{6}', value) and 1 <= int(value[4:]) <= 12 and int(value[:4]) >= 1)


def valid_date(value, allow_zero=True):
    if value == '00000000':
        return allow_zero
    if not re.fullmatch(r'[0-9]{8}', value):
        return False
    try:
        datetime.strptime(value, '%Y%m%d')
        return True
    except ValueError:
        return False


def parse_record(kind, raw):
    spec = SPECS[kind]
    if len(raw) != spec['width']:
        return None, [f'longitud: {len(raw)}, esperada {spec["width"]}']
    record, offset = {}, 0
    for field,width in spec['fields']:
        record[field] = raw[offset:offset+width]
        offset += width
    return record, validate_record(kind, record)


def validate_record(kind, r):
    """Valida el esquema suministrado; sin atribuirle reglas regulatorias externas."""
    errors = []
    def require(condition, field, message):
        if not condition:
            errors.append(f'{field}: {message} (recibido={r.get(field)!r})')
    optional_mod = {'vigencia','anualidad','vigencia_anual','inicio_financiamiento',
                    'saldo_insuficiente','termino_pension','cambio_entidad',
                    'rut_entidad','dv_entidad','tipo_entidad','saldo_agotado','recalculo','reevaluacion'}
    info = r.get('tipo_info','')
    required_by_info = {'01':{'vigencia','pafe','recalculo'}, '02':{'anualidad','vigencia_anual'},
                        '03':{'inicio_financiamiento'}, '04':{'saldo_insuficiente'},
                        '05':{'termino_pension'},'06':{'cambio_entidad','rut_entidad','dv_entidad','tipo_entidad'},
                        '07':{'cambio_entidad','rut_entidad','dv_entidad','tipo_entidad'},'08':{'saldo_agotado'}}
    for field,width in SPECS[kind]['fields']:
        v = r[field]
        optional = kind == 'modpafe' and field in optional_mod and field not in required_by_info.get(info,set())
        if optional and (not v.strip() or set(v) == {'0'}):
            continue
        if field in TEXT_FIELDS:
            require(not any(ord(c)<32 or ord(c)==127 for c in v),field,'carácter de control')
        elif field in DATE_FIELDS:
            zero_allowed = field != 'nacimiento' and not (kind == 'pafe' and field == 'vigencia')
            if kind == 'modpafe' and field in required_by_info.get(info,set()):
                zero_allowed = False
            require(valid_date(v,zero_allowed),field,'fecha AAAAMMDD inválida o cero no permitido')
        elif field.startswith('dv'):
            require(bool(re.fullmatch(r'[0-9Kk]',v)),field,'DV debe ser 0-9/K/k')
        elif field == 'periodo':
            require(valid_period(v),field,'período AAAAMM inválido')
        elif field == 'signo':
            require(v in ['+','-'],field,'signo distinto de + o -')
        elif field == 'sexo':
            require(v in ['M','F'],field,'código distinto de M/F')
        else:
            require(bool(re.fullmatch(r'[0-9]{'+str(width)+'}',v)),field,'se esperan dígitos ASCII y longitud exacta')
    codes = {'tipo_afiliado':set('01234567' if kind=='pafe' else '012345678'),
             'saldo_agotado':{'1','2'},'causal':set('12345678' if kind=='pafe' else '123467')}
    if kind == 'pafe':
        codes['origen_pafe'] = {'1','2'}
    else:
        codes.update(tipo_info={f'{i:02d}' for i in range(1,10)}, tipo_entidad={'01','02'}, recalculo=set('123456'))
    for field,allowed in codes.items():
        v = r[field]
        optional = kind=='modpafe' and field in optional_mod and field not in required_by_info.get(info,set())
        if optional and (not v.strip() or set(v)=={'0'}):
            continue
        require(v in allowed,field,f'código fuera de {sorted(allowed)}')
    if kind == 'pafe':
        if r['tipo_afiliado']=='0':
            require(r['solicitud']=='00000000','solicitud','no pensionado exige ceros')
        else:
            require(valid_date(r['solicitud'],False),'solicitud','pensionado requiere fecha válida')
        if r['saldo_agotado']=='1':
            require(r['pafe']=='000000','pafe','saldo agotado=1 exige PAFE cero')
    else:
        if info != '01':
            require(not r['recalculo'].strip() or r['recalculo']=='0','recalculo','se informa solamente en tipo 01')
            require(r['causal']=='7','causal','tipo distinto de 01 requiere causal 7')
        if info=='01' and r['recalculo']=='5':
            require(valid_date(r['reevaluacion'],False),'reevaluacion','recalculo 5 exige fecha válida')
    return errors


def decimal_value(value):
    if value is None or pd.isna(value) or str(value).strip() == '':
        return None
    try:
        d = Decimal(str(value).replace(',','.'))
        if not d.is_finite() or d != d.quantize(Decimal('0.01')) or abs(d) >= Decimal('1000000000'):
            return None
        return d.quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError):
        return None


def normalized_amount(value,source,factor=None):
    """Unidades finales; tolerancia sólo para residuos numéricos Excel en centésimas."""
    if value is None or pd.isna(value) or str(value).strip()=='':
        return None
    if source!='EXCEL':
        return decimal_value(value)
    if factor is None:
        return None
    try:
        raw = Decimal(str(value).replace(',','.'))
        scale = Decimal(str(factor))
        if not raw.is_finite() or not scale.is_finite():
            return None
        if scale==Decimal('0.01'):
            integer = raw.to_integral_value()
            # Ej. 28.999999999999996 procede de almacenamiento flotante Excel.
            # No se redondean fracciones reales ni se modifica el original.
            if abs(raw-integer)<=Decimal('0.000000001'):
                raw = integer
        return decimal_value(raw*scale)
    except (InvalidOperation,ValueError):
        return None


def enrich_types(frame, schema, excel_scales=None):
    """Columnas fuente intactas; fechas cero siguen visibles en su columna original."""
    for field,column in schema['mapeo_txt'].items():
        if field in DECIMAL_FIELDS:
            frame[f'__{field}_decimal'] = frame[column].map(decimal_value)
            factor = (excel_scales or {}).get(field)
            typed = [normalized_amount(value,source,factor) for value,source in zip(frame[column],frame['__tipo_fuente'])]
            frame[f'__{field}_normalizado_decimal'] = typed
        elif field in DATE_FIELDS:
            def convert(value):
                if value is None or pd.isna(value):
                    return None
                text = str(value)
                if valid_date(text,False):
                    return datetime.strptime(text,'%Y%m%d').date()
                try:
                    return date.fromisoformat(text[:10]) if '-' in text else None
                except ValueError:
                    return None
            frame[f'__{field}_fecha'] = frame[column].map(convert)
    return frame


def technical_signature(values, mapping, excel_scales=None):
    parts = []
    for field,column in mapping.items():
        value = values[column]
        if value is None or pd.isna(value):
            parts.append(None)
        elif field in DECIMAL_FIELDS:
            source = values.get('__tipo_fuente')
            amount = normalized_amount(value,source,(excel_scales or {}).get(field)) if source else decimal_value(value)
            parts.append(str(amount) if amount is not None else f'{source or "ORIGINAL"}:NO_NORMALIZADO:{value}')
        elif field in TEXT_FIELDS:
            parts.append(str(value).rstrip(' '))  # Sólo comparación, no cambia datos.
        elif field in DATE_FIELDS:
            text = str(value)
            parts.append('00000000' if text=='0' else text.replace('-','')[:8] if '-' in text else text)
        elif str(value).isascii() and str(value).isdigit():
            parts.append(str(int(value)))  # Sólo comparación, nunca persistencia de IDs.
        else:
            parts.append(str(value))
    return hashlib.sha256(json.dumps(parts,ensure_ascii=False).encode('utf-8')).hexdigest()


def duplicate_report(frame, schema):
    """No establece clave única ni elimina eventos. Devuelve índices para revisión."""
    mapping = schema['mapeo_txt']
    signatures = [technical_signature(row,mapping,schema.get('factores_excel')) for row in frame[list(mapping.values())+['__tipo_fuente']].to_dict('records')]
    signature_series = pd.Series(signatures,index=frame.index,dtype='string')
    candidates = [mapping[f] for f in ['run','periodo','vigencia','causal'] if f in mapping]
    if 'tipo_info' in mapping:
        candidates += [mapping['tipo_info'],mapping['recalculo']]
    # Firma normalizada usada para diagnóstico, no para borrar filas.
    functional = frame[candidates].fillna('').astype('string').apply(lambda s:s.str.strip().str.lstrip('0'))
    mask = functional.duplicated(keep=False)
    exact = signature_series.duplicated(keep=False)
    report = frame.loc[mask|exact,AUDIT[:4]].copy()
    report['firma_tecnica'] = signature_series[mask|exact]
    report['coincidencia_tecnica_completa'] = exact[mask|exact].astype(str)
    report['candidato_funcional'] = mask[mask|exact].astype(str)
    return report, {'filas_coincidencia_tecnica':int(exact.sum()),
                    'filas_candidato_funcional':int(mask.sum()),
                    'regla':'Conservar todos los eventos; ninguna clave de negocio se declara única.'}


def event_fields(kind):
    """Dimensiones de evento, no una clave SQL que elimine duplicados heredados."""
    fields = ['run','dv','periodo','causal','vigencia']
    if kind=='modpafe':
        fields += ['tipo_info','recalculo','vigencia_anual','inicio_financiamiento',
                   'saldo_insuficiente','termino_pension','cambio_entidad','reevaluacion']
    return fields


def comparison_value(field,value):
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    if field.startswith('dv'):
        return text.upper()
    if field in DATE_FIELDS:
        if text in ['0','00000000']:
            return '00000000'
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:T.*| .*|)',text):
            return text[:10].replace('-','')
        return text
    if text.isascii() and text.isdigit():
        return str(int(text))
    return text


def event_key(kind,row,mapping):
    values = []
    for field in event_fields(kind):
        value = comparison_value(field,row[mapping[field]])
        # Fechas opcionales no informadas no crean un evento por cambiar cero/null.
        # Se mantiene la distinción original en los datos y el reporte de cambios.
        if kind=='modpafe' and field in DATE_FIELDS and value in [None,'','00000000']:
            value = '<FECHA_NO_INFORMADA>'
        values.append(value)
    return tuple(values)


def source_signature(row,columns):
    values = [None if pd.isna(row[c]) else str(row[c]) for c in columns]
    return hashlib.sha256(json.dumps(values,ensure_ascii=False).encode('utf-8')).hexdigest()


def plan_excel_increment(kind,base,incoming,schema):
    """Plan puro: nunca modifica la base ni el archivo Excel.

    Una misma clave con distinto contenido va a revisión. Una clave nueva con
    varias versiones de contenido también se retiene completa para revisión.
    Se conserva la multiplicidad heredada; no se añaden otra vez sus copias.
    """
    mapping,columns = schema['mapeo_txt'],schema['columnas_originales']
    indexed = defaultdict(list)
    for row in base[columns+['__tipo_fuente']].to_dict('records'):
        indexed[event_key(kind,row,mapping)].append((technical_signature(row,mapping,schema.get('factores_excel')),source_signature(row,columns),row))
    candidates = defaultdict(list)
    for index,row in enumerate(incoming[columns+['__tipo_fuente']].to_dict('records')):
        candidates[event_key(kind,row,mapping)].append((index,technical_signature(row,mapping,schema.get('factores_excel')),source_signature(row,columns),row))
    issues = source_validation(incoming,schema)
    bad_rows = set(pd.to_numeric(issues['fila_excel']).astype(int)-2)
    chosen,details = [],[]
    def report(index,status,reason,reference=None):
        row = incoming.iloc[index]
        changed = []
        if reference is not None:
            for col in columns:
                a,b = reference[col],row[col]
                if (None if pd.isna(a) else str(a)) != (None if pd.isna(b) else str(b)):
                    changed.append(col)
        details.append({'fila_excel':row['__fila'],'estado':status,'motivo':reason,
                        'campos_diferentes':json.dumps(changed,ensure_ascii=False),
                        **{f:row[mapping[f]] for f in event_fields(kind)}})
    for key,rows in candidates.items():
        previous = indexed.get(key,[])
        if previous:
            technical = {r[0] for r in previous}
            full = {r[1] for r in previous}
            for index,tech,complete,row in rows:
                if complete in full:
                    report(index,'existente','Coincide con una fila fuente ya conservada')
                elif tech in technical:
                    reference = next(r[2] for r in previous if r[0]==tech)
                    report(index,'cambio_auxiliar_pendiente','Mismo evento y datos técnicos; cambian representaciones o columnas auxiliares',reference)
                else:
                    report(index,'modificacion_pendiente','Mismo evento con datos técnicos distintos; no se sobrescribe',previous[0][2])
            continue
        # Una nueva dimensión de evento puede venir repetida idéntica en el Excel.
        if len({r[2] for r in rows})>1:
            for index,_,_,row in rows:
                report(index,'conflicto_nuevo_pendiente','Varias versiones de una clave nueva en el mismo Excel')
            continue
        index,tech,complete,row = rows[0]
        essentials = ['run','dv','periodo','causal'] + (['tipo_info'] if kind=='modpafe' else [])
        invalid_key = any(comparison_value(f,row[mapping[f]]) in [None,''] for f in essentials)
        if invalid_key or any(item[0] in bad_rows for item in rows):
            for i,_,_,_ in rows:
                report(i,'invalido_pendiente','Evento nuevo con campos esenciales ausentes o validaciones Excel pendientes')
            continue
        chosen.append(index)
        report(index,'nuevo','Nueva combinación de beneficiario, período, causal o dimensiones del evento')
        for i,_,_,_ in rows[1:]:
            report(i,'duplicado_en_excel','Copia exacta del evento nuevo ya seleccionado dentro de esta carga')
    detail = pd.DataFrame(details)
    counts = Counter(detail['estado']) if not detail.empty else Counter()
    stats = {'leidos':len(incoming),'incorporados':len(chosen),
             'existentes':counts['existente'],'duplicados_en_excel':counts['duplicado_en_excel'],
             'cambios_auxiliares':counts['cambio_auxiliar_pendiente'],
             'modificaciones_pendientes':counts['modificacion_pendiente'],
             'conflictos_nuevos':counts['conflicto_nuevo_pendiente'],
             'invalidos_pendientes':counts['invalido_pendiente'],
             'campos_evento':event_fields(kind)}
    pending_status = {'cambio_auxiliar_pendiente','modificacion_pendiente','conflicto_nuevo_pendiente','invalido_pendiente'}
    pending_indices = [int(r['fila_excel'])-2 for r in details if r['estado'] in pending_status]
    pending = incoming.iloc[pending_indices][columns+AUDIT].copy()
    return incoming.iloc[chosen].copy(),detail,pending,issues,stats


def source_validation(frame, schema):
    """Diagnóstico Excel sin rechazar ni reparar datos heredados."""
    issues = []
    for field,col in schema['mapeo_txt'].items():
        for index,value in frame[col].items():
            problem = None
            if pd.isna(value):
                continue
            v = str(value)
            if field=='periodo' and not valid_period(v):
                problem = 'período inválido'
            elif field in DATE_FIELDS and v!='0' and not valid_date(v) and not re.fullmatch(r'\d{4}-\d{2}-\d{2}.*',v):
                problem = 'fecha no interpretable como AAAAMMDD; fuente conservada'
            elif field in DECIMAL_FIELDS:
                factor = schema.get('factores_excel',{}).get(field)
                source = frame.at[index,'__tipo_fuente'] if '__tipo_fuente' in frame else 'EXCEL'
                converted = normalized_amount(v,source,factor) if factor is not None else decimal_value(v)
                if converted is None:
                    problem = 'decimal no interpretable sin pérdida'
            elif field in {'run','rut_afp','rut_entidad'} and not re.fullmatch(r'[0-9]{1,8}',v):
                problem = 'identificador no numérico de hasta 8 dígitos'
            elif field.startswith('dv') and not re.fullmatch('[0-9Kk]',v):
                problem = 'dígito verificador inválido'
            elif field=='signo' and v not in ['+','-']:
                problem = 'signo inválido'
            if problem:
                issues.append({'fila_excel':index+2,'campo':field,'columna':col,'valor':v,'problema':problem})
    kind = schema['tipo']
    mapping = schema['mapeo_txt']
    codes = {'tipo_afiliado':set('01234567' if kind=='pafe' else '012345678'),
             'saldo_agotado':{'1','2'},'causal':set('12345678' if kind=='pafe' else '123467')}
    if kind=='pafe':
        codes.update(sexo={'M','F'},origen_pafe={'1','2'})
    else:
        codes.update(tipo_info={str(i) for i in range(1,10)},tipo_entidad={'1','2','0'},recalculo=set('0123456'))
    for field,allowed in codes.items():
        col = mapping[field]
        for index,value in frame[col].items():
            if pd.isna(value) or (kind=='modpafe' and str(value).strip()==''):
                continue
            # Comparación acepta que Excel almacenó 01 como número 1, sin reemplazarlo.
            value_for_check = str(int(value)) if field in ['tipo_info','tipo_entidad'] and str(value).isdigit() else str(value)
            if value_for_check not in allowed:
                issues.append({'fila_excel':index+2,'campo':field,'columna':col,'valor':value,'problema':'código fuera del catálogo; original conservado'})
    for index,row in frame[list(mapping.values())].iterrows():
        r = {f:('' if pd.isna(row[c]) else str(row[c])) for f,c in mapping.items()}
        conditional = []
        if kind=='pafe':
            if r['tipo_afiliado']=='0' and r['solicitud'] not in ['0','00000000']:
                conditional.append(('solicitud','no pensionado con fecha distinta de cero'))
            if r['saldo_agotado']=='1' and decimal_value(r['pafe'])!=Decimal('0'):
                conditional.append(('pafe','saldo agotado=1 con PAFE distinta de cero'))
        else:
            if r['tipo_info'] not in ['1','01'] and r['recalculo'] not in ['','0']:
                conditional.append(('recalculo','causal de recálculo fuera de tipo 01'))
            if r['tipo_info'] in ['1','01'] and r['recalculo']=='5' and not valid_date(r['reevaluacion'],False):
                conditional.append(('reevaluacion','recálculo por invalidez sin fecha válida'))
        for field,problem in conditional:
            issues.append({'fila_excel':index+2,'campo':field,'columna':mapping[field],'valor':r[field],'problema':problem})
    return pd.DataFrame(issues,columns=['fila_excel','campo','columna','valor','problema'])


def origin_analysis(frame, existing=None):
    """Propuestas textuales reproducibles. Todas las equivalencias nuevas quedan pendientes."""
    counts = Counter(None if pd.isna(v) else str(v) for v in frame['ORIGEN'])
    groups = defaultdict(list)
    for value,count in counts.items():
        groups[normalized(value)].append((value,count))
    previous = {}
    for row in existing or []:
        key = row['ORIGEN_ORIGINAL']
        if key in previous:
            raise ValueError(f'Catálogo ORIGEN contiene clave repetida: {key!r}')
        if row['ESTADO_REVISION'] not in ['pendiente','aprobado','rechazado']:
            raise ValueError(f'Estado de revisión inválido: {row["ESTADO_REVISION"]}')
        if row['ESTADO_REVISION']=='aprobado' and not row.get('ORIGEN_HOMOLOGADO'):
            raise ValueError('Una equivalencia aprobada necesita categoría explícita.')
        previous[key] = row
    catalog, grouped, similarity = [], [], []
    absence = {'','SIN INFORMACION','SIN DATOS','N A','NA','NULL','NONE','NAN'}
    for norm,items in groups.items():
        representative = sorted(items,key=lambda x:(-x[1],str(x[0])))[0][0]
        if len(items)>1:
            grouped.append({'ORIGEN_NORMALIZADO':norm,'variantes':len(items),
                            'registros_afectados':sum(c for _,c in items),
                            'valores':json.dumps([v for v,_ in items],ensure_ascii=False),
                            'criterio':'Sólo diferencias textuales; revisar antes de aprobar'})
        for value,count in items:
            row = {'ORIGEN_ORIGINAL':value,'ORIGEN_NORMALIZADO':norm,
                   'ORIGEN_HOMOLOGADO':representative if norm not in absence else None,
                   'DETALLE_ORIGEN':None,
                   'FRECUENCIA':count,
                   'CRITERIO_HOMOLOGACION':'Normalización de caso, tildes, espacios y puntuación; no equivalencia semántica automática',
                   'ESTADO_REVISION':'pendiente',
                   'OBSERVACIONES':'Posible ausencia de información' if norm in absence else 'Propuesta sin aplicar'}
            if value in previous:
                for key in ['ORIGEN_HOMOLOGADO','DETALLE_ORIGEN','ESTADO_REVISION','CRITERIO_HOMOLOGACION','OBSERVACIONES']:
                    row[key] = previous[value].get(key)
            catalog.append(row)
    # Conservar decisiones para valores hoy ausentes; frecuencia actual cero.
    for value,row in previous.items():
        if value not in counts:
            catalog.append({**row,'FRECUENCIA':0})
    norms = sorted(n for n in groups if n)
    for i,left in enumerate(norms):
        for right in norms[i+1:]:
            ratio = SequenceMatcher(None,left,right).ratio()
            if ratio >= .78:
                similarity.append({'valor_normalizado_a':left,'valor_normalizado_b':right,
                                   'similitud':round(ratio,4),
                                   'registros_a':sum(c for _,c in groups[left]),
                                   'registros_b':sum(c for _,c in groups[right]),
                                   'estado':'pendiente; similitud no autoriza sustitución'})
    return catalog, pd.DataFrame(grouped), pd.DataFrame(similarity)


def apply_origins(frame, catalog):
    approved = {r['ORIGEN_ORIGINAL']:r['ORIGEN_HOMOLOGADO'] for r in catalog if r['ESTADO_REVISION']=='aprobado'}
    states = {r['ORIGEN_ORIGINAL']:r['ESTADO_REVISION'] for r in catalog}
    keys = frame['ORIGEN'].map(lambda v:None if pd.isna(v) else str(v))
    frame['ORIGEN_HOMOLOGADO'] = pd.Series([approved.get(v) for v in keys],index=frame.index,dtype='string')
    frame['ORIGEN_ESTADO_REVISION'] = pd.Series([states.get(v,'pendiente') for v in keys],index=frame.index,dtype='string')
    details = {r['ORIGEN_ORIGINAL']:r.get('DETALLE_ORIGEN') for r in catalog if r['ESTADO_REVISION']=='aprobado'}
    frame['ORIGEN_DETALLE'] = pd.Series([details.get(v) for v in keys],index=frame.index,dtype='string')
    return frame


def csv_report(frame, path):
    frame.to_csv(path,index=False,encoding='utf-8-sig')


@contextmanager
def output_lock(folder):
    folder = Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    lock = folder / '.carga.lock'
    try:
        fd = os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY)
    except FileExistsError as exc:
        raise RuntimeError(f'Otra carga está activa o dejó un bloqueo: {lock}. Verificar el proceso antes de retirar ese archivo.') from exc
    try:
        os.write(fd,f'pid={os.getpid()} utc={stamp()}'.encode())
        os.close(fd)
        yield
    finally:
        lock.unlink(missing_ok=True)


def load_current(folder):
    folder = Path(folder)
    pointer = folder / 'CURRENT.json'
    if not pointer.exists():
        return None
    state = read_json(pointer)
    version = (folder / state['version']).resolve()
    if not version.is_relative_to((folder/'versiones').resolve()):
        raise ValueError('CURRENT.json referencia una ruta fuera de versiones.')
    table = version / state['tabla']
    if sha256(table) != state['sha256_tabla']:
        raise ValueError('La tabla persistente no coincide con su SHA-256; no se actualizará.')
    frame = pd.read_parquet(table)
    for column in frame:
        if not (column.startswith('__') and column.endswith(('_decimal','_fecha'))):
            frame[column] = frame[column].astype('string')
    schema = read_json(version/'esquema.json')
    manifest = read_json(version/'cargas.json')
    if len(frame)!=state['filas'] or list(frame.columns)!=state['columnas']:
        raise ValueError('Integridad de filas/columnas de la versión persistente inválida.')
    print(f'Histórico persistente: {len(frame):,} filas; versión {version.name}',flush=True)
    return frame,schema,manifest,state


def persist(folder, kind, frame, schema, manifest, report, catalog=None, extra_reports=None):
    """El único COMMIT es os.replace(CURRENT). La versión anterior no se modifica."""
    folder = Path(folder)
    version_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'_'+uuid.uuid4().hex[:10]
    version = folder/'versiones'/version_id
    version.mkdir(parents=True)
    table_path = version / f'historico_{kind}.parquet'
    # Tipos Arrow explícitos para columnas derivadas aun cuando todos sean nulos.
    arrays = {}
    for col in frame:
        if col.endswith('_decimal') and col.startswith('__'):
            arrays[col] = pa.array(frame[col],type=pa.decimal128(12,2),from_pandas=True)
        elif col.endswith('_fecha') and col.startswith('__'):
            arrays[col] = pa.array(frame[col],type=pa.date32(),from_pandas=True)
        else:
            arrays[col] = pa.array(frame[col].astype('string'),type=pa.string(),from_pandas=True)
    expected = pa.table(arrays)
    pq.write_table(expected,table_path,compression='snappy')
    check = pq.read_table(table_path)
    if not check.equals(expected):
        raise ValueError('Falló verificación de Parquet temporal; CURRENT permanece intacto.')
    write_json(version/'esquema.json',schema)
    write_json(version/'cargas.json',manifest)
    write_json(version/'reporte.json',report)
    if catalog is not None:
        write_json(version/'catalogo_origen.json',catalog)
        csv_report(pd.DataFrame(catalog),version/'catalogo_origen.csv')
        csv_report(pd.DataFrame([r for r in catalog if r['ESTADO_REVISION']=='pendiente']),version/'origen_pendientes.csv')
    for name,df in (extra_reports or {}).items():
        csv_report(df,version/(name+'.csv'))
    pointer = {'version':version.relative_to(folder).as_posix(),'tabla':table_path.name,
               'sha256_tabla':sha256(table_path),'filas':len(frame),'columnas':list(frame.columns),'publicado_utc':stamp()}
    temp = folder / ('.CURRENT_'+uuid.uuid4().hex+'.tmp')
    write_json(temp,pointer)
    os.replace(temp,folder/'CURRENT.json')
    print(f'COMMIT confirmado: {len(frame):,} filas. {table_path}',flush=True)
    return pointer


def read_txt_file(kind,path,schema,encoding='latin-1'):
    path = Path(path)
    pattern = r'aV_pafe([0-9]{6})\.[^.]+$' if kind=='pafe' else r'aIII_modpafe([0-9]{6})\.[^.]+$'
    match = re.fullmatch(pattern,path.name,re.I)
    if not match or not valid_period(match.group(1)):
        raise ValueError(f'{path.name}: nombre inválido. Se espera '+('aV_pafeAAAAMM.ext' if kind=='pafe' else 'aIII_modpafeAAAAMM.ext'))
    content = path.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    # splitlines() omitiría controles y líneas atípicas: sólo LF, luego CR final.
    lines = content.split(b'\n')
    if lines and lines[-1]==b'':
        lines.pop()
    rows, rejected = [], []
    timestamp = stamp()
    for number,line in enumerate(lines,1):
        if line.endswith(b'\r'):
            line = line[:-1]
        try:
            raw = line.decode(encoding,errors='strict')
            record,errors = parse_record(kind,raw)
            if record is not None and record['periodo']!=match.group(1):
                errors.append(f'periodo: registro {record["periodo"]} difiere del archivo {match.group(1)}')
        except UnicodeError as exc:
            raw,record,errors = None,None,[f'codificación {encoding}: {exc}']
        if errors:
            rejected.append({'archivo':path.name,'sha256':digest,'linea':number,
                             'registro':raw,'bytes_hex':line.hex(),'errores':json.dumps(errors,ensure_ascii=False)})
            continue
        row = {col:None for col in schema['columnas_originales']}
        for field,col in schema['mapeo_txt'].items():
            # Decimal implícito únicamente en TXT. Signo nunca se aplica aquí.
            row[col] = str(Decimal(record[field])/100) if field in DECIMAL_FIELDS and record[field].isdigit() else record[field]
        row.update(__archivo=path.name,__sha256=digest,__fila=str(number),
                   __tipo_fuente='TXT',__registro_txt=raw,__carga_utc=timestamp)
        rows.append(row)
        if number%50000==0:
            print(f'{path.name}: {number:,}/{len(lines):,} líneas validadas',flush=True)
    stats = {'archivo':path.name,'tipo':kind,'sha256':digest,'fecha_utc':timestamp,
             'leidos':len(lines),'validos':len(rows),'rechazados':len(rejected),
             'incorporados':0,'posibles_duplicados':0,'actualizados':0,
             'advertencias':['Eventos se anexan; no se reemplazan registros anteriores.'],
             'estado':'validado' if not rejected and lines else 'rechazado'}
    if not lines:
        stats['advertencias'].append('Archivo vacío: no se incorpora ni se marca como procesado.')
    columns = ['archivo','sha256','linea','registro','bytes_hex','errores']
    return pd.DataFrame(rows,columns=schema['columnas_originales']+AUDIT,dtype='string'),pd.DataFrame(rejected,columns=columns),stats


def run_history(kind,excel,txt_folder,output,mode='auto',selected=None,encoding='latin-1',catalog_path=None,excel_scales=None):
    """auto inicializa; actualizar carga TXT; actualizar_excel compara Excel y TXT.

    reconstruir requiere selección explícita y conserva las versiones anteriores.

    Errores en cualquier TXT cancelan el lote completo. Los reportes de intentos
    quedan disponibles y los hashes rechazados NO se marcan como incorporados.
    """
    if mode not in ['auto','actualizar','actualizar_excel','reconstruir']:
        raise ValueError('MODO debe ser auto, actualizar, actualizar_excel o reconstruir.')
    output,excel = Path(output).resolve(),Path(excel).resolve()
    if output==excel.parent or excel.is_relative_to(output):
        raise ValueError('RUTA_SALIDA debe estar separada de la carpeta de Excel originales.')
    files = inspect_inputs(kind,excel,txt_folder,selected)
    with output_lock(output):
        current = load_current(output)
        initial_excel = mode=='reconstruir' or current is None
        if excel_scales is None:
            excel_scales = dict(current[1].get('factores_excel',{})) if current is not None else {}
        if mode in ['actualizar','actualizar_excel'] and current is None:
            raise FileNotFoundError('No hay histórico persistente. Ejecutar MODO=auto para carga inicial.')
        if mode=='reconstruir' or current is None:
            frame,schema = read_excel_source(kind,excel)
            if current is not None and schema['encabezados_originales']!=current[1]['encabezados_originales']:
                raise ValueError('Reconstrucción: cambió el esquema Excel. Se requiere migración explícita documentada.')
            issues = source_validation(frame,schema)
            report = {'tipo':kind,'etapa':'reconstruccion' if current else 'inicial',
                      'fecha_utc':stamp(),'leidos':len(frame),'conservados':len(frame),
                      'advertencias_excel':len(issues),'columnas_originales':len(schema['columnas_originales']),
                      'nota':'Ninguna fila Excel se elimina por validaciones o duplicados.'}
            schema['factores_excel'] = excel_scales or {}
            report['escala_excel'] = {f:(excel_scales or {}).get(f) for f in schema['mapeo_txt'] if f in DECIMAL_FIELDS}
            report['escala_pendiente'] = [f for f,v in report['escala_excel'].items() if v is None]
            frame = enrich_types(frame,schema,excel_scales)
            duplicates,summary = duplicate_report(frame,schema)
            report['duplicados'] = summary
            catalog = None
            reports = {'validaciones_excel':issues,'duplicados':duplicates,
                       'mapeo_columnas':pd.DataFrame(schema['columnas'])}
            if kind=='pafe':
                catalog_file = Path(catalog_path) if catalog_path else output/'catalogo_origen.json'
                existing = read_json(catalog_file) if catalog_file.exists() else None
                catalog,groups,similarity = origin_analysis(frame,existing)
                frame = apply_origins(frame,catalog)
                reports.update(origen_agrupaciones=groups,origen_similitud=similarity)
                if not catalog_file.exists():
                    catalog_file.parent.mkdir(parents=True,exist_ok=True)
                    write_json(catalog_file,catalog)
            manifest = [{'archivo':excel.name,'tipo':kind,'sha256':schema['sha256'],'fecha_utc':stamp(),
                         'leidos':len(frame),'validos':len(frame),'rechazados':0,'incorporados':len(frame),
                         'posibles_duplicados':len(duplicates),'actualizados':0,'estado':'inicial',
                         'advertencias':f'{len(issues)} anomalías heredadas conservadas'}]
            state = persist(output,kind,frame,schema,manifest,report,catalog,reports)
            current = frame,schema,manifest,state
        frame,schema,manifest,state = current
        if (excel_scales or {}) != schema.get('factores_excel',{}):
            raise ValueError('Cambió la escala configurada del Excel. Usar reconstrucción explícita o una migración revisada; no se reinterpretan importes silenciosamente.')
        known_hashes = {r['sha256'] for r in manifest}
        parts,stats,rejections = [],[],[]
        excel_reports = {}
        if mode=='actualizar_excel':
            digest = sha256(excel)
            if digest in known_hashes:
                stats.append({'archivo':excel.name,'tipo':kind,'tipo_fuente':'EXCEL',
                              'sha256':digest,'fecha_utc':stamp(),'leidos':0,'validos':0,
                              'rechazados':0,'incorporados':0,'posibles_duplicados':0,
                              'actualizados':0,'estado':'omitido_sha256','advertencias':[]})
            else:
                incoming,incoming_schema = read_excel_source(kind,excel)
                if incoming_schema['sha256']!=digest:
                    raise ValueError('El Excel cambió entre su identificación y lectura; carga cancelada.')
                if incoming_schema['encabezados_originales']!=schema['encabezados_originales']:
                    raise ValueError('El Excel actualizado cambió su estructura; se requiere una migración explícita.')
                part,detail,pending,issues,plan = plan_excel_increment(kind,frame,incoming,schema)
                excel_reports = {'excel_comparacion':detail,'excel_pendientes':pending,
                                 'excel_validaciones':issues,'excel_perfil_columnas':pd.DataFrame(incoming_schema['columnas'])}
                info = {'archivo':excel.name,'tipo':kind,'tipo_fuente':'EXCEL','sha256':digest,
                        'fecha_utc':stamp(),'leidos':len(incoming),
                        'validos':plan['incorporados']+plan['existentes']+plan['duplicados_en_excel'],
                        'rechazados':0,'pendientes':len(pending),'propuestos':len(part),
                        'incorporados':0,'posibles_duplicados':plan['duplicados_en_excel'],
                        'actualizados':0,'estado':'validado','comparacion_excel':plan,
                        'advertencias':['Las modificaciones y conflictos se conservan en excel_pendientes.csv sin reemplazar filas del histórico.']}
                parts.append(part)
                stats.append(info)
                known_hashes.add(digest)
        for path in files:
            digest = sha256(path)
            if digest in known_hashes:
                stats.append({'archivo':Path(path).name,'tipo':kind,'sha256':digest,'fecha_utc':stamp(),
                              'leidos':0,'validos':0,'rechazados':0,'incorporados':0,'posibles_duplicados':0,
                              'actualizados':0,'estado':'omitido_sha256','advertencias':[]})
                continue
            try:
                part,bad,info = read_txt_file(kind,path,schema,encoding)
            except (ValueError,UnicodeError) as exc:
                part = pd.DataFrame()
                bad = pd.DataFrame([{'archivo':str(path),'errores':str(exc)}])
                info = {'archivo':str(path),'tipo':kind,'sha256':digest,'fecha_utc':stamp(),
                        'leidos':0,'validos':0,'rechazados':0,'incorporados':0,'posibles_duplicados':0,
                        'actualizados':0,'estado':'rechazado','errores':[str(exc)]}
            if info['sha256']!=digest or sha256(path)!=digest:
                raise ValueError(f'{path}: cambió durante el procesamiento; lote cancelado.')
            stats.append(info)
            rejections.append(bad)
            parts.append(part)
            known_hashes.add(digest)
        attempt = output/'intentos'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'_'+uuid.uuid4().hex[:8])
        attempt.mkdir(parents=True)
        write_json(attempt/'cargas.json',stats)
        for name,df in excel_reports.items():
            csv_report(df,attempt/(name+'.csv'))
        if rejections:
            csv_report(pd.concat(rejections,ignore_index=True),attempt/'rechazados.csv')
        if any(s['estado']=='rechazado' for s in stats):
            for info in stats:
                if info['estado']=='validado':
                    info['estado'] = 'retenido_por_error_del_lote'
            write_json(attempt/'cargas.json',stats)
            raise ValueError(f'Lote TXT cancelado. El histórico anterior permanece vigente. Revisar {attempt}')
        newparts = [p for p in parts if not p.empty]
        previous_rows = len(frame)
        if newparts:
            frame = pd.concat([frame,*newparts],ignore_index=True)
            frame = enrich_types(frame,schema,excel_scales)
        catalog = None
        extra = dict(excel_reports)
        catalog_changed = False
        if kind=='pafe':
            catalog_file = Path(catalog_path) if catalog_path else output/'catalogo_origen.json'
            applied_catalog = read_json(output/state['version']/'catalogo_origen.json')
            existing = read_json(catalog_file) if catalog_file.exists() else applied_catalog
            catalog,groups,similarity = origin_analysis(frame,existing)
            before = frame[['ORIGEN_HOMOLOGADO','ORIGEN_ESTADO_REVISION']].copy()
            frame = apply_origins(frame,catalog)
            catalog_changed = (not before.equals(frame[['ORIGEN_HOMOLOGADO','ORIGEN_ESTADO_REVISION']])
                               or catalog != applied_catalog)
            extra.update(origen_agrupaciones=groups,origen_similitud=similarity)
        if newparts or catalog_changed or any(s.get('tipo_fuente')=='EXCEL' and s['estado']=='validado' for s in stats):
            duplicates,summary = duplicate_report(frame,schema)
            new_duplicate_shas = duplicates[pd.to_numeric(duplicates.index)>=previous_rows]['__sha256'].value_counts()
            for info in stats:
                if info['estado']=='validado':
                    info['incorporados'] = info.get('propuestos',info['validos'])
                    info['estado'] = 'incorporado'
                    info['posibles_duplicados'] = int(new_duplicate_shas.get(info['sha256'],0))
                    manifest.append(info.copy())
            report = {'tipo':kind,'etapa':'incremental','fecha_utc':stamp(),'filas_anteriores':previous_rows,
                      'filas_actuales':len(frame),'cargas':stats,'duplicados':summary,
                      'catalogo_sin_releer_excel':catalog_changed}
            extra['duplicados'] = duplicates
            state = persist(output,kind,frame,schema,manifest,report,catalog,extra)
            if catalog is not None:
                catalog_file.parent.mkdir(parents=True,exist_ok=True)
                catalog_temp = catalog_file.with_name('.catalogo_'+uuid.uuid4().hex[:8]+'.tmp')
                write_json(catalog_temp,catalog)
                os.replace(catalog_temp,catalog_file)
            write_json(attempt/'cargas.json',stats)
        incorporated_files = sum(s['estado']=='incorporado' and s['incorporados']>0 for s in stats)
        print('Detalle de archivos locales (no confirma carga SQL):', flush=True)
        print(f'  {excel.name} | ' + ('Excel base publicado localmente' if initial_excel
              else 'base local reutilizada; Excel no recargado automáticamente'), flush=True)
        for info in stats:
            print(f"  {Path(info['archivo']).name} | {info['estado']} | "
                  f"{info['incorporados']} filas incorporadas localmente", flush=True)
        print(f'Finalizado {kind}: {len(frame):,} filas. Archivos con novedades incorporadas: {incorporated_files}. Reporte: {attempt}',flush=True)
        return {'tabla':str(output/state['version']/state['tabla']),'filas':len(frame),
                'cargas':stats,'version':state['version'],'reporte_intento':str(attempt)}
