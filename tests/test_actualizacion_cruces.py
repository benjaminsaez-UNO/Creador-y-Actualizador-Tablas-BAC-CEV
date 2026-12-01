"""Lote mensual con fuentes sintéticas y SQL bloqueado."""
import json
import logging
import os
from pathlib import Path

import pytest
import sqlalchemy

import actualizacion_cruces as lote
from test_historicos_pafe import area

ROOT = Path(__file__).resolve().parents[1]
NOMBRES = ('anualidad', 'calculocev', 'penspotben', 'anualidad', 'calculocev',
           'penspotben', 'cotizaciones', 'cotizaciones', 'noconcesion', 'aIII_taps', 'reportcod51')


@pytest.fixture(autouse=True)
def calendario_fijo(monkeypatch, area):
    monkeypatch.setattr(lote, 'mes_actual', lambda: '202612')
    monkeypatch.setenv('PANEL_LOGS_ROOT', str(area / 'logs'))


def entradas(area):
    overrides = {}
    for proceso, name in zip(lote.PROCESOS, NOMBRES):
        stem = Path(proceso.ruta).stem
        folder = area / stem
        folder.mkdir()
        period = '202612' if proceso.sonda_o_taps else '202611'
        (folder / f'{name}{period}.uno').write_text('DATOS SINTETICOS', encoding='utf-8')
        other = folder / f'{name}202701.txt'
        other.write_text('MES EQUIVOCADO MAS RECIENTE', encoding='utf-8')
        os.utime(other, (2000000000, 2000000000))
        (folder / f'{name}{period}.xlsx').write_text('NO TXT', encoding='utf-8')
        overrides[stem] = str(folder)
    return overrides


def test_selecciona_los_once_sin_cambiar_periodo_por_fecha(area, monkeypatch):
    def prohibido(*a, **k):
        raise AssertionError('No debe conectar a SQL')
    monkeypatch.setattr(sqlalchemy, 'create_engine', prohibido)
    items = lote.revisar(ROOT, '202612', '202611', entradas(area))
    assert len(items) == 11
    for i, item in enumerate(items):
        assert item['estado'] == 'disponible', item
        assert item['periodo'] == ('202612' if i in (0, 1, 2, 9) else '202611')
        assert len(item['archivos']) == 1
        assert item['archivos'][0].endswith(item['periodo'] + '.uno')
        assert '202701' in item['reciente']


def test_taps_exige_diciembre_aunque_exista_noviembre(area, capsys):
    folders = entradas(area)
    taps = Path(folders['historico_taps_txt'])
    (taps / 'aIII_taps202612.uno').unlink()
    (taps / 'aIII_taps202611.uno').write_text('NOVIEMBRE NO CORRESPONDE', encoding='utf-8')
    assert lote.ejecutar_lote(ROOT, '202612', '202611', folders, solo_revisar=True) == 1
    output = capsys.readouterr().out
    result = json.loads(output.split('CRUCES_RESULTADO ')[-1])
    item = next(i for i in result['procesos'] if i['proceso'] == 'Histórico TAPS')
    assert item['periodo'] == '202612'
    assert item['estado'] == 'faltante' and item['archivos'] == []
    assert '[FALTANTE] Histórico TAPS | 202612' in output


def test_faltantes_y_archivos_vacios_se_informan_y_continuan_los_demas(area, capsys):
    folders = entradas(area)
    items = lote.revisar(ROOT, '202612', '202611', folders)
    Path(items[0]['archivos'][0]).unlink()
    Path(items[1]['archivos'][0]).write_text('', encoding='utf-8')
    llamados = []
    def ejecutar(root, item):
        llamados.append(item['proceso'])
        if item['proceso'] == 'Histórico BAC':
            raise RuntimeError('ERROR SQL SIMULADO')
        return dict(estado='correcto', motivo='COMMIT simulado')
    assert lote.ejecutar_lote(ROOT, '202612', '202611', folders, ejecutar=ejecutar) == 1
    output = capsys.readouterr().out
    result = json.loads(output.split('CRUCES_RESULTADO ')[-1])
    assert len(llamados) == 9
    assert [i['estado'] for i in result['procesos'][:4]] == ['faltante', 'faltante', 'correcto', 'error']
    assert result['procesos'][-1]['estado'] == 'correcto'
    assert 'INCOMPLETO' in output and 'Archivos vacíos' in output


