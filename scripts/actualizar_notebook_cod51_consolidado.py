"""Actualizar reglas visibles del cuaderno operativo, sin ejecutar sus celdas."""
from pathlib import Path
import sys
import json
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'motor'))
from rutas_proyecto import notebook_path

path = notebook_path('historico_cod51')
notebook = json.loads(path.read_text(encoding='utf-8'))
for cell in notebook['cells']:
    if cell.get('id') == 'cod51-reglas':
        cell['source'] = '''## Consolidación de revisiones

- Si hay dos revisiones, unir por Periodo, RUN/DV beneficiario, Fecha de solicitud, ambos apellidos, Nombres, Rut AFP/DV, Causal Inconsistencia y Tipo de beneficio.
- Sólo para comparar: ignorar espacios en los extremos y ceros iniciales numéricos. Los valores originales permanecen intactos. No se corrigen nombres, dígitos ni códigos diferentes.
- Para coincidencias: Obs y Obs_2 usan el valor no vacío de la primera revisión; si falta, conservan el de la segunda. Reproceso conserva el dato de la segunda.
- Conservar filas que sólo existen en la primera o segunda y marcar revision_presencia. Sin segunda revisión con registros se conserva la primera disponible; enero usa DETALLE según la excepción aprobada.
- Conservar repeticiones de la segunda hoja sin multiplicarlas al unir. Si una misma clave tiene observaciones contradictorias en la primera, detener para revisión.
- Las 11 filas incompletas de febrero siguen excluidas.
- La nueva versión sustituye la vigencia de la anterior en SQL. Las versiones antiguas permanecen como respaldo; Power BI debe consultar v_hist_cod51_revision_vigente.
- La primera carga nueva agrega auditoria_hoja_origen y revision_presencia a una tabla PostgreSQL compatible anterior, conserva sus filas/IDs y actualiza la vista dentro de la transacción. No modifica hist_cod51 de TXT.
'''.splitlines(keepends=True)
    if cell.get('id') == 'cod51-summary':
        source = ''.join(cell['source'])
        source = source.replace("    'filas': fuente['filas'],", "    'filas': fuente['filas'],\n    'coincidentes': fuente.get('consolidacion', {}).get('filas_coincidentes', 0),\n    'solo_primera': fuente.get('consolidacion', {}).get('filas_solo_primera', 0),\n    'campos_obs_recuperados': fuente.get('consolidacion', {}).get('campos_obs_recuperados', 0),")
        cell['source'] = source.splitlines(keepends=True)
path.write_text(json.dumps(notebook, ensure_ascii=False, indent=1)+'\n', encoding='utf-8')
print('Cuaderno operativo actualizado:', path)
