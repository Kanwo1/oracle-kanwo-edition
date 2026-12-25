import asyncio
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import traceback
from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QTimer
from PySide6.QtWidgets import QApplication
from shared.protocol import ScreenMode, unpack_screen_frame
from student_app.handlers.router import CommandRouter


async def _check():
    opened=[]
    original_open=_gartic_launch
    original_nav=_gartic_navigate
    assert (Path(sys._MEIPASS)/"oracle-gartic"/"OracleGartic.exe").is_file()
    globals()["_gartic_navigate"]=lambda c,room:False
    original_send=send_json
    replies=[]
    async def fake_send(w,typ,msg): replies.append(msg)
    try:
        globals()["_gartic_launch"]=lambda url:opened.append(url) or True
        globals()["send_json"]=fake_send
        test=SimpleNamespace()
        async def route(params,host="192.168.0.10"):
            writer=SimpleNamespace(get_extra_info=lambda key:(host,3000))
            await _kanwo_request(test,writer,asyncio.Lock(),{"request_id":"test","command":_GARTIC_JOIN,"params":params})
            return replies[-1]["ok"]
        async def close_game(params,host="192.168.0.10"):
            writer=SimpleNamespace(get_extra_info=lambda key:(host,3000))
            await _kanwo_request(test,writer,asyncio.Lock(),{"request_id":"test","command":_GARTIC_CLOSE,"params":params})
            return replies[-1]["ok"]
        assert not await close_game({},"8.8.8.8")
        assert not await close_game({"pid":42})
        assert await close_game({})
        stopped=[]
        pipe=SimpleNamespace(close=lambda:stopped.append("close"))
        fake=SimpleNamespace(poll=lambda:None,wait=lambda timeout:stopped.append("wait"),stdin=pipe)
        test._gartic_window=SimpleNamespace(process=fake)
        assert await close_game({}) and stopped==["close","wait"]
        assert not test._gartic_window
        assert await close_game({}) and stopped==["close","wait"]
        good={"room":"A01B2c3d4"}
        assert not await route(good,"8.8.8.8")
        for bad in (None, {}, {"room":None}, {"room":"x"*65}, {"room":"abc123?a=2"}, {"room":"https://evil.test"},dict(good,url="test"), dict(good,desk="4\nHOME")):
            assert not await route(bad)
        assert not opened
        assert await route(good)
        assert await route(good)
        assert opened==["https://garticphone.com/ru/A01B2c3d4"]
        assert not await route({"room":"abc12345"})
        globals()["_gartic_launch"]=lambda url:False
        assert not (await _gartic_accept(SimpleNamespace(),good))["ok"]
        views=[]
        globals()["_gartic_navigate"]=lambda c,room:views.append(room) or True
        assert not (await _gartic_accept(test,good,True))["ok"]
        test=SimpleNamespace()
        assert (await _gartic_accept(test,{},True))["ok"]
        assert await route(good)
        assert await route(good)
        assert views==[None,good["room"]],views
        import queue
        cold=_GarticView.__new__(_GarticView)
        cold.pending=False
        cold.responses=SimpleNamespace(get=lambda timeout: (_ for _ in ()).throw(queue.Empty()))
        cold.process=SimpleNamespace(poll=lambda:None,stdin=SimpleNamespace(write=lambda x:None,flush=lambda:None))
        test=SimpleNamespace(_gartic_window=cold)
        globals()["_gartic_navigate"]=original_nav
        assert (await _gartic_accept(test,{},True))["ok"] and cold.pending
        cold.responses=queue.Queue()
        cold.responses.put(b"HOME_OK")
        cold.responses.put(b"JOIN_OK")
        assert await route(good)
        assert not cold.pending and test._gartic_window is cold and cold.responses.empty()
    finally:
        globals()["_gartic_navigate"]=original_nav
        globals()["_gartic_launch"]=original_open
        globals()["send_json"]=original_send
    router = CommandRouter()
    assert _private_teacher(SimpleNamespace(get_extra_info=lambda _: ("192.168.0.10", 45455)))
    assert not _private_teacher(SimpleNamespace(get_extra_info=lambda _: ("8.8.8.8", 45455)))
    assert (await router.dispatch("PING", {}))["ok"]
    assert not (await router.dispatch("powershell", {}))["ok"]
    startup = _startup_report()["data"]["message"]
    assert sys.executable in startup and "Автозагрузка пользователя" in startup and "Общая автозагрузка" in startup
    _check_cursor_frame()
    await _check_view_cursor()
    assert (await router.dispatch(_POINTER_STATUS, {}))["data"]["version"] == _POINTER_VERSION
    await _check_student_pointer()
    _check_student_stickers()
    raw_close = _close_browsers
    try:
        globals()["_close_browsers"] = lambda: 2
        result = await router.dispatch("ORACLE_CLOSE_BROWSERS", {})
        assert result["ok"] and "2" in result["data"]["message"]
    finally:
        globals()["_close_browsers"] = raw_close
    pause, resume = "ORACLE_PAUSE_INTERNET", "ORACLE_RESUME_INTERNET"
    with TemporaryDirectory(prefix="kanwo-qa-") as folder:
        root = Path(folder)
        globals()["_NETWORK_FOLDER"] = root
        assert not (await router.dispatch(pause, {}))["ok"]
        status = await router.dispatch("ORACLE_NETWORK_STATUS", {})
        assert status["ok"] and "не настроена" in status["data"]["message"]
        (root / "OracleNetwork.exe").touch()
        state_file = root / "status.txt"
        state_file.write_text("ready", encoding="ascii")
        requests = []

        def run_task(argv, **kwargs):
            requests.append(argv)
            expected = dict(_TASKS.values())[argv[-1]]
            state_file.write_text(expected, encoding="ascii")
            return SimpleNamespace(returncode=0)

        run = subprocess.run
        try:
            subprocess.run = run_task
            assert (await router.dispatch(pause, {}))["ok"]
            status = await router.dispatch("ORACLE_NETWORK_STATUS", {})
            assert "действует" in status["data"]["message"]
            assert (await router.dispatch(resume, {}))["ok"]
            status = await router.dispatch("ORACLE_NETWORK_STATUS", {})
            assert "выключена" in status["data"]["message"]
        finally:
            subprocess.run = run
        assert [argv[1:] for argv in requests] == [["/Run", "/TN", _TASKS[command][0]] for command in (pause, resume)]


