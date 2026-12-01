from rutas_proyecto import notebook_path, renamed_stem
"""Verificación de integración de la GUI sin iniciar procesos ni conexiones."""
import json
from unittest.mock import patch

import pytest
from PySide6.QtCore import QProcess
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication
from pathlib import Path

from src.sql_table_creator_ui import app as ui
from test_historicos_pafe import area


def fake_config():
    return {'SQL_TABLE_DB_HOST':'localhost','SQL_TABLE_DB_PORT':'5432',
            'SQL_TABLE_DB_NAME':'pruebas','SQL_TABLE_DB_USER':'usuario_demo',
            'SQL_TABLE_DB_PASSWORD':'clave_demo_no_real'}


@pytest.fixture
def window(area,monkeypatch):
    app = QApplication.instance() or QApplication(['prueba'])
    app.setStyle('Fusion')
    if 'Segoe UI' not in QFontDatabase.families():
        for filename in ['segoeui.ttf','segoeuib.ttf','consola.ttf']:
            QFontDatabase.addApplicationFont(str(Path('C:/Windows/Fonts')/filename))
    monkeypatch.setattr(ui,'CONFIG_FILE',area/'ui.json')
    monkeypatch.setenv('PANEL_LOGS_ROOT', str(area / 'logs'))
    monkeypatch.setattr(ui,'get_database_config',fake_config)
    monkeypatch.setattr(ui, 'mes_actual', lambda: '202612')
    def unexpected_warning(*args):
        raise AssertionError(args[2])
    monkeypatch.setattr(ui.QMessageBox, 'warning', unexpected_warning)
    w = ui.MainWindow()
    yield w
    w.log_timer.stop()
    w.close()
    w.deleteLater()
    app.processEvents()


def select(w,stem):
    for i in range(w.task_list.count()):
        item = w.task_list.item(i)
        if item.data(ui.Qt.ItemDataRole.UserRole).path.stem==renamed_stem(stem):
            w.task_list.setCurrentRow(i)
            return
    raise AssertionError(stem)


def test_private_runtime_overrides_previously_saved_interpreter(window, monkeypatch):
    ui.CONFIG_FILE.write_text(json.dumps({'python_path':'C:/OtroUsuario/Anaconda/python.exe'}),encoding='utf-8')
    monkeypatch.setenv('PANEL_PYTHON','C:/EntornoLocal/PanelSQL/runtime/python.exe')
    assert window.load_config()['python_path']=='C:/EntornoLocal/PanelSQL/runtime/python.exe'


def test_both_historical_tasks_have_sql_metadata(window):
    for stem,table in [('historico_pafe','hist_pafe'),('historico_modpafe','hist_modpafe')]:
        select(window,stem)
        assert window.current_task.schema=='sbox_sopben'
        assert window.current_task.table==table
        assert window.history_table_input.text()==table
        assert window.output_tabs.isTabVisible(window.history_tab_index)
        assert window.history_sql_check.isChecked()
        assert not window.inplace_check.isEnabled()
    select(window,'hist_bac')
    assert not window.output_tabs.isTabVisible(window.history_tab_index)
    assert not window.inplace_check.isEnabled()


def test_history_runner_uses_cli_and_secrets_only_in_environment(window,monkeypatch):
    select(window,'historico_pafe')
    captured = []
    monkeypatch.setattr(window.runner,'start',lambda *args:captured.append(args))
    window.history_mode.setCurrentIndex(window.history_mode.findData('solo_sql'))
    window.run_selected()
    assert len(captured)==1
    python,args = captured[0]
    assert any(a.endswith('historicos_cli.py') for a in args)
    assert '--solo-sql' in args
    assert 'clave_demo_no_real' not in ' '.join(args)
    assert window.runner.processEnvironment().value('SQL_TABLE_DB_PASSWORD')=='clave_demo_no_real'


def test_local_mode_and_actualized_excel_arguments(window):
    select(window,'historico_modpafe')
    window.history_mode.setCurrentIndex(window.history_mode.findData('actualizar_excel'))
    window.history_sql_check.setChecked(False)
    args = window.history_arguments()
    assert '--solo-local' in args and 'actualizar_excel' in args
    assert args[args.index('--table')+1]=='hist_modpafe'


def test_history_migrates_empty_portable_output_and_passes_shared_path(window, area, monkeypatch):
    project = area/'compartido/Proyecto'
    work = area/'local/trabajo'
    monkeypatch.setenv('PANEL_SOURCE_PROJECT_ROOT', str(project))
    monkeypatch.setattr(ui, 'PROJECT_ROOT', work)
    for stem, kind in [('historico_pafe', 'pafe'), ('historico_modpafe', 'modpafe')]:
        window.config[f'history_{kind}_output'] = str(work/'outputs/historicos_pafe')
        select(window, stem)
        expected = str(project/'outputs/historicos_pafe')
        assert window.history_output_input.text() == expected
        args = window.history_arguments()
        assert args[args.index('--output-dir')+1] == expected
        assert window.config[f'history_{kind}_output'] == expected


