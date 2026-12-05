"""Place the lesson on the selected student monitor in the Qt GUI thread."""
from contextvars import ContextVar
from functools import wraps

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtGui import QGuiApplication
from shared.protocol import MessageType, decode_json
from student_app.handlers.screen_capture import list_monitors
from student_app.network import client as _demo_client
from student_app.ui.tray_agent import StudentTrayAgent

# The packaged student's callback has three arguments. Keep the extra field
# in the receiving task until that callback emits the complete Qt event.
_received_demo_target = ContextVar("received_demo_target", default=0)
_demo_read_frame = _demo_client.read_frame


async def _read_demo_frame(*args, **kwargs):
    kind, body = await _demo_read_frame(*args, **kwargs)
    if kind == MessageType.DEMO_CONTROL:
        index = decode_json(body).get("target_monitor", 0)
        _received_demo_target.set(index if type(index) is int and 0 < index <= 2147483647 else 0)
    return kind, body


def _student_demo_screen(index):
    primary = QGuiApplication.primaryScreen()
    if index:
        for entry in list_monitors():
            if entry["index"] == index:
                for screen in QGuiApplication.screens():
                    rect = screen.geometry()
                    if (rect.x(), rect.y()) == (entry["left"], entry["top"]):
                        return screen
                break
    return primary


class StudentDemoDisplay(QObject):
    changed = Signal(bool, str, bool, int)

    def __init__(self, agent):
        super().__init__(agent.demo_overlay)
        self.agent = agent
        self.changed.connect(self.apply)

    def receive(self, active, title, fullscreen):
        self.changed.emit(active, title, fullscreen, _received_demo_target.get())

    @Slot(bool, str, bool, int)
    def apply(self, active, title, fullscreen, target):
        if not active:
            self.agent._on_demo_control(False, title, fullscreen)
            return
        overlay = self.agent.demo_overlay
        screen = _student_demo_screen(target)
        if screen is None:
            return
        overlay.set_hotkey_hint(self.agent.config.hotkey or "Ctrl+Alt+Shift+M")
        overlay._active = True
        overlay.banner_lbl.setText(title)
        if overlay._last_pixmap is None:
            overlay.screen_lbl.setText("Подключение к трансляции экрана учителя...")
        overlay.winId()
        handle = overlay.windowHandle()
        if handle.screen() != screen:
            overlay.hide()
            handle.setScreen(screen)
        # Windows chooses the fullscreen monitor from the native window's
        # normal position, even after QWindow.setScreen on mixed-DPI displays.
        area = screen.availableGeometry()
        overlay.resize(min(1100, area.width()), min(680, area.height()))
        overlay.move(area.center() - overlay.rect().center())
        overlay.showNormal()
        if fullscreen:
            overlay.setGeometry(screen.geometry())
            overlay.showFullScreen()
        overlay.raise_()
        overlay.activateWindow()


_demo_agent_init = StudentTrayAgent.__init__


@wraps(_demo_agent_init)
def _with_student_demo_display(agent, *args, **kwargs):
    _demo_agent_init(agent, *args, **kwargs)
    agent.demo_display = StudentDemoDisplay(agent)
    agent.client.on_demo_control = agent.demo_display.receive


_demo_client.read_frame = _read_demo_frame
StudentTrayAgent.__init__ = _with_student_demo_display