def _check_cursor_frame():
    cursor_id = system_cursor_id()
    assert cursor_id is None or cursor_id in _SYSTEM_CURSOR_IDS
    jpeg = b"\xff\xd8\xff\xd9"
    pack = _student_client.pack_screen_frame
    current_cursor = system_cursor_id
    globals()["system_cursor_id"] = lambda: 32513
    try:
        live = unpack_screen_frame(pack(1920, 1080, ScreenMode.LIVE, jpeg))
        thumb = unpack_screen_frame(pack(1920, 1080, ScreenMode.THUMB, jpeg))
        assert frame_cursor_id(live[-1]) == 32513
        assert thumb[-1] == jpeg
    finally:
        globals()["system_cursor_id"] = current_cursor


async def _check_view_cursor():
    client = SimpleNamespace(_screen_mode=ScreenMode.LIVE, _screen_monitor=2)
    sample, bounds = _system_cursor, get_monitor_rect
    try:
        globals()["get_monitor_rect"] = lambda _: (-1080, -300, 1080, 1920)
        globals()["_system_cursor"] = lambda: (32513, -1, 1619)
        async def point(monitor):
            return (await _view_cursor_sample(client, {"monitor": monitor, "previous": False}))["data"]["point"]
        assert await point(2) == [32513, 65535, 65535]
        assert await point(1) is None
        globals()["_system_cursor"] = lambda: (32512, 0, 1619)
        assert await point(2) is None
        globals()["_system_cursor"] = lambda: (32512, -1080, -300)
        assert await point(2) == [32512, 0, 0]
        client._screen_mode = ScreenMode.THUMB
        assert await point(2) is None
    finally:
        globals()["_system_cursor"], globals()["get_monitor_rect"] = sample, bounds


