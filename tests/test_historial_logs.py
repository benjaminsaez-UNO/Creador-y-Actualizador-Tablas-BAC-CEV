"""Conservar corridas completas sin sobrescribir archivos anteriores."""
import json
import shutil
from pathlib import Path

import pytest

from historial_logs import CARPETAS, RegistroEjecucion, carpeta_logs, filesystem_path, ruta_log_ejecucion, ultimo_log
from test_historicos_pafe import area


@pytest.mark.parametrize('proceso,tipo', [
    ('historico_bac_txt', 'TXT'), ('actualizacion_cruces', 'TXT'),
    ('cod51_revision_observaciones_excel', 'EXCEL'), ('historico_vejez_excel', 'EXCEL'),
    ('historico_pafe_excel_txt', 'EXCEL_Y_TXT')])
def test_agrupa_por_tipo_y_proceso(area, monkeypatch, proceso, tipo):
    monkeypatch.setenv('PANEL_LOGS_ROOT', str(area))
    assert carpeta_logs(proceso) == area / tipo / CARPETAS[proceso]


def test_dos_ejecuciones_preservan_ambos_logs_consolas_y_resultados(area, monkeypatch):
    monkeypatch.setenv('PANEL_LOGS_ROOT', str(area))
    primero = RegistroEjecucion.crear('historico_bac_txt')
    primero.log.write_text('PRIMER LOG', encoding='utf-8')
    primero.escribir('Primer inicio\n')
    primero.escribir('Error de lectura\n')
    primero.finalizar('ERROR', 'Sin COMMIT confirmado')
    snapshot = {p: p.read_bytes() for p in primero.log.parent.iterdir()}
    segundo = RegistroEjecucion.crear('historico_bac_txt')
    segundo.log.write_text('SEGUNDO LOG', encoding='utf-8')
    segundo.escribir('Nueva ejecución\n')
    segundo.finalizar('OK', 'COMMIT confirmado')
    assert primero.log != segundo.log
    assert all(p.read_bytes() == data for p, data in snapshot.items())
    assert ultimo_log('historico_bac_txt') == segundo.log
    assert 'Error de lectura' in primero.consola.read_text(encoding='utf-8')
    assert json.loads(primero.log.with_suffix('.json').read_text(encoding='utf-8'))['estado'] == 'ERROR'
    assert segundo.log.with_suffix('.resumen.txt').read_text() == 'COMMIT confirmado'


def test_ruta_explicita_del_panel_se_respeta(area):
    path = area / 'unico.log'
    assert ruta_log_ejecucion('historico_bac_txt', path) == path


def test_no_permite_escapar_del_historial(area, monkeypatch):
    monkeypatch.setenv('PANEL_LOGS_ROOT', str(area))
    with pytest.raises(ValueError):
        ruta_log_ejecucion('../afuera')


def test_rutas_largas_de_onedrive_conservan_los_archivos(area, monkeypatch):
    root = area / ('carpeta_' + 'x' * 85)
    assert root.is_relative_to(area)
    monkeypatch.setenv('PANEL_LOGS_ROOT', str(root))
    try:
        record = RegistroEjecucion.crear('historico_cotizaciones_informadas_txt')
        record.escribir('Consola en ruta larga')
        record.finalizar('OK', 'Prueba local sin SQL')
        assert record.consola.read_text(encoding='utf-8') == 'Consola en ruta larga'
        assert ultimo_log('historico_cotizaciones_informadas_txt') == record.log
    finally:
        if filesystem_path(root).exists():
            shutil.rmtree(filesystem_path(root))
