from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QProcess, QProcessEnvironment, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QFont, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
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
    QSplitter,
    QStatusBar,
    QTabWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILE = PROJECT_ROOT / ".sql_table_ui.json"
DEFAULT_PYTHON = Path(r"C:\ProgramData\anaconda3\python.exe")
LOGO_PATH = PROJECT_ROOT / "assets" / "brand" / "logo_uno.png"

UNO_BLUE = "#0FA8D5"
UNO_BLUE_ALT = "#48A8D9"
UNO_PURPLE = "#7B55A3"
UNO_PURPLE_DARK = "#241B33"
UNO_MAGENTA = "#F00682"
UNO_MAGENTA_DARK = "#C9006A"
UNO_GRAY = "#626366"
LIME = "#B2D234"
LIME_ALT = "#C4D600"
DARK_BG = "#15141A"
PANEL_BG = "#201B28"
PANEL_BG_2 = "#282232"
BORDER = "#3B3047"
LIGHT_GRAY = "#F2F2F2"
WHITE = "#FFFFFF"
TEXT_MUTED = "#C9C2D2"
CONSOLE_BG = "#0E0D12"
CONSOLE_FG = "#F2F2F2"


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


def discover_notebooks(root: Path) -> list[NotebookTask]:
    tasks: list[NotebookTask] = []
    for path in sorted(root.glob("*.ipynb"), key=lambda item: item.name.lower()):
        if path.name.startswith("."):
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
        description = markdown.splitlines()[0] if markdown else "Notebook de carga SQL"
        tasks.append(
            NotebookTask(
                path=path,
                title=path.stem.replace("_", " ").replace("-", " ").title(),
                schema=schema,
                table=table,
                input_folder=input_folder,
                log_path=path.with_suffix(".log"),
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
        self.run_log_start_chars = 0
        self.runner = NotebookRunner(self)
        self.runner.output_received.connect(self.append_console)
        self.runner.started.connect(self.on_started)
        self.runner.finished.connect(self.on_finished)
        self.log_timer = QTimer(self)
        self.log_timer.setInterval(1500)
        self.log_timer.timeout.connect(self.refresh_log)
        self.config = self.load_config()

        self._build_actions()
        self._build_ui()
        self._apply_style()
        self.populate_tasks()
        self.statusBar().showMessage(f"{len(self.tasks)} notebooks detectados")

    def load_config(self) -> dict[str, str]:
        if CONFIG_FILE.exists():
            try:
                return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            except Exception:
                pass
        python_path = str(DEFAULT_PYTHON if DEFAULT_PYTHON.exists() else Path(sys.executable))
        return {"python_path": python_path}

    def save_config(self) -> None:
        CONFIG_FILE.write_text(json.dumps(self.config, indent=2), encoding="utf-8")

    def _build_actions(self) -> None:
        refresh = QAction("Actualizar", self)
        refresh.triggered.connect(self.reload_tasks)
        self.menuBar().addAction(refresh)

    def _build_ui(self) -> None:
        root = QWidget()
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

        self.inplace_check = QCheckBox("Guardar notebook ejecutado en el mismo archivo")
        self.inplace_check.setChecked(True)
        left_layout.addWidget(self.inplace_check)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(14, 0, 0, 0)
        right_layout.setSpacing(10)

        top_panels = QHBoxLayout()
        top_panels.setSpacing(12)

        summary = QGroupBox("Resumen")
        summary.setMaximumHeight(150)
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
        grid.addWidget(self.input_value, 3, 1)
        grid.addWidget(QLabel("Log"), 4, 0)
        grid.addWidget(self.log_value, 4, 1)
        grid.setColumnStretch(1, 1)
        top_panels.addWidget(summary, 2)

        credentials = QGroupBox("Credenciales de ejecucion")
        credentials.setMaximumHeight(150)
        credentials_layout = QGridLayout(credentials)
        self.user_input = QLineEdit()
        self.user_input.setPlaceholderText("Usuario PostgreSQL")
        self.user_input.setText(os.environ.get("SQL_TABLE_DB_USER", "bsaez"))
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Clave PostgreSQL")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.save_credentials_check = QCheckBox("Usar estas credenciales solo para esta ejecucion")
        self.save_credentials_check.setChecked(True)
        credentials_layout.addWidget(QLabel("Usuario"), 0, 0)
        credentials_layout.addWidget(self.user_input, 0, 1)
        credentials_layout.addWidget(QLabel("Clave"), 1, 0)
        credentials_layout.addWidget(self.password_input, 1, 1)
        credentials_layout.addWidget(self.save_credentials_check, 2, 1)
        top_panels.addWidget(credentials, 1)
        right_layout.addLayout(top_panels)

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
        right_layout.addWidget(self.output_tabs, 8)

        splitter.addWidget(right)
        splitter.setSizes([290, 1030])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        outer.addWidget(splitter, 1)
        self.setCentralWidget(root)
        self.setStatusBar(QStatusBar())

    def _apply_style(self) -> None:
        self.setStyleSheet(
            f"""
            QMainWindow, QWidget {{
                background: {DARK_BG};
                color: {WHITE};
                font-family: "Segoe UI";
                font-size: 13px;
            }}
            #BrandLogo {{
                background: transparent;
                border: none;
            }}
            #Title {{
                font-size: 24px;
                font-weight: 700;
                color: {WHITE};
            }}
            #Subtitle {{
                color: {TEXT_MUTED};
            }}
            #SidePanel, QGroupBox, QPlainTextEdit, QTextEdit, QListWidget, QLineEdit {{
                background: {PANEL_BG};
                border: 1px solid {BORDER};
                border-radius: 6px;
            }}
            #SidePanel {{
                background: {UNO_PURPLE_DARK};
            }}
            QLabel {{
                background: transparent;
            }}
            QGroupBox {{
                margin-top: 8px;
                padding: 12px;
                font-weight: 600;
                color: {WHITE};
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
                color: {WHITE};
            }}
            QListWidget::item {{
                padding: 9px;
                border-radius: 4px;
            }}
            QListWidget::item:selected {{
                background: {UNO_PURPLE};
                color: {WHITE};
                border-left: 4px solid {LIME};
            }}
            QPushButton, QToolButton {{
                background: {UNO_PURPLE};
                color: {WHITE};
                border: none;
                border-radius: 6px;
                padding: 8px 12px;
                font-weight: 600;
            }}
            QPushButton:disabled {{
                background: #4B4352;
                color: #A69CAD;
            }}
            QPushButton:hover, QToolButton:hover {{
                background: {UNO_MAGENTA_DARK};
            }}
            QPushButton#RunButton {{
                background: {UNO_MAGENTA};
                color: {WHITE};
            }}
            QPushButton#RunButton:hover {{
                background: {UNO_MAGENTA_DARK};
            }}
            QPushButton#StopButton {{
                background: {UNO_GRAY};
            }}
            QPushButton#StopButton:hover {{
                background: #4D4E51;
            }}
            QLineEdit {{
                padding: 7px;
                background: {PANEL_BG_2};
                color: {WHITE};
                selection-background-color: {UNO_BLUE};
            }}
            QLineEdit:focus {{
                border: 1px solid {UNO_BLUE};
            }}
            QPlainTextEdit, QTextEdit {{
                color: {LIGHT_GRAY};
                selection-background-color: {UNO_MAGENTA};
            }}
            QPlainTextEdit {{
                background: {CONSOLE_BG};
                color: {CONSOLE_FG};
                border: 1px solid #23313D;
            }}
            QTabWidget::pane {{
                border: none;
                margin-top: 8px;
            }}
            QTabBar::tab {{
                background: {PANEL_BG_2};
                color: {TEXT_MUTED};
                border: 1px solid {BORDER};
                border-radius: 6px;
                padding: 8px 14px;
                margin-right: 6px;
            }}
            QTabBar::tab:selected {{
                background: {UNO_PURPLE};
                color: {WHITE};
                border-color: {UNO_PURPLE};
            }}
            QCheckBox {{
                color: {WHITE};
                spacing: 8px;
            }}
            QCheckBox::indicator:checked {{
                background: {LIME};
                border: 1px solid {LIME_ALT};
            }}
            QProgressBar {{
                border: 1px solid {BORDER};
                border-radius: 6px;
                text-align: center;
                background: {PANEL_BG_2};
                color: {WHITE};
                height: 16px;
            }}
            QProgressBar::chunk {{
                background: {LIME};
                border-radius: 5px;
            }}
            QStatusBar {{
                background: {DARK_BG};
                color: {TEXT_MUTED};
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
        items = self.task_list.selectedItems()
        if not items:
            return
        self.current_task = items[0].data(Qt.ItemDataRole.UserRole)
        task = self.current_task
        self.name_value.setText(task.path.name)
        self.table_value.setText(task.table)
        self.schema_value.setText(task.schema)
        self.input_value.setText(task.input_folder)
        self.log_value.setText(str(task.log_path))
        self.details_output.setMarkdown(
            f"### {task.title}\n\n"
            f"**Notebook:** `{task.path.name}`\n\n"
            f"**Destino:** `{task.schema}.{task.table}`\n\n"
            f"**Entrada:** `{task.input_folder}`\n\n"
            f"{task.description}"
        )
        self.refresh_log()

    def update_python_path(self) -> None:
        self.config["python_path"] = self.python_input.text().strip()
        self.save_config()

    def choose_python(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Seleccionar python.exe", str(PROJECT_ROOT), "Python (*.exe);;Todos (*.*)")
        if path:
            self.python_input.setText(path)
            self.update_python_path()

    def append_console(self, text: str) -> None:
        self.console_output.moveCursor(self.console_output.textCursor().MoveOperation.End)
        self.console_output.insertPlainText(text)
        self.console_output.ensureCursorVisible()

    def read_current_log_text(self) -> str:
        if not self.current_task or not self.current_task.log_path.exists():
            return ""
        return self.current_task.log_path.read_text(encoding="utf-8", errors="replace")

    def read_new_log_text(self) -> str:
        text = self.read_current_log_text()
        if not text:
            return ""
        if 0 <= self.run_log_start_chars <= len(text):
            return text[self.run_log_start_chars :]
        return text

    def build_execution_summary(self, exit_code: int, exit_status: QProcess.ExitStatus) -> str:
        log_text = self.read_new_log_text()
        console_text = self.console_output.toPlainText()
        text = f"{console_text}\n{log_text}"
        normalized = text.lower()

        status_matches = re.findall(r"Fin ETL status=([A-Z]+)", text)
        etl_status = status_matches[-1] if status_matches else "-"
        process_ok = exit_code == 0 and exit_status == QProcess.ExitStatus.NormalExit

        def last_number(label: str) -> str | None:
            matches = re.findall(rf"{label}\s*:\s*([\d.]+)", text, flags=re.IGNORECASE)
            return matches[-1] if matches else None

        files_found = last_number("archivos encontrados")
        files_processed = last_number("archivos procesados")
        files_skipped = last_number("archivos omitidos")
        rows_inserted = last_number("filas insertadas")
        rows_deleted = last_number("filas eliminadas previas")

        skipped_names = re.findall(r"se omite archivo\s+([^.\n]+(?:\.[A-Za-z0-9]+)?)", text, flags=re.IGNORECASE)
        skipped_list_lines = re.findall(
            r"Archivos omitidos[^:]*:\s*(.+)",
            text,
            flags=re.IGNORECASE,
        )
        for line in skipped_list_lines:
            skipped_names.extend([item.strip() for item in line.split(",") if item.strip()])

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
            lines.append(f"Filas previas eliminadas: {rows_deleted}")
        if rows_inserted is not None:
            lines.append(f"Filas insertadas: {rows_inserted}")
        if skipped_names:
            sample = ", ".join(dict.fromkeys(skipped_names[:8]))
            extra = "" if len(skipped_names) <= 8 else f" y {len(skipped_names) - 8} mas"
            lines.append(f"Omitidos: {sample}{extra}")
        return "\n".join(lines) + "\n"

    def run_selected(self) -> None:
        if not self.current_task:
            QMessageBox.information(self, "Seleccion pendiente", "Selecciona un notebook para ejecutar.")
            return
        python_path = self.python_input.text().strip()
        if not python_path or not Path(python_path).exists():
            QMessageBox.warning(self, "Python no encontrado", "Configura una ruta valida a python.exe.")
            return
        if self.runner.state() != QProcess.ProcessState.NotRunning:
            return

        self.update_python_path()
        task = self.current_task
        self.run_log_start_chars = len(self.read_current_log_text())
        self.console_output.clear()
        self.summary_output.setPlainText("Ejecucion en curso...")
        self.output_tabs.setCurrentWidget(self.console_output)
        self.append_console(f"Ejecutando {task.path.name}\n")
        self.append_console(f"Destino: {task.schema}.{task.table}\n")
        self.append_console(f"Log: {task.log_path}\n\n")
        args = ["-m", "jupyter", "nbconvert", "--execute", str(task.path.name)]
        if self.inplace_check.isChecked():
            args.extend(["--to", "notebook", "--inplace"])
        else:
            args.extend(["--to", "notebook", "--output", f"{task.path.stem}_ejecutado.ipynb"])
        self.runner.setWorkingDirectory(str(PROJECT_ROOT))
        env = QProcessEnvironment.systemEnvironment()
        if self.save_credentials_check.isChecked():
            if self.user_input.text().strip():
                env.insert("SQL_TABLE_DB_USER", self.user_input.text().strip())
            if self.password_input.text():
                env.insert("SQL_TABLE_DB_PASSWORD", self.password_input.text())
        self.runner.setProcessEnvironment(env)
        self.runner.start(python_path, args)
        self.log_timer.start()

    def stop_runner(self) -> None:
        if self.runner.state() != QProcess.ProcessState.NotRunning:
            self.runner.terminate()
            if not self.runner.waitForFinished(3000):
                self.runner.kill()

    def on_started(self) -> None:
        self.run_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.progress.setRange(0, 0)
        self.statusBar().showMessage("Ejecucion en curso")

    def on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self.log_timer.stop()
        self.refresh_log()
        self.run_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.progress.setRange(0, 1)
        self.progress.setValue(1 if exit_code == 0 else 0)
        status = "OK" if exit_code == 0 and exit_status == QProcess.ExitStatus.NormalExit else "Con error"
        self.append_console(f"\nProceso finalizado: {status} (codigo {exit_code})\n")
        summary = self.build_execution_summary(exit_code, exit_status)
        self.summary_output.setPlainText(summary.strip())
        self.append_console(summary)
        self.statusBar().showMessage(f"Finalizado: {status}", 8000)

    def refresh_log(self) -> None:
        if not self.current_task:
            return
        log_path = self.current_task.log_path
        if log_path.exists():
            text = log_path.read_text(encoding="utf-8", errors="replace")
            self.log_output.setPlainText(text[-25000:])
            self.log_output.verticalScrollBar().setValue(self.log_output.verticalScrollBar().maximum())
        else:
            self.log_output.setPlainText("Log no encontrado para este notebook.")

    def open_notebook(self) -> None:
        if self.current_task:
            os.startfile(self.current_task.path)  # type: ignore[attr-defined]

    def open_log(self) -> None:
        if self.current_task and self.current_task.log_path.exists():
            os.startfile(self.current_task.log_path)  # type: ignore[attr-defined]


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("Creacion de Tablas SQL")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
