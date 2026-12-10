"""An acknowledged, renewable control lease independent of the attention overlay."""
import asyncio
import uuid
from functools import wraps

from PySide6.QtCore import QEvent, QObject, QTimer
from teacher_app.ui.remote_view import RemoteControlDialog

_oi_base_toggle = RemoteControlDialog._toggle_control
_oi_base_fullscreen = RemoteControlDialog._toggle_fullscreen
_oi_base_dialog_init = RemoteControlDialog.__init__
_oi_base_dialog_close = RemoteControlDialog.closeEvent
_OI_ACTIVE_LABEL = "Управление включено. Ввод ученика заблокирован до отключения управления."


class OracleControlSession(QObject):
    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog
        self.token = None
        self.ready = False
        self.generation = 0
        self.task = None
        self.pending = set()
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.renew)
        self.fullscreen_refocus = QTimer(self)
        self.fullscreen_refocus.setSingleShot(True)
        self.fullscreen_refocus.timeout.connect(self._finish_fullscreen_change)
        dialog.finished.connect(self.stop)
        dialog.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Hide and not self.fullscreen_refocus.isActive():
            self.stop()
        return False

    def toggle_fullscreen(self, enabled):
        if self.ready:
            self.fullscreen_refocus.start(0)
        _oi_base_fullscreen(self.dialog, enabled)

    def _finish_fullscreen_change(self):
        if not self.ready:
            return
        if not self.dialog.isVisible() or self.dialog.isMinimized():
            self.stop()
            return
        # Clicking the toolbar transfers focus there. Restore it after Qt
        # switches the window mode, and refresh the native window reference.
        canvas = self.dialog.canvas
        canvas.setFocus()
        canvas._arm_keyboard_capture()
        if error := canvas._capture_error:
            self.stop()
            self.dialog.info_label.setText("Не удалось перехватить клавиатуру учителя: " + error)

    def _spawn(self, coroutine):
        try:
            task = asyncio.get_running_loop().create_task(coroutine)
        except RuntimeError:
            coroutine.close()
            return None
        self.pending.add(task)
        task.add_done_callback(self.pending.discard)
        return task

    def toggle(self, enabled):
        if not enabled:
            self.stop()
            return
        self.stop(update_button=False)
        self.generation += 1
        generation = self.generation
        self.dialog.canvas.set_control_enabled(False)
        self.dialog.control_btn.setText("Подключение управления…")
        self.task = self._spawn(self._start(generation))

    async def _command(self, command, token):
        return await self.dialog.server.send_command(self.dialog.client_id, command,
                                                     {"token":token}, timeout=2)

    async def _start(self, generation):
        if generation != self.generation or not self.dialog.control_btn.isChecked():
            return
        token = uuid.uuid4().hex
        # Keep the token before awaiting: disabling/closing can always revoke it.
        self.token = token
        try:
            reply = await self._command(_OI_START, token)
            if generation != self.generation or not self.dialog.control_btn.isChecked():
                await self._command(_OI_STOP, token)
                if self.token == token:
                    self.token = None
                return
            data = reply.get("data") or {}
            if not reply.get("ok") or not data.get("active") or data.get("protocol") != 1:
                raise OSError(reply.get("error") or "Обновите Oracle на ученическом ПК для исключительного управления.")
            self.ready = True
            _oi_base_toggle(self.dialog, True)
            if self.dialog.canvas._capture_error:
                raise OSError("Не удалось перехватить клавиатуру учителя: " + self.dialog.canvas._capture_error)
            self.dialog.info_label.setText(_OI_ACTIVE_LABEL)
            self.timer.start()
        except (OSError, TimeoutError, ConnectionError) as exc:
            if generation == self.generation:
                self.stop()
                self.dialog.info_label.setText(str(exc))

    def renew(self):
        if self.ready and (self.task is None or self.task.done()):
            self.task = self._spawn(self._renew(self.generation, self.token))

    async def _renew(self, generation, token):
        try:
            reply = await self._command(_OI_KEEP, token)
            data = reply.get("data") or {}
            if not reply.get("ok") or not data.get("active"):
                raise OSError("Управление отключено: ученический ПК не подтвердил блокировку ввода.")
            if generation == self.generation:
                self.dialog.info_label.setText(
                    "Windows отклонила удалённое нажатие. Управление активно, ввод ученика заблокирован."
                    if data.get("input_rejected") else _OI_ACTIVE_LABEL
                )
        except (OSError, TimeoutError, ConnectionError):
            if generation == self.generation:
                self.stop()
                self.dialog.info_label.setText("Связь управления потеряна. Ввод ученика автоматически освобождается.")

    def stop(self, *_, update_button=True):
        self.generation += 1
        self.timer.stop()
        self.fullscreen_refocus.stop()
        # Release held keys while the current token is still available.
        _oi_base_toggle(self.dialog, False)
        token, self.token = self.token, None
        self.ready = False
        if update_button and self.dialog.control_btn.isChecked():
            blocked = self.dialog.control_btn.blockSignals(True)
            self.dialog.control_btn.setChecked(False)
            self.dialog.control_btn.blockSignals(blocked)
            if hasattr(self.dialog, "teacher_pointer"):
                self.dialog.teacher_pointer._set_notice("off")
        if token:
            self._spawn(self._release(token))

    async def _release(self, token):
        try:
            await self._command(_OI_STOP, token)
        except (OSError, TimeoutError, ConnectionError):
            pass  # The independent pupil-side lease expires even if this packet is lost.

    def send(self, payload):
        if self.ready and self.token:
            self._spawn(self._send(dict(payload, control_token=self.token), self.generation))

    async def _send(self, payload, generation):
        try:
            await self.dialog.server.send_remote_input(self.dialog.client_id, payload)
        except (OSError, ConnectionError):
            if generation == self.generation:
                self.stop()


@wraps(_oi_base_dialog_init)
def _oi_dialog_init(dialog, *args, **kwargs):
    _oi_base_dialog_init(dialog, *args, **kwargs)
    dialog.oracle_control = OracleControlSession(dialog)
    dialog.control_btn.setToolTip("Перехватить мышь и клавиатуру. Ученик не сможет вводить команды до отключения управления.")


def _oi_toggle(dialog, enabled):
    if hasattr(dialog, "oracle_control"):
        dialog.oracle_control.toggle(enabled)
    else:
        _oi_base_toggle(dialog, enabled)


def _oi_fullscreen(dialog, enabled):
    control = getattr(dialog, "oracle_control", None)
    if control is None:
        _oi_base_fullscreen(dialog, enabled)
    else:
        control.toggle_fullscreen(enabled)


def _oi_send_remote(dialog, payload):
    if hasattr(dialog, "oracle_control"):
        dialog.oracle_control.send(payload)


def _oi_close_dialog(dialog, event):
    if hasattr(dialog, "oracle_control"):
        dialog.oracle_control.stop()
    _oi_base_dialog_close(dialog, event)


RemoteControlDialog.__init__ = _oi_dialog_init
RemoteControlDialog._toggle_control = _oi_toggle
RemoteControlDialog._toggle_fullscreen = _oi_fullscreen
RemoteControlDialog._send_input = _oi_send_remote
RemoteControlDialog.closeEvent = _oi_close_dialog
