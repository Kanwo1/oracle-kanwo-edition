"""Accept only named classroom controls from the existing paired console."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
import ctypes
from ctypes import wintypes
import ipaddress
from pathlib import Path
import os
import subprocess
import sys
import stat
import uuid
import winreg
from functools import wraps

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QLabel
from student_app.ui.dialogs import StudentPasswordPrompt, StudentSettingsDialog
from shared.protocol import MessageType, ScreenMode, send_json
from student_app.handlers.router import CommandRouter
from student_app.network import client as _student_client
from student_app.network.client import StudentClient
from teacher_app.ui import theme as _student_theme

_default_icon = _student_theme.make_app_icon


def _kanwo_icon(*args, **kwargs):
    file = Path(sys.executable).with_name("Oracle Kanwo Edition.ico")
    return QIcon(str(file)) if file.is_file() else _default_icon(*args, **kwargs)


_student_theme.make_app_icon = _kanwo_icon


_settings_exit = StudentSettingsDialog._on_exit_agent


@wraps(_settings_exit)
def _confirm_settings_exit(dialog):
    # An unlocked settings window may have been left unattended. Use the
    # saved credential, never an unsaved value from the change-password form.
    prompt = StudentPasswordPrompt(
        dialog.config.admin_password_hash, "Остановить агент Oracle", parent=dialog
    )
    try:
        for label in prompt.findChildren(QLabel):
            if label.text() == "Для изменения параметров введите пароль администратора":
                label.setText("Для выхода введите действующий пароль администратора агента.")
        if prompt.exec() == StudentPasswordPrompt.DialogCode.Accepted:
            _settings_exit(dialog)
    finally:
        prompt.pwd_edit.clear()
        prompt.deleteLater()


StudentSettingsDialog._on_exit_agent = _confirm_settings_exit


_original_pack_screen_frame = _student_client.pack_screen_frame
_base_capture_jpeg = _student_client.capture_screen_jpeg


# The packaged control handler caps its legacy _screen_fps field at 25. Keep the
# negotiated LIVE rate on this paired connection; thumbnail timing still uses that field.
_live_connection = ContextVar("oracle_live_connection", default=None)
_original_screen_reader = _student_client.read_frame


async def _read_live_settings(*args, **kwargs):
    kind, body = await _original_screen_reader(*args, **kwargs)
    if kind == MessageType.SCREEN_CONTROL:
        client = _live_connection.get()
        if client is not None:
            ctrl = _student_client.decode_json(body)
            if ctrl.get("mode") == int(ScreenMode.LIVE):
                client.oracle_live_rate = min(30.0, max(.2, float(ctrl.get("fps", 1.0))))
    return kind, body


_student_client.read_frame = _read_live_settings


def _live_settings(client):
    return (client._screen_monitor, client._screen_width, client._screen_quality,
            getattr(client, "oracle_live_rate", client._screen_fps))


async def _stream_live(client, writer, write_lock):
    loop = asyncio.get_running_loop()
    settings = _live_settings(client)
    monitor, width, quality, rate = settings
    latest = asyncio.Queue(maxsize=1)
    capture = OracleScreenGrabber()
    worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="OracleLive")

    def active():
        return client._running and client._screen_mode == ScreenMode.LIVE and _live_settings(client) == settings

    async def produce():
        while active():
            start = loop.time()
            try:
                shot = await loop.run_in_executor(worker, capture.grab, monitor)
                sample = (shot.size, shot)
            except Exception as exc:
                _student_client.logger.debug("Live capture fallback: %s", exc)
                await loop.run_in_executor(worker, capture.close)
                w, h, jpeg = await loop.run_in_executor(worker, _base_capture_jpeg, width, quality, monitor)
                sample = ((w, h), jpeg)
            if latest.full():
                latest.get_nowait()
            latest.put_nowait(sample)
            delay = start + 1 / rate - loop.time()
            if delay > 0:
                try:
                    await asyncio.wait_for(client._screen_event.wait(), delay)
                except TimeoutError:
                    pass
                client._screen_event.clear()

    async def consume():
        while active():
            (w, h), shot = await latest.get()
            jpeg = shot if isinstance(shot, bytes) else await asyncio.to_thread(_encode_oracle_screen, shot, width, quality)
            async with write_lock:
                if not active():
                    return
                frame = _pack_screen_frame(w, h, ScreenMode.LIVE, _tag_capture_monitor(jpeg, monitor))
                await _student_client.send_raw(writer, MessageType.SCREEN_FRAME, frame)

    tasks = (asyncio.create_task(produce()), asyncio.create_task(consume()))
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        worker.submit(capture.close)
        worker.shutdown(wait=False)


async def _stream_with_monitor(client, writer, write_lock):
    loop = asyncio.get_running_loop()
    while client._running:
        mode = client._screen_mode
        client._screen_event.clear()
        if mode == ScreenMode.OFF:
            await client._screen_event.wait()
            continue
        try:
            if mode == ScreenMode.LIVE:
                await _stream_live(client, writer, write_lock)
                continue
            start = loop.time()
            monitor = client._screen_monitor
            w, h, jpeg = await asyncio.to_thread(_base_capture_jpeg, client._screen_width, client._screen_quality, monitor)
            async with write_lock:
                if mode != client._screen_mode or monitor != client._screen_monitor:
                    continue
                await _student_client.send_raw(writer, MessageType.SCREEN_FRAME, _pack_screen_frame(w, h, mode, jpeg))
            delay = start + 1 / max(.2, client._screen_fps) - loop.time()
        except Exception as exc:
            if writer.is_closing():
                return
            _student_client.logger.debug("Screen capture failed: %s", exc)
            delay = 1.5
        if delay > 0:
            try:
                await asyncio.wait_for(client._screen_event.wait(), delay)
            except TimeoutError:
                pass


StudentClient._screen_stream_loop = _stream_with_monitor


def _pack_screen_frame(width, height, mode, jpeg):
    if mode == ScreenMode.LIVE:
        jpeg = with_frame_cursor(jpeg, system_cursor_id())
    return _original_pack_screen_frame(width, height, mode, jpeg)


_student_client.pack_screen_frame = _pack_screen_frame

_student_pointer = None
_original_remote_input = _student_client.handle_remote_input
_original_connect_and_serve = StudentClient._connect_and_serve
_original_start_with_update = StudentClient.start


@wraps(_original_start_with_update)
def _start_student_with_stickers(client):
    if not hasattr(client, "oracle_sticker"):
        client.oracle_sticker = StudentSticker(client)
    if not hasattr(client, "oracle_course"):
        client.oracle_course = _CourseNotice()
    client.oracle_sticker.render()
    return _original_start_with_update(client)


def _pointer_remote_input(payload):
    if isinstance(payload, dict) and payload.get("event") == _POINTER_EVENT:
        overlay = _student_pointer
        if overlay is not None and _valid_pointer_snapshot(payload):
            overlay.received.emit(payload)
        return
    return _original_remote_input(payload)


@wraps(_original_connect_and_serve)
async def _pointer_connection(client, *args, **kwargs):
    global _student_pointer
    overlay = StudentPointer()
    _student_pointer = overlay
    token = _live_connection.set(client)
    try:
        client.oracle_sticker.render()
        return await _original_connect_and_serve(client, *args, **kwargs)
    finally:
        _live_connection.reset(token)
        if _student_pointer is overlay:
            _student_pointer = None
        overlay.stop()


_student_client.handle_remote_input = _pointer_remote_input
StudentClient._connect_and_serve = _pointer_connection
StudentClient.start = _start_student_with_stickers


_BROWSERS = frozenset({
    "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "brave.exe",
    "vivaldi.exe", "chromium.exe", "waterfox.exe", "librewolf.exe",
})
_TASKS = {
    "ORACLE_PAUSE_INTERNET": (r"\Oracle Kanwo - Pause Internet", "paused"),
    "ORACLE_RESUME_INTERNET": (r"\Oracle Kanwo - Resume Internet", "ready"),
}
_NETWORK_FOLDER = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Oracle Kanwo Network"
_LAN_RANGES = tuple(ipaddress.ip_network(value) for value in (
    "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16",
    "172.16.0.0/12", "192.168.0.0/16", "fc00::/7", "fe80::/10", "::1/128",
))

def _network_status():
    if not (_NETWORK_FOLDER / "OracleNetwork.exe").is_file():
        message = "Пауза интернета на этом ПК не настроена."
    else:
        try:
            status = (_NETWORK_FOLDER / "status.txt").read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            status = ""
        message = {
            "ready": "Сетевой режим настроен. Пауза Oracle выключена.",
            "paused": "Пауза интернета сейчас действует.",
            "starting": "Windows применяет правило паузы.",
            "error": "Windows сообщила об ошибке сетевого режима.",
        }.get(status, "Сетевой режим установлен, последнее состояние неизвестно.")
    return {"ok": True, "data": {"message": message}}

def _close_browsers():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    posted = 0

    @callback_type
    def each_window(hwnd, _unused):
        nonlocal posted
        if not user32.IsWindowVisible(hwnd) or not user32.GetWindowTextLengthW(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process = kernel32.OpenProcess(0x1000, False, pid.value)
        if process:
            try:
                buffer = ctypes.create_unicode_buffer(32768)
                size = wintypes.DWORD(len(buffer))
                if kernel32.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size)):
                    leaf = Path(buffer.value).name.lower()
                    yandex = leaf == "browser.exe" and "yandex" in {part.lower() for part in Path(buffer.value).parts}
                    if leaf in _BROWSERS or yandex:
                        if user32.PostMessageW(hwnd, 0x0010, 0, 0):
                            posted += 1
            finally:
                kernel32.CloseHandle(process)
        return True

    user32.EnumWindows(each_window, 0)
    return posted


async def _request_network_action(command):
    if not (_NETWORK_FOLDER / "OracleNetwork.exe").is_file():
        return {"ok": False, "error": "Сетевое управление не включено. Добавьте его на этом ПК через установщик."}
    task, expected = _TASKS[command]
    system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    try:
        result = await asyncio.to_thread(
            subprocess.run, [str(system / "schtasks.exe"), "/Run", "/TN", task],
            capture_output=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"ok": False, "error": "Планировщик Windows недоступен."}
    if result.returncode:
        return {"ok": False, "error": "Windows не запустила сетевое действие. Проверьте настройку в установщике."}
    for _ in range(28):
        try:
            state = (_NETWORK_FOLDER / "status.txt").read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            state = ""
        if state == expected:
            message = "интернет приостановлен на 10 минут" if expected == "paused" else "правило паузы снято"
            return {"ok": True, "data": {"message": message}}
        await asyncio.sleep(.2)
    return {"ok": False, "error": "Windows не подтвердила применение правила."}


_original_dispatch = CommandRouter.dispatch
_original_request = StudentClient._handle_cmd_request


async def _view_cursor_sample(client, params):
    monitor = params.get("monitor")
    if type(monitor) is not int or monitor < 0:
        return {"ok": False, "error": "Некорректный монитор."}
    loop = asyncio.get_running_loop()
    deadline = loop.time() + .4
    cache = getattr(client, "_oracle_cursor_rect", None)
    if not cache or cache[0] != monitor or loop.time() >= cache[1]:
        # Use the same physical-pixel rectangle as the capture backend, including monitor 0.
        rect = get_monitor_rect(monitor)
        client._oracle_cursor_rect = monitor, loop.time() + .5, rect
    else:
        rect = cache[2]
    while True:
        active = client._screen_mode == ScreenMode.LIVE and client._screen_monitor == monitor
        point = _cursor_in_rect(_system_cursor(), rect) if active else None
        if not active or point != params.get("previous") or loop.time() >= deadline:
            return {"ok": True, "data": {"monitor": monitor, "point": point}}
        await asyncio.sleep(1 / 30)


_LEGACY_STARTUP_BACKUP = "ClassroomStudent (1) — ярлык.lnk.before-oracle.bak"
_STARTUP_ARCHIVE = _UPDATE_HOME / "StartupBackups"


def _startup_folder(folder_id):
    folder_path = ctypes.windll.shell32.SHGetFolderPathW
    folder_path.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR]
    folder_path.restype = ctypes.c_long
    location = ctypes.create_unicode_buffer(260)
    if folder_path(None, folder_id, None, 0, location) != 0:
        raise OSError("Windows не вернула путь автозагрузки")
    return Path(location.value)


def _archive_legacy_shortcut(startup, archive):
    source = startup / _LEGACY_STARTUP_BACKUP
    try:
        info = source.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISREG(info.st_mode) or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError("Нестандартный тип файла ярлыка")
    with source.open("rb") as stream:
        if stream.read(20) != bytes.fromhex("4c0000000114020000000000c000000000000046"):
            raise OSError("Файл не содержит ярлык Windows")
    if archive.resolve().is_relative_to(startup.resolve()):
        raise OSError("Архив находится в автозагрузке")
    archive.mkdir(exist_ok=True)
    if archive.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError("Папка резервных копий является ссылкой")
    try:
        source.rename(archive / source.name)
    except FileExistsError:
        source.rename(archive / (uuid.uuid4().hex + "-" + source.name))


def _startup_report():
    lines = [f"Сборка Oracle: {_ORACLE_RELEASE}", f"Запущен: {sys.executable}"]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            value, kind = winreg.QueryValueEx(key, "OracleKanwoEdition")
        lines.append("Автозапуск Oracle: " + (str(value)[:512] if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) else "необычный тип записи"))
    except FileNotFoundError:
        lines.append("Автозапуск Oracle: запись отсутствует")
    except OSError:
        lines.append("Автозапуск Oracle: нет доступа к записи")

    for title, folder_id in (("Автозагрузка пользователя", 7), ("Общая автозагрузка", 24)):
        try:
            folder = _startup_folder(folder_id)
        except OSError:
            lines.append(f"{title}: Windows не вернула путь")
            continue
        try:
            matches = sorted(
                entry.name for entry in folder.iterdir()
                if (entry.suffix.casefold() == ".bak" or ".lnk.before-oracle.bak." in entry.name.casefold()
                    or (entry.suffix.casefold() in (".lnk", ".exe") and
                        entry.name.casefold().startswith(("classroomstudent", "oraclestudent", "oracle - kanwo"))))
                and entry.is_file()
            )
        except OSError:
            lines.append(f"{title} ({folder}): не удалось прочитать папку")
            continue
        lines.append(f"{title} ({folder}): найдено файлов {len(matches)}")
        lines.extend("  " + name for name in matches[:32])
        if len(matches) > 32:
            lines.append(f"  Ещё файлов: {len(matches) - 32}")
    try:
        for backup in sorted(_STARTUP_ARCHIVE.glob("*" + _LEGACY_STARTUP_BACKUP))[:32]:
            if backup.is_file():
                lines.append(f"Резервная копия: {backup} ({backup.stat().st_size} байт)")
    except OSError:
        lines.append("Не удалось проверить папку резервных копий.")
    if _startup_archive_error:
        lines.append("Перенос старого ярлыка: " + _startup_archive_error)
    return {"ok": True, "data": {"message": "\n".join(lines)}}


def _private_teacher(writer):
    peer = writer.get_extra_info("peername")
    if not peer:
        return False
    try:
        address = ipaddress.ip_address(peer[0])
    except ValueError:
        return False
    address = getattr(address, "ipv4_mapped", None) or address
    return any(address in network for network in _LAN_RANGES)


@wraps(_original_request)
async def _kanwo_request(client, writer, write_lock, req):
    action = str(req.get("command", "")).strip().upper()
    if action in (_GARTIC_CLOSE, _GARTIC_STATUS, _GARTIC_OPEN, _GARTIC_JOIN, _CURSOR_SAMPLE, "ORACLE_STARTUP_STATUS", _UPDATE_STATUS, _UPDATE_APPLY, _WALLPAPER_STATUS, _WALLPAPER_APPLY, _COURSE_OFFER, _COURSE_CHECK, *_STICKER_COMMANDS):
        params = req.get("params")
        params = params if isinstance(params, dict) else {}
        if not _private_teacher(writer):
            reply = _update_error("Действие доступно из локальной сети кабинета.")
        elif action == _GARTIC_CLOSE:
            reply = await _gartic_close_window(client, req.get("params"))
        elif action == _GARTIC_STATUS:
            reply = _gartic_state(client)
        elif action in (_GARTIC_OPEN, _GARTIC_JOIN):
            reply = await _gartic_accept(client, req.get("params"), action == _GARTIC_OPEN)
        elif action in (_COURSE_OFFER, _COURSE_CHECK):
            reply = await _course_action(client, action, req.get("params", {}))
        elif action == _CURSOR_SAMPLE:
            reply = await _view_cursor_sample(client, params)
        elif action == "ORACLE_STARTUP_STATUS":
            if req.get("params", {}) != {}:
                reply = _update_error("Проверка автозагрузки не принимает параметры.")
            else:
                reply = await asyncio.to_thread(_startup_report)
        elif action in _STICKER_COMMANDS:
            reply = client.oracle_sticker.command(action, params)
        elif action == _UPDATE_STATUS:
            reply = _student_update_status(params)
        elif action == _WALLPAPER_STATUS:
            reply = await asyncio.to_thread(_wallpaper_status)
        elif action == _WALLPAPER_APPLY:
            reply = await asyncio.to_thread(_wallpaper_apply, params)
        else:
            reply = await _prepare_student_update(params)
        try:
            async with write_lock:
                await send_json(writer, MessageType.CMD_RESPONSE, {
                    "request_id": str(req.get("request_id", "")),
                    "ok": reply["ok"], "data": reply.get("data", {}), "error": reply.get("error", ""),
                })
        finally:
            if action == _UPDATE_APPLY and reply["ok"]:
                QCoreApplication.quit()
        return
    if action == "ORACLE_PAUSE_INTERNET" and not _private_teacher(writer):
        async with write_lock:
            await send_json(writer, MessageType.CMD_RESPONSE, {
                "request_id": str(req.get("request_id", "")), "ok": False, "data": {},
                "error": "Пауза доступна, когда учитель подключён по частному адресу локальной сети.",
            })
        return
    await _original_request(client, writer, write_lock, req)


@wraps(_original_dispatch)
async def _kanwo_dispatch(router, command, params):
    action = command.strip().upper()
    if action == _POINTER_STATUS:
        return {"ok": True, "data": {"version": _POINTER_VERSION}}
    if action == _MODE_NOTICE:
        if (not isinstance(params, dict) or params.keys() != {"mode", "monitor"}
                or params["mode"] not in ("off", "control", "pointer")
                or type(params["monitor"]) is not int or not 0 <= params["monitor"] <= 32):
            return _update_error("Неизвестный режим или монитор.")
        if _student_pointer is None:
            return _update_error("Соединение с учителем закрыто.")
        _student_pointer.mode_changed.emit(params["mode"], params["monitor"])
        return _update_ok()
    if action == "POWERSHELL":
        return {"ok": False, "error": "Принимаются только готовые действия Oracle."}
    if action == "ORACLE_CLOSE_BROWSERS":
        total = await asyncio.to_thread(_close_browsers)
        label = f"запрос на закрытие отправлен ({total} окон)" if total else "открытых браузеров нет"
        return {"ok": True, "data": {"message": label}}
    if action == "ORACLE_NETWORK_STATUS":
        return await asyncio.to_thread(_network_status)
    if action in _TASKS:
        return await _request_network_action(action)
    return await _original_dispatch(router, command, params)


CommandRouter.dispatch = _kanwo_dispatch
StudentClient._handle_cmd_request = _kanwo_request