async def _check_student_pointer():
    app = QApplication(["Oracle pointer test"])
    screen = app.primaryScreen().geometry()
    native_rect = (screen.x(), screen.y(), screen.width(), screen.height())
    entry = dict(zip(("left", "top", "width", "height"), native_rect), index=2)
    previous_monitors = list_monitors
    previous_rect = get_monitor_rect
    overlay = StudentPointer()
    globals()["list_monitors"] = lambda: [entry]
    globals()["get_monitor_rect"] = lambda index: native_rect if index == 2 else None
    globals()["_student_pointer"] = overlay
    try:
        router = CommandRouter()
        async def notice(mode, monitor=2):
            response = await router.dispatch(_MODE_NOTICE, {"mode": mode, "monitor": monitor})
            app.processEvents()
            return response["ok"]

        assert not await notice("unknown") and not await notice("control", False)
        assert overlay._notice is None
        assert await notice("control")
        label = overlay._notice
        assert label.isVisible() and label.accessibleName() == "Управление захвачено!"
        assert label.geometry().center() == screen.center()
        assert label.windowFlags() & Qt.WindowType.WindowTransparentForInput
        assert label.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
        assert label.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        assert abs(label.windowOpacity() - 0.35) < 0.005
        assert label.font().pixelSize() == 126 and screen.contains(label.geometry())
        assert label.rect().contains(label.lettering.boundingRect().toAlignedRect())
        assert label.pulse.duration() == 2500 and all(edge.isVisible() for edge in label.edges)
        for at, alpha in ((0, 64), (250, 64), (950, 10), (1550, 54)):
            label.pulse.setCurrentTime(at)
            for edge in label.edges:
                image = edge.grab().toImage()
                w, h = image.width(), image.height()
                pos = ((w // 2, 1), (w // 2, h - 2), (1, h // 2), (w - 2, h // 2))[edge.side]
                color = image.pixelColor(*pos)
                assert abs(color.alpha() - alpha) <= 2, (at, edge.side, color.getRgb())
                assert color.green() > color.blue() > color.red(), (at, edge.side, color.getRgb())
        assert await notice("off") and label.isHidden()
        assert all(edge.isHidden() for edge in label.edges)
        assert await notice("pointer", 0) and label.accessibleName() == "Смотри сюда!"
        assert label.isVisible() and label.geometry().center() == screen.center()
        assert screen.contains(label.geometry()) and label.rect().contains(label.lettering.boundingRect().toAlignedRect())
        label.pulse.setCurrentTime(2500)
        assert label.isHidden() and all(edge.isVisible() for edge in label.edges)
        assert label.ambient.loopCount() == -1
        for at, alpha in ((0, 32), (1600, 10), (3200, 32), (4800, 10)):
            label.ambient.setCurrentTime(at)
            top = label.edges[0].grab().toImage()
            assert abs(top.pixelColor(top.width() // 2, 1).alpha() - alpha) <= 1
        assert await notice("control") and label.isVisible() and label.ambient.state() == QVariantAnimation.State.Stopped
        label.pulse.setCurrentTime(2500)
        assert await notice("off") and label.ambient.state() == QVariantAnimation.State.Stopped
        assert label.isHidden() and all(edge.isHidden() for edge in label.edges)
        for message in ("Управление захвачено!", "Смотри сюда!"):
            label._layout_text(QRect(0, 0, 2560, 1440), message)
            bounds = label.lettering.boundingRect()
            reference = QFont(label.font())
            reference.setPixelSize(126)
            original_ink = QPainterPath()
            original_ink.addText(QPointF(), reference, message)
            assert abs(bounds.height() - original_ink.boundingRect().height()) < 1
            rendered = label.grab().toImage()
            assert rendered.pixelColor(rendered.width() // 2, 5).alpha() == 0
            assert any(rendered.pixelColor(x, y).alpha() > 0
                       for y in range(0, rendered.height(), 8) for x in range(0, rendered.width(), 8))
            assert label.width() <= 2560 and label.height() <= 1440
        snapshot = {"event": _POINTER_EVENT, "monitor": 2, "position": [0.25, 0.25],
                    "marks": [[0.45, 0.45]], "paths": [[[0.4, 0.5], [0.6, 0.5]]]}
        bad = {**snapshot, "position": [float("nan"), 0]}
        await asyncio.to_thread(_student_client.handle_remote_input, bad)
        app.processEvents()
        assert not overlay._windows
        await asyncio.to_thread(_student_client.handle_remote_input, snapshot)
        app.processEvents()
        layer, = overlay._windows
        assert layer.isVisible() and layer.snapshot == snapshot
        assert label.isHidden()
        assert layer.windowFlags() & Qt.WindowType.WindowTransparentForInput
        assert layer.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
        assert layer.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        assert layer.point((0.5, 0.5)).toPoint().x() in (screen.width() // 2, screen.width() // 2 - 1)
        sample = layer.grab().toImage()
        def sample_at(position, dx=0, dy=0):
            point = (layer.point(position) + QPointF(dx, dy)) * sample.devicePixelRatio()
            return sample.pixelColor(point.toPoint())
        assert sample_at((0.25, 0.25), dy=7).name() == _HAND_FILL.name(), (sample.devicePixelRatio(), sample_at((0.25, 0.25), dy=7).getRgb())
        assert sample_at((0.25, 0.25), 9, 7).alpha() == 0
        assert sample.pixelColor(10, 10).alpha() == 0
        assert sample_at((0.5, 0.5)).red() == _POINTER_COLOR.red()
        assert overlay._expiry.isActive()
        overlay._expiry.timeout.emit()
        assert layer.isHidden()
        await asyncio.to_thread(_student_client.handle_remote_input, snapshot)
        app.processEvents()
        assert layer.isVisible()
        cleared = {**snapshot, "position": None, "marks": [], "paths": []}
        await asyncio.to_thread(_student_client.handle_remote_input, cleared)
        app.processEvents()
        assert layer.isHidden()
    finally:
        globals()["_student_pointer"] = None
        globals()["list_monitors"] = previous_monitors
        globals()["get_monitor_rect"] = previous_rect
        overlay.stop()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _check_native_pointer_windows():
    import mss
    app = QApplication(["Oracle pointer native test"])
    overlay = StudentPointer()
    get_style = ctypes.WinDLL("user32").GetWindowLongW
    get_style.argtypes = [wintypes.HWND, ctypes.c_int]
    get_style.restype = wintypes.LONG
    transparent_and_nonactivating = 0x00000020 | 0x00080000 | 0x08000000
    try:
        overlay._set_monitor(0)
        assert len(overlay._windows) == len(app.screens())
        for window in overlay._windows:
            assert window.isHidden()
            assert get_style(int(window.winId()), -20) & transparent_and_nonactivating == transparent_and_nonactivating
        for entry in list_monitors():
            overlay._show_notice("control", entry["index"])
            label = overlay._notice
            assert label.isVisible()
            screen = label.windowHandle().screen().geometry()
            assert (screen.x(), screen.y()) == (entry["left"], entry["top"])
            app.processEvents()
            assert (label.geometry().center() - screen.center()).manhattanLength() <= 2, (label.geometry(), screen)
            assert screen.contains(label.geometry())
            assert label.font().pixelSize() == 126 and label.rect().contains(label.lettering.boundingRect().toAlignedRect())
            assert get_style(int(label.winId()), -20) & transparent_and_nonactivating == transparent_and_nonactivating
            for edge in label.edges:
                assert edge.isVisible() and screen.contains(edge.geometry()), (screen, edge.geometry())
                assert get_style(int(edge.winId()), -20) & transparent_and_nonactivating == transparent_and_nonactivating
            # Sample the composed desktop through the same capture library as the classroom stream.
            x, y, w, h = (entry[k] for k in ("left", "top", "width", "height"))
            points = [(x + w // 2, y + 2), (x + w // 2, y + h - 3),
                      (x + 2, y + h // 2), (x + w - 3, y + h // 2)]
            with mss.mss() as capture:
                label.pulse.pause()
                label.pulse.setCurrentTime(0)
                settle = QEventLoop()
                QTimer.singleShot(220, settle.quit)
                settle.exec()
                ctypes.windll.dwmapi.DwmFlush()
                def read_edges():
                    return [capture.grab((px, py, px + 1, py + 1)).pixel(0, 0) for px, py in points]
                shown = read_edges()
                # Capture the full-strength edge color on this display. Windows
                # can apply a different output transform to each monitor.
                label._shade_edges(4.0)
                app.processEvents()
                ctypes.windll.dwmapi.DwmFlush()
                full = read_edges()
                assert all(g > b > r for r, g, b in full), full
                label.pulse.resume()
                label.pulse.setCurrentTime(2500)
                label.ambient.pause()
                app.processEvents()
                ctypes.windll.dwmapi.DwmFlush()
                dimmed = read_edges()
                assert label.isHidden() and all(edge.isVisible() for edge in label.edges)
                overlay._hide_notice()
                app.processEvents()
                ctypes.windll.dwmapi.DwmFlush()
                background = read_edges()
                for actual, base, reference in zip(shown, background, full):
                    expected = tuple(b + (channel - b) * 0.25 for b, channel in zip(base, reference))
                    assert max(abs(a - e) for a, e in zip(actual, expected)) < 12, (actual, base, expected)
                assert background != shown
                for actual, base, initial in zip(dimmed, background, shown):
                    expected = tuple((b + start) / 2 for b, start in zip(base, initial))
                    assert max(abs(a - e) for a, e in zip(actual, expected)) < 6, (actual, base, expected)
            assert all(edge.isHidden() for edge in label.edges)
    finally:
        overlay.stop()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _check_student_stickers():
    app = QApplication.instance() or QApplication(["Oracle sticky note test"])
    with TemporaryDirectory(prefix="oracle-note-qa-") as folder:
        client = SimpleNamespace(config_path=Path(folder) / "config.json", config=SimpleNamespace(classroom_id="QA"))
        notes = StudentSticker(client)
        assert notes.assets == list(_STICKER_ASSETS)
        note = {"id": "a" * 32, "monitor": 1, "position": [.98, .97], "text": "Проверь силуэт персонажа\nна кадре 24."}
        assert not notes.command(_STICKER_SET, {"note": {**note, "text": "x" * 241}})["ok"]
        assert notes.command(_STICKER_SET, {"note": note}) == _update_ok(notes=[note], assets=notes.assets)
        window = notes.windows[note["id"]]
        app.processEvents()
        assert window.isVisible() and (window.windowFlags() & Qt.WindowType.WindowTransparentForInput)
        assert window.windowHandle().screen().availableGeometry().contains(window.geometry())
        assert window.text == note["text"] and not window.grab().isNull()
        restored = StudentSticker(client)
        restored.render()
        assert restored.command(_STICKER_STATUS, {}) == _update_ok(notes=[note], assets=notes.assets)
        assert notes.command(_STICKER_DELETE, {"id": "b" * 32}) == _update_ok(notes=[note], assets=notes.assets)
        for i, asset in enumerate(notes.assets, 1):
            pin = {"id": f"{i:032x}", "monitor": 1, "position": [.37, .41], "asset": asset}
            result = notes.command(_STICKER_SET, {"note": pin})
            assert result["ok"] and result["data"]["notes"] == [note, pin], result
            graphic = notes.windows[pin["id"]]
            app.processEvents()
            assert graphic.asset == asset and not graphic.image.isNull() and graphic.isVisible()
            assert not graphic.grab().isNull()
            if _STICKER_ASSETS[asset][1]:
                movie = graphic.movie
                assert movie.isValid() and movie.state() == QMovie.MovieState.Running
                assert movie.frameCount() >= 5 and movie.loopCount() == -1
                first = movie.currentImage().copy()
                frames = [movie.currentFrameNumber()]
                changed = []
                playback = QEventLoop()

                def see_frame(index):
                    changed.append(movie.currentImage() != first)
                    if index < frames[-1]:
                        playback.quit()
                    frames.append(index)

                movie.frameChanged.connect(see_frame)
                timeout = QTimer()
                timeout.setSingleShot(True)
                timeout.timeout.connect(playback.quit)
                timeout.start(3700 if asset == "cat-closeup" else 600)
                playback.exec()
                timeout.stop()
                movie.frameChanged.disconnect(see_frame)
                assert any(changed) and frames[-1] < frames[-2], (asset, frames, changed)
            else:
                assert graphic.movie is None and graphic.image.hasAlphaChannel()
            assert notes.command(_STICKER_DELETE, {"id": pin["id"]}) == _update_ok(notes=[note], assets=notes.assets)
            assert not graphic.isVisible()
        assert notes.command(_STICKER_DELETE, {"id": note["id"]}) == _update_ok(notes=[], assets=notes.assets)
        assert not notes.windows
        restored.render()
        assert not restored.windows
        notes.deleteLater()
        restored.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


if "--wallpaper-check" in sys.argv:
    from shutil import copyfile
    report = Path(sys.argv[-1])
    try:
        desktop = _desktop_wallpaper()  # Query the real Shell API without changing the teacher desktop.
        assert desktop and all(isinstance(path, Path) for _, path in desktop)
        asset = Path(r"C:\Oracle\Wallpapers\Moon_New_Year_4K_PC_10.png")
        with TemporaryDirectory(prefix="oracle-wallpaper-qa-") as folder:
            globals()["_WALLPAPER_HOME"] = Path(folder)
            token = "a" * 32
            copyfile(asset, Path(folder) / (token + ".png"))
            digest = hashlib.sha256(asset.read_bytes()).hexdigest()
            current = []

            def desktop_mock(paths=None):
                global current
                if paths is not None:
                    current = sorted(paths.items())
                return current

            globals()["_desktop_wallpaper"] = desktop_mock
            assert not _wallpaper_apply({"token": "..\\file", "number": 10, "sha256": digest})["ok"]
            assert _wallpaper_apply({"token": token, "number": 10, "sha256": digest}) == _update_ok(number=10, monitors=2)
            assert _wallpaper_status() == _update_ok(number=10, monitors=2)
            landscape, portrait = _wallpaper_images(asset.read_bytes())
            assert portrait is not None and current[0][1] != current[1][1]
            assert current[0][1].read_bytes() == landscape and current[1][1].read_bytes() == portrait
        report.write_text("PASS: actual Windows monitor enumeration, distinct landscape and portrait PNGs, per-monitor confirmation")
    except Exception:
        report.write_text(traceback.format_exc(), encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)


if "--pointer-native-check" in sys.argv:
    report = Path(sys.argv[-1])
    try:
        _check_native_pointer_windows()
        report.write_text("PASS Windows: overlay matches monitor layout, is layered, passes clicks and cannot activate")
    except Exception:
        report.write_text(traceback.format_exc(), encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)


async def _check_demo_displays(report):
    from student_app.ui.demo_overlay import DemoViewerOverlay
    app = QApplication.instance() or QApplication(["Oracle demo display test"])
    screen_list = list_monitors()
    overlay = DemoViewerOverlay()
    overlay.setWindowOpacity(0)
    agent = SimpleNamespace(demo_overlay=overlay, config=SimpleNamespace(hotkey=""),
                            _on_demo_control=lambda *_: overlay.stop_demo())
    display = StudentDemoDisplay(agent)
    class Wire:
        def __init__(self):
            self.reader = asyncio.StreamReader()
        def write(self, data):
            self.reader.feed_data(data)
        async def drain(self):
            pass
    wire = Wire()
    for index in [entry["index"] for entry in screen_list] + [999, None]:
        payload = {"active": True, "title": "Урок", "fullscreen": True}
        if index is not None:
            payload["target_monitor"] = index
        await send_json(wire, MessageType.DEMO_CONTROL, payload)
        _, body = await _demo_client.read_frame(wire.reader)
        display.receive(True, decode_json(body)["title"], True)
        app.processEvents()
        screen = overlay.windowHandle().screen()
        entry = next((e for e in screen_list if e["index"] == index), None)
        if entry:
            assert (screen.geometry().x(), screen.geometry().y()) == (entry["left"], entry["top"])
        else:
            assert screen == app.primaryScreen()
        assert overlay.isFullScreen() and overlay.geometry() == screen.geometry()
        display.receive(False, "", True)
        app.processEvents()
        assert not overlay.isVisible()
    report.write_text(f"PASS: {len(screen_list)} Windows monitors, fullscreen placement, fallback, legacy source, stop")


if "--cursor-test-client" in sys.argv:
    _cursor_test_connect = StudentClient._connect_and_serve

    async def _quit_after_cursor_test(client, *args, **kwargs):
        if "--mode-pattern" in sys.argv:
            from PySide6.QtGui import QPainter, QColor
            from PySide6.QtWidgets import QWidget
            class Motion(QWidget):
                tick = 0
                def paintEvent(self, event):
                    painter = QPainter(self)
                    painter.fillRect(self.rect(), QColor("#203a53"))
                    for row in range(24):
                        x = (row * 53 + self.tick * 9) % self.width()
                        painter.fillRect(x, row * 11, 48, 9, QColor("#e6bc46"))
            layout = list_monitors()
            index = next((e["index"] for e in layout if (e["width"],e["height"]) == (1920,1080)), layout[0]["index"])
            screen = _student_demo_screen(index)
            anim = Motion(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                          Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowTransparentForInput |
                          Qt.WindowType.WindowDoesNotAcceptFocus)
            anim.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            anim.resize(440,275)
            anim.move(screen.geometry().topLeft())
            def advance():
                anim.tick += 1
                anim.update()
            clock = QTimer(anim)
            clock.setInterval(12)
            clock.timeout.connect(advance)
            anim.show()
            clock.start()
        QTimer.singleShot(45000 if "--mode-pattern" in sys.argv else 17000, QCoreApplication.quit)
        try:
            return await _cursor_test_connect(client, *args, **kwargs)
        finally:
            QCoreApplication.quit()

    StudentClient._connect_and_serve = _quit_after_cursor_test


if "--demo-display-check" in sys.argv:
    report = Path(sys.argv[-1])
    try:
        asyncio.run(_check_demo_displays(report))
    except Exception:
        report.write_text(traceback.format_exc(), encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)


def _check_settings_exit():
    """Run real Qt dialogs with a disposable password and no live agent."""
    import secrets
    from PySide6.QtWidgets import QPushButton, QLabel
    from shared.config import StudentConfig
    from shared.security import hash_password
    from student_app.ui.dialogs import StudentPasswordPrompt, StudentSettingsDialog
    from student_app.ui.tray_agent import StudentTrayAgent

    app = QApplication.instance() or QApplication(["Oracle exit check"])
    app.setQuitOnLastWindowClosed(False)
    password = secrets.token_hex(16)
    unsaved = secrets.token_hex(16)
    config = StudentConfig()
    stored = config.admin_password_hash = hash_password(password)

    def button(window, caption):
        return next(b for b in window.findChildren(QPushButton) if b.text() == caption)

    initial = StudentSettingsDialog(StudentConfig(), first_run=True, status_text="")
    assert not any(b.text() == "Остановить агент" for b in initial.findChildren(QPushButton))
    initial.reject()
    settings = StudentSettingsDialog(config, first_run=False, status_text="Тест")
    settings.show()
    app.processEvents()
    assert button(settings, "Сохранить").isDefault()
    settings.pwd_edit.setText(unsaved)
    settings.pwd_confirm.setText(unsaved)
    stop = button(settings, "Остановить агент")

    def exercise(launch, action, in_settings):
        errors, seen = [], []

        def answer():
            prompt = app.activeModalWidget()
            try:
                assert isinstance(prompt, StudentPasswordPrompt)
                assert not prompt.pwd_edit.text()
                if in_settings:
                    assert prompt.parent() is settings
                    assert any("Для выхода" in w.text() for w in prompt.findChildren(QLabel))
                submit = button(prompt, "Подтвердить")
                prompt.pwd_edit.setText(unsaved)
                submit.click()
                assert prompt.isVisible() and "Неверный пароль" in prompt.err_lbl.text()
                if in_settings:
                    assert not settings.exit_requested
                if action == "confirm":
                    prompt.pwd_edit.setText(password)
                    submit.click()
                elif action == "close":
                    prompt.close()
                else:
                    button(prompt, "Отмена").click()
                assert not prompt.isVisible()
                seen.append(True)
            except BaseException:
                errors.append(traceback.format_exc())
                if prompt is not None:
                    prompt.reject()

        QTimer.singleShot(0, answer)
        launch()
        assert not errors, errors
        assert seen == [True]
        assert config.admin_password_hash == stored

    for action in ("cancel", "close"):
        exercise(stop.click, action, True)
        assert not settings.exit_requested and settings.isVisible()
    exercise(stop.click, "confirm", True)
    assert settings.exit_requested and settings.result() == settings.DialogCode.Accepted

    # Check the existing tray action without shutting down an actual client.
    calls = []
    tray = SimpleNamespace(config=config, _dialog_open=False,
                           _shutdown=lambda: "exit", _schedule=calls.append)
    for action in ("cancel", "close", "confirm"):
        exercise(lambda: StudentTrayAgent._request_protected_exit(tray), action, False)
        assert not tray._dialog_open
        assert calls == (["exit"] if action == "confirm" else [])


if "--settings-exit-check" in sys.argv:
    report = Path(sys.argv[-1])
    try:
        _check_settings_exit()
        report.write_text("PASS: settings stop and tray exit, wrong password, cancel, close, "
                          "saved password, unchanged config", encoding="utf-8")
    except Exception:
        report.write_text(traceback.format_exc(), encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)


if "--oracle-check" in sys.argv:
    report = Path(sys.argv[-1])
    try:
        asyncio.run(_check())
        report.write_text("PASS Gartic paired dispatch / fixed URL / duplicate / offline browser / student: all five bundled assets render, both animations loop and advance, notes and stickers remove independently")
    except Exception:
        report.write_text(traceback.format_exc(), encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)
