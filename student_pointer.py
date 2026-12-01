"""Draw teacher annotations in translucent Windows that do not receive input."""
from PySide6.QtCore import QObject, QPointF, QRectF, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QApplication, QWidget
from student_app.handlers.screen_capture import get_monitor_rect, list_monitors


_POINTER_COLOR = QColor("#ffb449")
_POINTER_OUTLINE = QColor("#302136")


class PointerWindow(QWidget):
    def __init__(self, screen, native_rect, capture_rect):
        window = Qt.WindowType
        super().__init__(None, window.Tool | window.FramelessWindowHint | window.WindowStaysOnTopHint
                         | window.WindowTransparentForInput | window.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWindowTitle("Oracle · Указка учителя")
        self.winId()
        self.windowHandle().setScreen(screen)
        self.setGeometry(screen.geometry())
        self.native_rect = native_rect
        self.capture_rect = capture_rect
        self.snapshot = None

    def point(self, coordinates):
        x, y, width, height = self.capture_rect
        left, top, screen_width, screen_height = self.native_rect
        return QPointF((x + coordinates[0] * (width - 1) - left) * self.width() / screen_width,
                       (y + coordinates[1] * (height - 1) - top) * self.height() / screen_height)

    def paintEvent(self, event):
        if self.snapshot is None:
            return
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(_POINTER_COLOR, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                Qt.PenJoinStyle.RoundJoin))
            for path in self.snapshot["paths"]:
                painter.drawPolyline(QPolygonF([self.point(point) for point in path]))
            painter.setBrush(QColor(255, 180, 73, 64))
            for mark in self.snapshot["marks"]:
                painter.drawEllipse(self.point(mark), 12, 12)

            location = self.snapshot["position"]
            if location is not None and self.rect().contains(self.point(location).toPoint()):
                self._paint_cursor(painter, self.point(location))
        finally:
            painter.end()

    def _paint_cursor(self, painter, point):
        painter.setPen(QPen(_POINTER_OUTLINE, 2))
        painter.setBrush(_POINTER_COLOR)
        painter.drawPolygon(QPolygonF([point + QPointF(x, y) for x, y in (
            (0, 0), (0, 24), (6, 18), (10, 26), (14, 24), (10, 16), (20, 16),
        )]))
        label = "Учитель"
        width = painter.fontMetrics().horizontalAdvance(label) + 18
        left = max(0, min(point.x() + 16, self.width() - width - 2))
        top = max(0, min(point.y() + 20, self.height() - 24))
        box = QRectF(left, top, width, 22)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_POINTER_OUTLINE)
        painter.drawRoundedRect(box, 7, 7)
        painter.setPen(QColor("#fff6e9"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, label)


class StudentPointer(QObject):
    received = Signal(dict)

    def __init__(self):
        super().__init__()
        self._windows = []
        self._monitor = None
        self._last = None
        self._closed = False
        self._expiry = QTimer(self)
        self._expiry.setSingleShot(True)
        self._expiry.timeout.connect(self.clear)
        self.received.connect(self.apply, Qt.ConnectionType.QueuedConnection)
        app = QApplication.instance()
        app.screenAdded.connect(self._reset_windows)
        app.screenRemoved.connect(self._reset_windows)

    def _reset_windows(self, *_):
        self.clear()
        self._monitor = None
        for window in self._windows:
            window.deleteLater()
        self._windows.clear()

    def _set_monitor(self, monitor):
        self._reset_windows()
        capture_rect = get_monitor_rect(monitor)
        screens = {(screen.geometry().x(), screen.geometry().y()): screen
                   for screen in QApplication.screens()}
        for entry in list_monitors():
            if monitor and entry["index"] != monitor:
                continue
            native_rect = (entry["left"], entry["top"], entry["width"], entry["height"])
            screen = screens.get(native_rect[:2])
            if screen is not None and native_rect[2] > 0 and native_rect[3] > 0:
                self._windows.append(PointerWindow(screen, native_rect, capture_rect))
        self._monitor = monitor

    @Slot(dict)
    def apply(self, snapshot):
        if self._closed:
            return
        if snapshot["position"] is None and not (snapshot["marks"] or snapshot["paths"]):
            self.clear()
            return
        if snapshot["monitor"] != self._monitor:
            self._set_monitor(snapshot["monitor"])
        self._expiry.start(1800)
        if snapshot != self._last:
            for window in self._windows:
                window.snapshot = snapshot
                if window.isHidden():
                    window.show()
                window.update()
            self._last = snapshot

    def clear(self):
        self._expiry.stop()
        self._last = None
        for window in self._windows:
            window.hide()
            window.snapshot = None

    def stop(self):
        self._closed = True
        self._reset_windows()
        self.deleteLater()