def test_recreation_mode_is_explicit_and_not_persisted_as_default(window):
    select(window,'historico_pafe')
    window.history_mode.setCurrentIndex(window.history_mode.findData('recrear_sql'))
    args = window.history_arguments()
    assert '--solo-sql' in args and '--recrear-sql-con-respaldo' in args
    assert window.config['history_pafe_mode']=='solo_sql'
    assert window.history_sql_check.isChecked() and not window.history_sql_check.isEnabled()


def test_summary_requires_real_sql_commit(window):
    select(window,'historico_pafe')
    window.read_new_log_text = lambda:''
    result = {'estado':'COMMIT','destino':'sbox_sopben.hist_pafe','insertadas':3,
              'actualizadas':2,'omitidas':8,'filas_despues':13,'carga_id':'prueba'}
    window.console_output.setPlainText('SQL_RESULTADO '+json.dumps(result)+'\nFin ETL status=OK\n')
    summary = window.build_execution_summary(0,QProcess.ExitStatus.NormalExit)
    assert 'COMMIT PostgreSQL confirmado' in summary
    assert 'Filas actualizadas (derivadas): 2' in summary
    assert 'Estado proceso: OK' in summary
    failed = window.build_execution_summary(1,QProcess.ExitStatus.NormalExit)
    assert 'Estado proceso: Con error' in failed and 'COMMIT PostgreSQL confirmado' not in failed


@pytest.mark.parametrize('stem',['hist_vejez','hist_invalidez'])
def test_benefits_run_with_live_cli_and_log(window,monkeypatch,stem):
    select(window,stem)
    assert not window.inplace_check.isEnabled()
    captured = []
    monkeypatch.setattr(window.runner,'start',lambda *args:captured.append(args))
    window.run_selected()
    _,args = captured[0]
    assert any(a.endswith('historicos_beneficios.py') for a in args)
    assert '--log-file' in args and '--input-folder' in args
    assert args[args.index('--kind')+1] == stem.removeprefix('hist_')
    assert 'nbconvert' not in args


def test_benefits_live_progress_and_file_summary(window):
    select(window,'hist_vejez')
    window.read_new_log_text = lambda:''
    window.append_console("PROGRESO_SQL 8 9\n")
    assert window.progress.maximum()==9 and window.progress.value()==8
    window.append_console("Fin ETL status=OK\nArchivos encontrados: 9\nArchivos procesados: 1\n"
                          "Archivos omitidos: 8\nFilas insertadas: 42\n"
                          "Archivos cargados (COMMIT): ['BASE_OCTUBRE_2026.xlsx']\n"
                          "Archivos omitidos (ya existentes): ['BASE_SEPTIEMBRE_2026.xlsx']\n")
    summary=window.build_execution_summary(0,QProcess.ExitStatus.NormalExit)
    assert 'Archivos cargados: BASE_OCTUBRE_2026.xlsx' in summary
    assert 'Omitidos: BASE_SEPTIEMBRE_2026.xlsx' in summary
    assert 'Omitidos: 8' not in summary


def test_structured_files_override_guessed_loaded_names(window):
    window.read_new_log_text = lambda: ''
    details = [{'archivo': 'nuevo.txt', 'estado': 'pendiente', 'motivo': 'sin COMMIT confirmado'},
               {'archivo': 'anterior.txt', 'estado': 'omitido', 'motivo': 'período ya existente en SQL'}]
    window.console_output.setPlainText('Leyendo archivo nuevo.txt\nARCHIVOS_RESULTADO '
                                      + json.dumps(details) + '\nFin ETL status=ERROR\n')
    summary = window.build_execution_summary(1, QProcess.ExitStatus.NormalExit)
    assert 'Cargados (COMMIT): 0' in summary
    assert 'nuevo.txt | sin COMMIT confirmado' in summary
    assert 'anterior.txt | período ya existente en SQL' in summary


@pytest.mark.parametrize('solo_revisar', [True, False])
def test_cruces_ejecuta_lote_con_periodos_y_credenciales_en_entorno(window, monkeypatch, solo_revisar):
    captured = []
    monkeypatch.setattr(window.runner, 'start', lambda *args: captured.append(args))
    window.batch_sonda_input.setText('202612')
    window.batch_history_input.setText('202611')
    window.run_cruces(solo_revisar)
    assert len(captured) == 1
    _, args = captured[0]
    assert args[1].endswith('actualizacion_cruces.py')
    assert args[args.index('--sonda') + 1] == '202612'
    assert args[args.index('--historicos') + 1] == '202611'
    assert args[args.index('--estado') + 1] == str(window.batch_state_path)
    assert window.batch_sonda_input.isReadOnly() and window.batch_history_input.isReadOnly()
    assert ('--revisar' in args) == solo_revisar
    assert 'clave_demo_no_real' not in ' '.join(args)
    assert window.runner.processEnvironment().value('SQL_TABLE_DB_PASSWORD') == 'clave_demo_no_real'
    assert window.batch_active and window.execution_log_path() == window.batch_log_path


