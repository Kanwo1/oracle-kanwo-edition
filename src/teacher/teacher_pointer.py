"""Point and annotate from the live view without sending mouse or keyboard input."""
import asyncio
from collections import deque
from functools import wraps
import time

from PySide6.QtCore import QEvent, QObject, QSettings, QTimer, Qt
from PySide6.QtWidgets import QMessageBox, QPushButton
from teacher_app.ui.remote_view import RemoteControlDialog


def _add_attention_button(window):
    files = window.btn_files
    button = QPushButton(files.parentWidget())
    button.setCheckable(True)
    button.setToolTip("При включении управления или указки ученик увидит надпись и свечение по краям экрана.")
    settings = QSettings(str(window.config_path.with_suffix(".ui.ini")), QSettings.Format.IniFormat)

    def label(enabled):
        button.setText("Привлечь внимание · " + ("ВКЛ" if enabled else "ВЫКЛ"))

    def changed(enabled):
        label(enabled)
        settings.setValue("connection/attention", enabled)
        settings.sync()
        if settings.status() != QSettings.Status.NoError:
            QMessageBox.warning(window, "Oracle", "Выбранный режим действует до выхода. Не удалось сохранить настройку.")

    button.setChecked(settings.value("connection/attention", True, type=bool))
    label(button.isChecked())
    button.toggled.connect(changed)
    layout = files.parentWidget().layout()
    layout.insertWidget(layout.indexOf(files), button)
    window.server.attention_button = button


class StudentCursorView(QObject):
    """Keep one read-only request in flight for the currently displayed desk."""
    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog
        self.monitor = None
        self.generation = 0
        self.request = None
        self.last_reply = 0
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.poll)
        dialog.finished.connect(self.stop)
        dialog.installEventFilter(self)
        dialog.monitor_combo.currentIndexChanged.connect(self.sync)
        self.sync()

    def sync(self, *_):
        monitor = self.dialog.monitor_combo.currentData()
        visible = self.dialog.isVisible() and not self.dialog.isMinimized()
        self.select(int(monitor) if visible and monitor is not None else None)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Hide:
            self.stop()
        elif event.type() in (QEvent.Type.Show, QEvent.Type.WindowStateChange):
            self.sync()
        return False

    def select(self, monitor):
        if self.monitor == monitor:
            return
        self.stop()
        if monitor is not None:
            self.monitor = monitor
            self.dialog.canvas._cursor_monitor = monitor
            self.timer.start(33)

    def stop(self, *_):
        self.generation += 1
        self.monitor = None
        self.timer.stop()
        self.dialog.canvas.set_student_point(None)
        self.dialog.canvas._cursor_monitor = None

    def poll(self):
        if self.monitor is None or self.monitor != self.dialog.canvas._frame_monitor:
            return
        if time.monotonic() - self.last_reply > .9:
            self.dialog.canvas.set_student_point(None)
        if self.request is None or self.request.done():
            self.request = asyncio.create_task(self._receive(self.monitor, self.generation))

    async def _receive(self, monitor, generation):
        previous = self.dialog.canvas._student_point
        try:
            reply = await self.dialog.server.send_command(
                self.dialog.client_id, _CURSOR_SAMPLE, {"monitor": monitor, "previous": previous}, timeout=2)
        except (OSError, TimeoutError, ConnectionError):
            reply = {}
        if self.generation != generation:
            return
        if not reply.get("ok"):
            self.dialog.canvas.set_student_point(None)
            # Older agents reject the query. A slower retry also covers transient disconnects.
            self.timer.setInterval(3000)
            return
        self.timer.setInterval(33)
        data = reply.get("data") or {}
        point = data.get("point")
        if (data.get("monitor") != monitor or not isinstance(point, list) or len(point) != 3
                or not all(type(v) is int for v in point) or point[0] not in _WINDOWS_CURSORS
                or not all(0 <= v <= _CURSOR_SCALE for v in point[1:])):
            point = None
        self.last_reply = time.monotonic()
        self.dialog.canvas.set_student_point(point)


