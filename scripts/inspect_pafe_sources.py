import sys as _sys_rutas
from pathlib import Path as _Path_rutas
_raiz_rutas = _Path_rutas(__file__).resolve().parents[1]
_sys_rutas.path.insert(0, str(_raiz_rutas))
_sys_rutas.path.insert(0, str(_raiz_rutas / 'motor'))
from rutas_proyecto import notebook_path
"""Inspección de solo lectura de las fuentes PAFE/MODPAFE."""
import json
from pathlib import Path
from collections import Counter
import openpyxl

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path.home() / 'OneDrive - UNO AFP/REPO BENEFICIOS - Documentos/Archivos históricos/APS'
OUT = ROOT / 'outputs/historicos_pafe/inspeccion'
OUT.mkdir(parents=True, exist_ok=True)
nb = json.loads((notebook_path('hist_bac.ipynb')).read_text(encoding='utf-8'))
(OUT / 'referencia_hist_bac.txt').write_text('\n\n'.join(f'CELDA {i} {c["cell_type"]}\n' + ''.join(c['source']) for i,c in enumerate(nb['cells'])), encoding='utf-8')
for kind, filename, sheet in [('pafe', 'Histórico PAFE.xlsx', 'PAFE actualizado'), ('modpafe', 'Histórico MODPAFE.xlsx', 'Histórico Actualizado')]:
    path = SOURCE / filename
    print(filename, path.stat().st_size, flush=True)
    book = openpyxl.load_workbook(path, read_only=True, data_only=False)
    print('Hojas:', book.sheetnames, flush=True)
    actual_sheet = sheet if sheet in book.sheetnames else next(s for s in book.sheetnames if s.casefold() == sheet.casefold())
    ws = book[actual_sheet]
    print('Dimensiones:', ws.max_row, ws.max_column, flush=True)
    rows = ws.iter_rows()
    first = []
    for _ in range(8):
        first.append([{'v':c.value, 't':c.data_type, 'fmt':c.number_format} for c in next(rows)])
    (OUT / f'{kind}_primeras_filas.json').write_text(json.dumps(first, ensure_ascii=False, default=str, indent=2), encoding='utf-8')
    print('Primeras filas:', [[c['v'] for c in row] for row in first[:3]], flush=True)
    headers = [c['v'] for c in first[0]]
    types = [Counter() for _ in headers]
    samples = [[] for _ in headers]
    missing = [0 for _ in headers]
    origins = Counter()
    nrows = 0
    blank = 0
    for row in ws.iter_rows(min_row=2):
        nrows += 1
        blank += all(c.value is None for c in row)
        for j,c in enumerate(row):
            types[j][c.data_type + ':' + type(c.value).__name__] += 1
            missing[j] += c.value is None
            v = str(c.value) if c.value is not None else None
            if v not in samples[j] and len(samples[j]) < 12:
                samples[j].append(v)
        if kind == 'pafe':
            origins[row[headers.index('ORIGEN')].value] += 1
    profile = {'archivo':str(path),'hoja':actual_sheet,'filas':nrows,'filas_vacias':blank,'columnas':[{'posicion':i+1,'encabezado':h,'tipos':dict(types[i]),'nulos':missing[i],'muestras':samples[i]} for i,h in enumerate(headers)],'origen':[{'valor':k,'frecuencia':v} for k,v in origins.most_common()]}
    (OUT / f'{kind}_perfil.json').write_text(json.dumps(profile,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Resumen:', nrows, 'filas;', blank, 'vacías;', len(origins), 'orígenes', flush=True)
    book.close()