def test_cruces_resume_faltantes_en_pantalla_y_no_asume_carga(window):
    window.batch_active = True
    item = dict(proceso='Potenciales SONDA', periodo='202612', estado='faltante',
                motivo='No hay TXT compatible', carpeta='carpeta_demo')
    window.read_new_log_text = lambda: 'CRUCES_RESULTADO ' + json.dumps(
        dict(correcto=False, solo_revisar=True, procesos=[item]))
    summary = window.build_execution_summary(1, QProcess.ExitStatus.NormalExit)
    assert 'INCOMPLETO' in summary and 'Potenciales SONDA' in summary
    assert '202612' in summary and 'sin SQL' in summary
    assert 'carpeta_demo' in summary
    window.append_console('PROGRESO_SQL 400 500\nPROGRESO_CRUCES 3 11\n')
    assert window.progress.maximum() == 11 and window.progress.value() == 3
    window.read_new_log_text = lambda: ''
    assert 'interrumpida o sin resultado' in window.build_execution_summary(1, QProcess.ExitStatus.CrashExit)


def test_cruces_muestra_fallo_inmediato_de_arranque_y_detiene_temporizador(window, monkeypatch):
    def failed_start(*args):
        window.runner.errorOccurred.emit(QProcess.ProcessError.FailedToStart)
    monkeypatch.setattr(window.runner, 'start', failed_start)
    window.run_cruces(solo_revisar=True)
    assert not window.log_timer.isActive()
    assert 'No se pudo iniciar Python' in window.summary_output.toPlainText()
    assert window.batch_controls.isEnabled()
    assert window.output_tabs.currentWidget() == window.summary_output


def estado_enero(window):
    import actualizacion_cruces as lote
    state = dict(version=1, periodo_proceso='202701', periodos={'202612': {'completo': True}},
                 ultima_ejecucion=dict(periodo='202612', estado='completo'))
    lote.guardar_estado(window.batch_state_path, state)
    return state


def test_repeticion_advierte_y_permite_cancelar_sin_cargar(window, monkeypatch):
    estado_enero(window)
    original = window.batch_state_path.read_bytes()
    calls = []
    avisos = []
    def cancelar(*args):
        avisos.append(args[2])
        return ui.QMessageBox.StandardButton.No
    monkeypatch.setattr(ui.QMessageBox, 'question', cancelar)
    monkeypatch.setattr(window.runner, 'start', lambda *args: calls.append(args))
    window.run_cruces()
    assert not calls and len(avisos) == 1
    assert '202701' in avisos[0] and 'Aún no corresponde' in avisos[0]
    assert window.batch_state_path.read_bytes() == original
    assert window.batch_sonda_input.text() == '202701'
    assert window.batch_history_input.text() == '202612'


def test_repeticion_confirmada_usa_mes_pendiente_guardado(window, monkeypatch):
    estado_enero(window)
    calls = []
    monkeypatch.setattr(ui.QMessageBox, 'question', lambda *args: ui.QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(window.runner, 'start', lambda *args: calls.append(args))
    window.run_cruces()
    args = calls[0][1]
    assert args[args.index('--sonda') + 1] == '202701'
    assert args[args.index('--historicos') + 1] == '202612'


def test_al_terminar_refresca_mes_automatico_y_muestra_espera(window):
    estado_enero(window)
    window.batch_active = True
    window.read_new_log_text = lambda: 'CRUCES_RESULTADO ' + json.dumps(dict(
        correcto=False, solo_revisar=False, espera_periodo=True, procesos=[],
        mensaje='Aún no es el período para actualizar 202701. No se ejecutó SQL.'))
    window.on_finished(0, QProcess.ExitStatus.NormalExit)
    assert window.batch_sonda_input.text() == '202701'
    assert window.batch_history_input.text() == '202612'
    assert window.config['cruces_sonda'] == '202701'
    assert 'EN ESPERA DEL PERÍODO' in window.summary_output.toPlainText()
    assert 'En espera' in window.statusBar().currentMessage()
    assert window.progress.value() == 0


def test_reseleccionar_proceso_abre_su_ultimo_log_y_conserva_la_fuente(window, monkeypatch):
    select(window, 'hist_bac')
    source = window.current_task.path
    before = source.read_bytes()
    starts = []
    monkeypatch.setattr(window.runner, 'start', lambda *args: starts.append(args))
    window.run_selected()
    first = window.run_record
    first.log.write_text('PRIMERA CORRIDA', encoding='utf-8')
    window.log_timer.stop()
    select(window, 'hist_cev')
    select(window, 'hist_bac')
    assert window.execution_log_path() == first.log
    window.run_selected()
    assert window.run_record.log != first.log
    assert first.log.read_text(encoding='utf-8') == 'PRIMERA CORRIDA'
    assert source.read_bytes() == before
    assert '--inplace' not in starts[-1][1]
    assert '--output-dir' in starts[-1][1]


def test_historial_registra_destino_configurado_en_historia(window, monkeypatch):
    select(window, 'historico_pafe')
    window.history_table_input.setText('hist_pafe_destino_prueba')
    monkeypatch.setattr(window.runner, 'start', lambda *args: None)
    window.run_selected()
    metadata = json.loads(window.run_record.log.with_suffix('.json').read_text(encoding='utf-8'))
    assert metadata['destino'].endswith('.hist_pafe_destino_prueba')
