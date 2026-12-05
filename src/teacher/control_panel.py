"""Named classroom controls inside the teacher's existing authenticated session."""
import asyncio
from functools import wraps

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QVBoxLayout, QWidget,
)
from teacher_app.ui import main_window as _console
from teacher_app.ui import theme as _theme
from teacher_app.ui.theme import GlassFrame


_CONTROLS = (
    ("ORACLE_CLOSE_BROWSERS", "Закрыть браузеры", "Попросить открытые окна браузеров закрыться."),
    ("ORACLE_PAUSE_INTERNET", "Пауза интернета · 10 мин", "Приостановить внешний доступ, сохранив связь с учителем."),
    ("ORACLE_RESUME_INTERNET", "Вернуть интернет", "Снять временное правило Oracle."),
)
_DIAGNOSTICS = (
    ("PING", "Проверить связь", "Получить ответ от агента ученика."),
    ("GET_SYSTEM_INFO", "Информация о ПК", "Посмотреть имя компьютера, Windows и мониторы."),
    ("ORACLE_NETWORK_STATUS", "Проверить режим интернета", "Узнать, настроена ли пауза и действует ли она."),
)


def _result_text(command, data):
    if command == "PING":
        return "Агент отвечает."
    if command == "GET_SYSTEM_INFO":
        monitors = data.get("monitors") or []
        monitor_labels = [m.get("name") or f"Монитор {m.get('index', '?')}" for m in monitors if isinstance(m, dict)]
        return " · ".join(str(part) for part in (
            data.get("hostname"), data.get("os"), ", ".join(monitor_labels)
        ) if part) or "Агент ответил, сведения не заполнены."
    return str(data.get("message", "Выполнено."))


