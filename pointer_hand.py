"""The pointer-mode hand. Its index fingertip marks the selected coordinate."""
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen, QPixmap


_HAND_TIP = QPointF(14, 2)
_HAND_FILL = QColor("#ffb449")
_HAND_INK = QColor("#302136")


def _paint_pointer_hand(painter, tip):
    painter.save()
    painter.translate(tip - _HAND_TIP)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(_HAND_INK, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(_HAND_FILL)
    hand = QPainterPath(QPointF(11, 22))
    hand.lineTo(11, 5)
    hand.cubicTo(11, 1, 17, 1, 17, 5)
    hand.lineTo(17, 16)
    hand.cubicTo(18, 12, 23, 13, 24, 17)
    hand.cubicTo(26, 14, 30, 16, 30, 20)
    hand.cubicTo(32, 18, 36, 19, 36, 23)
    hand.lineTo(36, 29)
    hand.cubicTo(36, 34, 33, 36, 32, 40)
    hand.lineTo(15, 40)
    hand.cubicTo(14, 36, 12, 34, 10, 32)
    hand.lineTo(3, 23)
    hand.cubicTo(0, 18, 5, 16, 8, 19)
    hand.closeSubpath()
    painter.drawPath(hand)
    for x, y in ((17, 16), (24, 17), (30, 20)):
        painter.drawLine(QPointF(x, y), QPointF(x, y + 5))
    painter.restore()


def _teacher_hand_cursor(scale):
    image = QPixmap(round(39 * scale), round(43 * scale))
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    try:
        _paint_pointer_hand(painter, _HAND_TIP)
    finally:
        painter.end()
    return QCursor(image, int(_HAND_TIP.x()), int(_HAND_TIP.y()))
