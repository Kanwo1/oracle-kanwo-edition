"""Exercise the installed controls without connecting to any classroom PC."""
import asyncio
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import traceback

from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget
from shared.config import TeacherConfig
from shared.protocol import decode_json, read_frame, MessageType
from teacher_app.ui.dialogs import TeacherLoginDialog
from teacher_app.ui.main_window import ServerSignals, TeacherMainWindow
from teacher_app.ui.remote_view import RemoteControlDialog
from teacher_app.ui.theme import get_stylesheet


class CheckWriter:
    def __init__(self):
        self.reader = asyncio.StreamReader()

    def write(self, payload):
        self.reader.feed_data(payload)

    async def drain(self):
        pass

    async def control(self):
        kind, payload = await asyncio.wait_for(read_frame(self.reader), 2)
        assert kind == MessageType.SCREEN_CONTROL
        return decode_json(payload)


async def check(report):
    app = QApplication(["Classroom control check"])
    from teacher_app.ui.theme import set_active_theme
    set_active_theme("dark")
    app.setStyleSheet(get_stylesheet())
    window = QWidget()
    layout = QVBoxLayout(window)
    config = SimpleNamespace(thumb_fps=1, thumb_width=480, live_width=1280,
                             live_quality=85, live_fps=12)
    server = TeacherServer(config, report.parent)
    window.server = server
    window.remote_dialogs = {}
    monitor = lambda index: {"index": index, "name": f"Монитор {index}", "width": 1920, "height": 1080}
    dual = StudentSession("dual", "Test PC", "7", "PC", "Windows", "127.0.0.1",
                          1920, 1080, CheckWriter(), monitors=[monitor(1), monitor(2)])
    single = StudentSession("single", "Test PC 2", "8", "PC", "Windows", "127.0.0.1",
                            1920, 1080, CheckWriter(), monitors=[monitor(1)])
    server.clients = {"dual": dual, "single": single}
    cards = {}
    for session in (dual, single):
        cards[session.client_id] = StudentCardWidget(session, window)
        layout.addWidget(cards[session.client_id])
    server.on_client_updated = lambda session: cards[session.client_id].update_session(session)
    window.show()
    app.processEvents()
    assert dual.active_monitor == 2 and single.active_monitor == 1
    assert cards["single"].mon_lbl.isHidden()
    button = cards["dual"].mon_lbl
    assert button.isEnabled() and button.text() == "Мон. 2"
    await server.set_screen_mode("dual", ScreenMode.THUMB, fps=1, width=480, quality=72,
                                 monitor=dual.active_monitor)
    assert (await dual.writer.control())["monitor"] == 2
    for target in (1, 2):
        button.click()
        command = await dual.writer.control()
        assert command["monitor"] == target and command["mode"] == int(ScreenMode.THUMB)
        assert button.text() == f"Мон. {target}"
    assert single.active_monitor == 1
    cards["dual"].grab().save(str(report.with_suffix(".png")))
    dialog = RemoteControlDialog(server, dual, window)
    window.remote_dialogs["dual"] = dialog
    dialog.show()
    app.processEvents()
    assert dialog.monitor_combo.currentData() == 2
    command = await dual.writer.control()
    assert command["monitor"] == 2 and command["mode"] == int(ScreenMode.LIVE)
    button.click()
    command = await dual.writer.control()
    assert command["monitor"] == 1 and command["mode"] == int(ScreenMode.LIVE)
    assert dialog.monitor_combo.currentData() == 1 and button.text() == "Мон. 1"
    dialog.close()
    command = await dual.writer.control()
    assert command["monitor"] == 1 and command["mode"] == int(ScreenMode.THUMB)
    window.close()
    if "--check-oracle" in sys.argv:
        check_oracle(app, report)


def check_oracle(app, report):
    config = TeacherConfig()
    config.classroom_id = "test"
    config.mcp_enabled = False
    data_dir = report.parent
    window = TeacherMainWindow(config, data_dir / "test-config.json", data_dir, ServerSignals())
    assert window.windowTitle().startswith("Oracle")
    assert window.findChild(QLabel, "BrandTitle").text() == "Oracle"
    login = TeacherLoginDialog("test-placeholder", config.classroom_id)
    assert login.windowTitle() == "Авторизация — Oracle"
    labels = ["10", "6", "2", "8", "Монтаж", "1", "ПК 4", "3", "7", "9", "5", "11"]
    for position, label in enumerate(labels):
        client = StudentSession(
            str(position), f"Station{position}", label, "User", "Windows", "127.0.0.1",
            1920, 1080, CheckWriter(), classroom_id=config.classroom_id,
        )
        window.server.clients[client.client_id] = client
        window.cards[client.client_id] = StudentCardWidget(client, window)
    window._relayout_grid()
    displayed = [
        window.grid_layout.itemAt(index).widget().title_lbl.text()
        for index in range(window.grid_layout.count())
    ]
    assert displayed == ["1", "2", "3", "ПК 4", "5", "6", "7", "8", "9", "10", "11", "Монтаж"], displayed
    window.search_input.setText("монтаж")
    window._relayout_grid()
    assert window.grid_layout.count() == 1
    assert window.grid_layout.itemAt(0).widget().title_lbl.text() == "Монтаж"
    window.search_input.clear()
    window.server.clients["12"] = StudentSession(
        "12", "Other room PC", "0", "User", "Windows", "127.0.0.1",
        1920, 1080, CheckWriter(), classroom_id="other-room",
    )
    assert "12" not in window._active_clients()
    window._room_filter = "__ALL_ROOMS__"
    assert next(iter(window._active_clients())) == "12"


if "--monitor-check" in sys.argv:
    report = Path(sys.argv[sys.argv.index("--monitor-check") + 1])
    try:
        asyncio.run(check(report))
        checks = [
            "dual monitor defaults to 2", "single monitor defaults to 1",
            "card toggles 2 -> 1 -> 2 using the real stream command",
            "live viewer opens 2 and remains synchronized with its card",
            "closing the viewer keeps the selected monitor on the card",
        ]
        if "--check-oracle" in sys.argv:
            checks.extend(["Oracle window, sidebar, and login titles",
                           "grid sorts numbered PCs 1 to 11 and keeps unnumbered PCs",
                           "search and classroom filtering still work"])
        report.write_text(json.dumps({"result": "pass", "checks": checks}), encoding="utf-8")
    except Exception:
        report.write_text(traceback.format_exc(), encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)