def test_revisar_no_ejecuta_motor(area):
    def prohibido(*a, **k):
        raise AssertionError('No debe ejecutar el motor')
    assert lote.ejecutar_lote(ROOT, '202612', '202611', entradas(area), True, prohibido) == 0


@pytest.mark.parametrize('value', ['202613', '202600', '20261', '', 'diciembre'])
def test_periodo_invalido(value):
    with pytest.raises(ValueError):
        lote.validar_periodo(value)


@pytest.mark.parametrize('proceso', lote.PROCESOS, ids=lambda p: p.nombre)
def test_carga_definiciones_reales_sin_ejecutar_sql(proceso, area, monkeypatch):
    def prohibido(*a, **k):
        raise AssertionError('El loader ejecutó SQL antes de aplicar el filtro')
    monkeypatch.setattr(sqlalchemy, 'create_engine', prohibido)
    monkeypatch.setattr(logging, 'FileHandler', lambda *a, **k: logging.NullHandler())
    monkeypatch.setenv('PANEL_INPUT_FOLDER', str(area))
    ns = lote.cargar_motor(ROOT / 'procesos' / proceso.ruta)
    assert callable(ns['main'])
    assert callable(ns['extract_period_from_filename'])
    for handler in ns['logger'].handlers[:]:
        handler.close()
        ns['logger'].removeHandler(handler)


@pytest.mark.parametrize('estado,motivo,ok', [
    ('cargado', 'COMMIT confirmado; 1 filas', True),
    ('omitido', 'nombre ya existente en SQL', True),
    ('omitido', 'periodo ya existente en SQL', True),
    ('omitido', 'sin filas válidas', False),
    ('pendiente', 'sin COMMIT confirmado', False),
    ('error', 'falló', False),
])
def test_evalua_resultado_real_del_motor_y_filtra_archivos(area, monkeypatch, estado, motivo, ok):
    import resumen_archivos
    chosen = area / 'anualidad202611.uno'
    other = area / 'anualidad202610.uno'
    chosen.write_text('x')
    other.write_text('x')
    ns = dict(logger=logging.getLogger('lote_test'),
              extract_period_from_filename=lambda name: name[-10:-4],
              list_txt_files=lambda folder: [chosen, other])
    def main():
        assert ns['CURRENT_PERIOD_OVERRIDE'] == '202611'
        assert ns['LOAD_ALL_PERIODS'] is False
        assert ns['list_txt_files'](area) == [chosen]
        summary = resumen_archivos.ResumenArchivos()
        summary.archivos[chosen.name] = (estado, motivo)
    ns['main'] = main
    monkeypatch.setattr(lote, 'cargar_motor', lambda path: ns)
    item = dict(ruta='test.ipynb', periodo='202611', carpeta=str(area), archivos=[str(chosen)])
    if ok:
        assert lote.ejecutar_proceso(ROOT, item)['estado'] == 'correcto'
    else:
        with pytest.raises(RuntimeError):
            lote.ejecutar_proceso(ROOT, item)


def test_motor_que_captura_error_no_se_presenta_como_exitoso(area, monkeypatch):
    logger = logging.getLogger('lote_error_capturado')
    ns = dict(logger=logger, main=lambda: logger.error('Error SQL capturado'))
    monkeypatch.setattr(lote, 'cargar_motor', lambda path: ns)
    with pytest.raises(RuntimeError, match='Error SQL capturado'):
        lote.ejecutar_proceso(ROOT, dict(ruta='test', periodo='202611', carpeta=str(area), archivos=[]))


