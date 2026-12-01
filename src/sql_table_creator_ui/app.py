from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from ast import literal_eval
from dataclasses import dataclass, replace
from pathlib import Path
from rutas_proyecto import renamed_stem
from rutas_datos import resolve_shared_path, shared_path, source_project_root, history_output_path
from actualizacion_cruces import leer_estado, mes_actual, mover_periodo
from historial_logs import RegistroEjecucion, raiz_logs, ultimo_log

from db_config import (
    get_database_config, save_database_config, validate_database_config,
)

from PySide6.QtCore import QProcess, QProcessEnvironment, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QProgressBar,
    QScrollArea,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


PROJECT_ROOT = Path(os.environ.get('PANEL_PROJECT_ROOT', str(Path(__file__).resolve().parents[2])))
CONFIG_FILE = Path(os.environ['PANEL_USER_DIR']) / '.sql_table_ui.json' if os.environ.get('PANEL_USER_DIR') else PROJECT_ROOT / '.sql_table_ui.json'
DEFAULT_PYTHON = Path(os.environ['PANEL_PYTHON']) if os.environ.get('PANEL_PYTHON') else PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
if not DEFAULT_PYTHON.exists():
    DEFAULT_PYTHON = Path(r"C:\ProgramData\anaconda3\python.exe")
LOGO_PATH = PROJECT_ROOT / "assets" / "brand" / "logo_uno.png"
HISTORY_KINDS = {renamed_stem("historico_pafe"): "pafe", renamed_stem("historico_modpafe"): "modpafe"}
BENEFIT_KINDS = {renamed_stem("hist_vejez"): "vejez", renamed_stem("hist_invalidez"): "invalidez"}
HISTORY_SOURCE = shared_path('Archivos históricos/APS')

# Paleta compartida con la interfaz BAC/CEV.
UNO_PURPLE = "#64458B"
PURPLE_HOVER = "#533574"
CYAN = "#0086A8"
WINDOW_BG = "#F3F5F8"
PANEL_BG = "#FFFFFF"
BORDER = "#D5DBE4"
TEXT = "#263244"
WHITE = "#FFFFFF"
TEXT_MUTED = "#5F6B7A"
CONSOLE_BG = "#F8FAFC"

### OPCI?N 1: CLARA CORPORATIVA (inactiva).
### SIDEBAR_BG = WHITE
### SIDEBAR_TEXT = TEXT
### SIDEBAR_MUTED = TEXT_MUTED
### SIDEBAR_BORDER = BORDER

# OPCI?N 2: MIXTA (activa), igual que en BAC/CEV.
# Para usar la opci?n clara, comenta estas cuatro asignaciones
# y quita el prefijo ### de las cuatro asignaciones de la opci?n 1.
SIDEBAR_BG = "#242331"
SIDEBAR_TEXT = "#FFFFFF"
SIDEBAR_MUTED = "#D4D5E0"
SIDEBAR_BORDER = "#343344"


@dataclass(frozen=True)
class NotebookTask:
    path: Path
    title: str
    schema: str
    table: str
    input_folder: str
    log_path: Path
    description: str


def _first_match(patterns: list[str], text: str, default: str = "-") -> str:
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return match.group(1).strip()
    return default


def _read_notebook_text(path: Path) -> tuple[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return "", ""

    chunks: list[str] = []
    markdown: list[str] = []
    for cell in data.get("cells", []):
        source = "".join(cell.get("source", []))
        chunks.append(source)
        if cell.get("cell_type") == "markdown" and source.strip():
            markdown.append(source.strip())
    return "\n".join(chunks), "\n\n".join(markdown[:2])


def _extract_log_path(notebook_path: Path, notebook_text: str) -> Path:
    log_file = _first_match([r"LOG_FILE\s*=\s*r?[\"']([^\"']+)"], notebook_text, default="")
    if not log_file:
        return notebook_path.with_suffix(".log")

    log_path = Path(log_file)
    if log_path.is_absolute():
        return log_path
    return ultimo_log(notebook_path.stem, PROJECT_ROOT / log_path)


def _unique_preserving_order(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value.strip() for value in values if value.strip()))


def _format_name_list(names: list[str], limit: int = 10) -> str:
    if not names:
        return "-"
    sample = ", ".join(names[:limit])
    extra = "" if len(names) <= limit else f" y {len(names) - limit} mas"
    return f"{sample}{extra}"


def _parse_file_list(text: str) -> list[str]:
    value = text.strip()
    if not value:
        return []
    try:
        parsed = literal_eval(value)
    except (SyntaxError, ValueError):
        parsed = None
    if isinstance(parsed, list):
        return [str(item).strip() for item in parsed if str(item).strip()]
    return [item.strip().strip("'\"[]") for item in value.split(",") if item.strip().strip("'\"[]")]


def _extract_loaded_file_names(text: str) -> list[str]:
    names = re.findall(
        r"\|\s+(?!Tabla\b|Nulos\b|Fin\b)([A-Za-z0-9][^\s|:]+?\.(?:uno|txt|fap|csv|xlsx|xls|dat))\s+->\s+\d+\s+filas",
        text,
        flags=re.IGNORECASE,
    )
    names.extend(
        re.findall(
            r"^\s*(?!\d{4}-\d{2}-\d{2}\b)([^:\r\n]+?\.(?:uno|txt|fap|csv|xlsx|xls|dat)):\s*periodo\s+\d{6}\s*\|\s*filas\s+\d+",
            text,
            flags=re.IGNORECASE | re.MULTILINE,
        )
    )
    loaded_list_lines = re.findall(
        r"Archivos cargados[^:]*:\s*(.+)",
        text,
        flags=re.IGNORECASE,
    )
    for line in loaded_list_lines:
        names.extend(_parse_file_list(line))
    return _unique_preserving_order(names)


def discover_notebooks(root: Path) -> list[NotebookTask]:
    tasks: list[NotebookTask] = []
    for path in sorted((root / 'procesos').rglob("*.ipynb"), key=lambda item: item.name.lower()):
        if path.stem.lower().startswith(("rccrp", "rembsp")):
            continue
        if path.name.startswith(".") or path.stem.endswith('_ejecutado'):
            continue

        text, markdown = _read_notebook_text(path)
        schema = _first_match([r"DB_SCHEMA\s*=\s*[\"']([^\"']+)"], text)
        table = _first_match(
            [
                r"TARGET_TABLE\s*=\s*[\"']([^\"']+)",
                r"HIST_TABLE\s*=\s*[\"']([^\"']+)",
                r"LOG_TABLE\s*=\s*[\"']([^\"']+)",
            ],
            text,
        )
        input_folder = _first_match([r"INPUT_FOLDER\s*=\s*r?[\"']([^\"']+)"], text)
        if input_folder != '-':
            input_folder = str(resolve_shared_path(input_folder, anchor=root))
        if path.stem in HISTORY_KINDS:
            input_folder = str(HISTORY_SOURCE)
        description = markdown.splitlines()[0] if markdown else "Notebook de carga SQL"
        tasks.append(
            NotebookTask(
                path=path,
                title=path.stem.replace("_", " ").replace("-", " ").title(),
                schema=schema,
                table=table,
                input_folder=input_folder,
                log_path=_extract_log_path(path, text),
                description=description,
            )
        )
    return tasks


