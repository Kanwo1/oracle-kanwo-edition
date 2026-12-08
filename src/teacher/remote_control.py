"""Forward keyboard input from the focused live view and mirror the student cursor."""
from functools import wraps
from math import ceil
from time import monotonic

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF, QRegion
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


@cache
def _student_cursor_icon(shape):
    # Monochrome Windows cursors can be XOR masks. Use contrast-safe glyphs on any background.
    image = QImage(32, 32, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    ink, paper = QColor("#182528"), QColor("#ffffff")
    center = (16, 16)

    def lines(segments):
        for color, width in ((paper, 4.5), (ink, 2)):
            p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for x1, y1, x2, y2 in segments:
                p.drawLine(x1, y1, x2, y2)

    def polygon(points):
        p.setPen(QPen(paper, 1.8))
        p.setBrush(ink)
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))

    if shape == 32513:
        lines([(16,5,16,27),(12,5,20,5),(12,27,20,27)])
    elif shape == 32515:
        lines([(16,4,16,28),(4,16,28,16)])
    elif shape == 32649:
        center = (11, 3)
        polygon([(11,3),(14,3),(14,13),(17,11),(20,13),(23,13),(26,16),
                 (25,23),(21,29),(12,29),(5,18),(5,15),(8,15),(11,19)])
    elif shape in (32642, 32643, 32644, 32645, 32646, 32516):
        p.translate(16, 16)
        p.rotate({32642:45, 32643:-45, 32645:90, 32516:-90}.get(shape, 0))
        arrows = [(-12,0,12,0),(12,0,7,-5),(12,0,7,5)]
        if shape != 32516:
            arrows += [(-12,0,-7,-5),(-12,0,-7,5)]
        if shape == 32646:
            arrows += [(y1,x1,y2,x2) for x1,y1,x2,y2 in arrows]
        lines(arrows)
    elif shape == 32648:
        for color, width in ((paper, 5), (ink, 2)):
            p.setPen(QPen(color, width))
            p.drawEllipse(QRectF(5,5,22,22))
            p.drawLine(8,8,24,24)
    else:
        if shape != 32514:
            center = (3, 3)
            polygon([(3,3),(3,25),(9,20),(14,29),(18,27),(13,18),(23,18)])
        if shape in (32514, 32650):
            box = QRectF(7,7,18,18) if shape == 32514 else QRectF(17,3,11,11)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(paper, 4))
            p.drawEllipse(box)
            p.setPen(QPen(QColor("#267c86"), 2.5))
            p.drawArc(box, 0, 270 * 16)
        elif shape == 32651:
            p.setPen(ink)
            p.drawText(20, 13, "?")
    p.end()
    return image, *center


class _OracleNativeKeys(QObject):
    received = Signal(object)


