import asyncio
import http.client
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import traceback

from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton
from PySide6.QtCore import QBuffer, QCoreApplication, QEvent, QEventLoop, QIODevice, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QFocusEvent, QFont, QFontDatabase, QImage, QKeyEvent, QMouseEvent
from shared.config import TeacherConfig
from shared.protocol import MessageType, ScreenMode, decode_json, read_frame
from teacher_app.network.server import StudentSession
from teacher_app.ui.main_window import StudentCardWidget, TeacherMainWindow, ServerSignals
from teacher_app.ui.dialogs import TeacherLoginDialog
from teacher_app.ui.remote_view import RemoteControlDialog, RemoteScreenCanvas, QUALITY_PRESETS
from teacher_app.ui.theme import get_stylesheet


async def _check(report):
    app = QApplication(["Oracle test"])
    font_id = QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"]) / "Fonts" / "segoeui.ttf"))
    if font_id >= 0:
        app.setFont(QFont(QFontDatabase.applicationFontFamilies(font_id)[0], 10))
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
    assert window.btn_power.text() == "Действия" and config.mcp_enabled
    assert any(button.text() == "Обновить учеников" for button in window.findChildren(QPushButton))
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
    window.resize(1440,900)
    window.show()
    app.processEvents()
    window._relayout_grid()
    window.oracle_controls.update_availability()
    window.online_pill.setText("4 онлайн")
    window.btn_demo.setEnabled(True)
    window.btn_files.setEnabled(True)
    app.processEvents()
    window.classroom_combo.setFocus()
    window._ink_title.slider.setValue(33)
    app.processEvents()
    pix=window.grab()
    pix.save(str(report.parent / "home.png"))
    def inspect_alpha():
        im=window.grab().toImage()
        return [im.pixelColor(x,y).alpha() for x,y in [(10,4),(630,30),(1100,720),(375,435),(112,720),(800,110)]]
    printfile=report.parent / "alpha.txt"
    alphas=[inspect_alpha()]
    for amount in (0,70,33):
        window._ink_title.slider.setValue(amount)
        app.processEvents()
        alphas.append(inspect_alpha())
    printfile.write_text(str(alphas)+" "+str(window._ink_store.fileName()),encoding='utf-8')
    assert alphas[0][2]==171 and alphas[1][2]==255 and alphas[2][2]==76
    preview=window.cards["1"].preview_lbl
    point=preview.mapTo(window,preview.rect().center())
    image=QPixmap(300,169)
    image.fill(QColor("#987654"))
    preview.setPixmap(image)
    for amount in (0,33,70):
        window._ink_title.slider.setValue(amount)
        app.processEvents()
        sample=window.grab().toImage().pixelColor(point)
        assert sample.alpha()==255 and sample.name()=="#987654",sample
    preview.setText("Ожидание кадра...")
    window._ink_title.slider.setValue(33)
    assert window._ink_title.slider.value()==33
    assert window._ink_store.value("backgroundTransparency",type=int)==33
    assert window._ink_details.isVisible() and not window.net_info_lbl.isVisible()
    window._ink_details.click()
    app.processEvents()
    assert window.net_info_lbl.isVisible()
    window._ink_details.click()
    app.processEvents()
    assert window.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    window._ink_title.zoom.click()
    app.processEvents()
    assert window.isMaximized()
    window._ink_title.zoom.click()
    app.processEvents()
    assert not window.isMaximized()
    window.resize(1440,900)
    login.grab().save(str(report.parent / "login.png"))
    _theme.set_active_theme("light")
    app.setStyleSheet(get_stylesheet("light"))
    app.processEvents()
    window.grab().save(str(report.parent / "light.png"))
    _theme.set_active_theme("dark")
    app.setStyleSheet(get_stylesheet("dark"))
    window.resize(1366,748)
    app.processEvents()
    window.grab().save(str(report.parent / "small.png"))
    assert window.oracle_controls.quick_close.width()>=32,window.oracle_controls.quick_close.width()
    window.resize(1440,900)
    window.hide()
    await _check_preview_quality(window, report)
    await _check_teacher_pointer(window)
    _check_remote_canvas(app)
    await _check_controls(window)
    await _check_invites(window, report, app)
    await _check_mcp(window)
    await _check_smooth_stream(report.parent)
    window.grab().save(str(report.with_suffix(".png")))
    login.deleteLater()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