class NotebookRunner(QProcess):
    output_received = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.readyReadStandardOutput.connect(self._read_output)

    def _read_output(self) -> None:
        data = bytes(self.readAllStandardOutput()).decode("utf-8", errors="replace")
        if data:
            self.output_received.emit(data)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Creacion de Tablas SQL")
        if LOGO_PATH.exists():
            self.setWindowIcon(QIcon(str(LOGO_PATH)))
        self.resize(1320, 860)
        self.setMinimumSize(1120, 760)
        self.tasks = discover_notebooks(PROJECT_ROOT)
        self.current_task: NotebookTask | None = None
        self.batch_active = False
        self.batch_log_path = ultimo_log('actualizacion_cruces', PROJECT_ROOT / 'logs' / 'actualizacion_cruces.log')
        self.run_record = None
        self.stop_requested = False
        self.batch_state_path = CONFIG_FILE.parent / 'cruces_estado.json'
        self.run_log_start_chars = 0  # Offset en bytes del log al iniciar.
        self.log_read_offset = 0
        self.run_started_at = 0.0
        self.last_activity_at = 0.0
        self.last_stage = "Preparando ejecución"
        self.runner = NotebookRunner(self)
        self.runner.output_received.connect(self.append_console)
        self.runner.started.connect(self.on_started)
        self.runner.finished.connect(self.on_finished)
        self.runner.errorOccurred.connect(self.on_process_error)
        self.log_timer = QTimer(self)
        self.log_timer.setInterval(1500)
        self.log_timer.timeout.connect(self.refresh_log)
        self.config = self.load_config()

        self._build_actions()
        self._build_ui()
        self._apply_style()
        self.populate_tasks()
        self.statusBar().showMessage(f"{len(self.tasks)} notebooks detectados")

    def load_config(self) -> dict[str, object]:
        if CONFIG_FILE.exists():
            try:
                values = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                if os.environ.get('PANEL_PYTHON'):
                    values['python_path'] = os.environ['PANEL_PYTHON']
                return values
            except Exception:
                pass
        python_path = str(DEFAULT_PYTHON if DEFAULT_PYTHON.exists() else Path(sys.executable))
        return {"python_path": python_path}

    def save_config(self) -> None:
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(self.config, indent=2), encoding="utf-8")

    def _build_actions(self) -> None:
        refresh = QAction("Actualizar", self)
        refresh.triggered.connect(self.reload_tasks)
        self.menuBar().addAction(refresh)
        history = QAction('Historial de logs', self)
        history.triggered.connect(self.open_log_history)
        self.menuBar().addAction(history)

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(12)

        header = QHBoxLayout()
        logo = QLabel()
        logo.setObjectName("BrandLogo")
        logo.setFixedSize(190, 84)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if LOGO_PATH.exists():
            pixmap = QPixmap(str(LOGO_PATH))
            logo.setPixmap(pixmap.scaled(190, 84, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            logo.setText("UNO")
        header.addWidget(logo)

        title_box = QVBoxLayout()
        title = QLabel("Creacion y actualizacion de Tablas SQL")
        title.setObjectName("Title")
        subtitle = QLabel("Panel de ejecucion para notebooks ETL hacia PostgreSQL")
        subtitle.setObjectName("Subtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box, 1)

        self.python_input = QLineEdit(self.config.get("python_path", ""))
        self.python_input.setPlaceholderText("Ruta a python.exe")
        self.python_input.editingFinished.connect(self.update_python_path)
        browse_python = QToolButton()
        browse_python.setText("...")
        browse_python.setToolTip("Buscar python.exe")
        browse_python.clicked.connect(self.choose_python)
        python_box = QHBoxLayout()
        python_box.addWidget(QLabel("Python"))
        python_box.addWidget(self.python_input)
        python_box.addWidget(browse_python)
        header.addLayout(python_box, 1)
        outer.addLayout(header)

        splitter = QSplitter()
        splitter.setOrientation(Qt.Orientation.Horizontal)

        left = QFrame()
        left.setObjectName("SidePanel")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(12, 12, 12, 12)
        left_layout.setSpacing(10)

        search_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filtrar notebooks")
        self.search_input.textChanged.connect(self.populate_tasks)
        search_row.addWidget(self.search_input)
        left_layout.addLayout(search_row)

        self.task_list = QListWidget()
        self.task_list.itemSelectionChanged.connect(self.on_task_selected)
        left_layout.addWidget(self.task_list, 1)

        self.inplace_check = QCheckBox("Conservar cada ejecución en el historial")
        self.inplace_check.setChecked(True)
        self.inplace_check.setEnabled(False)
        left_layout.addWidget(self.inplace_check)
        splitter.addWidget(left)

        right = QWidget()
        right.setObjectName("Workspace")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(14, 0, 0, 0)
        right_layout.setSpacing(10)

        top_panels = QHBoxLayout()
        top_panels.setSpacing(12)

        summary = QGroupBox("Resumen")
        grid = QGridLayout(summary)
        self.name_value = QLabel("-")
        self.table_value = QLabel("-")
        self.schema_value = QLabel("-")
        self.input_value = QLabel("-")
        self.log_value = QLabel("-")
        for label in [self.name_value, self.table_value, self.schema_value, self.input_value, self.log_value]:
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setWordWrap(True)
        grid.addWidget(QLabel("Proceso"), 0, 0)
        grid.addWidget(self.name_value, 0, 1)
        grid.addWidget(QLabel("Tabla"), 1, 0)
        grid.addWidget(self.table_value, 1, 1)
        grid.addWidget(QLabel("Esquema"), 2, 0)
        grid.addWidget(self.schema_value, 2, 1)
        grid.addWidget(QLabel("Input"), 3, 0)
        input_row = QHBoxLayout()
        input_row.addWidget(self.input_value, 1)
        self.input_folder_button = QPushButton('Carpeta...')
        self.input_folder_button.clicked.connect(self.choose_input_folder)
        input_row.addWidget(self.input_folder_button)
        grid.addLayout(input_row, 3, 1)
        grid.addWidget(QLabel("Log"), 4, 0)
        grid.addWidget(self.log_value, 4, 1)
        grid.setColumnStretch(1, 1)
        top_panels.addWidget(summary, 2)

        credentials = QGroupBox("Conexion PostgreSQL compartida")
        credentials_layout = QGridLayout(credentials)
        credentials_layout.setVerticalSpacing(6)
        connection = get_database_config()
        self.host_input = QLineEdit(connection["SQL_TABLE_DB_HOST"])
        self.port_input = QLineEdit(connection["SQL_TABLE_DB_PORT"])
        self.database_input = QLineEdit(connection["SQL_TABLE_DB_NAME"])
        self.user_input = QLineEdit()
        self.user_input.setPlaceholderText("Usuario PostgreSQL")
        self.user_input.setText(connection["SQL_TABLE_DB_USER"])
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Clave PostgreSQL")
        self.password_input.setText(connection["SQL_TABLE_DB_PASSWORD"])
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        for row, (label, field) in enumerate([
            ("Servidor", self.host_input), ("Puerto", self.port_input),
            ("Base de datos", self.database_input), ("Usuario", self.user_input),
            ("Clave", self.password_input),
        ]):
            field.setMinimumHeight(36)
            credentials_layout.addWidget(QLabel(label), row, 0)
            credentials_layout.addWidget(field, row, 1)
        self.save_credentials_button = QPushButton("Guardar en .env")
        self.save_credentials_button.setMinimumHeight(38)
        self.save_credentials_button.clicked.connect(self.save_connection)
        self.save_credentials_button.setToolTip("Guarda la conexion para todos los notebooks. Archivo local de texto plano, excluido de Git.")
        credentials_layout.addWidget(self.save_credentials_button, 5, 1)
        top_panels.addWidget(credentials, 1)
        right_layout.addLayout(top_panels)

        self.history_controls = QWidget()
        history_row = QHBoxLayout(self.history_controls)
        history_row.setContentsMargins(0, 0, 0, 0)
        self.history_mode = QComboBox()
        self.history_mode.setMinimumHeight(36)
        for label, value in [("Usar histórico guardado", "auto"),
                             ("Incorporar Excel actualizado", "actualizar_excel"),
                             ("Sólo subir a PostgreSQL", "solo_sql"),
                             ("Recrear tabla SQL con respaldo", "recrear_sql"),
                             ("Reconstruir desde Excel", "reconstruir")]:
            self.history_mode.addItem(label, value)
        self.history_sql_check = QCheckBox("Cargar PostgreSQL")
        self.history_sql_check.setChecked(True)
        self.history_mode.currentIndexChanged.connect(self.on_history_mode_changed)
        self.history_config_button = QPushButton("Configurar fuentes y destino")
        self.history_config_button.clicked.connect(lambda: self.output_tabs.setCurrentWidget(self.history_settings_tab))
        history_row.addWidget(self.history_mode, 1)
        history_row.addWidget(self.history_sql_check)
        history_row.addWidget(self.history_config_button)
        right_layout.addWidget(self.history_controls)
        self.history_controls.hide()

        self.batch_controls = QGroupBox('Actualizar tablas para cruces automáticos · TXT')
        batch_layout = QGridLayout(self.batch_controls)
        self.batch_sonda_input = QLineEdit()
        self.batch_history_input = QLineEdit()
        try:
            self.refresh_cruces_periods()
        except (OSError, ValueError) as error:
            self.batch_sonda_input.setPlaceholderText('Revisar estado')
            self.batch_sonda_input.setToolTip(str(error))
        for field in (self.batch_sonda_input, self.batch_history_input):
            field.setMaxLength(6)
            field.setMaximumWidth(100)
            field.setReadOnly(True)
        batch_layout.addWidget(QLabel('Mes del proceso'), 0, 0)
        batch_layout.addWidget(self.batch_sonda_input, 0, 1)
        batch_layout.addWidget(QLabel('Históricos y COD51'), 0, 2)
        batch_layout.addWidget(self.batch_history_input, 0, 3)
        self.batch_check_button = QPushButton('Revisar archivos')
        self.batch_check_button.clicked.connect(lambda: self.run_cruces(solo_revisar=True))
        self.batch_run_button = QPushButton('Actualizar las 11 tablas')
        self.batch_run_button.clicked.connect(lambda: self.run_cruces(solo_revisar=False))
        batch_layout.addWidget(self.batch_check_button, 0, 4)
        batch_layout.addWidget(self.batch_run_button, 0, 5)
        hint = QLabel('SONDA y TAPS usan el mes del proceso; los demás, el anterior. Al completar las 11 tablas avanza automáticamente.\n'
                      'Conserva pendientes y avisa al reintentar. Si aún no llega el mes, revisa archivos sin cargar SQL.')
        hint.setWordWrap(True)
        batch_layout.addWidget(hint, 1, 0, 1, 6)
        right_layout.addWidget(self.batch_controls)

        controls = QHBoxLayout()
        self.run_button = QPushButton("Ejecutar")
        self.run_button.setObjectName("RunButton")
        self.run_button.clicked.connect(self.run_selected)
        self.stop_button = QPushButton("Detener")
        self.stop_button.setObjectName("StopButton")
        self.stop_button.clicked.connect(self.stop_runner)
        self.stop_button.setEnabled(False)
        self.open_notebook_button = QPushButton("Abrir notebook")
        self.open_notebook_button.clicked.connect(self.open_notebook)
        self.open_log_button = QPushButton("Abrir log")
        self.open_log_button.clicked.connect(self.open_log)
        controls.addWidget(self.run_button)
        controls.addWidget(self.stop_button)
        controls.addStretch(1)
        controls.addWidget(self.open_notebook_button)
        controls.addWidget(self.open_log_button)
        right_layout.addLayout(controls)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        right_layout.addWidget(self.progress)

        self.output_tabs = QTabWidget()
        self.console_output = QPlainTextEdit()
        self.console_output.setReadOnly(True)
        self.console_output.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.console_output.setFont(QFont("Consolas", 10))
        self.summary_output = QPlainTextEdit()
        self.summary_output.setReadOnly(True)
        self.summary_output.setFont(QFont("Consolas", 10))
        self.log_output = QPlainTextEdit()
        self.log_output.setReadOnly(True)
        self.log_output.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.log_output.setFont(QFont("Consolas", 10))
        self.details_output = QTextEdit()
        self.details_output.setReadOnly(True)
        self.output_tabs.addTab(self.console_output, "Consola")
        self.output_tabs.addTab(self.summary_output, "Resumen")
        self.output_tabs.addTab(self.log_output, "Log")
        self.output_tabs.addTab(self.details_output, "Detalle")
        self.history_settings_tab = QScrollArea()
        self.history_settings_tab.setWidgetResizable(True)
        history_form = QWidget()
        history_grid = QGridLayout(history_form)
        history_hint = QLabel("PAFE/MODPAFE: configura las fuentes, la carpeta de históricos y el destino SQL. Las credenciales son las de la conexión compartida.")
        history_hint.setWordWrap(True)
        history_grid.addWidget(history_hint, 0, 0, 1, 3)
        self.history_excel_input = QLineEdit()
        self.history_txt_input = QLineEdit()
        self.history_output_input = QLineEdit()
        for row, (label, field, selection) in enumerate([
            ("Excel inicial / actualizado", self.history_excel_input, "excel"),
            ("Carpeta TXT", self.history_txt_input, "txt"),
            ("Salida de históricos", self.history_output_input, "output"),
        ], 1):
            field.setMinimumHeight(36)
            browse = QToolButton()
            browse.setText("...")
            browse.setToolTip(f"Seleccionar {label}")
            browse.clicked.connect(lambda checked=False, value=selection: self.choose_history_path(value))
            history_grid.addWidget(QLabel(label), row, 0)
            history_grid.addWidget(field, row, 1)
            history_grid.addWidget(browse, row, 2)
        self.history_schema_input = QLineEdit()
        self.history_table_input = QLineEdit()
        for row, (label, field) in enumerate([("Esquema SQL", self.history_schema_input),
                                             ("Tabla SQL", self.history_table_input)], 4):
            field.setMinimumHeight(36)
            history_grid.addWidget(QLabel(label), row, 0)
            history_grid.addWidget(field, row, 1, 1, 2)
        history_grid.setColumnStretch(1, 1)
        history_grid.setRowStretch(6, 1)
        self.history_settings_tab.setWidget(history_form)
        self.history_tab_index = self.output_tabs.addTab(self.history_settings_tab, "Configuración PAFE")
        self.output_tabs.setTabVisible(self.history_tab_index, False)
        right_layout.addWidget(self.output_tabs, 8)

        splitter.addWidget(right)
        splitter.setSizes([290, 1030])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        outer.addWidget(splitter, 1)
        self.setCentralWidget(root)
        self.setStatusBar(QStatusBar())

    def _apply_style(self) -> None:
        paleta = QPalette()
        for rol, color in (
            (QPalette.Window, WINDOW_BG), (QPalette.WindowText, TEXT),
            (QPalette.Base, WHITE), (QPalette.AlternateBase, WINDOW_BG),
            (QPalette.Text, TEXT), (QPalette.Button, WHITE),
            (QPalette.ButtonText, TEXT), (QPalette.Highlight, UNO_PURPLE),
            (QPalette.HighlightedText, WHITE), (QPalette.ToolTipBase, WHITE),
            (QPalette.ToolTipText, TEXT), (QPalette.PlaceholderText, TEXT_MUTED),
        ):
            paleta.setColor(rol, QColor(color))
        paleta.setColor(QPalette.Disabled, QPalette.Text, QColor(TEXT_MUTED))
        paleta.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(TEXT_MUTED))
        self.setPalette(paleta)
        self.setStyleSheet(
            f"""
            QWidget {{
                color: {TEXT};
                font-family: "Segoe UI";
                font-size: 13px;
            }}
            QMainWindow, QWidget#Root {{
                background: {WINDOW_BG};
            }}
            QLabel, QCheckBox, QWidget#Workspace, QTabWidget, QTabBar {{
                background: transparent;
            }}
            #BrandLogo {{
                background: transparent;
                border: none;
            }}
            #Title {{
                font-size: 24px;
                font-weight: 700;
                color: {TEXT};
            }}
            #Subtitle {{
                color: {TEXT_MUTED};
            }}
            QFrame#SidePanel {{
                background: {SIDEBAR_BG};
                border: 1px solid {SIDEBAR_BORDER};
                border-radius: 8px;
            }}
            QFrame#SidePanel QCheckBox {{
                color: {SIDEBAR_MUTED};
            }}
            QGroupBox, QPlainTextEdit, QTextEdit, QListWidget, QLineEdit {{
                background: {PANEL_BG};
                border: 1px solid {BORDER};
                border-radius: 5px;
            }}
            QGroupBox {{
                margin-top: 8px;
                padding: 12px;
                font-weight: 600;
                color: {TEXT};
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
                color: {TEXT};
            }}
            QListWidget {{
                background: {SIDEBAR_BG};
                color: {SIDEBAR_TEXT};
                border-color: {SIDEBAR_BORDER};
                outline: none;
            }}
            QListWidget::item {{
                padding: 9px;
                border-radius: 4px;
                border-left: 3px solid transparent;
            }}
            QListWidget::item:hover {{
                background: {SIDEBAR_BORDER};
            }}
            QListWidget::item:selected {{
                background: {UNO_PURPLE};
                color: {WHITE};
                border-left-color: {CYAN};
            }}
            QPushButton, QToolButton {{
                background: {WHITE};
                color: {TEXT};
                border: 1px solid {BORDER};
                border-radius: 5px;
                padding: 8px 12px;
                font-weight: 600;
            }}
            QPushButton:hover, QToolButton:hover {{
                background: #F1EDF6;
                border-color: {UNO_PURPLE};
                color: {UNO_PURPLE};
            }}
            QPushButton:pressed, QToolButton:pressed {{
                background: #E5DCEE;
            }}
            QPushButton:focus, QToolButton:focus {{
                border: 2px solid {CYAN};
                padding: 7px 11px;
            }}
            QPushButton#RunButton {{
                background: {UNO_PURPLE};
                border-color: {UNO_PURPLE};
                color: {WHITE};
            }}
            QPushButton#RunButton:hover {{
                background: {PURPLE_HOVER};
                border-color: {PURPLE_HOVER};
            }}
            QPushButton#RunButton:pressed {{
                background: #44265F;
            }}
            QPushButton#RunButton:focus {{
                border: 2px solid {CYAN};
            }}
            QPushButton#StopButton {{
                color: #A32D40;
                border-color: #DAB7BF;
            }}
            QPushButton#StopButton:hover {{
                background: #FBECEF;
                border-color: #A32D40;
            }}
            QPushButton:disabled, QToolButton:disabled,
            QPushButton#RunButton:disabled, QPushButton#StopButton:disabled {{
                background: #E9EDF2;
                border-color: {BORDER};
                color: {TEXT_MUTED};
            }}
            QLineEdit {{
                padding: 7px;
                background: {WHITE};
                color: {TEXT};
                selection-background-color: {UNO_PURPLE};
                selection-color: {WHITE};
            }}
            QLineEdit:focus {{
                border-color: {CYAN};
            }}
            QLineEdit:disabled {{
                background: #EEF1F5;
                color: {TEXT_MUTED};
            }}
            QPlainTextEdit, QTextEdit {{
                background: {CONSOLE_BG};
                color: {TEXT};
                selection-background-color: {UNO_PURPLE};
                selection-color: {WHITE};
                padding: 8px;
            }}
            QPlainTextEdit {{
                font-family: Consolas;
            }}
            QTabWidget::pane {{
                border: none;
                border-top: 1px solid {BORDER};
                top: -1px;
            }}
            QTabBar::tab {{
                background: #EEF1F5;
                color: {TEXT_MUTED};
                border: 1px solid {BORDER};
                border-bottom: 2px solid {BORDER};
                padding: 8px 14px;
                margin-right: 4px;
            }}
            QTabBar::tab:hover {{
                background: #E9E4F0;
                color: {UNO_PURPLE};
            }}
            QTabBar::tab:selected {{
                background: {WHITE};
                color: {UNO_PURPLE};
                border-bottom: 2px solid {UNO_PURPLE};
                font-weight: 600;
            }}
            QCheckBox {{
                spacing: 8px;
            }}
            QCheckBox::indicator {{
                width: 15px;
                height: 15px;
            }}
            QCheckBox::indicator:focus {{
                border: 1px solid {CYAN};
            }}
            QProgressBar {{
                border: 1px solid {BORDER};
                border-radius: 4px;
                text-align: center;
                background: #E8EDF3;
                color: {TEXT};
                height: 20px;
            }}
            QProgressBar::chunk {{
                background: #A9DCE9;
                border-radius: 3px;
            }}
            QStatusBar, QMenuBar, QMenu {{
                background: {WINDOW_BG};
                color: {TEXT_MUTED};
            }}
            QMenuBar::item:selected, QMenu::item:selected {{
                background: {UNO_PURPLE};
                color: {WHITE};
            }}
            QSplitter::handle {{
                background: {WINDOW_BG};
            }}
            QToolTip {{
                background: {WHITE};
                color: {TEXT};
                border: 1px solid {BORDER};
                padding: 6px;
            }}
            """
        )

    def populate_tasks(self) -> None:
        selected = self.current_task.path.name if self.current_task else None
        query = self.search_input.text().strip().lower() if hasattr(self, "search_input") else ""
        self.task_list.clear()
        for task in self.tasks:
            haystack = " ".join([task.path.name, task.title, task.table, task.schema]).lower()
            if query and query not in haystack:
                continue
            item = QListWidgetItem(f"{task.title}\n{task.schema}.{task.table}")
            item.setData(Qt.ItemDataRole.UserRole, task)
            item.setSizeHint(QSize(260, 48))
            self.task_list.addItem(item)
            if selected == task.path.name:
                item.setSelected(True)
        if self.task_list.count() and not self.task_list.selectedItems():
            self.task_list.setCurrentRow(0)

    def reload_tasks(self) -> None:
        self.tasks = discover_notebooks(PROJECT_ROOT)
        self.populate_tasks()
        self.statusBar().showMessage("Lista actualizada", 4000)

    def on_task_selected(self) -> None:
        if self.runner.state() != QProcess.ProcessState.NotRunning:
            return
        items = self.task_list.selectedItems()
        if not items:
            return
        self.batch_active = False
        self.run_record = None
        self.current_task = items[0].data(Qt.ItemDataRole.UserRole)
        self.current_task = replace(self.current_task,
            log_path=ultimo_log(self.current_task.path.stem, self.current_task.log_path))
        override = self.config.get('input_folders', {}).get(self.current_task.path.stem)
        if override:
            self.current_task = replace(self.current_task, input_folder=str(resolve_shared_path(override)))
        task = self.current_task
        self.name_value.setText(task.path.name)
        self.table_value.setText(task.table)
        self.schema_value.setText(task.schema)
        self.input_value.setText(task.input_folder)
        self.log_value.setText(str(task.log_path))
        self.configure_history_task(task)
        self.details_output.setMarkdown(
            f"### {task.title}\n\n"
            f"**Notebook:** `{task.path.name}`\n\n"
            f"**Destino:** `{task.schema}.{task.table}`\n\n"
            f"**Entrada:** `{task.input_folder}`\n\n"
            f"{task.description}"
        )
        self.refresh_log()

    def choose_input_folder(self) -> None:
        if not self.current_task or self.runner.state() != QProcess.ProcessState.NotRunning:
            return
        if self.current_task.path.stem in HISTORY_KINDS:
            self.statusBar().showMessage('Configura el Excel y los TXT en la pestaña del histórico.', 6000)
            return
        folder = QFileDialog.getExistingDirectory(self, 'Carpeta de entrada del proceso', self.current_task.input_folder)
        if folder:
            self.config.setdefault('input_folders', {})[self.current_task.path.stem] = folder
            self.save_config()
            self.on_task_selected()

    def configure_history_task(self, task: NotebookTask) -> None:
        kind = HISTORY_KINDS.get(task.path.stem)
        self.history_controls.setVisible(kind is not None)
        self.output_tabs.setTabVisible(self.history_tab_index, kind is not None)
        if not kind:
            self.run_button.setText("Ejecutar")
            benefit_history = task.path.stem in BENEFIT_KINDS
            self.inplace_check.setEnabled(False)
            self.inplace_check.setToolTip(
                "Vejez/invalidez usa el motor compartido con salida en vivo; no reescribe el notebook."
                if benefit_history else "Cada ejecución conserva su notebook y logs en el historial; la fuente se mantiene."
            )
            return
        self.run_button.setText("Ejecutar histórico")
        self.inplace_check.setEnabled(False)
        self.inplace_check.setToolTip("PAFE/MODPAFE ejecuta su motor de consola y registra el progreso en el log; no reescribe el notebook.")
        prefix = f"history_{kind}_"
        filename = "Histórico PAFE.xlsx" if kind == "pafe" else "Histórico MODPAFE.xlsx"
        defaults = {"excel": str(HISTORY_SOURCE / filename),
                    "txt": str(source_project_root() / "entradas" / kind),
                    "output": str(source_project_root() / "outputs/historicos_pafe"),
                    "schema": task.schema if task.schema != "-" else "sbox_sopben",
                    "table": task.table if task.table != "-" else f"hist_{kind}"}
        for key, field in self.history_fields().items():
            value = self.config.get(prefix + key, defaults[key])
            if key == 'output':
                value = history_output_path(value, kind=kind, work_root=PROJECT_ROOT)
            elif key in {'excel', 'txt'}:
                value = resolve_shared_path(value)
            field.setText(str(value))
        self.history_sql_check.setChecked(bool(self.config.get(prefix + "sql", True)))
        mode = str(self.config.get(prefix + "mode", "auto"))
        index = self.history_mode.findData(mode)
        self.history_mode.setCurrentIndex(max(index, 0))
        self.on_history_mode_changed()

    def history_fields(self) -> dict[str, QLineEdit]:
        return {"excel": self.history_excel_input, "txt": self.history_txt_input,
                "output": self.history_output_input, "schema": self.history_schema_input,
                "table": self.history_table_input}

    def on_history_mode_changed(self) -> None:
        only_sql = self.history_mode.currentData() in {"solo_sql", "recrear_sql"}
        if only_sql:
            self.history_sql_check.setChecked(True)
        self.history_sql_check.setEnabled(not only_sql)

    def choose_history_path(self, selection: str) -> None:
        field = self.history_fields()[selection]
        if selection == "excel":
            path, _ = QFileDialog.getOpenFileName(self, "Seleccionar Excel histórico", field.text(), "Excel (*.xlsx *.xlsm)")
        else:
            path = QFileDialog.getExistingDirectory(self, "Seleccionar carpeta", field.text())
        if path:
            field.setText(path)

    def history_arguments(self) -> list[str]:
        from historicos_sql import validate_identifier
        kind = HISTORY_KINDS[self.current_task.path.stem]
        values = {key: field.text().strip() for key, field in self.history_fields().items()}
        for key in ['excel', 'txt', 'output']:
            values[key] = str(resolve_shared_path(values[key]))
        if not all(values.values()):
            raise ValueError("Completa las rutas, el esquema y la tabla en Configuración PAFE.")
        validate_identifier(values["schema"])
        validate_identifier(values["table"])
        mode = self.history_mode.currentData()
        args = ["-u", str(PROJECT_ROOT / "motor" / "historicos_cli.py"), "--tipo", kind,
                "--excel", values["excel"], "--txt-dir", values["txt"],
                "--output-dir", values["output"], "--schema", values["schema"], "--table", values["table"]]
        if mode in {"solo_sql", "recrear_sql"}:
            args.append("--solo-sql")
            if mode == "recrear_sql":
                args.append("--recrear-sql-con-respaldo")
        else:
            args.extend(["--modo", mode])
            if not self.history_sql_check.isChecked():
                args.append("--solo-local")
        prefix = f"history_{kind}_"
        self.config.update({prefix + key: value for key, value in values.items()})
        # No recordar recreación como opción por defecto de la próxima carga.
        self.config[prefix + "mode"] = "solo_sql" if mode == "recrear_sql" else mode
        self.config[prefix + "sql"] = self.history_sql_check.isChecked()
        return args

    def update_python_path(self) -> None:
        self.config["python_path"] = self.python_input.text().strip()
        self.save_config()

    def choose_python(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Seleccionar python.exe", str(PROJECT_ROOT), "Python (*.exe);;Todos (*.*)")
        if path:
            self.python_input.setText(path)
            self.update_python_path()

    def append_console(self, text: str) -> None:
        if self.run_record is not None:
            self.run_record.escribir(text)
        if text.strip():
            self.last_activity_at = time.monotonic()
            self.last_stage = text.strip().splitlines()[-1][:250]
        self.console_output.moveCursor(self.console_output.textCursor().MoveOperation.End)
        self.console_output.insertPlainText(text)
        self.console_output.ensureCursorVisible()
        pattern = r"PROGRESO_CRUCES (\d+) (\d+)" if self.batch_active else r"PROGRESO_SQL (\d+) (\d+)"
        progress = re.findall(pattern, self.console_output.toPlainText()[-2000:])
        if progress:
            done, total = map(int, progress[-1])
            self.progress.setRange(0, max(total, 1))
            self.progress.setValue(done)

    def execution_log_path(self) -> Path | None:
        return self.batch_log_path if self.batch_active else (self.current_task.log_path if self.current_task else None)

    def read_current_log_text(self) -> str:
        path = self.execution_log_path()
        if path is None or not path.exists():
            return ""
        return path.read_text(encoding="utf-8", errors="replace")

    def read_new_log_text(self) -> str:
        path = self.execution_log_path()
        if path is None or not path.exists():
            return ""
        with path.open("rb") as handle:
            if path.stat().st_size >= self.run_log_start_chars:
                handle.seek(self.run_log_start_chars)
            return handle.read().decode("utf-8", errors="replace")

    def build_execution_summary(self, exit_code: int, exit_status: QProcess.ExitStatus) -> str:
        if self.batch_active:
            text = self.read_new_log_text()
            matches = re.findall(r'^CRUCES_RESULTADO (.+)$', text, re.MULTILINE)
            if not matches:
                return ('Actualización para cruces interrumpida o sin resultado.\n'
                        'Revisar el log: pueden existir cargas confirmadas antes de detener.\n'
                        f'Log: {self.batch_log_path}')
            result = json.loads(matches[-1])
            lines = ['Revisión de archivos (sin SQL)' if result['solo_revisar'] else 'Actualización de tablas para cruces',
                     'COMPLETO' if result['correcto'] and exit_code == 0 and exit_status == QProcess.ExitStatus.NormalExit
                     else 'INCOMPLETO: revisar faltantes o errores']
            if result.get('espera_periodo'):
                lines[1] = 'EN ESPERA DEL PERÍODO · sin carga SQL'
            if result.get('mensaje'):
                lines.append(result['mensaje'])
            for item in result['procesos']:
                lines.append(f'\n[{item["estado"].upper()}] {item["proceso"]} | {item["periodo"]}\n{item["motivo"]}')
                lines.append(f'Carpeta: {item["carpeta"]}')
            lines.append(f'\nLog: {self.batch_log_path}')
            return '\n'.join(lines)
        log_text = self.read_new_log_text()
        console_text = self.console_output.toPlainText()
        text = f"{console_text}\n{log_text}"
        normalized = text.lower()

        file_details = None
        for payload in re.findall(r'ARCHIVOS_RESULTADO ([^\r\n]+)', text):
            try:
                candidate = json.loads(payload)
                if isinstance(candidate, list) and all(
                        isinstance(item, dict) and {'archivo', 'estado', 'motivo'} <= item.keys()
                        for item in candidate):
                    file_details = candidate
            except (ValueError, TypeError):
                continue

        def file_summary() -> str:
            if file_details is None:
                return ''
            lines = ['Detalle de archivos de esta ejecución:']
            for state, label in [('cargado', 'Cargados (COMMIT)'), ('omitido', 'Omitidos'),
                                 ('error', 'Con error'), ('pendiente', 'Pendientes (sin COMMIT)')]:
                items = [item for item in file_details if item['estado'] == state]
                lines.append(f'{label}: {len(items)}')
                lines.extend(f"  {item['archivo']} | {item['motivo']}" for item in items)
            return '\n'.join(lines) + '\n'

        status_matches = re.findall(r"Fin ETL status=([A-Z]+)", text)
        etl_status = status_matches[-1] if status_matches else "-"
        process_ok = exit_code == 0 and exit_status == QProcess.ExitStatus.NormalExit
        sql_lines = re.findall(r"^SQL_RESULTADO (.+)$", text, flags=re.MULTILINE)
        if sql_lines and process_ok and etl_status != "ERROR":
            try:
                result = json.loads(sql_lines[-1])
            except (ValueError, TypeError):
                result = None
            if result and result.get("estado") == "COMMIT":
                summary = ("\n--- Resumen de ejecución ---\nEstado proceso: OK\nEstado ETL: OK\n"
                        f"Destino: {result['destino']}\nCOMMIT PostgreSQL confirmado\n"
                        f"Filas insertadas: {result['insertadas']}\n"
                        f"Filas actualizadas (derivadas): {result['actualizadas']}\n"
                        f"Filas omitidas: {result['omitidas']}\n"
                        f"Total de filas SQL: {result['filas_despues']}\n"
                        f"Identificador de carga: {result['carga_id']}\n")
                if result.get('tabla_respaldo'):
                    summary += f"Tabla anterior conservada: {result['tabla_respaldo']}\n"
                return summary + file_summary()

        def last_number(label: str) -> str | None:
            matches = re.findall(rf"{label}\s*:\s*([\d.]+)", text, flags=re.IGNORECASE)
            return matches[-1] if matches else None

        files_found = last_number("archivos encontrados")
        files_processed = last_number("archivos procesados")
        files_skipped = last_number("archivos omitidos")
        if file_details is not None:
            files_found = str(len(file_details))
            files_processed = str(sum(item['estado'] == 'cargado' for item in file_details))
            files_skipped = str(sum(item['estado'] == 'omitido' for item in file_details))
        rows_inserted = last_number("filas insertadas")
        rows_deleted = last_number("filas eliminadas previas")
        if rows_deleted is None:
            rows_deleted = last_number("filas borradas")

        unique_runs = last_number("run unicos") or last_number("rut unicos")
        unique_run_list: list[str] = []
        unique_run_matches = re.findall(
            r"RUN unicos archivo\s*:\s*(.+)",
            text,
            flags=re.IGNORECASE,
        )
        for line in unique_run_matches:
            unique_run_list.extend(_parse_file_list(line))
        unique_run_list = _unique_preserving_order(unique_run_list)

        skipped_names = re.findall(r"se omite archivo\s+([^.\n]+(?:\.[A-Za-z0-9]+)?)", text, flags=re.IGNORECASE)
        skipped_list_lines = re.findall(
            r"Archivos omitidos[^:]*:\s*(.+)",
            text,
            flags=re.IGNORECASE,
        )
        for line in skipped_list_lines:
            if not line.strip().isdigit():
                skipped_names.extend(_parse_file_list(line))
        skipped_names = _unique_preserving_order(skipped_names)

        loaded_names = _extract_loaded_file_names(text)

        no_new_data = (
            "sin archivos nuevos" in normalized
            or "sin periodos nuevos" in normalized
            or (rows_inserted == "0" and files_skipped not in {None, "0"})
        )
        updated = (
            "carga exitosa" in normalized
            or "carga historica exitosa" in normalized
            or (rows_inserted not in {None, "0"})
        )

        if not process_ok or etl_status == "ERROR":
            result = "Finalizo con errores. Revisa la pestana Log."
        elif no_new_data:
            result = "No habia nada nuevo que subir."
        elif updated:
            result = "Se actualizo la tabla con datos nuevos."
        else:
            result = "Ejecucion finalizada; no se detecto una carga nueva en el log."

        lines = [
            "",
            "--- Resumen de ejecucion ---",
            f"Estado proceso: {'OK' if process_ok else 'Con error'}",
            f"Estado ETL: {etl_status}",
            f"Resultado: {result}",
        ]
        if files_found is not None:
            lines.append(f"Archivos encontrados: {files_found}")
        if files_processed is not None:
            lines.append(f"Archivos procesados: {files_processed}")
        if files_skipped is not None:
            lines.append(f"Archivos omitidos: {files_skipped}")
        if rows_deleted is not None:
            lines.append(f"Filas borradas: {rows_deleted}")
        if rows_inserted is not None:
            lines.append(f"Filas insertadas: {rows_inserted}")
        if unique_runs is not None:
            lines.append(f"RUN unicos: {unique_runs}")
        if unique_run_list:
            lines.append(f"RUN archivo: {_format_name_list(unique_run_list, limit=20)}")
        if loaded_names and file_details is None:
            lines.append(f"Archivos cargados: {_format_name_list(loaded_names)}")
        if skipped_names and file_details is None:
            lines.append(f"Omitidos: {_format_name_list(skipped_names, limit=8)}")
        return "\n".join(lines) + "\n" + file_summary()

    def connection_values(self) -> dict[str, str]:
        return {
            "SQL_TABLE_DB_HOST": self.host_input.text().strip(),
            "SQL_TABLE_DB_PORT": self.port_input.text().strip(),
            "SQL_TABLE_DB_NAME": self.database_input.text().strip(),
            "SQL_TABLE_DB_USER": self.user_input.text().strip(),
            "SQL_TABLE_DB_PASSWORD": self.password_input.text(),
        }

    def save_connection(self) -> None:
        try:
            save_database_config(self.connection_values())
        except (ValueError, OSError):
            QMessageBox.warning(self, "Conexion sin guardar", "Revisa los campos, el puerto (1 a 65535) y los permisos de escritura del .env.")
            return
        self.statusBar().showMessage("Conexion guardada en .env para todos los notebooks", 6000)

    def refresh_cruces_periods(self) -> dict:
        state = leer_estado(self.batch_state_path, self.config.get('cruces_sonda') or mes_actual())
        self.batch_sonda_input.setText(state['periodo_proceso'])
        self.batch_history_input.setText(mover_periodo(state['periodo_proceso'], -1))
        return state

    def run_cruces(self, solo_revisar: bool = False) -> None:
        if self.runner.state() != QProcess.ProcessState.NotRunning:
            return
        try:
            state = self.refresh_cruces_periods()
            sonda = state['periodo_proceso']
            historicos = mover_periodo(sonda, -1)
            if not solo_revisar and sonda <= mes_actual():
                validate_database_config(self.connection_values())
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, 'Configuración incompleta', str(error))
            return
        if not solo_revisar and state.get('ultima_ejecucion'):
            anterior = state['ultima_ejecucion']
            mensaje = (f'Ya existe una ejecución del proceso {anterior["periodo"]} ({anterior["estado"]}).\n\n'
                       f'Se volverá a comprobar el proceso {sonda}; históricos y COD51 {historicos}. '
                       'Las cargas confirmadas con los mismos archivos se omiten. Se reintentan los pendientes; '
                       'COD51 puede reemplazar su período si corresponde volver a cargarlo.')
            if sonda > mes_actual():
                mensaje += '\n\nAún no corresponde este mes. Se revisarán los archivos sin ejecutar SQL.'
            if QMessageBox.question(self, 'Nueva ejecución de actualización', mensaje,
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
        python_path = self.python_input.text().strip()
        if not Path(python_path).is_file():
            QMessageBox.warning(self, 'Python no encontrado', 'Configura una ruta válida a python.exe.')
            return
        self.config.update(cruces_sonda=sonda, cruces_historicos=historicos)
        self.update_python_path()
        self.save_config()
        try:
            self.run_record = RegistroEjecucion.crear('actualizacion_cruces', periodo=sonda,
                historicos=historicos, modo='revision' if solo_revisar else 'actualizacion')
        except OSError as error:
            QMessageBox.warning(self, 'No se pudo crear el historial', str(error))
            return
        self.stop_requested = False
        self.batch_log_path = self.run_record.log
        self.batch_active = True
        self.run_log_start_chars = self.batch_log_path.stat().st_size if self.batch_log_path.exists() else 0
        self.log_read_offset = self.run_log_start_chars
        self.run_started_at = self.last_activity_at = time.monotonic()
        self.log_output.clear()
        self.console_output.clear()
        self.summary_output.setPlainText('Revisando los 11 procesos TXT...')
        self.output_tabs.setCurrentWidget(self.console_output)
        self.log_value.setText(str(self.batch_log_path))
        args = ['-u', str(PROJECT_ROOT / 'motor' / 'actualizacion_cruces.py'),
                '--root', str(PROJECT_ROOT), '--sonda', sonda, '--historicos', historicos,
                '--config', str(CONFIG_FILE), '--log', str(self.batch_log_path),
                '--estado', str(self.batch_state_path)]
        if solo_revisar:
            args.append('--revisar')
        env = QProcessEnvironment.systemEnvironment()
        env.insert('PYTHONUNBUFFERED', '1')
        env.insert('PYTHONIOENCODING', 'utf-8')
        env.insert('PANEL_PROJECT_ROOT', str(PROJECT_ROOT))
        env.insert('PYTHONPATH', os.pathsep.join([str(PROJECT_ROOT / 'motor'), str(PROJECT_ROOT), env.value('PYTHONPATH')]))
        for key, value in self.connection_values().items():
            env.insert(key, value)
        self.runner.setWorkingDirectory(str(PROJECT_ROOT))
        self.runner.setProcessEnvironment(env)
        self.log_timer.start()
        self.runner.start(python_path, args)

    def run_selected(self) -> None:
        if self.runner.state() != QProcess.ProcessState.NotRunning:
            return
        self.batch_active = False
        if not self.current_task:
            QMessageBox.information(self, "Seleccion pendiente", "Selecciona un notebook para ejecutar.")
            return
        if self.current_task.path.stem.lower().startswith(("rccrp", "rembsp")):
            QMessageBox.warning(self, "Proceso separado", "RCCRP y REMBSP se ejecutan desde VALIDADOR_ARCHIVOS_RCCRP_REMBSP.")
            return
        python_path = self.python_input.text().strip()
        if not python_path or not Path(python_path).exists():
            QMessageBox.warning(self, "Python no encontrado", "Configura una ruta valida a python.exe.")
            return
        if self.runner.state() != QProcess.ProcessState.NotRunning:
            return

        connection = self.connection_values()
        history = self.current_task.path.stem in HISTORY_KINDS
        try:
            if not history or self.history_sql_check.isChecked():
                validate_database_config(connection)
            history_args = self.history_arguments() if history else None
        except ValueError as error:
            QMessageBox.warning(self, "Configuración incompleta", str(error))
            return
        self.update_python_path()
        task = self.current_task
        destination = (f'{self.history_schema_input.text().strip()}.{self.history_table_input.text().strip()}'
                       if history else f'{task.schema}.{task.table}')
        try:
            self.run_record = RegistroEjecucion.crear(task.path.stem, notebook=str(task.path),
                destino=destination, entrada=task.input_folder,
                modo=self.history_mode.currentData() if history else 'actualizacion')
            shutil.copy2(task.path, self.run_record.log.with_suffix('.fuente.ipynb'))
        except OSError as error:
            QMessageBox.warning(self, 'No se pudo crear el historial', str(error))
            return
        self.stop_requested = False
        task = replace(task, log_path=self.run_record.log)
        self.current_task = task
        self.log_value.setText(str(task.log_path))
        self.run_log_start_chars = task.log_path.stat().st_size if task.log_path.exists() else 0
        self.log_read_offset = self.run_log_start_chars
        self.log_output.clear()
        self.run_started_at = self.last_activity_at = time.monotonic()
        self.console_output.clear()
        self.summary_output.setPlainText("Ejecucion en curso...")
        self.output_tabs.setCurrentWidget(self.console_output)
        self.append_console(f"Ejecutando {task.path.name}\n")
        destination = (f"{self.history_schema_input.text().strip()}.{self.history_table_input.text().strip()}"
                       if history else f"{task.schema}.{task.table}")
        self.append_console(f"Destino: {destination}\n")
        self.append_console(f"Log: {task.log_path}\n\n")
        benefit_history = task.path.stem in BENEFIT_KINDS
        if benefit_history:
            args = ["-u", str(PROJECT_ROOT / "motor" / "historicos_beneficios.py"),
                    "--kind", BENEFIT_KINDS[task.path.stem],
                    "--input-folder", task.input_folder, "--schema", task.schema,
                    "--table", task.table, "--log-file", str(task.log_path)]
        else:
            args = history_args or ["-m", "nbconvert", "--execute", str(task.path)]
        if history:
            self.append_console(f"Modo: {self.history_mode.currentText()} | PostgreSQL: {self.history_sql_check.isChecked()}\n")
        elif benefit_history:
            self.append_console("Carga incremental por archivo; salida en vivo y COMMIT por período.\n")
        else:
            args.extend(["--to", "notebook", "--output", task.log_path.with_suffix('.ipynb').name,
                         "--output-dir", str(task.log_path.parent)])
        self.runner.setWorkingDirectory(str(PROJECT_ROOT))
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert('PANEL_PROJECT_ROOT', str(PROJECT_ROOT))
        env.insert('PANEL_INPUT_FOLDER', task.input_folder)
        env.insert('COD51_INPUT_FOLDER', task.input_folder)
        env.insert('PANEL_LOG_FILE', str(task.log_path))
        env.insert('COD51_LOG_FILE', str(task.log_path))
        if os.environ.get('JUPYTER_PATH'):
            env.insert('JUPYTER_PATH', os.environ['JUPYTER_PATH'])
        env.insert("PYTHONPATH", os.pathsep.join([str(PROJECT_ROOT / "motor"), str(PROJECT_ROOT), env.value("PYTHONPATH")]))
        for key, value in connection.items():
            env.insert(key, value)
        self.runner.setProcessEnvironment(env)
        self.log_timer.start()
        self.runner.start(python_path, args)

    def stop_runner(self) -> None:
        if self.runner.state() != QProcess.ProcessState.NotRunning:
            self.stop_requested = True
            self.runner.terminate()
            if not self.runner.waitForFinished(3000):
                self.runner.kill()

    def on_started(self) -> None:
        self.batch_controls.setEnabled(False)
        self.task_list.setEnabled(False)
        self.run_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.history_controls.setEnabled(False)
        self.history_settings_tab.setEnabled(False)
        self.progress.setRange(0, 0)
        self.statusBar().showMessage("Ejecucion en curso")

    def on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self.refresh_log()
        self.log_timer.stop()
        self.task_list.setEnabled(True)
        self.run_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.history_controls.setEnabled(True)
        self.history_settings_tab.setEnabled(True)
        self.batch_controls.setEnabled(True)
        self.progress.setRange(0, 1)
        status = "OK" if exit_code == 0 and exit_status == QProcess.ExitStatus.NormalExit else "Con error"
        summary = self.build_execution_summary(exit_code, exit_status)
        if "Estado ETL: ERROR" in summary:
            status = "Con error"
        if self.batch_active and 'EN ESPERA DEL PERÍODO' in summary:
            status = 'En espera'
        self.progress.setValue(1 if status == "OK" else 0)
        self.append_console(f"\nProceso finalizado: {status} (codigo {exit_code})\n")
        self.summary_output.setPlainText(summary.strip())
        self.append_console(summary)
        if self.run_record is not None:
            self.run_record.finalizar('INTERRUMPIDO' if self.stop_requested else status, summary,
                                      codigo=exit_code, salida_normal=exit_status == QProcess.ExitStatus.NormalExit)
        self.statusBar().showMessage(f"Finalizado: {status}", 8000)
        if self.batch_active:
            self.output_tabs.setCurrentWidget(self.summary_output)
            try:
                state = self.refresh_cruces_periods()
                self.config.update(cruces_sonda=state['periodo_proceso'],
                                   cruces_historicos=mover_periodo(state['periodo_proceso'], -1))
                self.save_config()
            except (OSError, ValueError) as error:
                self.append_console(f'No se pudo refrescar el seguimiento mensual: {error}\n')
        if status == "OK" and self.history_mode.currentData() == "recrear_sql":
            self.history_mode.setCurrentIndex(self.history_mode.findData("solo_sql"))

    def refresh_log(self) -> None:
        log_path = self.execution_log_path()
        if log_path is None:
            return
        running = self.log_timer.isActive()
        if log_path.exists():
            size = log_path.stat().st_size
            with log_path.open("rb") as handle:
                if running:
                    if size < self.log_read_offset:
                        self.log_read_offset = 0
                    handle.seek(self.log_read_offset)
                    data = handle.read()
                    self.log_read_offset = handle.tell()
                else:
                    handle.seek(max(0, size - 25000))
                    data = handle.read()
            text = data.decode("utf-8", errors="replace")
            if running and text:
                self.last_activity_at = time.monotonic()
                self.last_stage = text.rstrip().splitlines()[-1][:250]
                text = self.log_output.toPlainText() + text
            if text:
                self.log_output.setPlainText(text[-25000:])
                self.log_output.verticalScrollBar().setValue(self.log_output.verticalScrollBar().maximum())
        else:
            self.log_output.setPlainText("Log no encontrado para este notebook.")
        if running:
            now = time.monotonic()
            elapsed = int(now - self.run_started_at)
            quiet = int(now - self.last_activity_at)
            state = "Proceso en ejecución" if self.runner.state() != QProcess.ProcessState.NotRunning else "Finalizando proceso"
            live = (f"{state} | Tiempo: {elapsed // 60:02d}:{elapsed % 60:02d}\n"
                    f"Última actividad hace {quiet} s\nÚltima etapa: {self.last_stage}")
            if quiet >= 30:
                live += "\nSin novedades recientes; el proceso aún no ha informado un resultado."
            self.summary_output.setPlainText(live)
            self.statusBar().showMessage(live.replace("\n", " | "))

    def on_process_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self.batch_controls.setEnabled(True)
            self.log_timer.stop()
            self.task_list.setEnabled(True)
            self.run_button.setEnabled(True)
            self.stop_button.setEnabled(False)
            self.history_controls.setEnabled(True)
            self.history_settings_tab.setEnabled(True)
            self.progress.setRange(0, 1)
            self.progress.setValue(0)
            self.summary_output.setPlainText(f"No se pudo iniciar Python: {self.runner.errorString()}")
            self.append_console(self.summary_output.toPlainText() + '\n')
            self.output_tabs.setCurrentWidget(self.summary_output)
            if self.run_record is not None:
                self.run_record.finalizar('NO_INICIADO', self.summary_output.toPlainText())

    def open_notebook(self) -> None:
        if self.current_task:
            os.startfile(self.current_task.path)  # type: ignore[attr-defined]

    def open_log(self) -> None:
        path = self.execution_log_path()
        if path is not None and path.exists():
            os.startfile(path)  # type: ignore[attr-defined]

    def open_log_history(self) -> None:
        path = raiz_logs()
        path.mkdir(parents=True, exist_ok=True)
        os.startfile(path)  # type: ignore[attr-defined]


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("Creacion de Tablas SQL")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
