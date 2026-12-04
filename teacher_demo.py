"""Select the receiving display independently of the teacher's capture display."""
from contextvars import ContextVar
from functools import wraps

from PySide6.QtCore import QSettings, QSignalBlocker
from PySide6.QtWidgets import QComboBox
from shared.protocol import MessageType
from teacher_app.network import server as _demo_net
from teacher_app.ui.main_window import TeacherMainWindow

# Both the initial broadcast and the handshake of a late joiner send DEMO_CONTROL.
_demo_owner = ContextVar("oracle_demo_owner", default=None)
_demo_send_json = _demo_net.send_json


def _with_demo_owner(method):
    @wraps(method)
    async def scoped(server, *args, **kwargs):
        token = _demo_owner.set(server)
        try:
            return await method(server, *args, **kwargs)
        finally:
            _demo_owner.reset(token)
    return scoped


async def _send_demo_json(writer, kind, payload, *args, **kwargs):
    if kind == MessageType.DEMO_CONTROL and payload.get("active"):
        owner = _demo_owner.get()
        if owner is not None:
            payload = {**payload, "target_monitor": getattr(owner, "demo_target_monitor", 0)}
    return await _demo_send_json(writer, kind, payload, *args, **kwargs)


_demo_net.send_json = _send_demo_json
for _method in ("_send_demo_control_all", "_client_lifecycle"):
    setattr(_demo_net.TeacherServer, _method, _with_demo_owner(getattr(_demo_net.TeacherServer, _method)))


class DemoTargetPicker(QComboBox):
    def __init__(self, window):
        super().__init__(window.btn_demo.parentWidget())
        self.window = window
        self.settings = QSettings(str(window.config_path.with_suffix(".ui.ini")), QSettings.Format.IniFormat)
        chosen = self.settings.value("demo/targetMonitor", 0, type=int)
        window.server.demo_target_monitor = max(0, chosen)
        self.setAccessibleName("Монитор ученика для демонстрации")
        self.setToolTip("Куда показать экран на каждой парте. Если такого монитора нет, используется основной.")
        self.refresh()
        self.currentIndexChanged.connect(self._choose)
        window.btn_demo.toggled.connect(self.setDisabled)

    def refresh(self):
        chosen = self.window.server.demo_target_monitor
        numbers = {1, 2}
        if chosen:
            numbers.add(chosen)
        for session in self.window.server.clients.values():
            numbers.update(monitor_numbers(session))
        with QSignalBlocker(self):
            self.clear()
            self.addItem("У ученика: основной экран", 0)
            for number in sorted(numbers):
                self.addItem(f"У ученика: монитор {number}", number)
            self.setCurrentIndex(self.findData(chosen))

    def showPopup(self):
        self.refresh()
        super().showPopup()

    def _choose(self):
        value = self.currentData()
        self.window.server.demo_target_monitor = value
        self.settings.setValue("demo/targetMonitor", value)


_demo_window_init = TeacherMainWindow.__init__


@wraps(_demo_window_init)
def _with_demo_target(window, *args, **kwargs):
    _demo_window_init(window, *args, **kwargs)
    source = window.demo_mon_combo
    source.setToolTip("Какой экран учителя транслировать")
    for i in range(source.count()):
        source.setItemText(i, source.itemText(i).replace("Экран показа: ", "У учителя: "))
    window.demo_target_picker = DemoTargetPicker(window)
    layout = window.btn_demo.parentWidget().layout()
    layout.insertWidget(layout.indexOf(window.btn_demo), window.demo_target_picker)


TeacherMainWindow.__init__ = _with_demo_target
