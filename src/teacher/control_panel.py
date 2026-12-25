"""Named classroom controls inside the teacher's existing authenticated session."""
import asyncio
import sys
from pathlib import Path
from PySide6.QtCore import QProcess
from functools import wraps

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QScrollArea, QInputDialog, QComboBox, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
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


class _GarticPicker(_theme.LiquidDialog):
    def __init__(self, parent, targets, initial, closing=False, host=False):
        super().__init__(parent)
        self.setWindowTitle("Закрыть Gartic Phone" if closing else "Gartic Phone · Выбор ПК")
        self.setMinimumWidth(494)
        self.setObjectName("GarticPicker")
        self.setStyleSheet(_oracle_picker_style(closing))
        root=QVBoxLayout(self)
        root.setContentsMargins(22,20,22,20)
        root.setSpacing(12)
        title=QLabel("Где закрыть Gartic Phone?" if closing else "Кого пригласить в Gartic Phone?")
        title.setObjectName("DialogTitle")
        root.addWidget(title)
        hint=QLabel("Закроются только окна игры в Oracle. Вкладки браузеров останутся открыты." if closing else "Игра откроется на выбранных ПК после вашего входа в лобби.")
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)
        line=QHBoxLayout()
        self.count=QLabel()
        line.addWidget(self.count,1)
        self.all_button=QPushButton("Весь класс")
        self.clear_button=QPushButton("Снять выбор")
        line.addWidget(self.all_button)
        line.addWidget(self.clear_button)
        root.addLayout(line)
        box=QWidget()
        box.setObjectName("GarticDesks")
        box.setStyleSheet("QWidget#GarticDesks {background:transparent;}")
        grid=QGridLayout(box)
        grid.setContentsMargins(0,0,0,0)
        grid.setSpacing(8)
        self.desks={}
        def order(pair):
            m=NUMBERED_PC.fullmatch(pair[1].strip())
            return (int(m[1]) if m else 100000,pair[1].casefold())
        for i,pair in enumerate(sorted(targets,key=order)):
            desk=QPushButton()
            desk.setObjectName("desk")
            desk.setCheckable(True)
            desk.setChecked(pair in initial)
            desk.setToolTip(pair[1])
            desk.setMinimumHeight(42)
            desk.toggled.connect(self.refresh)
            self.desks[pair]=desk
            grid.addWidget(desk,i//2,i%2)
        if len(targets)>12:
            scroll=QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(box)
            scroll.setFixedHeight(290)
            scroll.setStyleSheet("QScrollArea {border:none;background:transparent;}")
            root.addWidget(scroll)
        else:
            root.addWidget(box)
        self.host=QCheckBox("Также закрыть мои окна Gartic Phone в Oracle")
        self.host.setChecked(host)
        if closing and host:
            for desk in self.desks.values():
                desk.clicked.connect(lambda checked: self.host.setChecked(False) if not checked else None)
            self.clear_button.clicked.connect(lambda: self.host.setChecked(False))
        if closing and host:
            root.addWidget(self.host)
            self.host.toggled.connect(self.refresh)
        else:
            self.host.setParent(self)
            self.host.hide()
        footer=QHBoxLayout()
        cancel=QPushButton("Отмена")
        self.go=QPushButton("Закрыть игру" if closing else "Создать лобби")
        self.go.setObjectName("go")
        footer.addWidget(cancel)
        footer.addStretch(1)
        footer.addWidget(self.go)
        root.addLayout(footer)
        for btn in self.findChildren(QPushButton):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        self.go.clicked.connect(self.accept)
        self.all_button.clicked.connect(lambda: self.mark(True))
        self.clear_button.clicked.connect(lambda: self.mark(False))
        self.refresh()

    def mark(self,checked):
        for desk in self.desks.values():
            desk.blockSignals(True)
            desk.setChecked(checked)
            desk.blockSignals(False)
        self.refresh()

    def selected(self):
        return tuple(pair for pair,btn in self.desks.items() if btn.isChecked())

    def refresh(self,*args):
        count=len(self.selected())
        self.count.setText(f"Выбрано {count} из {len(self.desks)}")
        self.go.setEnabled(count>0 or self.host.isChecked())
        self.clear_button.setEnabled(count>0)
        self.all_button.setEnabled(count<len(self.desks))
        for (_,label),desk in self.desks.items():
            caption="ПК "+label if label.isdecimal() else label
            desk.setText(("✓   " if desk.isChecked() else "○   ")+desk.fontMetrics().elidedText(caption,Qt.TextElideMode.ElideRight,149).replace("&","&&"))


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
        self.scope.addItem("ПК 1–4", "first_four")
        self.scope.currentIndexChanged.connect(self.update_availability)
        target_row.addWidget(self.scope)
        self.target = QComboBox()
        self.target.setPlaceholderText("Выберите ПК")
        self.target.setMinimumWidth(165)
        self.target.currentIndexChanged.connect(self.update_availability)
        target_row.addWidget(self.target, 1)
        self.target_note = QLabel()
        self.target_note.setWordWrap(True)
        self.target_note.setObjectName("MutedLabel")
        target_row.addWidget(self.target_note)
        content.addWidget(target_box)
        content.addWidget(self._gartic_bar())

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

    def _gartic_bar(self):
        box = GlassFrame(variant="card", radius=16.0, parent=self)
        row = QHBoxLayout(box)
        row.setContentsMargins(16, 10, 16, 10)
        row.setSpacing(12)
        self.gartic_picker = None
        self.invite_start = QPushButton("Gartic Phone · выбор ПК")
        self.invite_start.setToolTip("Создайте лобби в окне Oracle. Выбранные ПК войдут после вас.")
        self.invite_start.clicked.connect(self._gartic_start)
        self.invite_manual = QPushButton("Вставить приглашение")
        self.invite_manual.clicked.connect(self._gartic_manual)
        self.invite_stop = QPushButton("Отменить")
        self.invite_stop.clicked.connect(self._gartic_cancel)
        self.invite_stop.hide()
        self.invite_hint = QLabel("Нажмите «Начать» в окне игры. Дальше Oracle пригласит учеников.")
        self.invite_hint.setObjectName("MutedLabel")
        self.invite_hint.setWordWrap(True)
        self.invite_timer = QTimer(self)
        self.invite_timer.setSingleShot(True)
        self.invite_timer.timeout.connect(self._gartic_expire)
        self.invite_targets = ()
        self.invite_room = None
        self.invite_token = None
        self.gartic_session = None
        self.gartic_hosts = {}
        self.gartic_desks = {}
        self.gartic_busy = False
        self.gartic_closing = False
        self.gartic_closing_targets = set()
        self.gartic_trial = None
        for b in (self.invite_start, self.invite_manual, self.invite_stop):
            b.setMinimumHeight(35)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(self.invite_start)
        row.addWidget(self.invite_hint, 1)
        row.addWidget(self.invite_manual)
        row.addWidget(self.invite_stop)
        return box

    def _gartic_stop_picker(self):
        if self.gartic_picker or self.gartic_closing or (self.busy and not self.gartic_busy):
            return
        room=_update_room(self.window.server)
        items=tuple((cid,s.label) for cid,s in self.window._active_clients().items())
        initial=self.gartic_desks.get(room,set()).union(self.invite_targets)
        hosts=tuple(proc for proc,key in self.gartic_hosts.items() if key==room)
        if not items and not hosts:
            return
        dialog=self.gartic_picker=_GarticPicker(self.window,items,initial,True,bool(hosts))
        self._gartic_deferred=None
        def resume_invite(_result):
            pending=self._gartic_deferred
            self._gartic_deferred=None
            if pending and pending[0] is self.invite_token and self.invite_targets:
                self._gartic_send(pending[1],self.invite_targets,self.invite_room)
        def done(result):
            self.gartic_picker=None
            chosen=dialog.selected()
            host=dialog.host.isChecked()
            dialog.deleteLater()
            if result!=QDialog.DialogCode.Accepted or (not chosen and not host):
                return
            if room!=_update_room(self.window.server) or self.gartic_closing or (self.busy and not self.gartic_busy):
                return
            if host:
                self._gartic_cancel()
                for proc in hosts:
                    if proc in self.gartic_hosts:
                        proc.closeWriteChannel()
            elif self.invite_targets:
                self.invite_targets=tuple(pair for pair in self.invite_targets if pair not in chosen)
                if not self.invite_targets:
                    self._gartic_cancel()
            if not chosen:
                self.window.statusBar().showMessage("Закрываю окно Gartic Phone учителя.",4000)
                return
            self.gartic_closing=True
            self.gartic_closing_targets.update(chosen)
            self.update_availability()
            _console._spawn_task(self._gartic_stop_selected(chosen,room))
        dialog.finished.connect(done)
        dialog.finished.connect(resume_invite)
        dialog.open()

    async def _gartic_stop_selected(self,chosen,room):
        async def close_one(cid,label):
            session=self.window._active_clients().get(cid)
            if room!=_update_room(self.window.server) or session is None or session.label!=label:
                return False
            try:
                reply=await self.window.server.send_command(cid,_GARTIC_CLOSE,{},timeout=18)
                if reply.get("ok") and (reply.get("data") or {}).get("state")=="closed":
                    self.gartic_desks.get(room,set()).discard((cid,label))
                    return True
            except Exception:
                pass
            return False
        try:
            states=await asyncio.gather(*(close_one(*pair) for pair in chosen))
            failed=[label for (_,label),ok in zip(chosen,states) if not ok]
            msg=f"Gartic Phone закрыт на {sum(states)} из {len(chosen)} ПК."
            if failed:
                msg+=" Нет подтверждения от ПК " + ", ".join(failed)
            self.window.statusBar().showMessage(msg,9000)
            if not self.invite_targets:
                self.invite_hint.setText(msg)
        finally:
            self.gartic_closing=False
            self.update_availability()

    def _gartic_quick(self):
        if self.invite_targets or self.busy:
            self.window._switch_page(1)
            return
        self._gartic_choose(())

    def _gartic_choose(self,initial):
        if self.busy or self.invite_targets or self.gartic_picker is not None:
            return
        room=_update_room(self.window.server)
        items=tuple((cid,s.label) for cid,s in self.window._active_clients().items())
        if not items:
            return
        dialog=self.gartic_picker=_GarticPicker(self.window,items,initial)
        def done(result):
            self.gartic_picker=None
            chosen=dialog.selected()
            dialog.deleteLater()
            if result!=QDialog.DialogCode.Accepted or not chosen or self.busy or self.invite_targets:
                return
            self.window._switch_page(1)
            active=self.window._active_clients()
            if room!=_update_room(self.window.server) or any(cid not in active or active[cid].label!=label for cid,label in chosen):
                self.invite_hint.setText("Состав класса изменился. Выберите ПК заново.")
                return
            self._gartic_begin(chosen)
        dialog.finished.connect(done)
        dialog.open()

    def _scope_clients(self):
        active = self.window._active_clients()
        if self.scope.currentData() == "first_four":
            return {cid: s for cid,s in active.items() if s.label.strip() in {"1","2","3","4"}}
        return active

    def _gartic_targets(self):
        active = self._scope_clients()
        one = self.target.currentData()
        return tuple((cid, s.label) for cid, s in active.items()
                     if self.scope.currentData() or cid == one)

    def _gartic_start(self):
        self._gartic_choose(self._gartic_targets())

    def _gartic_begin(self, targets, trial=False):
        if self.busy or self.invite_targets or self.gartic_closing or self.gartic_picker or not targets or (trial and len(targets)!=1):
            return False
        self.invite_room = _update_room(self.window.server)
        self.invite_targets = targets
        self.invite_token = token = object()
        self.gartic_trial = (targets[0], self.invite_room, "Ждём лобби учителя.") if trial else None
        self.invite_hint.setToolTip("")
        self.invite_timer.start(300000)
        self.invite_stop.show()
        labels=", ".join(label for _,label in targets)
        self.invite_hint.setToolTip(labels)
        self.invite_hint.setText("Жду вашего входа в лобби.")
        self.update_availability()
        self._gartic_host(token, trial)
        return True

    def _gartic_host(self, token, trial):
        proc = QProcess(self)
        self.gartic_session = proc
        self.gartic_hosts[proc] = self.invite_room
        self.update_availability()
        proc.setWorkingDirectory(str(Path(sys._MEIPASS)/"oracle-gartic"))
        def read():
            while proc.canReadLine():
                line = bytes(proc.readLine()).decode("ascii","ignore").strip()
                if proc is not self.gartic_session:
                    continue
                if line=="TWO" and trial and self.gartic_trial:
                    self.gartic_trial = (*self.gartic_trial[:2],"У учителя в лобби два игрока.")
                if token is not self.invite_token or not self.invite_targets:
                    continue
                if line.startswith("ROOM ") and _GARTIC_CODE.fullmatch(line[5:]):
                    if trial:
                        self.gartic_trial = (*self.gartic_trial[:2],"Лобби создано. Приглашение отправляется.")
                    if self.gartic_picker is not None:
                        self._gartic_deferred=(token,line[5:])
                    else:
                        self._gartic_send(line[5:], self.invite_targets, self.invite_room)
                elif line in ("MANUAL","ERROR"):
                    self._gartic_cancel()
                    self.invite_hint.setText("Не удалось получить ссылку. Вставьте приглашение вручную.")
        def ended(*args):
            self.gartic_hosts.pop(proc,None)
            if not self.window.isHidden():
                self.update_availability()
            if proc is self.gartic_session and token is self.invite_token and self.invite_targets:
                self._gartic_cancel()
                self.invite_hint.setText("Окно закрыто. Приглашение не отправлено.")
        proc.readyReadStandardOutput.connect(read)
        proc.finished.connect(ended)
        proc.finished.connect(proc.deleteLater)
        proc.errorOccurred.connect(ended)
        proc.started.connect(lambda: proc.write(b"TEST\n" if trial else b"HOST\n"))
        proc.start(str(Path(sys._MEIPASS)/"oracle-gartic"/"OracleGartic.exe"),[])

    def _gartic_cancel(self, _checked=False, keep=False):
        if not keep:
            self.invite_token = None
            self.gartic_trial = None
        self.invite_timer.stop()
        self.invite_targets = ()
        self.invite_room = None
        self.invite_stop.hide()
        self.invite_hint.setText("Создайте лобби для нового приглашения.")
        self.update_availability()

    def _gartic_expire(self):
        self._gartic_cancel()
        self.invite_hint.setText("Время вышло. Можно вставить ссылку вручную.")

    def _gartic_manual(self):
        if self.busy:
            return
        targets = self.invite_targets or self._gartic_targets()
        room = self.invite_room if self.invite_targets else _update_room(self.window.server)
        if not targets:
            return
        self._gartic_cancel(keep=True)
        text, ok = QInputDialog.getText(self, "Gartic Phone",
            f"Вставьте ссылку на комнату для {len(targets)} ПК")
        if ok:
            code = _gartic_parse(text)
            if code:
                self._gartic_send(code, targets, room)
            else:
                self.invite_hint.setText("Нужна ссылка из кнопки «Пригласить» с кодом комнаты.")

    def _gartic_send(self, code, targets, room):
        self._gartic_cancel(keep=True)
        if self.busy or not targets or room != _update_room(self.window.server):
            self.invite_hint.setText("Кабинет изменился. Выберите получателей заново.")
            return
        self.busy = True
        self.update_availability()
        self.gartic_busy = True
        self.gartic_closing_targets.clear()
        self.gartic_desks.setdefault(room,set()).update(targets)
        self.update_availability()
        self.invite_hint.setText("Отправка приглашения…")
        _console._spawn_task(self.execute(_GARTIC_JOIN, "Gartic Phone", targets, {"room": code}, room))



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
        active = self._scope_clients()
        scoped = bool(self.scope.currentData())
        waiting = bool(self.invite_targets)
        self.target.setEnabled(not waiting and not scoped and not self.busy and bool(active))
        self.target.setVisible(not scoped and not waiting)
        self.scope.setVisible(not waiting)
        self.target_note.setText("Приглашение для ПК " + ", ".join(label for _,label in self.invite_targets) if waiting else f"Онлайн: {len(active)}")
        self.scope.setEnabled(not self.busy and not waiting)
        enabled = (bool(active) if scoped else self.target.currentData() in active) and not self.busy
        if hasattr(self, "quick_game"):
            self.quick_close.setEnabled(not self.gartic_closing and (self.gartic_busy or not self.busy) and bool(self.window._active_clients() or self.gartic_hosts))
            self.quick_game.setEnabled(bool(self.window._active_clients()) and not self.busy and not self.gartic_closing)
            self.quick_game.setText("Gartic Phone · жду лобби" if waiting else "Gartic Phone · выбор ПК")
        self.invite_start.setEnabled(bool(self.window._active_clients()) and not self.busy and not waiting and not self.gartic_closing)
        self.invite_manual.setEnabled(not self.gartic_closing and ((waiting and not self.busy) or enabled))
        if waiting and self.invite_room != _update_room(self.window.server):
            self._gartic_cancel()
            return
        enabled = enabled and not waiting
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
        active = self._scope_clients()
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

    async def execute(self, command, title, targets, params=None, room=None):
        self.result_title.setText(title)
        self.results.setRowCount(len(targets))
        for row, (_, label) in enumerate(targets):
            self.write_row(row, label, "Ожидание", "Запрос отправляется.")

        async def request(row, cid, label):
            try:
                if command == _GARTIC_JOIN:
                    if (cid,label) in self.gartic_closing_targets:
                        self.write_row(row,label,"Отмена","Игра закрывается.")
                        return False
                    session = self.window._active_clients().get(cid)
                    if session is None or session.label != label or _update_room(self.window.server) != room:
                        self.write_row(row, label, "Пропуск", "Парты нет в текущем кабинете.")
                        return False
                packet = dict(params or {})
                number = NUMBERED_PC.fullmatch(label.strip())
                if command == _GARTIC_JOIN and number and re.fullmatch("[0-9]{1,3}",number[1]):
                    packet["desk"] = number[1]
                reply = await self.window.server.send_command(cid, command, packet, timeout=14)
                if command == _GARTIC_JOIN and reply.get("ok"):
                    for _ in range(35):
                        if (cid,label) in self.gartic_closing_targets:
                            self.write_row(row,label,"Отмена","Игра закрывается.")
                            return False
                        if (reply.get("data") or {}).get("state") != "pending":
                            break
                        self.write_row(row,label,"Вход","Ожидаем лобби.")
                        await asyncio.sleep(1.8)
                        if room != _update_room(self.window.server) or self.window._active_clients().get(cid) is not session:
                            self.write_row(row,label,"Пропуск","Соединение с партой изменилось.")
                            return False
                        reply = await self.window.server.send_command(cid,_GARTIC_STATUS,{},timeout=5)
                    if reply.get("ok") and (reply.get("data") or {}).get("state") != "joined":
                        self.write_row(row,label,"Нет подтверждения",(reply.get("data") or {}).get("message") or "Проверьте версию ученика.")
                        return False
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
            if command == _GARTIC_JOIN:
                self.invite_hint.setText(f"Вход в лобби подтверждён на {sum(outcome)} из {len(outcome)} ПК.")
        finally:
            self.gartic_busy = False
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
    panel = window.oracle_controls
    window.server._gartic_panel = panel
    files = window.btn_files
    quick_layout = files.parentWidget().layout()
    panel.quick_game = QPushButton("Gartic Phone · выбор ПК", files.parentWidget())
    panel.quick_game.setToolTip("Выбрать одну парту, несколько ПК или весь класс для игры.")
    panel.quick_game.setMinimumHeight(36)
    panel.quick_game.setCursor(Qt.CursorShape.PointingHandCursor)
    panel.quick_game.setObjectName("GarticStart")
    panel.quick_game.clicked.connect(panel._gartic_quick)
    panel.quick_close=QPushButton("×",files.parentWidget())
    panel.quick_close.setObjectName("GarticClose")
    panel.quick_close.setAccessibleName("Закрыть Gartic Phone")
    panel.quick_close.setToolTip("Выбрать ПК и закрыть Gartic Phone")
    panel.quick_close.setFixedSize(38,36)
    panel.quick_close.setCursor(Qt.CursorShape.PointingHandCursor)
    panel.quick_close.clicked.connect(panel._gartic_stop_picker)
    game_row=QHBoxLayout()
    game_row.setSpacing(6)
    game_row.addWidget(panel.quick_game,1)
    game_row.addWidget(panel.quick_close)
    quick_layout.insertLayout(quick_layout.indexOf(files),game_row)
    panel.update_availability()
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
        if not window.oracle_controls.invite_targets and not window.oracle_controls.busy:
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
