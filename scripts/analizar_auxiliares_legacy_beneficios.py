"""Perfila el bloque auxiliar antiguo y sus referencias sin modificar SQL."""
from pathlib import Path
from datetime import datetime
import json
import posixpath
import sys
from zipfile import ZipFile
from xml.etree import ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'motor'))
from sqlalchemy import create_engine,text
from sqlalchemy.engine import URL
from db_config import get_database_config
from openpyxl.utils import get_column_letter
from beneficios_esquema import canonical_column
import historicos_beneficios as h

OUT=ROOT/'outputs/auxiliares_legacy_beneficios'


def formulas(path,sheet_name,indices):
    ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    wanted={get_column_letter(i+1):name for name,i in indices.items()}
    result={}
    with ZipFile(path) as archive:
        wb=ET.fromstring(archive.read('xl/workbook.xml'))
        sheet=next(s for s in wb.findall('s:sheets/s:sheet',ns) if s.attrib['name'].strip().lower()==sheet_name)
        rid=sheet.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']
        rels=ET.fromstring(archive.read('xl/_rels/workbook.xml.rels'))
        target=next(r.attrib['Target'] for r in rels if r.attrib['Id']==rid)
        member=target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/'+target)
        with archive.open(member) as stream:
            for _,element in ET.iterparse(stream,events=('end',)):
                if element.tag=='{'+ns['s']+'}row':
                    row_number=int(element.attrib.get('r','0'))
                    if row_number>1:
                        for cell in element:
                            address=cell.attrib.get('r','')
                            letters=''.join(c for c in address if c.isalpha())
                            if letters in wanted:
                                formula=cell.find('s:f',ns)
                                if formula is not None and formula.text and wanted[letters] not in result:
                                    result[wanted[letters]]=formula.text[:1000]
                    element.clear()
                    if row_number>=20:
                        break
    return result


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    cfg=get_database_config()
    engine=create_engine(URL.create('postgresql+psycopg2',username=cfg['SQL_TABLE_DB_USER'],password=cfg['SQL_TABLE_DB_PASSWORD'],host=cfg['SQL_TABLE_DB_HOST'],port=int(cfg['SQL_TABLE_DB_PORT']),database=cfg['SQL_TABLE_DB_NAME']),hide_parameters=True,connect_args={'connect_timeout':15})
    inventory=json.loads((ROOT/'outputs/ampliacion_beneficios/inventario.json').read_text(encoding='utf-8'))
    report={'fecha':datetime.now().isoformat(timespec='seconds'),'modo':'solo lectura','tablas':{}}
    try:
        with engine.connect() as conn:
            conn.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
            quote=conn.dialect.identifier_preparer.quote_identifier
            for kind in ('vejez','invalidez'):
                table='hist_'+kind
                columns=[r[0] for r in conn.execute(text('''SELECT column_name FROM information_schema.columns WHERE table_schema='sbox_sopben' AND table_name=:table ORDER BY ordinal_position'''),{'table':table})]
                start='valida_semo' if 'valida_semo' in columns else 'potenciales_salida'
                end='potencial_historico_cev'
                if start not in columns or end not in columns or columns.index(start)>columns.index(end):
                    raise ValueError('No se pudo delimitar el bloque solicitado: '+table)
                candidates=columns[columns.index(start):columns.index(end)+1]
                stats=[]
                for c in candidates:
                    rows=[dict(r) for r in conn.execute(text(f'''SELECT periodo,count(*) AS filas,count({quote(c)}) AS con_dato,
                        count(DISTINCT {quote(c)}) AS distintos FROM "sbox_sopben".{quote(table)} GROUP BY periodo ORDER BY periodo''')).mappings()]
                    source=[]
                    for item in inventory['fuentes']:
                        if item['hoja']!=kind:
                            continue
                        headers=item['encabezados']
                        mapping=h.column_mapping(headers,kind,lambda m:None)
                        if c.startswith('columna_sin_encabezado_'):
                            index=int(c.rsplit('_',1)[1])-1
                            matches={c:index} if index<len(headers) and headers[index] is None else {}
                        else:
                            matches={name:i for name,i in mapping.items() if canonical_column(name)==c}
                        if matches:
                            source.append(dict(periodo=item['periodo'],archivo=item['archivo'],encabezados=[str(headers[i]) for i in matches.values()]))
                    stats.append(dict(columna=c,con_dato=sum(r['con_dato'] for r in rows),por_periodo=rows,origenes=source))
                example=next(i for i in inventory['fuentes'] if i['hoja']==kind and i['periodo']=='202602')
                raw_mapping=h.column_mapping(example['encabezados'],kind,lambda m:None)
                selected={canonical_column(c):i for c,i in raw_mapping.items() if canonical_column(c) in candidates}
                report['tablas'][table]=dict(columnas_totales=len(columns),columnas_bloque=candidates,
                    columnas_posteriores=columns[columns.index(end)+1:],perfil=stats,
                    formulas_ejemplo=formulas(Path(inventory['carpeta'])/example['archivo'],kind,selected))
                print(table,len(columns),'BLOQUE:',candidates,flush=True)
                print('DATOS:',{s['columna']:s['con_dato'] for s in stats},flush=True)
                print('FORMULAS:',report['tablas'][table]['formulas_ejemplo'],flush=True)
    finally:
        engine.dispose()
        (OUT/'analisis.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':
    main()
