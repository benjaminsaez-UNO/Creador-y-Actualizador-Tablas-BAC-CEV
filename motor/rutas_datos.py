"""Resolver fuentes por su posición dentro de la biblioteca compartida."""
from pathlib import Path
import os
import re

LIBRARY = 'REPO BENEFICIOS - Documentos'


def find_shared_root(anchor=None):
    explicit = os.environ.get('PANEL_SHARED_ROOT')
    if explicit:
        root = Path(explicit)
        if not root.is_dir():
            raise ValueError('La biblioteca compartida configurada no está disponible localmente.')
        return root
    start = Path(anchor or __file__).resolve()
    for path in (start, *start.parents):
        if path.name.casefold() == LIBRARY.casefold():
            return path
    candidates = []
    for key in ['OneDriveCommercial', 'OneDrive']:
        if os.environ.get(key):
            base = Path(os.environ[key])
            candidates.extend([base, base/LIBRARY])
    candidates.extend(Path.home().glob('*/'+LIBRARY))
    available = {p.resolve() for p in candidates if p.name.casefold() == LIBRARY.casefold() and p.is_dir()}
    if len(available) == 1:
        return available.pop()
    if len(available) > 1:
        raise ValueError('Hay varias bibliotecas compartidas. Abrir Panel.exe desde la biblioteca que corresponde.')
    raise ValueError('No se encontró la biblioteca compartida. Sincronizarla y abrir Panel.exe desde OneDrive.')


def resolve_shared_path(value, anchor=None, shared_root=None):
    # Los encabezados de cuadernos antiguos también pueden contener escapes JSON.
    text = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m[1], 16)), str(value))
    parts = text.replace('\\', '/').split('/')
    positions = [i for i, part in enumerate(parts) if part.casefold() == LIBRARY.casefold()]
    if not positions:
        return Path(text)  # Respetar entradas manuales que no pertenecen a esta biblioteca.
    if len(positions) != 1:
        raise ValueError('Ruta compartida ambigua.')
    suffix = parts[positions[0]+1:]
    if any(part == '..' for part in suffix):
        raise ValueError('La ruta de datos no puede salir de la biblioteca.')
    root = Path(shared_root) if shared_root is not None else find_shared_root(anchor)
    result = root.joinpath(*suffix)
    if os.name == 'nt' and text.startswith('\\\\?\\') and not str(result).startswith('\\\\?\\'):
        return Path('\\\\?\\'+str(result))
    return result


def shared_path(relative, anchor=None):
    return resolve_shared_path(LIBRARY+'/'+str(relative), anchor=anchor)


def source_project_root():
    return Path(os.environ.get('PANEL_SOURCE_PROJECT_ROOT', str(Path(__file__).resolve().parents[1])))


def history_output_path(value=None, *, kind, work_root):
    """Usar históricos compartidos sin descartar una base local ya publicada.

    Migrar sólo la salida predeterminada vacía del portable anterior. Una salida
    personalizada se respeta aunque todavía no tenga datos.
    """
    if kind not in {'pafe', 'modpafe'}:
        raise ValueError('Histórico desconocido.')
    default = source_project_root() / 'outputs' / 'historicos_pafe'
    if not value:
        return default
    output = resolve_shared_path(value)
    if (output / kind / 'CURRENT.json').is_file():
        return output
    old_default = Path(work_root) / 'outputs' / 'historicos_pafe'
    # Reconocer también preferencias del portable copiadas desde otro perfil.
    normalized = str(output).replace('\\', '/').rstrip('/').casefold()
    legacy_portable = normalized.endswith('/unoafp/panelsql/trabajo/outputs/historicos_pafe')
    if output.resolve() == old_default.resolve() or legacy_portable:
        return default
    return output