async def _check_smooth_stream(folder):
    class Wire:
        def __init__(self):
            self.reader = asyncio.StreamReader()

        def write(self, data):
            self.reader.feed_data(data)

        async def drain(self):
            pass

        def close(self):
            pass

        async def wait_closed(self):
            pass

        async def settings(self):
            kind, body = await asyncio.wait_for(read_frame(self.reader), 2)
            assert kind == MessageType.SCREEN_CONTROL
            return decode_json(body)

    config = TeacherConfig()
    config.thumb_fps = 3
    config.classroom_id = "smooth-test"
    window = TeacherMainWindow(config, folder / "smooth-test.json", folder, ServerSignals())
    server = window.server
    sessions = []
    for number in range(1, 11):
        name = str(number)
        s = StudentSession(name, "host", name, "user", "Windows", "127.0.0.1", 1920, 1080,
                           Wire(), classroom_id=config.classroom_id, monitors=[{"index": 1}, {"index": 2}])
        server.clients[name] = s
        s.screen_mode = ScreenMode.THUMB
        window.cards[name] = StudentCardWidget(s, parent=window)
        sessions.append(s)
    picker = window.demo_target_picker
    picker.refresh()
    picker.setCurrentIndex(picker.findData(2))
    assert server.demo_target_monitor == 2
    layout = window.btn_demo.parentWidget().layout()
    assert layout.indexOf(picker) == layout.indexOf(window.btn_demo) - 1
    assert layout.indexOf(window.demo_mon_combo) < layout.indexOf(picker)
    await server.start_demo_broadcast(monitor=1)
    for session in sessions:
        kind, data = await read_frame(session.writer.reader)
        assert kind == MessageType.DEMO_CONTROL and decode_json(data)["target_monitor"] == 2
    await server.stop_demo_broadcast()
    for session in sessions:
        kind, data = await read_frame(session.writer.reader)
        assert kind == MessageType.DEMO_CONTROL and not decode_json(data)["active"]
    front, second = sessions[:2]
    window._open_remote_for(front.client_id)
    dialog = window.remote_dialogs[front.client_id]
    settings = await front.writer.settings()
    assert (settings["width"], settings["quality"], settings["fps"], settings["monitor"]) == (1920, 88, 30, 2)
    for peer in sessions[1:]:
        assert (await peer.writer.settings())["fps"] == .5

    assert dialog.quality_combo.currentText() == "HD Чёткое (1080p, 88%)"
    dialog.quality_combo.setCurrentIndex(1)
    assert (await front.writer.settings())["width"] == 1280
    dialog.quality_combo.setCurrentIndex(0)
    assert (await front.writer.settings())["width"] == 1920

    rendered, grid = [], []
    order = []
    def present(jpeg):
        rendered.append(jpeg)
        order.append(front.client_id)
    dialog.on_frame = present
    window.cards[front.client_id].update_thumbnail = grid.append
    for peer in sessions[1:]:
        window.cards[peer.client_id].update_thumbnail = lambda _, cid=peer.client_id: order.append(cid)
        server.on_screen_frame(peer.client_id, 320, 180, ScreenMode.THUMB, b"preview")
    for n in range(60):
        server.on_screen_frame(front.client_id, 1920, 1080, ScreenMode.LIVE, bytes([n]))
    await asyncio.sleep(0)
    assert rendered == grid == [bytes([59])]
    assert order == [peer.client_id for peer in sessions]
    server.on_screen_frame(front.client_id, 1920, 1080, ScreenMode.THUMB, b"old mode")
    server.on_screen_frame(front.client_id, 1920, 1080, ScreenMode.LIVE, b"latest")
    await asyncio.sleep(0)
    assert rendered[-1] == b"latest" and len(rendered) == 2 and len(grid) == 1

    await server.set_screen_mode(second.client_id, ScreenMode.LIVE, 12, 1920)
    assert (await second.writer.settings())["fps"] == 12
    dialog.close()
    assert (await front.writer.settings())["fps"] == .5
    await server._cleanup_session(second)
    for peer in (front, *sessions[2:]):
        assert (await peer.writer.settings())["fps"] == 3
    assert config.thumb_fps == 3
    window.deleteLater()


async def _check_preview_quality(window, report):
    class ScreenWriter:
        def __init__(self):
            self.reader = asyncio.StreamReader()

        def write(self, data):
            self.reader.feed_data(data)

        async def drain(self):
            pass

    clients = window.server.clients
    for session in clients.values():
        session.writer = ScreenWriter()
    clients["3"].screen_mode = ScreenMode.THUMB
    clients["10"].screen_mode = ScreenMode.LIVE
    clients["1"].screen_mode = ScreenMode.OFF
    picker = window.preview_quality
    toolbar = window.grid_toolbar_widget.layout()
    assert toolbar.indexOf(picker) == toolbar.indexOf(window.btn_ping) + 1
    assert picker.currentData() == window.config.thumb_width
    for width in (320, 800):
        index = picker.findData(width)
        picker.setCurrentIndex(index)
        picker.activated.emit(index)
        kind, frame = await asyncio.wait_for(read_frame(clients["3"].writer.reader), 1)
        assert kind == MessageType.SCREEN_CONTROL
        command = decode_json(frame)
        assert command["width"] == width and command["monitor"] == 2
        assert window.config.thumb_width == width
    assert clients["10"].screen_mode == ScreenMode.LIVE
    assert clients["1"].screen_mode == ScreenMode.OFF
    assert '"thumb_width": 800' in window.config_path.read_text(encoding="utf-8")
    assert any(width == 1280 and fps == 30 for _, width, _, fps in QUALITY_PRESETS)
    window._select_client("3")
    window.resize(1422, 892)
    window.show()
    QApplication.processEvents()
    window._relayout_grid()
    assert picker.isVisible() and picker.width() >= picker.minimumSizeHint().width()
    window.grab().save(str(report.with_name("oracle-preview-toolbar.png")))
    window.hide()


