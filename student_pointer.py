"""Draw teacher annotations in translucent Windows that do not receive input."""
from PySide6.QtCore import QObject, QPointF, QRect, QRectF, QTimer, QVariantAnimation, Qt, Signal, Slot
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QTransform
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
        _paint_pointer_hand(painter, point)
        label = "Учитель"
        width = painter.fontMetrics().horizontalAdvance(label) + 18
        left = max(0, min(point.x() + 26, self.width() - width - 2))
        top = max(0, min(point.y() + 40, self.height() - 24))
        box = QRectF(left, top, width, 22)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_POINTER_OUTLINE)
        painter.drawRoundedRect(box, 7, 7)
        painter.setPen(QColor("#fff6e9"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, label)


class NoticeEdge(QWidget):
    def __init__(self, flags, side):
        super().__init__(None, flags)
        self.side = side
        self.strength = 1.0

    def paintEvent(self, event):
        w, h = self.width(), self.height()
        directions = ((0, 0, 0, h), (0, h, 0, 0), (0, 0, w, 0), (w, 0, 0, 0))
        gradient = QLinearGradient(*directions[self.side])
        for stop, alpha in ((0.0, 255), (0.24, 255), (0.46, 196), (1.0, 0)):
            gradient.setColorAt(stop, QColor(40, 224, 170, round(0.25 * alpha * self.strength)))
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), gradient)
        painter.end()


class ModeNotice(QWidget):
    def __init__(self):
        flags = Qt.WindowType
        overlay_flags = (flags.Tool | flags.FramelessWindowHint | flags.WindowStaysOnTopHint
                         | flags.WindowTransparentForInput | flags.WindowDoesNotAcceptFocus)
        super().__init__(None, overlay_flags)
        # Separate narrow windows let Windows animate the edges without repainting the desktop.
        self.edges = [NoticeEdge(overlay_flags, side) for side in range(4)]
        for edge in self.edges:
            self.destroyed.connect(edge.deleteLater)
        for window in (self, *self.edges):
            window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            window.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            window.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            window.winId()
        self.setWindowOpacity(0.35)
        self.lettering = QPainterPath()
        self.pulse = QVariantAnimation(self)
        self.pulse.setDuration(2500)
        self.pulse.setKeyValues([(0.0, 1.0), (0.12, 1.0), (0.38, 0.16),
                                 (0.62, 0.85), (1.0, 0.5)])
        self.pulse.valueChanged.connect(self._shade_edges)
        self.ambient = QVariantAnimation(self)
        self.ambient.setDuration(3200)
        self.ambient.setLoopCount(-1)
        self.ambient.setKeyValues([(0.0, 0.5), (0.5, 0.16), (1.0, 0.5)])
        self.ambient.valueChanged.connect(self._shade_edges)
        self.pulse.finished.connect(self._continue_glow)

    def _continue_glow(self):
        self.hide()
        self.ambient.start()

    def _shade_edges(self, strength):
        for edge in self.edges:
            if round(strength * 64) == round(edge.strength * 64):
                continue
            edge.strength = strength
            edge.update()

    def _layout_text(self, area, message):
        available_w, available_h = max(1, area.width() - 88), max(1, area.height() - 80)
        font = QFont("Segoe UI")
        font.setBold(True)
        font.setPixelSize(126)
        self.setFont(font)
        metrics = QFontMetricsF(font, self)
        lines = [message] if metrics.horizontalAdvance(message) <= available_w else message.split(" ", 1)
        paths = []
        for line in lines:
            path = QPainterPath()
            path.addText(QPointF(0, 0), font, line)
            paths.append(path)
        width = max(path.boundingRect().width() for path in paths)
        block = QPainterPath()
        top = 0
        for path in paths:
            ink = path.boundingRect()
            block.addPath(path.translated((width - ink.width()) / 2 - ink.left(), top - ink.top()))
            top += ink.height() + 0.10 * font.pixelSize()
        # Preserve letter height on wide displays and keep narrow displays legible.
        scale_y = min(1.0, available_h / block.boundingRect().height(), available_w / (0.72 * width))
        scale_x = min(scale_y, available_w / width)
        self.lettering = QTransform.fromScale(scale_x, scale_y).map(block).translated(28, 18)
        self.setAccessibleName(message)
        bounds = self.lettering.boundingRect().toAlignedRect()
        self.resize(bounds.right() + 29, bounds.bottom() + 19)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillPath(self.lettering, QColor("#fff5dc"))
        painter.end()

    def present(self, screen, message):
        self.dismiss()
        area = screen.geometry()
        for window in (self, *self.edges):
            window.windowHandle().setScreen(screen)

        self._layout_text(area, message)
        box = QRect(self.rect())
        box.moveCenter(area.center())
        self.setGeometry(box)

        x, y, w, h = area.getRect()
        band = max(1, min(48, max(28, round(min(w, h) * 0.04)), w // 4, h // 4))
        bars = (QRect(x, y, w, band), QRect(x, y + h - band, w, band),
                QRect(x, y + band, band, h - 2 * band), QRect(x + w - band, y + band, band, h - 2 * band))
        self._shade_edges(1.0)
        self.show()
        for edge, rect in zip(self.edges, bars):
            edge.setGeometry(rect)
            edge.show()
            edge.raise_()
        self.pulse.start()

    def dismiss(self):
        self.pulse.stop()
        self.ambient.stop()
        for edge in self.edges:
            edge.hide()
        self.hide()


class StudentPointer(QObject):
    received = Signal(dict)
    mode_changed = Signal(str, int)

    def __init__(self):
        super().__init__()
        self._windows = []
        self._monitor = None
        self._last = None
        self._closed = False
        self._notice = None
        self.mode_changed.connect(self._show_notice, Qt.ConnectionType.QueuedConnection)
        self._expiry = QTimer(self)
        self._expiry.setSingleShot(True)
        self._expiry.timeout.connect(self.clear)
        self.received.connect(self.apply, Qt.ConnectionType.QueuedConnection)
        app = QApplication.instance()
        app.screenAdded.connect(self._reset_windows)
        app.screenRemoved.connect(self._reset_windows)
        app.screenRemoved.connect(self._hide_notice)

    def _hide_notice(self, *_):
        if self._notice is not None:
            self._notice.dismiss()

    @Slot(str, int)
    def _show_notice(self, mode, monitor):
        self._hide_notice()
        if self._closed or mode == "off":
            return
        screen = QApplication.primaryScreen()
        if monitor:
            entry = next((item for item in list_monitors() if item["index"] == monitor), None)
            if entry is None:
                return
            screen = next((item for item in QApplication.screens()
                           if (item.geometry().x(), item.geometry().y()) == (entry["left"], entry["top"])), None)
        if screen is None:
            return
        if self._notice is None:
            self._notice = ModeNotice()
        self._notice.present(screen, "Управление захвачено!" if mode == "control" else "Смотри сюда!")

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
        self._hide_notice()
        if self._notice is not None:
            self._notice.deleteLater()
            self._notice = None
        self._reset_windows()
        self.deleteLater()
