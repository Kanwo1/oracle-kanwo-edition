"""Select the receiving display independently of the teacher's capture display."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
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


async def _start_hd_demo(server, fps=None, width=None, quality=None, fullscreen=True, title=None, monitor=1):
    if server._demo_active:
        return
    config = server.config
    # Ten fps was the shipped default. Honour explicit callers and custom rates.
    if fps is None:
        fps = 30 if config.demo_fps == 10 else config.demo_fps
    rate = min(30, max(1, float(fps)))
    width = config.demo_width if width is None else width
    quality = config.demo_quality if quality is None else quality
    server._demo_active = True
    server._demo_fullscreen = fullscreen
    server._demo_title = title or f"Демонстрация экрана учителя ({config.classroom_id})"
    _demo_net.logger.info("Audit: started teacher demo (%.1f FPS, %dpx, q=%d, mon=%d)", rate, width, quality, monitor)
    try:
        await server._send_demo_control_all(True)
        if server._demo_active:
            server._demo_task = asyncio.create_task(_broadcast_hd(server, rate, int(width), int(quality), monitor))
    except BaseException:
        server._demo_active = False
        raise


async def _send_demo_jpeg(session, jpeg):
    try:
        async with session.write_lock:
            await _demo_net.send_raw(session.writer, MessageType.DEMO_FRAME, jpeg)
    except (OSError, RuntimeError) as exc:
        _demo_net.logger.debug("Demo frame delivery failed: %s", exc)


async def _broadcast_hd(server, rate, width, quality, monitor):
    loop = asyncio.get_running_loop()
    grabber = OracleScreenGrabber()
    worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="OracleDemo")
    latest = asyncio.Queue(maxsize=1)
    deliveries = {}

    async def produce():
        while server._running and server._demo_active:
            if not server.clients:
                await asyncio.sleep(.1)
                continue
            started = loop.time()
            try:
                shot = await loop.run_in_executor(worker, grabber.grab, monitor)
            except Exception as exc:
                _demo_net.logger.debug("Demo capture fallback: %s", exc)
                # The bundled grabber also supports systems without MSS capture.
                await loop.run_in_executor(worker, grabber.close)
                try:
                    _, _, shot = await loop.run_in_executor(worker, _demo_net.capture_screen_jpeg, width, quality, monitor)
                except Exception as err:
                    _demo_net.logger.warning("Demo capture unavailable: %s", err)
                    await asyncio.sleep(.5)
                    continue
            if latest.full():
                latest.get_nowait()
            latest.put_nowait(shot)
            await asyncio.sleep(max(0, started + 1 / rate - loop.time()))

    async def deliver():
        while server._running and server._demo_active:
            shot = await latest.get()
            try:
                jpeg = shot if isinstance(shot, bytes) else await asyncio.to_thread(_encode_oracle_screen, shot, width, quality)
            except (OSError, ValueError) as exc:
                _demo_net.logger.debug("Skipped demo frame: %s", exc)
                continue
            sessions = {id(session): session for session in server.clients.values()}
            for key, session in sessions.items():
                task = deliveries.get(key)
                if task is None or task.done():
                    deliveries[key] = asyncio.create_task(_send_demo_jpeg(session, jpeg))
            for key in deliveries.keys() - sessions.keys():
                deliveries.pop(key).cancel()

    jobs = [asyncio.create_task(produce()), asyncio.create_task(deliver())]
    try:
        await asyncio.gather(*jobs)
    finally:
        jobs.extend(deliveries.values())
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        worker.submit(grabber.close)
        worker.shutdown(wait=False)


def _serialize_demo_change(method):
    @wraps(method)
    async def change(server, *args, **kwargs):
        if not hasattr(server, "_demo_change_lock"):
            server._demo_change_lock = asyncio.Lock()
        async with server._demo_change_lock:
            return await method(server, *args, **kwargs)
    return change


_demo_net.TeacherServer.start_demo_broadcast = _serialize_demo_change(_start_hd_demo)
_demo_net.TeacherServer.stop_demo_broadcast = _serialize_demo_change(_demo_net.TeacherServer.stop_demo_broadcast)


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
