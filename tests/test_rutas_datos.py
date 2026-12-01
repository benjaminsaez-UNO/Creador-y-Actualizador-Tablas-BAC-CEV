"""Misma biblioteca bajo perfiles y ubicaciones diferentes, sin conectar a SQL."""
from pathlib import Path
import pytest
from rutas_datos import resolve_shared_path, find_shared_root, history_output_path, LIBRARY
from test_historico_cod51 import area


@pytest.mark.parametrize('prefix', [r'C:\Users\BenjamínSaezAntil\OneDrive - UNO AFP', r'D:\Usuarios\Otra Persona\UNO AFP', r'E:\Sitios sincronizados'])
def test_same_source_under_different_profiles(prefix, area):
    library = area/LIBRARY
    library.mkdir()
    original = prefix+'\\'+LIBRARY+r'\Carpetas personales\Benjamín Sáez\REFORMA\HISTORICOS\H_COD51_xlxs'
    expected = library/'Carpetas personales'/'Benjamín Sáez'/'REFORMA'/'HISTORICOS'/'H_COD51_xlxs'
    assert resolve_shared_path(original, shared_root=library) == expected


def test_starting_from_shared_executable_beats_other_environment(area, monkeypatch):
    monkeypatch.delenv('PANEL_SHARED_ROOT', raising=False)
    library = area/LIBRARY
    exe = library/'Proyecto'/'distribucion'/'Panel.exe'
    exe.parent.mkdir(parents=True)
    assert find_shared_root(exe) == library


def test_decode_old_json_paths_and_keep_manual_sources(area):
    original = r'C:/Users/Benjam\u00edn/REPO BENEFICIOS - Documentos/Carpetas personales/Benjam\u00edn S\u00e1ez/REFORMA'
    result = resolve_shared_path(original, shared_root=area)
    assert result == area/'Carpetas personales'/'Benjamín Sáez'/'REFORMA'
    assert resolve_shared_path(area/'entrada_manual') == area/'entrada_manual'
    with pytest.raises(ValueError, match='salir'):
        resolve_shared_path(LIBRARY+'/../otra', shared_root=area)


def test_missing_explicit_library_stops_with_clear_error(area, monkeypatch):
    monkeypatch.setenv('PANEL_SHARED_ROOT', str(area/'inexistente'))
    with pytest.raises(ValueError, match='no está disponible'):
        find_shared_root(area)


@pytest.mark.parametrize('kind', ['pafe', 'modpafe'])
def test_empty_portable_history_uses_shared_project(area, monkeypatch, kind):
    project = area / 'compartido' / 'Proyecto'
    work = area / 'local' / 'trabajo'
    monkeypatch.setenv('PANEL_SOURCE_PROJECT_ROOT', str(project))
    expected = project / 'outputs' / 'historicos_pafe'
    assert history_output_path(None, kind=kind, work_root=work) == expected
    assert history_output_path(work/'outputs/historicos_pafe', kind=kind, work_root=work) == expected
    old = r'C:\Users\OtraPersona\AppData\Local\UnoAFP\PanelSQL\trabajo\outputs\historicos_pafe'
    assert history_output_path(old, kind=kind, work_root=work) == expected


def test_existing_local_history_and_custom_output_are_preserved(area, monkeypatch):
    work = area/'trabajo'
    output = work/'outputs/historicos_pafe'
    (output/'pafe').mkdir(parents=True)
    (output/'pafe/CURRENT.json').write_text('{}', encoding='utf-8')
    monkeypatch.setenv('PANEL_SOURCE_PROJECT_ROOT', str(area/'compartido'))
    assert history_output_path(output, kind='pafe', work_root=work) == output
    custom = area/'salida_elegida'
    assert history_output_path(custom, kind='pafe', work_root=work) == custom


def test_saved_history_from_other_onedrive_profile_is_rebased(area, monkeypatch):
    library = area/LIBRARY
    library.mkdir()
    monkeypatch.setenv('PANEL_SHARED_ROOT', str(library))
    original = r'D:\Usuarios\OtraPersona\OneDrive\REPO BENEFICIOS - Documentos\Proyecto\outputs\historicos_pafe'
    assert history_output_path(original, kind='pafe', work_root=area/'trabajo') == library/'Proyecto/outputs/historicos_pafe'
