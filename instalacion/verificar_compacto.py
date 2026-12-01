"""Arranque frío y repetido desde los paquetes compactos, sin SQL."""
from pathlib import Path
import json
import os
import subprocess
import tempfile
import time
from construir_portable import ROOT, OUT

user=Path(tempfile.mkdtemp(prefix='PanelCompacto_QA_'))
env={k:v for k,v in os.environ.items() if not k.startswith(('PANEL_','SQL_TABLE_DB_','PYTHON'))}
env.update(PANEL_USER_DIR=str(user),QT_QPA_PLATFORM='offscreen',PATH=str(Path(os.environ['WINDIR'])/'System32'))
def start():
    before=time.monotonic()
    result=subprocess.run([str(ROOT/'Panel.exe'),'--diagnostico'],env=env,timeout=180)
    if result.returncode:
        log=user/'error_arranque.log'
        if log.exists(): print(log.read_text(encoding='utf-8'))
        raise RuntimeError('Falló arranque compacto: '+str(user))
    return round(time.monotonic()-before,2)
cold=start()
marker=user/'runtime/panel_package_version.txt'
stamp=marker.stat().st_mtime_ns
warm=start()
assert stamp==marker.stat().st_mtime_ns
env.update(PANEL_RUNTIME_DIR=str(user/'runtime'),PANEL_DISTRIBUTION_ROOT=str(OUT).removeprefix('\\\\?\\'))
result=subprocess.run([str(user/'runtime/python.exe'),str(user/'app/iniciar_portable.py'),
                       '--diagnostico','--prueba-kernel','--prueba-interfaz'],env=env,timeout=120)
if result.returncode: raise RuntimeError('Falló kernel/interfaz: '+str(user))
report=json.loads((user/'diagnostico.json').read_text(encoding='utf-8'))
assert report['procesos']==report['interfaz_procesos']==17
assert report['kernel_y_motor_sintetico']=='OK' and not report['conexion_sql_ejecutada']
report.update(segundos_primer_inicio=cold,segundos_inicio_repetido=warm,reextrae_en_segundo_inicio=False)
(ROOT/'distribucion/verificacion_compacto.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2),flush=True)
