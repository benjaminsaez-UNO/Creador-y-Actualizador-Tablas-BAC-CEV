"""Probar el botón de revisión con QProcess; nunca ejecutar cargas SQL."""
from pathlib import Path
import json
import os
import sys
from datetime import datetime
import nbformat

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'motor'), str(ROOT)]
os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtCore import QEventLoop, QProcess, QTimer
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication
from src.sql_table_creator_ui import app as ui
from actualizacion_cruces import guardar_estado, mes_actual, mover_periodo


def main():
    output = ROOT / 'outputs/actualizacion_cruces'
    output.mkdir(parents=True, exist_ok=True)
    os.environ['PANEL_LOGS_ROOT'] = str(ROOT / 'logs/MANTENIMIENTO/pruebas_interfaz' / datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    ui.CONFIG_FILE = output / 'gui_preferencias.json'
    ui.CONFIG_FILE.write_text(json.dumps({'cruces_sonda': '202612'}), encoding='utf-8')
    ui.get_database_config = lambda: dict(
        SQL_TABLE_DB_HOST='127.0.0.1', SQL_TABLE_DB_PORT='5432',
        SQL_TABLE_DB_NAME='prueba_sin_sql', SQL_TABLE_DB_USER='demo', SQL_TABLE_DB_PASSWORD='demo')
    def unexpected_warning(*args):
        raise RuntimeError(args[2])
    ui.QMessageBox.warning = unexpected_warning
    app = QApplication([])
    for name in ('segoeui.ttf', 'segoeuib.ttf', 'consola.ttf'):
        QFontDatabase.addApplicationFont(str(Path(os.environ['WINDIR']) / 'Fonts' / name))
    window = ui.MainWindow()
    window.python_input.setText(str(Path(os.environ['LOCALAPPDATA']) / 'UnoAFP/PanelSQL/runtime/python.exe'))
    window.resize(1120, 760)
    window.show()
    app.processEvents()
    loop = QEventLoop()
    window.runner.finished.connect(loop.quit)
    window.runner.errorOccurred.connect(loop.quit)
    QTimer.singleShot(30000, loop.quit)
    window.batch_check_button.click()
    if window.runner.state() != QProcess.ProcessState.NotRunning:
        loop.exec()
    app.processEvents()
    summary = window.summary_output.toPlainText()
    (output / 'gui_resumen.txt').write_text(summary, encoding='utf-8')
    (output / 'gui_consola.txt').write_text(window.console_output.toPlainText(), encoding='utf-8')
    window.grab().save(str(output / 'revision_en_panel.png'))
    assert window.runner.state() == QProcess.ProcessState.NotRunning, 'La revisión no terminó.'
    assert 'sin SQL' in summary, summary
    assert 'Potenciales SONDA' in summary and 'COD51 Respuestas TXT' in summary
    assert 'Histórico TAPS | 202612' in summary
    assert window.batch_run_button.isEnabled()
    assert window.output_tabs.currentWidget() == window.summary_output
    first_record = window.run_record
    first_files = {p: p.read_bytes() for p in (first_record.log, first_record.consola,
        first_record.log.with_suffix('.json'), first_record.log.with_suffix('.resumen.txt'))}
    # Segunda prueba: reejecución autorizada, mes siguiente aún no habilitado.
    futuro = mover_periodo(mes_actual(), 1)
    window.batch_state_path = output / 'espera_qa' / 'cruces_estado.json'
    guardar_estado(window.batch_state_path, dict(
        version=1, periodo_proceso=futuro, periodos={},
        ultima_ejecucion=dict(periodo=mes_actual(), estado='completo')))
    advertencias = []
    pregunta_original = ui.QMessageBox.question
    def confirmar(*args):
        advertencias.append(args[2])
        return ui.QMessageBox.StandardButton.Yes
    ui.QMessageBox.question = confirmar
    try:
        QTimer.singleShot(30000, loop.quit)
        window.batch_run_button.click()
        if window.runner.state() != QProcess.ProcessState.NotRunning:
            loop.exec()
        app.processEvents()
    finally:
        ui.QMessageBox.question = pregunta_original
    summary = window.summary_output.toPlainText()
    assert 'EN ESPERA DEL PERÍODO' in summary and 'No se ejecutó SQL' in summary, summary
    assert len(advertencias) == 1 and futuro in advertencias[0]
    assert window.batch_sonda_input.text() == futuro
    assert window.batch_history_input.text() == mover_periodo(futuro, -1)
    assert window.run_record.log != first_record.log
    assert all(path.read_bytes() == data for path, data in first_files.items())
    window.grab().save(str(output / 'espera_en_panel.png'))
    (output / 'gui_resumen_espera.txt').write_text(summary, encoding='utf-8')
    # Notebook inventado: comprobar nbconvert, guardado por corrida y fuente intacta.
    source = output / 'notebook_sintetico.ipynb'
    nbformat.write(nbformat.v4.new_notebook(cells=[nbformat.v4.new_code_cell(
        "print('PRUEBA_HISTORIAL_SIN_SQL')\n2 + 2")]), source)
    original = source.read_bytes()
    os.environ['JUPYTER_PATH'] = str(Path(os.environ['LOCALAPPDATA']) / 'UnoAFP/PanelSQL/jupyter')
    os.environ['JUPYTER_CONFIG_DIR'] = str(output / 'jupyter_config')
    os.environ['JUPYTER_RUNTIME_DIR'] = str(output / 'jupyter_runtime')
    window.current_task = ui.NotebookTask(source, 'Prueba sin SQL', 'no_sql', 'no_sql',
                                         str(output), output / 'no_utilizado.log', 'Notebook sintético')
    QTimer.singleShot(60000, loop.quit)
    window.run_selected()
    if window.runner.state() != QProcess.ProcessState.NotRunning:
        loop.exec()
    app.processEvents()
    assert window.runner.state() == QProcess.ProcessState.NotRunning
    executed = window.run_record.log.with_suffix('.ipynb')
    assert executed.is_file(), window.console_output.toPlainText()
    result = nbformat.read(executed, as_version=4)
    assert any('PRUEBA_HISTORIAL_SIN_SQL' in str(o) for c in result.cells for o in c.get('outputs', []))
    assert source.read_bytes() == original
    assert window.run_record.log.with_suffix('.fuente.ipynb').read_bytes() == original
    report = dict(prueba='Botón Revisar archivos con QProcess y runtime portable',
                  sin_carga_sql=True, estado='OK', periodo_taps='202612',
                  advertencia_repeticion=True, espera_periodo=futuro,
                  historial_dos_ejecuciones=True,
                  notebook_sintetico_ejecutado_y_fuente_conservada=True,
                  ancho=window.width(), alto=window.height())
    (output / 'verificacion_gui.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True))
    window.close()


if __name__ == '__main__':
    main()
