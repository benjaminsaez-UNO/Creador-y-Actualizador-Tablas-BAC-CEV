"""Asignar un log distinto a cada ejecución directa de los notebooks."""
from pathlib import Path
import ast
import json
import re
import textwrap

ROOT = Path(__file__).resolve().parents[1]


def main():
    for path in sorted((ROOT / 'procesos').rglob('*.ipynb')):
        data = json.loads(path.read_text(encoding='utf-8'))
        configured = False
        updated = False
        for cell in data['cells']:
            if cell['cell_type'] != 'code':
                continue
            text = ''.join(cell['source'])
            if re.search(r'^LOG_FILE\s*=', text, re.MULTILINE):
                if 'from historial_logs import ruta_log_ejecucion' not in text:
                    override = "os.environ.get('PANEL_LOG_FILE')"
                    if path.stem == 'cod51_revision_observaciones_excel':
                        override = "os.environ.get('COD51_LOG_FILE') or " + override
                    addition = ("\nfrom historial_logs import ruta_log_ejecucion\n"
                                f"LOG_FILE = str(ruta_log_ejecucion('{path.stem}', {override}))\n")
                    text = re.sub(r'(^LOG_FILE\s*=.*$)', lambda m: m[0] + addition, text, count=1, flags=re.MULTILINE)
                configured = True
            elif configured and path.parent.name == 'pafe' and text.strip():
                if not text.startswith('from historial_logs import salida_con_log'):
                    text = 'from historial_logs import salida_con_log\nwith salida_con_log(LOG_FILE):\n' + textwrap.indent(text, '    ')
            old = '    if not logger.handlers:\n'
            if old in text and 'for _handler in logger.handlers[:]' not in text:
                text = text.replace(old,
                    '    for _handler in logger.handlers[:]:\n'
                    '        _handler.close()\n'
                    '        logger.removeHandler(_handler)\n' + old, 1)
            # Normalizar espacios finales de las celdas modificadas.
            if text != ''.join(cell['source']):
                text = '\n'.join(line.rstrip(' \t') for line in text.split('\n'))
                ast.parse(text)
                cell['source'] = text.splitlines(keepends=True)
                updated = True
        if not configured:
            raise ValueError(f'No se encontró LOG_FILE en {path}')
        if updated:
            path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print(path.relative_to(ROOT).as_posix(), 'actualizado' if updated else 'sin cambios')


if __name__ == '__main__':
    main()