class OracleRemoteCanvas(_remote_view.RemoteScreenCanvas):
    def __init__(self, on_input, parent=None):
        self._pressed_keys = {}
        self._remote_cursor = Qt.CursorShape.ArrowCursor
        self._student_point = None
        self._cursor_monitor = self._frame_monitor = None
        self._pending_move = None
        super().__init__(on_input, parent)
        self._move_timer = QTimer(self)
        self._move_timer.setSingleShot(True)
        self._move_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._move_timer.timeout.connect(self._flush_move)
        self._owns_focus = self.hasFocus()
        self._capture_epoch = 0
        self._capture_window = 0
        self._capture_error = None
        self._native_keys = _OracleNativeKeys(self)
        self._native_keys.received.connect(self._receive_native_key, Qt.ConnectionType.QueuedConnection)
        self._keyboard_capture = OracleKeyboardCapture(
            lambda: self._control_enabled and self._owns_focus and
                    _oi_u.GetForegroundWindow() == self._capture_window,
            lambda packet: self._native_keys.received.emit((self._capture_epoch, packet)))

    def _arm_keyboard_capture(self):
        if not hasattr(self, "_keyboard_capture"):
            return
        self._capture_error = None
        if self._control_enabled and self._owns_focus:
            self._capture_window = int(self.window().winId())
            self._keyboard_capture.receive = lambda packet, epoch=self._capture_epoch: self._native_keys.received.emit((epoch, packet))
            try:
                self._keyboard_capture.start()
            except OSError as exc:
                self._capture_error = str(exc)
        else:
            self._capture_epoch += 1
            self._keyboard_capture.stop()

    def _receive_native_key(self, sample):
        epoch, packet = sample
        if epoch != self._capture_epoch or not self._control_enabled or not self._owns_focus:
            return
        if self._pending_move is not None:
            self._flush_move()
        identity = (packet.get("scan", 0), packet["vk"], packet.get("extended", False))
        if packet["event"] == "key_down":
            self._pressed_keys[identity] = packet
            self._on_input(packet)
        elif self._pressed_keys.pop(identity, None) is not None:
            self._on_input(packet)

    def mouseMoveEvent(self, event):
        if not self._control_enabled:
            return
        coords = self._map_pos(event.position())
        if coords is None:
            return
        self._pending_move = {"event": "mouse_move", "x": coords[0], "y": coords[1],
                              "monitor": self._monitor_index}
        remaining = self._last_move_ts + 1 / 60 - monotonic()
        if remaining <= 0:
            self._flush_move()
        elif not self._move_timer.isActive():
            self._move_timer.start(ceil(remaining * 1000))

    def _flush_move(self):
        self._move_timer.stop()
        move, self._pending_move = self._pending_move, None
        if move is not None and self._control_enabled and move["monitor"] == self._monitor_index:
            self._last_move_ts = monotonic()
            self._on_input(move)

    def _discard_move(self):
        self._move_timer.stop()
        self._pending_move = None
        self._last_move_ts = 0

    def set_monitor_index(self, monitor_index):
        if self._monitor_index != monitor_index:
            self._discard_move()
        super().set_monitor_index(monitor_index)

    def hideEvent(self, event):
        self._discard_move()
        self._owns_focus = False
        self._arm_keyboard_capture()
        self._release_keys()
        super().hideEvent(event)

    def event(self, event):
        if self._pending_move is not None and event.type() in (
            QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick,
            QEvent.Type.MouseButtonRelease, QEvent.Type.Wheel,
            QEvent.Type.KeyPress, QEvent.Type.KeyRelease,
        ):
            self._flush_move()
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
            if not vk and Qt.Key.Key_F1 <= key <= Qt.Key.Key_F24:
                vk = 0x70 + key - Qt.Key.Key_F1
            if key == Qt.Key.Key_Backtab:
                vk = 9
        scan = event.nativeScanCode()
        extended = vk == 13 and bool(event.modifiers() & Qt.KeyboardModifier.KeypadModifier)
        identity = (scan, vk, extended)
        if pressed:
            if 0 < vk <= 254 and vk != 0xE7:  # VK_PACKET carries text, not a physical key.
                packet = oracle_key_packet(int(vk), int(scan), extended)
                self._pressed_keys[identity] = packet
                self._on_input(packet)
            elif (value := event.text()) and value.isprintable():
                self._on_input({"event": "key_text", "text": value})
        elif not event.isAutoRepeat() and (held := self._pressed_keys.pop(identity, None)) is not None:
            self._on_input(dict(held, event="key_up"))

    def _release_keys(self):
        for packet in reversed(tuple(self._pressed_keys.values())):
            self._on_input(dict(packet, event="key_up"))
        self._pressed_keys.clear()

    def focusOutEvent(self, event):
        self._owns_focus = False
        self._arm_keyboard_capture()
        self._discard_move()
        self._release_keys()
        super().focusOutEvent(event)

    def focusInEvent(self, event):
        self._owns_focus = True
        super().focusInEvent(event)
        self._arm_keyboard_capture()

    def set_control_enabled(self, enabled):
        if not enabled:
            self._discard_move()
            self._release_keys()
        super().set_control_enabled(enabled)
        self._owns_focus = self.hasFocus()
        self._arm_keyboard_capture()
        if enabled:
            self._set_control_cursor()
        self.update()

    def _set_control_cursor(self):
        self.setCursor(self._remote_cursor)

    def set_student_point(self, point):
        if self._student_point != point:
            old = self._student_point
            self._student_point = point
            # Two small repaint regions even when the cursor jumps across an HD frame.
            if self._cursor_monitor is not None and self._cursor_monitor == self._frame_monitor:
                region = QRegion()
                for sample in (old, point):
                    if sample:
                        tip = self._cursor_tip(sample)
                        region |= QRegion(QRectF(tip.x() - 30, tip.y() - 30, 60, 60).toAlignedRect())
                self.update(region)

    def _cursor_tip(self, point):
        rect = self._image_rect
        return QPointF(rect.left() + point[1] * (rect.width() - 1) / _CURSOR_SCALE,
                       rect.top() + point[2] * (rect.height() - 1) / _CURSOR_SCALE)

    def paintEvent(self, event):
        super().paintEvent(event)
        rect = self._image_rect
        if (not self._student_point or rect.isEmpty() or self._cursor_monitor is None
                or self._cursor_monitor != self._frame_monitor):
            return
        shape = self._student_point[0]
        tip = self._cursor_tip(self._student_point)
        painter = QPainter(self)
        try:
            painter.setClipRect(rect)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor("#19877f"), 1.5))
            painter.setBrush(QColor(160, 247, 232, 165))
            painter.drawEllipse(tip, 6, 6)
            # During control the native cursor follows the teacher immediately.
            # The small marker still shows the last confirmed student position.
            if self._control_enabled:
                return
            image, x, y = _student_cursor_icon(shape)
            if not image.isNull():
                scale = 28 / max(image.width(), image.height())
                target = QRectF(tip.x() - x * scale, tip.y() - y * scale,
                                image.width() * scale, image.height() * scale)
                painter.drawImage(target, image)
        finally:
            painter.end()

    def update_frame(self, jpeg):
        monitor = _capture_monitor(jpeg)
        changed = monitor != self._frame_monitor
        self._frame_monitor = monitor
        shape = _WINDOWS_CURSORS.get(frame_cursor_id(jpeg), Qt.CursorShape.ArrowCursor)
        if shape != self._remote_cursor or changed:
            self._remote_cursor = shape
            if self._control_enabled:
                self._set_control_cursor()
        super().update_frame(jpeg)


