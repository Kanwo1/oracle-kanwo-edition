import asyncio
from pathlib import Path
import sys
import traceback

from PySide6.QtWidgets import QApplication, QLabel, QMessageBox
from PySide6.QtCore import QCoreApplication, QEvent
from shared.config import TeacherConfig
from teacher_app.network.server import StudentSession
from teacher_app.ui.main_window import StudentCardWidget, TeacherMainWindow, ServerSignals
from teacher_app.ui.dialogs import TeacherLoginDialog
from teacher_app.ui.theme import get_stylesheet


async def _check(report):
    app = QApplication(["Oracle test"])
    app.setStyleSheet(get_stylesheet("dark"))
    config = TeacherConfig()
    config.classroom_id = "test"
    config.grid_sort_mode = "natural_asc"
    config.mcp_enabled = True
    window = TeacherMainWindow(config, report.with_suffix(".json"), report.parent, ServerSignals())
    assert window.windowTitle().startswith("Oracle")
    assert window.findChild(QLabel, "BrandTitle").text() == "Oracle"
    assert any(label.text() == "KANWO EDITION" for label in window.findChildren(QLabel))
    login = TeacherLoginDialog("placeholder", "test")
    assert "Oracle" in login.windowTitle()
    assert window.btn_power.text() == "Действия" and not config.mcp_enabled
    for item in ["3", "10", "ПК 2", "1"]:
        session = StudentSession(item, "host", item, "user", "Windows", "127.0.0.1",
            1920, 1080, None, classroom_id="test", monitors=[{"index": 1}, {"index": 2}])
        window.server.clients[item] = session
        window.cards[item] = StudentCardWidget(session, parent=window)
        assert window.cards[item].mon_lbl.text() == "Мон. 2"
    window._relayout_grid()
    labels = [window.grid_layout.itemAt(i).widget().title_lbl.text()
              for i in range(window.grid_layout.count())]
    assert labels == ["1", "ПК 2", "3", "10"], labels
    assert not (await window.server.run_powershell())["ok"]
    await _check_controls(window)
    window.grab().save(str(report.with_suffix(".png")))
    login.deleteLater()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


async def _check_controls(window):
    window._handle_card_action("3", "powershell")
    panel = window.oracle_controls
    assert window.pages.currentWidget() is panel
    assert window.nav_commands.isChecked()
    assert window.page_title_lbl.text() == "Управление ПК"
    assert panel.target.currentData() == "3" and panel.scope.currentData() is False
    assert [panel.target.itemData(i) for i in range(panel.target.count())] == ["1", "ПК 2", "3", "10"]
    calls = []

    async def reply(client_id, command, params, timeout):
        calls.append((client_id, command, params, timeout))
        if command == "ORACLE_NETWORK_STATUS":
            return {"ok": False, "error": "Неизвестная команда: ORACLE_NETWORK_STATUS"}
        if command == "GET_SYSTEM_INFO":
            return {"ok": True, "data": {"hostname": "TEST-PC-3", "os": "Windows", "monitors": [{"index": 2}]}}
        return {"ok": True, "data": {"message": "Проверка завершена."}}

    window.server.send_command = reply
    operation_codes = ("ORACLE_CLOSE_BROWSERS", "ORACLE_PAUSE_INTERNET", "ORACLE_RESUME_INTERNET")
    ask = QMessageBox.question
    try:
        QMessageBox.question = lambda *args: QMessageBox.StandardButton.No
        panel.buttons[operation_codes[0]].click()
        assert not calls and not panel.busy
        QMessageBox.question = lambda *args: QMessageBox.StandardButton.Yes
        for command in operation_codes + ("PING", "GET_SYSTEM_INFO", "ORACLE_NETWORK_STATUS"):
            panel.buttons[command].click()
            assert panel.busy
            for _ in range(10):
                if not panel.busy:
                    break
                await asyncio.sleep(0)
            assert not panel.busy and calls[-1] == ("3", command, {}, 14)
            assert panel.results.rowCount() == 1 and panel.results.item(0, 0).text() == "3"
            if command == "ORACLE_NETWORK_STATUS":
                assert panel.results.item(0, 1).text() == "Ошибка"
                assert "Обновите" in panel.results.item(0, 2).text()
            else:
                assert panel.results.item(0, 1).text() == "Готово"
    finally:
        QMessageBox.question = ask

    saved = window.server.clients.pop("3")
    panel.refresh_targets()
    assert panel.target.currentData() is None and not panel.buttons["PING"].isEnabled()
    window.server.clients["3"] = saved
    panel.refresh_targets("3")
    await panel.execute("GET_SYSTEM_INFO", "Информация о ПК", [("3", "3")])


if "--oracle-check" in sys.argv:
    report = Path(sys.argv[-1])
    try:
        asyncio.run(_check(report))
        report.write_text("PASS teacher: Kanwo UI, numeric cards, six action buttons on test PC 3, confirmation and offline-target handling")
    except Exception:
        report.write_text(traceback.format_exc(), encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)