@pytest.mark.parametrize('periodo,meses,esperado', [
    ('202612', 1, '202701'), ('202701', -1, '202612'), ('202712', 1, '202801')])
def test_cambio_de_anio(periodo, meses, esperado):
    assert lote.mover_periodo(periodo, meses) == esperado


def test_solo_avanza_tras_once_confirmados_y_espera_enero(area, capsys):
    folders = entradas(area)
    path = area / 'estado.json'
    llamados = []
    def ejecutar(root, item):
        llamados.append(item['ruta'])
        return dict(estado='correcto', motivo='COMMIT simulado')
    assert lote.ejecutar_lote(ROOT, '202612', '202611', folders, ejecutar=ejecutar, estado_path=path) == 0
    state = lote.leer_estado(path)
    assert state['periodo_proceso'] == '202701'
    assert state['periodos']['202612']['completo'] is True
    assert len(state['periodos']['202612']['procesos']) == 11
    result = json.loads(capsys.readouterr().out.split('CRUCES_RESULTADO ')[-1])
    assert result['siguiente_periodo'] == '202701'
    # El estado guardado manda aunque el invocador conserve los valores anteriores.
    assert lote.ejecutar_lote(ROOT, '202612', '202611', folders, ejecutar=ejecutar, estado_path=path) == 0
    result = json.loads(capsys.readouterr().out.split('CRUCES_RESULTADO ')[-1])
    assert result['espera_periodo'] and not result['correcto']
    assert 'Aún no es el período' in result['mensaje']
    assert len(llamados) == 11
    assert lote.leer_estado(path)['periodo_proceso'] == '202701'
    # Al llegar enero se usan diciembre para históricos, sin saltar meses.
    lote.ejecutar_lote(ROOT, '202612', '202611', folders, solo_revisar=True,
                      estado_path=path, hoy='202701')
    result = json.loads(capsys.readouterr().out.split('CRUCES_RESULTADO ')[-1])
    assert not result['espera_periodo']
    assert [i['periodo'] for i in result['procesos']] == [
        '202701' if i in (0, 1, 2, 9) else '202612' for i in range(11)]
    assert lote.leer_estado(path)['periodo_proceso'] == '202701'


def test_reintenta_pendientes_y_omite_confirmados_incluyendo_cod51(area, capsys):
    folders = entradas(area)
    path = area / 'estado.json'
    missing = Path(folders['anualidad_bac_sonda']) / 'anualidad202612.uno'
    missing.unlink()
    llamados = []
    def ejecutar(root, item):
        llamados.append(item['ruta'])
        return dict(estado='correcto', motivo='COMMIT simulado')
    assert lote.ejecutar_lote(ROOT, '202612', '202611', folders, ejecutar=ejecutar, estado_path=path) == 1
    assert lote.leer_estado(path)['periodo_proceso'] == '202612'
    assert len(llamados) == 10
    capsys.readouterr()
    missing.write_text('YA DISPONIBLE', encoding='utf-8')
    assert lote.ejecutar_lote(ROOT, '202612', '202611', folders, ejecutar=ejecutar, estado_path=path) == 0
    assert len(llamados) == 11
    assert llamados.count('cod51/cod51_respuestas_txt.ipynb') == 1
    assert 'Sin archivos nuevos; carga confirmada' in capsys.readouterr().out
    assert lote.leer_estado(path)['periodo_proceso'] == '202701'