_remote_view.RemoteScreenCanvas = OracleRemoteCanvas
_remote_view.QUALITY_PRESETS = (
    ("HD Чёткое (1080p, 88%)", 1920, 88, 30.0),
    ("Плавно (720p, до 30 к/с)", 1280, 75, 30.0),
    *((name, width, quality, 30.0) for name, width, quality, _ in _remote_view.QUALITY_PRESETS if width not in (1920, 1280)),
)


_original_stream_dialog_init = _remote_view.RemoteControlDialog.__init__
_original_stream_frame = _remote_view.RemoteControlDialog.on_frame


@wraps(_original_stream_dialog_init)
def _init_stream_meter(dialog, *args, **kwargs):
    _original_stream_dialog_init(dialog, *args, **kwargs)
    dialog._stream_title = dialog.windowTitle()
    dialog._stream_frames = 0
    dialog._stream_meter = QTimer(dialog)
    dialog._stream_meter.setInterval(1000)

    def show_rate():
        now = monotonic()
        count = dialog._stream_frames
        rate = round(count / max(.001, now - dialog._stream_since))
        dialog.setWindowTitle(f"{dialog._stream_title} · {rate} к/с")
        dialog._stream_frames = 0
        dialog._stream_since = now
        if count == 0 or not dialog.isVisible():
            dialog._stream_meter.stop()

    dialog._stream_meter.timeout.connect(show_rate)
    dialog.finished.connect(dialog._stream_meter.stop)


@wraps(_original_stream_frame)
def _present_stream_frame(dialog, jpeg):
    _original_stream_frame(dialog, jpeg)
    if not dialog._stream_meter.isActive():
        dialog._stream_frames = 1
        dialog._stream_since = monotonic()
        dialog._stream_meter.start()
    else:
        dialog._stream_frames += 1


_remote_view.RemoteControlDialog.__init__ = _init_stream_meter
_remote_view.RemoteControlDialog.on_frame = _present_stream_frame