def _check_remote_canvas(app):
    messages = []
    canvas = RemoteScreenCanvas(messages.append)
    canvas.resize(200, 100)
    canvas.show()
    canvas.set_control_enabled(True)
    app.processEvents()
    assert canvas.hasFocus()
    key = Qt.Key
    event_type = QEvent.Type
    modifiers = Qt.KeyboardModifier

    def send(kind, code, vk, mods=modifiers.NoModifier, value="", repeated=False):
        event = QKeyEvent(kind, code, mods, 1, vk, 0, value, repeated)
        QApplication.sendEvent(canvas, event)
        assert event.isAccepted()

    send(event_type.ShortcutOverride, key.Key_C, 0x43, modifiers.ControlModifier)
    send(event_type.KeyPress, key.Key_Control, 0x11, modifiers.ControlModifier)
    send(event_type.KeyPress, key.Key_C, 0x43, modifiers.ControlModifier)
    send(event_type.KeyRelease, key.Key_C, 0x43)
    send(event_type.KeyRelease, key.Key_Control, 0x11)
    send(event_type.KeyPress, key.Key_Tab, 0x09)
    send(event_type.KeyRelease, key.Key_Tab, 0x09)
    send(event_type.KeyPress, key.Key_Alt, 0x12, modifiers.AltModifier)
    QApplication.sendEvent(canvas, QFocusEvent(event_type.FocusOut))
    assert [(message["event"], message["vk"]) for message in messages] == [
        ("key_down", 0x11), ("key_down", 0x43), ("key_up", 0x43), ("key_up", 0x11),
        ("key_down", 0x09), ("key_up", 0x09), ("key_down", 0x12), ("key_up", 0x12),
    ]
    send(event_type.KeyPress, key.Key_unknown, 0xE7, value="Ж")
    assert messages[-1] == {"event": "key_text", "text": "Ж"}

    image = QImage(20, 20, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    buffer = QBuffer()
    assert buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "JPEG")
    jpeg = bytes(buffer.data())
    for cursor_id, shape in ((32513, Qt.CursorShape.IBeamCursor), (32649, Qt.CursorShape.PointingHandCursor)):
        canvas.update_frame(with_frame_cursor(jpeg, cursor_id))
        assert canvas.cursor().shape() == shape
        assert not canvas._source_pixmap.isNull()
    canvas.update_frame(jpeg)
    assert canvas.cursor().shape() == Qt.CursorShape.ArrowCursor
    for cursor_id in (32512, 32513, 32649):
        image, _, _ = _student_cursor_icon(cursor_id)
        assert not image.isNull()
    canvas.set_student_point([32513, 32768, 32768])
    canvas._cursor_monitor = 2
    canvas.update_frame(_tag_capture_monitor(jpeg, 1))
    assert canvas.cursor().shape() == Qt.CursorShape.ArrowCursor
    canvas.update_frame(_tag_capture_monitor(jpeg, 2))
    assert canvas.cursor().shape() == Qt.CursorShape.ArrowCursor
    overlay = canvas.grab().toImage()
    canvas.set_student_point(None)
    assert overlay != canvas.grab().toImage()
    assert canvas.cursor().shape() == Qt.CursorShape.ArrowCursor
    canvas._image_rect = QRect(0, 0, 200, 100)
    canvas.set_monitor_index(2)
    def mouse(kind, x):
        button = Qt.MouseButton.NoButton if kind == event_type.MouseMove else Qt.MouseButton.LeftButton
        buttons = Qt.MouseButton.NoButton if kind == event_type.MouseButtonRelease else Qt.MouseButton.LeftButton
        QApplication.sendEvent(canvas, QMouseEvent(kind, QPointF(x, 50), QPointF(x, 50),
                                                    button, buttons, modifiers.NoModifier))

    def wait_for_timer():
        loop = QEventLoop()
        QTimer.singleShot(60, loop.quit)
        loop.exec()

    messages.clear()
    mouse(event_type.MouseMove, 10)
    assert len(messages) == 1
    mouse(event_type.MouseMove, 20)
    mouse(event_type.MouseMove, 40)
    wait_for_timer()
    assert [m["x"] for m in messages] == [.05, .2], messages
    messages.clear()
    mouse(event_type.MouseButtonPress, 40)
    mouse(event_type.MouseMove, 60)
    mouse(event_type.MouseMove, 80)
    mouse(event_type.MouseButtonRelease, 100)
    wait_for_timer()
    assert [(m["event"], m["x"]) for m in messages] == [
        ("mouse_down", .2), ("mouse_move", .3), ("mouse_move", .4), ("mouse_up", .5)], messages
    mouse(event_type.MouseMove, 30)
    mouse(event_type.MouseMove, 50)
    canvas.set_monitor_index(1)
    count = len(messages)
    wait_for_timer()
    assert len(messages) == count
    mouse(event_type.MouseMove, 60)
    mouse(event_type.MouseMove, 80)
    canvas.set_control_enabled(False)
    received = len(messages)
    wait_for_timer()
    QApplication.sendEvent(canvas, QKeyEvent(event_type.KeyPress, key.Key_A, modifiers.NoModifier, "a"))
    assert len(messages) == received
    canvas.close()