def test_interrupcion_conserva_progreso_y_detecta_fuente_modificada(area):
    folders = entradas(area)
    path = area / 'estado.json'
    count = []
    def interrumpir(root, item):
        count.append(item['ruta'])
        if len(count) == 4:
            raise KeyboardInterrupt()
        return dict(estado='correcto', motivo='COMMIT simulado')
    with pytest.raises(KeyboardInterrupt):
        lote.ejecutar_lote(ROOT, '202612', '202611', folders, ejecutar=interrumpir, estado_path=path)
    state = lote.leer_estado(path)
    assert state['periodo_proceso'] == '202612'
    assert len(state['periodos']['202612']['procesos']) == 3
    changed = Path(folders['potenciales_sonda']) / 'penspotben202612.uno'
    changed.write_text('CONTENIDO MODIFICADO', encoding='utf-8')
    pendientes = []
    def terminar(root, item):
        pendientes.append(item['ruta'])
        return dict(estado='correcto', motivo='COMMIT simulado')
    lote.ejecutar_lote(ROOT, '202612', '202611', folders, ejecutar=terminar, estado_path=path)
    assert len(pendientes) == 9  # Ocho pendientes y uno modificado.
    assert 'sonda/potenciales_sonda.ipynb' in pendientes
    assert lote.leer_estado(path)['periodo_proceso'] == '202701'


def test_revision_no_avanza_ni_crea_estado(area):
    path = area / 'estado.json'
    assert lote.ejecutar_lote(ROOT, '202612', '202611', entradas(area),
                             solo_revisar=True, estado_path=path) == 0
    assert not path.exists()


def test_estado_danado_se_conserva_y_se_detiene(area):
    path = area / 'estado.json'
    original = '{JSON incompleto'
    path.write_text(original, encoding='utf-8')
    with pytest.raises(ValueError, match='seguimiento mensual'):
        lote.ejecutar_lote(ROOT, '202612', '202611', estado_path=path)
    assert path.read_text(encoding='utf-8') == original


def test_mes_futuro_no_carga_aunque_esten_los_once_archivos(area, capsys):
    folders = entradas(area)
    for proceso, nombre in zip(lote.PROCESOS, NOMBRES):
        if not proceso.sonda_o_taps:
            (Path(folders[Path(proceso.ruta).stem]) / f'{nombre}202612.uno').write_text('DICIEMBRE', encoding='utf-8')
    def prohibido(*a, **k):
        raise AssertionError('No corresponde cargar el mes futuro')
    path = area / 'estado.json'
    assert lote.ejecutar_lote(ROOT, '202701', '202612', folders, ejecutar=prohibido,
                             estado_path=path, hoy='202612') == 0
    result = json.loads(capsys.readouterr().out.split('CRUCES_RESULTADO ')[-1])
    assert result['espera_periodo'] and not result['correcto']
    assert all(i['estado'] == 'disponible' for i in result['procesos'])
    assert lote.leer_estado(path)['periodo_proceso'] == '202701'


def test_cambio_destino_revalida_cargas_y_no_reutiliza_confirmaciones(area, monkeypatch):
    folders = entradas(area)
    path = area / 'estado.json'
    missing = Path(folders['anualidad_bac_sonda']) / 'anualidad202612.uno'
    missing.unlink()
    called = []
    config = dict(SQL_TABLE_DB_HOST='localhost', SQL_TABLE_DB_PORT='5432',
                  SQL_TABLE_DB_NAME='destino_uno', SQL_TABLE_DB_USER='demo')
    monkeypatch.setattr(lote, 'get_database_config', lambda: config)
    def ejecutar(root, item):
        called.append(item['ruta'])
        return dict(estado='correcto', motivo='COMMIT simulado')
    lote.ejecutar_lote(ROOT, '202612', '202611', folders, ejecutar=ejecutar, estado_path=path)
    assert len(called) == 10
    config['SQL_TABLE_DB_NAME'] = 'otro_destino'
    missing.write_text('LISTO', encoding='utf-8')
    lote.ejecutar_lote(ROOT, '202612', '202611', folders, ejecutar=ejecutar, estado_path=path)
    assert len(called) == 21
    assert lote.leer_estado(path)['periodo_proceso'] == '202701'