class OracleControlPanel(QWidget):
    def __init__(self, window):
        super().__init__(window.pages)
        self.setObjectName("TransparentPage")
        self.window = window
        self.busy = False
        self.buttons = {}

        content = QVBoxLayout(self)
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(12)

        target_box = GlassFrame(variant="card", radius=16.0, parent=self)
        target_row = QHBoxLayout(target_box)
        target_row.setContentsMargins(17, 11, 17, 11)
        target_row.setSpacing(12)
        target_row.addWidget(QLabel("Получатели"))
        self.scope = QComboBox()
        self.scope.addItem("Один ПК", False)
        self.scope.addItem("Весь класс", True)
        self.scope.currentIndexChanged.connect(self.update_availability)
        target_row.addWidget(self.scope)
        self.target = QComboBox()
        self.target.setPlaceholderText("Выберите ПК")
        self.target.setMinimumWidth(165)
        self.target.currentIndexChanged.connect(self.update_availability)
        target_row.addWidget(self.target, 1)
        self.target_note = QLabel()
        self.target_note.setObjectName("MutedLabel")
        target_row.addWidget(self.target_note)
        content.addWidget(target_box)

        groups = QHBoxLayout()
        groups.addWidget(self._action_group("Браузеры и интернет", _CONTROLS))
        groups.addWidget(self._action_group("Проверка компьютера", _DIAGNOSTICS))
        content.addLayout(groups)

        result_box = GlassFrame(variant="card", radius=16.0, parent=self)
        result_area = QVBoxLayout(result_box)
        result_area.setContentsMargins(16, 12, 16, 14)
        result_header = QHBoxLayout()
        self.result_title = QLabel("Результаты")
        self.result_title.setObjectName("CardSectionTitle")
        result_header.addWidget(self.result_title)
        result_header.addStretch(1)
        self.clear_button = QPushButton("Очистить")
        self.clear_button.clicked.connect(self.clear_results)
        result_header.addWidget(self.clear_button)
        result_area.addLayout(result_header)
        self.results = QTableWidget(0, 3)
        self.results.setObjectName("OracleResults")
        self.results.setHorizontalHeaderLabels(["ПК", "Статус", "Ответ"])
        self.results.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.results.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.results.setAlternatingRowColors(True)
        self.results.setWordWrap(True)
        self.results.verticalHeader().setVisible(False)
        self.results.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.results.horizontalHeader().setMinimumSectionSize(72)
        self.results.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.results.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.results.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        result_area.addWidget(self.results, 1)
        content.addWidget(result_box, 1)
        self.refresh_targets()

    def _action_group(self, title, commands):
        box = GlassFrame(variant="card", radius=16.0, parent=self)
        layout = QGridLayout(box)
        layout.setContentsMargins(16, 10, 16, 12)
        layout.setHorizontalSpacing(11)
        label = QLabel(title)
        label.setObjectName("CardSectionTitle")
        layout.addWidget(label, 0, 0)
        for row, (command, caption, description) in enumerate(commands, 1):
            button = QPushButton(caption)
            button.setToolTip(description)
            button.setMinimumHeight(35)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, code=command, text=caption: self.run_action(code, text))
            layout.addWidget(button, row, 0)
            self.buttons[command] = button
        return box

    def refresh_targets(self, preferred=None):
        active = self.window._active_clients()
        selected = preferred or self.target.currentData()
        self.target.blockSignals(True)
        self.target.clear()
        if active:
            for cid, session in active.items():
                self.target.addItem(f"{session.label} · {session.ip}", cid)
            self.target.setCurrentIndex(self.target.findData(selected))
        else:
            self.target.addItem("Нет подключённых ПК", None)
        self.target.blockSignals(False)
        self.update_availability()

    def update_availability(self, *_args):
        active = self.window._active_clients()
        scoped = bool(self.scope.currentData())
        self.target.setEnabled(not scoped and not self.busy and bool(active))
        self.target.setVisible(not scoped)
        self.scope.setEnabled(not self.busy)
        self.target_note.setText(f"Онлайн: {len(active)}")
        enabled = (bool(active) if scoped else self.target.currentData() in active) and not self.busy
        for button in self.buttons.values():
            button.setEnabled(enabled)
        self.clear_button.setEnabled(bool(self.results.rowCount()) and not self.busy)

    def clear_results(self):
        if not self.busy:
            self.results.setRowCount(0)
            self.result_title.setText("Результаты")
            self.clear_button.setEnabled(False)

    def run_action(self, command, title):
        if self.busy:
            return
        active = self.window._active_clients()
        whole_room = bool(self.scope.currentData())
        if whole_room:
            targets = [(cid, session.label) for cid, session in active.items()]
        else:
            cid = self.target.currentData()
            targets = [(cid, active[cid].label)] if cid in active else []
        if not targets:
            self.refresh_targets()
            return
        if command in {entry[0] for entry in _CONTROLS}:
            pcs = ", ".join(label for _, label in targets)
            detail = f"{title}\n\nПК: {pcs}"
            if command == "ORACLE_CLOSE_BROWSERS":
                detail += "\n\nПри необходимости сохраните работу во вкладках перед закрытием."
            if QMessageBox.question(
                self, "Подтвердите действие", detail,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                return
        self.busy = True
        self.update_availability()
        _console._spawn_task(self.execute(command, title, targets))

    def write_row(self, row, label, status, detail):
        for column, text in enumerate((label, status, detail)):
            cell = QTableWidgetItem(text)
            cell.setToolTip(text)
            self.results.setItem(row, column, cell)
        self.results.resizeRowToContents(row)

    async def execute(self, command, title, targets):
        self.result_title.setText(title)
        self.results.setRowCount(len(targets))
        for row, (_, label) in enumerate(targets):
            self.write_row(row, label, "Ожидание", "Запрос отправляется.")

        async def request(row, cid, label):
            try:
                reply = await self.window.server.send_command(cid, command, {}, timeout=14)
                if reply.get("ok"):
                    text = _result_text(command, reply.get("data") or {})
                    self.write_row(row, label, "Готово", text)
                    return True
                error = str(reply.get("error") or "Команда не выполнена.")
                if command.startswith("ORACLE_") and any(term in error.lower() for term in ("unknown", "неизвест")):
                    error = "Эта версия агента ученика не поддерживает действие. Обновите её общим установщиком."
                self.write_row(row, label, "Ошибка", error)
            except Exception:
                self.write_row(row, label, "Ошибка", "Не удалось получить ответ от ПК.")
            return False

        try:
            outcome = await asyncio.gather(*(request(i, cid, label) for i, (cid, label) in enumerate(targets)))
            self.result_title.setText(f"{title} · успешно {sum(outcome)} из {len(outcome)}")
        finally:
            self.busy = False
            self.refresh_targets()


_panel_main = _console.TeacherMainWindow.__init__
_panel_header = _console.TeacherMainWindow._update_page_header
_panel_refresh = _console.TeacherMainWindow._refresh_ps_targets
_panel_card = _console.TeacherMainWindow._handle_card_action
_panel_switch = _console.TeacherMainWindow._switch_page
_base_stylesheet = _theme.get_stylesheet


@wraps(_base_stylesheet)
def _stylesheet_with_controls(*args, **kwargs):
    stylesheet = _base_stylesheet(*args, **kwargs)
    t = _theme.get_tokens()
    return stylesheet + f"""
        QTableWidget#OracleResults {{
            background-color: {t.input_bg}; alternate-background-color: {t.bg_alt};
            border: 1px solid {t.glass_border_strong}; border-radius: 9px;
            gridline-color: {t.glass_border_strong};
        }}
        QTableWidget#OracleResults QHeaderView::section {{
            background-color: {t.bg_alt}; color: {t.text};
            border: none; padding: 7px 8px; font-weight: 600;
        }}
    """


@wraps(_panel_main)
def _with_control_panel(window, *args, **kwargs):
    _panel_main(window, *args, **kwargs)
    old_page = window.pages.widget(1)
    window.pages.removeWidget(old_page)
    old_page.hide()
    # Existing toolbar updates still reference widgets on the old page.
    window._oracle_legacy_page = old_page
    window.oracle_controls = OracleControlPanel(window)
    window.pages.insertWidget(1, window.oracle_controls)
    window.nav_commands.setText("Управление ПК")
    window.nav_commands.show()


@wraps(_panel_header)
def _control_header(window, *args, **kwargs):
    result = _panel_header(window, *args, **kwargs)
    if window.pages.currentIndex() == 1:
        window.page_title_lbl.setText("Управление ПК")
        window.page_subtitle_lbl.setText("Выберите компьютер и действие")
    return result


@wraps(_panel_refresh)
def _refresh_control_targets(window, *args, **kwargs):
    result = _panel_refresh(window, *args, **kwargs)
    if hasattr(window, "oracle_controls"):
        window.oracle_controls.refresh_targets()
    return result


@wraps(_panel_switch)
def _switch_control_panel(window, index, *args, **kwargs):
    if index == 1 and hasattr(window, "oracle_controls"):
        window.nav_commands.setChecked(True)
        window.oracle_controls.refresh_targets(window.selected_client_id)
        window.oracle_controls.scope.setCurrentIndex(0)
    return _panel_switch(window, index, *args, **kwargs)


@wraps(_panel_card)
def _open_pc_actions(window, client_id, action):
    if action == "powershell":
        window._select_client(client_id)
        window._switch_page(1)
        return
    return _panel_card(window, client_id, action)


_console.TeacherMainWindow.__init__ = _with_control_panel
_console.TeacherMainWindow._update_page_header = _control_header
_console.TeacherMainWindow._refresh_ps_targets = _refresh_control_targets
_console.TeacherMainWindow._switch_page = _switch_control_panel
_console.TeacherMainWindow._handle_card_action = _open_pc_actions
_console.get_stylesheet = _theme.get_stylesheet = _stylesheet_with_controls