async def _check_teacher_pointer(window):
    session = window.server.clients["3"]
    dialog = RemoteControlDialog(window.server, session, window)
    pointer = dialog.teacher_pointer
    dialog.canvas._image_rect = QRect(0, 0, 200, 100)
    initial_send_command = window.server.send_command
    supported = False
    notices = []
    notes = []
    assets_supported = False

    async def check_version(client_id, command, params, timeout):
        assert client_id == "3"
        if command in _OI_COMMANDS:
            return {"ok": True, "data": {"active": command != _OI_STOP, "protocol": 1}}
        if command == _CURSOR_SAMPLE:
            return {"ok": True, "data": {"monitor": params["monitor"], "point": [32513, 20000, 30000]}}
        if command == _MODE_NOTICE:
            notices.append((params["mode"], params["monitor"]))
            return {"ok": True}
        if command in _STICKER_COMMANDS:
            if command == _STICKER_SET:
                note = params["note"]
                assert _valid_sticker(note)
                if params.get("move"):
                    notes[:] = [active for active in notes if active["id"] != note["id"]]
                notes.append(note)
            if command == _STICKER_DELETE:
                notes[:] = [note for note in notes if note["id"] != params["id"]]
            data = {"notes": notes[:]}
            if assets_supported:
                data["assets"] = list(_STICKER_ASSETS)
            return {"ok": True, "data": data}
        assert (client_id, command) == ("3", _POINTER_STATUS)
        if supported:
            return {"ok": True, "data": {"version": _POINTER_VERSION}}
        return {"ok": False, "error": "Неизвестная команда"}

    async def next_pointer_packet():
        if pointer._sender is not None:
            await pointer._sender
        while True:
            kind, frame = await asyncio.wait_for(read_frame(session.writer.reader), 1)
            if kind == MessageType.REMOTE_INPUT:
                data = decode_json(frame)
                assert data["event"] == _POINTER_EVENT and _valid_pointer_snapshot(data)
                return data

    def mouse(kind, x, y, *, moving=False):
        left = Qt.MouseButton.LeftButton
        button = Qt.MouseButton.NoButton if moving else left
        buttons = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease else left
        event = QMouseEvent(kind, QPointF(x, y), QPointF(x, y), button, buttons,
                            Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(dialog.canvas, event)

    window.server.send_command = check_version
    try:
        view = pointer.student_cursor
        assert view.monitor is None
        dialog.show()
        assert view.monitor == 2 and view.timer.isActive()
        assert not dialog.control_btn.isChecked() and not pointer.button.isChecked()
        dialog.canvas._frame_monitor = 2
        view.poll()
        await view.request
        assert dialog.canvas._student_point == [32513, 20000, 30000]
        dialog.hide()
        assert view.monitor is None and not view.timer.isActive() and dialog.canvas._student_point is None
        dialog.show()
        pointer.button.setChecked(True)
        await pointer._check
        assert not pointer.button.isChecked() and not pointer._active
        assert not notices
        supported = True
        dialog.control_btn.setChecked(True)
        pointer.button.setChecked(True)
        assert not dialog.control_btn.isChecked() and not dialog.canvas._control_enabled
        await pointer._check
        assert pointer._active
        await view._receive(view.monitor, view.generation)
        assert dialog.canvas._student_point == [32513, 20000, 30000]
        hand = dialog.canvas.cursor()
        assert not hand.pixmap().isNull() and hand.hotSpot() == _HAND_TIP.toPoint()
        await asyncio.sleep(0)
        assert notices == [("control", 2), ("off", 2), ("pointer", 2)], notices
        mouse(QEvent.Type.MouseButtonPress, 40, 20)
        mouse(QEvent.Type.MouseButtonRelease, 40, 20)
        mouse(QEvent.Type.MouseButtonPress, 60, 30)
        mouse(QEvent.Type.MouseMove, 80, 35, moving=True)
        mouse(QEvent.Type.MouseButtonRelease, 120, 60)
        pointer._flush()
        drawn = await next_pointer_packet()
        assert len(notices) == 3
        assert drawn["monitor"] == 2 and drawn["position"] == [0.6, 0.6]
        assert drawn["marks"] == [[0.2, 0.2]]
        assert drawn["paths"] == [[[0.3, 0.3], [0.4, 0.35], [0.6, 0.6]]]
        sticker = pointer.sticker
        if sticker.task is not None:
            await sticker.task
        right_click = QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(150, 40), QPointF(150, 40),
                                  Qt.MouseButton.RightButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        assert QApplication.sendEvent(dialog.canvas, right_click)
        actions = sticker.menu.actions()
        assert [action.text() for action in actions] == ["Заметка", "Стикер"]
        assert actions[0].isEnabled() and not actions[1].isEnabled()
        actions[0].trigger()
        if sticker.menu is not None:
            sticker.menu.close()
        editor = next(child for child in dialog.findChildren(QDialog) if child.windowTitle() == "Заметка ученику")
        editor.findChild(QPlainTextEdit).setPlainText("Проверь позу на 24 кадре")
        next(button for button in editor.findChildren(QPushButton) if button.text() == "Прикрепить").click()
        await sticker.task
        assert notes[0]["monitor"] == 2 and notes[0]["position"] == [.75, .4]
        assert not sticker.row.isHidden() and sticker.selected.count() == 1
        sticker.move(notes[0], 1, (.8, .7))
        await sticker.task
        assert notes[0]["monitor"] == 1 and notes[0]["position"] == [.8, .7]
        dialog.control_btn.setChecked(True)
        await dialog.oracle_control.task
        cleared = await next_pointer_packet()
        assert not pointer._active and dialog.canvas._control_enabled
        assert notices[-2:] == [("off", 2), ("control", 2)]
        assert cleared["position"] is None and not cleared["paths"] and not cleared["marks"]
        assert len(sticker.notes) == 1
        sticker.delete_button.click()
        await sticker.task
        assert not notes and sticker.row.isHidden()
        pointer.button.setChecked(True)
        await pointer._check
        assets_supported = True
        sticker.refresh()
        await sticker.task
        assert QApplication.sendEvent(dialog.canvas, right_click)
        animated = sticker.menu.actions()[1].menu().actions()
        assert len(animated) == 5 and all(not item.icon().isNull() for item in animated)
        animated[-1].trigger()
        if sticker.menu is not None:
            sticker.menu.close()
        await sticker.task
        assert notes[0]["asset"] == "cat-wave" and notes[0]["position"] == [.75, .4]
        assert sticker.selected.findData(notes[0]["id"]) >= 0
        sticker.delete_button.click()
        await sticker.task
        assert not notes
        pointer._flush()
        await next_pointer_packet()
        dialog.close()
        assert not pointer._active
        cleared = await next_pointer_packet()
        assert notices[-1] == ("off", 2)
        assert cleared["position"] is None and not cleared["paths"] and not cleared["marks"]
        attention = window.server.attention_button
        assert attention.isChecked() and "ВКЛ" in attention.text()
        attention.click()
        assert not attention.isChecked() and "ВЫКЛ" in attention.text()
        saved = QSettings(str(window.config_path.with_suffix(".ui.ini")), QSettings.Format.IniFormat)
        assert not saved.value("connection/attention", True, type=bool)
        notices.clear()
        quiet = RemoteControlDialog(window.server, session, window)
        quiet.control_btn.setChecked(True)
        await quiet.oracle_control.task
        assert quiet.canvas._control_enabled
        quiet.teacher_pointer.button.setChecked(True)
        await quiet.teacher_pointer._check
        assert quiet.teacher_pointer._active and not notices
        attention.click()
        await asyncio.sleep(0)
        assert not notices
        quiet.control_btn.setChecked(True)
        await quiet.oracle_control.task
        await asyncio.sleep(0)
        assert notices == [("control", 2)]
        attention.click()
        await asyncio.sleep(0)
        assert notices[-1] == ("off", 2) and quiet.canvas._control_enabled
        quiet.close()
        quiet.deleteLater()
        attention.click()
    finally:
        window.server.send_command = initial_send_command
        dialog.close()
        await asyncio.sleep(0)
        dialog.deleteLater()


async def _check_mcp(window):
    mcp = window.mcp_server
    advertised = await mcp._dispatch_rpc({"id": 1, "method": "tools/list"})
    names = {tool["name"] for tool in advertised["result"]["tools"]}
    assert names == {"gartic_test","gartic_status","gartic_open","list_installers","install_software","install_status","chickxel_status","list_pcs", "ping_pc", "pc_info", "startup_status", "network_status", "pause_internet", "restore_internet", "close_browsers", "lock_screen", "unlock_screen", "update_student", "update_status", "set_wallpaper", "wallpaper_status", "input_status", "check_input", "check_shortcuts"}
    calls = []

    async def reply(client_id, command, params, timeout):
        calls.append((client_id, command))
        return {"ok": True, "data": {"message": "Пауза выключена."}}

    window.server.send_command = reply
    for name, args, ok in [("network_status", {"pc": "3"}, True), ("startup_status", {"pc": "3"}, True),
                           ("startup_status", {"pc": "3", "path": "C:\\"}, False),
                           ("install_software", {"pc":"3","installer":"../test.exe"},False),
                           ("install_software", {"pc":"3","installer":"test.exe","args":"/s"},False),
                           ("install_software", {"pc":"3","installer":"test.ps1"},False),
                           ("install_software", {"pc":"3","installer":"test.msi:more.exe"},False),
                           ("install_software", {"pc":"all","installer":"test.msi"},False),
                           ("run_powershell", {"pc": "3"}, False), ("restore_internet", {"pc": "all"}, False)]:
        result = await mcp._dispatch_rpc({"id": 2, "method": "tools/call", "params": {"name": name, "arguments": args}})
        assert result["result"]["isError"] is not ok
    assert calls == [("3", "ORACLE_NETWORK_STATUS"), ("3", "ORACLE_STARTUP_STATUS")]


async def _check_update_end_to_end(folder):
    from shared.config import StudentConfig, save_config

    config = TeacherConfig(classroom_id="OracleUpdateQA", class_secret=secrets.token_hex(16),
                           bind_host="127.0.0.1", tcp_port=0, discovery_enabled=False)
    server = TeacherServer(config, folder / "teacher-test")
    server.oracle_update_package = folder / _UPDATE_PACKAGE
    ctl = ClassroomMCPServer(server, 0, secrets.token_hex(16))
    original = folder / "student-test" / "OracleStudent.exe"
    new_version = _update_version(server.oracle_update_package)
    await server.start()
    await ctl.start()

    def http_rpc(method, params):
        conn = http.client.HTTPConnection("127.0.0.1", ctl.bound_port, timeout=12)
        try:
            conn.request("POST", "/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}),
                         {"Authorization": f"Bearer {ctl.token}", "Content-Type": "application/json"})
            response = conn.getresponse()
            assert response.status == 200, response.status
            return json.loads(response.read())["result"]
        finally:
            conn.close()

    async def call(name, label="QA-PC"):
        result = await asyncio.to_thread(http_rpc, "tools/call", {"name": name, "arguments": {"pc": label}})
        return result["isError"], result["content"][0]["text"]

    appdata = folder / "profiles"
    path = appdata / "student" / "config.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    save_config(path, StudentConfig(initialized=True, admin_password_hash="qa-test-only",
                classroom_id=config.classroom_id, class_secret=config.class_secret, discovery_enabled=False,
                manual_host="127.0.0.1", manual_port=server.bound_port,
                pinned_fingerprint=server.cert_fingerprint, display_name="QA-PC"))
    environment = {key: value for key, value in os.environ.items() if not key.startswith("_PYI_")}
    environment.update(CLASSROOM_DATA_DIR=str(appdata), QT_QPA_PLATFORM="offscreen", PYINSTALLER_RESET_ENVIRONMENT="1")
    subprocess.Popen([str(original)], env=environment, cwd=original.parent, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(80):
            if server.clients:
                break
            await asyncio.sleep(.25)
        assert len(server.clients) == 1, "Test student did not connect"
        client_id = next(iter(server.clients))
        assert (await call("update_status")) == (False, f"Oracle на связи. Версия {new_version - 1}.")
        note = {"id": uuid.uuid4().hex, "text": "Проверь кадр 24", "monitor": 1, "position": [.87, .91]}
        reply = await server.send_command(client_id, _STICKER_SET, {"note": note}, timeout=8)
        assert reply.get("ok") and reply["data"]["notes"] == [note], reply
        pin = {"id": uuid.uuid4().hex, "asset": "cat-closeup", "monitor": 1, "position": [.2, .3]}
        reply = await server.send_command(client_id, _STICKER_SET, {"note": pin}, timeout=8)
        assert reply.get("ok") and reply["data"]["notes"] == [note, pin], reply
        assert (await call("update_student", "all"))[0]

        # A package can arrive intact over the transport and still have an invalid publisher signature.
        token = uuid.uuid4().hex
        damaged = folder / (token + _UPDATE_EXT)
        shutil.copyfile(server.oracle_update_package, damaged)
        with damaged.open("r+b") as file:
            file.seek(56)
            byte = file.read(1)
            file.seek(56)
            file.write(bytes((byte[0] ^ 1,)))
        assert (await server.send_file(client_id, damaged, dest_dir=_UPDATE_ALIAS, overwrite=False, open_after=False))["ok"]
        declined = await server.send_command(client_id, _UPDATE_APPLY, {"token": token, "version": new_version}, timeout=25)
        assert not declined["ok"], declined
        assert (await call("update_status")) == (False, f"Oracle на связи. Версия {new_version - 1}.")

        assert (await call("update_student")) == (False, "Обновление поставлено в очередь. Проверьте update_status.")
        for _ in range(70):
            error, message = await call("update_status")
            if not message in ("Ожидает отправки", "Отправка пакета", "Проверка пакета и перезапуск Oracle"):
                break
            await asyncio.sleep(1)
        assert (error, message) == (False, "Обновлён. Oracle снова на связи."), (error, message)
        assert next(iter(server.clients)) == client_id
        assert (await server.send_command(client_id, _UPDATE_STATUS, {}, timeout=8))["data"]["version"] == new_version
        restored = await server.send_command(client_id, _STICKER_STATUS, {}, timeout=8)
        assert restored.get("ok") and restored["data"]["notes"] == [note, pin], restored
        assert restored["data"]["assets"] == list(_STICKER_ASSETS)
        deleted = await server.send_command(client_id, _STICKER_DELETE, {"id": note["id"]}, timeout=8)
        assert deleted.get("ok") and deleted["data"]["notes"] == [pin], deleted
        deleted = await server.send_command(client_id, _STICKER_DELETE, {"id": pin["id"]}, timeout=8)
        assert deleted.get("ok") and not deleted["data"]["notes"], deleted
    finally:
        await ctl.stop()
        await server.stop()


async def _check_invites(window, report, app):
    from PySide6.QtCore import QObject, Signal, QMimeData
    from types import SimpleNamespace
    class TestClipboard(QObject):
        dataChanged = Signal()
        def mimeData(self):
            return self.data
        def put(self, text):
            self.data = QMimeData()
            self.data.setText(text)
            self.dataChanged.emit()
    q = TestClipboard()
    old = QApplication, _gartic_launch, window.server.send_command, QInputDialog
    assert (Path(sys._MEIPASS)/"oracle-gartic"/"OracleGartic.exe").is_file()
    opened, calls = [], []
    async def send(cid, command, params, timeout):
        calls.append((cid, command, params))
        if command==_GARTIC_CLOSE:
            return _update_ok(state="closed",message="Игра закрыта.")
        return _update_ok(state="joined",message="Игрок в лобби.")
    async def settle():
        for _ in range(25):
            await asyncio.sleep(0)
            if not panel.busy: return
        assert False, "stuck"
    try:
        window._switch_page(1)
        panel=window.oracle_controls
        panel.scope.setCurrentIndex(1)
        globals()["QApplication"]=SimpleNamespace(clipboard=lambda:q)
        panel._gartic_host=lambda token,trial:opened.append(_GARTIC_HOME)
        window.server.send_command=send
        link="https://garticphone.com/ru/?c=123abc7890"
        q.put(link)
        panel.invite_start.click()
        panel.gartic_picker.go.click()
        assert opened==[_GARTIC_HOME] and panel.invite_targets and not calls
        for bad in ["https://garticphone.com/ru", "https://evil.test/?c=12345678", "https://garticphone.com.evil.test/ru/?c=123456789",link+"&x=9",link+"#something","file:///tmp/test",link+";x","",None]:
            assert not _gartic_parse(bad)
            if bad: q.put(bad)
        assert not calls and panel.invite_targets
        panel.invite_stop.click()
        q.put(link)
        assert not panel.invite_targets and not calls
        panel.invite_start.click()
        panel.gartic_picker.go.click()
        panel._gartic_expire()
        assert not panel.invite_targets
        panel.scope.setCurrentIndex(0)
        panel.quick_game.click()
        dlg=panel.gartic_picker
        assert not dlg.selected() and not dlg.go.isEnabled()
        dlg.all_button.click()
        assert len(dlg.selected())==4
        dlg.clear_button.click()
        assert not dlg.selected()
        dlg.reject()
        assert not panel.invite_targets and not calls
        panel.quick_game.click()
        panel.gartic_picker.desks[("1","1")].click()
        panel.gartic_picker.go.click()
        assert panel.invite_targets==(("1","1"),) and not calls
        panel.invite_stop.click()
        panel.quick_game.click()
        dlg=panel.gartic_picker
        dlg.desks[("3","3")].click()
        dlg.desks[("10","10")].click()
        app.processEvents()
        dlg.grab().save(str(report.parent / "picker.png"))
        dlg.go.click()
        assert set(panel.invite_targets)=={("3","3"),("10","10")} and not calls
        panel._gartic_send("01ABCDE4",panel.invite_targets,panel.invite_room)
        await settle()
        assert sorted(x[0] for x in calls)==["10","3"],calls
        calls.clear()
        panel.quick_close.click()
        dlg=panel.gartic_picker
        assert {k for k,_ in dlg.selected()}=={"3","10"}
        dlg.reject()
        assert not calls
        class DummyHost:
            closed=False
            def closeWriteChannel(self):self.closed=True
        host=DummyHost()
        panel.gartic_hosts[host]=_update_room(window.server)
        panel.quick_close.click()
        dlg=panel.gartic_picker
        assert dlg.host.isChecked()
        dlg.desks[("3","3")].click()
        app.processEvents()
        dlg.grab().save(str(report.parent/"close.png"))
        dlg.go.click()
        for _ in range(10):
            await asyncio.sleep(0)
        assert calls==[("10",_GARTIC_CLOSE,{})] and not host.closed,calls
        panel.quick_close.click()
        dlg=panel.gartic_picker
        dlg.clear_button.click()
        assert not dlg.go.isEnabled()
        dlg.host.click()
        dlg.go.click()
        assert host.closed and len(calls)==1
        panel.gartic_hosts.clear()
        assert panel.gartic_desks[_update_room(window.server)]=={("3","3")}
        calls.clear()
        panel.quick_game.click()
        panel.gartic_picker.all_button.click()
        panel.gartic_picker.go.click()
        total=len(panel.invite_targets)
        q.put(link)
        assert not calls
        assert _gartic_parse("https://garticphone.com/ru/01ABCDE2")=="01ABCDE2"
        assert not _gartic_parse("https://garticphone.com/ru/lobby")
        panel._gartic_send("01ABCDE2",panel.invite_targets,panel.invite_room)
        await settle()
        assert total>1 and len(calls)==total and all(x[1:]==(_GARTIC_JOIN,{"room":"01ABCDE2","desk":x[0].removeprefix("ПК ")}) for x in calls),calls
        calls.clear()
        assert not panel.invite_timer.isActive()
        window.resize(1300,830)
        app.processEvents()
        window.grab().save(str(report.parent / "gartic-qa.png"))
        panel.scope.setCurrentIndex(0)
        panel.refresh_targets("3")
        globals()["QInputDialog"]=SimpleNamespace(getText=lambda *args:("https://garticphone.com/?c=abC_1234",True))
        panel.invite_manual.click()
        await settle()
        assert calls==[("3",_GARTIC_JOIN,{"room":"abC_1234","desk":"3"})]
        calls.clear()
        panel.scope.setCurrentIndex(2)
        panel.invite_start.click()
        panel.gartic_picker.go.click()
        await asyncio.sleep(0)
        assert not calls
        panel._gartic_send("01ABCDE3",panel.invite_targets,panel.invite_room)
        await settle()
        assert {x[0] for x in calls}=={"1","3"},calls
        assert len(calls)==2 and all(x[1]==_GARTIC_JOIN for x in calls)
    finally:
        globals()["QApplication"], globals()["_gartic_launch"], window.server.send_command, globals()["QInputDialog"] = old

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
    from PySide6.QtWidgets import QTabWidget
    assert not panel.findChildren(QTabWidget)
    assert len(panel.buttons) == 6
    await panel.execute("GET_SYSTEM_INFO", "Информация о ПК", [("3", "3")])


async def _measure_view_modes(server, cid, folder):
    import zlib
    from PySide6.QtCore import QObject
    app = QApplication.instance() or QApplication(["Local viewer test"])
    server.attention_button = QPushButton()
    session = server.clients[cid]
    monitor = next((e["index"] for e in session.monitors if (e["width"],e["height"]) == (1920,1080)),
                   session.monitors[0]["index"])
    dialog = RemoteControlDialog(server, session, None)
    dialog.resize(1280,850)
    dialog.show()
    dialog.monitor_combo.setCurrentIndex(dialog.monitor_combo.findData(monitor))
    class Paints(QObject):
        current = None
        last = None
        def eventFilter(self, _, event):
            if event.type() == QEvent.Type.Paint and self.current is not None and self.current != self.last:
                self.stamps.append(monotonic())
                self.last = self.current
            return False
    paints = Paints(dialog.canvas)
    paints.stamps = []
    dialog.canvas.installEventFilter(paints)
    def frame(pc, w, h, mode, jpeg):
        if pc == cid and mode == ScreenMode.LIVE and _capture_monitor(jpeg) == monitor:
            paints.current = zlib.crc32(jpeg)
            dialog.on_frame(jpeg)
    server.on_screen_frame = LatestScreenFrames(server, frame).offer
    rows = []
    pointer = dialog.teacher_pointer
    try:
        for mode in ("view","pointer","control"):
            if mode == "pointer":
                pointer.button.setChecked(True)
                await pointer._check
            if mode == "control":
                dialog.control_btn.setChecked(True)
                await dialog.oracle_control.task
            assert pointer._active == (mode == "pointer") and dialog.canvas._control_enabled == (mode == "control")
            end = monotonic() + 5.5
            while monotonic()<end:
                app.processEvents()
                await asyncio.sleep(.003)
            stamps = [v for v in paints.stamps if end-4 <= v <= end]
            assert len(stamps) > 5 and not dialog.canvas._source_pixmap.isNull(), (mode,len(stamps))
            pm = dialog.canvas._source_pixmap
            rate = (len(stamps)-1)/(stamps[-1]-stamps[0])
            rows.append(f"{mode} {pm.width()}x{pm.height()} {rate:.2f} fps ({len(stamps)} distinct paints)")
        (folder/"mode-rates.txt").write_text("\n".join(rows))
    finally:
        dialog.close()
        await asyncio.sleep(.1)


async def _check_cursor_connection(folder):
    from shared.config import StudentConfig, save_config
    config = TeacherConfig(classroom_id="CursorQA", class_secret=secrets.token_hex(16),
                           bind_host="127.0.0.1", tcp_port=0, discovery_enabled=False)
    server = TeacherServer(config, folder / "test-server")
    await server.start()
    try:
        profile = folder / "test-client"
        path = profile / "student" / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        save_config(path, StudentConfig(initialized=True, admin_password_hash="qa-only",
                    classroom_id=config.classroom_id, class_secret=config.class_secret,
                    discovery_enabled=False, manual_host="127.0.0.1", manual_port=server.bound_port,
                    pinned_fingerprint=server.cert_fingerprint, display_name="CursorQA"))
        env = {k:v for k,v in os.environ.items() if not k.startswith("_PYI_")}
        env.update(CLASSROOM_DATA_DIR=str(profile), PYINSTALLER_RESET_ENVIRONMENT="1", QT_QPA_PLATFORM="offscreen")
        argv = [str(Path(sys.executable).with_name("OracleStudent.exe")), "--cursor-test-client"]
        if "--measure-modes" in sys.argv:
            argv.append("--mode-pattern")
            env["QT_QPA_PLATFORM"] = "windows"
        child = subprocess.Popen(argv,
                                 env=env, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for _ in range(100):
                if server.clients:
                    break
                await asyncio.sleep(.1)
            cid, = server.clients
            seen = asyncio.Event()
            def frame(client_id, w, h, mode, jpeg):
                if client_id == cid and mode == ScreenMode.LIVE and _capture_monitor(jpeg) == 0:
                    seen.set()
            server.on_screen_frame = frame
            await server.set_screen_mode(cid, ScreenMode.LIVE, fps=1, width=640, quality=72, monitor=0)
            async def read(monitor):
                r = await server.send_command(cid, _CURSOR_SAMPLE, {"monitor": monitor, "previous": False}, timeout=3)
                assert r["ok"] and r["data"]["monitor"] == monitor, r
                return r["data"]["point"]
            point = await read(0)
            assert point and point[0] in _WINDOWS_CURSORS and all(0 <= v <= 65535 for v in point[1:]), point
            await asyncio.wait_for(seen.wait(), 5)
            assert await read(1) is None
            if "--measure-modes" in sys.argv:
                await _measure_view_modes(server, cid, folder)
            if "--measure-live" in sys.argv:
                # Exercise the actual JPEG capture, TLS connection, decoder and Qt canvas.
                app = QApplication.instance() or QApplication(["Stream test"])
                canvas = RemoteScreenCanvas(lambda _: None)
                canvas.resize(1280, 720)
                canvas.show()
                canvas._cursor_monitor = 1
                timestamps = []
                def present(client_id, w, h, mode, jpeg):
                    if client_id == cid and mode == ScreenMode.LIVE and _capture_monitor(jpeg) == 1:
                        canvas.update_frame(jpeg)
                        timestamps.append(monotonic())
                server.on_screen_frame = present
                _, width, quality, fps = next(p for p in QUALITY_PRESETS if p[1] == 1920)
                await server.set_screen_mode(cid, ScreenMode.LIVE, fps=fps, width=width, quality=quality, monitor=1)
                async def sample():
                    previous = None
                    while True:
                        r = await server.send_command(cid, _CURSOR_SAMPLE, {"monitor":1,"previous":previous}, timeout=2)
                        previous = r["data"]["point"]
                        canvas.set_student_point(previous)
                        await asyncio.sleep(.033)
                sampler = asyncio.create_task(sample())
                try:
                    end = monotonic() + 5.0
                    while monotonic() < end:
                        app.processEvents()
                        await asyncio.sleep(.005)
                    stable = [t for t in timestamps if t > end - 4]
                    assert len(stable) >= 3
                    measured = (len(stable) - 1) / (stable[-1] - stable[0])
                    (folder / "fps.txt").write_text(f"HD 88%, target {fps}, received and decoded {measured:.1f} fps")
                finally:
                    sampler.cancel()
                    await asyncio.gather(sampler, return_exceptions=True)
                    canvas.close()
            await server.set_screen_mode(cid, ScreenMode.THUMB, fps=1, width=320, quality=72, monitor=0)
            assert await read(0) is None
        finally:
            await server.stop()
            await asyncio.to_thread(child.wait, 20)
    finally:
        if server.clients:
            await server.stop()


if "--oracle-cursor-check" in sys.argv:
    report = Path(sys.argv[-1])
    try:
        asyncio.run(_check_cursor_connection(report.parent))
        report.write_text("PASS: cursor coordinates and shape over a paired localhost connection, wrong monitor and thumbnail hidden")
    except Exception:
        report.write_text(traceback.format_exc(), encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)


if "--oracle-update-check" in sys.argv:
    report = Path(sys.argv[-1])
    try:
        asyncio.run(_check_update_end_to_end(report.parent))
        report.write_text("PASS: teacher note and animated sticker coexist, persist across signed Oracle restart, and remove independently")
    except Exception:
        report.write_text(traceback.format_exc(), encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)


if "--oracle-check" in sys.argv:
    report = Path(sys.argv[-1])
    try:
        asyncio.run(_check(report))
        report.write_text("PASS background alpha, opaque preview, maximize, key panel / Gartic close (single desk, host only, cancel) / picker (cancel, clear, PC 3+10, all) / invitation / cancel / expiry / scope / URL validation / teacher: right-click notes and stickers menu, pin/move/delete, pointer and existing classroom controls")
    except Exception:
        report.write_text(traceback.format_exc(), encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)
