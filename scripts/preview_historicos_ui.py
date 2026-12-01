import sys as _sys_rutas
from pathlib import Path as _Path_rutas
_raiz_rutas = _Path_rutas(__file__).resolve().parents[1]
_sys_rutas.path.insert(0, str(_raiz_rutas))
_sys_rutas.path.insert(0, str(_raiz_rutas / 'motor'))
from rutas_proyecto import notebook_path
"""Renderiza la GUI con credenciales ficticias en dos tamaños, sin conexiones."""
from pathlib import Path
import sys
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication
from src.sql_table_creator_ui import app as ui

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'outputs/sql_qa'
OUT.mkdir(parents=True,exist_ok=True)
demo = {'SQL_TABLE_DB_HOST':'Servidor PostgreSQL','SQL_TABLE_DB_PORT':'5432',
        'SQL_TABLE_DB_NAME':'staging','SQL_TABLE_DB_USER':'usuario_demo','SQL_TABLE_DB_PASSWORD':'clave_demo'}
app = QApplication([])
app.setStyle('Fusion')
# El backend offscreen de Qt no enumera fuentes Windows en este entorno.
# Sólo el render de prueba registra los archivos; la aplicación nativa usa sus fuentes normales.
for filename in ['segoeui.ttf','segoeuib.ttf','consola.ttf']:
    path = Path('C:/Windows/Fonts')/filename
    if path.is_file():
        QFontDatabase.addApplicationFont(str(path))
with patch.object(ui,'CONFIG_FILE',OUT/'config_preview_no_guardar.json'),patch.object(ui,'get_database_config',lambda:demo):
    window = ui.MainWindow()
    for i in range(window.task_list.count()):
        if window.task_list.item(i).data(Qt.ItemDataRole.UserRole).path.stem=='historico_pafe':
            window.task_list.setCurrentRow(i)
            break
    window.show()
    for width,height in [(1320,860),(1120,760)]:
        window.resize(width,height)
        app.processEvents()
        assert window.history_controls.isVisible()
        for widget in [window.host_input,window.password_input,window.history_mode,window.run_button]:
            assert widget.height()>=widget.minimumSizeHint().height()
            assert widget.visibleRegion().boundingRect().height()==widget.height()
        window.output_tabs.setCurrentWidget(window.console_output)
        window.console_output.setPlainText('Histórico PAFE preparado.\nDestino: sbox_sopben.hist_pafe\nSeleccione el modo y pulse Ejecutar histórico para cargar.\nLa conexión de esta vista es ficticia; no se ejecutó una carga.')
        app.processEvents()
        assert window.grab().save(str(OUT/f'interfaz_pafe_{width}x{height}.png'))
        window.output_tabs.setCurrentWidget(window.history_settings_tab)
        app.processEvents()
        assert window.grab().save(str(OUT/f'configuracion_pafe_{width}x{height}.png'))
    window.close()
print('Previews verificados: 1320x860 y 1120x760; credenciales ficticias.')