class TeacherPointer(QObject):
    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog
        self.canvas = dialog.canvas
        self.server, self.client_id = dialog.server, dialog.client_id
        self.button = QPushButton("Указка учителя", dialog.control_btn.parentWidget())
        self.button.setCheckable(True)
        self.button.setToolTip("Левый щелчок ставит метку, правая кнопка открывает меню заметок и стикеров.")
        toolbar = self.button.parentWidget().layout()
        toolbar.insertWidget(toolbar.indexOf(dialog.control_btn) + 1, self.button)
        self.button.toggled.connect(self.toggle)
        dialog.control_btn.toggled.connect(self._control_toggled)
        dialog.monitor_combo.currentIndexChanged.connect(self.stop)
        dialog.finished.connect(self.stop)
        self.canvas.installEventFilter(self)
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._flush)
        self._active = False
        self.student_cursor = StudentCursorView(dialog)
        self._monitor = 1
        self._position = None
        self._drag = None
        self._marks = deque(maxlen=_MAX_POINTER_MARKS)
        self._paths = deque(maxlen=_MAX_POINTER_PATHS)
        self._last_sent_at = 0.0
        self._last_snapshot = None
        self._pending = None
        self._sender = None
        self._check = None
        self.sticker = TeacherSticker(self)
        self._notice_mode = "off"
        self._notice_tasks = set()
        self.attention_button = getattr(self.server, "attention_button", None)
        if self.attention_button is not None:
            self.attention_button.toggled.connect(self._attention_changed)
        if dialog.control_btn.isChecked():
            self._set_notice("control")

    def stop(self, *_):
        self.button.setChecked(False)

    def _control_toggled(self, enabled):
        if enabled:
            self.stop()
            self._set_notice("control")
        elif self._notice_mode == "control":
            self._set_notice("off")

    def _attention_changed(self, enabled):
        if not enabled:
            self._set_notice("off")

    def _set_notice(self, mode):
        if mode != "off" and self.attention_button is not None and not self.attention_button.isChecked():
            return
        if self._notice_mode == mode:
            return
        self._notice_mode = mode
        current = self.dialog.monitor_combo.currentData()
        monitor = int(current) if current is not None else 1
        task = asyncio.create_task(self._send_notice(mode, monitor))
        self._notice_tasks.add(task)
        task.add_done_callback(self._notice_tasks.discard)

    async def _send_notice(self, mode, monitor):
        try:
            await self.server.send_command(self.client_id, _MODE_NOTICE,
                                           {"mode": mode, "monitor": monitor}, timeout=3)
        except OSError:
            pass

    def toggle(self, enabled):
        if enabled:
            self.dialog.control_btn.setChecked(False)
            self._check = asyncio.create_task(self._start())
            return
        if self._check is not None:
            self._check.cancel()
            self._check = None
        if self._active:
            self._active = False
            self._set_notice("off")
            self.timer.stop()
            self._position = self._drag = None
            self._marks.clear()
            self._paths.clear()
            self._queue(self._snapshot(time.monotonic()))
            if self.dialog.control_btn.isChecked():
                self.canvas._set_control_cursor()
            else:
                self.canvas.setCursor(Qt.CursorShape.ArrowCursor)
        self.button.setText("Указка учителя")
        self.dialog._update_footer_label(self.dialog.control_btn.isChecked())

    async def _start(self):
        try:
            reply = await self.server.send_command(self.client_id, _POINTER_STATUS, {}, timeout=3)
        except Exception:
            reply = {}
        self._check = None
        if not self.button.isChecked():
            return
        if not reply.get("ok") or (reply.get("data") or {}).get("version") != _POINTER_VERSION:
            self.stop()
            self.dialog.info_label.setText("Для указки нужен подключённый ПК с обновлённым Oracle.")
            return

        monitor = self.dialog.monitor_combo.currentData()
        self._monitor = int(monitor) if monitor is not None else 1
        self._active = True
        self._set_notice("pointer")
        self._last_snapshot = None
        self.canvas.setCursor(_teacher_hand_cursor(self.canvas.devicePixelRatioF()))
        self.button.setText("Указка: ВКЛ")
        self.dialog.info_label.setText("Левая кнопка — метка или линия. Правая кнопка — заметка или стикер.")
        if not self.sticker.available:
            self.sticker.refresh()
        self.timer.start()

    def eventFilter(self, watched, event):
        if not self._active or watched is not self.canvas:
            return False
        kind = event.type()
        if kind == QEvent.Type.ContextMenu:
            return True
        if kind == QEvent.Type.Leave:
            self._position = None
            self._finish_drag()
        elif kind == QEvent.Type.MouseMove:
            self._move(event.position())
        elif kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseButtonRelease):
            if event.button() == Qt.MouseButton.RightButton:
                if kind == QEvent.Type.MouseButtonRelease:
                    point = self.canvas._map_pos(event.position())
                    if point is not None:
                        self.sticker.show_menu(event.globalPosition().toPoint(), self._monitor, point)
            elif event.button() == Qt.MouseButton.LeftButton:
                self._move(event.position())
                if kind == QEvent.Type.MouseButtonRelease:
                    self._finish_drag(mark=True)
                elif self._position is not None:
                    self._drag = [self._position]
        else:
            return False
        return True

    def _move(self, location):
        point = self.canvas._map_pos(location)
        self._position = None if point is None else tuple(round(value, 4) for value in point)
        if self._position is None:
            self._finish_drag()
        elif self._drag and self._position != self._drag[-1]:
            start = self._drag[0]
            if len(self._drag) > 1 or abs(self._position[0] - start[0]) + abs(self._position[1] - start[1]) > .005:
                if len(self._drag) >= _MAX_POINTER_POINTS:
                    self._drag = self._drag[::2] + [self._drag[-1]]
                self._drag.append(self._position)

    def _finish_drag(self, mark=False):
        if not self._drag:
            return
        now = time.monotonic()
        if len(self._drag) > 1:
            self._paths.append((now + 3, tuple(self._drag)))
        elif mark and self._position is not None:
            self._marks.append((now + 2, self._position))
        self._drag = None

    def _snapshot(self, now):
        marks = [point for expires, point in self._marks if expires > now]
        paths = [path for expires, path in self._paths if expires > now]
        if self._drag and len(self._drag) > 1:
            paths = paths[-(_MAX_POINTER_PATHS - 1):] + [tuple(self._drag)]
        return {"event": _POINTER_EVENT, "monitor": self._monitor, "position": self._position,
                "marks": marks, "paths": [list(path) for path in paths]}

    def _flush(self):
        now = time.monotonic()
        snapshot = self._snapshot(now)
        has_annotations = snapshot["position"] is not None or snapshot["marks"] or snapshot["paths"]
        if snapshot != self._last_snapshot or (has_annotations and now - self._last_sent_at >= .5):
            self._last_sent_at = now
            self._last_snapshot = snapshot
            self._queue(snapshot)

    def _queue(self, snapshot):
        self._pending = snapshot
        if self._sender is None:
            self._sender = asyncio.create_task(self._send_latest())

    async def _send_latest(self):
        try:
            while self._pending is not None:
                payload, self._pending = self._pending, None
                try:
                    await asyncio.wait_for(
                        self.server.send_remote_input(self.client_id, payload), timeout=1,
                    )
                except (OSError, TimeoutError):
                    # The receiver hides the overlay automatically if the connection stalls.
                    pass
        finally:
            self._sender = None


_original_pointer_dialog_init = RemoteControlDialog.__init__
_original_pointer_dialog_close = RemoteControlDialog.closeEvent


@wraps(_original_pointer_dialog_init)
def _pointer_dialog_init(dialog, *args, **kwargs):
    _original_pointer_dialog_init(dialog, *args, **kwargs)
    dialog.teacher_pointer = TeacherPointer(dialog)


@wraps(_original_pointer_dialog_close)
def _pointer_dialog_close(dialog, event):
    dialog.teacher_pointer.stop()
    dialog.teacher_pointer.student_cursor.stop()
    dialog.teacher_pointer._set_notice("off")
    _original_pointer_dialog_close(dialog, event)


RemoteControlDialog.__init__ = _pointer_dialog_init
RemoteControlDialog.closeEvent = _pointer_dialog_close
