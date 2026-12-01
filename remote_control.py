"""Forward keyboard input from the focused live view and mirror the student cursor."""
from PySide6.QtCore import QEvent, Qt
from teacher_app.ui import remote_view as _remote_view


_WINDOWS_CURSORS = {
    32512: Qt.CursorShape.ArrowCursor,
    32513: Qt.CursorShape.IBeamCursor,
    32514: Qt.CursorShape.WaitCursor,
    32515: Qt.CursorShape.CrossCursor,
    32516: Qt.CursorShape.UpArrowCursor,
    32642: Qt.CursorShape.SizeFDiagCursor,
    32643: Qt.CursorShape.SizeBDiagCursor,
    32644: Qt.CursorShape.SizeHorCursor,
    32645: Qt.CursorShape.SizeVerCursor,
    32646: Qt.CursorShape.SizeAllCursor,
    32648: Qt.CursorShape.ForbiddenCursor,
    32649: Qt.CursorShape.PointingHandCursor,
    32650: Qt.CursorShape.BusyCursor,
    32651: Qt.CursorShape.WhatsThisCursor,
}


class OracleRemoteCanvas(_remote_view.RemoteScreenCanvas):
    def __init__(self, on_input, parent=None):
        self._pressed_keys = {}
        self._remote_cursor = Qt.CursorShape.ArrowCursor
        super().__init__(on_input, parent)

    def event(self, event):
        if getattr(self, "_control_enabled", False) and self.hasFocus():
            kind = event.type()
            if kind == QEvent.Type.ShortcutOverride:
                event.accept()
                return True
            # QWidget.event normally handles Tab before calling keyPressEvent.
            if kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                self._forward_key(event, kind == QEvent.Type.KeyPress)
                event.accept()
                return True
        return super().event(event)

    def _forward_key(self, event, pressed):
        vk = event.nativeVirtualKey()
        if not vk:
            key = event.key()
            vk = _remote_view.QT_KEY_TO_VK.get(key, 0)
        identity = (event.nativeScanCode(), vk)
        if pressed:
            if 0 < vk <= 254 and vk != 0xE7:  # VK_PACKET carries text, not a physical key.
                self._pressed_keys[identity] = vk
                self._on_input({"event": "key_down", "vk": vk})
            elif (value := event.text()) and value.isprintable():
                self._on_input({"event": "key_text", "text": value})
        elif not event.isAutoRepeat() and (held := self._pressed_keys.pop(identity, None)) is not None:
            self._on_input({"event": "key_up", "vk": held})

    def _release_keys(self):
        for vk in reversed(tuple(self._pressed_keys.values())):
            self._on_input({"event": "key_up", "vk": vk})
        self._pressed_keys.clear()

    def focusOutEvent(self, event):
        self._release_keys()
        super().focusOutEvent(event)

    def set_control_enabled(self, enabled):
        if not enabled:
            self._release_keys()
        super().set_control_enabled(enabled)
        if enabled:
            self.setCursor(self._remote_cursor)

    def update_frame(self, jpeg):
        shape = _WINDOWS_CURSORS.get(frame_cursor_id(jpeg), Qt.CursorShape.ArrowCursor)
        if shape != self._remote_cursor:
            self._remote_cursor = shape
            if self._control_enabled:
                self.setCursor(shape)
        super().update_frame(jpeg)


_remote_view.RemoteScreenCanvas = OracleRemoteCanvas
_remote_view.QUALITY_PRESETS = tuple(
    ("Быстрое (720p, до 25 к/с)", width, quality, 25.0) if width == 1280
    else (title, width, quality, fps)
    for title, width, quality, fps in _remote_view.QUALITY_PRESETS
)
